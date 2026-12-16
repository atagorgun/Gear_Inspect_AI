"""Minimal Qt Widgets shell (S1): Home / New analysis / History / Settings.

The UI only renders view data and calls application services. It contains no
verdict logic. Actions not implemented in S1 are visibly disabled.
"""

from __future__ import annotations

import json
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gearinspect import __version__
from gearinspect.app.services import AnalysisService
from gearinspect.domain.engine import ENGINE_VERSION
from gearinspect.domain.quantities import Quantity
from gearinspect.localization import SUPPORTED_LANGUAGES, Translator
from gearinspect.persistence.repository import RunSummary

PAGE_KEYS = ("nav.home", "nav.new_analysis", "nav.history", "nav.settings")


def _heading(label: QLabel) -> QLabel:
    font = label.font()
    font.setPointSize(font.pointSize() + 4)
    font.setBold(True)
    label.setFont(font)
    return label


def _item(text: str) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return item


def _um(value: str | None) -> str:
    """Canonical mm text -> exact µm text for display."""
    if value is None:
        return "—"
    return format(Quantity.of(value, "mm").to("µm").normalize(), "f")


class HomePage(QWidget):
    new_inspection_requested = Signal()
    demo_requested = Signal()

    def __init__(self, tr: Translator) -> None:
        super().__init__()
        self._tr = tr
        self._runs: list[RunSummary] = []
        self._last_message: tuple[str, dict[str, Any]] | None = None
        self.heading = _heading(QLabel())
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


class NewAnalysisPage(QWidget):
    def __init__(self, tr: Translator) -> None:
        super().__init__()
        self._tr = tr
        self.heading = _heading(QLabel())
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        self.select_pdf = QPushButton()
        self.add_drawing = QPushButton()
        self.start = QPushButton()
        for b in (self.select_pdf, self.add_drawing, self.start):
            b.setEnabled(False)  # not implemented in S1 - never pretend to work
        layout = QVBoxLayout(self)
        for w in (self.heading, self.notice, self.select_pdf, self.add_drawing, self.start):
            layout.addWidget(w)
        layout.addStretch(1)

    def retranslate(self) -> None:
        t = self._tr.t
        self.heading.setText(t("new.heading"))
        self.notice.setText(t("new.not_available"))
        self.select_pdf.setText(t("new.select_pdf"))
        self.select_pdf.setToolTip(t("new.tooltip_s2"))
        self.add_drawing.setText(t("new.add_drawing"))
        self.add_drawing.setToolTip(t("new.tooltip_s4"))
        self.start.setText(t("new.start"))
        self.start.setToolTip(t("new.tooltip_s2"))


_RUN_COLUMNS = ("history.col.date", "history.col.data", "history.col.program", "history.col.device",
                "history.col.human", "history.col.scope", "history.col.rows")
_RESULT_COLUMNS = ("results.col.parameter", "results.col.tooth", "results.col.flank", "results.col.raw",
                   "results.col.limits", "results.col.device", "results.col.nominal",
                   "results.col.verdict", "results.col.margin", "results.col.reasons")


class HistoryPage(QWidget):
    refresh_requested = Signal()

    def __init__(self, tr: Translator, service: AnalysisService) -> None:
        super().__init__()
        self._tr = tr
        self._service = service
        self._runs: list[RunSummary] = []
        self._selected_id: str | None = None
        self.heading = _heading(QLabel())
        self.refresh = QPushButton()
        self.refresh.clicked.connect(self.refresh_requested)
        self.runs_table = QTableWidget(0, len(_RUN_COLUMNS))
        self.runs_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.runs_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.runs_table.itemSelectionChanged.connect(self._on_select)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.results_table = QTableWidget(0, len(_RESULT_COLUMNS))
        top = QHBoxLayout()
        top.addWidget(self.heading)
        top.addStretch(1)
        top.addWidget(self.refresh)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.runs_table, 2)
        layout.addWidget(self.summary)
        layout.addWidget(self.results_table, 3)

    def set_runs(self, runs: list[RunSummary]) -> None:
        self._runs = runs
        self._render()

    def _on_select(self) -> None:
        rows = self.runs_table.selectionModel().selectedRows()
        if rows:
            self._selected_id = self._runs[rows[0].row()].id
            self._render_details()

    def _render(self) -> None:
        t = self._tr.t
        self.runs_table.blockSignals(True)
        self.runs_table.setHorizontalHeaderLabels([t(k) for k in _RUN_COLUMNS])
        self.runs_table.setRowCount(len(self._runs))
        for i, r in enumerate(self._runs):
            values = (
                r.created_at[:19].replace("T", " "),
                t("history.synthetic") if r.is_synthetic else t("history.real"),
                t("verdict." + r.program_verdict),
                t("device." + r.device_verdict),
                t("disposition." + r.human_disposition),
                t("scope." + r.requirement_scope),
                str(r.result_count),
            )
            for j, v in enumerate(values):
                self.runs_table.setItem(i, j, _item(v))
            if r.id == self._selected_id:
                self.runs_table.selectRow(i)
        self.runs_table.resizeColumnsToContents()
        self.runs_table.blockSignals(False)
        self._render_details()

    def _render_details(self) -> None:
        t = self._tr.t
        self.results_table.setHorizontalHeaderLabels([t(k) for k in _RESULT_COLUMNS])
        snap = self._service.run_snapshot(self._selected_id) if self._selected_id else None
        if snap is None:
            self.summary.setText(t("history.select_run"))
            self.results_table.setRowCount(0)
            return
        sv = snap["scoped_verdict"]
        missing = ", ".join(sv["missing_parameters"]) or t("history.none")
        text = t("history.run_summary", scope=t("scope." + sv["scope"]), policy=sv["policy_id"],
                 verdict=t("verdict." + sv["verdict"]), missing=missing)
        if sv["nominal_only"]:
            text += "\n" + t("history.nominal_only")
        if snap["is_synthetic"]:
            text = f"[{t('history.synthetic')}] " + text
        self.summary.setText(text)
        obs_by_id = {o["id"]: o for o in snap["observations"]}
        self.results_table.setRowCount(len(snap["results"]))
        for i, r in enumerate(snap["results"]):
            o = obs_by_id[r["observation_id"]]
            values = (
                r["parameter_id"],
                "" if o["tooth"] is None else str(o["tooth"]),
                t("flank." + o["flank"]),
                f"{o['raw_value'] or '—'} {o['raw_unit'] or ''}".strip(),
                _limits_text(r["evaluated_bound"]),
                t("device." + r["device_result"]),
                t("verdict." + r["nominal_verdict"]) if r["nominal_verdict"] else "—",
                t("verdict." + r["verdict"]),
                _um(r["margin"]["value"]) if r["margin"] else "—",
                "; ".join(t("reason." + c) for c in r["reason_codes"]),
            )
            for j, v in enumerate(values):
                self.results_table.setItem(i, j, _item(v))
        self.results_table.resizeColumnsToContents()

    def retranslate(self) -> None:
        t = self._tr.t
        self.heading.setText(t("history.heading"))
        self.refresh.setText(t("history.refresh"))
        self._render()


def _limits_text(bound: dict[str, Any] | None) -> str:
    if not bound:
        return "—"
    lo = _um(bound["lower"]["value"]) if bound.get("lower") else "—"
    hi = _um(bound["upper"]["value"]) if bound.get("upper") else "—"
    return f"[{lo} … {hi}] µm"


class SettingsPage(QWidget):
    language_changed = Signal(str)

    def __init__(self, tr: Translator, data_dir: str, schema_version: str) -> None:
        super().__init__()
        self._tr = tr
        self._schema = schema_version
        self.heading = _heading(QLabel())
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
        self.versions = QLabel()
        form = QFormLayout()
        form.addRow(self.language_label, self.language_combo)
        form.addRow(self.data_dir_label, self.data_dir_value)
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
        self.versions.setText(t("settings.versions", app=__version__, engine=ENGINE_VERSION,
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
        self.new_analysis = NewAnalysisPage(tr)
        self.history = HistoryPage(tr, service)
        self.settings = SettingsPage(tr, data_dir, schema_version)
        self.stack = QStackedWidget()
        for page in self.pages:
            self.stack.addWidget(page)
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.home.new_inspection_requested.connect(lambda: self.nav.setCurrentRow(1))
        self.home.demo_requested.connect(self.run_demo)
        self.history.refresh_requested.connect(self.refresh_runs)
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
        self.setWindowTitle(t("app.title"))
        for i, key in enumerate(PAGE_KEYS):
            self.nav.item(i).setText(t(key))
        for page in self.pages:
            page.retranslate()  # type: ignore[attr-defined]
        self.offline_label.setText(t("status.offline"))
        self.version_label.setText(t("status.version", version=__version__))

    def refresh_runs(self) -> None:
        runs = self._service.recent_runs()
        self.home.set_runs(runs)
        self.history.set_runs(runs)

    def run_demo(self) -> None:
        run = self._service.run_synthetic_demo()
        self.home.show_message("home.demo_done", verdict=run.scoped_verdict.verdict.value)
        self.refresh_runs()


def dump_state(window: MainWindow) -> str:
    """Debug helper used by smoke tests: visible nav labels as JSON."""
    return json.dumps([window.nav.item(i).text() for i in range(window.nav.count())], ensure_ascii=False)
