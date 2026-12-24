"""05G Reference Data Archive service: registration, reader layer, seals, ZIP export, thumbnails.

Real documents and their hand-checked values stay in the local data folder. The export writes one
ZIP to a local folder chosen by the person; nothing is uploaded and nothing trains a model. The
package layout is the one ``tools/real_data_validation.py`` reads (manifest.csv,
expected_measurements.csv, expected_drawings.csv and the PDFs), plus values.json (all three layers)
and export_info.json.
"""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from gearinspect import __version__
from gearinspect.domain.enums import DrawingSection, Flank, ObservationScope, ValueOrigin
from gearinspect.domain.quantities import decimal_to_str
from gearinspect.domain.reference import (
    LinkKind,
    RefDocType,
    ReferenceRecordError,
    Split,
    ValueEntry,
    ValueKey,
    ValueLayer,
    manifest_differences,
    seal_manifest,
)
from gearinspect.parsers.devices import parse_brand
from gearinspect.parsers.pdf_text import render_page_png
from gearinspect.persistence.drawing_repository import DrawingRepository
from gearinspect.persistence.reference_repository import ReferenceItem, ReferenceRepository, StoredValue
from gearinspect.persistence.repository import Repository
from gearinspect.persistence.schema import analysis_runs

from .importer import DocumentStore

EXPORT_FORMAT = "gearinspect-reference-export/1"
THUMBNAIL_DIR = "thumbnails"
THUMBNAIL_SCALE = 0.3  # an A4 page becomes about 180 x 250 px
THUMBNAIL_CACHE_BYTES = 50 * 1024 * 1024  # size cap of derived/thumbnails (oldest files go first)
MEASUREMENT_COLUMNS = ("file", "page_in_fixture", "case", "parameter", "flank", "tooth", "value", "lower", "upper",
                       "unit", "expected_row_status", "notes")
MANIFEST_COLUMNS = ("fixture", "original_file", "original_pdf_pages", "type", "transformation", "notes")
# Reference drawing columns (as in tools/real_data_validation.DRAWING_FIELD_MAP) -> gear data key.
DRAWING_COLUMNS: dict[str, str] = {
    "z": "teeth", "module_mm": "module", "pressure_angle_deg": "pressure_angle", "helix_angle_deg": "helix_angle",
    "profile_shift": "profile_shift", "pitch_diameter_mm": "pitch_diameter",
    "outside_diameter_mm": "outside_diameter", "root_diameter_mm": "root_diameter", "bore_mm": "bore_diameter",
    "span_mm": "span_dimension", "span_teeth": "span_teeth", "over_wires_mm": "over_pins_dimension",
    "wire_diameter_mm": "pin_diameter", "chordal_thickness_mm": "chordal_tooth_thickness",
    "general_dim_tolerance_mm": "general_tolerance", "material": "material",
}
_FLANK = {Flank.LEFT: "L", Flank.RIGHT: "R"}


@dataclass(frozen=True, slots=True)
class ExportResult:
    path: Path
    items: int
    measurement_rows: int
    drawing_rows: int
    skipped_rows: list[dict[str, str]] = field(default_factory=list)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _name_key(name: str) -> str:
    """File name without extension, copy markers and case: 'Report (2).PDF' -> 'report'."""
    stem = Path(name).stem.casefold()
    stem = re.sub(r"(\s*[-_ ]\s*(copy|kopya|kopie))+$", "", stem)
    stem = re.sub(r"\s*\(\d+\)$", "", stem)
    return " ".join(stem.replace("_", " ").split())


def possible_duplicates(items: Iterable[ReferenceItem]) -> dict[str, list[str]]:
    """Items that may be the same document under another hash (same name key or same size).

    Only a hint for a person; nothing is merged.
    """
    by_name: dict[str, list[str]] = defaultdict(list)
    by_size: dict[int, list[str]] = defaultdict(list)
    items = list(items)
    for i in items:
        by_name[_name_key(i.file_name)].append(i.id)
        by_size[i.size_bytes].append(i.id)
    out: dict[str, list[str]] = {}
    for i in items:
        others = {*by_name[_name_key(i.file_name)], *by_size[i.size_bytes]} - {i.id}
        if others:
            out[i.id] = sorted(others)
    return out


@dataclass(frozen=True, slots=True)
class ItemFilter:
    text: str = ""
    split: Split | None = None
    doc_type: str | None = None  # RefDocType value, "" = not set, None = any
    label: str | None = None  # DeclaredLabel value, "" = not set, None = any
    vendor: str | None = None  # 04D-1: device brand id (or older free text), "" = not set, None = any

    def matches(self, item: ReferenceItem) -> bool:
        if self.split is not None and item.split is not self.split:
            return False
        if self.doc_type is not None and (item.meta.get("doc_type") or "") != self.doc_type:
            return False
        if self.label is not None and (item.meta.get("declared_label") or "") != self.label:
            return False
        if self.vendor is not None and (item.meta.get("vendor") or "") != self.vendor:
            return False
        words = self.text.casefold().split()
        if words:
            hay = " ".join([item.file_name, item.sha256[:12], *(v or "" for v in item.meta.values())]).casefold()
            return all(w in hay for w in words)
        return True


def _safe(name: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(name).stem).strip("._") or "document"
    return f"{stem[:60]}.pdf"


class ReferenceArchive:
    def __init__(self, repository: Repository, store: DocumentStore | None, data_root: Path | None) -> None:
        self._repo = repository
        self._store = store
        self._root = Path(data_root) if data_root is not None else None
        self.records = ReferenceRepository(repository.engine)
        self._drawings = DrawingRepository(repository.engine)

    # -- items -----------------------------------------------------------------------------
    def register(self, document_id: str, *, author: str, brand: str | None = None) -> tuple[str, bool]:
        """Archive entry for a stored document; (item id, True if it was already in the archive).

        ``brand`` (04D-1): the device brand chosen for the upload, stored as the new entry's brand
        metadata. An entry that already exists keeps its metadata (nothing is overwritten)."""
        existing = self.records.item_for_document(document_id)
        if existing is not None:
            return existing, True
        chosen = parse_brand(brand)
        if brand and chosen is None:
            raise ReferenceRecordError("BRAND_UNKNOWN", str(brand))
        item_id = self.records.add_item(document_id, author=author)
        if chosen is not None:
            self.records.set_meta(item_id, {"vendor": chosen.value}, author=author)
        return item_id, False

    def items(self, flt: ItemFilter | None = None) -> list[ReferenceItem]:
        found = self.records.items()
        return [i for i in found if flt is None or flt.matches(i)]

    def item(self, item_id: str) -> ReferenceItem:
        found = self.records.get_item(item_id)
        if found is None:
            raise ReferenceRecordError("ITEM_NOT_FOUND", item_id)
        return found

    def detected(self, item: ReferenceItem) -> dict[str, Any]:
        """What the program detected on import (vendor/layout, drawing reading, analysis runs)."""
        doc = self._repo.get_document(item.document_id) or {}
        return {"vendor": doc.get("vendor"), "layout": doc.get("layout"),
                "drawing": self._drawings.latest_reading(item.document_id) is not None,
                "runs": len(self._original_runs(item.document_id))}

    # -- reader layer -------------------------------------------------------------------------
    def _original_runs(self, document_id: str) -> list[str]:
        from sqlalchemy import select

        with self._repo.engine.connect() as conn:
            rows = conn.execute(select(analysis_runs.c.id).where(analysis_runs.c.document_id == str(document_id))
                                .where(analysis_runs.c.parent_run_id.is_(None))
                                .order_by(analysis_runs.c.created_at)).scalars().all()
        return [str(r) for r in rows]

    def reader_values(self, item: ReferenceItem) -> tuple[str | None, str | None, list[tuple[ValueKey, ValueEntry]]]:
        """(reader version, run id, values) of the latest reading of the document: the original run
        of a report (never a correction) or the latest drawing reading (read fields only)."""
        reading = self._drawings.latest_reading(item.document_id)
        if reading is not None:
            out = []
            by_key = {v: k for k, v in DRAWING_COLUMNS.items()}
            for f in reading.info.gear_data or ():
                column = by_key.get(f.key)
                if column is None or f.origin is not ValueOrigin.DIRECT_READ:
                    continue
                if f.section in (DrawingSection.CAPTION, DrawingSection.DIMENSION):
                    continue
                if column == "material":
                    text, unit = f.text_value or "", ""
                elif column == "general_dim_tolerance_mm":
                    text = decimal_to_str(f.tol_upper.value) if f.tol_upper is not None else ""
                    unit = f.tol_upper.unit if f.tol_upper is not None else ""
                else:
                    text = decimal_to_str(f.value.value) if f.value is not None else ""
                    unit = f.value.unit if f.value is not None else ""
                if text:
                    out.append((ValueKey(column), ValueEntry(text, unit=unit)))
            return reading.reader_version, None, out
        runs = self._original_runs(item.document_id)
        if not runs:
            return None, None, []
        run = self._repo.get_run(runs[-1])
        if run is None:
            return None, None, []
        info = run.report_info
        version = f"{info.adapter_id} {info.adapter_version}" if info else f"engine {run.engine_version}"
        labels = {r.id: r.label for r in (info.sub_reports or ())} if info else {}
        out = []
        for o in run.observations:
            if o.value is None:
                continue
            if o.scope is ObservationScope.TOOTH and o.tooth is None:
                # A per-tooth value whose tooth number was not read: its slot (parameter, flank,
                # tooth) is unknown, and several such values must never be taken for one measurement.
                continue
            page = o.evidence[0].page_index + 1 if o.evidence else None
            bound = o.report_bound
            entry = ValueEntry(decimal_to_str(o.value.value),
                               decimal_to_str(bound.lower.value) if bound and bound.lower else "",
                               decimal_to_str(bound.upper.value) if bound and bound.upper else "",
                               o.value.unit)
            key = ValueKey(o.parameter_id, page, labels.get(o.report_id, "") if len(labels) > 1 else "",
                           _FLANK.get(o.flank, ""), str(o.tooth) if o.tooth is not None else "")
            out.append((key, entry))
        return f"{version}; engine {run.engine_version}"[:120], str(run.id), out

    def import_reader_values(self, item_id: str, *, author: str) -> int:
        """Copy the latest reading into the READER layer (only slots that changed); returns the count."""
        item = self.item(item_id)
        version, run_id, values = self.reader_values(item)
        if version is None:
            raise ReferenceRecordError("NO_READING")
        current = {v.key.as_tuple(): v for v in self.records.current_values(item_id) if v.layer is ValueLayer.READER}
        added = 0
        for key, entry in values:
            old = current.get(key.as_tuple())
            if old is not None and old.entry == entry and old.reader_version == version:
                continue
            self.records.add_value(item_id, ValueLayer.READER, key, entry, author=author, reader_version=version,
                                   source_run_id=run_id)
            added += 1
        return added

    # -- groups --------------------------------------------------------------------------------
    def join(self, item_id: str, other_item_id: str, kind: LinkKind, *, author: str, note: str | None = None) -> str:
        return self.records.join(item_id, other_item_id, kind, author=author, note=note)

    def set_split(self, item_id: str, split: Split, *, author: str, reason: str | None = None) -> bool:
        """Split of the item's whole group (see domain.reference for the rules)."""
        return self.records.set_split(self.records.group_of(item_id), split, author=author, reason=reason)

    # -- seals -----------------------------------------------------------------------------------
    def _manifest_entries(self, split: Split) -> list[dict[str, Any]]:
        values = self.records.all_current_values()
        out = []
        for item in self.records.items():
            if item.split is not split:
                continue
            verified = sorted([*v.key.as_tuple(), v.entry.value, v.entry.lower, v.entry.upper, v.entry.unit,
                               v.entry.status] for v in values.get(item.id, ())
                              if v.layer is ValueLayer.VERIFIED and v.entry is not None)
            out.append({"item_id": item.id, "sha256": item.sha256, "group_id": item.group_id, "verified": verified})
        return out

    def seal(self, split: Split, *, author: str, note: str | None = None) -> tuple[str, str]:
        """Record the hash manifest of a split now; returns (seal id, manifest SHA-256)."""
        entries = self._manifest_entries(Split(split))
        if not entries:
            raise ReferenceRecordError("NOTHING_TO_SEAL", str(split))
        text, digest = seal_manifest(entries)
        return self.records.add_seal(Split(split), text, digest, author=author, note=note), digest

    def check_seal(self, seal_id: str) -> list[str]:
        """Item ids added, removed or changed since the seal (empty: unchanged)."""
        seal = next((s for s in self.records.seals() if s["id"] == seal_id), None)
        if seal is None:
            raise ReferenceRecordError("SEAL_NOT_FOUND", seal_id)
        return manifest_differences(json.loads(seal["manifest_json"]), self._manifest_entries(Split(seal["split"])))

    # -- export ------------------------------------------------------------------------------------
    def export_zip(self, item_ids: list[str], folder: Path) -> ExportResult:
        """Write one ZIP into ``folder`` (a local folder chosen by the person). Files are streamed one
        by one into ``<name>.zip.part`` which is renamed when complete."""
        if self._store is None:
            raise RuntimeError("document store not configured")
        folder = Path(folder)
        if not folder.is_dir():
            raise ReferenceRecordError("EXPORT_FOLDER_MISSING", str(folder))
        wanted = set(item_ids)
        items = [i for i in self.records.items() if i.id in wanted]
        if not items:
            raise ReferenceRecordError("NOTHING_TO_EXPORT")
        items.sort(key=lambda i: i.added_at)
        values = self.records.all_current_values()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        target = folder / f"reference_export_{stamp}.zip"
        n = 1
        while target.exists():
            n += 1
            target = folder / f"reference_export_{stamp}_{n}.zip"
        partial = target.with_name(target.name + ".part")
        manifest, measurements, drawing_rows, skipped, payload = [], [], [], [], []
        fixtures: dict[str, str] = {}
        for index, item in enumerate(items, start=1):
            fixture = f"files/{index:04d}_{_safe(item.file_name)}"
            fixtures[item.id] = fixture
            doc_type = item.meta.get("doc_type") or ""
            manifest.append({"fixture": fixture, "original_file": item.file_name, "original_pdf_pages": "",
                             "type": "text drawing" if doc_type == RefDocType.DRAWING else "report",
                             "transformation": "original_file", "notes": item.meta.get("source_note") or ""})
            verified = [v for v in values.get(item.id, ()) if v.layer is ValueLayer.VERIFIED and v.entry]
            drawing = {"fixture": fixture}
            for v in verified:
                assert v.entry is not None
                if v.key.parameter in DRAWING_COLUMNS:
                    drawing[v.key.parameter] = v.entry.value
                    continue
                if v.key.page is None:
                    skipped.append({"fixture": fixture, "parameter": v.key.parameter, "reason": "PAGE_MISSING"})
                    continue
                measurements.append({"file": fixture, "page_in_fixture": str(v.key.page), "case": v.key.case,
                                     "parameter": v.key.parameter, "flank": v.key.flank, "tooth": v.key.tooth,
                                     "value": v.entry.value, "lower": v.entry.lower, "upper": v.entry.upper,
                                     "unit": v.entry.unit, "expected_row_status": v.entry.status,
                                     "notes": v.reason or ""})
            if len(drawing) > 1:
                drawing_rows.append(drawing)
            payload.append({"fixture": fixture, "item_id": item.id, "sha256": item.sha256,
                            "file_name": item.file_name, "split": item.split.value, "group_id": item.group_id,
                            "meta": item.meta, "values": [_value_json(v) for v in values.get(item.id, ())]})
        info = {"format": EXPORT_FORMAT, "created_at": _now(), "application_version": __version__,
                "items": len(items), "splits": sorted({i.split.value for i in items}),
                "measurement_rows": len(measurements), "drawing_rows": len(drawing_rows), "skipped_rows": skipped,
                "seals": [{"id": s["id"], "split": s["split"], "created_at": s["created_at"],
                           "manifest_sha256": s["manifest_sha256"]} for s in self.records.seals()
                          if s["split"] in {i.split.value for i in items}],
                "notice": "Local reference data. Do not upload; not for model training."}
        try:
            with zipfile.ZipFile(partial, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for item in items:
                    doc = self._repo.get_document(item.document_id)
                    if not doc or not doc.get("stored_path"):
                        raise ReferenceRecordError("ORIGINAL_MISSING", item.file_name)
                    with zf.open(fixtures[item.id], "w") as out:
                        out.write(self._store.read(doc["stored_path"]))
                zf.writestr("manifest.csv", _csv(MANIFEST_COLUMNS, manifest))
                zf.writestr("expected_measurements.csv", _csv(MEASUREMENT_COLUMNS, measurements))
                zf.writestr("expected_drawings.csv", _csv(("fixture", *DRAWING_COLUMNS), drawing_rows))
                zf.writestr("values.json", json.dumps(payload, ensure_ascii=False, indent=2))
                zf.writestr("export_info.json", json.dumps(info, ensure_ascii=False, indent=2))
            partial.replace(target)
        except BaseException:
            partial.unlink(missing_ok=True)
            raise
        return ExportResult(target, len(items), len(measurements), len(drawing_rows), skipped)

    # -- thumbnails ---------------------------------------------------------------------------------
    def thumbnail(self, item: ReferenceItem) -> bytes | None:
        """PNG of the first page, cached in derived/thumbnails (size-capped). None if not renderable."""
        if self._store is None or self._root is None:
            return None
        cache = self._root / "derived" / THUMBNAIL_DIR
        path = cache / f"{item.sha256}.png"
        if path.is_file():
            return path.read_bytes()
        doc = self._repo.get_document(item.document_id)
        if not doc or not doc.get("stored_path"):
            return None
        try:
            png = render_page_png(self._store.read(doc["stored_path"]), 0, scale=THUMBNAIL_SCALE)
        except Exception:  # noqa: BLE001 - a broken page only means "no preview"
            return None
        cache.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(png)
        tmp.replace(path)
        trim_cache(cache, THUMBNAIL_CACHE_BYTES)
        return png


def trim_cache(folder: Path, limit: int) -> None:
    """Delete the oldest cached thumbnails until the folder is under ``limit`` bytes (derived data only)."""
    files = sorted((p for p in folder.glob("*.png") if p.is_file()), key=lambda p: p.stat().st_mtime)
    total = sum(p.stat().st_size for p in files)
    for p in files:
        if total <= limit:
            break
        total -= p.stat().st_size
        p.unlink(missing_ok=True)


def _csv(columns: Iterable[str], rows: list[dict[str, str]]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(columns), lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: _formula_safe(v) for k, v in row.items()})
    return buf.getvalue()


def _formula_safe(text: str) -> str:
    """CSV opened in a spreadsheet: a cell starting with = + @ or a tab is kept as text (not run).

    Numbers keep their sign (a leading '-' followed by a digit is a number, not a formula)."""
    if text and text[0] in "=+@\t\r":
        return "'" + text
    if text.startswith("-") and not re.fullmatch(r"-(\d+\.?\d*|\.\d+)", text):
        return "'" + text
    return text


def _value_json(v: StoredValue) -> dict[str, Any]:
    e = v.entry
    return {"layer": v.layer.value, "parameter": v.key.parameter, "page": v.key.page, "case": v.key.case,
            "flank": v.key.flank, "tooth": v.key.tooth, "value": e.value if e else None,
            "lower": e.lower if e else None, "upper": e.upper if e else None, "unit": e.unit if e else None,
            "status": e.status if e else None, "reader_version": v.reader_version, "source_run_id": v.source_run_id,
            "author": v.author, "date": v.created_at, "reason": v.reason}
