"""Qt Widgets shell: Home / New analysis / History / Settings.

The UI only renders view data and calls application services. It contains no
verdict logic. Actions not implemented in S1 are visibly disabled.
"""

from __future__ import annotations

import json
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QComboBox,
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
from gearinspect.app.services import AnalysisService
from gearinspect.domain.engine import ENGINE_VERSION
from gearinspect.localization import SUPPORTED_LANGUAGES, Translator
from gearinspect.persistence.repository import RunSummary

from .common import heading
from .history import HistoryPage
from .new_analysis import NewAnalysisPage

PAGE_KEYS = ("nav.home", "nav.new_analysis", "nav.history", "nav.settings")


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

    def __init__(self, tr: Translator, data_dir: str, schema_version: str) -> None:
        super().__init__()
        self._tr = tr
        self._schema = schema_version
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
        layout = QVBoxLayout(self)
        layout.addWidget(self.heading)
        layout.addLayout(form)
        layout.addWidget(self.versions)
        layout.addStretch(1)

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
        self.settings = SettingsPage(tr, data_dir, schema_version)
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
        return (self.home, self.new_analysis, self.history, self.settings)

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
        super().closeEvent(event)

    def run_demo(self) -> None:
        run = self._service.run_synthetic_demo()
        self.home.show_message("home.demo_done", verdict=run.scoped_verdict.verdict.value)
        self.refresh_runs()


def dump_state(window: MainWindow) -> str:
    """Debug helper used by smoke tests: visible nav labels as JSON."""
    return json.dumps([window.nav.item(i).text() for i in range(window.nav.count())], ensure_ascii=False)
