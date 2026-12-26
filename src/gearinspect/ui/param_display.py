"""Parameter display on screens (Task 05N): one symbol and name, the same everywhere.

The item's text stays plain ("fHα — Profil eğim sapması", for sorting, copying and screen readers).
``SymbolDelegate`` draws the same text with real subscripts. The tooltip gives the description, the
group, the standard named on the report sheet and the symbol the device printed. The catalogue id is
only in the tooltip, for tracing.
"""

from __future__ import annotations

from html import escape
from typing import Any

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QSize, Qt
from PySide6.QtGui import QAbstractTextDocumentLayout, QPainter, QPalette, QTextDocument
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem, QTableWidgetItem, QWidget

from gearinspect.domain import notation

HTML_ROLE = Qt.ItemDataRole.UserRole + 7


def _language(tr: Any) -> str:
    return getattr(tr, "language", "tr") or "tr"


def device_symbol_differs(parameter_id: str, raw_label: str | None) -> bool:
    if not raw_label:
        return False
    return " ".join(raw_label.split()) != notation.view(parameter_id).symbol


def text(tr: Any, parameter_id: str, raw_label: str | None = None) -> str:
    """Plain label; the device's own symbol is appended when it differs from the catalogue symbol."""
    v = notation.view(parameter_id)
    name = v.name(_language(tr))
    label = f"{v.symbol} — {name}" if name else f"{v.symbol} ({tr.t('param.unknown')})"
    if device_symbol_differs(parameter_id, raw_label):
        label += " " + tr.t("param.device_symbol", symbol=raw_label)
    return label


def html(tr: Any, parameter_id: str, raw_label: str | None = None) -> str:
    v = notation.view(parameter_id)
    name = v.name(_language(tr))
    out = v.symbol_html + (f" — {escape(name)}" if name else f" ({escape(tr.t('param.unknown'))})")
    if device_symbol_differs(parameter_id, raw_label):
        out += " " + escape(tr.t("param.device_symbol", symbol=raw_label or ""))
    return out


def symbol(parameter_id: str) -> str:
    return notation.view(parameter_id).symbol


def tooltip(tr: Any, parameter_id: str, raw_label: str | None = None) -> str:
    v = notation.view(parameter_id)
    lang = _language(tr)
    t = tr.t
    if not v.known:
        return t("param.tip.unknown", id=parameter_id)
    lines = [f"{v.symbol} — {v.name(lang)}", v.description(lang) or "",
             t("param.tip.group", group=t("param.group." + v.group.value)),
             t("param.tip.standard", standard=v.standard_ref) if v.standard_ref else t("param.tip.no_standard")]
    if raw_label:
        lines.append(t("param.tip.device_symbol", symbol=raw_label))
    if not v.meaning_verified:
        lines.append(t("param.tip.meaning_unverified"))
    if not v.engineer_reviewed:
        lines.append(t("param.tip.review_pending"))
    lines.append(t("param.tip.id", id=parameter_id))
    return "\n".join(line for line in lines if line)


def group_name(tr: Any, parameter_id: str) -> str:
    return tr.t("param.group." + notation.view(parameter_id).group.value)


def table_item(tr: Any, parameter_id: str, raw_label: str | None = None, data: Any = None) -> QTableWidgetItem:
    it = QTableWidgetItem(text(tr, parameter_id, raw_label))
    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
    it.setToolTip(tooltip(tr, parameter_id, raw_label))
    it.setData(HTML_ROLE, html(tr, parameter_id, raw_label))
    if data is not None:
        it.setData(Qt.ItemDataRole.UserRole, data)
    return it


class SymbolDelegate(QStyledItemDelegate):
    """Draws ``HTML_ROLE`` rich text (subscripts) in a table cell; other cells as usual."""

    def _document(self, option: QStyleOptionViewItem, markup: str) -> QTextDocument:
        doc = QTextDocument()
        doc.setDefaultFont(option.font)
        doc.setDocumentMargin(2)
        doc.setHtml(markup)
        return doc

    def paint(self, painter: QPainter, option: QStyleOptionViewItem,
              index: QModelIndex | QPersistentModelIndex) -> None:
        markup = index.data(HTML_ROLE)
        if not markup:
            super().paint(painter, option, index)
            return
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        widget: QWidget | None = opt.widget  # type: ignore[assignment]
        style = widget.style() if widget is not None else None
        if style is not None:
            style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, widget)
        doc = self._document(opt, markup)
        context = QAbstractTextDocumentLayout.PaintContext()
        selected = bool(opt.state & QStyle.StateFlag.State_Selected)
        role = QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text
        context.palette.setColor(QPalette.ColorRole.Text, opt.palette.color(role))
        rect = opt.rect.adjusted(4, 0, -2, 0)
        painter.save()
        painter.translate(rect.left(), rect.top() + max(0.0, (rect.height() - doc.size().height()) / 2))
        painter.setClipRect(0, 0, rect.width(), rect.height())
        doc.documentLayout().draw(painter, context)
        painter.restore()

    def sizeHint(self, option: QStyleOptionViewItem,  # noqa: N802
                 index: QModelIndex | QPersistentModelIndex) -> QSize:
        markup = index.data(HTML_ROLE)
        if not markup:
            return super().sizeHint(option, index)
        doc = self._document(option, markup)
        return QSize(int(doc.idealWidth()) + 8, max(int(doc.size().height()), super().sizeHint(option, index).height()))


def choices(tr: Any) -> list[tuple[str, str]]:
    """P4: every catalogue parameter as (id, shown text), in catalogue order, for a correction form."""
    from gearinspect.domain.parameters import PARAMETERS

    return [(p.id, text(tr, p.id)) for p in sorted(PARAMETERS, key=lambda p: notation.sort_key(p.id))]
