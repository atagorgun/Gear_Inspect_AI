"""S2 offscreen UI flow: pick/drop PDF -> worker job -> evidence -> correction -> export."""

from __future__ import annotations

import os

import pytest

if not os.environ.get("QT_QPA_PLATFORM"):
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QDropEvent  # noqa: E402

from gearinspect.app.pipeline import JobStatus  # noqa: E402
from gearinspect.localization import Translator  # noqa: E402
from gearinspect.ui.main_window import MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def window(qapp, s2_context):
    ctx, service = s2_context
    w = MainWindow(Translator("tr"), service, data_dir=str(ctx.paths.root), schema_version="0002_corrections")
    w.new_analysis.brand.set_brand("KLINGELNBERG")  # 04D-1: brand chosen first
    yield w
    w.close()


def _run_job(window, path):
    page = window.new_analysis
    outcomes = []
    page.job_finished.connect(outcomes.append)
    page.set_file(path)
    assert page.start.isEnabled()
    page.start.click()
    assert page.running and not page.start.isEnabled() and page.cancel.isEnabled()
    page.wait_for_job(30000)
    assert not page.running and outcomes, "job did not finish"
    return outcomes[0]


def test_file_selection_enables_start(window, write_report):
    page = window.new_analysis
    assert not page.start.isEnabled() and page.file_label.text() == "Dosya seçilmedi."
    page.set_file(write_report("ok"))
    assert page.start.isEnabled() and "report_" in page.file_label.text()
    assert page.add_drawing.isEnabled() and not page.clear_drawing.isEnabled()  # S4: optional drawing


def test_job_runs_in_background_and_shows_result(window, write_report):
    outcome = _run_job(window, write_report("nok", "tr"))
    page = window.new_analysis
    assert outcome.status is JobStatus.DONE
    assert page.result_label.text().startswith("[SENTETİK")
    assert "(NOK)" in page.result_label.text() and "(4 satır)" in page.result_label.text()
    assert page.open_history.isVisibleTo(page)
    # The history page selected the new run.
    assert window.history._selected_id == str(outcome.run.id)
    assert window.history.results_table.rowCount() == 4


def test_unsupported_file_reports_reason(window, tmp_path):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf")
    outcome = _run_job(window, bad)
    assert outcome.status is JobStatus.FAILED and outcome.code == "NOT_A_PDF"
    assert "PDF değil" in window.new_analysis.result_label.text()


def test_drop_one_pdf_and_reject_others(window, write_report, tmp_path):
    page = window.new_analysis
    first, second = write_report("ok"), write_report("nok")
    txt = tmp_path / "notes.txt"
    txt.write_text("x")

    def drop(paths):
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
        event = QDropEvent(QPointF(5, 5), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,
                           Qt.KeyboardModifier.NoModifier)
        page.dropEvent(event)

    drop([txt])
    assert page.start.isEnabled() is False
    drop([first])
    assert first.name in page.file_label.text()
    drop([first, second])  # 05F: several files go to the batch queue, the selected file stays
    assert first.name in page.file_label.text()
    assert "toplu kuyruğa" in page.result_label.text()
    assert len(page.batch.items) == 2 and not page.batch.running


def test_evidence_view_correction_and_export(window, write_report, tmp_path):
    outcome = _run_job(window, write_report("nok", "en"))
    h = window.history
    assert h.export_button.isEnabled() and not h.correct_button.isEnabled()
    h.results_table.selectRow(0)
    assert h.correct_button.isEnabled() and h.confirm_button.isEnabled()
    assert "12.4" in h.evidence_text.text() and "PDF metni" in h.evidence_text.text()
    assert "PDF_TEXT_LAYER" not in h.evidence_text.text() and "VERIFIED" not in h.evidence_text.text()
    # 05L: the source page is shown in the document viewer, on the evidence page
    assert h.viewer.document_id is not None and h.viewer.page == 0 and h.viewer.highlight_item is not None
    img = h.viewer.snapshot(900)
    assert not img.isNull() and img.width() > 0
    # Highlight: red pixels around the evidence box.
    reds = sum(1 for x in range(0, img.width(), 2) for y in range(0, img.height(), 2)
               if img.pixelColor(x, y).red() > 200 and img.pixelColor(x, y).green() < 40)
    assert reds > 10
    # Invalid correction: nothing saved, message shown.
    runs_before = len(window._service.recent_runs())
    assert h.apply_review("correct", dict(raw_value="x", raw_unit="µm", decimal_separator=".",
                                          author="A", reason="r")) is None
    assert len(window._service.recent_runs()) == runs_before
    new_id = h.apply_review("correct", dict(raw_value="9.6", raw_unit="µm", decimal_separator=".",
                                            author="Synthetic Tester", reason="checked source"))
    assert new_id and new_id != str(outcome.run.id)
    assert h._selected_id == new_id and len(window._service.recent_runs()) == runs_before + 1
    assert outcome.run.id.hex[:8] in h.summary.text().replace("-", "")
    out = h.export_selected(tmp_path / "ui.xlsx", "tr")
    assert out is not None and out.exists()
    assert str(out) in h.message.text()
    assert h.export_selected(tmp_path / "ui.xlsx", "tr") is None  # no silent overwrite
    assert "başarısız" in h.message.text()


def test_language_switch_after_analysis(window, write_report):
    _run_job(window, write_report("ok"))
    window.set_language("en")
    assert window.new_analysis.result_label.text().startswith("[SYNTHETIC")
    assert window.new_analysis.select_pdf.text() and window.history.export_button.text() == "Export to Excel…"
    window.set_language("tr")
    assert window.history.export_button.text() == "Excel'e aktar…"


def test_close_cancels_running_job(window, write_report):
    page = window.new_analysis
    page.start_analysis(write_report("nok"))
    window.close()  # must not hang or leave the worker running
    assert not page.running
