"""XLSX export of one immutable analysis snapshot (docs/EXCEL_EXPORT.md).

* Built only from the stored run snapshot; no formulas, macros or links.
* Sheet IDs ``01``-``08`` are stable; names and headers are localized.
* Verdicts are written as localized text plus the stable machine code.
* Untrusted text is never interpreted as a formula: such cells are forced to
  string type with Excel's quote-prefix style (the text itself is unchanged).
* Numbers are written as numbers; exact Decimal text is kept in raw columns.
* Saved through a temporary file and an atomic rename; never overwrites
  unless the caller asks for it.
* S4 drawing scope: only for runs with a drawing, the existing sheets gain the
  drawing fields (01 drawing/overall verdict, identity match and grade; 03 drawing
  rows with their own result id and verdict code plus requirement source columns;
  04 drawing nonconformities and missing requirements; 07 drawing document and
  rule; 08 requirement confirmations). Report-only runs are exported exactly as
  before.
"""

from __future__ import annotations

import os
import re
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from gearinspect.domain import notation
from gearinspect.domain.enums import RequirementOrigin, Verdict
from gearinspect.domain.models import AnalysisRun, Bound, Correction, Observation, Requirement, RequirementReview
from gearinspect.domain.quantities import Dimension, Quantity, decimal_to_str
from gearinspect.localization import Translator

RESULT_ID_HEADER = "result_id"  # stable machine column names (not localized)
VERDICT_CODE_HEADER = "verdict_code"
PARAMETER_ID_HEADER = "parameter_id"  # 05N: the catalogue id, kept for tracing; people read the symbol
SHEET_IDS = ("01", "02", "03", "04", "05", "06", "07", "08")
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n", "＝", "＋", "－", "＠")
_DISPLAY_UNIT = {Dimension.LENGTH: "µm", Dimension.ANGLE: "deg", Dimension.DIMENSIONLESS: "1"}


@dataclass(frozen=True)
class DocumentRef:
    sha256: str | None
    original_name: str | None
    source_kind: str | None


def _brand_name(value: str) -> str:
    """04D-1: display name of the device brand the user selected (the id if it is not a known brand)."""
    from gearinspect.parsers.devices import parse_brand, profile

    b = parse_brand(value)
    return profile(b).display_name if b is not None else value


def report_label(sub: object | None) -> str:
    """Separate report of a multi-report document: label and printed serial (Task 04B)."""
    if sub is None:
        return ""
    label, serial = getattr(sub, "label", ""), getattr(sub, "serial_raw", None)
    return f"{label} {serial}" if serial else str(label)


def is_formula_like(text: str) -> bool:
    return text.lstrip("  ").startswith(_FORMULA_PREFIXES) or text.startswith(_FORMULA_PREFIXES)


def _put(ws: Any, row: int, col: int, value: Any, *, bold: bool = False) -> None:
    cell = ws.cell(row=row, column=col)
    if isinstance(value, str):
        value = ILLEGAL_CHARACTERS_RE.sub("�", value)
        cell.value = value
        if is_formula_like(value):
            cell.data_type = "s"  # literal text, never a formula
            cell.quotePrefix = True
    elif isinstance(value, float):
        raise TypeError("binary floats are not written; use Decimal")
    else:
        cell.value = value  # Decimal/int/None
    if bold:
        cell.font = Font(bold=True)


def _display(q: Quantity | None) -> tuple[Decimal | None, str]:
    if q is None:
        return None, ""
    unit = _DISPLAY_UNIT[q.dimension]
    return q.to(unit).normalize() + 0, unit  # "+ 0" turns -0 into 0


HEADER_FILL = PatternFill("solid", fgColor="E8EDF3")
# 05I: verdict cells get a light background; the text with its code is always there (never colour alone)
TONE_FILLS = {"OK": PatternFill("solid", fgColor="DCF2E3"), "NOK": PatternFill("solid", fgColor="F8DADA"),
              "REVIEW_REQUIRED": PatternFill("solid", fgColor="FCEFD2"),
              "INSUFFICIENT_DATA": PatternFill("solid", fgColor="FCEFD2")}
_CODE_AT_END = re.compile(r"\[([A-Z_]+)\]$")


def tone_cell(cell: Any) -> None:
    """Background of a cell whose text ends with a verdict code like ``[NOK]`` (05I)."""
    match = _CODE_AT_END.search(str(cell.value or ""))
    if match and match.group(1) in TONE_FILLS:
        cell.fill = TONE_FILLS[match.group(1)]


_SUBSCRIPT = InlineFont(vertAlign="subscript")


def _parameter(parameter_id: str, t: Translator, raw_label: str | None = None) -> CellRichText | str:
    """05N: "fHα — name" with real subscripts (rich text); an unknown id stays visible as itself."""
    v = notation.view(parameter_id)
    name = v.name(t.language)
    tail = f" — {name}" if name else f" ({t.t('param.unknown')})"
    if raw_label and " ".join(raw_label.split()) != v.symbol:
        tail += " " + t.t("param.device_symbol", symbol=raw_label)
    if not any(sub for _, sub in v.segments):
        return v.symbol + tail
    parts: list[str | TextBlock] = [TextBlock(_SUBSCRIPT, text) if sub else text for text, sub in v.segments]
    return CellRichText(*parts, tail)


def _table(ws: Any, headers: list[str], rows: list[list[Any]]) -> None:
    for c, h in enumerate(headers, start=1):
        _put(ws, 1, c, h, bold=True)
        ws.cell(row=1, column=c).fill = HEADER_FILL
        ws.cell(row=1, column=c).alignment = Alignment(wrap_text=True, vertical="top")
    for r, values in enumerate(rows, start=2):
        for c, v in enumerate(values, start=1):
            _put(ws, r, c, v)
    ws.freeze_panes = "A2"
    ws.print_title_rows = "1:1"  # 05I: header repeated on every printed page
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    if rows:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(rows) + 1}"
    for c, h in enumerate(headers, start=1):
        longest = max([len(str(h))] + [len(str(row[c - 1])) for row in rows if row[c - 1] is not None])
        ws.column_dimensions[get_column_letter(c)].width = min(60, max(10, longest + 2))


def _kv(ws: Any, pairs: list[tuple[str, Any]]) -> None:
    for r, (k, v) in enumerate(pairs, start=1):
        _put(ws, r, 1, k, bold=True)
        _put(ws, r, 2, v)
        ws.cell(row=r, column=1).fill = HEADER_FILL
        ws.cell(row=r, column=1).alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(row=r, column=2).alignment = Alignment(wrap_text=True, vertical="top")
        tone_cell(ws.cell(row=r, column=2))
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 90
    ws.page_setup.fitToWidth = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def _bound_cells(b: Bound | None) -> list[Any]:
    if b is None:
        return [None, None, ""]
    lo, unit_lo = _display(b.lower)
    hi, unit_hi = _display(b.upper)
    return [lo, hi, unit_lo or unit_hi]


def _requirement_raw(req: Requirement) -> str:
    if req.origin is RequirementOrigin.DRAWING_RULE:
        return req.rule.raw_text if req.rule else ""
    return f"{req.raw_lower or '—'} … {req.raw_upper or '—'} {req.raw_unit or ''}".strip()


GEAR_HEADER_KEYS = ("gear.col.sheet", "xlsx.col.page", "gear.col.section", "gear.col.parameter", "xlsx.col.key",
                    "gear.col.plane", "gear.col.printed", "xlsx.col.value", "xlsx.col.display_unit",
                    "gear.col.tolerance", "xlsx.col.tol_lower", "xlsx.col.tol_upper", "gear.col.origin",
                    "gear.col.read_state", "xlsx.col.verification", "gear.col.original", "xlsx.col.bbox",
                    "gear.col.notes", "xlsx.col.conflicts")


def _gear_rows(run: AnalysisRun, t: Translator) -> list[list[Any]]:
    """One row per effective gear data field of the run's drawing; values never converted."""
    if run.drawing is None or not run.drawing.drawing.gear_data:
        return []
    return gear_info_rows(run.drawing.drawing, t)


def gear_info_rows(info: Any, t: Translator) -> list[list[Any]]:
    """Gear data rows (``GEAR_HEADER_KEYS``) of one drawing reading with decisions applied."""
    from gearinspect.domain.enums import FieldReadState, ReferencePlane
    from gearinspect.domain.gear_data import KEY_BY_ID, KEY_ORDER, effective_fields, original_of

    if not info.gear_data:
        return []
    sheet_no = {sh.id: (i + 1, sh.page_index + 1) for i, sh in enumerate(info.sheets)}
    order = {k: i for i, k in enumerate(KEY_ORDER)}
    no_value = {FieldReadState.CONFLICT, FieldReadState.UNREADABLE, FieldReadState.UNIT_UNKNOWN}
    fields = sorted(effective_fields(info), key=lambda f: (sheet_no.get(f.sheet_id, (0, 0)),
                                                         f.section.value != "GEAR_TABLE", order.get(f.key, 999)))
    rows: list[list[Any]] = []
    for f in fields:
        k = KEY_BY_ID.get(f.key)
        name = (k.name_tr if t.language == "tr" else k.name_en) if k else f.key
        n, page = sheet_no.get(f.sheet_id, (None, None))
        value = unit = ""
        if f.read_state not in no_value:
            if f.value is not None:
                value, unit = decimal_to_str(f.value.value), f.value.unit
            else:
                value = f.text_value or ""
        first = original_of(info, f)
        original = f"{first.raw_value or ''} [{first.origin.value}]" if first is not None and first.id != f.id else ""
        ev = f.evidence[0] if f.evidence else None
        bbox = (f"{ev.bbox.x0},{ev.bbox.y0},{ev.bbox.x1},{ev.bbox.y1}" if ev and ev.bbox else "")
        conflicts = "; ".join(f"{t.t('conflict.' + c.kind.value)} [{c.kind.value}]" for c in info.conflicts
                              if f.id in c.field_ids or (first is not None and first.id in c.field_ids))
        rows.append([
            n, page, t.t("section." + f.section.value), name, f.key,
            t.t("plane." + f.plane.value) if f.plane is not ReferencePlane.UNSPECIFIED else "",
            f"{f.raw_label or ''} {f.raw_value or ''}".strip(), value, unit,
            f"{f.tolerance_kind.value} {f.tolerance_raw or f.fit_raw or ''}".strip()
            if f.tolerance_kind.value != "NONE" else "",
            decimal_to_str(f.tol_lower.value) if f.tol_lower is not None else "",
            decimal_to_str(f.tol_upper.value) if f.tol_upper is not None else "",
            f"{t.t('origin.' + f.origin.value)} [{f.origin.value}]",
            f"{t.t('readstate.' + f.read_state.value)} [{f.read_state.value}]" if f.origin.value == "DIRECT_READ" else "",
            f.verification_state.value, original, bbox, "; ".join(f.notes), conflicts])
    return rows


def build_workbook(run: AnalysisRun, t: Translator, *, document: DocumentRef,
                   corrections: list[Correction], drawing_document: DocumentRef | None = None,
                   requirement_reviews: list[RequirementReview] | None = None) -> Workbook:
    v = lambda verdict: f"{t.t('verdict.' + verdict.value)} [{verdict.value}]" if verdict else ""  # noqa: E731
    obs_by_id: dict[Any, Observation] = {o.id: o for o in run.observations}
    sv = run.scoped_verdict
    counts = Counter(r.verdict for r in run.results)
    info = run.report_info
    na = t.t("xlsx.not_available")

    wb = Workbook()
    names = [f"{sid} {t.t('xlsx.sheet.' + sid)}"[:31] for sid in SHEET_IDS]
    ws = wb.active
    ws.title = names[0]
    for name in names[1:]:
        wb.create_sheet(name)
    sheets = wb.worksheets

    # 01 Summary
    _kv(sheets[0], [
        (t.t("xlsx.data_kind"), t.t("history.synthetic") if run.is_synthetic else t.t("history.real")),
        (t.t("xlsx.part_raw"), info.part_number_raw if info and info.part_number_raw else na),
        (t.t("xlsx.revision"), (run.drawing.drawing.revision_raw or na) if run.drawing
                               else (info.drawing_revision_raw if info and info.drawing_revision_raw else na)),
        (t.t("xlsx.document"), document.original_name or na),
        (t.t("xlsx.format"), (info.layout or na) if info else na),
        *([(t.t("xlsx.selected_brand"), _brand_name(info.selected_brand))] if info and info.selected_brand else []),
        (t.t("xlsx.device_verdict"), f"{t.t('device.' + run.device_verdict.value)} [{run.device_verdict.value}]"),
        (t.t("xlsx.program_verdict"), v(sv.verdict)),
        *(_drawing_summary_pairs(run, t, v) if run.drawing else []),
        (t.t("xlsx.scope"), t.t("scope." + sv.scope.value)),
        (t.t("xlsx.policy"), f"{run.policy.id} v{run.policy.version}"
                             + (f" — {t.t('history.nominal_only')}" if sv.nominal_only else "")),
        (t.t("xlsx.human_disposition"), t.t("disposition." + run.human_disposition.value)),
        (t.t("xlsx.date"), run.created_at.isoformat()),
        (t.t("xlsx.coverage"), t.t("xlsx.yes") if run.coverage.coverage_verified else t.t("xlsx.no")),
        (t.t("xlsx.missing"), ", ".join(notation.plain_label(p, t.language) for p in sv.missing_parameters)
         or t.t("history.none")),
        (t.t("xlsx.counts"), ", ".join(f"{t.t('verdict.' + k.value)}: {counts.get(k, 0)}" for k in Verdict
                                       if counts.get(k, 0))),
        (t.t("xlsx.blockers"), "; ".join(t.t("reason." + c.value) for c in sv.reason_codes) or t.t("history.none")),
        (t.t("xlsx.summary"), _summary_text(run, t)),
        (t.t("xlsx.disclaimer"), t.t("app.decision_support")),
    ])

    # 02 Geometry: gear data read from the drawing (Task 04C), read/calculated/entered kept apart
    gear_rows = _gear_rows(run, t)
    if gear_rows:
        _table(sheets[1], [t.t(k) for k in GEAR_HEADER_KEYS], gear_rows)
    else:
        _kv(sheets[1], [(t.t("xlsx.status"), t.t("xlsx.geometry_na"))])

    # 03 Measurements
    headers = [RESULT_ID_HEADER] + [t.t(k) for k in ("results.col.parameter", "xlsx.col.raw_label", "xlsx.col.kind",
                                "results.col.tooth", "results.col.flank", "xlsx.col.scope", "results.col.raw",
                                "xlsx.col.raw_unit", "xlsx.col.value", "xlsx.col.lower", "xlsx.col.upper",
                                "xlsx.col.display_unit", "xlsx.col.exact_mm", "results.col.device",
                                "results.col.nominal", "xlsx.col.policy", "results.col.verdict")]
    headers += [VERDICT_CODE_HEADER] + [t.t(k) for k in ("xlsx.col.margin", "results.col.reasons",
                                                         "xlsx.col.verification", "xlsx.col.page",
                                                         "xlsx.col.bbox", "xlsx.col.source_text",
                                                         "xlsx.col.report")]
    headers += [PARAMETER_ID_HEADER]
    reports = {r.id: r for r in ((run.report_info.sub_reports if run.report_info else None) or ())}
    rows = []
    for r in run.results:
        o = obs_by_id[r.observation_id]
        value, unit = _display(r.normalized_value)
        lo, hi, bunit = _bound_cells(r.evaluated_bound)
        margin, _ = _display(r.margin)
        ev = o.evidence[0] if o.evidence else None
        rows.append([
            str(r.id), _parameter(o.parameter_id, t), o.raw_label, o.value_kind.value,
            o.tooth, t.t("flank." + o.flank.value), o.scope.value, o.raw_value or "", o.raw_unit or "",
            value, lo, hi, unit or bunit,
            decimal_to_str(r.normalized_value.value) if r.normalized_value else "",
            f"{t.t('device.' + r.device_result.value)}",
            v(r.nominal_verdict), v(r.policy_verdict) if r.policy_verdict else ("—" if r.nominal_only else ""),
            v(r.verdict), r.verdict.value, margin,
            "; ".join(t.t("reason." + c.value) for c in r.reason_codes),
            o.verification_state.value,
            ev.page_number if ev else None,
            f"{ev.bbox.x0},{ev.bbox.y0},{ev.bbox.x1},{ev.bbox.y1}" if ev and ev.bbox else "",
            ev.original_text if ev else "",
            report_label(reports.get(o.report_id)), o.parameter_id,
        ])
    d = run.drawing
    if d is not None:
        # Drawing rows have their own result id + verdict code; report limits are never replaced.
        headers += [t.t(k) for k in ("xlsx.col.requirement_scope", "xlsx.col.requirement_raw",
                                     "xlsx.col.requirement_page", "xlsx.col.requirement_state")]
        for row in rows:
            row += [t.t("scope.REPORT_LIMITS"), "", None, ""]
        for r in d.results:
            o = obs_by_id[r.observation_id]
            req = d.requirement(r.requirement_id) if r.requirement_id else None
            value, unit = _display(r.normalized_value)
            lo, hi, bunit = _bound_cells(r.evaluated_bound)
            margin, _ = _display(r.margin)
            rev = req.evidence[0] if req and req.evidence else None
            rows.append([
                str(r.id), _parameter(o.parameter_id, t), o.raw_label, o.value_kind.value,
                o.tooth, t.t("flank." + o.flank.value), o.scope.value, o.raw_value or "", o.raw_unit or "",
                value, lo, hi, unit or bunit,
                decimal_to_str(r.normalized_value.value) if r.normalized_value else "",
                "—", v(r.nominal_verdict),
                v(r.policy_verdict) if r.policy_verdict else ("—" if r.nominal_only else ""),
                v(r.verdict), r.verdict.value, margin,
                "; ".join(t.t("reason." + c.value) for c in r.reason_codes),
                o.verification_state.value, None, "", "", report_label(reports.get(o.report_id)), o.parameter_id,
                t.t("scope.DRAWING_REQUIREMENTS"), _requirement_raw(req) if req else "",
                rev.page_number if rev else None, req.verification_state.value if req else "",
            ])
    _table(sheets[2], headers, rows)

    # 04 Nonconformities: confirmed NOK first, then unresolved rows
    headers = [t.t(k) for k in ("xlsx.col.category", "results.col.parameter", "results.col.tooth",
                                "results.col.flank", "results.col.raw", "results.col.verdict",
                                "results.col.reasons", "xlsx.col.recommendation")]
    rows = []
    for category, wanted in (("xlsx.confirmed_nok", {Verdict.NOK}),
                             ("xlsx.unresolved", {Verdict.REVIEW_REQUIRED, Verdict.INSUFFICIENT_DATA,
                                                  Verdict.UNSUPPORTED})):
        for r in run.results:
            if r.verdict in wanted:
                o = obs_by_id[r.observation_id]
                rows.append([t.t(category), _parameter(o.parameter_id, t, o.raw_label), o.tooth,
                             t.t("flank." + o.flank.value),
                             f"{o.raw_value or '—'} {o.raw_unit or ''}".strip(), v(r.verdict),
                             "; ".join(t.t("reason." + c.value) for c in r.reason_codes),
                             t.t("xlsx.recommend." + r.verdict.value)])
    for p in sv.missing_parameters:
        rows.append([t.t("xlsx.unresolved"), _parameter(p, t), None, "", "", v(Verdict.INSUFFICIENT_DATA),
                     t.t("reason.INCOMPLETE_COVERAGE"), t.t("xlsx.recommend.MISSING")])
    if d is not None:
        drawing_label = t.t("scope.DRAWING_REQUIREMENTS")
        for category, wanted in (("xlsx.confirmed_nok", {Verdict.NOK}),
                                 ("xlsx.unresolved", {Verdict.REVIEW_REQUIRED, Verdict.INSUFFICIENT_DATA,
                                                      Verdict.UNSUPPORTED})):
            for r in d.results:
                if r.verdict in wanted:
                    o = obs_by_id[r.observation_id]
                    rows.append([f"{t.t(category)} – {drawing_label}", _parameter(o.parameter_id, t, o.raw_label), o.tooth,
                                 t.t("flank." + o.flank.value),
                                 f"{o.raw_value or '—'} {o.raw_unit or ''}".strip(), v(r.verdict),
                                 "; ".join(t.t("reason." + c.value) for c in r.reason_codes),
                                 t.t("xlsx.recommend." + r.verdict.value)])
        for req in d.requirements:
            if req.key in d.missing_requirements:
                rows.append([f"{t.t('xlsx.unresolved')} – {drawing_label}", _parameter(req.parameter_id, t), None,
                             t.t("flank." + req.flank.value), "", v(Verdict.INSUFFICIENT_DATA),
                             t.t("reason.MISSING_MEASUREMENT"), t.t("xlsx.recommend.MISSING")])
    _table(sheets[3], headers, rows)

    # 05 AI assessment (deterministic only in S2)
    _kv(sheets[4], [(t.t("xlsx.status"), t.t("xlsx.ai_na")), (t.t("xlsx.summary"), _summary_text(run, t))])
    # 06 Graphs
    _kv(sheets[5], [(t.t("xlsx.status"), t.t("xlsx.graphs_na"))])

    # 07 References
    _kv(sheets[6], [
        (t.t("xlsx.run_id"), str(run.id)),
        (t.t("xlsx.parent_run"), str(run.parent_run_id) if run.parent_run_id else t.t("history.none")),
        (t.t("xlsx.document"), document.original_name or na),
        ("SHA-256", document.sha256 or na),
        (t.t("xlsx.source_kind"), document.source_kind or na),
        (t.t("xlsx.reader"), f"{info.adapter_id} {info.adapter_version}" if info else na),
        (t.t("xlsx.reader_notes"), "; ".join(info.coverage_notes) if info and info.coverage_notes else t.t("history.none")),
        (t.t("xlsx.policy"), f"{run.policy.id} v{run.policy.version}: {run.policy.description}"),
        (t.t("xlsx.engine"), run.engine_version),
        (t.t("xlsx.standard"), _standard_text(run, t)),
        *(_drawing_reference_pairs(run, t, drawing_document, na) if run.drawing else []),
    ])

    # 08 Human review
    headers = [t.t(k) for k in ("xlsx.date", "xlsx.col.kind", "results.col.parameter", "xlsx.col.old",
                                "xlsx.col.new", "xlsx.col.author", "xlsx.col.reason", "xlsx.col.new_run")]
    rows = [[c.created_at.isoformat(), t.t("xlsx.correction." + c.kind.value),
             _parameter(c.old_observation.parameter_id, t, c.old_observation.raw_label),
             f"{c.old_observation.raw_value or '—'} {c.old_observation.raw_unit or ''}".strip(),
             f"{c.new_observation.raw_value or '—'} {c.new_observation.raw_unit or ''}".strip(),
             c.author, c.reason, str(c.new_run_id)] for c in corrections]
    for review in requirement_reviews or []:
        req = review.requirement
        rows.append([review.created_at.isoformat(), t.t("xlsx.requirement_confirmation"),
                     _parameter(req.parameter_id, t),
                     _requirement_raw(req), t.t("state.HUMAN_VERIFIED"), review.author, review.reason,
                     str(review.new_run_id)])
    _table(sheets[7], headers, rows)
    last = len(rows) + 3
    _put(sheets[7], last, 1, t.t("xlsx.human_disposition"), bold=True)
    _put(sheets[7], last, 2, t.t("disposition." + run.human_disposition.value))
    _put(sheets[7], last + 1, 1, t.t("xlsx.self_reported"))
    return wb


def _drawing_summary_pairs(run: AnalysisRun, t: Translator, v: Any) -> list[tuple[str, Any]]:
    d = run.drawing
    assert d is not None
    info, report = d.drawing, run.report_info
    pairs: list[tuple[str, Any]] = [
        (t.t("xlsx.drawing_verdict"), v(d.scoped_verdict.verdict)),
        (t.t("xlsx.overall_verdict"), v(run.overall_verdict)),
        (t.t("xlsx.drawing_part"), f"{info.part_number_raw or '—'} / {report.part_number_raw if report else '—'}"
                                   f" ({t.t('match.' + d.part_match.value)})"),
        (t.t("xlsx.drawing_revision"),
         f"{info.revision_raw or '—'} / {report.drawing_revision_raw if report and report.drawing_revision_raw else '—'}"
         f" ({t.t('match.' + d.revision_match.value)})"),
        (t.t("xlsx.drawing_blockers"),
         "; ".join(t.t("reason." + c.value) for c in d.scoped_verdict.reason_codes) or t.t("history.none")),
        (t.t("xlsx.drawing_differences"), len(d.differences)),
        (t.t("xlsx.drawing_missing"),
         ", ".join(notation.plain_label(p, t.language) for p in sorted({k.split("|")[0] for k in d.missing_requirements},
                                                                       key=notation.sort_key)) or t.t("history.none")),
    ]
    g = d.grades
    if g is not None:
        pairs.append((t.t("xlsx.grade"), f"{t.t('grade.' + g.status.value)} [{g.status.value}] · "
                                         f"{g.limiting_grade or '—'} / {g.target_grade or '—'}"
                                         + (f" · {t.t('drawing.grade_synthetic')}" if g.synthetic else "")))
    return pairs


def _standard_text(run: AnalysisRun, t: Translator) -> str:
    g = run.drawing.grades if run.drawing else None
    if g is None:
        return t.t("xlsx.no_standard")
    if not g.rule_id:  # not resolved: named on the drawing, nothing computed from it
        return t.t("xlsx.standard_unsupported", standard=f"{g.standard} {g.edition}".strip() or "—")
    text = f"{g.standard} {g.edition} — {g.rule_id} v{g.rule_version}"
    return text + (f" {t.t('drawing.grade_synthetic')}" if g.synthetic else "")


def _drawing_reference_pairs(run: AnalysisRun, t: Translator, doc: DocumentRef | None,
                             na: str) -> list[tuple[str, Any]]:
    d = run.drawing
    assert d is not None
    info = d.drawing
    return [
        (t.t("xlsx.drawing_document"), (doc.original_name if doc else None) or na),
        (t.t("xlsx.drawing_sha"), (doc.sha256 if doc else None) or na),
        (t.t("xlsx.drawing_reader"), f"{info.adapter_id} {info.adapter_version}"),
        (t.t("xlsx.drawing_basis"), info.rule.raw_text if info.rule else t.t("history.none")),
    ]


def _summary_text(run: AnalysisRun, t: Translator) -> str:
    sv = run.scoped_verdict
    nok = sum(1 for r in run.results if r.verdict is Verdict.NOK)
    open_rows = sum(1 for r in run.results if r.verdict not in (Verdict.OK, Verdict.NOK, Verdict.NOT_APPLICABLE))
    return t.t("xlsx.summary_text", verdict=t.t("verdict." + sv.verdict.value), nok=nok, open=open_rows,
               missing=len(sv.missing_parameters))


def export_run(run: AnalysisRun, path: Path, t: Translator, *, document: DocumentRef,
               corrections: list[Correction], overwrite: bool = False,
               drawing_document: DocumentRef | None = None,
               requirement_reviews: list[RequirementReview] | None = None,
               report: Any = None) -> Path:
    path = Path(path)
    if path.exists() and not overwrite:
        raise FileExistsError(path)
    wb = build_workbook(run, t, document=document, corrections=corrections, drawing_document=drawing_document,
                        requirement_reviews=requirement_reviews)
    if report is not None:  # P5: the pages a person reads, in front of the (hidden) technical sheets
        from .report_sheets import add_report_sheets

        add_report_sheets(wb, run, t, report, document=document, corrections=corrections,
                          reviews=requirement_reviews or [])
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.stem}.{os.getpid()}.tmp.xlsx")
    try:
        wb.save(tmp)
        verify_workbook(tmp, run)  # check before the file appears under its final name
        if path.exists() and not overwrite:
            raise FileExistsError(path)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()
    return path


def verify_workbook(path: Path, run: AnalysisRun) -> None:
    """Re-open the file and check every verdict code against the snapshot."""
    wb = load_workbook(path)
    technical = technical_sheets(wb)
    pages = [ws for ws in wb.worksheets if ws not in technical]
    if len(technical) != len(SHEET_IDS):
        raise ValueError("unexpected sheet count")
    if pages and pages[1].max_row != len(run.results) + 1 and run.results:
        raise ValueError("measurement page differs from the analysis snapshot")
    ws = technical[2]
    header = [c.value for c in ws[1]]
    if RESULT_ID_HEADER not in header or VERDICT_CODE_HEADER not in header:
        raise ValueError("machine columns missing")
    id_col, code_col = header.index(RESULT_ID_HEADER) + 1, header.index(VERDICT_CODE_HEADER) + 1
    expected = {str(r.id): r.verdict.value for r in run.results}
    if run.drawing is not None:
        expected.update({str(r.id): r.verdict.value for r in run.drawing.results})
    found = {ws.cell(row=r, column=id_col).value: ws.cell(row=r, column=code_col).value
             for r in range(2, ws.max_row + 1)}
    if found != expected:
        raise ValueError("workbook verdicts differ from the analysis snapshot")
    summary = " ".join(str(c.value) for row in technical[0].iter_rows() for c in row if c.value)
    if f"[{run.scoped_verdict.verdict.value}]" not in summary:
        raise ValueError("program verdict missing from summary")
    if run.drawing is not None and f"[{run.overall_verdict.value}]" not in summary:
        raise ValueError("overall verdict missing from summary")


def technical_sheets(wb: Any) -> list[Any]:
    """The machine-readable sheets ``01``-``08``, wherever they are in the workbook."""
    return [ws for sid in SHEET_IDS for ws in wb.worksheets if ws.title.startswith(sid + " ")]


_SAFE_NAME = re.compile(r"[^A-Za-z0-9_.-]+")


def default_export_name(run: AnalysisRun, language: str) -> str:
    stamp = run.created_at.strftime("%Y%m%d-%H%M%S")
    prefix = "SYNTHETIC_" if run.is_synthetic else ""
    return _SAFE_NAME.sub("_", f"{prefix}GearInspect_{stamp}_{str(run.id)[:8]}_{language}.xlsx")


def unique_path(directory: Path, name: str) -> Path:
    candidate = Path(directory) / name
    n = 2
    while candidate.exists():
        candidate = Path(directory) / f"{Path(name).stem}_{n}{Path(name).suffix}"
        n += 1
    return candidate
