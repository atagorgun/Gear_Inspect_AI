"""S4 end to end: SYNTHETIC drawing PDFs, persistence, confirmations, corrections, Excel, migration."""

from __future__ import annotations

from pathlib import Path

import pytest

from gearinspect.app.drawings import RequirementReviewError
from gearinspect.app.pipeline import CancelToken, DrawingErrorCode, JobStatus, Stage
from gearinspect.domain.enums import (
    HumanDisposition,
    MatchState,
    ReasonCode,
    RequirementScope,
    SourceKind,
    Verdict,
    VerificationState,
)
from gearinspect.domain.serialization import to_jsonable
from gearinspect.parsers.drawing_synthetic import SyntheticDrawingReader, detect_drawing
from gearinspect.parsers.pdf_text import extract_text
from gearinspect.synthetic import drawing_format as dfmt
from gearinspect.synthetic.drawing_generator import (
    DRAWING_EXAMPLES,
    DRAWING_SCENARIOS,
    EXPECTED_VERDICTS,
    ReqRow,
    SyntheticDrawing,
    drawing_example_files,
    drawing_example_stem,
    drawing_scenario,
    render_drawing,
)
from gearinspect.synthetic.generator import render

EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "examples" / "drawings"


@pytest.fixture
def write_pair(tmp_path):
    counter = iter(range(10_000))

    def _write(name="stricter", language="en", *, drawing=None, report=None):
        d, r = drawing_scenario(name, language)
        n = next(counter)
        dp, rp = tmp_path / f"drawing_{n}.pdf", tmp_path / f"report_{n}.pdf"
        dp.write_bytes(render_drawing(drawing or d))
        rp.write_bytes(render(report or r))
        return rp, dp

    return _write


@pytest.mark.parametrize("name", DRAWING_SCENARIOS)
@pytest.mark.parametrize("language", ["tr", "en", "de"])
def test_every_scenario_gives_documented_verdicts_in_every_language(s2_context, write_pair, name, language):
    ctx, service = s2_context
    rp, dp = write_pair(name, language)
    out = service.analyze_pdf(rp, drawing=dp)
    assert out.status is JobStatus.DONE, out.code
    run = out.run
    assert (run.scoped_verdict.verdict.value, run.drawing.scoped_verdict.verdict.value) == EXPECTED_VERDICTS[name]
    assert run.scoped_verdict.scope is RequirementScope.REPORT_LIMITS
    assert run.drawing.scoped_verdict.scope is RequirementScope.DRAWING_REQUIREMENTS
    stored = service.get_run(str(run.id))
    assert stored == run  # snapshot round trip incl. drawing, requirements, evidence and grades
    drawing_doc = ctx.repository.get_document(run.drawing.drawing.document_id)
    assert drawing_doc["source_kind"] == SourceKind.SYNTHETIC.value


def test_exact_drawing_evidence_page_region_and_text(s2_context, write_pair):
    _ctx, service = s2_context
    rp, dp = write_pair("stricter", "tr")
    run = service.analyze_pdf(rp, drawing=dp).run
    pdf = extract_text(dp.read_bytes())
    lines = {line.text: line for line in pdf.pages[0].lines()}
    for req in run.drawing.requirements:
        ev = req.evidence[0]
        assert ev.document_id == run.drawing.drawing.document_id != run.document_id
        assert ev.page_index == 0 and ev.extraction_method == "PDF_TEXT_LAYER"
        assert ev.original_text in lines and ev.original_text.startswith(req.parameter_id)
        assert ev.bbox is not None and ev.bbox.y0 >= dfmt.TABLE_TOP
        assert req.raw_upper is not None and req.raw_upper in ev.original_text
    assert run.drawing.drawing.evidence  # title block (part, revision) evidence kept too


def test_report_limits_and_drawing_requirements_are_stored_separately(s2_context, write_pair):
    ctx, service = s2_context
    rp, dp = write_pair("override", "en")
    run = service.analyze_pdf(rp, drawing=dp).run
    with ctx.engine.connect() as conn:
        rows = conn.exec_driver_sql(
            "SELECT requirement_scope, COUNT(*), COUNT(requirement_id) FROM analysis_results "
            "WHERE run_id = ? GROUP BY requirement_scope", (str(run.id),)).all()
        run_row = conn.exec_driver_sql("SELECT drawing_verdict, drawing_document_id FROM analysis_runs "
                                       "WHERE id = ?", (str(run.id),)).one()
    counts = {r[0]: (r[1], r[2]) for r in rows}
    assert counts["REPORT_LIMITS"] == (len(run.results), 0)
    assert counts["DRAWING_REQUIREMENTS"] == (len(run.drawing.results), len(run.drawing.results))
    assert run_row == ("OK", str(run.drawing.drawing.document_id))
    summary = next(s for s in service.recent_runs() if s.id == str(run.id))
    assert summary.program_verdict == "NOK" and summary.drawing_verdict == "OK"
    assert summary.result_count == len(run.results)  # report rows only, as before


def test_report_without_drawing_is_unchanged(s2_context, write_report):
    ctx, service = s2_context
    run = service.analyze_pdf(write_report("ok")).run
    assert run.drawing is None and "drawing" not in to_jsonable(run)
    assert next(s for s in service.recent_runs()).drawing_verdict is None


def test_unreadable_drawing_fails_closed_without_saving_a_run(s2_context, write_report, tmp_path):
    ctx, service = s2_context
    report = write_report("ok")
    out = service.analyze_pdf(report, drawing=report)  # a report is not a drawing
    assert out.status is JobStatus.FAILED and out.code == DrawingErrorCode.DRAWING_UNKNOWN_LAYOUT
    assert ctx.repository.list_runs() == []


def test_drawing_given_as_report_is_named(s2_context, write_pair):
    _ctx, service = s2_context
    _rp, dp = write_pair()
    out = service.analyze_pdf(dp)
    assert out.status is JobStatus.FAILED and out.code == DrawingErrorCode.DRAWING_GIVEN_AS_REPORT


def test_drawing_without_end_marker_is_not_coverage_verified(s2_context, write_pair):
    d, _r = drawing_scenario("stricter")
    d.include_end_marker = False
    _ctx, service = s2_context
    rp, dp = write_pair(drawing=d)
    run = service.analyze_pdf(rp, drawing=dp).run
    assert not run.drawing.drawing.coverage_verified
    assert run.drawing.scoped_verdict.verdict is not Verdict.OK


def test_ambiguous_or_differing_unit_stays_candidate():
    d = SyntheticDrawing(rows=[ReqRow("F_ALPHA", "MAG", "B", dfmt.ABSENT, "0.007", unit="mm")])
    pdf = extract_text(render_drawing(d))
    reader = detect_drawing(pdf)
    assert isinstance(reader, SyntheticDrawingReader)
    ex = reader.extract(pdf, __import__("uuid").uuid4())
    assert ex.requirements[0].verification_state is VerificationState.CANDIDATE
    assert any(w.startswith("UNIT_DIFFERS_FROM_TITLE_BLOCK") for w in ex.warnings)


def test_cancel_while_reading_drawing_saves_no_run(s2_context, write_pair):
    ctx, service = s2_context
    rp, dp = write_pair()
    token = CancelToken()
    out = service.analyze_pdf(rp, drawing=dp, cancel=token,
                              progress=lambda s: token.cancel() if s is Stage.READING_DRAWING else None)
    assert out.status is JobStatus.CANCELED and ctx.repository.list_runs() == []


def test_attach_drawing_creates_a_new_run_and_keeps_the_old_one(s2_context, write_pair):
    _ctx, service = s2_context
    rp, dp = write_pair("stricter")
    first = service.analyze_pdf(rp).run
    out = service.attach_drawing(str(first.id), dp)
    assert out.status is JobStatus.DONE and out.run.parent_run_id == first.id
    assert out.run.drawing.scoped_verdict.verdict is Verdict.NOK
    assert service.get_run(str(first.id)) == first and first.drawing is None
    assert [r.verdict for r in out.run.results] == [r.verdict for r in first.results]


def test_requirement_confirmation_creates_new_run_and_is_logged(s2_context, write_pair):
    ctx, service = s2_context
    rp, dp = write_pair("unverified", "tr")
    run = service.analyze_pdf(rp, drawing=dp).run
    assert run.drawing.scoped_verdict.verdict is Verdict.REVIEW_REQUIRED
    cand = next(r for r in run.drawing.requirements if r.verification_state is VerificationState.CANDIDATE)
    with pytest.raises(RequirementReviewError):
        service.confirm_requirement(str(run.id), cand.id, author=" ", reason="x")
    new, review = service.confirm_requirement(str(run.id), cand.id, author="Test", reason="checked on drawing")
    assert new.parent_run_id == run.id and review.new_run_id == new.id
    assert new.drawing.scoped_verdict.verdict is Verdict.OK
    assert new.human_disposition is HumanDisposition.PENDING
    assert service.get_run(str(run.id)) == run  # the earlier run is unchanged
    assert service.requirement_reviews([str(new.id)])[0].requirement_key == cand.key
    with pytest.raises(RequirementReviewError):  # already confirmed
        confirmed = next(r for r in new.drawing.requirements if r.key == cand.key)
        service.confirm_requirement(str(new.id), confirmed.id, author="Test", reason="again")
    with ctx.engine.begin() as conn, pytest.raises(Exception):
        conn.exec_driver_sql("DELETE FROM requirement_reviews")


def test_confirmation_is_reused_only_for_the_same_drawing_document(s2_context, write_pair):
    _ctx, service = s2_context
    rp, dp = write_pair("unverified", "en")
    run = service.analyze_pdf(rp, drawing=dp).run
    cand = next(r for r in run.drawing.requirements if r.verification_state is VerificationState.CANDIDATE)
    service.confirm_requirement(str(run.id), cand.id, author="T", reason="checked")
    again = service.analyze_pdf(rp, drawing=dp).run  # same drawing file
    assert again.drawing.scoped_verdict.verdict is Verdict.OK
    d, r = drawing_scenario("unverified", "en")
    d.notes = ["another drawing document"]
    rp2, dp2 = write_pair(drawing=d, report=r)
    other = service.analyze_pdf(rp2, drawing=dp2).run  # different drawing: not confirmed
    assert other.drawing.scoped_verdict.verdict is Verdict.REVIEW_REQUIRED


def test_conflicting_requirement_cannot_be_confirmed(s2_context, write_pair):
    from dataclasses import replace

    from gearinspect.app.drawings import original_requirements, rerun

    ctx, service = s2_context
    rp, dp = write_pair("stricter")
    run = service.analyze_pdf(rp, drawing=dp).run
    reqs = tuple(replace(r, verification_state=VerificationState.CONFLICT)
                 for r in original_requirements(run.drawing))
    conflicted = rerun(ctx.repository, run, drawing=(run.drawing.drawing, reqs))
    ctx.repository.save_run(conflicted)
    assert conflicted.drawing.scoped_verdict.verdict is Verdict.REVIEW_REQUIRED
    with pytest.raises(RequirementReviewError):
        service.confirm_requirement(str(conflicted.id), conflicted.drawing.requirements[0].id, author="T",
                                    reason="x")
    with pytest.raises(RequirementReviewError):  # VERIFIED by the format reader: nothing to confirm
        service.confirm_requirement(str(run.id), run.drawing.requirements[0].id, author="T", reason="x")


def test_value_correction_carries_and_reevaluates_the_drawing(s2_context, write_pair):
    _ctx, service = s2_context
    rp, dp = write_pair("stricter")
    run = service.analyze_pdf(rp, drawing=dp).run
    target = next(o for o in run.observations if o.parameter_id == "F_ALPHA")
    new = service.correct_value(str(run.id), target.id, raw_value="1", raw_unit="µm", decimal_separator=".",
                                author="T", reason="re-measured")
    assert new.drawing is not None and new.drawing.drawing == run.drawing.drawing
    assert {r.key for r in new.drawing.requirements} == {r.key for r in run.drawing.requirements}
    assert service.get_run(str(run.id)) == run


def test_excel_export_with_drawing_and_without(s2_context, write_pair, write_report, tmp_path):
    from openpyxl import load_workbook

    from gearinspect.reporting.excel import technical_sheets

    _ctx, service = s2_context
    rp, dp = write_pair("grade", "tr")
    run = service.analyze_pdf(rp, drawing=dp).run
    path = service.export_excel(str(run.id), tmp_path / "d.xlsx", "tr")
    wb = load_workbook(path)
    assert len(technical_sheets(wb)) == 8
    summary = {r[0].value: r[1].value for r in technical_sheets(wb)[0].iter_rows() if r[0].value}
    assert summary["Genel karar (rapor + resim)"].endswith("[NOK]")
    assert "S4 / S3" in summary["Ulaşılan sınıf (sınırlayan / hedef)"]
    assert "SENTETİK" in summary["Ulaşılan sınıf (sınırlayan / hedef)"]
    measurements = list(technical_sheets(wb)[2].iter_rows(values_only=True))
    assert len(measurements) == 1 + len(run.results) + len(run.drawing.results)
    scopes = [row[-4] for row in measurements[1:]]
    assert scopes.count("Teknik resim gereksinimleri") == len(run.drawing.results)
    plain = service.analyze_pdf(write_report("ok")).run
    wb2 = load_workbook(service.export_excel(str(plain.id), tmp_path / "p.xlsx", "tr"))
    header = [c.value for c in technical_sheets(wb2)[2][1]]
    assert "Gereksinim kapsamı" not in header  # report-only layout unchanged (see test_excel_export.py)


def test_drawing_examples_folder_matches_generator_and_verdicts(s2_context):
    expected = drawing_example_files()
    assert sorted(p.name for p in EXAMPLES_DIR.glob("*.pdf")) == sorted(expected), (
        "regenerate: python -m gearinspect.synthetic --examples examples --overwrite")
    for name, data in expected.items():
        assert (EXAMPLES_DIR / name).read_bytes() == data
    _ctx, service = s2_context
    for name, lang in DRAWING_EXAMPLES:
        stem = drawing_example_stem(name, lang)
        run = service.analyze_pdf(EXAMPLES_DIR / f"{stem}_REPORT.pdf", drawing=EXAMPLES_DIR / f"{stem}_DRAWING.pdf").run
        assert (run.scoped_verdict.verdict.value, run.drawing.scoped_verdict.verdict.value) == EXPECTED_VERDICTS[name]
    readme = (EXAMPLES_DIR.parent / "README.md").read_text(encoding="utf-8")
    assert "drawings/" in readme


def test_upgrade_from_s3_database_keeps_runs_and_adds_drawing_tables(tmp_path):
    from alembic import command
    from sqlalchemy import inspect

    from gearinspect.persistence.database import (
        _alembic_config,
        create_sqlite_engine,
        current_revision,
        head_revision,
        open_database,
    )
    from conftest import obs
    from gearinspect.domain.engine import analyze_report_limits
    from gearinspect.domain.models import NOMINAL_ONLY_POLICY, CoverageSpec
    from gearinspect.persistence.repository import Repository

    db = tmp_path / "s3.db"
    engine = create_sqlite_engine(db)
    cfg = _alembic_config()
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0003_ocr_pages")
    run = analyze_report_limits((obs("5"), obs("12", tooth=2)), policy=NOMINAL_ONLY_POLICY,
                                coverage=CoverageSpec(), is_synthetic=True)
    Repository(engine).save_run(run)
    engine.dispose()

    upgraded = open_database(db)
    assert current_revision(upgraded) == head_revision() == "0010_knowledge_base"
    repo = Repository(upgraded)
    assert repo.get_run_snapshot(run.id) == to_jsonable(run)
    tables = set(inspect(upgraded).get_table_names())
    assert {"requirement_reviews", "library_documents", "library_pages"} <= tables
    with upgraded.connect() as conn:
        scopes = conn.exec_driver_sql("SELECT DISTINCT requirement_scope FROM analysis_results").scalars().all()
    assert scopes == ["REPORT_LIMITS"]
    upgraded.dispose()


def test_reason_codes_for_s4_are_documented():
    text = (Path(__file__).resolve().parents[1] / "docs" / "DECISION_ENGINE.md").read_text(encoding="utf-8")
    for code in (ReasonCode.REVISION_UNKNOWN, ReasonCode.PART_MISMATCH, ReasonCode.UNVERIFIED_REQUIREMENT,
                 ReasonCode.MISSING_MEASUREMENT, ReasonCode.LIMIT_DIFFERENCE, ReasonCode.GEOMETRY_UNSUPPORTED,
                 ReasonCode.VALUE_KIND_MISMATCH, ReasonCode.PART_UNKNOWN):
        assert code.value in text, code
    assert MatchState.UNKNOWN.value in text


def test_explanation_mentions_drawing_scope_and_validation_accepts_its_verdicts(s2_context, write_pair):
    from gearinspect.ai.explanation import build_input, validate

    _ctx, service = s2_context
    rp, dp = write_pair("stricter", "tr")
    run = service.analyze_pdf(rp, drawing=dp).run
    text = service.explain(str(run.id), "tr")
    assert "Teknik resim gereksinimleri ayrıca değerlendirildi: UYGUN DEĞİL (NOK)" in text.summary
    data = build_input(run)
    assert data["drawing"]["drawing_verdict"] == "NOK" and data["drawing"]["overall_verdict"] == "NOK"
    answer = {"summary": "Report OK, drawing NOK.", "issues": [], "limitations": [], "citations": []}
    assert validate(answer, data) == []
    plain = service.analyze_pdf(rp).run
    assert "drawing" not in build_input(plain)
