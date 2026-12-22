"""How much of a printed limit a measured value uses (05K; information for people and the assistant).

This is *not* a decision rule: verdicts stay with the engine. It answers "how close to the limit is
this value" for limits the engine already evaluated, and refuses when the question has no clear
meaning instead of guessing:

* ``UPPER_ONLY`` (a magnitude with a maximum, e.g. a total deviation): usage = value / upper.
  Only for a value >= 0 and an upper limit > 0 in the same canonical unit.
* ``INTERVAL`` (a signed deviation between two limits): usage = distance of the value from the
  middle of the interval / half the interval width; the side named is the nearer limit.
* anything else (lower limit only, boolean, unknown limit type, missing value or limit, different
  units, zero-width interval): not computed, with a stable reason.

Percentages are rounded half up to whole percent from Decimal arithmetic (no floats).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from gearinspect.domain.enums import LimitType

NOT_APPLICABLE_LIMIT_TYPE = "LIMIT_TYPE_NOT_APPLICABLE"
NOT_APPLICABLE_MISSING = "VALUE_OR_LIMIT_MISSING"
NOT_APPLICABLE_UNIT = "UNIT_MISMATCH"
NOT_APPLICABLE_RANGE = "LIMIT_NOT_POSITIVE"
NOT_APPLICABLE_SIGN = "NEGATIVE_MAGNITUDE"


@dataclass(frozen=True, slots=True)
class LimitUsage:
    percent: int | None  # whole percent of the limit used; None = not computed
    limit_type: str
    side: str | None = None  # "UPPER" / "LOWER": the limit the value is nearest to
    reason: str | None = None  # why it was not computed


def limit_usage(value: Any, bound: Any) -> LimitUsage:
    """``value``: a Quantity (canonical unit) or None; ``bound``: a domain Bound or None."""
    limit_type = getattr(getattr(bound, "limit_type", None), "value", "UNKNOWN")
    if bound is None or value is None:
        return LimitUsage(None, limit_type, reason=NOT_APPLICABLE_MISSING)
    lower, upper = bound.lower, bound.upper
    if bound.limit_type is LimitType.UPPER_ONLY:
        if upper is None:
            return LimitUsage(None, limit_type, reason=NOT_APPLICABLE_MISSING)
        if upper.unit != value.unit:
            return LimitUsage(None, limit_type, reason=NOT_APPLICABLE_UNIT)
        if upper.value <= 0:
            return LimitUsage(None, limit_type, reason=NOT_APPLICABLE_RANGE)
        if value.value < 0:
            return LimitUsage(None, limit_type, reason=NOT_APPLICABLE_SIGN)
        return LimitUsage(_percent(value.value / upper.value), limit_type, "UPPER")
    if bound.limit_type is LimitType.INTERVAL:
        if lower is None or upper is None:
            return LimitUsage(None, limit_type, reason=NOT_APPLICABLE_MISSING)
        if lower.unit != value.unit or upper.unit != value.unit:
            return LimitUsage(None, limit_type, reason=NOT_APPLICABLE_UNIT)
        half = (upper.value - lower.value) / 2
        if half <= 0:
            return LimitUsage(None, limit_type, reason=NOT_APPLICABLE_RANGE)
        middle = (upper.value + lower.value) / 2
        offset = value.value - middle
        side = None if offset == 0 else ("UPPER" if offset > 0 else "LOWER")  # the middle is near neither
        return LimitUsage(_percent(abs(offset) / half), limit_type, side)
    return LimitUsage(None, limit_type, reason=NOT_APPLICABLE_LIMIT_TYPE)


def _percent(ratio: Decimal) -> int:
    return int((ratio * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
