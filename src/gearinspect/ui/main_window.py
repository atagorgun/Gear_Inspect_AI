"""Qt Widgets shell: Home / New analysis / History / Settings.

The UI only renders view data and calls application services. It contains no
verdict logic. Actions not implemented in S1 are visibly disabled.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCloseEvent, QShowEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGroupBox,
    QLineEdit,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from gearinspect import __version__
from gearinspect.app import runtime
from gearinspect.ai.provider import AIError, AIStatus
from gearinspect.ai.settings import AISettings
from gearinspect.app.services import AnalysisService
from gearinspect.domain.engine import ENGINE_VERSION
from gearinspect.localization import SUPPORTED_LANGUAGES, Translator
from gearinspect.persistence.repository import RunSummary

from .common import heading
from .history import HistoryPage
from .library import LibraryPage
from .new_analysis import NewAnalysisPage
from .tasks import BackgroundTask

PAGE_KEYS = ("nav.home", "nav.new_analysis", "nav.history", "nav.library", "nav.settings")


class HomePage(QWidget):
    new_inspection_requested = Signal()
    demo_requested = Signal()

    def __init__(self, tr: Translator) -> None:
        super().__init__()
        self._tr = tr
        self._runs: list[RunSummary] = []
        self._last_message: tuple[str, dict[str, Any]] | None = None
        self.heading = heading(QLabel())
        self.disclaimer = QLabel()
        self.new_button = QPushButton()
        self.new_button.clicked.connect(self.new_inspection_requested)
        self.demo_button = QPushButton()
        self.demo_button.clicked.connect(self.demo_requested)
        self.demo_warning = QLabel()
        self.demo_warning.setWordWrap(True)
        self.demo_warning.setStyleSheet("color: #8a4b00; font-weight: bold;")
        self.message = QLabel()
        self.recent_label = QLabel()
        self.recent_list = QListWidget()
        layout = QVBoxLayout(self)
        for w in (self.heading, self.disclaimer, self.new_button, self.demo_warning,
                  self.demo_button, self.message, self.recent_label, self.recent_list):
            layout.addWidget(w)

    def set_runs(self, runs: list[RunSummary]) -> None:
        self._runs = runs[:10]
        self._render_runs()

    def show_message(self, key: str, **kwargs: Any) -> None:
        self._last_message = (key, kwargs)
        self.retranslate()

    def _render_runs(self) -> None:
        t = self._tr.t
        self.recent_list.clear()
        if not self._runs:
            self.recent_list.addItem(t("home.no_runs"))
            return
        for r in self._runs:
            tag = t("history.synthetic") if r.is_synthetic else t("history.real")
            self.recent_list.addItem(f"[{tag}] {r.created_at[:19].replace('T', ' ')} — {t('verdict.' + r.program_verdict)}")

    def retranslate(self) -> None:
        t = self._tr.t
        self.heading.setText(t("home.heading"))
        self.disclaimer.setText(t("app.decision_support"))
        self.new_button.setText(t("home.new_inspection"))
        self.demo_button.setText(t("home.demo_button"))
        self.demo_warning.setText(t("home.demo_warning"))
        self.recent_label.setText(t("home.recent"))
        if self._last_message:
            key, kwargs = self._last_message
            # Verdict values are stored as codes and translated at display time.
            shown = {k: t("verdict." + v) if k == "verdict" else v for k, v in kwargs.items()}
            self.message.setText(t(key, **shown))
        self._render_runs()


class SettingsPage(QWidget):
    language_changed = Signal(str)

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
        self.ai_endpoint, self.ai_model, self.ai_vision_model = QLineEdit(), QLineEdit(), QLineEdit()
        self.ai_endpoint_label, self.ai_model_label, self.ai_vision_label = QLabel(), QLabel(), QLabel()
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
        self.ocr_group.setVisible(service is not None)
        self.ai_group.setVisible(service is not None)
        layout = QVBoxLayout(self)
        layout.addWidget(self.heading)
        layout.addLayout(form)
        layout.addWidget(self.ocr_group)
        layout.addWidget(self.ai_group)
        layout.addWidget(self.versions)
        layout.addStretch(1)
        self._ocr_checked = False

    # -- OCR -------------------------------------------------------------------
    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._ocr_checked:
            self.check_ocr()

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

    # -- local AI ----------------------------------------------------------------
    def _load_ai_settings(self) -> None:
        if self._service is None:
            return
        s = self._service.ai_settings()
        self.ai_enabled.setChecked(s.enabled)
        self.ai_endpoint.setText(s.endpoint)
        self.ai_model.setText(s.model)
        self.ai_vision_model.setText(s.vision_model)

    def save_ai_settings(self) -> bool:
        if self._service is None:
            return False
        current = self._service.ai_settings()
        settings = AISettings(enabled=self.ai_enabled.isChecked(), endpoint=self.ai_endpoint.text().strip(),
                              model=self.ai_model.text().strip(),
                              vision_model=self.ai_vision_model.text().strip(),
                              timeout_s=current.timeout_s, keep_alive=current.keep_alive)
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
        self._set_ai("settings.ai.checking")
        return self._run(self._service.ai_status, self._ai_done)

    def _ai_done(self, status: AIStatus | None, error: Any) -> None:
        if error is not None or status is None:
            self._set_ai("settings.ai.unavailable", reason=type(error).__name__ if error else "?")
        elif status.available:
            names = ", ".join(m.name for m in status.models) or "—"
            self._set_ai("settings.ai.available", version=status.version or "?", models=names)
        else:
            self._set_ai("settings.ai.unavailable", reason=status.reason or "?")

    def _set_ai(self, key: str, **kw: str) -> None:
        self._ai_text = (key, kw)
        self.ai_status.setText(self._tr.t(key, **kw))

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
        self.ocr_group.setTitle(t("settings.ocr.title"))
        self.ocr_choose.setText(t("settings.ocr.choose"))
        self.ocr_auto.setText(t("settings.ocr.auto"))
        self._render_ocr_program()
        self.ocr_status.setText(t(self._ocr_text[0], **self._ocr_text[1]))
        self.ai_group.setTitle(t("settings.ai.title"))
        self.ai_enabled.setText(t("settings.ai.enabled"))
        self.ai_endpoint_label.setText(t("settings.ai.endpoint"))
        self.ai_model_label.setText(t("settings.ai.model"))
        self.ai_vision_label.setText(t("settings.ai.vision_model"))
        self.ai_save.setText(t("settings.ai.save"))
        self.ai_test.setText(t("settings.ai.test"))
        self.ai_note.setText(t("settings.ai.note"))
        self.ai_status.setText(t(self._ai_text[0], **self._ai_text[1]))


class MainWindow(QMainWindow):
    def __init__(self, tr: Translator, service: AnalysisService, *, data_dir: str,
                 schema_version: str) -> None:
        super().__init__()
        self._tr = tr
        self._service = service
        self.nav = QListWidget()
        self.nav.setFixedWidth(180)
        for _ in PAGE_KEYS:
            self.nav.addItem("")
        self.home = HomePage(tr)
        self.new_analysis = NewAnalysisPage(tr, service)
        self.history = HistoryPage(tr, service)
        self.settings = SettingsPage(tr, data_dir, schema_version, service)
        self.library = LibraryPage(tr, service)
        self.stack = QStackedWidget()
        for page in self.pages:
            self.stack.addWidget(page)
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.home.new_inspection_requested.connect(lambda: self.nav.setCurrentRow(1))
        self.home.demo_requested.connect(self.run_demo)
        self.history.refresh_requested.connect(self.refresh_runs)
        self.history.run_created.connect(lambda _id: self.refresh_runs())
        self.new_analysis.job_finished.connect(self._on_job_finished)
        self.new_analysis.show_history_requested.connect(lambda: self.nav.setCurrentRow(2))
        self.settings.language_changed.connect(self.set_language)

        central = QWidget()
        layout = QHBoxLayout(central)
        layout.addWidget(self.nav)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(central)
        self.offline_label = QLabel()
        self.version_label = QLabel()
        self.statusBar().addWidget(self.offline_label, 1)
        self.statusBar().addPermanentWidget(self.version_label)
        self.resize(1100, 700)
        self.nav.setCurrentRow(0)
        self.retranslate()
        self.refresh_runs()

    @property
    def pages(self) -> tuple[QWidget, ...]:
        return (self.home, self.new_analysis, self.history, self.library, self.settings)

    def set_language(self, language: str) -> None:
        if language != self._tr.language:
            self._tr.set_language(language)
            self.retranslate()

    def retranslate(self) -> None:
        t = self._tr.t
        self.setWindowTitle(f"{t('app.title')} {__version__}")
        for i, key in enumerate(PAGE_KEYS):
            self.nav.item(i).setText(t(key))
        for page in self.pages:
            page.retranslate()  # type: ignore[attr-defined]
        self.offline_label.setText(t("status.offline"))
        self.version_label.setText(t("status.version", version=runtime.version_text()))

    def refresh_runs(self) -> None:
        runs = self._service.recent_runs()
        self.home.set_runs(runs)
        self.history.set_runs(runs)

    def _on_job_finished(self, outcome: Any) -> None:
        if outcome.run is not None:
            self.history.select_run(str(outcome.run.id))
        self.refresh_runs()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        # Do not leave a worker thread running: cancel and wait (saving is atomic).
        self.new_analysis.cancel_job()
        self.new_analysis.wait_for_job()
        self.settings.wait_for_tasks()
        self.history.wait_for_tasks()
        super().closeEvent(event)

    def run_demo(self) -> None:
        run = self._service.run_synthetic_demo()
        self.home.show_message("home.demo_done", verdict=run.scoped_verdict.verdict.value)
        self.refresh_runs()


def dump_state(window: MainWindow) -> str:
    """Debug helper used by smoke tests: visible nav labels as JSON."""
    return json.dumps([window.nav.item(i).text() for i in range(window.nav.count())], ensure_ascii=False)
