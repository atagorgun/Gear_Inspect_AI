"""Three separate views of every measurement of a stored analysis (P4), for display only.

For each result of the report-limit layer this module names, apart from each other:

A. the nominal numeric comparison: the engine's own ``nominal_verdict`` and margin, read back as
   "within tolerance", "outside tolerance", "no limit given", "value not read" or "not comparable".
   It is information: a missing tooth number or an unverified reading does not hide it, because
   the engine computes it before trust issues are applied (DECISION_ENGINE.md step 2);
B. the data state: what a person still has to check (OCR reading awaiting verification, value
   confirmed or entered by a person, tooth number or flank missing, conflicting readings);
C. the final engineering decision: the engine's verdict, unchanged (OK, NOK, review required,
   insufficient data). An unverified OCR candidate is never OK here (CLAUDE.md rules 3 and 4).

Nothing is recomputed: the verdict, the comparison and the margin are the stored ones. Tolerance
usage comes from :mod:`gearinspect.analytics.limit_usage` (Decimal, no floats). No Qt.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from gearinspect.analytics.limit_usage import limit_usage
from gearinspect.domain.enums import LimitType
from gearinspect.domain.models import Bound
from gearinspect.domain.quantities import Quantity

# A. nominal comparison
WITHIN = "WITHIN"
OUTSIDE = "OUTSIDE"
NO_LIMIT = "NO_LIMIT"
NOT_READ = "NOT_READ"
NOT_COMPARABLE = "NOT_COMPARABLE"
NUMERIC_ORDER = (WITHIN, OUTSIDE, NO_LIMIT, NOT_READ, NOT_COMPARABLE)

# B. data state (several may apply)
OCR_PENDING = "OCR_PENDING"
SOURCE_VERIFIED = "SOURCE_VERIFIED"  # text read from the file and checked by a supported reader
USER_VERIFIED = "USER_VERIFIED"
MANUAL_ENTRY = "MANUAL_ENTRY"
TOOTH_MISSING = "TOOTH_MISSING"
FLANK_MISSING = "FLANK_MISSING"
CONFLICT = "CONFLICT"

# C. final decision (the engine's verdict, named for people)
FINAL = {"OK": "SUITABLE", "NOK": "NOT_SUITABLE", "REVIEW_REQUIRED": "REVIEW", "INSUFFICIENT_DATA": "INSUFFICIENT",
         "UNSUPPORTED": "INSUFFICIENT", "NOT_APPLICABLE": "INSUFFICIENT"}
FINAL_ORDER = ("SUITABLE", "NOT_SUITABLE", "REVIEW", "INSUFFICIENT")

_NO_LIMIT_CODES = frozenset({"MISSING_REQUIREMENT"})
_NOT_READ_CODES = frozenset({"MISSING_VALUE", "UNREADABLE"})


@dataclass(frozen=True, slots=True)
class MeasurementView:
    observation_id: str
    parameter_id: str
    raw_label: str | None
    tooth: int | None
    flank: str
    scope: str
    value: Decimal | None  # canonical unit (mm for lengths)
    unit: str | None
    raw_value: str | None
    bound: dict[str, Any] | None
    numeric: str
    usage_pct: int | None  # share of the tolerance used; None = no clear meaning
    remaining: Decimal | None  # distance to the nearest limit when within (canonical unit)
    exceeded: Decimal | None  # amount beyond the limit when outside (canonical unit)
    near_side: str | None  # "UPPER" / "LOWER"
    data: tuple[str, ...]
    final: str
    verdict: str
    reason_codes: tuple[str, ...]

    @property
    def comparable(self) -> bool:
        return self.numeric in (WITHIN, OUTSIDE)

    @property
    def pending(self) -> bool:
        """Awaiting a person: an OCR reading not yet confirmed, or conflicting readings."""
        return OCR_PENDING in self.data or CONFLICT in self.data


@dataclass(frozen=True, slots=True)
class Summary:
    total: int
    within: int
    outside: int
    not_comparable: int  # no limit, not read or otherwise not comparable
    pending: int
    numeric: dict[str, int]
    final: dict[str, int]


def _q(d: dict[str, Any] | None) -> Quantity | None:
    return Quantity(Decimal(str(d["value"])), d["unit"]) if d else None


def _bound(d: dict[str, Any] | None) -> Bound | None:
    if not d:
        return None
    return Bound(limit_type=LimitType(d["limit_type"]), lower=_q(d.get("lower")), upper=_q(d.get("upper")))


def _numeric(r: dict[str, Any], o: dict[str, Any]) -> str:
    codes = set(r.get("reason_codes") or ())
    if r.get("nominal_verdict") == "OK":
        return WITHIN
    if r.get("nominal_verdict") == "NOK":
        return OUTSIDE
    if o.get("value") is None or codes & _NOT_READ_CODES:
        return NOT_READ
    if codes & _NO_LIMIT_CODES:
        return NO_LIMIT
    return NOT_COMPARABLE


def _data(o: dict[str, Any], manual_ids: frozenset[str]) -> tuple[str, ...]:
    state = o.get("verification_state")
    out: list[str] = []
    if state == "CONFLICT" or o.get("read_state") == "CONFLICT":
        out.append(CONFLICT)
    elif state == "HUMAN_VERIFIED":
        out.append(MANUAL_ENTRY if o["id"] in manual_ids else USER_VERIFIED)
    elif state == "VERIFIED":
        out.append(SOURCE_VERIFIED)
    elif o.get("value") is not None:
        out.append(OCR_PENDING)
    if o.get("scope") == "TOOTH" and o.get("tooth") is None:
        out.append(TOOTH_MISSING)
    if o.get("flank") == "UNKNOWN":
        out.append(FLANK_MISSING)
    return tuple(out)


def assess(snap: dict[str, Any], manual_ids: frozenset[str] = frozenset()) -> list[MeasurementView]:
    """One view per report-limit result, in the stored order. ``manual_ids``: observations whose
    value a person entered (from the correction records), told apart from confirmed readings."""
    obs = {o["id"]: o for o in snap["observations"]}
    out = []
    for r in snap["results"]:
        o = obs[r["observation_id"]]
        numeric = _numeric(r, o)
        value = _q(o.get("value"))
        usage = limit_usage(value, _bound(r.get("evaluated_bound"))) if numeric in (WITHIN, OUTSIDE) else None
        margin = Decimal(str(r["margin"]["value"])) if r.get("margin") else None
        out.append(MeasurementView(
            observation_id=o["id"], parameter_id=r["parameter_id"], raw_label=o.get("raw_label"),
            tooth=o.get("tooth"), flank=o.get("flank") or "UNKNOWN", scope=o.get("scope") or "UNKNOWN",
            value=value.value if value else None, unit=value.unit if value else None, raw_value=o.get("raw_value"),
            bound=r.get("evaluated_bound"), numeric=numeric,
            usage_pct=usage.percent if usage else None,
            remaining=margin if numeric == WITHIN else None,
            exceeded=-margin if numeric == OUTSIDE and margin is not None else None,
            near_side=(usage.side if usage and usage.side else r.get("relevant_bound")),
            data=_data(o, manual_ids), final=FINAL.get(r["verdict"], "INSUFFICIENT"), verdict=r["verdict"],
            reason_codes=tuple(r.get("reason_codes") or ())))
    return out


def summarise(views: list[MeasurementView]) -> Summary:
    numeric = Counter(v.numeric for v in views)
    final = Counter(v.final for v in views)
    return Summary(total=len(views), within=numeric[WITHIN], outside=numeric[OUTSIDE],
                   not_comparable=len(views) - numeric[WITHIN] - numeric[OUTSIDE],
                   pending=sum(1 for v in views if v.pending),
                   numeric={k: numeric[k] for k in NUMERIC_ORDER if numeric[k]},
                   final={k: final[k] for k in FINAL_ORDER if final[k]})


def blockers(view: MeasurementView) -> tuple[str, ...]:
    """What still keeps the final decision from OK/NOK, in the order a person would fix it."""
    out = [s for s in (CONFLICT, OCR_PENDING, TOOTH_MISSING, FLANK_MISSING) if s in view.data]
    if view.numeric == NOT_READ:
        out.append(NOT_READ)
    elif view.numeric == NO_LIMIT:
        out.append(NO_LIMIT)
    elif view.numeric == NOT_COMPARABLE:
        out.append(NOT_COMPARABLE)
    return tuple(out)


@dataclass(frozen=True, slots=True)
class DeviceInfo:
    """What is known about the measuring device and the report, each from its own source.

    ``None`` means "not determined": nothing here is guessed (no model from a brand, no device
    verdict from the program's)."""

    selected_brand: str | None  # chosen by the user before the analysis (a DeviceBrand id)
    detected_vendor: str | None  # recognised by the reader in the report
    detected_model: str | None  # as printed, only when a reader recognised it (none does yet)
    template: str | None  # recognised report layout / template id
    template_candidate: bool  # the template is a candidate, not production-validated
    device_verdict: str | None  # the verdict printed by the device; None = not stated in the report
    program_verdict: str


CANDIDATE_ADAPTER_PREFIX = "template:"


def device_info(snap: dict[str, Any]) -> DeviceInfo:
    info = snap.get("report_info") or {}
    device = snap.get("device_verdict")
    return DeviceInfo(
        selected_brand=info.get("selected_brand"), detected_vendor=info.get("vendor"),
        detected_model=info.get("device_model_raw"), template=info.get("layout"),
        template_candidate=str(info.get("adapter_id") or "").startswith(CANDIDATE_ADAPTER_PREFIX)
        or "candidate" in str(info.get("adapter_version") or ""),
        device_verdict=device if device in ("OK", "NOK") else None,
        program_verdict=snap["scoped_verdict"]["verdict"])
