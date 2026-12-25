"""Parts library (05D): searchable part list and a part card with tabs.

A part can be created by hand, without any document. Every field except the part code is optional
and unknown stays empty. Geometry and technical data are kept per revision (a separate group holds
values whose revision is unknown); values typed by a person, values taken from a document and values
a person verified are shown apart. Nothing on this page is a verdict and nothing is merged or
linked automatically. The Comparison tab (05H) compares one linked drawing with one linked report
(no verdict); the Statistics tab (05J) counts the linked reports for an explicit cohort.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTableWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from gearinspect.app.pipeline import JobStatus
from gearinspect.app.session import author as session_author
from gearinspect.app.services import AnalysisService, PartOverview, PartReport
from gearinspect.domain.parts import PART_FIELDS, FieldKind, FieldScope, ObjectType, part_field
from gearinspect.localization import Translator
from gearinspect.persistence.parts_repository import PartRecordError, PartValue, RevisionSummary

from .art_widgets import EmptyOverlay
from .analysis_filters import ArchiveDialog
from .comparison_tab import ComparisonTab
from .statistics_tab import StatisticsTab
from .common import heading, item
from .svg_icons import icon
from .tasks import BackgroundTask
from .theme import tokens
from .widgets import DetailHeader, ListDetail, localize_buttons

_log = logging.getLogger(__name__)

LIST_COLUMNS = ("parts.col.code", "parts.col.name", "parts.col.customer", "parts.col.revisions",
                "parts.col.drawings", "parts.col.reports")
VALUE_COLUMNS = ("parts.value.col.field", "parts.value.col.value", "parts.value.col.source",
                 "parts.value.col.check", "parts.value.col.changed")
DRAWING_COLUMNS = ("drawings.col.file", "parts.drawing.col.revision", "drawings.col.part_read",
                   "drawings.col.revision_read", "parts.drawing.col.requirements", "drawings.col.date")
REPORT_COLUMNS = ("parts.report.col.date", "parts.report.col.file", "parts.report.col.part_read",
                  "parts.drawing.col.revision", "parts.report.col.device", "parts.report.col.program",
                  "parts.report.col.human", "parts.report.col.drawing")
PART_KEYS = tuple(f.key for f in PART_FIELDS if f.scope is FieldScope.PART)
REVISION_KEYS = tuple(f.key for f in PART_FIELDS if f.scope is FieldScope.REVISION)
UNKNOWN_REVISION = "__unknown__"
UNIT_TEXT = {"mm": "mm", "deg": "°"}
TAB_KEYS = ("parts.tab.summary", "parts.tab.revisions", "parts.tab.drawings", "parts.tab.reports",
            "parts.tab.comparison", "parts.tab.statistics", "parts.tab.notes", "parts.tab.history")


def _date(text: str | None) -> str:
    return (text or "")[:16].replace("T", " ")


def _table(columns: int) -> QTableWidget:
    table = QTableWidget(0, columns)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.verticalHeader().setVisible(False)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    table.horizontalHeader().setStretchLastSection(True)
    return table


def _selected_data(table: QTableWidget) -> Any:
    rows = table.selectionModel().selectedRows() if table.selectionModel() else []
    if not rows:
        return None
    cell = table.item(rows[0].row(), 0)
    return cell.data(Qt.ItemDataRole.UserRole) if cell else None


def _select_data(table: QTableWidget, data: Any) -> None:
    for row in range(table.rowCount()):
        cell = table.item(row, 0)
        if cell is not None and cell.data(Qt.ItemDataRole.UserRole) == data:
            table.selectRow(row)
            return


class NewPartDialog(QDialog):
    """Part code (required); name, customer and first revision optional."""

    def __init__(self, tr: Translator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        t = tr.t
        self.setWindowTitle(t("parts.new"))
        self.code, self.name, self.customer, self.revision = QLineEdit(), QLineEdit(), QLineEdit(), QLineEdit()
        form = QFormLayout()
        form.addRow(t("parts.col.code") + " *", self.code)
        form.addRow(t("parts.field.name"), self.name)
        form.addRow(t("parts.field.customer"), self.customer)
        form.addRow(t("parts.first_revision"), self.revision)
        note = QLabel(t("parts.new_note"))
        note.setWordWrap(True)
        note.setObjectName("muted")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        localize_buttons(buttons)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(note)
        layout.addWidget(buttons)

    def values(self) -> dict[str, str]:
        return {"code": self.code.text(), "name": self.name.text(), "customer": self.customer.text(),
                "revision": self.revision.text()}


class PartValueDialog(QDialog):
    """Enter or change one value. A choice field offers its choices; a number shows its unit."""

    def __init__(self, tr: Translator, key: str, current: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        t = tr.t
        spec = part_field(key)
        self.setWindowTitle(t("parts.value.title", field=t("parts.field." + key)))
        self.combo: QComboBox | None = None
        self.edit = QLineEdit()
        form = QFormLayout()
        form.addRow(t("review.current"), QLabel(current))
        if spec.kind is FieldKind.CHOICE:
            self.combo = QComboBox()
            for choice in spec.choices:
                self.combo.addItem(t(f"parts.choice.{key}.{choice}"), choice)
            form.addRow(t("parts.value.new"), self.combo)
        else:
            row = QHBoxLayout()
            row.addWidget(self.edit, 1)
            if spec.unit:
                row.addWidget(QLabel(UNIT_TEXT.get(spec.unit, spec.unit)))
            form.addRow(t("parts.value.new"), row)
        self.reason = QLineEdit()
        self.reason.setPlaceholderText(t("parts.value.reason_hint"))
        form.addRow(t("review.reason"), self.reason)
        hint = QLabel(t("parts.value.hint." + spec.kind.value))
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        localize_buttons(buttons)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(hint)
        layout.addWidget(buttons)

    def values(self) -> dict[str, str]:
        text = str(self.combo.currentData()) if self.combo is not None else self.edit.text()
        return {"text": text, "reason": self.reason.text()}


class LinkReportDialog(QDialog):
    """Choose one report not linked to any part; revision optional; reason optional."""

    def __init__(self, tr: Translator, reports: list[PartReport], revisions: list[RevisionSummary],
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        t = tr.t
        self.setWindowTitle(t("parts.report.link"))
        self.resize(720, 420)
        self.list = QListWidget()
        for r in reports:
            tag = t("history.synthetic") if r.run.is_synthetic else t("history.real")
            text = (f"[{tag}] {_date(r.run.created_at)} — {r.file_name or '—'} — "
                    f"{t('parts.report.col.part_read')}: {r.report_part_number or '—'}")
            entry = QListWidgetItem(text)
            entry.setData(Qt.ItemDataRole.UserRole, r.run.id)
            self.list.addItem(entry)
        if not reports:
            self.list.addItem(t("parts.report.none_free"))
        self.revision = QComboBox()
        self.revision.addItem(t("parts.revision.unknown"), None)
        for rev in revisions:
            self.revision.addItem(rev.revision_raw, rev.id)
        self.reason = QLineEdit()
        form = QFormLayout()
        form.addRow(t("drawings.revision"), self.revision)
        form.addRow(t("drawings.reason"), self.reason)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        localize_buttons(buttons)
        layout = QVBoxLayout(self)
        layout.addWidget(self.list, 1)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def values(self) -> dict[str, Any]:
        current = self.list.currentItem()
        return {"run_id": current.data(Qt.ItemDataRole.UserRole) if current else None,
                "revision_id": self.revision.currentData(), "reason": self.reason.text()}


class ValuesPanel(QWidget):
    """Table of fields with their current value, source and verification, plus the three actions."""

    edit_requested = Signal(str)
    verify_requested = Signal(str)
    clear_requested = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.table = _table(len(VALUE_COLUMNS))
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.table.itemDoubleClicked.connect(lambda *_a: self._emit(self.edit_requested))
        self.edit_button, self.verify_button, self.clear_button = QPushButton(), QPushButton(), QPushButton()
        self.edit_button.clicked.connect(lambda: self._emit(self.edit_requested))
        self.verify_button.clicked.connect(lambda: self._emit(self.verify_requested))
        self.clear_button.clicked.connect(lambda: self._emit(self.clear_requested))
        buttons = QHBoxLayout()
        for b in (self.edit_button, self.verify_button, self.clear_button):
            buttons.addWidget(b)
        buttons.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.table, 1)
        layout.addLayout(buttons)
        self._values: dict[str, PartValue | None] = {}
        self._update_buttons()

    def selected_key(self) -> str | None:
        data = _selected_data(self.table)
        return str(data) if data else None

    def _emit(self, signal: Any) -> None:
        key = self.selected_key()
        if key:
            signal.emit(key)

    def _update_buttons(self) -> None:
        key = self.selected_key()
        value = self._values.get(key) if key else None
        known = value is not None and value.value_text is not None
        self.edit_button.setEnabled(key is not None)
        self.verify_button.setEnabled(known and value is not None and value.verified_by is None)
        self.clear_button.setEnabled(known)

    def show_values(self, tr: Translator, keys: tuple[str, ...], values: dict[str, PartValue | None],
                    doc_names: dict[str, str]) -> None:
        t = tr.t
        selected = self.selected_key()
        self._values = values
        self.table.setRowCount(len(keys))
        for row, key in enumerate(keys):
            v = values.get(key)
            known = v is not None and v.value_text is not None
            if not known:
                cells = [t("parts.field." + key), t("parts.unknown"), "—", "—",
                         _date(v.created_at) if v else ""]
            else:
                assert v is not None
                if v.source == "READ":
                    source = t("parts.source.READ", name=doc_names.get(v.source_document_id or "", "—"))
                elif v.source_document_id:
                    source = t("parts.source.ENTERED_ON_DRAWING",
                               name=doc_names.get(v.source_document_id, "—"))
                else:
                    source = t("parts.source.ENTERED")
                check = (t("parts.check.verified", author=v.verified_by, date=(v.verified_at or "")[:10])
                         if v.verified_by else t("parts.check.not_verified"))
                cells = [t("parts.field." + key), value_display(tr, key, v.value_text), source, check,
                         f"{_date(v.created_at)} · {v.author}"]
            for col, text in enumerate(cells):
                self.table.setItem(row, col, item(text, key if col == 0 else None))
        if selected:
            _select_data(self.table, selected)
        self._update_buttons()

    def retranslate(self, tr: Translator) -> None:
        t = tr.t
        self.table.setHorizontalHeaderLabels([t(k) for k in VALUE_COLUMNS])
        self.edit_button.setText(t("parts.value.edit"))
        self.verify_button.setText(t("parts.value.verify"))
        self.verify_button.setToolTip(t("parts.value.verify_tip"))
        self.clear_button.setText(t("parts.value.clear"))
        self.clear_button.setToolTip(t("parts.value.clear_tip"))


def value_display(tr: Translator, key: str, text: str | None) -> str:
    if text is None:
        return tr.t("parts.unknown")
    spec = part_field(key)
    if spec.kind is FieldKind.CHOICE:
        return tr.t(f"parts.choice.{key}.{text}")
    unit = UNIT_TEXT.get(spec.unit or "", "")
    return f"{text} {unit}".strip() if unit != "°" else f"{text}°"


class PartsPage(QWidget):
    """Part list (left) and the selected part's card (right)."""

    parts_changed = Signal()
    start_analysis_requested = Signal(str, object, str, str)  # part id, revision id or None, author, label
    open_run_requested = Signal(str)
    open_drawing_requested = Signal(str)

    def __init__(self, tr: Translator, service: AnalysisService) -> None:
        super().__init__()
        self._tr = tr
        self._service = service
        self._rows: list[PartOverview] = []
        self._selected: str | None = None
        self._revision: str | None = None  # selected revision id (None: values with unknown revision)
        self._values: dict[tuple[str | None, str], PartValue] = {}
        self._revisions: list[RevisionSummary] = []
        self._drawings: list[Any] = []
        self._reports: list[PartReport] = []
        self._doc_names: dict[str, str] = {}
        self._tasks: list[BackgroundTask] = []

        self.heading = heading(QLabel())
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _t: self._render_list())
        self.show_archived = QCheckBox()  # 05E: archived parts are hidden unless asked for
        self.show_archived.toggled.connect(lambda _on: self._render_list())
        self._archived: set[str] = set()
        self.new_button = QPushButton()
        self.new_button.setObjectName("primary")
        self.new_button.clicked.connect(self._new_part_clicked)
        self.refresh_button = QPushButton()
        self.refresh_button.clicked.connect(self.refresh)
        self.message = QLabel()
        self.message.setWordWrap(True)

        self.list_table = _table(len(LIST_COLUMNS))
        self.empty_overlay = EmptyOverlay(self.list_table, "planetary")
        self.list_table.itemSelectionChanged.connect(self._on_select_part)

        # card header and quick actions (05L: the header of the part detail screen)
        self.detail_header = DetailHeader()
        self.card_title = self.detail_header.title
        self.analysis_button = QPushButton()
        self.analysis_button.setObjectName("primary")
        self.analysis_button.clicked.connect(self.start_analysis)
        self.upload_button = QPushButton()
        self.upload_button.clicked.connect(self._choose_drawings)
        self.book_button = QPushButton()  # 05I: part workbook in the interface language
        self.book_button.clicked.connect(self._book_clicked)
        self.archive_button = QPushButton()
        self.archive_button.clicked.connect(self._archive_clicked)
        for w in (self.upload_button, self.book_button, self.archive_button, self.analysis_button):
            self.detail_header.actions.addWidget(w)
        self.target_label = QLabel()
        self.target_label.setObjectName("muted")
        self.target_label.setWordWrap(True)

        # summary tab
        self.part_values = ValuesPanel()
        self.part_values.edit_requested.connect(lambda k: self._edit_clicked(k))
        self.part_values.verify_requested.connect(lambda k: self._verify_clicked(k))
        self.part_values.clear_requested.connect(lambda k: self._clear_clicked(k))
        self.part_values.table.setMinimumHeight(110)
        self.summary_text = QLabel()
        self.summary_text.setWordWrap(True)
        self.summary_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        summary_tab = QWidget()
        sl = QVBoxLayout(summary_tab)
        sl.addWidget(self.part_values)
        sl.addWidget(self.summary_text)
        sl.addStretch(1)

        # revisions and technical data tab
        self.revision_label = QLabel()
        self.revision_combo = QComboBox()
        self.revision_combo.setMinimumWidth(180)
        self.revision_combo.currentIndexChanged.connect(self._on_revision_changed)
        self.add_revision_button = QPushButton()
        self.add_revision_button.clicked.connect(self._add_revision_clicked)
        rev_row = QHBoxLayout()
        rev_row.addWidget(self.revision_label)
        rev_row.addWidget(self.revision_combo)
        rev_row.addWidget(self.add_revision_button)
        rev_row.addStretch(1)
        self.revision_info = QLabel()
        self.revision_info.setWordWrap(True)
        self.revision_info.setObjectName("muted")
        self.revision_values = ValuesPanel()
        self.revision_values.edit_requested.connect(lambda k: self._edit_clicked(k))
        self.revision_values.verify_requested.connect(lambda k: self._verify_clicked(k))
        self.revision_values.clear_requested.connect(lambda k: self._clear_clicked(k))
        self.revision_docs = QLabel()
        self.revision_docs.setWordWrap(True)
        self.revision_docs.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        revisions_tab = QWidget()
        rl = QVBoxLayout(revisions_tab)
        rl.addLayout(rev_row)
        rl.addWidget(self.revision_info)
        rl.addWidget(self.revision_values, 1)
        rl.addWidget(self.revision_docs)

        # drawings tab
        self.drawing_table = _table(len(DRAWING_COLUMNS))
        self.drawing_table.itemSelectionChanged.connect(self._update_buttons)
        self.drawing_table.itemDoubleClicked.connect(lambda *_a: self._open_drawing_clicked())
        self.open_drawing_button = QPushButton()
        self.open_drawing_button.clicked.connect(self._open_drawing_clicked)
        self.import_button = QPushButton()
        self.import_button.clicked.connect(self._import_clicked)
        self.unlink_drawing_button = QPushButton()
        self.unlink_drawing_button.clicked.connect(self._unlink_drawing_clicked)
        self.drawings_note = QLabel()
        self.drawings_note.setWordWrap(True)
        self.drawings_note.setObjectName("muted")
        drawings_tab = QWidget()
        dl = QVBoxLayout(drawings_tab)
        dl.addWidget(self.drawings_note)
        dl.addWidget(self.drawing_table, 1)
        db = QHBoxLayout()
        for b in (self.open_drawing_button, self.import_button, self.unlink_drawing_button):
            db.addWidget(b)
        db.addStretch(1)
        dl.addLayout(db)

        # reports tab
        self.report_table = _table(len(REPORT_COLUMNS))
        self.report_table.itemSelectionChanged.connect(self._update_buttons)
        self.report_table.itemDoubleClicked.connect(lambda *_a: self._open_report_clicked())
        self.open_report_button = QPushButton()
        self.open_report_button.clicked.connect(self._open_report_clicked)
        self.link_report_button = QPushButton()
        self.link_report_button.clicked.connect(self._link_report_clicked)
        self.unlink_report_button = QPushButton()
        self.unlink_report_button.clicked.connect(self._unlink_report_clicked)
        self.reports_note = QLabel()
        self.reports_note.setWordWrap(True)
        self.reports_note.setObjectName("muted")
        reports_tab = QWidget()
        pl = QVBoxLayout(reports_tab)
        pl.addWidget(self.reports_note)
        pl.addWidget(self.report_table, 1)
        pb = QHBoxLayout()
        for b in (self.open_report_button, self.link_report_button, self.unlink_report_button):
            pb.addWidget(b)
        pb.addStretch(1)
        pl.addLayout(pb)

        # notes tab
        self.notes_view = QLabel()
        self.notes_view.setWordWrap(True)
        self.notes_view.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.notes_view.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        notes_scroll = QScrollArea()
        notes_scroll.setWidgetResizable(True)
        notes_scroll.setWidget(self.notes_view)
        self.note_edit = QPlainTextEdit()
        self.note_edit.setMaximumHeight(90)
        self.note_revision = QComboBox()
        self.add_note_button = QPushButton()
        self.add_note_button.clicked.connect(lambda: self.add_note(self.note_edit.toPlainText(),
                                                                   self.note_revision.currentData()))
        notes_tab = QWidget()
        nl = QVBoxLayout(notes_tab)
        nl.addWidget(notes_scroll, 1)
        nl.addWidget(self.note_edit)
        nb = QHBoxLayout()
        nb.addWidget(self.note_revision)
        nb.addWidget(self.add_note_button)
        nb.addStretch(1)
        nl.addLayout(nb)

        # history tab
        self.history_view = QLabel()
        self.history_view.setWordWrap(True)
        self.history_view.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.history_view.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        history_scroll = QScrollArea()
        history_scroll.setWidgetResizable(True)
        history_scroll.setWidget(self.history_view)

        self.comparison = ComparisonTab(tr, service)  # 05H
        self.statistics = StatisticsTab(tr, service)  # 05J
        self.tabs = QTabWidget()
        for tab in (summary_tab, revisions_tab, drawings_tab, reports_tab, self.comparison, self.statistics,
                    notes_tab, history_scroll):
            self.tabs.addTab(tab, "")

        self.tabs.setDocumentMode(True)
        author_row = QHBoxLayout()
        author_row.addWidget(self.target_label, 1)
        card = QWidget()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.addLayout(author_row)
        cl.addWidget(self.tabs, 1)
        self.empty_card = QLabel()
        self.empty_card.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_card.setWordWrap(True)
        self.empty_card.setObjectName("muted")
        self.card_stack = QStackedWidget()
        self.card_stack.addWidget(self.empty_card)
        self.card_stack.addWidget(card)

        tk = tokens()
        # -- list screen (05L): full width; double-click or Enter opens the part ---------------
        self.search.addAction(icon("search", tk.text_muted, None, tk.icon_size), QLineEdit.ActionPosition.LeadingPosition)
        self.new_button.setIcon(icon("file-plus", "#ffffff", None, tk.icon_size))
        self.refresh_button.setIcon(icon("refresh-cw", tk.text, None, tk.icon_size))
        self.open_button = QPushButton()
        self.open_button.clicked.connect(self.open_selected)
        self.list_table.cellActivated.connect(lambda _r, _c: self.open_selected())
        self.list_table.cellDoubleClicked.connect(lambda _r, _c: self.open_selected())
        self.list_table.horizontalHeader().setStretchLastSection(True)
        self.list_empty = QLabel()
        self.list_empty.setObjectName("muted")
        self.list_empty.setWordWrap(True)
        top = QHBoxLayout()
        top.addWidget(self.search, 1)
        top.addWidget(self.show_archived)
        top.addWidget(self.refresh_button)
        top.addWidget(self.open_button)
        top.addWidget(self.new_button)
        list_screen = QWidget()
        ll = QVBoxLayout(list_screen)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addLayout(top)
        ll.addWidget(self.list_table, 1)
        ll.addWidget(self.list_empty)
        # -- detail screen: header, author, tabs -------------------------------------------------
        self.detail_header.back.connect(self.show_list)
        detail_screen = QWidget()
        dl = QVBoxLayout(detail_screen)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.addWidget(self.detail_header)
        dl.addWidget(self.card_stack, 1)
        self.screens = ListDetail(list_screen, detail_screen)
        self.message.setObjectName("infoBanner")
        self.message.setVisible(False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.addWidget(self.heading)
        layout.addWidget(self.screens, 1)
        layout.addWidget(self.message)

    # -- data -----------------------------------------------------------------------------------
    def refresh(self) -> None:
        self._rows = self._service.part_overview()
        self._archived = self._service.archived_ids(ObjectType.PART)
        self._render_list()
        self._load_selected()

    def select_part(self, part_id: str) -> None:
        self._selected = part_id
        _select_data(self.list_table, part_id)
        self._load_selected()
        self.open_selected()

    # -- list / detail screens (05L) ---------------------------------------------------------------
    def open_selected(self) -> None:
        if self._selected is not None and self.card_stack.currentIndex() == 1:
            self.screens.show_detail()

    def show_list(self) -> None:
        self.screens.show_list()

    def _on_select_part(self) -> None:
        data = _selected_data(self.list_table)
        if data is not None and data != self._selected:
            self._selected = str(data)
            self._revision = None
            self._load_selected()

    def _matches(self, row: PartOverview, words: list[str]) -> bool:
        text = " ".join(x for x in (row.part.raw_code, row.part.normalized_code, row.name, row.customer) if x)
        return all(w in text.casefold() for w in words)

    def _render_list(self) -> None:
        words = self.search.text().casefold().split()
        show = self.show_archived.isChecked()
        rows = [r for r in self._rows if self._matches(r, words) and (show or r.part.id not in self._archived)]
        self.list_table.blockSignals(True)
        self.list_table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            code = r.part.raw_code
            if r.part.id in self._archived:
                code += " · " + self._tr.t("history.archived_tag")
            cells = [code, r.name or "—", r.customer or "—", str(r.revisions), str(r.drawings),
                     str(r.reports)]
            for col, text in enumerate(cells):
                self.list_table.setItem(i, col, item(text, r.part.id if col == 0 else None))
        if self._selected:
            _select_data(self.list_table, self._selected)
        self.list_table.blockSignals(False)
        t = self._tr.t
        self.empty_card.setText(t("parts.empty_none") if not self._rows else t("parts.empty_select"))
        self.list_empty.setText(self.empty_card.text() if not rows else "")
        self.list_empty.setVisible(not rows)

    def _load_selected(self) -> None:
        part = self._service.parts.get_part(self._selected) if self._selected else None
        if part is None:
            self._selected = None
            self.card_stack.setCurrentIndex(0)
            return
        self.card_stack.setCurrentIndex(1)
        self._revisions = self._service.parts.revisions(part.id)
        if self._revision not in {r.id for r in self._revisions}:
            self._revision = None
        self._values = self._service.part_values(part.id)
        self._drawings = self._service.part_drawings(part.id)
        self._reports = self._service.part_reports(part.id)
        self._doc_names = {row.document_id: row.original_name for row, _link in self._drawings}
        for value in self._values.values():
            doc_id = value.source_document_id
            if doc_id and doc_id not in self._doc_names:
                doc = self._service.repository.get_document(doc_id)
                self._doc_names[doc_id] = doc["original_name"] if doc else "—"
        self._render_card()

    # -- rendering ------------------------------------------------------------------------------
    def _revision_text(self, revision_id: str | None) -> str:
        if revision_id is None:
            return self._tr.t("parts.revision.unknown")
        rev = next((r for r in self._revisions if r.id == revision_id), None)
        return rev.revision_raw if rev else "—"

    def _render_card(self) -> None:
        t = self._tr.t
        part = self._service.parts.get_part(self._selected) if self._selected else None
        if part is None:
            return
        name = self._values.get((None, "name"))
        title = part.raw_code + (f" — {name.value_text}" if name is not None and name.value_text else "")
        archived = part.id in self._archived
        if archived:
            title += " · " + t("history.archived_tag")
        self.card_title.setText(title)
        self.archive_button.setText(t("archive.restore_button" if archived else "archive.button"))
        self.target_label.setText(t("parts.target", revision=self._revision_text(self._revision)))
        # summary
        self.part_values.show_values(self._tr, PART_KEYS, {k: self._values.get((None, k)) for k in PART_KEYS},
                                     self._doc_names)
        revs = ", ".join(r.revision_raw for r in self._revisions) or t("parts.none")
        self.summary_text.setText("\n".join([
            t("parts.summary.created", date=_date(part.created_at), author=part.created_by),
            t("parts.summary.revisions", revisions=revs),
            t("parts.summary.counts", drawings=len(self._drawings), reports=len(self._reports),
              notes=len(self._service.part_notes(part.id))),
        ]))
        # revisions
        self.revision_combo.blockSignals(True)
        self.revision_combo.clear()
        for rev in self._revisions:
            self.revision_combo.addItem(rev.revision_raw, rev.id)
        self.revision_combo.addItem(t("parts.revision.unknown_values"), UNKNOWN_REVISION)
        index = self.revision_combo.findData(self._revision if self._revision else UNKNOWN_REVISION)
        self.revision_combo.setCurrentIndex(max(index, 0))
        self.revision_combo.blockSignals(False)
        self._render_revision()
        self._render_drawings()
        self._render_reports()
        self.comparison.set_part(
            part.id,
            [(row.document_id, f"{row.original_name} ({self._revision_text(link.revision.id if link.revision else None)})")
             for row, link in self._drawings if row.reading is not None],
            [(r.run.id, f"{_date(r.run.created_at)} · {r.file_name or '—'}") for r in self._reports])
        self.statistics.set_part(part.id)
        self._render_notes(part.id)
        self._render_history(part.id)
        self._update_buttons()

    def _render_revision(self) -> None:
        t = self._tr.t
        rev = next((r for r in self._revisions if r.id == self._revision), None)
        if rev is None:
            self.revision_info.setText(t("parts.revision.unknown_info"))
        else:
            source = t("drawings.revision_source." + rev.source)
            self.revision_info.setText(t("parts.revision.info", revision=rev.revision_raw, source=source,
                                         date=_date(rev.created_at)))
        self.revision_values.show_values(
            self._tr, REVISION_KEYS, {k: self._values.get((self._revision, k)) for k in REVISION_KEYS},
            self._doc_names)
        docs = [row for row, link in self._drawings
                if (link.revision.id if link.revision else None) == self._revision]
        reports = [r for r in self._reports if (r.link.revision.id if r.link.revision else None) == self._revision]
        lines = [t("parts.revision.docs", drawings=len(docs), reports=len(reports))]
        for row in docs:
            count = len(row.reading.requirements) if row.reading is not None else 0
            lines.append("  • " + t("parts.revision.drawing_line", name=row.original_name, requirements=count))
        self.revision_docs.setText("\n".join(lines))
        self.target_label.setText(t("parts.target", revision=self._revision_text(self._revision)))

    def _on_revision_changed(self) -> None:
        data = self.revision_combo.currentData()
        self._revision = None if data in (None, UNKNOWN_REVISION) else str(data)
        self._render_revision()

    def select_revision(self, revision_id: str | None) -> None:
        index = self.revision_combo.findData(revision_id if revision_id else UNKNOWN_REVISION)
        if index >= 0:
            self.revision_combo.setCurrentIndex(index)
        self._revision = revision_id
        self._render_revision()

    def _render_drawings(self) -> None:
        t = self._tr.t
        self.drawing_table.setRowCount(len(self._drawings))
        for i, (row, link) in enumerate(self._drawings):
            reading = row.reading
            cells = [row.original_name + (f" [{t('history.synthetic')}]" if row.synthetic else ""),
                     self._revision_text(link.revision.id if link.revision else None),
                     (reading.info.part_number_raw if reading else None) or "—",
                     (reading.info.revision_raw if reading else None) or "—",
                     str(len(reading.requirements)) if reading else "—", _date(row.imported_at)]
            for col, text in enumerate(cells):
                self.drawing_table.setItem(i, col, item(text, row.document_id if col == 0 else None))

    def _render_reports(self) -> None:
        t = self._tr.t
        self.report_table.setRowCount(len(self._reports))
        for i, r in enumerate(self._reports):
            run = r.run
            name = (r.file_name or "—") + (f" [{t('history.synthetic')}]" if run.is_synthetic else "")
            cells = [_date(run.created_at), name, r.report_part_number or "—",
                     self._revision_text(r.link.revision.id if r.link.revision else None),
                     t("device." + run.device_verdict), t("verdict." + run.program_verdict),
                     t("disposition." + run.human_disposition),
                     t("verdict." + run.drawing_verdict) if run.drawing_verdict else "—"]
            for col, text in enumerate(cells):
                self.report_table.setItem(i, col, item(text, run.id if col == 0 else None))

    def _render_notes(self, part_id: str) -> None:
        t = self._tr.t
        notes = self._service.part_notes(part_id)
        lines = []
        for note in reversed(notes):
            scope = self._revision_text(note.revision_id) if note.revision_id else t("parts.note.general")
            lines.append(f"{_date(note.created_at)} · {note.author} · {scope}\n{note.text}")
        self.notes_view.setText("\n\n".join(lines) if lines else t("parts.note.none"))
        current = self.note_revision.currentData()
        self.note_revision.clear()
        self.note_revision.addItem(t("parts.note.general"), None)
        for rev in self._revisions:
            self.note_revision.addItem(t("parts.note.for_revision", revision=rev.revision_raw), rev.id)
        self.note_revision.setCurrentIndex(max(self.note_revision.findData(current), 0))

    def _history_line(self, e: dict[str, Any]) -> str:
        t = self._tr.t
        when = _date(e.get("created_at"))
        kind = e["kind"]
        if kind == "PART":
            return t("parts.history.part", date=when, author=e["author"], code=e["text"])
        if kind == "REVISION":
            return t("parts.history.revision", date=when, revision=e["text"],
                     source=t("drawings.revision_source." + e["source"]))
        if kind == "NOTE":
            return t("parts.history.note", date=when, author=e["author"])
        if kind == "CHECK":
            return t("parts.history.check", date=when, author=e["author"], field=t("parts.field." + e["field_key"]),
                     value=value_display(self._tr, e["field_key"], e["value_text"]),
                     revision=self._scope_text(e))
        if kind == "VALUE":
            reason = f" — {e['reason']}" if e.get("reason") else ""
            return t("parts.history.value", date=when, author=e["author"], field=t("parts.field." + e["field_key"]),
                     value=value_display(self._tr, e["field_key"], e["value_text"]),
                     revision=self._scope_text(e)) + reason
        what = t("parts.history.object." + e["object_type"])
        action = t("parts.history.link" if e["action"] == "LINK" else "parts.history.unlink",
                   date=when, author=e["author"], what=what)
        return action + (f" — {e['reason']}" if e.get("reason") else "")

    def _scope_text(self, e: dict[str, Any]) -> str:
        spec_scope = part_field(e["field_key"]).scope
        if spec_scope is FieldScope.PART:
            return self._tr.t("parts.history.part_level")
        return self._revision_text(e.get("revision_id"))

    def _render_history(self, part_id: str) -> None:
        events = self._service.part_history(part_id)
        self.history_view.setText("\n".join(self._history_line(e) for e in reversed(events)))

    def _update_buttons(self) -> None:
        has_drawing = _selected_data(self.drawing_table) is not None
        has_report = _selected_data(self.report_table) is not None
        self.open_drawing_button.setEnabled(has_drawing)
        self.import_button.setEnabled(has_drawing)
        self.unlink_drawing_button.setEnabled(has_drawing)
        self.open_report_button.setEnabled(has_report)
        self.unlink_report_button.setEnabled(has_report)

    # -- helpers --------------------------------------------------------------------------------
    def _author(self) -> str:
        return session_author()  # 05L rev 2: the signed-in user

    def _need_author(self) -> bool:
        if self._author():
            return False
        self._set_message(self._tr.t("session.no_user"))
        return True

    def _error(self, exc: PartRecordError) -> str:
        self._set_message(self._tr.t("parts.error." + exc.code, detail=exc.detail))
        return exc.code

    def _book_clicked(self) -> None:
        part = self._service.parts.get_part(self._selected) if self._selected else None
        if part is None:
            return
        language = self._tr.language
        default = self._service.default_book_path(f"GearInspect_part_{part.raw_code}_{language}")
        name, _ = QFileDialog.getSaveFileName(self, self._tr.t("pbook.title"), str(default), "Excel (*.xlsx)")
        if name:
            self.export_part(Path(name), overwrite=True)

    def export_part(self, path: Path, *, overwrite: bool = False) -> Path | None:
        """05I: the selected part's workbook (values, drawings, reports, gear data, comparison, notes)."""
        if not self._selected:
            return None
        try:
            out = self._service.export_part_workbook(self._selected, path, self._tr.language, overwrite=overwrite)
        except PartRecordError as exc:
            self._error(exc)
            return None
        except Exception as exc:
            _log.exception("part workbook export failed")
            self._set_message(self._tr.t("export.failed", detail=type(exc).__name__))
            return None
        self._set_message(self._tr.t("export.done", path=str(out)))
        return out

    def _set_message(self, text: str) -> None:
        self.message.setText(text)
        self.message.setVisible(bool(text))

    def _changed(self, message: str) -> None:
        self._set_message(message)
        self.refresh()
        self.parts_changed.emit()

    def _slot_revision(self, key: str) -> str | None:
        return None if part_field(key).scope is FieldScope.PART else self._revision

    # -- archive (05E; logged, never deleted) -------------------------------------------------------
    def _archive_clicked(self) -> None:
        if self._selected is None:
            return
        dialog = ArchiveDialog(self._tr, archive=self._selected not in self._archived, author=self._author(),
                               parent=self)
        dialog.info_label.setText(self._tr.t("parts.archive_info" if self._selected not in self._archived
                                             else "archive.info_restore"))
        if dialog.exec() == QDialog.DialogCode.Accepted:
            v = dialog.values()
            self.set_archived(self._selected not in self._archived, v["reason"], author=v["author"])

    def set_archived(self, archived: bool, reason: str, *, author: str | None = None) -> str | None:
        """Archive (hide) or restore the selected part; its links, drawings and reports are unchanged."""
        if self._selected is None:
            return "NO_PART"
        who = self._author() if author is None else author
        try:
            self._service.set_object_archived(ObjectType.PART, self._selected, archived=archived, author=who,
                                              reason=reason)
        except PartRecordError as exc:
            return self._error(exc)
        if archived:
            self.show_archived.setChecked(True)  # keep the part visible so the person sees the result
        self._changed(self._tr.t("archive.done_archive" if archived else "archive.done_restore"))
        return None

    # -- parts and revisions ----------------------------------------------------------------------
    def _new_part_clicked(self) -> None:
        if self._need_author():
            return
        dialog = NewPartDialog(self._tr, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        v = dialog.values()
        result = self.create_part(**v)
        if result == "PART_SIMILAR_EXISTS":
            t = self._tr.t
            similar = ", ".join(p.raw_code for p in self._service.parts.suggestions(v["code"]))
            answer = QMessageBox.question(self, t("parts.new"), t("drawings.similar_confirm",
                                                                 code=v["code"].strip(), similar=similar))
            if answer == QMessageBox.StandardButton.Yes:
                result = self.create_part(**v, accept_similar=True)
        if result is None:
            self.open_selected()  # 05L rev 2: the new part opens in its card

    def create_part(self, code: str, name: str = "", customer: str = "", revision: str = "", *,
                    accept_similar: bool = False) -> str | None:
        """Create a part by hand; returns None or the refusal code (a similar code needs confirmation)."""
        if self._need_author():
            return "AUTHOR_REQUIRED"
        try:
            part = self._service.create_part(code, author=self._author(), name=name, customer=customer,
                                             revision=revision, accept_similar=accept_similar)
        except PartRecordError as exc:
            if exc.code == "PART_SIMILAR_EXISTS":
                return exc.code
            return self._error(exc)
        self._selected = part.id
        self._revision = None
        revisions = self._service.parts.revisions(part.id)
        if revisions:
            self._revision = revisions[0].id
        self.search.clear()
        self._changed(self._tr.t("drawings.part_created", code=part.raw_code))
        return None

    def _add_revision_clicked(self) -> None:
        if self._need_author():
            return
        t = self._tr.t
        text, ok = QInputDialog.getText(self, t("drawings.new_revision"), t("parts.revision.prompt"))
        if ok and text.strip():
            self.add_revision(text)

    def add_revision(self, text: str) -> str | None:
        if self._selected is None:
            return "PART_NOT_FOUND"
        if self._need_author():
            return "AUTHOR_REQUIRED"
        try:
            rev = self._service.parts.add_revision(self._selected, text, author=self._author())
        except PartRecordError as exc:
            return self._error(exc)
        self._revision = rev.id
        self._changed(self._tr.t("drawings.revision_added", revision=rev.revision_raw,
                                 source=self._tr.t("drawings.revision_source." + rev.source)))
        return None

    # -- values -----------------------------------------------------------------------------------
    def _current(self, key: str) -> PartValue | None:
        return self._values.get((self._slot_revision(key), key))

    def _edit_clicked(self, key: str) -> None:
        if self._need_author():
            return
        current = self._current(key)
        dialog = PartValueDialog(self._tr, key, value_display(self._tr, key, current.value_text if current else None),
                                 self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            v = dialog.values()
            self.set_value(key, v["text"], reason=v["reason"])

    def set_value(self, key: str, text: str, *, reason: str = "") -> str | None:
        """Enter or change a value (part-level field, or the selected revision's technical data)."""
        if self._selected is None:
            return "PART_NOT_FOUND"
        if self._need_author():
            return "AUTHOR_REQUIRED"
        try:
            self._service.set_part_value(self._selected, key, text, author=self._author(),
                                         revision_id=self._slot_revision(key), reason=reason)
        except PartRecordError as exc:
            return self._error(exc)
        self._changed(self._tr.t("parts.value.saved", field=self._tr.t("parts.field." + key)))
        return None

    def _verify_clicked(self, key: str) -> None:
        if self._need_author():
            return
        t = self._tr.t
        current = self._current(key)
        if current is None or current.value_text is None:
            return
        answer = QMessageBox.question(self, t("parts.value.verify"), t(
            "parts.value.verify_confirm", field=t("parts.field." + key),
            value=value_display(self._tr, key, current.value_text), author=self._author()))
        if answer == QMessageBox.StandardButton.Yes:
            self.verify_value(key)

    def verify_value(self, key: str, note: str = "") -> str | None:
        current = self._current(key)
        if current is None:
            return "VALUE_NOT_FOUND"
        if self._need_author():
            return "AUTHOR_REQUIRED"
        try:
            self._service.verify_part_value(current.id, author=self._author(), note=note)
        except PartRecordError as exc:
            return self._error(exc)
        self._changed(self._tr.t("parts.value.verified", field=self._tr.t("parts.field." + key)))
        return None

    def _clear_clicked(self, key: str) -> None:
        if self._need_author():
            return
        t = self._tr.t
        reason, ok = QInputDialog.getText(self, t("parts.value.clear"), t("parts.value.clear_prompt",
                                                                         field=t("parts.field." + key)))
        if ok:
            self.clear_value(key, reason)

    def clear_value(self, key: str, reason: str) -> str | None:
        if self._selected is None:
            return "PART_NOT_FOUND"
        if self._need_author():
            return "AUTHOR_REQUIRED"
        try:
            self._service.clear_part_value(self._selected, key, author=self._author(), reason=reason,
                                           revision_id=self._slot_revision(key))
        except PartRecordError as exc:
            return self._error(exc)
        self._changed(self._tr.t("parts.value.cleared", field=self._tr.t("parts.field." + key)))
        return None

    # -- notes ------------------------------------------------------------------------------------
    def add_note(self, text: str, revision_id: str | None = None) -> str | None:
        if self._selected is None:
            return "PART_NOT_FOUND"
        if self._need_author():
            return "AUTHOR_REQUIRED"
        try:
            self._service.add_part_note(self._selected, text, author=self._author(), revision_id=revision_id)
        except PartRecordError as exc:
            return self._error(exc)
        self.note_edit.clear()
        self._changed(self._tr.t("parts.note.added"))
        return None

    # -- drawings ---------------------------------------------------------------------------------
    def _open_drawing_clicked(self) -> None:
        doc = _selected_data(self.drawing_table)
        if doc:
            self.open_drawing_requested.emit(str(doc))

    def _import_clicked(self) -> None:
        doc = _selected_data(self.drawing_table)
        if doc is None or self._need_author() or self._selected is None:
            return
        t = self._tr.t
        try:
            revision_id, rows = self._service.drawing_import_plan(str(doc), self._selected)
        except PartRecordError as exc:
            self._error(exc)
            return
        lines = [t("parts.import.target", revision=self._revision_text(revision_id))]
        for row in rows:
            field = t("parts.field." + row.key)
            value = value_display(self._tr, row.key, row.value_text) if row.value_text else "—"
            current = value_display(self._tr, row.key, row.current) if row.current else "—"
            reason = t("parts.import.reason." + row.reason) if row.reason else ""
            lines.append("• " + t("parts.import.row." + row.action, field=field, value=value, current=current,
                                  reason=reason))
        adds = sum(1 for r in rows if r.action == "ADD")
        if not rows:
            lines.append(t("parts.import.nothing"))
        if adds == 0:
            QMessageBox.information(self, t("parts.import.title"), "\n".join(lines))
            return
        lines.append("")
        lines.append(t("parts.import.confirm", count=adds))
        answer = QMessageBox.question(self, t("parts.import.title"), "\n".join(lines))
        if answer == QMessageBox.StandardButton.Yes:
            self.import_from_drawing(str(doc))

    def import_from_drawing(self, document_id: str) -> int | str:
        """Take the offered new values from a linked drawing (existing values are never replaced)."""
        if self._selected is None:
            return "PART_NOT_FOUND"
        if self._need_author():
            return "AUTHOR_REQUIRED"
        try:
            added = self._service.apply_drawing_import(document_id, self._selected, author=self._author())
        except PartRecordError as exc:
            return self._error(exc)
        self._changed(self._tr.t("parts.import.done", count=added))
        return added

    def _unlink_drawing_clicked(self) -> None:
        doc = _selected_data(self.drawing_table)
        if doc is None or self._need_author():
            return
        t = self._tr.t
        reason, ok = QInputDialog.getText(self, t("drawings.unlink"), t("parts.unlink_prompt"))
        if ok:
            self.unlink_drawing(str(doc), reason)

    def unlink_drawing(self, document_id: str, reason: str) -> str | None:
        if self._need_author():
            return "AUTHOR_REQUIRED"
        try:
            self._service.unlink_drawing(document_id, author=self._author(), reason=reason)
        except PartRecordError as exc:
            return self._error(exc)
        self._changed(self._tr.t("drawings.unlinked_done"))
        return None

    def _choose_drawings(self) -> None:
        if self._need_author() or self._selected is None:
            return
        names, _ = QFileDialog.getOpenFileNames(self, self._tr.t("parts.upload_drawing"), "", "PDF (*.pdf)")
        if names:
            self.upload_drawings([Path(n) for n in names])

    def upload_drawings(self, paths: list[Path]) -> BackgroundTask | None:
        """Read drawings in the background, then link each to this part and the selected revision."""
        if self._selected is None or self._need_author() or any(t.running for t in self._tasks):
            return None
        part_id, revision_id = self._selected, self._revision
        service = self._service

        def work() -> list[tuple[Path, Any]]:
            return [(p, service.read_drawing(p)) for p in paths]

        task = BackgroundTask(work, self)
        task.done.connect(lambda result, error: self._uploaded(result, error, part_id, revision_id))
        task.done.connect(lambda *_a: self._tasks.remove(task) if task in self._tasks else None)
        self._tasks.append(task)
        self.upload_button.setEnabled(False)
        self._set_message(self._tr.t("parts.upload_running"))
        task.start()
        return task

    def _uploaded(self, results: list[tuple[Path, Any]] | None, error: object, part_id: str,
                  revision_id: str | None) -> None:
        t = self._tr.t
        self.upload_button.setEnabled(True)
        if error is not None or results is None:
            self._set_message(t("drawings.read_failed", name="", reason=type(error).__name__))
            return
        lines = []
        for path, outcome in results:
            if outcome.status is not JobStatus.DONE:
                lines.append(t("drawings.read_failed", name=path.name,
                               reason=t("error." + (outcome.code or "INTERNAL_ERROR"))))
                continue
            code = self.link_drawing(str(outcome.document_id), part_id, revision_id)
            if code in ("PART_DIFFERS_FROM_DRAWING", "REVISION_DIFFERS_FROM_DRAWING"):
                code = self._confirm_mismatch(t("parts.mismatch_drawing", name=path.name),
                                              lambda reason, d=str(outcome.document_id): self.link_drawing(
                                                  d, part_id, revision_id, reason=reason, accept_mismatch=True))
            lines.append(t("parts.upload_linked", name=path.name) if code is None
                         else t("parts.upload_not_linked", name=path.name,
                                reason=t("parts.error." + code, detail="")))
        self._changed("\n".join(lines))

    def link_drawing(self, document_id: str, part_id: str, revision_id: str | None, *, reason: str = "",
                     accept_mismatch: bool = False) -> str | None:
        try:
            self._service.link_drawing(document_id, part_id, author=self._author(), revision_id=revision_id,
                                       reason=reason, accept_mismatch=accept_mismatch)
        except PartRecordError as exc:
            return exc.code
        return None

    def _confirm_mismatch(self, text: str, retry: Any) -> str | None:
        """Ask the person; a mismatch is linked only with their confirmation and a reason."""
        t = self._tr.t
        answer = QMessageBox.question(self, t("drawings.link"), text + "\n\n" + t("drawings.mismatch_confirm"))
        if answer != QMessageBox.StandardButton.Yes:
            return "MISMATCH_NOT_CONFIRMED"
        reason, ok = QInputDialog.getText(self, t("drawings.link"), t("parts.mismatch_reason"))
        if not ok or not reason.strip():
            return "MISMATCH_REASON_REQUIRED"
        return retry(reason)

    # -- reports ----------------------------------------------------------------------------------
    def _open_report_clicked(self) -> None:
        run = _selected_data(self.report_table)
        if run:
            self.open_run_requested.emit(str(run))

    def _link_report_clicked(self) -> None:
        if self._need_author() or self._selected is None:
            return
        dialog = LinkReportDialog(self._tr, self._service.linkable_reports(), self._revisions, self)
        index = dialog.revision.findData(self._revision)
        dialog.revision.setCurrentIndex(max(index, 0))
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        v = dialog.values()
        if not v["run_id"]:
            return
        code = self.link_report(v["run_id"], v["revision_id"], reason=v["reason"])
        if code in ("PART_DIFFERS_FROM_REPORT", "REVISION_DIFFERS_FROM_REPORT"):
            self._confirm_mismatch(self._tr.t("parts.mismatch_report"),
                                   lambda reason: self.link_report(v["run_id"], v["revision_id"], reason=reason,
                                                                   accept_mismatch=True))

    def link_report(self, run_id: str, revision_id: str | None, *, reason: str = "",
                    accept_mismatch: bool = False) -> str | None:
        if self._selected is None:
            return "PART_NOT_FOUND"
        if self._need_author():
            return "AUTHOR_REQUIRED"
        try:
            self._service.link_report(run_id, self._selected, author=self._author(), revision_id=revision_id,
                                      reason=reason, accept_mismatch=accept_mismatch)
        except PartRecordError as exc:
            if exc.code.endswith("_DIFFERS_FROM_REPORT") and not accept_mismatch:
                return exc.code
            return self._error(exc)
        self._changed(self._tr.t("parts.report.linked"))
        return None

    def _unlink_report_clicked(self) -> None:
        run = _selected_data(self.report_table)
        if run is None or self._need_author():
            return
        t = self._tr.t
        reason, ok = QInputDialog.getText(self, t("parts.report.unlink"), t("parts.unlink_prompt"))
        if ok:
            self.unlink_report(str(run), reason)

    def unlink_report(self, run_id: str, reason: str) -> str | None:
        if self._need_author():
            return "AUTHOR_REQUIRED"
        try:
            self._service.unlink_report(run_id, author=self._author(), reason=reason)
        except PartRecordError as exc:
            return self._error(exc)
        self._changed(self._tr.t("parts.report.unlinked"))
        return None

    # -- new analysis from the card -----------------------------------------------------------------
    def start_analysis(self) -> bool:
        """Ask the main window to open New analysis for this part (and selected revision)."""
        if self._selected is None or self._need_author():
            return False
        part = self._service.parts.get_part(self._selected)
        if part is None:
            return False
        label = f"{part.raw_code} · {self._revision_text(self._revision)}"
        self.start_analysis_requested.emit(part.id, self._revision, self._author(), label)
        return True

    def wait_for_tasks(self) -> None:
        for task in list(self._tasks):
            task.wait()

    # -- texts ------------------------------------------------------------------------------------
    def retranslate(self) -> None:
        self.empty_overlay.set_text(self._tr.t("empty.parts"))
        t = self._tr.t
        self.heading.setText(t("nav.parts"))
        self.search.setPlaceholderText(t("parts.search"))
        self.new_button.setText(t("parts.new"))
        self.refresh_button.setText(t("history.refresh"))
        self.list_table.setHorizontalHeaderLabels([t(k) for k in LIST_COLUMNS])
        self.open_button.setText(t("history.open"))
        self.detail_header.back_button.setText(t("nav.parts"))
        self.analysis_button.setText(t("parts.start_analysis"))
        self.analysis_button.setToolTip(t("parts.start_analysis_tip"))
        self.upload_button.setText(t("parts.upload_drawing"))
        self.show_archived.setText(t("filter.archived_show"))
        self.archive_button.setText(t("archive.restore_button" if self._selected in self._archived
                                      else "archive.button"))
        self.upload_button.setToolTip(t("parts.upload_drawing_tip"))
        self.book_button.setText(t("pbook.button"))
        self.book_button.setToolTip(t("pbook.button_tip"))
        for i, key in enumerate(TAB_KEYS):
            self.tabs.setTabText(i, t(key))
        self.part_values.retranslate(self._tr)
        self.revision_values.retranslate(self._tr)
        self.comparison.retranslate()
        self.statistics.retranslate()
        self.revision_label.setText(t("drawings.revision"))
        self.add_revision_button.setText(t("drawings.new_revision"))
        self.drawings_note.setText("")  # 05L rev 2: secondary explanation in a tool tip
        self.drawings_note.hide()
        self.drawing_table.setToolTip(t("parts.drawings_note"))
        self.drawing_table.setHorizontalHeaderLabels([t(k) for k in DRAWING_COLUMNS])
        self.open_drawing_button.setText(t("parts.drawing.open"))
        self.import_button.setText(t("parts.import.button"))
        self.import_button.setToolTip(t("parts.import.tip"))
        self.unlink_drawing_button.setText(t("drawings.unlink"))
        self.reports_note.setText("")
        self.reports_note.hide()
        self.report_table.setToolTip(t("parts.reports_note"))
        self.report_table.setHorizontalHeaderLabels([t(k) for k in REPORT_COLUMNS])
        self.open_report_button.setText(t("parts.report.open"))
        self.link_report_button.setText(t("parts.report.link"))
        self.unlink_report_button.setText(t("parts.report.unlink"))
        self.note_edit.setPlaceholderText(t("parts.note.hint"))
        self.add_note_button.setText(t("parts.note.add"))
        self._render_list()
        if self._selected:
            self._render_card()


