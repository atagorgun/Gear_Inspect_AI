"""Semantic validation of observations and bounds (DECISION_ENGINE.md step 1).

Validation never drops a row. It returns issues that the evaluator turns into a
visible non-OK verdict. Issues are split in two groups:

* ``computation`` issues make a deterministic comparison impossible or
  meaningless (missing value, unknown semantic type, inverted bounds ...);
* ``trust`` issues allow the comparison to be computed for display but forbid
  relying on it (unverified value, missing evidence, ambiguous scope ...).
"""

from __future__ import annotations

from dataclasses import dataclass

from .enums import (
    TRUSTED_VERIFICATION_STATES,
    Flank,
    LimitType,
    ObservationScope,
    ReasonCode,
    ValueKind,
    Verdict,
    VerificationState,
)
from .models import Bound, Observation
from .quantities import Dimension, is_known_unit


@dataclass(frozen=True, slots=True)
class Issue:
    reason: ReasonCode
    verdict: Verdict  # REVIEW_REQUIRED, INSUFFICIENT_DATA or UNSUPPORTED


_NUMERIC_KINDS = frozenset(
    {ValueKind.ABSOLUTE_DIMENSION, ValueKind.SIGNED_DEVIATION, ValueKind.NONNEGATIVE_MAGNITUDE}
)
_MEASURABLE_DIMENSIONS = frozenset({Dimension.LENGTH, Dimension.ANGLE})


def _review(reason: ReasonCode) -> Issue:
    return Issue(reason, Verdict.REVIEW_REQUIRED)


def _insufficient(reason: ReasonCode) -> Issue:
    return Issue(reason, Verdict.INSUFFICIENT_DATA)


def computation_issues(obs: Observation) -> list[Issue]:
    """Issues that prevent a deterministic comparison of ``obs`` with its report bound."""
    return computation_issues_for(obs, obs.report_bound)


def computation_issues_for(obs: Observation, bound: Bound | None) -> list[Issue]:
    """Issues that prevent a deterministic comparison of ``obs`` with ``bound``."""
    if obs.value_kind in (ValueKind.GRADE, ValueKind.BOOLEAN):
        # Grade/boolean evaluation needs verified rules (S4); explicit unsupported.
        return [Issue(ReasonCode.UNSUPPORTED_RULE, Verdict.UNSUPPORTED)]

    issues: list[Issue] = []
    if obs.value is None:
        if obs.raw_value and not obs.raw_unit:
            # A value was printed but no unit: never inferred from magnitude.
            issues.append(_insufficient(ReasonCode.MISSING_UNIT))
        elif obs.raw_value and obs.raw_unit and not is_known_unit(obs.raw_unit):
            issues.append(_review(ReasonCode.UNIT_CONFLICT))
        elif obs.verification_state is VerificationState.UNREADABLE:
            issues.append(_insufficient(ReasonCode.UNREADABLE))
        else:
            issues.append(_insufficient(ReasonCode.MISSING_VALUE))
    else:
        if not obs.raw_unit:
            # The unit must come from the source; it is never inferred from magnitude.
            issues.append(_insufficient(ReasonCode.MISSING_UNIT))
        if obs.value.dimension not in _MEASURABLE_DIMENSIONS:
            issues.append(_review(ReasonCode.UNIT_CONFLICT))
        if obs.value_kind is ValueKind.NONNEGATIVE_MAGNITUDE and obs.value.value < 0:
            # A negative magnitude is invalid data; abs() is never applied.
            issues.append(_review(ReasonCode.INVALID_VALUE))
    if obs.value_kind not in _NUMERIC_KINDS:
        issues.append(_review(ReasonCode.SEMANTIC_TYPE_UNKNOWN))

    if obs.uncertainty is not None:
        if obs.uncertainty.value < 0:
            issues.append(_review(ReasonCode.INVALID_VALUE))
        if obs.value is not None and not obs.uncertainty.same_dimension(obs.value):
            issues.append(_review(ReasonCode.UNIT_CONFLICT))

    issues.extend(bound_issues(bound, obs))
    return issues


def bound_issues(bound: Bound | None, obs: Observation) -> list[Issue]:
    if bound is None or bound.limit_type is LimitType.UNKNOWN:
        return [_insufficient(ReasonCode.MISSING_REQUIREMENT)]
    if bound.limit_type is LimitType.BOOLEAN:
        return [Issue(ReasonCode.UNSUPPORTED_RULE, Verdict.UNSUPPORTED)]

    needs_lower = bound.limit_type in (LimitType.LOWER_ONLY, LimitType.INTERVAL)
    needs_upper = bound.limit_type in (LimitType.UPPER_ONLY, LimitType.INTERVAL)
    issues: list[Issue] = []
    if (needs_lower and bound.lower is None) or (needs_upper and bound.upper is None):
        # e.g. limit printed but unreadable: never zero-filled.
        issues.append(_insufficient(ReasonCode.MISSING_REQUIREMENT))
    if (not needs_lower and bound.lower is not None) or (not needs_upper and bound.upper is not None):
        issues.append(_review(ReasonCode.INVALID_BOUNDS))

    present = [q for q in (bound.lower, bound.upper) if q is not None]
    if len(present) == 2 and not present[0].same_dimension(present[1]):
        issues.append(_review(ReasonCode.UNIT_CONFLICT))
    elif bound.lower is not None and bound.upper is not None and bound.lower.value > bound.upper.value:
        issues.append(_review(ReasonCode.INVALID_BOUNDS))
    if obs.value is not None and any(not q.same_dimension(obs.value) for q in present):
        issues.append(_review(ReasonCode.UNIT_CONFLICT))
    return issues


def trust_issues(obs: Observation) -> list[Issue]:
    """Issues that forbid relying on an otherwise computable comparison."""
    issues: list[Issue] = []
    if obs.verification_state is VerificationState.CONFLICT:
        issues.append(_review(ReasonCode.VALUE_CONFLICT))
    elif obs.verification_state not in TRUSTED_VERIFICATION_STATES:
        issues.append(_review(ReasonCode.UNVERIFIED_VALUE))
    if not obs.evidence:
        issues.append(_review(ReasonCode.MISSING_EVIDENCE))
    if obs.scope is ObservationScope.UNKNOWN or obs.flank is Flank.UNKNOWN:
        issues.append(_review(ReasonCode.AMBIGUOUS_SCOPE))
    if obs.scope is ObservationScope.TOOTH and obs.tooth is None:
        issues.append(_review(ReasonCode.AMBIGUOUS_SCOPE))
    if obs.tooth is not None and obs.tooth < 1:
        issues.append(_review(ReasonCode.INVALID_VALUE))
    return issues


def worst_verdict(issues: list[Issue]) -> Verdict:
    """REVIEW_REQUIRED > INSUFFICIENT_DATA > UNSUPPORTED."""
    verdicts = {i.verdict for i in issues}
    for v in (Verdict.REVIEW_REQUIRED, Verdict.INSUFFICIENT_DATA, Verdict.UNSUPPORTED):
        if v in verdicts:
            return v
    raise ValueError("no issues")
