"""P5: the project's own line illustrations in the interface (page header, empty lists and states).

They decorate only places without data: a page title, an empty list, an unavailable state. Never
behind or beside measurement values.
"""

from __future__ import annotations

from functools import lru_cache
from importlib.resources import files

from PySide6.QtCore import QByteArray, QEvent, QObject, QRectF, QSize, Qt
from PySide6.QtGui import QGuiApplication, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QAbstractItemView, QLabel, QVBoxLayout, QWidget
from shiboken6 import isValid

ASPECT = 240 / 150


@lru_cache(maxsize=16)
def _source(name: str) -> bytes:
    return files("gearinspect.ui.art").joinpath(f"{name}.svg").read_bytes()


def art_pixmap(name: str, width: int) -> QPixmap:
    """The illustration ``name`` at ``width`` logical pixels, sharp on scaled Windows screens."""
    height = round(width / ASPECT)
    app = QGuiApplication.instance()
    ratio = app.devicePixelRatio() if isinstance(app, QGuiApplication) else 1.0
    pixmap = QPixmap(QSize(round(width * ratio), round(height * ratio)))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(_source(name))).render(painter, QRectF(0, 0, width, height))
    painter.end()
    return pixmap


def art_label(name: str, width: int) -> QLabel:
    label = QLabel()
    label.setPixmap(art_pixmap(name, width))
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return label


class EmptyOverlay(QObject):
    """An illustration and one short line in the middle of a table or list while it has no rows."""

    def __init__(self, view: QAbstractItemView, art: str, width: int = 200) -> None:
        super().__init__(view)
        self._view = view
        self.widget = QWidget(view.viewport())
        self.widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.text = QLabel()
        self.text.setObjectName("muted")
        self.text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout = QVBoxLayout(self.widget)
        layout.addStretch(1)
        layout.addWidget(art_label(art, width))
        layout.addWidget(self.text)
        layout.addStretch(1)
        view.viewport().installEventFilter(self)
        model = view.model()
        for signal in (model.rowsInserted, model.rowsRemoved, model.modelReset):
            signal.connect(self.update)
        self.update()

    def set_text(self, text: str) -> None:
        self.text.setText(text)

    def update(self, *_args: object) -> None:
        if not isValid(self._view) or not isValid(self.widget):
            return  # the table is being destroyed
        self.widget.setGeometry(self._view.viewport().rect())
        self.widget.setVisible(self._view.model().rowCount() == 0 and self._view.viewport().height() > 150)

    def eventFilter(self, _watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self.update()
        return False
