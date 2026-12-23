"""05J: part card tab "Statistics" - explicit cohort, counts with denominators, NOK by parameter and
one parameter's trend (QPainter). Figures come from `analytics.statistics`; nothing is computed here."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QSplitter,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from gearinspect.analytics.statistics import (
    ALL,
    REAL,
    SYNTHETIC,
    UNKNOWN_REVISION,
    Cohort,
    PartStatistics,
    ReportRecord,
    Trend,
    default_cohort,
    part_statistics,
    trend,
)
from gearinspect.app.services import AnalysisService
from gearinspect.localization import Translator

from . import param_display
from .common import item
from .theme import tokens

COLUMNS = ("stats.col.parameter", "stats.col.reports", "stats.col.evaluated", "stats.col.nok",
           "stats.col.unresolved", "stats.col.rows")
# Flank series: colour AND marker shape differ (never colour alone)
SERIES = {"LEFT": ("chart_left", "circle"), "RIGHT": ("chart_right", "square")}  # theme token, shape
OTHER_SERIES = ("chart_other", "triangle")


def _series(flank: str) -> tuple[str, str]:
    role, shape = SERIES.get(flank, OTHER_SERIES)
    return getattr(tokens(), role), shape


def _counts(t: Any, family: str, counts: dict[str, int]) -> str:
    if not counts:
        return "—"
    return ", ".join(f"{t(family + k) if k else t('stats.none')} {n}" for k, n in
                     sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))


class TrendChart(QWidget):
    """Points per report (x: analysis-date order) and flank; report limits as short dashes; NOK ringed."""

    def __init__(self) -> None:
        super().__init__()
        self.trend: Trend | None = None
        self.message = ""
        self.legend: list[tuple[str, str, str]] = []  # (label, colour, shape)
        self.axis_text = ""
        self.setMinimumHeight(170)

    def show_trend(self, data: Trend | None, message: str, legend: list[tuple[str, str, str]], axis_text: str) -> None:
        self.trend, self.message, self.legend, self.axis_text = data, message, legend, axis_text
        self.update()

    def paintEvent(self, _event: Any) -> None:  # noqa: N802 (Qt name)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(tokens().surface))
        muted, text = QColor(tokens().text_muted), QColor(tokens().text)
        if self.trend is None or not self.trend.points:
            p.setPen(muted)
            p.drawText(self.rect().adjusted(12, 12, -12, -12), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                       self.message)
            p.end()
            return
        fm = p.fontMetrics()
        left, right, top, bottom = fm.horizontalAdvance("-0000.0") + 14, 12, fm.height() + 10, fm.height() * 3 + 8
        area = QRectF(left, top, max(10, self.width() - left - right), max(10, self.height() - top - bottom))
        pts = self.trend.points
        values = [pt.value for pt in pts] + [b for pt in pts for b in (pt.lower, pt.upper) if b is not None]
        lo, hi = min(values + [Decimal(0)]), max(values + [Decimal(0)])
        if lo == hi:
            lo, hi = lo - 1, hi + 1
        n = max(pt.order for pt in pts)
        span = hi - lo

        def x(order: int) -> float:
            return area.left() + (area.width() * (order - 0.5) / n)

        def y(v: Decimal) -> float:
            return area.bottom() - float((v - lo) / span) * area.height()

        # axes and grid: bottom, top and zero lines with their values
        p.setPen(QPen(QColor(tokens().border), 1))
        p.drawRect(area)
        for v in sorted({lo, hi, Decimal(0)}):
            yy = y(v)
            p.setPen(QPen(QColor(tokens().border), 1, Qt.PenStyle.DashLine if v == 0 else Qt.PenStyle.SolidLine))
            p.drawLine(QPointF(area.left(), yy), QPointF(area.right(), yy))
            p.setPen(muted)
            p.drawText(QRectF(0, yy - fm.height() / 2, left - 6, fm.height()),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{v.normalize():f}")
        step = max(1, n // 12)
        for order in range(1, n + 1, step):
            p.drawText(QRectF(x(order) - 20, area.bottom() + 2, 40, fm.height()), Qt.AlignmentFlag.AlignCenter,
                       str(order))
        p.drawText(QRectF(area.left(), area.bottom() + fm.height() + 2, area.width(), fm.height() * 2),
                   Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap, self.axis_text)
        # limits as short dashes at each point
        p.setPen(QPen(muted, 1.5))
        half = max(3.0, min(10.0, area.width() / n / 3))
        for pt in pts:
            for b in (pt.lower, pt.upper):
                if b is not None:
                    p.drawLine(QPointF(x(pt.order) - half, y(b)), QPointF(x(pt.order) + half, y(b)))
        # points
        for pt in pts:
            colour, shape = _series(pt.flank)
            c = QPointF(x(pt.order) + (-2 if pt.flank == "LEFT" else 2 if pt.flank == "RIGHT" else 0), y(pt.value))
            p.setPen(QPen(QColor(colour), 1))
            p.setBrush(QColor(colour))
            _marker(p, c, shape, 4)
            if pt.verdict == "NOK":
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(tokens().danger_text), 2))
                p.drawEllipse(c, 8, 8)
        # legend
        lx = area.left()
        p.setPen(text)
        for label, colour, shape in self.legend:
            p.setPen(QPen(QColor(colour), 1))
            p.setBrush(QColor(colour))
            _marker(p, QPointF(lx + 5, top / 2), shape, 4)
            p.setPen(text)
            p.drawText(QPointF(lx + 13, top / 2 + fm.ascent() / 2 - 1), label)
            lx += 13 + fm.horizontalAdvance(label) + 16
        p.end()


def _marker(p: QPainter, c: QPointF, shape: str, r: float) -> None:
    if shape == "circle":
        p.drawEllipse(c, r, r)
    elif shape == "square":
        p.drawRect(QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r))
    else:
        path = QPainterPath()
        path.moveTo(c.x(), c.y() - r - 1)
        path.lineTo(c.x() + r + 1, c.y() + r)
        path.lineTo(c.x() - r - 1, c.y() + r)
        path.closeSubpath()
        p.drawPath(path)


class StatisticsTab(QWidget):
    def __init__(self, tr: Translator, service: AnalysisService) -> None:
        super().__init__()
        self._tr = tr
        self._service = service
        self._part: str | None = None
        self._records: list[ReportRecord] = []
        self.stats: PartStatistics | None = None
        self.trend: Trend | None = None
        self.scope_note = QLabel()
        self.scope_note.setObjectName("muted")
        self.scope_note.setWordWrap(True)
        self.revision_label, self.data_label, self.vendor_label = QLabel(), QLabel(), QLabel()
        self.revision_combo, self.data_combo, self.vendor_combo = QComboBox(), QComboBox(), QComboBox()
        for combo in (self.revision_combo, self.data_combo, self.vendor_combo):
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
            combo.currentIndexChanged.connect(lambda _i: self.compute())
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.warnings = QLabel()
        self.warnings.setObjectName("warningBanner")
        self.warnings.setWordWrap(True)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self._symbols = param_display.SymbolDelegate(self)  # 05N: subscripts in the parameter column
        self.table.setItemDelegateForColumn(0, self._symbols)
        self.table.itemSelectionChanged.connect(self._on_parameter)
        self.chart = TrendChart()
        pick = QHBoxLayout()
        for w in (self.revision_label, self.revision_combo, self.data_label, self.data_combo, self.vendor_label,
                  self.vendor_combo):
            pick.addWidget(w)
        pick.addStretch(1)
        lower = QSplitter(Qt.Orientation.Horizontal)
        lower.addWidget(self.table)
        lower.addWidget(self.chart)
        lower.setSizes([380, 420])
        layout = QVBoxLayout(self)
        layout.addWidget(self.scope_note)
        layout.addLayout(pick)
        layout.addWidget(self.summary)
        layout.addWidget(self.warnings)
        layout.addWidget(lower, 1)
        self.retranslate()

    # -- data ---------------------------------------------------------------------------------
    def set_part(self, part_id: str | None) -> None:
        changed = part_id != self._part
        self._part = part_id
        self._records = self._service.part_statistics_records(part_id) if part_id else []
        self._fill_choices(reset=changed)
        self.compute()

    def cohort(self) -> Cohort:
        return Cohort(revision=self.revision_combo.currentData() or ALL, data=self.data_combo.currentData() or REAL,
                      vendor=ALL if self.vendor_combo.currentData() is None else self.vendor_combo.currentData())

    def set_cohort(self, cohort: Cohort) -> None:
        for combo, value in ((self.revision_combo, cohort.revision), (self.data_combo, cohort.data),
                             (self.vendor_combo, cohort.vendor)):
            combo.blockSignals(True)
            combo.setCurrentIndex(max(combo.findData(value), 0))
            combo.blockSignals(False)
        self.compute()

    def compute(self) -> PartStatistics | None:
        self.stats = part_statistics(self._records, self.cohort()) if self._part else None
        self._render()
        return self.stats

    def select_parameter(self, parameter_id: str) -> None:
        for row in range(self.table.rowCount()):
            if self.table.item(row, 0).data(Qt.ItemDataRole.UserRole) == parameter_id:
                self.table.selectRow(row)
                return

    def _fill_choices(self, *, reset: bool) -> None:
        t = self._tr.t
        current = None if reset else self.cohort()
        default = default_cohort(self._records)
        revisions = sorted({r.revision for r in self._records if r.revision is not None})
        vendors = sorted({r.vendor or "" for r in self._records})
        entries = (
            (self.revision_combo, [(t("stats.all_revisions"), ALL)] + [(rev, rev) for rev in revisions]
             + ([(t("parts.revision.unknown"), UNKNOWN_REVISION)] if any(r.revision is None for r in self._records)
                else []), current.revision if current else default.revision),
            (self.data_combo, [(t("history.real"), REAL), (t("history.synthetic"), SYNTHETIC)],
             current.data if current else default.data),
            (self.vendor_combo, [(t("stats.all_vendors"), ALL)] + [(v or t("filter.vendor_unknown"), v) for v in vendors],
             current.vendor if current else default.vendor),
        )
        for combo, options, value in entries:
            combo.blockSignals(True)
            combo.clear()
            for label, data in options:
                combo.addItem(label, data)
            combo.setCurrentIndex(max(combo.findData(value), 0))
            combo.blockSignals(False)

    def _on_parameter(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        pid = self.table.item(rows[0].row(), 0).data(Qt.ItemDataRole.UserRole) if rows else None
        self._render_trend(pid)

    # -- rendering ----------------------------------------------------------------------------
    def _render(self) -> None:
        t = self._tr.t
        s = self.stats
        selected = None
        rows = self.table.selectionModel().selectedRows()
        if rows:
            selected = self.table.item(rows[0].row(), 0).data(Qt.ItemDataRole.UserRole)
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        if s is None:
            self.summary.setText("")
            self.warnings.setVisible(False)
            self.table.blockSignals(False)
            self._render_trend(None)
            return
        n = s.reports
        outside = sum(s.outside.values())
        lines = [
            t("stats.denominator", n=n, outside=outside),
            t("stats.identity", documents=s.documents, identified=s.identified_reports, pieces=s.pieces,
              repeats=s.repeat_reports, unknown=s.unknown_identity + s.several_serials),
            t("stats.program", n=n, counts=_counts(t, "verdict.", s.program)),
            t("stats.device", n=n, counts=_counts(t, "device.", s.device)),
            t("stats.human", n=n, counts=_counts(t, "disposition.", s.human)),
            t("stats.drawing", n=n, counts=_counts(t, "verdict.", s.drawing)),
            t("stats.by_revision", counts=", ".join(
                f"{t('parts.revision.unknown') if k == UNKNOWN_REVISION else k} {v}"
                for k, v in sorted(s.by_revision.items())) or "—"),
        ]
        self.summary.setText("\n".join(lines))
        self.warnings.setText("\n".join("⚠ " + t("stats.warning." + w) for w in s.warnings))
        self.warnings.setVisible(bool(s.warnings))
        self.table.setRowCount(len(s.parameters))
        for i, ps in enumerate(s.parameters):
            self.table.setItem(i, 0, param_display.table_item(self._tr, ps.parameter_id, data=ps.parameter_id))
            cells = (f"{ps.reports} / {n}", f"{ps.evaluated} / {ps.reports}",
                     f"{ps.nok} / {ps.evaluated}", str(ps.unresolved), f"{ps.nok_rows} / {ps.rows}")
            for j, text in enumerate(cells, start=1):
                self.table.setItem(i, j, item(text))
        self.table.resizeColumnsToContents()
        self.table.blockSignals(False)
        if s.parameters:
            self.select_parameter(selected if selected in {p.parameter_id for p in s.parameters}
                                  else s.parameters[0].parameter_id)
        else:
            self._render_trend(None)

    def _render_trend(self, parameter_id: str | None) -> None:
        t = self._tr.t
        self.trend = trend(self.stats, parameter_id) if self.stats is not None and parameter_id else None
        if self.trend is None:
            self.chart.show_trend(None, t("stats.no_parameter"), [], "")
            return
        if self.trend.refused:
            self.chart.show_trend(None, t("stats.refused." + self.trend.refused), [], "")
            return
        flanks = sorted({pt.flank for pt in self.trend.points})
        legend = [(t("flank." + f), *_series(f)) for f in flanks]
        legend.append((t("stats.nok_marker"), tokens().danger_text, "circle"))
        self.chart.show_trend(self.trend, "", legend,
                              t("stats.axis", parameter=param_display.text(self._tr, self.trend.parameter_id),
                                unit=self.trend.unit))
        self.chart.setToolTip(t("stats.chart_tip"))

    def retranslate(self) -> None:
        t = self._tr.t
        self.scope_note.setText(t("stats.scope"))
        self.revision_label.setText(t("stats.revision"))
        self.data_label.setText(t("stats.data"))
        self.vendor_label.setText(t("stats.vendor"))
        self.table.setHorizontalHeaderLabels([t(k) for k in COLUMNS])
        if self._part:
            cohort = self.cohort()
            self._fill_choices(reset=False)
            self.set_cohort(cohort)
        else:
            self._render()
