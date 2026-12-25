"""Correction / confirmation dialog. Names are self-reported, not authentication."""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QSpinBox,
    QVBoxLayout,
)

from gearinspect.domain import notation
from gearinspect.localization import Translator

from .widgets import session_label, localize_buttons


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
        localize_buttons(buttons)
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


UNITS = ("µm", "mm", "deg")
SCOPES = ("TOOTH", "MEAN", "FLANK_SUMMARY", "ALL_TEETH_SUMMARY", "SEGMENT", "FEATURE", "UNKNOWN")
FLANKS = ("LEFT", "RIGHT", "BOTH", "NA", "UNKNOWN")
LIMIT_TYPES = ("UPPER_ONLY", "LOWER_ONLY", "INTERVAL", "UNKNOWN")


def _limit_unit(bound: dict[str, Any] | None) -> str:
    """Limits are edited in µm for lengths, otherwise in their own canonical unit."""
    units = {q["unit"] for q in ((bound or {}).get("lower"), (bound or {}).get("upper")) if q}
    return "µm" if not units or units == {"mm"} else units.pop()


def _limit_text(bound: dict[str, Any] | None, side: str) -> str:
    q = (bound or {}).get(side)
    if not q:
        return ""
    from gearinspect.domain.quantities import Quantity

    return format(Quantity.of(str(q["value"]), q["unit"]).to(_limit_unit(bound)).normalize() + 0, "f")


class MeasurementDialog(QDialog):
    """P4: correct what was read for one measurement: value, unit, tooth number, flank, scope,
    parameter and the printed report limits. Every field starts as read; only changed fields are
    sent, so a correction never touches what the person did not change. The original cell image is
    shown beside the fields. Names are self-reported."""

    def __init__(self, tr: Translator, observation: dict[str, Any], parameters: list[tuple[str, str]],
                 parent=None, *, cell_image: Any = None) -> None:  # type: ignore[no-untyped-def]
        super().__init__(parent)
        t = tr.t
        self.o = observation
        self.setWindowTitle(t("review.title_correct"))
        form = QFormLayout()
        self.cell_image: QLabel | None = None
        if cell_image is not None:
            self.cell_image = QLabel()
            self.cell_image.setPixmap(cell_image)
            self.cell_image.setToolTip(t("review.cell_image_tip"))
            form.addRow(QLabel(t("review.cell_image")), self.cell_image)
        o = observation
        self.value = QLineEdit(o.get("raw_value") or "")
        self.unit = QComboBox()
        for u in UNITS:
            self.unit.addItem(u, u)
        self.unit.setCurrentIndex(max(0, self.unit.findData(o.get("raw_unit") or "µm")))
        self.separator = QComboBox()
        self.separator.addItem(t("review.sep_point"), ".")
        self.separator.addItem(t("review.sep_comma"), ",")
        if "," in (o.get("raw_value") or ""):
            self.separator.setCurrentIndex(1)
        self.tooth = QSpinBox()
        self.tooth.setRange(0, 9999)
        self.tooth.setSpecialValueText(t("measure.edit.no_tooth"))  # 0 = no tooth number
        self.tooth.setValue(o.get("tooth") or 0)
        self.flank = self._combo(tr, "flank.", FLANKS, o.get("flank") or "UNKNOWN")
        self.scope = self._combo(tr, "obs_scope.", SCOPES, o.get("scope") or "UNKNOWN")
        self.parameter = QComboBox()
        for pid, label in parameters:
            self.parameter.addItem(label, pid)
        self.parameter.setCurrentIndex(max(0, self.parameter.findData(o["parameter_id"])))
        bound = o.get("report_bound")
        self.limit_type = self._combo(tr, "limit_type.", LIMIT_TYPES, (bound or {}).get("limit_type") or "UNKNOWN")
        self.lower = QLineEdit(_limit_text(bound, "lower"))
        self.upper = QLineEdit(_limit_text(bound, "upper"))
        self.confirm = QCheckBox(t("measure.edit.confirm"))
        for key, widget in (("review.new_value", self.value), ("review.unit", self.unit),
                            ("review.separator", self.separator), ("results.col.tooth", self.tooth),
                            ("results.col.flank", self.flank), ("measure.edit.scope", self.scope),
                            ("results.col.parameter", self.parameter), ("measure.edit.limit_type", self.limit_type),
                            ("measure.edit.lower", self.lower), ("measure.edit.upper", self.upper)):
            form.addRow(QLabel(t(key)), widget)
        form.addRow(self.confirm)
        self.reason = QLineEdit()
        self.author = session_label()
        form.addRow(QLabel(t("review.reason")), self.reason)
        form.addRow(QLabel(t("review.author")), self.author)
        note = QLabel(t("measure.edit.note"))
        note.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        localize_buttons(buttons)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(note)
        layout.addWidget(buttons)

    @staticmethod
    def _combo(tr: Translator, prefix: str, codes: tuple[str, ...], current: str) -> QComboBox:
        box = QComboBox()
        for code in codes:
            box.addItem(tr.t(prefix + code), code)
        box.setCurrentIndex(max(0, box.findData(current)))
        return box

    def changes(self) -> dict[str, Any]:
        """Only what differs from the reading, as keyword arguments of ``corrections.Changes``."""
        o = self.o
        out: dict[str, Any] = {"decimal_separator": str(self.separator.currentData())}
        if self.value.text().strip() != (o.get("raw_value") or "") or self.unit.currentData() != (o.get("raw_unit") or "µm"):
            out.update(raw_value=self.value.text().strip(), raw_unit=str(self.unit.currentData()))
        tooth = self.tooth.value() or None
        if tooth != o.get("tooth"):
            out["tooth"] = tooth
        for key, box, old in (("flank", self.flank, o.get("flank")), ("scope", self.scope, o.get("scope")),
                              ("parameter_id", self.parameter, o["parameter_id"])):
            if box.currentData() != old:
                out[key] = box.currentData()
        bound = o.get("report_bound")
        old_type = (bound or {}).get("limit_type") or "UNKNOWN"
        if (self.limit_type.currentData() != old_type or self.lower.text().strip() != _limit_text(bound, "lower")
                or self.upper.text().strip() != _limit_text(bound, "upper")):
            out.update(limit_type=self.limit_type.currentData(), lower=self.lower.text().strip() or None,
                       upper=self.upper.text().strip() or None, limit_unit=_limit_unit(bound))
        if self.confirm.isChecked():
            out["confirm"] = True
        return out

    def values(self) -> dict[str, Any]:
        return {"author": self.author.text(), "reason": self.reason.text(), "changes": self.changes()}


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
        localize_buttons(buttons)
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
        localize_buttons(buttons)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(note)
        layout.addWidget(buttons)

    def values(self) -> dict[str, Any]:
        out: dict[str, Any] = {"raw_value": self.value.text(), "author": self.author.text(),
                               "reason": self.reason.text()}
        out.update({name: combo.currentData() for name, combo in self.combos.items()})
        return out


class ToothDialog(QDialog):
    """P4: one tooth number for the values of one table column. The values are listed first, so the
    person sees exactly what will change; nothing is numbered without this confirmation."""

    def __init__(self, tr: Translator, rows: list[str], parent=None) -> None:  # type: ignore[no-untyped-def]
        super().__init__(parent)
        t = tr.t
        self.setWindowTitle(t("bulk.tooth_title"))
        form = QFormLayout()
        listing = QLabel("\n".join([t("bulk.tooth_list", count=len(rows))] + rows))
        listing.setWordWrap(True)
        form.addRow(listing)
        self.tooth = QSpinBox()
        self.tooth.setRange(1, 9999)
        form.addRow(QLabel(t("results.col.tooth")), self.tooth)
        self.reason = QLineEdit()
        self.author = session_label()
        form.addRow(QLabel(t("review.reason")), self.reason)
        form.addRow(QLabel(t("review.author")), self.author)
        note = QLabel(t("bulk.tooth_note"))
        note.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        localize_buttons(buttons)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(note)
        layout.addWidget(buttons)

    def values(self) -> dict[str, Any]:
        return {"tooth": self.tooth.value(), "author": self.author.text(), "reason": self.reason.text()}
