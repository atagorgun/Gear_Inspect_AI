"""Task 04F: partial reading review - counts, coverage, the original cell beside manual entry,
and where the values were read on the page. SYNTHETIC data only."""

from __future__ import annotations

from decimal import Decimal

import pytest

QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from gearinspect.app import reading_summary  # noqa: E402
from gearinspect.localization import Translator  # noqa: E402
from gearinspect.ocr.tesseract import OcrProvider  # noqa: E402

_REAL = OcrProvider()


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _obs(value, state="CANDIDATE", page=0, doc="d1"):
    bbox = {"x0": "10", "y0": "10", "x1": "40", "y1": "20"}
    return {"value": value, "verification_state": state,
            "evidence": [{"document_id": doc, "page_index": page, "bbox": bbox}]}


def test_summary_counts_and_coverage_are_kept_apart_from_accuracy():
    snap = {"document_id": "d1", "report_info": {"expected_values": 8},
            "observations": [_obs({"value": "1"}), _obs({"value": "2"}, "HUMAN_VERIFIED"), _obs(None),
                             _obs({"value": "3"}, "VERIFIED"), _obs(None, "UNREADABLE")]}
    s = reading_summary.summarise(snap)
    assert (s.listed, s.read, s.unread, s.pending, s.human) == (5, 3, 2, 1, 1)
    assert s.expected == 8 and s.coverage_pct == Decimal(37)  # 3/8, rounded down
    assert s.partial


def test_no_coverage_without_a_reliable_expected_count():
    s = reading_summary.summarise({"report_info": {"expected_values": None}, "observations": [_obs({"value": "1"})]})
    assert s.expected is None and s.coverage_pct is None and not s.partial
    assert reading_summary.summarise({"observations": []}).coverage_pct is None


def test_regions_by_reading_state_and_document():
    snap = {"document_id": "d1", "observations": [
        _obs({"value": "1"}), _obs({"value": "2"}, "HUMAN_VERIFIED"), _obs(None), _obs({"value": "1"}, doc="drawing")]}
    assert [k for _p, _b, k in reading_summary.regions(snap)] == ["pending", "read", "unread"]


@pytest.fixture
def window(qapp, s2_context):
    from gearinspect.ui import main_window as mw

    ctx, service = s2_context
    w = mw.MainWindow(Translator("tr"), service, data_dir=str(ctx.paths.root), schema_version="x")
    w.new_analysis.brand.set_brand("KLINGELNBERG")
    yield w
    w.wait_for_tasks()
    w.settings.wait_for_tasks()
    w.close()


def test_viewer_outlines_where_values_were_read(window, s2_context, write_report, qapp):
    _ctx, service = s2_context
    run = service.analyze_pdf(write_report("nok", "en")).run
    window.refresh_runs()
    window.resize(1366, 728)
    window.show()
    window.open_run(str(run.id))
    qapp.processEvents()
    window.history.open_selected()
    window.history.tabs.setCurrentIndex(1)  # P5: the evidence pane stands beside the measurements
    qapp.processEvents()
    viewer = window.history.viewer
    viewer.show_document(str(run.document_id), 0)
    assert viewer.regions_button.isVisible() and viewer.region_count() > 0
    viewer.regions_button.setChecked(False)  # the outlines can be hidden
    assert viewer.region_count() == 0
    viewer.regions_button.setChecked(True)
    assert viewer.region_count() > 0
    viewer.set_regions("another-document", viewer._regions)  # outlines belong to one document only
    assert viewer.region_count() == 0


def test_review_dialog_shows_the_original_cell(window, s2_context, write_report, qapp):
    from gearinspect.ui.dialogs import ReviewDialog

    _ctx, service = s2_context
    run = service.analyze_pdf(write_report("nok", "en")).run
    window.refresh_runs()
    window.open_run(str(run.id))
    qapp.processEvents()
    h = window.history
    o = next(o for o in h._snapshot["observations"] if o["evidence"] and o["evidence"][0].get("bbox"))
    crop = h.evidence_crop(o)
    assert crop is not None and crop.width() > 0 and crop.height() > 0
    dialog = ReviewDialog(Translator("tr"), "correct", "x", h, cell_image=crop)
    assert dialog.cell_image is not None and not dialog.cell_image.pixmap().isNull()
    assert ReviewDialog(Translator("tr"), "correct", "x", h).cell_image is None


@pytest.mark.skipif(not _REAL.status().available, reason="Tesseract is not installed")
def test_manual_entry_of_an_unread_cell_keeps_source_and_history(tmp_path):
    import p65_synthetic as ps  # tests/ is on sys.path

    if ps.mono_font() is None:
        pytest.skip("no monospaced font")
    from gearinspect.app.config import DataPaths
    from gearinspect.app.corrections import correct_value
    from gearinspect.app.services import AnalysisService, create_context

    ctx = create_context(DataPaths(tmp_path / "data"))
    try:
        service = AnalysisService(ctx.repository, ctx.paths, ocr=_REAL)
        path = tmp_path / "sheet.pdf"
        path.write_bytes(ps.sheet_pdf(ps.Sheet(smudge=("PROFILE", 1, 2)), ps.mono_font()))
        run = service.analyze_pdf(path, brand="KLINGELNBERG").run
        before = reading_summary.summarise(service.run_snapshot(run.id))
        unread = next(o for o in run.observations if o.raw_value is None)
        new_run, correction = correct_value(ctx.repository, run.id, unread.id, raw_value="-10.2", raw_unit="µm",
                                            decimal_separator=".", author="Test user", reason="read from the cell image")
        after = reading_summary.summarise(service.run_snapshot(new_run.id))
        assert after.read == before.read + 1 and after.human == before.human + 1 and after.expected == 40
        entered = next(o for o in new_run.observations if o.raw_value == "-10.2" and o.verification_state.value == "HUMAN_VERIFIED")
        assert entered.evidence == unread.evidence  # the place on the original page stays the source
        assert correction.author == "Test user" and correction.reason
        old = service.run_snapshot(run.id)  # the earlier analysis is kept unchanged
        assert any(o["id"] == str(unread.id) and o["value"] is None for o in old["observations"])
    finally:
        ctx.engine.dispose()
