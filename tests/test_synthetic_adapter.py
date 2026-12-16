"""S2: SYNTHETIC GI-SYNTH-1 adapter, vendor probes and fail-closed detection.

T06 unreadable limit, T12 duplicate conflict, T14 parsing (golden rows +
source locations, EN/DE/TR), T16 missing mandatory, T18 ambiguous/missing
unit, T24 unknown template. All documents here are synthetic.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest

from gearinspect.domain.engine import analyze_report_limits as _engine
from gearinspect.domain.models import NOMINAL_ONLY_POLICY, CoverageSpec
from gearinspect.domain.enums import (
    DeviceVerdict,
    Flank,
    LimitType,
    ObservationScope,
    ReasonCode,
    ValueKind,
    VerificationState,
    Verdict,
)
from gearinspect.parsers.base import UnsupportedCode, UnsupportedDocument
from gearinspect.parsers.klingelnberg import KlingelnbergAdapter
from gearinspect.parsers.pdf_text import extract_text
from gearinspect.parsers.registry import detect
from gearinspect.parsers.synthetic_adapter import SyntheticAdapter
from gearinspect.synthetic import report_format as fmt
from gearinspect.synthetic.generator import ROW_HEIGHT, TABLE_TOP, SyntheticReport, localize_row, render, row, scenario
from gearinspect.synthetic.pdf_writer import TextItem, build_pdf

DOC = uuid.UUID("00000000-0000-4000-8000-0000000000aa")
mm = Decimal

# parameter, kind, tooth, flank, value(mm), lower(mm), upper(mm), device
GOLDEN_NOK = [
    ("F_ALPHA", ValueKind.NONNEGATIVE_MAGNITUDE, 8, Flank.RIGHT, mm("0.0124"), None, mm("0.010"), DeviceVerdict.NOK),
    ("F_ALPHA", ValueKind.NONNEGATIVE_MAGNITUDE, 8, Flank.LEFT, mm("0.008"), None, mm("0.010"), DeviceVerdict.OK),
    ("F_BETA", ValueKind.NONNEGATIVE_MAGNITUDE, 8, Flank.RIGHT, mm("0.010"), None, mm("0.010"), DeviceVerdict.OK),
    ("FH_ALPHA", ValueKind.SIGNED_DEVIATION, 8, Flank.LEFT, mm("-0.012"), mm("-0.010"), mm("0.010"), DeviceVerdict.NOK),
]


def analyze_report_limits(observations, *, coverage=None, device_verdict=DeviceVerdict.UNKNOWN):
    return _engine(observations, policy=NOMINAL_ONLY_POLICY, coverage=coverage or CoverageSpec(),
                   device_verdict=device_verdict, is_synthetic=True)


def _extract(report: SyntheticReport, **kw):
    pdf = extract_text(render(report, **kw))
    detection = detect(pdf)
    assert detection.adapter is not None, detection.unsupported
    return detection.adapter.extract(pdf, DOC)


@pytest.mark.parametrize("language", ["en", "de", "tr"])
def test_golden_rows_and_source_locations(language):
    ex = _extract(scenario("nok", language))
    assert ex.warnings == ()
    assert ex.coverage.coverage_verified
    assert ex.coverage.mandatory_parameters == {"F_ALPHA", "F_BETA", "FH_ALPHA"}
    assert ex.device_verdict is DeviceVerdict.NOK
    assert ex.report_info.language == language and ex.report_info.synthetic_format
    assert ex.report_info.part_number_raw == "SYN-0001"
    assert len(ex.observations) == len(GOLDEN_NOK)
    for i, (o, gold) in enumerate(zip(ex.observations, GOLDEN_NOK, strict=True)):
        param, kind, tooth, flank, value, lo, hi, device = gold
        assert (o.parameter_id, o.value_kind, o.tooth, o.flank, o.device_result) == (param, kind, tooth, flank, device)
        assert o.scope is ObservationScope.TOOTH
        assert o.value.to("mm") == value
        b = o.report_bound
        assert (b.lower.to("mm") if b.lower else None) == lo
        assert b.upper.to("mm") == hi
        assert o.verification_state is VerificationState.VERIFIED
        # Evidence: page 1, value cell where the generator drew it.
        ev = o.evidence[0]
        assert ev.document_id == DOC and ev.page_index == 0
        assert ev.original_text == o.raw_value
        assert ev.extraction_method == "PDF_TEXT_LAYER"
        assert abs(float(ev.bbox.x0) - fmt.COLUMN_X["value"]) < 0.5
        assert abs(float(ev.bbox.y0) - (TABLE_TOP + ROW_HEIGHT * (i + 1))) < 1.5
        assert ev.bbox.x1 > ev.bbox.x0 and ev.bbox.y1 > ev.bbox.y0


def test_localized_decimal_separator_is_respected():
    assert _extract(scenario("nok", "de")).observations[0].raw_value == "12,4"
    assert _extract(scenario("nok", "en")).observations[0].raw_value == "12.4"


def test_wrong_decimal_separator_abstains():
    report = SyntheticReport(rows=[row("F_ALPHA", "MAG", "8", "R", "12,4", fmt.ABSENT, "10")],
                             mandatory=("F_ALPHA",), overall="OK")  # English report with a comma value
    o = _extract(report).observations[0]
    assert o.value is None and o.verification_state is VerificationState.UNREADABLE
    run = analyze_report_limits((o,))
    assert run.results[0].verdict is not Verdict.OK
    assert run.scoped_verdict.verdict is not Verdict.OK


def test_unreadable_limit_T06():
    report = SyntheticReport(rows=[row("F_ALPHA", "MAG", "8", "R", "8", fmt.ABSENT, "")],
                             mandatory=("F_ALPHA",), overall="OK")  # upper cell empty: present but unknown
    o = _extract(report).observations[0]
    assert o.report_bound.limit_type is LimitType.UPPER_ONLY and o.report_bound.upper is None
    run = analyze_report_limits((o,))
    assert run.results[0].verdict is Verdict.INSUFFICIENT_DATA
    assert run.scoped_verdict.verdict is not Verdict.OK


def test_missing_unit_T18():
    report = SyntheticReport(rows=[row("F_ALPHA", "MAG", "8", "R", "8", fmt.ABSENT, "10", unit="")],
                             mandatory=("F_ALPHA",), overall="OK")
    o = _extract(report).observations[0]
    assert o.value is None and o.raw_unit is None
    r = analyze_report_limits((o,)).results[0]
    assert r.verdict is Verdict.INSUFFICIENT_DATA and ReasonCode.MISSING_UNIT in r.reason_codes


def test_unknown_unit_requires_review():
    report = SyntheticReport(rows=[row("F_ALPHA", "MAG", "8", "R", "8", fmt.ABSENT, "10", unit="inch")],
                             mandatory=("F_ALPHA",), overall="OK")
    o = _extract(report).observations[0]
    r = analyze_report_limits((o,)).results[0]
    assert r.verdict is Verdict.REVIEW_REQUIRED and ReasonCode.UNIT_CONFLICT in r.reason_codes


def test_ambiguous_cell_T18():
    report = SyntheticReport(rows=[row("F_ALPHA", "MAG", "8", "R", "8 9", fmt.ABSENT, "10")],
                             mandatory=("F_ALPHA",), overall="OK")  # two words in one value cell
    ex = _extract(report)
    o = ex.observations[0]
    assert o.value is None and o.verification_state is VerificationState.UNREADABLE
    assert any(w.startswith("AMBIGUOUS_CELL") for w in ex.warnings)
    assert not ex.coverage.coverage_verified
    assert analyze_report_limits((o,), coverage=ex.coverage).scoped_verdict.verdict is not Verdict.OK


def test_ambiguous_flank_and_tooth_T18():
    report = SyntheticReport(rows=[row("F_ALPHA", "MAG", "x8", "Q", "8", fmt.ABSENT, "10")],
                             mandatory=("F_ALPHA",), overall="OK")
    o = _extract(report).observations[0]
    assert o.flank is Flank.UNKNOWN and o.scope is ObservationScope.UNKNOWN and o.tooth is None


def test_all_teeth_summary_row():
    report = SyntheticReport(rows=[row("F_P", "MAG", fmt.ALL_TEETH, "-", "8", fmt.ABSENT, "10")],
                             mandatory=("F_P",), overall="OK")
    o = _extract(report).observations[0]
    assert o.scope is ObservationScope.ALL_TEETH_SUMMARY and o.flank is Flank.NA


def test_duplicate_rows_conflict_T12():
    rows = [row("F_ALPHA", "MAG", "8", "R", "8", fmt.ABSENT, "10"),
            row("F_ALPHA", "MAG", "8", "R", "9.5", fmt.ABSENT, "10")]
    ex = _extract(SyntheticReport(rows=rows, mandatory=("F_ALPHA",), overall="OK"))
    assert all(o.verification_state is VerificationState.CONFLICT for o in ex.observations)
    assert any(w.startswith("DUPLICATE_ROW:F_ALPHA") for w in ex.warnings)
    run = analyze_report_limits(ex.observations, coverage=ex.coverage)
    assert run.scoped_verdict.verdict is Verdict.REVIEW_REQUIRED


def test_missing_mandatory_parameter_T16():
    ex = _extract(scenario("missing"))
    assert ex.coverage.coverage_verified
    run = analyze_report_limits(ex.observations, coverage=ex.coverage, device_verdict=ex.device_verdict)
    assert ex.device_verdict is DeviceVerdict.OK
    assert run.scoped_verdict.verdict is Verdict.INSUFFICIENT_DATA
    assert ReasonCode.INCOMPLETE_COVERAGE in run.scoped_verdict.reason_codes


def test_continuation_pages_keep_page_evidence():
    report = scenario("nok", "tr")
    report.rows_per_page = 2
    ex = _extract(report)
    assert ex.warnings == () and ex.coverage.coverage_verified
    assert [o.evidence[0].page_index for o in ex.observations] == [0, 0, 1, 1]
    assert [o.parameter_id for o in ex.observations] == [g[0] for g in GOLDEN_NOK]


def test_missing_end_marker_leaves_coverage_unverified():
    report = scenario("ok")
    report.include_end_marker = False
    ex = _extract(report)
    assert "END_MARKER_MISSING" in ex.warnings and not ex.coverage.coverage_verified
    run = analyze_report_limits(ex.observations, coverage=ex.coverage)
    assert run.scoped_verdict.verdict is not Verdict.OK


def test_device_disagreement_is_kept_T34():
    ex = _extract(scenario("disagreement"))
    run = analyze_report_limits(ex.observations, coverage=ex.coverage, device_verdict=ex.device_verdict)
    assert run.device_verdict is DeviceVerdict.OK
    r = run.results[0]
    # The software finding is kept (nominal NOK); disagreement with the device forces review.
    assert r.device_result is DeviceVerdict.OK and r.nominal_verdict is Verdict.NOK
    assert r.verdict is Verdict.REVIEW_REQUIRED
    assert {ReasonCode.LIMIT_EXCEEDED, ReasonCode.DEVICE_DISAGREEMENT} <= set(r.reason_codes)
    assert run.scoped_verdict.verdict is not Verdict.OK


def test_ok_report_is_scoped_and_pending_human():
    ex = _extract(scenario("ok"))
    run = analyze_report_limits(ex.observations, coverage=ex.coverage, device_verdict=ex.device_verdict)
    assert run.scoped_verdict.verdict is Verdict.OK and run.device_verdict is DeviceVerdict.OK
    # Software OK is scoped to report limits; human disposition stays pending.
    assert run.scoped_verdict.scope.value == "REPORT_LIMITS"
    assert run.human_disposition.value == "PENDING"


def test_incomplete_coverage_with_confirmed_violation_T35():
    report = scenario("missing")
    report.rows = report.rows[:1] + [localize_row(row("F_BETA", "MAG", "8", "R", "12", fmt.ABSENT, "10",
                                                      result="NOK"), "en")]
    report.include_end_marker = False
    ex = _extract(report)
    run = analyze_report_limits(ex.observations, coverage=ex.coverage, device_verdict=ex.device_verdict)
    assert run.scoped_verdict.verdict is Verdict.NOK
    assert ReasonCode.INCOMPLETE_COVERAGE in run.scoped_verdict.reason_codes


# -- detection / unsupported (T24) ------------------------------------------------


def _detect(items):
    return detect(extract_text(build_pdf([items])))


def test_unknown_layout_is_unsupported():
    d = _detect([TextItem(40, 40, "Some gear report"), TextItem(40, 60, "F_ALPHA 8 10")])
    assert d.adapter is None and d.unsupported is UnsupportedCode.UNKNOWN_LAYOUT and not d.synthetic_marker


def test_synthetic_marker_without_format_line_is_unsupported():
    d = _detect([TextItem(40, 30, fmt.MARKER), TextItem(40, 48, "Format: GI-SYNTH-9")])
    assert d.adapter is None and d.unsupported is UnsupportedCode.UNKNOWN_LAYOUT and d.synthetic_marker


def test_no_text_layer():
    d = detect(extract_text(build_pdf([[]])))
    assert d.unsupported is UnsupportedCode.NO_TEXT_LAYER


def test_klingelnberg_name_is_blocked_not_guessed():
    d = _detect([TextItem(40, 40, "KLINGELNBERG P 26 measuring report"), TextItem(40, 60, "fa 8 10 OK")])
    assert isinstance(d.adapter, KlingelnbergAdapter)
    assert d.probe.vendor == "Klingelnberg"
    with pytest.raises(UnsupportedDocument) as err:
        d.adapter.extract(extract_text(build_pdf([[TextItem(40, 40, "Klingelnberg")]])), DOC)
    assert err.value.code is UnsupportedCode.VENDOR_TEMPLATE_NOT_VALIDATED


def test_synthetic_report_mentioning_klingelnberg_is_ambiguous():
    report = scenario("ok")
    report.extra_lines = ["Comparison note: Klingelnberg"]
    d = detect(extract_text(render(report)))
    assert d.adapter is None and d.unsupported is UnsupportedCode.AMBIGUOUS_LAYOUT


def test_synthetic_adapter_is_labelled_synthetic():
    a = SyntheticAdapter()
    assert a.synthetic and "synthetic" in a.adapter_id
    assert "klingelnberg" not in a.adapter_id.lower()
    assert not KlingelnbergAdapter().synthetic
