"""Human value correction / confirmation -> a NEW analysis run.

The source run is never modified. The whole run is re-evaluated (all rows),
with the corrected observation replaced; device verdict, coverage, policy and
report info are carried over unchanged. The reviewer name is self-reported.
Limit corrections and dispositions are task S5.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from uuid import UUID, uuid4

from gearinspect.domain.engine import analyze_report_limits
from gearinspect.domain.enums import CorrectionKind, VerificationState
from gearinspect.domain.models import AnalysisRun, Correction
from gearinspect.domain.quantities import Quantity
from gearinspect.persistence.repository import Repository


class CorrectionError(ValueError):
    """Raised for an invalid correction request (nothing is saved)."""


def _rerun(repo: Repository, run: AnalysisRun, old_id: UUID, new_obs, kind: CorrectionKind,  # type: ignore[no-untyped-def]
           author: str, reason: str) -> tuple[AnalysisRun, Correction]:
    if not author.strip() or not reason.strip():
        raise CorrectionError("author and reason are required")
    observations = tuple(new_obs if o.id == old_id else o for o in run.observations)
    new_run = analyze_report_limits(
        observations,
        policy=run.policy,
        coverage=run.coverage,
        device_verdict=run.device_verdict,
        is_synthetic=run.is_synthetic,
        document_id=run.document_id,
        parent_run_id=run.id,
        report_info=run.report_info,
    )
    correction = Correction(
        created_at=datetime.now(timezone.utc), kind=kind, source_run_id=run.id, new_run_id=new_run.id,
        old_observation=run.observation(old_id), new_observation=new_obs,
        author=author.strip(), reason=reason.strip(),
    )
    repo.save_correction(correction, new_run)
    return new_run, correction


def _load(repo: Repository, run_id: UUID | str) -> AnalysisRun:
    run = repo.get_run(run_id)
    if run is None:
        raise CorrectionError("run not found")
    return run


def correct_value(repo: Repository, run_id: UUID | str, observation_id: UUID, *, raw_value: str,
                  raw_unit: str, decimal_separator: str, author: str, reason: str
                  ) -> tuple[AnalysisRun, Correction]:
    """Replace a value read from the source with a human-entered value."""
    run = _load(repo, run_id)
    try:
        old = run.observation(observation_id)
    except KeyError:
        raise CorrectionError("observation not found") from None
    try:
        value = Quantity.of(raw_value, raw_unit, decimal_separator=decimal_separator)
    except (ValueError, TypeError) as exc:
        raise CorrectionError(f"invalid value: {exc}") from exc
    new = replace(old, id=uuid4(), raw_value=raw_value.strip(), raw_unit=raw_unit, value=value,
                  verification_state=VerificationState.HUMAN_VERIFIED)
    return _rerun(repo, run, old.id, new, CorrectionKind.VALUE_CORRECTION, author, reason)


def confirm_value(repo: Repository, run_id: UUID | str, observation_id: UUID, *, author: str, reason: str
                  ) -> tuple[AnalysisRun, Correction]:
    """Human confirms the value as read (e.g. after checking the source region)."""
    run = _load(repo, run_id)
    try:
        old = run.observation(observation_id)
    except KeyError:
        raise CorrectionError("observation not found") from None
    if old.value is None:
        raise CorrectionError("no value to confirm; enter a corrected value instead")
    new = replace(old, id=uuid4(), verification_state=VerificationState.HUMAN_VERIFIED)
    return _rerun(repo, run, old.id, new, CorrectionKind.VALUE_CONFIRMATION, author, reason)
