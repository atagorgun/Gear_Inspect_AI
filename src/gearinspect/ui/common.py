"""Small shared UI helpers (no domain logic)."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QTableWidgetItem

from gearinspect.domain.quantities import Quantity


def heading(label: QLabel) -> QLabel:
    font = label.font()
    font.setPointSize(font.pointSize() + 4)
    font.setBold(True)
    label.setFont(font)
    return label


def item(text: str, data: Any = None) -> QTableWidgetItem:
    it = QTableWidgetItem(text)
    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
    if data is not None:
        it.setData(Qt.ItemDataRole.UserRole, data)
    return it


def um(value: str | None) -> str:
    """Canonical mm text -> exact µm text for display."""
    if value is None:
        return "—"
    return format(Quantity.of(value, "mm").to("µm").normalize() + 0, "f")


def limits_text(bound: dict[str, Any] | None) -> str:
    if not bound:
        return "—"
    lo = um(bound["lower"]["value"]) if bound.get("lower") else "—"
    hi = um(bound["upper"]["value"]) if bound.get("upper") else "—"
    return f"[{lo} … {hi}] µm"
