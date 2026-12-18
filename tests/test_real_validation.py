"""Regression tests for findings of the Task 04 real-data validation (SYNTHETIC data only).

Finding 1: a page whose text layer only carries a page number or caption, while
the report itself is an embedded image (a scanned report inside a thesis), was
never OCR-read: the content was silently ignored and the run reported
UNKNOWN_LAYOUT. Large embedded images without text-layer words on them are now
OCR-read; the text layer is kept and only OCR words inside the image are added.

Finding 2: with no OCR engine such pages reported UNKNOWN_LAYOUT instead of the
actionable OCR_UNAVAILABLE (drawings: DRAWING_OCR_UNAVAILABLE).

Also covered: the developer validation harness (tools/real_data_validation.py),
which compares pipeline output with reference CSVs and must never invent a
match, never print values in its shareable summary and never write into the
repository.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import zlib
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from gearinspect.app.importer import DocumentStore
from gearinspect.app.pipeline import CancelToken, DrawingError, JobStatus, analyze_pdf, import_drawing
from gearinspect.domain.enums import Flank, Verdict, VerificationState
from gearinspect.ocr.tesseract import OcrPage, OcrSettings, OcrStatus, parse_tsv
from gearinspect.parsers.ocr_fallback import OCR_METHOD, apply_ocr, page_from_ocr, pages_needing_ocr
from gearinspect.parsers.pdf_text import PageText, Word, extract_text
from gearinspect.synthetic.drawing_generator import drawing_scenario, render_drawing
from gearinspect.synthetic.generator import render, scenario

ROOT = Path(__file__).resolve().parents[1]
TSV_HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"

_spec = importlib.util.spec_from_file_location("real_data_validation", ROOT / "tools" / "real_data_validation.py")
rdv = importlib.util.module_from_spec(_spec)
sys.modules["real_data_validation"] = rdv
_spec.loader.exec_module(rdv)


# -- a synthetic "thesis page": image of a report + a text-layer page number -------
def _thesis_pdf(*, image_box=(0, 60, 595, 842), page_height=842, label="89", label_xy=(290, 20),
                pixels=(40, 40), cropbox=None, extra_text=()) -> bytes:
    """One page: a grey image at ``image_box`` (PDF coords x0, y0, x1, y1) and a text word.

    Only the geometry matters (the fake OCR engine ignores pixels)."""
    w, h = pixels
    data = zlib.compress(bytes([200]) * (w * h))
    x0, y0, x1, y1 = image_box
    content = (f"q {x1 - x0} 0 0 {y1 - y0} {x0} {y0} cm /Im1 Do Q "
               f"BT /F1 10 Tf {label_xy[0]} {label_xy[1]} Td ({label}) Tj ET"
               + "".join(f" BT /F1 10 Tf {x} {y} Td ({t}) Tj ET" for t, x, y in extra_text)).encode()
    crop = f" /CropBox [{' '.join(map(str, cropbox))}]" if cropbox else ""
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 {page_height}]{crop} /Resources << /XObject "
         f"<< /Im1 4 0 R >> /Font << /F1 6 0 R >> >> /Contents 5 0 R >>").encode(),
        (f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /DeviceGray "
         f"/BitsPerComponent 8 /Filter /FlateDecode /Length {len(data)} >>\nstream\n").encode() + data
        + b"\nendstream",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def _tsv(words, dpi):
    scale = Decimal(dpi) / Decimal(72)
    lines = [TSV_HEADER]
    keys: dict[Decimal, int] = {}
    for w in words:
        line = keys.setdefault(w.top, len(keys) + 1)
        lines.append(f"5\t1\t1\t1\t{line}\t1\t{int(w.x0 * scale)}\t{int(w.top * scale)}\t"
                     f"{int((w.x1 - w.x0) * scale)}\t{int((w.bottom - w.top) * scale)}\t96.5\t{w.text}")
    return "\n".join(lines) + "\n"


class _Engine:
    """Fake OCR: 'reads' the words of a text PDF at their positions (shifted down by ``dy`` points)."""

    name = "tesseract"

    def __init__(self, text_pdf: bytes, dy: Decimal = Decimal(0), extra: tuple[Word, ...] = ()):
        self.words = tuple(Word(w.text, w.x0, w.top + dy, w.x1, w.bottom + dy)
                           for w in extract_text(text_pdf).pages[0].words) + extra
        self.calls = 0

    def recognize(self, png, settings, *, cancel=None, timeout=0):  # noqa: ARG002
        self.calls += 1
        tsv = _tsv(self.words, settings.dpi)
        return OcrPage(parse_tsv(tsv), tsv, settings.dpi)


class _Provider:
    settings = OcrSettings()

    def __init__(self, engine):
        self._engine = engine

    def status(self, refresh=False):  # noqa: ARG002
        if self._engine is None:
            return OcrStatus(False, reason="OCR_ENGINE_NOT_FOUND")
        return OcrStatus(True, version="5.3.4-fake", languages=("deu", "eng", "tur"))

    def engine(self):
        return self._engine


# -- Finding 1: detection of unread image regions ----------------------------------
def test_image_page_with_only_a_page_number_needs_ocr():
    pdf = extract_text(_thesis_pdf())
    page = pdf.pages[0]
    assert [w.text for w in page.words] == ["89"]  # the text layer is just the page number
    assert page.unread_image and len(page.unread_regions) == 1
    assert pages_needing_ocr(pdf) == [0]


def test_text_over_an_image_is_not_ocr_read():
    pdf = extract_text(_thesis_pdf(label_xy=(290, 400)))  # word lies on the image: text layer covers it
    assert not pdf.pages[0].unread_image and pages_needing_ocr(pdf) == []


def test_small_images_do_not_trigger_ocr():
    pdf = extract_text(_thesis_pdf(image_box=(100, 400, 250, 520)))  # ~3.6 % of the page (a logo)
    assert not pdf.pages[0].unread_image and pages_needing_ocr(pdf) == []


def test_text_report_pages_never_run_ocr():
    pdf = extract_text(render(scenario("ok", "en")))
    assert pages_needing_ocr(pdf) == []


def test_mixed_page_keeps_text_layer_and_adds_only_image_words():
    data = _thesis_pdf()
    pdf = extract_text(data)
    region_top = pdf.pages[0].unread_regions[0][1]
    inside = Word("Messwert", Decimal(100), region_top + 50, Decimal(160), region_top + 60)
    outside = Word("OCR-89", Decimal(290), Decimal(815), Decimal(310), Decimal(825))  # the page number area
    engine = _Engine(render(scenario("ok", "en")), extra=(inside, outside))
    out = apply_ocr(data, pdf, engine, "5.3.4-fake", OcrSettings(dpi=72))
    page = out.pdf.pages[0]
    texts = [w.text for w in page.words]
    assert texts[0] == "89"  # text-layer word unchanged, first
    assert "Messwert" in texts and "OCR-89" not in texts
    assert page.source == OCR_METHOD and not page.unread_image
    assert out.warnings == ("OCR_IMAGE_PAGE:p1",)
    assert pages_needing_ocr(out.pdf) == []  # never OCR-read twice


def test_stored_ocr_reuse_gives_the_same_mixed_page():
    data = _thesis_pdf()
    pdf = extract_text(data)
    engine = _Engine(render(scenario("ok", "en")))
    first = apply_ocr(data, pdf, engine, "5.3.4-fake", OcrSettings(dpi=72))
    stored = {r.page_index: r for r in first.records}
    again = apply_ocr(data, pdf, None, "5.3.4-fake", OcrSettings(dpi=72), stored=stored)
    assert again.reused_pages == (0,) and engine.calls == 1
    assert again.pdf.pages[0].words == first.pdf.pages[0].words
    assert again.warnings == ("OCR_IMAGE_PAGE:p1",)


def test_page_from_ocr_on_a_page_without_text_is_unchanged_behaviour():
    page = PageText(0, Decimal(595), Decimal(842), 0, ())
    words = (Word("A", Decimal(1), Decimal(2), Decimal(3), Decimal(4)),)
    tsv = _tsv(words, 72)
    out = page_from_ocr(page, OcrPage(parse_tsv(tsv), tsv, 72))
    assert [w.text for w in out.words] == ["A"] and out.source == OCR_METHOD


# -- Finding 3: CropBox ---------------------------------------------------------------
def test_only_the_visible_cropbox_is_read_in_visible_coordinates():
    """A cropped page: text outside the CropBox is invisible and not read; coordinates are relative
    to the visible area (as PDFium renders it for OCR and evidence), not to the MediaBox."""
    data = _thesis_pdf(image_box=(100, 300, 500, 700), cropbox=(50, 250, 550, 750), label="HIDDEN",
                       label_xy=(290, 20), extra_text=(("Rev", 60, 260),))
    page = extract_text(data).pages[0]
    assert (page.width, page.height) == (Decimal(500), Decimal(500))
    assert [w.text for w in page.words] == ["Rev"]  # "HIDDEN" lies outside the CropBox
    rev = page.words[0]
    assert rev.x0 == Decimal(10) and Decimal(470) < rev.top < Decimal(490)
    (x0, top, x1, bottom), = page.unread_regions
    assert (x0, top, x1, bottom) == (Decimal(50), Decimal(50), Decimal(450), Decimal(450))


def test_rendered_page_size_matches_the_text_page_size():
    from gearinspect.parsers.pdf_text import render_page_for_ocr

    data = _thesis_pdf(image_box=(100, 300, 500, 700), cropbox=(50, 250, 550, 750))
    png, dpi = render_page_for_ocr(data, 0, dpi=72)
    import struct
    width, height = struct.unpack(">II", png[16:24])
    page = extract_text(data).pages[0]
    assert (Decimal(width), Decimal(height)) == (page.width, page.height) and dpi == 72


def test_uncropped_pages_are_unchanged():
    page = extract_text(render(scenario("ok", "en"))).pages[0]
    assert (page.width, page.height) == (Decimal(595), Decimal(842))


# -- Finding 1 + 2 through the real pipeline -----------------------------------------
def _thesis_report(tmp_path) -> tuple[Path, bytes]:
    """A synthetic report 'pasted' as an image into a taller thesis page with a page number below it."""
    text_pdf = render(scenario("ok", "en"))
    path = tmp_path / "thesis_page.pdf"
    path.write_bytes(_thesis_pdf(image_box=(0, 60, 595, 902), page_height=902, label_xy=(290, 20)))
    return path, text_pdf


def test_report_inside_an_image_is_ocr_read_and_never_ok(s2_context, tmp_path):
    ctx, _ = s2_context
    path, text_pdf = _thesis_report(tmp_path)
    out = analyze_pdf(path, repository=ctx.repository, store=DocumentStore(ctx.paths.root),
                      ocr=_Provider(_Engine(text_pdf)))
    assert out.status is JobStatus.DONE, out.code
    assert "OCR_IMAGE_PAGE:p1" in out.warnings and "OCR_IMAGE_PAGE:p1" in out.run.report_info.coverage_notes
    assert set(ctx.repository.ocr_pages(out.document_id)) == {0}  # original OCR output kept
    run = out.run
    assert run.observations and run.scoped_verdict.verdict is Verdict.REVIEW_REQUIRED
    assert all(o.verification_state is VerificationState.CANDIDATE for o in run.observations)
    assert all(e.extraction_method == OCR_METHOD for o in run.observations for e in o.evidence)


def test_report_inside_an_image_without_ocr_is_ocr_unavailable(s2_context, tmp_path):
    ctx, _ = s2_context
    path, _ = _thesis_report(tmp_path)
    out = analyze_pdf(path, repository=ctx.repository, store=DocumentStore(ctx.paths.root), ocr=_Provider(None))
    assert out.status is JobStatus.FAILED and out.code == "OCR_UNAVAILABLE" and out.run is None


def test_drawing_inside_an_image_without_ocr_is_drawing_ocr_unavailable(s2_context, tmp_path):
    ctx, _ = s2_context
    path = tmp_path / "drawing_page.pdf"
    path.write_bytes(_thesis_pdf())
    with pytest.raises(DrawingError) as err:
        import_drawing(path, repository=ctx.repository, store=DocumentStore(ctx.paths.root), ocr=_Provider(None),
                       cancel=CancelToken(), step=lambda _s: None)
    assert str(err.value.code) == "DRAWING_OCR_UNAVAILABLE"


def test_unknown_text_layout_is_still_unknown_layout(s2_context, tmp_path):
    ctx, _ = s2_context
    path = tmp_path / "plain.pdf"
    path.write_bytes(_thesis_pdf(image_box=(100, 400, 250, 520)))  # only a logo: nothing unread
    out = analyze_pdf(path, repository=ctx.repository, store=DocumentStore(ctx.paths.root), ocr=_Provider(None))
    assert out.status is JobStatus.FAILED and out.code == "UNKNOWN_LAYOUT"


# -- validation harness: row comparison never invents a match ------------------------
def _row(**kw):
    base = dict(file="f.pdf", page=1, case="c", parameter="fHalpha", flank="L", tooth="19", value="-2.7",
                lower="-2.0", upper="2.0", unit="um", status="NOK")
    base.update(kw)
    return rdv.ExpectedRow(**base)


def _obs(param="FH_ALPHA", flank=Flank.LEFT, tooth=19, value="-0.0027"):
    return SimpleNamespace(id=object(), parameter_id=param, flank=flank, tooth=tooth,
                           value=SimpleNamespace(value=Decimal(value)) if value is not None else None)


def _res(obs, verdict):
    return {obs.id: SimpleNamespace(verdict=verdict)}


def test_compare_matched_converts_micrometres():
    o = _obs()
    r = rdv.compare_row(_row(), [o], _res(o, Verdict.NOK), None)
    assert r.outcome is rdv.RowOutcome.MATCHED and r.software_value_mm == "-0.0027"


@pytest.mark.parametrize("value, outcome", [("0.0027", "SIGN_MISMATCH"), ("-2.7", "UNIT_MISMATCH"),
                                            ("-0.0021", "VALUE_MISMATCH")])
def test_compare_value_errors_are_critical(value, outcome):
    o = _obs(value=value)
    r = rdv.compare_row(_row(), [o], _res(o, Verdict.NOK), None)
    assert str(r.outcome) == outcome and r.outcome in rdv.CRITICAL


def test_compare_wrong_flank_is_critical():
    o = _obs(flank=Flank.RIGHT)
    r = rdv.compare_row(_row(), [o], _res(o, Verdict.NOK), None)
    assert r.outcome is rdv.RowOutcome.FLANK_MISMATCH and r.outcome in rdv.CRITICAL


def test_compare_other_flank_with_its_own_value_is_not_a_flank_error():
    """Only the other flank's own (different) value exists, e.g. this flank's tooth label
    could not be verified: nothing was extracted for this flank, nothing was swapped."""
    o = _obs(value="0.0011", flank=Flank.RIGHT)
    r = rdv.compare_row(_row(), [o], _res(o, Verdict.NOK), None)
    assert r.outcome is rdv.RowOutcome.NOT_EXTRACTED


@pytest.mark.parametrize("status", ["NOK", "NO_LIMIT"])
def test_compare_software_ok_against_nok_or_no_limit_is_false_ok(status):
    o = _obs()
    r = rdv.compare_row(_row(status=status), [o], _res(o, Verdict.OK), None)
    assert r.outcome is rdv.RowOutcome.FALSE_OK and r.outcome in rdv.CRITICAL


def test_compare_no_limit_with_review_is_not_counted_as_error():
    o = _obs()
    r = rdv.compare_row(_row(status="NO_LIMIT"), [o], _res(o, Verdict.REVIEW_REQUIRED), None)
    assert r.outcome is rdv.RowOutcome.MATCHED


def test_compare_missing_and_unmapped_are_explicit():
    assert rdv.compare_row(_row(), [], {}, None).outcome is rdv.RowOutcome.NOT_EXTRACTED
    assert rdv.compare_row(_row(parameter="Fp z/8"), [_obs()], {}, None).outcome is rdv.RowOutcome.UNMAPPED_PARAMETER


def test_parameter_map_uses_only_existing_software_ids():
    from gearinspect.rules.synthetic import SYNTHETIC_GRADE_RULE

    known = {p.parameter_id for p in SYNTHETIC_GRADE_RULE.parameters}
    assert set(rdv.PARAMETER_MAP.values()) <= known


def test_token_seen_is_numeric_and_page_bound():
    pdf = extract_text(_thesis_pdf(label="-2.70"))
    assert rdv.token_seen(pdf, _row(page=1))
    assert not rdv.token_seen(pdf, _row(page=2))
    assert not rdv.token_seen(None, _row())


# -- validation harness end to end on a synthetic package ----------------------------
def _write_csv(path: Path, header: str, rows: list[str]) -> None:
    path.write_text("\ufeff" + header + "\n" + "\n".join(rows) + "\n", encoding="utf-8")


def _synthetic_package(tmp_path) -> Path:
    pkg = tmp_path / "pkg"
    (pkg / "r").mkdir(parents=True)
    (pkg / "d").mkdir()
    (pkg / "r" / "nok.pdf").write_bytes(render(scenario("nok", "en")))
    (pkg / "d" / "drw.pdf").write_bytes(render_drawing(drawing_scenario("stricter", "en")[0]))
    _write_csv(pkg / "manifest.csv", "fixture,original_file,original_pdf_pages,type,transformation,notes", [
        "r/nok.pdf,x.pdf,1,text report,original_pages,", "r/missing.pdf,x.pdf,1,text report,original_pages,",
        "d/drw.pdf,y.pdf,1,text drawing,original_pages,"])
    _write_csv(pkg / "expected_measurements.csv",
               "file,page_in_fixture,case,parameter,flank,tooth,value,lower,upper,unit,expected_row_status,notes", [
                   "r/nok.pdf,1,c,Falpha,R,8,12.4,0,10,um,NOK,",       # as in the synthetic report
                   "r/nok.pdf,1,c,Falpha,L,8,8.5,0,10,um,OK,",         # deliberately wrong value
                   "r/nok.pdf,1,c,Fp z/8,L,,1.0,,,um,NO_LIMIT,",       # no software parameter
               ])
    _write_csv(pkg / "expected_drawings.csv", "fixture,z,module_mm,material", ["d/drw.pdf,22,2,Steel"])
    return pkg


def test_harness_runs_the_real_pipeline_and_writes_value_free_summary(tmp_path, capsys):
    pkg = _synthetic_package(tmp_path)
    out = tmp_path / "out"
    assert rdv.main(["--data", str(pkg), "--out", str(out), "--no-ocr"]) == 0
    capsys.readouterr()
    payload = json.loads((out / "results.json").read_text(encoding="utf-8"))
    by_fixture = {f["fixture"]: f for f in payload["fixtures"]}
    assert by_fixture["r/missing.pdf"]["status"] == "MISSING_FILE"
    rep = by_fixture["r/nok.pdf"]
    assert rep["status"] == "DONE" and rep["observations"] > 0
    outcomes = [r["outcome"] for r in rep["rows"]]
    assert outcomes == ["MATCHED", "VALUE_MISMATCH", "UNMAPPED_PARAMETER"]
    drw = by_fixture["d/drw.pdf"]
    assert drw["kind"] == "drawing" and drw["status"] == "DONE"
    assert all(f["extracted"] is None for f in drw["drawing_fields"].values())  # geometry not modelled
    summary = (out / "summary.md").read_text(encoding="utf-8")
    assert "- VALUE_MISMATCH: 1" in summary and "NOK rows caught (final verdict NOK): 1/1" in summary
    assert "false OK: final 0, nominal 0" in summary and "0/92" in summary
    for value in ("12.4", "8.5", "Steel"):  # no measured/reference values in the shareable summary
        assert value not in summary


def test_harness_refuses_output_inside_the_repository(tmp_path):
    pkg = _synthetic_package(tmp_path)
    with pytest.raises(SystemExit):
        rdv.main(["--data", str(pkg), "--out", str(ROOT / "build" / "realval"), "--no-ocr"])
    assert not (ROOT / "build" / "realval").exists()


def test_harness_requires_a_data_path(monkeypatch, tmp_path):
    monkeypatch.delenv(rdv.DATA_ENV, raising=False)
    with pytest.raises(SystemExit):
        rdv.main(["--out", str(tmp_path / "o")])


def test_no_real_data_is_referenced_by_tests_or_sources():
    """The validation package lives outside the repository; code never names its files."""
    needles = ("KTH_P40", "Klingelnberg_bevel_original", "Gleason_p06", "DamenCNC")
    for folder in ("src", "tests", "tools"):
        for path in (ROOT / folder).rglob("*.py"):
            if path.name == "test_real_validation.py":
                continue
            text = path.read_text(encoding="utf-8")
            assert not any(n in text for n in needles), path


# -- Task 04A metrics -----------------------------------------------------------------
def test_parse_groups_reads_name_prefix_and_optional_page():
    assert rdv.parse_groups(["dev=a/b", "hold=a/c:2"]) == [("dev", "a/b", None), ("hold", "a/c", 2)]


def test_limits_match_compares_canonical_limits():
    from gearinspect.domain.enums import LimitType
    from gearinspect.domain.models import Bound
    from gearinspect.domain.quantities import Quantity

    row = _row(lower="0", upper="9", unit="um")
    upper_only = Bound(limit_type=LimitType.UPPER_ONLY, upper=Quantity.of(Decimal(9), "um"))
    interval = Bound(limit_type=LimitType.INTERVAL, lower=Quantity.of(Decimal(0), "um"),
                     upper=Quantity.of(Decimal(9), "um"))
    assert rdv._limits_match(row, upper_only) and rdv._limits_match(row, interval)
    assert rdv._limits_match(row, Bound(limit_type=LimitType.UPPER_ONLY, upper=Quantity.of(Decimal(90), "um"))) is False
    assert rdv._limits_match(row, None) is False


def test_row_metrics_count_false_ok_and_missed_nok():
    nok, ok = _row(status="NOK"), _row(status="OK")
    rows = [rdv.RowResult(nok, rdv.RowOutcome.FALSE_OK, True, "0.0124", "OK", "OK"),
            rdv.RowResult(ok, rdv.RowOutcome.MATCHED, True, "0.0085", "REVIEW_REQUIRED", "OK", True),
            rdv.RowResult(ok, rdv.RowOutcome.VALUE_WITHHELD, True)]
    m = rdv.row_metrics(rows)
    assert m["false_ok_final"] == 1 and m["false_ok_nominal"] == 1 and m["missed_nok_nominal"] == 1
    assert m["correct_value"] == 2 and m["value_withheld"] == 1 and m["limits_correct"] == 1
    assert m["nominal_verdict_correct"] == 1 and m["read_with_value"] == 2


# -- Task 04B: several reports in one document ----------------------------------------
def _sub(serial, name="Demo"):
    return SimpleNamespace(id=object(), serial_raw=serial, part_name_raw=name)


def test_reference_case_selects_only_its_own_report():
    a, b = _sub("Alpha piece index"), _sub("beta piece removed")
    assert rdv.case_reports([a, b], "alpha", {"alpha", "beta"}) == {a.id}
    assert rdv.case_reports([a, b], "beta", {"alpha", "beta"}) == {b.id}
    assert rdv.case_reports([a], "alpha", {"alpha"}) is None  # one report: no restriction
    both = _sub("alpha and beta")
    assert rdv.case_reports([a, both], "beta", {"alpha", "beta"}) == set()  # names both cases: never used


def test_value_of_the_other_report_is_never_a_match():
    a, b = _sub("alpha"), _sub("beta")
    other = _obs(param="G_FH_ALPHA")
    other.report_id = b.id
    row = _row(case="alpha")
    ids = rdv.case_reports([a, b], "alpha", {"alpha", "beta"})
    r = rdv.compare_row(row, [other], _res(other, Verdict.NOK), None, "GLN-GAMA-STD-INVOLUTE", None, ids)
    assert r.outcome is rdv.RowOutcome.NOT_EXTRACTED
    own = _obs(param="G_FH_ALPHA")
    own.report_id = a.id
    r = rdv.compare_row(row, [other, own], _res(own, Verdict.NOK), None, "GLN-GAMA-STD-INVOLUTE", None, ids)
    assert r.outcome is rdv.RowOutcome.MATCHED


def test_gama_reference_names_have_their_own_parameter_ids():
    gama = rdv.PARAMETER_MAPS["GLN-GAMA-STD-INVOLUTE"]
    assert gama["fHalpha"] == "G_FH_ALPHA" and gama["Falpha"] == "G_F_ALPHA" and gama["ffalpha"] == "G_FF_ALPHA"
    assert rdv.PARAMETER_MAPS["KLN-DIN3962-CYL"]["fHalpha"] == "FH_ALPHA"  # same symbol, other sheet


def test_crowning_reference_names_are_mapped_and_unknown_names_are_listed():
    assert rdv._CYL["Calpha"] == "C_ALPHA" and rdv._CYL["Cbeta"] == "C_BETA"
    assert rdv.unsupported_names({"Calpha", "Cbeta", "fHalpha", "NoSuchName"}) == ["NoSuchName"]
