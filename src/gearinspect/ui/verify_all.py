"""P5: confirm every confirmable value of one analysis with a single confirmation.

One small window states how many values will be confirmed and what is left alone; no per-value
window and no per-value reason. Confirming a value confirms the number only: a missing tooth number
stays missing, and nothing here accepts the part.
"""

from __future__ import annotations

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout

from gearinspect.app.corrections import VerifyAllPlan
from gearinspect.localization import Translator

from .widgets import session_label, localize_buttons


class VerifyAllDialog(QDialog):
    def __init__(self, tr: Translator, plan: VerifyAllPlan, parent=None) -> None:  # type: ignore[no-untyped-def]
        super().__init__(parent)
        t = tr.t
        self.setWindowTitle(t("verify_all.title"))
        scope = QLabel(t("verify_all.scope", total=plan.total))
        scope.setWordWrap(True)
        form = QFormLayout()
        self.counts: dict[str, QLabel] = {}
        for key, value in (("verify", len(plan.verify)), ("unread", plan.unread),
                           ("conflicting", plan.conflicting), ("tooth_missing", plan.tooth_missing)):
            label = QLabel(str(value))
            label.setObjectName("kpiSmall")
            self.counts[key] = label
            form.addRow(QLabel(t(f"verify_all.{key}")), label)
        self.author = session_label()
        form.addRow(QLabel(t("review.author")), self.author)
        note = QLabel(t("verify_all.note"))
        note.setWordWrap(True)
        note.setObjectName("muted")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(t("verify_all.confirm"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        localize_buttons(buttons)
        layout = QVBoxLayout(self)
        layout.addWidget(scope)
        layout.addLayout(form)
        layout.addWidget(note)
        layout.addWidget(buttons)
        self.setMinimumWidth(380)
