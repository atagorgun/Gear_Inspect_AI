"""Settings → AI → "Test the AI": the eight engineering questions on a chosen analysis, with progress.

The questions run in a background thread. The window shows the question being asked and the elapsed
time, can cancel, shows the results, and writes the same JSON and Markdown report as
``--ai-questions`` into the data folder's ``logs``. Closing the window does not stop a running test;
opening it again shows it. Only one test runs at a time.
"""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QProgressBar,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from gearinspect.app import ai_questions, rag_check
from gearinspect.app.config import DataPaths
from gearinspect.app.services import AnalysisService
from gearinspect.localization import Translator

from .tasks import BackgroundTask


class AITestDialog(QDialog):
    finished_test = Signal()

    def __init__(self, translator: Translator, service: AnalysisService, data_dir: Path,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._tr = translator
        self._service = service
        self._root = Path(data_dir)
        self._task: BackgroundTask | None = None
        self._state: dict[str, Any] = {}  # written by the worker thread, read by the timer
        self.report_path: Path | None = None  # the JSON of the latest test shown (the .md is next to it)

        self.intro = QLabel()
        self.intro.setWordWrap(True)
        self.analysis_label = QLabel()
        self.analysis = QComboBox()
        self.analysis.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.analysis.setMinimumContentsLength(30)
        self.start_button = QPushButton()
        self.start_button.setObjectName("primary")
        self.start_button.clicked.connect(self.start)
        self.cancel_button = QPushButton()
        self.cancel_button.clicked.connect(self.cancel)
        self.rag_button = QPushButton()  # 06C: source use, on its own synthetic documents
        self.rag_button.clicked.connect(lambda: self.start_rag())
        self.library_button = QPushButton()  # 06C.1: the same check on the user's own documents
        self.library_button.clicked.connect(self.ask_library)
        self.progress = QProgressBar()
        self.progress.setRange(0, len(ai_questions.QUESTIONS))
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.questions = QListWidget()
        self.questions.setWordWrap(True)
        self.results = QTextBrowser()
        self.results.setOpenLinks(False)
        self.open_button = QPushButton()
        self.open_button.clicked.connect(self.open_folder)
        self.export_button = QPushButton()
        self.export_button.clicked.connect(lambda: self.export())
        self.close_button = QPushButton()
        self.close_button.clicked.connect(self.close)

        top = QHBoxLayout()
        top.addWidget(self.analysis_label)
        top.addWidget(self.analysis, 1)
        top.addWidget(self.start_button)
        top.addWidget(self.cancel_button)
        bottom = QHBoxLayout()
        bottom.addWidget(self.open_button)
        bottom.addWidget(self.export_button)
        bottom.addWidget(self.rag_button)
        bottom.addWidget(self.library_button)
        bottom.addStretch(1)
        bottom.addWidget(self.close_button)
        layout = QVBoxLayout(self)
        layout.addWidget(self.intro)
        layout.addLayout(top)
        layout.addWidget(self.progress)
        layout.addWidget(self.status)
        layout.addWidget(self.questions, 2)
        layout.addWidget(self.results, 3)
        layout.addLayout(bottom)
        self.resize(820, 640)
        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self._tick)
        self.retranslate()

    @property
    def running(self) -> bool:
        return self._task is not None

    def retranslate(self) -> None:
        t = self._tr.t
        self.setWindowTitle(t("aitest.title"))
        self.intro.setText(t("aitest.intro"))
        self.analysis_label.setText(t("aitest.analysis"))
        for button, key in ((self.start_button, "start"), (self.cancel_button, "cancel"),
                            (self.open_button, "open_folder"), (self.export_button, "export"),
                            (self.close_button, "close")):
            button.setText(t(f"aitest.{key}"))
        self.rag_button.setText(t("aitest.rag"))
        self.rag_button.setToolTip(t("aitest.rag_tip"))
        self.library_button.setText(t("aitest.rag_library"))
        self.library_button.setToolTip(t("aitest.rag_library_tip"))

    def refresh(self) -> None:
        """The analyses to choose from and the latest report (nothing changes while a test runs)."""
        if self._task is not None:
            return
        chosen = self.analysis.currentData()
        rows = sorted((r for r in self._service.analysis_index() if r.is_latest and not r.archived),
                      key=lambda r: r.created_at, reverse=True)
        self.analysis.clear()
        for r in rows:
            verdict = self._tr.t(f"verdict.{r.program_verdict}") if self._tr.has(f"verdict.{r.program_verdict}") else "—"
            self.analysis.addItem(f"{str(r.created_at)[:16].replace('T', ' ')} · {r.file_name or '—'} · {verdict}",
                                  r.id)
        self.analysis.setCurrentIndex(max(self.analysis.findData(chosen), 0) if rows else -1)
        self._reset_questions()
        if not rows:
            self.status.setText(self._tr.t("aitest.status.no_analysis"))
        elif not self._service.assistant_available():
            self.status.setText(self._tr.t("aitest.status.not_enabled"))
        if self.report_path is None:
            reports = sorted((self._root / "logs").glob("ai_questions_*.md"))
            if reports:
                self.report_path = reports[-1].with_suffix(".json")
        self._show_report()
        self._buttons()

    def _reset_questions(self) -> None:
        self.questions.clear()
        for qid, question in ai_questions.QUESTIONS:
            self.questions.addItem(self._tr.t("aitest.waiting", id=qid, question=question))
        self.progress.setValue(0)

    def _buttons(self) -> None:
        busy = self._task is not None
        self.start_button.setEnabled(not busy and self.analysis.count() > 0 and self._service.assistant_available())
        self.analysis.setEnabled(not busy)
        self.cancel_button.setEnabled(busy and not self._task.cancelled)  # type: ignore[union-attr]
        self.rag_button.setEnabled(not busy)
        self.library_button.setEnabled(not busy)
        self.export_button.setEnabled(not busy and self.report_path is not None
                                      and self.report_path.with_suffix(".md").is_file())

    def _show_report(self) -> None:
        md = self.report_path.with_suffix(".md") if self.report_path else None
        if md is None or not md.is_file():
            self.results.clear()
            return
        text = md.read_text(encoding="utf-8").replace("<details><summary>Ayrıntılar</summary>", "**Ayrıntılar**")
        self.results.setMarkdown(text.replace("</details>", ""))

    def start(self) -> BackgroundTask | None:
        if self._task is not None or self.analysis.currentData() is None or not self._service.assistant_available():
            return None
        run_id = str(self.analysis.currentData())
        now = time.monotonic()
        state: dict[str, Any] = {"index": 0, "answers": [], "started": now, "asked": now}
        self._state = state
        self._reset_questions()
        self.results.clear()
        holder: list[BackgroundTask] = []

        def progress(_line: str) -> None:
            state["index"] += 1
            state["asked"] = time.monotonic()

        def work() -> Any:
            report = ai_questions.ask_questions(
                self._service, DataPaths(self._root).database_file, run=run_id, progress=progress,
                cancel=lambda: holder[0].cancelled, answered=state["answers"].append)
            if not report.answers:
                return report, None
            target = self._root / "logs" / f"ai_questions_{time.strftime('%Y%m%d_%H%M%S')}.json"
            ai_questions.write_report(report, target)
            return report, target

        task = BackgroundTask(work, self)
        holder.append(task)
        task.done.connect(self._done)
        self._task = task
        self._buttons()
        self._tick()
        self._timer.start()
        task.start()
        return task

    def ask_library(self) -> None:
        text, ok = QInputDialog.getMultiLineText(self, self._tr.t("aitest.rag_library"),
                                                 self._tr.t("aitest.rag_library_prompt"),
                                                 "\n".join(rag_check.DEFAULT_LIBRARY_QUESTIONS))
        questions = rag_check.split_questions(text)
        if ok and questions:
            self.start_rag(questions)

    def start_rag(self, questions: list[str] | None = None) -> BackgroundTask | None:
        """Search alone works without a model; with one, its sourced statements are measured too."""
        if self._task is not None:
            return None
        holder: list[BackgroundTask] = []
        task = BackgroundTask(lambda: rag_check.run(self._service, self._root, questions=questions,
                                                    cancel=lambda: holder[0].cancelled), self)
        holder.append(task)
        task.done.connect(self._rag_done)
        self._task = task
        self.status.setText(self._tr.t("aitest.rag_running"))
        self.results.clear()
        self._buttons()
        task.start()
        return task

    def _rag_done(self, target: Path | None, error: BaseException | None) -> None:
        self._task = None
        if error is not None:
            self.status.setText(self._tr.t("aitest.rag_failed", reason=type(error).__name__))
        elif target is None:
            self.status.setText(self._tr.t("aitest.rag_cancelled"))
        else:
            self.report_path = target.with_suffix(".json")
            self.status.setText(self._tr.t("aitest.rag_done", path=str(target)))
            self._show_report()
        self._buttons()
        self.finished_test.emit()

    def cancel(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self.status.setText(self._tr.t("aitest.status.cancelling"))
            self._buttons()

    def _tick(self) -> None:
        t = self._tr.t
        state = self._state
        done = list(state.get("answers", []))
        for i, a in enumerate(done):
            failed = [ai_questions.check_label(k, self._tr) for k, ok in a.checks.items() if not ok]
            key = "aitest.failed" if failed else "aitest.passed"
            self.questions.item(i).setText(t(key, id=a.id, question=a.question, seconds=a.seconds,
                                             checks=", ".join(failed)))
        self.progress.setValue(len(done))
        index = state.get("index", 0)
        if self._task is None or not index:
            return
        now = time.monotonic()
        if len(done) < index:
            qid, question = ai_questions.QUESTIONS[index - 1]
            self.questions.item(index - 1).setText(
                t("aitest.asking", id=qid, question=question, seconds=int(now - state["asked"])))
            self.questions.setCurrentRow(index - 1)
        if not self._task.cancelled:
            self.status.setText(t("aitest.status.running", index=index, total=len(ai_questions.QUESTIONS),
                                  seconds=int(now - state["started"])))

    def _done(self, result: Any, error: BaseException | None) -> None:
        self._timer.stop()
        self._tick()
        self._task = None
        t = self._tr.t
        if error is not None:
            self.status.setText(t("aitest.status.failed", reason=type(error).__name__))
        else:
            report, target = result
            if target is not None:
                self.report_path = target
                self._show_report()
            if report.cancelled:
                self.status.setText(t("aitest.status.cancelled", count=len(report.answers)))
            elif target is None:
                reason = report.unavailable_reason or "AI_UNAVAILABLE"
                code = reason.split(":")[0]
                if self._tr.has(f"assistant.reason.{code}"):
                    reason = t(f"assistant.reason.{code}")
                self.status.setText(t("aitest.status.unavailable", reason=reason))
            else:
                self.status.setText(t("aitest.status.done", seconds=report.seconds, file=target.name))
        self._buttons()
        self.finished_test.emit()

    def open_folder(self) -> None:
        logs = self._root / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(logs)))

    def export(self, folder: str | None = None) -> bool:
        """Copy the shown report's JSON and Markdown into a folder the person chooses."""
        if self.report_path is None:
            return False
        folder = folder or QFileDialog.getExistingDirectory(self, self._tr.t("aitest.export"))
        if not folder:
            return False
        try:
            for source in (self.report_path, self.report_path.with_suffix(".md")):
                shutil.copy2(source, Path(folder) / source.name)
        except OSError as exc:
            self.status.setText(self._tr.t("aitest.status.export_failed", reason=type(exc).__name__))
            return False
        self.status.setText(self._tr.t("aitest.status.exported", folder=folder))
        return True

    def shutdown(self, ms: int = 30000) -> None:
        """The application closes: stop a running test and wait for its thread."""
        if self._task is not None:
            self._task.cancel()
            self._task.wait(ms)
