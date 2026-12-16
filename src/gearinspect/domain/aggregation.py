"""Scoped aggregation of row results (DECISION_ENGINE.md step 5)."""

from __future__ import annotations

from .enums import DeviceVerdict, ReasonCode, RequirementScope, Verdict
from .models import CoverageSpec, DecisionPolicy, EvaluationResult, ScopedVerdict


def aggregate(
    results: tuple[EvaluationResult, ...] | list[EvaluationResult],
    *,
    scope: RequirementScope,
    coverage: CoverageSpec,
    policy: DecisionPolicy,
    device_verdict: DeviceVerdict = DeviceVerdict.UNKNOWN,
) -> ScopedVerdict:
    """Aggregate results belonging to ``scope`` only.

    Order: any confirmed NOK -> NOK (gaps still listed); otherwise any review ->
    REVIEW_REQUIRED; otherwise any missing/unsupported data or unverified
    coverage -> INSUFFICIENT_DATA; otherwise OK. An empty set is never OK.
    """
    rows = [r for r in results if r.requirement_scope is scope and r.verdict is not Verdict.NOT_APPLICABLE]
    reasons: set[ReasonCode] = set()
    blocking = tuple(r.id for r in rows if r.verdict is not Verdict.OK)
    for r in rows:
        if r.verdict is not Verdict.OK:
            reasons.update(r.reason_codes)
    reasons.discard(ReasonCode.WITHIN_LIMIT)

    present = {r.parameter_id for r in rows}
    missing = tuple(sorted(coverage.mandatory_parameters - present))
    if missing or not coverage.coverage_verified:
        reasons.add(ReasonCode.INCOMPLETE_COVERAGE)

    verdicts = {r.verdict for r in rows}
    if not rows:
        reasons.add(ReasonCode.EMPTY_RESULT_SET)
        verdict = Verdict.INSUFFICIENT_DATA
    elif Verdict.NOK in verdicts:
        verdict = Verdict.NOK
    elif Verdict.REVIEW_REQUIRED in verdicts:
        verdict = Verdict.REVIEW_REQUIRED
    elif verdicts & {Verdict.INSUFFICIENT_DATA, Verdict.UNSUPPORTED} or missing or not coverage.coverage_verified:
        verdict = Verdict.INSUFFICIENT_DATA
    else:
        verdict = Verdict.OK

    # Report-level device verdict: an unexplained disagreement blocks a scoped OK.
    if (device_verdict is DeviceVerdict.NOK and verdict is Verdict.OK) or (
        device_verdict is DeviceVerdict.OK and verdict is Verdict.NOK
    ):
        reasons.add(ReasonCode.DEVICE_DISAGREEMENT)
        if verdict is Verdict.OK:
            verdict = Verdict.REVIEW_REQUIRED

    return ScopedVerdict(
        verdict=verdict,
        scope=scope,
        reason_codes=tuple(sorted(reasons, key=lambda r: r.value)),
        blocking_result_ids=blocking,
        missing_parameters=missing,
        result_count=len(rows),
        nominal_only=all(r.nominal_only for r in rows) if rows else True,
        policy_id=policy.id,
        policy_version=policy.version,
    )
