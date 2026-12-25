"""S4 offscreen UI: drawing with a new analysis, drawing tab, requirement confirmation,
attaching a drawing to an existing run, and the reference library page."""

from __future__ import annotations

import os

import pytest
from conftest import sign_in_as

if not os.environ.get("QT_QPA_PLATFORM"):
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from gearinspect.app.pipeline import JobStatus  # noqa: E402
from gearinspect.localization import Translator  # noqa: E402
from gearinspect.synthetic.drawing_generator import drawing_scenario, render_drawing  # noqa: E402
from gearinspect.synthetic.generator import render  # noqa: E402
from gearinspect.ui.common import overall_verdict  # noqa: E402
from gearinspect.ui.main_window import MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def window(qapp, s2_context):
    ctx, service = s2_context
    w = MainWindow(Translator("tr"), service, data_dir=str(ctx.paths.root), schema_version="0004")
    w.new_analysis.brand.set_brand("KLINGELNBERG")  # 04D-1: brand chosen first
    yield w
    w.history.wait_for_tasks()
    w.close()


@pytest.fixture
def pair(tmp_path):
    def _pair(name, language="tr"):
        d, r = drawing_scenario(name, language)
        rp, dp = tmp_path / f"{name}_{language}_r.pdf", tmp_path / f"{name}_{language}_d.pdf"
        rp.write_bytes(render(r))
        dp.write_bytes(render_drawing(d))
        return rp, dp

    return _pair


def _analyze(window, report, drawing=None):
    page = window.new_analysis
    outcomes = []
    page.job_finished.connect(outcomes.append)
    page.set_file(report)
    page.set_drawing(drawing)
    page.start.click()
    page.wait_for_job(30000)
    assert outcomes, "job did not finish"
    return outcomes[0]


def test_new_analysis_with_drawing_shows_both_verdicts(window, pair):
    rp, dp = pair("stricter")
    page = window.new_analysis
    assert "eklenmedi" in page.drawing_label.text()
    out = _analyze(window, rp, dp)
    assert out.status is JobStatus.DONE
    assert dp.name in page.drawing_label.text() and page.clear_drawing.isEnabled()
    text = page.result_label.text()
    assert "Teknik resim kararı: UYGUN DEĞİL (NOK)" in text and "Genel karar: UYGUN DEĞİL (NOK)" in text
    page.clear_drawing.click()
    assert "eklenmedi" in page.drawing_label.text()


def test_unreadable_drawing_message(window, pair):
    rp, _dp = pair("stricter")
    out = _analyze(window, rp, rp)
    assert out.status is JobStatus.FAILED
    assert "Teknik resim biçimi tanınmadı" in window.new_analysis.result_label.text()


def test_history_drawing_tab_rows_evidence_and_summary(window, pair):
    rp, dp = pair("grade")
    out = _analyze(window, rp, dp)
    h = window.history
    window.nav.setCurrentRow(2)
    h.select_run(str(out.run.id))
    run_row = next(i for i in range(h.runs_table.rowCount()) if h.runs_table.item(i, 3).text() != "—")
    assert h.runs_table.item(run_row, 3).text() == "UYGUN DEĞİL (NOK)"
    assert h.drawing_table.rowCount() == len(out.run.drawing.results)
    summary = h.drawing_summary.text()
    assert "Ulaşılan sınıf: BELİRLENDİ" in summary and "Sınırlayan sınıf: S4" in summary
    assert "hedef sınıf: S3" in summary and "SENTETİK TEST KURALI" in summary
    assert "Cihaz/rapor OK dese de" in summary
    req = out.run.drawing.requirements[0]
    h.select_requirement(str(req.id))
    assert "Teknik resim · Sayfa 1" in h.evidence_text.text()
    assert req.evidence[0].original_text in h.evidence_text.text()
    # the drawing page, not the report page (05L: shown in the document viewer)
    assert h.viewer.document_id == str(out.run.drawing.drawing.document_id) and h.viewer.highlight_item is not None
    assert not h.viewer.snapshot().isNull()
    assert not h.correct_button.isEnabled() and not h.confirm_button.isEnabled()
    assert not h.confirm_requirement_button.isEnabled()  # already VERIFIED by the format reader


def test_confirm_requirement_from_history(window, pair):
    rp, dp = pair("unverified")
    out = _analyze(window, rp, dp)
    h = window.history
    h.select_run(str(out.run.id))
    cand = next(r for r in out.run.drawing.requirements if r.verification_state.value == "CANDIDATE")
    h.select_requirement(str(cand.id))
    assert h.confirm_requirement_button.isEnabled()
    assert h.confirm_requirement({"author": "", "reason": "x"}) is None
    assert "geçersiz" in h.message.text().lower() or h.message.text()
    new_id = h.confirm_requirement({"author": "Test", "reason": "resimden kontrol edildi"})
    assert new_id is not None and "Gereksinim onaylandı" in h.message.text()
    window.refresh_runs()
    assert "UYGUN (OK)" in h.drawing_summary.text().splitlines()[0]


def test_attach_drawing_from_history(window, pair, write_report):
    rp, dp = pair("missing", "en")
    out = _analyze(window, rp)
    h = window.history
    h.select_run(str(out.run.id))
    assert "teknik resim yok" in h.drawing_summary.text()
    task = h.attach_drawing(dp)
    assert task.wait(30000)
    assert "Teknik resim değerlendirildi" in h.message.text()
    window.refresh_runs()
    assert "Resimde istenen ama raporda ölçümü olmayan: FP_SINGLE" in h.drawing_summary.text()
    missing_rows = [h.drawing_table.item(i, 7).text() for i in range(h.drawing_table.rowCount())]
    assert "ÖLÇÜM YOK" in missing_rows


def test_overall_verdict_helper_matches_domain(s2_context, pair):
    _ctx, service = s2_context
    for name in ("override", "stricter", "missing", "grade"):
        rp, dp = pair(name)
        run = service.analyze_pdf(rp, drawing=dp).run
        assert overall_verdict(service.run_snapshot(str(run.id))) == run.overall_verdict.value


def test_library_page_import_and_search(window, pair):
    _rp, dp = pair("grade")
    lib = window.library
    window.nav.setCurrentRow(3)
    assert "KURAL DEĞİLDİR" in lib.notice.text()
    lib.set_file(dp)
    sign_in_as("Test User")  # 05L rev 2: the importer's name comes from the session
    assert lib.import_selected() is None and "yetkinizi onaylamanız" in lib.message.text()
    lib.authorized.setChecked(True)
    assert lib.import_selected() is not None and lib.docs_table.rowCount() == 1
    lib.wait_for_tasks()  # 06C: the text is read in the background
    lib.search_box.setText("GI-SYNTH-RULES-1")
    assert lib.search() == 1 and lib.hits_table.item(0, 2).text() == "1"
    lib.search_box.setText("yokyokyok")
    assert lib.search() == 0 and lib.message.text() == "Sonuç bulunamadı."
    window.set_language("en")
    assert lib.heading.text() == "Standards and documents" and lib.docs_table.item(0, 2).text() == "Standard"
