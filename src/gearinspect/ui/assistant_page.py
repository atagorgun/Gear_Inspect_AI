"""06B: read-only assistant page - scope, question, checked answer and clickable sources.

The page only shows what ``AnalysisService.ask_assistant`` returns. Nothing typed here or
answered by the model is stored; closing the program forgets the conversation.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gearinspect.ai.assistant import MAX_QUESTION, AssistantAnswer, QuestionError
from gearinspect.ai.provider import AICancelled
from gearinspect.ai.tools import DRAWING, PART, RUN, Source
from gearinspect.app.services import AnalysisService
from gearinspect.localization import Translator

from .common import heading
from .tasks import BackgroundTask


class AssistantPage(QWidget):
    open_run_requested = Signal(str)
    open_part_requested = Signal(str)
    open_drawing_requested = Signal(str)

    def __init__(self, tr: Translator, service: AnalysisService) -> None:
        super().__init__()
        self._tr = tr
        self._service = service
        self._task: BackgroundTask | None = None
        self._answer: AssistantAnswer | None = None
        self._message = ("", {})
        self.heading = heading(QLabel())
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        self.notice.setObjectName("infoBanner")
        self.unavailable = QLabel()
        self.unavailable.setWordWrap(True)
        self.unavailable.setObjectName("warningBanner")
        self.scope_label = QLabel()
        self.scope = QComboBox()
        self.scope.setMinimumContentsLength(12)
        self.scope.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        scope_row = QHBoxLayout()
        scope_row.addWidget(self.scope_label)
        scope_row.addWidget(self.scope, 1)
        self.question_label = QLabel()
        self.question = QPlainTextEdit()
        self.question.setMaximumHeight(90)
        self.question.setTabChangesFocus(True)
        self.ask_button = QPushButton()
        self.ask_button.setDefault(True)
        self.ask_button.clicked.connect(self.ask)
        self.status = QLabel()
        self.status.setWordWrap(True)
        buttons = QHBoxLayout()
        buttons.addWidget(self.ask_button)
        buttons.addWidget(self.status, 1)
        self.origin = QLabel()
        self.origin.setWordWrap(True)
        self.origin.setObjectName("muted")
        self.answer = QPlainTextEdit()
        self.answer.setReadOnly(True)  # plain text: model output is never rendered as markup
        self.sources_label = QLabel()
        self.sources = QListWidget()
        self.sources.setMaximumHeight(140)
        self.sources.itemActivated.connect(self._open_source)
        self.calls = QLabel()
        self.calls.setWordWrap(True)
        self.calls.setObjectName("muted")
        layout = QVBoxLayout(self)
        layout.addWidget(self.heading)
        layout.addWidget(self.notice)
        layout.addWidget(self.unavailable)
        layout.addLayout(scope_row)
        layout.addWidget(self.question_label)
        layout.addWidget(self.question)
        layout.addLayout(buttons)
        layout.addWidget(self.origin)
        layout.addWidget(self.answer, 1)
        layout.addWidget(self.sources_label)
        layout.addWidget(self.sources)
        layout.addWidget(self.calls)
        self.ask_button.setEnabled(False)  # until refresh() (page shown) has read the settings
        self.retranslate()

    # -- state -------------------------------------------------------------------------------
    @property
    def running(self) -> bool:
        return self._task is not None

    def refresh(self) -> None:
        """Scope list and availability (small local reads; no AI request). Called when the page is shown."""
        if self._task is not None:
            return
        current = self.scope.currentData()
        self.scope.blockSignals(True)
        self.scope.clear()
        self.scope.addItem(self._tr.t("assistant.scope.all"), "")
        for ov in sorted(self._service.part_overview(), key=lambda o: o.part.normalized_code):
            label = ov.part.raw_code + (f" — {ov.name}" if ov.name else "")
            self.scope.addItem(label, ov.part.raw_code)
        index = self.scope.findData(current) if current is not None else 0
        self.scope.setCurrentIndex(max(index, 0))
        self.scope.blockSignals(False)
        self._render_state()

    def set_scope(self, part_code: str) -> None:
        index = self.scope.findData(part_code)
        if index >= 0:
            self.scope.setCurrentIndex(index)

    def _render_state(self) -> None:
        available = self._service.assistant_available()
        self.unavailable.setVisible(not available)
        self.ask_button.setEnabled(available or self._task is not None)
        self.question.setEnabled(available and self._task is None)
        self.scope.setEnabled(available and self._task is None)

    # -- asking --------------------------------------------------------------------------------
    def ask(self) -> BackgroundTask | None:
        if self._task is not None:  # the same button stops a running question
            self._task.cancel()
            self._show("assistant.cancelling")
            return self._task
        if not self._service.assistant_available():
            self._render_state()
            return None
        question = self.question.toPlainText().strip()
        if not question:
            self._show("assistant.empty_question")
            return None
        if len(question) > MAX_QUESTION:
            self._show("assistant.too_long", limit=MAX_QUESTION)
            return None
        scope = self.scope.currentData() or None
        language = self._tr.language
        holder: list[BackgroundTask] = []
        task = BackgroundTask(lambda: self._service.ask_assistant(
            question, language, scope_part=scope, cancel=lambda: holder[0].cancelled), self)
        holder.append(task)
        task.done.connect(self._done)
        self._task = task
        self._show("assistant.running")
        self.ask_button.setText(self._tr.t("assistant.stop"))
        self._render_state()
        task.start()
        return task

    def _done(self, result: Any, error: BaseException | None) -> None:
        self._task = None
        self.ask_button.setText(self._tr.t("assistant.ask"))
        self._render_state()
        if isinstance(error, AICancelled):
            self._show("assistant.cancelled")
            return
        if isinstance(error, QuestionError):
            self._show("assistant.failed", code=error.code)
            return
        if error is not None or not isinstance(result, AssistantAnswer):
            self._show("assistant.failed", code=getattr(error, "code", type(error).__name__))
            return
        self._answer = result
        self._show("")
        self._render_answer()

    def _render_answer(self) -> None:
        a = self._answer
        t = self._tr.t
        self.sources.clear()
        if a is None:
            self.answer.clear()
            self.origin.clear()
            self.calls.clear()
            return
        self.answer.setPlainText(a.text)
        if a.origin.startswith("AI:"):
            self.origin.setText(t("assistant.origin.ai", model=a.origin[3:]))
        else:
            self.origin.setText(t("assistant.origin.template", reason=a.fallback_reason or "—"))
        for source in a.sources:
            entry = QListWidgetItem(self._source_text(source))
            entry.setData(Qt.ItemDataRole.UserRole, (source.kind, source.object_id))
            entry.setToolTip(t("assistant.sources_tip"))
            self.sources.addItem(entry)
        log = ", ".join(f"{c.tool} ({self._call_status(c.status)})" for c in a.calls)
        self.calls.setText(t("assistant.calls", calls=log or "—"))

    def _call_status(self, status: str) -> str:
        for key in ("assistant.call." + status, "assistant.code." + status):
            if self._tr.has(key):
                return self._tr.t(key)
        return status

    def _source_text(self, s: Source) -> str:
        t = self._tr.t
        parts = [f"[{s.id}]", t("assistant.source." + s.kind), s.label]
        if s.date:
            parts.append(s.date[:16].replace("T", " "))
        if s.page is not None:
            parts.append(t("assistant.tpl.page", page=s.page))
        return " · ".join(parts)

    def _open_source(self, entry: QListWidgetItem) -> None:
        kind, object_id = entry.data(Qt.ItemDataRole.UserRole)
        if kind == RUN:
            self.open_run_requested.emit(object_id)
        elif kind == PART:
            self.open_part_requested.emit(object_id)
        elif kind == DRAWING:
            self.open_drawing_requested.emit(object_id)

    def _show(self, key: str, **kwargs: Any) -> None:
        self._message = (key, kwargs)
        self.status.setText(self._tr.t(key, **kwargs) if key else "")

    def retranslate(self) -> None:
        t = self._tr.t
        self.heading.setText(t("nav.assistant"))
        self.notice.setText(t("assistant.notice"))
        self.unavailable.setText(t("assistant.unavailable"))
        self.scope_label.setText(t("assistant.scope"))
        if self.scope.count():
            self.scope.setItemText(0, t("assistant.scope.all"))
        self.question_label.setText(t("assistant.question"))
        self.question.setPlaceholderText(t("assistant.question_hint"))
        self.ask_button.setText(t("assistant.stop" if self._task is not None else "assistant.ask"))
        self.sources_label.setText(t("assistant.sources"))
        key, kwargs = self._message
        self.status.setText(t(key, **kwargs) if key else "")
        self._render_answer()
