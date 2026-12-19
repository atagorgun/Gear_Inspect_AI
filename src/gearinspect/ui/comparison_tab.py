"""05H: part card tab "Comparison" - one linked drawing against one linked report, no verdict."""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from gearinspect.app.services import AnalysisService
from gearinspect.domain.comparison import PairComparison
from gearinspect.localization import Translator
from gearinspect.persistence.parts_repository import PartRecordError

from .common import item

COLUMNS = ("compare.col.topic", "compare.col.item", "compare.col.flank", "compare.col.drawing",
           "compare.col.report", "compare.col.status", "compare.col.note")


class ComparisonTab(QWidget):
    def __init__(self, tr: Translator, service: AnalysisService) -> None:
        super().__init__()
        self._tr = tr
        self._service = service
        self._part: str | None = None
        self._drawings: list[tuple[str, str]] = []  # (document id, label)
        self._reports: list[tuple[str, str]] = []  # (run id, label)
        self.result: PairComparison | None = None
        self._error: str | None = None
        self.scope_note = QLabel()
        self.scope_note.setObjectName("muted")
        self.scope_note.setWordWrap(True)
        self.drawing_label, self.report_label = QLabel(), QLabel()
        self.drawing_combo = QComboBox()
        self.report_combo = QComboBox()
        for combo in (self.drawing_combo, self.report_combo):
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(14)
            combo.currentIndexChanged.connect(lambda _i: self.compare())
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        pick = QHBoxLayout()
        for w in (self.drawing_label, self.drawing_combo, self.report_label, self.report_combo):
            pick.addWidget(w)
        pick.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addWidget(self.scope_note)
        layout.addLayout(pick)
        layout.addWidget(self.summary)
        layout.addWidget(self.table, 1)
        self.retranslate()

    def set_part(self, part_id: str | None, drawings: list[tuple[str, str]], reports: list[tuple[str, str]]) -> None:
        """Choices: (document id, label) of the part's drawings with a reading, (run id, label) of its reports."""
        self._part, self._drawings, self._reports = part_id, drawings, reports
        for combo, entries in ((self.drawing_combo, drawings), (self.report_combo, reports)):
            current = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            for data, label in entries:
                combo.addItem(label, data)
            combo.setCurrentIndex(max(combo.findData(current), 0))
            combo.blockSignals(False)
        self.compare()

    def select(self, drawing_document_id: str, run_id: str) -> None:
        self.drawing_combo.blockSignals(True)
        self.drawing_combo.setCurrentIndex(max(self.drawing_combo.findData(drawing_document_id), 0))
        self.drawing_combo.blockSignals(False)
        self.report_combo.setCurrentIndex(max(self.report_combo.findData(run_id), 0))
        self.compare()

    def compare(self) -> PairComparison | None:
        self.result, self._error = None, None
        drawing, run = self.drawing_combo.currentData(), self.report_combo.currentData()
        if self._part and drawing and run:
            try:
                self.result = self._service.part_comparison(self._part, drawing, run)
            except PartRecordError as exc:
                self._error = exc.code
        self._render()
        return self.result

    def _render(self) -> None:
        t = self._tr.t
        if self.result is None:
            if self._error:
                self.summary.setText(t("parts.error." + self._error, detail=""))
            elif not self._drawings or not self._reports:
                self.summary.setText(t("compare.need_pair"))
            else:
                self.summary.setText("")
            self.table.setRowCount(0)
            return
        c = self.result.counts
        self.summary.setText(t("compare.summary", same=c.get("SAME", 0), different=c.get("DIFFERENT", 0),
                               not_comparable=c.get("NOT_COMPARABLE", 0), only_drawing=c.get("ONLY_DRAWING", 0),
                               only_report=c.get("ONLY_REPORT", 0)))
        rows = self.result.rows
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            notes = ", ".join(_note(t, code) for code in row.reasons)
            cells = (t("compare.topic." + row.topic.value), _item_text(t, row.key),
                     t("flank." + row.flank) if row.flank else "—",
                     row.drawing or "—", row.report or "—", t("compare.status." + row.status.value), notes)
            for col, text in enumerate(cells):
                self.table.setItem(r, col, item(text))
        self.table.resizeColumnsToContents()

    def retranslate(self) -> None:
        t = self._tr.t
        self.scope_note.setText(t("compare.scope"))
        self.drawing_label.setText(t("compare.drawing"))
        self.report_label.setText(t("compare.report"))
        self.table.setHorizontalHeaderLabels([t(k) for k in COLUMNS])
        self._render()


def _item_text(t: Any, key: str) -> str:
    if key in ("part_number", "revision", "link_revision"):
        return t("compare.identity." + key)
    return key


def _note(t: Any, code: str) -> str:
    if code.startswith("VALUES:"):
        return t("compare.reason.values", count=code.split(":", 1)[1])
    return t("compare.reason." + code)
