"""Task 04F: shared report vocabulary, JSON report templates, the template reader for the
Klingelnberg P65 "Gear profile/lead" layout, image quality and the read outcomes.

All pages here are SYNTHETIC (tests/p65_synthetic.py; invented values). The real sample the
template was made from is not in the repository; its re-test is reported in docs/PROGRESS.md.
Tests that read with Tesseract, or draw with a monospaced font found on the machine, are
skipped when either is missing.
"""

from __future__ import annotations

import copy
import io
import json
import re
import sys
import uuid
from decimal import Decimal

import pytest
from PIL import Image, ImageDraw, ImageFont

from gearinspect.app.pipeline import JobStatus
from gearinspect.domain.enums import LimitType
from gearinspect.ocr import cells as oc
from gearinspect.ocr.tesseract import OcrProvider
from gearinspect.parsers import devices, image_quality, klingelnberg, report_terms, table_grid, template_reader
from gearinspect.parsers.base import SourceContext, UnsupportedCode, UnsupportedDocument
from gearinspect.parsers.pdf_text import extract_text
from gearinspect.parsers.read_outcomes import ReadCode

import p65_synthetic as ps  # tests/ is on sys.path (pytest rootdir-relative import)

_REAL = OcrProvider()
needs_tesseract = pytest.mark.skipif(not _REAL.status().available, reason="Tesseract is not installed")
needs_font = pytest.mark.skipif(ps.mono_font() is None, reason="no monospaced TrueType font on this machine")
P65 = "KLN-P65-PROFILE-LEAD-EN"


# -- shared vocabulary ------------------------------------------------------------------
def test_german_vocabulary_documents_the_words_of_the_frozen_reader():
    de = report_terms.terms("Klingelnberg", "de")
    assert "stirnrad" in de.forms("title", "CYLINDRICAL_GEAR")
    assert {"profil", "flankenlinie"} <= set(de.forms("section", "PROFILE") + de.forms("section", "LEAD"))
    assert "links" in de.forms("flank", "LEFT") and "rechts" in de.forms("flank", "RIGHT")
    assert "zahn" in de.forms("caption", "TOOTH")
    header_words = {w for cell in klingelnberg.CYL_HEADER for w in cell}
    vocabulary = {f for concept in ("TOLERANCE", "MEAN", "ACTUAL_VALUE", "QUALITY") for f in de.forms("column", concept)}
    assert header_words <= vocabulary


def test_symbol_roles_are_the_frozen_readers_row_patterns():
    roles = report_terms.symbol_roles()
    frozen_profile = {pid: rx.pattern for pid, rx in klingelnberg.PROFILE_ROWS}
    frozen_lead = {pid: rx.pattern for pid, rx in klingelnberg.HELIX_ROWS}
    for role in roles.values():
        assert frozen_profile[role.parameters["PROFILE"]] == role.pattern.pattern
        assert frozen_lead[role.parameters["LEAD"]] == role.pattern.pattern


def test_only_vendors_with_seen_reports_have_vocabulary():
    # Höfler and Wenzel get entries only after real sample reports have been seen (user rule)
    assert report_terms.vendors() == ("Klingelnberg",)


@pytest.mark.parametrize("text,unit", [("Act.value[µm]", "um"), ("Act.value(um)", "um"), ("Ist [ym]", "um"),
                                       ("x [mm]", "mm"), ("Act.value", None), ("[km]", None)])
def test_unit_in_header(text, unit):
    assert report_terms.unit_in_header(text) == unit


def test_fold_is_exact_not_fuzzy():
    assert report_terms.fold("Act. Value") == report_terms.fold("act.value") == "actvalue"
    assert report_terms.fold("Lead") != report_terms.fold("Load")


# -- templates --------------------------------------------------------------------------
def _p65_data() -> dict:
    from importlib import resources

    path = resources.files("gearinspect.parsers").joinpath("data", "templates", "klingelnberg_p65_profile_lead_en.json")
    return json.loads(path.read_text(encoding="utf-8"))


def test_bundled_p65_template():
    t = template_reader.templates_of("Klingelnberg")
    assert [x.id for x in t] == [P65]
    p65 = t[0]
    assert p65.status == "CANDIDATE" and p65.language == "en" and p65.ocr_languages == "eng" and p65.monospaced
    assert p65.expected_values() == 40  # per page: 2 tables x (3 rows x 6 teeth + 2 means)
    assert {"x", "AUX", "QUALITY", "LIMITS_ORDER"} <= set(p65.not_evaluated)


@pytest.mark.parametrize("change", [
    lambda d: d["reading"].pop("ocr_languages"),
    lambda d: d["reading"].__setitem__("ocr_languages", "english"),
    lambda d: d["reading"].__setitem__("monospaced", "yes"),
    lambda d: d["header"].__setitem__("unit", "inch"),
    lambda d: d["limits"].__setitem__("apply", "FIRST"),
    lambda d: d["tables"][0]["rows"][0].__setitem__("role", "UNKNOWN_ROLE"),
    lambda d: d["columns"].__setitem__(1, "SOMETHING"),
])
def test_template_validation_fails_closed(change):
    data = copy.deepcopy(_p65_data())
    change(data)
    with pytest.raises((ValueError, KeyError)):
        template_reader.parse_template(data)


def test_klingelnberg_brand_reads_with_frozen_reader_and_templates_gleason_does_not():
    kln = devices.profile("KLINGELNBERG")
    assert kln.templates[:2] == (klingelnberg.TEMPLATE_CYL, klingelnberg.TEMPLATE_BEVEL) and P65 in kln.templates
    ids = [a.adapter_id for a in devices.adapters_for("KLINGELNBERG") if not a.synthetic]
    assert ids == [klingelnberg.KlingelnbergAdapter().adapter_id, "template:klingelnberg"]  # frozen reader first
    assert "template:klingelnberg" not in [a.adapter_id for a in devices.adapters_for("GLEASON")]
    assert "template:klingelnberg" in [a.adapter_id for a in devices.all_adapters()]


def test_template_reader_without_ocr_engine_is_ocr_unavailable(monkeypatch):
    pdf = extract_text(_tiny_image_pdf())
    adapter = template_reader.TemplateAdapter("Klingelnberg")
    monkeypatch.setattr(adapter, "_match", lambda _pdf: (template_reader.templates_of("Klingelnberg")[0], (0,)))
    with pytest.raises(UnsupportedDocument) as exc:
        adapter.extract_with_source(pdf, uuid.uuid4(), SourceContext(data=b"", engine=None))
    assert exc.value.code == UnsupportedCode.OCR_UNAVAILABLE


# -- image quality: low resolution alone never rejects ------------------------------------
@pytest.mark.parametrize("char_px,chars,rows,conf,share,expected", [
    (4, 10, 0, Decimal("0.40"), Decimal("0.60"), image_quality.Quality.INSUFFICIENT),
    (4, 10, 12, Decimal("0.40"), Decimal("0.60"), image_quality.Quality.LOW),  # a table is found: read on
    (4, 10, 0, Decimal("0.90"), Decimal("0.90"), image_quality.Quality.LOW),  # the OCR could read it
    (7, 600, 19, Decimal("0.48"), Decimal("0.51"), image_quality.Quality.LOW),
    (14, 900, 0, None, None, image_quality.Quality.OK),
])
def test_image_quality_judges_character_size_table_and_ocr_together(char_px, chars, rows, conf, share, expected):
    assert image_quality.judge(char_px, chars, rows, conf, share) is expected


def _tiny_image_pdf(text: str = "Gear 12.3 4.5", size: tuple[int, int] = (220, 300)) -> bytes:
    img = Image.new("RGB", size, "white")
    ImageDraw.Draw(img).text((5, 5), text, fill=0)
    small = img.resize((size[0] // 4, size[1] // 4))  # a thumbnail: characters 2-3 px high
    out = io.BytesIO()
    small.save(out, format="PDF", resolution=25)
    return out.getvalue()


# -- glyph shapes (font only) -----------------------------------------------------------
def _glyphs(text: str, size: int = 40) -> tuple[oc.Raster, tuple[int, int, int, int]]:
    font = ImageFont.truetype(ps.mono_font(), size)
    w = int(font.getlength(text)) + 30
    image = Image.new("L", (w, size + 30), 255)
    ImageDraw.Draw(image).text((15, 10), text, font=font, fill=0)
    step = Decimal(72) / 300
    return oc.Raster(image, 0, oc.RENDERED, Decimal(300), Decimal(0), Decimal(0), step, step), (0, 0, w, size + 30)


@needs_font
@pytest.mark.parametrize("text,is_pm", [
    ("±32", True), ("±4.5", True), ("+32", False), ("19.0", False),
    ("20.0", False), ("-7.1", False), ("41", False), ("72", False)])
def test_plus_minus_is_recognised_by_its_shape_only(text, is_pm):
    raster, box = _glyphs(text)
    assert (table_grid.plus_minus_prefix(raster, box) is not None) is is_pm


@needs_font
def test_monospaced_skeleton_counts_glyphs_by_pitch():
    boxes, rasters = [], []
    texts = ["-16.4", "23.5", "31.2", "1.1", "11.1", "-6.8", "100.0", "7.4"]
    image = Image.new("L", (900, 60 * len(texts)), 255)
    font = ImageFont.truetype(ps.mono_font(), 36)
    draw = ImageDraw.Draw(image)
    for i, t in enumerate(texts):
        draw.text((20, 10 + 60 * i), t, font=font, fill=0)
        boxes.append((10, 60 * i, 400, 60 * i + 58))
    step = Decimal(72) / 300
    raster = oc.Raster(image, 0, oc.RENDERED, Decimal(300), Decimal(0), Decimal(0), step, step)
    pitch = table_grid.measure_pitch(raster, boxes)
    assert pitch is not None
    rasters = [table_grid.mono_skeleton(raster, b, pitch) for b in boxes]
    assert rasters == [re.sub(r"\d", "#", t) for t in texts]


# -- synthetic P65-like sheets (Tesseract + font) ---------------------------------------
def _read(sheet: ps.Sheet):
    data = ps.sheet_pdf(sheet, ps.mono_font())
    from gearinspect.ocr.tesseract import OcrSettings
    from gearinspect.parsers.ocr_fallback import apply_ocr

    engine = _REAL.engine()
    pdf = apply_ocr(data, extract_text(data), engine, _REAL.status().version, OcrSettings()).pdf
    adapter = template_reader.TemplateAdapter("Klingelnberg")
    assert adapter.probe(pdf).layout == P65
    return data, adapter.extract_with_source(pdf, uuid.uuid4(), SourceContext(data=data, engine=engine))


def _by_cell(extraction):
    out: dict[tuple[str, str], list] = {}
    for o in extraction.observations:
        out.setdefault((o.parameter_id, o.flank.value), []).append(o)
    return out


def _check_no_wrong_value(sheet: ps.Sheet, extraction, *, min_correct: int, skip: set = frozenset()):
    got = _by_cell(extraction)
    correct = 0
    for key, values in ps.expected_values(sheet).items():
        assert len(got[key]) == len(values)  # every expected cell is represented, read or not
        for i, (value, o) in enumerate(zip(values, got[key], strict=True)):
            if (key, i) in skip:
                continue
            if o.raw_value is None:
                assert o.read_state != "ACCEPTED"  # unread is explicit, never zero
                continue
            assert Decimal(o.raw_value) == Decimal(value), (key, i, o.raw_value, value)
            correct += 1
    assert correct >= min_correct
    return got


@pytest.fixture(scope="module")
def clean_reading():
    if not _REAL.status().available or ps.mono_font() is None:
        pytest.skip("needs Tesseract and a monospaced font")
    sheet = ps.Sheet()
    return sheet, _read(sheet)


@needs_tesseract
@needs_font
def test_synthetic_sheet_is_read_without_wrong_values(clean_reading):
    sheet, (_data, ex) = clean_reading
    got = _check_no_wrong_value(sheet, ex, min_correct=34)
    assert ex.report_info.expected_values == 40 and len(ex.observations) == 40
    fha = got[("FH_ALPHA", "LEFT")][0].report_bound
    assert fha.limit_type is LimitType.INTERVAL and fha.lower.value == Decimal("-0.030") and fha.upper.value == Decimal("0.030")
    fa = got[("F_ALPHA", "RIGHT")][0].report_bound
    assert fa.limit_type is LimitType.UPPER_ONLY and fa.upper.value == Decimal("0.040")
    assert got[("F_BETA", "LEFT")][0].report_bound.upper.value == Decimal("0.060")
    for mean in (got[("FH_ALPHA_M", "LEFT")][0], got[("FH_BETA_M", "RIGHT")][0]):
        assert mean.report_bound is None  # no limit printed for the mean rows; V is not evaluated
    for o in ex.observations:
        assert o.tooth in (None, 1, 14, 26)
        assert o.standard_ref is None and o.evidence and o.evidence[0].bbox is not None
    assert not any("V" in (o.raw_value or "") for o in ex.observations)


@needs_tesseract
@needs_font
def test_red_annotation_is_removed_only_from_the_working_image():
    sheet = ps.Sheet(red_frame_over_profile=True)
    data, ex = _read(sheet)
    _check_no_wrong_value(sheet, ex, min_correct=32)
    images = table_grid.page_images(data, 0)
    assert images.colour_pixels > 0
    original = oc.page_raster(data, 0).image
    assert images.original.image.tobytes() == original.tobytes()  # the page image itself is untouched


@needs_tesseract
@needs_font
def test_a_value_printed_in_colour_is_kept_and_flagged_not_erased():
    sheet = ps.Sheet(red_value=("PROFILE", 2, 3))  # F_ALPHA left, second tooth column
    _data, ex = _read(sheet)
    o = _by_cell(ex)[("F_ALPHA", "LEFT")][1]
    # the device may print an out-of-limit value in colour: the value is kept (never whitened)
    # and the cell is flagged for review
    assert o.read_state == "COLOUR_INK_IN_CELL"
    assert "TPL_COLOUR_INK_IN_CELL:F_ALPHA:LEFT:p1" in ex.warnings
    _check_no_wrong_value(sheet, ex, min_correct=32)
    if sys.platform == "win32" and o.raw_value is None:
        # Seen in CI with Tesseract 5.5.3 (2026-12-26): the cell is flagged but the digits are not read, so the
        # value stays empty and a person enters it. Recorded in docs/KNOWN_LIMITATIONS.md.
        pytest.xfail("coloured digits are not read by this Tesseract build; the cell is flagged for review")
    assert o.raw_value == "27.1"


@needs_tesseract
@needs_font
def test_an_unreadable_cell_is_marked_and_the_rest_is_kept():
    sheet = ps.Sheet(smudge=("LEAD", 1, 7))  # FH_BETA right, second tooth column
    _data, ex = _read(sheet)
    o = _by_cell(ex)[("FH_BETA", "RIGHT")][1]
    assert o.raw_value is None and o.read_state != "ACCEPTED"
    assert o.evidence and o.evidence[0].bbox is not None  # the user can see the cell
    _check_no_wrong_value(sheet, ex, min_correct=32, skip={(("FH_BETA", "RIGHT"), 1)})


# -- pipeline outcomes ------------------------------------------------------------------
def _service(tmp_path):
    from gearinspect.app.config import DataPaths
    from gearinspect.app.services import AnalysisService, create_context

    ctx = create_context(DataPaths(tmp_path / "data"))
    return ctx, AnalysisService(ctx.repository, ctx.paths, ocr=_REAL)


@needs_tesseract
def test_thumbnail_report_ends_with_image_quality_insufficient(tmp_path):
    ctx, service = _service(tmp_path)
    try:
        path = tmp_path / "thumb.pdf"
        path.write_bytes(_tiny_image_pdf())
        for brand in ("KLINGELNBERG", "GLEASON", None):
            out = service.analyze_pdf(path, brand=brand)
            assert out.status is JobStatus.FAILED and out.code == ReadCode.IMAGE_QUALITY_INSUFFICIENT and out.run is None
            assert any(d.startswith("IMAGE_QUALITY:p1:INSUFFICIENT") for d in out.diagnostics)
    finally:
        ctx.engine.dispose()


@needs_tesseract
@needs_font
def test_pipeline_reads_the_synthetic_sheet_as_a_partial_candidate_run(tmp_path):
    ctx, service = _service(tmp_path)
    try:
        path = tmp_path / "p65_synthetic.pdf"
        path.write_bytes(ps.sheet_pdf(ps.Sheet(smudge=("PROFILE", 1, 2)), ps.mono_font()))
        out = service.analyze_pdf(path, brand="KLINGELNBERG")
        assert out.status is JobStatus.DONE and out.run is not None
        run = out.run
        assert run.report_info.expected_values == 40 and len(run.observations) == 40
        unread = [o for o in run.observations if o.raw_value is None]
        assert unread and all(o.value is None for o in unread)  # never zero-filled
        assert run.report_info.layout == P65
        gleason = service.analyze_pdf(path, brand="GLEASON")
        assert gleason.code == devices.BRAND_MISMATCH and gleason.run is None
    finally:
        ctx.engine.dispose()


def test_table_not_found_is_its_own_outcome(tmp_path, monkeypatch):
    from gearinspect.app import pipeline
    from gearinspect.parsers.base import ProbeResult
    from gearinspect.parsers.read_outcomes import ReadFailure
    from gearinspect.parsers.registry import Detection

    class _Found:
        adapter_id = "template:test"
        synthetic = False

        def extract_with_source(self, *_a, **_k):
            raise ReadFailure(ReadCode.TABLE_NOT_FOUND, "TPL_TABLE_NOT_FOUND:PROFILE:p1")

    monkeypatch.setattr(pipeline, "detect",
                        lambda pdf, adapters=None: Detection(_Found(), ProbeResult(True, layout="T", vendor="Klingelnberg"),
                                                             None, False))
    ctx, service = _service(tmp_path)
    try:
        from gearinspect.synthetic.generator import render, scenario

        path = tmp_path / "r.pdf"
        path.write_bytes(render(scenario("ok", "en")))
        out = service.analyze_pdf(path, brand="KLINGELNBERG")
        assert out.status is JobStatus.FAILED and out.code == ReadCode.TABLE_NOT_FOUND and out.run is None
        assert "TPL_TABLE_NOT_FOUND:PROFILE:p1" in out.diagnostics
        assert service.repository.list_runs() == []
    finally:
        ctx.engine.dispose()
