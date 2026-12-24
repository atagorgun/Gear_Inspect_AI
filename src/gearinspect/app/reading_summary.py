"""How much of a report was read (Task 04F): counts for the user, from a stored run snapshot.

Reading COVERAGE is the share of the value cells a recognised template expects that hold a
read value. It says nothing about whether the values are right (accuracy); that is what
verification (device format validation or a human check) is for. Coverage is given only when
the template states how many cells it expects; otherwise it is unknown, never guessed.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal
from typing import Any

from gearinspect.domain.enums import VerificationState


@dataclass(frozen=True)
class ReadingSummary:
    listed: int  # observations in the run (read or not)
    read: int  # with a value
    unread: int  # without a value (unreadable, conflicting, blank, colour-flagged, ...)
    pending: int  # with a value that nobody has verified yet (OCR or candidate reading)
    human: int  # value entered or confirmed by a person (corrections keep who, when and why)
    expected: int | None  # value cells the template expects; None = not known
    coverage_pct: Decimal | None  # read / expected, rounded down; None when expected is unknown

    @property
    def partial(self) -> bool:
        return self.unread > 0 or (self.expected is not None and self.read < self.expected)


def summarise(snapshot: dict[str, Any]) -> ReadingSummary:
    observations = snapshot.get("observations") or []
    read = [o for o in observations if o.get("value") is not None]
    human = sum(1 for o in read if o.get("verification_state") == VerificationState.HUMAN_VERIFIED.value)
    trusted = {VerificationState.VERIFIED.value, VerificationState.HUMAN_VERIFIED.value}
    pending = sum(1 for o in read if o.get("verification_state") not in trusted)
    expected = (snapshot.get("report_info") or {}).get("expected_values")
    coverage = None
    if isinstance(expected, int) and expected > 0:
        coverage = (Decimal(min(len(read), expected)) * 100 / expected).quantize(Decimal(1), rounding=ROUND_DOWN)
    else:
        expected = None
    return ReadingSummary(len(observations), len(read), len(observations) - len(read), pending, human,
                          expected, coverage)


def regions(snapshot: dict[str, Any], document_id: str | None = None) -> list[tuple[int, dict[str, Any], str]]:
    """(page, bbox, kind) of every observation's first evidence region in the report document:
    "read" (verified value), "pending" (value not yet verified) or "unread" (no value)."""
    trusted = {VerificationState.VERIFIED.value, VerificationState.HUMAN_VERIFIED.value}
    doc = document_id or snapshot.get("document_id")
    out: list[tuple[int, dict[str, Any], str]] = []
    for o in snapshot.get("observations") or []:
        evidence = o.get("evidence") or []
        if not evidence or not evidence[0].get("bbox"):
            continue
        ev = evidence[0]
        if doc and ev.get("document_id") and str(ev["document_id"]) != str(doc):
            continue  # a drawing's evidence belongs to another document
        if o.get("value") is None:
            kind = "unread"
        elif o.get("verification_state") in trusted:
            kind = "read"
        else:
            kind = "pending"
        out.append((int(ev.get("page_index") or 0), ev["bbox"], kind))
    return out
