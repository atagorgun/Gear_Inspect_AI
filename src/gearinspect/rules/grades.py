"""Achieved grade under one registered rule (docs/GEAR_RULES.md "Achieved grade").

For each characteristic (parameter + flank) the grades are tried from the most
to the least stringent, with the exact table bounds and the run's decision
policy; the tightest grade that every measured value satisfies is the achieved
grade. Values that cannot be relied on (unverified, conflicting, overlapping
uncertainty) leave a grade undecided; a grade is never interpolated or
extrapolated. The summary is a *scoped limiting grade*: it covers only the
characteristics that were evaluated and says whether the rule's mandatory set
was complete.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable

from gearinspect.domain.enums import Flank, GradeStatus, ReasonCode, RequirementScope, Verdict
from gearinspect.domain.evaluation import evaluate_against
from gearinspect.domain.models import DecisionPolicy, GradeResult, GradeSummary, Observation

from .registry import RuleRecord


def characteristic_grade(rule: RuleRecord, parameter_id: str, flank: Flank,
                         observations: list[Observation], policy: DecisionPolicy) -> GradeResult:
    ids = tuple(o.id for o in observations)
    prule = rule.parameter(parameter_id)
    if prule is None:
        return GradeResult(parameter_id=parameter_id, flank=flank, rule_id=rule.rule_id,
                           rule_version=rule.version, status=GradeStatus.UNSUPPORTED, grade=None,
                           observation_ids=ids, evaluated_bound=None,
                           reason_codes=(ReasonCode.UNSUPPORTED_RULE,))
    if any(o.value_kind is not prule.value_kind for o in observations):
        return GradeResult(parameter_id=parameter_id, flank=flank, rule_id=rule.rule_id,
                           rule_version=rule.version, status=GradeStatus.UNSUPPORTED, grade=None,
                           observation_ids=ids, evaluated_bound=None,
                           reason_codes=(ReasonCode.VALUE_KIND_MISMATCH,))
    undecided = False
    reasons: set[ReasonCode] = set()
    for grade in rule.grades:
        bound = rule.bound(grade, parameter_id)
        if bound is None:
            continue
        rows = [evaluate_against(o, bound, policy, scope=RequirementScope.DRAWING_REQUIREMENTS,
                                 compare_device=False) for o in observations]
        verdicts = {r.verdict for r in rows}
        if verdicts == {Verdict.OK}:
            return GradeResult(parameter_id=parameter_id, flank=flank, rule_id=rule.rule_id,
                               rule_version=rule.version, status=GradeStatus.GRADE, grade=grade,
                               observation_ids=ids, evaluated_bound=bound,
                               reason_codes=tuple(sorted(reasons, key=lambda r: r.value)),
                               tighter_grade_undecided=undecided, nominal_only=all(r.nominal_only for r in rows))
        if Verdict.NOK not in verdicts:
            undecided = True  # this grade can neither be claimed nor excluded
            for r in rows:
                if r.verdict is not Verdict.OK:
                    reasons.update(c for c in r.reason_codes if c is not ReasonCode.WITHIN_LIMIT)
    status = GradeStatus.INSUFFICIENT if undecided else GradeStatus.NO_SUPPORTED_GRADE
    return GradeResult(parameter_id=parameter_id, flank=flank, rule_id=rule.rule_id, rule_version=rule.version,
                       status=status, grade=None, observation_ids=ids, evaluated_bound=None,
                       reason_codes=tuple(sorted(reasons, key=lambda r: r.value)))


def achieved_grades(rule: RuleRecord, observations: Iterable[Observation], policy: DecisionPolicy, *,
                    target_grade: str | None, unsupported_reason: ReasonCode | None = None) -> GradeSummary:
    """Grades per characteristic and the scoped limiting grade (target kept separate)."""

    def summary(status: GradeStatus, limiting: str | None, complete: bool, missing: tuple[str, ...],
                results: tuple[GradeResult, ...], reasons: tuple[ReasonCode, ...]) -> GradeSummary:
        return GradeSummary(rule_id=rule.rule_id, rule_version=rule.version, standard=rule.standard,
                            edition=rule.edition, synthetic=rule.synthetic, status=status, limiting_grade=limiting,
                            target_grade=target_grade, complete=complete, missing_parameters=missing,
                            results=results, reason_codes=reasons)

    if unsupported_reason is not None:
        return summary(GradeStatus.UNSUPPORTED, None, False, (), (), (unsupported_reason,))
    groups: dict[tuple[str, Flank], list[Observation]] = defaultdict(list)
    for o in observations:
        if rule.parameter(o.parameter_id) is not None:
            groups[(o.parameter_id, o.flank)].append(o)
    results = tuple(characteristic_grade(rule, p, f, obs, policy)
                    for (p, f), obs in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1].value)))
    missing = tuple(sorted(rule.mandatory_parameters - {p for p, _f in groups}))
    statuses = {r.status for r in results}
    graded = [r for r in results if r.status is GradeStatus.GRADE]
    reasons: set[ReasonCode] = set()
    if missing:
        reasons.add(ReasonCode.INCOMPLETE_COVERAGE)
    if not results:
        return summary(GradeStatus.INSUFFICIENT, None, False, missing, results,
                       tuple(sorted(reasons | {ReasonCode.EMPTY_RESULT_SET}, key=lambda r: r.value)))
    if GradeStatus.NO_SUPPORTED_GRADE in statuses:
        return summary(GradeStatus.NO_SUPPORTED_GRADE, None, False, missing, results,
                       tuple(sorted(reasons, key=lambda r: r.value)))
    if not graded or statuses - {GradeStatus.GRADE}:
        # An undecided measured characteristic could be the limiting one: no limiting grade.
        return summary(GradeStatus.INSUFFICIENT, None, False, missing, results,
                       tuple(sorted(reasons, key=lambda r: r.value)))
    limiting = max((r.grade for r in graded), key=lambda g: rule.grades.index(g))  # least stringent
    complete = not missing
    if not complete:
        reasons.add(ReasonCode.INCOMPLETE_COVERAGE)
    return summary(GradeStatus.GRADE, limiting, complete, missing, results,
                   tuple(sorted(reasons, key=lambda r: r.value)))
