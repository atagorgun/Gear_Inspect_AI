"""05H drawing <-> report comparison for a pair a person confirmed as the same part.

No verdict: every row only says whether the two documents state the same thing. Differences are
conflicts for a person to resolve. Nothing is chosen automatically (no "latest revision", no looser or
stricter limit) and parameters with different definitions are never compared directly (T44):

* a requirement and a report value are compared only for the SAME parameter id (the catalogue keeps
  one id per physical meaning; a cylindrical ``FP_MAX`` is never compared with a bevel ``B_FP_MAX``);
* the same printed symbol with different ids is shown as NOT_COMPARABLE (DIFFERENT_DEFINITION);
* a different value kind (signed deviation vs magnitude) or a different method is NOT_COMPARABLE;
* a missing part number or revision on either side is NOT_COMPARABLE (UNKNOWN), never assumed (T43).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum

from .drawing_eval import compare_identifier, flank_matches, normalize_identifier
from .enums import TRUSTED_VERIFICATION_STATES, Flank, MatchState, ValueKind
from .gear_data import REPORT_LINKS, effective_fields
from .models import Bound, DrawingInfo, Observation, ReportInfo, Requirement
from .parameters import spec
from .quantities import decimal_to_str


class Topic(StrEnum):
    IDENTITY = "IDENTITY"
    LINKED_QUANTITY = "LINKED_QUANTITY"
    REQUIREMENT = "REQUIREMENT"


class RowStatus(StrEnum):
    SAME = "SAME"
    DIFFERENT = "DIFFERENT"  # a conflict for a person to resolve
    ONLY_DRAWING = "ONLY_DRAWING"
    ONLY_REPORT = "ONLY_REPORT"
    NOT_COMPARABLE = "NOT_COMPARABLE"


@dataclass(frozen=True, slots=True)
class ComparisonRow:
    topic: Topic
    key: str  # "part_number" / "revision" / "link_revision", gear data key, or parameter id
    flank: str  # "", or the flank value of the requirement / observation group
    drawing: str  # as stated by the drawing ("" = not stated)
    report: str
    status: RowStatus
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PairComparison:
    rows: tuple[ComparisonRow, ...]
    part_match: MatchState
    revision_match: MatchState
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def conflicts(self) -> tuple[ComparisonRow, ...]:
        return tuple(r for r in self.rows if r.status is RowStatus.DIFFERENT)


def bound_text(bound: Bound | None) -> str:
    if bound is None:
        return ""
    lo = decimal_to_str(bound.lower.value) if bound.lower is not None else "—"
    hi = decimal_to_str(bound.upper.value) if bound.upper is not None else "—"
    unit = (bound.upper or bound.lower).unit if (bound.upper or bound.lower) is not None else ""
    return f"{lo} … {hi} {unit}".strip()


def _bound_key(bound: Bound | None) -> object:
    if bound is None:
        return None
    return (bound.lower.value if bound.lower else None, bound.upper.value if bound.upper else None,
            (bound.upper or bound.lower).unit if (bound.upper or bound.lower) else None)


def _identity_row(key: str, drawing: str | None, report: str | None) -> ComparisonRow:
    state = compare_identifier(report, drawing)
    status = {MatchState.MATCH: RowStatus.SAME, MatchState.MISMATCH: RowStatus.DIFFERENT}.get(
        state, RowStatus.NOT_COMPARABLE)
    reasons = () if state is not MatchState.UNKNOWN else (f"{key.upper()}_UNKNOWN",)
    return ComparisonRow(Topic.IDENTITY, key, "", normalize_identifier(drawing) or "",
                         normalize_identifier(report) or "", status, reasons)


def _definition(parameter_id: str) -> str | None:
    s = spec(parameter_id)
    return s.symbol if s is not None else None


def compare_pair(drawing: DrawingInfo, requirements: Iterable[Requirement], observations: Iterable[Observation],
                 report_info: ReportInfo | None, *, drawing_link_revision: str | None = None,
                 report_link_revision: str | None = None) -> PairComparison:
    """Compare one drawing reading (with a person's decisions applied) with one analysis run."""
    reqs = list(requirements)
    obs = list(observations)
    rows: list[ComparisonRow] = [
        _identity_row("part_number", drawing.part_number_raw, report_info.part_number_raw if report_info else None),
        _identity_row("revision", drawing.revision_raw, report_info.drawing_revision_raw if report_info else None),
    ]
    if drawing_link_revision is not None or report_link_revision is not None:
        rows.append(_identity_row("link_revision", drawing_link_revision, report_link_revision))

    # linked quantities: gear data of the drawing that the report measures under a known parameter
    for f in effective_fields(drawing):
        param = REPORT_LINKS.get(f.key)
        if param is None:
            continue
        drawing_text = " ".join(x for x in (decimal_to_str(f.value.value) + " " + f.value.unit if f.value else "",
                                            bound_text(f.limits)) if x)
        matched = [o for o in obs if o.parameter_id == param]
        if not matched:
            rows.append(ComparisonRow(Topic.LINKED_QUANTITY, f.key, "", drawing_text, "", RowStatus.ONLY_DRAWING,
                                      ("NOT_MEASURED",)))
            continue
        for o in matched:
            report_text = " ".join(x for x in (decimal_to_str(o.nominal.value) + " " + o.nominal.unit
                                               if o.nominal else "", bound_text(o.report_bound)) if x)
            nominal_differs = f.value is not None and o.nominal is not None and f.value != o.nominal
            limits_differ = (f.limits is not None and o.report_bound is not None
                             and _bound_key(f.limits) != _bound_key(o.report_bound))
            if nominal_differs or limits_differ:
                status, reasons = RowStatus.DIFFERENT, tuple(
                    r for r, on in (("NOMINAL_DIFFERS", nominal_differs), ("LIMITS_DIFFER", limits_differ)) if on)
            elif (f.value is None or o.nominal is None) and (f.limits is None or o.report_bound is None):
                status, reasons = RowStatus.NOT_COMPARABLE, ("NOT_STATED_ON_BOTH",)
            else:
                status, reasons = RowStatus.SAME, ()
            rows.append(ComparisonRow(Topic.LINKED_QUANTITY, f.key, o.flank.value if o.flank is not Flank.NA else "",
                                      drawing_text, report_text, status, reasons))

    # drawing requirements vs report limits
    covered: set[str] = set()
    only_drawing: list[int] = []
    for req in reqs:
        bound_obs = [o for o in obs if o.parameter_id == req.parameter_id and flank_matches(req.flank, o.flank)]
        notes: list[str] = []
        if req.verification_state not in TRUSTED_VERIFICATION_STATES:
            notes.append("REQUIREMENT_UNVERIFIED")
        if not bound_obs:
            rows.append(ComparisonRow(Topic.REQUIREMENT, req.parameter_id, req.flank.value, bound_text(req.bound), "",
                                      RowStatus.ONLY_DRAWING, ("NOT_MEASURED", *notes)))
            only_drawing.append(len(rows) - 1)
            continue
        covered.add(req.parameter_id)
        groups: dict[tuple[str, object], list[Observation]] = {}
        for o in bound_obs:
            groups.setdefault((o.flank.value, _bound_key(o.report_bound)), []).append(o)
        for (flank, _key), members in sorted(groups.items(), key=lambda g: str(g[0])):
            o = members[0]
            report_text = bound_text(o.report_bound)
            reasons = list(notes)
            if (req.value_kind is not ValueKind.UNKNOWN and o.value_kind is not ValueKind.UNKNOWN
                    and req.value_kind is not o.value_kind):
                status = RowStatus.NOT_COMPARABLE
                reasons.insert(0, "VALUE_KIND_DIFFERS")
            elif req.method is not None and o.method != req.method:
                status = RowStatus.NOT_COMPARABLE
                reasons.insert(0, "METHOD_DIFFERS")
            elif req.bound is None:
                status = RowStatus.NOT_COMPARABLE
                reasons.insert(0, "NO_DRAWING_LIMIT")
            elif o.report_bound is None:
                status = RowStatus.ONLY_DRAWING
                reasons.insert(0, "NO_REPORT_LIMIT")
            elif _bound_key(req.bound) == _bound_key(o.report_bound):
                status = RowStatus.SAME
            else:
                status = RowStatus.DIFFERENT
                reasons.insert(0, "LIMITS_DIFFER")
            if len(members) > 1:
                reasons.append(f"VALUES:{len(members)}")
            rows.append(ComparisonRow(Topic.REQUIREMENT, req.parameter_id, flank, bound_text(req.bound), report_text,
                                      status, tuple(reasons)))

    # report limits that no drawing requirement names
    only_report: dict[tuple[str, str], Observation] = {}
    for o in obs:
        if o.report_bound is None or o.parameter_id in covered or o.parameter_id in REPORT_LINKS.values():
            continue
        only_report.setdefault((o.parameter_id, o.flank.value), o)
    report_rows: list[int] = []
    for (param, flank), o in sorted(only_report.items()):
        rows.append(ComparisonRow(Topic.REQUIREMENT, param, flank, "", bound_text(o.report_bound),
                                  RowStatus.ONLY_REPORT, ("NO_DRAWING_REQUIREMENT",)))
        report_rows.append(len(rows) - 1)

    # same printed symbol, different definition (different ids): shown, never compared (T44)
    report_symbols = {_definition(rows[i].key): i for i in report_rows if _definition(rows[i].key)}
    for i in only_drawing:
        symbol = _definition(rows[i].key)
        j = report_symbols.get(symbol) if symbol else None
        if j is None:
            continue
        for k in (i, j):
            r = rows[k]
            rows[k] = ComparisonRow(r.topic, r.key, r.flank, r.drawing, r.report, RowStatus.NOT_COMPARABLE,
                                    ("DIFFERENT_DEFINITION", *r.reasons))
    part = compare_identifier(report_info.part_number_raw if report_info else None, drawing.part_number_raw)
    revision = compare_identifier(report_info.drawing_revision_raw if report_info else None, drawing.revision_raw)
    return PairComparison(tuple(rows), part, revision, dict(Counter(r.status.value for r in rows)))
