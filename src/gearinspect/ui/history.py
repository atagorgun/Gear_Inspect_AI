"""History: runs, per-row results, drawing requirements, source evidence, corrections and Excel export."""

from __future__ import annotations

import logging
from html import escape
from pathlib import Path
from typing import Any
from uuid import UUID

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QToolButton,
    QScrollArea,
    QSplitter,
    QTableWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from gearinspect.app.session import author as session_author
from gearinspect.ai.provider import AICancelled
from gearinspect.app import analysis_list, measurement_view, verdict_layers
from gearinspect.app.analysis_list import RunFilter, RunRow
from gearinspect.app.corrections import Changes, CorrectionError, plan_verify_all
from gearinspect.app.drawings import GearDataReviewError, RequirementReviewError
from gearinspect.app.pipeline import JobStatus
from gearinspect.app.services import AnalysisService
from gearinspect.domain.enums import DrawingSection, ReferencePlane, ValueOrigin
from gearinspect.domain.gear_data import KEY_ORDER
from gearinspect.domain.models import DrawingInfo, GearDataField
from gearinspect.domain.notation import sort_key as param_sort_key
from gearinspect.domain.serialization import from_jsonable
from gearinspect.localization import SUPPORTED_LANGUAGES, Translator
from gearinspect.persistence.parts_repository import PartRecordError
from gearinspect.persistence.repository import RunSummary

from .art_widgets import EmptyOverlay
from . import param_display
from .common import FINAL_TONE, NUMERIC_TONE, device_info_text, distance_text, drawing_summary_text, \
    final_tooltip, heading, item, layer_counts_text, layer_verdict_text, layers_text, limits_text, \
    method_text, feedback_text, numeric_summary_text, percent, requirement_text, tone_item
from .gear_view import (
    GEAR_COLUMNS,
    NO_VALUE as _NO_VALUE,
    evidence_dict,
    gear_name,
    gear_rows,
    gear_summary_lines,
    gear_tolerance_text,
    gear_value_text,
)
from .analysis_filters import ArchiveDialog, FilterPanel, LabelsDialog
from gearinspect.app import reading_summary

from .dialogs import ExplanationDialog, GearValueDialog, MeasurementDialog, ReviewDialog, ToothDialog, explanation_text
from .pdf_viewer import PdfViewer, ViewerWindow, open_viewer_window
from .svg_icons import icon
from .commentary import CommentaryPanel
from .standard_check import RulesDialog, StandardPanel
from .verify_all import VerifyAllDialog
from .library import document_window
from .overview import OverviewPanel
from .tasks import BackgroundTask
from .theme import tokens
from .widgets import DetailHeader, ListDetail, icon_button, set_tone

_log = logging.getLogger(__name__)
RUN_COLUMNS = ("history.col.date", "history.col.data", "history.col.program", "history.col.drawing",
               "history.col.device", "history.col.human", "history.col.scope", "history.col.rows",
               "history.col.part", "history.col.file")
SORT_BY_COLUMN = ("date", "data", "program", "drawing", "device", "human", "scope", "rows", "part", "file")
RECORD_COLUMNS = ("records.col.time", "records.col.kind", "records.col.author", "records.col.detail")
CARD_KEYS = ("device", "program", "drawing", "human")  # 04E: report-limit and drawing layers apart
TONES = {"OK": "ok", "NOK": "danger", "REVIEW_REQUIRED": "warning", "INSUFFICIENT_DATA": "warning",
         "UNKNOWN": "muted", "PENDING": "muted"}


def _tone(code: str | None) -> str:
    return TONES.get(code or "", "muted")


class VerdictCard(QFrame):
    """One of the three separate verdict cards (05E): title, verdict text, a muted note."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("verdictCard")
        self.title = QLabel()
        self.title.setObjectName("sectionTitle")
        self.title.setWordWrap(True)  # 04E: four cards side by side must fit common screens
        self.value = QLabel()
        self.value.setObjectName("verdictValue")
        self.value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.note = QLabel()
        self.note.setObjectName("muted")
        self.note.setWordWrap(True)
        self.note.setVisible(False)  # P5: the scope and counts are the card's tooltip
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 8)
        layout.setSpacing(3)
        layout.addWidget(self.title)
        value_row = QHBoxLayout()
        value_row.addWidget(self.value)
        value_row.addStretch(1)
        layout.addLayout(value_row)
        layout.addWidget(self.note)
        layout.addStretch(1)

    def show_verdict(self, title: str, text: str, code: str | None, note: str) -> None:
        self.title.setText(title)
        self.value.setText(text)
        set_tone(self.value, _tone(code))
        set_tone(self, _tone(code))
        self.note.setText(note)
        self.setToolTip(note)


# P4: three separate views per measurement: numeric comparison, data state, final decision
RESULT_COLUMNS = ("results.col.parameter", "results.col.group", "results.col.tooth", "results.col.flank", "results.col.raw",
                  "results.col.limits", "results.col.device", "results.col.numeric", "results.col.usage",
                  "results.col.remaining", "results.col.data", "results.col.final", "results.col.reasons")
# P5: the order on screen (logical columns keep their places): value and limits, then the numeric result,
# the verification state and the final decision side by side; group, device and reasons last
RESULT_VISUAL_ORDER = ("parameter", "tooth", "flank", "raw", "limits", "numeric", "data", "final", "usage",
                       "remaining", "device", "group", "reasons")
DRAWING_COLUMNS = ("results.col.parameter", "results.col.flank", "drawing.col.requirement",
                   "drawing.col.limits", "drawing.col.state", "results.col.raw", "drawing.col.report_limits",
                   "results.col.verdict", "results.col.reasons")


class HistoryPage(QWidget):
    refresh_requested = Signal()
    run_created = Signal(str)  # a correction produced a new run
    ask_assistant_requested = Signal(str)  # 05K: run id - the assistant with this analysis as scope

    def __init__(self, tr: Translator, service: AnalysisService) -> None:
        super().__init__()
        self._tr = tr
        self._service = service
        self._runs: list[RunRow] = []  # rows of the current page
        self._all: list[RunRow] = []  # every row loaded (05E)
        self._filtered: list[RunRow] = []
        self._filter = RunFilter()
        self._explain_task: BackgroundTask | None = None
        self._sort = ("date", True)
        self._page = 0
        self._links: dict[str, Any] = {}
        self._selected_id: str | None = None
        self._selected_obs: str | None = None
        self._selected_req: str | None = None  # drawing requirement selected in the drawing tab
        self._drawing_rows: list[tuple[str, str | None]] = []  # (requirement id, observation id)
        self._selected_gear: str | None = None  # drawing gear data field selected in the gear tab
        self._gear_info: DrawingInfo | None = None
        self._snapshot: dict[str, Any] | None = None
        self._message: str = ""
        self._tasks: list[BackgroundTask] = []
        self.last_explanation: str | None = None

        self.heading = heading(QLabel())
        self.refresh = QPushButton()
        self.refresh.clicked.connect(self.refresh_requested)
        self.runs_table = QTableWidget(0, len(RUN_COLUMNS))
        self.empty_overlay = EmptyOverlay(self.runs_table, "chart")
        self.runs_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.runs_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.runs_table.itemSelectionChanged.connect(self._on_select_run)
        header = self.runs_table.horizontalHeader()
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(True)
        header.sectionClicked.connect(self._on_header_clicked)
        # part and file name stand beside the date; the stored column order (sorting, export) is unchanged
        for name, place in (("history.col.part", 1), ("history.col.file", 2)):
            header.moveSection(header.visualIndex(RUN_COLUMNS.index(name)), place)
        header.moveSection(header.visualIndex(RUN_COLUMNS.index("history.col.scope")), len(RUN_COLUMNS) - 1)
        # 05E list bar: search, filter panel, counts and paging
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _t: self._apply_filter())
        self.filter_toggle = QToolButton()
        self.filter_toggle.setCheckable(True)
        self.filter_panel = FilterPanel(tr)
        self.filter_panel.setVisible(False)
        self.filter_panel.changed.connect(self._apply_filter)
        self.filter_toggle.toggled.connect(self.filter_panel.setVisible)
        self.count_label = QLabel()
        self.count_label.setObjectName("muted")
        self.prev_page = QToolButton()
        self.prev_page.setText("‹")
        self.prev_page.clicked.connect(lambda: self.go_to_page(self._page - 1))
        self.next_page = QToolButton()
        self.next_page.setText("›")
        self.next_page.clicked.connect(lambda: self.go_to_page(self._page + 1))
        self.page_label = QLabel()
        # 05E detail: three separate verdict cards, labels and archive
        self.cards = {key: VerdictCard() for key in CARD_KEYS}
        self.labels_text = QLabel()
        self.labels_text.setObjectName("muted")
        self.labels_text.setWordWrap(True)
        self.labels_button = QPushButton()
        self.labels_button.clicked.connect(self._labels_clicked)
        self.archive_button = QPushButton()
        self.archive_button.clicked.connect(self._archive_clicked)
        self.records_table = QTableWidget(0, len(RECORD_COLUMNS))
        self.records_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._author = ""  # last self-reported name used on this page
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.results_table = QTableWidget(0, len(RESULT_COLUMNS))
        self.results_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.results_table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)  # P4: bulk confirm
        self.results_table.itemSelectionChanged.connect(self._on_select_row)
        order_header = self.results_table.horizontalHeader()
        for position, name in enumerate(RESULT_VISUAL_ORDER):
            order_header.moveSection(order_header.visualIndex(RESULT_COLUMNS.index("results.col." + name)), position)
        self._symbols = param_display.SymbolDelegate(self)  # 05N: real subscripts in the parameter column
        self.results_table.setItemDelegateForColumn(0, self._symbols)
        self.drawing_summary = QLabel()
        self.drawing_summary.setWordWrap(True)
        self.drawing_summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.drawing_table = QTableWidget(0, len(DRAWING_COLUMNS))
        self.drawing_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.drawing_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.drawing_table.itemSelectionChanged.connect(self._on_select_requirement)
        self.drawing_table.setItemDelegateForColumn(0, self._symbols)
        drawing_tab = QWidget()
        dt_layout = QVBoxLayout(drawing_tab)
        dt_layout.setContentsMargins(0, 0, 0, 0)
        summary_scroll = QScrollArea()
        summary_scroll.setWidgetResizable(True)
        summary_scroll.setFrameShape(QFrame.Shape.NoFrame)
        summary_scroll.setWidget(self.drawing_summary)
        drawing_split = QSplitter(Qt.Orientation.Vertical)
        drawing_split.addWidget(summary_scroll)
        drawing_split.addWidget(self.drawing_table)
        drawing_split.setStretchFactor(1, 1)
        drawing_split.setSizes([110, 300])
        dt_layout.addWidget(drawing_split, 1)
        # 04E: the report-limit layer named above its rows (counts, missing, unverified, rule, uncertainty)
        self.layers_text = QLabel()
        self.layers_text.setObjectName("muted")
        self.layers_text.setWordWrap(True)
        self.layers_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        report_split = QWidget()  # measurements tab: the table (the layer text is in the overview)
        rs_layout = QVBoxLayout(report_split)
        rs_layout.setContentsMargins(0, 6, 0, 0)
        rs_layout.addWidget(self.results_table)
        self.tabs = QTabWidget()
        self.gear_summary = QLabel()
        self.gear_summary.setWordWrap(True)
        self.gear_summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.gear_table = QTableWidget(0, len(GEAR_COLUMNS))
        self.gear_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.gear_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.gear_table.itemSelectionChanged.connect(self._on_select_gear)
        gear_tab = QWidget()
        gt_layout = QVBoxLayout(gear_tab)
        gt_layout.setContentsMargins(0, 0, 0, 0)
        gt_layout.addWidget(self.gear_summary)
        gt_layout.addWidget(self.gear_table, 1)
        drawing_page = QSplitter(Qt.Orientation.Vertical)
        drawing_page.addWidget(drawing_tab)
        drawing_page.addWidget(gear_tab)
        self.commentary = CommentaryPanel(tr, service)  # 05K: stored AI commentary of this analysis
        self.commentary.ask_assistant_requested.connect(self.ask_assistant_requested)
        self.commentary.generated.connect(lambda _id: self._render_assessment())
        self.commentary.setMinimumHeight(260)
        self.correct_gear_button = QPushButton()
        self.correct_gear_button.clicked.connect(self._correct_gear_clicked)
        self.confirm_gear_button = QPushButton()
        self.confirm_gear_button.clicked.connect(self._confirm_gear_clicked)
        self.add_gear_button = QPushButton()
        self.add_gear_button.clicked.connect(self._add_gear_clicked)
        self.confirm_requirement_button = QPushButton()
        self.confirm_requirement_button.clicked.connect(self._confirm_requirement_clicked)
        self.attach_drawing_button = QPushButton()
        self.attach_drawing_button.clicked.connect(self._attach_drawing_clicked)

        self.evidence_text = QLabel()
        self.evidence_text.setWordWrap(True)
        self.evidence_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        # 05L: the stored source page in a zoomable viewer; a selected row's region is outlined
        self.viewer = PdfViewer(tr, self._render_page, self._page_count)
        self.viewer.open_window_requested.connect(self.open_viewer_window)
        self._viewer_window: ViewerWindow | None = None
        self.confirm_button = QPushButton()
        self.confirm_button.clicked.connect(lambda: self._review("confirm"))
        self.correct_button = QPushButton()
        self.correct_button.clicked.connect(lambda: self._review("correct"))
        # P4: a tooth number for one table column, and confirming several selected values at once
        self.assign_tooth_button = QPushButton()
        self.assign_tooth_button.clicked.connect(self._assign_tooth_clicked)
        self.bulk_confirm_button = QPushButton()
        self.bulk_confirm_button.clicked.connect(self._bulk_confirm_clicked)
        self.export_language = QComboBox()
        self.export_language.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        for code in SUPPORTED_LANGUAGES:
            self.export_language.addItem(code, code)
        self.export_button = QPushButton()
        self.export_button.clicked.connect(self._export_clicked)
        self.export_list_button = QPushButton()  # 05I: the list as filtered, one row per analysis
        self.export_list_button.clicked.connect(self._export_list_clicked)
        self.explain_button = QPushButton()
        self.explain_button.clicked.connect(self.explain_selected)
        self.cross_check_button = QPushButton()
        self.cross_check_button.clicked.connect(self.cross_check_selected)
        self.message = QLabel()
        self.message.setWordWrap(True)

        self.message.setObjectName("infoBanner")
        self.message.setVisible(False)
        tk = tokens()
        # -- list screen (05L): full width; double-click or Enter opens the detail screen --------
        self.refresh.setIcon(icon("refresh-cw", tk.text, None, tk.icon_size))
        self.filter_toggle.setIcon(icon("funnel", tk.text, tk.accent_hover, tk.icon_size))
        self.filter_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.filter_toggle.setObjectName("button")
        self.search.addAction(icon("search", tk.text_muted, None, tk.icon_size), QLineEdit.ActionPosition.LeadingPosition)
        self.open_button = QPushButton()
        self.open_button.setObjectName("primary")
        self.open_button.clicked.connect(self.open_selected)
        self.runs_table.cellActivated.connect(lambda _r, _c: self.open_selected())
        self.runs_table.cellDoubleClicked.connect(lambda _r, _c: self.open_selected())
        self.runs_table.setAlternatingRowColors(True)
        self.runs_table.verticalHeader().hide()
        self.runs_table.setShowGrid(False)
        self.runs_table.setWordWrap(False)
        self.runs_table.horizontalHeader().setStretchLastSection(True)
        list_bar = QHBoxLayout()
        list_bar.addWidget(self.search, 1)
        list_bar.addWidget(self.filter_toggle)
        list_bar.addWidget(self.refresh)
        list_bar.addWidget(self.open_button)
        page_bar = QHBoxLayout()
        page_bar.addWidget(self.count_label, 1)
        page_bar.addWidget(self.export_list_button)
        page_bar.addWidget(self.prev_page)
        page_bar.addWidget(self.page_label)
        page_bar.addWidget(self.next_page)
        list_screen = QWidget()
        up_layout = QVBoxLayout(list_screen)
        up_layout.setContentsMargins(0, 0, 0, 0)
        up_layout.addLayout(list_bar)
        up_layout.addWidget(self.filter_panel)
        up_layout.addWidget(self.runs_table, 1)
        up_layout.addLayout(page_bar)
        self.runs_table.setMinimumHeight(110)
        self.verify_all_button = QPushButton()
        self.verify_all_button.setObjectName("primary")
        self.verify_all_button.clicked.connect(self._verify_all_clicked)
        #: set by the main window: whether an assessment of a version is queued or being written
        self.assessment_pending: Any = lambda _run_id: False
        # -- detail screen: header, then overview | measurements | drawing | document | history ----
        self.detail_header = DetailHeader()
        self.detail_header.back.connect(self.show_list)
        self.preview_toggle = icon_button("panel-right-close", checkable=True)
        self.preview_toggle.setChecked(True)
        self.preview_toggle.toggled.connect(self.set_preview_visible)
        for w in (self.verify_all_button, self.export_language, self.export_button, self.attach_drawing_button,
                  self.preview_toggle):
            self.detail_header.actions.addWidget(w)
        self.summary.setObjectName("muted")
        self.summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.summary.setWordWrap(True)
        self.overview = OverviewPanel(tr, [self.cards[key] for key in CARD_KEYS],
                                      [self.summary, self.layers_text, self.commentary])
        self.overview.regenerate_requested.connect(self._regenerate_assessment)
        self.overview.source_requested.connect(self._open_library_source)
        history_page = QWidget()
        hp_layout = QVBoxLayout(history_page)
        hp_layout.setContentsMargins(0, 6, 0, 0)
        tag_row = QHBoxLayout()
        tag_row.addWidget(self.labels_text, 1)
        tag_row.addWidget(self.labels_button)
        tag_row.addWidget(self.archive_button)
        hp_layout.addLayout(tag_row)
        hp_layout.addWidget(self.records_table, 1)
        self.document_page = QWidget()  # the viewer moves here while this tab is open
        self._document_layout = QVBoxLayout(self.document_page)
        self._document_layout.setContentsMargins(0, 6, 0, 0)
        self.standard = StandardPanel(tr, service)  # final round: a fifth, separate result
        self.standard.rules_requested.connect(self.open_standard_rules)
        for page in (self.overview, report_split, drawing_page, self.document_page, self.standard, history_page):
            self.tabs.addTab(page, "")
        self.tabs.setDocumentMode(True)
        # only the actions of the open tab are shown (report values, drawing requirements, gear data)
        actions = QVBoxLayout()
        self._action_rows: list[QWidget] = []
        for group in ((self.confirm_button, self.correct_button, self.assign_tooth_button, self.bulk_confirm_button,
                       self.cross_check_button, self.explain_button),
                      (self.confirm_requirement_button,),
                      (self.confirm_gear_button, self.correct_gear_button, self.add_gear_button)):
            holder = QWidget()
            row = QHBoxLayout(holder)
            row.setContentsMargins(0, 0, 0, 0)
            for button in group:
                row.addWidget(button)
            row.addStretch(1)
            actions.addWidget(holder)
            self._action_rows.append(holder)
        self.evidence_panel = QWidget()
        ev_layout = QVBoxLayout(self.evidence_panel)
        ev_layout.setContentsMargins(0, 0, 0, 0)
        ev_layout.addWidget(self.evidence_text)
        ev_layout.addWidget(self.viewer, 1)
        self._evidence_layout = ev_layout
        self.evidence_text.setMinimumWidth(120)
        self.lower = QSplitter(Qt.Orientation.Horizontal)
        self.lower.addWidget(self.tabs)
        self.lower.addWidget(self.evidence_panel)
        self.lower.setStretchFactor(0, 3)
        self.lower.setStretchFactor(1, 2)
        self.lower.setSizes([720, 420])
        self.tabs.currentChanged.connect(self._show_tab_actions)
        self._show_tab_actions(0)
        details = QWidget()
        d_layout = QVBoxLayout(details)
        d_layout.setContentsMargins(0, 0, 0, 0)
        d_layout.setSpacing(8)
        d_layout.addWidget(self.detail_header)
        d_layout.addWidget(self.lower, 1)
        d_layout.addLayout(actions)  # P5: the actions of the open tab, on their own line
        self.screens = ListDetail(list_screen, details)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.addWidget(self.heading)
        layout.addWidget(self.screens, 1)
        layout.addWidget(self.message)

    # -- data ------------------------------------------------------------------
    def set_runs(self, runs: list[RunSummary]) -> None:
        """Show exactly the given runs (with their part link, labels and archive state)."""
        self._set_rows(self._service.analysis_index([r.id for r in runs]) if runs else [])

    def reload(self) -> None:
        """Load every run (05E list). Reads no snapshot; the selected run stays selected."""
        self._set_rows(self._service.analysis_index())

    def _set_rows(self, rows: list[RunRow]) -> None:
        self._all = rows
        parts = sorted({(r.part_id, r.part_code) for r in rows if r.part_id and r.part_code},
                       key=lambda p: p[1].casefold())
        vendors = sorted({r.vendor for r in rows if r.vendor}, key=str.casefold)
        self.filter_panel.blockSignals(True)
        self.filter_panel.set_choices(list(parts), vendors, self._service.label_names())
        self.filter_panel.blockSignals(False)
        self._apply_filter(keep_page=True)

    def _apply_filter(self, keep_page: bool = False) -> None:
        self._filter = self.filter_panel.value(self.search.text())
        filtered = analysis_list.filter_rows(self._all, self._filter)
        self._filtered = analysis_list.sort_rows(filtered, *self._sort)
        if not keep_page:
            self._page = 0
        self._page = min(self._page, analysis_list.page_count(len(self._filtered)) - 1)
        self._render()

    def set_filter(self, f: RunFilter) -> None:
        self.search.blockSignals(True)
        self.search.setText(f.text)
        self.search.blockSignals(False)
        self.filter_panel.set_value(f)  # emits changed -> _apply_filter

    def sort_by(self, key: str, descending: bool | None = None) -> None:
        if descending is None:
            descending = not self._sort[1] if self._sort[0] == key else key in ("date", "rows")
        self._sort = (key, descending)
        self._apply_filter(keep_page=True)

    def _on_header_clicked(self, column: int) -> None:
        self.sort_by(SORT_BY_COLUMN[column])

    def go_to_page(self, index: int) -> None:
        self._page = min(max(index, 0), analysis_list.page_count(len(self._filtered)) - 1)
        self._render()

    @property
    def filtered_rows(self) -> list[RunRow]:
        return list(self._filtered)

    def _part_text(self, row: RunRow) -> str:
        if row.part_code is None:
            return self._tr.t("history.part_unlinked")
        if row.revision is not None:
            return self._tr.t("history.part_revision", part=row.part_code, revision=row.revision)
        return row.part_code

    def select_run(self, run_id: str) -> None:
        self._selected_id = run_id
        self._selected_obs = None
        self._selected_req = None
        self._selected_gear = None
        self._reveal(run_id)
        self._render()
        self.open_selected()

    def _reveal(self, run_id: str) -> None:
        """Make sure the run is in the list: clear filters it does not pass and go to its page."""
        row = next((r for r in self._all if r.id == run_id), None)
        if row is None:
            return
        if not analysis_list.matches(row, self._filter):
            self.search.blockSignals(True)
            self.search.clear()
            self.search.blockSignals(False)
            target = RunFilter(archived=analysis_list.ArchivedFilter.SHOW if row.archived
                               else analysis_list.ArchivedFilter.HIDE)
            self.filter_panel.blockSignals(True)
            self.filter_panel.set_value(target)
            self.filter_panel.blockSignals(False)
            self._filter = target
            self._filtered = analysis_list.sort_rows(analysis_list.filter_rows(self._all, target), *self._sort)
        index = next((i for i, r in enumerate(self._filtered) if r.id == run_id), 0)
        self._page = index // analysis_list.PAGE_SIZE

    def _on_select_run(self) -> None:
        rows = self.runs_table.selectionModel().selectedRows()
        if rows:
            new_id = self._runs[rows[0].row()].id
            if new_id != self._selected_id:
                self._selected_id, self._selected_obs, self._selected_req = new_id, None, None
                self._selected_gear = None
            self._render_details()

    def _on_select_row(self) -> None:
        rows = self.results_table.selectionModel().selectedRows()
        if rows:
            self._selected_obs = self.results_table.item(rows[0].row(), 0).data(Qt.ItemDataRole.UserRole)
            self._selected_req = self._selected_gear = None
        self._render_evidence()

    def _on_select_requirement(self) -> None:
        rows = self.drawing_table.selectionModel().selectedRows()
        if rows and rows[0].row() < len(self._drawing_rows):
            self._selected_req, self._selected_obs = self._drawing_rows[rows[0].row()]
            self._selected_gear = None
        self._render_evidence()

    def _on_select_gear(self) -> None:
        rows = self.gear_table.selectionModel().selectedRows()
        if rows:
            self._selected_gear = self.gear_table.item(rows[0].row(), 0).data(Qt.ItemDataRole.UserRole)
            self._selected_req = self._selected_obs = None
        self._render_evidence()

    def select_gear_field(self, field_id: str) -> None:
        """Select a gear data row by field id (used by tests)."""
        for i in range(self.gear_table.rowCount()):
            if self.gear_table.item(i, 0).data(Qt.ItemDataRole.UserRole) == field_id:
                self.tabs.setCurrentIndex(2)
                self.gear_table.selectRow(i)
                self._selected_gear = field_id
                self._selected_req = self._selected_obs = None
                self._render_evidence()
                return

    def select_requirement(self, requirement_id: str) -> None:
        """Select the first drawing row of a requirement (used by tests and after a confirmation)."""
        for i, (req_id, _obs) in enumerate(self._drawing_rows):
            if req_id == requirement_id:
                self.tabs.setCurrentIndex(1)
                self.drawing_table.selectRow(i)
                self._selected_req, self._selected_obs = self._drawing_rows[i]
                self._render_evidence()
                return

    # -- rendering -------------------------------------------------------------
    def _render(self) -> None:
        t = self._tr.t
        scroll = ListDetail.remember(self.runs_table)  # 05L: a reload keeps the list where it was
        self.runs_table.blockSignals(True)
        self.runs_table.clearSelection()
        self.runs_table.setHorizontalHeaderLabels([t(k) for k in RUN_COLUMNS])
        self._runs = analysis_list.page(self._filtered, self._page)
        pages = analysis_list.page_count(len(self._filtered))
        self.count_label.setText(t("history.count", shown=len(self._filtered), total=len(self._all)))
        self.export_list_button.setEnabled(bool(self._filtered))
        self.page_label.setText(t("history.page", page=self._page + 1, pages=pages))
        self.prev_page.setEnabled(self._page > 0)
        self.next_page.setEnabled(self._page < pages - 1)
        key, descending = self._sort
        self.runs_table.horizontalHeader().setSortIndicator(
            SORT_BY_COLUMN.index(key), Qt.SortOrder.DescendingOrder if descending else Qt.SortOrder.AscendingOrder)
        self.runs_table.setRowCount(len(self._runs))
        for i, r in enumerate(self._runs):
            data = t("history.synthetic") if r.is_synthetic else t("history.real")
            if r.archived:
                data += " · " + t("history.archived_tag")
            values = (
                r.created_at[:19].replace("T", " "),
                data,
                t("verdict." + r.program_verdict),
                t("verdict." + r.drawing_verdict) if r.drawing_verdict else "—",
                t("device." + r.device_verdict),
                t("disposition." + r.human_disposition),
                t("scope." + r.requirement_scope),
                str(r.result_count),
                self._part_text(r),
                r.file_name or "—",
            )
            for j, v in enumerate(values):
                self.runs_table.setItem(i, j, item(v))
            if r.id == self._selected_id:
                self.runs_table.selectRow(i)
        self.runs_table.resizeColumnsToContents()
        ListDetail.restore(self.runs_table, scroll)
        self.runs_table.blockSignals(False)
        self._render_details()

    def _render_details(self) -> None:
        t = self._tr.t
        self.results_table.blockSignals(True)
        self.results_table.clearSelection()
        self.results_table.setHorizontalHeaderLabels([t(k) for k in RESULT_COLUMNS])
        snap = self._service.run_snapshot(self._selected_id) if self._selected_id else None
        self._snapshot = snap
        self.commentary.set_run(self._selected_id if snap is not None else None)
        self.standard.set_run(self._selected_id if snap is not None else None)
        self.viewer.set_regions(snap.get("document_id") if snap else None,
                                reading_summary.regions(snap) if snap is not None else [])
        if snap is None:
            self.summary.setText(t("history.select_run"))
            self.layers_text.setText("")
            self.results_table.setRowCount(0)
            self.results_table.blockSignals(False)
            self._render_cards(None)
            self._render_drawing(None)
            self._render_evidence()
            self.overview.show_counts([], None)
            self.overview.show_charts([])
            self._render_assessment()
            return
        sv = snap["scoped_verdict"]
        missing = ", ".join(param_display.symbol(p) for p in sv["missing_parameters"]) or t("history.none")
        self.layers_text.setText(layers_text(self._tr, verdict_layers.layers(snap)))  # 04E
        text = t("history.run_summary", scope=t("scope." + sv["scope"]), policy=(t("history.policy." + sv["policy_id"]) if self._tr.has("history.policy." + sv["policy_id"])
                        else sv["policy_id"]),
                 verdict=t("verdict." + sv["verdict"]), missing=missing)
        if sv["nominal_only"]:
            text += "\n" + t("history.nominal_only")
        info = snap.get("report_info")
        text += "\n" + device_info_text(self._tr, measurement_view.device_info(snap))  # P4: each from its source
        if info:
            text += "\n" + t("history.report_info", layout=info["layout"] or "—",
                             part=info["part_number_raw"] or "—", language=info["language"] or "—")
        views = {v.observation_id: v for v in self._service.measurement_views(self._selected_id)}
        text += "\n" + numeric_summary_text(self._tr, measurement_view.summarise(list(views.values())))
        reading = reading_summary.summarise(snap)  # 04F: what was read, kept apart from what is right
        if reading.partial or reading.expected is not None:
            text += "\n" + t("history.reading", read=reading.read, unread=reading.unread, pending=reading.pending,
                              human=reading.human)
            if reading.coverage_pct is not None:
                text += "\n" + t("history.reading_coverage", pct=reading.coverage_pct, read=min(reading.read, reading.expected or 0),
                                  expected=reading.expected)
        if snap.get("parent_run_id"):
            text += "\n" + t("history.parent", parent=snap["parent_run_id"][:8])
        if snap["is_synthetic"]:
            text = f"[{t('history.synthetic')}] " + text
        self.summary.setText(text)
        obs_by_id = {o["id"]: o for o in snap["observations"]}
        # several reports in one document (Task 04B): show which report a value belongs to
        sub_labels = {r["id"]: r["label"] for r in ((snap.get("report_info") or {}).get("sub_reports") or ())}
        self.results_table.setRowCount(len(snap["results"]))
        # 05N: grouped (profile, helix, pitch, ...) in catalogue order; the stored order is kept within a group
        ordered = sorted(enumerate(snap["results"]), key=lambda p: (param_sort_key(p[1]["parameter_id"]), p[0]))
        for i, (_, r) in enumerate(ordered):
            o = obs_by_id[r["observation_id"]]
            sub = sub_labels.get(o.get("report_id") or "")
            parameter = param_display.table_item(self._tr, r["parameter_id"], o.get("raw_label"), o["id"])
            if sub:  # several reports in one document: which report the value belongs to
                parameter.setText(f"{parameter.text()} [{sub}]")
                parameter.setData(param_display.HTML_ROLE, f"{parameter.data(param_display.HTML_ROLE)} [{escape(sub)}]")
            self.results_table.setItem(i, 0, parameter)
            view = views.get(o["id"])
            values = (
                param_display.group_name(self._tr, r["parameter_id"]),
                "" if o["tooth"] is None else str(o["tooth"]),
                t("flank." + o["flank"]),
                f"{o['raw_value'] or '—'} {o['raw_unit'] or ''}".strip(),
                limits_text(r["evaluated_bound"]),
                t("device." + r["device_result"]),
                t("numeric." + view.numeric) if view else "—",
                percent(view.usage_pct, self._tr.language) if view and view.usage_pct is not None else "—",
                distance_text(self._tr, view) if view else "—",
                ", ".join(t("data." + d) for d in view.data) if view else "—",
                t("final." + view.final) if view else t("verdict." + r["verdict"]),
                "; ".join(t("reason." + c) for c in r["reason_codes"]),
            )
            for j, v in enumerate(values, start=1):
                self.results_table.setItem(i, j, item(v))
            if view is not None:
                tone_item(self.results_table.item(i, 7), NUMERIC_TONE.get(view.numeric))
                tone_item(self.results_table.item(i, 11), FINAL_TONE.get(view.final))
                self.results_table.item(i, 11).setToolTip(final_tooltip(self._tr, view))
            if o["id"] == self._selected_obs:
                self.results_table.selectRow(i)
        self.results_table.resizeColumnsToContents()
        self.results_table.setColumnWidth(0, min(self.results_table.columnWidth(0), 210))  # the full name is in its tooltip
        self.results_table.blockSignals(False)
        self.overview.show_counts(list(views.values()), reading)
        self.overview.show_charts(list(views.values()))
        self._render_assessment()
        self._render_header()
        self._render_cards(snap)
        self._render_drawing(snap)
        self._render_gear_data(snap)
        self._render_evidence()

    def _render_assessment(self) -> None:
        run_id = self._selected_id if self._snapshot is not None else None
        brief, comment = self._service.analysis_brief(run_id, self._tr.language) if run_id else ({}, None)
        preparing = run_id is not None and (self.assessment_pending(run_id) or self.commentary.running)
        self.overview.show_assessment(brief, comment, preparing)
        self.overview.regenerate.setEnabled(run_id is not None and not preparing
                                            and self._service.assistant_available())
        plan = self.verify_all_plan() if run_id else None
        self.verify_all_button.setEnabled(bool(plan and plan.verify))

    def commentary_changed(self, run_id: str) -> None:
        """A stored comment of ``run_id`` arrived or its preparation ended."""
        if run_id == self._selected_id:
            self.commentary.reload()
            self._render_assessment()

    def _open_library_source(self, document_id: str, page: int, region: str, title: str) -> None:
        self.viewer_window_library = document_window(self, self._tr, self._service, document_id, page, region, title)

    def _regenerate_assessment(self) -> None:
        self.commentary.generate_now()
        self._render_assessment()

    def _selected_row(self) -> RunRow | None:
        return next((r for r in self._all if r.id == self._selected_id), None)

    def _render_cards(self, snap: dict[str, Any] | None) -> None:
        """Device | Program | Human, each shown as stored and never combined (05E)."""
        t = self._tr.t
        row = self._selected_row()
        for widget in (self.labels_button, self.archive_button):
            widget.setEnabled(snap is not None and row is not None)
        if snap is None:
            for key in CARD_KEYS:
                self.cards[key].show_verdict(t(f"card.{key}.title"), "—", None, "")
            self.labels_text.setText("")
            self.archive_button.setText(t("archive.button"))
            self.records_table.setRowCount(0)
            return
        device = snap["device_verdict"]
        self.cards["device"].show_verdict(t("card.device.title"), t("device." + device), device,
                                          t("card.device.note"))
        lay = verdict_layers.layers(snap)
        program = lay.report.verdict
        note = t("card.program.note", scope=t("scope." + snap["scoped_verdict"]["scope"]))
        note += "\n" + layer_counts_text(self._tr, lay.report)
        self.cards["program"].show_verdict(t("card.program.title"), layer_verdict_text(self._tr, program), program,
                                           note)
        if lay.drawing is not None:
            self.cards["drawing"].show_verdict(
                t("card.drawing.title"), layer_verdict_text(self._tr, lay.drawing.verdict), lay.drawing.verdict,
                t("card.drawing.note") + "\n" + layer_counts_text(self._tr, lay.drawing))
        else:
            self.cards["drawing"].show_verdict(t("card.drawing.title"), t("card.drawing.value_none"), None,
                                               t("card.drawing.none"))
        human = snap["human_disposition"]
        self.cards["human"].show_verdict(t("card.human.title"), t("disposition." + human), human,
                                         t("card.human.note." + human) if human == "PENDING" else "")
        if row is not None:
            self.labels_text.setText(t("history.labels", labels=", ".join(row.labels)) if row.labels else "")
            self.archive_button.setText(t("archive.restore_button" if row.archived else "archive.button"))
            if row.archived:
                self.labels_text.setText(t("history.archived_note") + "  " + self.labels_text.text())
        self._render_records()

    def _render_records(self) -> None:
        t = self._tr.t
        self.records_table.setHorizontalHeaderLabels([t(k) for k in RECORD_COLUMNS])
        events = self._service.run_record_history(self._selected_id) if self._selected_id else []
        parts = {r.part_id: r.part_code for r in self._all if r.part_id}
        self.records_table.setRowCount(len(events))
        for i, e in enumerate(events):
            kind = e["kind"]
            if kind == "RUN":
                detail = t("records.run", run=e["run_id"][:8], verdict=t("verdict." + e["program_verdict"]))
            elif kind == "CORRECTION":
                detail = t("records.correction", reason=e["reason"])
            elif kind == "LINK":
                part = parts.get(e.get("part_id"), "") if e["action"] == "LINK" else ""
                detail = t("records.link." + e["action"], part=part or "—", reason=e["reason"] or "—")
            elif kind == "LABEL":
                detail = t("records.label." + e["action"], label=e["name"])
            else:
                detail = t("records.archive." + e["action"], reason=e["reason"])
            values = (str(e["created_at"])[:19].replace("T", " "), t("records.kind." + kind), e.get("author") or "—",
                      detail)
            for j, v in enumerate(values):
                self.records_table.setItem(i, j, item(v))
        self.records_table.resizeColumnsToContents()

    # -- labels and archive (05E; logged, never deleted) ---------------------------------------
    def _labels_clicked(self) -> None:
        if self._selected_id is None:
            return
        dialog = LabelsDialog(self._tr, self._service.label_names(), self._service.run_labels(self._selected_id),
                              author=session_author() or self._author, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            v = dialog.values()
            self.set_labels(v["names"], author=v["author"])

    def set_labels(self, names: list[str], *, author: str) -> str | None:
        """Make the selected analysis' labels exactly `names`; returns an error code or None."""
        if self._selected_id is None:
            return "NO_RUN"
        try:
            added, removed = self._service.set_run_labels(self._selected_id, names, author=author)
        except PartRecordError as exc:
            self._show_message(self._tr.t("parts.error." + exc.code, detail=exc.detail))
            return exc.code
        self._author = author
        self._show_message(self._tr.t("labels.saved", added=", ".join(added) or "—",
                                      removed=", ".join(removed) or "—"))
        self.reload()
        return None

    def _archive_clicked(self) -> None:
        row = self._selected_row()
        if row is None:
            return
        dialog = ArchiveDialog(self._tr, archive=not row.archived, author=session_author() or self._author, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            v = dialog.values()
            self.set_archived(not row.archived, author=v["author"], reason=v["reason"])

    def set_archived(self, archived: bool, *, author: str, reason: str) -> str | None:
        """Archive (hide) or restore the selected analysis' correction chain; returns an error code or None."""
        if self._selected_id is None:
            return "NO_RUN"
        try:
            self._service.set_run_archived(self._selected_id, archived=archived, author=author, reason=reason)
        except PartRecordError as exc:
            self._show_message(self._tr.t("parts.error." + exc.code, detail=exc.detail))
            return exc.code
        self._author = author
        self._show_message(self._tr.t("archive.done_archive" if archived else "archive.done_restore"))
        self.reload()
        return None

    def _render_drawing(self, snap: dict[str, Any] | None) -> None:
        """Drawing scope: kept apart from report limits; every row cites the drawing requirement."""
        t = self._tr.t
        self.drawing_table.blockSignals(True)
        self.drawing_table.clearSelection()
        self.drawing_table.setHorizontalHeaderLabels([t(k) for k in DRAWING_COLUMNS])
        self._drawing_rows = []
        d = snap.get("drawing") if snap else None
        if not d:
            self.drawing_summary.setText(t("drawing.none") if snap else "")
            self.drawing_table.setRowCount(0)
            self.drawing_table.blockSignals(False)
            return
        self.drawing_summary.setText(drawing_summary_text(self._tr, snap))
        obs_by_id = {o["id"]: o for o in snap["observations"]}
        report_by_obs = {r["observation_id"]: r for r in snap["results"]}
        rows: list[tuple[str, str | None, tuple[Any, ...]]] = []
        for req in d["requirements"]:
            results = [r for r in d["results"] if r.get("requirement_id") == req["id"]]
            for r in results:
                o = obs_by_id.get(r["observation_id"], {})
                rep = report_by_obs.get(r["observation_id"])
                rows.append((req["id"], r["observation_id"], (
                    (req["parameter_id"], o.get("raw_label")), t("flank." + (o.get("flank") or req["flank"])),
                    requirement_text(req), limits_text(r["evaluated_bound"]),
                    t("state." + req["verification_state"]),
                    f"{o.get('raw_value') or '—'} {o.get('raw_unit') or ''}".strip(),
                    limits_text(rep["evaluated_bound"]) if rep else "—",
                    t("verdict." + r["verdict"]), "; ".join(t("reason." + c) for c in r["reason_codes"]))))
            if not results:
                missing = req["key"] in d["missing_requirements"]
                rows.append((req["id"], None, (
                    (req["parameter_id"], None), t("flank." + req["flank"]), requirement_text(req),
                    limits_text(req["bound"]), t("state." + req["verification_state"]), "—", "—",
                    t("drawing.no_measurement") if missing else "—",
                    t("reason.MISSING_MEASUREMENT") if missing else "")))
        self.drawing_table.setRowCount(len(rows))
        for i, (req_id, obs_id, values) in enumerate(rows):
            self._drawing_rows.append((req_id, obs_id))
            parameter_id, raw_label = values[0]
            self.drawing_table.setItem(i, 0, param_display.table_item(self._tr, parameter_id, raw_label, req_id))
            for j, v in enumerate(values[1:], start=1):
                self.drawing_table.setItem(i, j, item(v))
            if req_id == self._selected_req and obs_id == self._selected_obs:
                self.drawing_table.selectRow(i)
        self.drawing_table.resizeColumnsToContents()
        self.drawing_table.blockSignals(False)

    def _gear_name(self, key: str) -> str:
        return gear_name(self._tr, key)

    def _gear_value_text(self, f: GearDataField) -> str:
        return gear_value_text(f)

    def _gear_tolerance_text(self, f: GearDataField) -> str:
        return gear_tolerance_text(self._tr, f)

    def _render_gear_data(self, snap: dict[str, Any] | None) -> None:
        """Gear data read from the drawing: read, calculated and person-entered values kept apart."""
        t = self._tr.t
        self.gear_table.blockSignals(True)
        self.gear_table.clearSelection()
        self.gear_table.setHorizontalHeaderLabels([t(k) for k in GEAR_COLUMNS])
        d = snap.get("drawing") if snap else None
        self._gear_info = None
        if d:
            try:
                self._gear_info = from_jsonable(DrawingInfo, d["drawing"])
            except Exception:  # an unreadable snapshot part must not break the history page
                _log.exception("drawing gear data could not be decoded")
        info = self._gear_info
        if info is None or not info.gear_data:
            self.gear_summary.setText(t("gear.none") if snap else "")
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
        lines = gear_summary_lines(self._tr, info)
        self.gear_summary.setText("\n".join(lines))
        self.gear_table.resizeColumnsToContents()
        self.gear_table.blockSignals(False)

    def _gear_field(self) -> GearDataField | None:
        if self._gear_info is None or not self._selected_gear:
            return None
        return next((f for f in self._gear_info.gear_data if str(f.id) == self._selected_gear), None)

    def _render_gear_evidence(self, f: GearDataField) -> None:
        t = self._tr.t
        ev = f.evidence[0] if f.evidence else None
        readings = " | ".join(f.readings) if f.readings else "—"
        if ev is None:
            text = t("evidence.none")
            if f.origin is ValueOrigin.CALCULATED:
                text = t("gear.calculated", sources=", ".join(f.derived_from) or "—")
            self.evidence_text.setText(text)
            return
        bbox = ev.bbox
        region = f"{bbox.x0}, {bbox.y0} – {bbox.x1}, {bbox.y1}" if bbox else "—"
        self.evidence_text.setText(t("evidence.gear", page=ev.page_index + 1, region=region,
                                     text=ev.original_text, method=method_text(self._tr, ev.extraction_method),
                                     readings=readings, origin=t("origin." + f.origin.value),
                                     state=t("state." + f.verification_state.value)))
        if not self._show_evidence(evidence_dict(ev)):
            self.evidence_text.setText(self.evidence_text.text() + "\n" + t("evidence.no_image"))

    def _requirement(self) -> dict[str, Any] | None:
        d = (self._snapshot or {}).get("drawing")
        if not d or not self._selected_req:
            return None
        return next((r for r in d["requirements"] if r["id"] == self._selected_req), None)

    def _observation(self) -> dict[str, Any] | None:
        if not self._snapshot or not self._selected_obs:
            return None
        return next((o for o in self._snapshot["observations"] if o["id"] == self._selected_obs), None)

    def _render_evidence(self) -> None:
        t = self._tr.t
        o = self._observation()
        has_run = self._snapshot is not None
        self.export_button.setEnabled(has_run)
        self.explain_button.setEnabled((has_run and not self._busy()) or self._explain_task is not None)
        ai = self._service.ai_settings() if o is not None else None  # small local file
        self.cross_check_button.setEnabled(o is not None and o["value"] is not None and not self._busy()
                                           and ai is not None and ai.enabled and bool(ai.vision_model.strip()))
        req = self._requirement()
        gear = self._gear_field()
        self.attach_drawing_button.setEnabled(has_run and not self._busy())
        self.add_gear_button.setEnabled(self._gear_info is not None and bool(self._gear_info.sheets))
        self.correct_gear_button.setEnabled(
            gear is not None and gear.origin is not ValueOrigin.CALCULATED
            and gear.section is not DrawingSection.CAPTION)
        self.confirm_gear_button.setEnabled(
            gear is not None and gear.origin is ValueOrigin.DIRECT_READ and gear.read_state not in _NO_VALUE
            and gear.verification_state.value == "CANDIDATE" and gear.section is not DrawingSection.CAPTION)
        if gear is not None:  # a gear data field: evidence of the value on the drawing
            self.correct_button.setEnabled(False)
            self.confirm_button.setEnabled(False)
            self.assign_tooth_button.setEnabled(False)
            self.bulk_confirm_button.setEnabled(False)
            self.cross_check_button.setEnabled(False)
            self.confirm_requirement_button.setEnabled(False)
            self._render_gear_evidence(gear)
            return
        self.confirm_requirement_button.setEnabled(
            req is not None and bool(req["evidence"]) and req["verification_state"] == "CANDIDATE")
        if req is not None:  # a drawing row: evidence of the requirement on the drawing
            self.correct_button.setEnabled(False)
            self.confirm_button.setEnabled(False)
            self.assign_tooth_button.setEnabled(False)
            self.bulk_confirm_button.setEnabled(False)
            self.cross_check_button.setEnabled(False)
            self._render_requirement_evidence(req)
            return
        self.correct_button.setEnabled(o is not None)
        self.confirm_button.setEnabled(o is not None and o["value"] is not None)
        self.assign_tooth_button.setEnabled(o is not None and o.get("scope") == "TOOTH" and bool(o.get("evidence")))
        self.bulk_confirm_button.setEnabled(len(self.selected_observations()) > 1)
        if o is None:
            self.evidence_text.setText(t("evidence.select_row"))
            return
        ev = o["evidence"][0] if o["evidence"] else None
        if ev is None:
            self.evidence_text.setText(t("evidence.none"))
            return
        bbox = ev.get("bbox")
        region = (f"{bbox['x0']}, {bbox['y0']} – {bbox['x1']}, {bbox['y1']}" if bbox else "—")
        self.evidence_text.setText(t("evidence.info", page=ev["page_index"] + 1, region=region,
                                     text=ev["original_text"], method=method_text(self._tr, ev["extraction_method"]),
                                     state=t("state." + o["verification_state"])))
        if not self._show_evidence(ev):
            self.evidence_text.setText(self.evidence_text.text() + "\n" + t("evidence.no_image"))

    def _render_requirement_evidence(self, req: dict[str, Any]) -> None:
        t = self._tr.t
        ev = req["evidence"][0] if req["evidence"] else None
        if ev is None:
            self.evidence_text.setText(t("evidence.none"))
            return
        bbox = ev.get("bbox")
        region = (f"{bbox['x0']}, {bbox['y0']} – {bbox['x1']}, {bbox['y1']}" if bbox else "—")
        self.evidence_text.setText(t("evidence.requirement", page=ev["page_index"] + 1, region=region,
                                     text=ev["original_text"], method=method_text(self._tr, ev["extraction_method"]),
                                     state=t("state." + req["verification_state"])))
        if not self._show_evidence(ev):
            self.evidence_text.setText(self.evidence_text.text() + "\n" + t("evidence.no_image"))

    def _evidence_document(self, ev: dict[str, Any]) -> str | None:
        # Evidence names its own document (report or drawing); older snapshots fall back to the run's.
        return ev.get("document_id") or (self._snapshot.get("document_id") if self._snapshot else None)

    def _show_evidence(self, ev: dict[str, Any]) -> bool:
        """Jump the viewer to the evidence page and outline its region (05L)."""
        ok = self.viewer.show_evidence(self._evidence_document(ev), ev["page_index"], ev.get("bbox"),
                                       ev.get("rotation", 0))
        if self._viewer_window is not None and self._viewer_window.isVisible():
            self._viewer_window.follow(self.viewer)
        return ok

    CROP_SCALE = 4.0  # page render scale for a cell crop (small print stays legible)
    CROP_MARGIN_PT = 18  # PDF points around the cell: the neighbouring cells give context

    def evidence_crop(self, o: dict[str, Any]) -> QPixmap | None:
        """The original page region of an observation's evidence (04F), or None."""
        evidence = o.get("evidence") or []
        if not evidence or not evidence[0].get("bbox") or evidence[0].get("rotation", 0):
            return None
        ev = evidence[0]
        doc = self._evidence_document(ev)
        png = self._service.page_image(doc, ev["page_index"], self.CROP_SCALE) if doc else None
        if not png:
            return None
        image = QImage()
        if not image.loadFromData(png, "PNG"):
            return None
        b = {k: float(ev["bbox"][k]) for k in ("x0", "y0", "x1", "y1")}
        k, m = self.CROP_SCALE, self.CROP_MARGIN_PT
        rect = QRect(int((b["x0"] - m) * k), int((b["y0"] - m / 2) * k), int((b["x1"] - b["x0"] + 2 * m) * k),
                     int((b["y1"] - b["y0"] + m) * k)).intersected(image.rect())
        if rect.isEmpty():
            return None
        crop = QPixmap.fromImage(image.copy(rect))
        painter = QPainter(crop)
        pen = QPen(QColor(220, 0, 0), 2)
        painter.setPen(pen)
        painter.drawRect(QRect(int(b["x0"] * k) - rect.x(), int(b["y0"] * k) - rect.y(),
                               int((b["x1"] - b["x0"]) * k), int((b["y1"] - b["y0"]) * k)))
        painter.end()
        if crop.width() > 560:
            crop = crop.scaledToWidth(560, Qt.TransformationMode.SmoothTransformation)
        return crop

    def _render_page(self, document_id: str, page: int, scale: float) -> bytes | None:
        return self._service.page_image(document_id, page, scale)  # the viewer caches a few pages

    def _page_count(self, document_id: str) -> int | None:
        return self._service.page_count(document_id)

    def open_viewer_window(self) -> ViewerWindow:
        self._viewer_window = open_viewer_window(self, self._tr, self.viewer, self._render_page, self._page_count,
                                                 self._tr.t("viewer.window_title"), self._viewer_window)
        return self._viewer_window

    # -- list / detail screens (05L) ---------------------------------------------------------------
    def open_selected(self) -> None:
        if self._selected_id is not None:
            self.tabs.setCurrentIndex(0)
            self.screens.show_detail()
            self._render_header()

    def show_list(self) -> None:
        self.screens.show_list()

    def _show_tab_actions(self, index: int) -> None:
        for i, holder in enumerate(self._action_rows[:2]):
            holder.setVisible(index == 1 and i == 0 or index == 2 and i == 1)
        self._action_rows[2].setVisible(index == 2)
        if index == 3:  # the whole width for the document
            self._document_layout.addWidget(self.viewer, 1)
            document = (self._snapshot or {}).get("document_id")
            if document and self.viewer.document_id != document:
                self.viewer.show_document(document)
        else:
            self._evidence_layout.addWidget(self.viewer, 1)
        self.viewer.show()
        self._place_evidence()

    def _place_evidence(self) -> None:
        """The evidence pane stands beside the measurement and drawing tables only."""
        self.evidence_panel.setVisible(self.preview_toggle.isChecked() and self.tabs.currentIndex() in (1, 2))

    def set_preview_visible(self, visible: bool) -> None:
        self.preview_toggle.blockSignals(True)
        self.preview_toggle.setChecked(visible)
        self.preview_toggle.blockSignals(False)
        self._place_evidence()
        tk = tokens()
        self.preview_toggle.setIcon(icon("panel-right-close" if visible else "panel-right-open", tk.text, None,
                                         tk.icon_size))

    def _render_header(self) -> None:
        t = self._tr.t
        row = self._selected_row()
        if row is None:
            self.detail_header.set(t("history.select_run"))
            return
        info = (self._snapshot or {}).get("report_info") or {}
        part = row.part_code or info.get("part_number_raw")
        title = part or row.file_name or row.created_at[:19].replace("T", " ")
        brand = ""
        if self._snapshot is not None:
            device = measurement_view.device_info(self._snapshot)
            brand = " ".join(x for x in (device.detected_vendor or device.selected_brand, device.detected_model) if x)
        subtitle = " · ".join(x for x in (
            brand.replace("_", " ").title() if brand.isupper() else brand, row.created_at[:16].replace("T", " "),
            t("history.synthetic") if row.is_synthetic else "", row.file_name if part else "") if x)
        self.detail_header.set(title, subtitle)

    # -- actions ---------------------------------------------------------------
    def open_standard_rules(self) -> None:
        RulesDialog(self._tr, self._service, self).exec()
        self.standard.retranslate()

    def _review(self, mode: str) -> None:
        o = self._observation()
        if o is None or self._selected_id is None:
            return
        if mode == "correct":  # P4: value, unit, tooth, flank, scope, parameter and printed limits
            edit = MeasurementDialog(self._tr, o, param_display.choices(self._tr), self,
                                     cell_image=self.evidence_crop(o))
            if edit.exec() == QDialog.DialogCode.Accepted:
                v = edit.values()
                self.apply_changes(v["changes"], author=v["author"], reason=v["reason"])
            return
        dialog = ReviewDialog(self._tr, mode, f"{param_display.text(self._tr, o['parameter_id'], o.get('raw_label'))}: {o['raw_value'] or '—'} {o['raw_unit'] or ''}",
                              self, ocr_context=self.ocr_context(o), cell_image=self.evidence_crop(o))
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.apply_review(mode, dialog.values())

    def _confirm_requirement_clicked(self) -> None:
        req = self._requirement()
        if req is None:
            return
        dialog = ReviewDialog(self._tr, "confirm", f"{param_display.text(self._tr, req['parameter_id'])}: {requirement_text(req)}", self,
                              ocr_context=None)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.confirm_requirement(dialog.values())

    def confirm_requirement(self, values: dict[str, str]) -> str | None:
        """Confirm the selected drawing requirement as read -> new run. Returns the new run id."""
        req = self._requirement()
        if req is None or self._selected_id is None:
            return None
        try:
            new_run, _review = self._service.confirm_requirement(self._selected_id, UUID(req["id"]), **values)
        except RequirementReviewError as exc:
            self._show_message(self._tr.t("review.invalid", detail=str(exc)))
            return None
        self._show_message(self._tr.t("drawing.confirmed", run=str(new_run.id)[:8]))
        self._selected_id, self._selected_obs, self._selected_req = str(new_run.id), None, None
        self._selected_gear = None
        self.run_created.emit(str(new_run.id))
        return str(new_run.id)

    def _gear_current(self, f: GearDataField) -> str:
        return f"{self._gear_name(f.key)}: {f.raw_value or '—'} → {self._gear_value_text(f)}"

    def _correct_gear_clicked(self) -> None:
        f = self._gear_field()
        if f is None:
            return
        dialog = GearValueDialog(self._tr, self._gear_current(f), self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.correct_gear(dialog.values())

    def _add_gear_clicked(self) -> None:
        info = self._gear_info
        if info is None or not info.sheets:
            return
        t = self._tr.t
        choices = {
            "sheet": [(t("gear.sheet", n=i + 1, page=sh.page_index + 1), str(sh.id))
                      for i, sh in enumerate(info.sheets)],
            "parameter": [(self._gear_name(k), k) for k in KEY_ORDER if k not in ("caption", "diameter_dimension")],
            "plane": [(t("plane." + p.value), p.value) for p in ReferencePlane],
        }
        dialog = GearValueDialog(self._tr, "—", self, choices=choices)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.correct_gear(dialog.values())

    def correct_gear(self, values: dict[str, Any]) -> str | None:
        """Enter a gear value -> new run. Without 'sheet'/'parameter' it corrects the selected field."""
        if self._selected_id is None:
            return None
        kwargs: dict[str, Any] = {"raw_value": values.get("raw_value", ""), "author": values.get("author", ""),
                                  "reason": values.get("reason", "")}
        if values.get("parameter"):
            kwargs.update(sheet_id=UUID(values["sheet"]), key=values["parameter"],
                          plane=ReferencePlane(values.get("plane") or "UNSPECIFIED"))
        else:
            f = self._gear_field()
            if f is None:
                return None
            kwargs["field_id"] = f.id
        try:
            new_run, _review = self._service.correct_gear_value(self._selected_id, **kwargs)
        except GearDataReviewError as exc:
            self._show_message(self._tr.t("review.invalid", detail=str(exc)))
            return None
        return self._gear_saved(str(new_run.id), "gear.corrected")

    def _confirm_gear_clicked(self) -> None:
        f = self._gear_field()
        if f is None:
            return
        dialog = ReviewDialog(self._tr, "confirm", self._gear_current(f), self, ocr_context=None)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.confirm_gear(dialog.values())

    def confirm_gear(self, values: dict[str, str]) -> str | None:
        """A person confirms the selected read gear value as shown -> new run."""
        f = self._gear_field()
        if f is None or self._selected_id is None:
            return None
        try:
            new_run, _review = self._service.confirm_gear_value(self._selected_id, f.id,
                                                                author=values.get("author", ""),
                                                                reason=values.get("reason", ""))
        except GearDataReviewError as exc:
            self._show_message(self._tr.t("review.invalid", detail=str(exc)))
            return None
        return self._gear_saved(str(new_run.id), "gear.confirmed")

    def _gear_saved(self, run_id: str, message: str) -> str:
        self._show_message(self._tr.t(message, run=run_id[:8]))
        self._selected_id, self._selected_obs, self._selected_req = run_id, None, None
        self._selected_gear = None
        self.run_created.emit(run_id)
        return run_id

    def _attach_drawing_clicked(self) -> None:
        if self._selected_id is None:
            return
        name, _ = QFileDialog.getOpenFileName(self, self._tr.t("drawing.attach"), "", "PDF (*.pdf)")
        if name:
            self.attach_drawing(Path(name))

    def attach_drawing(self, path: Path) -> BackgroundTask | None:
        """Evaluate a drawing against the selected run in the background -> new run."""
        if self._selected_id is None:
            return None
        run_id = self._selected_id
        self._show_message(self._tr.t("drawing.attaching"))
        holder: list[BackgroundTask] = []
        task = self._run(lambda: self._service.attach_drawing(run_id, path),
                         self._attach_done)
        holder.append(task)
        return task

    def _attach_done(self, outcome: Any, error: Any) -> None:
        t = self._tr.t
        if error is not None or outcome is None:
            self._show_message(t("new.failed", reason=t("error.INTERNAL_ERROR")))
            return
        if outcome.status is not JobStatus.DONE or outcome.run is None:
            self._show_message(t("new.failed", reason=t("error." + (outcome.code or "INTERNAL_ERROR"))))
            return
        self._show_message(t("drawing.attached", run=str(outcome.run.id)[:8]))
        self._selected_id, self._selected_obs, self._selected_req = str(outcome.run.id), None, None
        self._selected_gear = None
        self.run_created.emit(str(outcome.run.id))

    def ocr_context(self, o: dict[str, Any]) -> str | None:
        """For OCR-read rows: the value, unit and limits the confirmation covers."""
        if not any(str(e.get("extraction_method", "")).startswith("OCR") for e in o["evidence"]):
            return None
        result = next((r for r in (self._snapshot or {}).get("results", [])
                       if r.get("observation_id") == o["id"]), None)
        limits = limits_text(result["evaluated_bound"]) if result is not None else "—"
        return f"{o['raw_value'] or '—'} {o['raw_unit'] or '?'} · {limits}"

    # -- advisory AI -------------------------------------------------------------
    def _busy(self) -> bool:
        return any(t.running for t in self._tasks)

    def _run(self, fn: Any, done: Any) -> BackgroundTask:
        task = BackgroundTask(fn, self)
        task.done.connect(done)
        task.done.connect(lambda *_a: self._task_finished(task))
        self._tasks.append(task)
        task.start()
        self._render_evidence()
        return task

    def _task_finished(self, task: BackgroundTask) -> None:
        if task in self._tasks:
            self._tasks.remove(task)
        self._render_evidence()

    def wait_for_tasks(self, ms: int = 10000) -> None:
        self.commentary.wait(ms)
        for task in list(self._tasks):
            task.cancel()
            task.wait(ms)

    def explain_selected(self) -> BackgroundTask | None:
        """Explanation of the selected run in the background (advisory, never stored)."""
        if self._explain_task is not None:  # 06A: the same button stops a running explanation
            self._explain_task.cancel()
            self._show_message(self._tr.t("explain.cancelling"))
            return self._explain_task
        if self._selected_id is None:
            return None
        run_id, language = self._selected_id, self._tr.language
        self._show_message(self._tr.t("explain.running"))
        holder: list[BackgroundTask] = []
        task = self._run(lambda: self._service.explain(run_id, language, cancel=lambda: holder[0].cancelled),
                         self._explain_done)
        holder.append(task)
        self._explain_task = task
        self.explain_button.setText(self._tr.t("explain.stop"))
        self.explain_button.setEnabled(True)
        return task

    def _explain_done(self, result: Any, error: Any) -> None:
        self._explain_task = None
        self.explain_button.setText(self._tr.t("explain.button"))
        if isinstance(error, AICancelled):
            self._show_message(self._tr.t("explain.cancelled"))
            return
        if error is not None:
            self._show_message(self._tr.t("explain.failed", detail=type(error).__name__))
            return
        self.last_explanation = explanation_text(self._tr, result)
        self._show_message("")
        if self.isVisible():
            ExplanationDialog(self._tr, self.last_explanation, self).exec()

    def cross_check_selected(self) -> BackgroundTask | None:
        """Second reading of the selected value with the local vision model (display only)."""
        o = self._observation()
        if o is None or self._selected_id is None:
            return None
        run_id, obs_id = self._selected_id, UUID(o["id"])
        self._show_message(self._tr.t("crosscheck.running"))
        holder: list[BackgroundTask] = []
        task = self._run(lambda: self._service.cross_check_value(run_id, obs_id,
                                                                 cancel=lambda: holder[0].cancelled),
                         self._cross_check_done)
        holder.append(task)
        return task

    def _cross_check_done(self, result: Any, error: Any) -> None:
        t = self._tr.t
        if error is not None:
            self._show_message(t("crosscheck.failed", detail=getattr(error, "code", type(error).__name__)))
            return
        reading, status = result
        value = f"{reading.raw_value} {reading.raw_unit or ''}".strip() if reading is not None else "—"
        self._show_message(t("crosscheck.result", status=t("crosscheck.status." + status.value), value=value))

    def apply_review(self, mode: str, values: dict[str, str]) -> str | None:
        """Create a new run from a correction/confirmation. Returns the new run id."""
        o = self._observation()
        if o is None or self._selected_id is None:
            return None
        try:
            fn = self._service.correct_value if mode == "correct" else self._service.confirm_value
            new_run = fn(self._selected_id, UUID(o["id"]), **values)
        except CorrectionError as exc:
            self._show_message(self._tr.t("review.invalid", detail=str(exc)))
            return None
        self._open_new_version(new_run, o["id"], "feedback.confirmed" if mode == "confirm" else "feedback.corrected")
        return str(new_run.id)

    # -- P4: corrections of any field, a tooth number per column, confirming many -------------------
    def apply_changes(self, changes: dict[str, Any], *, author: str, reason: str) -> str | None:
        """Correct the selected measurement (only the given fields). Returns the new run id."""
        o = self._observation()
        if o is None or self._selected_id is None:
            return None
        try:
            new_run = self._service.correct_observation(self._selected_id, UUID(o["id"]), Changes(**changes),
                                                        author=author, reason=reason)
        except (CorrectionError, ValueError) as exc:
            self._show_message(self._tr.t("review.invalid", detail=str(exc)))
            return None
        only_confirm = set(changes) <= {"confirm", "decimal_separator"}
        self._open_new_version(new_run, o["id"], "feedback.confirmed" if only_confirm else "feedback.corrected")
        return str(new_run.id)

    def selected_observations(self) -> list[str]:
        model = self.results_table.selectionModel()
        rows = sorted({i.row() for i in model.selectedRows()}) if model is not None else []
        return [self.results_table.item(r, 0).data(Qt.ItemDataRole.UserRole) for r in rows
                if self.results_table.item(r, 0) is not None]

    def bulk_preview(self, ids: list[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """(values that will be confirmed, values left out: not read, conflicting or already confirmed)."""
        obs = {o["id"]: o for o in (self._snapshot or {}).get("observations", [])}
        chosen = [obs[i] for i in ids if i in obs]
        ok = [o for o in chosen if o.get("value") is not None
              and o.get("verification_state") not in ("CONFLICT", "UNREADABLE", "HUMAN_VERIFIED")]
        return ok, [o for o in chosen if o not in ok]

    def _row_text(self, o: dict[str, Any]) -> str:
        t = self._tr.t
        tooth = t("assistant.fact.tooth", tooth=o["tooth"]) if o.get("tooth") is not None else t("data.TOOTH_MISSING")
        return (f"{param_display.text(self._tr, o['parameter_id'], o.get('raw_label'))} · {t('flank.' + o['flank'])} · "
                f"{tooth} · {o.get('raw_value') or '—'} {o.get('raw_unit') or ''}").strip()

    def _bulk_confirm_clicked(self) -> None:
        ok, left = self.bulk_preview(self.selected_observations())
        t = self._tr.t
        lines = [t("bulk.confirm_list", count=len(ok))] + ["• " + self._row_text(o) for o in ok]
        if left:
            lines += ["", t("bulk.left_out", count=len(left))] + ["• " + self._row_text(o) for o in left]
        lines += ["", t("bulk.confirm_note")]
        if not ok:
            self._show_message(t("bulk.nothing"))
            return
        dialog = ReviewDialog(self._tr, "confirm", "\n".join(lines), self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            v = dialog.values()
            self.confirm_many([o["id"] for o in ok], author=v["author"], reason=v["reason"])

    def confirm_many(self, ids: list[str], *, author: str, reason: str) -> str | None:
        if self._selected_id is None or not ids:
            return None
        try:
            new_run = self._service.confirm_values(self._selected_id, [UUID(i) for i in ids], author=author,
                                                   reason=reason)
        except CorrectionError as exc:
            self._show_message(self._tr.t("review.invalid", detail=str(exc)))
            return None
        self._open_new_version(new_run, None, "feedback.bulk_confirmed", count=len(ids))
        return str(new_run.id)

    # -- P5: confirm everything that can be confirmed, once ---------------------------------------
    def verify_all_plan(self) -> Any:
        run = self._service.get_run(self._selected_id) if self._selected_id else None
        return plan_verify_all(run) if run is not None else None

    def _verify_all_clicked(self) -> None:
        plan = self.verify_all_plan()
        if plan is None:
            return
        if not plan.verify:
            self._show_message(self._tr.t("verify_all.nothing"))
            return
        dialog = VerifyAllDialog(self._tr, plan, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.verify_all(author=dialog.author.text())

    def verify_all(self, *, author: str) -> str | None:
        """Confirm every confirmable value in one new version; returns its run id or None."""
        plan = self.verify_all_plan()
        if plan is None or not plan.verify:
            return None
        try:
            new_run = self._service.confirm_values(self._selected_id, list(plan.verify), author=author,
                                                   reason=self._tr.t("verify_all.reason"))
        except CorrectionError as exc:
            self._show_message(self._tr.t("review.invalid", detail=str(exc)))
            return None
        self._open_new_version(new_run, None, "feedback.all_verified", count=len(plan.verify))
        return str(new_run.id)

    def _assign_tooth_clicked(self) -> None:
        o = self._observation()
        if o is None or self._selected_id is None:
            return
        mates = self._service.column_mates(self._selected_id, UUID(o["id"]))
        obs = {x["id"]: x for x in (self._snapshot or {}).get("observations", [])}
        if not mates:
            self._show_message(self._tr.t("bulk.no_column"))
            return
        dialog = ToothDialog(self._tr, ["• " + self._row_text(obs[i]) for i in mates if i in obs], self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            v = dialog.values()
            self.assign_tooth_to_column(v["tooth"], author=v["author"], reason=v["reason"])

    def assign_tooth_to_column(self, tooth: int, *, author: str, reason: str) -> str | None:
        o = self._observation()
        if o is None or self._selected_id is None:
            return None
        mates = self._service.column_mates(self._selected_id, UUID(o["id"]))
        try:
            new_run = self._service.assign_tooth(self._selected_id, [UUID(i) for i in mates], tooth, author=author,
                                                 reason=reason)
        except CorrectionError as exc:
            self._show_message(self._tr.t("review.invalid", detail=str(exc)))
            return None
        self._open_new_version(new_run, o["id"], "feedback.tooth_assigned", count=len(mates), tooth=tooth)
        return str(new_run.id)

    def _open_new_version(self, new_run: Any, old_obs_id: str | None, key: str, **kwargs: Any) -> None:
        """Open the new analysis version (the earlier one is kept), select the changed measurement and
        say what changed and what the final decision still needs."""
        new_id = str(new_run.id)
        new_obs = None
        if old_obs_id is not None:  # the corrected observation has a new id in the new run
            old_ids = {str(o.id) for o in new_run.observations}
            new_obs = old_obs_id if old_obs_id in old_ids else None
            if new_obs is None:
                records = self._service.repository.corrections_for_runs([new_id])
                new_obs = next((str(c.new_observation.id) for c in records if str(c.old_observation.id) == old_obs_id),
                               None)
        self.run_created.emit(new_id)
        self.select_run(new_id)
        self._selected_obs = new_obs
        self._render_details()
        view = next((v for v in self._service.measurement_views(new_id) if v.observation_id == new_obs), None)
        self._show_message(feedback_text(self._tr, key, view, run=new_id[:8], **kwargs))

    def _export_clicked(self) -> None:
        if self._selected_id is None:
            return
        language = str(self.export_language.currentData())
        default = self._service.default_export_path(self._selected_id, language)
        name, _ = QFileDialog.getSaveFileName(self, self._tr.t("export.title"), str(default), "Excel (*.xlsx)")
        if name:
            # The file dialog already asked before replacing an existing file.
            self.export_selected(Path(name), language, overwrite=True)

    def export_selected(self, path: Path, language: str, *, overwrite: bool = False) -> Path | None:
        if self._selected_id is None:
            return None
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)  # a report with thousands of rows takes seconds
        try:
            out = self._service.export_excel(self._selected_id, path, language, overwrite=overwrite)
        except Exception as exc:
            _log.exception("export failed")
            self._show_message(self._tr.t("export.failed", detail=type(exc).__name__))
            return None
        finally:
            QApplication.restoreOverrideCursor()
        self._show_message(self._tr.t("export.done", path=str(out)))
        return out

    def _export_list_clicked(self) -> None:
        language = str(self.export_language.currentData())
        default = self._service.default_book_path(f"GearInspect_list_{language}")
        name, _ = QFileDialog.getSaveFileName(self, self._tr.t("lbook.title"), str(default), "Excel (*.xlsx)")
        if name:
            self.export_list(Path(name), language, overwrite=True)

    def export_list(self, path: Path, language: str, *, overwrite: bool = False) -> Path | None:
        """05I: every row of the filtered list (all pages), in list order, with the filter described."""
        from gearinspect.reporting.workbooks import describe_filter

        codes = {r.part_id: r.part_code for r in self._all if r.part_id and r.part_code}
        lines = describe_filter(self._filter, Translator(language), codes)
        try:
            out = self._service.export_run_list(list(self._filtered), lines, len(self._all), path, language,
                                                overwrite=overwrite)
        except Exception as exc:
            _log.exception("list export failed")
            self._show_message(self._tr.t("export.failed", detail=type(exc).__name__))
            return None
        self._show_message(self._tr.t("export.done", path=str(out)))
        return out

    def _show_message(self, text: str) -> None:
        self._message = text
        self.message.setText(text)
        self.message.setVisible(bool(text))
        if not self.isVisible():
            return
        if text.startswith(self._tr.t("review.invalid", detail="")[:10]):
            QMessageBox.warning(self, self._tr.t("app.title"), text)

    def retranslate(self) -> None:
        self.empty_overlay.set_text(self._tr.t("empty.analyses"))
        t = self._tr.t
        self.heading.setText(t("history.heading"))
        self.refresh.setText(t("history.refresh"))
        self.confirm_button.setText(t("review.confirm_button"))
        self.correct_button.setText(t("review.correct_button"))
        self.assign_tooth_button.setText(t("bulk.tooth_button"))
        self.assign_tooth_button.setToolTip(t("bulk.tooth_tip"))
        self.bulk_confirm_button.setText(t("bulk.confirm_button"))
        self.bulk_confirm_button.setToolTip(t("bulk.confirm_tip"))
        self.export_button.setText(t("export.button"))
        self.export_list_button.setText(t("lbook.button"))
        self.export_list_button.setToolTip(t("lbook.button_tip"))
        self.explain_button.setText(t("explain.stop" if self._explain_task is not None else "explain.button"))
        self.cross_check_button.setText(t("crosscheck.button"))
        self.confirm_requirement_button.setText(t("drawing.confirm_button"))
        self.attach_drawing_button.setText(t("drawing.attach"))
        for i, key in enumerate(("overview", "measurements", "drawing", "document", "standard", "history")):
            self.tabs.setTabText(i, t("history.tab." + key))
        self.verify_all_button.setText(t("verify_all.button"))
        self.overview.retranslate()
        self.commentary.retranslate()
        self.search.setPlaceholderText(t("history.search_placeholder"))
        self.filter_toggle.setText(t("filter.toggle"))
        self.filter_toggle.setToolTip(t("filter.toggle_tip"))
        self.prev_page.setToolTip(t("history.prev_page"))
        self.next_page.setToolTip(t("history.next_page"))
        self.labels_button.setText(t("labels.button"))
        self.filter_panel.retranslate()
        self.correct_gear_button.setText(t("gear.correct_button"))
        self.confirm_gear_button.setText(t("gear.confirm_button"))
        self.add_gear_button.setText(t("gear.add_button"))
        for i, code in enumerate(SUPPORTED_LANGUAGES):
            self.export_language.setItemText(i, t("export.language", language=t("lang." + code)))
        self.message.setText(self._message)
        self.message.setVisible(bool(self._message))
        self.open_button.setText(t("history.open"))
        self.detail_header.back_button.setText(t("history.back_to_list"))
        self.preview_toggle.setToolTip(t("viewer.toggle"))
        self.preview_toggle.setAccessibleName(t("viewer.toggle"))
        self.viewer.retranslate()
        self._render()
        self._render_header()
