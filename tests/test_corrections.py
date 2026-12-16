"""S2: manual verification/correction creates a new run (T23); snapshots roundtrip."""

from __future__ import annotations

from decimal import Decimal

import pytest
import sqlalchemy as sa

from gearinspect.app.corrections import CorrectionError
from gearinspect.domain.enums import CorrectionKind, VerificationState, Verdict
from gearinspect.domain.models import AnalysisRun
from gearinspect.domain.serialization import from_jsonable, to_jsonable


def _imported(s2_context, write_report, name="nok", language="en"):
    ctx, service = s2_context
    return ctx, service, service.analyze_pdf(write_report(name, language)).run


def test_correction_creates_new_run_and_keeps_original_T23(s2_context, write_report):
    ctx, service, run = _imported(s2_context, write_report)
    before = ctx.repository.get_run_snapshot(run.id)
    target = run.observations[0]  # F_ALPHA R 12.4 µm > 10 -> NOK
    new = service.correct_value(str(run.id), target.id, raw_value="9,6", raw_unit="µm", decimal_separator=",",
                                author="Synthetic Tester", reason="re-read from source region")
    assert new.id != run.id and new.parent_run_id == run.id
    assert ctx.repository.get_run_snapshot(run.id) == before  # original unchanged
    assert ctx.repository.get_run(run.id) == run
    corrected = new.observations[0]
    assert corrected.id != target.id
    assert corrected.verification_state is VerificationState.HUMAN_VERIFIED
    assert corrected.raw_value == "9,6" and corrected.value.to("mm") == Decimal("0.0096")
    assert new.results[0].verdict is not Verdict.NOK
    # Other rows, device verdict, coverage, policy and report info are carried over.
    assert new.observations[1:] == run.observations[1:]
    assert (new.device_verdict, new.coverage, new.policy, new.report_info, new.document_id, new.is_synthetic) == (
        run.device_verdict, run.coverage, run.policy, run.report_info, run.document_id, run.is_synthetic)
    # FH_ALPHA is still a confirmed violation -> still NOK overall.
    assert new.scoped_verdict.verdict is Verdict.NOK
    (corr,) = ctx.repository.corrections_for_runs([str(new.id)])
    assert corr.kind is CorrectionKind.VALUE_CORRECTION
    assert corr.old_observation == target and corr.new_observation == corrected
    assert corr.author == "Synthetic Tester"
    assert ctx.repository.run_lineage(new.id) == [str(new.id), str(run.id)]


def test_confirmation_and_chained_corrections(s2_context, write_report):
    ctx, service, run = _imported(s2_context, write_report)
    a = service.confirm_value(str(run.id), run.observations[1].id, author="A", reason="checked")
    b = service.correct_value(str(a.id), a.observations[3].id, raw_value="-9", raw_unit="µm",
                              decimal_separator=".", author="B", reason="checked print")
    assert a.observations[1].verification_state is VerificationState.HUMAN_VERIFIED
    assert ctx.repository.run_lineage(b.id) == [str(b.id), str(a.id), str(run.id)]
    kinds = [c.kind for c in ctx.repository.corrections_for_runs(ctx.repository.run_lineage(b.id))]
    assert sorted(kinds) == [CorrectionKind.VALUE_CONFIRMATION, CorrectionKind.VALUE_CORRECTION]
    assert len(ctx.repository.list_runs()) == 3


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(raw_value="abc", raw_unit="µm", decimal_separator=".", author="A", reason="r"),
        dict(raw_value="9.5", raw_unit="parsec", decimal_separator=".", author="A", reason="r"),
        dict(raw_value="9.5", raw_unit="µm", decimal_separator=".", author="  ", reason="r"),
        dict(raw_value="9.5", raw_unit="µm", decimal_separator=".", author="A", reason=""),
        dict(raw_value="9,5", raw_unit="µm", decimal_separator=".", author="A", reason="r"),
    ],
)
def test_invalid_corrections_save_nothing(s2_context, write_report, kwargs):
    ctx, service, run = _imported(s2_context, write_report)
    with pytest.raises(CorrectionError):
        service.correct_value(str(run.id), run.observations[0].id, **kwargs)
    assert len(ctx.repository.list_runs()) == 1
    assert ctx.repository.corrections_for_runs([str(run.id)]) == []


def test_cannot_confirm_missing_value(s2_context, write_report):
    from gearinspect.synthetic import report_format as fmt
    from gearinspect.synthetic.generator import SyntheticReport, row

    ctx, service = s2_context
    report = SyntheticReport(rows=[row("F_ALPHA", "MAG", "8", "R", "", fmt.ABSENT, "10")], mandatory=("F_ALPHA",))
    path = write_report(report)
    run = service.analyze_pdf(path).run
    with pytest.raises(CorrectionError):
        service.confirm_value(str(run.id), run.observations[0].id, author="A", reason="r")
    fixed = service.correct_value(str(run.id), run.observations[0].id, raw_value="8", raw_unit="µm",
                                  decimal_separator=".", author="A", reason="value read from paper copy")
    assert fixed.results[0].verdict is Verdict.OK


def test_corrections_table_is_append_only(s2_context, write_report):
    ctx, service, run = _imported(s2_context, write_report)
    service.confirm_value(str(run.id), run.observations[1].id, author="A", reason="checked")
    with ctx.engine.begin() as conn, pytest.raises(sa.exc.DatabaseError):
        conn.execute(sa.text("UPDATE corrections SET author = 'X'"))
    with ctx.engine.begin() as conn, pytest.raises(sa.exc.DatabaseError):
        conn.execute(sa.text("DELETE FROM corrections"))


def test_snapshot_roundtrip(s2_context, write_report):
    _, _, run = _imported(s2_context, write_report, "disagreement", "tr")
    assert from_jsonable(AnalysisRun, to_jsonable(run)) == run


def test_s1_snapshot_without_report_info_still_loads(s2_context):
    ctx, service = s2_context
    demo = service.run_synthetic_demo()
    data = to_jsonable(demo)
    data.pop("report_info")
    assert from_jsonable(AnalysisRun, data) == demo
