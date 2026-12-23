"""Measuring-device brand selector (Task 04D-1): the user chooses the brand before a new analysis.

There is no default brand: the first entry asks for a choice. Each brand shows the honest state of
its reader; a brand without a reader can be chosen (e.g. to label archive uploads) but an analysis
with it cannot start.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from gearinspect.localization import Translator
from gearinspect.parsers.devices import BRANDS, BrandProfile, DeviceBrand, ReaderState, parse_brand, profile

NONE = ""


def brand_label(value: str | None) -> str:
    """Display name of a stored brand id; an older free-text value is shown as written."""
    b = parse_brand(value)
    return profile(b).display_name if b is not None else (value or "")


def brand_status_text(tr: Translator, p: BrandProfile) -> str:
    if p.reader_state is ReaderState.NONE:
        return tr.t("brand.status.NONE", brand=p.display_name)
    return tr.t("brand.status." + p.reader_state.value, brand=p.display_name, versions=", ".join(p.reader_versions))


class BrandSelector(QWidget):
    """Combo box with the four brands and a status line under it."""

    changed = Signal()

    def __init__(self, tr: Translator, *, caption_key: str = "brand.caption", optional: bool = False) -> None:
        super().__init__()
        self._tr = tr
        self._caption_key = caption_key
        self._optional = optional  # archive upload: "not set" is a valid choice
        self.caption = QLabel()
        self.combo = QComboBox()
        # 1366-pixel screens with Windows font metrics: the combo and the status text must not widen the page
        self.combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo.setMinimumContentsLength(12)
        self.combo.addItem("", NONE)
        for b in BRANDS:
            self.combo.addItem("", b.value)
        self.combo.currentIndexChanged.connect(self._on_change)
        self.status = QLabel()
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        self.status.setMinimumWidth(120)
        self.caption.setWordWrap(True)
        row = QHBoxLayout()  # caption above the combo: side by side they widened the New analysis card
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.combo)
        row.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self.caption)
        layout.addLayout(row)
        layout.addWidget(self.status)
        self.retranslate()

    def set_optional(self, optional: bool, caption_key: str | None = None) -> None:
        """Optional: "not set" is a valid choice (archive upload, where the brand is a label only)."""
        self._optional = optional
        if caption_key is not None:
            self._caption_key = caption_key
        self.retranslate()

    def brand(self) -> DeviceBrand | None:
        return parse_brand(self.combo.currentData())

    def set_brand(self, brand: DeviceBrand | str | None) -> None:
        b = parse_brand(brand)
        index = self.combo.findData(b.value if b else NONE)
        if index >= 0 and index != self.combo.currentIndex():
            self.combo.setCurrentIndex(index)

    def can_read(self) -> bool:
        """True when a brand with a reader is selected (an analysis may start)."""
        b = self.brand()
        return b is not None and profile(b).has_reader

    def _on_change(self, _index: int) -> None:
        self._render_status()
        self.changed.emit()

    def _render_status(self) -> None:
        b = self.brand()
        if b is None:
            self.status.setText(self._tr.t("brand.status.optional" if self._optional else "brand.status.choose"))
        else:
            self.status.setText(brand_status_text(self._tr, profile(b)))

    def retranslate(self) -> None:
        t = self._tr.t
        self.caption.setText(t(self._caption_key))
        self.combo.setItemText(0, t("brand.not_set" if self._optional else "brand.choose"))
        for i in range(1, self.combo.count()):
            p = profile(self.combo.itemData(i))
            suffix = "" if p.has_reader else " " + t("brand.no_reader_suffix")
            self.combo.setItemText(i, p.display_name + suffix)
        self._render_status()
