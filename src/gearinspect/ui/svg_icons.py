"""Bundled Lucide SVG icons (ISC licence, see ``icons/LICENSE-lucide.txt``), coloured at render time.

Only the files in ``ui/icons`` are used; nothing is downloaded. A missing icon gives an empty
QIcon (the text label stays), never an error.
"""

from __future__ import annotations

from functools import lru_cache
from importlib.resources import files

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

ICON_NAMES = (
    "activity", "arrow-left", "book-open", "check", "chevron-left", "chevron-right", "circle-check", "clock", "cpu",
    "database", "drafting-compass", "expand", "external-link", "file-plus", "file-text", "file-up",
    "folder-open", "funnel", "hard-drive", "house", "info", "languages", "list", "loader", "maximize-2",
    "message-square-text", "octagon-alert", "package", "panel-left-close", "panel-left-open",
    "panel-right-close", "panel-right-open", "plane", "play", "refresh-cw", "scan-text", "search",
    "send-horizontal", "settings", "shield-alert", "sliders-horizontal", "triangle-alert", "upload", "wifi-off",
    "x", "zoom-in", "zoom-out",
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


@lru_cache(maxsize=128)
def icon(name: str, color: str, checked_color: str | None = None, size: int = 18) -> QIcon:
    """Icon in ``color``; ``checked_color`` is used for the checked (On) state of buttons."""
    result = QIcon()
    normal = _pixmap(name, color, size)
    if normal is None:
        return result
    result.addPixmap(normal, QIcon.Mode.Normal, QIcon.State.Off)
    if checked_color:
        checked = _pixmap(name, checked_color, size)
        if checked is not None:
            result.addPixmap(checked, QIcon.Mode.Normal, QIcon.State.On)
    return result
