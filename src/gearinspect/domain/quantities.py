"""Deterministic Decimal parsing and unit normalization.

Rules (docs/DATA_MODEL.md):
* Decimals come from strings, never from binary floats.
* Canonical length unit is mm (1 µm = 0.001 mm); angles in degrees.
* Units are never inferred from magnitude; unknown units are rejected.
* NaN / infinity / exponent notation / ambiguous separators are rejected.
* All arithmetic is exact; an inexact result raises instead of rounding.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import (
    Clamped,
    Context,
    Decimal,
    DivisionByZero,
    Inexact,
    InvalidOperation,
    Overflow,
    Rounded,
    Underflow,
)
from enum import StrEnum


class QuantityError(ValueError):
    """Raised when a number or unit cannot be normalized deterministically."""


class Dimension(StrEnum):
    LENGTH = "LENGTH"
    ANGLE = "ANGLE"
    DIMENSIONLESS = "DIMENSIONLESS"


CANONICAL_UNITS: dict[Dimension, str] = {
    Dimension.LENGTH: "mm",
    Dimension.ANGLE: "deg",
    Dimension.DIMENSIONLESS: "1",
}

# Explicit unit table. "µ" (U+00B5 micro sign) and "μ" (U+03BC Greek mu) and
# the ASCII fallback "u" are all accepted for micrometre (DOCUMENT_PARSING.md).
_UNITS: dict[str, tuple[Dimension, Decimal]] = {
    "mm": (Dimension.LENGTH, Decimal("1")),
    "µm": (Dimension.LENGTH, Decimal("0.001")),
    "μm": (Dimension.LENGTH, Decimal("0.001")),
    "um": (Dimension.LENGTH, Decimal("0.001")),
    "deg": (Dimension.ANGLE, Decimal("1")),
    "°": (Dimension.ANGLE, Decimal("1")),
    "1": (Dimension.DIMENSIONLESS, Decimal("1")),
}

# Exact arithmetic context: any rounding raises instead of silently changing a value.
EXACT = Context(
    prec=60,
    traps=[Inexact, Rounded, InvalidOperation, DivisionByZero, Overflow, Underflow, Clamped],
)

# ASCII digits only: "\d" would also accept full-width or Arabic-Indic digits.
_NUMBER_RE = re.compile(r"[+-]?[0-9]+(\.[0-9]+)?")
_MINUS_SIGNS = {"−": "-", "‒": "-", "–": "-"}


def parse_decimal(text: str, *, decimal_separator: str = ".") -> Decimal:
    """Parse a plain decimal number from its source text.

    The decimal separator must be declared explicitly; thousands separators and
    exponent notation are rejected because they are ambiguous in TR/EN/DE text.
    """
    if not isinstance(text, str):
        raise TypeError("parse_decimal accepts only str (never float)")
    if decimal_separator not in (".", ","):
        raise QuantityError(f"unsupported decimal separator {decimal_separator!r}")
    s = text.strip()
    for src, dst in _MINUS_SIGNS.items():
        s = s.replace(src, dst)
    other = "," if decimal_separator == "." else "."
    if other in s:
        raise QuantityError(f"ambiguous number format: {text!r}")
    if decimal_separator == ",":
        s = s.replace(",", ".")
    if not _NUMBER_RE.fullmatch(s):
        raise QuantityError(f"not a plain decimal number: {text!r}")
    return Decimal(s)


def require_finite_decimal(value: object, *, name: str = "value") -> Decimal:
    if isinstance(value, bool) or not isinstance(value, Decimal):
        raise TypeError(f"{name} must be Decimal (got {type(value).__name__})")
    if not value.is_finite():
        raise QuantityError(f"{name} must be finite (got {value})")
    return value


def unit_info(unit: str) -> tuple[Dimension, Decimal]:
    try:
        return _UNITS[unit.strip()]
    except KeyError:
        raise QuantityError(f"unknown or unsupported unit: {unit!r}") from None


def is_known_unit(unit: str) -> bool:
    return unit.strip() in _UNITS


def decimal_to_str(value: Decimal) -> str:
    """Fixed-point text (never exponent notation) for storage and display."""
    return format(value, "f")


@dataclass(frozen=True, slots=True)
class Quantity:
    """A finite Decimal value in the canonical unit of its dimension."""

    value: Decimal
    unit: str

    def __post_init__(self) -> None:
        require_finite_decimal(self.value)
        if self.unit not in CANONICAL_UNITS.values():
            raise QuantityError(
                f"Quantity must be in a canonical unit, got {self.unit!r}; use Quantity.of()"
            )

    @property
    def dimension(self) -> Dimension:
        return unit_info(self.unit)[0]

    @classmethod
    def of(cls, value: str | Decimal, unit: str, *, decimal_separator: str = ".") -> Quantity:
        """Build a canonical quantity from a value given in any supported unit."""
        if isinstance(value, str):
            number = parse_decimal(value, decimal_separator=decimal_separator)
        else:
            number = require_finite_decimal(value)
        dimension, factor = unit_info(unit)
        canonical = EXACT.multiply(number, factor)
        return cls(canonical, CANONICAL_UNITS[dimension])

    def to(self, unit: str) -> Decimal:
        """Exact value expressed in another unit of the same dimension (for display)."""
        dimension, factor = unit_info(unit)
        if dimension is not self.dimension:
            raise QuantityError(f"cannot express {self.unit} as {unit}")
        return EXACT.divide(self.value, factor)

    def same_dimension(self, other: Quantity) -> bool:
        return self.dimension is other.dimension

    def __str__(self) -> str:
        return f"{decimal_to_str(self.value)} {self.unit}"
