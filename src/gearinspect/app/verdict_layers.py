"""Verdict layers (Task 04E): what a stored analysis says, layer by layer, for display only.

The engine's results are not changed or recomputed. This module only reads a stored snapshot (the
dict form of ``AnalysisRun``) and sorts what it already contains into:
- the report-limit layer: how many measurements are OK / NOK / review / insufficient. Every row keeps
  its own verdict, so a missing value never changes another row;
- the drawing layer, when a drawing was compared;
- named items: missing mandatory measurements, unverified, conflicting or not comparable values;
- the decision rule and the measurement uncertainty that was (or was not) used.

The overall state stays the engine's: unknown or missing critical items keep the overall result from
being OK (CLAUDE.md rule 4). Here the state is only named ("incomplete" when data is missing). No Qt.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from gearinspect.domain import notation

# Reason codes, grouped by what a person has to do about them (docs/DECISION_ENGINE.md lists them all)
UNVERIFIED = frozenset({"UNVERIFIED_VALUE", "MISSING_EVIDENCE", "UNVERIFIED_REQUIREMENT", "REVISION_UNKNOWN",
                        "PART_UNKNOWN"})
CONFLICTING = frozenset({"VALUE_CONFLICT", "DEVICE_DISAGREEMENT", "UNIT_CONFLICT", "AUTHORITY_CONFLICT",
                         "REVISION_CONFLICT", "PART_MISMATCH", "LIMIT_DIFFERENCE"})
NOT_COMPARABLE = frozenset({"MISSING_VALUE", "MISSING_UNIT", "MISSING_REQUIREMENT", "INVALID_VALUE",
                            "INVALID_BOUNDS", "SEMANTIC_TYPE_UNKNOWN", "UNREADABLE", "UNKNOWN_LAYOUT",
                            "AMBIGUOUS_SCOPE", "UNSUPPORTED_RULE", "VALUE_KIND_MISMATCH", "GEOMETRY_UNSUPPORTED",
                            "METHOD_MISMATCH"})
UNCERTAINTY = frozenset({"UNKNOWN_UNCERTAINTY", "UNCERTAINTY_OVERLAP"})

VERDICT_ORDER = ("OK", "NOK", "REVIEW_REQUIRED", "INSUFFICIENT_DATA", "UNSUPPORTED", "NOT_APPLICABLE")


@dataclass(frozen=True, slots=True)
class RowRef:
    parameter_id: str
    tooth: int | None
    flank: str | None
    verdict: str

    @property
    def sort_key(self) -> tuple[Any, ...]:
        return (notation.sort_key(self.parameter_id), self.tooth if self.tooth is not None else -1, self.flank or "")


@dataclass(frozen=True, slots=True)
class Layer:
    """One program layer (report limits or drawing requirements), as stored."""

    scope: str
    verdict: str
    counts: dict[str, int]
    missing: tuple[str, ...]  # mandatory parameters / requirements without a measurement
    coverage_verified: bool
    unverified: tuple[RowRef, ...]
    conflicting: tuple[RowRef, ...]
    not_comparable: tuple[RowRef, ...]

    @property
    def incomplete(self) -> bool:
        """Data is missing: the layer cannot be called OK, whatever the single measurements say."""
        return self.verdict == "INSUFFICIENT_DATA"


@dataclass(frozen=True, slots=True)
class Layers:
    device: str
    report: Layer
    drawing: Layer | None
    human: str
    overall: str
    policy_id: str
    policy_version: str
    policy_kind: str
    nominal_only: bool
    uncertainty_given: int
    uncertainty_missing: int
    uncertainty_sources: tuple[str, ...] = field(default=())


def _refs(results: list[dict[str, Any]], obs: dict[str, dict[str, Any]], codes: frozenset[str]) -> tuple[RowRef, ...]:
    refs = {RowRef(r["parameter_id"], obs.get(r["observation_id"], {}).get("tooth"),
                   obs.get(r["observation_id"], {}).get("flank"), r["verdict"])
            for r in results if codes & set(r.get("reason_codes") or ())}
    return tuple(sorted(refs, key=lambda x: x.sort_key))


def _layer(scope: str, sv: dict[str, Any], results: list[dict[str, Any]], obs: dict[str, dict[str, Any]],
           missing: tuple[str, ...]) -> Layer:
    counts = Counter(r["verdict"] for r in results)
    return Layer(scope=scope, verdict=sv["verdict"],
                 counts={v: counts[v] for v in VERDICT_ORDER if counts.get(v)},
                 missing=tuple(sorted(missing, key=notation.sort_key)),
                 coverage_verified="INCOMPLETE_COVERAGE" not in (sv.get("reason_codes") or ()),
                 unverified=_refs(results, obs, UNVERIFIED), conflicting=_refs(results, obs, CONFLICTING),
                 not_comparable=_refs(results, obs, NOT_COMPARABLE))


def overall(snap: dict[str, Any]) -> str:
    """The engine's rule (AnalysisRun.overall_verdict) on a stored snapshot."""
    verdicts = [snap["scoped_verdict"]["verdict"]]
    if snap.get("drawing"):
        verdicts.append(snap["drawing"]["scoped_verdict"]["verdict"])
    for v in ("NOK", "REVIEW_REQUIRED", "INSUFFICIENT_DATA"):
        if v in verdicts:
            return v
    return "OK" if all(v == "OK" for v in verdicts) else "INSUFFICIENT_DATA"


def layers(snap: dict[str, Any]) -> Layers:
    obs = {o["id"]: o for o in snap["observations"]}
    sv = snap["scoped_verdict"]
    report = _layer("REPORT_LIMITS", sv, list(snap["results"]), obs, tuple(sv.get("missing_parameters") or ()))
    drawing = None
    d = snap.get("drawing")
    if d:
        missing = tuple(dict.fromkeys(k.split("|")[0] for k in d.get("missing_requirements") or ()))
        drawing = _layer("DRAWING_REQUIREMENTS", d["scoped_verdict"], list(d["results"]), obs, missing)
    policy = snap.get("policy") or {}
    measured = [o for o in snap["observations"] if o.get("value") is not None]
    given = [o for o in measured if o.get("uncertainty") is not None]
    sources = tuple(sorted({str(o["uncertainty_source"]) for o in given if o.get("uncertainty_source")}))
    return Layers(device=snap["device_verdict"], report=report, drawing=drawing,
                  human=snap["human_disposition"], overall=overall(snap),
                  policy_id=str(policy.get("id") or sv.get("policy_id") or "—"),
                  policy_version=str(policy.get("version") or sv.get("policy_version") or "—"),
                  policy_kind=str(policy.get("kind") or "UNKNOWN"),
                  nominal_only=bool(sv.get("nominal_only", True)),
                  uncertainty_given=len(given), uncertainty_missing=len(measured) - len(given),
                  uncertainty_sources=sources)
