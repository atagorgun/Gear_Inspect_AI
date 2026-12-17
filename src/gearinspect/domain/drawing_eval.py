"""Drawing-requirement evaluation (DECISION_ENGINE.md steps 3 and 6).

The drawing scope is evaluated independently of the report limits, also when
the device reports OK. Report limits are never replaced or merged: a different
drawing limit is evaluated in its own row and the difference is listed.

Binding: a requirement applies to observations of the same parameter and
compatible flank (LEFT/RIGHT exact, BOTH -> LEFT/RIGHT/BOTH, NA -> NA, UNKNOWN
-> every flank but ambiguous). A row's comparison is shown, but it cannot be
relied on (REVIEW_REQUIRED) when the requirement is unverified, has no
evidence, conflicts with another requirement, names a different method or value
kind, or when part number / drawing revision are not confirmed to match.
Requirements without any measurement make the scope INSUFFICIENT_DATA unless a
confirmed violation exists (then NOK, gaps listed).
"""

from __future__ import annotations

from dataclasses import replace
from uuid import UUID

from .aggregation import aggregate
from .enums import (
    TRUSTED_VERIFICATION_STATES,
    DeviceVerdict,
    Flank,
    MatchState,
    ReasonCode,
    RequirementOrigin,
    RequirementScope,
    ValueKind,
    Verdict,
)
from .evaluation import evaluate_against
from .models import (
    AnalysisRun,
    Bound,
    CoverageSpec,
    DecisionPolicy,
    DrawingEvaluation,
    DrawingInfo,
    EvaluationResult,
    LimitDifference,
    Observation,
    ReportInfo,
    Requirement,
)
from .serialization import to_jsonable
from .validation import Issue

_COMPATIBLE = {
    Flank.LEFT: {Flank.LEFT},
    Flank.RIGHT: {Flank.RIGHT},
    Flank.BOTH: {Flank.LEFT, Flank.RIGHT, Flank.BOTH},
    Flank.NA: {Flank.NA},
}


def normalize_identifier(text: str | None) -> str | None:
    """Whitespace-collapsed identifier; case is kept (revision 'a' is not assumed to equal 'A')."""
    if text is None:
        return None
    value = " ".join(text.split())
    return value or None


def compare_identifier(report_value: str | None, drawing_value: str | None) -> MatchState:
    a, b = normalize_identifier(report_value), normalize_identifier(drawing_value)
    if a is None or b is None:
        return MatchState.UNKNOWN
    return MatchState.MATCH if a == b else MatchState.MISMATCH


def flank_matches(requirement: Flank, observation: Flank) -> bool:
    if requirement is Flank.UNKNOWN:
        return True
    return observation in _COMPATIBLE.get(requirement, set())


def _overlap(a: Requirement, b: Requirement) -> bool:
    if a.parameter_id != b.parameter_id:
        return False
    if Flank.UNKNOWN in (a.flank, b.flank):
        return True
    return bool(_COMPATIBLE.get(a.flank, set()) & _COMPATIBLE.get(b.flank, set()))


def _same_bound(a: Bound | None, b: Bound | None) -> bool:
    return _bound_key(a) == _bound_key(b)


def authority_conflicts(requirements: tuple[Requirement, ...]) -> set[UUID]:
    """Requirements that overlap another one with different limits (never pick the looser one)."""
    conflicting: set[UUID] = set()
    for i, a in enumerate(requirements):
        for b in requirements[i + 1:]:
            if _overlap(a, b) and (not _same_bound(a.bound, b.bound) or a.method != b.method):
                conflicting.update((a.id, b.id))
    return conflicting


def _bound_key(bound: Bound | None) -> object:
    """Limits only (the ``source`` scope of the bound is not part of the comparison)."""
    if bound is None:
        return None
    return to_jsonable((bound.limit_type, bound.lower, bound.upper))


def evaluate_drawing(
    observations: tuple[Observation, ...],
    report_results: tuple[EvaluationResult, ...],
    *,
    report_info: ReportInfo | None,
    report_coverage: CoverageSpec,
    policy: DecisionPolicy,
    drawing: DrawingInfo,
    requirements: tuple[Requirement, ...],
    blocking: dict[UUID, list[Issue]] | None = None,
) -> DrawingEvaluation:
    """Evaluate already-resolved ``requirements`` (bounds set or rule issues given in ``blocking``)."""
    blocking = blocking or {}
    part = compare_identifier(report_info.part_number_raw if report_info else None, drawing.part_number_raw)
    revision = compare_identifier(report_info.drawing_revision_raw if report_info else None, drawing.revision_raw)
    context: list[Issue] = []
    if part is MatchState.MISMATCH:
        context.append(Issue(ReasonCode.PART_MISMATCH, Verdict.REVIEW_REQUIRED))
    elif part is MatchState.UNKNOWN:
        context.append(Issue(ReasonCode.PART_UNKNOWN, Verdict.REVIEW_REQUIRED))
    if revision is MatchState.MISMATCH:
        context.append(Issue(ReasonCode.REVISION_CONFLICT, Verdict.REVIEW_REQUIRED))
    elif revision is MatchState.UNKNOWN:
        context.append(Issue(ReasonCode.REVISION_UNKNOWN, Verdict.REVIEW_REQUIRED))

    conflicts = authority_conflicts(requirements)
    report_by_obs = {r.observation_id: r for r in report_results}
    results: list[EvaluationResult] = []
    differences: list[LimitDifference] = []
    missing: list[str] = []
    for req in requirements:
        bound_obs = [o for o in observations if o.parameter_id == req.parameter_id and flank_matches(req.flank, o.flank)]
        if not bound_obs:
            missing.append(req.key)
            continue
        req_issues = list(context)
        if req.verification_state not in TRUSTED_VERIFICATION_STATES:
            req_issues.append(Issue(ReasonCode.UNVERIFIED_REQUIREMENT, Verdict.REVIEW_REQUIRED))
        if not req.evidence:
            req_issues.append(Issue(ReasonCode.MISSING_EVIDENCE, Verdict.REVIEW_REQUIRED))
        if req.id in conflicts:
            req_issues.append(Issue(ReasonCode.AUTHORITY_CONFLICT, Verdict.REVIEW_REQUIRED))
        if req.flank is Flank.UNKNOWN:
            req_issues.append(Issue(ReasonCode.AMBIGUOUS_SCOPE, Verdict.REVIEW_REQUIRED))
        for obs in bound_obs:
            issues = list(req_issues)
            if req.method is not None and obs.method != req.method:
                issues.append(Issue(ReasonCode.METHOD_MISMATCH, Verdict.REVIEW_REQUIRED))
            if (req.value_kind is not ValueKind.UNKNOWN and obs.value_kind is not ValueKind.UNKNOWN
                    and req.value_kind is not obs.value_kind):
                issues.append(Issue(ReasonCode.VALUE_KIND_MISMATCH, Verdict.REVIEW_REQUIRED))
            report = report_by_obs.get(obs.id)
            differs = (report is not None and req.bound is not None
                       and _bound_key(obs.report_bound) != _bound_key(req.bound))
            row = evaluate_against(obs, req.bound, policy, scope=RequirementScope.DRAWING_REQUIREMENTS,
                                   requirement_issues=issues, requirement_blocking=list(blocking.get(req.id, [])),
                                   compare_device=False, requirement_id=req.id,
                                   info_reasons=(ReasonCode.LIMIT_DIFFERENCE,) if differs else ())
            if (differs and report is not None and report.verdict is Verdict.NOK and row.verdict is Verdict.OK):
                # A verified, governing drawing requirement explains the report NOK for this row only.
                # The report-limit verdict and the human disposition are unchanged.
                row = replace(row, reason_codes=row.reason_codes + (ReasonCode.VERIFIED_OVERRIDE,))
            results.append(row)
            if differs and report is not None:
                differences.append(LimitDifference(
                    observation_id=obs.id, requirement_id=req.id, parameter_id=obs.parameter_id,
                    report_bound=obs.report_bound, drawing_bound=req.bound,
                    report_verdict=report.verdict, drawing_verdict=row.verdict))

    coverage = CoverageSpec(
        mandatory_parameters=frozenset(r.parameter_id for r in requirements),
        coverage_verified=drawing.coverage_verified and report_coverage.coverage_verified,
    )
    scoped = aggregate(tuple(results), scope=RequirementScope.DRAWING_REQUIREMENTS, coverage=coverage,
                       policy=policy, device_verdict=DeviceVerdict.UNKNOWN)
    if missing:
        reasons = set(scoped.reason_codes) | {ReasonCode.MISSING_MEASUREMENT, ReasonCode.INCOMPLETE_COVERAGE}
        verdict = scoped.verdict if scoped.verdict in (Verdict.NOK, Verdict.REVIEW_REQUIRED) else Verdict.INSUFFICIENT_DATA
        scoped = replace(scoped, verdict=verdict, reason_codes=tuple(sorted(reasons, key=lambda r: r.value)),
                         missing_parameters=tuple(sorted(set(scoped.missing_parameters) | set(missing))))
    if not requirements:
        scoped = replace(scoped, verdict=Verdict.INSUFFICIENT_DATA)
    return DrawingEvaluation(
        drawing=drawing, requirements=requirements, part_match=part, revision_match=revision,
        results=tuple(results), scoped_verdict=scoped, differences=tuple(differences),
        missing_requirements=tuple(missing),
    )


def requirement_from_rule(req: Requirement, bound: Bound | None, rule_id: str, rule_version: str) -> Requirement:
    return replace(req, bound=bound, rule_id=rule_id, rule_version=rule_version)


def is_rule_requirement(req: Requirement) -> bool:
    return req.origin is RequirementOrigin.DRAWING_RULE


__all__ = ["AnalysisRun", "compare_identifier", "evaluate_drawing", "flank_matches"]
