"""One analysis against the previous analysis of the same part, from the stored records only.

"Previous" is the newest earlier analysis (by analysis date) of the same part: the part a person linked,
or else the same part number printed on both reports. Corrections of the same report are one analysis;
archived analyses, documents held back for validation and synthetic/real mixes are left out.

The comparison is arithmetic on stored results. It states no trend, cause or verdict: the two reports
may belong to different pieces, and the limits may differ (both are said).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from gearinspect.app import tolerance_analysis as ta
from gearinspect.domain import notation
from gearinspect.domain.parts import normalize_part_code


@dataclass(frozen=True, slots=True)
class ParameterChange:
    parameter_id: str
    before_pct: int | None  # highest tolerance usage; None = not in that report or not comparable
    now_pct: int | None
    before_outside: int
    now_outside: int

    @property
    def points(self) -> int | None:
        return None if self.before_pct is None or self.now_pct is None else self.now_pct - self.before_pct


@dataclass(frozen=True, slots=True)
class MeasurementChange:
    """The same parameter, tooth and flank in both reports."""

    parameter_id: str
    tooth: int
    flank: str
    before_um: Decimal
    now_um: Decimal
    same_limit: bool


@dataclass(frozen=True, slots=True)
class RunComparison:
    now: Any  # analysis_list.RunRow
    before: Any
    parameters: tuple[ParameterChange, ...]
    measurements: tuple[MeasurementChange, ...] = field(default=())  # largest absolute change first
    now_outside: int = 0
    before_outside: int = 0
    now_comparable: int = 0
    before_comparable: int = 0

    @property
    def limits_differ(self) -> bool:
        return any(not m.same_limit for m in self.measurements)


def previous_row(rows: list[Any], run_id: str, printed: Callable[[Any], str | None],
                 blocked: Callable[[Any], bool] = lambda _r: False) -> Any | None:
    """The newest earlier analysis of the same part; None when there is none (or the part is unknown)."""
    mine = next((r for r in rows if r.id == run_id), None)
    if mine is None:
        return None
    code = None if mine.part_id else normalize_part_code(printed(mine) or "") or None
    if mine.part_id is None and code is None:
        return None

    def same_part(row: Any) -> bool:
        if mine.part_id is not None:
            return row.part_id == mine.part_id
        return row.part_id is None and normalize_part_code(printed(row) or "") == code

    found = [r for r in rows if r.is_latest and not r.archived and r.root_id != mine.root_id
             and r.is_synthetic == mine.is_synthetic and r.created_at < mine.created_at]
    for row in sorted(found, key=lambda r: r.created_at, reverse=True):
        if same_part(row) and not blocked(row):
            return row
    return None


def _unique(analysis: ta.Analysis) -> dict[tuple[str, int, str], ta.Row]:
    keys = [(r.parameter_id, r.tooth, r.flank) for r in analysis.ranking]
    count = Counter(keys)
    return {k: r for k, r in zip(keys, analysis.ranking, strict=True)
            if k[1] is not None and count[k] == 1 and r.value_um is not None}


def compare(now: Any, before: Any, now_views: list[Any], before_views: list[Any]) -> RunComparison:
    a, b = ta.analyse(now_views), ta.analyse(before_views)
    pa, pb = {s.key: s for s in a.by_parameter}, {s.key: s for s in b.by_parameter}
    parameters = tuple(ParameterChange(
        p, pb[p].max_usage if p in pb else None, pa[p].max_usage if p in pa else None,
        pb[p].outside if p in pb else 0, pa[p].outside if p in pa else 0)
        for p in sorted({*pa, *pb}, key=notation.sort_key))
    ka, kb = _unique(a), _unique(b)
    changes = [MeasurementChange(k[0], k[1], k[2], kb[k].value_um, ka[k].value_um,  # type: ignore[arg-type]
                                 ka[k].limit_text == kb[k].limit_text) for k in ka if k in kb]
    changes.sort(key=lambda m: (-abs(m.now_um - m.before_um), notation.sort_key(m.parameter_id), m.tooth, m.flank))
    return RunComparison(now, before, parameters, tuple(changes), a.outside, b.outside, a.comparable, b.comparable)
