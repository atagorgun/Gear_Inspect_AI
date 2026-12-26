"""P5: two small painted charts of one analysis. They only draw numbers the program computed.

Usage is information about closeness to a limit, not an acceptance criterion; the captions say so in
their tooltips. Colours: a value outside its limit is red, everything else the accent colour, so a
chart never suggests an extra acceptance level.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from .common import percent
from .theme import tokens

ROW = 22


@dataclass(frozen=True, slots=True)
class Bar:
    label: str
    percent: int
    colour: str  # "accent" | "danger" | "left" | "right"


class BarChart(QWidget):
    """Horizontal bars with a label, a value and a mark at 100 % of the tolerance."""

    def __init__(self) -> None:
        super().__init__()
        self.bars: list[Bar] = []
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_bars(self, bars: list[Bar]) -> None:
        self.bars = bars
        self.setFixedHeight(max(1, len(bars)) * ROW + 6)
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(360, max(1, len(self.bars)) * ROW + 6)

    def paintEvent(self, _event) -> None:  # type: ignore[no-untyped-def]  # noqa: N802
        t = tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        metrics = painter.fontMetrics()
        label_width = min(self.width() // 2, max((metrics.horizontalAdvance(b.label) for b in self.bars),
                                                 default=0) + 10)
        value_width = metrics.horizontalAdvance("%000") + 10
        span = max(20, self.width() - label_width - value_width)
        top = max(100, max((b.percent for b in self.bars), default=100))
        limit_x = label_width + span * 100 / top
        colours = {"accent": t.accent, "danger": t.danger_text, "left": t.chart_left, "right": t.chart_right}
        for i, bar in enumerate(self.bars):
            y = 3 + i * ROW
            painter.setPen(QColor(t.text))
            painter.drawText(QRectF(0, y, label_width - 6, ROW),
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                             metrics.elidedText(bar.label, Qt.TextElideMode.ElideRight, label_width - 6))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(t.surface_alt))
            painter.drawRoundedRect(QRectF(label_width, y + 5, span, ROW - 10), 4, 4)
            painter.setBrush(QColor(colours.get(bar.colour, t.accent)))
            painter.drawRoundedRect(QRectF(label_width, y + 5, max(2.0, span * bar.percent / top), ROW - 10), 4, 4)
            painter.setPen(QColor(t.text))
            painter.drawText(QRectF(label_width + span + 6, y, value_width, ROW),
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, percent(bar.percent))
        if self.bars:
            painter.setPen(QColor(t.danger_text))
            painter.drawLine(int(limit_x), 2, int(limit_x), self.height() - 3)
        painter.end()
