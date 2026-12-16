"""Deterministic report-limit evaluation (DECISION_ENGINE.md steps 2 and 4).

Pure functions only. No standard formulas: limits are exactly those supplied
with the observation (report limits). Bounds are inclusive.
"""

from __future__ import annotations

from decimal import Decimal

from .enums import (
    BoundSide,
    DeviceVerdict,
    PolicyKind,
    ReasonCode,
    RequirementScope,
    Verdict,
)
from .models import Bound, DecisionPolicy, EvaluationResult, Observation
from .quantities import EXACT, Quantity
from .validation import computation_issues, trust_issues, worst_verdict

_DEVICE_TO_VERDICT = {DeviceVerdict.OK: Verdict.OK, DeviceVerdict.NOK: Verdict.NOK}


def _margins(y: Decimal, bound: Bound) -> dict[BoundSide, Decimal]:
    margins: dict[BoundSide, Decimal] = {}
    if bound.upper is not None:
        margins[BoundSide.UPPER] = EXACT.subtract(bound.upper.value, y)
    if bound.lower is not None:
        margins[BoundSide.LOWER] = EXACT.subtract(y, bound.lower.value)
    return margins


def nominal_compare(value: Quantity, bound: Bound) -> tuple[Verdict, Quantity, BoundSide]:
    """Compare a validated value with a validated bound. Equality passes.

    Returns (verdict, margin to the relevant bound, relevant side). For an
    interval the relevant bound is the one with the smallest margin.
    """
    margins = _margins(value.value, bound)
    # Deterministic tie-break: UPPER before LOWER.
    side = min(margins, key=lambda s: (margins[s], 0 if s is BoundSide.UPPER else 1))
    verdict = Verdict.OK if all(m >= 0 for m in margins.values()) else Verdict.NOK
    return verdict, Quantity(margins[side], value.unit), side


def guard_band_compare(value: Quantity, uncertainty: Quantity, bound: Bound) -> Verdict:
    """Example interval policy: compare [y-U, y+U] with the limits.

    Upper H: OK if y+U<=H, NOK if y-U>H, else REVIEW_REQUIRED.
    Lower L: OK if y-U>=L, NOK if y+U<L, else REVIEW_REQUIRED.
    Two-sided: OK if the interval is inside, NOK if disjoint, else review.
    """
    lo = EXACT.subtract(value.value, uncertainty.value)
    hi = EXACT.add(value.value, uncertainty.value)
    per_side: list[Verdict] = []
    if bound.upper is not None:
        h = bound.upper.value
        per_side.append(Verdict.OK if hi <= h else Verdict.NOK if lo > h else Verdict.REVIEW_REQUIRED)
    if bound.lower is not None:
        low = bound.lower.value
        per_side.append(Verdict.OK if lo >= low else Verdict.NOK if hi < low else Verdict.REVIEW_REQUIRED)
    if Verdict.NOK in per_side:
        return Verdict.NOK
    if Verdict.REVIEW_REQUIRED in per_side:
        return Verdict.REVIEW_REQUIRED
    return Verdict.OK


def _ordered(reasons: list[ReasonCode]) -> tuple[ReasonCode, ...]:
    seen: dict[ReasonCode, None] = {}
    for r in reasons:
        seen.setdefault(r, None)
    return tuple(seen)


def evaluate_report_limits(obs: Observation, policy: DecisionPolicy) -> EvaluationResult:
    """Evaluate one observation against its own report limits under ``policy``."""
    reasons: list[ReasonCode] = []
    blocking = computation_issues(obs)
    trust = trust_issues(obs)

    nominal: Verdict | None = None
    policy_verdict: Verdict | None = None
    margin: Quantity | None = None
    side: BoundSide | None = None

    if blocking:
        computed = worst_verdict(blocking)
        reasons.extend(i.reason for i in blocking)
    else:
        assert obs.value is not None and obs.report_bound is not None
        nominal, margin, side = nominal_compare(obs.value, obs.report_bound)
        reasons.append(ReasonCode.WITHIN_LIMIT if nominal is Verdict.OK else ReasonCode.LIMIT_EXCEEDED)
        if policy.kind is PolicyKind.NOMINAL_ONLY:
            computed = nominal
        elif obs.uncertainty is None:
            # Unknown uncertainty never equals zero: no policy verdict possible.
            policy_verdict = Verdict.INSUFFICIENT_DATA
            reasons.append(ReasonCode.UNKNOWN_UNCERTAINTY)
            computed = policy_verdict
        else:
            policy_verdict = guard_band_compare(obs.value, obs.uncertainty, obs.report_bound)
            if policy_verdict is Verdict.REVIEW_REQUIRED:
                reasons.append(ReasonCode.UNCERTAINTY_OVERLAP)
            computed = policy_verdict

    final = computed
    device = _DEVICE_TO_VERDICT.get(obs.device_result)
    if device is not None and computed in (Verdict.OK, Verdict.NOK) and device is not computed:
        # Unexplained disagreement with the device: investigate, never pick a side.
        reasons.append(ReasonCode.DEVICE_DISAGREEMENT)
        final = Verdict.REVIEW_REQUIRED
    if trust and final in (Verdict.OK, Verdict.NOK, Verdict.INSUFFICIENT_DATA):
        reasons.extend(i.reason for i in trust)
        final = Verdict.REVIEW_REQUIRED
    elif trust:
        reasons.extend(i.reason for i in trust)

    return EvaluationResult(
        observation_id=obs.id,
        parameter_id=obs.parameter_id,
        requirement_scope=RequirementScope.REPORT_LIMITS,
        normalized_value=obs.value,
        evaluated_bound=obs.report_bound,
        nominal_verdict=nominal,
        policy_verdict=policy_verdict,
        verdict=final,
        margin=margin,
        relevant_bound=side,
        nominal_only=policy.kind is PolicyKind.NOMINAL_ONLY,
        device_result=obs.device_result,
        reason_codes=_ordered(reasons),
        policy_id=policy.id,
        policy_version=policy.version,
    )
