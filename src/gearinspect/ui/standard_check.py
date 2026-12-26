"""The independent calculation by a verified standard rule: tab of the analysis, and the rule manager.

Nothing here decides about the part. Without an approved rule the tab says so; it never offers a standard
the program cannot calculate.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from gearinspect.app import standard_rules
from gearinspect.app.services import AnalysisService
from gearinspect.app.session import author as session_author
from gearinspect.domain import notation
from gearinspect.localization import Translator
from gearinspect.rules import definition
from gearinspect.rules.definition import RuleError, StandardRule

from . import param_display
from .common import item, num, tone_item
from .widgets import banner, localize_buttons, muted, set_tone

VERDICT_TONE = {"OK": "ok", "NOK": "danger", "REVIEW_REQUIRED": "warning", "INSUFFICIENT_DATA": "warning"}
COLUMNS = ("parameter", "flank", "tooth", "value", "calculated", "printed", "difference", "verdict", "report", "grade")
PER_LINE = 4  # geometry fields beside each other


def error_text(tr: Translator, exc: RuleError) -> str:
    key = "stdrule.error." + exc.code
    text = tr.t(key) if tr.has(key) else tr.t("stdrule.error.other", code=exc.code)
    detail = ", ".join(tr.t("stdrule.input." + p) if p in definition.INPUTS else p
                       for p in exc.detail.split(", ")) if exc.detail else ""
    return f"{text} ({detail})" if detail else text


class StandardPanel(QWidget):
    """Geometry entry, the calculation and its result for one analysis version."""

    rules_requested = Signal()

    def __init__(self, tr: Translator, service: AnalysisService) -> None:
        super().__init__()
        self._tr, self._service = tr, service
        self._run_id: str | None = None
        self._rules: list[StandardRule] = []
        self.note = muted()
        self.empty = banner("infoBanner")
        self.rule = QComboBox()
        self.gear = QComboBox()
        self.grade = QComboBox()
        self.rule.currentIndexChanged.connect(self._rule_changed)
        self.fields: dict[str, QLineEdit] = {}
        self.calculate = QPushButton()
        self.calculate.setObjectName("primary")
        self.calculate.clicked.connect(self.run_check)
        self.manage = QPushButton()
        self.manage.clicked.connect(self.rules_requested)
        self.form = QWidget()
        self.grid = QGridLayout(self.form)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.source_note = muted()
        self.error = banner("warningBanner")
        self.verdict = QLabel()
        self.verdict.setObjectName("verdictValue")
        self.meta = muted()
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setStretchLastSection(True)
        actions = QHBoxLayout()
        actions.addWidget(self.calculate)
        actions.addWidget(self.manage)
        actions.addStretch(1)
        head = QHBoxLayout()
        head.addWidget(self.verdict)
        head.addWidget(self.meta, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        for w in (self.note, self.empty, self.form, self.source_note, self.error):
            layout.addWidget(w)
        layout.addLayout(actions)
        layout.addLayout(head)
        layout.addWidget(self.table, 1)
        self._bottom = QWidget()  # keeps everything at the top while there is no table
        layout.addWidget(self._bottom, 1)
        self.error.hide()

    # -- state -------------------------------------------------------------------------------------------------
    def set_run(self, run_id: str | None) -> None:
        self._run_id = run_id
        self.error.hide()
        self.retranslate()

    def retranslate(self) -> None:
        t = self._tr.t
        self.note.setText(t("standard.note"))
        self.empty.setText(t("standard.no_rule", standards=", ".join(standard_rules.KNOWN_WITHOUT_RULE)))
        self.calculate.setText(t("standard.calculate"))
        self.manage.setText(t("standard.manage"))
        self._rules = self._service.active_standard_rules(self._run_id) if self._run_id else []
        self.rule.blockSignals(True)
        kept = self.rule.currentData()
        self.rule.clear()
        for r in self._rules:
            self.rule.addItem(f"{r.label} · {r.rule_id} {r.version}", r.sha256)
        self.rule.setCurrentIndex(max(0, self.rule.findData(kept)) if self._rules else -1)
        self.rule.blockSignals(False)
        self.empty.setVisible(bool(self._run_id) and not self._rules)
        for w in (self.form, self.calculate, self.source_note):
            w.setVisible(bool(self._rules))
        self._rule_changed()
        self._show_result()

    def _current(self) -> StandardRule | None:
        return next((r for r in self._rules if r.sha256 == self.rule.currentData()), None)

    def _rule_changed(self) -> None:
        t = self._tr.t
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w is not None and w not in (self.rule, self.gear, self.grade):
                w.deleteLater()
        self.fields = {}
        rule = self._current()
        if rule is None or self._run_id is None:
            return
        known = self._service.standard_geometry(self._run_id)
        self.gear.clear()
        for g in rule.gear_types:
            self.gear.addItem(t("gear_type." + g.value), g.value)
        if self.gear.count() > 1:  # chosen by a person; only a type stated in the drawing is preselected
            self.gear.insertItem(0, t("standard.choose"), None)
        self.gear.setCurrentIndex(max(0, self.gear.findData(known.gear_type)))
        self.grade.clear()
        self.grade.addItem(t("standard.choose"), None)
        for grade in rule.grades:
            self.grade.addItem(str(grade), grade)
        cells: list[tuple[str, QWidget]] = [(t("standard.rule"), self.rule), (t("standard.gear_type"), self.gear),
                                            (t("standard.grade"), self.grade)]
        for key in rule.inputs:
            field = QLineEdit(num(known.values.get(key, "")))
            field.setPlaceholderText(t("standard.enter"))
            field.setMinimumWidth(80)
            self.fields[key] = field
            unit = definition.INPUTS[key]
            cells.append((t("stdrule.input." + key) + ("" if unit == "1" else f" ({'°' if unit == 'deg' else unit})"), field))
        for n, (label, widget) in enumerate(cells):
            name = QLabel(label)
            name.setBuddy(widget)
            row, col = divmod(n, PER_LINE)
            self.grid.addWidget(name, row * 2, col)
            self.grid.addWidget(widget, row * 2 + 1, col)
            widget.setAccessibleName(label)
        for col in range(PER_LINE):
            self.grid.setColumnStretch(col, 1)
        self.source_note.setText(t("standard.prefilled" if known.values else "standard.not_prefilled"))

    # -- calculation --------------------------------------------------------------------------------------------
    def run_check(self) -> None:
        rule = self._current()
        if rule is None or self._run_id is None:
            return
        try:
            if self.gear.currentData() is None or self.grade.currentData() is None:
                raise RuleError("CHOICE_MISSING")
            self._service.check_by_standard(self._run_id, rule.sha256, gear_type=self.gear.currentData(),
                                            grade=self.grade.currentData(), author=session_author(),
                                            inputs={k: f.text() for k, f in self.fields.items()})
        except RuleError as exc:
            self.error.setText(error_text(self._tr, exc))
            self.error.show()
            return
        self.error.hide()
        self._show_result()

    def _show_result(self) -> None:
        t = self._tr.t
        checks = self._service.standard_checks(self._run_id) if self._run_id else []
        for w in (self.verdict, self.meta, self.table):
            w.setVisible(bool(checks))
        self._bottom.setVisible(not checks)
        if not checks:
            self.table.setRowCount(0)
            return
        c = checks[-1]
        self.verdict.setText(t("verdict." + c.verdict))
        set_tone(self.verdict, VERDICT_TONE.get(c.verdict, "muted"))
        self.meta.setText(meta_text(self._tr, c))
        self.table.setHorizontalHeaderLabels([t("standard.col." + k) for k in COLUMNS])
        self.table.setRowCount(len(c.rows))
        for i, r in enumerate(sorted(c.rows, key=lambda r: (notation.sort_key(r.parameter_id), r.tooth or 0, r.flank))):
            sign = "± " if r.signed else ""
            cells = (t("flank." + r.flank), "—" if r.tooth is None else str(r.tooth), num(r.value_um or "—"),
                     sign + num(r.tolerance_um) if r.tolerance_um else "—",
                     sign + num(r.report_tolerance_um) if r.report_tolerance_um else "—",
                     difference(r.difference_um), t("verdict." + r.verdict), t("verdict." + r.report_verdict),
                     "—" if r.grade is None else str(r.grade))
            self.table.setItem(i, 0, param_display.table_item(self._tr, r.parameter_id, None, r.observation_id))
            for j, text in enumerate(cells, start=1):
                self.table.setItem(i, j, item(text))
            tone_item(self.table.item(i, 7), VERDICT_TONE.get(r.verdict))
            self.table.item(i, 7).setToolTip("; ".join(t("reason." + x) for x in r.reasons))
        self.table.resizeColumnsToContents()


def difference(value: str | None) -> str:
    if value is None:
        return "—"
    return num(value if value.startswith("-") or value == "0" else "+" + value)


def meta_text(tr: Translator, c: Any) -> str:
    t = tr.t
    given = ", ".join(f"{t('stdrule.input.' + k)} {num(v)}" for k, v in c.inputs.items())
    text = t("standard.meta", rule=f"{c.rule_label} ({c.rule_id} {c.rule_version})", grade=c.grade,
             gear=t("gear_type." + c.gear_type), inputs=given, author=c.author, when=c.created_at[:16].replace("T", " "))
    if c.missing:
        text += " " + t("standard.missing", parameters=", ".join(notation.view(p).symbol for p in c.missing))
    return (f"[{t('history.synthetic')}] " if c.synthetic else "") + text


class RulesDialog(QDialog):
    """Import, check, approve and withdraw the company's standard rules."""

    def __init__(self, tr: Translator, service: AnalysisService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        t = tr.t
        self._tr, self._service = tr, service
        self._states: list[Any] = []
        self.setWindowTitle(t("stdrule.title"))
        intro = muted(t("stdrule.intro"))
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels([t("stdrule.col." + k) for k in ("standard", "rule", "examples", "state", "by")])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self._show)
        self.details = QTextBrowser()
        self.confirm = QCheckBox(t("stdrule.confirm"))
        self.confirm.toggled.connect(self._buttons)
        self.message = banner("infoBanner")
        self.message.hide()
        self.import_button = QPushButton(t("stdrule.import"))
        self.import_button.clicked.connect(self._import)
        self.template_button = QPushButton(t("stdrule.template"))
        self.template_button.clicked.connect(self._template)
        self.approve_button = QPushButton(t("stdrule.approve"))
        self.approve_button.setObjectName("primary")
        self.approve_button.clicked.connect(self.approve)
        self.withdraw_button = QPushButton(t("stdrule.withdraw"))
        self.withdraw_button.clicked.connect(self.withdraw)
        row = QHBoxLayout()
        for b in (self.import_button, self.template_button):
            row.addWidget(b)
        row.addStretch(1)
        for b in (self.withdraw_button, self.approve_button):
            row.addWidget(b)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        localize_buttons(close, t)
        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.details, 1)
        layout.addWidget(self.confirm)
        layout.addWidget(self.message)
        layout.addLayout(row)
        layout.addWidget(close)
        self.resize(860, 600)
        self.reload()

    def reload(self, select: str | None = None) -> None:
        t = self._tr.t
        self._states = self._service.standard_rules.states()
        self.table.blockSignals(True)
        self.table.clearSelection()
        self.table.setRowCount(len(self._states))
        for i, s in enumerate(self._states):
            good = sum(r.passed for r in s.verification.results)
            state = "ACTIVE" if s.active else s.state
            who = s.decided_by or s.imported_by
            label = (f"[{t('history.synthetic')}] " if s.rule.synthetic else "") + s.rule.label
            for j, text in enumerate((label, f"{s.rule.rule_id} {s.rule.version}",
                                      f"{good} / {len(s.verification.results)}", t("stdrule.state." + state), who)):
                self.table.setItem(i, j, item(text))
            tone_item(self.table.item(i, 2), "ok" if s.verification.passed else "danger")
            tone_item(self.table.item(i, 3), "ok" if s.active else "warning")
        self.table.resizeColumnsToContents()
        self.table.blockSignals(False)
        if self._states:
            index = next((i for i, s in enumerate(self._states) if s.rule.sha256 == select), 0)
            self.table.selectRow(index)
        self._show()

    def _state(self) -> Any:
        rows = self.table.selectionModel().selectedRows()
        return self._states[rows[0].row()] if rows else None

    def _show(self) -> None:
        self.confirm.setChecked(False)
        s = self._state()
        self.details.setPlainText(details_text(self._tr, s) if s else
                                  self._tr.t("stdrule.none", standards=", ".join(standard_rules.KNOWN_WITHOUT_RULE)))
        self._buttons()

    def _buttons(self) -> None:
        s = self._state()
        can = s is not None and s.state != standard_rules.APPROVED and s.verification.passed
        self.confirm.setVisible(can)
        self.approve_button.setEnabled(can and self.confirm.isChecked())
        self.withdraw_button.setEnabled(s is not None and s.state == standard_rules.APPROVED)

    def _say(self, text: str) -> None:
        self.message.setText(text)
        self.message.setVisible(bool(text))

    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, self._tr.t("stdrule.import"), "", "JSON (*.json)")
        if path:
            self.import_path(Path(path))

    def import_path(self, path: Path) -> None:
        try:
            if path.stat().st_size > definition.MAX_FILE_BYTES:
                raise RuleError("RULE_FILE_SIZE")
            state = self._service.standard_rules.import_file(path.read_bytes(), author=session_author())
        except RuleError as exc:
            self._say(error_text(self._tr, exc))
            return
        except OSError:
            self._say(self._tr.t("stdrule.error.RULE_FILE_READ"))
            return
        self.reload(state.rule.sha256)
        self._say(self._tr.t("stdrule.imported" if state.verification.passed else "stdrule.imported_failed"))

    def _template(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, self._tr.t("stdrule.template"), "standard_rule_template.json",
                                              "JSON (*.json)")
        if not path:
            return
        try:
            Path(path).write_bytes(standard_rules.template())
        except OSError:
            self._say(self._tr.t("stdrule.error.RULE_FILE_WRITE"))
            return
        self._say(self._tr.t("stdrule.template_saved"))

    def approve(self) -> None:
        self._decide(lambda s: self._service.standard_rules.approve(s.rule.sha256, author=session_author(),
                                                                    confirmed=self.confirm.isChecked()))

    def withdraw(self) -> None:
        self._decide(lambda s: self._service.standard_rules.withdraw(s.rule.sha256, author=session_author()))

    def _decide(self, action: Any) -> None:
        s = self._state()
        if s is None:
            return
        try:
            action(s)
        except RuleError as exc:
            self._say(error_text(self._tr, exc))
            return
        self._say("")
        self.reload(s.rule.sha256)


def details_text(tr: Translator, s: Any) -> str:
    """What the approving person has to compare with the standard: every formula, range and example."""
    t, r = tr.t, s.rule

    def span(x: definition.Range) -> str:
        low = "" if x.lower is None else f"{'≥' if x.lower_included else '>'} {num(str(x.lower))}"
        high = "" if x.upper is None else f"≤ {num(str(x.upper))}"
        return " · ".join(p for p in (low, high) if p)

    lines = [r.title, f"{t('stdrule.source')}: {r.source}", f"{t('stdrule.permission')}: {r.permission}",
             f"{t('stdrule.examples_source')}: {r.examples_source}",
             f"{t('standard.gear_type')}: " + ", ".join(t("gear_type." + g.value) for g in r.gear_types),
             f"{t('standard.grade')}: " + ", ".join(map(str, r.grades)), "", t("stdrule.ranges")]
    lines += [f"  {t('stdrule.input.' + k)} [{k}]: {span(v)}" for k, v in r.applicability]
    lines += ["", t("stdrule.formulas")] + [f"  {n} = {f}" for n, f in r.definitions]
    for p in r.parameters:
        kind = "±" if p.limit_type.value == "INTERVAL" else "≤"
        lines.append(f"  {notation.view(p.parameter_id).symbol} ({p.clause}): {kind} " + (p.formula or t("stdrule.table")))
        for cond, values in p.table:
            lines.append("    " + "; ".join(f"{k} {span(v)}" for k, v in cond) + " → "
                         + ", ".join(f"{g}: {num(str(v))}" for g, v in values))
    lines += ["", t("stdrule.rounding", mode=r.rounding_mode, steps=", ".join(
        (f"≤ {num(str(x.up_to))} µm: " if x.up_to is not None else "") + num(str(x.quantum)) + " µm" for x in r.rounding))]
    lines += ["", t("stdrule.examples")]
    for e in s.verification.results:
        given = ", ".join(f"{k} = {num(str(v))}" for k, v in e.example.inputs)
        got = tr.t("stdrule.no_value") if e.computed is None else num(str(e.computed)) + " µm"
        lines.append(f"  {'✓' if e.passed else '✗'} {notation.view(e.example.parameter_id).symbol}, "
                     f"{t('standard.grade')} {e.example.grade}, {given}: {num(str(e.example.expected))} µm → {got}")
    if s.verification.too_few:
        lines.append(t("stdrule.too_few", n=definition.MIN_EXAMPLES,
                       parameters=", ".join(notation.view(p).symbol for p in s.verification.too_few)))
    return "\n".join(lines) + f"\n\nSHA-256 {r.sha256}"
