"""Bundled Lucide SVG icons (ISC licence, see ``icons/LICENSE-lucide.txt``), coloured at render time.

Only the files in ``ui/icons`` are used; nothing is downloaded. A missing icon gives an empty
QIcon (the text label stays), never an error.
"""

from __future__ import annotations

from dataclasses import fields
from functools import lru_cache
from importlib.resources import files

from PySide6.QtCore import QByteArray, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QGuiApplication, QIcon, QIconEngine, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

ICON_NAMES = (
    "activity", "arrow-left", "circle-user", "eye", "eye-off", "log-out", "users", "book-open", "check", "chevron-left", "chevron-right", "clock", "cpu",
    "database", "drafting-compass", "expand", "external-link", "file-plus", "file-text", "file-up",
    "folder-open", "funnel", "hard-drive", "house", "info", "languages", "list", "loader", "maximize-2",
    "message-square-text", "package", "panel-left-close", "panel-left-open",
    "panel-right-close", "panel-right-open", "play", "refresh-cw", "scan-text", "search",
    "send-horizontal", "settings", "shield-alert", "sliders-horizontal", "triangle-alert", "upload", "wifi-off",
    "zoom-in", "zoom-out",
)


@lru_cache(maxsize=64)
def svg_source(name: str) -> bytes | None:
    try:
        return files("gearinspect.ui.icons").joinpath(f"{name}.svg").read_bytes()
    except (FileNotFoundError, OSError):
        return None


def _pixmap(name: str, color: str, size: int) -> QPixmap | None:
    data = svg_source(name)
    if data is None:
        return None
    renderer = QSvgRenderer(QByteArray(data.replace(b"currentColor", color.encode("ascii"))))
    if not renderer.isValid():
        return None
    app = QGuiApplication.instance()
    ratio = app.devicePixelRatio() if isinstance(app, QGuiApplication) else 1.0
    pixmap = QPixmap(QSize(round(size * ratio), round(size * ratio)))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()
    return pixmap


def _role(color: str) -> str | None:
    """Theme token whose value (in any theme) is ``color``; such icons follow theme switches."""
    from .theme import THEMES

    if any(getattr(t, f) == color for t in THEMES.values() for f in _FIXED if f != "name"):
        return None  # white on accent / navy fills stays white in every theme
    for t in THEMES.values():
        for f in fields(t):
            if f.name not in _FIXED and getattr(t, f.name) == color:
                return f.name
    return None


_FIXED = frozenset({"name", "on_accent", "sidebar_text", "sidebar_muted"})


@lru_cache(maxsize=512)
def _cached_pixmap(name: str, color: str, size: int, ratio: float) -> QPixmap | None:
    del ratio  # part of the cache key only
    return _pixmap(name, color, size)


class _ThemedEngine(QIconEngine):
    """Renders an SVG in the colour of a theme token at paint time (05L rev 2: no restart needed)."""

    def __init__(self, name: str, role: str | None, color: str, checked_role: str | None,
                 checked_color: str | None, size: int) -> None:
        super().__init__()
        self._args = (name, role, color, checked_role, checked_color, size)

    def _colour(self, mode: QIcon.Mode, state: QIcon.State) -> str:
        from .theme import tokens

        name, role, color, checked_role, checked_color, size = self._args
        t = tokens()
        if mode == QIcon.Mode.Disabled:
            return t.disabled_text
        if state == QIcon.State.On and checked_color:
            return getattr(t, checked_role) if checked_role else checked_color
        return getattr(t, role) if role else color

    def pixmap(self, size: QSize, mode: QIcon.Mode, state: QIcon.State) -> QPixmap:  # noqa: D401
        app = QGuiApplication.instance()
        ratio = app.devicePixelRatio() if isinstance(app, QGuiApplication) else 1.0
        side = max(1, min(size.width(), size.height()))
        pm = _cached_pixmap(self._args[0], self._colour(mode, state), side, ratio)
        return QPixmap(pm) if pm is not None else QPixmap()

    def paint(self, painter: QPainter, rect: QRect, mode: QIcon.Mode, state: QIcon.State) -> None:
        pm = self.pixmap(rect.size(), mode, state)
        if not pm.isNull():
            painter.drawPixmap(rect, pm)

    def actualSize(self, size: QSize, mode: QIcon.Mode, state: QIcon.State) -> QSize:  # noqa: N802
        return size

    def clone(self) -> QIconEngine:
        return _ThemedEngine(*self._args)


@lru_cache(maxsize=256)
def icon(name: str, color: str, checked_color: str | None = None, size: int = 18) -> QIcon:
    """Icon in ``color``; ``checked_color`` is used for the checked (On) state of buttons.

    A colour that is a theme token (e.g. ``tokens().text``) follows later theme switches."""
    if svg_source(name) is None:
        return QIcon()
    role = _role(color)
    checked_role = _role(checked_color) if checked_color else None
    return QIcon(_ThemedEngine(name, role, color, checked_role, checked_color, size))
