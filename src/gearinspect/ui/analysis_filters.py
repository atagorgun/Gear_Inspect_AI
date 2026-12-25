"""05E: filter panel of the Analyses list and the small dialogs for labels and archive."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gearinspect.app.analysis_list import (
    PART_ANY,
    PART_UNLINKED,
    VENDOR_ANY,
    VENDOR_UNKNOWN,
    ArchivedFilter,
    DataFilter,
    DrawingFilter,
    RunFilter,
)
from gearinspect.domain.enums import DeviceVerdict, HumanDisposition
from gearinspect.localization import Translator

from .widgets import session_label, localize_buttons

PROGRAM_VERDICTS = ("OK", "NOK", "REVIEW_REQUIRED", "INSUFFICIENT_DATA")


def _combo() -> QComboBox:
    combo = QComboBox()
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
    return combo


def _fill(combo: QComboBox, entries: list[tuple[str, Any]]) -> None:
    current = combo.currentData()
    combo.blockSignals(True)
    combo.clear()
    for text, data in entries:
        combo.addItem(text, data)
    index = combo.findData(current)
    combo.setCurrentIndex(index if index >= 0 else 0)
    combo.blockSignals(False)


class FilterPanel(QFrame):
    """Collapsible filter controls. Emits `changed` with nothing; read `value()`."""

    changed = Signal()

    def __init__(self, tr: Translator) -> None:
        super().__init__()
        self.setObjectName("card")
        self._tr = tr
        self._parts: list[tuple[str, str]] = []
        self._vendors: list[str] = []
        self._labels: list[str] = []
        self.from_check, self.to_check = QCheckBox(), QCheckBox()
        self.date_from, self.date_to = QDateEdit(), QDateEdit()
        for check, edit in ((self.from_check, self.date_from), (self.to_check, self.date_to)):
            edit.setCalendarPopup(True)
            edit.setDisplayFormat("yyyy-MM-dd")
            edit.setDate(QDate.currentDate())
            edit.setEnabled(False)
            check.toggled.connect(edit.setEnabled)
            check.toggled.connect(lambda _on: self.changed.emit())
            edit.dateChanged.connect(lambda _d: self.changed.emit())
        self.part_combo = _combo()
        self.vendor_combo = _combo()
        self.program_combo = _combo()
        self.device_combo = _combo()
        self.human_combo = _combo()
        self.drawing_combo = _combo()
        self.data_combo = _combo()
        self.label_combo = _combo()
        self.archived_combo = _combo()
        self.latest_check = QCheckBox()
        self.clear_button = QPushButton()
        self.clear_button.clicked.connect(self.clear)
        for combo in (self.part_combo, self.vendor_combo, self.program_combo, self.device_combo, self.human_combo,
                      self.drawing_combo, self.data_combo, self.label_combo, self.archived_combo):
            combo.currentIndexChanged.connect(lambda _i: self.changed.emit())
        self.latest_check.toggled.connect(lambda _on: self.changed.emit())
        self._captions = [QLabel() for _ in range(9)]
        grid = QGridLayout(self)
        grid.setContentsMargins(8, 6, 8, 6)
        dates = QHBoxLayout()
        dates.addWidget(self.from_check)
        dates.addWidget(self.date_from)
        dates.addWidget(self.to_check)
        dates.addWidget(self.date_to)
        dates.addStretch(1)
        # 05L: dates on their own row, then two columns of (caption, control): fits 1280-pixel screens
        # with Windows display scaling
        grid.addWidget(self._captions[0], 0, 0)
        grid.addLayout(dates, 0, 1, 1, 3)
        cells = ((self._captions[1], self.part_combo),
                 (self._captions[2], self.vendor_combo), (self._captions[3], self.program_combo),
                 (self._captions[4], self.device_combo), (self._captions[5], self.human_combo),
                 (self._captions[6], self.drawing_combo), (self._captions[7], self.data_combo),
                 (self._captions[8], self.label_combo))
        for i, (caption, control) in enumerate(cells):
            row, col = divmod(i, 2)
            grid.addWidget(caption, row + 1, col * 2)
            grid.addWidget(control, row + 1, col * 2 + 1)
        bottom = QHBoxLayout()
        self.archived_caption = QLabel()
        bottom.addWidget(self.archived_caption)
        bottom.addWidget(self.archived_combo)
        bottom.addWidget(self.latest_check)
        bottom.addStretch(1)
        bottom.addWidget(self.clear_button)
        grid.addLayout(bottom, 5, 0, 1, 4)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        self.retranslate()

    def set_choices(self, parts: list[tuple[str, str]], vendors: list[str], labels: list[str]) -> None:
        self._parts, self._vendors, self._labels = parts, vendors, labels
        self.retranslate()

    def value(self, text: str = "") -> RunFilter:
        def one(combo: QComboBox) -> frozenset[str]:
            data = combo.currentData()
            return frozenset({data}) if data else frozenset()

        label = self.label_combo.currentData()
        return RunFilter(
            text=text,
            date_from=self.date_from.date().toString("yyyy-MM-dd") if self.from_check.isChecked() else None,
            date_to=self.date_to.date().toString("yyyy-MM-dd") if self.to_check.isChecked() else None,
            part=self.part_combo.currentData() or PART_ANY,
            vendor=self.vendor_combo.currentData() or VENDOR_ANY,
            program=one(self.program_combo), device=one(self.device_combo), human=one(self.human_combo),
            drawing=DrawingFilter(self.drawing_combo.currentData() or DrawingFilter.ANY.value),
            data=DataFilter(self.data_combo.currentData() or DataFilter.ANY.value),
            labels=frozenset({label}) if label else frozenset(),
            archived=ArchivedFilter(self.archived_combo.currentData() or ArchivedFilter.HIDE.value),
            latest_only=self.latest_check.isChecked())

    def set_value(self, f: RunFilter) -> None:
        self.blockSignals(True)
        self.from_check.setChecked(f.date_from is not None)
        self.to_check.setChecked(f.date_to is not None)
        if f.date_from:
            self.date_from.setDate(QDate.fromString(f.date_from, "yyyy-MM-dd"))
        if f.date_to:
            self.date_to.setDate(QDate.fromString(f.date_to, "yyyy-MM-dd"))

        def pick(combo: QComboBox, data: Any) -> None:
            index = combo.findData(data)
            combo.setCurrentIndex(index if index >= 0 else 0)

        pick(self.part_combo, f.part)
        pick(self.vendor_combo, f.vendor)
        pick(self.program_combo, next(iter(f.program), ""))
        pick(self.device_combo, next(iter(f.device), ""))
        pick(self.human_combo, next(iter(f.human), ""))
        pick(self.drawing_combo, f.drawing.value)
        pick(self.data_combo, f.data.value)
        pick(self.label_combo, next(iter(f.labels), ""))
        pick(self.archived_combo, f.archived.value)
        self.latest_check.setChecked(f.latest_only)
        self.blockSignals(False)
        self.changed.emit()

    def clear(self) -> None:
        self.set_value(RunFilter())

    def retranslate(self) -> None:
        t = self._tr.t
        any_text = t("filter.any")
        for caption, key in zip(self._captions, ("filter.date", "filter.part", "filter.vendor", "filter.program",
                                                 "filter.device", "filter.human", "filter.drawing", "filter.data",
                                                 "filter.label")):
            caption.setText(t(key))
        self.archived_caption.setText(t("filter.archived"))
        self.from_check.setText(t("filter.from"))
        self.to_check.setText(t("filter.to"))
        self.latest_check.setText(t("filter.latest_only"))
        self.latest_check.setToolTip(t("filter.latest_only_tip"))
        self.clear_button.setText(t("filter.clear"))
        _fill(self.part_combo, [(any_text, PART_ANY), (t("filter.part_unlinked"), PART_UNLINKED)]
              + [(code, part_id) for part_id, code in self._parts])
        _fill(self.vendor_combo, [(any_text, VENDOR_ANY), (t("filter.vendor_unknown"), VENDOR_UNKNOWN)]
              + [(v, v) for v in self._vendors])
        _fill(self.program_combo, [(any_text, "")] + [(t("verdict." + v), v) for v in PROGRAM_VERDICTS])
        _fill(self.device_combo, [(any_text, "")] + [(t("device." + v.value), v.value) for v in DeviceVerdict])
        _fill(self.human_combo, [(any_text, "")] + [(t("disposition." + v.value), v.value) for v in HumanDisposition])
        _fill(self.drawing_combo, [(any_text, DrawingFilter.ANY.value), (t("filter.drawing_with"), DrawingFilter.WITH.value),
                                   (t("filter.drawing_without"), DrawingFilter.WITHOUT.value)])
        _fill(self.data_combo, [(any_text, DataFilter.ANY.value), (t("history.real"), DataFilter.REAL.value),
                                (t("history.synthetic"), DataFilter.SYNTHETIC.value)])
        _fill(self.label_combo, [(any_text, "")] + [(name, name) for name in self._labels])
        _fill(self.archived_combo, [(t("filter.archived_hide"), ArchivedFilter.HIDE.value),
                                    (t("filter.archived_show"), ArchivedFilter.SHOW.value),
                                    (t("filter.archived_only"), ArchivedFilter.ONLY.value)])


class ArchiveDialog(QDialog):
    """Name and mandatory reason for archiving or restoring an analysis (chain)."""

    def __init__(self, tr: Translator, *, archive: bool, author: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        t = tr.t
        self.setWindowTitle(t("archive.title_archive" if archive else "archive.title_restore"))
        info = QLabel(t("archive.info_archive" if archive else "archive.info_restore"))
        info.setWordWrap(True)
        self.info_label = info
        self.author = session_label(author)
        self.reason = QLineEdit()
        form = QFormLayout()
        form.addRow(t("review.author"), self.author)
        form.addRow(t("review.reason"), self.reason)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        localize_buttons(buttons)
        layout = QVBoxLayout(self)
        layout.addWidget(info)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def values(self) -> dict[str, str]:
        return {"author": self.author.text().strip(), "reason": self.reason.text().strip()}


class LabelsDialog(QDialog):
    """Tick existing labels or type new ones (comma separated). Labels are metadata only."""

    def __init__(self, tr: Translator, all_labels: list[str], current: list[str], *, author: str,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        t = tr.t
        self.setWindowTitle(t("labels.title"))
        info = QLabel(t("labels.info"))
        info.setWordWrap(True)
        self.list = QListWidget()
        for name in all_labels:
            entry = QListWidgetItem(name)
            entry.setFlags(entry.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            entry.setCheckState(Qt.CheckState.Checked if name in current else Qt.CheckState.Unchecked)
            self.list.addItem(entry)
        self.new_labels = QLineEdit()
        self.new_labels.setPlaceholderText(t("labels.new_placeholder"))
        self.author = session_label(author)
        form = QFormLayout()
        form.addRow(t("labels.new"), self.new_labels)
        form.addRow(t("review.author"), self.author)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        localize_buttons(buttons)
        layout = QVBoxLayout(self)
        layout.addWidget(info)
        layout.addWidget(self.list, 1)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def values(self) -> dict[str, Any]:
        names = [self.list.item(i).text() for i in range(self.list.count())
                 if self.list.item(i).checkState() == Qt.CheckState.Checked]
        names += [n.strip() for n in self.new_labels.text().split(",") if n.strip()]
        return {"names": names, "author": self.author.text().strip()}
