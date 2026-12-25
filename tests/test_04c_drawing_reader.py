"""Task 04C: gear drawing reader, gear data model, corrections, UI and Excel (SYNTHETIC data only).

Every number here is invented for the test; none is taken from a real drawing or reference file.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

from gearinspect.app.drawings import GearDataReviewError
from gearinspect.domain.enums import (
    DrawingConflictKind,
    DrawingSection,
    FieldReadState,
    ReferencePlane,
    ToleranceKind,
    ValueOrigin,
    VerificationState,
)
from gearinspect.domain.gear_data import (
    GEAR_KEYS,
    KEY_BY_ID,
    add_user_entry,
    apply_corrections,
    compare_with_report,
    effective_fields,
    field_signature,
    field_slot,
    original_of,
    refresh_derived,
)
from gearinspect.domain.models import DrawingInfo, DrawingSheet, Evidence, GearDataField
from gearinspect.domain.quantities import Quantity
from gearinspect.domain.serialization import from_jsonable, to_jsonable
from gearinspect.parsers.base import UnsupportedCode, UnsupportedDocument
from gearinspect.parsers.drawing_gear import (
    READER_VERSION,
    TW,
    GearDrawingReader,
    Row,
    _Sheet,
    _Slot,
    drawing_indicators,
    find_rows,
    find_tables,
)
from gearinspect.parsers.gear_values import caption_mentions, match_label, normalize_label, parse_value
from gearinspect.synthetic.pdf_writer import TextItem as T
from gearinspect.synthetic.pdf_writer import build_pdf

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"

# -- synthetic drawing PDFs ----------------------------------------------------------------------

SPUR_ROWS = [("Gear type", "Spur"), ("Number of teeth", "31"), ("Normal module", "1.75 mm"),
             ("Pressure angle", "17.5°"), ("Pitch diameter Ø", "54.25 ±0.03 mm"), ("Bore Ø", "16.35 H7"),
             ("Material", "Steel 42CrMo4"), ("General tolerance", "±0.15 mm"), ("Units", "mm")]


def _table(x: float, top: float, rows: list[tuple[str, str]], size: float = 9) -> list[T]:
    out = []
    for i, (label, value) in enumerate(rows):
        out += [T(x, top + i * 13, label, size), T(x + 120, top + i * 13, value, size)]
    return out


def _title(x: float, top: float) -> list[T]:
    return [T(x, top, "Drawn", 7), T(x + 40, top, "Approved", 7), T(x + 90, top, "Scale", 7),
            T(x + 130, top, "Sheet", 7)]


def drawing_pdf(rows: list[tuple[str, str]] = SPUR_ROWS, *, indicators: bool = True) -> bytes:
    items = _table(40, 400, rows)
    if indicators:
        items += _title(40, 560) + [T(400, 200, "A-A", 10)]
    return build_pdf([items])


def read(pdf: bytes) -> DrawingInfo:
    return GearDrawingReader().extract(pdf, uuid4()).info


def by_key(info: DrawingInfo, key: str, section: DrawingSection = DrawingSection.GEAR_TABLE) -> list[GearDataField]:
    return [f for f in effective_fields(info) if f.key == key and f.section is section]


# -- value parsing -------------------------------------------------------------------------------


@pytest.mark.parametrize(("raw", "key", "units", "value", "unit", "notes"), [
    ("17,5°", "pressure_angle", None, "17.5", "deg", {"DECIMAL_COMMA"}),
    ("17.5˚", "pressure_angle", None, "17.5", "deg", {"DEGREE_SYMBOL_VARIANT"}),
    ("1.75", "module", None, "1.75", "mm", {"MODULE_IN_MM"}),
    ("16.35", "bore_diameter", "mm", "16.35", "mm", {"UNIT_FROM_UNITS_ROW"}),
    ("-0.15", "profile_shift", None, "-0.15", "1", set()),
    ("−0.15", "profile_shift", None, "-0.15", "1", set()),
    ("31", "teeth", None, "31", "1", set()),
])
def test_parse_value_numbers_units_and_symbols(raw, key, units, value, unit, notes):
    p = parse_value(raw, key, units_row=units)
    assert p.read_state is FieldReadState.READ
    assert p.value == Quantity(Decimal(value), unit)
    assert notes <= set(p.notes)


@pytest.mark.parametrize(("raw", "key", "state"), [
    ("abc", "teeth", FieldReadState.UNREADABLE),
    ("3.1.5", "face_width", FieldReadState.UNREADABLE),
    ("17.5", "pressure_angle", FieldReadState.UNIT_UNKNOWN),  # an angle without a unit is never assumed
    ("16.35", "bore_diameter", FieldReadState.UNIT_UNKNOWN),  # no units row, no unit
    ("31 mm", "teeth", FieldReadState.UNIT_UNKNOWN),
])
def test_parse_value_refuses_what_it_cannot_read(raw, key, state):
    p = parse_value(raw, key)
    assert p.read_state is state and p.value is None and p.comparable() is None


def test_tolerance_forms_are_kept_apart_from_the_nominal():
    sym = parse_value("54.25 ±0.03 mm", "pitch_diameter")
    assert sym.tolerance_kind is ToleranceKind.SYMMETRIC and sym.value == Quantity(Decimal("54.25"), "mm")
    assert sym.tol_lower == Quantity(Decimal("-0.03"), "mm") and sym.tol_upper == Quantity(Decimal("0.03"), "mm")
    assert (sym.limits.lower.value, sym.limits.upper.value) == (Decimal("54.22"), Decimal("54.28"))
    assert sym.limits.source.value == "DRAWING_REQUIREMENTS"
    asym = parse_value("54.25 +0.02/-0.04", "pitch_diameter", units_row="mm")
    assert asym.tolerance_kind is ToleranceKind.ASYMMETRIC
    assert (asym.limits.lower.value, asym.limits.upper.value) == (Decimal("54.21"), Decimal("54.27"))
    lim = parse_value("54.21 ... 54.28 mm", "pitch_diameter")
    assert lim.tolerance_kind is ToleranceKind.LIMITS and lim.value is None  # no invented nominal
    mx = parse_value("max. 3.15 mm", "face_width")
    assert mx.tolerance_kind is ToleranceKind.MAX and mx.limits.lower is None
    mn = parse_value("min 3.15 mm", "face_width")
    assert mn.tolerance_kind is ToleranceKind.MIN and mn.limits.upper is None


def test_fit_code_is_stored_raw_without_limits():
    p = parse_value("16.35 H7", "bore_diameter", units_row="mm")
    assert p.tolerance_kind is ToleranceKind.FIT_CODE and p.fit_raw == "H7"
    assert p.limits is None and p.tol_lower is None and "FIT_CODE_NOT_EVALUATED" in p.notes


def test_general_tolerance_is_never_a_gear_deviation_limit():
    p = parse_value("±0.15 mm", "general_tolerance")
    assert p.tolerance_kind is ToleranceKind.GENERAL and p.limits is None
    assert "NOT_APPLIED_TO_GEAR_DEVIATIONS" in p.notes
    iso = parse_value("ISO 2768-m", "general_tolerance")
    assert iso.standard_raw == "ISO 2768-m" and iso.tol_upper is None  # no numbers derived from a standard


def test_text_fields():
    assert parse_value("internal spur", "gear_form").text_value == "SPUR"
    assert "GEAR_BODY:INTERNAL" in parse_value("internal spur", "gear_form").notes
    assert parse_value("left", "helix_hand").text_value == "LEFT"
    q = parse_value("7 ISO 1328", "quality_grade")
    assert q.standard_raw == "ISO 1328"  # the edition is not inferred


# -- labels ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(("label", "key", "plane"), [
    ("Number of teeth", "teeth", ReferencePlane.UNSPECIFIED),
    ("Zähnezahl", "teeth", ReferencePlane.UNSPECIFIED),
    ("Diş sayısı", "teeth", ReferencePlane.UNSPECIFIED),
    ("Normal module", "module", ReferencePlane.NORMAL),
    ("Normalmodul", "module", ReferencePlane.NORMAL),
    ("Transverse module", "module", ReferencePlane.TRANSVERSE),
    ("Eingriffswinkel", "pressure_angle", ReferencePlane.UNSPECIFIED),
    ("Basınç açısı", "pressure_angle", ReferencePlane.UNSPECIFIED),
    ("Profile shift coefficient", "profile_shift", ReferencePlane.UNSPECIFIED),
])
def test_labels_in_english_german_and_turkish(label, key, plane):
    m = match_label(normalize_label(label).split())
    assert m is not None and m[0].key == key and m[0].plane is plane


def test_ambiguous_label_needs_a_diameter_mark():
    entry = match_label(["pitch"])
    assert entry is not None and entry[0].needs_diameter_mark  # "pitch" alone could be a pitch deviation


def test_every_gear_key_has_names_in_both_languages():
    assert len({k.key for k in GEAR_KEYS}) == len(GEAR_KEYS)
    for k in GEAR_KEYS:
        assert k.name_en and k.name_tr and KEY_BY_ID[k.key] is k


# -- reader on synthetic text-layer drawings ------------------------------------------------------


def test_reads_gear_table_with_provenance():
    info = read(drawing_pdf())
    assert len(info.sheets) == 1 and info.adapter_version == READER_VERSION
    assert "READER_CANDIDATE_NOT_VALIDATED" in info.warnings
    teeth, = by_key(info, "teeth")
    assert teeth.value == Quantity(Decimal("31"), "1") and teeth.read_state is FieldReadState.READ
    assert teeth.origin is ValueOrigin.DIRECT_READ and teeth.verification_state is VerificationState.CANDIDATE
    ev = teeth.evidence[0]
    assert ev.page_index == 0 and ev.bbox is not None and "31" in ev.original_text
    module, = by_key(info, "module")
    assert module.plane is ReferencePlane.NORMAL and module.value == Quantity(Decimal("1.75"), "mm")
    bore, = by_key(info, "bore_diameter")
    assert bore.tolerance_kind is ToleranceKind.FIT_CODE and bore.limits is None
    tol, = by_key(info, "general_tolerance")
    assert tol.tolerance_kind is ToleranceKind.GENERAL
    material, = by_key(info, "material")
    assert material.text_value == "Steel 42CrMo4"
    assert not info.conflicts  # d = m·z holds for the synthetic numbers
    assert info.part_number_raw is None and info.revision_raw is None  # not on this drawing: stays unknown


def test_gear_table_without_drawing_features_is_not_a_drawing():
    with pytest.raises(UnsupportedDocument) as exc:
        read(drawing_pdf(indicators=False))
    assert exc.value.code is UnsupportedCode.UNKNOWN_LAYOUT


def test_article_text_mentioning_gear_parameters_is_not_a_drawing():
    prose = [T(40, 100 + 14 * i, line) for i, line in enumerate([
        "The test gear has a module of 1.75 mm and 31 teeth.",
        "Its pressure angle is 17.5° and the pitch diameter is 54.25 mm.",
        "The date and sheet of each measurement were checked.",
    ])]
    with pytest.raises(UnsupportedDocument):
        read(build_pdf([prose]))


def test_two_drawings_on_one_page_are_not_mixed():
    left = _table(30, 300, [("Number of teeth", "31"), ("Normal module", "1.75 mm"), ("Units", "mm")])
    right = _table(330, 300, [("Number of teeth", "43"), ("Normal module", "1.25 mm"), ("Units", "mm")])
    pdf = build_pdf([left + right + _title(30, 500) + [T(200, 150, "B-B", 10)]])
    info = read(pdf)
    assert len(info.sheets) == 2
    per_sheet = {}
    for f in effective_fields(info):
        if f.key in ("teeth", "module"):
            per_sheet.setdefault(f.sheet_id, {})[f.key] = f.value.value
    assert sorted(tuple(sorted(v.items())) for v in per_sheet.values()) == [
        (("module", Decimal("1.25")), ("teeth", Decimal("43"))),
        (("module", Decimal("1.75")), ("teeth", Decimal("31")))]


def test_spur_geometry_mismatch_is_reported_not_resolved():
    rows = [r if r[0] != "Pitch diameter Ø" else ("Pitch diameter Ø", "55.35 mm") for r in SPUR_ROWS]
    info = read(drawing_pdf(rows))
    conflict, = info.conflicts
    assert conflict.kind is DrawingConflictKind.GEOMETRY_INCONSISTENT
    pitch, = by_key(info, "pitch_diameter")
    assert pitch.value == Quantity(Decimal("55.35"), "mm")  # the printed value stays as read


def test_missing_pitch_diameter_is_calculated_and_marked_as_such():
    rows = [r for r in SPUR_ROWS if r[0] != "Pitch diameter Ø"]
    info = read(drawing_pdf(rows))
    calc = [f for f in effective_fields(info) if f.key == "pitch_diameter"]
    assert len(calc) == 1 and calc[0].origin is ValueOrigin.CALCULATED and calc[0].derived_from
    assert calc[0].value == Quantity(Decimal("54.25"), "mm") and not calc[0].evidence


def test_no_spur_check_without_a_stated_spur_gear():
    rows = [r for r in SPUR_ROWS if r[0] not in ("Gear type", "Pitch diameter Ø")]
    info = read(drawing_pdf(rows))
    assert not [f for f in info.gear_data if f.origin is ValueOrigin.CALCULATED]


def test_duplicate_parameter_with_different_values_is_a_conflict():
    rows = SPUR_ROWS + [("Number of teeth", "37")]
    info = read(drawing_pdf(rows))
    assert any(c.kind is DrawingConflictKind.DUPLICATE_VALUE and c.key == "teeth" for c in info.conflicts)


# -- words, rows and indicators -------------------------------------------------------------------


def _words(line: str, top: float, x: float = 10.0, *, symbol: set[str] = frozenset()) -> list[TW]:
    out, cx = [], x
    for w in line.split():
        width = 5.0 * len(w)
        out.append(TW(w, cx, top, cx + width, top + 8, symbol=w in symbol))
        cx += width + 3
    return out


def test_symbol_font_glyphs_are_read_as_diameter_and_degree_marks():
    words = (_words("Pitch n 54.25", 100, symbol={"n"}) + _words("Pressure Angle 17.5 _", 113, symbol={"_"})
             + _words("Number of Teeth 31", 126) + _words("Units mm", 139))
    rows = {r.key: r for r in find_rows(words)}
    assert rows["pitch_diameter"].diameter_mark
    angle = rows["pressure_angle"]
    p = parse_value(angle.raw_value, "pressure_angle", symbol_suffix=angle.symbol_suffix)
    assert p.value == Quantity(Decimal("17.5"), "deg") and "SYMBOL_GLYPH_ASSUMED_DEGREE" in p.notes
    assert len(find_tables(list(rows.values()))) == 1


def test_drawing_indicators():
    assert drawing_indicators(_words("A-A", 10)) == ["SECTION_VIEW_LABEL"]
    assert drawing_indicators(_words("B(5:1)", 10)) == ["SCALE_RATIO"]
    assert drawing_indicators(_words("Drawn Approved Scale", 10)) == ["TITLE_BLOCK_WORDS"]
    # a measurement report prints date/sheet/checked and times of day: not a drawing title block
    assert drawing_indicators(_words("Date Sheet Checked 13:47", 10)) == []


# -- OCR consensus (readings supplied directly; no OCR engine needed) -----------------------------


def _slot(key: str, values: list[str], cells: list[str] = ()) -> _Slot:
    rows = []
    for i, v in enumerate(values):
        r = find_rows(_words(f"Number of teeth {v}", 100) + _words("Units mm", 113)
                      if key == "teeth" else _words(f"Face width {v}", 100))
        rows.append((f"OCR_TESSERACT:psm{i}", next(x for x in r if x.key == key)))
    s = _Slot(key, ReferencePlane.UNSPECIFIED, rows)
    s.cell_texts = [(f"OCR_TESSERACT:cell-x{i + 1}", c) for i, c in enumerate(cells)]
    return s


def _ocr_fields(slots: list[_Slot]) -> tuple[list[GearDataField], list]:
    sheet = DrawingSheet(page_index=0, index_on_page=0, bbox=None, source="OCR")
    return GearDrawingReader()._fields(sheet, slots, uuid4(), ocr=True)


def test_ocr_readings_agree():
    (f,), conflicts = _ocr_fields([_slot("teeth", ["31", "31"], ["31", "31"])])
    assert f.read_state is FieldReadState.AGREED and f.value.value == Decimal("31") and not conflicts
    assert len(f.readings) == 4


def test_ocr_disagreement_keeps_no_value():
    (f,), conflicts = _ocr_fields([_slot("teeth", ["31", "31"], ["31", "37"])])
    assert f.read_state is FieldReadState.CONFLICT and f.value is None
    assert f.verification_state is VerificationState.CONFLICT
    assert conflicts[0].kind is DrawingConflictKind.OCR_DISAGREEMENT


def test_unparseable_ocr_reading_is_ignored_not_a_vote():
    (f,), _ = _ocr_fields([_slot("teeth", ["31"], ["3l)", ""])])
    assert f.read_state is FieldReadState.SINGLE_READING and f.value.value == Decimal("31")


def test_single_reading_is_distinct_from_agreed_and_never_verified():
    (single,), _ = _ocr_fields([_slot("teeth", ["31"], ["3l)", ""])])
    (agreed,), _ = _ocr_fields([_slot("teeth", ["31", "31"], ["31", "31"])])
    assert single.read_state is FieldReadState.SINGLE_READING and agreed.read_state is FieldReadState.AGREED
    # neither OCR state verifies a value: both stay candidates until a person confirms them
    assert single.verification_state is VerificationState.CANDIDATE
    assert agreed.verification_state is VerificationState.CANDIDATE


def test_single_reading_becomes_verified_only_by_a_person(s2_context, tmp_path):
    ctx, service = s2_context
    dp = tmp_path / "d.pdf"
    dp.write_bytes(drawing_pdf())
    run = service.analyze_pdf(EXAMPLES / "SYNTHETIC_NOK_DE.pdf", drawing=dp).run
    info = run.drawing.drawing
    teeth, = by_key(info, "teeth")
    single = replace(teeth, read_state=FieldReadState.SINGLE_READING, readings=("OCR_TESSERACT:psm11: 31",))
    info = replace(info, gear_data=tuple(single if f.id == teeth.id else f for f in info.gear_data))
    from gearinspect.app.drawings import original_requirements, rerun

    # a synthetic run whose teeth value came from one OCR reading only (built with the app's own rerun)
    run = rerun(ctx.repository, run, drawing=(info, original_requirements(run.drawing)))
    ctx.repository.save_run(run)
    stored, = by_key(ctx.repository.get_run(str(run.id)).drawing.drawing, "teeth")
    assert stored.read_state is FieldReadState.SINGLE_READING
    assert stored.verification_state is VerificationState.CANDIDATE
    with pytest.raises(GearDataReviewError):  # a confirmation needs a name and a reason
        service.confirm_gear_value(run.id, teeth.id, author="", reason="")
    new_run, _ = service.confirm_gear_value(run.id, teeth.id, author="T", reason="checked on paper")
    confirmed, = by_key(new_run.drawing.drawing, "teeth")
    assert confirmed.verification_state is VerificationState.HUMAN_VERIFIED
    assert confirmed.read_state is FieldReadState.SINGLE_READING  # how it was read stays visible


# -- figure captions -------------------------------------------------------------------------------


def test_caption_mentions_are_a_separate_source_and_disagreements_are_shown():
    assert ("module", "1.25") in caption_mentions("Figure 4. Test gear, module 1.25 mm")
    sheet = DrawingSheet(page_index=0, index_on_page=0,
                         bbox=_bbox_of(30, 100, 300, 300), source="OCR")
    doc = uuid4()
    table_field = GearDataField(
        key="module", sheet_id=sheet.id, section=DrawingSection.GEAR_TABLE, origin=ValueOrigin.DIRECT_READ,
        read_state=FieldReadState.AGREED, raw_value="1.75", value=Quantity(Decimal("1.75"), "mm"),
        evidence=(Evidence(document_id=doc, page_index=0, original_text="Module 1.75", extraction_method="OCR",
                           parser_version=READER_VERSION),))
    s = _Sheet(sheet, [table_field], [], ["SECTION_VIEW_LABEL"])
    GearDrawingReader()._attach_captions(s, _words("Figure 4. Test gear, module 1.25 mm", 320, 40), doc)
    cap = [f for f in s.fields if f.section is DrawingSection.CAPTION and f.key == "module"]
    assert len(cap) == 1 and cap[0].value == Quantity(Decimal("1.25"), "mm")
    assert "DOCUMENT_TEXT_NOT_DRAWING" in cap[0].notes
    assert [c.kind for c in s.conflicts] == [DrawingConflictKind.SOURCE_DISAGREEMENT]
    assert table_field.value == Quantity(Decimal("1.75"), "mm")  # neither source wins


def _bbox_of(x0, y0, x1, y1):
    from gearinspect.domain.models import BBox

    return BBox(x0=Decimal(x0), y0=Decimal(y0), x1=Decimal(x1), y1=Decimal(y1))


# -- gear data model: corrections, confirmations, re-apply ----------------------------------------


def _entry(target: GearDataField, raw: str, value: str) -> GearDataField:
    return GearDataField(
        key=target.key, sheet_id=target.sheet_id, section=target.section, origin=ValueOrigin.USER_ENTERED,
        read_state=FieldReadState.READ, raw_value=raw, value=Quantity(Decimal(value), "mm"),
        supersedes=target.id, author="Tester", reason="synthetic", created_at=datetime.now(timezone.utc))


def test_user_entry_supersedes_but_keeps_the_reading():
    info = read(drawing_pdf())
    bore, = by_key(info, "bore_diameter")
    new = add_user_entry(info, _entry(bore, "16.45 mm", "16.45"))
    eff, = by_key(new, "bore_diameter")
    assert eff.origin is ValueOrigin.USER_ENTERED and eff.value.value == Decimal("16.45")
    assert original_of(new, eff).id == bore.id
    assert any(f.id == bore.id for f in new.gear_data)  # the read field is still stored


def test_user_entry_requires_author_reason_and_time():
    info = read(drawing_pdf())
    bore, = by_key(info, "bore_diameter")
    with pytest.raises(ValueError):
        replace(_entry(bore, "16.45 mm", "16.45"), author=None)
    with pytest.raises(ValueError):
        GearDataField(key="teeth", sheet_id=bore.sheet_id, section=DrawingSection.GEAR_TABLE,
                      origin=ValueOrigin.DIRECT_READ, read_state=FieldReadState.READ, supersedes=bore.id,
                      author="a", reason="b", created_at=datetime.now(timezone.utc))


def test_calculated_field_needs_its_sources():
    with pytest.raises(ValueError):
        GearDataField(key="pitch_diameter", sheet_id=uuid4(), section=DrawingSection.GEAR_TABLE,
                      origin=ValueOrigin.CALCULATED, read_state=FieldReadState.READ)


def test_corrections_reapply_only_to_the_same_reading():
    info = read(drawing_pdf())
    bore, = by_key(info, "bore_diameter")
    entry = _entry(bore, "16.45 mm", "16.45")
    slot, sig = field_slot(info, bore), field_signature(bore)
    again = apply_corrections(read(drawing_pdf()), [(slot, entry, sig)])
    assert by_key(again, "bore_diameter")[0].origin is ValueOrigin.USER_ENTERED
    changed = [r if r[0] != "Bore Ø" else ("Bore Ø", "16.55 H7") for r in SPUR_ROWS]
    other = apply_corrections(read(drawing_pdf(changed)), [(slot, entry, sig)])
    assert by_key(other, "bore_diameter")[0].origin is ValueOrigin.DIRECT_READ  # reading changed: not re-used


def test_refresh_derived_follows_a_corrected_module():
    rows = [r for r in SPUR_ROWS if r[0] != "Pitch diameter Ø"]
    info = read(drawing_pdf(rows))
    module, = by_key(info, "module")
    new = add_user_entry(info, _entry(module, "1.25 mm", "1.25"))
    calc, = [f for f in effective_fields(new) if f.key == "pitch_diameter"]
    assert calc.origin is ValueOrigin.CALCULATED and calc.value.value == Decimal("38.75")


def test_older_snapshots_without_gear_data_serialise_unchanged():
    info = read(drawing_pdf())
    bare = replace(info, sheets=None, gear_data=None, conflicts=None, part_name_raw=None)
    data = to_jsonable(bare)
    assert not {"sheets", "gear_data", "conflicts", "part_name_raw"} & set(data)
    full = to_jsonable(info)
    assert from_jsonable(DrawingInfo, full) == info


def test_report_comparison_needs_confirmed_identity(make_obs):
    rows = SPUR_ROWS + [("Dimension over balls", "57.35 -0.03 -0.09 mm")]
    info = read(drawing_pdf(rows))
    obs = [make_obs("57.35", "mm", parameter="MDK")]
    assert compare_with_report(info, obs, identity_confirmed=False).conflicts == ()
    result = compare_with_report(info, obs, identity_confirmed=True)
    assert result.identity_confirmed and "over_balls_dimension" in result.compared_keys


# -- application: pipeline, persistence, UI, Excel ------------------------------------------------


@pytest.fixture
def drawing_run(s2_context, tmp_path):
    ctx, service = s2_context
    dp = tmp_path / "gear_drawing.pdf"
    dp.write_bytes(drawing_pdf())
    out = service.analyze_pdf(EXAMPLES / "SYNTHETIC_NOK_DE.pdf", drawing=dp)
    assert out.run is not None, out.code
    return ctx, service, out.run, dp


def test_pipeline_reads_gear_drawing_but_gives_no_acceptance(drawing_run):
    ctx, service, run, _ = drawing_run
    assert run.drawing.drawing.gear_data
    assert run.drawing.scoped_verdict.verdict.value == "INSUFFICIENT_DATA"  # no requirements bound: fail closed
    assert run.human_disposition.value == "PENDING"  # no automatic disposition or release


def test_correction_and_confirmation_append_new_runs_and_are_logged(drawing_run):
    ctx, service, run, dp = drawing_run
    bore, = by_key(run.drawing.drawing, "bore_diameter")
    with pytest.raises(GearDataReviewError):
        service.correct_gear_value(run.id, field_id=bore.id, raw_value="abc", author="T", reason="r")
    with pytest.raises(GearDataReviewError):
        service.correct_gear_value(run.id, field_id=bore.id, raw_value="16.45 mm", author="", reason="r")
    r2, review = service.correct_gear_value(run.id, field_id=bore.id, raw_value="16.45 mm", author="T", reason="r")
    assert review.action == "GEAR_DATA_CORRECTION"
    eff, = by_key(r2.drawing.drawing, "bore_diameter")
    assert eff.origin is ValueOrigin.USER_ENTERED and original_of(r2.drawing.drawing, eff).raw_value == "16.35 H7"
    assert by_key(ctx.repository.get_run(str(run.id)).drawing.drawing, "bore_diameter")[0].origin \
        is ValueOrigin.DIRECT_READ  # the earlier run is unchanged
    teeth, = by_key(r2.drawing.drawing, "teeth")
    r3, review3 = service.confirm_gear_value(r2.id, teeth.id, author="T", reason="checked")
    conf, = by_key(r3.drawing.drawing, "teeth")
    assert conf.verification_state is VerificationState.HUMAN_VERIFIED and conf.origin is ValueOrigin.DIRECT_READ
    actions = [r.action for r in service.gear_data_reviews(run.drawing.drawing.document_id)]
    assert actions == ["GEAR_DATA_CORRECTION", "GEAR_DATA_CONFIRMATION"]
    # gear data decisions are not drawing-requirement confirmations
    assert ctx.repository.requirement_reviews_for_runs([str(r3.id)]) == []
    # the same drawing attached again: both decisions are applied again
    again = service.attach_drawing(run.id, dp).run
    assert by_key(again.drawing.drawing, "bore_diameter")[0].origin is ValueOrigin.USER_ENTERED
    assert by_key(again.drawing.drawing, "teeth")[0].verification_state is VerificationState.HUMAN_VERIFIED


def test_missing_value_can_be_added_and_calculated_values_cannot_be_corrected(s2_context, tmp_path):
    ctx, service = s2_context
    dp = tmp_path / "d.pdf"
    dp.write_bytes(drawing_pdf([r for r in SPUR_ROWS if r[0] != "Pitch diameter Ø"]))
    run = service.analyze_pdf(EXAMPLES / "SYNTHETIC_NOK_DE.pdf", drawing=dp).run
    calc, = [f for f in effective_fields(run.drawing.drawing) if f.key == "pitch_diameter"]
    with pytest.raises(GearDataReviewError):
        service.correct_gear_value(run.id, field_id=calc.id, raw_value="54.35 mm", author="T", reason="r")
    sheet = run.drawing.drawing.sheets[0]
    with pytest.raises(GearDataReviewError):  # a read value must be corrected, not added twice
        service.correct_gear_value(run.id, sheet_id=sheet.id, key="teeth", raw_value="33", author="T", reason="r")
    r2, _ = service.correct_gear_value(run.id, sheet_id=sheet.id, key="face_width", raw_value="17.75 mm",
                                       author="T", reason="r")
    fw, = [f for f in effective_fields(r2.drawing.drawing) if f.key == "face_width"]
    assert fw.origin is ValueOrigin.USER_ENTERED and fw.supersedes is None and not fw.evidence


def test_excel_geometry_sheet_lists_gear_data(drawing_run, tmp_path):
    from openpyxl import load_workbook

    from gearinspect.reporting.excel import technical_sheets

    ctx, service, run, _ = drawing_run
    path = service.export_excel(str(run.id), tmp_path / "x.xlsx", "en")
    ws = technical_sheets(load_workbook(path))[1]
    rows = list(ws.iter_rows(values_only=True))
    keys = [r[4] for r in rows[1:]]
    assert {"teeth", "module", "bore_diameter", "general_tolerance"} <= set(keys)
    bore = next(r for r in rows[1:] if r[4] == "bore_diameter")
    assert "FIT_CODE" in bore[9] and "[DIRECT_READ]" in bore[12]


@pytest.fixture
def qapp():
    from PySide6 import QtWidgets

    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_history_gear_tab_shows_corrects_and_confirms(qapp, drawing_run):
    from gearinspect.localization import Translator
    from gearinspect.ui.history import GEAR_COLUMNS, HistoryPage

    ctx, service, run, _ = drawing_run
    page = HistoryPage(Translator("tr"), service)
    page.retranslate()
    page.select_run(str(run.id))
    assert page.gear_table.rowCount() == len(effective_fields(run.drawing.drawing))
    assert page.gear_table.columnCount() == len(GEAR_COLUMNS)
    bore, = by_key(run.drawing.drawing, "bore_diameter")
    page.select_gear_field(str(bore.id))
    assert "16.35 H7" in page.evidence_text.text()
    assert page.correct_gear_button.isEnabled() and page.confirm_gear_button.isEnabled()
    assert page.correct_gear({"raw_value": "abc", "author": "T", "reason": "r"}) is None
    new_id = page.correct_gear({"raw_value": "16.45 mm", "author": "T", "reason": "r"})
    assert new_id is not None
    page.select_run(new_id)
    texts = [" | ".join(page.gear_table.item(i, j).text() for j in range(len(GEAR_COLUMNS)))
             for i in range(page.gear_table.rowCount())]
    corrected = next(t for t in texts if "16.45" in t)
    assert "Kişi tarafından girildi" in corrected and "16.35 H7" in corrected  # original reading shown
    teeth, = by_key(service.run_snapshot and ctx.repository.get_run(new_id).drawing.drawing, "teeth")
    page.select_gear_field(str(teeth.id))
    assert page.confirm_gear({"author": "T", "reason": "checked"}) is not None


def test_gear_localization_families_complete():
    from gearinspect.domain.enums import DrawingConflictKind as C
    from gearinspect.localization import load_catalog

    keys = {f"section.{s.value}" for s in DrawingSection} | {f"origin.{s.value}" for s in ValueOrigin}
    keys |= {f"plane.{s.value}" for s in ReferencePlane} | {f"readstate.{s.value}" for s in FieldReadState}
    keys |= {f"tolkind.{s.value}" for s in ToleranceKind} | {f"conflict.{s.value}" for s in C}
    for language in ("tr", "en"):
        assert not keys - set(load_catalog(language))


# -- real-data harness comparison (synthetic DrawingInfo; values invented) ------------------------


def test_harness_drawing_field_outcomes():
    import importlib.util
    import sys

    path = Path(__file__).resolve().parents[1] / "tools" / "real_data_validation.py"
    spec = importlib.util.spec_from_file_location("rdv_04c", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["rdv_04c"] = mod
    spec.loader.exec_module(mod)
    info = read(drawing_pdf())
    assert mod.compare_drawing_field("z", "31", info)["outcome"] == "CORRECT"
    assert mod.compare_drawing_field("z", "33", info)["outcome"] == "WRONG_VALUE"
    assert mod.compare_drawing_field("module_mm", "1.75", info)["outcome"] == "CORRECT"
    assert mod.compare_drawing_field("span_mm", "7.35", info)["outcome"] == "MISSING"
    tol = mod.compare_drawing_field("general_dim_tolerance_mm", "0.15", info)
    assert tol["outcome"] == "CORRECT" and tol["tolerance_ok"] is True
    assert mod.compare_drawing_field("material", "steel  42crmo4", info)["outcome"] == "CORRECT"
    assert mod.compare_drawing_field("z", "31", None)["outcome"] == "MISSING"
