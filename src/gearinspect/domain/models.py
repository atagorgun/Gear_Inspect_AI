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
    DrawingConflictKind,
    DrawingSection,
    FieldReadState,
    Flank,
    GearType,
    GradeStatus,
    HumanDisposition,
    LimitType,
    MatchState,
    ObservationScope,
    PolicyKind,
    ReasonCode,
    ReferencePlane,
    RequirementOrigin,
    RequirementScope,
    SourceKind,
    ToleranceKind,
    ValueKind,
    ValueOrigin,
    Verdict,
    VerificationState,
)
from .quantities import Quantity, require_finite_decimal
from .serialization import OMIT_NONE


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
    # Task 04A (real report layouts); left out of snapshots while unset.
    nominal: Quantity | None = field(default=None, metadata=OMIT_NONE)  # printed nominal value
    measured_grade: str | None = field(default=None, metadata=OMIT_NONE)  # quality class printed for the value
    required_grade: str | None = field(default=None, metadata=OMIT_NONE)  # quality class printed as required
    standard_ref: str | None = field(default=None, metadata=OMIT_NONE)  # standard named on the sheet
    flank_raw: str | None = field(default=None, metadata=OMIT_NONE)  # flank designation as printed
    read_state: str | None = field(default=None, metadata=OMIT_NONE)  # reader outcome code (e.g. CONFLICT)

    def __post_init__(self) -> None:
        _check_uuid(self.id, "id")
        _check_optional(self.nominal, Quantity, "nominal")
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
    requirement_id: UUID | None = field(default=None, metadata=OMIT_NONE)  # drawing rows only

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
class SubReport:
    """One measurement report inside a document that holds several (Task 04B).

    All fields are printed text as read; none is a confirmed identity. ``kind`` names the
    recognised section type; observations refer to it through ``Observation.report_id``.
    """

    id: UUID
    page_index: int
    kind: str
    label: str
    part_number_raw: str | None = None
    part_name_raw: str | None = None
    serial_raw: str | None = None
    date_raw: str | None = None
    time_raw: str | None = None
    operator_raw: str | None = None
    units_raw: str | None = None
    software_version_raw: str | None = None
    bbox: BBox | None = None

    def __post_init__(self) -> None:
        _check_uuid(self.id, "id")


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
    # Drawing revision the report says the part was measured against (S4); None = not stated.
    drawing_revision_raw: str | None = field(default=None, metadata=OMIT_NONE)
    # Separate reports found in one document (Task 04B); None = the document is one report.
    sub_reports: tuple[SubReport, ...] | None = field(default=None, metadata=OMIT_NONE)
    # Measuring-device brand chosen by the user before the analysis (Task 04D-1, a ``DeviceBrand`` id);
    # None = not chosen (older analyses, automatic tools). ``vendor`` stays what the reader recognised.
    selected_brand: str | None = field(default=None, metadata=OMIT_NONE)
    # Value cells the recognised template expects (Task 04F); None = not known. Read coverage is
    # shown only when this is known; it is never a measure of reading accuracy.
    expected_values: int | None = field(default=None, metadata=OMIT_NONE)


@dataclass(frozen=True, slots=True, kw_only=True)
class RuleRef:
    """A tolerance basis named on a drawing (e.g. a standard, its edition and a grade), as printed."""

    raw_text: str
    standard: str | None = None
    edition: str | None = None
    grade: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Requirement:
    """One drawing requirement with provenance. ``key`` is stable for the same drawing content."""

    id: UUID = field(default_factory=uuid4)
    key: str
    parameter_id: str
    flank: Flank
    value_kind: ValueKind
    bound: Bound | None
    raw_lower: str | None
    raw_upper: str | None
    raw_unit: str | None
    origin: RequirementOrigin
    method: str | None = None
    rule: RuleRef | None = None
    rule_id: str | None = None  # set when the bound was taken from a registered rule
    rule_version: str | None = None
    evidence: tuple[Evidence, ...] = ()
    verification_state: VerificationState = VerificationState.CANDIDATE

    def __post_init__(self) -> None:
        _check_uuid(self.id, "id")
        _check_enum(self.flank, Flank, "flank")
        _check_enum(self.value_kind, ValueKind, "value_kind")
        _check_enum(self.origin, RequirementOrigin, "origin")
        _check_enum(self.verification_state, VerificationState, "verification_state")
        _check_optional(self.bound, Bound, "bound")
        if self.bound is not None and self.bound.source is not RequirementScope.DRAWING_REQUIREMENTS:
            raise ValueError("drawing requirement bounds must have source DRAWING_REQUIREMENTS")


@dataclass(frozen=True, slots=True, kw_only=True)
class DrawingSheet:
    """One drawing found in a document. A PDF page may hold several; their values are never mixed."""

    id: UUID = field(default_factory=uuid4)
    page_index: int
    index_on_page: int
    bbox: BBox | None = None  # region of the drawing on the page (PDF points); None = whole page
    label: str | None = None  # e.g. the figure caption printed with it, as read
    source: str = ""  # extraction method of the sheet's words (text layer / OCR)

    def __post_init__(self) -> None:
        _check_uuid(self.id, "id")
        if self.page_index < 0 or self.index_on_page < 0:
            raise ValueError("page_index and index_on_page must be >= 0")


@dataclass(frozen=True, slots=True, kw_only=True)
class GearDataField:
    """One gear-data value of a drawing with full provenance (Task 04C).

    ``value`` is the NOMINAL printed value (canonical unit); tolerances are kept apart as
    printed deviations (``tol_lower``/``tol_upper``) and as the resulting absolute ``limits``.
    A missing or unreadable value is ``None``, never zero. ``origin`` separates values read
    from the drawing, values calculated by the program and values entered by a person;
    ``verification_state`` separately says whether a person confirmed the value. A
    correction is a new USER_ENTERED field and a confirmation a HUMAN_VERIFIED copy; both
    ``supersede`` the field they replace, which stays unchanged.
    """

    id: UUID = field(default_factory=uuid4)
    key: str  # catalogue key (domain.gear_data.GEAR_KEYS) or "diameter_dimension"/"caption"
    sheet_id: UUID | None
    section: DrawingSection
    origin: ValueOrigin
    read_state: FieldReadState
    raw_label: str | None = None
    raw_value: str | None = None
    raw_unit: str | None = None
    value: Quantity | None = None
    text_value: str | None = None  # non-numeric values (material, gear form, quality grade ...)
    plane: ReferencePlane = ReferencePlane.UNSPECIFIED
    tolerance_kind: ToleranceKind = ToleranceKind.NONE
    tolerance_raw: str | None = None
    tol_lower: Quantity | None = None  # signed deviation as printed (asymmetric/symmetric)
    tol_upper: Quantity | None = None
    limits: Bound | None = None  # absolute limits (DRAWING_REQUIREMENTS scope); None = not stated
    fit_raw: str | None = None  # ISO fit code as printed (e.g. "H7"); no numeric limits derived
    standard_raw: str | None = None  # standard named with the value (e.g. for a quality grade)
    verification_state: VerificationState = VerificationState.CANDIDATE
    confidence: Decimal | None = None
    evidence: tuple[Evidence, ...] = ()
    readings: tuple[str, ...] = ()  # every independent reading, as "method: text"
    notes: tuple[str, ...] = ()  # stable reader notes (e.g. SYMBOL_GLYPH_ASSUMED_DEGREE)
    derived_from: tuple[UUID, ...] = ()  # CALCULATED: the fields used
    supersedes: UUID | None = None  # correction / confirmation: the field it replaces
    author: str | None = None  # correction / confirmation: self-reported name
    reason: str | None = None
    created_at: datetime | None = None

    def __post_init__(self) -> None:
        _check_uuid(self.id, "id")
        if not self.key:
            raise ValueError("key is required")
        _check_uuid(self.sheet_id, "sheet_id", optional=True)
        _check_enum(self.section, DrawingSection, "section")
        _check_enum(self.origin, ValueOrigin, "origin")
        _check_enum(self.read_state, FieldReadState, "read_state")
        _check_enum(self.plane, ReferencePlane, "plane")
        _check_enum(self.tolerance_kind, ToleranceKind, "tolerance_kind")
        _check_enum(self.verification_state, VerificationState, "verification_state")
        _check_optional(self.value, Quantity, "value")
        _check_optional(self.limits, Bound, "limits")
        if self.limits is not None and self.limits.source is not RequirementScope.DRAWING_REQUIREMENTS:
            raise ValueError("drawing limits must have source DRAWING_REQUIREMENTS")
        human = self.origin is ValueOrigin.USER_ENTERED or self.supersedes is not None
        if human and (not (self.author or "").strip() or not (self.reason or "").strip() or self.created_at is None):
            raise ValueError("a person's entry or confirmation needs author, reason and time")
        if self.created_at is not None and self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")
        if (self.supersedes is not None and self.origin is not ValueOrigin.USER_ENTERED
                and self.verification_state is not VerificationState.HUMAN_VERIFIED):
            raise ValueError("only a correction or a confirmation can supersede another field")
        if self.origin is ValueOrigin.CALCULATED and not self.derived_from:
            raise ValueError("a calculated field must name the fields it was calculated from")
        if self.origin is ValueOrigin.DIRECT_READ and not self.evidence:
            raise ValueError("a value read from the drawing must have evidence")
        if self.confidence is not None and not Decimal(0) <= self.confidence <= Decimal(1):
            raise ValueError("confidence must be within [0, 1]")


@dataclass(frozen=True, slots=True, kw_only=True)
class DrawingConflict:
    """Disagreement shown to the user; it is never resolved silently."""

    id: UUID = field(default_factory=uuid4)
    key: str
    kind: DrawingConflictKind
    field_ids: tuple[UUID, ...]
    sheet_id: UUID | None = None
    detail: str = ""  # values as printed/computed, for display

    def __post_init__(self) -> None:
        _check_enum(self.kind, DrawingConflictKind, "kind")


@dataclass(frozen=True, slots=True, kw_only=True)
class DrawingInfo:
    """What the drawing reader recognised (title block, gear type, tolerance basis)."""

    document_id: UUID
    adapter_id: str
    adapter_version: str
    layout: str | None
    part_number_raw: str | None
    revision_raw: str | None
    units_raw: str | None
    gear_type: GearType
    synthetic_format: bool
    coverage_verified: bool
    rule: RuleRef | None = None
    notes: tuple[str, ...] = ()
    evidence: tuple[Evidence, ...] = ()
    warnings: tuple[str, ...] = ()
    # Task 04C gear data (None for drawings read before 04C: older snapshots stay byte-identical)
    sheets: tuple[DrawingSheet, ...] | None = field(default=None, metadata=OMIT_NONE)
    gear_data: tuple[GearDataField, ...] | None = field(default=None, metadata=OMIT_NONE)
    conflicts: tuple[DrawingConflict, ...] | None = field(default=None, metadata=OMIT_NONE)
    part_name_raw: str | None = field(default=None, metadata=OMIT_NONE)


@dataclass(frozen=True, slots=True, kw_only=True)
class LimitDifference:
    """Report limit and drawing requirement differ for the same observation (shown, never merged)."""

    observation_id: UUID
    requirement_id: UUID
    parameter_id: str
    report_bound: Bound | None
    drawing_bound: Bound | None
    report_verdict: Verdict
    drawing_verdict: Verdict


@dataclass(frozen=True, slots=True, kw_only=True)
class GradeResult:
    """Achieved grade of one characteristic under one rule (never interpolated)."""

    parameter_id: str
    flank: Flank
    rule_id: str
    rule_version: str
    status: GradeStatus
    grade: str | None
    observation_ids: tuple[UUID, ...]
    evaluated_bound: Bound | None
    reason_codes: tuple[ReasonCode, ...]
    tighter_grade_undecided: bool = False
    nominal_only: bool = True


@dataclass(frozen=True, slots=True, kw_only=True)
class GradeSummary:
    """Scoped limiting grade: only for the characteristics that were measured and evaluated."""

    rule_id: str
    rule_version: str
    standard: str
    edition: str
    synthetic: bool
    status: GradeStatus
    limiting_grade: str | None
    target_grade: str | None  # from the drawing; never changed by the achieved grade
    complete: bool  # all characteristics the rule requires were evaluated
    missing_parameters: tuple[str, ...]
    results: tuple[GradeResult, ...]
    reason_codes: tuple[ReasonCode, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class DrawingEvaluation:
    """Drawing-requirement scope of a run, kept apart from the report-limit scope."""

    drawing: DrawingInfo
    requirements: tuple[Requirement, ...]
    part_match: MatchState
    revision_match: MatchState
    results: tuple[EvaluationResult, ...]
    scoped_verdict: ScopedVerdict
    differences: tuple[LimitDifference, ...] = ()
    missing_requirements: tuple[str, ...] = ()  # requirement keys without any bound measurement
    grades: GradeSummary | None = None

    def requirement(self, requirement_id: UUID) -> Requirement:
        for r in self.requirements:
            if r.id == requirement_id:
                return r
        raise KeyError(requirement_id)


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
    drawing: DrawingEvaluation | None = field(default=None, metadata=OMIT_NONE)  # S4, optional

    def __post_init__(self) -> None:
        if self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")

    @property
    def overall_verdict(self) -> Verdict:
        """Most severe of the report-limit and drawing verdicts (a drawing never rescues a report NOK)."""
        verdicts = [self.scoped_verdict.verdict]
        if self.drawing is not None:
            verdicts.append(self.drawing.scoped_verdict.verdict)
        for v in (Verdict.NOK, Verdict.REVIEW_REQUIRED, Verdict.INSUFFICIENT_DATA):
            if v in verdicts:
                return v
        if any(v is not Verdict.OK for v in verdicts):
            return Verdict.INSUFFICIENT_DATA  # fail closed for any value outside the scoped set
        return Verdict.OK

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


@dataclass(frozen=True, slots=True, kw_only=True)
class GearDataReview:
    """Append-only record of a person's correction or confirmation of one drawing gear-data value.

    ``slot`` addresses the value on the drawing (page, drawing on the page, section, key,
    plane) so it can be applied again to a later reading of the same document. ``entry``
    is the new field; it creates ``new_run_id``; earlier runs are unchanged.
    """

    id: UUID = field(default_factory=uuid4)
    created_at: datetime
    drawing_document_id: UUID
    slot: str
    # None when the decision was made on the drawings page (05C), outside any analysis run
    source_run_id: UUID | None
    new_run_id: UUID | None
    entry: GearDataField
    author: str
    reason: str
    action: str = "GEAR_DATA_CORRECTION"  # or GEAR_DATA_CONFIRMATION
    # what the replaced field said (domain.gear_data.field_signature); applied again only to an
    # identical reading, so a decision about one reading never carries over to a different one
    replaced_signature: str | None = None

    def __post_init__(self) -> None:
        if not self.author.strip() or not self.reason.strip():
            raise ValueError("author and reason are required")
        if self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")
        if self.action not in GEAR_DATA_ACTIONS:
            raise ValueError("unknown gear data action")


GEAR_DATA_ACTIONS = ("GEAR_DATA_CORRECTION", "GEAR_DATA_CONFIRMATION")


@dataclass(frozen=True, slots=True, kw_only=True)
class RequirementReview:
    """Append-only human confirmation of one drawing requirement as read.

    It applies to the exact drawing document and requirement content (``requirement_key``);
    ``author`` is self-reported. It creates ``new_run_id``; earlier runs are unchanged.
    """

    id: UUID = field(default_factory=uuid4)
    created_at: datetime
    drawing_document_id: UUID
    requirement_key: str
    # None when the decision was made on the drawings page (05C), outside any analysis run
    source_run_id: UUID | None
    new_run_id: UUID | None
    requirement: Requirement
    author: str
    reason: str
    action: str = "CONFIRM"

    def __post_init__(self) -> None:
        if not self.author.strip() or not self.reason.strip():
            raise ValueError("author and reason are required")
        if self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")


__all__ = [
    "AnalysisRun",
    "RequirementReview",
    "DrawingConflict",
    "DrawingEvaluation",
    "DrawingInfo",
    "DrawingSheet",
    "GearDataField",
    "GearDataReview",
    "GradeResult",
    "GradeSummary",
    "LimitDifference",
    "Requirement",
    "RuleRef",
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
    "SubReport",
    "ScopedVerdict",
]
