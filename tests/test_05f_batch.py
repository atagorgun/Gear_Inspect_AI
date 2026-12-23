"""05F: batch import queue - folders, store-only and store-and-read, dedup, cancel, retry (SYNTHETIC only)."""

import os
import shutil
from dataclasses import replace
from pathlib import Path

import pytest
from sqlalchemy import func, select

from gearinspect.app import batch
from gearinspect.app.batch import BatchControl, BatchMode, DocumentKind, ItemStatus, Queue, QueueItem
from gearinspect.app.pipeline import JobOutcome, JobStatus
from gearinspect.persistence.schema import analysis_runs, documents, drawing_readings
from test_04c_drawing_reader import drawing_pdf

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DRAWING = EXAMPLES / "drawings" / "SYNTHETIC_UNVERIFIED_EN_DRAWING.pdf"
SCANNED = EXAMPLES / "scanned" / "SYNTHETIC_SCANNED_OK_EN.pdf"


def _count(service, table):
    with service.repository.engine.connect() as conn:
        return conn.execute(select(func.count()).select_from(table)).scalar_one()


@pytest.fixture
def files(tmp_path, write_report):
    folder = tmp_path / "in"
    (folder / "sub").mkdir(parents=True)
    report = write_report("nok", "en")
    shutil.copy(report, folder / "a_report.pdf")
    shutil.copy(DRAWING, folder / "sub" / "b_drawing.pdf")
    (folder / "notes.txt").write_text("not a pdf")
    (folder / "c_gear.PDF").write_bytes(drawing_pdf())
    return folder


def test_collect_pdfs_walks_folders_skips_other_files_and_duplicates(files):
    pdfs, skipped = batch.collect_pdfs([files, files / "a_report.pdf", files / "notes.txt"])
    assert [p.name for p in pdfs] == ["a_report.pdf", "c_gear.PDF", "b_drawing.pdf"]
    assert [p.name for p in skipped] == ["notes.txt"]
    queue = Queue()
    assert queue.add([files]) == (3, [])
    assert queue.add([files / "a_report.pdf"])[0] == 0  # already listed
    assert queue.pending() == 3


def test_classification_from_the_text_layer_only(files, tmp_path):
    assert batch.classify_file(files / "a_report.pdf").kind is DocumentKind.REPORT
    drawing = batch.classify_file(files / "sub" / "b_drawing.pdf")
    assert drawing.kind is DocumentKind.DRAWING and drawing.synthetic
    assert batch.classify_file(files / "c_gear.PDF").kind is DocumentKind.DRAWING  # gear table + drawing features
    plain = tmp_path / "table_only.pdf"
    plain.write_bytes(drawing_pdf(indicators=False))  # a gear table alone is not a drawing
    assert batch.classify_file(plain).kind is DocumentKind.UNKNOWN
    assert batch.classify_file(SCANNED).kind is DocumentKind.NO_TEXT_LAYER
    bad = tmp_path / "bad.pdf"
    bad.write_text("no pdf")
    assert batch.classify_file(bad) is None


def test_store_only_keeps_originals_creates_no_analysis_and_reuses_T11(s2_context, files):
    ctx, service = s2_context
    items = [QueueItem(p) for p in batch.collect_pdfs([files])[0]]
    result = batch.run_queue(items, BatchMode.STORE_ONLY, service, BatchControl())
    assert [i.status for i in result] == [ItemStatus.STORED] * 3
    assert [i.kind for i in result] == [DocumentKind.REPORT, DocumentKind.DRAWING, DocumentKind.DRAWING]
    assert _count(service, analysis_runs) == 0 and _count(service, drawing_readings) == 0
    assert _count(service, documents) == 3
    for i in result:
        doc = service.repository.get_document(i.document_id)
        assert (ctx.paths.root / doc["stored_path"]).read_bytes() == i.path.read_bytes()
    report_doc = service.repository.get_document(result[0].document_id)
    assert report_doc["layout"] == "GI-SYNTH-1" and report_doc["source_kind"] == "SYNTHETIC"
    again = batch.run_queue([QueueItem(files / "a_report.pdf")], BatchMode.STORE_ONLY, service, BatchControl())
    assert again[0].status is ItemStatus.STORED and again[0].reused_document
    assert again[0].document_id == result[0].document_id and _count(service, documents) == 3


def test_store_and_read_analyses_reports_and_reads_drawings(s2_context, files, tmp_path):
    ctx, service = s2_context
    copy = tmp_path / "same_content_other_name.pdf"
    shutil.copy(files / "a_report.pdf", copy)
    items = [QueueItem(p) for p in batch.collect_pdfs([files, copy, SCANNED])[0]]
    updates = []
    result = batch.run_queue(items, BatchMode.STORE_AND_READ, service, BatchControl(),
                             lambda i, it: updates.append((i, it.status, it.stage)))
    by_name = {i.path.name: i for i in result}
    report = by_name["a_report.pdf"]
    assert report.status is ItemStatus.DONE and report.run_id and report.program_verdict
    assert by_name["b_drawing.pdf"].status is ItemStatus.DONE and by_name["b_drawing.pdf"].run_id is None
    # T11: same content again -> a new analysis that reuses the stored original
    dup = by_name["same_content_other_name.pdf"]
    assert dup.status is ItemStatus.DONE and dup.reused_document and dup.run_id != report.run_id
    assert dup.document_id == report.document_id
    # no OCR in this context: the image-only file fails with a clear code; the queue went on
    assert by_name[SCANNED.name].status is ItemStatus.FAILED and by_name[SCANNED.name].code == "OCR_UNAVAILABLE"
    assert _count(service, analysis_runs) == 2
    drawings = {r.original_name for r in service.list_drawings()}
    assert {"b_drawing.pdf"} <= drawings
    # progress came from real stages, in order: RUNNING before the final status of each file
    assert any(stage for _i, _s, stage in updates)
    first_updates = [s for i, s, _st in updates if i == 0]
    assert first_updates[0] is ItemStatus.RUNNING and first_updates[-1] is ItemStatus.DONE


def test_cancel_stops_the_running_file_without_a_result_and_skips_the_rest_T31(s2_context, files):
    ctx, service = s2_context
    items = [QueueItem(p) for p in batch.collect_pdfs([files])[0]]
    control = BatchControl()

    def on_update(index, it):
        if index == 0 and it.status is ItemStatus.RUNNING:
            control.cancel()

    result = batch.run_queue(items, BatchMode.STORE_AND_READ, service, control, on_update)
    assert result[0].status is ItemStatus.CANCELED and result[0].code == "CANCELED"
    assert [(i.status, i.code) for i in result[1:]] == [(ItemStatus.CANCELED, "NOT_STARTED")] * 2
    assert _count(service, analysis_runs) == 0  # nothing partial, let alone OK
    retried = batch.retry(result)
    assert all(i.status is ItemStatus.QUEUED for i in retried)
    done = batch.run_queue(retried, BatchMode.STORE_AND_READ, service, BatchControl())
    assert all(i.status is ItemStatus.DONE for i in done)


def test_cancel_before_start_and_store_only_cancel(s2_context, files):
    ctx, service = s2_context
    control = BatchControl()
    control.cancel()
    result = batch.run_queue([QueueItem(files / "a_report.pdf")], BatchMode.STORE_ONLY, service, control)
    assert result[0].status is ItemStatus.CANCELED and _count(service, documents) == 0


def test_one_broken_file_never_stops_the_queue(s2_context, files):
    ctx, service = s2_context

    class Flaky:
        def __init__(self):
            self.calls = 0

        def analyze_pdf(self, path, cancel=None, progress=None):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("synthetic failure")
            return JobOutcome(JobStatus.FAILED, "UNKNOWN_LAYOUT")

        def read_drawing(self, path, cancel=None, progress=None):
            return service.read_drawing(path, cancel=cancel, progress=progress)

    items = [QueueItem(files / "a_report.pdf"), QueueItem(files / "sub" / "b_drawing.pdf"),
             QueueItem(files / "a_report.pdf")]
    result = batch.run_queue(items, BatchMode.STORE_AND_READ, Flaky(), BatchControl())
    assert [(i.status, i.code) for i in result] == [(ItemStatus.FAILED, "INTERNAL_ERROR"), (ItemStatus.DONE, None),
                                                   (ItemStatus.FAILED, "UNKNOWN_LAYOUT")]
    assert batch.counts(result)["FAILED"] == 2
    q = Queue(result)
    q.clear_finished()
    assert q.items == []
    assert batch.retry([replace(result[1])])[0].status is ItemStatus.DONE  # finished files keep their result


# -- UI ------------------------------------------------------------------------------------------------------


@pytest.fixture
def qapp():
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    if not os.environ.get("QT_QPA_PLATFORM"):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_queue_on_new_analysis_runs_in_background_and_refreshes_analyses(s2_context, files, qapp):
    from gearinspect.localization import Translator
    from gearinspect.ui import main_window as mw

    ctx, service = s2_context
    w = mw.MainWindow(Translator("tr"), service, data_dir=str(ctx.paths.root), schema_version="x")
    w.new_analysis.brand.set_brand("KLINGELNBERG")  # 04D-1: brand chosen first
    try:
        page = w.new_analysis
        assert page.add_to_queue([files]) == 3
        panel = page.batch
        assert panel.table.rowCount() == 3 and panel.start_button.isEnabled()
        assert "3 dosya" in panel.count_label.text()
        job = panel.start()
        assert job is not None and panel.running
        assert not page.start.isEnabled() and not panel.add_files.isEnabled()
        assert w.header.job.property("running") == "true"
        panel.wait()
        for _ in range(50):
            qapp.processEvents()
            if not panel.running:
                break
        assert not panel.running
        assert [i.status for i in panel.items] == [ItemStatus.DONE] * 3
        assert panel.table.item(0, 2).text() == "bitti"
        assert "Program kararı" in panel.table.item(0, 3).text()
        assert w.header.job.text() == "Çalışan iş yok"
        w.history.reload()
        assert len(w.history.filtered_rows) == 1
        panel.clear_finished()
        assert panel.table.rowCount() == 0
        # store-only mode from the UI
        panel.set_mode(BatchMode.STORE_ONLY)
        assert "değer okunmaz" in panel.mode_note.text()
        page.add_to_queue([files / "a_report.pdf"])
        panel.start()
        panel.wait()
        for _ in range(50):
            qapp.processEvents()
            if not panel.running:
                break
        assert panel.items[0].status is ItemStatus.STORED and "okunmadı" in panel.table.item(0, 3).text()
    finally:
        w.close()
