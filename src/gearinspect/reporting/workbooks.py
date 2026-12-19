"""05I workbooks beside the per-run analysis workbook: the part workbook and the filtered list.

Neither workbook computes or changes a verdict. Every verdict is copied as stored, as translated text
followed by its code (``Uygun Değil [NOK]``), so the code survives in both languages and a colour is
never the only signal. Every text cell goes through ``excel._put``: a part code, label or file name that
starts like a formula stays literal text (T29). Files are written to a temporary name, re-opened and
checked, then renamed, as for the analysis workbook.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook

from gearinspect.domain.parts import PART_FIELDS, FieldKind, FieldScope
from gearinspect.localization import Translator

from .excel import GEAR_HEADER_KEYS, _kv, _table, gear_info_rows, tone_cell

PART_SHEET_IDS = ("P01", "P02", "P03", "P04", "P05", "P06", "P07")
LIST_SHEET_IDS = ("L01", "L02")
RUN_ID_HEADER = "run_id"  # machine column of the list sheet, never translated


@dataclass(frozen=True)
class PairResult:
    """One linked drawing x report pair of the part (05H). ``error`` is a PartRecordError code."""

    drawing_name: str
    report_name: str
    comparison: Any | None  # PairComparison
    error: str | None = None


@dataclass(frozen=True)
class PartBook:
    """Everything the part workbook shows, collected by the service (no database access here)."""

    part: Any  # PartSummary
    archived: bool
    revisions: list[Any]  # RevisionSummary
    values: dict[tuple[str | None, str], Any]  # PartValue
    doc_names: dict[str, str]
    drawings: list[tuple[Any, Any]]  # (DrawingRow, RunLink)
    reports: list[Any]  # PartReport
    gear: list[tuple[str, Any]]  # (drawing file name, DrawingInfo with gear data)
    pairs: list[PairResult]
    notes: list[Any]  # PartNote
    generated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat()[:19])


def _verdict(t: Translator, family: str, code: str | None) -> str:
    return f"{t.t(family + code)} [{code}]" if code else "—"


def _tone_column(ws: Any, col: int) -> None:
    for row in range(2, ws.max_row + 1):
        tone_cell(ws.cell(row=row, column=col))


def _named(wb: Workbook, ids: tuple[str, ...], t: Translator, prefix: str) -> list[Any]:
    names = [f"{sid} {t.t(prefix + sid)}"[:31] for sid in ids]
    wb.active.title = names[0]
    for name in names[1:]:
        wb.create_sheet(name)
    return list(wb.worksheets)


def _value_text(t: Translator, key: str, text: str | None) -> str:
    if text is None:
        return t.t("parts.unknown")  # never zero-filled
    spec = next(f for f in PART_FIELDS if f.key == key)
    if spec.kind is FieldKind.CHOICE:
        return f"{t.t(f'parts.choice.{key}.{text}')} [{text}]"
    return text


def _source_text(t: Translator, v: Any, names: dict[str, str]) -> str:
    if v.source == "READ":
        return t.t("parts.source.READ", name=names.get(v.source_document_id or "", "—"))
    if v.source_document_id:
        return t.t("parts.source.ENTERED_ON_DRAWING", name=names.get(v.source_document_id, "—"))
    return t.t("parts.source.ENTERED")


def build_part_workbook(book: PartBook, t: Translator) -> Workbook:
    wb = Workbook()
    sheets = _named(wb, PART_SHEET_IDS, t, "pbook.sheet.")
    part = book.part
    revs = {r.id: r.revision_raw for r in book.revisions}
    name = book.values.get((None, "name"))

    # P01 Part
    _kv(sheets[0], [
        (t.t("pbook.notice"), t.t("pbook.notice_text")),
        (t.t("pbook.part_code"), part.raw_code),
        (t.t("parts.field.name"), name.value_text if name is not None and name.value_text else t.t("parts.unknown")),
        (t.t("pbook.created"), f"{part.created_at[:19].replace('T', ' ')} · {part.created_by}"),
        (t.t("pbook.archived"), t.t("pbook.yes") if book.archived else t.t("pbook.no")),
        (t.t("pbook.revisions"), ", ".join(r.revision_raw for r in book.revisions) or t.t("parts.none")),
        (t.t("pbook.counts"), t.t("parts.summary.counts", drawings=len(book.drawings), reports=len(book.reports),
                                  notes=len(book.notes))),
        (t.t("pbook.generated"), book.generated_at.replace("T", " ") + " UTC"),
    ])

    # P02 Values: every field of every slot, unknown stated explicitly
    slots: list[tuple[str | None, str]] = [(None, t.t("pbook.part_level"))]
    slots += [(r.id, r.revision_raw) for r in book.revisions]
    part_keys = {f.key for f in PART_FIELDS if f.scope is FieldScope.PART}
    if any(rev is None and key not in part_keys for rev, key in book.values):  # revision-level, revision unknown
        slots.append(("__unknown__", t.t("parts.revision.unknown_values")))
    rows = []
    for rev_id, rev_text in slots:
        for spec in PART_FIELDS:
            if (spec.scope is FieldScope.PART) != (rev_id is None):
                continue
            v = book.values.get((None if rev_id == "__unknown__" else rev_id, spec.key))
            known = v is not None and v.value_text is not None
            rows.append([
                rev_text, t.t("parts.field." + spec.key), spec.key,
                _value_text(t, spec.key, v.value_text if v else None), (v.unit or "") if known else "",
                _source_text(t, v, book.doc_names) if known else "—",
                (t.t("parts.check.verified", author=v.verified_by, date=(v.verified_at or "")[:10])
                 if known and v.verified_by else (t.t("parts.check.not_verified") if known else "—")),
                v.author if v else "", (v.created_at or "")[:19].replace("T", " ") if v else "",
                (v.reason or "") if v else "",
            ])
    _table(sheets[1], [t.t(k) for k in ("pbook.col.revision", "pbook.col.field", "xlsx.col.key",
                                        "xlsx.col.value", "xlsx.col.display_unit", "pbook.col.source",
                                        "pbook.col.check", "pbook.col.author", "pbook.col.time",
                                        "pbook.col.reason")], rows)

    # P03 Drawings
    rows = []
    for row, link in book.drawings:
        reading = row.reading
        rows.append([
            row.original_name, link.revision.revision_raw if link.revision else t.t("parts.revision.unknown"),
            t.t("history.synthetic") if row.synthetic else t.t("history.real"),
            row.imported_at[:19].replace("T", " "),
            reading.reader_version if reading else t.t("pbook.not_read"),
            (reading.info.part_number_raw or "—") if reading else "—",
            (reading.info.revision_raw or "—") if reading else "—",
            f"{link.created_at[:19].replace('T', ' ')} · {link.author}", row.document_id,
        ])
    _table(sheets[2], [t.t(k) for k in ("pbook.col.file", "pbook.col.linked_revision", "history.col.data",
                                        "pbook.col.imported", "pbook.col.reader", "pbook.col.printed_part",
                                        "pbook.col.printed_revision", "pbook.col.linked", "pbook.col.document_id")],
           rows)

    # P04 Reports: verdicts as stored
    rows = []
    for rep in book.reports:
        run, link = rep.run, rep.link
        rows.append([
            run.created_at[:19].replace("T", " "), rep.file_name or "—", rep.vendor or "—",
            rep.report_part_number or "—", rep.report_revision or "—",
            link.revision.revision_raw if link and link.revision else t.t("parts.revision.unknown"),
            t.t("history.synthetic") if run.is_synthetic else t.t("history.real"),
            _verdict(t, "device.", run.device_verdict), _verdict(t, "verdict.", run.program_verdict),
            _verdict(t, "verdict.", run.drawing_verdict), _verdict(t, "disposition.", run.human_disposition),
            run.id,
        ])
    _table(sheets[3], [t.t(k) for k in ("history.col.date", "pbook.col.file", "pbook.col.vendor",
                                        "pbook.col.printed_part", "pbook.col.printed_revision",
                                        "pbook.col.linked_revision", "history.col.data", "history.col.device",
                                        "history.col.program", "history.col.drawing", "history.col.human")]
           + [RUN_ID_HEADER], rows)
    for col in (8, 9, 10, 11):
        _tone_column(sheets[3], col)

    # P05 Gear data of every linked drawing (decisions applied, values not converted)
    rows = [[drawing_name] + r for drawing_name, info in book.gear for r in gear_info_rows(info, t)]
    if rows:
        _table(sheets[4], [t.t("pbook.col.file")] + [t.t(k) for k in GEAR_HEADER_KEYS], rows)
    else:
        _kv(sheets[4], [(t.t("xlsx.status"), t.t("pbook.no_gear"))])

    # P06 Comparison of every linked drawing x report pair (05H; no verdict)
    rows = []
    for pair in book.pairs:
        if pair.comparison is None:
            rows.append([pair.drawing_name, pair.report_name, "", "", "", "", "",
                         t.t("parts.error." + (pair.error or "NO_READING"), detail=""), ""])
            continue
        for r in pair.comparison.rows:
            rows.append([
                pair.drawing_name, pair.report_name, t.t("compare.topic." + r.topic.value),
                t.t("compare.identity." + r.key) if r.key in ("part_number", "revision", "link_revision") else r.key,
                t.t("flank." + r.flank) if r.flank else "—", r.drawing or "—", r.report or "—",
                f"{t.t('compare.status.' + r.status.value)} [{r.status.value}]",
                ", ".join(_reason(t, c) for c in r.reasons),
            ])
    if rows:
        _table(sheets[5], [t.t(k) for k in ("compare.drawing", "compare.report", "compare.col.topic",
                                            "compare.col.item", "compare.col.flank", "compare.col.drawing",
                                            "compare.col.report", "compare.col.status", "compare.col.note")], rows)
    else:
        _kv(sheets[5], [(t.t("xlsx.status"), t.t("pbook.no_pairs"))])

    # P07 Notes
    rows = [[n.created_at[:19].replace("T", " "), revs.get(n.revision_id or "", t.t("pbook.part_level")),
             n.author, n.text] for n in book.notes]
    _table(sheets[6], [t.t(k) for k in ("pbook.col.time", "pbook.col.revision", "pbook.col.author",
                                        "pbook.col.note")], rows)
    return wb


def _reason(t: Translator, code: str) -> str:
    if code.startswith("VALUES:"):
        return t.t("compare.reason.values", count=code.split(":", 1)[1])
    return t.t("compare.reason." + code)


def _part_check(path: Path, book: PartBook) -> None:
    wb = load_workbook(path)
    if len(wb.worksheets) != len(PART_SHEET_IDS):
        raise ValueError("unexpected sheet count")
    ws = wb.worksheets[3]
    header = [c.value for c in ws[1]]
    if RUN_ID_HEADER not in header:
        raise ValueError("machine columns missing")
    col = header.index(RUN_ID_HEADER) + 1
    found = [ws.cell(row=r, column=col).value for r in range(2, ws.max_row + 1)]
    if sorted(found) != sorted(rep.run.id for rep in book.reports):
        raise ValueError("workbook reports differ from the part's linked reports")


def _save_checked(wb: Workbook, path: Path, overwrite: bool, check: Callable[[Path], None]) -> Path:
    path = Path(path)
    if path.exists() and not overwrite:
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.stem}.{os.getpid()}.tmp.xlsx")
    try:
        wb.save(tmp)
        check(tmp)  # check before the file appears under its final name
        if path.exists() and not overwrite:
            raise FileExistsError(path)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()
    return path


def export_part_workbook(book: PartBook, path: Path, t: Translator, *, overwrite: bool = False) -> Path:
    return _save_checked(build_part_workbook(book, t), path, overwrite, lambda p: _part_check(p, book))


# -- filtered analyses list ----------------------------------------------------------------------
def build_list_workbook(rows: Iterable[Any], filter_lines: list[tuple[str, str]], total: int,
                        t: Translator) -> Workbook:
    """``rows`` are ``RunRow`` objects in list order; ``filter_lines`` describe the active filter."""
    rows = list(rows)
    wb = Workbook()
    sheets = _named(wb, LIST_SHEET_IDS, t, "lbook.sheet.")
    table = []
    for r in rows:
        table.append([
            r.created_at[:19].replace("T", " "),
            t.t("history.synthetic") if r.is_synthetic else t.t("history.real"),
            _verdict(t, "verdict.", r.program_verdict), _verdict(t, "verdict.", r.drawing_verdict),
            _verdict(t, "device.", r.device_verdict), _verdict(t, "disposition.", r.human_disposition),
            t.t("scope." + r.requirement_scope), r.result_count, r.part_code or "—", r.revision or "—",
            r.file_name or "—", r.vendor or "—", ", ".join(r.labels),
            t.t("lbook.latest") if r.is_latest else t.t("lbook.earlier"),
            t.t("history.archived_tag") if r.archived else "", r.id, r.root_id,
        ])
    _table(sheets[0], [t.t(k) for k in ("history.col.date", "history.col.data", "history.col.program",
                                        "history.col.drawing", "history.col.device", "history.col.human",
                                        "history.col.scope", "history.col.rows", "history.col.part",
                                        "pbook.col.linked_revision", "history.col.file", "pbook.col.vendor",
                                        "lbook.col.labels", "lbook.col.chain", "lbook.col.archived")]
           + [RUN_ID_HEADER, "chain_root_id"], table)
    for col in (3, 4, 5, 6):
        _tone_column(sheets[0], col)
    parts = {r.part_id for r in rows if r.part_id}
    _kv(sheets[1], [
        (t.t("lbook.notice"), t.t("lbook.notice_text")),
        (t.t("lbook.count"), t.t("history.count", shown=len(rows), total=total)),
        (t.t("lbook.parts"), len(parts)),
        (t.t("lbook.unlinked"), sum(1 for r in rows if not r.part_id)),
        (t.t("lbook.synthetic"), sum(1 for r in rows if r.is_synthetic)),
        (t.t("pbook.generated"), datetime.now(timezone.utc).isoformat()[:19].replace("T", " ") + " UTC"),
    ] + filter_lines)
    return wb


def _list_check(path: Path, rows: list[Any]) -> None:
    wb = load_workbook(path)
    ws = wb.worksheets[0]
    header = [c.value for c in ws[1]]
    col = header.index(RUN_ID_HEADER) + 1
    found = [ws.cell(row=r, column=col).value for r in range(2, ws.max_row + 1)]
    if found != [r.id for r in rows]:
        raise ValueError("workbook rows differ from the filtered list")


def export_list_workbook(rows: Iterable[Any], filter_lines: list[tuple[str, str]], total: int, path: Path,
                         t: Translator, *, overwrite: bool = False) -> Path:
    rows = list(rows)
    return _save_checked(build_list_workbook(rows, filter_lines, total, t), path, overwrite,
                         lambda p: _list_check(p, rows))


def describe_filter(f: Any, t: Translator, part_codes: dict[str, str]) -> list[tuple[str, str]]:
    """The active list filter (``RunFilter``) as label/value lines for sheet L02."""
    from gearinspect.app.analysis_list import PART_ANY, PART_UNLINKED, VENDOR_ANY, VENDOR_UNKNOWN

    any_text = t.t("filter.any")

    def codes(family: str, values: frozenset[str]) -> str:
        return ", ".join(_verdict(t, family, c) for c in sorted(values)) or any_text

    part = (any_text if f.part == PART_ANY else t.t("filter.part_unlinked") if f.part == PART_UNLINKED
            else part_codes.get(f.part, f.part))
    vendor = (any_text if f.vendor == VENDOR_ANY else t.t("filter.vendor_unknown") if f.vendor == VENDOR_UNKNOWN
              else f.vendor)
    drawing = {"ANY": any_text, "WITH": t.t("filter.drawing_with"), "WITHOUT": t.t("filter.drawing_without")}
    data = {"ANY": any_text, "REAL": t.t("history.real"), "SYNTHETIC": t.t("history.synthetic")}
    archived = {"HIDE": t.t("filter.archived_hide"), "SHOW": t.t("filter.archived_show"),
                "ONLY": t.t("filter.archived_only")}
    return [
        (t.t("lbook.search"), f.text or "—"),
        (t.t("filter.date"), f"{f.date_from or '…'} – {f.date_to or '…'}"),
        (t.t("filter.part"), part),
        (t.t("filter.vendor"), vendor),
        (t.t("filter.program"), codes("verdict.", f.program)),
        (t.t("filter.device"), codes("device.", f.device)),
        (t.t("filter.human"), codes("disposition.", f.human)),
        (t.t("filter.drawing"), drawing[f.drawing.value]),
        (t.t("filter.data"), data[f.data.value]),
        (t.t("filter.label"), ", ".join(sorted(f.labels)) or any_text),
        (t.t("filter.archived"), archived[f.archived.value]),
        (t.t("filter.latest_only"), t.t("pbook.yes") if f.latest_only else t.t("pbook.no")),
    ]
