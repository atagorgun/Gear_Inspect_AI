"""Qt Widgets shell (05A): sidebar, header, status bar and the Home / Settings pages.

The UI only renders view data and calls application services. It contains no
verdict logic. Only implemented pages and actions are shown.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import (
    QCloseEvent,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDropEvent,
    QKeySequence,
    QShortcut,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from gearinspect import __version__
from gearinspect.app import config, runtime
from gearinspect.app.backup import BackupError
from gearinspect.ai.provider import AIError, AIStatus, ModelInfo
from gearinspect.ai.settings import KEEP_ALIVE_CHOICES, TIMEOUT_RANGE_S, AISettings
from gearinspect.app.disk_usage import FolderUsage, folder_usage, format_bytes
from gearinspect.app.services import AnalysisService
from gearinspect.domain.engine import ENGINE_VERSION
from gearinspect.localization import SUPPORTED_LANGUAGES, Translator
from gearinspect.parsers.drawing_gear import READER_VERSION as DRAWING_READER_VERSION
from gearinspect.parsers.gleason_gama import PARSER_VERSION as GLEASON_READER_VERSION
from gearinspect.parsers.klingelnberg import PARSER_VERSION as KLINGELNBERG_READER_VERSION
from gearinspect.persistence.repository import OpenItems, RunSummary

from .common import heading, set_number_language
from .history import HistoryPage
from .svg_icons import icon
from .drawings import DrawingsPage
from .parts import PartsPage
from .reference_page import ReferencePage
from .library import LibraryPage
from .new_analysis import NewAnalysisPage
from .shell import HeaderBar, NavEntry, Sidebar, card
from .assistant_page import AssistantPage
from .tasks import BackgroundTask
from .theme import Tokens, apply_theme
from .theme import tokens as theme_tokens

# Shown in the status bar; read from the readers themselves (their status is not changed here).
READER_VERSIONS = (
    ("status.reader.klingelnberg", KLINGELNBERG_READER_VERSION),
    ("status.reader.gleason", GLEASON_READER_VERSION),
    ("status.reader.drawing", DRAWING_READER_VERSION),
)

NAV_ENTRIES = (
    NavEntry("nav.home", "house", None),
    NavEntry("nav.new_analysis", "file-plus", "nav.group.analysis"),
    NavEntry("nav.history", "list", "nav.group.analysis"),
    NavEntry("nav.assistant", "scan-text", "nav.group.analysis"),
    NavEntry("nav.parts", "package", "nav.group.parts"),
    NavEntry("nav.drawings", "drafting-compass", "nav.group.parts"),
    NavEntry("nav.library", "book-open", "nav.group.data"),
    NavEntry("nav.reference", "hard-drive", "nav.group.data"),
    NavEntry("nav.settings", "settings", None),
)
PAGE_KEYS = tuple(e.key for e in NAV_ENTRIES)
NAV_GROUPS = ("nav.group.analysis", "nav.group.parts", "nav.group.data")
HOME, NEW_ANALYSIS, HISTORY, ASSISTANT, PARTS, DRAWINGS, LIBRARY, REFERENCE, SETTINGS = range(len(PAGE_KEYS))


def _pdf_paths(event: QDragEnterEvent | QDropEvent) -> list[Path]:
    urls = event.mimeData().urls() if event.mimeData().hasUrls() else []
    return [Path(u.toLocalFile()) for u in urls if u.isLocalFile() and u.toLocalFile().lower().endswith(".pdf")]


class DropZone(QFrame):
    """Accepts dropped PDF files and hands them on; it does not start an analysis by itself."""

    files_dropped = Signal(list)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("dropZone")
        self.setAcceptDrops(True)
        self.setMinimumHeight(64)
        self.label = QLabel()
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addWidget(self.label)

    def _set_active(self, active: bool) -> None:
        self.setProperty("active", "true" if active else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if _pdf_paths(event):
            self._set_active(True)
            event.acceptProposedAction()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:  # noqa: N802
        self._set_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        self._set_active(False)
        paths = _pdf_paths(event)
        if paths:
            event.acceptProposedAction()
            self.files_dropped.emit(paths)


class HomePage(QWidget):
    """Dashboard: quick actions, drop zone, recent runs, open items, data-folder use (05A).

    Every number comes from the database or the file system; nothing is estimated.
    """

    new_inspection_requested = Signal()
    demo_requested = Signal()
    open_run_requested = Signal(str)
    files_dropped = Signal(list)

    def __init__(self, tr: Translator, tokens: Tokens | None = None) -> None:
        super().__init__()
        self._tr = tr
        tk = tokens or theme_tokens()
        self._runs: list[RunSummary] = []
        self._open: OpenItems | None = None
        self._disk: tuple[str, dict[str, Any]] = ("home.disk_checking", {})
        self._disk_usage: FolderUsage | None = None
        self._last_message: tuple[str, dict[str, Any]] | None = None
        self.heading = heading(QLabel())
        self.candidate_warning = QLabel()
        self.candidate_warning.setObjectName("warningBanner")
        self.candidate_warning.setWordWrap(True)
        self.disclaimer = QLabel()
        self.disclaimer.setObjectName("muted")
        self.disclaimer.setWordWrap(True)
        # quick actions
        self.actions_title = QLabel()
        actions_card, actions = card(self.actions_title)
        self.new_button = QPushButton()
        self.new_button.setObjectName("primary")
        self.new_button.setIcon(icon("file-plus", "#ffffff", None, tk.icon_size))
        self.new_button.clicked.connect(self.new_inspection_requested)
        self.demo_button = QPushButton()
        self.demo_button.setIcon(icon("play", tk.text, None, tk.icon_size))
        self.demo_button.clicked.connect(self.demo_requested)
        buttons = QHBoxLayout()
        buttons.addWidget(self.new_button)
        buttons.addWidget(self.demo_button)
        buttons.addStretch(1)
        actions.addLayout(buttons)
        self.drop_zone = DropZone()
        self.drop_zone.files_dropped.connect(self.files_dropped)
        actions.addWidget(self.drop_zone)
        self.demo_warning = QLabel()
        self.demo_warning.setObjectName("muted")
        self.demo_warning.setWordWrap(True)
        actions.addWidget(self.demo_warning)
        self.message = QLabel()
        self.message.setWordWrap(True)
        actions.addWidget(self.message)
        # recent runs
        self.recent_label = QLabel()
        recent_card, recent = card(self.recent_label)
        self.recent_list = QListWidget()
        self.recent_list.itemActivated.connect(self._activated)
        self.recent_hint = QLabel()
        self.recent_hint.setObjectName("muted")
        recent.addWidget(self.recent_list, 1)
        recent.addWidget(self.recent_hint)
        # open items
        self.pending_label = QLabel()
        pending_card, pending = card(self.pending_label)
        self.pending_counts = QLabel()
        self.pending_counts.setWordWrap(True)
        self.pending_list = QListWidget()
        self.pending_list.itemActivated.connect(self._activated)
        pending.addWidget(self.pending_counts)
        pending.addWidget(self.pending_list, 1)
        # data folder
        self.disk_title = QLabel()
        disk_card, disk = card(self.disk_title)
        self.disk_label = QLabel()
        self.disk_label.setWordWrap(True)
        self.disk_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        disk.addWidget(self.disk_label)
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.addWidget(pending_card, 1)
        right_layout.addWidget(disk_card)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.addWidget(recent_card)
        self.splitter.addWidget(right)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(10)
        # The candidate warning already says that parts are never accepted automatically, so the
        # older one-line disclaimer is kept for its text but not shown twice.
        self.disclaimer.hide()
        for w in (self.heading, self.candidate_warning, actions_card):
            layout.addWidget(w)
        layout.addWidget(self.splitter, 1)

    # -- data ------------------------------------------------------------------------
    def set_runs(self, runs: list[RunSummary]) -> None:
        self._runs = runs[:10]
        self._render_runs()

    def set_open_items(self, items: OpenItems | None) -> None:
        self._open = items
        self._render_open()

    def set_disk_usage(self, usage: FolderUsage | None, error: BaseException | None = None) -> None:
        self._disk_usage = usage
        if usage is None:
            self._disk = ("home.disk_failed", {"reason": type(error).__name__ if error else "?"})
        else:
            self._disk = ("", {})
        self._render_disk()

    def show_message(self, key: str, **kwargs: Any) -> None:
        self._last_message = (key, kwargs)
        self.retranslate()

    def _activated(self, entry: QListWidgetItem) -> None:
        run_id = entry.data(Qt.ItemDataRole.UserRole)
        if run_id:
            self.open_run_requested.emit(str(run_id))

    # -- rendering -------------------------------------------------------------------
    def _run_text(self, r: RunSummary) -> str:
        t = self._tr.t
        tag = t("history.synthetic") if r.is_synthetic else t("history.real")
        text = f"[{tag}] {r.created_at[:19].replace('T', ' ')} — {t('verdict.' + r.program_verdict)}"
        if r.drawing_verdict:
            text += " · " + t("home.drawing_verdict", verdict=t("verdict." + r.drawing_verdict))
        return text

    def _render_runs(self) -> None:
        t = self._tr.t
        self.recent_list.clear()
        if not self._runs:
            self.recent_list.addItem(t("home.no_runs"))
            return
        for r in self._runs:
            entry = QListWidgetItem(self._run_text(r))
            entry.setData(Qt.ItemDataRole.UserRole, r.id)
            self.recent_list.addItem(entry)

    def _render_open(self) -> None:
        t = self._tr.t
        self.pending_list.clear()
        o = self._open
        if o is None:
            self.pending_counts.setText("—")
            return
        if not (o.review_required or o.insufficient_data):
            self.pending_counts.setText(t("home.pending_none", runs=o.latest_runs))
        else:
            self.pending_counts.setText(t("home.pending_counts", review=o.review_required,
                                          insufficient=o.insufficient_data, runs=o.latest_runs))
        for r in o.pending:
            entry = QListWidgetItem(self._run_text(r))
            entry.setData(Qt.ItemDataRole.UserRole, r.id)
            self.pending_list.addItem(entry)

    def _render_disk(self) -> None:
        t = self._tr.t
        usage = self._disk_usage
        if usage is None:
            self.disk_label.setText(t(self._disk[0], **self._disk[1]))
            return
        comma = self._tr.language == "tr"
        lines = [t("home.disk_total", size=format_bytes(usage.total_bytes, comma), files=usage.files)]
        lines += [f"  {name}: {format_bytes(size, comma)}" for name, size in usage.by_folder if size]
        if usage.unreadable:
            lines.append(t("home.disk_unreadable", count=usage.unreadable))
        self.disk_label.setText("\n".join(lines))

    def retranslate(self) -> None:
        t = self._tr.t
        self.heading.setText(t("home.heading"))
        self.candidate_warning.setText(t("home.candidate_warning"))
        self.disclaimer.setText(t("app.decision_support"))
        self.actions_title.setText(t("home.quick_actions"))
        self.new_button.setText(t("home.new_inspection"))
        self.new_button.setToolTip(t("home.new_inspection_tip"))
        self.demo_button.setText(t("home.demo_button"))
        self.demo_warning.setText(t("home.demo_warning"))
        self.drop_zone.label.setText(t("home.drop_here"))
        self.recent_label.setText(t("home.recent"))
        self.recent_hint.setText(t("home.open_hint"))
        self.pending_label.setText(t("home.pending"))
        self.disk_title.setText(t("home.disk"))
        if self._last_message:
            key, kwargs = self._last_message
            # Verdict values are stored as codes and translated at display time.
            shown = {k: t("verdict." + v) if k == "verdict" else v for k, v in kwargs.items()}
            self.message.setText(t(key, **shown))
        self._render_runs()
        self._render_open()
        self._render_disk()


class SettingsPage(QWidget):
    language_changed = Signal(str)
    ocr_state = Signal(str)  # "checking", "available", "unavailable" (status bar)

    def __init__(self, tr: Translator, data_dir: str, schema_version: str,
                 service: AnalysisService | None = None) -> None:
        super().__init__()
        self._tr = tr
        self._schema = schema_version
        self._service = service
        self._ocr_text: tuple[str, dict[str, str]] = ("settings.ocr.not_checked", {})
        self._ai_text: tuple[str, dict[str, str]] = ("settings.ai.not_checked", {})
        self._tasks: list[BackgroundTask] = []
        self.heading = heading(QLabel())
        self.language_label = QLabel()
        self.language_combo = QComboBox()
        for code in SUPPORTED_LANGUAGES:
            self.language_combo.addItem(code, code)
        self.language_combo.setCurrentIndex(SUPPORTED_LANGUAGES.index(tr.language))
        self.language_combo.currentIndexChanged.connect(
            lambda i: self.language_changed.emit(self.language_combo.itemData(i))
        )
        self.data_dir_label = QLabel()
        self.data_dir_value = QLabel(data_dir)
        self.data_dir_value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.data_note = QLabel()
        self.data_note.setWordWrap(True)
        self.examples_label, self.examples_value = QLabel(), QLabel()
        self.licenses_label, self.licenses_value = QLabel(), QLabel()
        for value in (self.examples_value, self.licenses_value):
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.versions = QLabel()
        self.versions.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        # Long paths (install or data folder) must not widen the window beyond small screens:
        # these labels may be narrower than their text; the full text is the tooltip and stays
        # selectable with mouse or keyboard (Ctrl+A, Ctrl+C).
        for value in (self.data_dir_value, self.examples_value, self.licenses_value, self.versions):
            value.setMinimumWidth(120)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                          | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        form = QFormLayout()
        form.addRow(self.language_label, self.language_combo)
        form.addRow(self.data_dir_label, self.data_dir_value)
        form.addRow("", self.data_note)
        form.addRow(self.examples_label, self.examples_value)
        form.addRow(self.licenses_label, self.licenses_value)
        # OCR (Tesseract): status is read lazily in the background on first show.
        self.ocr_group = QGroupBox()
        self.ocr_status = QLabel()
        self.ocr_status.setWordWrap(True)
        self.ocr_status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.ocr_program = QLabel()
        self.ocr_program.setWordWrap(True)
        self.ocr_program.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.ocr_choose = QPushButton()
        self.ocr_choose.clicked.connect(self._choose_ocr_program)
        self.ocr_auto = QPushButton()
        self.ocr_auto.clicked.connect(lambda: self.set_ocr_program(None))
        ocr_buttons = QHBoxLayout()
        ocr_buttons.addWidget(self.ocr_choose)
        ocr_buttons.addWidget(self.ocr_auto)
        ocr_buttons.addStretch(1)
        ocr_layout = QVBoxLayout(self.ocr_group)
        ocr_layout.addWidget(self.ocr_status)
        ocr_layout.addWidget(self.ocr_program)
        ocr_layout.addLayout(ocr_buttons)
        # Local AI (off by default; loopback endpoints only; nothing is downloaded).
        self.ai_group = QGroupBox()
        self.ai_enabled = QCheckBox()
        self.ai_enabled.setMinimumWidth(120)  # long text must not widen the window (tooltip has it all)
        self.ai_endpoint = QLineEdit()
        # 06A: models are chosen from the models installed in the local runtime (filled by the check);
        # cloud models are never listed. The saved model stays listed even while the runtime is off.
        self.ai_model, self.ai_vision_model = QComboBox(), QComboBox()
        for combo in (self.ai_model, self.ai_vision_model):
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(16)
            combo.currentIndexChanged.connect(lambda _i: self._render_model_note())
        self.ai_endpoint_label, self.ai_model_label, self.ai_vision_label = QLabel(), QLabel(), QLabel()
        self.ai_limits_label, self.ai_timeout_label, self.ai_unload_label = QLabel(), QLabel(), QLabel()
        self.ai_timeout = QSpinBox()
        self.ai_timeout.setRange(int(TIMEOUT_RANGE_S[0]), int(TIMEOUT_RANGE_S[1]))
        self.ai_timeout.setSuffix(" s")
        self.ai_unload = QComboBox()
        for value in KEEP_ALIVE_CHOICES:
            self.ai_unload.addItem("", value)
        self.ai_model_note = QLabel()
        self.ai_model_note.setObjectName("muted")
        self.ai_model_note.setWordWrap(True)
        self._ai_models: tuple[ModelInfo, ...] = ()
        self.ai_note = QLabel()
        self.ai_note.setWordWrap(True)
        self.ai_save = QPushButton()
        self.ai_save.clicked.connect(self.save_ai_settings)
        self.ai_test = QPushButton()
        self.ai_test.clicked.connect(self.check_ai)
        self.ai_status = QLabel()
        self.ai_status.setWordWrap(True)
        self.ai_status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        ai_form = QFormLayout()
        ai_form.addRow("", self.ai_enabled)
        ai_form.addRow(self.ai_endpoint_label, self.ai_endpoint)
        ai_form.addRow(self.ai_model_label, self.ai_model)
        ai_form.addRow(self.ai_vision_label, self.ai_vision_model)
        limits = QHBoxLayout()
        for w in (self.ai_timeout_label, self.ai_timeout, self.ai_unload_label, self.ai_unload):
            limits.addWidget(w)
        limits.addStretch(1)
        ai_form.addRow(self.ai_limits_label, limits)
        ai_form.addRow("", self.ai_model_note)
        ai_buttons = QHBoxLayout()
        ai_buttons.addWidget(self.ai_save)
        ai_buttons.addWidget(self.ai_test)
        ai_buttons.addStretch(1)
        ai_layout = QVBoxLayout(self.ai_group)
        ai_layout.addLayout(ai_form)
        ai_layout.addLayout(ai_buttons)
        ai_layout.addWidget(self.ai_status)
        ai_layout.addWidget(self.ai_note)
        self._load_ai_settings()
        # Backup and verified restore (05B). The active data folder is never changed by a restore.
        self.backup_group = QGroupBox()
        self.backup_note = QLabel()
        self.backup_note.setWordWrap(True)
        self.backup_note.setObjectName("muted")
        self.backup_button = QPushButton()
        self.backup_button.clicked.connect(self.start_backup)
        self.verify_button = QPushButton()
        self.verify_button.clicked.connect(lambda: self._choose_backup(self.verify_folder))
        self.restore_button = QPushButton()
        self.restore_button.clicked.connect(lambda: self._choose_backup(self.restore_folder))
        self.activate_button = QPushButton()
        self.activate_button.clicked.connect(lambda: self.activate_restored())
        self.default_folder_button = QPushButton()
        self.default_folder_button.clicked.connect(lambda: self.use_default_folder())
        self.backup_status = QLabel()
        self.backup_status.setWordWrap(True)
        self.backup_status.setMinimumWidth(120)
        self.backup_status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                                   | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        backup_buttons = QHBoxLayout()
        for button in (self.backup_button, self.verify_button, self.restore_button):
            backup_buttons.addWidget(button)
        backup_buttons.addStretch(1)
        switch_buttons = QHBoxLayout()
        switch_buttons.addWidget(self.activate_button)
        switch_buttons.addWidget(self.default_folder_button)
        switch_buttons.addStretch(1)
        backup_layout = QVBoxLayout(self.backup_group)
        backup_layout.addWidget(self.backup_note)
        backup_layout.addLayout(backup_buttons)
        backup_layout.addWidget(self.backup_status)
        backup_layout.addLayout(switch_buttons)
        self._backup_text: tuple[str, dict[str, Any]] = ("", {})
        self._restored: Path | None = None
        self._backup_busy = False
        self.ocr_group.setVisible(service is not None)
        self.ai_group.setVisible(service is not None)
        self.backup_group.setVisible(service is not None and service.data_root is not None)
        # 06A: the settings grow with each feature; they scroll instead of needing a tall screen.
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.addWidget(self.heading)
        layout.addLayout(form)
        layout.addWidget(self.ocr_group)
        layout.addWidget(self.ai_group)
        layout.addWidget(self.backup_group)
        layout.addWidget(self.versions)
        layout.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        self._ocr_checked = False
        self._ai_checked = False
        self._update_backup_buttons()

    # -- OCR -------------------------------------------------------------------
    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._ocr_checked:
            self.check_ocr()
        # 06A: one background health check on first show when AI is on (never at startup).
        if not self._ai_checked and self._service is not None and self._service.ai_settings().enabled:
            self.check_ai()

    def check_ocr(self) -> BackgroundTask | None:
        if self._service is None:
            return None
        self._ocr_checked = True
        self._set_ocr("settings.ocr.checking")
        return self._run(self._service.ocr_status, self._ocr_done)

    def _choose_ocr_program(self) -> None:
        name = "tesseract.exe" if sys.platform == "win32" else "tesseract"
        start = str(self._service.ocr_program() or "") if self._service else ""
        path, _ = QFileDialog.getOpenFileName(self, self._tr.t("settings.ocr.choose_title"), start,
                                              f"Tesseract ({name});;* (*)")
        if path:
            self.set_ocr_program(Path(path))

    def set_ocr_program(self, program: Path | None) -> BackgroundTask | None:
        """Remember the chosen program (None: automatic discovery) and check it in the background."""
        if self._service is None:
            return None
        try:
            self._service.set_ocr_program(program)
        except (OSError, RuntimeError) as exc:
            self._set_ocr("settings.ocr.choose_failed", reason=type(exc).__name__)
            return None
        self._render_ocr_program()
        return self.check_ocr()

    def _render_ocr_program(self) -> None:
        program = self._service.ocr_program() if self._service else None
        t = self._tr.t
        self.ocr_program.setText(t("settings.ocr.program_user", path=str(program)) if program
                                 else t("settings.ocr.program_auto"))
        self.ocr_auto.setEnabled(program is not None)

    def _ocr_done(self, status: Any, error: Any) -> None:
        if error is not None or status is None:
            self._set_ocr("settings.ocr.unavailable", reason=type(error).__name__ if error else "OCR_NOT_CONFIGURED")
        elif status.available:
            self._set_ocr("settings.ocr.available", version=status.version or "?",
                          languages=", ".join(status.languages), program=str(status.program))
            if status.configured_unusable:
                self._set_ocr("settings.ocr.available_fallback", version=status.version or "?",
                              languages=", ".join(status.languages), program=str(status.program),
                              reason=status.configured_unusable)
        else:
            reason = status.reason or "?"
            if status.missing_languages:
                reason += " (" + ", ".join(status.missing_languages) + ")"
            if status.configured_unusable:
                reason += "; " + status.configured_unusable
            self._set_ocr("settings.ocr.unavailable", reason=reason)

    def _set_ocr(self, key: str, **kw: str) -> None:
        self._ocr_text = (key, kw)
        self.ocr_status.setText(self._tr.t(key, **kw))
        state = {"settings.ocr.checking": "checking", "settings.ocr.available": "available",
                 "settings.ocr.available_fallback": "available",
                 "settings.ocr.unavailable": "unavailable"}.get(key)
        if state:
            self.ocr_state.emit(state)

    # -- local AI ----------------------------------------------------------------
    def _load_ai_settings(self) -> None:
        if self._service is None:
            return
        s = self._service.ai_settings()
        self.ai_enabled.setChecked(s.enabled)
        self.ai_endpoint.setText(s.endpoint)
        self.ai_timeout.setValue(int(s.timeout_s))
        self.ai_unload.setCurrentIndex(max(self.ai_unload.findData(s.keep_alive), 0))
        self._fill_models(s.model, s.vision_model)

    def _fill_models(self, model: str, vision_model: str) -> None:
        """Installed local models (after a check) plus the saved choice; never cloud models."""
        names = [m.name for m in self._ai_models if not m.remote]
        for combo, chosen, optional in ((self.ai_model, model, False), (self.ai_vision_model, vision_model, True)):
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("—", "")
            for name in names + ([chosen] if chosen and chosen not in names else []):
                combo.addItem(name, name)
            combo.setCurrentIndex(max(combo.findData(chosen), 0))
            combo.blockSignals(False)
        self._render_model_note()

    def select_ai_model(self, name: str, *, vision: bool = False) -> bool:
        combo = self.ai_vision_model if vision else self.ai_model
        index = combo.findData(name)
        if index < 0:
            return False
        combo.setCurrentIndex(index)
        return True

    def _render_model_note(self) -> None:
        """Resource note of the chosen model (as reported by the runtime) and the licence reminder."""
        t = self._tr.t
        name = self.ai_model.currentData() or ""
        info = next((m for m in self._ai_models if m.name == name), None)
        if info is None:
            detail = t("settings.ai.model_unknown") if name else ""
        else:
            size = f"{info.size_bytes / 1e9:.1f} GB" if info.size_bytes else "?"
            detail = t("settings.ai.model_detail", size=size, params=info.parameter_size or "?",
                       quant=info.quantization or "?", family=info.family or "?")
        self.ai_model_note.setText("\n".join(x for x in (detail, t("settings.ai.resource_note")) if x))

    def save_ai_settings(self) -> bool:
        if self._service is None:
            return False
        current = self._service.ai_settings()
        del current
        settings = AISettings(enabled=self.ai_enabled.isChecked(), endpoint=self.ai_endpoint.text().strip(),
                              model=str(self.ai_model.currentData() or ""),
                              vision_model=str(self.ai_vision_model.currentData() or ""),
                              timeout_s=float(self.ai_timeout.value()),
                              keep_alive=str(self.ai_unload.currentData()))
        try:
            self._service.save_ai_settings(settings)
        except AIError as exc:
            self._set_ai("settings.ai.save_failed", reason=exc.code)
            return False
        except OSError as exc:
            self._set_ai("settings.ai.save_failed", reason=type(exc).__name__)
            return False
        self._set_ai("settings.ai.saved")
        return True

    def check_ai(self) -> BackgroundTask | None:
        if self._service is None:
            return None
        self._ai_checked = True
        self._set_ai("settings.ai.checking")
        return self._run(self._service.ai_status, self._ai_done)

    def _ai_done(self, status: AIStatus | None, error: Any) -> None:
        if status is not None and status.models:
            self._ai_models = status.models
            self._fill_models(str(self.ai_model.currentData() or ""), str(self.ai_vision_model.currentData() or ""))
        if error is not None or status is None:
            self._set_ai("settings.ai.unavailable", reason=type(error).__name__ if error else "?")
        elif status.available:
            names = ", ".join(m.name for m in status.models if not m.remote) or "—"
            self._set_ai("settings.ai.available", version=status.version or "?", models=names)
        else:
            self._set_ai("settings.ai.unavailable", reason=status.reason or "?")

    def _set_ai(self, key: str, **kw: str) -> None:
        self._ai_text = (key, kw)
        self.ai_status.setText(self._tr.t(key, **kw))

    # -- backup and restore (05B) ----------------------------------------------------------------
    def _set_backup(self, key: str, **kw: Any) -> None:
        self._backup_text = (key, kw)
        self.backup_status.setText(self._tr.t(key, **kw) if key else "")

    def _update_backup_buttons(self) -> None:
        busy = self._backup_busy
        for button in (self.backup_button, self.verify_button, self.restore_button):
            button.setEnabled(not busy)
        self.activate_button.setVisible(self._restored is not None)
        self.activate_button.setEnabled(not busy)
        self.default_folder_button.setVisible(config.location_file().exists())
        self.default_folder_button.setEnabled(not busy)

    def _backup_failed(self, error: BaseException) -> None:
        if isinstance(error, BackupError):
            reason = self._tr.t("backup.error." + error.code)
            if error.detail:
                reason += f" ({error.detail})"
        else:
            reason = type(error).__name__
        self._set_backup("backup.failed", reason=reason)

    def _start(self, key: str, fn: Any, done: Any) -> BackgroundTask | None:
        if self._service is None or self._backup_busy:
            return None
        self._backup_busy = True
        self._update_backup_buttons()
        self._set_backup(key)

        def finished(result: Any, error: Any) -> None:
            self._backup_busy = False
            if error is not None:
                self._backup_failed(error)
            else:
                done(result)
            self._update_backup_buttons()

        return self._run(fn, finished)

    def start_backup(self) -> BackgroundTask | None:
        service = self._service
        if service is None:
            return None

        def done(result: Any) -> None:
            self._set_backup("backup.created", path=str(result.path), files=result.files,
                             size=format_bytes(result.total_bytes, self._tr.language == "tr"),
                             schema=result.schema_revision or "?")

        return self._start("backup.creating", service.create_backup, done)

    def _choose_backup(self, action: Any) -> None:
        start = (self._service.data_root / "backups") if self._service and self._service.data_root else Path()
        folder = QFileDialog.getExistingDirectory(self, self._tr.t("backup.choose_title"), str(start))
        if folder:
            action(Path(folder))

    def verify_folder(self, folder: Path) -> BackgroundTask | None:
        service = self._service
        if service is None:
            return None

        def done(report: Any) -> None:
            if report.ok:
                self._set_backup("backup.verified_ok", files=report.files, runs=report.runs,
                                 documents=report.documents, schema=report.schema_revision or "?",
                                 created=(report.created_at or "?")[:19].replace("T", " "))
            else:
                self._set_backup("backup.verified_bad", count=len(report.problems),
                                 problems="; ".join(report.problems[:8]))

        return self._start("backup.verifying", lambda: service.verify_backup(folder), done)

    def restore_folder(self, folder: Path) -> BackgroundTask | None:
        service = self._service
        if service is None:
            return None
        self._restored = None

        def done(report: Any) -> None:
            self._restored = report.target
            copy = report.verify_copy
            self._set_backup("backup.restored", path=str(report.target), runs=copy.runs,
                             documents=copy.documents)

        return self._start("backup.restoring", lambda: service.restore_backup(folder), done)

    def activate_restored(self, ask: bool = True) -> bool:
        """From the next start, use the restored and verified folder; nothing is deleted."""
        if self._restored is None:
            return False
        if ask and QMessageBox.question(
                self, self._tr.t("backup.activate_confirm_title"),
                self._tr.t("backup.activate_confirm", path=str(self._restored))) != QMessageBox.StandardButton.Yes:
            return False
        try:
            config.set_active_data_root(self._restored)
        except (OSError, ValueError) as exc:
            self._backup_failed(exc)
            return False
        self._set_backup("backup.activated", path=str(self._restored))
        self._update_backup_buttons()
        return True

    def use_default_folder(self) -> bool:
        try:
            config.set_active_data_root(None)
        except OSError as exc:
            self._backup_failed(exc)
            return False
        self._set_backup("backup.default_restored", path=str(config.default_data_root()))
        self._update_backup_buttons()
        return True

    def _run(self, fn: Any, done: Any) -> BackgroundTask:
        task = BackgroundTask(fn, self)
        task.done.connect(done)
        task.done.connect(lambda *_a: self._tasks.remove(task) if task in self._tasks else None)
        self._tasks.append(task)
        task.start()
        return task

    def wait_for_tasks(self, ms: int = 10000) -> None:
        for task in list(self._tasks):
            task.wait(ms)

    def retranslate(self) -> None:
        t = self._tr.t
        self.heading.setText(t("settings.heading"))
        self.language_label.setText(t("settings.language"))
        for i, code in enumerate(SUPPORTED_LANGUAGES):
            self.language_combo.setItemText(i, t("lang." + code))
        self.data_dir_label.setText(t("settings.data_dir"))
        self.data_note.setText(t("settings.data_note"))
        self.examples_label.setText(t("settings.examples"))
        self.licenses_label.setText(t("settings.licenses"))
        examples, licenses = runtime.examples_dir(), runtime.licenses_dir()
        self.examples_value.setText(str(examples) if examples else "—")
        self.licenses_value.setText(str(licenses) if licenses else t("settings.not_packaged"))
        self.versions.setText(t("settings.versions", app=runtime.version_text(), engine=ENGINE_VERSION,
                                schema=self._schema))
        for value in (self.data_dir_value, self.examples_value, self.licenses_value, self.versions):
            value.setToolTip(value.text())
        self.ocr_group.setTitle(t("settings.ocr.title"))
        self.ocr_choose.setText(t("settings.ocr.choose"))
        self.ocr_auto.setText(t("settings.ocr.auto"))
        self._render_ocr_program()
        self.ocr_status.setText(t(self._ocr_text[0], **self._ocr_text[1]))
        self.ai_group.setTitle(t("settings.ai.title"))
        self.ai_enabled.setText(t("settings.ai.enabled"))
        self.ai_enabled.setToolTip(t("settings.ai.enabled"))
        self.ai_endpoint_label.setText(t("settings.ai.endpoint"))
        self.ai_model_label.setText(t("settings.ai.model"))
        self.ai_vision_label.setText(t("settings.ai.vision_model"))
        self.ai_limits_label.setText(t("settings.ai.limits"))
        self.ai_timeout_label.setText(t("settings.ai.timeout"))
        self.ai_timeout.setToolTip(t("settings.ai.timeout_tip"))
        self.ai_unload_label.setText(t("settings.ai.unload"))
        for i in range(self.ai_unload.count()):
            self.ai_unload.setItemText(i, t("settings.ai.unload." + str(self.ai_unload.itemData(i))))
        self._render_model_note()
        self.ai_save.setText(t("settings.ai.save"))
        self.ai_test.setText(t("settings.ai.test"))
        self.ai_note.setText(t("settings.ai.note"))
        self.ai_status.setText(t(self._ai_text[0], **self._ai_text[1]))
        self.backup_group.setTitle(t("backup.title"))
        self.backup_note.setText(t("backup.note"))
        self.backup_button.setText(t("backup.create"))
        self.verify_button.setText(t("backup.verify"))
        self.restore_button.setText(t("backup.restore"))
        self.activate_button.setText(t("backup.activate"))
        self.default_folder_button.setText(t("backup.use_default"))
        if self._backup_text[0]:
            self.backup_status.setText(t(self._backup_text[0], **self._backup_text[1]))


class MainWindow(QMainWindow):
    def __init__(self, tr: Translator, service: AnalysisService, *, data_dir: str,
                 schema_version: str) -> None:
        super().__init__()
        self._tr = tr
        self._service = service
        self._data_dir = Path(data_dir)
        self._ocr_state = "checking"
        self._tasks: list[BackgroundTask] = []
        self.tokens = apply_theme(self)
        set_number_language(tr.language)
        self.nav = Sidebar(NAV_ENTRIES, self.tokens)
        self.header = HeaderBar(self.tokens)
        self.home = HomePage(tr, self.tokens)
        self.new_analysis = NewAnalysisPage(tr, service)
        self.history = HistoryPage(tr, service)
        self.settings = SettingsPage(tr, data_dir, schema_version, service)
        self.library = LibraryPage(tr, service)
        self.drawings = DrawingsPage(tr, service)
        self.parts = PartsPage(tr, service)
        self.reference = ReferencePage(tr, service)
        self.assistant = AssistantPage(tr, service)
        self.stack = QStackedWidget()
        self.stack.setObjectName("pageStack")
        for page in self.pages:
            # The header shows the page title; the pages' own headings stay for their texts only.
            page_heading = getattr(page, "heading", None)
            if isinstance(page_heading, QLabel):
                page_heading.hide()
            self.stack.addWidget(page)
        self.nav.currentRowChanged.connect(self._page_changed)
        self.header.job_clicked.connect(lambda: self.nav.setCurrentRow(NEW_ANALYSIS))
        self.home.new_inspection_requested.connect(lambda: self.nav.setCurrentRow(NEW_ANALYSIS))
        self.home.demo_requested.connect(self.run_demo)
        self.home.open_run_requested.connect(self.open_run)
        self.home.files_dropped.connect(self.open_files)
        self.history.refresh_requested.connect(self.refresh_runs)
        self.history.run_created.connect(lambda _id: self.refresh_runs())
        self.new_analysis.job_finished.connect(self._on_job_finished)
        self.new_analysis.job_state_changed.connect(self._render_job)
        self.new_analysis.batch_finished.connect(lambda _items: (self.refresh_runs(), self.refresh_disk_usage()))
        self.new_analysis.open_run_requested.connect(self.open_run)
        self.new_analysis.show_history_requested.connect(lambda: self.nav.setCurrentRow(HISTORY))
        self.parts.start_analysis_requested.connect(self.start_analysis_for_part)
        self.parts.open_run_requested.connect(self.open_run)
        self.parts.open_drawing_requested.connect(self.open_drawing)
        self.parts.parts_changed.connect(self.refresh_runs)
        self.assistant.open_run_requested.connect(self.open_run)
        self.assistant.open_part_requested.connect(self.open_part)
        self.assistant.open_drawing_requested.connect(self.open_drawing)
        self.reference.changed.connect(self.refresh_disk_usage)
        self.reference.upload.state_changed.connect(self._sync_jobs)
        self.new_analysis.job_state_changed.connect(self._sync_jobs)
        self.new_analysis.batch.state_changed.connect(self._sync_jobs)
        self.settings.language_changed.connect(self.set_language)
        self.settings.ocr_state.connect(self._set_ocr_state)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        content_layout.addWidget(self.header)
        content_layout.addWidget(self.stack, 1)
        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.nav)
        layout.addWidget(content, 1)
        self.setCentralWidget(central)
        # status bar: offline (from configuration), OCR, readers, version
        self.offline_icon, self.offline_label = QLabel(), QLabel()
        self.ocr_icon, self.ocr_label = QLabel(), QLabel()
        self.readers_icon, self.readers_label = QLabel(), QLabel()
        self.readers_label.setObjectName("readerStatus")
        self.version_label = QLabel()
        size = self.tokens.icon_size - 4
        self.offline_icon.setPixmap(icon("wifi-off", self.tokens.text_muted, None, size).pixmap(size, size))
        self.ocr_icon.setPixmap(icon("scan-text", self.tokens.text_muted, None, size).pixmap(size, size))
        self.readers_icon.setPixmap(icon("shield-alert", self.tokens.warning_text, None, size).pixmap(size, size))
        bar = self.statusBar()
        bar.setSizeGripEnabled(True)
        for w in (self.offline_icon, self.offline_label):
            bar.addWidget(w)
        bar.addWidget(QLabel("·"))
        for w in (self.ocr_icon, self.ocr_label):
            bar.addWidget(w)
        bar.addWidget(QLabel("·"))
        for w in (self.readers_icon, self.readers_label):
            bar.addWidget(w)
        bar.addPermanentWidget(self.version_label)
        self._shortcuts: list[QShortcut] = []
        for row in range(len(PAGE_KEYS)):
            self._shortcut(f"Ctrl+{row + 1}", lambda r=row: self.nav.setCurrentRow(r))
        self._shortcut("Ctrl+N", lambda: self.nav.setCurrentRow(NEW_ANALYSIS))
        self._shortcut("Ctrl+B", lambda: self.nav.set_collapsed(not self.nav.collapsed))
        # 05L: every page fits 1280x720 with the Windows task bar (Windows display scaling included).
        self.setMinimumSize(960, 600)
        self.resize(1366, 768)
        self.nav.setCurrentRow(HOME)
        self.retranslate()
        self.refresh_runs()
        # Background checks: nothing heavy runs on the UI thread at startup.
        self.settings.check_ocr()
        self.refresh_disk_usage()

    @property
    def pages(self) -> tuple[QWidget, ...]:
        return (self.home, self.new_analysis, self.history, self.assistant, self.parts, self.drawings, self.library,
                self.reference, self.settings)

    def _shortcut(self, keys: str, slot: Any) -> None:
        shortcut = QShortcut(QKeySequence(keys), self)
        shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        shortcut.activated.connect(slot)
        self._shortcuts.append(shortcut)

    def _page_changed(self, row: int) -> None:
        self.stack.setCurrentIndex(row)
        if row == DRAWINGS:  # drawings read in analyses appear here too; the list query is small
            self.drawings.refresh()
        elif row == PARTS:  # loaded when shown, not at startup
            self.parts.refresh()
        elif row == ASSISTANT:  # 06B: settings and part list read when shown; no AI request
            self.assistant.refresh()
        self.header.title.setText(self._tr.t(PAGE_KEYS[row]))

    # -- navigation helpers ------------------------------------------------------------
    def open_run(self, run_id: str) -> None:
        self.nav.setCurrentRow(HISTORY)
        self.history.select_run(run_id)

    def open_part(self, part_id: str) -> None:
        self.nav.setCurrentRow(PARTS)
        self.parts.select_part(part_id)

    def open_drawing(self, document_id: str) -> None:
        self.nav.setCurrentRow(DRAWINGS)
        self.drawings.select_drawing(document_id)

    def start_analysis_for_part(self, part_id: str, revision_id: Any, author: str, label: str) -> None:
        """From a part card: New analysis opens with the part shown; the person picks the PDF."""
        self.nav.setCurrentRow(NEW_ANALYSIS)
        if not self.new_analysis.running:
            self.new_analysis.set_part_context((part_id, revision_id, author, label))

    def open_files(self, paths: list[Path]) -> None:
        """Dropped on Home: the first PDF is selected on New analysis (nothing starts by itself)."""
        if not paths:
            return
        self.nav.setCurrentRow(NEW_ANALYSIS)
        if self.new_analysis.running:
            return
        if len(paths) == 1 and not paths[0].is_dir():
            self.new_analysis.set_file(paths[0])
        else:  # 05F: several files go to the batch queue (not started)
            self.new_analysis.add_to_queue(paths)

    # -- status ------------------------------------------------------------------------------
    def _set_ocr_state(self, state: str) -> None:
        self._ocr_state = state
        self.ocr_label.setText(self._tr.t("status.ocr." + state))

    def _sync_jobs(self) -> None:
        """Jobs run one after another: the archive upload and New analysis block each other."""
        page, upload = self.new_analysis, self.reference.upload
        page.external_busy = upload.running
        page._update_state()
        upload.blocked = page.running or page.batch.running
        upload._update_state()
        self._render_job()

    def _render_job(self) -> None:
        t = self._tr.t
        page = self.new_analysis
        queue = page.batch if page.batch.running else self.reference.upload
        if queue.running:
            n, total, current = queue.current()
            stage = t("stage." + current.stage) if current is not None and current.stage else t("status.job.starting")
            self.header.set_job(t("status.job.batch", n=n, total=total, stage=stage), True,
                                t("status.job.running_tip", name=current.path.name if current else "—"))
        elif page.running:
            stage = t("stage." + page.stage) if page.stage else t("status.job.starting")
            name = page.current_file.name if page.current_file else "—"
            self.header.set_job(t("status.job.running", stage=stage), True, t("status.job.running_tip", name=name))
        else:
            self.header.set_job(t("status.job.idle"), False, t("status.job.idle_tip"))

    def refresh_disk_usage(self) -> None:
        if any(task.running for task in self._tasks):
            return
        task = BackgroundTask(lambda: folder_usage(self._data_dir), self)
        task.done.connect(self.home.set_disk_usage)
        task.done.connect(lambda *_a: self._tasks.remove(task) if task in self._tasks else None)
        self._tasks.append(task)
        task.start()

    def set_language(self, language: str) -> None:
        if language != self._tr.language:
            self._tr.set_language(language)
            set_number_language(language)
            self.retranslate()

    def retranslate(self) -> None:
        t = self._tr.t
        self.setWindowTitle(f"{t('app.title')} {__version__}")
        self.nav.set_texts([t(key) for key in PAGE_KEYS], {g: t(g) for g in NAV_GROUPS},
                           t("nav.toggle_tip"), t("brand.product_line"))
        for page in self.pages:
            page.retranslate()  # type: ignore[attr-defined]
        self.header.title.setText(t(PAGE_KEYS[max(self.nav.currentRow(), 0)]))
        self._render_job()
        self.offline_label.setText(t("status.offline_short"))
        self.offline_label.setToolTip(t("status.offline"))
        self.ocr_label.setText(t("status.ocr." + self._ocr_state))
        self.ocr_label.setToolTip(t("status.ocr_tip"))
        self.readers_label.setText(t("status.readers_candidate"))
        self.readers_label.setToolTip(t("status.readers_tip", versions=", ".join(
            f"{t(key)} {version}" for key, version in READER_VERSIONS)))
        self.version_label.setText(t("status.version", version=runtime.version_text()))

    def refresh_runs(self) -> None:
        runs = self._service.recent_runs()
        self.home.set_runs(runs)
        self.home.set_open_items(self._service.open_items())
        self.history.reload()  # 05E: every run, filtered and paged on the page

    def _on_job_finished(self, outcome: Any) -> None:
        if outcome.run is not None:
            self.history.select_run(str(outcome.run.id))
        self.refresh_runs()
        self.refresh_disk_usage()

    def wait_for_tasks(self, ms: int = 10000) -> None:
        for task in list(self._tasks):
            task.wait(ms)
        self.drawings.wait_for_tasks()
        self.parts.wait_for_tasks()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        # Do not leave a worker thread running: cancel and wait (saving is atomic).
        self.new_analysis.cancel_job()
        self.new_analysis.wait_for_job()
        self.new_analysis.batch.cancel()
        self.new_analysis.batch.wait()
        self.reference.upload.cancel()
        self.reference.upload.wait()
        self.settings.wait_for_tasks()
        self.history.wait_for_tasks()
        self.drawings.wait_for_tasks()
        self.parts.wait_for_tasks()
        self.wait_for_tasks()
        super().closeEvent(event)

    def run_demo(self) -> None:
        run = self._service.run_synthetic_demo()
        self.home.show_message("home.demo_done", verdict=run.scoped_verdict.verdict.value)
        self.refresh_runs()


def dump_state(window: MainWindow) -> str:
    """Debug helper used by smoke tests: visible nav labels as JSON."""
    return json.dumps([window.nav.item(i).text() for i in range(window.nav.count())], ensure_ascii=False)
