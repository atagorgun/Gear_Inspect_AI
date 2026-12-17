"""Correction / confirmation dialog. Names are self-reported, not authentication."""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QVBoxLayout,
)

from gearinspect.localization import Translator


class ReviewDialog(QDialog):
    """mode 'correct': new value + unit + separator; mode 'confirm': reason only."""

    def __init__(self, tr: Translator, mode: str, current: str, parent=None, *,  # type: ignore[no-untyped-def]
                 ocr_context: str | None = None) -> None:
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
        self.ocr_note: QLabel | None = None
        if ocr_context is not None:
            # OCR rows: the user confirms exactly what is shown, value, unit and limits together.
            self.ocr_note = QLabel(t("review.ocr_note", context=ocr_context))
            self.ocr_note.setWordWrap(True)
            form.addRow(self.ocr_note)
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


def explanation_text(tr: Translator, explanation: Any) -> str:
    """Plain text of an advisory explanation, with its source line first."""
    t = tr.t
    lines: list[str] = []
    if explanation.source.startswith("AI:"):
        lines.append(t("explain.source.AI", model=explanation.source[3:]))
    else:
        lines.append(t("explain.source.DETERMINISTIC"))
    if explanation.fallback_reason:
        lines.append(t("explain.fallback", reason=explanation.fallback_reason))
    lines += ["", explanation.summary]
    for issue in explanation.issues:
        lines += ["", "• " + issue.rationale, "  → " + issue.proposed_check]
    if explanation.limitations:
        lines += ["", t("explain.limitations")]
        lines += ["- " + x for x in explanation.limitations]
    return "\n".join(lines)


class ExplanationDialog(QDialog):
    """Read-only advisory text; nothing here changes a result or is stored."""

    def __init__(self, tr: Translator, text: str, parent=None) -> None:  # type: ignore[no-untyped-def]
        super().__init__(parent)
        self.setWindowTitle(tr.t("explain.title"))
        self.text = QPlainTextEdit(text)
        self.text.setReadOnly(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.text)
        layout.addWidget(buttons)
        self.resize(640, 480)
