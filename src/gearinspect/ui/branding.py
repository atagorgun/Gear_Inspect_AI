"""Local visual identity assets (05L): logo, aircraft photographs and their attribution.

Everything is read from files inside the package; nothing is downloaded. Photographs are loaded
lazily (only when a page that shows one is first painted) and cached. Licences and authors are in
``brand_assets/ATTRIBUTION.txt``; the in-app text that the tool is independent and not an official
product lives in the translations (``brand.disclaimer``).
"""

from __future__ import annotations

from functools import lru_cache
from importlib.resources import files

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

PHOTOS = {
    "hero": "hero_tb3.jpg",  # Bayraktar TB3, Ata Barış, CC BY-SA 4.0
    "akinci": "akinci.jpg",  # Bayraktar Akıncı, CeeGee, CC BY-SA 4.0
}
# Short credit lines shown under a photograph (CC BY-SA 4.0 requires author and licence).
CREDITS = {
    "hero": "Bayraktar TB3 · Ata Barış · CC BY-SA 4.0",
    "akinci": "Bayraktar Akıncı · CeeGee · CC BY-SA 4.0",
}
LOGO = "baykar_logo.svg"


def _read(name: str) -> bytes | None:
    try:
        return files("gearinspect.ui.brand_assets").joinpath(name).read_bytes()
    except (FileNotFoundError, OSError):
        return None


def attribution_text() -> str:
    data = _read("ATTRIBUTION.txt")
    return data.decode("utf-8") if data else ""


@lru_cache(maxsize=8)
def logo_pixmap(height: int, ratio: float = 1.0) -> QPixmap:
    """The wordmark (white, for dark backgrounds) at ``height`` logical pixels; null if missing."""
    data = _read(LOGO)
    if not data:
        return QPixmap()
    renderer = QSvgRenderer(QByteArray(data))
    if not renderer.isValid():
        return QPixmap()
    size = renderer.defaultSize()
    width = max(1, round(size.width() * height / max(size.height(), 1)))
    image = QImage(QSize(round(width * ratio), round(height * ratio)), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    renderer.render(painter, QRectF(0, 0, image.width(), image.height()))
    painter.end()
    pixmap = QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


@lru_cache(maxsize=4)
def photo(name: str) -> QPixmap:
    """A bundled photograph (null pixmap when the file is missing)."""
    data = _read(PHOTOS.get(name, ""))
    pixmap = QPixmap()
    if data:
        pixmap.loadFromData(data)
    return pixmap
