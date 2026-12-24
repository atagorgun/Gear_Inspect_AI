"""Task 04D-1: device brand selection and the four-brand Reference Data Archive.

Synthetic data only. Höfler and Wenzel have no reader (no real sample seen): they must never read a
report. A brand only routes to its own readers; a report in another brand's layout is refused.
"""

from __future__ import annotations

import json

import pytest

from gearinspect.app import pipeline
from gearinspect.app.pipeline import JobStatus
from gearinspect.app.reference import ItemFilter
from gearinspect.localization import Translator
from gearinspect.parsers import devices
from gearinspect.parsers.base import ProbeResult, UnsupportedCode
from gearinspect.parsers.devices import DeviceBrand, ReaderState
from gearinspect.parsers.registry import Detection, detect

from test_04b_gleason_gama import one_report


# -- brand registry ----------------------------------------------------------------------------------
def test_four_brands_with_honest_reader_states():
    assert [devices.profile(b).display_name for b in devices.BRANDS] == ["Klingelnberg", "Gleason", "Höfler",
                                                                       "Wenzel"]
    for b in (DeviceBrand.KLINGELNBERG, DeviceBrand.GLEASON):
        p = devices.profile(b)
        assert p.reader_state is ReaderState.CANDIDATE and p.has_reader and p.reader_versions and p.templates
    for b in (DeviceBrand.HOEFLER, DeviceBrand.WENZEL):
        p = devices.profile(b)
        # no invented layout: no reader, no template, no vendor name
        assert p.reader_state is ReaderState.NONE and not p.has_reader
        assert p.factories == () and p.templates == () and p.vendor_names == ()


def test_brand_ids_are_strict():
    assert devices.parse_brand("GLEASON") is DeviceBrand.GLEASON
    assert devices.parse_brand(None) is None and devices.parse_brand("") is None
    assert devices.parse_brand("gleason") is None and devices.parse_brand("Klingelnberg P40") is None
    with pytest.raises(ValueError):
        devices.profile("ACME")


def test_brand_routes_only_to_its_own_readers():
    gama = one_report()
    assert detect(gama).probe.vendor == "Gleason"  # automatic detection (tools, older callers)
    assert detect(gama, devices.adapters_for(DeviceBrand.GLEASON)).probe.vendor == "Gleason"
    routed = detect(gama, devices.adapters_for(DeviceBrand.KLINGELNBERG))
    assert routed.adapter is None and routed.unsupported is UnsupportedCode.UNKNOWN_LAYOUT
    assert devices.brand_of_vendor("Gleason") is DeviceBrand.GLEASON
    assert devices.brand_of_vendor("Klingelnberg") is DeviceBrand.KLINGELNBERG
    assert devices.brand_of_vendor(None) is None and devices.brand_of_vendor("Höfler") is None


# -- analysis --------------------------------------------------------------------------------------------
@pytest.mark.parametrize("brand", ["HOEFLER", "WENZEL"])
def test_brand_without_reader_reads_and_stores_nothing(s2_context, write_report, brand):
    _ctx, service = s2_context
    out = service.analyze_pdf(write_report("ok"), brand=brand)
    assert out.status is JobStatus.FAILED and out.code == devices.BRAND_NO_READER
    assert out.run is None and out.document_id is None
    assert service.repository.list_runs() == []


def test_unknown_brand_is_refused(s2_context, write_report):
    _ctx, service = s2_context
    out = service.analyze_pdf(write_report("ok"), brand="ACME")
    assert out.status is JobStatus.FAILED and out.code == devices.BRAND_UNKNOWN


def test_selected_brand_is_recorded_with_the_run(s2_context, write_report):
    _ctx, service = s2_context
    out = service.analyze_pdf(write_report("nok"), brand=DeviceBrand.GLEASON)
    assert out.status is JobStatus.DONE
    assert out.run.report_info.selected_brand == "GLEASON"
    assert out.run.report_info.vendor is None  # what the reader recognised stays separate (synthetic format)
    stored = service.repository.get_run_snapshot(out.run.id)
    assert stored["report_info"]["selected_brand"] == "GLEASON"


def test_without_brand_the_stored_shape_is_unchanged(s2_context, write_report):
    _ctx, service = s2_context
    out = service.analyze_pdf(write_report("ok"))
    assert out.status is JobStatus.DONE and out.run.report_info.selected_brand is None
    assert "selected_brand" not in json.dumps(service.repository.get_run_snapshot(out.run.id))


def test_report_in_another_brands_layout_is_refused(s2_context, write_report, monkeypatch):
    _ctx, service = s2_context
    real_detect = pipeline.detect

    every_reader = {a.adapter_id for a in devices.all_adapters()}

    def fake_detect(pdf, adapters=None):  # the report "looks like" a Gleason layout to the readers of all brands
        if adapters is None or {a.adapter_id for a in adapters} == every_reader:
            return Detection(object(), ProbeResult(True, layout="GLN-X", vendor="Gleason"), None, False)
        return Detection(None, None, UnsupportedCode.UNKNOWN_LAYOUT, False)

    monkeypatch.setattr(pipeline, "detect", fake_detect)
    out = service.analyze_pdf(write_report("ok"), brand="KLINGELNBERG")
    assert out.status is JobStatus.FAILED and out.code == devices.BRAND_MISMATCH and out.run is None
    monkeypatch.setattr(pipeline, "detect", real_detect)
    assert service.repository.list_runs() == []


def test_batch_passes_the_brand(s2_context, write_report):
    from gearinspect.app.batch import BatchControl, BatchMode, ItemStatus, QueueItem, run_queue

    _ctx, service = s2_context
    items = [QueueItem(write_report("ok")), QueueItem(write_report("nok"))]
    done = run_queue(items, BatchMode.STORE_AND_READ, service, BatchControl(), brand="KLINGELNBERG")
    assert [i.status for i in done] == [ItemStatus.DONE, ItemStatus.DONE]
    runs = [service.repository.get_run_snapshot(i.run_id) for i in done]
    assert {r["report_info"]["selected_brand"] for r in runs} == {"KLINGELNBERG"}
    refused = run_queue([QueueItem(write_report("ok"))], BatchMode.STORE_AND_READ, service, BatchControl(),
                        brand="WENZEL")
    assert refused[0].status is ItemStatus.FAILED and refused[0].code == devices.BRAND_NO_READER


# -- reference archive -----------------------------------------------------------------------------------
def test_archive_accepts_all_four_brands(s2_context, write_report):
    from gearinspect.app.batch import BatchControl, BatchMode, QueueItem, run_queue

    _ctx, service = s2_context
    archive = service.reference
    files = [write_report(n, lang) for n, lang in (("ok", "en"), ("nok", "en"), ("missing", "en"),
                                                     ("disagreement", "en"), ("ok", "tr"))]
    stored = run_queue([QueueItem(f) for f in files], BatchMode.STORE_ONLY, service, BatchControl())
    ids = []
    for it, brand in zip(stored, ["KLINGELNBERG", "GLEASON", "HOEFLER", "WENZEL", None], strict=True):
        item_id, existed = archive.register(it.document_id, author="tester", brand=brand)
        assert not existed
        ids.append(item_id)
    assert [archive.item(i).meta.get("vendor") for i in ids] == ["KLINGELNBERG", "GLEASON", "HOEFLER", "WENZEL",
                                                                  None]
    assert [i.id for i in archive.items(ItemFilter(vendor="HOEFLER"))] == [ids[2]]
    assert [i.id for i in archive.items(ItemFilter(vendor=""))] == [ids[4]]
    # registering again never overwrites the metadata of an existing entry
    assert archive.register(stored[0].document_id, author="tester", brand="WENZEL") == (ids[0], True)
    assert archive.item(ids[0]).meta["vendor"] == "KLINGELNBERG"
    # a Höfler entry is kept but nothing is read from it
    assert archive.reader_values(archive.item(ids[2]))[0] is None


def test_archive_refuses_an_unknown_brand_id(s2_context, write_report):
    from gearinspect.app.batch import BatchControl, BatchMode, QueueItem, run_queue
    from gearinspect.domain.reference import ReferenceRecordError

    _ctx, service = s2_context
    stored = run_queue([QueueItem(write_report("ok"))], BatchMode.STORE_ONLY, service, BatchControl())
    with pytest.raises(ReferenceRecordError) as exc:
        service.reference.register(stored[0].document_id, author="tester", brand="ACME")
    assert exc.value.code == "BRAND_UNKNOWN"
    assert service.reference.items() == []


# -- user interface --------------------------------------------------------------------------------------
@pytest.fixture()
def qapp():
    from PySide6 import QtWidgets

    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture()
def window(qapp, s2_context):
    from gearinspect.ui.main_window import MainWindow

    ctx, service = s2_context
    w = MainWindow(Translator("tr"), service, data_dir=str(ctx.paths.root), schema_version="x")
    yield w
    w.new_analysis.wait_for_job()
    w.close()


def test_new_analysis_needs_a_brand_with_a_reader(window, write_report):
    page = window.new_analysis
    page.set_file(write_report("ok", "tr"))
    assert page.brand.brand() is None and not page.start.isEnabled()  # no default brand
    assert page.brand.combo.currentText() == "Marka seçin…"
    page.start_analysis(write_report("ok", "tr"))
    assert not page.running  # never started without a brand
    page.brand.set_brand("HOEFLER")
    assert not page.start.isEnabled() and "henüz okuyucu yok" in page.brand.status.text()
    assert page.brand.combo.currentText() == "Höfler (henüz okuyucu yok)"
    page.start_analysis(write_report("ok", "tr"))
    assert not page.running
    page.brand.set_brand("GLEASON")
    assert page.start.isEnabled() and "aday sürüm" in page.brand.status.text()
    assert page.batch.brand.brand() is DeviceBrand.GLEASON  # one choice for both tabs
    page.start_analysis(write_report("ok", "tr"))
    page.wait_for_job(30000)
    from PySide6.QtWidgets import QApplication

    QApplication.processEvents()
    assert page._outcome.status is JobStatus.DONE
    assert page._outcome.run.report_info.selected_brand == "GLEASON"


def test_batch_start_needs_a_brand_only_when_reading(window, write_report):
    from gearinspect.app.batch import BatchMode

    batch = window.new_analysis.batch
    batch.brand.set_brand(None)
    batch.add_paths([write_report("ok")])
    assert batch.mode.currentData() == BatchMode.STORE_AND_READ.value and not batch.start_button.isEnabled()
    assert batch.start() is None
    batch.set_mode(BatchMode.STORE_ONLY)
    assert batch.start_button.isEnabled()  # storing reads nothing: the brand is a label only
    assert batch.brand.combo.currentText() == "Belirtilmedi"


def test_reference_page_shows_brand_choice_filter_and_column(window, write_report):
    from gearinspect.app.batch import BatchControl, BatchMode, QueueItem, run_queue

    service = window.new_analysis._service
    stored = run_queue([QueueItem(write_report("ok")), QueueItem(write_report("nok"))], BatchMode.STORE_ONLY,
                       service, BatchControl())
    a, _ = service.reference.register(stored[0].document_id, author="tester", brand="WENZEL")
    b, _ = service.reference.register(stored[1].document_id, author="tester")
    service.reference.records.set_meta(b, {"vendor": "Klingelnberg P40"}, author="tester")  # an earlier entry
    page = window.reference
    page.refresh()
    tr = Translator("tr")
    headers = [page.table.horizontalHeaderItem(c).text() for c in range(page.table.columnCount())]
    assert tr.t("reference.col.brand") in headers
    col = headers.index(tr.t("reference.col.brand"))
    shown = {page.table.item(r, col).text() for r in range(page.table.rowCount())}
    assert shown == {"Wenzel", "Klingelnberg P40"}
    page.brand_filter.setCurrentIndex(page.brand_filter.findData("WENZEL"))
    assert page.table.rowCount() == 1
    page.brand_filter.setCurrentIndex(0)
    # an older free-text value stays selectable and is not lost when other metadata is saved
    page._selected = b
    page._fill_vendor("Klingelnberg P40")
    assert page.vendor.currentText() == "Önceki kayıt: Klingelnberg P40"
    assert page.vendor.findData("HOEFLER") > 0 and page.vendor.findData("WENZEL") > 0


def test_selected_brand_in_excel_summary(s2_context, write_report):
    from gearinspect.reporting.excel import DocumentRef, build_workbook

    _ctx, service = s2_context
    chosen = service.analyze_pdf(write_report("ok"), brand="KLINGELNBERG").run
    plain = service.analyze_pdf(write_report("nok")).run
    tr = Translator("tr")

    def rows(run):
        ws = build_workbook(run, tr, document=DocumentRef(None, None, None), corrections=[]).worksheets[0]
        return {ws.cell(r, 1).value: ws.cell(r, 2).value for r in range(1, ws.max_row + 1)}

    assert rows(chosen)[tr.t("xlsx.selected_brand")] == "Klingelnberg"
    assert tr.t("xlsx.selected_brand") not in rows(plain)  # older analyses keep their export shape
