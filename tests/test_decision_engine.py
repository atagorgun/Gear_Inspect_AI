"""Deterministic decision tests mapped to docs/TEST_PLAN.md (S1 subset).

All values are SYNTHETIC fixtures, not standard tolerances.
"""

import dataclasses
from decimal import Decimal

import pytest
from conftest import interval, lower, obs, q, upper

from gearinspect.domain.aggregation import aggregate
from gearinspect.domain.engine import analyze_report_limits
from gearinspect.domain.enums import (
    BoundSide,
    DeviceVerdict,
    Flank,
    LimitType,
    ObservationScope,
    ReasonCode,
    RequirementScope,
    ValueKind,
    Verdict,
    VerificationState,
)
from gearinspect.domain.evaluation import evaluate_report_limits
from gearinspect.domain.models import (
    INTERVAL_GUARD_BAND_EXAMPLE_POLICY as GUARD,
    NOMINAL_ONLY_POLICY as NOMINAL,
    Bound,
    CoverageSpec,
)

VERIFIED_COVERAGE = CoverageSpec(mandatory_parameters=frozenset({"F_ALPHA"}), coverage_verified=True)


def run(*observations, policy=NOMINAL, coverage=VERIFIED_COVERAGE, device=DeviceVerdict.UNKNOWN):
    return analyze_report_limits(
        observations, policy=policy, coverage=coverage, device_verdict=device, is_synthetic=True
    )


# --- T01-T05 nominal comparisons ------------------------------------------------

def test_T01_below_upper_limit_is_nominal_ok():
    r = evaluate_report_limits(obs("8", bound=upper("10")), NOMINAL)
    assert r.nominal_verdict is Verdict.OK and r.verdict is Verdict.OK
    assert r.margin == q("2") and r.relevant_bound is BoundSide.UPPER
    assert r.excess is None and r.nominal_only
    assert ReasonCode.WITHIN_LIMIT in r.reason_codes


def test_T02_above_upper_limit_is_nok_with_excess():
    r = evaluate_report_limits(obs("12", bound=upper("10")), NOMINAL)
    assert r.verdict is Verdict.NOK
    assert r.excess == q("2")
    assert r.margin.value == Decimal("-0.002")
    assert r.normalized_value == q("12")  # signed value stored separately from margin
    assert ReasonCode.LIMIT_EXCEEDED in r.reason_codes


def test_T03_equality_passes_under_inclusive_rule():
    r = evaluate_report_limits(obs("10", bound=upper("10")), NOMINAL)
    assert r.verdict is Verdict.OK and r.margin.value == 0


def test_T04_signed_deviation_outside_symmetric_interval_is_nok():
    r = evaluate_report_limits(
        obs("-12", kind=ValueKind.SIGNED_DEVIATION, bound=interval("-10", "10")), NOMINAL
    )
    assert r.verdict is Verdict.NOK
    assert r.relevant_bound is BoundSide.LOWER
    assert r.excess == q("2")


def test_T04b_signed_value_inside_interval_is_ok():
    r = evaluate_report_limits(
        obs("-9", kind=ValueKind.SIGNED_DEVIATION, bound=interval("-10", "10")), NOMINAL
    )
    assert r.verdict is Verdict.OK and r.relevant_bound is BoundSide.LOWER and r.margin == q("1")


def test_T05_equivalent_units_are_compared_canonically():
    r = evaluate_report_limits(obs("0.012", "mm", bound=upper("10", "µm")), NOMINAL)
    assert r.verdict is Verdict.NOK and r.excess == q("2", "µm")


def test_lower_only_bound():
    assert evaluate_report_limits(obs("5", bound=lower("4")), NOMINAL).verdict is Verdict.OK
    assert evaluate_report_limits(obs("3", bound=lower("4")), NOMINAL).verdict is Verdict.NOK
    assert evaluate_report_limits(obs("4", bound=lower("4")), NOMINAL).verdict is Verdict.OK


# --- T06 / T16 missing data ------------------------------------------------------

def test_T06_missing_limit_is_insufficient_never_ok():
    for bound in (None, Bound(limit_type=LimitType.UNKNOWN),
                  Bound(limit_type=LimitType.UPPER_ONLY, upper=None)):
        r = evaluate_report_limits(obs("8", bound=bound), NOMINAL)
        assert r.verdict is Verdict.INSUFFICIENT_DATA
        assert ReasonCode.MISSING_REQUIREMENT in r.reason_codes
        assert r.nominal_verdict is None and r.margin is None
    assert run(obs("8", bound=None)).scoped_verdict.verdict is Verdict.INSUFFICIENT_DATA


def test_T06_unreadable_value_is_insufficient():
    r = evaluate_report_limits(
        obs(None, verification=VerificationState.UNREADABLE), NOMINAL
    )
    assert r.verdict in (Verdict.INSUFFICIENT_DATA, Verdict.REVIEW_REQUIRED)
    assert ReasonCode.UNREADABLE in r.reason_codes
    assert run(obs(None, verification=VerificationState.UNREADABLE)).scoped_verdict.verdict is not Verdict.OK


def test_T16_empty_dataset_is_never_ok():
    sv = run().scoped_verdict
    assert sv.verdict is Verdict.INSUFFICIENT_DATA
    assert ReasonCode.EMPTY_RESULT_SET in sv.reason_codes


def test_T16_missing_mandatory_measurement_is_insufficient():
    coverage = CoverageSpec(mandatory_parameters=frozenset({"F_ALPHA", "F_BETA"}), coverage_verified=True)
    sv = run(obs("8"), coverage=coverage).scoped_verdict
    assert sv.verdict is Verdict.INSUFFICIENT_DATA
    assert sv.missing_parameters == ("F_BETA",)
    assert ReasonCode.INCOMPLETE_COVERAGE in sv.reason_codes


def test_unverified_coverage_blocks_ok():
    sv = run(obs("8"), coverage=CoverageSpec(mandatory_parameters=frozenset({"F_ALPHA"}))).scoped_verdict
    assert sv.verdict is Verdict.INSUFFICIENT_DATA


def test_all_verified_ok_with_verified_coverage_is_scoped_ok():
    sv = run(obs("8"), obs("9", flank=Flank.LEFT)).scoped_verdict
    assert sv.verdict is Verdict.OK
    assert sv.scope is RequirementScope.REPORT_LIMITS  # report-only OK, not drawing conformity
    assert sv.nominal_only


# --- T17 invalid data ----------------------------------------------------------

def test_T17_negative_nonnegative_magnitude_is_invalid_not_abs():
    r = evaluate_report_limits(obs("-3", kind=ValueKind.NONNEGATIVE_MAGNITUDE), NOMINAL)
    assert r.verdict is Verdict.REVIEW_REQUIRED
    assert ReasonCode.INVALID_VALUE in r.reason_codes
    assert r.nominal_verdict is None
    assert run(obs("-3")).scoped_verdict.verdict is not Verdict.OK


def test_T17_inverted_bounds_invalid():
    r = evaluate_report_limits(
        obs("0", kind=ValueKind.SIGNED_DEVIATION, bound=interval("10", "-10")), NOMINAL
    )
    assert r.verdict is Verdict.REVIEW_REQUIRED and ReasonCode.INVALID_BOUNDS in r.reason_codes


def test_T17_inconsistent_limit_type_invalid():
    bound = Bound(limit_type=LimitType.UPPER_ONLY, lower=q("1"), upper=q("10"))
    r = evaluate_report_limits(obs("5", bound=bound), NOMINAL)
    assert r.verdict is Verdict.REVIEW_REQUIRED and ReasonCode.INVALID_BOUNDS in r.reason_codes


def test_unit_dimension_conflict():
    r = evaluate_report_limits(obs("5", bound=upper("10", "deg")), NOMINAL)
    assert r.verdict is Verdict.REVIEW_REQUIRED and ReasonCode.UNIT_CONFLICT in r.reason_codes


def test_missing_unit_never_inferred():
    o = dataclasses.replace(obs("8"), raw_unit=None)
    r = evaluate_report_limits(o, NOMINAL)
    assert r.verdict is not Verdict.OK and ReasonCode.MISSING_UNIT in r.reason_codes


@pytest.mark.parametrize("kind", [ValueKind.UNKNOWN])
def test_unknown_semantic_type_requires_review(kind):
    r = evaluate_report_limits(obs("8", kind=kind), NOMINAL)
    assert r.verdict is Verdict.REVIEW_REQUIRED and ReasonCode.SEMANTIC_TYPE_UNKNOWN in r.reason_codes


@pytest.mark.parametrize("kind", [ValueKind.GRADE, ValueKind.BOOLEAN])
def test_grade_and_boolean_explicitly_unsupported_in_s1(kind):
    r = evaluate_report_limits(obs("8", kind=kind), NOMINAL)
    assert r.verdict is Verdict.UNSUPPORTED and ReasonCode.UNSUPPORTED_RULE in r.reason_codes
    assert run(obs("8", kind=kind)).scoped_verdict.verdict is Verdict.INSUFFICIENT_DATA


# --- trust / provenance -----------------------------------------------------------

@pytest.mark.parametrize(
    ("verification", "reason"),
    [(VerificationState.CANDIDATE, ReasonCode.UNVERIFIED_VALUE),
     (VerificationState.CONFLICT, ReasonCode.VALUE_CONFLICT)],
)
def test_unverified_or_conflicting_values_never_ok(verification, reason):
    r = evaluate_report_limits(obs("8", verification=verification), NOMINAL)
    assert r.nominal_verdict is Verdict.OK  # computed for display only
    assert r.verdict is Verdict.REVIEW_REQUIRED and reason in r.reason_codes


def test_missing_evidence_blocks_ok():
    r = evaluate_report_limits(obs("8", with_evidence=False), NOMINAL)
    assert r.verdict is Verdict.REVIEW_REQUIRED and ReasonCode.MISSING_EVIDENCE in r.reason_codes


def test_ambiguous_flank_or_tooth_requires_review():
    for o in (obs("8", flank=Flank.UNKNOWN), obs("8", scope=ObservationScope.UNKNOWN),
              obs("8", scope=ObservationScope.TOOTH, tooth=None)):
        r = evaluate_report_limits(o, NOMINAL)
        assert r.verdict is Verdict.REVIEW_REQUIRED and ReasonCode.AMBIGUOUS_SCOPE in r.reason_codes


# --- T10 / T20 / T21 decision policy ---------------------------------------------

def test_T10_guard_band_overlap_requires_review():
    r = evaluate_report_limits(obs("9.5", uncertainty="1", bound=upper("10")), GUARD)
    assert r.nominal_verdict is Verdict.OK  # nominal kept separately
    assert r.policy_verdict is Verdict.REVIEW_REQUIRED and r.verdict is Verdict.REVIEW_REQUIRED
    assert ReasonCode.UNCERTAINTY_OVERLAP in r.reason_codes and not r.nominal_only


def test_T20_required_uncertainty_absent_gives_nominal_only_no_policy_ok():
    r = evaluate_report_limits(obs("5", bound=upper("10")), GUARD)
    assert r.nominal_verdict is Verdict.OK
    assert r.policy_verdict is Verdict.INSUFFICIENT_DATA
    assert ReasonCode.UNKNOWN_UNCERTAINTY in r.reason_codes
    assert run(obs("5"), policy=GUARD).scoped_verdict.verdict is not Verdict.OK


@pytest.mark.parametrize(
    ("value", "u", "bound", "expected"),
    [
        ("8", "1", upper("10"), Verdict.OK),          # y+U = 9 <= 10
        ("9", "1", upper("10"), Verdict.OK),          # y+U = 10 == H
        ("11", "1", upper("10"), Verdict.REVIEW_REQUIRED),  # y-U = 10, not > H
        ("12", "1", upper("10"), Verdict.NOK),        # y-U = 11 > 10
        ("6", "1", lower("5"), Verdict.OK),           # y-U = 5 >= L
        ("4", "0.5", lower("5"), Verdict.NOK),        # y+U = 4.5 < 5
        ("5.5", "1", lower("5"), Verdict.REVIEW_REQUIRED),
        ("-3", "1", interval("-5", "5"), Verdict.OK),  # signed, inside
        ("-7", "1", interval("-5", "5"), Verdict.NOK),  # disjoint below
        ("-5", "1", interval("-5", "5"), Verdict.REVIEW_REQUIRED),
        ("8", "0", upper("10"), Verdict.OK),           # U=0 explicitly stated
    ],
)
def test_T21_guard_band_signed_lower_upper(value, u, bound, expected):
    r = evaluate_report_limits(
        obs(value, kind=ValueKind.SIGNED_DEVIATION, uncertainty=u, bound=bound), GUARD
    )
    assert r.policy_verdict is expected and r.verdict is expected


def test_negative_uncertainty_invalid():
    r = evaluate_report_limits(obs("8", uncertainty="-1"), GUARD)
    assert r.verdict is Verdict.REVIEW_REQUIRED and ReasonCode.INVALID_VALUE in r.reason_codes


# --- T34 / T35 aggregation -------------------------------------------------------

def test_T34_device_disagreement_requires_review():
    r = evaluate_report_limits(obs("12", device=DeviceVerdict.OK), NOMINAL)
    assert r.nominal_verdict is Verdict.NOK  # the violation stays visible
    assert r.verdict is Verdict.REVIEW_REQUIRED
    assert ReasonCode.DEVICE_DISAGREEMENT in r.reason_codes
    assert run(obs("12", device=DeviceVerdict.OK)).scoped_verdict.verdict is Verdict.REVIEW_REQUIRED


def test_T34_disagreement_with_separate_confirmed_violation_is_nok():
    sv = run(obs("12", device=DeviceVerdict.OK),
             obs("13", flank=Flank.LEFT, device=DeviceVerdict.NOK)).scoped_verdict
    assert sv.verdict is Verdict.NOK
    assert ReasonCode.DEVICE_DISAGREEMENT in sv.reason_codes


def test_report_level_device_nok_blocks_scoped_ok():
    sv = run(obs("8"), device=DeviceVerdict.NOK).scoped_verdict
    assert sv.verdict is Verdict.REVIEW_REQUIRED
    assert ReasonCode.DEVICE_DISAGREEMENT in sv.reason_codes


def test_T35_confirmed_violation_with_incomplete_coverage_is_nok_and_lists_gaps():
    coverage = CoverageSpec(mandatory_parameters=frozenset({"F_ALPHA", "F_BETA"}), coverage_verified=False)
    sv = run(obs("12"), coverage=coverage).scoped_verdict
    assert sv.verdict is Verdict.NOK
    assert sv.missing_parameters == ("F_BETA",)
    assert ReasonCode.INCOMPLETE_COVERAGE in sv.reason_codes
    assert ReasonCode.LIMIT_EXCEEDED in sv.reason_codes


def test_aggregate_ignores_other_scope_rows():
    r = evaluate_report_limits(obs("8"), NOMINAL)
    sv = aggregate([r], scope=RequirementScope.DRAWING_REQUIREMENTS,
                   coverage=VERIFIED_COVERAGE, policy=NOMINAL)
    assert sv.verdict is Verdict.INSUFFICIENT_DATA and sv.result_count == 0


def test_review_beats_insufficient_and_nok_beats_review():
    sv = run(obs("8", bound=None), obs("8", verification=VerificationState.CANDIDATE, flank=Flank.LEFT)).scoped_verdict
    assert sv.verdict is Verdict.REVIEW_REQUIRED
    sv = run(obs("8", bound=None), obs("12", flank=Flank.LEFT)).scoped_verdict
    assert sv.verdict is Verdict.NOK


# --- immutability and determinism ---------------------------------------------

def test_records_are_immutable():
    o = obs("8")
    with pytest.raises(AttributeError):
        o.raw_value = "1"  # type: ignore[misc]
    run_ = run(o)
    with pytest.raises(AttributeError):
        run_.scoped_verdict = None  # type: ignore[misc]


def test_evaluation_is_deterministic():
    o = obs("12.4", bound=upper("10"))
    a, b = evaluate_report_limits(o, NOMINAL), evaluate_report_limits(o, NOMINAL)
    fields = ("verdict", "nominal_verdict", "policy_verdict", "margin", "relevant_bound", "reason_codes")
    assert all(getattr(a, f) == getattr(b, f) for f in fields)


def test_human_disposition_starts_pending_and_separate():
    run_ = run(obs("8"), device=DeviceVerdict.OK)
    assert run_.human_disposition.value == "PENDING"
    assert run_.device_verdict is DeviceVerdict.OK
    assert run_.scoped_verdict.verdict is Verdict.OK
