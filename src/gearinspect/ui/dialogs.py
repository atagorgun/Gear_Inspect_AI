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

from gearinspect.domain import notation
from gearinspect.localization import Translator

from .widgets import session_label


class ReviewDialog(QDialog):
    """mode 'correct': new value + unit + separator; mode 'confirm': reason only."""

    def __init__(self, tr: Translator, mode: str, current: str, parent=None, *,  # type: ignore[no-untyped-def]
                 ocr_context: str | None = None, cell_image: Any = None) -> None:
        super().__init__(parent)
        t = tr.t
        self.mode = mode
        self.setWindowTitle(t("review.title_correct" if mode == "correct" else "review.title_confirm"))
        form = QFormLayout()
        self.cell_image: QLabel | None = None
        if cell_image is not None:
            # 04F: the original cell (from the stored page, not the OCR working copy), so a
            # missing value can be typed from what is printed
            self.cell_image = QLabel()
            self.cell_image.setPixmap(cell_image)
            self.cell_image.setToolTip(t("review.cell_image_tip"))
            form.addRow(QLabel(t("review.cell_image")), self.cell_image)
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
        self.author = session_label()  # 05L rev 2: the signed-in user, not typed again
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
        if explanation.fallback_reason.startswith("AI_LOW_MEMORY"):
            lines.append(t("explain.low_memory"))
    human = lambda x: notation.humanize(x, tr.language)  # noqa: E731 - 05N: symbols, not catalogue ids
    lines += ["", human(explanation.summary)]
    for issue in explanation.issues:
        lines += ["", "• " + human(issue.rationale), "  → " + human(issue.proposed_check)]
    if explanation.limitations:
        lines += ["", t("explain.limitations")]
        lines += ["- " + human(x) for x in explanation.limitations]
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


class GearValueDialog(QDialog):
    """A person's entry for one drawing gear parameter: free text as printed, plus reason and name.

    With ``choices`` (adding a value the reader did not find) the drawing sheet, parameter and
    reference plane are chosen too. The text is parsed by the same rules as a printed value;
    the program refuses what it cannot parse instead of guessing.
    """

    def __init__(self, tr: Translator, current: str, parent=None, *,  # type: ignore[no-untyped-def]
                 choices: dict[str, list[tuple[str, Any]]] | None = None) -> None:
        super().__init__(parent)
        t = tr.t
        self.setWindowTitle(t("gear.dialog.title_add" if choices else "gear.dialog.title_correct"))
        form = QFormLayout()
        self.cell_image: QLabel | None = None
        if cell_image is not None:
            # 04F: the original cell (from the stored page, not the OCR working copy), so a
            # missing value can be typed from what is printed
            self.cell_image = QLabel()
            self.cell_image.setPixmap(cell_image)
            self.cell_image.setToolTip(t("review.cell_image_tip"))
            form.addRow(QLabel(t("review.cell_image")), self.cell_image)
        form.addRow(QLabel(t("review.current")), QLabel(current))
        self.combos: dict[str, QComboBox] = {}
        for name, options in (choices or {}).items():
            combo = QComboBox()
            for text, data in options:
                combo.addItem(text, data)
            self.combos[name] = combo
            form.addRow(QLabel(t("gear.dialog." + name)), combo)
        self.value = QLineEdit()
        form.addRow(QLabel(t("gear.dialog.value")), self.value)
        self.reason = QLineEdit()
        self.author = session_label()  # 05L rev 2: the signed-in user, not typed again
        form.addRow(QLabel(t("review.reason")), self.reason)
        form.addRow(QLabel(t("review.author")), self.author)
        note = QLabel(t("gear.dialog.note"))
        note.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(note)
        layout.addWidget(buttons)

    def values(self) -> dict[str, Any]:
        out: dict[str, Any] = {"raw_value": self.value.text(), "author": self.author.text(),
                               "reason": self.reason.text()}
        out.update({name: combo.currentData() for name, combo in self.combos.items()})
        return out
