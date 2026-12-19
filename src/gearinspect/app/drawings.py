"""Drawing evaluation for a run: confirmations, rule resolution, binding and grades.

Order: reuse human confirmations of this exact drawing (document + requirement
key) -> resolve RULE requirements through the rule registry (exact standard and
edition; synthetic rules only for synthetic report AND drawing) -> evaluate the
drawing scope -> achieved grade for the drawing's tolerance basis.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from uuid import UUID, uuid4

from gearinspect.domain.drawing_eval import evaluate_drawing
from gearinspect.domain.engine import analyze_report_limits
from gearinspect.domain.enums import (
    DrawingSection,
    FieldReadState,
    GradeStatus,
    ReasonCode,
    ReferencePlane,
    RequirementOrigin,
    ValueOrigin,
    Verdict,
    VerificationState,
)
from gearinspect.domain.gear_data import (
    KEY_BY_ID,
    add_user_entry,
    apply_corrections,
    effective_fields,
    field_signature,
    field_slot,
    sheet_of,
)
from gearinspect.domain.models import (
    AnalysisRun,
    DrawingEvaluation,
    DrawingInfo,
    GearDataField,
    GearDataReview,
    GradeSummary,
    Observation,
    Requirement,
    RequirementReview,
)
from gearinspect.parsers.gear_values import parse_value
from gearinspect.persistence.drawing_repository import DrawingRepository, StoredReading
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


def _confirmable_requirement(requirements: tuple[Requirement, ...], requirement_id: UUID) -> Requirement:
    req = next((r for r in requirements if r.id == requirement_id), None)
    if req is None:
        raise RequirementReviewError("requirement not found")
    if req.verification_state is VerificationState.CONFLICT:
        raise RequirementReviewError("conflicting requirement cannot be confirmed")
    if req.verification_state is VerificationState.HUMAN_VERIFIED:
        raise RequirementReviewError("requirement already confirmed")
    if req.verification_state is not VerificationState.CANDIDATE:
        # VERIFIED needs no confirmation; UNREADABLE has no reading to confirm.
        raise RequirementReviewError(f"only candidate requirements can be confirmed ({req.verification_state})")
    if not req.evidence:
        raise RequirementReviewError("requirement has no source evidence")
    return req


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
    req = _confirmable_requirement(run.drawing.requirements, requirement_id)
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


# -- drawing gear data: corrections and confirmations (Task 04C) -----------------------------
class GearDataReviewError(ValueError):
    """Raised for an invalid gear-data correction or confirmation (nothing is saved)."""


_NO_VALUE_STATES = frozenset({FieldReadState.CONFLICT, FieldReadState.UNREADABLE, FieldReadState.UNIT_UNKNOWN})


def _drawing_run(repo: Repository, run_id: UUID | str) -> tuple[AnalysisRun, DrawingInfo]:
    run = repo.get_run(run_id)
    if run is None:
        raise GearDataReviewError("run not found")
    if run.drawing is None or run.drawing.drawing.gear_data is None:
        raise GearDataReviewError("run has no drawing gear data")
    return run, run.drawing.drawing


def _effective(info: DrawingInfo, field_id: UUID) -> GearDataField:
    for f in effective_fields(info):
        if f.id == field_id:
            return f
    raise GearDataReviewError("field not found or already replaced")


def _save_gear_review(repo: Repository, run: AnalysisRun, info: DrawingInfo, new_info: DrawingInfo,
                      entry: GearDataField, slot: str, replaced: GearDataField | None,
                      action: str) -> tuple[AnalysisRun, GearDataReview]:
    assert run.drawing is not None
    new_run = rerun(repo, run, drawing=(new_info, original_requirements(run.drawing)))
    review = GearDataReview(created_at=entry.created_at or datetime.now(timezone.utc),
                            drawing_document_id=info.document_id, slot=slot, source_run_id=run.id,
                            new_run_id=new_run.id, entry=entry, author=entry.author or "",
                            reason=entry.reason or "", action=action,
                            replaced_signature=field_signature(replaced))
    repo.save_gear_data_review(review, new_run)
    return new_run, review


def build_gear_correction(info: DrawingInfo, *, raw_value: str, author: str, reason: str,
                          field_id: UUID | None = None, sheet_id: UUID | None = None, key: str | None = None,
                          plane: ReferencePlane = ReferencePlane.UNSPECIFIED
                          ) -> tuple[GearDataField, str, GearDataField | None, DrawingInfo]:
    """Check and build a person's entry for one gear value (entry, slot, replaced field, new info)."""
    if not author.strip() or not reason.strip():
        raise GearDataReviewError("author and reason are required")
    target: GearDataField | None = None
    section = DrawingSection.GEAR_TABLE
    if field_id is not None:
        target = _effective(info, field_id)
        if target.origin is ValueOrigin.CALCULATED:
            raise GearDataReviewError("a calculated value cannot be corrected; correct the values it uses")
        if target.section is DrawingSection.CAPTION:
            raise GearDataReviewError("a caption is document text, not a drawing value")
        key, sheet_id, plane, section = target.key, target.sheet_id, target.plane, target.section
    if key is None or key not in KEY_BY_ID or key in ("caption",):
        raise GearDataReviewError("unknown parameter")
    sheet = sheet_of(info, sheet_id)
    if sheet is None:
        raise GearDataReviewError("drawing sheet not found")
    if target is None and any(f.sheet_id == sheet.id and f.key == key and f.plane is plane
                              and f.section is DrawingSection.GEAR_TABLE for f in effective_fields(info)):
        raise GearDataReviewError("the drawing already has this value: correct that field")
    units = next((f.text_value for f in effective_fields(info) if f.sheet_id == sheet.id and f.key == "units"
                  and f.read_state not in _NO_VALUE_STATES), None)
    parsed = parse_value(raw_value, key, units_row=units)
    if parsed.comparable() is None:
        raise GearDataReviewError(f"value not understood ({parsed.read_state})")
    entry = GearDataField(
        key=key, sheet_id=sheet.id, section=section, origin=ValueOrigin.USER_ENTERED,
        read_state=FieldReadState.READ, raw_label=target.raw_label if target else None, raw_value=raw_value.strip(),
        raw_unit=parsed.raw_unit, value=parsed.value, text_value=parsed.text_value, plane=plane,
        tolerance_kind=parsed.tolerance_kind, tolerance_raw=parsed.tolerance_raw, tol_lower=parsed.tol_lower,
        tol_upper=parsed.tol_upper, limits=parsed.limits, fit_raw=parsed.fit_raw, standard_raw=parsed.standard_raw,
        verification_state=VerificationState.CANDIDATE, evidence=target.evidence if target else (),
        notes=parsed.notes, supersedes=target.id if target else None, author=author.strip(),
        reason=reason.strip(), created_at=datetime.now(timezone.utc))
    slot = field_slot(info, target) if target else (
        f"p{sheet.page_index}s{sheet.index_on_page}|{section.value}|{key}|{plane.value}")
    new_info = add_user_entry(info, entry)
    return entry, slot, target, new_info


def correct_gear_value(repo: Repository, run_id: UUID | str, *, raw_value: str, author: str, reason: str,
                       field_id: UUID | None = None, sheet_id: UUID | None = None, key: str | None = None,
                       plane: ReferencePlane = ReferencePlane.UNSPECIFIED) -> tuple[AnalysisRun, GearDataReview]:
    """A person enters the value of one drawing gear parameter -> a NEW run.

    With ``field_id`` the entry replaces that field (it stays in the snapshot as read); with
    ``sheet_id`` and ``key`` it adds a value the reader did not find. The text is parsed with
    the same rules as a printed value (unit required unless the drawing's units row or the
    parameter defines it); text that cannot be parsed is refused, never guessed.
    """
    if not author.strip() or not reason.strip():
        raise GearDataReviewError("author and reason are required")
    run, info = _drawing_run(repo, run_id)
    entry, slot, target, new_info = build_gear_correction(info, raw_value=raw_value, author=author, reason=reason,
                                                          field_id=field_id, sheet_id=sheet_id, key=key, plane=plane)
    return _save_gear_review(repo, run, info, new_info, entry, slot, target, "GEAR_DATA_CORRECTION")


def confirm_gear_value(repo: Repository, run_id: UUID | str, field_id: UUID, *, author: str,
                       reason: str) -> tuple[AnalysisRun, GearDataReview]:
    """A person confirms one value as printed on the drawing -> a NEW run (HUMAN_VERIFIED copy)."""
    if not author.strip() or not reason.strip():
        raise GearDataReviewError("author and reason are required")
    run, info = _drawing_run(repo, run_id)
    entry, slot, target, new_info = build_gear_confirmation(info, field_id, author=author, reason=reason)
    return _save_gear_review(repo, run, info, new_info, entry, slot, target, "GEAR_DATA_CONFIRMATION")


def build_gear_confirmation(info: DrawingInfo, field_id: UUID, *, author: str, reason: str
                            ) -> tuple[GearDataField, str, GearDataField, DrawingInfo]:
    """Check and build a person's confirmation of one read value (entry, slot, field, new info)."""
    if not author.strip() or not reason.strip():
        raise GearDataReviewError("author and reason are required")
    target = _effective(info, field_id)
    if target.origin is ValueOrigin.CALCULATED:
        raise GearDataReviewError("a calculated value is not on the drawing and cannot be confirmed as read")
    if target.read_state in _NO_VALUE_STATES or (target.value is None and target.text_value is None
                                                  and target.limits is None):
        raise GearDataReviewError("there is no reading to confirm: enter the value instead")
    if target.verification_state is VerificationState.HUMAN_VERIFIED:
        raise GearDataReviewError("value already confirmed")
    entry = replace(target, id=uuid4(), verification_state=VerificationState.HUMAN_VERIFIED, supersedes=target.id,
                    author=author.strip(), reason=reason.strip(), created_at=datetime.now(timezone.utc))
    return entry, field_slot(info, target), target, add_user_entry(info, entry)


# -- standalone drawings page (05C): decisions without an analysis run ---------------------------
@dataclass(frozen=True)
class DrawingView:
    """The latest reading of a drawing with every person's decision about it applied.

    Nothing here is a verdict: a drawing alone is never evaluated. ``reading`` is kept as read.
    """

    document_id: UUID
    reading: StoredReading
    info: DrawingInfo
    requirements: tuple[Requirement, ...]
    reading_count: int


def drawing_view(repo: Repository, drawings: DrawingRepository, document_id: UUID | str) -> DrawingView | None:
    readings = drawings.readings(document_id)
    if not readings:
        return None
    reading = readings[-1]
    info = reading.info
    if info.gear_data is not None:
        corrections = repo.gear_data_corrections(document_id)
        if corrections:
            info = apply_corrections(info, corrections)
    confirmed = repo.confirmed_requirement_keys(document_id)
    requirements = tuple(
        replace(r, verification_state=VerificationState.HUMAN_VERIFIED)
        if r.key in confirmed and r.verification_state is not VerificationState.CONFLICT else r
        for r in reading.requirements)
    return DrawingView(document_id=UUID(str(document_id)), reading=reading, info=info,
                       requirements=requirements, reading_count=len(readings))


def _view(repo: Repository, drawings: DrawingRepository, document_id: UUID | str,
          error: type[ValueError]) -> DrawingView:
    view = drawing_view(repo, drawings, document_id)
    if view is None:
        raise error("drawing has no reading")
    return view


def confirm_drawing_requirement(repo: Repository, drawings: DrawingRepository, document_id: UUID | str,
                                requirement_id: UUID, *, author: str, reason: str) -> RequirementReview:
    """Confirm one requirement as read, on the drawings page: logged for this exact drawing, no run."""
    if not author.strip() or not reason.strip():
        raise RequirementReviewError("author and reason are required")
    view = _view(repo, drawings, document_id, RequirementReviewError)
    req = _confirmable_requirement(view.requirements, requirement_id)
    review = RequirementReview(created_at=datetime.now(timezone.utc), drawing_document_id=view.document_id,
                               requirement_key=req.key, source_run_id=None, new_run_id=None, requirement=req,
                               author=author.strip(), reason=reason.strip())
    repo.save_drawing_review(review, reading_id=view.reading.id)
    return review


def _gear_view(repo: Repository, drawings: DrawingRepository, document_id: UUID | str) -> DrawingView:
    view = _view(repo, drawings, document_id, GearDataReviewError)
    if view.info.gear_data is None:
        raise GearDataReviewError("drawing has no gear data")
    return view


def _save_page_gear_review(repo: Repository, view: DrawingView, entry: GearDataField, slot: str,
                           replaced: GearDataField | None, action: str) -> GearDataReview:
    review = GearDataReview(created_at=entry.created_at or datetime.now(timezone.utc),
                            drawing_document_id=view.document_id, slot=slot, source_run_id=None, new_run_id=None,
                            entry=entry, author=entry.author or "", reason=entry.reason or "", action=action,
                            replaced_signature=field_signature(replaced))
    repo.save_drawing_review(review, reading_id=view.reading.id)
    return review


def correct_drawing_value(repo: Repository, drawings: DrawingRepository, document_id: UUID | str, *,
                          raw_value: str, author: str, reason: str, field_id: UUID | None = None,
                          sheet_id: UUID | None = None, key: str | None = None,
                          plane: ReferencePlane = ReferencePlane.UNSPECIFIED) -> GearDataReview:
    """Enter one gear value on the drawings page (same rules as in an analysis; no run is created)."""
    if not author.strip() or not reason.strip():
        raise GearDataReviewError("author and reason are required")
    view = _gear_view(repo, drawings, document_id)
    entry, slot, target, _info = build_gear_correction(view.info, raw_value=raw_value, author=author,
                                                       reason=reason, field_id=field_id, sheet_id=sheet_id,
                                                       key=key, plane=plane)
    return _save_page_gear_review(repo, view, entry, slot, target, "GEAR_DATA_CORRECTION")


def confirm_drawing_value(repo: Repository, drawings: DrawingRepository, document_id: UUID | str,
                          field_id: UUID, *, author: str, reason: str) -> GearDataReview:
    """Confirm one read gear value on the drawings page (no run is created)."""
    if not author.strip() or not reason.strip():
        raise GearDataReviewError("author and reason are required")
    view = _gear_view(repo, drawings, document_id)
    entry, slot, target, _info = build_gear_confirmation(view.info, field_id, author=author, reason=reason)
    return _save_page_gear_review(repo, view, entry, slot, target, "GEAR_DATA_CONFIRMATION")
