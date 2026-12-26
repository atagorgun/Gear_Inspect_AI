"""Settings > AI: the form of one server profile, and the window that shows a text before it is sent.

The key fields are write-only: a stored key is never shown. Nothing here contacts a server except the three
buttons the person presses (models, connection, sample answer); none of them sends inspection data.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from PySide6.QtCore import QObject, QSize, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from gearinspect.ai import profiles as pf
from gearinspect.ai import reasons
from gearinspect.ai.outgoing import Outgoing
from gearinspect.ai.provider import AICancelled, AIError, AIStatus
from gearinspect.app.services import AnalysisService
from gearinspect.localization import Translator

from .tasks import BackgroundTask


def _combo(items: list[tuple[str, str]]) -> QComboBox:
    box = QComboBox()
    box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    box.setMinimumContentsLength(18)
    for text, data in items:
        box.addItem(text, data)
    return box


def _number(low: int, high: int, step: int) -> QSpinBox:
    box = QSpinBox()
    box.setRange(low, high)
    box.setSingleStep(step)
    box.setGroupSeparatorShown(True)
    return box


def headers_from_text(text: str) -> dict[str, str]:
    """One "Name: value" per line; AIError when a line has another form."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        name, sep, value = line.partition(":")
        if not sep or not name.strip():
            raise AIError("AI_HEADER_INVALID", line.strip()[:40])
        out[name.strip()] = value.strip()
    return out


class ProfileDialog(QDialog):
    """Adds or edits one profile. ``saved_id`` is set after a successful save."""

    def __init__(self, tr: Translator, service: AnalysisService, profile: pf.Profile | None = None,
                 parent: QWidget | None = None, *, kinds: tuple[str, ...] | None = None) -> None:
        super().__init__(parent)
        t = tr.t
        self._tr, self._service = tr, service
        self._new = profile is None
        choices = [k for k in pf.KINDS if kinds is None or k in kinds]
        self._profile = profile or pf.new_profile(choices[0])
        self._task: BackgroundTask | None = None
        self._use_limits: Any = None  # fills the limits of the chosen model once the server listed them
        self.saved_id: str | None = None
        self.key_remembered = True
        self.setWindowTitle(t("aiprofile.title_new" if self._new else "aiprofile.title_edit"))
        self.kind = _combo([(t("aiprofile.kind." + k), k) for k in choices])
        self.kind.setEnabled(self._new)
        self.kind_note = QLabel()
        self.kind_note.setObjectName("muted")
        self.kind_note.setWordWrap(True)
        self.name, self.base_url = QLineEdit(), QLineEdit()
        self.base_url.setPlaceholderText("https://ai.example.internal/v1")
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.model.setMinimumContentsLength(18)
        self.model.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.models_button = QPushButton(t("aiprofile.get_models"))
        model_row = QHBoxLayout()
        model_row.addWidget(self.model, 1)
        model_row.addWidget(self.models_button)
        self.sharing = _combo([(t("aiprofile.share." + s), s) for s in pf.SHARE_LEVELS])
        self.anonymize = QCheckBox(t("aiprofile.anonymize"))
        self.anonymize.setToolTip(t("aiprofile.anonymize_tip"))
        self.preview = QCheckBox(t("aiprofile.preview"))
        self.preview.setToolTip(t("aiprofile.preview_tip"))
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        form.addRow(t("aiprofile.kind"), self.kind)
        form.addRow("", self.kind_note)
        form.addRow(t("aiprofile.name"), self.name)
        form.addRow(t("aiprofile.base_url"), self.base_url)
        form.addRow(t("aiprofile.key"), self.key)
        form.addRow(t("aiprofile.model"), model_row)
        form.addRow(t("aiprofile.sharing"), self.sharing)
        form.addRow("", self.anonymize)
        form.addRow("", self.preview)

        self.advanced_button = QPushButton()
        self.advanced_button.setCheckable(True)
        self.advanced_button.setObjectName("flat")
        self.advanced_button.toggled.connect(self._show_advanced)
        self.advanced = QWidget()
        more = QFormLayout(self.advanced)
        more.setContentsMargins(0, 0, 0, 0)
        more.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self.place = _combo([(t("aiprofile.place." + p), p) for p in pf.PLACES])
        self.protocol = _combo([(t("aiprofile.protocol." + p), p) for p in pf.PROTOCOLS])
        self.path, self.models_path, self.api_version = QLineEdit(), QLineEdit(), QLineEdit()
        self.auth = _combo([(t("aiprofile.auth." + a), a) for a in pf.AUTH_METHODS])
        self.auth_header, self.auth_user = QLineEdit(), QLineEdit()
        self.headers = QPlainTextEdit()
        self.headers.setFixedHeight(56)
        self.headers.setPlaceholderText("X-Department: quality")
        self.context = _number(*pf.CONTEXT_RANGE, 1024)
        self.answer = _number(*pf.ANSWER_RANGE, 256)
        self.timeout = _number(int(pf.TIMEOUT_RANGE[0]), int(pf.TIMEOUT_RANGE[1]), 10)
        self.timeout.setSuffix(" s")
        self.proxy, self.proxy_user, self.proxy_key = QLineEdit(), QLineEdit(), QLineEdit()
        self.proxy.setPlaceholderText("http://proxy.example.internal:8080")
        self.proxy_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.ca_file = QLineEdit()
        self.ca_button = QPushButton(t("aiprofile.browse"))
        self.ca_button.clicked.connect(self._choose_ca)
        ca_row = QHBoxLayout()
        ca_row.addWidget(self.ca_file, 1)
        ca_row.addWidget(self.ca_button)
        self.allow_http = QCheckBox(t("aiprofile.allow_http"))
        self.allow_http.setToolTip(t("aiprofile.allow_http_tip"))
        self.free = QCheckBox(t("aiprofile.free"))
        self.free.setToolTip(t("aiprofile.free_tip"))
        for key, widget in (("place", self.place), ("protocol", self.protocol), ("path", self.path),
                            ("models_path", self.models_path), ("api_version", self.api_version),
                            ("auth", self.auth), ("auth_header", self.auth_header), ("auth_user", self.auth_user),
                            ("headers", self.headers), ("context", self.context), ("answer", self.answer),
                            ("timeout", self.timeout), ("proxy", self.proxy), ("proxy_user", self.proxy_user),
                            ("proxy_key", self.proxy_key), ("ca_file", ca_row)):
            more.addRow(t("aiprofile." + key), widget)
        more.addRow("", self.allow_http)
        more.addRow("", self.free)

        body = QWidget()
        inner = QVBoxLayout(body)
        inner.addLayout(form)
        inner.addWidget(self.advanced_button, 0, Qt.AlignmentFlag.AlignLeft)
        inner.addWidget(self.advanced)
        inner.addStretch(1)
        scroll = QScrollArea()
        scroll.setObjectName("plain")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(body)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.test_button = QPushButton(t("aiprofile.test"))
        self.sample_button = QPushButton(t("aiprofile.sample"))
        self.sample_button.setToolTip(t("aiprofile.sample_tip"))
        self.stop_button = QPushButton(t("aiprofile.stop"))
        self.stop_button.setVisible(False)
        self.save_button = QPushButton(t("aiprofile.save"))
        self.save_button.setObjectName("primary")
        self.close_button = QPushButton(t("aiprofile.cancel"))
        for button in (self.models_button, self.test_button, self.sample_button, self.stop_button,
                       self.close_button, self.advanced_button):
            button.setAutoDefault(False)
        self.models_button.clicked.connect(lambda: self.contact("models"))
        self.test_button.clicked.connect(lambda: self.contact("test"))
        self.sample_button.clicked.connect(lambda: self.contact("sample"))
        self.stop_button.clicked.connect(self._stop)
        self.save_button.clicked.connect(self.save)
        self.close_button.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        for button in (self.test_button, self.sample_button, self.stop_button):
            buttons.addWidget(button)
        buttons.addStretch(1)
        buttons.addWidget(self.close_button)
        buttons.addWidget(self.save_button)
        layout = QVBoxLayout(self)
        layout.addWidget(scroll, 1)
        layout.addWidget(self.status)
        layout.addLayout(buttons)
        self.kind.currentIndexChanged.connect(lambda _i: self._kind_changed())
        self.auth.currentIndexChanged.connect(lambda _i: self._render_auth())
        self.place.currentIndexChanged.connect(lambda _i: self._render_place())
        self._more = more
        self._fill(self._profile)
        self._show_advanced(False)
        self.resize(QSize(640, 600))

    # -- form <-> profile -------------------------------------------------------------------------------
    def _fill(self, p: pf.Profile) -> None:
        def pick(box: QComboBox, value: str) -> None:
            box.setCurrentIndex(max(box.findData(value), 0))

        self.kind.blockSignals(True)
        pick(self.kind, p.kind)
        self.kind.blockSignals(False)
        self.name.setText(p.name)
        self.base_url.setText(p.base_url)
        self.model.setEditText(p.model)
        self.key.setPlaceholderText(self._tr.t("aiprofile.key_stored") if self._service.has_ai_key(p.id) else "")
        for box, value in ((self.sharing, p.sharing), (self.place, p.place), (self.protocol, p.protocol),
                           (self.auth, p.auth)):
            pick(box, value)
        for edit, text in ((self.path, p.path), (self.models_path, p.models_path),
                           (self.api_version, p.api_version), (self.auth_header, p.auth_header),
                           (self.auth_user, p.auth_user), (self.proxy, p.proxy), (self.proxy_user, p.proxy_user),
                           (self.ca_file, p.ca_file)):
            edit.setText(text)
        self.headers.setPlainText("\n".join(f"{k}: {v}" for k, v in p.headers.items()))
        self.context.setValue(p.context_tokens)
        self.answer.setValue(p.max_answer_tokens)
        self.timeout.setValue(int(p.timeout_s))
        for check, value in ((self.anonymize, p.anonymize), (self.preview, p.preview),
                             (self.allow_http, p.allow_http), (self.free, p.free_interpretation)):
            check.setChecked(value)
        self.kind_note.setText(self._tr.t("aiprofile.kind_note." + p.place))
        self._render_auth()
        self._render_place()

    def profile(self) -> pf.Profile:
        """The form as a profile (not checked)."""
        return replace(
            self._profile, name=self.name.text(), kind=str(self.kind.currentData()),
            place=str(self.place.currentData()), protocol=str(self.protocol.currentData()),
            base_url=self.base_url.text(), path=self.path.text(), models_path=self.models_path.text(),
            model=self.model.currentText(), api_version=self.api_version.text(), auth=str(self.auth.currentData()),
            auth_header=self.auth_header.text(), auth_user=self.auth_user.text().strip(),
            headers=headers_from_text(self.headers.toPlainText()), context_tokens=self.context.value(),
            max_answer_tokens=self.answer.value(), timeout_s=float(self.timeout.value()), proxy=self.proxy.text(),
            proxy_user=self.proxy_user.text().strip(), ca_file=self.ca_file.text(),
            allow_http=self.allow_http.isChecked(), sharing=str(self.sharing.currentData()),
            anonymize=self.anonymize.isChecked(), preview=self.preview.isChecked(),
            free_interpretation=self.free.isChecked())

    def _kind_changed(self) -> None:
        """Another template: its addresses and defaults; the name and key typed so far stay."""
        self._profile = replace(pf.new_profile(str(self.kind.currentData())), id=self._profile.id,
                                name=self.name.text())
        self._fill(self._profile)

    def _render_auth(self) -> None:
        auth = self.auth.currentData()
        self.key.setEnabled(auth != pf.AUTH_NONE)
        self._more.setRowVisible(self.auth_header, auth == pf.AUTH_HEADER)
        self._more.setRowVisible(self.auth_user, auth == pf.AUTH_BASIC)

    def _render_place(self) -> None:
        place = self.place.currentData()
        self.kind_note.setText(self._tr.t(f"aiprofile.kind_note.{place}"))
        self.allow_http.setVisible(place == pf.INTERNAL)
        for box in (self.sharing, self.anonymize, self.preview):
            box.setEnabled(place != pf.LOCAL)

    def _show_advanced(self, shown: bool) -> None:
        self.advanced.setVisible(shown)
        self.advanced_button.setText(self._tr.t("aiprofile.advanced_hide" if shown else "aiprofile.advanced_show"))

    def _choose_ca(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, self._tr.t("aiprofile.ca_file"), "",
                                              "PEM (*.pem *.crt *.cer);;* (*)")
        if path:
            self.ca_file.setText(path)

    # -- the three contacts ---------------------------------------------------------------------------------
    @property
    def busy(self) -> bool:
        return self._task is not None

    def contact(self, what: str) -> BackgroundTask | None:
        """``models``, ``test`` or ``sample``; runs in the background and can be stopped."""
        if self.busy:
            return None
        try:
            profile = pf.check(replace(p := self.profile(), name=p.name or "-"))
        except AIError as exc:
            self._say(exc)
            return None
        key, proxy_key = self.key.text().strip() or None, self.proxy_key.text() or None
        self.status.setText(self._tr.t("aiprofile.contacting", host=profile.host))
        # testing is the person's own act for this one address; the policy of the organisation still applies
        task = BackgroundTask(lambda: self._service.test_ai_profile(
            profile, profile.place, secret=key, proxy_secret=proxy_key, sample=what == "sample",
            cancel=lambda: task.cancelled), self)
        self._task = task
        task.done.connect(lambda result, error: self._contacted(what, result, error))
        self._render_busy()
        task.start()
        return task

    def _stop(self) -> None:
        if self._task is not None:
            self._task.cancel()

    def _render_busy(self) -> None:
        for button in (self.models_button, self.test_button, self.sample_button, self.save_button):
            button.setEnabled(not self.busy)
        self.stop_button.setVisible(self.busy)

    def _contacted(self, what: str, result: Any, error: BaseException | None) -> None:
        self._task = None
        self._render_busy()
        t = self._tr.t
        if isinstance(error, AICancelled):
            self.status.setText(t("aiprofile.stopped"))
            return
        if error is not None or result is None:
            self._say(error)
            return
        status, sample = result
        if status.models:
            self._offer_models(status)
        if not status.available and not (what == "models" and status.models):
            self._say(status.reason)
        elif what == "models" and not status.models:
            self.status.setText(t("ai.code.AI_NO_MODEL_LIST"))
        elif sample is not None:
            self.status.setText(t("aiprofile.sample_ok", reply=sample["reply"], seconds=sample.get("seconds"),
                                  prompt=sample.get("prompt_tokens") or "—", answer=sample.get("answer_tokens") or "—",
                                  structured=t("aiprofile.yes" if sample.get("structured") else "aiprofile.no")))
        else:
            text = t("aiprofile.test_ok", count=len(status.models), seconds=status.seconds
                     if status.seconds is not None else "—")
            if status.reason:
                text += " " + reasons.text(self._tr, status.reason)
            self.status.setText(text)

    def _offer_models(self, status: AIStatus) -> None:
        chosen = self.model.currentText()
        limits = {m.name: m for m in status.models}
        self.model.blockSignals(True)
        self.model.clear()
        for m in status.models:
            self.model.addItem(m.name)
        self.model.setEditText(chosen)
        self.model.blockSignals(False)

        def use_limits(name: str) -> None:  # what the server says about the chosen model
            info = limits.get(name)
            if info is not None and info.context_tokens:
                self.context.setValue(info.context_tokens)
                if self.answer.value() * 2 > self.context.value():
                    self.answer.setValue(self.context.value() // 4)
            if info is not None and info.max_output_tokens:
                self.answer.setValue(min(self.answer.value(), info.max_output_tokens))

        if self._use_limits is not None:
            self.model.currentTextChanged.disconnect(self._use_limits)
        self._use_limits = use_limits
        self.model.currentTextChanged.connect(use_limits)
        use_limits(chosen)

    def _say(self, error: Any) -> None:
        reason = str(error) if isinstance(error, AIError | str) else type(error).__name__
        self.status.setText(self._tr.t("aiprofile.failed", reason=reasons.text(self._tr, reason)))

    # -- save -------------------------------------------------------------------------------------------------
    def save(self) -> bool:
        if self.busy:
            return False
        try:
            profile = self.profile()
            self.key_remembered = self._service.save_ai_profile(
                profile, secret=self.key.text().strip() or None, proxy_secret=self.proxy_key.text() or None)
        except (AIError, OSError) as exc:
            self._say(exc)
            return False
        self.saved_id = profile.id
        self.accept()
        return True

    def done(self, result: int) -> None:
        if self._task is not None:
            self._task.cancel()
            self._task.wait(5000)
        self.key.clear()
        self.proxy_key.clear()
        super().done(result)


class OutgoingDialog(QDialog):
    """The exact text that is about to leave this computer. Closing the window means: do not send."""

    def __init__(self, tr: Translator, item: Outgoing, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        t = tr.t
        self.setWindowTitle(t("aisend.title"))
        head = QLabel(t("aisend.text", name=item.profile_name, host=item.host, model=item.model))
        head.setWordWrap(True)
        place = QLabel(t("aisend.place." + item.place))
        place.setObjectName("muted")
        place.setWordWrap(True)
        self.text = QPlainTextEdit(item.prompt + "\n\n--- " + t("aisend.instructions") + " ---\n" + item.system)
        self.text.setReadOnly(True)
        self.send_button = QPushButton(t("aisend.send"))
        self.refuse_button = QPushButton(t("aisend.refuse"))
        self.refuse_button.setDefault(True)
        self.send_button.setAutoDefault(False)
        self.send_button.clicked.connect(self.accept)
        self.refuse_button.clicked.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(QLabel(t("aisend.size", characters=len(item.prompt) + len(item.system))))
        row.addStretch(1)
        row.addWidget(self.send_button)
        row.addWidget(self.refuse_button)
        layout = QVBoxLayout(self)
        layout.addWidget(head)
        layout.addWidget(place)
        layout.addWidget(self.text, 1)
        layout.addLayout(row)
        self.resize(QSize(760, 520))


class Approver(QObject):
    """Brings a question from the thread that wants to send to the window that asks the person."""

    _ask = Signal(object)

    def __init__(self, tr: Translator, parent: QWidget,
                 show: Callable[[Outgoing], bool] | None = None) -> None:
        super().__init__(parent)
        self._tr = tr
        self._window = parent
        self._show = show or self._dialog
        self._closed = False
        self._ask.connect(self._answer, Qt.ConnectionType.QueuedConnection)

    def approve(self, item: Outgoing) -> bool:
        if self._closed:
            return False
        if QThread.currentThread() is self.thread():
            return self._show(item)
        request = {"item": item, "event": threading.Event(), "ok": False}
        self._ask.emit(request)
        while not request["event"].wait(0.1):
            if self._closed:
                return False
        return bool(request["ok"])

    def _answer(self, request: dict[str, Any]) -> None:
        try:
            request["ok"] = not self._closed and self._show(request["item"])
        finally:
            request["event"].set()

    def _dialog(self, item: Outgoing) -> bool:
        return OutgoingDialog(self._tr, item, self._window).exec() == QDialog.DialogCode.Accepted

    def close(self) -> None:
        """The program ends: nothing more is sent, and no thread waits for an answer."""
        self._closed = True
