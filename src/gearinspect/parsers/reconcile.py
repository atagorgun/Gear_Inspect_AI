"""Candidate reconciliation of independent readings of the same value (T12).

An observation (from the text layer or OCR) can be compared with independent
readings of the same cell, e.g. OCR of a page that also has text, or a local
vision model's structured candidate. Rules (docs/DOCUMENT_PARSING.md):

* agreement never raises trust: a CANDIDATE stays a CANDIDATE, only a person
  verifies (OCR confidence or model agreement are not verification);
* any disagreement, or a reading that cannot be parsed, makes the value
  CONFLICT so the user is sent to the source region;
* a missing value is never filled from another reading (no inferred digits);
* every reading's evidence is kept with the observation.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import StrEnum

from gearinspect.domain.enums import VerificationState
from gearinspect.domain.models import Evidence, Observation
from gearinspect.domain.quantities import Quantity, QuantityError


class ReconcileStatus(StrEnum):
    NO_READING = "NO_READING"
    AGREE = "AGREE"
    CONFLICT = "CONFLICT"
    UNRESOLVED = "UNRESOLVED"  # primary value missing: readings shown, nothing filled in


@dataclass(frozen=True, slots=True)
class Reading:
    raw_value: str
    raw_unit: str | None
    decimal_separator: str
    method: str
    evidence: Evidence | None = None


def _value(reading: Reading) -> Quantity | None:
    if reading.raw_unit is None:
        return None
    try:
        return Quantity.of(reading.raw_value, reading.raw_unit, decimal_separator=reading.decimal_separator)
    except (QuantityError, TypeError):
        return None


def reconcile(obs: Observation, readings: Sequence[Reading]) -> tuple[Observation, ReconcileStatus]:
    if not readings:
        return obs, ReconcileStatus.NO_READING
    extra = tuple(r.evidence for r in readings if r.evidence is not None)
    with_evidence = replace(obs, evidence=obs.evidence + extra)
    if obs.value is None:
        return with_evidence, ReconcileStatus.UNRESOLVED
    values = [_value(r) for r in readings]
    if all(v is not None and v == obs.value for v in values):
        return with_evidence, ReconcileStatus.AGREE
    state = obs.verification_state
    if state is not VerificationState.UNREADABLE:
        state = VerificationState.CONFLICT
    return replace(with_evidence, verification_state=state), ReconcileStatus.CONFLICT
