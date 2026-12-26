"""Stable machine enums of the domain model.

Values are persisted and exported, so they must never be renamed. User-facing
text comes from the localization catalogs (keys ``verdict.<VALUE>`` etc.).
"""

from __future__ import annotations

from enum import StrEnum


class SourceKind(StrEnum):
    """Origin of a document. Synthetic data must never be mixed with production."""

    PUBLIC = "PUBLIC"
    SYNTHETIC = "SYNTHETIC"
    AUTHORIZED = "AUTHORIZED"


class ValueKind(StrEnum):
    ABSOLUTE_DIMENSION = "ABSOLUTE_DIMENSION"
    SIGNED_DEVIATION = "SIGNED_DEVIATION"
    NONNEGATIVE_MAGNITUDE = "NONNEGATIVE_MAGNITUDE"
    GRADE = "GRADE"
    BOOLEAN = "BOOLEAN"
    UNKNOWN = "UNKNOWN"


class ObservationScope(StrEnum):
    TOOTH = "TOOTH"
    FLANK_SUMMARY = "FLANK_SUMMARY"
    ALL_TEETH_SUMMARY = "ALL_TEETH_SUMMARY"
    MEAN = "MEAN"
    SEGMENT = "SEGMENT"
    FEATURE = "FEATURE"
    UNKNOWN = "UNKNOWN"


class Flank(StrEnum):
    LEFT = "LEFT"
    RIGHT = "RIGHT"
    BOTH = "BOTH"
    UNKNOWN = "UNKNOWN"
    NA = "NA"


class VerificationState(StrEnum):
    """VERIFIED means supported parser/format validation with evidence,
    not merely a high OCR confidence."""

    CANDIDATE = "CANDIDATE"
    VERIFIED = "VERIFIED"
    HUMAN_VERIFIED = "HUMAN_VERIFIED"
    CONFLICT = "CONFLICT"
    UNREADABLE = "UNREADABLE"


TRUSTED_VERIFICATION_STATES = frozenset(
    {VerificationState.VERIFIED, VerificationState.HUMAN_VERIFIED}
)


class DeviceVerdict(StrEnum):
    """Verdict printed by the measuring device/software. Never recomputed."""

    OK = "OK"
    NOK = "NOK"
    UNKNOWN = "UNKNOWN"


class Verdict(StrEnum):
    """Software (program) verdict.

    Aggregated (scoped) verdicts use only OK, NOK, REVIEW_REQUIRED and
    INSUFFICIENT_DATA. Individual result rows may additionally be
    NOT_APPLICABLE or UNSUPPORTED. All verdicts are advisory.
    """

    OK = "OK"
    NOK = "NOK"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    UNSUPPORTED = "UNSUPPORTED"


class HumanDisposition(StrEnum):
    """Human disposition is separate from every software verdict.

    Only PENDING exists in S1; recording dispositions is task S5.
    """

    PENDING = "PENDING"


class CorrectionKind(StrEnum):
    VALUE_CORRECTION = "VALUE_CORRECTION"
    VALUE_CONFIRMATION = "VALUE_CONFIRMATION"
    DETAIL_CORRECTION = "DETAIL_CORRECTION"  # P4: tooth, flank, scope, parameter or printed limits
    TOOTH_ASSIGNMENT = "TOOTH_ASSIGNMENT"  # P4: one tooth number given to a table column at once


class RequirementScope(StrEnum):
    """Which requirement set a verdict refers to. Never mixed silently."""

    REPORT_LIMITS = "REPORT_LIMITS"
    DRAWING_REQUIREMENTS = "DRAWING_REQUIREMENTS"


class LimitType(StrEnum):
    UPPER_ONLY = "UPPER_ONLY"
    LOWER_ONLY = "LOWER_ONLY"
    INTERVAL = "INTERVAL"
    BOOLEAN = "BOOLEAN"
    UNKNOWN = "UNKNOWN"


class BoundSide(StrEnum):
    LOWER = "LOWER"
    UPPER = "UPPER"


class PolicyKind(StrEnum):
    NOMINAL_ONLY = "NOMINAL_ONLY"
    INTERVAL_GUARD_BAND = "INTERVAL_GUARD_BAND"


class ReasonCode(StrEnum):
    """Stable reason codes (docs/DECISION_ENGINE.md). Localized via ``reason.<CODE>``."""

    # Codes listed in docs/DECISION_ENGINE.md
    LIMIT_EXCEEDED = "LIMIT_EXCEEDED"
    WITHIN_LIMIT = "WITHIN_LIMIT"
    UNIT_CONFLICT = "UNIT_CONFLICT"
    UNREADABLE = "UNREADABLE"
    UNKNOWN_LAYOUT = "UNKNOWN_LAYOUT"
    MISSING_REQUIREMENT = "MISSING_REQUIREMENT"
    REVISION_CONFLICT = "REVISION_CONFLICT"
    AUTHORITY_CONFLICT = "AUTHORITY_CONFLICT"
    METHOD_MISMATCH = "METHOD_MISMATCH"
    UNKNOWN_UNCERTAINTY = "UNKNOWN_UNCERTAINTY"
    UNCERTAINTY_OVERLAP = "UNCERTAINTY_OVERLAP"
    DEVICE_DISAGREEMENT = "DEVICE_DISAGREEMENT"
    VERIFIED_OVERRIDE = "VERIFIED_OVERRIDE"
    UNSUPPORTED_RULE = "UNSUPPORTED_RULE"
    INCOMPLETE_COVERAGE = "INCOMPLETE_COVERAGE"
    AI_UNAVAILABLE = "AI_UNAVAILABLE"
    # Validation codes added in S1 (documented in docs/DECISION_ENGINE.md)
    MISSING_VALUE = "MISSING_VALUE"
    MISSING_UNIT = "MISSING_UNIT"
    INVALID_VALUE = "INVALID_VALUE"
    INVALID_BOUNDS = "INVALID_BOUNDS"
    SEMANTIC_TYPE_UNKNOWN = "SEMANTIC_TYPE_UNKNOWN"
    AMBIGUOUS_SCOPE = "AMBIGUOUS_SCOPE"
    MISSING_EVIDENCE = "MISSING_EVIDENCE"
    UNVERIFIED_VALUE = "UNVERIFIED_VALUE"
    VALUE_CONFLICT = "VALUE_CONFLICT"
    EMPTY_RESULT_SET = "EMPTY_RESULT_SET"
    # Drawing requirement codes added in S4 (documented in docs/DECISION_ENGINE.md)
    REVISION_UNKNOWN = "REVISION_UNKNOWN"
    PART_MISMATCH = "PART_MISMATCH"
    PART_UNKNOWN = "PART_UNKNOWN"
    UNVERIFIED_REQUIREMENT = "UNVERIFIED_REQUIREMENT"
    MISSING_MEASUREMENT = "MISSING_MEASUREMENT"
    VALUE_KIND_MISMATCH = "VALUE_KIND_MISMATCH"
    LIMIT_DIFFERENCE = "LIMIT_DIFFERENCE"
    GEOMETRY_UNSUPPORTED = "GEOMETRY_UNSUPPORTED"


class GearType(StrEnum):
    """Stated explicitly by the drawing; never guessed (e.g. from the sign of a tooth count)."""

    SPUR_EXTERNAL = "SPUR_EXTERNAL"
    HELICAL_EXTERNAL = "HELICAL_EXTERNAL"
    SPUR_INTERNAL = "SPUR_INTERNAL"
    HELICAL_INTERNAL = "HELICAL_INTERNAL"
    INVOLUTE_SPLINE = "INVOLUTE_SPLINE"
    BEVEL = "BEVEL"  # Task 04C: stated bevel gear (internal/external does not apply)
    UNKNOWN = "UNKNOWN"


class MatchState(StrEnum):
    """Result of comparing an identifier (part number, drawing revision) between report and drawing."""

    MATCH = "MATCH"
    MISMATCH = "MISMATCH"
    UNKNOWN = "UNKNOWN"  # missing on at least one side: never assumed (no automatic latest revision)


class RequirementOrigin(StrEnum):
    DRAWING_TABLE = "DRAWING_TABLE"  # explicit limits printed on the drawing
    DRAWING_RULE = "DRAWING_RULE"  # limits to be taken from a referenced rule (standard/edition/grade)


class GradeStatus(StrEnum):
    GRADE = "GRADE"
    NO_SUPPORTED_GRADE = "NO_SUPPORTED_GRADE"
    UNSUPPORTED = "UNSUPPORTED"
    INSUFFICIENT = "INSUFFICIENT"


# -- drawing gear data (Task 04C) ------------------------------------------------------------
class ValueOrigin(StrEnum):
    """Where a drawing value comes from. Kept apart everywhere; never shown as another origin."""

    DIRECT_READ = "DIRECT_READ"  # printed on the drawing and read by the reader (text layer or OCR)
    CALCULATED = "CALCULATED"  # computed by the program from other values (never shown as read)
    USER_ENTERED = "USER_ENTERED"  # typed by a person (correction); author and reason kept


class DrawingSection(StrEnum):
    """Part of the drawing a value was read from."""

    TITLE_BLOCK = "TITLE_BLOCK"
    GEAR_TABLE = "GEAR_TABLE"
    GENERAL_NOTES = "GENERAL_NOTES"
    DIMENSION = "DIMENSION"  # a dimension on a view, not assigned to a gear parameter
    CAPTION = "CAPTION"  # figure caption / document text next to a drawing (not the drawing itself)
    UNKNOWN = "UNKNOWN"


class ReferencePlane(StrEnum):
    """Normal / transverse section of a module or pressure angle, as printed. Never assumed."""

    NORMAL = "NORMAL"
    TRANSVERSE = "TRANSVERSE"
    UNSPECIFIED = "UNSPECIFIED"


class FieldReadState(StrEnum):
    """Reader outcome for one drawing value."""

    READ = "READ"  # text layer: one exact reading
    AGREED = "AGREED"  # several independent OCR readings agree
    SINGLE_READING = "SINGLE_READING"  # only one OCR reading produced a value; others unreadable
    CONFLICT = "CONFLICT"  # readings disagree: no value is chosen
    UNREADABLE = "UNREADABLE"  # label found, value not readable
    UNIT_UNKNOWN = "UNIT_UNKNOWN"  # number read, unit not stated/recognised: no quantity built


class ToleranceKind(StrEnum):
    NONE = "NONE"
    SYMMETRIC = "SYMMETRIC"  # nominal +/- t
    ASYMMETRIC = "ASYMMETRIC"  # nominal +a / -b (signed deviations)
    MAX = "MAX"  # upper limit only
    MIN = "MIN"  # lower limit only
    LIMITS = "LIMITS"  # lower and upper limit printed directly
    FIT_CODE = "FIT_CODE"  # ISO fit (e.g. H7): kept raw, no numeric limits generated
    GENERAL = "GENERAL"  # general tolerance note: never applied to gear deviations
    UNPARSED = "UNPARSED"  # tolerance text present but not understood


class DrawingConflictKind(StrEnum):
    SOURCE_DISAGREEMENT = "SOURCE_DISAGREEMENT"  # e.g. gear table vs. figure caption
    OCR_DISAGREEMENT = "OCR_DISAGREEMENT"  # independent readings of one cell differ
    GEOMETRY_INCONSISTENT = "GEOMETRY_INCONSISTENT"  # e.g. spur d != m*z
    DUPLICATE_VALUE = "DUPLICATE_VALUE"  # the same parameter printed twice with different values
    TOLERANCE_DIFFERENCE = "TOLERANCE_DIFFERENCE"  # drawing vs. report tolerance (identity confirmed)
