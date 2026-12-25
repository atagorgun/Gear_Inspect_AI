"""Human value correction / confirmation -> a NEW analysis run.

The source run is never modified. The whole run is re-evaluated (all rows),
with the corrected observation replaced; device verdict, coverage, policy,
report info and the drawing (re-evaluated) are carried over. The reviewer name is self-reported.
Limit corrections and dispositions are task S5.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from gearinspect.domain.enums import CorrectionKind, Flank, LimitType, ObservationScope, VerificationState
from gearinspect.domain.models import AnalysisRun, Bound, Correction, Observation
from gearinspect.domain.parameters import BY_ID
from gearinspect.domain.quantities import Quantity
from gearinspect.persistence.repository import Repository

from .drawings import rerun


class CorrectionError(ValueError):
    """Raised for an invalid correction request (nothing is saved)."""


def _rerun(repo: Repository, run: AnalysisRun, old_id: UUID, new_obs, kind: CorrectionKind,  # type: ignore[no-untyped-def]
           author: str, reason: str) -> tuple[AnalysisRun, Correction]:
    if not author.strip() or not reason.strip():
        raise CorrectionError("author and reason are required")
    observations = tuple(new_obs if o.id == old_id else o for o in run.observations)
    new_run = rerun(repo, run, observations)  # drawing scope (if any) is re-evaluated as well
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


# -- P4: correcting what else was read, a tooth number for a column, confirming many -------------
KEEP: Any = object()  # "leave this field as read"


@dataclass(frozen=True, slots=True)
class Changes:
    """Fields a person corrects on one observation; every field left at KEEP stays as read.

    ``tooth=None`` clears a tooth number (better none than a wrong one). Printed limits are
    entered as text in ``limit_unit`` and are still report limits (what the sheet says), never a
    drawing requirement. ``confirm`` also confirms a value that is otherwise kept as read."""

    raw_value: Any = KEEP
    raw_unit: Any = KEEP
    decimal_separator: str = "."
    tooth: Any = KEEP
    flank: Any = KEEP
    scope: Any = KEEP
    parameter_id: Any = KEEP
    limit_type: Any = KEEP
    lower: str | None = None
    upper: str | None = None
    limit_unit: str | None = None
    confirm: bool = False


def _limits(changes: Changes) -> Bound | None:
    kind = LimitType(changes.limit_type)
    if kind is LimitType.UNKNOWN:
        return None
    needs_lower = kind in (LimitType.LOWER_ONLY, LimitType.INTERVAL)
    needs_upper = kind in (LimitType.UPPER_ONLY, LimitType.INTERVAL)
    lower = (changes.lower or "").strip()
    upper = (changes.upper or "").strip()
    if bool(lower) != needs_lower or bool(upper) != needs_upper or not changes.limit_unit:
        raise CorrectionError(f"limits do not match the limit type {kind.value}")
    try:
        lo = Quantity.of(lower, changes.limit_unit, decimal_separator=changes.decimal_separator) if lower else None
        hi = Quantity.of(upper, changes.limit_unit, decimal_separator=changes.decimal_separator) if upper else None
    except (ValueError, TypeError) as exc:
        raise CorrectionError(f"invalid limit: {exc}") from exc
    if lo is not None and hi is not None and lo.value > hi.value:
        raise CorrectionError("lower limit above upper limit")
    return Bound(limit_type=kind, lower=lo, upper=hi)


def _changed(old: Observation, changes: Changes) -> tuple[Observation, bool]:
    """The corrected observation and whether its value was entered by the person."""
    fields: dict[str, Any] = {}
    value_entered = changes.raw_value is not KEEP or changes.raw_unit is not KEEP
    if value_entered:
        raw = old.raw_value if changes.raw_value is KEEP else str(changes.raw_value).strip()
        unit = old.raw_unit if changes.raw_unit is KEEP else str(changes.raw_unit).strip()
        if not raw or not unit:
            raise CorrectionError("value and unit are required")
        try:
            fields["value"] = Quantity.of(raw, unit, decimal_separator=changes.decimal_separator)
        except (ValueError, TypeError) as exc:
            raise CorrectionError(f"invalid value: {exc}") from exc
        fields.update(raw_value=raw, raw_unit=unit)
    if changes.tooth is not KEEP:
        if changes.tooth is not None and (isinstance(changes.tooth, bool) or not isinstance(changes.tooth, int)
                                          or changes.tooth < 1):
            raise CorrectionError("tooth number must be a whole number of at least 1")
        fields["tooth"] = changes.tooth
    if changes.flank is not KEEP:
        fields["flank"] = Flank(changes.flank)
    if changes.scope is not KEEP:
        fields["scope"] = ObservationScope(changes.scope)
    if changes.parameter_id is not KEEP:
        spec = BY_ID.get(str(changes.parameter_id))
        if spec is None:
            raise CorrectionError(f"unknown parameter {changes.parameter_id}")
        fields.update(parameter_id=spec.id, value_kind=spec.value_kind)  # raw_label stays as printed
    if changes.limit_type is not KEEP:
        fields["report_bound"] = _limits(changes)
    if not fields and not changes.confirm:
        raise CorrectionError("nothing to change")
    new = replace(old, id=uuid4(), **fields)
    if value_entered or (changes.confirm and new.value is not None):
        new = replace(new, verification_state=VerificationState.HUMAN_VERIFIED)
    elif changes.confirm:
        raise CorrectionError("no value to confirm; enter a corrected value instead")
    if new.scope is not ObservationScope.TOOTH and new.tooth is not None:
        raise CorrectionError("a tooth number belongs to a per-tooth value only")
    return new, value_entered


def _rerun_many(repo: Repository, run: AnalysisRun, replaced: dict[UUID, Observation],
                kinds: dict[UUID, CorrectionKind], author: str, reason: str) -> tuple[AnalysisRun, list[Correction]]:
    if not author.strip() or not reason.strip():
        raise CorrectionError("author and reason are required")
    if not replaced:
        raise CorrectionError("nothing to change")
    observations = tuple(replaced.get(o.id, o) for o in run.observations)
    _no_duplicate_slots(observations, {o.id for o in replaced.values()})
    new_run = rerun(repo, run, observations)
    now = datetime.now(timezone.utc)
    records = [Correction(created_at=now, kind=kinds[old_id], source_run_id=run.id, new_run_id=new_run.id,
                          old_observation=run.observation(old_id), new_observation=new,
                          author=author.strip(), reason=reason.strip())
               for old_id, new in replaced.items()]
    repo.save_corrections(records, new_run)
    return new_run, records


def _no_duplicate_slots(observations: tuple[Observation, ...], changed: set[UUID]) -> None:
    """A corrected per-tooth value may not take the slot (report, parameter, flank, tooth) of another value."""
    seen: dict[tuple[Any, ...], UUID] = {}
    for o in observations:
        if o.scope is not ObservationScope.TOOTH or o.tooth is None:
            continue
        key = (o.report_id, o.parameter_id, o.flank, o.tooth)
        if key in seen and (o.id in changed or seen[key] in changed):
            raise CorrectionError(f"{o.parameter_id} {o.flank.value} tooth {o.tooth} already has a value")
        seen.setdefault(key, o.id)


def correct_observation(repo: Repository, run_id: UUID | str, observation_id: UUID, changes: Changes, *,
                        author: str, reason: str) -> tuple[AnalysisRun, Correction]:
    """Correct the value, unit, tooth, flank, scope, parameter or printed limits of one observation."""
    run = _load(repo, run_id)
    try:
        old = run.observation(observation_id)
    except KeyError:
        raise CorrectionError("observation not found") from None
    new, entered = _changed(old, changes)
    kind = (CorrectionKind.VALUE_CORRECTION if entered else
            CorrectionKind.VALUE_CONFIRMATION if changes == Changes(confirm=True, decimal_separator=changes.decimal_separator)
            else CorrectionKind.DETAIL_CORRECTION)
    new_run, records = _rerun_many(repo, run, {old.id: new}, {old.id: kind}, author, reason)
    return new_run, records[0]


def _same_column(a: Observation, b: Observation) -> bool:
    """Same page and the value boxes overlap horizontally (one column of one printed table)."""
    if not a.evidence or not b.evidence:
        return False
    ea, eb = a.evidence[0], b.evidence[0]
    if ea.page_index != eb.page_index or ea.bbox is None or eb.bbox is None:
        return False
    return ea.bbox.x0 < eb.bbox.x1 and eb.bbox.x0 < ea.bbox.x1


def _family(parameter_id: str) -> str:
    return "ALPHA" if "ALPHA" in parameter_id else "BETA" if "BETA" in parameter_id else parameter_id


def column_mates(run: AnalysisRun, observation_id: UUID) -> list[Observation]:
    """The per-tooth values printed in the same table column as ``observation_id`` (itself included):
    same report, page, flank, parameter family (profile or helix table) and overlapping position.
    Empty when the position of the value is not known: nothing is assigned by guess."""
    try:
        ref = run.observation(observation_id)
    except KeyError:
        return []
    if ref.scope is not ObservationScope.TOOTH or not ref.evidence or ref.evidence[0].bbox is None:
        return []
    return [o for o in run.observations
            if o.scope is ObservationScope.TOOTH and o.report_id == ref.report_id and o.flank is ref.flank
            and _family(o.parameter_id) == _family(ref.parameter_id) and (o.id == ref.id or _same_column(o, ref))]


def assign_tooth(repo: Repository, run_id: UUID | str, observation_ids: list[UUID], tooth: int, *, author: str,
                 reason: str) -> tuple[AnalysisRun, list[Correction]]:
    """Give one tooth number to the chosen values of one table column (after the person saw them).

    Refused when a value is not in the column of the first one, or already has another tooth number."""
    run = _load(repo, run_id)
    if not observation_ids:
        raise CorrectionError("nothing to change")
    mates = {o.id for o in column_mates(run, observation_ids[0])}
    if not mates or any(i not in mates for i in observation_ids):
        raise CorrectionError("the values are not in one table column")
    replaced: dict[UUID, Observation] = {}
    for i in observation_ids:
        old = run.observation(i)
        if old.tooth is not None and old.tooth != tooth:
            raise CorrectionError(f"{old.parameter_id} already has tooth number {old.tooth}")
        if old.tooth == tooth:
            continue
        replaced[old.id], _ = _changed(old, Changes(tooth=tooth))
    return _rerun_many(repo, run, replaced, dict.fromkeys(replaced, CorrectionKind.TOOTH_ASSIGNMENT), author, reason)


def confirmable(o: Observation) -> bool:
    """A value a person can confirm as read: it was read (not unreadable or conflicting) and is not confirmed yet."""
    done = (VerificationState.CONFLICT, VerificationState.UNREADABLE, VerificationState.HUMAN_VERIFIED)
    return o.value is not None and o.verification_state not in done


def confirm_values(repo: Repository, run_id: UUID | str, observation_ids: list[UUID], *, author: str,
                   reason: str) -> tuple[AnalysisRun, list[Correction]]:
    """Confirm many values as read, in one new run. Only the values are confirmed: a missing tooth
    number, flank or limit stays missing. Unread or conflicting values are refused."""
    run = _load(repo, run_id)
    replaced: dict[UUID, Observation] = {}
    for i in observation_ids:
        try:
            old = run.observation(i)
        except KeyError:
            raise CorrectionError("observation not found") from None
        if not confirmable(old):
            raise CorrectionError(f"{old.parameter_id}: only values that were read can be confirmed")
        replaced[old.id] = replace(old, id=uuid4(), verification_state=VerificationState.HUMAN_VERIFIED)
    return _rerun_many(repo, run, replaced, dict.fromkeys(replaced, CorrectionKind.VALUE_CONFIRMATION),
                       author, reason)


@dataclass(frozen=True, slots=True)
class VerifyAllPlan:
    """What "verify all" would do on one version: the values it confirms and what it leaves alone."""

    verify: tuple[UUID, ...]  # read values awaiting a person's confirmation
    unread: int  # no value was read; never confirmed
    conflicting: int  # readings disagree; never confirmed
    tooth_missing: int  # tooth values without a tooth number; confirming a value does not give one
    total: int


def plan_verify_all(run: AnalysisRun) -> VerifyAllPlan:
    """Every value of the analysis that can be confirmed at once (P5). Values already verified from
    the source or by a person are not part of it."""
    observations = run.observations
    conflicting = [o for o in observations if o.verification_state is VerificationState.CONFLICT]
    return VerifyAllPlan(
        verify=tuple(o.id for o in observations
                     if confirmable(o) and o.verification_state is not VerificationState.VERIFIED),
        unread=sum(1 for o in observations if o.value is None and o not in conflicting),
        conflicting=len(conflicting),
        tooth_missing=sum(1 for o in observations if o.scope is ObservationScope.TOOTH and o.tooth is None),
        total=len(observations))


def manual_entries(records: list[Correction]) -> frozenset[str]:
    """Ids of observations whose value a person entered (they keep their id in later runs)."""
    return frozenset(str(c.new_observation.id) for c in records if c.kind is CorrectionKind.VALUE_CORRECTION)
