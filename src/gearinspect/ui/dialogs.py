"""Correction / confirmation dialog. Names are self-reported, not authentication."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
)

from gearinspect.localization import Translator


class ReviewDialog(QDialog):
    """mode 'correct': new value + unit + separator; mode 'confirm': reason only."""

    def __init__(self, tr: Translator, mode: str, current: str, parent=None) -> None:  # type: ignore[no-untyped-def]
        super().__init__(parent)
        t = tr.t
        self.mode = mode
        self.setWindowTitle(t("review.title_correct" if mode == "correct" else "review.title_confirm"))
        form = QFormLayout()
        form.addRow(QLabel(t("review.current")), QLabel(current))
        self.value = QLineEdit()
        self.unit = QComboBox()
        for u in ("µm", "mm", "deg"):
            self.unit.addItem(u)
        self.separator = QComboBox()
        self.separator.addItem(t("review.sep_point"), ".")
        self.separator.addItem(t("review.sep_comma"), ",")
        if mode == "correct":
            form.addRow(QLabel(t("review.new_value")), self.value)
            form.addRow(QLabel(t("review.unit")), self.unit)
            form.addRow(QLabel(t("review.separator")), self.separator)
        self.reason = QLineEdit()
        self.author = QLineEdit()
        form.addRow(QLabel(t("review.reason")), self.reason)
        form.addRow(QLabel(t("review.author")), self.author)
        note = QLabel(t("review.note"))
        note.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(note)
        layout.addWidget(buttons)

    def values(self) -> dict[str, str]:
        out = {"author": self.author.text(), "reason": self.reason.text()}
        if self.mode == "correct":
            out.update(raw_value=self.value.text(), raw_unit=self.unit.currentText(),
                       decimal_separator=str(self.separator.currentData()))
        return out
