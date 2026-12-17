"""Drawing evaluation for a run: confirmations, rule resolution, binding and grades.

Order: reuse human confirmations of this exact drawing (document + requirement
key) -> resolve RULE requirements through the rule registry (exact standard and
edition; synthetic rules only for synthetic report AND drawing) -> evaluate the
drawing scope -> achieved grade for the drawing's tolerance basis.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from uuid import UUID

from gearinspect.domain.drawing_eval import evaluate_drawing
from gearinspect.domain.engine import analyze_report_limits
from gearinspect.domain.enums import GradeStatus, ReasonCode, RequirementOrigin, Verdict, VerificationState
from gearinspect.domain.models import (
    AnalysisRun,
    DrawingEvaluation,
    DrawingInfo,
    GradeSummary,
    Observation,
    Requirement,
    RequirementReview,
)
from gearinspect.persistence.repository import Repository
from gearinspect.domain.validation import Issue
from gearinspect.rules.grades import achieved_grades
from gearinspect.rules.registry import RuleRegistry, default_registry


def _unsupported_summary(info: DrawingInfo, reason: ReasonCode) -> GradeSummary:
    ref = info.rule
    return GradeSummary(rule_id="", rule_version="", standard=(ref.standard or "") if ref else "",
                        edition=(ref.edition or "") if ref else "", synthetic=False,
                        status=GradeStatus.UNSUPPORTED, limiting_grade=None,
                        target_grade=ref.grade if ref else None, complete=False, missing_parameters=(),
                        results=(), reason_codes=(reason,))


def evaluate_run_drawing(run: AnalysisRun, info: DrawingInfo, requirements: tuple[Requirement, ...], *,
                         confirmed_keys: frozenset[str] = frozenset(),
                         registry: RuleRegistry | None = None) -> DrawingEvaluation:
    registry = registry or default_registry()
    allow_synthetic = run.is_synthetic and info.synthetic_format
    reqs: list[Requirement] = []
    blocking: dict[UUID, list[Issue]] = {}
    for req in requirements:
        if req.key in confirmed_keys and req.verification_state is not VerificationState.CONFLICT:
            req = replace(req, verification_state=VerificationState.HUMAN_VERIFIED)
        if req.origin is RequirementOrigin.DRAWING_RULE:
            res = registry.resolve(req.rule, allow_synthetic=allow_synthetic, gear_type=info.gear_type)
            grade = req.rule.grade if req.rule else None
            bound = res.rule.bound(grade, req.parameter_id) if res.rule is not None and grade else None
            if res.reason is not None or bound is None:
                reason = res.reason or ReasonCode.UNSUPPORTED_RULE
                blocking[req.id] = [Issue(reason, Verdict.UNSUPPORTED)]
            else:
                assert res.rule is not None
                req = replace(req, bound=bound, rule_id=res.rule.rule_id, rule_version=res.rule.version)
        reqs.append(req)
    evaluation = evaluate_drawing(run.observations, run.results, report_info=run.report_info,
                                  report_coverage=run.coverage, policy=run.policy, drawing=info,
                                  requirements=tuple(reqs), blocking=blocking)
    grades: GradeSummary | None = None
    if info.rule is not None:
        res = registry.resolve(info.rule, allow_synthetic=allow_synthetic, gear_type=info.gear_type)
        if res.rule is None:
            grades = _unsupported_summary(info, res.reason or ReasonCode.UNSUPPORTED_RULE)
        else:
            grades = achieved_grades(res.rule, run.observations, run.policy, target_grade=info.rule.grade,
                                     unsupported_reason=res.reason)
    return replace(evaluation, grades=grades)


def with_drawing(run: AnalysisRun, info: DrawingInfo, requirements: tuple[Requirement, ...], *,
                 confirmed_keys: frozenset[str] = frozenset(), registry: RuleRegistry | None = None) -> AnalysisRun:
    return replace(run, drawing=evaluate_run_drawing(run, info, requirements, confirmed_keys=confirmed_keys,
                                                     registry=registry))


def original_requirements(evaluation: DrawingEvaluation) -> tuple[Requirement, ...]:
    """Requirements as read (rule bounds and confirmations are re-applied on every evaluation)."""
    out = []
    for r in evaluation.requirements:
        if r.origin is RequirementOrigin.DRAWING_RULE:
            r = replace(r, bound=None, rule_id=None, rule_version=None)
        out.append(r)
    return tuple(out)


class RequirementReviewError(ValueError):
    """Raised for an invalid requirement confirmation (nothing is saved)."""


def rerun(repo: Repository, run: AnalysisRun, observations: tuple[Observation, ...] | None = None, *,
          drawing: tuple[DrawingInfo, tuple[Requirement, ...]] | None = None) -> AnalysisRun:
    """New run from ``run`` (parent link kept): report limits re-evaluated, drawing carried or replaced.

    Requirement confirmations of the drawing document are re-applied from the append-only log.
    """
    new_run = analyze_report_limits(
        observations if observations is not None else run.observations,
        policy=run.policy, coverage=run.coverage, device_verdict=run.device_verdict,
        is_synthetic=run.is_synthetic, document_id=run.document_id, parent_run_id=run.id,
        report_info=run.report_info,
    )
    if drawing is None and run.drawing is not None:
        drawing = (run.drawing.drawing, original_requirements(run.drawing))
    if drawing is not None:
        info, requirements = drawing
        new_run = with_drawing(new_run, info, requirements,
                               confirmed_keys=repo.confirmed_requirement_keys(info.document_id))
    return new_run


def confirm_requirement(repo: Repository, run_id: UUID | str, requirement_id: UUID, *, author: str,
                        reason: str) -> tuple[AnalysisRun, RequirementReview]:
    """Human confirms one drawing requirement as read from the drawing -> a NEW run.

    Applies only to this drawing document and this exact requirement row (key includes the row text
    hash). Only a CANDIDATE reading can be confirmed; a conflicting or unreadable one must be
    resolved on the drawing first.
    """
    if not author.strip() or not reason.strip():
        raise RequirementReviewError("author and reason are required")
    run = repo.get_run(run_id)
    if run is None:
        raise RequirementReviewError("run not found")
    if run.drawing is None:
        raise RequirementReviewError("run has no drawing")
    try:
        req = run.drawing.requirement(requirement_id)
    except KeyError:
        raise RequirementReviewError("requirement not found") from None
    if req.verification_state is VerificationState.CONFLICT:
        raise RequirementReviewError("conflicting requirement cannot be confirmed")
    if req.verification_state is VerificationState.HUMAN_VERIFIED:
        raise RequirementReviewError("requirement already confirmed")
    if req.verification_state is not VerificationState.CANDIDATE:
        # VERIFIED needs no confirmation; UNREADABLE has no reading to confirm.
        raise RequirementReviewError(f"only candidate requirements can be confirmed ({req.verification_state})")
    if not req.evidence:
        raise RequirementReviewError("requirement has no source evidence")
    info = run.drawing.drawing
    review_time = datetime.now(timezone.utc)
    original = original_requirements(run.drawing)
    confirmed = repo.confirmed_requirement_keys(info.document_id) | {req.key}
    new_run = analyze_report_limits(
        run.observations, policy=run.policy, coverage=run.coverage, device_verdict=run.device_verdict,
        is_synthetic=run.is_synthetic, document_id=run.document_id, parent_run_id=run.id,
        report_info=run.report_info,
    )
    new_run = with_drawing(new_run, info, original, confirmed_keys=confirmed)
    review = RequirementReview(created_at=review_time, drawing_document_id=info.document_id,
                               requirement_key=req.key, source_run_id=run.id, new_run_id=new_run.id,
                               requirement=req, author=author.strip(), reason=reason.strip())
    repo.save_requirement_review(review, new_run)
    return new_run, review
