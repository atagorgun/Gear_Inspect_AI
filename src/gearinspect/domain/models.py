"""Immutable typed domain records (docs/DATA_MODEL.md, S1 subset).

Constructors check only *structure* (types, enum membership). Semantic checks
on data that comes from documents (negative magnitudes, inverted bounds,
missing units ...) are done in :mod:`gearinspect.domain.validation` so that an
invalid row becomes a visible, non-OK result instead of disappearing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import Enum
from uuid import UUID, uuid4

from .enums import (
    BoundSide,
    CorrectionKind,
    DeviceVerdict,
    Flank,
    HumanDisposition,
    LimitType,
    ObservationScope,
    PolicyKind,
    ReasonCode,
    RequirementScope,
    SourceKind,
    ValueKind,
    Verdict,
    VerificationState,
)
from .quantities import Quantity, require_finite_decimal


def _check_enum(value: object, enum_type: type[Enum], name: str) -> None:
    if not isinstance(value, enum_type):
        raise TypeError(f"{name} must be {enum_type.__name__}, got {value!r}")


def _check_optional(value: object, typ: type, name: str) -> None:
    if value is not None and not isinstance(value, typ):
        raise TypeError(f"{name} must be {typ.__name__} or None, got {type(value).__name__}")


def _check_uuid(value: object, name: str, optional: bool = False) -> None:
    if optional and value is None:
        return
    if not isinstance(value, UUID):
        raise TypeError(f"{name} must be UUID")


@dataclass(frozen=True, slots=True, kw_only=True)
class Document:
    id: UUID = field(default_factory=uuid4)
    sha256: str
    original_name: str
    media_type: str
    size_bytes: int
    source_kind: SourceKind
    import_time: datetime
    stored_path: str | None = None
    vendor: str | None = None
    layout: str | None = None
    language: str | None = None

    def __post_init__(self) -> None:
        _check_uuid(self.id, "id")
        if len(self.sha256) != 64 or any(c not in "0123456789abcdef" for c in self.sha256):
            raise ValueError("sha256 must be 64 lowercase hex characters")
        if self.size_bytes < 0:
            raise ValueError("size_bytes must be >= 0")
        _check_enum(self.source_kind, SourceKind, "source_kind")
        if self.import_time.tzinfo is None:
            raise ValueError("import_time must be timezone-aware")


@dataclass(frozen=True, slots=True, kw_only=True)
class BBox:
    """Region in PDF points, top-left origin, before applying page ``rotation``."""

    x0: Decimal
    y0: Decimal
    x1: Decimal
    y1: Decimal

    def __post_init__(self) -> None:
        for name in ("x0", "y0", "x1", "y1"):
            require_finite_decimal(getattr(self, name), name=name)
        if self.x1 < self.x0 or self.y1 < self.y0:
            raise ValueError("bbox corners must satisfy x0<=x1 and y0<=y1")


@dataclass(frozen=True, slots=True, kw_only=True)
class Evidence:
    """Source provenance of one extracted value. ``page_index`` is 0-based."""

    document_id: UUID
    page_index: int
    original_text: str
    extraction_method: str
    parser_version: str
    bbox: BBox | None = None
    coordinate_convention: str = "PDF_POINTS_TOP_LEFT"
    rotation: int = 0
    confidence: Decimal | None = None

    def __post_init__(self) -> None:
        _check_uuid(self.document_id, "document_id")
        if isinstance(self.page_index, bool) or not isinstance(self.page_index, int):
            raise TypeError("page_index must be int")
        if self.page_index < 0:
            raise ValueError("page_index is 0-based and must be >= 0")
        if self.rotation not in (0, 90, 180, 270):
            raise ValueError("rotation must be 0, 90, 180 or 270")
        _check_optional(self.bbox, BBox, "bbox")
        if self.confidence is not None:
            require_finite_decimal(self.confidence, name="confidence")
            if not Decimal(0) <= self.confidence <= Decimal(1):
                raise ValueError("confidence must be within [0, 1]")

    @property
    def page_number(self) -> int:
        """1-based page number for display."""
        return self.page_index + 1


@dataclass(frozen=True, slots=True, kw_only=True)
class Bound:
    """Tolerance limits. ``None`` means unknown/absent - never zero.

    In S1 all bounds are inclusive: equality passes (DECISION_ENGINE.md step 2)
    because no verified rule stating otherwise exists yet.
    """

    limit_type: LimitType
    lower: Quantity | None = None
    upper: Quantity | None = None
    source: RequirementScope = RequirementScope.REPORT_LIMITS

    def __post_init__(self) -> None:
        _check_enum(self.limit_type, LimitType, "limit_type")
        _check_optional(self.lower, Quantity, "lower")
        _check_optional(self.upper, Quantity, "upper")
        _check_enum(self.source, RequirementScope, "source")


@dataclass(frozen=True, slots=True, kw_only=True)
class Observation:
    """One reported measurement value with provenance and report limits."""

    id: UUID = field(default_factory=uuid4)
    parameter_id: str
    raw_label: str
    value_kind: ValueKind
    raw_value: str | None
    raw_unit: str | None
    value: Quantity | None
    report_bound: Bound | None
    scope: ObservationScope = ObservationScope.UNKNOWN
    flank: Flank = Flank.UNKNOWN
    tooth: int | None = None
    characteristic_id: str | None = None
    method: str | None = None
    device_result: DeviceVerdict = DeviceVerdict.UNKNOWN
    uncertainty: Quantity | None = None
    uncertainty_source: str | None = None
    evidence: tuple[Evidence, ...] = ()
    verification_state: VerificationState = VerificationState.CANDIDATE
    report_id: UUID | None = None

    def __post_init__(self) -> None:
        _check_uuid(self.id, "id")
        _check_uuid(self.report_id, "report_id", optional=True)
        if not self.parameter_id:
            raise ValueError("parameter_id is required")
        _check_enum(self.value_kind, ValueKind, "value_kind")
        _check_enum(self.scope, ObservationScope, "scope")
        _check_enum(self.flank, Flank, "flank")
        _check_enum(self.device_result, DeviceVerdict, "device_result")
        _check_enum(self.verification_state, VerificationState, "verification_state")
        _check_optional(self.value, Quantity, "value")
        _check_optional(self.uncertainty, Quantity, "uncertainty")
        _check_optional(self.report_bound, Bound, "report_bound")
        if self.tooth is not None and (isinstance(self.tooth, bool) or not isinstance(self.tooth, int)):
            raise TypeError("tooth must be int or None")
        if not isinstance(self.evidence, tuple) or not all(isinstance(e, Evidence) for e in self.evidence):
            raise TypeError("evidence must be a tuple of Evidence")


@dataclass(frozen=True, slots=True, kw_only=True)
class DecisionPolicy:
    """Explicit decision policy. The engine never selects a policy by itself."""

    id: str
    version: str
    kind: PolicyKind
    description: str

    def __post_init__(self) -> None:
        _check_enum(self.kind, PolicyKind, "kind")
        if not self.id or not self.version:
            raise ValueError("policy id and version are required")

    @property
    def requires_uncertainty(self) -> bool:
        return self.kind is PolicyKind.INTERVAL_GUARD_BAND


NOMINAL_ONLY_POLICY = DecisionPolicy(
    id="NOMINAL_ONLY",
    version="1",
    kind=PolicyKind.NOMINAL_ONLY,
    description="Nominal comparison of the measured value against the stated limits; "
    "measurement uncertainty is not considered (result labelled nominal-only).",
)

# Example policy from docs/DECISION_ENGINE.md step 4. It is generic interval
# arithmetic, NOT an ISO 14253-1 implementation, and must only be used when the
# user/organisation has explicitly adopted it.
INTERVAL_GUARD_BAND_EXAMPLE_POLICY = DecisionPolicy(
    id="INTERVAL_GUARD_BAND_EXAMPLE",
    version="1",
    kind=PolicyKind.INTERVAL_GUARD_BAND,
    description="Example interval guard-band policy (DECISION_ENGINE.md step 4); "
    "requires expanded uncertainty U. Not a standard implementation.",
)


@dataclass(frozen=True, slots=True, kw_only=True)
class CoverageSpec:
    """Which parameters are mandatory in the declared scope, and whether the
    completeness of the source (template coverage) has been verified."""

    mandatory_parameters: frozenset[str] = frozenset()
    coverage_verified: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.mandatory_parameters, frozenset):
            raise TypeError("mandatory_parameters must be a frozenset")


@dataclass(frozen=True, slots=True, kw_only=True)
class EvaluationResult:
    """Deterministic result of one observation against one requirement set.

    ``margin`` is the signed distance to the relevant (closest) bound in the
    canonical unit: positive = inside, negative = excess. The signed measured
    value is kept separately in ``normalized_value``.
    """

    id: UUID = field(default_factory=uuid4)
    observation_id: UUID
    parameter_id: str
    requirement_scope: RequirementScope
    normalized_value: Quantity | None
    evaluated_bound: Bound | None
    nominal_verdict: Verdict | None
    policy_verdict: Verdict | None
    verdict: Verdict
    margin: Quantity | None
    relevant_bound: BoundSide | None
    nominal_only: bool
    device_result: DeviceVerdict
    reason_codes: tuple[ReasonCode, ...]
    policy_id: str
    policy_version: str

    @property
    def excess(self) -> Quantity | None:
        """Amount by which the relevant bound is exceeded (None if within)."""
        if self.margin is None or self.margin.value >= 0:
            return None
        return Quantity(-self.margin.value, self.margin.unit)


@dataclass(frozen=True, slots=True, kw_only=True)
class ScopedVerdict:
    """Aggregate software verdict valid only within ``scope``.

    A report-limit OK is NOT a drawing conformity statement.
    """

    verdict: Verdict
    scope: RequirementScope
    reason_codes: tuple[ReasonCode, ...]
    blocking_result_ids: tuple[UUID, ...]
    missing_parameters: tuple[str, ...]
    result_count: int
    nominal_only: bool
    policy_id: str
    policy_version: str


@dataclass(frozen=True, slots=True, kw_only=True)
class ReportInfo:
    """What the reader recognised about the source report.

    ``part_number_raw`` is the text printed in the report; it is not a
    confirmed part identity (part/instance resolution is task S5).
    """

    adapter_id: str
    adapter_version: str
    layout: str | None
    language: str | None
    vendor: str | None
    part_number_raw: str | None
    synthetic_format: bool
    coverage_notes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class AnalysisRun:
    """Immutable snapshot of one analysis version (inputs + outputs)."""

    id: UUID = field(default_factory=uuid4)
    created_at: datetime
    engine_version: str
    policy: DecisionPolicy
    coverage: CoverageSpec
    observations: tuple[Observation, ...]
    results: tuple[EvaluationResult, ...]
    scoped_verdict: ScopedVerdict
    device_verdict: DeviceVerdict
    human_disposition: HumanDisposition = HumanDisposition.PENDING
    is_synthetic: bool = False
    document_id: UUID | None = None
    parent_run_id: UUID | None = None
    report_info: ReportInfo | None = None

    def __post_init__(self) -> None:
        if self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")

    def observation(self, observation_id: UUID) -> Observation:
        for o in self.observations:
            if o.id == observation_id:
                return o
        raise KeyError(observation_id)


@dataclass(frozen=True, slots=True, kw_only=True)
class Correction:
    """Append-only human correction or confirmation of one observation.

    ``author`` is self-reported text, not an authenticated identity. The
    correction never changes ``source_run_id``; it produces ``new_run_id``.
    """

    id: UUID = field(default_factory=uuid4)
    created_at: datetime
    kind: CorrectionKind
    source_run_id: UUID
    new_run_id: UUID
    old_observation: Observation
    new_observation: Observation
    author: str
    reason: str

    def __post_init__(self) -> None:
        _check_enum(self.kind, CorrectionKind, "kind")
        if not self.author.strip() or not self.reason.strip():
            raise ValueError("author and reason are required")
        if self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")


__all__ = [
    "AnalysisRun",
    "BBox",
    "Bound",
    "Correction",
    "CoverageSpec",
    "DecisionPolicy",
    "Document",
    "EvaluationResult",
    "Evidence",
    "INTERVAL_GUARD_BAND_EXAMPLE_POLICY",
    "NOMINAL_ONLY_POLICY",
    "Observation",
    "ReportInfo",
    "ScopedVerdict",
]
