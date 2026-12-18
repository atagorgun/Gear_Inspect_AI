"""S3: vendor names alone are never a layout (Klingelnberg 04A, Gleason 04B), scoped TR/EN/DE vocabulary,
and strict number/unit parsing against look-alike characters (OCR confusions).

All documents are synthetic. No vendor layout is assumed.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest

from gearinspect.domain.engine import analyze_report_limits
from gearinspect.domain.enums import DeviceVerdict, Flank, ReasonCode, Verdict, VerificationState
from gearinspect.domain.models import NOMINAL_ONLY_POLICY, CoverageSpec
from gearinspect.domain.quantities import Quantity, QuantityError, parse_decimal
from gearinspect.parsers.base import UnsupportedCode, UnsupportedDocument
from gearinspect.parsers.blocked_vendor import (
    BLOCKED_VENDORS,
    CANDIDATE_VENDOR_TEMPLATES,
    SUPPORTED_VENDOR_TEMPLATES,
    GleasonAdapter,
)
from gearinspect.parsers.klingelnberg import KlingelnbergAdapter
from gearinspect.parsers.dictionary import VOCABULARY, normalize_text
from gearinspect.parsers.pdf_text import extract_text
from gearinspect.parsers.registry import detect
from gearinspect.synthetic import report_format as fmt
from gearinspect.synthetic.generator import Row, SyntheticReport, render, scenario
from gearinspect.synthetic.pdf_writer import TextItem, build_pdf

DOC = uuid.UUID("00000000-0000-4000-8000-0000000000bb")


def _detect(lines):
    return detect(extract_text(build_pdf([[TextItem(40, 40 + 20 * i, t) for i, t in enumerate(lines)]])))


# -- vendors -------------------------------------------------------------------
@pytest.mark.parametrize("text", ["GLEASON GAMA report", "gleason", "Gleason-Pfauter"])
def test_gleason_name_alone_is_not_a_report(text):
    # Task 04B: GAMA reports are recognised by their layout; a name in an article or
    # catalogue is no measurement report.
    d = _detect([text, "fHa 8 12,4 OK"])
    assert d.adapter is None and d.unsupported is UnsupportedCode.UNKNOWN_LAYOUT
    with pytest.raises(UnsupportedDocument) as err:
        GleasonAdapter().extract(extract_text(build_pdf([[TextItem(40, 40, text)]])), DOC)
    assert err.value.code is UnsupportedCode.UNKNOWN_LAYOUT


def test_vendor_names_side_by_side_match_no_adapter():
    d = _detect(["Klingelnberg", "Gleason"])
    assert d.adapter is None and d.unsupported is UnsupportedCode.UNKNOWN_LAYOUT


def test_synthetic_report_mentioning_gleason_stays_synthetic():
    report = scenario("ok")
    report.extra_lines = ["Comparison note: Gleason"]
    d = detect(extract_text(render(report)))
    assert d.unsupported is None and d.adapter.synthetic


def test_supported_template_list_is_honest():
    assert SUPPORTED_VENDOR_TEMPLATES == ()  # no real vendor template is production-validated
    assert set(CANDIDATE_VENDOR_TEMPLATES) == {"KLN-DIN3962-CYL", "KLN-DIN3965-BEVEL-T2T",
                                               "GLN-GAMA-STD-INVOLUTE", "GLN-GAMA-ADV-WAVINESS"}
    assert BLOCKED_VENDORS == ()
    assert not GleasonAdapter().synthetic and GleasonAdapter().version.endswith("candidate")
    assert not KlingelnbergAdapter().synthetic and KlingelnbergAdapter().version.endswith("candidate")


# -- vocabulary ----------------------------------------------------------------
def test_normalization_unifies_unicode_forms_but_keeps_case():
    assert normalize_text("sag\u0306") == normalize_text("sağ")  # decomposed breve
    assert normalize_text("\u00b5m") == normalize_text("\u03bcm")  # micro sign vs Greek mu
    assert normalize_text("  i.O. ") == "i.O."
    assert normalize_text("I.O.") != normalize_text("i.O.")
    assert normalize_text("İ") != normalize_text("I") and normalize_text("ı") != normalize_text("i")


@pytest.mark.parametrize(("language", "field", "text", "concept"), [
    ("tr", "flank", "sağ", "RIGHT"),
    ("tr", "flank", "sag\u0306", "RIGHT"),
    ("tr", "flank", "sol", "LEFT"),
    ("de", "flank", "re", "RIGHT"),
    ("en", "flank", "R", "RIGHT"),
    ("de", "result", "n.i.O.", "NOK"),
    ("tr", "result", "RET", "NOK"),
    ("en", "header", "Actual", "value"),
    ("tr", "header", "Ölçülen", "value"),
])
def test_vocabulary_lookup(language, field, text, concept):
    assert VOCABULARY.lookup(fmt.FORMAT_ID, language, field, text) == concept


@pytest.mark.parametrize(("language", "field", "text"), [
    ("tr", "flank", "sag"),  # OCR dropped the breve: unknown, not guessed
    ("tr", "flank", "SAĞ"),  # different printed form
    ("de", "flank", "sağ"),  # term of another language
    ("en", "result", "i.O."),
    ("de", "result", "i.0."),  # zero instead of letter O
    ("tr", "flank", None),
])
def test_vocabulary_never_guesses(language, field, text):
    assert VOCABULARY.lookup(fmt.FORMAT_ID, language, field, text) is None


def test_vocabulary_is_scoped_to_format():
    assert VOCABULARY.lookup("Klingelnberg", "de", "flank", "re") is None
    assert VOCABULARY.languages(fmt.FORMAT_ID) == ("de", "en", "tr")


# -- number parsing --------------------------------------------------------------
@pytest.mark.parametrize(("text", "sep", "expected"), [
    ("12,4", ",", "12.4"),
    ("12.4", ".", "12.4"),
    ("-3,2", ",", "-3.2"),
    ("\u22123,2", ",", "-3.2"),  # U+2212 minus sign
    ("\u20133,2", ",", "-3.2"),  # en dash used as minus in typeset reports
    ("+0,5", ",", "0.5"),
    (" 7 ", ".", "7"),
])
def test_parse_accepts_only_plain_numbers(text, sep, expected):
    assert parse_decimal(text, decimal_separator=sep) == Decimal(expected)


@pytest.mark.parametrize(("text", "sep"), [
    ("O,5", ","),  # letter O for zero
    ("0,S", ","),  # letter S for 5
    ("l2,4", ","),  # lowercase L for 1
    ("I2.4", "."),  # capital I for 1
    ("1O", "."),
    ("B,0", ","),  # B for 8
    ("12.4", ","),  # wrong decimal separator
    ("12,4", "."),
    ("1.234,5", ","),  # thousands separator
    ("1,234.5", "."),
    ("12, 4", ","),  # broken by a space
    ("- 3,2", ","),  # detached sign
    ("3,2-", ","),  # trailing sign
    ("--3,2", ","),
    ("±3,2", ","),
    ("12,4µm", ","),  # unit glued to the value
    (",5", ","),
    ("5,", ","),
    ("1e3", "."),
    ("NaN", "."),
    ("１２", "."),  # full-width digits
    ("١٢", "."),  # Arabic-Indic digits
    ("", "."),
])
def test_parse_rejects_lookalikes_and_ambiguity(text, sep):
    with pytest.raises(QuantityError):
        parse_decimal(text, decimal_separator=sep)


@pytest.mark.parametrize(("unit", "factor"), [("µm", "0.001"), ("μm", "0.001"), ("um", "0.001"), ("mm", "1")])
def test_units_are_explicit(unit, factor):
    assert Quantity.of("2", unit).value == Decimal("2") * Decimal(factor)


@pytest.mark.parametrize("unit", ["pm", "jum", "µ", "m", "nm", "mm2", "MM", "µrn", "rnm"])
def test_lookalike_units_are_unknown(unit):
    with pytest.raises(QuantityError):
        Quantity.of("2", unit)


# -- end to end through the reader and the engine ---------------------------------
# An unreadable value cell is REVIEW_REQUIRED (unreadable + unverified, source review);
# an unreadable limit with a readable value is INSUFFICIENT_DATA (missing requirement).
def _row(parameter, kind, value, unit="µm", lower="-", upper="10,0"):
    return Row(parameter, kind, "1", "re", value, lower, upper, unit, "i.O.")


CONFUSION_ROWS = [
    (_row("P_LETTER_O", "MAG", "O,5"), Verdict.REVIEW_REQUIRED, ReasonCode.UNREADABLE),
    (_row("P_LETTER_L", "MAG", "l2,4"), Verdict.REVIEW_REQUIRED, ReasonCode.UNREADABLE),
    (_row("P_WRONG_SEP", "MAG", "12.4"), Verdict.REVIEW_REQUIRED, ReasonCode.UNREADABLE),
    (_row("P_THOUSANDS", "ABS", "1.234,5", unit="mm", lower="1.234,0", upper="1.235,0"),
     Verdict.REVIEW_REQUIRED, ReasonCode.UNREADABLE),
    (_row("P_GLUED_UNIT", "MAG", "12,4µm"), Verdict.REVIEW_REQUIRED, ReasonCode.UNREADABLE),
    (_row("P_BAD_UNIT", "MAG", "2,0", unit="pm"), Verdict.REVIEW_REQUIRED, ReasonCode.UNIT_CONFLICT),
    (_row("P_NEG_MAG", "MAG", "-2,0"), Verdict.REVIEW_REQUIRED, ReasonCode.INVALID_VALUE),
    (_row("P_DASH_SGN", "SGN", "–3,2", lower="-5,0", upper="5,0"), Verdict.OK, ReasonCode.WITHIN_LIMIT),
    (_row("P_LIMIT_O", "MAG", "2,0", upper="1O,0"), Verdict.INSUFFICIENT_DATA, ReasonCode.MISSING_REQUIREMENT),
]


def test_lookalike_cells_never_become_values():
    report = SyntheticReport(language="de", overall="i.O.", mandatory=("P_DASH_SGN",),
                             rows=[r for r, _, _ in CONFUSION_ROWS])
    pdf = extract_text(render(report))
    extraction = detect(pdf).adapter.extract(pdf, DOC)
    by_param = {o.parameter_id: o for o in extraction.observations}
    run = analyze_report_limits(extraction.observations, policy=NOMINAL_ONLY_POLICY,
                                coverage=extraction.coverage, device_verdict=DeviceVerdict.OK, is_synthetic=True)
    results = {r.parameter_id: r for r in run.results}
    for r, verdict, reason in CONFUSION_ROWS:
        obs, res = by_param[r.parameter], results[r.parameter]
        assert obs.raw_value == r.value  # original text kept
        assert res.verdict is verdict, (r.parameter, res.verdict, res.reason_codes)
        assert reason in res.reason_codes, (r.parameter, res.reason_codes)
        if verdict is not Verdict.OK:
            assert res.margin is None or reason is ReasonCode.INVALID_VALUE
    assert by_param["P_DASH_SGN"].value.to("mm") == Decimal("-0.0032")
    assert by_param["P_DASH_SGN"].verification_state is VerificationState.VERIFIED
    assert by_param["P_DASH_SGN"].flank is Flank.RIGHT
    assert by_param["P_LETTER_O"].value is None
    assert run.scoped_verdict.verdict is not Verdict.OK
