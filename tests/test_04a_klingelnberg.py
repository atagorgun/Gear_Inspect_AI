"""Task 04A: cell OCR, glyph-structure consensus and the layout-recognised Klingelnberg reader.

All images and pages here are synthetic (drawn with Pillow / the bundled Liberation
font). Real reports are only used by tools/real_data_validation.py, outside the repo.
Tests marked ``needs_tesseract`` run the real program and are skipped without it.
"""

from __future__ import annotations

import io
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from gearinspect.domain.enums import Flank, LimitType, ObservationScope, VerificationState
from gearinspect.domain.parameters import BY_ID, PARAMETERS
from gearinspect.ocr import cells as oc
from gearinspect.ocr.tesseract import OcrProvider, _batch_args, split_batch_tsv
from gearinspect.parsers import klingelnberg as kln
from gearinspect.parsers.base import SourceContext, UnsupportedCode, UnsupportedDocument
from gearinspect.parsers.pdf_text import PageText, PdfText, Word

FONT = Path(__file__).resolve().parents[1] / "src" / "gearinspect" / "synthetic" / "fonts" / "LiberationSans-Regular.ttf"
_REAL = OcrProvider()
needs_tesseract = pytest.mark.skipif(not _REAL.status().available, reason="Tesseract is not installed")


def _font(size: int = 34) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT), size)


def _raster(image: Image.Image) -> oc.Raster:
    step = Decimal(72) / 300
    return oc.Raster(image, 0, oc.RENDERED, Decimal(300), Decimal(0), Decimal(0), step, step)


def _text_image(text: str, size: int = 40, pad: int = 12) -> tuple[oc.Raster, tuple[int, int, int, int]]:
    font = _font(size)
    x0, y0, x1, y1 = font.getbbox(text)
    image = Image.new("L", (x1 + 2 * pad, y1 + 2 * pad), 255)
    ImageDraw.Draw(image).text((pad, pad), text, font=font, fill=0)
    return _raster(image), (0, 0, image.width, image.height)


ROWS = (("fpmax", "4.6", "-1.7"), ("Fr", "12.4", "0/3"))
LINES_Y = (60, 110, 160)  # 50 px rows = 4.2 mm at 300 dpi
LINES_X = (40, 340, 640, 940)


def _table() -> Image.Image:
    image = Image.new("L", (1000, 220), 255)
    draw = ImageDraw.Draw(image)
    for y in LINES_Y:
        draw.rectangle((LINES_X[0], y, LINES_X[-1], y + 2), fill=0)
    for x in LINES_X:
        draw.rectangle((x, LINES_Y[0], x + 2, LINES_Y[-1] + 2), fill=0)
    font = _font()
    for r, row in enumerate(ROWS):
        for c, text in enumerate(row):
            draw.text((LINES_X[c] + 20, LINES_Y[r] + 8), text, font=font, fill=0)
    return image


# -- grid detection and ruling removal ------------------------------------------------
def test_table_bands_find_rows_and_cells_inside_the_rulings():
    bands = oc.table_bands(_raster(_table()))
    assert len(bands) == 2
    for band in bands:
        assert len(band.cells) == 3
        for cell in band.cells:
            x0, top, x1, bottom = cell.box
            assert x0 > band.x0 and x1 < band.x1 + 1 and top > band.top and bottom <= band.bottom + 1


def test_erase_rulings_whitens_the_lines_and_keeps_the_text():
    raster = _raster(_table())
    bands = oc.table_bands(raster)
    erased = oc.erase_rulings(raster, bands)
    img = erased.image
    for y in LINES_Y:  # every ruling row is white again
        assert all(img.getpixel((x, y + 1)) > 200 for x in range(LINES_X[0] + 5, LINES_X[-1] - 5, 7))
    for x in LINES_X:
        assert all(img.getpixel((x + 1, y)) > 200 for y in range(LINES_Y[0] + 5, LINES_Y[-1] - 5, 5))
    for cell in (c for b in bands for c in b.cells):  # the printed text is untouched
        before = sum(raster.image.crop(cell.box).histogram()[:128])
        after = sum(img.crop(cell.box).histogram()[:128])
        assert after == before > 0
    assert raster.image.getpixel((LINES_X[0] + 50, LINES_Y[0] + 1)) == 0  # original image not modified


def test_empty_cell_is_blank_and_dot_noise_is_not_ink():
    image = Image.new("L", (200, 60), 255)
    draw = ImageDraw.Draw(image)
    for x in range(10, 190, 12):  # dotted grid remnants on the edge
        draw.point((x, 1), fill=0)
    raster = _raster(image)
    assert oc.cell_png(raster, (0, 0, 200, 60)) is None


# -- glyph structure -----------------------------------------------------------------
@pytest.mark.parametrize(("text", "skeleton"), [("12.4", "##.#"), ("-1.7", "-#.#"), ("0/3", "###"), ("7", "#")])
def test_glyph_skeleton_classes(text, skeleton):
    raster, box = _text_image(text)
    assert oc.glyph_skeleton(raster, box) == skeleton


def test_plus_minus_sign_has_its_own_class():
    raster, box = _text_image("±6.5")
    assert oc.glyph_skeleton(raster, box) == "P#.#"


def test_blob_wider_than_one_glyph_is_marked_wide():
    """Characters printed touching (e.g. a decimal point fused to a digit) are one wide blob."""
    image = Image.new("L", (160, 70), 255)
    ImageDraw.Draw(image).rectangle((20, 15, 120, 55), fill=0)  # ~100 px blob, glyphs ~20 px wide
    assert oc.glyph_skeleton(_raster(image), (0, 0, 160, 70), ref_width=20) == oc.WIDE
    assert oc.median_width([20] * 19) is None  # too few glyphs on the page: no reference width


def _ct(text: str, conf: str = "0.9") -> oc.CellText:
    return oc.CellText(text, Decimal(conf) if text else None, "")


@pytest.mark.parametrize(("reading", "skeleton", "expected"), [
    ("46.5", "P#.#", "±6.5"),    # "±" read as a digit
    ("+6,5", "P#.#", "±6.5"),    # decimal comma
    ("-1.7", "-#.#", "-1.7"),
    ("1.7", "-#.#", None),       # lost minus is never accepted
    ("0/45", "###.#", None),     # missing decimal point (10x error) is rejected
    ("12.4", "#.#", None),       # extra glyph
    ("1.24", "##.#", None),      # point in the wrong place
])
def test_conform(reading, skeleton, expected):
    assert oc.conform(reading, skeleton) == expected


def test_consensus_accepts_only_unanimous_structure_matching_readings():
    ok = oc.consensus([_ct("12.4"), _ct("12.4", "0.7"), _ct("12,4"), _ct("124")], "##.#", min_agree=3)
    assert ok.state == oc.ACCEPTED and ok.text == "12.4" and ok.confidence == Decimal("0.7")
    conflict = oc.consensus([_ct("12.4"), _ct("12.4"), _ct("17.4"), _ct("12.4")], "##.#", min_agree=3)
    assert conflict.state == oc.CONFLICT and conflict.text is None
    weak = oc.consensus([_ct("12.4"), _ct("12.4"), _ct("124"), _ct("")], "##.#", min_agree=3)
    assert weak.state == oc.UNREADABLE and weak.text is None
    assert oc.consensus([_ct(""), _ct("")], "", min_agree=3).state == oc.BLANK


# -- batch Tesseract helpers -----------------------------------------------------------
def test_split_batch_tsv_keeps_images_apart_and_in_order():
    header = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
    rows = ["5\t1\t1\t1\t1\t1\t0\t0\t10\t10\t91\t4.6", "5\t3\t1\t1\t1\t1\t0\t0\t10\t10\t80\t-1.7"]
    pages = split_batch_tsv("\n".join([header, *rows]), 3, 300)
    assert [" ".join(w.text for w in p.words) for p in pages] == ["4.6", "", "-1.7"]


def test_batch_whitelist_rejects_characters_outside_the_fixed_sets(tmp_path):
    args = _batch_args(tmp_path / "l.txt", "eng", 7, 300, kln.VALUE_WHITELIST)
    assert any(a.startswith("tessedit_char_whitelist=") for a in args)
    with pytest.raises(ValueError):
        _batch_args(tmp_path / "l.txt", "eng", 7, 300, "0-9;rm")


# -- value helpers ---------------------------------------------------------------------
def test_tolerance_and_number_parsing():
    assert kln.parse_tolerance("±6.5") == (Decimal("-6.5"), Decimal("6.5"))
    assert kln.parse_tolerance("-2/4") == (Decimal(-2), Decimal(4))
    assert kln.parse_tolerance("0/3") == (Decimal(0), Decimal(3))
    for bad in ("3/0", "±-2", "0/", "", None, "5"):
        assert kln.parse_tolerance(bad) is None
    assert kln.to_decimal("-0.4") == Decimal("-0.4")
    for bad in ("1.2.3", "R0.7", "", None, "4,5"):
        assert kln.to_decimal(bad) is None
    assert kln.MICRON_HEADER.search("abw. [ym]") and kln.MICRON_HEADER.search("[µm]")
    assert not kln.MICRON_HEADER.search("[mm]")


def test_identify_rows_by_position_checked_against_labels():
    labels = ["fHam", "fHa", "Fa", "ffa"]
    ids, unconfirmed = kln.identify_rows(labels, kln.PROFILE_ROWS[:4]) or (None, None)
    assert ids == ["FH_ALPHA_M", "FH_ALPHA", "F_ALPHA", "FF_ALPHA"] and unconfirmed == []
    # an illegible label is accepted by its position, and reported
    assert kln.identify_rows(["fHam", "~~", "Fa", "ffa"], kln.PROFILE_ROWS[:4])[1] == ["FH_ALPHA"]
    # a label naming another row: shifted table, rejected as a whole
    assert kln.identify_rows(["fHam", "Fa", "fHa", "ffa"], kln.PROFILE_ROWS[:4]) is None
    assert kln.identify_rows(labels[:3], kln.PROFILE_ROWS[:4]) is None  # row count differs
    # "F" (total) and "f" (form/slope) differ only by case and are never merged
    assert kln.identify_rows(["fHam", "fHa", "fa", "ffa"], kln.PROFILE_ROWS[:4])[1] == ["F_ALPHA"]


def test_parameter_catalog_keeps_distinct_meanings_apart():
    ids = [p.id for p in PARAMETERS]
    assert len(ids) == len(set(ids))
    for pid in ("F_ALPHA", "FH_ALPHA", "FF_ALPHA", "F_BETA", "FH_BETA", "FF_BETA", "FP_MAX", "FU_MAX", "FP_TOTAL",
                "RP", "FR", "RS", "MDK", "FP_Z8", "B_FP_Z8", "B_FR"):
        assert pid in BY_ID
    assert BY_ID["F_ALPHA"].symbol != BY_ID["FF_ALPHA"].symbol
    assert BY_ID["FP_Z8"].standard_ref != BY_ID["B_FP_Z8"].standard_ref or BY_ID["FP_Z8"].id != "B_FP_Z8"
    assert not BY_ID["KLN_KON"].meaning_verified  # vendor-specific rows stay unverified


# -- recognition by layout, not by name --------------------------------------------------
def _page(*words: str, index: int = 0) -> PageText:
    ws = tuple(Word(w, Decimal(i), Decimal(0), Decimal(i + 1), Decimal(1)) for i, w in enumerate(words))
    return PageText(index, Decimal(595), Decimal(842), 0, ws)


CYL_PROFILE = ("Klingelnberg", "Stirnrad", "Profil", "Flankenlinie", "links", "rechts")
CYL_PITCH = ("Stirnrad", "Teilung", "Rundlauf")
BEVEL = ("Tooth", "to", "Tooth", "DIN", "3965", "Transverse", "pitch")


def test_layout_classification():
    assert kln.classify_page(_page(*CYL_PROFILE)) == kln.PAGE_PROFILE_HELIX
    assert kln.classify_page(_page(*CYL_PITCH)) == kln.PAGE_PITCH
    assert kln.classify_page(_page(*BEVEL)) == kln.PAGE_BEVEL_T2T
    adapter = kln.KlingelnbergAdapter()
    cyl = adapter.probe(PdfText((_page(*CYL_PROFILE), _page(*CYL_PITCH, index=1))))
    assert cyl.matched and cyl.layout == kln.TEMPLATE_CYL
    assert adapter.probe(PdfText((_page(*BEVEL),))).layout == kln.TEMPLATE_BEVEL
    # pages of two different templates in one document are not guessed
    assert not adapter.probe(PdfText((_page(*CYL_PITCH), _page(*BEVEL, index=1)))).matched


@pytest.mark.parametrize("words", [
    ("Klingelnberg", "measuring", "centre", "catalogue", "Stirnrad"),  # catalogue / article text
    ("Klingelnberg", "P40", "DIN", "3962", "Profil"),                   # vendor words without the sheet layout
    ("Gleason", "Klingelnberg", "Tooth", "to", "Tooth"),
])
def test_vendor_name_or_loose_words_are_not_a_recognised_report(words):
    assert not kln.KlingelnbergAdapter().probe(PdfText((_page(*words),))).matched


def test_recognised_sheet_without_ocr_engine_fails_closed():
    pdf = PdfText((_page(*CYL_PITCH),))
    for source in (None, SourceContext(b"", None)):
        with pytest.raises(UnsupportedDocument) as err:
            kln.KlingelnbergAdapter().extract_with_source(pdf, uuid.uuid4(), source)
        assert err.value.code == UnsupportedCode.OCR_UNAVAILABLE
    with pytest.raises(UnsupportedDocument) as err:
        kln.KlingelnbergAdapter().extract_with_source(PdfText((_page("Klingelnberg"),)), uuid.uuid4(), None)
    assert err.value.code == UnsupportedCode.UNKNOWN_LAYOUT


# -- observations: uncertain readings never carry a value ---------------------------------
def _builder() -> kln.Builder:
    image = Image.new("L", (300, 300), 255)
    pc = kln.PageCells(_raster(image), [], {}, {})
    return kln.Builder(uuid.uuid4(), 0, pc, "DIN 3962", kln.PageResult())


def _reading(state: str, text: str | None, direction: str | None = None) -> kln.Reading:
    cons = oc.Consensus(state, text, ("a", "b"), "##.#", Decimal("0.85") if text else None)
    return kln.Reading(cons, ((10, 10, 60, 40),), direction)


def _observe(b: kln.Builder, reading: kln.Reading, unit: str | None = "um"):
    b.observation("FR", "Fr", reading, unit=unit, bound=kln._upper("16.0", unit), scope=ObservationScope.ALL_TEETH_SUMMARY,
                  flank=Flank.NA, measured_grade="5", required_grade="6")
    return b.result.observations[-1]


def test_accepted_reading_is_a_candidate_with_provenance_and_um_conversion():
    obs = _observe(_builder(), _reading(oc.ACCEPTED, "3.8"))
    assert obs.verification_state == VerificationState.CANDIDATE
    assert obs.value.value == Decimal("0.0038") and obs.raw_value == "3.8" and obs.raw_unit == "um"
    assert obs.report_bound.limit_type == LimitType.UPPER_ONLY and obs.report_bound.upper.value == Decimal("0.016")
    ev = obs.evidence[0]
    assert ev.extraction_method.startswith("OCR") and ev.page_index == 0 and ev.bbox is not None
    assert obs.measured_grade == "5" and obs.required_grade == "6" and obs.standard_ref == "DIN 3962"


@pytest.mark.parametrize("state", [oc.CONFLICT, oc.UNREADABLE])
def test_conflicting_or_unreadable_reading_has_no_value(state):
    obs = _observe(_builder(), _reading(state, None))
    assert obs.value is None and obs.raw_value is None
    assert obs.verification_state in (VerificationState.CONFLICT, VerificationState.UNREADABLE)
    assert obs.read_state == state and obs.evidence[0].original_text.startswith("readings:")


def test_direction_letter_value_is_not_given_a_sign():
    b = _builder()
    obs = _observe(b, _reading(oc.ACCEPTED, "0.7", direction="R"))
    assert obs.value is None and obs.raw_value == "R 0.7"
    assert obs.read_state == "DIRECTION_LETTER_SIGN_UNKNOWN" and obs.verification_state == VerificationState.UNREADABLE
    assert any(w.startswith("KLN_DIRECTION_LETTER_UNMAPPED") for w in b.result.warnings)


def test_value_without_a_printed_unit_is_not_given_one():
    obs = _observe(_builder(), _reading(oc.ACCEPTED, "3.8"), unit=None)
    assert obs.value is None and obs.read_state == "UNIT_NOT_PRINTED" and obs.report_bound is None


def test_candidate_values_cannot_produce_an_overall_ok():
    """Even a reading inside its limits is CANDIDATE (OCR): the decision engine needs review."""
    from gearinspect.domain.enums import RequirementScope, Verdict
    from gearinspect.domain.evaluation import evaluate_against
    from gearinspect.domain.models import NOMINAL_ONLY_POLICY

    obs = _observe(_builder(), _reading(oc.ACCEPTED, "3.8"))
    result = evaluate_against(obs, obs.report_bound, NOMINAL_ONLY_POLICY, scope=RequirementScope.REPORT_LIMITS)
    assert result.nominal_verdict == Verdict.OK  # the arithmetic is kept ...
    assert result.verdict == Verdict.REVIEW_REQUIRED  # ... but an OCR candidate never gives OK


# -- end to end on a synthetic ruled page with the real Tesseract ---------------------------
@needs_tesseract
def test_cell_reading_of_a_ruled_synthetic_page(tmp_path):
    buf = io.BytesIO()
    _table().save(buf, format="PDF", resolution=300)
    source = SourceContext(buf.getvalue(), _REAL.engine())
    pc = kln.PageCells.read(source, 0)
    assert pc.raster.source == oc.EMBEDDED_RASTER
    values = {}
    for band in pc.bands:
        for cell in band.cells[1:]:
            groups = pc.groups.get(cell, [])
            reading = kln.read_value(groups)
            values[(band.index, cell.col)] = reading.text if reading else None
    # every accepted value equals the printed text; nothing is invented
    printed = {(r, c): ROWS[r][c] for r in range(2) for c in (1, 2)}
    for key, text in values.items():
        assert text is None or text == printed[key]
    assert sum(1 for t in values.values() if t is not None) >= 3


# -- a value and its quality grade share one ruled cell ("Messwert  Qual.") ----------------
def _grp(x0: int, x1: int, text: str, skeleton: str) -> kln.Group:
    return kln.Group((x0, 10, x1, 40), skeleton, tuple(_ct(text) for _ in range(4)))


def _pitch_cells(*row_groups: kln.Group) -> tuple[kln.PageCells, oc.Cell, oc.Cell]:
    head, cell = oc.Cell(0, 1, (0, 0, 220, 50)), oc.Cell(1, 1, (0, 50, 220, 100))
    groups = {head: [_grp(20, 110, "Messwert", "########"), _grp(150, 210, "Qual.", "#####")],
              cell: list(row_groups)}
    return kln.PageCells(_raster(Image.new("L", (300, 300), 255)), [], {}, groups), head, cell


def test_value_and_grade_are_assigned_by_the_header_words():
    pc, head, cell = _pitch_cells(_grp(60, 110, "2.6", "#.#"), _grp(170, 185, "4", "#"))
    reading, grade = kln._value_and_grade(pc, [cell], head)
    assert reading.text == "2.6" and grade == "4"


def test_grade_alone_is_never_read_as_the_value():
    """Real-data finding (04A): a faintly printed value left only the grade '5' legible."""
    pc, head, cell = _pitch_cells(_grp(170, 185, "5", "#"))
    reading, grade = kln._value_and_grade(pc, [cell], head)
    assert reading.text is None and reading.consensus.state == oc.UNREADABLE and grade == "5"
    obs = _observe(_builder(), reading)
    assert obs.value is None and obs.verification_state == VerificationState.UNREADABLE


def test_value_and_grade_without_separate_header_words_gives_no_value():
    pc, head, cell = _pitch_cells(_grp(60, 110, "2.6", "#.#"))
    pc.groups[head] = [_grp(20, 210, "MesswertQual.", "#############")]
    reading, grade = kln._value_and_grade(pc, [cell], head)
    assert reading.text is None and grade is None


def test_profile_table_with_a_crowning_row_is_a_separate_variant():
    labels = ["fHam", "fHa", "Fa", "ffa", "Ca"]
    assert kln.identify_rows(labels, kln.PROFILE_ROWS) is None  # never silently truncated
    ids, _ = kln.identify_rows(labels, kln.PROFILE_ROWS_CROWNING)
    assert ids[-1] == "C_ALPHA" and BY_ID["C_ALPHA"].symbol == "Cα" and "C_BETA" in BY_ID
    assert kln.identify_rows(["fHam", "fHa", "Fa", "Ca", "ffa"], kln.PROFILE_ROWS_CROWNING) is None
