"""P4: numeric comparison / data state / final decision views, extended corrections, a tooth number
for a table column, confirming many values. Synthetic observations only."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

import pytest
from conftest import SYNTHETIC_DOC_ID, evidence, interval, obs, upper

from gearinspect.app import measurement_view as mv
from gearinspect.app.corrections import (
    KEEP,
    Changes,
    CorrectionError,
    assign_tooth,
    column_mates,
    confirm_values,
    correct_observation,
    manual_entries,
)
from gearinspect.domain.engine import analyze_report_limits
from gearinspect.domain.enums import CorrectionKind, DeviceVerdict, Flank, ObservationScope, VerificationState
from gearinspect.domain.models import NOMINAL_ONLY_POLICY, BBox, CoverageSpec, Document
from gearinspect.domain.serialization import to_jsonable

CANDIDATE = VerificationState.CANDIDATE


def _run(observations, device=DeviceVerdict.UNKNOWN):
    return analyze_report_limits(observations, policy=NOMINAL_ONLY_POLICY,
                                 coverage=CoverageSpec(mandatory_parameters=frozenset(), coverage_verified=True),
                                 device_verdict=device, is_synthetic=True)


def _views(observations):
    return mv.assess(to_jsonable(_run(observations)))


def test_example_from_the_request_total_profile_34_2_of_45():
    [v] = _views([obs("34.2", bound=upper("45"), tooth=None, verification=CANDIDATE)])
    assert v.numeric == mv.WITHIN and v.usage_pct == 76
    assert v.remaining == Decimal("0.0108")  # 10.8 µm in the canonical unit (mm)
    assert v.data == (mv.OCR_PENDING, mv.TOOTH_MISSING)
    assert v.final == "REVIEW"  # an OCR candidate is never OK, the numeric result is still shown


@pytest.mark.parametrize(("value", "bound", "numeric", "usage", "remaining", "exceeded"), [
    ("45", upper("45"), mv.WITHIN, 100, "0", None),  # on the limit passes (inclusive)
    ("45.1", upper("45"), mv.OUTSIDE, 100, None, "0.0001"),
    ("-32", interval("-32", "32"), mv.WITHIN, 100, "0", None),
    ("-33", interval("-32", "32"), mv.OUTSIDE, 103, None, "0.001"),
    ("-16", interval("-32", "32"), mv.WITHIN, 50, "0.016", None),
    ("0", interval("-32", "32"), mv.WITHIN, 0, "0.032", None),
])
def test_boundaries_signs_and_two_sided_limits(value, bound, numeric, usage, remaining, exceeded):
    from gearinspect.domain.enums import ValueKind

    [v] = _views([obs(value, bound=bound, kind=ValueKind.SIGNED_DEVIATION)])
    assert v.numeric == numeric and v.usage_pct == usage
    assert v.remaining == (Decimal(remaining) if remaining is not None else None)
    assert v.exceeded == (Decimal(exceeded) if exceeded is not None else None)


def test_units_are_converted_before_the_comparison():
    [a] = _views([obs("0.0342", "mm", bound=upper("45"))])
    [b] = _views([obs("34.2", "µm", bound=upper("0.045", "mm"))])
    expected = (mv.WITHIN, 76, Decimal("0.0108"))
    assert (a.numeric, a.usage_pct, a.remaining) == (b.numeric, b.usage_pct, b.remaining) == expected


def test_missing_limit_value_and_conflict_are_named_not_zero():
    views = _views([obs("3", bound=None), obs(None, verification=VerificationState.UNREADABLE),
                    obs(None, verification=VerificationState.CONFLICT)])
    assert [v.numeric for v in views] == [mv.NO_LIMIT, mv.NOT_READ, mv.NOT_READ]
    assert all(v.usage_pct is None and v.remaining is None for v in views)
    assert mv.CONFLICT in views[2].data
    s = mv.summarise(views)
    assert (s.within, s.outside, s.not_comparable) == (0, 0, 3)


def test_unverified_or_toothless_values_keep_their_numeric_result_and_the_summary_counts_it():
    views = _views([obs("5", tooth=None, verification=CANDIDATE), obs("11", verification=CANDIDATE),
                    obs("9")])
    assert [v.numeric for v in views] == [mv.WITHIN, mv.OUTSIDE, mv.WITHIN]
    assert [v.final for v in views] == ["REVIEW", "REVIEW", "SUITABLE"]
    s = mv.summarise(views)
    assert (s.total, s.within, s.outside, s.not_comparable, s.pending) == (3, 2, 1, 0, 2)


def test_device_info_never_guesses():
    snap = to_jsonable(_run([obs("5")]))
    info = mv.device_info(snap)
    assert info.device_verdict is None and info.detected_model is None and info.selected_brand is None
    assert mv.device_info(to_jsonable(_run([obs("5")], DeviceVerdict.NOK))).device_verdict == "NOK"


# -- corrections -------------------------------------------------------------------------------
@pytest.fixture
def repo(tmp_path):
    import hashlib
    from datetime import datetime, timezone

    from gearinspect.domain.enums import SourceKind
    from gearinspect.persistence.database import open_database
    from gearinspect.persistence.repository import Repository

    eng = open_database(tmp_path / "database" / "t.db")
    r = Repository(eng)
    r.add_document(Document(id=SYNTHETIC_DOC_ID, sha256=hashlib.sha256(b"x").hexdigest(), original_name="s.txt",
                            media_type="text/plain", size_bytes=1, source_kind=SourceKind.SYNTHETIC,
                            import_time=datetime(2026, 1, 1, tzinfo=timezone.utc)))
    yield r
    eng.dispose()


def _at(o, x0, y0):
    ev = replace(evidence(o.raw_value or ""), bbox=BBox(x0=Decimal(x0), y0=Decimal(y0), x1=Decimal(x0 + 20), y1=Decimal(y0 + 8)))
    return replace(o, evidence=(ev,))


def _table(repo):
    """Two columns (x 100 and x 140) of a profile table, left flank, tooth numbers not read."""
    rows = [("F_ALPHA", "30", upper("45")), ("FF_ALPHA", "20", upper("45"))]
    observations = [_at(obs(v, bound=b, parameter=p, tooth=None, flank=Flank.LEFT, verification=CANDIDATE), x, 50 + 10 * i)
                    for x in (100, 140) for i, (p, v, b) in enumerate(rows)]
    run = _run(observations)
    repo.save_run(run)
    return run


def test_correcting_the_tooth_number_makes_a_new_run_and_keeps_the_old(repo):
    run = _table(repo)
    target = run.observations[0]
    new_run, record = correct_observation(repo, run.id, target.id, Changes(tooth=26), author="Ayşe", reason="print")
    assert repo.get_run(run.id) == run  # the earlier version is kept unchanged
    assert new_run.parent_run_id == run.id and record.kind is CorrectionKind.DETAIL_CORRECTION
    changed = next(o for o in new_run.observations if o.id == record.new_observation.id)
    assert changed.tooth == 26 and changed.verification_state is CANDIDATE  # the value is not confirmed by this
    [view] = [v for v in mv.assess(to_jsonable(new_run)) if v.observation_id == str(changed.id)]
    assert mv.TOOTH_MISSING not in view.data and view.final == "REVIEW"


def test_confirming_after_the_tooth_number_gives_the_final_decision(repo):
    run = _table(repo)
    target = run.observations[0]
    run2, rec = correct_observation(repo, run.id, target.id, Changes(tooth=26), author="A", reason="r")
    run3, rec3 = correct_observation(repo, run2.id, rec.new_observation.id, Changes(confirm=True), author="A",
                                     reason="checked")
    assert rec3.kind is CorrectionKind.VALUE_CONFIRMATION
    [view] = [v for v in mv.assess(to_jsonable(run3)) if v.observation_id == str(rec3.new_observation.id)]
    assert view.final == "SUITABLE" and view.data == (mv.USER_VERIFIED,)
    assert [r.id for r in (run, run2, run3)] == [run.id, run2.parent_run_id and run2.id, run3.id]


def test_all_fields_can_be_corrected_and_are_kept_in_the_record(repo):
    run = _table(repo)
    t = run.observations[1]
    new_run, rec = correct_observation(
        repo, run.id, t.id,
        Changes(raw_value="21,5", raw_unit="µm", decimal_separator=",", tooth=14, flank="RIGHT", scope="TOOTH",
                parameter_id="F_ALPHA", limit_type="UPPER_ONLY", upper="50", limit_unit="µm"),
        author="Ayşe", reason="read from the print")
    new = rec.new_observation
    assert (new.raw_value, new.tooth, new.flank, new.parameter_id) == ("21,5", 14, Flank.RIGHT, "F_ALPHA")
    assert new.report_bound.upper.value == Decimal("0.050") and new.raw_label == t.raw_label
    assert new.verification_state is VerificationState.HUMAN_VERIFIED and rec.kind is CorrectionKind.VALUE_CORRECTION
    assert rec.old_observation == t and rec.author == "Ayşe" and rec.created_at.tzinfo is not None
    assert manual_entries(repo.corrections_for_runs(repo.run_lineage(new_run.id))) == {str(new.id)}
    [view] = [v for v in mv.assess(to_jsonable(new_run), manual_entries([rec])) if v.observation_id == str(new.id)]
    assert mv.MANUAL_ENTRY in view.data


@pytest.mark.parametrize("changes", [
    Changes(tooth=0), Changes(tooth=True), Changes(parameter_id="NOT_A_PARAMETER"),
    Changes(limit_type="INTERVAL", upper="5", limit_unit="µm"), Changes(raw_value=""),
    Changes(limit_type="INTERVAL", lower="5", upper="1", limit_unit="µm"), Changes(),
    Changes(scope="MEAN"),  # a tooth number on a mean value
])
def test_invalid_corrections_save_nothing(repo, changes):
    run = _table(repo)
    target = replace(run.observations[0])
    if changes.scope is not KEEP:
        run2, rec = correct_observation(repo, run.id, target.id, Changes(tooth=3), author="A", reason="r")
        run, target = run2, rec.new_observation
    before = len(repo.corrections_for_runs(repo.run_lineage(run.id)))
    with pytest.raises(CorrectionError):
        correct_observation(repo, run.id, target.id, changes, author="A", reason="r")
    assert len(repo.corrections_for_runs(repo.run_lineage(run.id))) == before


def test_a_tooth_number_is_given_to_one_column_only(repo):
    run = _table(repo)
    first = run.observations[0]
    mates = column_mates(run, first.id)
    assert {o.parameter_id for o in mates} == {"F_ALPHA", "FF_ALPHA"} and len(mates) == 2
    new_run, records = assign_tooth(repo, run.id, [o.id for o in mates], 26, author="A", reason="column 26")
    assert len(records) == 2 and {r.kind for r in records} == {CorrectionKind.TOOTH_ASSIGNMENT}
    teeth = sorted((o.evidence[0].bbox.x0, o.tooth) for o in new_run.observations)
    assert teeth == [(100, 26), (100, 26), (140, None), (140, None)]  # the other column is not touched
    other = [o.id for o in run.observations if o.evidence[0].bbox.x0 == 140]
    with pytest.raises(CorrectionError):  # not one column
        assign_tooth(repo, run.id, [first.id, other[0]], 26, author="A", reason="r")
    with pytest.raises(CorrectionError):  # the slot F_ALPHA LEFT 26 is already taken
        assign_tooth(repo, new_run.id, other, 26, author="A", reason="r")


def test_a_tooth_number_is_not_assigned_without_a_known_position(repo):
    o = obs("30", tooth=None, verification=CANDIDATE)  # evidence without a region
    run = _run([o])
    repo.save_run(run)
    assert column_mates(run, o.id) == []
    with pytest.raises(CorrectionError):
        assign_tooth(repo, run.id, [o.id], 1, author="A", reason="r")


def test_confirming_many_values_leaves_missing_information_missing(repo):
    run = _table(repo)
    ids = [o.id for o in run.observations]
    new_run, records = confirm_values(repo, run.id, ids, author="A", reason="checked against the print")
    assert len(records) == 4 and all(o.verification_state is VerificationState.HUMAN_VERIFIED
                                     for o in new_run.observations)
    assert all(o.tooth is None for o in new_run.observations)  # tooth numbers are not invented
    views = mv.assess(to_jsonable(new_run))
    assert all(v.final == "REVIEW" and mv.TOOTH_MISSING in v.data and mv.OCR_PENDING not in v.data for v in views)


def test_unread_or_conflicting_values_are_never_confirmed_in_bulk(repo):
    run = _run([obs("5", verification=CANDIDATE), obs(None, verification=VerificationState.UNREADABLE)])
    repo.save_run(run)
    with pytest.raises(CorrectionError):
        confirm_values(repo, run.id, [o.id for o in run.observations], author="A", reason="r")
    assert repo.corrections_for_runs([str(run.id)]) == []
    assert ObservationScope.TOOTH  # the enum is used by the fixtures above
