"""Qt Widgets shell (05A): sidebar, header, status bar and the Home / Settings pages.

The UI only renders view data and calls application services. It contains no
verdict logic. Only implemented pages and actions are shown.
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Any

from PySide6.QtCore import QTimer, QEasingCurve, QPropertyAnimation, Qt, Signal
from PySide6.QtGui import (
    QCloseEvent,
    QKeySequence,
    QShortcut,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGraphicsOpacityEffect,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QListWidget,
    QListWidgetItem,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from gearinspect import __version__
from gearinspect.app import config, runtime
from gearinspect.app.backup import BackupError
from gearinspect.ai import profiles as ai_places
from gearinspect.ai import reasons
from gearinspect.ai.provider import AIError, AIStatus, ModelInfo
from gearinspect.ai.settings import (
    CONTEXT_CHOICES,
    INTERPRETATION_CHOICES,
    KEEP_ALIVE_CHOICES,
    THREAD_CHOICES,
    TIMEOUT_RANGE_S,
    AISettings,
)
from gearinspect.app.disk_usage import FolderUsage, folder_usage, format_bytes
from gearinspect.app.services import AnalysisService
from gearinspect.app.session import SESSION
from gearinspect.app.ui_prefs import UiPrefs
from gearinspect.domain.engine import ENGINE_VERSION
from gearinspect.localization import SUPPORTED_LANGUAGES, Translator
from gearinspect.parsers.drawing_gear import READER_VERSION as DRAWING_READER_VERSION
from gearinspect.parsers.gleason_gama import PARSER_VERSION as GLEASON_READER_VERSION
from gearinspect.parsers.klingelnberg import PARSER_VERSION as KLINGELNBERG_READER_VERSION

from .ai_profiles import Approver, ProfileDialog
from .branding import CREDITS
from .common import heading, ocr_reason, set_number_language
from .history import HistoryPage
from .home_page import HomePage
from .svg_icons import icon
from .drawings import DrawingsPage
from .parts import PartsPage
from .reference_page import ReferencePage
from .library import LibraryPage
from .new_analysis import NewAnalysisPage
from .shell import HeaderBar, NavEntry, Sidebar
from gearinspect.ai.provider import AICancelled

from .ai_test_dialog import AITestDialog
from .assistant_page import AssistantPage
from .commentary import CommentaryQueue, status_line
from .tasks import BackgroundTask
from .login import LoginDialog
from .theme import THEME_CHOICES, Tokens, apply_theme, install_style_sheet, resolve_theme, set_theme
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
    NavEntry("nav.assistant", "message-square-text", "nav.group.analysis"),
    NavEntry("nav.parts", "package", "nav.group.parts"),
    NavEntry("nav.drawings", "drafting-compass", "nav.group.parts"),
    NavEntry("nav.library", "book-open", "nav.group.data"),
    NavEntry("nav.reference", "hard-drive", "nav.group.data"),
    NavEntry("nav.settings", "settings", None),
)
PAGE_KEYS = tuple(e.key for e in NAV_ENTRIES)
NAV_GROUPS = ("nav.group.analysis", "nav.group.parts", "nav.group.data")
HOME, NEW_ANALYSIS, HISTORY, ASSISTANT, PARTS, DRAWINGS, LIBRARY, REFERENCE, SETTINGS = range(len(PAGE_KEYS))
PAGE_ART = ("gears", "probe", "chart", "planetary", "planetary", "drawing", "library", "archive", "gears")


_log = logging.getLogger(__name__)
THEME_KEYS = {"light": "settings.theme_light", "dark": "settings.theme_dark", "system": "settings.theme_system"}


class DataFolderBox(QGroupBox):
    """Data folder use and the synthetic demo (moved from Home in 05L). Numbers come from the file system."""

    demo_requested = Signal()

    def __init__(self, tr: Translator, tokens: Tokens | None = None) -> None:
        super().__init__()
        self._tr = tr
        tk = tokens or theme_tokens()
        self._disk: tuple[str, dict[str, Any]] = ("home.disk_checking", {})
        self._disk_usage: FolderUsage | None = None
        self._last_message: tuple[str, dict[str, Any]] | None = None
        self.disk_label = QLabel()
        self.disk_label.setWordWrap(True)
        self.disk_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.demo_button = QPushButton()
        self.demo_button.setIcon(icon("play", tk.text, None, tk.icon_size))
        self.demo_button.clicked.connect(self.demo_requested)
        self.demo_warning = QLabel()
        self.demo_warning.setObjectName("muted")
        self.demo_warning.setWordWrap(True)
        self.message = QLabel()
        self.message.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(self.demo_button)
        row.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addWidget(self.disk_label)
        layout.addLayout(row)
        layout.addWidget(self.demo_warning)
        layout.addWidget(self.message)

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
        self.setTitle(t("home.disk"))
        self.demo_button.setText(t("home.demo_button"))
        self.demo_warning.setText(t("home.demo_warning"))
        if self._last_message:
            key, kwargs = self._last_message
            # Verdict values are stored as codes and translated at display time.
            shown = {k: t("verdict." + v) if k == "verdict" else v for k, v in kwargs.items()}
            self.message.setText(t(key, **shown))
        self._render_disk()


class SettingsPage(QWidget):
    language_changed = Signal(str)
    theme_changed = Signal(str)  # "light", "dark" or "system" (05L rev 2)
    animations_changed = Signal(bool)
    ocr_state = Signal(str)  # "checking", "available", "unavailable" (status bar)
    ai_changed = Signal()  # settings saved: the status bar shows where questions go
    ai_test_done = Signal()  # the model is free again after the eight-question test

    def __init__(self, tr: Translator, data_dir: str, schema_version: str,
                 service: AnalysisService | None = None) -> None:
        super().__init__()
        self._tr = tr
        self._schema = schema_version
        self._service = service
        self._ocr_text: tuple[str, dict[str, str]] = ("settings.ocr.not_checked", {})
        self._ai_text: tuple[str, dict[str, Any]] = ("settings.ai.not_checked", {})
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
        self.ai_timeout_label, self.ai_unload_label = QLabel(), QLabel()
        self.ai_timeout = QSpinBox()
        self.ai_timeout.setRange(int(TIMEOUT_RANGE_S[0]), int(TIMEOUT_RANGE_S[1]))
        self.ai_timeout.setSuffix(" s")
        self.ai_unload = QComboBox()
        for value in KEEP_ALIVE_CHOICES:
            self.ai_unload.addItem("", value)
        self.ai_context_label, self.ai_threads_label = QLabel(), QLabel()
        self.ai_context = QComboBox()
        for tokens in CONTEXT_CHOICES:
            self.ai_context.addItem(f"{tokens:,}".replace(",", "."), tokens)
        self.ai_threads = QComboBox()
        for value in THREAD_CHOICES:
            self.ai_threads.addItem(value, value)
        self.ai_auto = QCheckBox()  # 05K: background commentary after each analysis (opt-in)
        self.ai_unsaved = QLabel()  # 05K: a changed setting is used only after "Save"
        self.ai_unsaved.setObjectName("warningBanner")
        self.ai_unsaved.setWordWrap(True)
        self.ai_unsaved.setVisible(False)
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
        self.ai_questions_button = QPushButton()  # the eight questions on a stored analysis, with progress
        self.ai_questions_button.clicked.connect(self.open_ai_test)
        self.ai_questions_button.setEnabled(service is not None and bool(data_dir))
        self._data_dir = data_dir
        self.ai_test_dialog: AITestDialog | None = None
        self.ai_status = QLabel()
        self.ai_status.setWordWrap(True)
        self.ai_status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        # Final round: where a model may run, and which one is used (docs/AI_PROVIDER_CONFIGURATION.md)
        self.ai_active = QLabel()
        self.ai_active.setObjectName("sectionTitle")
        self.ai_active.setWordWrap(True)
        self.ai_mode_label, self.ai_mode = QLabel(), QComboBox()
        for place in ai_places.PLACES:
            self.ai_mode.addItem("", place)
        self.ai_mode_note = QLabel()
        self.ai_mode_note.setObjectName("muted")
        self.ai_mode_note.setWordWrap(True)
        self.ai_provider_label, self.ai_provider = QLabel(), QComboBox()
        self.ai_provider.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.ai_provider.setMinimumContentsLength(16)
        self.ai_add, self.ai_edit, self.ai_delete = QPushButton(), QPushButton(), QPushButton()
        self.ai_add.clicked.connect(lambda: self.edit_profile(None))
        self.ai_edit.clicked.connect(lambda: self.edit_profile(str(self.ai_provider.currentData() or "")))
        self.ai_delete.clicked.connect(lambda: self.delete_profile(str(self.ai_provider.currentData() or "")))
        profile_row = QHBoxLayout()
        for button in (self.ai_add, self.ai_edit, self.ai_delete):
            profile_row.addWidget(button)
        profile_row.addStretch(1)
        self.ai_interpretation_label, self.ai_interpretation = QLabel(), QComboBox()
        for value in INTERPRETATION_CHOICES:
            self.ai_interpretation.addItem("", value)
        self.confirm_mode = self._ask_mode  # replaced in tests
        ai_form = QFormLayout()
        self._ai_form = ai_form
        ai_form.addRow(self.ai_active)
        ai_form.addRow("", self.ai_enabled)
        ai_form.addRow(self.ai_mode_label, self.ai_mode)
        ai_form.addRow("", self.ai_mode_note)
        ai_form.addRow(self.ai_provider_label, self.ai_provider)
        ai_form.addRow("", profile_row)
        ai_form.addRow(self.ai_endpoint_label, self.ai_endpoint)
        ai_form.addRow(self.ai_model_label, self.ai_model)
        ai_form.addRow(self.ai_vision_label, self.ai_vision_model)
        self.ai_embedding_label, self.ai_embedding = QLabel(), QComboBox()  # 06C: optional, search by meaning
        self.ai_embedding.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.ai_embedding.setMinimumContentsLength(16)
        ai_form.addRow(self.ai_embedding_label, self.ai_embedding)
        # 05L: one limit per row (side by side they widened the page beyond small screens)
        ai_form.addRow(self.ai_timeout_label, self.ai_timeout)
        ai_form.addRow(self.ai_unload_label, self.ai_unload)
        ai_form.addRow(self.ai_context_label, self.ai_context)
        ai_form.addRow(self.ai_threads_label, self.ai_threads)
        ai_form.addRow(self.ai_interpretation_label, self.ai_interpretation)
        ai_form.addRow("", self.ai_auto)
        ai_form.addRow("", self.ai_model_note)
        ai_buttons = QHBoxLayout()
        ai_buttons.addWidget(self.ai_save)
        ai_buttons.addWidget(self.ai_test)
        ai_buttons.addWidget(self.ai_questions_button)
        ai_buttons.addStretch(1)
        ai_layout = QVBoxLayout(self.ai_group)
        ai_layout.addLayout(ai_form)
        ai_layout.addWidget(self.ai_unsaved)
        ai_layout.addLayout(ai_buttons)
        for combo in (self.ai_model, self.ai_vision_model, self.ai_embedding, self.ai_unload, self.ai_context,
                      self.ai_threads, self.ai_provider, self.ai_mode, self.ai_interpretation):
            combo.currentIndexChanged.connect(lambda _i: self._render_ai_unsaved())
        self.ai_mode.currentIndexChanged.connect(lambda _i: self._mode_changed())
        self.ai_provider.currentIndexChanged.connect(lambda _i: self._render_provider())
        for box in (self.ai_enabled, self.ai_auto):
            box.toggled.connect(lambda _c: self._render_ai_unsaved())
        self.ai_timeout.valueChanged.connect(lambda _v: self._render_ai_unsaved())
        self.ai_endpoint.textChanged.connect(lambda _t: self._render_ai_unsaved())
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
        self.data_folder = DataFolderBox(tr)
        self.ocr_group.setVisible(service is not None)
        self.ai_group.setVisible(service is not None)
        self.backup_group.setVisible(service is not None and service.data_root is not None)
        # 05L: categories on the left, one page each (each page scrolls on small screens)
        self._data_root = Path(data_dir) if data_dir else None
        self.prefs = UiPrefs.load(self._data_root)
        self.theme_label = QLabel()
        self.theme_combo = QComboBox()  # 05L rev 2: light / dark / follow the system; applied at once
        for choice in THEME_CHOICES:
            self.theme_combo.addItem("", choice)
        self.theme_combo.setCurrentIndex(THEME_CHOICES.index(self.prefs.theme))
        self.theme_combo.currentIndexChanged.connect(lambda _i: self._prefs_edited())
        self.animations_box = QCheckBox()
        self.animations_box.setChecked(self.prefs.animations)
        self.animations_box.toggled.connect(lambda _on: self._prefs_edited())
        self.number_label, self.number_value = QLabel(), QLabel()
        self.number_value.setWordWrap(True)
        self.disclaimer = QLabel()  # 05L rev 2: only here, in About
        self.disclaimer.setObjectName("muted")
        self.disclaimer.setWordWrap(True)
        self.credits = QLabel()
        self.credits.setObjectName("muted")
        self.credits.setWordWrap(True)
        self.credits.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.about_title = QLabel("GearInspect AI")
        self.about_title.setObjectName("sectionTitle")
        self.about_text = QLabel()
        self.about_text.setWordWrap(True)
        self.prototype_note = QLabel()  # the shared sign-in password is a prototype, not security
        self.prototype_note.setObjectName("muted")
        self.prototype_note.setWordWrap(True)
        general = QFormLayout()
        general.addRow(self.data_dir_label, self.data_dir_value)
        general.addRow("", self.data_note)
        general.addRow(self.examples_label, self.examples_value)
        appearance = QFormLayout()
        appearance.addRow(self.language_label, self.language_combo)
        appearance.addRow(self.theme_label, self.theme_combo)
        appearance.addRow("", self.animations_box)
        appearance.addRow(self.number_label, self.number_value)
        system = QFormLayout()
        system.addRow(self.licenses_label, self.licenses_value)
        system.addRow("", self.versions)
        self.categories = QListWidget()
        self.categories.setObjectName("categoryList")
        self.category_stack = QStackedWidget()
        tk = theme_tokens()
        self._category_keys: list[str] = []
        pages = [
            ("general", "sliders-horizontal", [general]),
            ("appearance", "languages", [appearance]),
            ("ocr", "scan-text", [self.ocr_group]),
            ("ai", "cpu", [self.ai_group]),
            ("data", "database", [self.data_folder, self.backup_group]),
            ("system", "activity", [system]),
            ("about", "info", [self.about_title, self.about_text, self.disclaimer, self.prototype_note,
                               self.credits]),
        ]
        for key, icon_name, parts in pages:
            if key in ("ocr", "ai") and service is None:
                continue
            body = QWidget()
            body_layout = QVBoxLayout(body)
            body_layout.setContentsMargins(4, 0, 8, 0)
            for part in parts:
                if isinstance(part, QFormLayout):
                    body_layout.addLayout(part)
                else:
                    body_layout.addWidget(part)
            body_layout.addStretch(1)
            page = QScrollArea()
            page.setObjectName("plain")
            page.setWidgetResizable(True)
            page.setFrameShape(QFrame.Shape.NoFrame)
            page.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            page.setWidget(body)
            self.category_stack.addWidget(page)
            entry = QListWidgetItem(icon(icon_name, tk.text, None, tk.icon_size), "")
            self.categories.addItem(entry)
            self._category_keys.append(key)
        self.categories.currentRowChanged.connect(self.category_stack.setCurrentIndex)
        self.categories.setCurrentRow(0)
        self.categories.setFixedWidth(220)
        body_row = QHBoxLayout()
        body_row.setSpacing(16)
        body_row.addWidget(self.categories)
        body_row.addWidget(self.category_stack, 1)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 10, 16, 10)
        outer.addWidget(self.heading)
        outer.addLayout(body_row, 1)
        self._ocr_checked = False
        self._ai_checked = False
        self._update_backup_buttons()

    # -- appearance (05L rev 2) ----------------------------------------------------------------
    def _prefs_edited(self) -> None:
        prefs = UiPrefs(theme=str(self.theme_combo.currentData()), animations=self.animations_box.isChecked())
        changed_theme = prefs.theme != self.prefs.theme
        changed_anim = prefs.animations != self.prefs.animations
        self.prefs = prefs
        if self._data_root is not None:
            try:
                prefs.save(self._data_root)
            except OSError:
                _log.exception("could not save interface settings")
        if changed_theme:
            self.theme_changed.emit(prefs.theme)
        if changed_anim:
            self.animations_changed.emit(prefs.animations)

    def set_theme_choice(self, choice: str) -> None:
        self.theme_combo.setCurrentIndex(THEME_CHOICES.index(choice))

    # -- OCR -------------------------------------------------------------------
    def show_category(self, key: str) -> None:
        if key in self._category_keys:
            self.categories.setCurrentRow(self._category_keys.index(key))

    def category_keys(self) -> list[str]:
        return list(self._category_keys)

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._ocr_checked:
            self.check_ocr()
        # 06A: one background health check on first show when AI is on (never at startup).
        self._render_provider()  # the last answer's time and tokens
        if not self._ai_checked and self._service is not None and self._service.ai_settings().enabled:
            self.check_ai()

    def check_ocr(self) -> BackgroundTask | None:
        if self._service is None:
            return None
        self._ocr_checked = True
        self._set_ocr("settings.ocr.checking")
        # only the latest check is shown: an earlier one that ends later (for example the check started when
        # the window opened, before a program was chosen) must not overwrite the newer result
        self._ocr_check_id = getattr(self, "_ocr_check_id", 0) + 1
        check_id = self._ocr_check_id
        return self._run(self._service.ocr_status,
                         lambda status, error: self._ocr_done(status, error) if check_id == self._ocr_check_id
                         else None)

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
        code = type(error).__name__ if error is not None else "OCR_NOT_CONFIGURED" if status is None else \
            "; ".join(filter(None, (status.reason, status.configured_unusable)))
        self.ocr_status.setToolTip(code)  # the exact code, for a support question
        if error is not None or status is None:
            self._set_ocr("settings.ocr.unavailable", reason=ocr_reason(self._tr, code))
        elif status.available:
            self._set_ocr("settings.ocr.available", version=status.version or "?",
                          languages=", ".join(status.languages), program=str(status.program))
            if status.configured_unusable:
                self._set_ocr("settings.ocr.available_fallback", version=status.version or "?",
                              languages=", ".join(status.languages), program=str(status.program),
                              reason=ocr_reason(self._tr, status.configured_unusable))
        else:
            reason = ocr_reason(self._tr, status.reason or "")
            if status.missing_languages:
                reason += " (" + ", ".join(status.missing_languages) + ")"
            if status.configured_unusable:
                reason += "; " + ocr_reason(self._tr, status.configured_unusable)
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
        self.ai_mode.blockSignals(True)
        self.ai_mode.setCurrentIndex(max(self.ai_mode.findData(s.mode), 0))
        self.ai_mode.blockSignals(False)
        self._fill_providers(s.chat_profile)
        self.ai_interpretation.setCurrentIndex(max(self.ai_interpretation.findData(s.interpretation), 0))
        self.ai_enabled.setChecked(s.enabled)
        self.ai_endpoint.setText(s.endpoint)
        self.ai_timeout.setValue(int(s.timeout_s))
        self.ai_unload.setCurrentIndex(max(self.ai_unload.findData(s.keep_alive), 0))
        self.ai_context.setCurrentIndex(max(self.ai_context.findData(s.context_tokens), 0))
        self.ai_threads.setCurrentIndex(max(self.ai_threads.findData(s.threads), 0))
        self.ai_auto.setChecked(s.auto_commentary)
        self._fill_models(s.model, s.vision_model)
        self._fill_embedding(f"profile:{s.embedding_profile}" if s.embedding_profile else s.embedding_model)
        self._render_provider()
        self._render_ai_unsaved()

    def _form_ai_settings(self) -> AISettings:
        search = str(self.ai_embedding.currentData() or "")
        by_profile = search.startswith("profile:")
        return AISettings(enabled=self.ai_enabled.isChecked(), endpoint=self.ai_endpoint.text().strip(),
                          model=str(self.ai_model.currentData() or ""),
                          vision_model=str(self.ai_vision_model.currentData() or ""),
                          timeout_s=float(self.ai_timeout.value()),
                          keep_alive=str(self.ai_unload.currentData()),
                          context_tokens=int(self.ai_context.currentData()),
                          threads=str(self.ai_threads.currentData()),
                          auto_commentary=self.ai_auto.isChecked(), auto_commentary_set=True,
                          embedding_model="" if by_profile else search,
                          embedding_profile=search.removeprefix("profile:") if by_profile else "",
                          mode=str(self.ai_mode.currentData()), chat_profile=str(self.ai_provider.currentData() or ""),
                          interpretation=str(self.ai_interpretation.currentData()))

    # -- configured servers ---------------------------------------------------------------------------
    def _allowed_places(self) -> tuple[str, ...]:
        mode = self.ai_mode.currentData()
        return {ai_places.INTERNAL: (ai_places.LOCAL, ai_places.INTERNAL),
                ai_places.EXTERNAL: ai_places.PLACES}.get(mode, (ai_places.LOCAL,))

    def _fill_providers(self, chosen: str) -> None:
        t = self._tr.t
        self.ai_provider.blockSignals(True)
        self.ai_provider.clear()
        self.ai_provider.addItem(t("settings.ai.provider.ollama"), "")
        for p in self._service.ai_profiles() if self._service else []:
            if p.place in self._allowed_places():
                self.ai_provider.addItem(f"{p.name} · {p.model or '—'}", p.id)
        self.ai_provider.setCurrentIndex(max(self.ai_provider.findData(chosen), 0))
        self.ai_provider.blockSignals(False)

    def _mode_changed(self) -> None:
        self._fill_providers(str(self.ai_provider.currentData() or ""))
        self._fill_embedding(str(self.ai_embedding.currentData() or ""))
        self._render_provider()
        self._render_ai_unsaved()

    def _render_provider(self) -> None:
        """Only the rows that matter for the chosen provider; the model in use on top."""
        t = self._tr.t
        own = not self.ai_provider.currentData()
        for row in (self.ai_model, self.ai_timeout, self.ai_unload, self.ai_context, self.ai_threads,
                    self.ai_interpretation, self.ai_model_note):
            self._ai_form.setRowVisible(row, own)
        self.ai_edit.setEnabled(not own)
        self.ai_delete.setEnabled(not own)
        mode = str(self.ai_mode.currentData())
        lines = [t("settings.ai.mode_note." + mode)]
        if self._service is not None:
            policy = self._service.ai_policy()
            if policy.source:
                lines.append(t("settings.ai.policy_broken" if policy.broken else "settings.ai.policy",
                               source=policy.source))
            place, name, model = self._service.ai_label()
            on = self._service.ai_settings().enabled and model
            self.ai_active.setText(t("settings.ai.active", model=model, provider=name,
                                     place=t("settings.ai.mode." + place)) if on else t("settings.ai.active_none"))
            used = self._service.last_ai_use()
            if on and used:
                self.ai_active.setText(self.ai_active.text() + "\n" + t(
                    "settings.ai.last_use", **{k: used.get(v) if used.get(v) is not None else "—" for k, v in (
                        ("seconds", "seconds"), ("prompt", "prompt_tokens"), ("answer", "answer_tokens"))}))
        self.ai_mode_note.setText("\n".join(lines))

    def edit_profile(self, profile_id: str | None, *, dialog: ProfileDialog | None = None) -> bool:
        """Add (None) or edit a profile; True when it was saved."""
        if self._service is None:
            return False
        profile = next((p for p in self._service.ai_profiles() if p.id == profile_id), None)
        if profile_id and profile is None:
            return False
        if dialog is None:
            kinds = tuple(k.key for k in ai_places.KINDS.values() if k.place in self._allowed_places())
            dialog = ProfileDialog(self._tr, self._service, profile, self, kinds=None if profile else kinds)
            dialog.exec()
        if dialog.saved_id is None:
            return False
        self._fill_providers(dialog.saved_id)
        self._fill_embedding(str(self.ai_embedding.currentData() or ""))
        self._render_provider()
        self._render_ai_unsaved()
        self._set_ai("settings.ai.profile_saved" if dialog.key_remembered else "settings.ai.profile_saved_session")
        self.ai_changed.emit()
        return True

    def delete_profile(self, profile_id: str, *, ask: bool = True) -> bool:
        profile = next((p for p in self._service.ai_profiles() if p.id == profile_id), None) \
            if self._service else None
        if profile is None or self._service is None:
            return False
        if ask and QMessageBox.question(
                self, self._tr.t("settings.ai.delete_profile"),
                self._tr.t("settings.ai.delete_confirm", name=profile.name)) != QMessageBox.StandardButton.Yes:
            return False
        self._service.delete_ai_profile(profile_id)
        self._load_ai_settings()
        self.ai_changed.emit()
        return True

    def _ask_mode(self, mode: str) -> bool:
        t = self._tr.t
        return QMessageBox.question(
            self, t("settings.ai.mode_confirm_title"),
            t("settings.ai.mode_confirm", note=t("settings.ai.mode_note." + mode)),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes

    def ai_unsaved_changes(self) -> bool:
        """05K: the form differs from the saved settings (a change is used only after "Save")."""
        if self._service is None or self.ai_unload.currentData() is None:
            return False
        return self._form_ai_settings() != self._service.ai_settings()

    def _render_ai_unsaved(self) -> None:
        self.ai_unsaved.setVisible(self.ai_unsaved_changes())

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

    def _fill_embedding(self, chosen: str) -> None:
        names = [m.name for m in self._ai_models if not m.remote]
        self.ai_embedding.blockSignals(True)
        self.ai_embedding.clear()
        self.ai_embedding.addItem("—", "")
        for name in names + ([chosen] if chosen and chosen not in names else []):
            if not name.startswith("profile:"):
                self.ai_embedding.addItem(name, name)
        for p in self._service.ai_profiles() if self._service else []:
            if p.place in self._allowed_places() and p.place != ai_places.EXTERNAL and p.model \
                    and p.protocol in (ai_places.OPENAI_CHAT, ai_places.OLLAMA):
                self.ai_embedding.addItem(self._tr.t("settings.ai.embedding.profile", name=p.name, model=p.model),
                                          f"profile:{p.id}")
        self.ai_embedding.setCurrentIndex(max(self.ai_embedding.findData(chosen), 0))
        self.ai_embedding.blockSignals(False)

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
        self.ai_model_note.setToolTip(t("settings.ai.resource_note_tip"))

    def save_ai_settings(self) -> bool:
        if self._service is None:
            return False
        settings = self._form_ai_settings()
        if settings.mode not in (ai_places.LOCAL, self._service.ai_settings().mode) \
                and not self.confirm_mode(settings.mode):
            return False
        try:
            self._service.save_ai_settings(settings)
        except AIError as exc:
            self._set_ai("settings.ai.save_failed", code=exc.code)
            return False
        except OSError as exc:
            self._set_ai("settings.ai.save_failed", reason=type(exc).__name__)
            return False
        self._set_ai("settings.ai.saved")
        self._render_ai_unsaved()
        self._render_provider()
        self.ai_changed.emit()
        return True

    def open_ai_test(self) -> AITestDialog | None:
        """One window for the whole session: a running test is shown again, never started twice."""
        if self._service is None or not self._data_dir:
            return None
        if self.ai_test_dialog is None:
            self.ai_test_dialog = AITestDialog(self._tr, self._service, Path(self._data_dir), self)
            self.ai_test_dialog.finished_test.connect(self.ai_test_done)
        self.ai_test_dialog.refresh()
        self.ai_test_dialog.show()
        self.ai_test_dialog.raise_()
        return self.ai_test_dialog

    @property
    def ai_test_running(self) -> bool:
        return self.ai_test_dialog is not None and self.ai_test_dialog.running

    def check_ai(self) -> BackgroundTask | None:
        if self._service is None:
            return None
        self._ai_checked = True
        self._set_ai("settings.ai.checking")
        return self._run(self._service.ai_status, self._ai_done)

    def _ai_done(self, status: AIStatus | None, error: Any) -> None:
        server = self._service is not None and bool(self._service.ai_settings().chat_profile)
        if server and status is not None and error is None:
            if status.available:
                self._set_ai("settings.ai.server_ok", name=status.provider, count=len(status.models),
                             seconds=status.seconds if status.seconds is not None else "—")
            else:
                self._set_ai("settings.ai.unavailable", code=status.reason)
            return
        if status is not None and status.models:
            self._ai_models = status.models
            self._fill_models(str(self.ai_model.currentData() or ""), str(self.ai_vision_model.currentData() or ""))
            self._fill_embedding(str(self.ai_embedding.currentData() or ""))
        if error is not None or status is None:
            self._set_ai("settings.ai.unavailable", reason=type(error).__name__ if error else "?")
        elif status.available:
            names = ", ".join(m.name for m in status.models if not m.remote) or "—"
            self._set_ai("settings.ai.available", version=status.version or "?", models=names)
        else:
            self._set_ai("settings.ai.unavailable", code=status.reason)

    def _set_ai(self, key: str, **kw: Any) -> None:
        self._ai_text = (key, kw)
        self._render_ai_status()

    def _render_ai_status(self) -> None:
        """``code``: a stable AI code, shown as a sentence; the code itself is in the tooltip."""
        key, kw = self._ai_text
        code = kw.get("code")
        rest = {k: v for k, v in kw.items() if k != "code"}
        if "code" in kw:
            rest["reason"] = reasons.text(self._tr, code)
        self.ai_status.setText(self._tr.t(key, **rest))
        self.ai_status.setToolTip(code or "")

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
        for row, key in enumerate(self._category_keys):
            self.categories.item(row).setText(t("settings.category." + key))
        self.theme_label.setText(t("settings.theme"))
        for i, choice in enumerate(THEME_CHOICES):
            self.theme_combo.setItemText(i, t(THEME_KEYS[choice]))
        self.animations_box.setText(t("settings.animations"))
        self.animations_box.setToolTip(t("settings.animations_tip"))
        self.about_text.setText(t("settings.about_text", version=runtime.version_text()))
        self.prototype_note.setText(t("settings.prototype_login"))
        self.number_label.setText(t("settings.numbers"))
        self.number_value.setText(t("settings.numbers_note"))
        self.disclaimer.setText(t("brand.disclaimer"))
        self.credits.setText(t("brand.credits_title") + "\n" + "\n".join(CREDITS.values()))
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
        self.ai_mode_label.setText(t("settings.ai.mode"))
        for i, place in enumerate(ai_places.PLACES):
            self.ai_mode.setItemText(i, t("settings.ai.mode." + place))
        self.ai_provider_label.setText(t("settings.ai.provider"))
        self.ai_provider.setItemText(0, t("settings.ai.provider.ollama"))
        self.ai_add.setText(t("settings.ai.add_profile"))
        self.ai_edit.setText(t("settings.ai.edit_profile"))
        self.ai_delete.setText(t("settings.ai.delete_profile"))
        self.ai_interpretation_label.setText(t("settings.ai.interpretation"))
        self.ai_interpretation.setToolTip(t("settings.ai.interpretation_tip"))
        for i, value in enumerate(INTERPRETATION_CHOICES):
            self.ai_interpretation.setItemText(i, t("settings.ai.interpretation." + value))
        self._render_provider()
        self.ai_endpoint_label.setText(t("settings.ai.endpoint"))
        self.ai_model_label.setText(t("settings.ai.model"))
        self.ai_vision_label.setText(t("settings.ai.vision_model"))
        self.ai_embedding_label.setText(t("settings.ai.embedding_model"))
        self.ai_embedding.setToolTip(t("settings.ai.embedding_tip"))
        self.ai_timeout_label.setText(t("settings.ai.timeout"))
        self.ai_timeout.setToolTip(t("settings.ai.timeout_tip"))
        self.ai_unload_label.setText(t("settings.ai.unload"))
        for i in range(self.ai_unload.count()):
            self.ai_unload.setItemText(i, t("settings.ai.unload." + str(self.ai_unload.itemData(i))))
        self.ai_context_label.setText(t("settings.ai.context"))
        self.ai_context.setToolTip(t("settings.ai.context_tip"))
        self.ai_threads_label.setText(t("settings.ai.threads"))
        self.ai_threads.setToolTip(t("settings.ai.threads_tip"))
        self.ai_threads.setItemText(0, t("settings.ai.threads.auto"))
        self.ai_auto.setText(t("settings.ai.auto_commentary"))
        self.ai_auto.setToolTip(t("settings.ai.auto_commentary_tip"))
        self.ai_unsaved.setText(t("settings.ai.unsaved"))
        self._render_model_note()
        self.ai_save.setText(t("settings.ai.save"))
        self.ai_test.setText(t("settings.ai.test"))
        self.ai_questions_button.setText(t("aitest.button"))
        if self.ai_test_dialog is not None:
            self.ai_test_dialog.retranslate()
        self.ai_note.setText(t("settings.ai.note"))
        self._render_ai_status()
        self.data_folder.retranslate()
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
        prefs = UiPrefs.load(self._data_dir if data_dir else None)
        self.animations = prefs.animations
        # the chosen theme (05L rev 2); the style sheet follows once the widgets exist
        self.tokens = apply_theme(self, resolve_theme(prefs.theme), style_sheet=False)
        set_number_language(tr.language)
        self.nav = Sidebar(NAV_ENTRIES, self.tokens)
        self.header = HeaderBar(self.tokens)
        self.home = HomePage(tr, self.tokens)
        self.new_analysis = NewAnalysisPage(tr, service)
        self.history = HistoryPage(tr, service)
        self.settings = SettingsPage(tr, data_dir, schema_version, service)
        self.library = LibraryPage(tr, service)
        QTimer.singleShot(0, self.library.start_indexing)  # 06C: documents added earlier are read once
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
        self.settings.data_folder.demo_requested.connect(self.run_demo)
        self.home.show_history_requested.connect(lambda: self.nav.setCurrentRow(HISTORY))
        self.home.open_run_requested.connect(self.open_run)
        self.home.files_dropped.connect(self.open_files)
        self.history.refresh_requested.connect(self.refresh_runs)
        self.history.run_created.connect(lambda _id: self.refresh_runs())
        self.history.ask_assistant_requested.connect(self.ask_about_run)
        # 05K: automatic AI commentary after analyses (opt-in), one at a time, never during an analysis
        self.commentary_queue = CommentaryQueue(service, lambda: self._tr.language, self._ai_idle, self)
        self.settings.ai_test_done.connect(self.commentary_queue.try_start)
        self.commentary_queue.finished.connect(self._commentary_finished)
        self.history.assessment_pending = self.commentary_queue.waiting_for
        self.history.run_created.connect(self._version_changed)
        self.new_analysis.job_state_changed.connect(lambda *_a: self.commentary_queue.try_start())
        self.new_analysis.batch_finished.connect(self._batch_commentaries)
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
        self.assistant.open_settings_requested.connect(lambda: self.nav.setCurrentRow(SETTINGS))
        self.assistant.test_connection_requested.connect(self._test_ai_from_assistant)
        self.reference.changed.connect(self.refresh_disk_usage)
        self.reference.upload.state_changed.connect(self._sync_jobs)
        self.new_analysis.job_state_changed.connect(self._sync_jobs)
        self.new_analysis.batch.state_changed.connect(self._sync_jobs)
        self.settings.ai_changed.connect(self._render_ai_place)
        self.approver = Approver(tr, self)  # shows a text before it is sent to a server
        service.approve_outgoing = self.approver.approve
        self.settings.language_changed.connect(self.set_language)
        self.settings.ocr_state.connect(self._set_ocr_state)
        self.settings.theme_changed.connect(self.set_theme_choice)
        self.settings.animations_changed.connect(self.set_animations)
        # 05L rev 2: signed-in user (self-reported; not authentication)
        self.header.switch_action.triggered.connect(lambda: self.sign_out(switch=True))
        self.header.sign_out_action.triggered.connect(lambda: self.sign_out(switch=False))
        SESSION.subscribe(self._session_changed)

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
        # 05L: every page fits 1280x720 with the Windows task bar (1920x1080 at 150 % display scaling).
        self.setMinimumSize(960, 600)
        self.resize(1366, 768)
        install_style_sheet()  # once, now that the widgets exist (see theme.install_app_theme)
        self.set_animations(self.animations)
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
        self.header.set_art(PAGE_ART[row])
        if self.animations and self.isVisible():
            self._fade_in(self.stack.currentWidget())

    def _fade_in(self, page: QWidget) -> None:
        """Short fade of the new page (05L rev 2; off in Settings). The effect is removed afterwards."""
        effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(effect)
        animation = QPropertyAnimation(effect, b"opacity", page)
        animation.setDuration(140)
        animation.setStartValue(0.35)
        animation.setEndValue(1.0)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.finished.connect(lambda: page.setGraphicsEffect(None))
        animation.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
        self._fade = animation

    # -- navigation helpers ------------------------------------------------------------
    def open_run(self, run_id: str) -> None:
        self.nav.setCurrentRow(HISTORY)
        self.history.select_run(run_id)

    def open_part(self, part_id: str) -> None:
        self.nav.setCurrentRow(PARTS)
        self.parts.select_part(part_id)

    def _test_ai_from_assistant(self) -> None:
        """From the assistant's state screen: show the local AI settings and test the connection (asked for)."""
        self.nav.setCurrentRow(SETTINGS)
        self.settings.show_category("ai")
        self.settings.check_ai()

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
        task.done.connect(self.settings.data_folder.set_disk_usage)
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
        self.header.switch_action.setText(t("session.switch"))
        self.header.sign_out_action.setText(t("session.sign_out"))
        self._session_changed(SESSION.user)
        self._render_job()
        self._render_ai_place()
        self.ocr_label.setText(t("status.ocr." + self._ocr_state))
        self.ocr_label.setToolTip(t("status.ocr_tip"))
        self.readers_label.setText(t("status.readers_candidate"))
        self.readers_label.setToolTip(t("status.readers_tip", versions=", ".join(
            f"{t(key)} {version}" for key, version in READER_VERSIONS)))
        self.version_label.setText(t("status.version", version=runtime.version_text()))

    def _render_ai_place(self) -> None:
        """The status bar never says "offline" while questions may go to a server."""
        t = self._tr.t
        settings = self._service.ai_settings()
        profile = next((p for p in self._service.ai_profiles() if p.id == settings.chat_profile), None)
        remote = settings.enabled and profile is not None and profile.place != ai_places.LOCAL
        if remote and profile is not None:
            key = "status.ai_internal" if profile.place == ai_places.INTERNAL else "status.ai_external"
            self.offline_label.setText(t(key, name=profile.name))
            self.offline_label.setToolTip(t("status.ai_remote_tip", host=profile.host))
        else:
            self.offline_label.setText(t("status.offline_short"))
            self.offline_label.setToolTip(t("status.offline"))
        self.offline_icon.setVisible(not remote)

    def refresh_runs(self) -> None:
        runs = self._service.recent_runs()
        items = self._service.open_items()
        shown = {r.id for r in (*runs, *items.pending)}
        self.home.set_names({r.id: r.part_code or r.file_name or "—" for r in self._service.analysis_index(list(shown))})
        self.home.set_runs(runs)
        self.home.set_open_items(items)
        self.history.reload()  # 05E: every run, filtered and paged on the page

    # -- 05K: AI commentary ------------------------------------------------------------
    def ask_about_run(self, run_id: str) -> None:
        """The assistant, with this analysis as the scope of the next question."""
        rows = self._service.analysis_index([run_id])
        label = (rows[0].file_name if rows else None) or run_id[:8]
        self.nav.setCurrentRow(ASSISTANT)
        self.assistant.set_run_scope(run_id, label)

    def _ai_idle(self) -> bool:
        """No analysis, batch or AI question running: the model may use the memory now."""
        return not (self.new_analysis.running or self.new_analysis.batch.running or self.assistant.running
                    or self.history.commentary.running or self.history._explain_task is not None  # noqa: SLF001
                    or self.settings.ai_test_running)

    def _version_changed(self, run_id: str) -> None:
        """A correction made a new version: comment it once the changes have settled."""
        self.commentary_queue.version_changed(run_id, set(self._service.repository.run_lineage(run_id)) - {run_id})

    def _batch_commentaries(self, items: Any) -> None:
        for item in items:
            if getattr(item, "run_id", None):
                self.commentary_queue.enqueue(item.run_id)
        self.commentary_queue.try_start()

    def _commentary_finished(self, run_id: str, result: Any, error: Any) -> None:
        if result is not None and result.status != "DONE":  # short note; retry from the analysis detail
            self.statusBar().showMessage(status_line(self._tr, result), 15000)
        elif error is not None and not isinstance(error, AICancelled):
            self.statusBar().showMessage(self._tr.t("commentary.failed", detail=type(error).__name__), 15000)
        self.history.commentary_changed(run_id)

    def _on_job_finished(self, outcome: Any) -> None:
        if outcome.run is not None:
            self.commentary_queue.enqueue(str(outcome.run.id))
            self.history.select_run(str(outcome.run.id))
        self.refresh_runs()
        self.refresh_disk_usage()

    def wait_for_tasks(self, ms: int = 10000) -> None:
        for task in list(self._tasks):
            task.wait(ms)
        self.drawings.wait_for_tasks()
        self.parts.wait_for_tasks()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        SESSION.unsubscribe(self._session_changed)  # a closed window no longer follows the user
        # Do not leave a worker thread running: cancel and wait (saving is atomic).
        self.approver.close()  # nobody waits for an approval any more
        self.new_analysis.cancel_job()
        self.new_analysis.wait_for_job()
        self.new_analysis.batch.cancel()
        self.new_analysis.batch.wait()
        self.commentary_queue.cancel()
        self.commentary_queue.wait()
        self.reference.upload.cancel()
        self.reference.upload.wait()
        self.library.cancel_tasks()
        self.library.wait_for_tasks()
        if self.settings.ai_test_dialog is not None:
            self.settings.ai_test_dialog.shutdown()
        self.settings.wait_for_tasks()
        self.history.wait_for_tasks()
        self.drawings.wait_for_tasks()
        self.parts.wait_for_tasks()
        self.wait_for_tasks()
        super().closeEvent(event)

    # -- session (05L rev 2) -------------------------------------------------------------------------
    def running_jobs(self) -> list[str]:
        """Translation keys of work still running (sign-out waits for them, never cancels silently)."""
        busy = []
        if self.new_analysis.running:
            busy.append("session.busy.analysis")
        if self.settings.ai_test_running:
            busy.append("session.busy.ai_test")
        if self.new_analysis.batch.running:
            busy.append("session.busy.batch")
        if self.reference.upload.running:
            busy.append("session.busy.upload")
        if self.settings._backup_busy:  # noqa: SLF001 - same package
            busy.append("session.busy.backup")
        return busy

    def sign_out(self, *, switch: bool, ask: bool = True, login: Any = None) -> bool:
        """Change user (``switch``) or sign out. Refused while work runs; asks before leaving.

        ``login`` replaces the sign-in dialog (tests); it gets ``switching`` and returns the result code."""
        t = self._tr.t
        busy = self.running_jobs()
        if busy:
            QMessageBox.warning(self, t("session.busy_title"),
                                t("session.busy_text", jobs=", ".join(t(k) for k in busy)))
            return False
        if ask:
            answer = QMessageBox.question(
                self, t("session.switch" if switch else "session.sign_out"),
                t("session.confirm_switch" if switch else "session.confirm_sign_out"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return False
        previous = SESSION.user
        if not switch:
            SESSION.sign_out()
            self.hide()
        if login is None:
            dialog = LoginDialog(self._tr, None if not switch else self, switching=switch)
            dialog.language_changed.connect(self.set_language)
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
        else:
            accepted = bool(login(switch))
        if not accepted:
            if switch:
                return False
            self.close()  # signed out and nobody signed in: the program ends
            return True
        if previous is None or SESSION.user != previous:
            self.assistant.clear_chat()  # the chat belongs to the previous user's session
        self.nav.setCurrentRow(HOME)
        self.show()
        return True

    def _session_changed(self, user: Any) -> None:
        t = self._tr.t
        self.header.user.setText(user.full_name if user else t("session.nobody"))
        self.home.set_user_name(user.full_name if user else "")
        self.header.user.setToolTip(t("session.user_tip"))
        for page in (self.drawings, self.library):
            page.retranslate()  # read-only "recorded by" labels

    # -- appearance (05L rev 2) ------------------------------------------------------------------------
    def set_theme_choice(self, choice: str) -> None:
        # re-styling every widget takes a moment (about 1 s on a slow machine): show a wait cursor
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.tokens = set_theme(choice)
        finally:
            QApplication.restoreOverrideCursor()

    def set_animations(self, enabled: bool) -> None:
        self.animations = bool(enabled)
        self.home.hero.set_animated(self.animations)

    def run_demo(self) -> None:
        run = self._service.run_synthetic_demo()
        self.settings.data_folder.show_message("home.demo_done", verdict=run.scoped_verdict.verdict.value)
        self.refresh_runs()


def dump_state(window: MainWindow) -> str:
    """Debug helper used by smoke tests: visible nav labels as JSON."""
    return json.dumps([window.nav.item(i).text() for i in range(window.nav.count())], ensure_ascii=False)
