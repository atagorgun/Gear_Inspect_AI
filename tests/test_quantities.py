"""Deterministic Decimal parsing and unit normalization."""

from decimal import Decimal

import pytest

from gearinspect.domain.quantities import Dimension, Quantity, QuantityError, parse_decimal


@pytest.mark.parametrize(
    ("text", "sep", "expected"),
    [
        ("12.4", ".", "12.4"),
        ("12,4", ",", "12.4"),
        ("-12", ".", "-12"),
        ("−12", ".", "-12"),  # Unicode minus sign
        ("+0.010", ".", "0.010"),
        ("  7 ", ".", "7"),
    ],
)
def test_parse_decimal_accepts_plain_numbers(text, sep, expected):
    assert parse_decimal(text, decimal_separator=sep) == Decimal(expected)


@pytest.mark.parametrize(
    ("text", "sep"),
    [
        ("1,234.5", "."),  # thousands separator: ambiguous
        ("1.234,5", ","),
        ("12,4", "."),  # wrong declared separator
        ("NaN", "."),
        ("Infinity", "."),
        ("1e3", "."),
        ("", "."),
        ("12.", "."),
        ("±10", "."),
        ("12 µm", "."),
    ],
)
def test_parse_decimal_rejects_ambiguous_or_invalid(text, sep):
    with pytest.raises(QuantityError):
        parse_decimal(text, decimal_separator=sep)


def test_float_is_rejected_everywhere():
    with pytest.raises(TypeError):
        parse_decimal(12.4)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        Quantity.of(12.4, "mm")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        Quantity(12.4, "mm")  # type: ignore[arg-type]


def test_nan_and_infinite_decimals_rejected():
    for bad in (Decimal("NaN"), Decimal("Infinity"), Decimal("-Infinity")):
        with pytest.raises(QuantityError):
            Quantity(bad, "mm")


@pytest.mark.parametrize("unit", ["µm", "μm", "um"])  # micro sign, Greek mu, ASCII
def test_micrometre_variants_normalize_exactly(unit):
    quantity = Quantity.of("12.4", unit)
    assert quantity.value == Decimal("0.0124")
    assert quantity.unit == "mm"
    assert quantity.dimension is Dimension.LENGTH
    assert quantity.to("µm") == Decimal("12.4")


def test_angle_and_canonical_units():
    assert Quantity.of("20", "°").unit == "deg"
    assert Quantity.of("0.012", "mm").value == Decimal("0.012")


@pytest.mark.parametrize("unit", ["", "MM", "inch", "nm", "'", "mrad"])
def test_unknown_units_rejected_never_inferred(unit):
    with pytest.raises(QuantityError):
        Quantity.of("10", unit)


def test_non_canonical_direct_construction_rejected():
    with pytest.raises(QuantityError):
        Quantity(Decimal("10"), "µm")


def test_cross_dimension_conversion_rejected():
    with pytest.raises(QuantityError):
        Quantity.of("10", "mm").to("deg")


def test_no_silent_rounding():
    # 60 significant digits fit; the result must be exact or raise.
    long_value = "1." + "1" * 55
    assert Quantity.of(long_value, "µm").to("µm") == Decimal(long_value)
