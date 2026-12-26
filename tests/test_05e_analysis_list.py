"""05E: Analyses list - filters, search, sort, paging, three verdict cards, labels and archive (SYNTHETIC only)."""

import os
import time
from uuid import uuid4

import pytest
from conftest import sign_in_as
from sqlalchemy import select

from gearinspect.app import analysis_list
from gearinspect.app.analysis_list import (
    PART_UNLINKED,
    ArchivedFilter,
    DataFilter,
    DrawingFilter,
    RunFilter,
    RunRow,
)
from gearinspect.domain.parts import ObjectType
from gearinspect.persistence.parts_repository import PartRecordError
from gearinspect.persistence.schema import analysis_runs


@pytest.fixture
def populated(s2_context, write_report):
    """Three SYNTHETIC analyses: one with a correction (chain of two runs) and one other."""
    ctx, service = s2_context
    first = service.analyze_pdf(write_report("nok", "tr")).run
    corrected = service.correct_value(str(first.id), first.observations[0].id, raw_value="9,6", raw_unit="µm",
                                      decimal_separator=",", author="Synthetic Tester", reason="re-read")
    other = service.analyze_pdf(write_report("missing", "en")).run
    return ctx, service, first, corrected, other


def _ids(rows):
    return {r.id for r in rows}


def _snapshots(service):
    with service.repository.engine.connect() as conn:
        return dict(conn.execute(select(analysis_runs.c.id, analysis_runs.c.snapshot_json)).all())


# -- index and filters ----------------------------------------------------------------------------------------


def test_index_lists_every_run_with_chain_and_document(populated):
    ctx, service, first, corrected, other = populated
    rows = service.analysis_index()
    assert _ids(rows) == {str(first.id), str(corrected.id), str(other.id)}
    by_id = {r.id: r for r in rows}
    assert by_id[str(first.id)].root_id == by_id[str(corrected.id)].root_id == str(first.id)
    assert not by_id[str(first.id)].is_latest and by_id[str(corrected.id)].is_latest
    assert by_id[str(other.id)].is_latest
    assert all(r.file_name and r.file_name.endswith(".pdf") for r in rows)
    assert all(r.is_synthetic and not r.has_drawing and r.part_id is None and not r.archived for r in rows)
    # verdicts are shown exactly as stored
    stored = {r.id: r for r in service.recent_runs()}
    for r in rows:
        s = stored[r.id]
        assert (r.program_verdict, r.device_verdict, r.human_disposition, r.result_count) == \
            (s.program_verdict, s.device_verdict, s.human_disposition, s.result_count)
    assert service.analysis_index([str(other.id)])[0].id == str(other.id)


def test_filters_by_verdict_part_data_drawing_date_and_latest(populated):
    ctx, service, first, corrected, other = populated
    rows = service.analysis_index()
    f = analysis_list.filter_rows
    assert _ids(f(rows, RunFilter())) == _ids(rows)
    assert _ids(f(rows, RunFilter(latest_only=True))) == {str(corrected.id), str(other.id)}
    verdict = first.scoped_verdict.verdict.value
    assert str(first.id) in _ids(f(rows, RunFilter(program=frozenset({verdict}))))
    assert not f(rows, RunFilter(program=frozenset({"NO_SUCH"})))
    assert _ids(f(rows, RunFilter(device=frozenset({first.device_verdict.value})))) >= {str(first.id)}
    assert _ids(f(rows, RunFilter(human=frozenset({"PENDING"})))) == _ids(rows)
    assert not f(rows, RunFilter(data=DataFilter.REAL))
    assert _ids(f(rows, RunFilter(data=DataFilter.SYNTHETIC))) == _ids(rows)
    assert not f(rows, RunFilter(drawing=DrawingFilter.WITH))
    assert _ids(f(rows, RunFilter(drawing=DrawingFilter.WITHOUT))) == _ids(rows)
    day = rows[0].created_at[:10]
    assert _ids(f(rows, RunFilter(date_from=day, date_to=day))) == _ids(rows)
    assert not f(rows, RunFilter(date_to="2000-01-01"))
    assert not f(rows, RunFilter(date_from="9999-01-01"))
    # part link: unlinked by default; a link applies to the whole correction chain
    part = service.parts.create_part("SYN-05E-1", created_by="Synthetic Tester")
    service.parts.link_run(str(first.id), part.id, author="Synthetic Tester")
    rows = service.analysis_index()
    assert _ids(f(rows, RunFilter(part=part.id))) == {str(first.id), str(corrected.id)}
    assert _ids(f(rows, RunFilter(part=PART_UNLINKED))) == {str(other.id)}
    # search: words must all match (file name, part code, run id)
    assert _ids(f(rows, RunFilter(text="syn-05e"))) == {str(first.id), str(corrected.id)}
    assert _ids(f(rows, RunFilter(text=str(other.id)[:8]))) == {str(other.id)}
    assert not f(rows, RunFilter(text="syn-05e nothing-like-this"))
    assert RunFilter(text="x", latest_only=True).cleared() == RunFilter(text="x")


def test_vendor_filter_uses_the_recognised_vendor(populated):
    ctx, service, *_ = populated
    rows = service.analysis_index()
    vendors = {r.vendor for r in rows}
    for vendor in vendors - {None}:
        assert all(r.vendor == vendor for r in analysis_list.filter_rows(rows, RunFilter(vendor=vendor)))
    unknown = analysis_list.filter_rows(rows, RunFilter(vendor=analysis_list.VENDOR_UNKNOWN))
    assert all(not r.vendor for r in unknown)


def test_sort_and_paging():
    def row(i):
        return RunRow(id=f"r{i:05d}", root_id=f"r{i:05d}", is_latest=True, created_at=f"2026-01-01T00:{i % 60:02d}:{i:05d}",
                      program_verdict=("OK", "NOK", "REVIEW_REQUIRED")[i % 3], device_verdict="UNKNOWN",
                      human_disposition="PENDING", drawing_verdict=None, requirement_scope="REPORT_LIMITS",
                      policy_id="p", is_synthetic=bool(i % 2), result_count=i % 7, file_name=f"f{i}.pdf",
                      vendor=None, has_drawing=False, part_id=None, part_code=None, revision=None, labels=(),
                      archived=False, search_text=f"f{i}.pdf")

    rows = [row(i) for i in range(450)]
    newest = analysis_list.sort_rows(rows)
    assert [r.created_at for r in newest] == sorted((r.created_at for r in rows), reverse=True)
    by_rows = analysis_list.sort_rows(rows, "rows", descending=False)
    assert [r.result_count for r in by_rows] == sorted(r.result_count for r in rows)
    by_program = analysis_list.sort_rows(rows, "program", descending=False)
    assert [r.program_verdict for r in by_program] == sorted(r.program_verdict for r in rows)
    with pytest.raises(ValueError):
        analysis_list.sort_rows(rows, "verdict_sum")
    assert analysis_list.page_count(450) == 3 and analysis_list.page_count(0) == 1
    assert len(analysis_list.page(newest, 2)) == 50
    assert analysis_list.page(newest, 99) == analysis_list.page(newest, 2)
    assert sum(len(analysis_list.page(newest, i)) for i in range(3)) == 450


# -- archive and labels ---------------------------------------------------------------------------------------


def test_archive_hides_the_whole_chain_is_logged_and_restorable_T47(populated):
    ctx, service, first, corrected, other = populated
    before = _snapshots(service)
    with pytest.raises(PartRecordError) as exc:
        service.set_run_archived(str(corrected.id), archived=True, author="Synthetic Tester", reason=" ")
    assert exc.value.code == "REASON_REQUIRED"
    with pytest.raises(PartRecordError) as exc:
        service.set_run_archived(str(corrected.id), archived=True, author="", reason="duplicate")
    assert exc.value.code == "AUTHOR_REQUIRED"
    service.set_run_archived(str(corrected.id), archived=True, author="Synthetic Tester", reason="duplicate upload")
    rows = service.analysis_index()
    visible = analysis_list.filter_rows(rows, RunFilter())
    assert _ids(visible) == {str(other.id)}
    only = analysis_list.filter_rows(rows, RunFilter(archived=ArchivedFilter.ONLY))
    assert _ids(only) == {str(first.id), str(corrected.id)}
    assert len(analysis_list.filter_rows(rows, RunFilter(archived=ArchivedFilter.SHOW))) == 3
    with pytest.raises(PartRecordError) as exc:
        service.set_run_archived(str(first.id), archived=True, author="Synthetic Tester", reason="again")
    assert exc.value.code == "ALREADY_ARCHIVED"
    service.set_run_archived(str(first.id), archived=False, author="Synthetic Tester", reason="needed again")
    assert len(analysis_list.filter_rows(service.analysis_index(), RunFilter())) == 3
    with pytest.raises(PartRecordError):
        service.set_run_archived(str(first.id), archived=False, author="Synthetic Tester", reason="x")
    records = [e for e in service.run_record_history(str(corrected.id)) if e["kind"] == "ARCHIVE"]
    assert [(e["action"], e["reason"]) for e in records] == [("ARCHIVE", "duplicate upload"),
                                                             ("RESTORE", "needed again")]
    # nothing deleted or changed: every run and its snapshot are identical
    assert _snapshots(service) == before
    with pytest.raises(PartRecordError):
        service.set_run_archived(str(uuid4()), archived=True, author="Synthetic Tester", reason="x")


def test_labels_apply_to_the_chain_are_logged_and_never_touch_verdicts(populated):
    ctx, service, first, corrected, other = populated
    before = _snapshots(service)
    added, removed = service.set_run_labels(str(first.id), ["Line 2", "  needs   check "], author="Synthetic Tester")
    assert added == ["Line 2", "needs check"] and removed == []
    assert service.run_labels(str(corrected.id)) == ["Line 2", "needs check"]
    rows = service.analysis_index()
    tagged = analysis_list.filter_rows(rows, RunFilter(labels=frozenset({"Line 2"})))
    assert _ids(tagged) == {str(first.id), str(corrected.id)}
    assert _ids(analysis_list.filter_rows(rows, RunFilter(text="needs check"))) == _ids(tagged)
    # same label typed with other case is the same label; removing one is recorded
    added, removed = service.set_run_labels(str(corrected.id), ["line 2"], author="Synthetic Tester")
    assert added == [] and removed == ["needs check"]
    assert service.label_names() == ["Line 2", "needs check"]
    service.set_run_labels(str(other.id), ["Line 2"], author="Synthetic Tester")
    assert len(analysis_list.filter_rows(service.analysis_index(), RunFilter(labels=frozenset({"Line 2"})))) == 3
    events = [(e["action"], e["name"]) for e in service.run_record_history(str(first.id)) if e["kind"] == "LABEL"]
    assert events == [("ADD", "Line 2"), ("ADD", "needs check"), ("REMOVE", "needs check")]
    with pytest.raises(PartRecordError):
        service.set_run_labels(str(first.id), ["x"], author=" ")
    assert _snapshots(service) == before
    assert service.parts.labels_of(ObjectType.RUN, str(first.id)) == ["Line 2"]


def test_record_history_lists_runs_corrections_and_links(populated):
    ctx, service, first, corrected, other = populated
    part = service.parts.create_part("SYN-05E-2", created_by="Synthetic Tester")
    service.parts.link_run(str(corrected.id), part.id, author="Synthetic Tester")
    kinds = [e["kind"] for e in service.run_record_history(str(first.id))]
    assert kinds.count("RUN") == 2 and "CORRECTION" in kinds and "LINK" in kinds
    assert [e["kind"] for e in service.run_record_history(str(other.id))] == ["RUN"]


# -- performance (T45) --------------------------------------------------------------------------------------------


def test_filter_and_sort_of_10000_runs_under_one_second_T45(populated):
    ctx, service, first, *_ = populated
    with service.repository.engine.begin() as conn:
        template = dict(conn.execute(select(analysis_runs).where(analysis_runs.c.id == str(first.id))).mappings().one())
        rows = []
        for i in range(10_000):
            row = dict(template, id=str(uuid4()), parent_run_id=None,
                       created_at=f"2026-{1 + i % 12:02d}-{1 + i % 28:02d}T10:00:{i % 60:02d}+00:00")
            rows.append(row)
        conn.execute(analysis_runs.insert(), rows)
    start = time.perf_counter()
    index = service.analysis_index()
    load = time.perf_counter() - start
    assert len(index) == 10_003
    start = time.perf_counter()
    for f in (RunFilter(), RunFilter(text="report"), RunFilter(date_from="2026-03-01", date_to="2026-05-31"),
              RunFilter(program=frozenset({"NOK"}), latest_only=True)):
        result = analysis_list.sort_rows(analysis_list.filter_rows(index, f), "program")
        analysis_list.page(result, 0)
    elapsed = (time.perf_counter() - start) / 4
    assert elapsed < 1.0, elapsed
    assert load < 10.0, load  # loading happens once per refresh, not per filter


# -- UI ------------------------------------------------------------------------------------------------------------


@pytest.fixture
def qapp():
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    if not os.environ.get("QT_QPA_PLATFORM"):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _page(service, language="tr"):
    from gearinspect.localization import Translator
    from gearinspect.ui.history import HistoryPage

    page = HistoryPage(Translator(language), service)
    page.retranslate()
    page.reload()
    return page


def test_page_lists_filters_and_pages(populated, qapp):
    from gearinspect.ui.history import RUN_COLUMNS

    ctx, service, first, corrected, other = populated
    page = _page(service)
    assert page.runs_table.rowCount() == 3
    assert "3" in page.count_label.text() and page.page_label.text() == "Sayfa 1/1"
    assert not page.filter_panel.isVisibleTo(page)
    page.filter_toggle.setChecked(True)
    assert page.filter_panel.isVisibleTo(page)
    page.set_filter(RunFilter(latest_only=True))
    assert page.runs_table.rowCount() == 2
    page.filter_panel.clear()
    assert page.runs_table.rowCount() == 3
    page.search.setText(str(other.id)[:8])
    assert page.runs_table.rowCount() == 1
    page.search.clear()
    file_col = RUN_COLUMNS.index("history.col.file")
    page.sort_by("file", descending=False)
    names = [page.runs_table.item(i, file_col).text() for i in range(3)]
    assert names == sorted(names, key=str.casefold)
    page.sort_by("file")  # same column again: order flips
    assert [page.runs_table.item(i, file_col).text() for i in range(3)] == names[::-1]
    page.select_run(str(other.id))
    selected = page.runs_table.selectionModel().selectedRows()
    assert len(selected) == 1


def test_three_separate_verdict_cards(populated, qapp):
    ctx, service, first, corrected, other = populated
    page = _page(service, "en")
    page.select_run(str(first.id))
    snap = service.run_snapshot(str(first.id))
    assert page.cards["device"].value.text() == {"OK": "OK", "NOK": "NOK", "UNKNOWN": "UNKNOWN"}[snap["device_verdict"]]
    assert page.cards["program"].title.text() == "Program · report limits"  # 04E: layers shown apart
    assert page.cards["drawing"].title.text() == "Program · drawing"
    assert page.cards["human"].value.text() == "PENDING"
    assert "never records one by itself" in page.cards["human"].note.text()
    assert page.cards["device"].value.property("tone") in ("ok", "danger", "muted")
    assert "Report limits" in page.cards["program"].note.text()
    assert page.labels_button.isEnabled() and page.archive_button.isEnabled()
    assert [page.tabs.tabText(i) for i in range(page.tabs.count())] == [  # P5 tab structure
        "Overview", "Measurements", "Drawing", "PDF preview", "Standard check", "History"]
    assert page.records_table.rowCount() >= 3  # two runs of the chain and the correction


def test_page_archive_and_labels_flow(populated, qapp):
    ctx, service, first, corrected, other = populated
    page = _page(service)
    page.select_run(str(corrected.id))
    assert page.set_archived(True, author="Synthetic Tester", reason="") == "REASON_REQUIRED"
    assert page.set_archived(True, author="Synthetic Tester", reason="duplicate") is None
    assert page.runs_table.rowCount() == 1  # the whole chain is hidden
    page.set_filter(RunFilter(archived=ArchivedFilter.ONLY))
    assert page.runs_table.rowCount() == 2
    page.select_run(str(first.id))
    assert page.archive_button.text() == "Arşivden çıkar…"
    assert "arşivde" in page.labels_text.text()
    assert page.set_archived(False, author="Synthetic Tester", reason="needed") is None
    page.filter_panel.clear()
    assert page.runs_table.rowCount() == 3
    assert page.set_labels(["Hat 3"], author="Synthetic Tester") is None
    assert "Hat 3" in page.labels_text.text()
    page.set_filter(RunFilter(labels=frozenset({"Hat 3"})))
    assert page.runs_table.rowCount() == 2
    kinds = {page.records_table.item(i, 1).text() for i in range(page.records_table.rowCount())}
    assert {"Arşiv", "Etiket", "Analiz"} <= kinds


def test_select_run_reveals_a_filtered_out_run(populated, qapp):
    ctx, service, first, corrected, other = populated
    page = _page(service)
    page.set_filter(RunFilter(text=str(other.id)[:8]))
    assert page.runs_table.rowCount() == 1
    page.select_run(str(first.id))  # e.g. "Open analysis" from the parts library
    assert page.runs_table.rowCount() == 3 and page.search.text() == ""
    assert page.cards["program"].value.text() != "—"


# -- archive of parts and drawings (05D/05C gaps closed in 05E) ------------------------------------------------


def test_part_archive_is_logged_and_keeps_links(populated, qapp):
    from gearinspect.localization import Translator
    from gearinspect.ui.parts import PartsPage

    ctx, service, first, corrected, other = populated
    part = service.create_part("SYN-ARC-1", author="Synthetic Tester")
    service.parts.link_run(str(first.id), part.id, author="Synthetic Tester")
    page = PartsPage(Translator("tr"), service)
    page.retranslate()
    sign_in_as("Synthetic Tester")
    page.refresh()
    page.select_part(part.id)
    assert page.set_archived(True, "") == "REASON_REQUIRED"
    assert page.set_archived(True, "old part") is None
    assert page.show_archived.isChecked() and "arşivde" in page.list_table.item(0, 0).text()
    page.show_archived.setChecked(False)
    assert page.list_table.rowCount() == 0
    assert service.set_object_archived is not None
    with pytest.raises(PartRecordError):
        service.set_object_archived(ObjectType.PART, part.id, archived=True, author="X", reason="again")
    # the part and its report link are unchanged
    assert service.part_reports(part.id) and service.parts.get_part(part.id) is not None
    page.show_archived.setChecked(True)
    page.select_part(part.id)
    assert page.set_archived(False, "needed") is None
    page.show_archived.setChecked(False)
    assert page.list_table.rowCount() == 1
    assert [r["action"] for r in service.archive_history(ObjectType.PART, part.id)] == ["ARCHIVE", "RESTORE"]


def test_drawing_archive_is_logged_and_keeps_readings(s2_context, qapp):
    from pathlib import Path

    from gearinspect.localization import Translator
    from gearinspect.ui.drawings import DrawingsPage

    ctx, service = s2_context
    drawing = Path(__file__).resolve().parents[1] / "examples" / "drawings" / "SYNTHETIC_UNVERIFIED_EN_DRAWING.pdf"
    outcome = service.read_drawing(drawing)
    doc_id = str(outcome.document_id)
    readings = len(service.drawing_readings(doc_id))
    page = DrawingsPage(Translator("en"), service)
    sign_in_as("Synthetic Tester")
    page.refresh()
    page.select_drawing(doc_id)
    assert page.archive_button.isEnabled() and page.archive_button.text() == "Archive…"
    assert page.set_archived(True, "superseded drawing") is None
    page.show_archived.setChecked(False)
    assert page.list_table.rowCount() == 0
    page.show_archived.setChecked(True)
    assert page.list_table.rowCount() == 1 and "archived" in page.list_table.item(0, 0).text()
    page.select_drawing(doc_id)
    assert page.archive_button.text() == "Restore…"
    assert page.set_archived(False, "") == "REASON_REQUIRED"
    assert page.set_archived(False, "still valid") is None
    assert len(service.drawing_readings(doc_id)) == readings
    with pytest.raises(PartRecordError):
        service.set_object_archived(ObjectType.DRAWING, str(uuid4()), archived=True, author="X", reason="y")
