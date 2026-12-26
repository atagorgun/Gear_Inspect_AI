"""P5 / 05O: the reading pages of the workbook (in front of the hidden technical sheets)."""

from __future__ import annotations

import openpyxl
import pytest

from gearinspect.localization import Translator
from gearinspect.reporting.excel import SHEET_IDS, technical_sheets

PAGES = ("summary", "measurements", "program", "ai", "standard", "records")


@pytest.mark.parametrize("language", ["tr", "en"])
def test_reading_pages_come_first_and_the_technical_sheets_are_hidden(s2_context, write_report, tmp_path, language):
    _ctx, service = s2_context
    run = service.analyze_pdf(write_report("nok", language)).run
    wb = openpyxl.load_workbook(service.export_excel(str(run.id), tmp_path / "r.xlsx", language))
    t = Translator(language)
    visible = [ws for ws in wb.worksheets if ws.sheet_state == "visible"]
    assert [ws.title for ws in visible] == [t.t("report.sheet." + k)[:31] for k in PAGES]  # no drawing page
    assert len(technical_sheets(wb)) == len(SHEET_IDS) == len(wb.worksheets) - len(visible)
    assert all(ws.sheet_state == "hidden" for ws in technical_sheets(wb))
    summary, measurements, _program, ai, _standard, _records = visible
    assert not summary.sheet_view.showGridLines and summary.page_setup.orientation == "landscape"
    assert measurements.max_row == len(run.results) + 1 and measurements.freeze_panes == "E2"
    assert len(measurements.tables) == 1
    texts = [str(c.value) for row in ai.iter_rows() for c in row if c.value]
    assert t.t("report.ai_not_ready") in texts  # no comment stored: said, nothing borrowed
    assert not [c.value for ws in visible for row in ws.iter_rows() for c in row
                if str(c.value) in ("?xlsx", "F_ALPHA", "F_BETA")]


def test_a_value_that_was_not_read_is_empty_never_zero(s2_context, write_report, tmp_path):
    _ctx, service = s2_context
    run = service.analyze_pdf(write_report("missing", "en")).run
    wb = openpyxl.load_workbook(service.export_excel(str(run.id), tmp_path / "m.xlsx", "en"))
    ws = wb["Measurements"]
    unread = [o for o in run.observations if o.value is None]
    empty = [r for r in ws.iter_rows(min_row=2, values_only=True) if r[6] is None]
    assert len(empty) == len(unread)
    assert all(r[10] is None for r in empty)  # no tolerance use without a value


def test_a_run_with_a_drawing_gets_the_drawing_page(s2_context, tmp_path):
    from test_04c_drawing_reader import EXAMPLES, drawing_pdf

    _ctx, service = s2_context
    drawing = tmp_path / "gear_drawing.pdf"
    drawing.write_bytes(drawing_pdf())
    run = service.analyze_pdf(EXAMPLES / "SYNTHETIC_NOK_DE.pdf", drawing=drawing).run
    wb = openpyxl.load_workbook(service.export_excel(str(run.id), tmp_path / "d.xlsx", "tr"))
    ws = wb["Teknik Resim"]
    assert ws.sheet_state == "visible" and ws.max_row > len(run.drawing.results)
