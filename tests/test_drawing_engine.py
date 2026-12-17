"""S4 drawing scope at domain level (SYNTHETIC values only; no real standard or drawing).

Covers T07-T10, T13, T16, T19-T22, T34-T36 for the drawing scope, plus
revision/part/method mismatch, unverified requirements and grade boundaries.
"""

from __future__ import annotations

import uuid
from dataclasses import replace

import pytest

from conftest import SYNTHETIC_DOC_ID, evidence, interval, obs, upper
from gearinspect.app.drawings import evaluate_run_drawing, original_requirements, with_drawing
from gearinspect.domain.engine import analyze_report_limits
from gearinspect.domain.enums import (
    DeviceVerdict,
    Flank,
    GearType,
    GradeStatus,
    HumanDisposition,
    LimitType,
    MatchState,
    ReasonCode,
    RequirementOrigin,
    RequirementScope,
    ValueKind,
    Verdict,
    VerificationState,
)
from gearinspect.domain.models import (
    INTERVAL_GUARD_BAND_EXAMPLE_POLICY,
    NOMINAL_ONLY_POLICY,
    Bound,
    CoverageSpec,
    DrawingInfo,
    ReportInfo,
    Requirement,
    RuleRef,
)
from gearinspect.domain.quantities import Quantity
from gearinspect.rules.grades import achieved_grades
from gearinspect.rules.registry import RuleRegistry, default_registry
from gearinspect.rules.synthetic import SYNTHETIC_GRADE_RULE

DRAWING_DOC = uuid.UUID("00000000-0000-4000-8000-0000000000d1")
SYNTH_REF = RuleRef(raw_text="GI-SYNTH-RULES-1 | 2026 | S3", standard="GI-SYNTH-RULES-1", edition="2026", grade="S3")


def dbound(lo: str | None, hi: str | None, unit: str = "µm") -> Bound:
    if lo is None:
        return Bound(limit_type=LimitType.UPPER_ONLY, upper=Quantity.of(hi, unit),
                     source=RequirementScope.DRAWING_REQUIREMENTS)
    return Bound(limit_type=LimitType.INTERVAL, lower=Quantity.of(lo, unit), upper=Quantity.of(hi, unit),
                 source=RequirementScope.DRAWING_REQUIREMENTS)


def req(parameter="F_ALPHA", hi="7", lo=None, *, flank=Flank.BOTH, kind=ValueKind.NONNEGATIVE_MAGNITUDE,
        state=VerificationState.VERIFIED, method=None, origin=RequirementOrigin.DRAWING_TABLE, key=None,
        with_evidence=True) -> Requirement:
    table = origin is RequirementOrigin.DRAWING_TABLE
    return Requirement(
        key=key or f"{parameter}|{flank.value}|{hi}|{lo}|{method}", parameter_id=parameter, flank=flank,
        value_kind=kind, bound=dbound(lo, hi) if table and hi is not None else None,
        raw_lower=lo, raw_upper=hi, raw_unit="µm", origin=origin, method=method,
        rule=SYNTH_REF if not table else None,
        evidence=(replace(evidence(f"{parameter} {lo or '-'} {hi}"), document_id=DRAWING_DOC),) if with_evidence
        else (),
        verification_state=state,
    )


def info(*, part="SYN-0001", revision="B", gear_type=GearType.HELICAL_EXTERNAL, rule=None,
         synthetic=True, coverage=True) -> DrawingInfo:
    return DrawingInfo(document_id=DRAWING_DOC, adapter_id="test", adapter_version="0", layout="T",
                       part_number_raw=part, revision_raw=revision, units_raw="µm", gear_type=gear_type,
                       synthetic_format=synthetic, coverage_verified=coverage, rule=rule)


def report_info(*, part="SYN-0001", revision="B") -> ReportInfo:
    return ReportInfo(adapter_id="t", adapter_version="0", layout="T", language="en", vendor=None,
                      part_number_raw=part, synthetic_format=True, drawing_revision_raw=revision)


def run_of(*observations, device=DeviceVerdict.UNKNOWN, policy=NOMINAL_ONLY_POLICY, synthetic=True,
           part="SYN-0001", revision="B", mandatory=None):
    return analyze_report_limits(
        observations, policy=policy,
        coverage=CoverageSpec(mandatory_parameters=frozenset(mandatory or {o.parameter_id for o in observations}),
                              coverage_verified=True),
        device_verdict=device, is_synthetic=synthetic, document_id=SYNTHETIC_DOC_ID,
        report_info=report_info(part=part, revision=revision))


def drawing_of(run, *requirements, **kw):
    return evaluate_run_drawing(run, kw.pop("drawing", None) or info(), tuple(requirements), **kw)


# -- T07 / T08: report and drawing are separate scopes ---------------------------------------------
def test_T07_report_nok_drawing_ok_is_not_an_automatic_approval():
    run = run_of(obs("12", device=DeviceVerdict.NOK), device=DeviceVerdict.NOK)
    d = drawing_of(run, req(hi="15"))
    assert run.scoped_verdict.verdict is Verdict.NOK
    assert d.scoped_verdict.verdict is Verdict.OK and d.scoped_verdict.scope is RequirementScope.DRAWING_REQUIREMENTS
    row = d.results[0]
    assert ReasonCode.VERIFIED_OVERRIDE in row.reason_codes and ReasonCode.LIMIT_DIFFERENCE in row.reason_codes
    combined = with_drawing(run, info(), (req(hi="15"),))
    assert combined.overall_verdict is Verdict.NOK  # a drawing never rescues a report NOK
    assert combined.human_disposition is HumanDisposition.PENDING
    assert combined.results == run.results  # report rows untouched


def test_T08_device_ok_stricter_drawing_fails():
    run = run_of(obs("8", device=DeviceVerdict.OK), device=DeviceVerdict.OK)
    d = drawing_of(run, req(hi="7"))
    assert run.scoped_verdict.verdict is Verdict.OK
    assert d.scoped_verdict.verdict is Verdict.NOK
    assert d.differences and d.differences[0].report_verdict is Verdict.OK
    assert d.differences[0].drawing_verdict is Verdict.NOK


# -- T09: revision and part identity -------------------------------------------------------------------
@pytest.mark.parametrize("report_rev,drawing_rev,match,reason", [
    ("A", "B", MatchState.MISMATCH, ReasonCode.REVISION_CONFLICT),
    (None, "B", MatchState.UNKNOWN, ReasonCode.REVISION_UNKNOWN),
    ("B", None, MatchState.UNKNOWN, ReasonCode.REVISION_UNKNOWN),
])
def test_T09_revision_mismatch_or_unknown_requires_review(report_rev, drawing_rev, match, reason):
    run = run_of(obs("5"), revision=report_rev)
    d = drawing_of(run, req(hi="7"), drawing=info(revision=drawing_rev))
    assert d.revision_match is match
    assert d.scoped_verdict.verdict is Verdict.REVIEW_REQUIRED and reason in d.scoped_verdict.reason_codes


def test_revision_text_is_compared_exactly_never_as_latest():
    run = run_of(obs("5"), revision=" B ")
    assert drawing_of(run, req(hi="7"), drawing=info(revision="B")).revision_match is MatchState.MATCH
    run = run_of(obs("5"), revision="b")  # case is part of the revision text: no guessing
    assert drawing_of(run, req(hi="7"), drawing=info(revision="B")).revision_match is MatchState.MISMATCH


@pytest.mark.parametrize("report_part,match,reason", [
    ("SYN-0002", MatchState.MISMATCH, ReasonCode.PART_MISMATCH),
    (None, MatchState.UNKNOWN, ReasonCode.PART_UNKNOWN),
])
def test_part_mismatch_or_unknown_requires_review(report_part, match, reason):
    run = run_of(obs("5"), part=report_part)
    d = drawing_of(run, req(hi="7"))
    assert d.part_match is match and reason in d.scoped_verdict.reason_codes
    assert d.scoped_verdict.verdict is Verdict.REVIEW_REQUIRED


# -- T10 / T20 / T21: policy applied to drawing rows -----------------------------------------------
def test_T10_interval_policy_on_drawing_row_requires_review():
    run = run_of(obs("9.5", uncertainty="1"), policy=INTERVAL_GUARD_BAND_EXAMPLE_POLICY)
    d = drawing_of(run, req(hi="10"))
    row = d.results[0]
    assert row.nominal_verdict is Verdict.OK and row.verdict is Verdict.REVIEW_REQUIRED
    assert d.scoped_verdict.verdict is Verdict.REVIEW_REQUIRED


def test_T20_uncertainty_absent_gives_nominal_only_not_policy_ok():
    run = run_of(obs("5"), policy=INTERVAL_GUARD_BAND_EXAMPLE_POLICY)
    row = drawing_of(run, req(hi="10")).results[0]
    assert row.nominal_verdict is Verdict.OK and row.verdict is not Verdict.OK


def test_T21_signed_interval_with_disjoint_uncertainty():
    o = obs("-12", kind=ValueKind.SIGNED_DEVIATION, parameter="FH_ALPHA", uncertainty="1",
            bound=interval("-14", "14"))
    run = run_of(o, policy=INTERVAL_GUARD_BAND_EXAMPLE_POLICY)
    row = drawing_of(run, req("FH_ALPHA", hi="10", lo="-10", kind=ValueKind.SIGNED_DEVIATION)).results[0]
    assert row.nominal_verdict is Verdict.NOK and row.verdict is Verdict.NOK  # [-13,-11] fully below -10


# -- T13 / T19 / grades -------------------------------------------------------------------------------
def test_T13_unsupported_standard_edition_computes_nothing():
    ref = RuleRef(raw_text="ISO 1328-1 | 2013 | 6", standard="ISO 1328-1", edition="2013", grade="6")
    run = run_of(obs("5"))
    rule_req = replace(req(origin=RequirementOrigin.DRAWING_RULE, hi=None), rule=ref)
    d = drawing_of(run, rule_req, drawing=info(rule=ref))
    assert d.results[0].verdict is Verdict.UNSUPPORTED and d.results[0].evaluated_bound is None
    assert d.scoped_verdict.verdict is not Verdict.OK
    assert d.grades.status is GradeStatus.UNSUPPORTED and d.grades.limiting_grade is None
    assert d.grades.target_grade == "6"
    assert run.scoped_verdict.verdict is Verdict.OK  # the report comparison still proceeds


def test_missing_edition_is_never_inferred():
    ref = RuleRef(raw_text="GI-SYNTH-RULES-1 | S3", standard="GI-SYNTH-RULES-1", edition=None, grade="S3")
    res = default_registry().resolve(ref, allow_synthetic=True, gear_type=GearType.HELICAL_EXTERNAL)
    assert res.rule is None and res.reason is ReasonCode.UNSUPPORTED_RULE


def test_synthetic_rule_refused_for_real_report_or_real_drawing():
    rule_req = req(origin=RequirementOrigin.DRAWING_RULE, hi=None)
    for run, drawing in ((run_of(obs("5"), synthetic=False), info(rule=SYNTH_REF)),
                         (run_of(obs("5")), info(rule=SYNTH_REF, synthetic=False))):
        d = drawing_of(run, rule_req, drawing=drawing)
        assert d.results[0].verdict is Verdict.UNSUPPORTED
        assert d.grades.status is GradeStatus.UNSUPPORTED


def test_validated_registry_is_empty_and_rules_cannot_be_mixed():
    assert RuleRegistry().validated_rules == ()
    with pytest.raises(ValueError):
        RuleRegistry(rules=(SYNTHETIC_GRADE_RULE,))


def test_spline_geometry_is_unsupported():
    run = run_of(obs("5"))
    d = drawing_of(run, req(origin=RequirementOrigin.DRAWING_RULE, hi=None),
                   drawing=info(rule=SYNTH_REF, gear_type=GearType.INVOLUTE_SPLINE))
    assert d.results[0].verdict is Verdict.UNSUPPORTED
    assert ReasonCode.GEOMETRY_UNSUPPORTED in d.results[0].reason_codes
    assert d.grades.status is GradeStatus.UNSUPPORTED


def _grade_obs(param, value, kind=ValueKind.NONNEGATIVE_MAGNITUDE):
    return obs(value, parameter=param, kind=kind, bound=None)


@pytest.mark.parametrize("example", SYNTHETIC_GRADE_RULE.reference_examples,
                         ids=lambda e: f"{e.parameter_id}={e.value}")
def test_grade_reference_examples_and_boundaries(example):
    kind = (ValueKind.SIGNED_DEVIATION if example.parameter_id == "FH_ALPHA"
            else ValueKind.NONNEGATIVE_MAGNITUDE)
    summary = achieved_grades(SYNTHETIC_GRADE_RULE, [_grade_obs(example.parameter_id, example.value, kind)],
                              NOMINAL_ONLY_POLICY, target_grade=None)
    result = next(r for r in summary.results if r.parameter_id == example.parameter_id)
    assert result.grade == example.expected_grade
    assert result.status is (GradeStatus.GRADE if example.expected_grade else GradeStatus.NO_SUPPORTED_GRADE)


def test_T19_stricter_grade_not_met_shows_achieved_and_keeps_target():
    observations = [_grade_obs("F_ALPHA", "7"), _grade_obs("F_BETA", "9"),
                    _grade_obs("FH_ALPHA", "-9", ValueKind.SIGNED_DEVIATION)]
    summary = achieved_grades(SYNTHETIC_GRADE_RULE, observations, NOMINAL_ONLY_POLICY, target_grade="S3")
    assert summary.status is GradeStatus.GRADE and summary.complete
    assert summary.limiting_grade == "S4" and summary.target_grade == "S3"
    assert {r.parameter_id: r.grade for r in summary.results} == {"F_ALPHA": "S3", "F_BETA": "S3",
                                                                    "FH_ALPHA": "S4"}


def test_grade_incomplete_lists_missing_characteristics():
    summary = achieved_grades(SYNTHETIC_GRADE_RULE, [_grade_obs("F_ALPHA", "3")], NOMINAL_ONLY_POLICY,
                              target_grade="S1")
    assert not summary.complete and set(summary.missing_parameters) == {"F_BETA", "FH_ALPHA"}


def test_grade_with_undecided_tighter_grade_reports_only_the_proven_grade():
    o = obs("4", uncertainty="1", bound=None)  # [3,5]: S1 (4) undecided, S2 (6) proven
    summary = achieved_grades(SYNTHETIC_GRADE_RULE, [o], INTERVAL_GUARD_BAND_EXAMPLE_POLICY, target_grade=None)
    result = summary.results[0]
    assert result.grade == "S2" and result.tighter_grade_undecided


def test_grade_with_no_proven_grade_and_undecided_policy_is_insufficient():
    o = obs("15", uncertainty="1", bound=None)  # [14,16] straddles the loosest limit 15
    summary = achieved_grades(SYNTHETIC_GRADE_RULE, [o], INTERVAL_GUARD_BAND_EXAMPLE_POLICY, target_grade=None)
    assert summary.results[0].status is GradeStatus.INSUFFICIENT
    assert summary.status is GradeStatus.INSUFFICIENT and summary.limiting_grade is None


# -- T16 / T35 / T36 / T34 ----------------------------------------------------------------------------
def test_T16_missing_required_measurement_blocks_ok():
    run = run_of(obs("5"))
    d = drawing_of(run, req(hi="7"), req("FP_SINGLE", hi="6"))
    assert d.scoped_verdict.verdict is Verdict.INSUFFICIENT_DATA
    assert d.missing_requirements and d.missing_requirements[0].startswith("FP_SINGLE")
    assert ReasonCode.MISSING_MEASUREMENT in d.scoped_verdict.reason_codes


def test_T35_confirmed_violation_with_missing_coverage_is_nok_and_lists_missing():
    run = run_of(obs("9"))
    d = drawing_of(run, req(hi="7"), req("FP_SINGLE", hi="6"))
    assert d.scoped_verdict.verdict is Verdict.NOK
    assert any(k.startswith("FP_SINGLE") for k in d.missing_requirements)


def test_T36_incompatible_sources_review_without_picking_the_looser():
    run = run_of(obs("8"))
    d = drawing_of(run, req(hi="7", flank=Flank.BOTH), req(hi="9", flank=Flank.RIGHT))
    assert d.scoped_verdict.verdict is Verdict.REVIEW_REQUIRED
    assert all(r.verdict is Verdict.REVIEW_REQUIRED for r in d.results)
    assert all(ReasonCode.AUTHORITY_CONFLICT in r.reason_codes for r in d.results)


def test_T34_device_disagreement_stays_on_report_rows_only():
    run = run_of(obs("12", device=DeviceVerdict.OK), device=DeviceVerdict.OK)
    assert run.scoped_verdict.verdict is Verdict.REVIEW_REQUIRED  # report: disagreement, needs review
    d = drawing_of(run, req(hi="15"))
    assert d.results[0].verdict is Verdict.OK  # drawing scope evaluated independently
    assert ReasonCode.DEVICE_DISAGREEMENT not in d.results[0].reason_codes
    assert with_drawing(run, info(), (req(hi="15"),)).overall_verdict is Verdict.REVIEW_REQUIRED


# -- verification state, method, value kind, evidence ----------------------------------------------
@pytest.mark.parametrize("state", [VerificationState.CANDIDATE, VerificationState.UNREADABLE,
                                   VerificationState.CONFLICT])
def test_unverified_requirement_never_supports_ok(state):
    run = run_of(obs("5"))
    d = drawing_of(run, req(hi="7", state=state))
    assert d.scoped_verdict.verdict is Verdict.REVIEW_REQUIRED
    assert ReasonCode.UNVERIFIED_REQUIREMENT in d.results[0].reason_codes


def test_requirement_without_evidence_never_supports_ok():
    d = drawing_of(run_of(obs("5")), req(hi="7", with_evidence=False))
    assert d.scoped_verdict.verdict is not Verdict.OK


def test_confirmation_applies_only_to_the_exact_requirement_key():
    run = run_of(obs("5"))
    candidate = req(hi="7", state=VerificationState.CANDIDATE, key="F_ALPHA|B|abc")
    assert drawing_of(run, candidate, confirmed_keys=frozenset({"F_ALPHA|B|other"})).scoped_verdict.verdict \
        is Verdict.REVIEW_REQUIRED
    d = drawing_of(run, candidate, confirmed_keys=frozenset({"F_ALPHA|B|abc"}))
    assert d.scoped_verdict.verdict is Verdict.OK
    assert d.requirements[0].verification_state is VerificationState.HUMAN_VERIFIED
    conflict = replace(candidate, verification_state=VerificationState.CONFLICT)
    assert drawing_of(run, conflict, confirmed_keys=frozenset({"F_ALPHA|B|abc"})).scoped_verdict.verdict \
        is Verdict.REVIEW_REQUIRED  # a conflict cannot be confirmed away


def test_method_mismatch_requires_review():
    d = drawing_of(run_of(obs("5")), req(hi="7", method="M2"))
    assert d.scoped_verdict.verdict is Verdict.REVIEW_REQUIRED
    assert ReasonCode.METHOD_MISMATCH in d.results[0].reason_codes


def test_value_kind_mismatch_requires_review():
    d = drawing_of(run_of(obs("5")), req(hi="7", lo="-7", kind=ValueKind.SIGNED_DEVIATION))
    assert ReasonCode.VALUE_KIND_MISMATCH in d.results[0].reason_codes
    assert d.scoped_verdict.verdict is Verdict.REVIEW_REQUIRED


def test_unknown_flank_binds_but_is_ambiguous():
    d = drawing_of(run_of(obs("5")), req(hi="7", flank=Flank.UNKNOWN))
    assert d.results and d.scoped_verdict.verdict is not Verdict.OK


def test_flank_specific_requirement_binds_only_its_flank():
    run = run_of(obs("5", flank=Flank.LEFT, tooth=1), obs("8", flank=Flank.RIGHT, tooth=1))
    d = drawing_of(run, req(hi="7", flank=Flank.LEFT))
    assert len(d.results) == 1 and d.results[0].verdict is Verdict.OK


def test_drawing_bounds_are_tagged_with_drawing_scope():
    with pytest.raises(ValueError):
        replace(req(hi="7"), bound=upper("7"))  # report-scope bound cannot be a drawing requirement


def test_requirement_evidence_names_the_drawing_document():
    d = drawing_of(run_of(obs("5")), req(hi="7"))
    assert d.requirements[0].evidence[0].document_id == DRAWING_DOC
    assert d.results[0].requirement_id == d.requirements[0].id


# -- T22 / immutability ------------------------------------------------------------------------------
def test_T22_no_automatic_release_and_overall_verdict_rule():
    run = run_of(obs("5"))
    combined = with_drawing(run, info(), (req(hi="7"),))
    assert combined.overall_verdict is Verdict.OK
    assert combined.human_disposition is HumanDisposition.PENDING  # OK is never a release


def test_rule_bounds_are_reapplied_from_the_registry_not_stored_as_read():
    run = run_of(obs("5"))
    combined = with_drawing(run, info(rule=SYNTH_REF), (req(origin=RequirementOrigin.DRAWING_RULE, hi=None),))
    resolved = combined.drawing.requirements[0]
    assert resolved.bound is not None and resolved.rule_id == SYNTHETIC_GRADE_RULE.rule_id
    original = original_requirements(combined.drawing)[0]
    assert original.bound is None and original.rule_id is None
