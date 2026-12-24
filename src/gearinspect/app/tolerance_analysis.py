"""Deterministic tolerance analysis of one stored analysis version (P4), for the assistant and reports.

Everything here is computed by the program from :mod:`gearinspect.app.measurement_view` (the engine's
stored comparison and margins): the share of the tolerance used, the remaining tolerance, the amount
beyond a limit, the full ranking of every comparable measurement, and comparisons per parameter, per
tooth, per flank (left / right) and per group (profile, helix, ...). The model never ranks or computes:
it is given these results and writes the engineering interpretation (CLAUDE.md rule 3).

Two different measures are kept apart, never mixed:
- tolerance usage (%): the share of the tolerance band used (upper-only: value / upper; two-sided:
  distance from the middle / half width) - comparable across parameters;
- distance to the limit (µm): an absolute length - only comparable within one parameter.

Unverified readings whose value and limit are known are included in the ranking, marked as
unverified; measurements that cannot be compared are counted, and the ranking says that they may
change it. No value is invented or zero-filled.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field, replace
from decimal import Decimal

from gearinspect.app import measurement_view as mv
from gearinspect.domain import notation

MICRONS = Decimal(1000)


@dataclass(frozen=True, slots=True)
class Row:
    """One comparable measurement, with the program's numbers (lengths in µm, as printed)."""

    rank: int
    observation_id: str
    parameter_id: str
    group: str
    tooth: int | None
    flank: str
    value_um: Decimal | None
    limit_text: str
    usage_pct: int | None
    remaining_um: Decimal | None
    exceeded_um: Decimal | None
    numeric: str
    verified: bool
    data: tuple[str, ...]
    final: str
    verdict: str  # the engine's final verdict code (unchanged)


@dataclass(frozen=True, slots=True)
class Stat:
    """Highest tolerance usage of a group of measurements (parameter, tooth, flank or group)."""

    key: str
    count: int  # comparable measurements in the group
    outside: int
    max_usage: int | None
    max_row: int | None  # rank of the row with the highest usage
    mean_usage: int | None  # rounded half up; information only


@dataclass(frozen=True, slots=True)
class FlankPair:
    parameter_id: str
    left: Stat | None
    right: Stat | None


@dataclass(frozen=True, slots=True)
class Analysis:
    total: int
    comparable: int
    within: int
    outside: int
    not_comparable: int  # no limit, not read or not comparable
    unverified_comparable: int  # in the ranking, not yet verified
    pending: int  # awaiting verification (all measurements)
    tooth_missing: int
    no_usage: int  # comparable, but no usage share (e.g. a limit type without a clear middle)
    ranking: tuple[Row, ...]  # every comparable measurement: highest usage first
    by_parameter: tuple[Stat, ...]
    by_tooth: tuple[Stat, ...]
    by_group: tuple[Stat, ...]
    flanks: tuple[FlankPair, ...]
    warnings: tuple[str, ...] = field(default=())

    @property
    def outside_rows(self) -> tuple[Row, ...]:
        return tuple(r for r in self.ranking if r.numeric == mv.OUTSIDE)


def _um(value: Decimal | None, unit: str | None) -> Decimal | None:
    if value is None:
        return None
    return (value * MICRONS).normalize() + 0 if unit in (None, "mm", "µm") else value


def _limit_text(bound: dict | None) -> str:
    if not bound:
        return "—"
    lower, upper = bound.get("lower"), bound.get("upper")

    def um(q: dict | None) -> str | None:
        if not q or q.get("value") is None:
            return None
        v = Decimal(q["value"])
        return f"{_um(v, q.get('unit')):f}" if q.get("unit") == "mm" else f"{v:f} {q.get('unit') or ''}".strip()

    lo, up = um(lower), um(upper)
    if lo is not None and up is not None:
        return f"{lo} … {up}"
    if up is not None:
        return f"≤ {up}"
    if lo is not None:
        return f"≥ {lo}"
    return "—"


def _half_up(values: list[int]) -> int | None:
    if not values:
        return None
    return int((Decimal(sum(values)) / len(values)).quantize(Decimal(1), rounding="ROUND_HALF_UP"))


def _stat(key: str, rows: list[Row]) -> Stat:
    used = [r for r in rows if r.usage_pct is not None]
    top = max(used, key=lambda r: (r.usage_pct, -r.rank)) if used else None
    return Stat(key, len(rows), sum(1 for r in rows if r.numeric == mv.OUTSIDE),
                top.usage_pct if top else None, top.rank if top else None,
                _half_up([r.usage_pct for r in used]))  # type: ignore[misc]


def _order(r: Row) -> tuple:
    # highest usage first; without a usage share: outside before within, then by parameter
    usage = r.usage_pct if r.usage_pct is not None else -1
    distance = r.remaining_um if r.remaining_um is not None else Decimal(0)
    return (-usage, 0 if r.numeric == mv.OUTSIDE else 1, distance, notation.sort_key(r.parameter_id),
            r.flank, r.tooth if r.tooth is not None else 10**6, r.observation_id)


def analyse(views: list[mv.MeasurementView]) -> Analysis:
    """The full analysis of one version: every comparable measurement, nothing cut."""
    rows: list[Row] = []
    for v in views:
        if not v.comparable:
            continue
        rows.append(Row(0, v.observation_id, v.parameter_id, notation.view(v.parameter_id).group.value, v.tooth,
                        v.flank, _um(v.value, v.unit), _limit_text(v.bound), v.usage_pct,
                        _um(v.remaining, v.unit), _um(v.exceeded, v.unit), v.numeric,
                        not v.pending, v.data, v.final, v.verdict))
    rows.sort(key=_order)
    rows = [replace(r, rank=i + 1) for i, r in enumerate(rows)]
    by_param: dict[str, list[Row]] = defaultdict(list)
    by_tooth: dict[str, list[Row]] = defaultdict(list)
    by_group: dict[str, list[Row]] = defaultdict(list)
    by_flank: dict[tuple[str, str], list[Row]] = defaultdict(list)
    for r in rows:
        by_param[r.parameter_id].append(r)
        by_group[r.group].append(r)
        if r.tooth is not None:
            by_tooth[str(r.tooth)].append(r)
        if r.flank in ("LEFT", "RIGHT"):
            by_flank[(r.parameter_id, r.flank)].append(r)
    params = sorted(by_param, key=notation.sort_key)
    flanks = tuple(FlankPair(p, _stat("LEFT", by_flank[(p, "LEFT")]) if by_flank.get((p, "LEFT")) else None,
                             _stat("RIGHT", by_flank[(p, "RIGHT")]) if by_flank.get((p, "RIGHT")) else None)
                   for p in params if by_flank.get((p, "LEFT")) or by_flank.get((p, "RIGHT")))
    groups = [g.value for g in notation.GROUP_ORDER if g.value in by_group]
    summary = mv.summarise(views)
    tooth_missing = sum(1 for v in views if mv.TOOTH_MISSING in v.data)
    unverified = sum(1 for r in rows if not r.verified)
    warnings = []
    if summary.not_comparable:
        warnings.append("NOT_COMPARABLE_MAY_CHANGE_RANKING")
    if unverified:
        warnings.append("UNVERIFIED_IN_RANKING")
    if tooth_missing:
        warnings.append("TOOTH_MISSING")
    if any(r.usage_pct is None for r in rows):
        warnings.append("NO_USAGE_FOR_SOME")
    return Analysis(summary.total, len(rows), summary.within, summary.outside, summary.not_comparable,
                    unverified, summary.pending, tooth_missing, sum(1 for r in rows if r.usage_pct is None),
                    tuple(rows), tuple(_stat(p, by_param[p]) for p in params),
                    tuple(_stat(t, by_tooth[t]) for t in sorted(by_tooth, key=int)),
                    tuple(_stat(g, by_group[g]) for g in groups), flanks, tuple(warnings))


# -- as tool data (the assistant) -------------------------------------------------------------------
WARNING_TEXT = {
    "NOT_COMPARABLE_MAY_CHANGE_RANKING": "Some measurements could not be compared (no limit, not read or "
                                         "not comparable); they are not in the ranking and could change it.",
    "UNVERIFIED_IN_RANKING": "Measurements in the ranking are not verified yet; their order may change after "
                             "verification.",
    "TOOTH_MISSING": "Some measurements have no tooth number; tooth comparisons cover only the numbered ones.",
    "NO_USAGE_FOR_SOME": "Some comparable measurements have no tolerance-usage share (limit type without a "
                         "clear middle); they are ranked after the others.",
}
USAGE_NOTE = ("limit_used_percent: share of the tolerance band used (upper-only: value/upper; two-sided: distance "
              "from the middle / half width); comparable across parameters. remaining / excess: absolute distance "
              "to the nearest limit in µm; comparable only within one parameter. Never mix the two.")


def _len(v: Decimal | None) -> str | None:
    return None if v is None else f"{v:f} µm"


def _limits_um(text: str) -> str:
    if text == "—":
        return text
    if " … " in text:
        lo, up = text.split(" … ")
        return f"{lo} µm … {up} µm"
    return f"{text} µm"


def row_data(r: Row) -> dict:
    return {"rank": r.rank, "parameter": r.parameter_id, "flank": r.flank, "tooth": r.tooth,
            "value": _len(r.value_um), "limits": _limits_um(r.limit_text), "limit_used_percent": r.usage_pct,
            "remaining": _len(r.remaining_um), "excess": _len(r.exceeded_um), "verified": r.verified,
            "verdict": r.verdict}


def _stat_data(s: Stat, name: str) -> dict:
    return {name: s.key, "measurements": s.count, "outside": s.outside, "max_limit_used_percent": s.max_usage,
            "mean_limit_used_percent": s.mean_usage, "rank_of_max": s.max_row}


def as_data(a: Analysis, views: list[mv.MeasurementView]) -> dict:
    """The analysis as JSON-ready tool data. Every comparable measurement is in ``ranking``."""
    pending = [v for v in views if v.pending]
    return {
        "note": USAGE_NOTE,
        "counts": {"measurements": a.total, "comparable": a.comparable, "within": a.within, "outside": a.outside,
                   "not_comparable": a.not_comparable, "unverified_in_ranking": a.unverified_comparable,
                   "awaiting_verification": a.pending, "tooth_number_missing": a.tooth_missing},
        "ranking": [row_data(r) for r in a.ranking],
        "outside_tolerance": [row_data(r) for r in a.outside_rows],
        "by_parameter": [_stat_data(s, "parameter") for s in a.by_parameter],
        "by_group": [_stat_data(s, "group") for s in a.by_group],
        "by_tooth": [_stat_data(s, "tooth") for s in a.by_tooth],
        "flanks": [{"parameter": f.parameter_id,
                    "left_max_limit_used_percent": f.left.max_usage if f.left else None,
                    "left_measurements": f.left.count if f.left else 0,
                    "right_max_limit_used_percent": f.right.max_usage if f.right else None,
                    "right_measurements": f.right.count if f.right else 0} for f in a.flanks],
        "to_verify": [{"parameter": v.parameter_id, "flank": v.flank, "tooth": v.tooth,
                       "value": _len(_um(v.value, v.unit)), "state": list(v.data), "numeric": v.numeric}
                      for v in pending],
        "warnings": [WARNING_TEXT[w] for w in a.warnings],
        "warning_codes": list(a.warnings),
    }
