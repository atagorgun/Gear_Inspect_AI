"""Part identity helpers (05B). Pure functions; no database, no Qt.

A part code is kept exactly as written (``raw``). The normalized form is used only to *find*
possibly identical parts: it never merges parts by itself. A similar code produces a suggestion that
a person must accept or reject.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import Enum

# Characters that commonly differ between documents for the same code (spacing, separators).
_SEPARATORS = set(" \t-_./\\")


class ObjectType(str, Enum):
    """Objects that can be linked, labelled or archived."""

    RUN = "RUN"
    PART = "PART"
    DRAWING = "DRAWING"
    DOCUMENT = "DOCUMENT"


class LinkAction(str, Enum):
    LINK = "LINK"
    UNLINK = "UNLINK"


class ArchiveAction(str, Enum):
    ARCHIVE = "ARCHIVE"
    RESTORE = "RESTORE"


class LabelAction(str, Enum):
    ADD = "ADD"
    REMOVE = "REMOVE"


class ValueSource(str, Enum):
    READ = "READ"  # read from a document (with source document)
    ENTERED = "ENTERED"  # typed by a person


def normalize_part_code(raw: str) -> str:
    """Upper-case, compatibility-normalized code without separators. Empty input gives ''."""
    text = unicodedata.normalize("NFKC", raw or "").strip()
    text = "".join(ch for ch in text if ch not in _SEPARATORS)
    # Turkish dotted/dotless i are folded with the rest; this is for search only.
    return text.replace("ı", "i").replace("İ", "I").upper()


def normalize_revision(raw: str) -> str:
    """Revision text for duplicate detection only (case and surrounding spaces ignored)."""
    return " ".join(unicodedata.normalize("NFKC", raw or "").split()).upper()


def _distance_at_most_one(a: str, b: str) -> bool:
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b, strict=True)) == 1
    if len(a) > len(b):
        a, b = b, a
    i = j = 0
    skipped = False
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            i += 1
            j += 1
        elif skipped:
            return False
        else:
            skipped = True
            j += 1
    return True


def is_similar_code(a_normalized: str, b_normalized: str) -> bool:
    """Same normalized code, or one character different for codes of at least 5 characters.

    Used only to warn ("possibly the same part"); never to merge.
    """
    if not a_normalized or not b_normalized:
        return False
    if a_normalized == b_normalized:
        return True
    return min(len(a_normalized), len(b_normalized)) >= 5 and _distance_at_most_one(a_normalized, b_normalized)


# -- 05D: basic part information (manual entry; every field optional) -------------------------
class FieldScope(str, Enum):
    PART = "PART"  # the same for every revision (name, customer)
    REVISION = "REVISION"  # geometry and technical data: kept per revision, never mixed


class FieldKind(str, Enum):
    TEXT = "TEXT"
    CHOICE = "CHOICE"
    LENGTH = "LENGTH"  # mm, > 0
    ANGLE = "ANGLE"  # degrees
    COUNT = "COUNT"  # positive whole number
    RATIO = "RATIO"  # dimensionless, any sign


class PartValueError(ValueError):
    """Refused value; ``code`` is a stable reason code (translated in the UI)."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


@dataclass(frozen=True, slots=True)
class PartField:
    key: str
    scope: FieldScope
    kind: FieldKind
    unit: str | None = None  # canonical unit stored with the value
    choices: tuple[str, ...] = ()
    min_exclusive: Decimal | None = None
    min_inclusive: Decimal | None = None
    max_exclusive: Decimal | None = None


_ZERO, _RIGHT = Decimal("0"), Decimal("90")

# Module and pressure angle are the NORMAL-plane values (for straight teeth normal = transverse).
# Plausibility limits are only geometric (positive length, angle below 90 degrees); no standard
# range is implied.
PART_FIELDS: tuple[PartField, ...] = (
    PartField("name", FieldScope.PART, FieldKind.TEXT),
    PartField("customer", FieldScope.PART, FieldKind.TEXT),
    PartField("gear_type", FieldScope.REVISION, FieldKind.CHOICE,
              choices=("CYLINDRICAL", "BEVEL", "WORM", "INVOLUTE_SPLINE", "OTHER")),
    PartField("gear_body", FieldScope.REVISION, FieldKind.CHOICE, choices=("EXTERNAL", "INTERNAL")),
    PartField("tooth_form", FieldScope.REVISION, FieldKind.CHOICE, choices=("STRAIGHT", "HELICAL")),
    PartField("module", FieldScope.REVISION, FieldKind.LENGTH, "mm", min_exclusive=_ZERO),
    PartField("teeth", FieldScope.REVISION, FieldKind.COUNT, min_exclusive=_ZERO),
    PartField("pressure_angle", FieldScope.REVISION, FieldKind.ANGLE, "deg", min_exclusive=_ZERO,
              max_exclusive=_RIGHT),
    PartField("helix_angle", FieldScope.REVISION, FieldKind.ANGLE, "deg", min_inclusive=_ZERO,
              max_exclusive=_RIGHT),
    PartField("profile_shift", FieldScope.REVISION, FieldKind.RATIO),
    PartField("face_width", FieldScope.REVISION, FieldKind.LENGTH, "mm", min_exclusive=_ZERO),
    PartField("material", FieldScope.REVISION, FieldKind.TEXT),
    PartField("quality_grade", FieldScope.REVISION, FieldKind.TEXT),
)
PART_FIELD_BY_KEY: dict[str, PartField] = {f.key: f for f in PART_FIELDS}
_UNIT_SUFFIXES = {"mm": ("mm",), "deg": ("°", "deg")}


def part_field(key: str) -> PartField:
    found = PART_FIELD_BY_KEY.get(key)
    if found is None:
        raise PartValueError("FIELD_UNKNOWN", key)
    return found


def parse_part_value(key: str, text: str) -> str:
    """Checked text of a value as it will be stored, or ``PartValueError``.

    Numbers are kept as written (a decimal comma becomes a point); nothing is rounded,
    converted or filled in. Empty text is refused: "unknown" is a separate action.
    """
    spec = part_field(key)
    raw = " ".join(unicodedata.normalize("NFKC", text or "").split())
    if not raw:
        raise PartValueError("VALUE_EMPTY")
    if spec.kind is FieldKind.TEXT:
        return raw
    if spec.kind is FieldKind.CHOICE:
        if raw not in spec.choices:
            raise PartValueError("VALUE_NOT_A_CHOICE", raw)
        return raw
    number = raw
    for suffix in _UNIT_SUFFIXES.get(spec.unit or "", ()):
        if number.lower().endswith(suffix):
            number = number[: -len(suffix)].strip()
            break
    if "," in number:
        if "." in number or number.count(",") > 1:
            raise PartValueError("VALUE_NOT_A_NUMBER", raw)
        number = number.replace(",", ".")
    try:
        value = Decimal(number)
    except InvalidOperation:
        raise PartValueError("VALUE_NOT_A_NUMBER", raw) from None
    if not value.is_finite() or not number.lstrip("+-").replace(".", "", 1).isdigit():
        raise PartValueError("VALUE_NOT_A_NUMBER", raw)
    if spec.kind is FieldKind.COUNT and value != value.to_integral_value():
        raise PartValueError("VALUE_NOT_WHOLE", raw)
    if spec.min_exclusive is not None and value <= spec.min_exclusive:
        raise PartValueError("VALUE_OUT_OF_RANGE", raw)
    if spec.min_inclusive is not None and value < spec.min_inclusive:
        raise PartValueError("VALUE_OUT_OF_RANGE", raw)
    if spec.max_exclusive is not None and value >= spec.max_exclusive:
        raise PartValueError("VALUE_OUT_OF_RANGE", raw)
    return number.lstrip("+")


def same_part_value(key: str, a: str | None, b: str | None) -> bool:
    """Equal stored values (numbers compared as Decimal, e.g. '2.0' == '2')."""
    if a is None or b is None:
        return a is b
    if part_field(key).kind in (FieldKind.TEXT, FieldKind.CHOICE):
        return a == b
    try:
        return Decimal(a) == Decimal(b)
    except InvalidOperation:
        return a == b
