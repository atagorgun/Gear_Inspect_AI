"""Document viewer (05L): stored source PDFs rendered with pypdfium2 (already a dependency).

* mouse wheel zooms around the cursor; dragging with the mouse pans; fit width / fit page;
* page navigation; the evidence region of a selected value is outlined and centred;
* the same view opens in a separate, maximisable window.

Pages are rendered on demand at a resolution that follows the zoom (debounced) and the last few
renders are cached, so opening an analysis does not render anything until the viewer is shown.
Nothing here changes stored data.
"""

from __future__ import annotations

import logging
from collections import OrderedDict
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap, QWheelEvent
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from gearinspect.localization import Translator

from .widgets import StateView, icon_button, set_tip

_log = logging.getLogger(__name__)

PageRenderer = Callable[[str, int, float], "bytes | None"]  # (document id, page, scale) -> PNG
PageCounter = Callable[[str], "int | None"]

BASE_SCALE = 2.0  # render scale at zoom 1 (144 dpi)
MAX_SCALE = 6.0
MIN_ZOOM, MAX_ZOOM = 0.1, 8.0
CACHE_SIZE = 6
HIGHLIGHT = QColor(220, 0, 0)
# 04F: where the values of a run were read, by reading state (outline only; the page is unchanged)
REGION_COLOURS = {"read": QColor(22, 140, 60), "pending": QColor(214, 140, 0), "unread": QColor(200, 30, 30)}


class _View(QGraphicsView):
    zoomed = Signal()

    def __init__(self, scene: QGraphicsScene) -> None:
        super().__init__(scene)
        self.setObjectName("pdfView")
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(160, 120)

    @property
    def zoom(self) -> float:
        return self.transform().m11()

    def set_zoom(self, zoom: float) -> None:
        zoom = min(max(zoom, MIN_ZOOM), MAX_ZOOM)
        factor = zoom / self.zoom
        if abs(factor - 1) > 1e-6:
            self.scale(factor, factor)
            self.zoomed.emit()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        steps = event.angleDelta().y() / 120
        if steps:
            self.set_zoom(self.zoom * (1.15 ** steps))
            event.accept()
        else:
            super().wheelEvent(event)


class PdfViewer(QWidget):
    """Shows one page of a stored document; ``show_evidence`` jumps to a page and outlines a region."""

    open_window_requested = Signal()
    page_changed = Signal(int)

    def __init__(self, tr: Translator, render: PageRenderer, count: PageCounter, *,
                 window_button: bool = True) -> None:
        super().__init__()
        self._tr = tr
        self._render_fn = render
        self._count_fn = count
        self._doc: str | None = None
        self._pages = 0
        self._page = 0
        self._bbox: dict[str, Any] | None = None
        self._rotation = 0
        self._scale = 0.0
        self._cache: OrderedDict[tuple[str, int, float], QPixmap | None] = OrderedDict()
        self._empty_key = "viewer.no_document"
        self._needs_fit = False
        self.scene = QGraphicsScene(self)
        self.page_item = QGraphicsPixmapItem()
        self.page_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self.scene.addItem(self.page_item)
        self.highlight_item: QGraphicsRectItem | None = None
        self._regions: list[tuple[int, dict[str, Any], str]] = []  # (page, bbox, kind) of a run's values
        self._region_items: list[QGraphicsRectItem] = []
        self._regions_doc: str | None = None
        self.view = _View(self.scene)
        self.view.zoomed.connect(self._schedule_rerender)
        self._rerender = QTimer(self)
        self._rerender.setSingleShot(True)
        self._rerender.setInterval(180)
        self._rerender.timeout.connect(self._render_current)
        # toolbar
        self.prev_button = icon_button("chevron-left")
        self.prev_button.clicked.connect(lambda: self.go_to_page(self._page - 1))
        self.next_button = icon_button("chevron-right")
        self.next_button.clicked.connect(lambda: self.go_to_page(self._page + 1))
        self.page_label = QLabel()
        self.zoom_out = icon_button("zoom-out")
        self.zoom_out.clicked.connect(lambda: self.view.set_zoom(self.view.zoom / 1.25))
        self.zoom_in = icon_button("zoom-in")
        self.zoom_in.clicked.connect(lambda: self.view.set_zoom(self.view.zoom * 1.25))
        self.zoom_label = QLabel()
        self.zoom_label.setMinimumWidth(40)
        self.fit_width_button = icon_button("expand")
        self.fit_width_button.clicked.connect(self.fit_width)
        self.fit_page_button = icon_button("maximize-2")
        self.fit_page_button.clicked.connect(self.fit_page)
        self.regions_button = icon_button("scan-text", checkable=True)
        self.regions_button.setChecked(True)
        self.regions_button.toggled.connect(lambda _on: self._draw_regions())
        self.regions_button.setVisible(False)
        self.window_button = icon_button("external-link")
        self.window_button.clicked.connect(self.open_window_requested)
        self.window_button.setVisible(window_button)
        self.view.zoomed.connect(self._render_zoom_label)
        bar = QFrame()
        bar.setObjectName("viewerBar")
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(4, 2, 4, 2)
        bar_layout.setSpacing(2)
        for w in (self.prev_button, self.page_label, self.next_button):
            bar_layout.addWidget(w)
        bar_layout.addStretch(1)
        for w in (self.regions_button, self.zoom_out, self.zoom_label, self.zoom_in, self.fit_width_button,
                  self.fit_page_button, self.window_button):
            bar_layout.addWidget(w)
        self.empty = StateView("file-text")
        self.empty.set_art("drawing", 160)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.empty)
        self.stack.addWidget(self.view)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(bar)
        layout.addWidget(self.stack, 1)
        self.retranslate()

    # -- state ---------------------------------------------------------------------------------
    @property
    def document_id(self) -> str | None:
        return self._doc

    @property
    def page(self) -> int:
        return self._page

    @property
    def page_count(self) -> int:
        return self._pages

    @property
    def zoom(self) -> float:
        return self.view.zoom

    def state(self) -> tuple[str | None, int, dict[str, Any] | None, int]:
        return self._doc, self._page, self._bbox, self._rotation

    def clear(self, key: str = "viewer.no_document") -> None:
        self._doc, self._pages, self._page, self._bbox = None, 0, 0, None
        self._empty_key = key
        self.page_item.setPixmap(QPixmap())
        self._set_highlight(None)
        self.stack.setCurrentWidget(self.empty)
        self.retranslate()

    def show_document(self, document_id: str | None, page: int = 0) -> bool:
        return self.show_evidence(document_id, page, None)

    def show_evidence(self, document_id: str | None, page: int, bbox: dict[str, Any] | None,
                      rotation: int = 0) -> bool:
        """Show ``page`` of the document and outline ``bbox`` (PDF points); False if not stored."""
        if not document_id:
            self.clear()
            return False
        if document_id != self._doc:
            try:
                pages = self._count_fn(document_id)
            except Exception:  # rendering is optional; evidence text stays visible
                _log.exception("page count failed")
                pages = None
            if not pages:
                self.clear("viewer.not_stored")
                return False
            first = self._doc is None
            self._doc, self._pages = document_id, pages
            if first:
                self._scale = 0.0
        self._page = min(max(page, 0), self._pages - 1)
        self._bbox = bbox if rotation == 0 else None  # outlines on unrotated pages only
        self._rotation = rotation
        if not self._render_current(force=True):
            self.clear("viewer.render_failed")
            return False
        self.stack.setCurrentWidget(self.view)
        self._draw_regions()
        self._set_highlight(self._bbox)
        self._needs_fit = not self.isVisible()
        if self._bbox is not None:
            self.focus_highlight()
        elif self.view.zoom == 1.0:
            self.fit_width()
        self.retranslate()
        self.page_changed.emit(self._page)
        return True

    def go_to_page(self, page: int) -> None:
        if self._doc is None or not 0 <= page < self._pages or page == self._page:
            return
        bbox = None
        self._page = page
        self._bbox = bbox
        self._render_current(force=True)
        self._draw_regions()
        self._set_highlight(None)
        self.view.centerOn(self.page_item.sceneBoundingRect().center().x(), 0)
        self.retranslate()
        self.page_changed.emit(page)

    # -- zoom -------------------------------------------------------------------------------------
    def fit_width(self) -> None:
        rect = self.page_item.sceneBoundingRect()
        if rect.width() <= 0:
            return
        available = max(self.view.viewport().width() - 8, 50)
        self.view.set_zoom(available / rect.width())
        self.view.centerOn(rect.center().x(), rect.top())

    def fit_page(self) -> None:
        rect = self.page_item.sceneBoundingRect()
        if rect.width() <= 0:
            return
        self.view.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)
        self.view.zoomed.emit()

    def focus_highlight(self) -> None:
        """Zoom so the outlined region and its neighbourhood are readable, then centre on it."""
        if self.highlight_item is None:
            return
        region = self.highlight_item.sceneBoundingRect()
        page = self.page_item.sceneBoundingRect()
        width = min(page.width(), max(region.width() * 3, 360.0))  # about a table row with its label
        available = max(self.view.viewport().width() - 8, 50)
        self.view.set_zoom(available / width)
        self.view.centerOn(region.center())

    # -- rendering --------------------------------------------------------------------------------
    def _schedule_rerender(self) -> None:
        wanted = self._wanted_scale()
        if self._doc is not None and abs(wanted - self._scale) > 0.25:
            self._rerender.start()

    def _wanted_scale(self) -> float:
        ratio = self.devicePixelRatioF() or 1.0
        return round(min(max(self.view.zoom * ratio, BASE_SCALE), MAX_SCALE) * 2) / 2

    def _pixmap(self, doc: str, page: int, scale: float) -> QPixmap | None:
        key = (doc, page, scale)
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        try:
            png = self._render_fn(doc, page, scale)
        except Exception:
            _log.exception("page render failed")
            png = None
        pixmap: QPixmap | None = None
        if png:
            pixmap = QPixmap()
            if not pixmap.loadFromData(png, "PNG"):
                pixmap = None
        self._cache[key] = pixmap
        while len(self._cache) > CACHE_SIZE:
            self._cache.popitem(last=False)
        return pixmap

    def _render_current(self, force: bool = False) -> bool:
        if self._doc is None:
            return False
        scale = self._wanted_scale() if self._scale or not force else BASE_SCALE
        if not force and scale == self._scale:
            return True
        pixmap = self._pixmap(self._doc, self._page, scale)
        if pixmap is None:
            return False
        self._scale = scale
        self.page_item.setPixmap(pixmap)
        self.page_item.setScale(1 / scale)  # scene units are PDF points
        self.scene.setSceneRect(self.page_item.sceneBoundingRect().adjusted(-20, -20, 20, 20))
        return True

    def _set_highlight(self, bbox: dict[str, Any] | None) -> None:
        if self.highlight_item is not None:
            self.scene.removeItem(self.highlight_item)
            self.highlight_item = None
        if not bbox:
            return
        x0, y0, x1, y1 = (float(bbox[k]) for k in ("x0", "y0", "x1", "y1"))
        item = QGraphicsRectItem(QRectF(x0 - 2, y0 - 2, (x1 - x0) + 4, (y1 - y0) + 4))
        pen = QPen(HIGHLIGHT, 2)
        pen.setCosmetic(True)
        item.setPen(pen)
        fill = QColor(HIGHLIGHT)
        fill.setAlpha(28)
        item.setBrush(fill)
        self.scene.addItem(item)
        self.highlight_item = item

    def set_regions(self, document_id: str | None, regions: list[tuple[int, dict[str, Any], str]]) -> None:
        """Outline where the values of a run were read: kind "read", "pending" (read, not yet
        verified) or "unread" (expected but not read). Shown on the current page; a toolbar
        button hides them. Empty list: no outlines and no button."""
        self._regions_doc = document_id  # outlines only on this document (not on a drawing shown later)
        self._regions = [r for r in regions if r[1] and r[2] in REGION_COLOURS]
        self.regions_button.setVisible(bool(self._regions))
        self._draw_regions()

    def region_count(self) -> int:
        """Outlines drawn on the current page (for tests)."""
        return len(self._region_items)

    def _draw_regions(self) -> None:
        for item in self._region_items:
            self.scene.removeItem(item)
        self._region_items = []
        if (self._doc is None or self._doc != self._regions_doc or self._rotation
                or not self.regions_button.isChecked()):
            return
        for page, bbox, kind in self._regions:
            if page != self._page:
                continue
            x0, y0, x1, y1 = (float(bbox[k]) for k in ("x0", "y0", "x1", "y1"))
            item = QGraphicsRectItem(QRectF(x0 - 1, y0 - 1, (x1 - x0) + 2, (y1 - y0) + 2))
            pen = QPen(REGION_COLOURS[kind], 1.5, Qt.PenStyle.DashLine if kind == "unread" else Qt.PenStyle.SolidLine)
            pen.setCosmetic(True)
            item.setPen(pen)
            if kind == "unread":
                fill = QColor(REGION_COLOURS[kind])
                fill.setAlpha(40)
                item.setBrush(fill)
            self.scene.addItem(item)
            self._region_items.append(item)

    def snapshot(self, width: int = 600) -> QImage:
        """The page as shown (with the outline), for tests and quick checks."""
        rect = self.page_item.sceneBoundingRect()
        height = max(1, round(width * rect.height() / max(rect.width(), 1)))
        image = QImage(QSize(width, height), QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.white)
        painter = QPainter(image)
        self.scene.render(painter, QRectF(0, 0, width, height), rect)
        painter.end()
        return image

    def showEvent(self, event: Any) -> None:  # noqa: N802
        super().showEvent(event)
        # the evidence was chosen while the viewer was hidden: its viewport size is known only now
        if self._doc is not None and self._needs_fit:
            self._needs_fit = False
            QTimer.singleShot(0, self.focus_highlight if self.highlight_item is not None else self.fit_width)

    # -- text --------------------------------------------------------------------------------------
    def _render_zoom_label(self) -> None:
        self.zoom_label.setText(f"{round(self.view.zoom * 100)} %")

    def retranslate(self) -> None:
        t = self._tr.t
        self.page_label.setText(t("viewer.page", page=self._page + 1, pages=self._pages) if self._pages else "—")
        self.prev_button.setEnabled(self._page > 0)
        self.next_button.setEnabled(self._page < self._pages - 1)
        for button, key in ((self.prev_button, "viewer.prev"), (self.next_button, "viewer.next"),
                            (self.zoom_out, "viewer.zoom_out"), (self.zoom_in, "viewer.zoom_in"),
                            (self.fit_width_button, "viewer.fit_width"), (self.fit_page_button, "viewer.fit_page"),
                            (self.window_button, "viewer.open_window"), (self.regions_button, "viewer.regions")):
            set_tip(button, t(key))
        for button in (self.zoom_out, self.zoom_in, self.fit_width_button, self.fit_page_button, self.window_button):
            button.setEnabled(self._doc is not None)
        self.empty.set(t(self._empty_key), t("viewer.hint") if self._empty_key == "viewer.no_document" else "")
        self._render_zoom_label()


class ViewerWindow(QDialog):
    """A separate, resizable and maximisable window with its own viewer on the same document."""

    def __init__(self, tr: Translator, render: PageRenderer, count: PageCounter, title: str,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.WindowMinMaxButtonsHint
                            | Qt.WindowType.WindowCloseButtonHint)
        self.setWindowTitle(title)
        self.viewer = PdfViewer(tr, render, count, window_button=False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.viewer)
        self.resize(1000, 760)

    def follow(self, source: PdfViewer) -> None:
        doc, page, bbox, rotation = source.state()
        if doc is None:
            self.viewer.clear()
        else:
            self.viewer.show_evidence(doc, page, bbox, rotation)


def open_viewer_window(owner: QWidget, tr: Translator, source: PdfViewer, render: PageRenderer,
                       count: PageCounter, title: str, existing: ViewerWindow | None) -> ViewerWindow:
    """Open (or raise) the separate window showing what ``source`` shows."""
    window = existing if existing is not None else ViewerWindow(tr, render, count, title, owner.window())
    window.setWindowTitle(title)
    window.show()
    window.raise_()
    window.activateWindow()
    window.follow(source)
    return window
