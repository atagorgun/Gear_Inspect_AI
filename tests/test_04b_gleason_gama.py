"""Task 04B: Gleason GAMA report reader (candidate) - synthetic geometry only.

Every page here is built from positioned words (no real report, no real values): the
numbers are invented and chosen not to coincide with any real sample. The tests pin the
layout rules: recognition by structure (never by a name), several reports on one page kept
apart, columns assigned by coordinates, flank/tooth/mean/tolerance separation, one- and
two-sided tolerances, fail-closed handling of units, ambiguous cells and unknown rows.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest

from gearinspect.domain.engine import analyze_report_limits
from gearinspect.domain.enums import Flank, LimitType, ObservationScope, Verdict, VerificationState
from gearinspect.domain.models import NOMINAL_ONLY_POLICY, ReportInfo
from gearinspect.domain.serialization import from_jsonable, to_json, to_jsonable
from gearinspect.parsers import gleason_gama as gg
from gearinspect.parsers.base import UnsupportedCode, UnsupportedDocument
from gearinspect.parsers.pdf_text import PageText, PdfText, Word
from gearinspect.parsers.registry import detect

DOC = uuid.UUID("00000000-0000-4000-8000-0000000004b0")
H = Decimal("3.55")  # header print height; table print is a little larger
T = Decimal("4.55")
STEP = Decimal("13.55")  # column pitch of the synthetic sheet


def w(text: str, x: float | Decimal, top: float | Decimal, h: Decimal = H, width: float | None = None) -> Word:
    x, top = Decimal(str(x)), Decimal(str(top))
    wd = Decimal(str(width)) if width is not None else Decimal(len(text)) * h * Decimal("0.5")
    return Word(text, x, top, x + wd, top + h)


def c(text: str, centre: Decimal, top: Decimal, h: Decimal = T) -> Word:
    """Word centred on a column."""
    wd = Decimal(len(text)) * h * Decimal("0.4")
    return Word(text, centre - wd / 2, top, centre + wd / 2, top + h)


def header(x0: float, top: float, *, serial: str = "Synthetic A", units: str = "METRIC (μm)",
           part: str = "Demo Part", date: str = "01 Jan 2001") -> list[Word]:
    x0d, t = Decimal(str(x0)), Decimal(str(top))
    return [
        w("Version", x0d + 160, t - 4), w(":9.9.9", x0d + 175, t - 4),
        w("PART", x0d, t), w("NUMBER", x0d + 10, t), w(part, x0d + 45, t), w("OPERATOR", x0d + 75, t),
        w("Nobody", x0d + 120, t),
        w("PART", x0d, t + 4), w("NAME", x0d + 10, t + 4), w("Demo", x0d + 45, t + 4), w("DATE", x0d + 75, t + 4),
        w(date, x0d + 120, t + 4),
        w("TIME", x0d + 75, t + 8), w("10:11:12", x0d + 120, t + 8), w("AM", x0d + 140, t + 8),
        w("SERIAL", x0d, t + 12), w("#", x0d + 14, t + 12), w(serial, x0d + 25, t + 12),
        w("UNITS", x0d, t + 20), w(":", x0d + 12, t + 20), w(units, x0d + 45, t + 20),
    ]


def table(x0: float, top: float, rows: dict[str, tuple], *, heading: str = "INVOLUTE",
          teeth_left: tuple[str, ...] = ("4", "3", "2", "1"), teeth_right: tuple[str, ...] = ("1", "2", "3", "4"),
          tol_header: str = "TOL") -> list[Word]:
    """A standard table: rows[symbol] = (tolL, meanL, QL, [left cells], [right cells], QR, meanR, tolR).

    Cell text None = empty cell. Left cells are in printed order (teeth_left)."""
    x, t = Decimal(str(x0)), Decimal(str(top))
    out = [w("LEFT", x, t - 90), w("RIGHT", x + 206, t - 90), w(heading, x, t - 86)]
    cols = [x + 8 + STEP * i for i in range(17)]
    tol_l, mean_l, q_l = cols[0], cols[1], cols[2]
    left = cols[3:3 + len(teeth_left)]
    sym = cols[3 + len(teeth_left)] + STEP / 2
    right = [sym + STEP / 2 + STEP * (i + 1) for i in range(len(teeth_right))]
    q_r, mean_r, tol_r = right[-1] + STEP, right[-1] + 2 * STEP, right[-1] + 3 * STEP
    out += [c(tol_header, tol_l, t - Decimal("0.8"), Decimal("5.1")), c("m", mean_l, t), c("Q", q_l, t)]
    out += [c(n, cx, t) for n, cx in zip(teeth_left, left, strict=True)]
    out += [c(n, cx, t) for n, cx in zip(teeth_right, right, strict=True)]
    out += [c("Q", q_r, t), c("m", mean_r, t), c(tol_header, tol_r, t - Decimal("0.8"), Decimal("5.1"))]
    for i, (symbol, cells) in enumerate(rows.items(), start=1):
        top_i = t + Decimal("4.7") * i
        tl, ml, ql, lv, rv, qr, mr, tr = cells
        out.append(c(symbol, sym, top_i))
        for text, cx in [(tl, tol_l), (ml, mean_l), (ql, q_l), *zip(lv, left, strict=True),
                         *zip(rv, right, strict=True), (qr, q_r), (mr, mean_r), (tr, tol_r)]:
            if text is not None:
                out.append(c(text, cx, top_i))
    return out


GOOD_ROWS = {
    "fHα": ("-9.5/9.5", "0.42", None, ["1.21", "-0.33", "0.47", "-1.18"], ["2.11", "2.27", "2.36", "2.49"],
            None, "2.31", "-9.5/9.5"),
    "Fα": ("17.5", "3.12", None, ["3.01", "3.23", "3.09", "3.17"], ["4.41", "4.52", "4.38", "4.66"],
           None, "4.49", "17.5"),
    "ffα": ("8.5", "2.03", None, ["2.01", "2.07", "1.98", "2.06"], ["1.33", "1.41", "1.29", "1.37"],
            None, "1.35", "8.5"),
    "Cα": (None, "0.61", None, ["0.63", "0.58", "0.66", "0.57"], ["0.71", "0.69", "0.74", "0.73"],
           None, "0.72", None),
}


def page(*words: list[Word], width: int = 595, height: int = 842, index: int = 0) -> PageText:
    return PageText(index, Decimal(width), Decimal(height), 0, tuple(x for ws in words for x in ws))


def pdf_of(*pages: PageText) -> PdfText:
    return PdfText(tuple(pages))


def one_report(rows=None, **kw) -> PdfText:
    hdr = {k: kw.pop(k) for k in ("serial", "units", "part", "date") if k in kw}
    return pdf_of(page(header(52, 180, **hdr), table(52, 307, rows or GOOD_ROWS, **kw)))


def extract(pdf: PdfText):
    return gg.GleasonGamaAdapter().extract(pdf, DOC)


def by_key(ex):
    return {(o.parameter_id, o.flank, o.tooth, o.scope): o for o in ex.observations}


# -- recognition --------------------------------------------------------------------------------
def test_gama_report_is_recognised_by_layout_without_any_vendor_name():
    pdf = one_report()
    assert not any("gleason" in x.text.casefold() for p in pdf.pages for x in p.words)
    d = detect(pdf)
    assert isinstance(d.adapter, gg.GleasonGamaAdapter)
    assert d.probe.layout == gg.TEMPLATE_STANDARD and d.probe.vendor == "Gleason"


def test_header_without_a_measurement_section_is_not_a_report():
    pdf = pdf_of(page(header(52, 180), [w("Gleason", 52, 400), w("GAMA", 90, 400)]))
    assert detect(pdf).unsupported is UnsupportedCode.UNKNOWN_LAYOUT
    with pytest.raises(UnsupportedDocument):
        extract(pdf)


def test_table_without_the_header_fields_is_not_a_report():
    pdf = pdf_of(page(table(52, 307, GOOD_ROWS)))
    assert detect(pdf).unsupported is UnsupportedCode.UNKNOWN_LAYOUT


# -- values, flanks, teeth, columns -------------------------------------------------------------
def test_columns_are_assigned_by_coordinates_left_teeth_printed_right_to_left():
    obs = by_key(extract(one_report()))
    left = {t: obs["G_FH_ALPHA", Flank.LEFT, t, ObservationScope.TOOTH].raw_value for t in (1, 2, 3, 4)}
    right = {t: obs["G_FH_ALPHA", Flank.RIGHT, t, ObservationScope.TOOTH].raw_value for t in (1, 2, 3, 4)}
    assert left == {4: "1.21", 3: "-0.33", 2: "0.47", 1: "-1.18"}
    assert right == {1: "2.11", 2: "2.27", 3: "2.36", 4: "2.49"}
    o = obs["G_FH_ALPHA", Flank.LEFT, 1, ObservationScope.TOOTH]
    assert o.value.value == Decimal("-0.00118") and o.value.unit == "mm" and o.raw_unit == "um"
    assert o.flank_raw == "LEFT" and o.verification_state is VerificationState.CANDIDATE
    ev = o.evidence[0]
    assert ev.page_index == 0 and ev.original_text == "-1.18" and ev.bbox is not None
    assert ev.parser_version == gg.PARSER_VERSION


def test_mean_column_is_kept_apart_without_a_tolerance():
    obs = by_key(extract(one_report()))
    mean = obs["G_F_ALPHA", Flank.RIGHT, None, ObservationScope.MEAN]
    assert mean.raw_value == "4.49" and mean.report_bound is None


def test_two_sided_and_one_sided_tolerances():
    obs = by_key(extract(one_report()))
    fh = obs["G_FH_ALPHA", Flank.LEFT, 2, ObservationScope.TOOTH].report_bound
    assert fh.limit_type is LimitType.INTERVAL
    assert (fh.lower.value, fh.upper.value) == (Decimal("-0.0095"), Decimal("0.0095"))
    fa = obs["G_F_ALPHA", Flank.RIGHT, 3, ObservationScope.TOOTH].report_bound
    assert fa.limit_type is LimitType.UPPER_ONLY and fa.lower is None and fa.upper.value == Decimal("0.0175")
    assert obs["G_C_ALPHA", Flank.LEFT, 1, ObservationScope.TOOTH].report_bound is None  # none printed


@pytest.mark.parametrize(("text", "magnitude", "expected"), [
    ("-2.25/3.25", False, (Decimal("-2.25"), Decimal("3.25"))),
    ("/4.25", False, (None, Decimal("4.25"))),
    ("-1.25/", False, (Decimal("-1.25"), None)),
    ("12.5", True, (None, Decimal("12.5"))),
    ("12.5", False, None),  # a single number for a signed quantity: side unknown
    ("-12.5", True, None),
    ("5/2", False, None),  # lower above upper
    ("1/2/3", False, None),
    ("/", False, None),
    ("ab/2", False, None),
    ("-2,25/3,25", False, (Decimal("-2.25"), Decimal("3.25"))),  # comma decimals
])
def test_tolerance_forms(text, magnitude, expected):
    assert gg.parse_tolerance(text, magnitude) == expected


def test_unreadable_tolerance_gives_no_bound_and_a_warning():
    rows = dict(GOOD_ROWS)
    rows["fHα"] = ("9.5/2.25", *GOOD_ROWS["fHα"][1:])
    ex = extract(one_report(rows))
    assert by_key(ex)["G_FH_ALPHA", Flank.LEFT, 1, ObservationScope.TOOTH].report_bound is None
    assert any(x.startswith("GLN_TOLERANCE_NOT_READ") and ":G_FH_ALPHA:L" in x for x in ex.warnings)


def test_signed_parameter_with_single_number_tolerance_is_not_bounded():
    rows = dict(GOOD_ROWS)
    rows["fHα"] = ("9.5", *GOOD_ROWS["fHα"][1:7], "9.5")
    ex = extract(one_report(rows))
    assert all(o.report_bound is None for o in ex.observations if o.parameter_id == "G_FH_ALPHA")


def test_comma_decimals_and_unicode_minus():
    rows = {"fHα": ("−9,5/9,5", "0,42", None, ["1,21", "−0,33", "0,47", "−1,18"], ["2,11", "2,27", "2,36", "2,49"],
                    None, "2,31", "−9,5/9,5")}
    obs = by_key(extract(one_report(rows)))
    o = obs["G_FH_ALPHA", Flank.LEFT, 3, ObservationScope.TOOTH]
    assert o.value.value == Decimal("-0.00033") and o.report_bound.lower.value == Decimal("-0.0095")


def test_single_value_rows_and_grade_column():
    rows = dict(GOOD_ROWS)
    rows["fHαm"] = ("-9.5/9.5", None, "Q7", [None, None, None, "0.38"], ["2.29", None, None, None],
                    "Q8", None, "-9.5/9.5")
    ex = extract(one_report(rows))
    obs = by_key(ex)
    left = obs["G_FH_ALPHA_M", Flank.LEFT, None, ObservationScope.FLANK_SUMMARY]
    right = obs["G_FH_ALPHA_M", Flank.RIGHT, None, ObservationScope.FLANK_SUMMARY]
    assert (left.raw_value, right.raw_value) == ("0.38", "2.29")
    assert (left.measured_grade, right.measured_grade) == ("Q7", "Q8")
    assert left.report_bound.limit_type is LimitType.INTERVAL


def test_single_value_row_with_two_values_on_one_flank_is_withheld():
    rows = {"fHαm": ("-9.5/9.5", None, None, [None, None, "0.17", "0.38"], ["2.29", None, None, None],
                     None, None, "-9.5/9.5")}
    ex = extract(one_report(rows))
    assert not any(o.flank is Flank.LEFT for o in ex.observations)
    assert any(x.startswith("GLN_CELL_AMBIGUOUS") for x in ex.warnings)


def test_cell_with_two_tokens_is_not_guessed():
    pdf = one_report()
    words = list(pdf.pages[0].words)
    first = next(x for x in words if x.text == "2.11")
    words.append(Word("9", first.x1 + Decimal("0.2"), first.top, first.x1 + Decimal("1.0"), first.bottom))
    ex = extract(PdfText((page(words),)))
    assert ("G_FH_ALPHA", Flank.RIGHT, 1, ObservationScope.TOOTH) not in by_key(ex)
    assert any(x.startswith("GLN_CELL_AMBIGUOUS") for x in ex.warnings)


def test_repeated_tooth_labels_leave_the_tooth_unverified():
    ex = extract(one_report(teeth_left=("4", "3", "3", "1")))
    left = [o for o in ex.observations if o.flank is Flank.LEFT and o.scope is ObservationScope.TOOTH]
    assert left and all(o.tooth is None for o in left)
    assert any(x.startswith("GLN_TOOTH_NUMBER_UNVERIFIED") for x in ex.warnings)


def test_unknown_row_symbol_is_reported_and_skipped():
    rows = {"Xα": GOOD_ROWS["Fα"], **GOOD_ROWS}
    ex = extract(one_report(rows))
    assert any(x.startswith("GLN_ROW_SYMBOL_UNKNOWN") for x in ex.warnings)
    assert {o.parameter_id for o in ex.observations} == {"G_FH_ALPHA", "G_F_ALPHA", "G_FF_ALPHA", "G_C_ALPHA"}


def test_units_other_than_micrometre_give_no_values():
    ex = extract(one_report(units="ENGLISH (in)"))
    assert ex.observations and all(o.value is None and o.read_state == "UNIT_NOT_SUPPORTED"
                                   for o in ex.observations)
    assert all(o.report_bound is None for o in ex.observations)


def test_lead_table_is_not_read_as_profile():
    ex = extract(one_report(heading="LEAD"))
    assert ex.observations == ()
    assert any(x.startswith("GLN_SECTION_NOT_SUPPORTED") for x in ex.warnings)


def test_missing_tolerance_header_keeps_values_without_bounds():
    ex = extract(one_report(tol_header="XYZ"))
    assert ex.observations and all(o.report_bound is None for o in ex.observations
                                   if o.scope is ObservationScope.TOOTH)
    assert any(x.startswith("GLN_TOLERANCE_COLUMN_NOT_FOUND") for x in ex.warnings)


def test_large_article_text_inside_the_report_area_is_ignored():
    article = [w("Fα", 170, 322, Decimal(9)), w("99.9", 180, 322, Decimal(9))]
    ex = extract(pdf_of(page(header(52, 180), table(52, 307, GOOD_ROWS), article)))
    assert not any(o.raw_value == "99.9" for o in ex.observations)


# -- several reports on one page ----------------------------------------------------------------
def _waviness(x0: float, top: float) -> list[Word]:
    x, t = Decimal(str(x0)), Decimal(str(top))
    return [w("INVOLUTE", x + 12, t), w("RIGHT", x + 40, t), w("1.30", x, t + 8),
            w("INVOLUTEO", x + 12, t + 190), w("11", x + 50, t + 190), w("22", x + 60, t + 190),
            w("RIGHT", x + 12, t + 195), w("A0.110.22", x + 32, t + 195),
            w("LEAD", x + 12, t + 100), w("RIGHT", x + 30, t + 100), w("Sinusoidal", x + 50, t + 100)]


def four_reports() -> PdfText:
    other = {k: (v[0], v[1], v[2], [s + "1" for s in v[3]], [s + "2" for s in v[4]], v[5], v[6], v[7])
             for k, v in GOOD_ROWS.items()}
    return pdf_of(page(header(52, 180, serial="first part"), table(52, 307, GOOD_ROWS),
                       header(320, 180, serial="second part", date="02 Feb 2002"), table(320, 307, other),
                       header(52, 400, serial="first part"), _waviness(52, 430),
                       header(320, 400, serial="second part"), _waviness(320, 430)))


def test_reports_on_one_page_are_kept_apart():
    ex = extract(four_reports())
    reports = ex.report_info.sub_reports
    assert [r.kind for r in reports] == [gg.KIND_STANDARD, gg.KIND_STANDARD, gg.KIND_WAVINESS, gg.KIND_WAVINESS]
    assert [r.serial_raw for r in reports] == ["first part", "second part", "first part", "second part"]
    assert reports[1].date_raw == "02 Feb 2002" and reports[0].date_raw == "01 Jan 2001"
    assert reports[0].time_raw == "10:11:12 AM" and reports[0].operator_raw == "Nobody"
    assert reports[0].units_raw == "METRIC (μm)" and reports[0].part_number_raw == "Demo Part"
    first, second = reports[0].id, reports[1].id
    a = [o for o in ex.observations if o.report_id == first]
    b = [o for o in ex.observations if o.report_id == second]
    assert len(a) == len(b) == 40 and len(ex.observations) == 80
    assert all(not o.raw_value.endswith(("1", "2")) or o.raw_value in {
        x for v in GOOD_ROWS.values() for x in (*v[3], *v[4], v[1], v[6]) if x} for o in a)
    assert {o.raw_value for o in b if o.scope is ObservationScope.TOOTH and o.flank is Flank.LEFT} == {
        x + "1" for v in GOOD_ROWS.values() for x in v[3]}
    assert any(n.startswith("GLN_ADV_WAVINESS_NOT_EVALUATED") for n in ex.report_info.coverage_notes)
    assert "GLN_MULTIPLE_REPORTS_IN_DOCUMENT:4" in ex.warnings
    assert ex.report_info.part_number_raw == "Demo Part"  # printed the same on every report


def test_differing_part_numbers_leave_the_document_part_number_open():
    pdf = pdf_of(page(header(52, 180, part="P-1"), table(52, 307, GOOD_ROWS),
                      header(320, 180, part="P-2"), table(320, 307, GOOD_ROWS)))
    assert extract(pdf).report_info.part_number_raw is None


def test_waviness_only_document_is_recognised_but_not_evaluated():
    pdf = pdf_of(page(header(52, 400), _waviness(52, 430)))
    d = detect(pdf)
    assert d.probe.layout == gg.TEMPLATE_WAVINESS_ONLY
    ex = extract(pdf)
    assert ex.observations == () and ex.report_info.sub_reports[0].kind == gg.KIND_WAVINESS


# -- evaluation -----------------------------------------------------------------------------------
def test_values_inside_tolerance_are_nominal_ok_and_never_released_automatically():
    ex = extract(four_reports())
    run = analyze_report_limits(ex.observations, policy=NOMINAL_ONLY_POLICY, coverage=ex.coverage,
                                is_synthetic=True, report_info=ex.report_info)
    bounded = [r for r in run.results if r.evaluated_bound is not None]
    assert bounded and all(r.nominal_verdict is Verdict.OK for r in bounded)
    assert run.scoped_verdict.verdict is not Verdict.OK  # candidate reader, Cα without limits, coverage open
    unbounded = [r for r in run.results if r.evaluated_bound is None]
    assert unbounded and all(r.verdict is not Verdict.OK for r in unbounded)


def test_value_outside_tolerance_is_nominal_nok():
    rows = dict(GOOD_ROWS)
    rows["ffα"] = ("8.5", "2.03", None, ["2.01", "9.75", "1.98", "2.06"], ["1.33", "1.41", "1.29", "1.37"],
                   None, "1.35", "8.5")
    ex = extract(one_report(rows))
    run = analyze_report_limits(ex.observations, policy=NOMINAL_ONLY_POLICY, coverage=ex.coverage,
                                is_synthetic=True)
    bad = next(o for o in ex.observations if o.raw_value == "9.75")
    res = next(r for r in run.results if r.observation_id == bad.id)
    assert res.nominal_verdict is Verdict.NOK and run.scoped_verdict.verdict is not Verdict.OK


def test_report_info_with_sub_reports_round_trips():
    info = extract(four_reports()).report_info
    again = from_jsonable(ReportInfo, to_jsonable(info))
    assert again == info and to_json(again) == to_json(info)
    plain = ReportInfo(adapter_id="x", adapter_version="1", layout=None, language=None, vendor=None,
                       part_number_raw=None, synthetic_format=True)
    assert "sub_reports" not in to_jsonable(plain)  # older snapshots stay byte-identical


def test_excel_measurements_name_the_report_of_each_value():
    openpyxl = pytest.importorskip("openpyxl")
    from gearinspect.localization import Translator
    from gearinspect.reporting.excel import DocumentRef, build_workbook

    ex = extract(four_reports())
    run = analyze_report_limits(ex.observations, policy=NOMINAL_ONLY_POLICY, coverage=ex.coverage,
                                is_synthetic=True, report_info=ex.report_info)
    wb = build_workbook(run, Translator("en"), document=DocumentRef(None, "x.pdf", None), corrections=[])
    ws = wb.worksheets[2]
    head = [c.value for c in next(ws.iter_rows(max_row=1))]
    col = head.index("Report")
    labels = {r[col].value for r in ws.iter_rows(min_row=2)}
    assert labels == {"p1:r1 first part", "p1:r2 second part"}
    assert openpyxl is not None
