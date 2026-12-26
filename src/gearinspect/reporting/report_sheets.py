"""05O / P5: the pages a person reads - summary, measurements, program assessment, AI assessment, drawing
comparison and records - placed before the technical sheets of :mod:`gearinspect.reporting.excel`.

Nothing is evaluated here: values, limits, verdicts and tolerance use come from the stored snapshot and
the program's measurement views. Colours follow the numeric result, the verification state and the
verdict as separate things; closeness to a limit never becomes an acceptance level. Unknown values are
left empty or named, never written as zero.
"""

from __future__ import annotations

from collections import Counter
from copy import copy
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.marker import DataPoint
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.formatting.rule import DataBarRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.table import Table, TableStyleInfo

from gearinspect.ai import findings
from gearinspect.app import measurement_view as mv
from gearinspect.app import tolerance_analysis, verdict_layers
from gearinspect.domain import notation
from gearinspect.domain.models import AnalysisRun, Correction, RequirementReview
from gearinspect.domain.quantities import Quantity, decimal_to_str
from gearinspect.domain.serialization import to_jsonable
from gearinspect.localization import Translator, unit_numbers
from gearinspect.rules.definition import INPUTS

NAVY, BLUE, TEAL, PURPLE, WHITE = "0B1F3A", "1559B7", "0F766E", "6D28D9", "FFFFFF"
LIGHT, MUTED, INK = "F4F6F9", "5B6775", "17212F"
TONES = {  # (fill, text)
    "ok": ("DCF2E3", "14532D"), "danger": ("F8DADA", "8B1D1D"), "warning": ("FCEBCB", "8A4B08"),
    "muted": ("E8EBEF", "4B5563"), "accent": ("DBEAFE", "1E3A8A"), "ai": ("EDE4FB", "4C1D95"),
}
VERDICT_TONE = {"OK": "ok", "NOK": "danger", "REVIEW_REQUIRED": "warning", "INSUFFICIENT_DATA": "warning",
                "UNSUPPORTED": "muted", "UNKNOWN": "muted", "PENDING": "muted", "NOT_APPLICABLE": "muted"}
NUMERIC_TONES = {mv.WITHIN: "ok", mv.OUTSIDE: "danger", mv.NO_LIMIT: "muted", mv.NOT_READ: "muted",
                 mv.NOT_COMPARABLE: "muted"}
FINAL_TONES = {"SUITABLE": "ok", "NOT_SUITABLE": "danger", "REVIEW": "warning", "INSUFFICIENT": "warning"}
GROUP_BANDS = ("DBEAFE", "CCFBF1", "EDE4FB", "FEF3C7", "E0E7FF", "E8EBEF")
COLUMNS = ("no", "group", "symbol", "name", "flank", "tooth", "value", "unit", "lower", "upper", "usage",
           "remaining", "numeric", "verification", "final")
WIDTHS = (6, 20, 11, 34, 9, 8, 11, 7, 11, 11, 14, 14, 20, 30, 18)
RULE = Side(style="thin", color="D9DEE5")


@dataclass
class ReportContext:
    """What the reading pages need besides the run itself."""

    views: list[mv.MeasurementView]
    brief: dict[str, list[str]] = field(default_factory=dict)  # the short assessment (program or stored)
    comment: Any = None  # the current stored comment of this version and language, or None
    part_name: str | None = None
    part_code: str | None = None
    exported_by: str = ""
    standard: Any = None  # the newest StandardCheck of this version, or None


def _raw(observation: Any) -> str:
    """The printed value with its unit; a value that was not read stays a dash, never zero."""
    return f"{observation.raw_value} {observation.raw_unit or ''}".strip() if observation.raw_value else "—"


def _clip(text: str) -> str:
    return text[:32000]


class _Sheet:
    """A worksheet with the report's look; every string goes through the formula-safe writer."""

    def __init__(self, ws: Any, widths: tuple[float, ...], tab: str, *, landscape: bool = True) -> None:
        self.ws = ws
        self._looks: dict[tuple, Any] = {}
        ws.sheet_view.showGridLines = False
        ws.sheet_properties.tabColor = tab
        for i, width in enumerate(widths):
            ws.column_dimensions[chr(65 + i)].width = width
        self.columns = len(widths)
        ws.page_setup.orientation = "landscape" if landscape else "portrait"
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_margins.left = ws.page_margins.right = 0.35
        ws.page_margins.top = ws.page_margins.bottom = 0.45
        ws.print_options.horizontalCentered = True

    def cell(self, row: int, col: int, value: Any, *, size: float = 10, bold: bool = False, colour: str = INK,
             fill: str | None = None, wrap: bool = False, align: str = "left", number: str | None = None,
             border: bool = False, span: int = 1) -> Any:
        from .excel import _put

        _put(self.ws, row, col, _clip(value) if isinstance(value, str) else value)
        cell = self.ws.cell(row=row, column=col)
        # the same few looks repeat over thousands of cells: each is built once and copied (openpyxl
        # compares whole style objects on every assignment, which made large reports slow)
        # The "this is text, not a formula" mark set by _put is part of the look: a copy must never drop it.
        literal = bool(cell._style and cell._style.quotePrefix)  # noqa: SLF001
        look = (size, bold, colour, fill, wrap, align, number, border, literal)
        if look not in self._looks:
            cell.font = Font(size=size, bold=bold, color=colour)
            cell.alignment = Alignment(horizontal=align, vertical="center", wrap_text=wrap)
            if number:
                cell.number_format = number
            self._frame(cell, fill, border)
            self._looks[look] = copy(cell._style)  # noqa: SLF001 - no public way to copy a cell's look
        else:
            if number is None:  # the value's own format (a date) is kept
                number_id = cell._style.numFmtId if cell._style else 0  # noqa: SLF001
                cell._style = copy(self._looks[look])  # noqa: SLF001
                cell._style.numFmtId = number_id  # noqa: SLF001
            else:
                cell._style = copy(self._looks[look])  # noqa: SLF001
        for c in range(col + 1, col + span):
            self._frame(self.ws.cell(row=row, column=c), fill, border)
        if span > 1:
            self.ws.merge_cells(start_row=row, start_column=col, end_row=row, end_column=col + span - 1)
        return cell

    @staticmethod
    def _frame(target: Any, fill: str | None, border: bool) -> None:
        if fill:
            target.fill = PatternFill("solid", fgColor=fill)
        if border:
            target.border = Border(bottom=RULE)

    def height(self, row: int, points: float) -> None:
        self.ws.row_dimensions[row].height = points

    def title(self, text: str, subtitle: str, colour: str = NAVY) -> int:
        self.cell(1, 1, text, size=18, bold=True, colour=WHITE, fill=colour, span=self.columns)
        self.height(1, 34)
        self.cell(2, 1, subtitle, size=10, colour=WHITE, fill=colour, span=self.columns)
        self.height(2, 18)
        return 4

    def heading(self, row: int, text: str, colour: str = NAVY, col: int = 1, span: int | None = None) -> int:
        span = span or self.columns - col + 1
        self.cell(row, col, text, size=12, bold=True, colour=colour, span=span, border=True)
        self.height(row, 20)
        return row + 1

    def lines(self, row: int, lines: list[str], *, col: int = 1, span: int | None = None, bullet: bool = True,
              fill: str | None = None) -> int:
        """One wrapped row per line; the height follows the text length so nothing is cut."""
        span = span or self.columns - col + 1
        width = sum(self.ws.column_dimensions[chr(65 + c)].width for c in range(col - 1, col - 1 + span))
        for line in lines:
            text = ("• " if bullet else "") + line
            self.cell(row, col, text, wrap=True, span=span, fill=fill)
            self.height(row, 15 * max(1, -(-len(text) // max(1, int(width * 1.05)))) + 2)
            row += 1
        return row

    def table(self, row: int, headers: list[str], rows: list[list[Any]], *, col: int = 1,
              fill: str = NAVY) -> int:
        for j, head in enumerate(headers):
            self.cell(row, col + j, head, bold=True, colour=WHITE, fill=fill, wrap=True)
        row += 1
        for i, values in enumerate(rows):
            for j, value in enumerate(values):
                self.cell(row, col + j, value, wrap=True, fill=LIGHT if i % 2 else None, border=True,
                          number="0.0##" if isinstance(value, Decimal) else None)
            self.height(row, 16 if all(len(str(v or "")) < 34 for v in values) else 30)
            row += 1
        return row


def _um(value: Decimal | None, unit: str | None) -> tuple[Decimal | None, str]:
    """Lengths in µm (as printed on the reports); other units unchanged. Unknown stays unknown."""
    if value is None:
        return None, "µm" if unit == "mm" else (unit or "")
    if unit == "mm":
        return (Quantity(value, "mm").to("µm").normalize() + 0), "µm"
    return value, unit or ""


def _bound_side(view: mv.MeasurementView, side: str) -> Decimal | None:
    q = (view.bound or {}).get(side)
    return _um(Decimal(str(q["value"])), q["unit"])[0] if q else None


def _state_text(view: mv.MeasurementView, t: Translator) -> str:
    return ", ".join(t.t("data." + d) for d in view.data) or "—"


def _sorted(views: list[mv.MeasurementView]) -> list[mv.MeasurementView]:
    return sorted(views, key=lambda v: (notation.sort_key(v.parameter_id), v.tooth is None, v.tooth or 0, v.flank))


def _where(row: tolerance_analysis.Row, t: Translator) -> str:
    return findings.where({"parameter": row.parameter_id, "flank": row.flank, "tooth": row.tooth}, t)


def _decisions(run: AnalysisRun, t: Translator) -> list[tuple[str, str, str]]:
    layers = verdict_layers.layers(to_jsonable(run))
    drawing = layers.drawing.verdict if layers.drawing is not None else None
    device, human = run.device_verdict.value, run.human_disposition.value

    def layer(code: str) -> str:
        return t.t("layer.verdict." + code) if t.has("layer.verdict." + code) else t.t("verdict." + code)

    return [
        (t.t("card.device.title"), t.t("device." + device), VERDICT_TONE.get(device, "muted")),
        (t.t("card.program.title"), layer(layers.report.verdict), VERDICT_TONE.get(layers.report.verdict, "muted")),
        (t.t("card.drawing.title"), layer(drawing) if drawing else t.t("card.drawing.value_none"),
         VERDICT_TONE.get(drawing or "", "muted")),
        (t.t("card.human.title"), t.t("disposition." + human), VERDICT_TONE.get(human, "muted")),
    ]


def _summary_sheet(s: _Sheet, run: AnalysisRun, t: Translator, ctx: ReportContext, document: Any) -> None:
    info = run.report_info
    part = ctx.part_code or (info.part_number_raw if info else None)
    row = s.title(f"GearInspect AI — {t.t('report.title')}",
                  " · ".join(x for x in (part, ctx.part_name, document.original_name,
                                         t.t("history.synthetic") if run.is_synthetic else "") if x))
    unknown = t.t("report.unknown")
    device = mv.device_info(to_jsonable(run))
    brand = " ".join(x for x in (device.detected_vendor or device.selected_brand, device.detected_model) if x)
    pairs = [("report.part_code", part or unknown), ("report.part_name", ctx.part_name or unknown),
             ("report.device", brand or unknown),
             ("report.analysis_date", run.created_at.strftime("%Y-%m-%d %H:%M UTC")),
             ("report.exported_by", ctx.exported_by or unknown), ("report.document", document.original_name or unknown)]
    for i, (key, value) in enumerate(pairs):
        r, c = row + i // 2, 1 + (i % 2) * 6
        s.cell(r, c, t.t(key), colour=MUTED, span=2)
        s.cell(r, c + 2, value, bold=True, span=4, wrap=True)
    row += 4

    summary = mv.summarise(ctx.views)
    read = sum(v.value is not None for v in ctx.views)
    kpis = [("report.kpi.total", summary.total, "accent"), ("overview.tile.within", summary.within, "ok"),
            ("overview.tile.outside", summary.outside, "danger" if summary.outside else "muted"),
            ("report.kpi.not_comparable", summary.not_comparable, "muted"),
            ("overview.tile.pending", summary.pending, "warning" if summary.pending else "muted"),
            ("overview.tile.coverage", f"{read}/{summary.total}", "accent" if read == summary.total else "warning")]
    for i, (key, value, tone) in enumerate(kpis):
        fill, text = TONES[tone]
        s.cell(row, 1 + i * 2, value, size=20, bold=True, colour=text, fill=fill, align="center", span=2)
        s.cell(row + 1, 1 + i * 2, t.t(key), size=9, colour=text, fill=fill, align="center", span=2, wrap=True)
    s.height(row, 30)
    s.height(row + 1, 26)
    row += 3

    for i, (title, value, tone) in enumerate(_decisions(run, t)):
        fill, text = TONES[tone]
        s.cell(row, 1 + i * 3, title, size=9, colour=MUTED, fill=LIGHT, align="center", span=3)
        s.cell(row + 1, 1 + i * 3, value, size=12, bold=True, colour=text, fill=fill, align="center", span=3, wrap=True)
    s.height(row + 1, 26)
    row += 3

    analysis = tolerance_analysis.analyse(ctx.views)
    top = [r for r in analysis.ranking if r.usage_pct is not None][:5]
    top_row = s.heading(row, t.t("overview.chart.top"), span=7)
    s.cell(top_row, 1, t.t("report.col.measurement"), bold=True, colour=WHITE, fill=NAVY, span=4)
    s.cell(top_row, 5, t.t("report.col.usage"), bold=True, colour=WHITE, fill=NAVY, span=2)
    s.cell(top_row, 7, t.t("report.col.numeric"), bold=True, colour=WHITE, fill=NAVY)
    for i, r in enumerate(top, start=1):
        fill, text = TONES[NUMERIC_TONES.get(r.numeric, "muted")]
        s.cell(top_row + i, 1, _where(r, t), span=4, border=True)
        s.cell(top_row + i, 5, r.usage_pct, number='0"%"', span=2, border=True)
        s.cell(top_row + i, 7, t.t("numeric." + r.numeric), colour=text, fill=fill, wrap=True)
        s.height(top_row + i, 24)
    if top:
        s.ws.conditional_formatting.add(
            f"E{top_row + 1}:E{top_row + len(top)}",
            DataBarRule(start_type="num", start_value=0, end_type="num",
                        end_value=max(100, max(r.usage_pct or 0 for r in top)), color="3B82F6", showValue=True))

    # the numeric comparison as a chart: its classes exclude each other (verification is not one of them)
    s.heading(row, t.t("report.chart.numeric"), col=8)
    data_row = 60  # off the printed area
    for i, (key, number) in enumerate((("overview.tile.within", summary.within),
                                       ("overview.tile.outside", summary.outside),
                                       ("report.kpi.not_comparable", summary.not_comparable))):
        s.cell(data_row + i, 14, t.t(key), colour=MUTED)
        s.cell(data_row + i, 15, number, colour=MUTED)
    chart = BarChart()
    chart.add_data(Reference(s.ws, min_col=15, min_row=data_row, max_row=data_row + 2), titles_from_data=False)
    chart.set_categories(Reference(s.ws, min_col=14, min_row=data_row, max_row=data_row + 2))
    chart.legend = None
    chart.width, chart.height = 9.6, 4.6
    chart.y_axis.delete = True  # the counts stand on the bars; an axis would show half measurements
    chart.y_axis.scaling.min = 0
    chart.x_axis.delete = False
    chart.y_axis.majorGridlines = None
    for i, colour in enumerate(("2E7D4F", "B3261E", "8A94A0")):  # within, outside, not comparable
        chart.series[0].dPt.append(DataPoint(idx=i, spPr=GraphicalProperties(solidFill=colour)))
    chart.dataLabels = DataLabelList()
    chart.dataLabels.showVal = True
    for name in ("showSerName", "showCatName", "showLegendKey", "showPercent"):
        setattr(chart.dataLabels, name, False)
    s.ws.add_chart(chart, f"H{row + 1}")
    row = max(top_row + len(top) + 2, row + 11)

    row = s.heading(row, t.t("overview.assessment"), PURPLE)
    brief = ctx.brief
    lines = [" ".join(brief.get("brief_general", []))] if brief.get("brief_general") else []
    lines += ["• " + x for x in brief.get("brief_critical", [])]
    if brief.get("brief_checks"):
        lines.append(t.t("overview.checks") + ": " + " ".join(brief["brief_checks"]))
    lines += brief.get("brief_missing", [])
    row = s.lines(row, [unit_numbers(x, t.language) for x in lines] or [t.t("overview.no_assessment")], bullet=False,
                  fill="F6F1FD")
    s.cell(row, 1, t.t("app.decision_support"), size=8, colour=MUTED, span=s.columns, wrap=True)
    s.ws.print_area = f"A1:L{row}"
    s.ws.page_setup.fitToHeight = 1


def _measurement_sheet(s: _Sheet, t: Translator, ctx: ReportContext) -> None:
    from .excel import _SUBSCRIPT, CellRichText, TextBlock

    headers = [t.t("report.col." + c) for c in COLUMNS]
    for j, head in enumerate(headers, start=1):
        s.cell(1, j, head, bold=True, colour=WHITE, fill=NAVY, wrap=True, align="center")
    s.height(1, 30)
    groups: list[str] = []
    for i, v in enumerate(_sorted(ctx.views), start=1):
        r = i + 1
        view = notation.view(v.parameter_id)
        group = t.t("param.group." + view.group.value)
        if group not in groups:
            groups.append(group)
        value, unit = _um(v.value, v.unit)
        remaining = _um(v.remaining, v.unit)[0] if v.numeric == mv.WITHIN else None
        exceeded = _um(v.exceeded, v.unit)[0]
        values = (i, group, view.symbol, view.name(t.language) or t.t("param.unknown"),
                  t.t("flank." + v.flank) if v.flank != "UNKNOWN" else t.t("report.unknown_short"), v.tooth, value, unit,
                  _bound_side(v, "lower"), _bound_side(v, "upper"), v.usage_pct,
                  remaining if remaining is not None else (-exceeded if exceeded is not None else None),
                  t.t("numeric." + v.numeric), _state_text(v, t), t.t("final." + v.final))
        for j, cell_value in enumerate(values, start=1):
            number = "0.0##" if isinstance(cell_value, Decimal) else ('0"%"' if j == 11 else None)
            s.cell(r, j, cell_value, border=True, number=number, wrap=j in (4, 14))
        if any(sub for _, sub in view.segments):  # real subscripts in the symbol
            s.ws.cell(row=r, column=3).value = CellRichText(
                *[TextBlock(_SUBSCRIPT, text) if sub else text for text, sub in view.segments])
        s.ws.cell(row=r, column=2).fill = PatternFill("solid", fgColor=GROUP_BANDS[groups.index(group) % len(GROUP_BANDS)])
        for column, tone in ((13, NUMERIC_TONES.get(v.numeric, "muted")), (15, FINAL_TONES.get(v.final, "muted")),
                             (14, "warning" if v.pending else None)):
            if tone:
                fill, text = TONES[tone]
                s.ws.cell(row=r, column=column).fill = PatternFill("solid", fgColor=fill)
                s.ws.cell(row=r, column=column).font = Font(size=10, color=text)
    last = len(ctx.views) + 1
    if ctx.views:
        table = Table(displayName="Measurements", ref=f"A1:O{last}")
        table.tableStyleInfo = TableStyleInfo(name="TableStyleLight1", showRowStripes=False)
        s.ws.add_table(table)  # filters on every column
        s.ws.conditional_formatting.add(
            f"K2:K{last}", DataBarRule(start_type="num", start_value=0, end_type="num", end_value=100,
                                       color="3B82F6", showValue=True))
    s.ws.freeze_panes = "E2"
    s.ws.print_title_rows = "1:1"


def _program_sheet(s: _Sheet, run: AnalysisRun, t: Translator, ctx: ReportContext) -> None:
    row = s.title(t.t("report.sheet.program"), t.t("report.program_note"), TEAL)
    analysis = tolerance_analysis.analyse(ctx.views)
    summary = mv.summarise(ctx.views)
    row = s.heading(row, t.t("report.overall"), TEAL)
    sv = run.scoped_verdict
    lines = [f"{t.t('card.program.title')}: {t.t('verdict.' + sv.verdict.value)}",
             t.t("report.counts", total=summary.total, within=summary.within, outside=summary.outside,
                 other=summary.not_comparable, pending=summary.pending)]
    row = s.lines(row, lines, bullet=False) + 1

    def rows_of(items: list[tolerance_analysis.Row]) -> list[list[Any]]:
        return [[_where(r, t), "", "", r.value_um, r.limit_text, r.usage_pct, t.t("numeric." + r.numeric)]
                for r in items]

    heads = [t.t("report.col.measurement"), "", "", t.t("report.col.value"), t.t("report.col.limits"),
             t.t("report.col.usage"), t.t("report.col.numeric")]

    def block(row: int, title: str, items: list[tolerance_analysis.Row]) -> int:
        row = s.heading(row, title, TEAL)
        first = row
        row = s.table(row, heads, rows_of(items), fill=TEAL)
        for r in range(first, row):
            s.ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
        return row + 1

    if analysis.outside_rows:
        row = block(row, t.t("report.outside"), list(analysis.outside_rows))
    closest = [r for r in analysis.ranking if r.usage_pct is not None and r.numeric == mv.WITHIN][:5]
    if closest:
        row = block(row, t.t("report.closest"), closest)

    missing = [v for v in _sorted(ctx.views) if not v.comparable or v.pending or mv.TOOTH_MISSING in v.data]
    if missing:
        row = s.heading(row, t.t("report.missing"), TEAL)
        first = row
        body = []
        for v in missing:
            where = findings.where({"parameter": v.parameter_id, "flank": v.flank, "tooth": v.tooth}, t)
            body.append([where, "", "", t.t("numeric." + v.numeric), _state_text(v, t), "", ""])
        row = s.table(row, [t.t("report.col.measurement"), "", "", t.t("report.col.numeric"),
                            t.t("report.col.verification"), "", ""], body, fill=TEAL)
        for r in range(first, row):
            s.ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
            s.ws.merge_cells(start_row=r, start_column=5, end_row=r, end_column=7)
        row += 1
    if analysis.by_group:
        row = s.heading(row, t.t("report.by_group"), TEAL)
        row = s.table(row, [t.t("report.col.group"), t.t("report.col.count"), t.t("report.col.max_usage"),
                            t.t("report.col.mean_usage"), t.t("overview.tile.outside")],
                      [[t.t("param.group." + g.key), g.count, g.max_usage, g.mean_usage, g.outside]
                       for g in analysis.by_group], fill=TEAL) + 1
    flanks = [f for f in analysis.flanks if f.left or f.right]
    if flanks:
        row = s.heading(row, t.t("report.flanks"), TEAL)
        row = s.table(row, [t.t("report.col.symbol"), t.t("report.col.left_max"), t.t("report.col.right_max")],
                      [[notation.view(f.parameter_id).symbol, f.left.max_usage if f.left else None,
                        f.right.max_usage if f.right else None] for f in flanks], fill=TEAL) + 1
    reasons = Counter(c.value for r in run.results for c in r.reason_codes)
    if reasons:
        row = s.heading(row, t.t("report.reasons"), TEAL)
        row = s.lines(row, [f"{t.t('reason.' + code)} ({count})" for code, count in reasons.most_common()])
    s.ws.print_area = f"A1:G{row}"


def _ai_sheet(s: _Sheet, t: Translator, ctx: ReportContext) -> None:
    c = ctx.comment
    model = c is not None and c.from_model
    row = s.title(t.t("report.sheet.ai"), t.t("report.ai_note"), PURPLE)
    if c is None:
        row = s.lines(row, [t.t("report.ai_not_ready")], bullet=False, fill=TONES["ai"][0]) + 1
    else:
        row = s.lines(row, [t.t("report.ai_model", model=c.model or "—", when=c.created_at[:16].replace("T", " "))
                            if model else t.t("report.ai_program", when=c.created_at[:16].replace("T", " "))],
                      bullet=False, fill=TONES["ai"][0])
        provider = c.settings.get("provider") if model and isinstance(c.settings, dict) else None
        row = s.lines(row, [t.t("report.ai_version", run=str(c.run_id)[:8], prompt=c.prompt_version,
                                program=c.program_version)
                            + (" · " + t.t("report.ai_server", name=provider) if provider else "")], bullet=False) + 1
    sections = dict(c.sections) if c is not None else {}
    brief = ctx.brief if c is not None else {}
    parts = [
        ("report.ai.general", list(brief.get("brief_general", [])) + list(sections.get("answer", ()))),
        ("overview.critical", list(brief.get("brief_critical", []))),
        ("report.ai.comparison", list(sections.get("assessment", ()))),
        ("overview.checks", list(brief.get("brief_checks", [])) + list(sections.get("checks", ()))),
        ("report.ai.causes", list(sections.get("hypotheses", ())) or list(sections.get("uncertainties", ()))),
        ("report.ai.missing", list(sections.get("missing", ()))),
        ("report.ai.from_sources", list(sections.get("knowledge_ai", ()))),
        ("report.ai.sources", [x.get("label", "") for x in (c.sources if c is not None else ())
                               if x.get("label") and x.get("kind") != "LIBRARY"]),
    ]
    for key, lines in parts:
        lines = list(dict.fromkeys(x for x in lines if x))
        if lines:
            row = s.heading(row, t.t(key), PURPLE)
            row = s.lines(row, [unit_numbers(x, t.language) for x in lines]) + 1
    library = [x for x in (c.sources if c is not None else ()) if x.get("kind") == "LIBRARY"]
    if library:  # 06C: where the knowledge came from; the documents themselves are never copied
        row = s.heading(row, t.t("report.ai.library"), PURPLE)
        row = s.table(row, [t.t("report.col.source"), t.t("report.col.source_name"), t.t("report.col.edition"),
                            t.t("report.col.page"), t.t("report.col.clause"), t.t("report.col.parameter")],
                      [[x.get("id"), x.get("title"), x.get("edition") or t.t("kb.edition_unknown"), x.get("page"),
                        x.get("clause") or "—", x.get("parameter") or "—"] for x in library], fill=PURPLE) + 1
    s.ws.print_area = f"A1:H{row}"


def _drawing_sheet(s: _Sheet, run: AnalysisRun, t: Translator, ctx: ReportContext) -> None:
    d = run.drawing
    assert d is not None
    row = s.title(t.t("report.sheet.drawing"), t.t("card.drawing.note"), BLUE)
    row = s.lines(row, [f"{t.t('card.drawing.title')}: {t.t('verdict.' + d.scoped_verdict.verdict.value)}"]
                  + [t.t("reason." + c.value) for c in d.scoped_verdict.reason_codes], bullet=False) + 1
    obs = {o.id: o for o in run.observations}
    report_limits = {(r.observation_id): r.evaluated_bound for r in run.results}

    def limits(bound: Any) -> str:
        if bound is None:
            return "—"
        lo, hi = (bound.lower, bound.upper)

        def one(q: Any) -> str:
            return "—" if q is None else decimal_to_str(_um(q.value, q.unit)[0]).replace("-0E", "0E")
        return f"{one(lo)} … {one(hi)}"

    body = []
    for r in d.results:
        o = obs[r.observation_id]
        value = r.normalized_value
        own, drawing = limits(report_limits.get(o.id)), limits(r.evaluated_bound)
        body.append([
            findings.where({"parameter": o.parameter_id, "flank": o.flank.value, "tooth": o.tooth}, t),
            _um(value.value, value.unit)[0] if value else None, drawing, own,
            t.t("report.differs") if own != drawing else t.t("report.same"), t.t("verdict." + r.verdict.value),
            "; ".join(t.t("reason." + c.value) for c in r.reason_codes)])
    missing = [[notation.view(q.parameter_id).symbol, None, limits(q.limits) if hasattr(q, "limits") else "—", "—",
                "—", t.t("verdict.INSUFFICIENT_DATA"), t.t("reason.MISSING_MEASUREMENT")]
               for q in d.requirements if q.key in d.missing_requirements]
    if not body + missing:  # a drawing without evaluated requirements: what was read, no empty table
        row = _gear_data(s, row, d.drawing, t)
        s.ws.print_area = f"A1:G{row}"
        return
    first = row
    row = s.table(row, [t.t("report.col.measurement"), t.t("report.col.value"), t.t("report.col.drawing_limits"),
                        t.t("report.col.report_limits"), t.t("report.col.difference"),
                        t.t("report.col.drawing_verdict"), t.t("report.col.reasons")], body + missing, fill=BLUE)
    for r, values in enumerate(body + missing, start=first + 1):
        verdict = next((k for k in VERDICT_TONE if t.has("verdict." + k) and t.t("verdict." + k) == values[5]), None)
        if verdict:
            fill, text = TONES[VERDICT_TONE[verdict]]
            s.ws.cell(row=r, column=6).fill = PatternFill("solid", fgColor=fill)
            s.ws.cell(row=r, column=6).font = Font(size=10, color=text)
    s.ws.freeze_panes = f"B{first + 1}"
    row = _gear_data(s, row + 1, d.drawing, t)
    s.ws.print_area = f"A1:G{row}"


def _gear_data(s: _Sheet, row: int, info: Any, t: Translator) -> int:
    """Gear data read from the drawing, each with whether a person verified it."""
    from .excel import gear_info_rows

    rows = gear_info_rows(info, t)
    if not rows:
        return row
    row = s.heading(row, t.t("report.gear_data"), "2563EB")
    units = {"deg": "°", "1": ""}
    for name, value, unit, state in ((r[3] + (f" ({r[5]})" if r[5] else ""), r[7], r[8], r[14]) for r in rows):
        s.cell(row, 1, name, colour=MUTED, span=2)
        text = number(str(value), t) if unit else str(value)  # words and codes stay as printed
        s.cell(row, 3, f"{text} {units.get(unit, unit)}".strip() or "—", span=2, wrap=True)
        s.cell(row, 5, t.t("state." + state), span=2)
        row += 1
    return row + 1


def _standard_sheet(s: _Sheet, t: Translator, ctx: ReportContext) -> None:
    """The independent calculation by an approved rule; without one, the page says that none was made."""
    c = ctx.standard
    row = s.title(t.t("report.sheet.standard"), t.t("report.standard_note"), "B45309")
    if c is None:
        row = s.lines(row, [t.t("report.standard_none"), t.t("report.standard_none_why")], bullet=False)
        s.ws.print_area = f"A1:J{row}"
        return
    fill, colour = TONES[VERDICT_TONE.get(c.verdict, "muted")]
    s.cell(row, 1, t.t("verdict." + c.verdict), size=13, bold=True, fill=fill, colour=colour, span=3)
    s.height(row, 24)
    row = s.heading(row + 2, t.t("report.standard_basis"))
    facts = [(t.t("xlsx.standard"), c.rule_label), (t.t("standard.rule"), f"{c.rule_id} {c.rule_version}"),
             (t.t("standard.grade"), str(c.grade)), (t.t("standard.gear_type"), t.t("gear_type." + c.gear_type))]
    units = {"mm": "mm", "deg": "°", "1": ""}
    facts += [(t.t("stdrule.input." + k), f"{number(v, t)} {units[INPUTS[k]]}".strip()) for k, v in c.inputs.items()]
    facts += [(t.t("report.standard_by"), f"{c.author} · {c.created_at[:16].replace('T', ' ')}")]
    for key, value in facts:
        s.cell(row, 1, key, colour=MUTED, span=3)
        s.cell(row, 4, value, span=7, wrap=True)
        row += 1
    if c.synthetic:
        row = s.lines(row, [t.t("drawing.grade_synthetic")], bullet=False, fill=TONES["warning"][0])
    if c.missing:
        row = s.lines(row, [t.t("standard.missing", parameters=", ".join(notation.view(p).symbol for p in c.missing))],
                      bullet=False)
    row += 1
    rows = sorted(c.rows, key=lambda r: (notation.sort_key(r.parameter_id), r.tooth or 0, r.flank))

    def dec(value: str | None) -> Decimal | None:
        return None if value is None else Decimal(value)

    first = row
    row = s.table(row, [t.t("standard.col." + k) for k in (
        "parameter", "flank", "tooth", "value", "calculated", "printed", "difference", "verdict", "report", "grade")],
        [[notation.view(r.parameter_id).symbol + (" (±)" if r.signed else ""), t.t("flank." + r.flank), r.tooth,
          dec(r.value_um), dec(r.tolerance_um), dec(r.report_tolerance_um), dec(r.difference_um),
          t.t("verdict." + r.verdict), t.t("verdict." + r.report_verdict), r.grade] for r in rows], fill="B45309")
    for n, r in enumerate(rows, start=first + 1):
        for col, verdict in ((8, r.verdict), (9, r.report_verdict)):
            fill, colour = TONES[VERDICT_TONE.get(verdict, "muted")]
            s.ws.cell(row=n, column=col).fill = PatternFill("solid", fgColor=fill)
            s.ws.cell(row=n, column=col).font = Font(size=10, color=colour)
    s.ws.freeze_panes = f"B{first + 1}"
    s.ws.print_title_rows = f"{first}:{first}"
    s.ws.print_area = f"A1:J{row}"


def number(value: str, t: Translator) -> str:
    return value.replace(".", ",") if t.language == "tr" else value


def _records_sheet(s: _Sheet, run: AnalysisRun, t: Translator, ctx: ReportContext, document: Any,
                   corrections: list[Correction], reviews: list[RequirementReview]) -> None:
    row = s.title(t.t("report.sheet.records"), t.t("report.records_note"), NAVY)
    row = s.heading(row, t.t("report.changes"))
    body = [[c.created_at.strftime("%Y-%m-%d %H:%M"), t.t("xlsx.correction." + c.kind.value),
             notation.view(c.old_observation.parameter_id).symbol,
             _raw(c.old_observation), _raw(c.new_observation),
             c.author, c.reason] for c in corrections]
    body += [[r.created_at.strftime("%Y-%m-%d %H:%M"), t.t("xlsx.requirement_confirmation"),
              notation.view(r.requirement.parameter_id).symbol, "", t.t("state.HUMAN_VERIFIED"), r.author, r.reason]
             for r in reviews]
    if body:
        row = s.table(row, [t.t("xlsx.date"), t.t("xlsx.col.kind"), t.t("report.col.symbol"), t.t("xlsx.col.old"),
                            t.t("xlsx.col.new"), t.t("xlsx.col.author"), t.t("xlsx.col.reason")], body) + 1
    else:
        row = s.lines(row, [t.t("history.none")], bullet=False) + 1
    info = run.report_info
    na = t.t("xlsx.not_available")
    row = s.heading(row, t.t("report.trace"))
    for key, value in ((t.t("xlsx.run_id"), str(run.id)),
                       (t.t("xlsx.parent_run"), str(run.parent_run_id) if run.parent_run_id else t.t("history.none")),
                       (t.t("xlsx.document"), document.original_name or na), ("SHA-256", document.sha256 or na),
                       (t.t("xlsx.reader"), f"{info.adapter_id} {info.adapter_version}" if info else na),
                       (t.t("xlsx.engine"), run.engine_version),
                       (t.t("xlsx.policy"), f"{run.policy.id} v{run.policy.version}"),
                       (t.t("xlsx.coverage"), t.t("xlsx.yes") if run.coverage.coverage_verified else t.t("xlsx.no"))):
        s.cell(row, 1, key, colour=MUTED, span=2)
        s.cell(row, 3, value, span=5, wrap=True)
        row += 1
    s.lines(row + 1, [t.t("report.technical_hidden"), t.t("xlsx.self_reported")], bullet=False)


def add_report_sheets(wb: Workbook, run: AnalysisRun, t: Translator, ctx: ReportContext, *, document: Any,
                      corrections: list[Correction], reviews: list[RequirementReview]) -> None:
    """Put the reading pages in front of the technical sheets and hide the technical ones."""
    technical = list(wb.worksheets)

    def new(key: str, widths: tuple[float, ...], tab: str, **kwargs: Any) -> _Sheet:
        return _Sheet(wb.create_sheet(t.t("report.sheet." + key)[:31]), widths, tab, **kwargs)

    pages = []
    s = new("summary", (13,) * 12, NAVY)
    pages.append(s.ws)
    _summary_sheet(s, run, t, ctx, document)
    s = new("measurements", WIDTHS, BLUE)
    pages.append(s.ws)
    _measurement_sheet(s, t, ctx)
    s = new("program", (16, 16, 16, 14, 18, 14, 22), TEAL)
    pages.append(s.ws)
    _program_sheet(s, run, t, ctx)
    s = new("ai", (15,) * 8, PURPLE, landscape=False)
    pages.append(s.ws)
    _ai_sheet(s, t, ctx)
    if run.drawing is not None:
        s = new("drawing", (30, 12, 20, 20, 14, 20, 34), "2563EB")
        pages.append(s.ws)
        _drawing_sheet(s, run, t, ctx)
    s = new("standard", (14, 10, 8, 12, 15, 15, 14, 20, 20, 12), "B45309")
    pages.append(s.ws)
    _standard_sheet(s, t, ctx)
    s = new("records", (17, 22, 12, 14, 14, 18, 34), "475569")
    pages.append(s.ws)
    _records_sheet(s, run, t, ctx, document, corrections, reviews)
    for ws in technical:
        ws.sheet_state = "hidden"
    wb._sheets = pages + technical  # noqa: SLF001 - openpyxl has no public reorder of all sheets
    wb.active = 0
    for ws in technical:
        ws.sheet_view.tabSelected = False
