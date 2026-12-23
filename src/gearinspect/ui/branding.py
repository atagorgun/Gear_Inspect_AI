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
    "hero": "kizilelma_hero.jpg",  # Bayraktar Kızılelma on TCG Anadolu, Ata Barış, CC BY-SA 4.0 (05M)
    "login": "kizilelma_login.jpg",  # Bayraktar Kızılelma at Teknofest 2023, Erişim, CC BY 4.0 (05M)
}
# Short credit lines shown under a photograph (both licences require the author and the licence).
CREDITS = {
    "hero": "Bayraktar Kızılelma · Ata Barış · CC BY-SA 4.0",
    "login": "Bayraktar Kızılelma · Erişim · CC BY 4.0",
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


def draw_cover(painter: QPainter, target: QRectF, name: str, anchor_x: float = 0.5) -> bool:
    """Draw photograph ``name`` cropped to cover ``target`` (no distortion); False when missing."""
    pixmap = photo(name)
    if pixmap.isNull() or target.width() < 1 or target.height() < 1:
        return False
    scale = max(target.width() / pixmap.width(), target.height() / pixmap.height())
    sw, sh = target.width() / scale, target.height() / scale
    sx = (pixmap.width() - sw) * min(max(anchor_x, 0.0), 1.0)
    sy = (pixmap.height() - sh) / 2
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.drawPixmap(target, pixmap, QRectF(sx, sy, sw, sh))
    painter.restore()
    return True


def draw_blueprint(painter: QPainter, rect: QRectF, colour: str, alpha: int = 18, step: int = 24,
                   phase: float = 0.0) -> None:
    """Faint engineering grid with a gear outline: background texture only, never over data.

    Drawn with QPainter (no image file). ``phase`` (0..1) slowly rotates the gear for the optional
    background animation; 0 gives the still picture."""
    import math

    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QPainterPath, QPen

    painter.save()
    painter.setClipRect(rect)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    minor = QColor(colour)
    minor.setAlpha(alpha)
    major = QColor(colour)
    major.setAlpha(min(255, alpha * 2))
    x = rect.left()
    i = 0
    while x <= rect.right():
        painter.setPen(QPen(major if i % 4 == 0 else minor, 1))
        painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
        x += step
        i += 1
    y = rect.top()
    i = 0
    while y <= rect.bottom():
        painter.setPen(QPen(major if i % 4 == 0 else minor, 1))
        painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
        y += step
        i += 1
    # gear outline (involute-like teeth, schematic only) at the bottom right
    radius = min(rect.width(), rect.height()) * 0.42
    centre = QPointF(rect.right() - radius * 0.55, rect.bottom() - radius * 0.45)
    teeth = 18
    path = QPainterPath()
    rot = phase * 2 * math.pi / teeth
    for k in range(teeth * 4 + 1):
        a = rot + k * (2 * math.pi) / (teeth * 4)
        r = radius if (k % 4) in (1, 2) else radius * 0.88
        p = QPointF(centre.x() + r * math.cos(a), centre.y() + r * math.sin(a))
        path.moveTo(p) if k == 0 else path.lineTo(p)
    path.addEllipse(centre, radius * 0.32, radius * 0.32)
    path.addEllipse(centre, radius * 0.62, radius * 0.62)
    painter.setPen(QPen(major, 1.4))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(path)
    painter.drawLine(QPointF(centre.x() - radius * 1.1, centre.y()), QPointF(centre.x() + radius * 1.1, centre.y()))
    painter.drawLine(QPointF(centre.x(), centre.y() - radius * 1.1), QPointF(centre.x(), centre.y() + radius * 1.1))
    painter.restore()
