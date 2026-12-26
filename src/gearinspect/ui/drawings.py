"""Drawings page (05C): upload and read a drawing on its own, inspect, correct, confirm, link to a part.

Nothing on this page is a verdict: a drawing is only evaluated together with a measurement report
(New analysis / Analyses). Every decision is logged per drawing document and applied to every later
reading or analysis of exactly that drawing.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any
from uuid import UUID

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from gearinspect.app.session import author as session_author
from gearinspect.app.drawings import DrawingView, GearDataReviewError, RequirementReviewError
from gearinspect.app.pipeline import DrawingOutcome, JobStatus
from gearinspect.app.services import AnalysisService
from gearinspect.domain.enums import DrawingSection, ReferencePlane, ValueOrigin, VerificationState
from gearinspect.domain.gear_data import KEY_ORDER, effective_fields
from gearinspect.domain.models import GearDataField, GearDataReview, Requirement
from gearinspect.domain.serialization import to_jsonable
from gearinspect.localization import Translator
from gearinspect.persistence.drawing_repository import DrawingRow
from gearinspect.domain.parts import ObjectType
from gearinspect.persistence.parts_repository import PartRecordError

from .art_widgets import EmptyOverlay
from . import param_display
from .analysis_filters import ArchiveDialog
from .common import heading, item, method_text, requirement_text
from .dialogs import GearValueDialog, ReviewDialog
from .gear_view import (
    GEAR_COLUMNS,
    NO_VALUE,
    evidence_dict,
    gear_name,
    gear_rows,
    gear_summary_lines,
    gear_value_text,
)
from .pdf_viewer import PdfViewer, ViewerWindow, open_viewer_window
from .svg_icons import icon
from .tasks import BackgroundTask
from .theme import tokens
from .widgets import DetailHeader, ListDetail, icon_button, session_label

_log = logging.getLogger(__name__)

LIST_COLUMNS = ("drawings.col.file", "drawings.col.part_read", "drawings.col.revision_read",
                "drawings.col.linked", "drawings.col.state", "drawings.col.date")
KNOWN_WARNINGS = ("READER_CANDIDATE_NOT_VALIDATED", "OCR_UNAVAILABLE", "SEVERAL_TABLES_ON_PAGE",
                  "GEAR_TABLE_WITHOUT_DRAWING")
REQUIREMENT_COLUMNS = ("results.col.parameter", "results.col.flank", "drawing.col.requirement",
                       "drawing.col.state", "drawings.col.source_text")


def _state_counts(view: DrawingView) -> dict[str, int]:
    """How many values/requirements are candidate, confirmed, entered by a person, or open."""
    counts = {"candidate": 0, "confirmed": 0, "entered": 0, "open": 0}
    for f in effective_fields(view.info) if view.info.gear_data is not None else ():
        if f.origin is ValueOrigin.CALCULATED or f.section is DrawingSection.CAPTION:
            continue
        if f.read_state in NO_VALUE:
            counts["open"] += 1
        elif f.verification_state is VerificationState.HUMAN_VERIFIED:
            counts["confirmed"] += 1
        elif f.origin is ValueOrigin.USER_ENTERED:
            counts["entered"] += 1
        else:
            counts["candidate"] += 1
    for r in view.requirements:
        if r.verification_state is VerificationState.HUMAN_VERIFIED:
            counts["confirmed"] += 1
        elif r.verification_state is VerificationState.CANDIDATE:
            counts["candidate"] += 1
        elif r.verification_state is not VerificationState.VERIFIED:
            counts["open"] += 1
    return counts


class DrawingsPage(QWidget):
    """List of drawings; the selected drawing's reading, decisions and part link."""

    drawings_changed = Signal()

    def __init__(self, tr: Translator, service: AnalysisService) -> None:
        super().__init__()
        self._tr = tr
        self._service = service
        self._rows: list[DrawingRow] = []
        self._links: dict[str, Any] = {}
        self._selected: str | None = None  # document id
        self._view: DrawingView | None = None
        self._selected_gear: str | None = None
        self._selected_req: str | None = None
        self._tasks: list[BackgroundTask] = []
        self._busy = False

        self.heading = heading(QLabel())
        self.upload_button = QPushButton()
        self.upload_button.setProperty("variant", "primary")
        self.upload_button.clicked.connect(self._choose_files)
        self.reread_button = QPushButton()
        self.reread_button.clicked.connect(lambda: self.reread_selected())
        self.refresh_button = QPushButton()
        self.refresh_button.clicked.connect(self.refresh)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.scope_note = QLabel()
        self.scope_note.setWordWrap(True)

        self.list_table = QTableWidget(0, len(LIST_COLUMNS))
        self.empty_overlay = EmptyOverlay(self.list_table, "drawing")
        self.list_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.list_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list_table.verticalHeader().setVisible(False)
        self.list_table.itemSelectionChanged.connect(self._on_select_drawing)

        # summary + part link
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.link_group = QGroupBox()
        self.link_state = QLabel()
        self.link_state.setWordWrap(True)
        self.part_combo = QComboBox()
        self.part_combo.setMinimumWidth(160)
        self.part_combo.currentIndexChanged.connect(self._fill_revisions)
        self.new_part_button = QPushButton()
        self.new_part_button.clicked.connect(self._new_part_clicked)
        self.revision_combo = QComboBox()
        self.revision_combo.setMinimumWidth(120)
        self.new_revision_button = QPushButton()
        self.new_revision_button.clicked.connect(self._new_revision_clicked)
        self.author_edit = session_label()  # 05L rev 2: read-only, the signed-in user
        self.reason_edit = QLineEdit()
        self.link_button = QPushButton()
        self.link_button.clicked.connect(self._link_clicked)
        self.unlink_button = QPushButton()
        self.unlink_button.clicked.connect(self._unlink_clicked)
        self.part_label, self.revision_label = QLabel(), QLabel()
        self.author_label, self.reason_label = QLabel(), QLabel()
        form = QFormLayout()
        part_row = QHBoxLayout()
        part_row.addWidget(self.part_combo, 1)
        part_row.addWidget(self.new_part_button)
        rev_row = QHBoxLayout()
        rev_row.addWidget(self.revision_combo, 1)
        rev_row.addWidget(self.new_revision_button)
        form.addRow(self.part_label, part_row)
        form.addRow(self.revision_label, rev_row)
        form.addRow(self.author_label, self.author_edit)
        form.addRow(self.reason_label, self.reason_edit)
        link_buttons = QHBoxLayout()
        link_buttons.addWidget(self.link_button)
        link_buttons.addWidget(self.unlink_button)
        link_buttons.addStretch(1)
        link_layout = QVBoxLayout(self.link_group)
        link_layout.addWidget(self.link_state)
        link_layout.addLayout(form)
        link_layout.addLayout(link_buttons)
        # 05L: the part link and revision form opens on demand (it used to sit on the page)
        self.link_dialog = QDialog(self)
        self.link_dialog.setModal(True)
        self.link_close = QPushButton()
        self.link_close.clicked.connect(self.link_dialog.accept)
        dialog_layout = QVBoxLayout(self.link_dialog)
        dialog_layout.addWidget(self.link_group)
        close_row = QHBoxLayout()
        close_row.addStretch(1)
        close_row.addWidget(self.link_close)
        dialog_layout.addLayout(close_row)
        self.link_summary = QLabel()
        self.link_summary.setObjectName("infoBanner")
        self.link_summary.setWordWrap(True)
        self.link_edit_button = QPushButton()
        self.link_edit_button.clicked.connect(self.open_link_dialog)
        link_row = QHBoxLayout()
        link_row.addWidget(self.link_summary, 1)
        link_row.addWidget(self.link_edit_button, 0, Qt.AlignmentFlag.AlignTop)
        summary_tab = QWidget()
        st = QVBoxLayout(summary_tab)
        st.addLayout(link_row)
        st.addWidget(self.summary)
        st.addStretch(1)
        summary_scroll = QScrollArea()
        summary_scroll.setWidgetResizable(True)
        summary_scroll.setWidget(summary_tab)

        # gear data
        self.gear_summary = QLabel()
        self.gear_summary.setWordWrap(True)
        self.gear_summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.gear_table = QTableWidget(0, len(GEAR_COLUMNS))
        self.gear_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.gear_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.gear_table.itemSelectionChanged.connect(self._on_select_gear)
        self.correct_gear_button = QPushButton()
        self.correct_gear_button.clicked.connect(self._correct_gear_clicked)
        self.confirm_gear_button = QPushButton()
        self.confirm_gear_button.clicked.connect(self._confirm_gear_clicked)
        self.add_gear_button = QPushButton()
        self.add_gear_button.clicked.connect(self._add_gear_clicked)
        gear_tab = QWidget()
        gt = QVBoxLayout(gear_tab)
        gt.addWidget(self.gear_summary)
        gt.addWidget(self.gear_table, 1)
        gear_buttons = QHBoxLayout()
        for b in (self.confirm_gear_button, self.correct_gear_button, self.add_gear_button):
            gear_buttons.addWidget(b)
        gear_buttons.addStretch(1)
        gt.addLayout(gear_buttons)

        # requirements (synthetic drawing format and readers that give requirements)
        self.req_summary = QLabel()
        self.req_summary.setWordWrap(True)
        self.req_table = QTableWidget(0, len(REQUIREMENT_COLUMNS))
        self.req_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.req_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.req_table.itemSelectionChanged.connect(self._on_select_requirement)
        self._symbols = param_display.SymbolDelegate(self)  # 05N: subscripts in the parameter column
        self.req_table.setItemDelegateForColumn(0, self._symbols)
        self.confirm_req_button = QPushButton()
        self.confirm_req_button.clicked.connect(self._confirm_requirement_clicked)
        req_tab = QWidget()
        rt = QVBoxLayout(req_tab)
        rt.addWidget(self.req_summary)
        rt.addWidget(self.req_table, 1)
        req_buttons = QHBoxLayout()
        req_buttons.addWidget(self.confirm_req_button)
        req_buttons.addStretch(1)
        rt.addLayout(req_buttons)

        # history: readings, decisions, links
        self.history_text = QLabel()
        self.history_text.setWordWrap(True)
        self.history_text.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.history_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        history_scroll = QScrollArea()
        history_scroll.setWidgetResizable(True)
        history_scroll.setWidget(self.history_text)

        self.tabs = QTabWidget()
        self.tabs.addTab(summary_scroll, "")
        self.tabs.addTab(gear_tab, "")
        self.tabs.addTab(req_tab, "")
        self.tabs.addTab(history_scroll, "")

        # evidence of the selected value on the drawing
        self.evidence_text = QLabel()
        self.evidence_text.setWordWrap(True)
        self.evidence_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.evidence_text.setMinimumWidth(120)
        self.viewer = PdfViewer(tr, self._render_page, self._page_count)  # 05L: the whole drawing, zoomable
        self.viewer.open_window_requested.connect(self.open_viewer_window)
        self._viewer_window: ViewerWindow | None = None
        self.evidence_panel = QWidget()
        ev_layout = QVBoxLayout(self.evidence_panel)
        ev_layout.setContentsMargins(0, 0, 0, 0)
        ev_layout.addWidget(self.evidence_text)
        ev_layout.addWidget(self.viewer, 1)
        self.tabs.setDocumentMode(True)
        self.lower = QSplitter(Qt.Orientation.Horizontal)
        self.lower.addWidget(self.tabs)
        self.lower.addWidget(self.evidence_panel)
        self.lower.setStretchFactor(0, 1)
        self.lower.setStretchFactor(1, 1)
        self.lower.setSizes([520, 520])
        # 05E: archive (hide; logged, never deleted)
        self._archived: set[str] = set()
        self.archive_button = QPushButton()
        self.archive_button.clicked.connect(self._archive_clicked)
        self.show_archived = QCheckBox()
        self.show_archived.toggled.connect(lambda _on: self.refresh())
        tk = tokens()
        # -- list screen (05L) --------------------------------------------------------------------
        self.upload_button.setObjectName("primary")
        self.upload_button.setIcon(icon("upload", "#ffffff", None, tk.icon_size))
        self.refresh_button.setIcon(icon("refresh-cw", tk.text, None, tk.icon_size))
        self.open_button = QPushButton()
        self.open_button.clicked.connect(self.open_selected)
        self.list_table.cellActivated.connect(lambda _r, _c: self.open_selected())
        self.list_table.cellDoubleClicked.connect(lambda _r, _c: self.open_selected())
        self.list_table.setAlternatingRowColors(True)
        self.list_table.setShowGrid(False)
        self.list_table.horizontalHeader().setStretchLastSection(True)
        self.scope_note.setObjectName("infoBanner")
        top = QHBoxLayout()
        top.addWidget(self.show_archived)
        top.addStretch(1)
        top.addWidget(self.refresh_button)
        top.addWidget(self.open_button)
        top.addWidget(self.upload_button)
        list_screen = QWidget()
        ll = QVBoxLayout(list_screen)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addLayout(top)
        ll.addWidget(self.scope_note)
        ll.addWidget(self.list_table, 1)
        # -- detail screen ----------------------------------------------------------------------------
        self.detail_header = DetailHeader()
        self.detail_header.back.connect(self.show_list)
        self.preview_toggle = icon_button("panel-right-close", checkable=True)
        self.preview_toggle.setChecked(True)
        self.preview_toggle.toggled.connect(self.set_preview_visible)
        for w in (self.reread_button, self.archive_button, self.preview_toggle):
            self.detail_header.actions.addWidget(w)
        detail_screen = QWidget()
        dl = QVBoxLayout(detail_screen)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.addWidget(self.detail_header)
        dl.addWidget(self.lower, 1)
        self.screens = ListDetail(list_screen, detail_screen)
        self.message.setObjectName("infoBanner")
        self.message.setVisible(False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.addWidget(self.heading)
        layout.addWidget(self.screens, 1)
        layout.addWidget(self.message)
        self.retranslate()

    # -- data ------------------------------------------------------------------------------------
    def refresh(self) -> None:
        self._archived = self._service.archived_ids(ObjectType.DRAWING)
        show = self.show_archived.isChecked()
        self._rows = [r for r in self._service.list_drawings() if show or r.document_id not in self._archived]
        self._links = self._service.drawing_links([r.document_id for r in self._rows])
        self._render_list()
        self._render_selected()

    def select_drawing(self, document_id: str) -> None:
        self._selected = str(document_id)
        self._selected_gear = self._selected_req = None
        self._render_list()
        self._render_selected()
        self.open_selected()

    def _on_select_drawing(self) -> None:
        rows = self.list_table.selectionModel().selectedRows()
        if rows and rows[0].row() < len(self._rows):
            doc = self._rows[rows[0].row()].document_id
            if doc != self._selected:
                self._selected = doc
                self._selected_gear = self._selected_req = None
                self._render_selected()

    def _row(self) -> DrawingRow | None:
        return next((r for r in self._rows if r.document_id == self._selected), None)

    def _link_text(self, document_id: str) -> str:
        t = self._tr.t
        link = self._links.get(document_id)
        if link is None or link.part is None:
            return t("drawings.unlinked")
        if link.revision is None:
            return t("drawings.linked_no_revision", part=link.part.raw_code)
        return t("history.part_revision", part=link.part.raw_code, revision=link.revision.revision_raw)

    def _render_list(self) -> None:
        t = self._tr.t
        self.list_table.blockSignals(True)
        self.list_table.clearSelection()
        self.list_table.setHorizontalHeaderLabels([t(k) for k in LIST_COLUMNS])
        self.list_table.setRowCount(len(self._rows))
        for i, r in enumerate(self._rows):
            info = r.reading.info if r.reading else None
            name = r.original_name + (f" · {t('drawings.synthetic')}" if r.synthetic else "")
            if r.document_id in self._archived:
                name += " · " + t("history.archived_tag")
            if r.reading is None:
                state = t("drawings.not_read")
            else:
                state = t("drawings.read_by", reader=r.reading.reader_version)
            values = (name, (info.part_number_raw if info else None) or "—",
                      (info.revision_raw if info else None) or "—", self._link_text(r.document_id), state,
                      r.imported_at[:16].replace("T", " "))
            for j, v in enumerate(values):
                self.list_table.setItem(i, j, item(v, r.document_id if j == 0 else None))
            if r.document_id == self._selected:
                self.list_table.selectRow(i)
        self.list_table.resizeColumnsToContents()
        self.list_table.blockSignals(False)

    def _render_selected(self) -> None:
        row = self._row()
        self.archive_button.setEnabled(row is not None)
        self.archive_button.setText(self._tr.t("archive.restore_button" if row is not None
                                               and row.document_id in self._archived else "archive.button"))
        self._view = self._service.drawing_view(row.document_id) if row is not None and row.reading else None
        self._render_summary(row)
        self._render_gear()
        self._render_requirements()
        self._render_history(row)
        self._render_evidence()

    def _render_summary(self, row: DrawingRow | None) -> None:
        t = self._tr.t
        view = self._view
        if row is None:
            self.summary.setText(t("drawings.none_selected") if self._rows else t("drawings.empty"))
        elif view is None:
            self.summary.setText(t("drawings.not_read_note", name=row.original_name))
        else:
            info = view.info
            counts = _state_counts(view)
            lines = [
                t("drawings.summary.file", name=row.original_name,
                  kind=t("drawings.synthetic") if row.synthetic else t("drawings.authorized")),
                t("drawings.summary.reading", reader=view.reading.reader_version,
                  time=view.reading.created_at[:16].replace("T", " "), count=view.reading_count),
                t("drawings.summary.identity", part=info.part_number_raw or "—",
                  revision=info.revision_raw or "—", name=info.part_name_raw or "—"),
                t("drawings.summary.gear_type", gear_type=t("gear_type." + info.gear_type.value)),
                t("drawings.summary.counts", **counts),
            ]
            if view.reading.warnings:
                lines.append(t("drawings.summary.warnings",
                               items="; ".join(self._warning_text(w) for w in view.reading.warnings)))
            if not info.part_number_raw or not info.revision_raw:
                lines.append(t("drawings.summary.unread_identity"))
            self.summary.setText("\n".join(lines))
        has_reading = view is not None
        self.link_group.setEnabled(has_reading)
        self.link_state.setText(t("drawings.link_state", state=self._link_text(row.document_id))
                                if row is not None else "")
        self.link_summary.setText(self.link_state.text() or t("drawings.none_selected"))
        self.link_edit_button.setEnabled(has_reading)
        self._render_header()
        if has_reading:  # the part lists are read only when a drawing can be linked
            self._fill_parts()

    def _warning_text(self, warning: str) -> str:
        code, _, where = warning.partition(":")
        if code not in KNOWN_WARNINGS:
            return warning  # shown as given by the reader
        text = self._tr.t("drawings.warning." + code)
        return f"{text} ({self._tr.t('drawings.warning.page', page=where[1:])})" if where.startswith("p") else text

    def _fill_parts(self) -> None:
        t = self._tr.t
        current = self.part_combo.currentData()
        link = self._links.get(self._selected or "")
        if link is not None and link.part is not None:
            current = link.part.id
        self.part_combo.blockSignals(True)
        self.part_combo.clear()
        self.part_combo.addItem(t("drawings.choose_part"), None)
        for p in self._service.parts.list_parts():
            self.part_combo.addItem(p.raw_code, p.id)
        index = self.part_combo.findData(current) if current else 0
        self.part_combo.setCurrentIndex(max(index, 0))
        self.part_combo.blockSignals(False)
        self._fill_revisions()

    def _fill_revisions(self) -> None:
        t = self._tr.t
        part_id = self.part_combo.currentData()
        link = self._links.get(self._selected or "")
        current = self.revision_combo.currentData()
        if link is not None and link.revision is not None and link.part is not None and link.part.id == part_id:
            current = link.revision.id
        self.revision_combo.blockSignals(True)
        self.revision_combo.clear()
        self.revision_combo.addItem(t("drawings.revision_unknown"), None)  # never chosen automatically
        if part_id:
            for r in self._service.parts.revisions(part_id):
                source = t("drawings.revision_source." + r.source)
                self.revision_combo.addItem(f"{r.revision_raw} ({source})", r.id)
        index = self.revision_combo.findData(current) if current else 0
        self.revision_combo.setCurrentIndex(max(index, 0))
        self.revision_combo.blockSignals(False)
        has_part = part_id is not None
        self.new_revision_button.setEnabled(has_part)
        self.link_button.setEnabled(has_part and not self._busy)
        self.unlink_button.setEnabled(link is not None and link.part is not None)

    def _render_gear(self) -> None:
        t = self._tr.t
        self.gear_table.blockSignals(True)
        self.gear_table.clearSelection()
        self.gear_table.setHorizontalHeaderLabels([t(k) for k in GEAR_COLUMNS])
        info = self._view.info if self._view else None
        if info is None or info.gear_data is None:
            self.gear_summary.setText(t("drawings.no_gear_data") if self._view else "")
            self.gear_table.setRowCount(0)
            self.gear_table.blockSignals(False)
            return
        rows = gear_rows(self._tr, info)
        self.gear_table.setRowCount(len(rows))
        for i, (field_id, values) in enumerate(rows):
            for j, v in enumerate(values):
                self.gear_table.setItem(i, j, item(v, field_id if j == 0 else None))
            if field_id == self._selected_gear:
                self.gear_table.selectRow(i)
        self.gear_summary.setText("\n".join(gear_summary_lines(self._tr, info)))
        self.gear_table.resizeColumnsToContents()
        self.gear_table.blockSignals(False)

    def _render_requirements(self) -> None:
        t = self._tr.t
        self.req_table.blockSignals(True)
        self.req_table.clearSelection()
        self.req_table.setHorizontalHeaderLabels([t(k) for k in REQUIREMENT_COLUMNS])
        reqs = self._view.requirements if self._view else ()
        self.req_summary.setText(t("drawings.requirements_note") if reqs else
                                 (t("drawings.no_requirements") if self._view else ""))
        self.req_table.setRowCount(len(reqs))
        for i, r in enumerate(reqs):
            d = to_jsonable(r)
            source = r.evidence[0].original_text if r.evidence else "—"
            self.req_table.setItem(i, 0, param_display.table_item(self._tr, r.parameter_id, data=str(r.id)))
            values = (t("flank." + r.flank.value), requirement_text(d),
                      t("state." + r.verification_state.value), source)
            for j, v in enumerate(values, start=1):
                self.req_table.setItem(i, j, item(v))
            if str(r.id) == self._selected_req:
                self.req_table.selectRow(i)
        self.req_table.resizeColumnsToContents()
        self.req_table.blockSignals(False)

    def _render_history(self, row: DrawingRow | None) -> None:
        t = self._tr.t
        if row is None:
            self.history_text.setText("")
            return
        lines = [t("drawings.history.readings")]
        for r in self._service.drawing_readings(row.document_id):
            lines.append("  " + t("drawings.history.reading", time=r.created_at[:19].replace("T", " "),
                                   reader=r.reader_version))
        if len(lines) == 1:
            lines.append("  —")
        lines.append(t("drawings.history.decisions"))
        decisions = self._service.drawing_decisions(row.document_id)
        for d in decisions:
            where = t("drawings.history.in_run", run=str(d.new_run_id)[:8]) if d.new_run_id else \
                t("drawings.history.on_page")
            what = d.slot.split("|")[2] if isinstance(d, GearDataReview) else d.requirement_key.split("|")[0]
            if isinstance(d, GearDataReview):
                what = f"{gear_name(self._tr, what)}: {d.entry.raw_value or '—'}"
            lines.append("  " + t("drawings.history.decision", time=d.created_at.isoformat()[:19].replace("T", " "),
                                   action=t("drawings.action." + d.action), what=what, author=d.author,
                                   reason=d.reason, where=where))
        if not decisions:
            lines.append("  —")
        lines.append(t("drawings.history.links"))
        links = self._service.drawing_link_history(row.document_id)
        parts = {p.id: p.raw_code for p in self._service.parts.list_parts()}
        for link in links:
            lines.append("  " + t("drawings.history.link", time=link["created_at"][:19].replace("T", " "),
                                   action=t("drawings.link_action." + link["action"]),
                                   part=parts.get(link["part_id"], "—") if link["part_id"] else "—",
                                   author=link["author"], reason=link["reason"] or "—"))
        if not links:
            lines.append("  —")
        self.history_text.setText("\n".join(lines))

    # -- selection and evidence ---------------------------------------------------------------------
    def _on_select_gear(self) -> None:
        rows = self.gear_table.selectionModel().selectedRows()
        if rows:
            self._selected_gear = self.gear_table.item(rows[0].row(), 0).data(Qt.ItemDataRole.UserRole)
            self._selected_req = None
        self._render_evidence()

    def _on_select_requirement(self) -> None:
        rows = self.req_table.selectionModel().selectedRows()
        if rows:
            self._selected_req = self.req_table.item(rows[0].row(), 0).data(Qt.ItemDataRole.UserRole)
            self._selected_gear = None
        self._render_evidence()

    def select_gear_field(self, field_id: str) -> None:
        self._selected_gear, self._selected_req = str(field_id), None
        self._render_gear()
        self._render_evidence()

    def select_requirement(self, requirement_id: str) -> None:
        self._selected_req, self._selected_gear = str(requirement_id), None
        self._render_requirements()
        self._render_evidence()

    def _gear_field(self) -> GearDataField | None:
        if self._view is None or self._view.info.gear_data is None or not self._selected_gear:
            return None
        return next((f for f in self._view.info.gear_data if str(f.id) == self._selected_gear), None)

    def _requirement(self) -> Requirement | None:
        if self._view is None or not self._selected_req:
            return None
        return next((r for r in self._view.requirements if str(r.id) == self._selected_req), None)

    def _render_evidence(self) -> None:
        t = self._tr.t
        gear, req = self._gear_field(), self._requirement()
        self.add_gear_button.setEnabled(self._view is not None and bool(self._view.info.sheets))
        self.correct_gear_button.setEnabled(gear is not None and gear.origin is not ValueOrigin.CALCULATED
                                            and gear.section is not DrawingSection.CAPTION)
        self.confirm_gear_button.setEnabled(
            gear is not None and gear.origin is ValueOrigin.DIRECT_READ and gear.read_state not in NO_VALUE
            and gear.verification_state is VerificationState.CANDIDATE and gear.section is not DrawingSection.CAPTION)
        self.confirm_req_button.setEnabled(req is not None and bool(req.evidence)
                                           and req.verification_state is VerificationState.CANDIDATE)
        row = self._row()
        self.reread_button.setEnabled(row is not None and not self._busy)
        self.upload_button.setEnabled(not self._busy)
        ev = (gear.evidence[0] if gear is not None and gear.evidence else
              req.evidence[0] if req is not None and req.evidence else None)
        if gear is None and req is None:
            self.evidence_text.setText(t("drawings.select_value") if self._view else "")
            self._show_page(row.document_id if row is not None else None, 0, None)
            return
        if ev is None:
            text = t("evidence.none")
            if gear is not None and gear.origin is ValueOrigin.CALCULATED:
                text = t("gear.calculated", sources=", ".join(gear.derived_from) or "—")
            self.evidence_text.setText(text)
            return
        bbox = ev.bbox
        region = f"{bbox.x0}, {bbox.y0} – {bbox.x1}, {bbox.y1}" if bbox else "—"
        state = (gear or req).verification_state.value  # type: ignore[union-attr]
        if gear is not None:
            self.evidence_text.setText(t("evidence.gear", page=ev.page_index + 1, region=region,
                                         text=ev.original_text, method=method_text(self._tr, ev.extraction_method),
                                         readings=" | ".join(gear.readings) if gear.readings else "—",
                                         origin=t("origin." + gear.origin.value), state=t("state." + state)))
        else:
            self.evidence_text.setText(t("evidence.requirement", page=ev.page_index + 1, region=region,
                                         text=ev.original_text, method=method_text(self._tr, ev.extraction_method),
                                         state=t("state." + state)))
        d = evidence_dict(ev)
        if not self._show_page(d["document_id"], d["page_index"], d.get("bbox"), d.get("rotation", 0)):
            self.evidence_text.setText(self.evidence_text.text() + "\n" + t("evidence.no_image"))

    # -- document viewer (05L) ----------------------------------------------------------------------
    def _show_page(self, document_id: str | None, page: int, bbox: dict[str, Any] | None,
                   rotation: int = 0) -> bool:
        if document_id is None:
            self.viewer.clear()
            return False
        if bbox is None and self.viewer.document_id == document_id:
            ok = True  # keep the page and zoom the person chose
        else:
            ok = self.viewer.show_evidence(document_id, page, bbox, rotation)
        if self._viewer_window is not None and self._viewer_window.isVisible():
            self._viewer_window.follow(self.viewer)
        return ok

    def _render_page(self, document_id: str, page: int, scale: float) -> bytes | None:
        return self._service.page_image(document_id, page, scale)

    def _page_count(self, document_id: str) -> int | None:
        return self._service.page_count(document_id)

    def open_viewer_window(self) -> ViewerWindow:
        self._viewer_window = open_viewer_window(self, self._tr, self.viewer, self._render_page, self._page_count,
                                                 self._tr.t("viewer.window_title"), self._viewer_window)
        return self._viewer_window

    def set_preview_visible(self, visible: bool) -> None:
        self.evidence_panel.setVisible(visible)
        self.preview_toggle.blockSignals(True)
        self.preview_toggle.setChecked(visible)
        self.preview_toggle.blockSignals(False)
        tk = tokens()
        self.preview_toggle.setIcon(icon("panel-right-close" if visible else "panel-right-open", tk.text, None,
                                         tk.icon_size))

    # -- list / detail screens (05L) ---------------------------------------------------------------
    def open_selected(self) -> None:
        if self._row() is not None:
            self.screens.show_detail()
            self._render_header()

    def show_list(self) -> None:
        self.screens.show_list()

    def open_link_dialog(self) -> None:
        if self._view is None:
            return
        self._fill_parts()
        self.link_dialog.setWindowTitle(self._tr.t("drawings.link_title"))
        self.link_dialog.exec()

    def _render_header(self) -> None:
        t = self._tr.t
        row = self._row()
        if row is None:
            self.detail_header.set(t("drawings.none_selected"))
            return
        kind = t("drawings.synthetic") if row.synthetic else t("drawings.authorized")
        self.detail_header.set(row.original_name, f"{kind} · {self._link_text(row.document_id)}")

    # -- reading (background) -------------------------------------------------------------------
    def _choose_files(self) -> None:
        names, _ = QFileDialog.getOpenFileNames(self, self._tr.t("drawings.upload"), "", "PDF (*.pdf)")
        if names:
            self.read_files([Path(n) for n in names])

    def read_files(self, paths: list[Path]) -> BackgroundTask | None:
        """Read drawings one after another in the background (one file at a time)."""
        if self._busy or not paths:
            return None
        return self._start(lambda: [(p, self._service.read_drawing(p)) for p in paths])

    def reread_selected(self) -> BackgroundTask | None:
        """Read the stored original of the selected drawing again; the new reading is added."""
        row = self._row()
        if self._busy or row is None:
            return None
        return self._start(lambda: [(Path(row.original_name), self._service.reread_drawing(row.document_id))])

    def _start(self, fn: Any) -> BackgroundTask:
        self._busy = True
        self._set_message(self._tr.t("drawings.reading"))
        self._render_evidence()
        task = BackgroundTask(fn, self)
        task.done.connect(self._read_done)
        self._tasks.append(task)
        task.start()
        return task

    def _read_done(self, results: list[tuple[Path, DrawingOutcome]] | None, error: object) -> None:
        t = self._tr.t
        self._busy = False
        self._tasks = [x for x in self._tasks if x.running]
        if error is not None or results is None:
            self._set_message(t("drawings.read_failed", name="—", reason=type(error).__name__))
            self._render_evidence()
            return
        lines, last = [], None
        for path, outcome in results:
            if outcome.status is JobStatus.DONE:
                last = str(outcome.document_id)
                key = "drawings.reused" if outcome.reused_reading else "drawings.read_ok"
                lines.append(t(key, name=path.name))
            else:
                reason = t("error." + (outcome.code or "INTERNAL_ERROR"))
                lines.append(t("drawings.read_failed", name=path.name, reason=reason))
        self._set_message("\n".join(lines))
        if last is not None:
            self._selected = last
            self._selected_gear = self._selected_req = None
        self.refresh()
        self.drawings_changed.emit()

    def wait_for_tasks(self) -> None:
        for task in list(self._tasks):
            task.wait()

    # -- decisions --------------------------------------------------------------------------------
    def _gear_current(self, f: GearDataField) -> str:
        return f"{gear_name(self._tr, f.key)}: {f.raw_value or '—'} → {gear_value_text(f)}"

    def _correct_gear_clicked(self) -> None:
        f = self._gear_field()
        if f is None:
            return
        dialog = GearValueDialog(self._tr, self._gear_current(f), self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.correct_gear(dialog.values())

    def _add_gear_clicked(self) -> None:
        info = self._view.info if self._view else None
        if info is None or not info.sheets:
            return
        t = self._tr.t
        choices = {
            "sheet": [(t("gear.sheet", n=i + 1, page=sh.page_index + 1), str(sh.id))
                      for i, sh in enumerate(info.sheets)],
            "parameter": [(gear_name(self._tr, k), k) for k in KEY_ORDER if k not in ("caption", "diameter_dimension")],
            "plane": [(t("plane." + p.value), p.value) for p in ReferencePlane],
        }
        dialog = GearValueDialog(self._tr, "—", self, choices=choices)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.correct_gear(dialog.values())

    def correct_gear(self, values: dict[str, Any]) -> bool:
        """Enter a gear value for the selected drawing (logged; no analysis is created or changed)."""
        if self._selected is None:
            return False
        kwargs: dict[str, Any] = {"raw_value": values.get("raw_value", ""), "author": values.get("author", ""),
                                  "reason": values.get("reason", "")}
        if values.get("parameter"):
            kwargs.update(sheet_id=UUID(values["sheet"]), key=values["parameter"],
                          plane=ReferencePlane(values.get("plane") or "UNSPECIFIED"))
        else:
            f = self._gear_field()
            if f is None:
                return False
            kwargs["field_id"] = f.id
        try:
            self._service.correct_drawing_value(self._selected, **kwargs)
        except GearDataReviewError as exc:
            self._set_message(self._tr.t("review.invalid", detail=str(exc)))
            return False
        return self._decided("drawings.corrected")

    def _confirm_gear_clicked(self) -> None:
        f = self._gear_field()
        if f is None:
            return
        dialog = ReviewDialog(self._tr, "confirm", self._gear_current(f), self, ocr_context=None)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.confirm_gear(dialog.values())

    def confirm_gear(self, values: dict[str, str]) -> bool:
        f = self._gear_field()
        if f is None or self._selected is None:
            return False
        try:
            self._service.confirm_drawing_value(self._selected, f.id, author=values.get("author", ""),
                                                reason=values.get("reason", ""))
        except GearDataReviewError as exc:
            self._set_message(self._tr.t("review.invalid", detail=str(exc)))
            return False
        return self._decided("drawings.confirmed")

    def _confirm_requirement_clicked(self) -> None:
        req = self._requirement()
        if req is None:
            return
        dialog = ReviewDialog(self._tr, "confirm", f"{param_display.text(self._tr, req.parameter_id)}: {requirement_text(to_jsonable(req))}",
                              self, ocr_context=None)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.confirm_requirement(dialog.values())

    def confirm_requirement(self, values: dict[str, str]) -> bool:
        req = self._requirement()
        if req is None or self._selected is None:
            return False
        try:
            self._service.confirm_drawing_requirement(self._selected, req.id, author=values.get("author", ""),
                                                      reason=values.get("reason", ""))
        except RequirementReviewError as exc:
            self._set_message(self._tr.t("review.invalid", detail=str(exc)))
            return False
        return self._decided("drawings.confirmed")

    def _decided(self, message: str) -> bool:
        self._set_message(self._tr.t(message))
        self._selected_gear = self._selected_req = None
        self.refresh()
        return True

    # -- archive (05E) ------------------------------------------------------------------------------
    def _archive_clicked(self) -> None:
        if self._selected is None:
            return
        archive = self._selected not in self._archived
        dialog = ArchiveDialog(self._tr, archive=archive, author=self._author(), parent=self)
        dialog.info_label.setText(self._tr.t("drawings.archive_info" if archive else "archive.info_restore"))
        if dialog.exec() == QDialog.DialogCode.Accepted:
            v = dialog.values()
            self.set_archived(archive, v["reason"], author=v["author"])

    def set_archived(self, archived: bool, reason: str, *, author: str | None = None) -> str | None:
        """Archive (hide) or restore the selected drawing; readings, links and analyses are unchanged."""
        if self._selected is None:
            return "NO_DRAWING"
        try:
            self._service.set_object_archived(ObjectType.DRAWING, self._selected, archived=archived,
                                              author=self._author() if author is None else author, reason=reason)
        except PartRecordError as exc:
            self._set_message(self._tr.t("parts.error." + exc.code, detail=exc.detail))
            return exc.code
        if archived:
            self.show_archived.setChecked(True)
        self._set_message(self._tr.t("archive.done_archive" if archived else "archive.done_restore"))
        self.refresh()
        return None

    # -- parts and revisions ----------------------------------------------------------------------
    def _author(self) -> str:
        return session_author()

    def _part_error(self, exc: PartRecordError) -> None:
        self._set_message(self._tr.t("drawings.part_error." + exc.code, detail=exc.detail))

    def _new_part_clicked(self) -> None:
        t = self._tr.t
        proposed = (self._view.info.part_number_raw if self._view else None) or ""
        code, ok = QInputDialog.getText(self, t("drawings.new_part"), t("drawings.new_part_prompt"), text=proposed)
        if not ok or not code.strip():
            return
        if self.create_part(code) == "PART_SIMILAR_EXISTS":
            similar = ", ".join(p.raw_code for p in self._service.parts.suggestions(code))
            answer = QMessageBox.question(self, t("drawings.new_part"), t("drawings.similar_confirm",
                                                                         code=code.strip(), similar=similar))
            if answer == QMessageBox.StandardButton.Yes:
                self.create_part(code, accept_similar=True)

    def create_part(self, code: str, *, accept_similar: bool = False) -> str | None:
        """Create a part; returns None or the refusal code (a similar code is only a suggestion)."""
        if not self._author():
            self._set_message(self._tr.t("session.no_user"))
            return "AUTHOR_REQUIRED"
        try:
            part = self._service.parts.create_part(code, created_by=self._author(), accept_similar=accept_similar)
        except PartRecordError as exc:
            if exc.code != "PART_SIMILAR_EXISTS":
                self._part_error(exc)
            return exc.code
        self._fill_parts()
        self.part_combo.setCurrentIndex(self.part_combo.findData(part.id))
        self._set_message(self._tr.t("drawings.part_created", code=part.raw_code))
        return None

    def _new_revision_clicked(self) -> None:
        t = self._tr.t
        proposed = (self._view.info.revision_raw if self._view else None) or ""
        text, ok = QInputDialog.getText(self, t("drawings.new_revision"), t("drawings.new_revision_prompt"),
                                        text=proposed)
        if ok and text.strip():
            self.add_revision(text)

    def add_revision(self, text: str) -> str | None:
        part_id = self.part_combo.currentData()
        if part_id is None or self._selected is None:
            return "PART_NOT_FOUND"
        if not self._author():
            self._set_message(self._tr.t("session.no_user"))
            return "AUTHOR_REQUIRED"
        try:
            rev = self._service.add_drawing_revision(self._selected, part_id, text, author=self._author())
        except PartRecordError as exc:
            self._part_error(exc)
            return exc.code
        self._fill_revisions()
        self.revision_combo.setCurrentIndex(self.revision_combo.findData(rev.id))
        self._set_message(self._tr.t("drawings.revision_added", revision=rev.revision_raw,
                                     source=self._tr.t("drawings.revision_source." + rev.source)))
        return None

    def _link_clicked(self) -> None:
        code = self.link()
        if code in ("PART_DIFFERS_FROM_DRAWING", "REVISION_DIFFERS_FROM_DRAWING"):
            t = self._tr.t
            answer = QMessageBox.question(self, t("drawings.link"), t("drawings.mismatch_confirm"))
            if answer == QMessageBox.StandardButton.Yes:
                self.link(accept_mismatch=True)

    def link(self, *, accept_mismatch: bool = False) -> str | None:
        """Link the selected drawing to the chosen part (and revision, if one is chosen)."""
        part_id = self.part_combo.currentData()
        if self._selected is None or part_id is None:
            return "PART_NOT_FOUND"
        try:
            self._service.link_drawing(self._selected, part_id, author=self._author(),
                                       revision_id=self.revision_combo.currentData(),
                                       reason=self.reason_edit.text(), accept_mismatch=accept_mismatch)
        except PartRecordError as exc:
            if not (exc.code.endswith("_DIFFERS_FROM_DRAWING") and not accept_mismatch):
                self._part_error(exc)
            return exc.code
        self._set_message(self._tr.t("drawings.linked"))
        self.refresh()
        return None

    def _unlink_clicked(self) -> None:
        self.unlink()

    def unlink(self) -> str | None:
        if self._selected is None:
            return None
        try:
            self._service.unlink_drawing(self._selected, author=self._author(), reason=self.reason_edit.text())
        except PartRecordError as exc:
            self._part_error(exc)
            return exc.code
        self._set_message(self._tr.t("drawings.unlinked_done"))
        self.refresh()
        return None

    # -- texts --------------------------------------------------------------------------------------
    def _set_message(self, text: str) -> None:
        self.message.setText(text)
        self.message.setVisible(bool(text))

    def retranslate(self) -> None:
        self.empty_overlay.set_text(self._tr.t("empty.drawings"))
        t = self._tr.t
        self.heading.setText(t("nav.drawings"))
        self.upload_button.setText(t("drawings.upload"))
        self.reread_button.setText(t("drawings.reread"))
        self.reread_button.setToolTip(t("drawings.reread_tip"))
        self.refresh_button.setText(t("history.refresh"))
        self.show_archived.setText(t("filter.archived_show"))
        self.scope_note.setText(t("drawings.scope_note"))
        self.scope_note.setToolTip(t("drawings.scope_note_tip"))
        for i, key in enumerate(("drawings.tab.summary", "drawings.tab.gear", "drawings.tab.requirements",
                                 "drawings.tab.history")):
            self.tabs.setTabText(i, t(key))
        self.link_group.setTitle(t("drawings.link_group"))
        self.link_edit_button.setText(t("drawings.link_edit"))
        self.link_close.setText(t("common.close"))
        self.open_button.setText(t("history.open"))
        self.detail_header.back_button.setText(t("nav.drawings"))
        self.preview_toggle.setToolTip(t("viewer.toggle"))
        self.preview_toggle.setAccessibleName(t("viewer.toggle"))
        self.viewer.retranslate()
        self.part_label.setText(t("drawings.part"))
        self.revision_label.setText(t("drawings.revision"))
        self.author_label.setText(t("review.author"))
        self.author_edit.setText(session_author())
        self.reason_label.setText(t("drawings.reason"))
        self.reason_edit.setPlaceholderText(t("drawings.reason_hint"))
        self.new_part_button.setText(t("drawings.new_part"))
        self.new_revision_button.setText(t("drawings.new_revision"))
        self.link_button.setText(t("drawings.link"))
        self.unlink_button.setText(t("drawings.unlink"))
        self.correct_gear_button.setText(t("gear.correct_button"))
        self.confirm_gear_button.setText(t("gear.confirm_button"))
        self.add_gear_button.setText(t("gear.add_button"))
        self.confirm_req_button.setText(t("drawing.confirm_button"))
        self._render_list()
        self._render_selected()
