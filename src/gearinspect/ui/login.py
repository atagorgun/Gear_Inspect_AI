"""Sign-in screen (05L revision 2, user decision 2026-12-22).

Asks for first name, last name and the shared prototype password. This is NOT authentication:
the name is self-reported and only labels new audit records (see ``app/session.py``).
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QLinearGradient, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gearinspect.app.session import NAME_MAX, SESSION, LoginError, User, make_user
from gearinspect.localization import SUPPORTED_LANGUAGES, Translator

from . import branding
from .svg_icons import icon
from .theme import tokens


class BrandPanel(QWidget):
    """Left side of the sign-in screen: photograph, navy fade, blueprint texture and the wordmark."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("loginBrand")
        self.setMinimumWidth(300)
        self.logo = QLabel()
        logo = branding.logo_pixmap(26, 2.0)
        if not logo.isNull():
            self.logo.setPixmap(logo)
        self.product = QLabel("GearInspect AI")
        self.product.setObjectName("loginProduct")
        self.tagline = QLabel()
        self.tagline.setObjectName("loginTagline")
        self.tagline.setWordWrap(True)
        self.credit = QLabel(branding.CREDITS["login"])
        self.credit.setObjectName("loginCredit")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 30, 28, 16)
        layout.addWidget(self.logo)
        layout.addStretch(1)
        layout.addWidget(self.product)
        layout.addWidget(self.tagline)
        layout.addSpacing(18)
        layout.addWidget(self.credit, 0, Qt.AlignmentFlag.AlignRight)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        t = tokens()
        painter = QPainter(self)
        rect = QRectF(self.rect())
        painter.fillRect(rect, QColor(t.navy))
        branding.draw_cover(painter, rect, "login", 0.45)  # 05M: aircraft centred in the panel
        fade = QLinearGradient(0, rect.bottom(), 0, rect.top())
        navy = QColor(t.navy)
        fade.setColorAt(0.0, navy)
        half = QColor(navy)
        half.setAlpha(150)
        fade.setColorAt(0.55, half)
        top = QColor(navy)
        top.setAlpha(70)
        fade.setColorAt(1.0, top)
        painter.fillRect(rect, fade)
        branding.draw_blueprint(painter, rect, "#ffffff", alpha=14, step=28)
        painter.fillRect(QRectF(rect.left(), rect.bottom() - 4, rect.width(), 4), QColor(t.brand_red))
        painter.end()


class LoginDialog(QDialog):
    """Modal sign-in; ``accept`` only with a valid user. ``language_changed`` lets the caller follow."""

    language_changed = Signal(str)

    def __init__(self, tr: Translator, parent: QWidget | None = None, *, switching: bool = False) -> None:
        super().__init__(parent)
        self._tr = tr
        self._switching = switching
        self.user: User | None = None
        self.setObjectName("loginDialog")
        self.setModal(True)
        self.setMinimumSize(QSize(760, 460))
        t = tokens()
        self.brand = BrandPanel()
        self.title = QLabel()
        self.title.setObjectName("loginTitle")
        self.subtitle = QLabel()
        self.subtitle.setObjectName("muted")
        self.subtitle.setWordWrap(True)
        self.language = QComboBox()
        for code in SUPPORTED_LANGUAGES:
            self.language.addItem(code.upper(), code)
        self.language.setCurrentIndex(SUPPORTED_LANGUAGES.index(tr.language))
        self.language.currentIndexChanged.connect(self._language_picked)
        self.first_name = QLineEdit()
        self.last_name = QLineEdit()
        for edit in (self.first_name, self.last_name):
            edit.setMaxLength(NAME_MAX)
            edit.textChanged.connect(lambda _text: self._show_error(""))
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.textChanged.connect(lambda _text: self._show_error(""))
        self.reveal = self.password.addAction(icon("eye", t.text_muted, None, t.icon_size),
                                              QLineEdit.ActionPosition.TrailingPosition)
        self.reveal.setCheckable(True)
        self.reveal.toggled.connect(self.set_password_visible)
        self.error = QLabel()
        self.error.setObjectName("dangerBanner")
        self.error.setWordWrap(True)
        self.error.setVisible(False)
        self.sign_in_button = QPushButton()
        self.sign_in_button.setObjectName("primary")
        self.sign_in_button.setDefault(True)
        self.sign_in_button.setAutoDefault(True)
        self.sign_in_button.clicked.connect(self.try_sign_in)
        self.cancel_button = QPushButton()
        self.cancel_button.setObjectName("flat")
        self.cancel_button.clicked.connect(self.reject)
        self.first_label, self.last_label, self.password_label = QLabel(), QLabel(), QLabel()
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        form.setVerticalSpacing(6)
        form.addRow(self.first_label, self.first_name)
        form.addRow(self.last_label, self.last_name)
        form.addRow(self.password_label, self.password)
        buttons = QHBoxLayout()
        buttons.addWidget(self.cancel_button)
        buttons.addStretch(1)
        buttons.addWidget(self.sign_in_button)
        top = QHBoxLayout()
        top.addStretch(1)
        top.addWidget(self.language)
        side = QWidget()
        side.setObjectName("loginForm")
        sl = QVBoxLayout(side)
        sl.setContentsMargins(36, 18, 36, 28)
        sl.addLayout(top)
        sl.addStretch(1)
        sl.addWidget(self.title)
        sl.addWidget(self.subtitle)
        sl.addSpacing(14)
        sl.addLayout(form)
        sl.addSpacing(8)
        sl.addWidget(self.error)
        sl.addSpacing(8)
        sl.addLayout(buttons)
        sl.addStretch(2)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.brand, 11)
        layout.addWidget(side, 9)
        self.retranslate()
        self.first_name.setFocus()

    # -- behaviour ---------------------------------------------------------------------------------
    def set_password_visible(self, visible: bool) -> None:
        t = tokens()
        self.password.setEchoMode(QLineEdit.EchoMode.Normal if visible else QLineEdit.EchoMode.Password)
        self.reveal.setIcon(icon("eye-off" if visible else "eye", t.text_muted, None, t.icon_size))
        self.reveal.setToolTip(self._tr.t("login.hide_password" if visible else "login.show_password"))

    def try_sign_in(self) -> bool:
        try:
            user = make_user(self.first_name.text(), self.last_name.text(), self.password.text())
        except LoginError as exc:
            self._show_error(self._tr.t("login.error." + exc.code))
            focus = {"first_missing": self.first_name, "last_missing": self.last_name,
                     "name_invalid": self.first_name}.get(exc.code, self.password)
            if exc.code == "password":
                self.password.selectAll()
            focus.setFocus()
            return False
        self.user = user
        SESSION.sign_in(user)
        self.accept()
        return True

    def _show_error(self, text: str) -> None:
        self.error.setText(text)
        self.error.setVisible(bool(text))

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.try_sign_in()
            return
        super().keyPressEvent(event)

    def _language_picked(self) -> None:
        code = str(self.language.currentData())
        if code != self._tr.language:
            self._tr.set_language(code)
            self.retranslate()
            self.language_changed.emit(code)

    def retranslate(self) -> None:
        t = self._tr.t
        self.setWindowTitle(t("login.window_title"))
        self.title.setText(t("login.switch_title" if self._switching else "login.title"))
        self.subtitle.setText(t("login.subtitle"))
        self.brand.tagline.setText(t("brand.product_line"))
        self.first_label.setText(t("login.first_name"))
        self.last_label.setText(t("login.last_name"))
        self.password_label.setText(t("login.password"))
        self.sign_in_button.setText(t("login.sign_in"))
        self.cancel_button.setText(t("login.cancel_switch" if self._switching else "login.quit"))
        self.set_password_visible(self.password.echoMode() == QLineEdit.EchoMode.Normal)
        self.language.setToolTip(t("settings.language"))
