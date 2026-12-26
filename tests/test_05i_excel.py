"""05I: summary formatting, part workbook, filtered-list export (T29). SYNTHETIC only."""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

openpyxl = pytest.importorskip("openpyxl")

from gearinspect.app.analysis_list import RunFilter  # noqa: E402
from gearinspect.reporting.excel import SHEET_IDS, is_formula_like, technical_sheets, verify_workbook  # noqa: E402
from gearinspect.reporting.workbooks import LIST_SHEET_IDS, PART_SHEET_IDS, RUN_ID_HEADER  # noqa: E402

DRAWINGS = Path(__file__).resolve().parents[1] / "examples" / "drawings"
AUTHOR = "Synthetic Tester"
MISSING_KEY = re.compile(r"\[[a-z_]+\.[A-Za-z0-9_.]+\]")


def _cells(wb):
    for ws in wb.worksheets:
        for r in ws.iter_rows():
            for c in r:
                yield ws, c


def _column(ws, header):
    head = [c.value for c in ws[1]]
    col = head.index(header) + 1
    return [ws.cell(row=r, column=col).value for r in range(2, ws.max_row + 1)]


def _linked_part(service, code="SYN-0001"):
    drawing = service.read_drawing(DRAWINGS / "SYNTHETIC_STRICTER_EN_DRAWING.pdf")
    run = service.analyze_pdf(DRAWINGS / "SYNTHETIC_STRICTER_EN_REPORT.pdf").run
    part = service.create_part(code, author=AUTHOR, name="Synthetic pinion", revision="B")
    rev = service.parts.revisions(part.id)[0]
    service.set_part_value(part.id, "teeth", "23", author=AUTHOR, revision_id=rev.id)
    service.set_part_value(part.id, "gear_type", "CYLINDRICAL", author=AUTHOR, revision_id=rev.id)
    service.parts.link_drawing(str(drawing.document_id), part.id, author=AUTHOR, revision_id=rev.id)
    service.parts.link_run(str(run.id), part.id, author=AUTHOR, revision_id=rev.id)
    service.add_part_note(part.id, "synthetic note", author=AUTHOR)
    return part, run


def _add_gear_drawing(service, part, tmp_path):
    from test_04c_drawing_reader import drawing_pdf

    path = tmp_path / "SYNTHETIC_GEAR_DRAWING.pdf"
    path.write_bytes(drawing_pdf())
    gear = service.read_drawing(path)
    service.parts.link_drawing(str(gear.document_id), part.id, author=AUTHOR, reason="synthetic gear data")


def test_run_workbook_keeps_sheet_ids_and_gets_summary_formatting(s2_context, write_report, tmp_path):
    _ctx, service = s2_context
    run = service.analyze_pdf(write_report("nok", "en")).run
    path = service.export_excel(str(run.id), tmp_path / "run.xlsx", "tr")
    wb = openpyxl.load_workbook(path)
    assert [ws.title.split(" ")[0] for ws in technical_sheets(wb)] == list(SHEET_IDS)
    verify_workbook(path, run)  # verdict codes still match the snapshot
    summary = technical_sheets(wb)[0]
    toned = [c for c in summary["B"] if c.fill is not None and c.fill.fgColor.rgb not in (None, "00000000")]
    assert toned and all(re.search(r"\[[A-Z_]+\]$", str(c.value)) for c in toned)  # text + code, never colour alone
    measurements = technical_sheets(wb)[2]
    assert measurements["A1"].font.bold and measurements.print_title_rows == "$1:$1"
    assert measurements.page_setup.orientation == "landscape"


@pytest.mark.parametrize("language", ["tr", "en"])
def test_part_workbook_has_gear_data_comparison_and_no_verdict_of_its_own(s2_context, tmp_path, language):
    _ctx, service = s2_context
    part, run = _linked_part(service)
    _add_gear_drawing(service, part, tmp_path)
    before = service.get_run(str(run.id))
    path = service.export_part_workbook(part.id, tmp_path / f"part_{language}.xlsx", language)
    wb = openpyxl.load_workbook(path)
    assert [ws.title.split(" ")[0] for ws in wb.worksheets] == list(PART_SHEET_IDS)
    assert not [c.value for _, c in _cells(wb) if isinstance(c.value, str) and MISSING_KEY.search(c.value)]
    p01, p02, p03, p04, p05, p06, p07 = wb.worksheets
    assert p01["B2"].value == "SYN-0001"
    values = {(r[0].value, r[2].value): r[3].value for r in p02.iter_rows(min_row=2)}
    assert values[("B", "teeth")] == "23" and values[("B", "gear_type")].endswith("[CYLINDRICAL]")
    from gearinspect.localization import Translator

    unknown = Translator(language).t("parts.unknown")
    assert values[("B", "module")] == unknown  # unknown is stated, never zero-filled
    assert _column(p04, RUN_ID_HEADER) == [str(run.id)]
    program = p04.cell(row=2, column=9).value
    assert program.endswith(f"[{run.scoped_verdict.verdict.value}]")  # copied as stored
    assert p05.max_row > 1 and {c.value for c in p05["A"][1:]} == {"SYNTHETIC_GEAR_DRAWING.pdf"}
    stricter = [r for r in p06.iter_rows(min_row=2, values_only=True) if r[0] == "SYNTHETIC_STRICTER_EN_DRAWING.pdf"]
    assert {r[7].split("[")[-1] for r in stricter} == {"SAME]", "DIFFERENT]"}
    assert len(stricter) == 7  # same rows as the 05H comparison tab
    assert {r[0] for r in p06.iter_rows(min_row=2, values_only=True)} == {
        "SYNTHETIC_STRICTER_EN_DRAWING.pdf", "SYNTHETIC_GEAR_DRAWING.pdf"}  # every linked pair
    assert p07["D2"].value == "synthetic note"
    after = service.get_run(str(run.id))
    assert (after.scoped_verdict.verdict, after.human_disposition) == \
        (before.scoped_verdict.verdict, before.human_disposition)


def test_part_workbook_without_pairs_and_refusals(s2_context, tmp_path):
    _ctx, service = s2_context
    part = service.create_part("SYN-0002", author=AUTHOR)
    path = service.export_part_workbook(part.id, tmp_path / "empty.xlsx", "en")
    wb = openpyxl.load_workbook(path)
    assert wb.worksheets[5]["B1"].value.startswith("No drawing and report")
    assert wb.worksheets[4]["B1"].value.startswith("No linked drawing")
    with pytest.raises(FileExistsError):
        service.export_part_workbook(part.id, path, "en")
    from gearinspect.persistence.parts_repository import PartRecordError

    with pytest.raises(PartRecordError, match="PART_NOT_FOUND"):
        service.export_part_workbook("missing", tmp_path / "x.xlsx", "en")
    assert sorted(p.name for p in tmp_path.glob("*.xlsx")) == ["empty.xlsx"]  # no temporary file left


def test_formula_like_part_code_note_and_label_stay_literal_T29(s2_context, write_report, tmp_path):
    _ctx, service = s2_context
    part = service.create_part("=HYPERLINK(1)", author=AUTHOR, name="+cmd|calc", revision="@B")
    service.add_part_note(part.id, "-2+3", author="=SUM(A1)")
    run = service.analyze_pdf(write_report("nok", "en")).run
    service.parts.link_run(str(run.id), part.id, author=AUTHOR)
    service.set_run_labels(str(run.id), ["=evil()"], author=AUTHOR)
    book = service.export_part_workbook(part.id, tmp_path / "p.xlsx", "en")
    listing = service.export_run_list(service.analysis_index(), [("Search", "=x")], 1, tmp_path / "l.xlsx", "en")
    for path in (book, listing):
        wb = openpyxl.load_workbook(path)
        risky = [c for _, c in _cells(wb) if isinstance(c.value, str) and is_formula_like(c.value)]
        assert risky
        assert all(c.data_type == "s" and c.quotePrefix for c in risky)
        assert all(c.data_type != "f" for _, c in _cells(wb))
    values = {c.value for _, c in _cells(openpyxl.load_workbook(book))}
    assert {"=HYPERLINK(1)", "+cmd|calc", "-2+3", "=SUM(A1)"} <= values
    assert "=evil()" in {c.value for _, c in _cells(openpyxl.load_workbook(listing))}


@pytest.fixture
def qapp():
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    if not os.environ.get("QT_QPA_PLATFORM"):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_list_export_matches_the_filtered_list(s2_context, write_report, tmp_path, qapp):
    from gearinspect.localization import Translator
    from gearinspect.ui.history import HistoryPage

    _ctx, service = s2_context
    first = service.analyze_pdf(write_report("nok", "tr")).run
    service.correct_value(str(first.id), first.observations[0].id, raw_value="9,6", raw_unit="µm",
                          decimal_separator=",", author=AUTHOR, reason="re-read")
    service.analyze_pdf(write_report("missing", "en"))
    page = HistoryPage(Translator("tr"), service)
    try:
        page.retranslate()
        page.reload()
        page.set_filter(RunFilter(latest_only=True))
        assert page.export_list_button.isEnabled() and page.export_list_button.text() == "Listeyi aktar…"
        path = page.export_list(tmp_path / "list.xlsx", "en")
        assert path is not None
        wb = openpyxl.load_workbook(path)
        assert [ws.title.split(" ")[0] for ws in wb.worksheets] == list(LIST_SHEET_IDS)
        assert _column(wb.worksheets[0], RUN_ID_HEADER) == [r.id for r in page.filtered_rows]
        assert len(page.filtered_rows) == 2
        lines = {r[0].value: r[1].value for r in wb.worksheets[1].iter_rows()}
        assert lines["Latest of each correction chain only"] == "Yes"
        assert lines["Analyses"] == "2 of 3 analyses" or "2" in str(lines["Analyses"])
        assert not [c.value for _, c in _cells(wb) if isinstance(c.value, str) and MISSING_KEY.search(c.value)]
        page.set_filter(RunFilter(text="no-such-run"))
        assert not page.export_list_button.isEnabled()
    finally:
        page.close()


def test_part_card_workbook_button(s2_context, tmp_path, qapp):
    from gearinspect.localization import Translator
    from gearinspect.ui.parts import PartsPage

    _ctx, service = s2_context
    part, _run = _linked_part(service)
    page = PartsPage(Translator("tr"), service)
    try:
        page.retranslate()
        page.refresh()
        page.select_part(part.id)
        assert page.book_button.text() == "Parça çalışma kitabı…"
        path = page.export_part(tmp_path / "card.xlsx")
        assert path is not None and "card.xlsx" in page.message.text()
        assert openpyxl.load_workbook(path).worksheets[0].title == "P01 Parça"
    finally:
        page.close()
