"""S3 offscreen UI: OCR status, local-AI settings, explanation and cross-check run in the background.

The fake OCR engine and the fake Ollama server come from test_ocr / test_ai;
no OCR program, model or network beyond 127.0.0.1 is needed.
"""

from __future__ import annotations

import json
import os

import pytest

if not os.environ.get("QT_QPA_PLATFORM"):
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from test_ai import FakeOllama  # noqa: E402
from test_ocr import FakeEngine, FakeProvider, _scanned  # noqa: E402

from gearinspect.ai.settings import AISettings  # noqa: E402
from gearinspect.app.services import AnalysisService  # noqa: E402
from gearinspect.domain.enums import Verdict, VerificationState  # noqa: E402
from gearinspect.localization import Translator  # noqa: E402
from gearinspect.synthetic.generator import render, scenario  # noqa: E402
from gearinspect.ui.dialogs import ReviewDialog  # noqa: E402
from gearinspect.ui.main_window import MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def ollama():
    fake = FakeOllama()
    yield fake
    fake.close()


def _window(ctx, service):
    return MainWindow(Translator("tr"), service, data_dir=str(ctx.paths.root), schema_version="0003_ocr_pages")


def _wait(task):
    assert task is not None and task.wait(15000), "background task did not finish"


@pytest.mark.parametrize("engine", [True, False])
def test_ocr_status_is_read_in_background(qapp, s2_context, tmp_path, engine):
    ctx, _ = s2_context
    provider = FakeProvider(FakeEngine(b"") if engine else None)
    service = AnalysisService(ctx.repository, ctx.paths, ocr=provider)
    w = _window(ctx, service)
    try:
        page = w.settings
        _wait(page.check_ocr())
        text = page.ocr_status.text()
        if engine:
            assert "5.3.4-fake" in text and "deu, eng, tur" in text
        else:
            assert "Tesseract bulunamadı" in text and "OCR_ENGINE" not in text
            assert page.ocr_status.toolTip() == "OCR_ENGINE_NOT_FOUND"
            assert "Metin katmanlı PDF'ler normal" in text
    finally:
        w.close()


def test_ai_settings_save_and_connection_test(qapp, s2_context, ollama):
    ctx, service = s2_context
    w = _window(ctx, service)
    try:
        page = w.settings
        assert not page.ai_enabled.isChecked()  # off by default
        _wait(page.check_ai())
        assert "yapay zekâ kapalı" in page.ai_status.text() and page.ai_status.toolTip() == "AI_DISABLED"
        page.ai_enabled.setChecked(True)
        page.ai_endpoint.setText("http://192.168.1.20:11434")
        assert page.save_ai_settings() is False
        assert page.ai_status.toolTip() == "AI_ENDPOINT_NOT_LOCAL" and "127.0.0.1" in page.ai_status.text()
        assert service.ai_settings().enabled is False  # nothing saved
        page.ai_endpoint.setText(ollama.endpoint)
        assert page.save_ai_settings() is True  # endpoint first; models come from the runtime (06A)
        _wait(page.check_ai())
        assert page.ai_status.toolTip() == "AI_MODEL_NOT_SET"
        listed = [page.ai_model.itemData(i) for i in range(page.ai_model.count())]
        assert listed == ["", "qwen-test:4b"]  # installed local models only, never the cloud model
        assert page.select_ai_model("qwen-test:4b")
        assert "4B" in page.ai_model_note.text() and "Q4_K_M" in page.ai_model_note.text()
        assert page.save_ai_settings() is True
        assert service.ai_settings().model == "qwen-test:4b"
        _wait(page.check_ai())
        assert "0.0-fake" in page.ai_status.text() and "qwen-test:4b" in page.ai_status.text()
        assert all(r["path"] != "/api/pull" for r in ollama.requests)  # never downloads
        w.set_language("en")
        assert page.ai_test.text() == "Test connection" and "0.0-fake" in page.ai_status.text()
    finally:
        w.close()


def test_explanation_runs_in_background_without_ai(qapp, s2_context, tmp_path):
    ctx, service = s2_context
    path = tmp_path / "nok.pdf"
    path.write_bytes(render(scenario("nok", "en")))
    run = service.analyze_pdf(path).run
    w = _window(ctx, service)
    try:
        h = w.history
        w.refresh_runs()
        h.select_run(str(run.id))
        assert h.explain_button.isEnabled() and not h.cross_check_button.isEnabled()
        _wait(h.explain_selected())
        assert h.last_explanation is not None
        assert h.last_explanation.startswith("Sabit şablonlardan açıklama")
        assert "NOK" in h.last_explanation and len(ctx.repository.list_runs()) == 1
    finally:
        w.close()


def test_cross_check_shows_conflict_and_saves_nothing(qapp, s2_context, tmp_path, ollama):
    ctx, service = s2_context
    path = tmp_path / "ok.pdf"
    path.write_bytes(render(scenario("ok", "de")))
    run = service.analyze_pdf(path).run
    service.save_ai_settings(AISettings(enabled=True, endpoint=ollama.endpoint, model="qwen-test:4b",
                                        vision_model="qwen-test:4b"))
    ollama.reply = lambda body: json.dumps({"legible": True, "value_text": "3", "unit_text": "µm"})
    w = _window(ctx, service)
    try:
        h = w.history
        w.refresh_runs()
        h.select_run(str(run.id))
        h.results_table.selectRow(0)
        assert h.cross_check_button.isEnabled()
        _wait(h.cross_check_selected())
        assert "FARKLI" in h.message.text() and "3 µm" in h.message.text()
        stored = ctx.repository.get_run(run.id)
        assert stored.scoped_verdict.verdict is Verdict.OK and len(ctx.repository.list_runs()) == 1
    finally:
        w.close()


def test_ocr_row_confirmation_states_the_row_shown(qapp, s2_context, tmp_path):
    ctx, _ = s2_context
    scan, text_pdf = _scanned(tmp_path, "ok", "en")
    service = AnalysisService(ctx.repository, ctx.paths, ocr=FakeProvider(FakeEngine(text_pdf)))
    run = service.analyze_pdf(scan).run
    assert run.observations[0].verification_state is VerificationState.CANDIDATE
    w = _window(ctx, service)
    try:
        h = w.history
        w.refresh_runs()
        h.select_run(str(run.id))
        h.results_table.selectRow(0)
        context = h.ocr_context(h._observation())
        assert context is not None and "µm" in context and "…" in context
        dialog = ReviewDialog(Translator("tr"), "confirm", "x", None, ocr_context=context)
        assert dialog.ocr_note is not None and context in dialog.ocr_note.text()
        assert "OCR" in dialog.ocr_note.text()
        dialog.deleteLater()
    finally:
        w.close()


def test_text_layer_row_has_no_ocr_note(qapp, s2_context, write_report):
    ctx, service = s2_context
    run = service.analyze_pdf(write_report("ok")).run
    w = _window(ctx, service)
    try:
        h = w.history
        w.refresh_runs()
        h.select_run(str(run.id))
        h.results_table.selectRow(0)
        assert h.ocr_context(h._observation()) is None
    finally:
        w.close()


@pytest.mark.skipif(os.name == "nt", reason="fake program is a shell script")
def test_settings_choose_tesseract_program(qapp, s2_context, tmp_path, monkeypatch):
    from test_ocr import _fake_tesseract

    from gearinspect.ocr.tesseract import OcrProvider

    monkeypatch.delenv("GEARINSPECT_TESSERACT", raising=False)
    ctx, _ = s2_context
    service = AnalysisService(ctx.repository, ctx.paths, ocr=OcrProvider())
    w = _window(ctx, service)
    try:
        page = w.settings
        assert "otomatik" in page.ocr_program.text() and not page.ocr_auto.isEnabled()
        prog = _fake_tesseract(tmp_path / "Araçlar" / "Tesseract-OCR")
        _wait(page.set_ocr_program(prog))
        assert str(prog) in page.ocr_program.text() and page.ocr_auto.isEnabled()
        assert "9.9-user" in page.ocr_status.text()
        assert page.set_ocr_program(tmp_path / "yok.exe") is None
        assert "kaydedilmedi" in page.ocr_status.text() and service.ocr_program() == prog
        _wait(page.set_ocr_program(None))
        assert service.ocr_program() is None and "otomatik" in page.ocr_program.text()
    finally:
        w.close()
