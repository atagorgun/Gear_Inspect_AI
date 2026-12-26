"""Standard rules entered as data: formula language, verification, approval, calculation, tab and workbook.
Every rule here is invented (synthetic); no real standard is quoted."""

from __future__ import annotations

import json
import sqlite3
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from gearinspect.app import standard_rules as sr
from gearinspect.app.backup import db_digest
from gearinspect.app.config import DataPaths
from gearinspect.app.services import AnalysisService, create_context
from gearinspect.localization import Translator
from gearinspect.rules import definition, formula
from gearinspect.rules.definition import RuleError
from gearinspect.synthetic.generator import render, scenario

D = Decimal
GIVEN = {"mn": "2", "d": "100"}


def rule_file(**changes) -> bytes:
    data = json.loads(sr.template())
    data.update(changes)
    return json.dumps(data).encode()


@pytest.fixture
def nok_run(tmp_path):
    ctx = create_context(DataPaths(tmp_path / "data"))
    service = AnalysisService(ctx.repository, ctx.paths)
    (tmp_path / "nok.pdf").write_bytes(render(scenario("nok", "tr")))
    return ctx, service, str(service.analyze_pdf(tmp_path / "nok.pdf").run.id)


@pytest.fixture
def qapp():
    import os

    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def activate(service, raw=None):
    s = service.standard_rules.import_file(raw or sr.template(), author="Test Engineer")
    return service.standard_rules.approve(s.rule.sha256, author="Test Engineer", confirmed=True).rule


def test_formulas_are_exact_decimal_arithmetic():
    assert formula.evaluate("0.1 + 0.2", {}) == D("0.3")
    assert formula.evaluate("max(a, 2) * sqrt(16) - -1", {"a": D("1.5")}) == D(9)
    assert formula.evaluate("2 ** (g - 5)", {"g": D(4)}) == D("0.5")
    assert formula.names("sqrt(d) + 0.3 * b") == {"d", "b"}


@pytest.mark.parametrize("text", [
    "__import__('os')", "(1).real", "[1][0]", "a if a else 1", "lambda: 1", "sqrt", "open('x')", "1 < 2",
    "a.b", "f'{a}'", "True", "1j", "2 ** 99999", "9 ** 9 ** 9", "1 / 0", "sqrt(-1)", "", "1 +", "max()",
    "sqrt(1, 2)", "max(*a)", "(" * 300, "a;b", "1 // 2", "2 % 1", "x := 1", "1" + "+1" * 199])
def test_anything_but_arithmetic_is_refused(text):
    with pytest.raises(formula.FormulaError):
        formula.evaluate(text, {"a": D(1)})


def test_the_example_file_is_synthetic_and_verifies():
    rule = definition.load(sr.template())
    assert rule.synthetic and definition.verify(rule).passed
    at = {k: D(v) for k, v in GIVEN.items()}
    assert definition.tolerance(rule, "F_ALPHA", 6, at) == 14
    assert definition.tolerance(rule, "F_BETA", 6, at) is None  # not in the rule: no value, never a guess
    # the table: "over 5 to 10" does not include 5
    assert definition.tolerance(rule, "FH_ALPHA", 5, at | {"mn": D(5)}) == 6
    assert definition.tolerance(rule, "FH_ALPHA", 5, at | {"mn": D("5.001")}) == 8
    with pytest.raises(RuleError, match="OUT_OF_RANGE"):
        definition.tolerance(rule, "F_ALPHA", 6, at | {"d": D(10)})


@pytest.mark.parametrize("change,code", [
    ({"applicability": {"mn": {"min": "1"}}}, "RULE_APPLICABILITY"),
    ({"applicability": {"mn": {"min": 1.5}, "d": {"min": "1"}}}, "RULE_NUMBER"),
    ({"inputs": ["mn", "wormhole"]}, "RULE_INPUT"),
    ({"edition": ""}, "RULE_FIELD"), ({"permission": None}, "RULE_FIELD"), ({"synthetic": "no"}, "RULE_FIELD"),
    ({"gear_types": ["BEVEL"]}, "RULE_FIELD"), ({"schema": 2}, "RULE_FILE_FORMAT"),
    ({"rounding": {"mode": "GUESS", "steps": [{"quantum": "1"}]}}, "RULE_ROUNDING"),
    ({"rounding": {"mode": "HALF_UP", "steps": [{"up_to": "10", "quantum": "1"}]}}, "RULE_ROUNDING"),
    ({"parameters": [{"parameter": "F_ALPHA", "clause": "x", "limit": "UPPER"}]}, "RULE_FORMULA_OR_TABLE"),
    ({"parameters": [{"parameter": "F_ALPHA", "clause": "x", "limit": "UPPER", "formula": "q"}]}, "FORMULA_UNKNOWN_NAME"),
    ({"parameters": [{"parameter": "NOT_A_PARAMETER", "clause": "x", "limit": "UPPER", "formula": "1"}]}, "RULE_PARAMETER")])
def test_incomplete_rule_files_are_refused(change, code):
    with pytest.raises(RuleError) as exc:
        definition.load(rule_file(**change))
    assert exc.value.code == code
    assert Translator("tr").has("stdrule.error." + code) and Translator("en").has("stdrule.error." + code)


def test_a_wrong_or_missing_example_blocks_approval(nok_run):
    _ctx, service, _run = nok_run
    data = json.loads(sr.template())
    data["examples"][0]["expected_um"] = "7.5"
    s = service.standard_rules.import_file(json.dumps(data).encode(), author="A")
    assert not s.verification.passed
    with pytest.raises(RuleError, match="RULE_EXAMPLES_FAILED"):
        service.standard_rules.approve(s.rule.sha256, author="A", confirmed=True)
    few = definition.verify(definition.load(rule_file(examples=data["examples"][1:])))
    assert few.too_few == ("F_ALPHA",) and not few.passed
    assert not definition.verify(definition.load(rule_file(examples=[]))).passed


def test_overlapping_table_rows_give_no_value():
    data = json.loads(sr.template())
    data["parameters"][1]["table"][1]["if"]["mn"] = {"over": "4", "to": "10"}
    rule = definition.load(json.dumps(data).encode())
    with pytest.raises(RuleError, match="RULE_TABLE"):
        definition.tolerance(rule, "FH_ALPHA", 5, {"mn": D("4.5"), "d": D(100)})


def test_approval_belongs_to_one_content_and_is_logged(nok_run):
    ctx, service, _run = nok_run
    rules = service.standard_rules
    s = rules.import_file(sr.template(), author="A")
    assert s.state == sr.IMPORTED and rules.active(synthetic=True) == []
    for kwargs, code in (({"author": "B", "confirmed": False}, "RULE_NOT_CONFIRMED"),
                         ({"author": " ", "confirmed": True}, "AUTHOR_MISSING")):
        with pytest.raises(RuleError, match=code):
            rules.approve(s.rule.sha256, **kwargs)
    assert rules.approve(s.rule.sha256, author="B", confirmed=True).active
    with pytest.raises(RuleError, match="RULE_VERSION_EXISTS"):
        rules.import_file(rule_file(title="changed"), author="A")
    newer = rules.import_file(rule_file(version="2"), author="A")
    with pytest.raises(RuleError, match="RULE_STANDARD_ACTIVE"):
        rules.approve(newer.rule.sha256, author="B", confirmed=True)
    assert rules.withdraw(s.rule.sha256, author="C").state == sr.WITHDRAWN
    assert [r.version for r in rules.active(synthetic=True)] == []
    assert rules.approve(newer.rule.sha256, author="B", confirmed=True).active
    with sqlite3.connect(ctx.paths.database_file) as conn:
        assert [a for a, in conn.execute("SELECT action FROM standard_rules ORDER BY id")] == [
            "IMPORTED", "APPROVED", "IMPORTED", "WITHDRAWN", "APPROVED"]
        for sql in ("UPDATE standard_rules SET action='APPROVED'", "DELETE FROM standard_rules"):
            with pytest.raises(sqlite3.DatabaseError, match="append-only"):
                conn.execute(sql)


def test_the_check_is_separate_and_changes_no_verdict(nok_run):
    _ctx, service, run_id = nok_run
    rule = activate(service)
    before = service.run_snapshot(run_id)
    c = service.check_by_standard(run_id, rule.sha256, gear_type="SPUR_EXTERNAL", grade=5, inputs=GIVEN, author="E")
    assert service.run_snapshot(run_id) == before
    assert service.standard_checks(run_id) == [c] and c.synthetic and c.inputs == GIVEN
    assert {r.parameter_id for r in c.rows} <= {"F_ALPHA", "FH_ALPHA"} and c.rows
    obs = {o["id"]: o for o in before["observations"]}
    for r in c.rows:
        assert r.tolerance_um == ("7" if r.parameter_id == "F_ALPHA" else "6")
        value = D(obs[r.observation_id]["value"]["value"]) * 1000
        assert D(r.value_um) == value
        assert r.verdict == ("OK" if abs(value) <= D(r.tolerance_um) else "NOK")
        if r.report_tolerance_um is not None:
            assert D(r.difference_um) == D(r.report_tolerance_um) - D(r.tolerance_um)
    assert c.verdict == ("NOK" if any(r.verdict == "NOK" for r in c.rows) else c.verdict)


def test_the_grade_reached_does_not_depend_on_the_order_in_the_file(nok_run):
    _ctx, service, run_id = nok_run
    kw = dict(gear_type="SPUR_EXTERNAL", grade=5, inputs=GIVEN, author="Ada")
    first = service.check_by_standard(run_id, activate(service).sha256, **kw)
    service.standard_rules.withdraw(first.rule_sha256, author="Ada")
    turned = service.check_by_standard(run_id, activate(service, rule_file(version="2", grades=[7, 6, 5])).sha256, **kw)
    assert [r.grade for r in first.rows] == [r.grade for r in turned.rows]
    assert {r.grade for r in first.rows} == {6, 7}


@pytest.mark.parametrize("inputs,code", [
    ({"mn": "2"}, "INPUT_MISSING"), ({"mn": "2", "d": "abc"}, "INPUT_NOT_A_NUMBER"),
    ({"mn": "0", "d": "100"}, "INPUT_NOT_POSITIVE"), ({"mn": "2", "d": "900"}, "OUT_OF_RANGE")])
def test_missing_or_unsuitable_geometry_calculates_nothing(nok_run, inputs, code):
    _ctx, service, run_id = nok_run
    rule = activate(service)
    with pytest.raises(RuleError, match=code):
        service.check_by_standard(run_id, rule.sha256, gear_type="SPUR_EXTERNAL", grade=5, inputs=inputs, author="E")
    assert service.standard_checks(run_id) == []


def test_decimal_comma_is_read_as_typed():
    rule = definition.load(sr.template())
    assert sr.parse_inputs(rule, {"mn": "2,5", "d": "100"})["mn"] == D("2.5")
    with pytest.raises(RuleError, match="INPUT_NOT_A_NUMBER"):
        sr.parse_inputs(rule, {"mn": "2,5", "d": "1.000,5"})


def test_a_synthetic_rule_never_reaches_a_real_report(nok_run):
    from dataclasses import replace

    _ctx, service, run_id = nok_run
    rule = activate(service)
    assert service.standard_rules.active() == []  # what a real report is offered
    real = replace(service.get_run(run_id), is_synthetic=False)
    with pytest.raises(RuleError, match="RULE_NOT_ACTIVE"):
        service.standard_rules.check(real, rule.sha256, gear_type="SPUR_EXTERNAL", grade=5, inputs=GIVEN, author="E")
    with pytest.raises(RuleError, match="RULE_NOT_ACTIVE"):
        sr.calculate(real, rule, gear_type="SPUR_EXTERNAL", grade=5, inputs={"mn": D(2), "d": D(100)}, author="E")


def test_unverified_values_are_not_judged(nok_run):
    from dataclasses import replace

    from gearinspect.domain.enums import VerificationState

    _ctx, service, run_id = nok_run
    rule = activate(service)
    run = service.get_run(run_id)
    run = replace(run, observations=tuple(replace(o, verification_state=VerificationState.CANDIDATE)
                                          for o in run.observations))
    c = sr.calculate(run, rule, gear_type="SPUR_EXTERNAL", grade=5, inputs={"mn": D(2), "d": D(100)}, author="E")
    assert c.verdict in ("REVIEW_REQUIRED", "INSUFFICIENT_DATA") and all(r.grade is None for r in c.rows)


def test_the_program_ships_no_rule_of_a_real_standard(tmp_path):
    ctx = create_context(DataPaths(tmp_path / "data"))
    assert AnalysisService(ctx.repository, ctx.paths).standard_rules.states() == []


def test_workbook_page_with_and_without_a_calculation(nok_run, tmp_path):
    _ctx, service, run_id = nok_run

    def page(name):
        wb = load_workbook(service.export_excel(run_id, tmp_path / name, "tr"))
        ws = wb["Standart Değerlendirmesi"]
        assert ws.sheet_state == "visible"
        return " | ".join(str(c.value) for row in ws.iter_rows() for c in row if c.value is not None)
    assert "standart hesabı yapılmadı" in page("a.xlsx")
    rule = activate(service)
    service.check_by_standard(run_id, rule.sha256, gear_type="SPUR_EXTERNAL", grade=5,
                              inputs={"mn": "2,5", "d": "100"}, author="Test Engineer")
    text = page("b.xlsx")
    assert "GI-SYNTH-STANDARD:2026" in text and "2,5 mm" in text and "Test Engineer" in text and "SENTETİK" in text


def test_tab_and_rule_manager(nok_run, qapp, tmp_path, monkeypatch):
    from gearinspect.ui import standard_check as ui

    _ctx, service, run_id = nok_run
    monkeypatch.setattr(ui, "session_author", lambda: "Test Engineer")
    tr = Translator("tr")
    panel = ui.StandardPanel(tr, service)
    panel.set_run(run_id)
    assert not panel.empty.isHidden() and "ISO 1328-1" in panel.empty.text() and panel.form.isHidden()
    dialog = ui.RulesDialog(tr, service)
    (tmp_path / "bad.json").write_text("{}")
    dialog.import_path(tmp_path / "bad.json")
    assert "kural dosyası değil" in dialog.message.text()
    (tmp_path / "rule.json").write_bytes(sr.template())
    dialog.import_path(tmp_path / "rule.json")
    assert not dialog.approve_button.isEnabled()  # first the statement of the person
    dialog.confirm.setChecked(True)
    dialog.approve_button.click()
    assert dialog.table.item(0, 3).text() == "Etkin" and dialog.withdraw_button.isEnabled()
    assert "(size + 4) * 2 ** (grade - 5)" in dialog.details.toPlainText()
    panel.set_run(run_id)
    assert panel.empty.isHidden() and list(panel.fields) == ["mn", "d"]
    assert all(f.text() == "" for f in panel.fields.values())  # nothing is invented
    panel.calculate.click()
    assert "seçin" in panel.error.text() and service.standard_checks(run_id) == []
    panel.gear.setCurrentIndex(1)
    panel.grade.setCurrentIndex(1)
    panel.fields["mn"].setText("2")
    panel.fields["d"].setText("100")
    panel.calculate.click()
    assert panel.error.isHidden() and panel.table.rowCount() == len(service.standard_checks(run_id)[0].rows) > 0
    assert "Test Engineer" in panel.meta.text()


def test_a_data_folder_of_the_previous_version_opens_unchanged(tmp_path):
    """Revision 0010 (build 88) -> 0011: every stored row stays identical, a backup is made first, and a
    restored backup holds the same records. No document has to be uploaded again."""
    from test_05c_drawings_page import _alembic

    paths = DataPaths(tmp_path / "data")
    ctx = create_context(paths)
    service = AnalysisService(ctx.repository, paths)
    (tmp_path / "nok.pdf").write_bytes(render(scenario("nok", "tr")))
    first = service.analyze_pdf(tmp_path / "nok.pdf").run
    second = service.correct_value(str(first.id), first.observations[0].id, raw_value="9,6", raw_unit="µm",
                                   decimal_separator=",", author="Test Engineer", reason="synthetic")
    part = service.create_part("SYN-0001", author="Test Engineer", name="Synthetic gear")
    service.link_report(str(second.id), part.id, author="Test Engineer", accept_mismatch=True, reason="test")
    service.add_part_note(part.id, "synthetic note", author="Test Engineer")
    service.set_run_labels(str(second.id), ["Line 2"], author="Test Engineer")
    service.comment_on_run(str(second.id), "tr", trigger="MANUAL", author="Test Engineer")
    _alembic(ctx.engine, "downgrade", "0010_knowledge_base")
    ctx.engine.dispose()

    def stored():
        return {t: d for t, d in db_digest(paths.database_file).items() if t != "alembic_version"}

    before = stored()
    assert not {"standard_rules", "standard_checks"} & set(before) and before["library_settings"] is not None
    originals = {f: f.read_bytes() for f in paths.root.rglob("*.pdf")}
    ctx = create_context(paths)
    service = AnalysisService(ctx.repository, paths)
    after = stored()
    assert {t: after[t] for t in before} == before and originals
    assert set(after) - set(before) == {"standard_rules", "standard_checks"}
    assert all(f.read_bytes() == data for f, data in originals.items())
    assert list(paths.root.rglob("*_before_upgrade_from_0010_knowledge_base.db"))
    assert ctx.repository.get_run(first.id) == first and ctx.repository.get_run(second.id) == second
    # new features work on the old records, and a backup of the upgraded folder restores all of it
    rule = activate(service)
    service.check_by_standard(str(second.id), rule.sha256, gear_type="SPUR_EXTERNAL", grade=5, inputs=GIVEN,
                              author="Test Engineer")
    result = service.create_backup()
    assert service.verify_backup(result.path).ok
    service.restore_backup(result.path, tmp_path / "restored")
    assert db_digest(DataPaths(tmp_path / "restored").database_file) == db_digest(paths.database_file)
    ctx.engine.dispose()
