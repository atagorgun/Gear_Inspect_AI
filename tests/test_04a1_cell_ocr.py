"""Task 04A.1: cell OCR pre-processing for touching, wide italic and faint printed values.

Synthetic shapes only (no real report content). Every helper must either produce a
provable structure or leave the cell unaccepted: nothing here may turn an uncertain
blob into a value.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from gearinspect.domain.enums import Flank, ObservationScope, VerificationState
from gearinspect.ocr import cells as oc
from gearinspect.parsers import klingelnberg as kln

FONT = Path(__file__).resolve().parents[1] / "src" / "gearinspect" / "synthetic" / "fonts" / "LiberationSans-Regular.ttf"


def _raster(image: Image.Image) -> oc.Raster:
    step = Decimal(72) / 300
    return oc.Raster(image, 0, oc.RENDERED, Decimal(300), Decimal(0), Decimal(0), step, step)


def _canvas(w: int = 120, h: int = 60) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("L", (w, h), 255)
    return image, ImageDraw.Draw(image)


BOX = (0, 0, 120, 60)


# -- separation of touching glyphs ----------------------------------------------------
def _diagonal_pair() -> Image.Image:
    """Two glyph-size bars joined only corner to corner (8- but not 4-connected)."""
    image, draw = _canvas()
    draw.rectangle((10, 10, 27, 49), fill=0)
    draw.rectangle((30, 10, 47, 49), fill=0)
    image.putpixel((28, 30), 0)  # belongs to the left bar
    image.putpixel((29, 31), 0)  # belongs to the right bar; touches (28, 30) diagonally only
    return image


def test_diagonally_fused_glyphs_are_separated():
    raster = _raster(_diagonal_pair())
    assert oc.glyph_skeleton(raster, BOX, ref_width=18) == oc.WIDE
    cut = oc.separate_touching(raster, BOX, ref_width=18)
    assert cut and all(27 <= x <= 30 for x, _ in cut)  # only the joint is removed
    assert oc.glyph_skeleton(oc.whiten(raster, cut), BOX, ref_width=18) == "##"


def test_thin_neck_between_two_glyphs_is_cut():
    image, draw = _canvas()
    draw.rectangle((10, 10, 36, 49), fill=0)
    draw.rectangle((39, 10, 65, 49), fill=0)
    draw.rectangle((37, 28, 38, 31), fill=0)  # 4 px neck, far below a quarter of the height
    raster = _raster(image)
    assert oc.glyph_skeleton(raster, BOX, ref_width=27) == oc.WIDE
    cut = oc.separate_touching(raster, BOX, ref_width=27)
    assert oc.glyph_skeleton(oc.whiten(raster, cut), BOX, ref_width=27) == "##"


@pytest.mark.parametrize("shape", [(10, 10, 110, 49), (10, 10, 60, 49)])
def test_solid_wide_blob_is_not_split(shape):
    """No thin neck and no diagonal joint: the parts are not provable, the blob stays WIDE."""
    image, draw = _canvas()
    draw.rectangle(shape, fill=0)
    raster = _raster(image)
    assert oc.separate_touching(raster, BOX, ref_width=18) == []
    assert oc.glyph_skeleton(raster, BOX, ref_width=18) == oc.WIDE


def test_single_glyph_is_never_cut_and_original_image_is_kept():
    image, draw = _canvas()
    draw.rectangle((10, 10, 27, 49), fill=0)
    raster = _raster(image)
    before = image.tobytes()
    assert oc.separate_touching(raster, BOX, ref_width=18) == []
    cut = oc.separate_touching(_raster(_diagonal_pair()), BOX, ref_width=18)
    whitened = oc.whiten(raster, cut)
    assert image.tobytes() == before and whitened.image is not image  # works on a copy


# -- wide single glyphs (bold italic) ----------------------------------------------------
def _number(wide: tuple[int, int, int, int], *, dots: int = 1, two_stems: bool = False) -> oc.Raster:
    image, draw = _canvas(140)
    if two_stems:  # two vertical strokes joined at the top: two glyphs such as "11"
        x0, y0, x1, y1 = wide
        draw.rectangle((x0, y0, x0 + 6, y1), fill=0)
        draw.rectangle((x1 - 6, y0, x1, y1), fill=0)
        draw.rectangle((x0, y0, x1, y0 + 4), fill=0)
    else:
        draw.rectangle(wide, fill=0)
    x = wide[2] + 4
    for _ in range(dots):
        draw.rectangle((x, 45, x + 4, 49), fill=0)
        x += 9
    draw.rectangle((x, 10, x + 17, 49), fill=0)  # a normal glyph after the point
    return _raster(image)


def test_wide_italic_glyph_counts_as_one_glyph_only_with_one_separate_point():
    raster = _number((10, 10, 39, 49))  # 30 px wide, 40 px high: wider than 1.45 x 18 px
    assert oc.glyph_skeleton(raster, (0, 0, 140, 60), ref_width=18) == "W.#"
    assert oc.single_number_skeleton(raster, (0, 0, 140, 60), ref_width=18) == "#.#"


@pytest.mark.parametrize("kwargs", [{"two_stems": True}, {"dots": 0}, {"dots": 2}])
def test_wide_blob_stays_wide_when_it_may_hide_two_glyphs_or_a_point(kwargs):
    raster = _number((10, 10, 39, 49), **kwargs)
    assert oc.single_number_skeleton(raster, (0, 0, 140, 60), ref_width=18) is None


def test_blob_wider_than_high_is_not_one_glyph():
    raster = _number((10, 15, 60, 49))
    assert oc.single_number_skeleton(raster, (0, 0, 140, 60), ref_width=18) is None


def test_group_uses_the_single_number_skeleton_only_when_asked():
    votes = [oc.CellText("2.5", Decimal("0.9"), ("2.5",))] * 4
    group = kln.Group((0, 0, 10, 10), "W.#", votes, "#.#")
    assert group.value().state != oc.ACCEPTED  # tolerances and grades keep the strict skeleton
    assert group.value(single_number=True).state == oc.ACCEPTED


# -- faint grey print ---------------------------------------------------------------------
def _faint_cell(text: str, grey: int) -> tuple[oc.Raster, oc.Cell]:
    font = ImageFont.truetype(str(FONT), 40)
    image = Image.new("L", (240, 64), 255)
    ImageDraw.Draw(image).text((20, 8), text, font=font, fill=grey)
    return _raster(image), oc.Cell(0, 0, (0, 0, 240, 64))


def test_faint_number_is_restored_with_its_point_and_minus_sign():
    raster, cell = _faint_cell("-3.5", 215)
    before = raster.image.tobytes()
    pixels = oc.faint_print(raster, cell)
    assert pixels
    restored = oc.restore_faint(raster, pixels)
    assert raster.image.tobytes() == before  # the original raster is untouched
    assert oc.glyph_skeleton(restored, cell.box) == "-#.#"


@pytest.mark.parametrize("grey", [0, 90])
def test_normal_print_and_its_antialiased_edges_are_not_faint(grey):
    raster, cell = _faint_cell("12.4", grey)
    assert oc.faint_print(raster, cell) == []


def test_shaded_area_is_not_faint_print():
    image, draw = _canvas(240, 64)
    draw.rectangle((20, 10, 200, 50), fill=220)
    assert oc.faint_print(_raster(image), oc.Cell(0, 0, (0, 0, 240, 64))) == []


def test_faint_value_is_a_flagged_candidate():
    image = Image.new("L", (300, 300), 255)
    pc = kln.PageCells(_raster(image), [], {}, {})
    b = kln.Builder(__import__("uuid").uuid4(), 0, pc, "DIN 3962", kln.PageResult())
    cons = oc.Consensus(oc.ACCEPTED, "3.8", ("a", "b"), "#.#", Decimal("0.85"))
    b.observation("FR", "Fr", kln.Reading(cons, ((10, 10, 60, 40),), None, True), unit="um",
                  bound=kln._upper("16.0", "um"), scope=ObservationScope.ALL_TEETH_SUMMARY, flank=Flank.NA,
                  measured_grade=None, required_grade=None)
    obs = b.result.observations[-1]
    assert obs.read_state == "ACCEPTED_FAINT_PRINT"
    assert obs.verification_state == VerificationState.CANDIDATE
    assert any(w.startswith("KLN_FAINT_PRINT:p1:FR") for w in b.result.warnings)


# -- spaced re-reading (decimal point / minus sign close to a digit) ------------------------
def test_spaced_sheet_spreads_columns_and_keeps_every_pixel():
    image, draw = _canvas(140)
    draw.rectangle((10, 10, 27, 49), fill=0)
    draw.rectangle((29, 45, 33, 49), fill=0)  # point 1 px from both digits
    draw.rectangle((35, 10, 52, 49), fill=0)
    raster = _raster(image)
    before = image.tobytes()
    sheet, boxes = oc.spaced_sheet(raster, [(0, 0, 140, 60)], ref_width=18)
    assert image.tobytes() == before  # the working raster is not changed
    assert oc.glyph_skeleton(sheet, boxes[0], ref_width=18) == "#.#"
    ink = sum(sheet.image.crop(boxes[0]).histogram()[:128])
    assert ink == sum(image.histogram()[:128])  # same pixels, only moved apart


# -- ruling remnants ----------------------------------------------------------------------
def test_thick_ruling_remnant_along_the_cell_edge_is_not_a_glyph():
    image, draw = _canvas(130, 31)
    draw.rectangle((56, 2, 63, 19), fill=0)
    draw.rectangle((70, 2, 82, 19), fill=0)
    draw.rectangle((1, 27, 126, 30), fill=0)  # 4 px skewed-ruling remnant at the bottom edge
    assert oc.glyph_skeleton(_raster(image), (0, 0, 130, 31)) == "##"


def test_long_bar_at_mid_height_is_kept():
    image, draw = _canvas(130, 31)
    draw.rectangle((5, 13, 125, 16), fill=0)  # not at an edge: not treated as a ruling remnant
    assert oc.glyph_skeleton(_raster(image), (0, 0, 130, 31)) != ""


# -- tooth numbers by position --------------------------------------------------------------
@pytest.mark.parametrize(("labels", "expected"), [
    ([(90, 19), (200, 13)], (19, True)),        # one verified label over the column
    ([(90, None), (200, 13)], (None, False)),   # unverified label: no tooth number
    ([(200, 13)], (None, False)),               # no label over the column: never inferred
    ([(60, 19), (90, 7)], (None, False)),       # two labels over one column: ambiguous
])
def test_tooth_number_comes_only_from_the_label_over_the_column(labels, expected):
    cell = oc.Cell(0, 2, (50, 100, 100, 130))
    assert kln._tooth_of(cell, labels) == expected
