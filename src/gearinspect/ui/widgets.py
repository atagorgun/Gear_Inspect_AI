"""Shared UI components of the 05L design system (no domain logic, no literal colours).

* :class:`StatTile` - a number with a caption (Home indicators); clickable.
* :class:`VerdictCard` - one verdict (device, program or human) with its scope always visible.
* :class:`StateView` - empty / unavailable / error state with what to do next.
* :class:`DetailHeader` - back button, title, subtitle and actions of a detail screen.
* :class:`ListDetail` - a list screen and a detail screen in the same page; going back keeps the
  list's search, filters, sort order, selection and scroll position (the list is not rebuilt).
* :class:`FormDialog` - an on-demand form (actions that used to sit permanently on a page).
* :func:`set_tone` / :func:`banner` - tone properties used by the style sheet.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .svg_icons import icon
from .theme import tokens


def set_tone(widget: QWidget, tone: str) -> None:
    """Set the ``tone`` property (ok / danger / warning / muted / accent) and re-apply the style."""
    if widget.property("tone") != tone:
        widget.setProperty("tone", tone)
        widget.style().unpolish(widget)
        widget.style().polish(widget)


def banner(kind: str = "warningBanner") -> QLabel:
    """A wrapped banner label; ``kind`` is warningBanner, dangerBanner or infoBanner."""
    label = QLabel()
    label.setObjectName(kind)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


def muted(text: str = "", wrap: bool = True) -> QLabel:
    label = QLabel(text)
    label.setObjectName("muted")
    label.setWordWrap(wrap)
    return label


def icon_button(name: str, tooltip: str = "", checkable: bool = False) -> QToolButton:
    """A small toolbar button with an icon and an accessible name (the tooltip text)."""
    t = tokens()
    button = QToolButton()
    button.setObjectName("iconButton")
    button.setIcon(icon(name, t.text, t.accent_hover, t.icon_size))
    button.setIconSize(QSize(t.icon_size, t.icon_size))
    button.setCheckable(checkable)
    button.setAutoRaise(True)
    button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    set_tip(button, tooltip)
    return button


def set_tip(widget: QWidget, text: str) -> None:
    widget.setToolTip(text)
    widget.setAccessibleName(text)


class ElidedLabel(QLabel):
    """One line that ends in "…" when narrower than its text; the full text is the tool tip."""

    def __init__(self, text: str = "") -> None:
        super().__init__()
        self._full = ""
        self.setMinimumWidth(60)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.set_full_text(text)

    def set_full_text(self, text: str) -> None:
        self._full = text
        self.setToolTip(text)
        self.setAccessibleName(text)
        self._elide()

    def full_text(self) -> str:
        return self._full

    def text(self) -> str:  # the full text (what is shown may be shortened with "…")
        return self._full

    def setText(self, text: str) -> None:  # noqa: N802
        self.set_full_text(text)

    def resizeEvent(self, event: Any) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._elide()

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - it shortens itself, so it never forces a width
        return QSize(60, super().minimumSizeHint().height())

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(min(self.fontMetrics().horizontalAdvance(self._full) + 4, 480), super().sizeHint().height())

    def _elide(self) -> None:
        metrics = self.fontMetrics()
        QLabel.setText(self, metrics.elidedText(self._full, Qt.TextElideMode.ElideMiddle, max(self.width(), 40)))


class StatTile(QFrame):
    """A large number and its caption. Every number comes from the caller; nothing is estimated."""

    clicked = Signal()

    def __init__(self, tone: str = "accent") -> None:
        super().__init__()
        self.setObjectName("statTile")
        set_tone(self, tone)
        self.value = QLabel("—")
        self.value.setObjectName("statValue")
        self.caption = QLabel()
        self.caption.setObjectName("statLabel")
        self.caption.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(2)
        layout.addWidget(self.value)
        layout.addWidget(self.caption)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set(self, value: str, caption: str, tone: str | None = None) -> None:
        self.value.setText(value)
        self.caption.setText(caption)
        self.setAccessibleName(f"{caption}: {value}")
        if tone:
            set_tone(self, tone)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class VerdictCard(QFrame):
    """One verdict; the scope text is always shown under it (never only in a tool tip)."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("verdictCard")
        self.title = QLabel()
        self.title.setObjectName("sectionTitle")
        self.value = QLabel("—")
        self.value.setObjectName("verdictValue")
        self.value.setWordWrap(True)
        self.value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.scope = muted()
        self.scope.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 10)
        layout.setSpacing(4)
        layout.addWidget(self.title)
        row = QHBoxLayout()
        row.addWidget(self.value)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addWidget(self.scope)
        layout.addStretch(1)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def set(self, title: str, value: str, tone: str, scope: str) -> None:
        self.title.setText(title)
        self.value.setText(value)
        set_tone(self.value, tone)
        set_tone(self, tone)
        self.scope.setText(scope)
        self.scope.setVisible(bool(scope))


class StateView(QFrame):
    """A centred message: an icon, a title, an explanation and up to a few action buttons."""

    def __init__(self, icon_name: str = "info") -> None:
        super().__init__()
        self.setObjectName("stateView")
        t = tokens()
        self.icon = QLabel()
        self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon_name = icon_name
        self.icon.setPixmap(icon(icon_name, t.text_muted, None, 40).pixmap(40, 40))
        self.title = QLabel()
        self.title.setObjectName("stateTitle")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setWordWrap(True)
        self.text = muted()
        self.text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.buttons = QHBoxLayout()
        self.buttons.addStretch(1)
        self.buttons.addStretch(1)
        inner = QVBoxLayout()
        inner.setSpacing(8)
        inner.addWidget(self.icon)
        inner.addWidget(self.title)
        inner.addWidget(self.text)
        inner.addLayout(self.buttons)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addLayout(inner, 4)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addStretch(2)

    def paintEvent(self, event: Any) -> None:  # noqa: N802
        """05L rev 2: faint blueprint texture behind empty / unavailable states (never behind data)."""
        super().paintEvent(event)
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QPainter

        from .branding import draw_blueprint

        painter = QPainter(self)
        draw_blueprint(painter, QRectF(self.rect()).adjusted(1, 1, -1, -1), tokens().texture, alpha=10, step=26)
        painter.end()

    def set_art(self, name: str, width: int = 220) -> None:
        """P5: an illustration instead of the small icon (empty and unavailable states)."""
        from .art_widgets import art_pixmap

        self.icon.setPixmap(art_pixmap(name, width))

    def set_icon(self, name: str, tone_colour: str | None = None) -> None:
        t = tokens()
        self._icon_name = name
        self.icon.setPixmap(icon(name, tone_colour or t.text_muted, None, 40).pixmap(40, 40))

    def add_button(self, button: QPushButton) -> QPushButton:
        self.buttons.insertWidget(self.buttons.count() - 1, button)  # between the two stretches
        return button

    def set(self, title: str, text: str) -> None:
        self.title.setText(title)
        self.text.setText(text)
        self.text.setVisible(bool(text))


class DetailHeader(QFrame):
    """Top of a detail screen: back to the list, title, subtitle and page actions."""

    back = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("detailHeader")
        t = tokens()
        self.back_button = QPushButton()
        self.back_button.setObjectName("flat")
        self.back_button.setIcon(icon("arrow-left", t.accent, None, t.icon_size))
        self.back_button.clicked.connect(self.back)
        self.title = ElidedLabel()
        self.title.setObjectName("detailTitle")
        self.subtitle = muted(wrap=True)
        self.subtitle.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.subtitle.setMinimumWidth(80)
        text = QVBoxLayout()
        text.setSpacing(0)
        text.addWidget(self.title)
        text.addWidget(self.subtitle)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(6)
        self.actions.setContentsMargins(0, 0, 0, 0)
        self._actions_box = QWidget()
        self._actions_box.setLayout(self.actions)
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(6, 4, 10, 4)
        self._grid.setHorizontalSpacing(8)
        self._grid.setVerticalSpacing(4)
        self._grid.addWidget(self.back_button, 0, 0, Qt.AlignmentFlag.AlignTop)
        self._grid.addLayout(text, 0, 1)
        self._grid.setColumnStretch(1, 1)
        self._wrapped = False
        self._place_actions(False)

    # The actions sit right of the title; when the header is too narrow (small screen, display
    # scaling, long translations) they move to a second row instead of pushing the window wider.
    def _place_actions(self, wrapped: bool) -> None:
        self._grid.removeWidget(self._actions_box)
        if wrapped:
            self._grid.addWidget(self._actions_box, 1, 1, 1, 2, Qt.AlignmentFlag.AlignRight)
        else:
            self._grid.addWidget(self._actions_box, 0, 2, Qt.AlignmentFlag.AlignTop)
        self._wrapped = wrapped

    def _needed_width(self) -> int:
        margins = self._grid.contentsMargins()
        return (self.back_button.sizeHint().width() + self.title.sizeHint().width()
                + self._actions_box.sizeHint().width() + 2 * self._grid.horizontalSpacing()
                + margins.left() + margins.right())

    def resizeEvent(self, event: Any) -> None:  # noqa: N802
        super().resizeEvent(event)
        wrap = self.width() < self._needed_width()
        if wrap != self._wrapped:
            self._place_actions(wrap)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        margins = self._grid.contentsMargins()
        width = max(self.back_button.sizeHint().width() + 80 + self._grid.horizontalSpacing(),
                    self._actions_box.minimumSizeHint().width()) + margins.left() + margins.right()
        return QSize(width, super().minimumSizeHint().height())

    @property
    def actions_wrapped(self) -> bool:
        return self._wrapped

    def set(self, title: str, subtitle: str = "") -> None:
        self.title.set_full_text(title)
        self.subtitle.setText(subtitle)
        self.subtitle.setVisible(bool(subtitle))


class ListDetail(QStackedWidget):
    """A list screen (index 0) and a detail screen (index 1) in one page of the main window.

    Switching never rebuilds the list, so its search text, filters, sort order, selection and
    scroll position stay as they were. ``remember`` / ``restore`` keep the scroll position of item
    views over a reload of the list contents as well.
    """

    detail_shown = Signal(bool)

    def __init__(self, list_page: QWidget, detail_page: QWidget) -> None:
        super().__init__()
        self.list_page = list_page
        self.detail_page = detail_page
        self.addWidget(list_page)
        self.addWidget(detail_page)
        self._scroll: dict[int, tuple[int, int]] = {}

    @property
    def in_detail(self) -> bool:
        return self.currentIndex() == 1

    def show_detail(self) -> None:
        if not self.in_detail:
            self.setCurrentIndex(1)
            self.detail_shown.emit(True)

    def show_list(self) -> None:
        if self.in_detail:
            self.setCurrentIndex(0)
            self.detail_shown.emit(False)

    @staticmethod
    def remember(view: QAbstractItemView) -> tuple[int, int]:
        return view.verticalScrollBar().value(), view.horizontalScrollBar().value()

    @staticmethod
    def restore(view: QAbstractItemView, state: tuple[int, int]) -> None:
        view.verticalScrollBar().setValue(state[0])
        view.horizontalScrollBar().setValue(state[1])


class FormDialog(QDialog):
    """A modal form with OK / Cancel; ``accept_check`` may refuse to close (returns False)."""

    def __init__(self, parent: QWidget | None, title: str, ok_text: str, cancel_text: str,
                 accept_check: Callable[[], bool] | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self._check = accept_check
        self.body = QVBoxLayout()
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setText(ok_text)
        ok.setObjectName("primary")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(cancel_text)
        self.buttons.accepted.connect(self._accept)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 12)
        layout.addLayout(self.body, 1)
        layout.addWidget(self.buttons)

    def _accept(self) -> None:
        if self._check is None or self._check():
            self.accept()


def localize_buttons(buttons: QDialogButtonBox, t: Any = None) -> None:
    """P5: Save, Cancel and Close in the interface language (Qt's own translation files are not shipped).

    A plain "OK" button becomes "Save": every dialog that uses it records something, and "OK" is a verdict
    in this program."""
    from gearinspect.localization import Translator

    from . import common

    translate = t or Translator(common.number_language()).t
    for role, key in ((QDialogButtonBox.StandardButton.Cancel, "common.cancel"),
                      (QDialogButtonBox.StandardButton.Close, "qt.close")):
        button = buttons.button(role)
        if button is not None:
            button.setText(translate(key))
    ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
    if ok is not None and ok.text().replace("&", "") == "OK":  # a dialog's own wording is kept
        ok.setText(translate("common.save"))


def session_label(fallback: str = "") -> QLabel:
    """Read-only name of the signed-in user, shown where a dialog records who did something.

    05L revision 2: names are no longer typed into every form; the session supplies them."""
    from gearinspect.app.session import author

    label = QLabel(author() or fallback)
    label.setObjectName("sessionUser")
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label
