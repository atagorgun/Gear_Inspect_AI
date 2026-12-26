"""06B / 05L: read-only assistant page - a chat with scope, checked answers and clickable sources.

The page only shows what ``AnalysisService.ask_assistant`` returns. The conversation is kept in
memory for this session only: nothing typed here or answered by the model is stored, and closing
the program (or "New chat") forgets it. 05K: the last few turns (question and shown answer) are given
to the model as context; facts about records still need fresh tool results. Model text is always
shown as plain text, never as markup.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QToolButton,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from gearinspect.ai import reasons
from gearinspect.ai.assistant import AssistantAnswer, QuestionError, compose, ordered
from gearinspect.ai.provider import AICancelled
from gearinspect.ai.tools import DRAWING, LIBRARY, PART, RUN, Source
from gearinspect.app.services import AnalysisService
from gearinspect.knowledge_base.router import MAX_MESSAGE
from gearinspect.localization import Translator

from .common import heading, num, num_units
from .svg_icons import icon
from .library import document_window
from .tasks import BackgroundTask
from .theme import tokens
from .widgets import StateView


RUN_SCOPE = "run:"  # 05K: scope entry of one analysis (data = RUN_SCOPE + run id)


@dataclass
class Turn:
    """One question and what came back (an answer, or a message key when it failed)."""

    question: str
    scope: str
    answer: AssistantAnswer | None = None
    error: tuple[str, dict[str, Any]] | None = None


SHORT_NAME = 44


def _short(name: str) -> str:
    """A long file name is cut; a short one is shown as it is."""
    return name if len(name) <= SHORT_NAME else name[:SHORT_NAME - 1].rstrip("-_ .") + "…"


def _bubble(text: str, name: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setTextFormat(Qt.TextFormat.PlainText)  # model output is never rendered as markup
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


class AssistantPage(QWidget):
    open_run_requested = Signal(str)
    open_part_requested = Signal(str)
    open_drawing_requested = Signal(str)
    open_settings_requested = Signal()
    test_connection_requested = Signal()

    def __init__(self, tr: Translator, service: AnalysisService) -> None:
        super().__init__()
        self._tr = tr
        self._service = service
        self._task: BackgroundTask | None = None
        self._answer: AssistantAnswer | None = None  # the answer whose sources are shown
        self._turns: list[Turn] = []  # this session only (memory); never written anywhere
        self._message = ("", {})
        tk = tokens()
        self.heading = heading(QLabel())
        self.notice = QToolButton()  # 06C.1: what the assistant may do, on demand instead of a banner
        self.notice.setAutoRaise(True)
        self.notice.setIcon(icon("info", tk.text_muted, None, tk.icon_size))
        self.notice.clicked.connect(self._show_notice)

        # state screen when local AI is off or has no model (no request is made to find out)
        self.unavailable = StateView("cpu")
        self.unavailable.set_art("planetary")
        self.settings_button = self.unavailable.add_button(QPushButton())
        self.settings_button.setObjectName("primary")
        self.settings_button.clicked.connect(self.open_settings_requested)
        self.test_button = self.unavailable.add_button(QPushButton())
        self.test_button.clicked.connect(self.test_connection_requested)

        # scope bar
        self.scope_label = QLabel()
        self.scope = QComboBox()
        self.scope.setMinimumContentsLength(12)
        self.scope.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.new_chat = QPushButton()
        self.new_chat.setIcon(icon("refresh-cw", tk.text, None, tk.icon_size))
        self.new_chat.clicked.connect(self.clear_chat)
        scope_row = QHBoxLayout()
        scope_row.addWidget(self.scope_label)
        scope_row.addWidget(self.scope, 1)
        scope_row.addWidget(self.new_chat)
        scope_row.addWidget(self.notice)

        # transcript
        self.transcript = QWidget()
        self.transcript.setObjectName("chat")
        self._chat_layout = QVBoxLayout(self.transcript)
        self._chat_layout.setContentsMargins(12, 12, 12, 12)
        self._chat_layout.setSpacing(10)
        self._chat_layout.addStretch(1)
        self.empty_chat = QLabel()
        self.empty_chat.setObjectName("muted")
        self.empty_chat.setWordWrap(True)
        self.empty_chat.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._chat_layout.addWidget(self.empty_chat)
        self.chat_scroll = QScrollArea()
        self.chat_scroll.setObjectName("chatScroll")
        self.chat_scroll.setWidgetResizable(True)
        self.chat_scroll.setFrameShape(QFrame.Shape.StyledPanel)
        self.chat_scroll.setWidget(self.transcript)
        self.bubbles: list[QLabel] = []

        # input at the bottom
        self.question_label = QLabel()  # accessible name of the input
        self.question = QPlainTextEdit()
        self.question.setFixedHeight(64)
        self.question.setTabChangesFocus(True)
        self.ask_button = QPushButton()
        self.ask_button.setObjectName("primary")
        self.ask_button.setIcon(icon("send-horizontal", "#ffffff", None, tk.icon_size))
        self.ask_button.setDefault(True)
        self.ask_button.clicked.connect(self.ask)
        self.status = QLabel()
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        input_row = QHBoxLayout()
        input_row.addWidget(self.question, 1)
        input_row.addWidget(self.ask_button, 0, Qt.AlignmentFlag.AlignBottom)

        # sources of the selected answer
        self.sources_label = QLabel()
        self.sources_label.setObjectName("sectionTitle")
        self.origin = QLabel()
        self.origin.setWordWrap(True)
        self.origin.setObjectName("muted")
        self.sources = QListWidget()
        self.sources.setWordWrap(True)  # 06C: document labels are long
        self.sources.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sources.itemActivated.connect(self._open_source)
        self.close_sources = QToolButton()
        self.close_sources.setAutoRaise(True)
        self.close_sources.setIcon(icon("panel-right-close", tk.text_muted, None, tk.icon_size))
        self.close_sources.clicked.connect(lambda: self._show_sources(False))
        self.side = side = QWidget()
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 0)
        side_head = QHBoxLayout()
        side_head.addWidget(self.sources_label, 1)
        side_head.addWidget(self.close_sources)
        sl.addLayout(side_head)
        sl.addWidget(self.origin)
        sl.addWidget(self.sources, 1)

        chat_box = QWidget()
        cl = QVBoxLayout(chat_box)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.addLayout(scope_row)
        cl.addWidget(self.chat_scroll, 1)
        cl.addLayout(input_row)
        cl.addWidget(self.status)
        self.split = QSplitter(Qt.Orientation.Horizontal)
        self.split.addWidget(chat_box)
        self.split.addWidget(side)
        self.split.setStretchFactor(0, 3)
        self.split.setStretchFactor(1, 1)
        self.split.setChildrenCollapsible(False)
        self.split.setSizes([700, 280])
        side.setVisible(False)  # opened from an answer's sources link
        self.stack = QStackedWidget()
        self.stack.addWidget(self.split)
        self.stack.addWidget(self.unavailable)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.addWidget(self.heading)
        layout.addWidget(self.stack, 1)
        self.ask_button.setEnabled(False)  # until refresh() (page shown) has read the settings
        self.retranslate()

    def _show_notice(self) -> None:
        QToolTip.showText(self.notice.mapToGlobal(self.notice.rect().bottomLeft()), self.notice.toolTip(),
                          self.notice)

    def _show_sources(self, on: bool) -> None:
        self.side.setVisible(on)

    # -- state -------------------------------------------------------------------------------
    @property
    def running(self) -> bool:
        return self._task is not None

    @property
    def turns(self) -> list[Turn]:
        return list(self._turns)

    def refresh(self) -> None:
        """Scope list and availability (small local reads; no AI request). Called when the page is shown."""
        if self._task is not None:
            return
        current = self.scope.currentData()
        runs = [(self.scope.itemText(i), self.scope.itemData(i)) for i in range(self.scope.count())
                if str(self.scope.itemData(i) or "").startswith(RUN_SCOPE) and self.scope.itemData(i) == current]
        self.scope.blockSignals(True)
        self.scope.clear()
        self.scope.addItem(self._tr.t("assistant.scope.all"), "")
        for text, data in runs:  # an analysis chosen from its detail screen stays selectable
            self.scope.addItem(text, data)
        for row in self._service.recent_analyses():
            if self.scope.findData(RUN_SCOPE + row.id) < 0:
                name = _short(row.file_name or row.part_code or row.id[:8])
                self.scope.addItem(self._tr.t("assistant.scope.run", label=f"{name} · {row.created_at[:10]}"),
                                   RUN_SCOPE + row.id)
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

    def set_run_scope(self, run_id: str, label: str) -> None:
        """05K: questions about one analysis (from its detail screen). The analysis is the first entry of
        the scope list until another scope is chosen."""
        if self._task is not None:
            return
        self.refresh()
        index = self.scope.findData(RUN_SCOPE + run_id)
        if index < 0:
            self.scope.insertItem(1, self._tr.t("assistant.scope.run", label=_short(label)),
                                  RUN_SCOPE + run_id)
            index = 1
        self.scope.setCurrentIndex(index)
        self.question.setFocus()

    def _render_state(self) -> None:
        available = self._service.assistant_available()
        self.unavailable.setVisible(not available)
        self.stack.setCurrentWidget(self.split if available or self._task is not None else self.unavailable)
        self.ask_button.setEnabled(available or self._task is not None)
        self.question.setEnabled(available and self._task is None)
        self.scope.setEnabled(available and self._task is None)
        self.new_chat.setEnabled(self._task is None and bool(self._turns))

    def clear_chat(self) -> None:
        """Forget the conversation (it was never stored)."""
        if self._task is not None:
            return
        self._turns.clear()
        self._answer = None
        self._show_sources(False)
        self._show("")
        self._render_chat()
        self._render_answer()
        self._render_state()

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
        if len(question) > MAX_MESSAGE:
            self._show("assistant.too_long", limit=MAX_MESSAGE)
            return None
        chosen = str(self.scope.currentData() or "")
        scope_run = chosen[len(RUN_SCOPE):] if chosen.startswith(RUN_SCOPE) else None
        scope = None if scope_run else (chosen or None)
        history = tuple((turn.question, turn.answer.text) for turn in self._turns if turn.answer is not None)
        self._turns.append(Turn(question, self.scope.currentText()))
        self.question.clear()
        self._render_chat()
        language = self._tr.language
        holder: list[BackgroundTask] = []
        task = BackgroundTask(lambda: self._service.ask_assistant(
            question, language, scope_part=scope, cancel=lambda: holder[0].cancelled, history=history,
            scope_run=scope_run), self)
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
        turn = self._turns[-1] if self._turns else None
        if isinstance(error, AICancelled):
            message: tuple[str, dict[str, Any]] = ("assistant.cancelled", {})
        elif isinstance(error, QuestionError):
            message = ("assistant.failed", {"code": error.code})
        elif error is not None or not isinstance(result, AssistantAnswer):
            message = ("assistant.failed", {"code": getattr(error, "code", type(error).__name__)})
        else:
            if turn is not None:
                turn.answer = result
            self._answer = result
            self._show("")
            self._render_chat()
            self._render_answer()
            return
        if turn is not None:
            turn.error = message
        self._show(message[0], **message[1])
        self._render_chat()

    # -- transcript --------------------------------------------------------------------------------
    def _render_chat(self) -> None:
        t = self._tr.t
        while self._chat_layout.count() > 2:  # keep the top stretch and the empty-chat note
            entry = self._chat_layout.takeAt(2)
            old = entry.widget()
            if old is not None:
                old.hide()  # gone at once (deleteLater alone left it painted under the new turn)
                old.setParent(None)
                old.deleteLater()
        self.bubbles = []
        self.details_toggles: list[QPushButton] = []
        self.empty_chat.setVisible(not self._turns)
        for turn in self._turns:
            scope = t("assistant.chat.scope", scope=turn.scope) if turn.scope else ""
            self._add_bubble(turn.question, "bubbleUser", scope, right=True)
            if turn.answer is not None:
                parts = turn.answer.parts or (turn.answer,)
                for n, a in enumerate(parts, 1):
                    self._add_answer(a, f"{n}. {a.question}" if len(parts) > 1 else "")
            elif turn.error is not None:
                self._add_bubble(t(turn.error[0], **turn.error[1]), "bubbleError")
            elif self._task is not None:
                self._add_bubble(t("assistant.running"), "bubbleAssistant")
        QTimer.singleShot(0, self._scroll_to_end)

    def _add_bubble(self, text: str, name: str, caption: str = "", *, right: bool = False) -> QLabel:
        """A bubble about four fifths of the chat wide: the question on the right, answers on the left."""
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        column = QVBoxLayout()
        column.setSpacing(2)
        bubble = _bubble(text, name)
        column.addWidget(bubble)
        if caption:
            note = QLabel(caption)
            note.setObjectName("muted")
            note.setTextFormat(Qt.TextFormat.PlainText)
            note.setWordWrap(True)
            note.setAlignment(Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft)
            column.addWidget(note)
        if right:
            row.addStretch(1)
        row.addLayout(column, 9)
        if not right:
            row.addStretch(1)
        self._chat_layout.addWidget(holder)
        self.bubbles.append(bubble)
        return bubble

    def _add_answer(self, a: AssistantAnswer, title: str) -> None:
        t = self._tr.t
        # only an answer the model did not give says so under it; the rest is in the sources panel
        said = a.origin.startswith("AI:") or a.kind in ("documents", "definition", "previous") \
            or any(key == "status" for key, _text in a.sections)  # the answer itself opens with the reason
        caption = "" if said else self._origin_text(a)
        tables = {key: (header, rows) for key, header, rows in a.tables}
        if tables and a.main_text:
            column = self._add_table_bubble(a, tables, title, caption)
        else:
            shown = a.shown_text if a.kind == "documents" else num_units(a.shown_text)
            text = shown if not title else title + "\n\n" + shown
            bubble = self._add_bubble(text, "bubbleAssistant", caption)
            column = bubble.parentWidget().layout().itemAt(0).layout()
        if not a.details_text and not a.sources:
            return
        details = _bubble(a.details_text, "bubbleAssistant")  # reasons, records, quoted passages
        details.setVisible(False)
        label = t("assistant.more", count=len(a.sources)) if a.sources else t("assistant.details")
        toggle = QPushButton(label)
        toggle.setObjectName("flat")
        toggle.setCheckable(True)

        def flip(on: bool, d: QLabel = details, b: QPushButton = toggle, answer: AssistantAnswer = a,
                 closed: str = label) -> None:
            d.setVisible(on and bool(answer.details_text))
            b.setText(self._tr.t("assistant.details_hide") if on else closed)
            if answer.sources:
                if on:
                    self._select_answer(answer)
                self._show_sources(on)
        toggle.toggled.connect(flip)
        column.addWidget(toggle, 0, Qt.AlignmentFlag.AlignLeft)
        column.addWidget(details)
        self.details_toggles.append(toggle)

    def _add_table_bubble(self, a: AssistantAnswer, tables: dict[str, tuple], title: str, caption: str
                          ) -> QVBoxLayout:
        """An answer with rows: the text blocks in their order, the rows as a table of plain labels."""
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        column = QVBoxLayout()
        column.setSpacing(2)
        box = QFrame()
        box.setObjectName("answerBox")
        inner = QVBoxLayout(box)
        blocks, _details = ordered(a.sections, a.main_also, a.folded)
        pending: list[tuple[str, list[str]]] = []

        def flush() -> None:
            if pending:
                label = _bubble((title + "\n\n" if title and not inner.count() else "")
                                + compose(pending, self._tr), "answerText")
                inner.addWidget(label)
                self.bubbles.append(label)
                pending.clear()

        for key, lines in blocks:
            if key not in tables:
                pending.append((key, lines if key.startswith("kb_") else [num_units(x) for x in lines]))
                continue
            flush()
            header, rows = tables[key]
            shown = [c for c in range(len(header)) if any(r[c] for r in rows)]
            grid = QGridLayout()
            grid.setHorizontalSpacing(12)
            for x, c in enumerate(shown):
                grid.addWidget(_bubble(header[c], "tableHead"), 0, x)
                for y, values in enumerate(rows, 1):
                    grid.addWidget(_bubble(num(values[c]), "tableCell"), y, x)
            grid.setColumnStretch(len(shown), 1)
            inner.addLayout(grid)
        flush()
        column.addWidget(box)
        if caption:
            note = _bubble(caption, "muted")
            column.addWidget(note)
        row.addLayout(column, 9)
        row.addStretch(1)
        self._chat_layout.addWidget(holder)
        return column

    def _scroll_to_end(self) -> None:
        bar = self.chat_scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _select_answer(self, answer: AssistantAnswer) -> None:
        self._answer = answer
        self._render_answer()

    def _render_answer(self) -> None:
        a = self._answer
        t = self._tr.t
        self.sources.clear()
        if a is None:
            self.origin.setText(t("assistant.sources_empty"))
            return
        self.origin.setText(self._origin_text(a))
        self.origin.setToolTip(a.fallback_reason or "")
        for source in a.sources:
            entry = QListWidgetItem(self._source_text(source))
            entry.setData(Qt.ItemDataRole.UserRole, (source.kind, source.object_id, source.page or 1, source.region))
            entry.setToolTip(t("assistant.sources_tip"))
            self.sources.addItem(entry)

    def _origin_text(self, a: AssistantAnswer) -> str:
        """05K: what the answer rests on - checked records, words only, or the program's own text."""
        t = self._tr.t
        if not a.origin.startswith("AI:"):
            if a.kind == "definition":
                return t("assistant.origin.definition")
            if a.kind == "previous":
                return t("assistant.origin.records")
            if a.kind == "chat":  # the model's reply was not used and no records were asked for
                return t("assistant.origin.not_answered", reason=reasons.text(self._tr, a.fallback_reason, detail=False))
            return t("assistant.origin.template", reason=reasons.text(self._tr, a.fallback_reason, detail=False))
        model = a.origin[3:]
        key = {"chat": "assistant.origin.chat", "general": "assistant.origin.general",
               "no_data": "assistant.origin.no_data",
               "documents": "assistant.origin.documents"}.get(a.kind, "assistant.origin.ai")
        if a.selected:
            key = "assistant.origin.assessed" if any(k == "model_view" for k, _v in a.sections) \
                else "assistant.origin.selected"
        return t(key, model=model)

    def answer_text(self, index: int = -1) -> str:
        """Text of an answer in the conversation (default: the latest)."""
        answers = [turn.answer for turn in self._turns if turn.answer is not None]
        return answers[index].text if answers else ""

    def _source_text(self, s: Source) -> str:
        t = self._tr.t
        parts = [f"[{s.id}]", s.label] if s.kind == LIBRARY else [f"[{s.id}]", t("assistant.source." + s.kind), _short(s.label)]
        if s.date:
            parts.append(s.date[:16].replace("T", " "))
        if s.page is not None and s.kind != LIBRARY:  # a document label names its page
            parts.append(t("assistant.tpl.page", page=s.page))
        return " · ".join(parts)

    def _open_source(self, entry: QListWidgetItem) -> None:
        kind, object_id, page, region = entry.data(Qt.ItemDataRole.UserRole)
        if kind == RUN:
            self.open_run_requested.emit(object_id)
        elif kind == PART:
            self.open_part_requested.emit(object_id)
        elif kind == DRAWING:
            self.open_drawing_requested.emit(object_id)
        elif kind == LIBRARY:  # 06C: the original document at the cited page
            self.viewer_window = document_window(self, self._tr, self._service, object_id, page, region,
                                                 entry.text())

    def _show(self, key: str, **kwargs: Any) -> None:
        self._message = (key, kwargs)
        self.status.setText(self._tr.t(key, **kwargs) if key else "")

    def retranslate(self) -> None:
        t = self._tr.t
        self.heading.setText(t("nav.assistant"))
        self.notice.setToolTip(t("assistant.notice") + "\n\n" + t("assistant.notice_tip"))
        self.notice.setAccessibleName(t("assistant.notice"))
        self.close_sources.setToolTip(t("assistant.sources_close"))
        self.close_sources.setAccessibleName(t("assistant.sources_close"))
        self.unavailable.set(t("assistant.unavailable_title"), t("assistant.unavailable"))
        self.settings_button.setText(t("assistant.go_settings"))
        self.test_button.setText(t("settings.ai.test"))
        self.scope_label.setText(t("assistant.scope"))
        if self.scope.count():
            self.scope.setItemText(0, t("assistant.scope.all"))
        self.new_chat.setText(t("assistant.new_chat"))
        self.question_label.setText(t("assistant.question"))
        self.question.setAccessibleName(t("assistant.question"))
        self.question.setPlaceholderText(t("assistant.question_hint"))
        self.ask_button.setText(t("assistant.stop" if self._task is not None else "assistant.ask"))
        self.sources_label.setText(t("assistant.sources"))
        self.empty_chat.setText(t("assistant.chat.empty"))
        key, kwargs = self._message
        self.status.setText(t(key, **kwargs) if key else "")
        self._render_chat()
        self._render_answer()
