"""05K: AI commentary of an analysis - the tab in the analysis detail and the background queue.

A comment is advisory text, stored append-only with the analysis version it belongs to, the model,
its digest, the prompt version and the sources. It never changes a verdict or a measurement.
The automatic queue (opt-in in Settings) runs one comment at a time, only while no analysis, batch
or other AI question is running, so the model never competes with an analysis for memory.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from gearinspect.ai import reasons
from gearinspect.ai.provider import AICancelled
from gearinspect.app import session
from gearinspect.domain import notation
from gearinspect.app.services import AnalysisService
from gearinspect.localization import Translator

from .tasks import BackgroundTask

AUTO_AUTHOR = "automatic"
SETTLE_MS = 6000  # P5: corrections made one after another are commented once, for the last version


def _model(c: Any) -> str:
    """The model, and the server when it did not run in the local Ollama."""
    provider = c.settings.get("provider") if isinstance(c.settings, dict) else None
    name = c.model or "—"
    return f"{name} ({provider})" if provider and provider != "ollama" else name


def _why(tr: Translator, c: Any) -> str:
    code = (c.reason or "").split(":")[0]
    key = "commentary.reason." + code
    return tr.t(key) if tr.has(key) else reasons.text(tr, code)


def meta_text(tr: Translator, c: Any) -> str:
    """One line: when, how (automatic / manual), by which model and prompt version, or why not."""
    when = c.created_at[:16].replace("T", " ")
    how = tr.t("commentary.trigger." + c.trigger)
    if c.status == "DONE":
        digest = (c.model_digest or "")[:12] or "—"
        return tr.t("commentary.meta", when=when, how=how, model=_model(c), digest=digest,
                    prompt=c.prompt_version)
    why = _why(tr, c)
    return tr.t("commentary.meta_skipped", when=when, how=how, status=tr.t("commentary.status." + c.status),
                reason=why)


class CommentaryPanel(QWidget):
    """Latest comment of the open analysis, earlier ones on request, and (re)generation."""

    ask_assistant_requested = Signal(str)  # run id
    generated = Signal(str)  # run id

    def __init__(self, tr: Translator, service: AnalysisService) -> None:
        super().__init__()
        self._tr = tr
        self._service = service
        self._run_id: str | None = None
        self._items: list[Any] = []
        self._task: BackgroundTask | None = None
        self.notice = QLabel()
        self.notice.setObjectName("muted")
        self.notice.setWordWrap(True)
        self.meta = QLabel()
        self.meta.setObjectName("muted")
        self.meta.setWordWrap(True)
        self.meta.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.text = QTextBrowser()
        self.text.setOpenLinks(False)
        self.earlier = QComboBox()
        self.earlier.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.earlier.setMinimumContentsLength(18)
        self.earlier.currentIndexChanged.connect(lambda _i: self._render_selected())
        self.generate = QPushButton()
        self.generate.setObjectName("primary")
        self.generate.clicked.connect(self.generate_now)
        self.ask = QPushButton()
        self.ask.clicked.connect(lambda: self._run_id and self.ask_assistant_requested.emit(self._run_id))
        self.status = QLabel()
        self.status.setWordWrap(True)
        bar = QHBoxLayout()
        bar.addWidget(self.earlier, 1)
        bar.addWidget(self.generate)
        bar.addWidget(self.ask)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.addWidget(self.notice)
        layout.addLayout(bar)
        layout.addWidget(self.meta)
        layout.addWidget(self.text, 1)
        layout.addWidget(self.status)
        self.retranslate()

    @property
    def running(self) -> bool:
        return self._task is not None

    def set_run(self, run_id: str | None) -> None:
        if run_id != self._run_id:
            self.status.setText("")
        self._run_id = run_id
        self.reload()

    def reload(self) -> None:
        self._items = self._service.run_commentaries(self._run_id) if self._run_id else []
        self.earlier.blockSignals(True)
        self.earlier.clear()
        for c in reversed(self._items):  # newest first
            mark = "" if c.status == "DONE" else " · " + self._tr.t("commentary.status." + c.status)
            self.earlier.addItem(c.created_at[:16].replace("T", " ") + mark, c.id)
        self.earlier.setCurrentIndex(0 if self._items else -1)
        self.earlier.blockSignals(False)
        self._render_selected()

    def _render_selected(self) -> None:
        t = self._tr.t
        chosen = self.earlier.currentData()
        c = next((x for x in self._items if x.id == chosen), None)
        self.earlier.setVisible(len(self._items) > 1)
        if c is None:
            self.meta.setText("")
            self.text.setPlainText(t("commentary.none") if self._run_id else "")
        else:
            self.meta.setText(meta_text(self._tr, c))
            self.text.setPlainText(notation.humanize(c.text, self._tr.language))  # 05N: display only
        self._render_buttons()

    def _render_buttons(self) -> None:
        t = self._tr.t
        self.generate.setText(t("commentary.stop") if self._task is not None else
                              t("commentary.regenerate" if self._items else "commentary.generate"))
        self.generate.setEnabled(self._run_id is not None and (self._task is not None
                                                               or self._service.assistant_available()))
        self.ask.setEnabled(self._run_id is not None)

    def generate_now(self) -> BackgroundTask | None:
        """Comment on the open analysis now (MANUAL); the same button stops it."""
        if self._task is not None:
            self._task.cancel()
            self.status.setText(self._tr.t("commentary.cancelling"))
            return self._task
        if self._run_id is None:
            return None
        run_id, language, author = self._run_id, self._tr.language, session.author()
        holder: list[BackgroundTask] = []
        task = BackgroundTask(lambda: self._service.comment_on_run(
            run_id, language, trigger="MANUAL", author=author, cancel=lambda: holder[0].cancelled), self)
        holder.append(task)
        task.done.connect(lambda result, error: self._done(run_id, result, error))
        self._task = task
        self.status.setText(self._tr.t("commentary.running"))
        self._render_buttons()
        task.start()
        return task

    def _done(self, run_id: str, result: Any, error: BaseException | None) -> None:
        self._task = None
        if isinstance(error, AICancelled):
            self.status.setText(self._tr.t("commentary.cancelled"))
        elif error is not None:
            self.status.setText(self._tr.t("commentary.failed", detail=type(error).__name__))
        else:
            self.status.setText(status_line(self._tr, result))
            self.generated.emit(run_id)
        if run_id == self._run_id:
            self.reload()
        else:
            self._render_buttons()

    def wait(self, ms: int = 30000) -> None:
        if self._task is not None:
            self._task.cancel()
            self._task.wait(ms)

    def retranslate(self) -> None:
        t = self._tr.t
        self.notice.setText(t("commentary.notice"))
        self.notice.setToolTip(t("commentary.notice_tip"))
        self.ask.setText(t("commentary.ask"))
        self._render_selected()


def status_line(tr: Translator, c: Any) -> str:
    """Short note after a comment was made or skipped (the stored row says the rest)."""
    if c.status == "DONE":
        return tr.t("commentary.done")
    why = _why(tr, c)
    return tr.t("commentary.not_from_model", reason=why)


class CommentaryQueue(QObject):
    """05K: automatic comments after analyses, one at a time, only while the computer is otherwise idle
    for the model (no analysis, batch or AI question running). Each attempt is stored, skipped ones too."""

    finished = Signal(str, object, object)  # run id, Commentary or None, error or None

    def __init__(self, service: AnalysisService, language: Callable[[], str], idle: Callable[[], bool],
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._service = service
        self._language = language
        self._idle = idle
        self._queue: deque[str] = deque()
        self._task: BackgroundTask | None = None
        self._current: str | None = None
        self._changed: str | None = None  # newest corrected version, waiting for further changes
        self.settle = QTimer(self)
        self.settle.setSingleShot(True)
        self.settle.setInterval(SETTLE_MS)
        self.settle.timeout.connect(self._settled)

    @property
    def running(self) -> bool:
        return self._task is not None

    def waiting_for(self, run_id: str) -> bool:
        """Whether an assessment of this version is queued, settling or being written."""
        return run_id in self._queue or run_id == self._changed or (self._task is not None and run_id == self._current)

    def version_changed(self, run_id: str, earlier: set[str]) -> None:
        """A correction made ``run_id``: the earlier versions of the chain are no longer commented (a queued
        one is dropped, a running one cancelled), and this one only after the changes have settled."""
        if not self.enabled():
            return
        for old in earlier & set(self._queue):
            self._queue.remove(old)
        if self._task is not None and self._current in earlier:
            self._task.cancel()
        self._changed = run_id
        self.settle.start()

    def _settled(self) -> None:
        run_id, self._changed = self._changed, None
        if run_id is not None:
            self.enqueue(run_id)

    @property
    def pending(self) -> int:
        return len(self._queue) + (1 if self._task is not None else 0)

    def enabled(self) -> bool:
        s = self._service.ai_settings()
        return s.enabled and s.auto_commentary

    def enqueue(self, run_id: str) -> bool:
        if not self.enabled() or run_id in self._queue:
            return False
        self._queue.append(run_id)
        self.try_start()
        return True

    def try_start(self) -> BackgroundTask | None:
        if self._task is not None or not self._queue or not self._idle():
            return None
        run_id = self._queue.popleft()
        language = self._language()
        holder: list[BackgroundTask] = []
        task = BackgroundTask(lambda: self._service.comment_on_run(
            run_id, language, trigger="AUTO", author=AUTO_AUTHOR, cancel=lambda: holder[0].cancelled), self)
        holder.append(task)
        task.done.connect(lambda result, error: self._done(run_id, result, error))
        self._task = task
        self._current = run_id
        task.start()
        return task

    def _done(self, run_id: str, result: Any, error: BaseException | None) -> None:
        self._task = None
        self.finished.emit(run_id, result, error)
        self.try_start()

    def cancel(self) -> None:
        self.settle.stop()
        self._changed = None
        self._queue.clear()
        if self._task is not None:
            self._task.cancel()

    def wait(self, ms: int = 30000) -> None:
        if self._task is not None:
            self._task.wait(ms)
