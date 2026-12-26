"""Application shell widgets (05A): grouped collapsible sidebar and header bar.

The sidebar keeps the small list-like interface the rest of the UI and the tests use
(``count``, ``item(i).text()``, ``setCurrentRow``, ``currentRowChanged``); row ``i`` is page ``i``
of the stack. Only pages that exist are listed: no placeholder entries.
"""

from __future__ import annotations

from dataclasses import dataclass

from typing import Any

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QAction, QKeyEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .branding import logo_pixmap
from .art_widgets import ASPECT, art_pixmap
from .svg_icons import icon
from .theme import tokens as theme_tokens
from .theme import Tokens


ART_WIDTH = 62


@dataclass(frozen=True)
class NavEntry:
    key: str  # translation key of the label
    icon: str  # bundled icon name
    group: str | None  # translation key of the group heading, None = no heading


class Sidebar(QFrame):
    currentRowChanged = Signal(int)  # noqa: N815 - mirrors QListWidget
    collapsedChanged = Signal(bool)  # noqa: N815

    def __init__(self, entries: tuple[NavEntry, ...], tokens: Tokens) -> None:
        super().__init__()
        self.setObjectName("sidebar")
        self._tokens = tokens
        self._entries = entries
        self._collapsed = False
        self._current = -1
        # 05L: corporate wordmark (local file) above the product name; see branding.py.
        self.logo = QLabel()
        self.logo.setObjectName("navLogo")
        self.logo.setContentsMargins(tokens.spacing + 8, 0, 0, 0)
        logo = logo_pixmap(20, 2.0)
        if not logo.isNull():
            self.logo.setPixmap(logo)
        self.brand = QLabel("GearInspect AI")
        self.brand.setObjectName("navBrand")
        self.product = QLabel()
        self.product.setObjectName("navProduct")
        self.product.setWordWrap(True)
        self.rule = QFrame()
        self.rule.setObjectName("navRule")
        self.rule.setFixedHeight(2)
        self.toggle = QToolButton()
        self.toggle.setObjectName("navToggle")
        self.toggle.setIconSize(QSize(tokens.icon_size, tokens.icon_size))
        self.toggle.clicked.connect(lambda: self.set_collapsed(not self._collapsed))
        top = QHBoxLayout()
        top.setContentsMargins(0, 12, 6, 4)
        top.addWidget(self.logo, 1)
        top.addWidget(self.toggle, 0, Qt.AlignmentFlag.AlignTop)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 8)
        layout.setSpacing(0)
        layout.addLayout(top)
        layout.addSpacing(6)
        layout.addWidget(self.brand)
        layout.addWidget(self.product)
        rule_row = QHBoxLayout()
        rule_row.setContentsMargins(tokens.spacing + 8, 0, tokens.spacing + 8, 6)
        rule_row.addWidget(self.rule)
        layout.addLayout(rule_row)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self.buttons: list[QToolButton] = []
        self.group_labels: dict[str, QLabel] = {}
        last_group: str | None = None
        for row, entry in enumerate(entries):
            if entry.key == "nav.settings":
                layout.addStretch(1)
            if entry.group and entry.group != last_group:
                label = QLabel()
                label.setObjectName("navGroup")
                self.group_labels[entry.group] = label
                layout.addWidget(label)
            last_group = entry.group
            button = QToolButton()
            button.setObjectName("navButton")
            button.setCheckable(True)
            button.setAutoRaise(True)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.setIcon(icon(entry.icon, tokens.sidebar_text, "#ffffff", tokens.icon_size))
            button.setIconSize(QSize(tokens.icon_size, tokens.icon_size))
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            button.clicked.connect(lambda _checked=False, r=row: self.setCurrentRow(r))
            self._group.addButton(button, row)
            self.buttons.append(button)
            layout.addWidget(button)
        self._apply_collapsed()

    # -- list-like interface -------------------------------------------------------
    def count(self) -> int:
        return len(self.buttons)

    def item(self, row: int) -> QToolButton:
        return self.buttons[row]

    def currentRow(self) -> int:  # noqa: N802
        return self._current

    def setCurrentRow(self, row: int) -> None:  # noqa: N802
        if not 0 <= row < len(self.buttons):
            return
        self.buttons[row].setChecked(True)
        if row != self._current:
            self._current = row
            self.currentRowChanged.emit(row)

    def set_texts(self, texts: list[str], groups: dict[str, str], toggle_tip: str, product: str = "") -> None:
        self.product.setText(product)
        for button, text in zip(self.buttons, texts, strict=True):
            button.setText(text)
            button.setToolTip(text)
            button.setAccessibleName(text)
        for key, label in self.group_labels.items():
            label.setText(groups.get(key, key))
        self.toggle.setToolTip(toggle_tip)
        self.toggle.setAccessibleName(toggle_tip)

    # -- collapse --------------------------------------------------------------------
    @property
    def collapsed(self) -> bool:
        return self._collapsed

    def set_collapsed(self, collapsed: bool) -> None:
        if collapsed != self._collapsed:
            self._collapsed = collapsed
            self._apply_collapsed()
            self.collapsedChanged.emit(collapsed)

    def _apply_collapsed(self) -> None:
        t = self._tokens
        self.setFixedWidth(t.nav_width_collapsed if self._collapsed else t.nav_width)
        for w in (self.brand, self.product, self.logo, self.rule):
            w.setVisible(not self._collapsed)
        for label in self.group_labels.values():
            label.setVisible(not self._collapsed)
        style = (Qt.ToolButtonStyle.ToolButtonIconOnly if self._collapsed
                 else Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        for button in self.buttons:
            button.setToolButtonStyle(style)
        name = "panel-left-open" if self._collapsed else "panel-left-close"
        self.toggle.setIcon(icon(name, t.sidebar_text, None, t.icon_size))

    # -- keyboard: arrows move between entries -------------------------------------------
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            step = 1 if event.key() == Qt.Key.Key_Down else -1
            focused = next((i for i, b in enumerate(self.buttons) if b.hasFocus()), self._current)
            target = max(0, min(len(self.buttons) - 1, focused + step))
            self.buttons[target].setFocus()
            self.setCurrentRow(target)
            return
        super().keyPressEvent(event)


class HeaderBar(QFrame):
    """Page title and the current job; clicking the job opens the New analysis page."""

    job_clicked = Signal()

    def __init__(self, tokens: Tokens) -> None:
        super().__init__()
        self.setObjectName("headerBar")
        self.title = QLabel()
        self.title.setObjectName("pageTitle")
        self.title.setMinimumWidth(120)  # a long page name with wide fonts never widens the window
        self._art: str | None = None  # P5: a small illustration of the page, painted beside the title
        self.job = QToolButton()
        self.job.setObjectName("jobStatus")
        self.job.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.job.setIconSize(QSize(tokens.icon_size - 2, tokens.icon_size - 2))
        self.job.clicked.connect(self.job_clicked)
        self._tokens = tokens
        # 05L rev 2: the signed-in user (self-reported name, not an account) and its menu
        self.user = QToolButton()
        self.user.setObjectName("userButton")
        self.user.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.user.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.user.setIcon(icon("circle-user", tokens.text, None, tokens.icon_size))
        self.user.setIconSize(QSize(tokens.icon_size, tokens.icon_size))
        self.user_menu = QMenu(self.user)
        self.switch_action = QAction(icon("users", tokens.text, None, tokens.icon_size), "", self.user_menu)
        self.sign_out_action = QAction(icon("log-out", tokens.text, None, tokens.icon_size), "", self.user_menu)
        self.user_menu.addAction(self.switch_action)
        self.user_menu.addAction(self.sign_out_action)
        self.user.setMenu(self.user_menu)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 2, 12, 2)
        layout.addWidget(self.title, 1)
        layout.addWidget(self.job)
        layout.addSpacing(8)
        layout.addWidget(self.user)

    def set_art(self, name: str | None) -> None:
        self._art = name
        self.update()

    def art_position(self) -> int | None:
        """Where the illustration fits between the title and the job button; None when there is no room,
        so it never widens the window."""
        x = self.title.x() + self.title.sizeHint().width() + 14
        return x if self._art and x + ART_WIDTH + 8 <= self.job.x() else None

    def paintEvent(self, event: Any) -> None:  # noqa: N802
        """05L rev 2: corporate rule under the page title (navy → accent, short red segment)."""
        super().paintEvent(event)
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QLinearGradient, QPainter

        t = theme_tokens()
        painter = QPainter(self)
        rect = QRectF(self.rect())
        line = QRectF(rect.left(), rect.bottom() - 2, rect.width(), 2)
        gradient = QLinearGradient(line.left(), 0, line.right(), 0)
        gradient.setColorAt(0.0, QColor(t.navy))
        gradient.setColorAt(0.6, QColor(t.accent_fill))
        end = QColor(t.accent_fill)
        end.setAlpha(0)
        gradient.setColorAt(1.0, end)
        painter.fillRect(line, gradient)
        painter.fillRect(QRectF(line.left(), line.top(), 56, 2), QColor(t.brand_red))
        x = self.art_position()
        if x is not None and self._art:
            height = round(ART_WIDTH / ASPECT)
            painter.drawPixmap(x, (self.height() - height) // 2, art_pixmap(self._art, ART_WIDTH))
        painter.end()

    def set_job(self, text: str, running: bool, tooltip: str) -> None:
        self.job.setText(text)
        self.job.setToolTip(tooltip)
        self.job.setProperty("running", "true" if running else "false")
        self.job.setIcon(icon("loader" if running else "clock", self._tokens.accent if running
                              else self._tokens.text_muted, None, self._tokens.icon_size - 2))
        self.job.style().unpolish(self.job)
        self.job.style().polish(self.job)


def card(title: QLabel | None = None) -> tuple[QFrame, QVBoxLayout]:
    """A bordered panel; returns the frame and its layout."""
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(12, 10, 12, 12)
    if title is not None:
        title.setObjectName("cardTitle")
        layout.addWidget(title)
    return frame, layout


def status_label(name: str | None = None) -> QLabel:
    label = QLabel()
    if name:
        label.setObjectName(name)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
    return label


def spacer() -> QWidget:
    w = QWidget()
    w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    return w
