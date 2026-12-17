"""Real-data validation harness for Task 04 (developer tool, not part of the application).

Runs the REAL import / OCR / parser / evaluation pipeline on a validation
package kept OUTSIDE the repository and compares the outcome with the package's
hand-checked partial reference CSVs. Nothing is derived from fixture names or
expected values: the expected rows are only read for the comparison.

Usage (the package path comes from the command line or GEARINSPECT_REAL_DATA)::

    python tools/real_data_validation.py --data <package dir> --out <results dir>

Outputs, both written to ``--out`` (refused inside the repository):

* ``results.json`` - per fixture and per expected row, INCLUDING measured
  values: local only, never commit or upload it;
* ``summary.md``   - aggregate counts and stable codes only, no values, no
  document text: this is the part that may be shared.

Row outcomes (``RowOutcome``): MATCHED, VALUE_MISMATCH / FLANK_MISMATCH /
SIGN_MISMATCH / UNIT_MISMATCH (critical: wrong value would be evaluated),
FALSE_OK (critical: software OK where the reference is NOK or has no limit),
STATUS_MISMATCH, NOT_EXTRACTED (the pipeline produced no matching observation),
UNMAPPED_PARAMETER (no software parameter exists for the reference name).
Expected rows the pipeline cannot reach are never silently skipped.

``token_seen`` is a WEAK diagnostic, not a parse: whether the expected number
appears as a word anywhere on the expected page after text-layer/OCR reading.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import tempfile
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from gearinspect.app.config import DataPaths  # noqa: E402
from gearinspect.app.importer import DocumentStore  # noqa: E402
from gearinspect.app.pipeline import CancelToken, DrawingError, JobStatus, analyze_pdf, import_drawing  # noqa: E402
from gearinspect.app.services import create_context  # noqa: E402
from gearinspect.domain.enums import Flank, Verdict  # noqa: E402
from gearinspect.ocr.tesseract import OcrProvider  # noqa: E402
from gearinspect.parsers.ocr_fallback import OCR_METHOD, page_from_ocr, settings_key  # noqa: E402
from gearinspect.ocr.tesseract import OcrPage, parse_tsv  # noqa: E402
from gearinspect.parsers.pdf_text import PdfText, extract_text  # noqa: E402
from gearinspect.parsers.registry import detect  # noqa: E402

DATA_ENV = "GEARINSPECT_REAL_DATA"
DRAWING_TYPES = frozenset({"text drawing", "OCR drawing"})
MICRO = Decimal("0.001")

# Reference parameter names -> software parameter ids that already exist in the
# code base. Nothing else is mapped (no parameter id is invented here): every
# other reference name is reported as UNMAPPED_PARAMETER, i.e. missing feature.
PARAMETER_MAP: dict[str, str] = {
    "Falpha": "F_ALPHA",
    "fHalpha": "FH_ALPHA",
    "Fbeta": "F_BETA",
}
FLANK_MAP = {"L": Flank.LEFT, "R": Flank.RIGHT, "": None}
UNIT_FACTOR = {"um": MICRO, "µm": MICRO, "μm": MICRO, "mm": Decimal(1)}


class RowOutcome(StrEnum):
    MATCHED = "MATCHED"
    VALUE_MISMATCH = "VALUE_MISMATCH"
    SIGN_MISMATCH = "SIGN_MISMATCH"
    UNIT_MISMATCH = "UNIT_MISMATCH"
    FLANK_MISMATCH = "FLANK_MISMATCH"
    FALSE_OK = "FALSE_OK"
    STATUS_MISMATCH = "STATUS_MISMATCH"
    NOT_EXTRACTED = "NOT_EXTRACTED"
    UNMAPPED_PARAMETER = "UNMAPPED_PARAMETER"


CRITICAL = frozenset({RowOutcome.VALUE_MISMATCH, RowOutcome.SIGN_MISMATCH, RowOutcome.UNIT_MISMATCH,
                      RowOutcome.FLANK_MISMATCH, RowOutcome.FALSE_OK})


@dataclass(frozen=True)
class ExpectedRow:
    file: str
    page: int
    case: str
    parameter: str
    flank: str
    tooth: str
    value: str
    lower: str
    upper: str
    unit: str
    status: str
    notes: str = ""

    def canonical(self, text: str) -> Decimal | None:
        """Reference number in mm (None when empty)."""
        if not text.strip():
            return None
        return Decimal(text) * UNIT_FACTOR[self.unit]


@dataclass
class RowResult:
    row: ExpectedRow
    outcome: RowOutcome
    token_seen: bool
    software_value_mm: str | None = None
    software_verdict: str | None = None


@dataclass
class FixtureResult:
    fixture: str
    kind: str  # report | drawing
    manifest_type: str
    status: str  # DONE / FAILED / MISSING_FILE
    code: str | None
    vendor: str | None
    layout: str | None
    pages: int = 0
    ocr_pages: list[int] = field(default_factory=list)
    ocr_mean_confidence: dict[int, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    observations: int = 0
    requirements: int = 0
    review_required: bool = True
    seconds: float = 0.0
    rows: list[RowResult] = field(default_factory=list)
    drawing_fields: dict[str, dict[str, Any]] = field(default_factory=dict)


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return [{(k or "").strip(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(fh)]


def load_expected(path: Path) -> list[ExpectedRow]:
    rows = []
    for r in read_csv(path):
        rows.append(ExpectedRow(r["file"], int(r["page_in_fixture"]), r["case"], r["parameter"], r["flank"],
                                r["tooth"], r["value"], r["lower"], r["upper"], r["unit"],
                                r["expected_row_status"], r.get("notes", "")))
    return rows


def _number(text: str) -> Decimal | None:
    t = text.strip().strip("|[](){};:,").replace("−", "-").replace(",", ".")
    if t.startswith("±"):
        return None
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


def token_seen(pdf: PdfText | None, row: ExpectedRow) -> bool:
    """Weak diagnostic: the expected number (as printed, any trailing zeros) is a word on that page."""
    if pdf is None or not (1 <= row.page <= pdf.page_count):
        return False
    want = Decimal(row.value)
    return any(_number(w.text) == want for w in pdf.pages[row.page - 1].words)


def compare_row(row: ExpectedRow, observations: list[Any], results: dict[Any, Any],
                pdf: PdfText | None) -> RowResult:
    """Classify one reference row against the pipeline's observations (never guesses a match)."""
    seen = token_seen(pdf, row)
    param = PARAMETER_MAP.get(row.parameter)
    if param is None:
        return RowResult(row, RowOutcome.UNMAPPED_PARAMETER, seen)
    want_flank = FLANK_MAP.get(row.flank)
    tooth = int(row.tooth) if row.tooth else None
    cands = [o for o in observations if o.parameter_id == param and (tooth is None or o.tooth == tooth)]
    if not cands:
        return RowResult(row, RowOutcome.NOT_EXTRACTED, seen)
    same_flank = [o for o in cands if want_flank is None or o.flank == want_flank]
    if not same_flank:
        return RowResult(row, RowOutcome.FLANK_MISMATCH, seen)
    want = row.canonical(row.value)
    obs = next((o for o in same_flank if o.value is not None and o.value.value == want), None)
    if obs is None:
        o = same_flank[0]
        got = o.value.value if o.value is not None else None
        if got is not None and want is not None and got == -want:
            outcome = RowOutcome.SIGN_MISMATCH
        elif got is not None and want is not None and got in (want * 1000, want / 1000):
            outcome = RowOutcome.UNIT_MISMATCH
        else:
            outcome = RowOutcome.VALUE_MISMATCH
        return RowResult(row, outcome, seen, str(got) if got is not None else None)
    res = results.get(obs.id)
    verdict = str(res.verdict) if res is not None else None
    if verdict == Verdict.OK and row.status in ("NOK", "NO_LIMIT"):
        outcome = RowOutcome.FALSE_OK
    elif row.status == "OK" and verdict != Verdict.OK or row.status == "NOK" and verdict != Verdict.NOK:
        outcome = RowOutcome.STATUS_MISMATCH
    else:
        outcome = RowOutcome.MATCHED
    return RowResult(row, outcome, seen, str(obs.value.value), verdict)


def _read_pages(data: bytes, repository: Any, document_id: Any, ocr: OcrProvider | None) -> PdfText:
    """Page words as the pipeline saw them: text layer, with stored OCR output (no second OCR run)."""
    pdf = extract_text(data)
    status = ocr.status() if ocr is not None else None
    if document_id is None or status is None or not status.available:
        return pdf
    stored = repository.ocr_pages(document_id, settings_key(status.version, ocr.settings))
    pages = list(pdf.pages)
    for index, rec in stored.items():
        pages[index] = page_from_ocr(pages[index], OcrPage(parse_tsv(rec.tsv), rec.tsv, rec.dpi))
    return PdfText(tuple(pages))


def _ocr_info(repository: Any, document_id: Any, ocr: OcrProvider | None) -> dict[int, str]:
    status = ocr.status() if ocr is not None else None
    if document_id is None or status is None or not status.available:
        return {}
    stored = repository.ocr_pages(document_id, settings_key(status.version, ocr.settings))
    return {i + 1: str(r.mean_confidence) for i, r in sorted(stored.items())}


DRAWING_FIELDS = ("z", "module_mm", "pressure_angle_deg", "helix_angle_deg", "profile_shift",
                  "pitch_diameter_mm", "outside_diameter_mm", "root_diameter_mm", "bore_mm", "span_mm",
                  "span_teeth", "over_wires_mm", "wire_diameter_mm", "chordal_thickness_mm",
                  "general_dim_tolerance_mm", "material")


def run_fixture(root: Path, entry: dict[str, str], expected: list[ExpectedRow], drawings: dict[str, dict[str, str]],
                ocr: OcrProvider | None) -> FixtureResult:
    rel = entry["fixture"]
    path = root / rel
    kind = "drawing" if entry["type"] in DRAWING_TYPES else "report"
    res = FixtureResult(rel, kind, entry["type"], "MISSING_FILE", None, None, None)
    if not path.is_file():
        return res
    tmp = Path(tempfile.mkdtemp(prefix="gi-realval-"))
    ctx = create_context(DataPaths(tmp))
    store = DocumentStore(tmp)
    started = time.monotonic()
    document_id = None
    observations: list[Any] = []
    results: dict[Any, Any] = {}
    if kind == "drawing":
        try:
            extraction = import_drawing(path, repository=ctx.repository, store=store, ocr=ocr,
                                        cancel=CancelToken(), step=lambda _s: None)
            res.status, res.requirements = "DONE", len(extraction.requirements)
            document_id = extraction.info.document_id
            res.warnings = list(extraction.warnings)
        except DrawingError as exc:
            res.status, res.code = "FAILED", str(exc.code)
    else:
        outcome = analyze_pdf(path, repository=ctx.repository, store=store, ocr=ocr)
        res.status, res.code, document_id = str(outcome.status), outcome.code, outcome.document_id
        res.warnings = list(outcome.warnings)
        if outcome.status is JobStatus.DONE and outcome.run is not None:
            observations = list(outcome.run.observations)
            results = {r.observation_id: r for r in outcome.run.results}
            res.observations = len(observations)
            res.review_required = outcome.run.scoped_verdict.verdict is not Verdict.OK
    res.seconds = round(time.monotonic() - started, 2)
    if document_id is None:
        doc = ctx.repository.find_document_by_sha256(_sha(path))
        document_id = doc["id"] if doc else None
    if document_id is not None:
        doc = ctx.repository.get_document(document_id)
        if doc:
            res.vendor, res.layout = doc.get("vendor"), doc.get("layout")
    pdf = _read_pages(path.read_bytes(), ctx.repository, document_id, ocr)
    res.pages = pdf.page_count
    res.ocr_pages = [p.index + 1 for p in pdf.pages if p.source == OCR_METHOD]
    res.ocr_mean_confidence = _ocr_info(ctx.repository, document_id, ocr)
    if res.vendor is None:
        probe = detect(pdf).probe
        res.vendor = probe.vendor if probe else None
    for row in (r for r in expected if r.file == rel):
        res.rows.append(compare_row(row, observations, results, pdf))
    if rel in drawings:
        words = {(_number(w.text) or w.text) for p in pdf.pages for w in p.words}
        for name in DRAWING_FIELDS:
            want = drawings[rel].get(name, "")
            if not want:
                continue
            num = _number(want)
            res.drawing_fields[name] = {
                "expected": want,
                "extracted": None,  # no drawing reader models gear geometry yet (see summary)
                "token_seen": (num in words) if num is not None else any(t in words for t in want.split()),
            }
    ctx.engine.dispose()
    return res


def _sha(path: Path) -> str:
    from gearinspect.app.importer import sha256_hex
    return sha256_hex(path.read_bytes())


def summarize(results: list[FixtureResult], ocr_status: Any) -> str:
    """Aggregate, value-free summary (safe to share)."""
    lines = ["# Real-data validation summary (aggregate, no values)", ""]
    if ocr_status is None:
        lines.append("- OCR: disabled")
    else:
        lines.append(f"- OCR available: {ocr_status.available}; version: {ocr_status.version}; "
                     f"languages: {','.join(ocr_status.languages)}; missing: {','.join(ocr_status.missing_languages) or '-'}")
    lines += ["", "| fixture | kind | status | code | vendor | OCR pages | obs | rows | matched | critical | token seen | s |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        c = Counter(x.outcome for x in r.rows)
        crit = sum(c[o] for o in CRITICAL)
        seen = sum(1 for x in r.rows if x.token_seen)
        lines.append(f"| {r.fixture} | {r.kind} | {r.status} | {r.code or '-'} | {r.vendor or '-'} | "
                     f"{','.join(map(str, r.ocr_pages)) or '-'} | {r.observations} | {len(r.rows)} | "
                     f"{c[RowOutcome.MATCHED]} | {crit} | {seen}/{len(r.rows)} | {r.seconds} |")
    rows = [x for r in results for x in r.rows]
    total = Counter(x.outcome for x in rows)
    nok = [x for x in rows if x.row.status == "NOK"]
    caught = sum(1 for x in nok if x.outcome is RowOutcome.MATCHED)
    lines += ["", "## Row totals", "", f"- reference rows: {len(rows)}"]
    for o in RowOutcome:
        lines.append(f"- {o}: {total[o]}")
    lines += [f"- critical (false OK / wrong value, flank, sign or unit): {sum(total[o] for o in CRITICAL)}",
              f"- NOK rows caught: {caught}/{len(nok)}",
              f"- weak token presence: {sum(1 for x in rows if x.token_seen)}/{len(rows)}"]
    dr = [(r.fixture, f) for r in results for f in r.drawing_fields.values()]
    if dr:
        lines += ["", "## Drawing fields", "",
                  f"- reference fields: {len(dr)}; extracted by a reader: "
                  f"{sum(1 for _, f in dr if f['extracted'] is not None)}; weak token presence: "
                  f"{sum(1 for _, f in dr if f['token_seen'])}/{len(dr)}"]
    return "\n".join(lines) + "\n"


def _inside_repo(path: Path) -> bool:
    try:
        path.resolve().relative_to(REPO_ROOT)
        return True
    except ValueError:
        return False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", type=Path, default=os.environ.get(DATA_ENV))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--no-ocr", action="store_true", help="run without OCR (tests the no-OCR fallback)")
    ap.add_argument("--only", action="append", default=[], help="fixture path prefix (repeatable)")
    args = ap.parse_args(argv)
    if args.data is None:
        ap.error(f"--data or {DATA_ENV} is required")
    if _inside_repo(args.out):
        ap.error("--out must be outside the repository (results contain measured values)")
    root = Path(args.data)
    manifest = read_csv(root / "manifest.csv")
    expected = load_expected(root / "expected_measurements.csv")
    drawings = {r["fixture"]: r for r in read_csv(root / "expected_drawings.csv")}
    ocr = None if args.no_ocr else OcrProvider()
    ocr_status = ocr.status() if ocr is not None else None
    results = []
    for entry in manifest:
        if args.only and not any(entry["fixture"].startswith(p) for p in args.only):
            continue
        r = run_fixture(root, entry, expected, drawings, ocr)
        results.append(r)
        print(f"{r.fixture}: {r.status} {r.code or ''} vendor={r.vendor} ocr={r.ocr_pages} "
              f"obs={r.observations} rows={len(r.rows)} {r.seconds}s", flush=True)
    known = {e["fixture"] for e in manifest}
    orphans = sorted({r.file for r in expected} - known)
    args.out.mkdir(parents=True, exist_ok=True)
    payload = {"ocr": asdict(ocr_status) if ocr_status else None, "orphan_expected_files": orphans,
               "fixtures": [asdict(r) for r in results]}
    (args.out / "results.json").write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    summary = summarize(results, ocr_status)
    if orphans:
        summary += f"\n- reference rows for files not in the manifest: {len(orphans)}\n"
    (args.out / "summary.md").write_text(summary, encoding="utf-8")
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
