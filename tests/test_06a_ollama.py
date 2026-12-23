"""06A: local Ollama integration - bounded settings, model chosen from installed models, lazy background
health check, timeouts, cancellation (T15, T30). A fake runtime on 127.0.0.1 stands in for Ollama."""

from __future__ import annotations

import json
import os
import time

import pytest

if not os.environ.get("QT_QPA_PLATFORM"):
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from test_ai import FakeOllama  # noqa: E402

from gearinspect.ai.provider import AIError  # noqa: E402
from gearinspect.ai.settings import AISettings  # noqa: E402
from gearinspect.localization import Translator  # noqa: E402
from gearinspect.synthetic.generator import render, scenario  # noqa: E402
from gearinspect.ui.main_window import MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def ollama():
    fake = FakeOllama()
    yield fake
    fake.close()


def _wait(task):
    assert task is not None and task.wait(15000), "background task did not finish"


def _enable(service, fake, model="qwen-test:4b", **kw):
    service.save_ai_settings(AISettings(enabled=True, endpoint=fake.endpoint, model=model, **kw))


def _nok(service, tmp_path):
    path = tmp_path / "nok.pdf"
    path.write_bytes(render(scenario("nok", "en")))
    return service.analyze_pdf(path).run


def test_settings_are_bounded(s2_context, ollama):
    ctx, service = s2_context
    with pytest.raises(AIError, match="AI_TIMEOUT_OUT_OF_RANGE"):
        service.save_ai_settings(AISettings(enabled=True, endpoint=ollama.endpoint, timeout_s=5))
    with pytest.raises(AIError, match="AI_KEEP_ALIVE_INVALID"):
        service.save_ai_settings(AISettings(enabled=True, endpoint=ollama.endpoint, keep_alive="-1"))
    path = ctx.paths.root / "settings" / "ai.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"enabled": True, "timeout_s": 99999, "keep_alive": "forever", "model": "m"}))
    loaded = service.ai_settings()
    # 05K: the default is "unload right after each answer" (user decision 2026-12-22)
    assert (loaded.enabled, loaded.model, loaded.timeout_s, loaded.keep_alive) == (True, "m", 120.0, "0")
    path.write_text(json.dumps({"enabled": True, "keep_alive": "5m", "model": "m"}))
    assert service.ai_settings().keep_alive == "5m"  # an existing choice is kept, never rewritten
    path.write_text(json.dumps({"enabled": "yes"}))
    assert service.ai_settings() == AISettings()  # malformed: AI stays off


def test_timeout_and_idle_unload_reach_the_runtime(s2_context, ollama, tmp_path):
    _ctx, service = s2_context
    run = _nok(service, tmp_path)
    _enable(service, ollama, timeout_s=10, keep_alive="15m")
    provider = service.ai_provider()
    assert provider.timeout_s == 10 and provider.keep_alive == "15m"
    service.explain(str(run.id), "en")
    chat = [r for r in ollama.requests if r["path"] == "/api/chat"]
    assert chat and chat[-1]["body"]["keep_alive"] == "15m"


def test_slow_or_missing_model_falls_back_and_analysis_still_works_T15(s2_context, ollama, tmp_path):
    _ctx, service = s2_context
    run = _nok(service, tmp_path)
    _enable(service, ollama, timeout_s=10)
    ollama.delay = 12  # longer than the time limit
    started = time.monotonic()
    result = service.explain(str(run.id), "en")
    assert time.monotonic() - started < 12
    assert result.source == "DETERMINISTIC" and "AI_TIMEOUT" in (result.fallback_reason or "")
    ollama.delay = 0
    _enable(service, ollama, model="not-installed:1b")
    assert service.ai_status().reason == "AI_MODEL_NOT_INSTALLED"
    _enable(service, ollama, model="big:120b-cloud")
    assert service.ai_status().reason == "AI_MODEL_REMOTE"
    # everything else keeps working without a usable model
    out = service.export_excel(str(run.id), tmp_path / "x.xlsx", "tr")
    assert out.exists() and service.get_run(str(run.id)).scoped_verdict.verdict == run.scoped_verdict.verdict


def test_no_ai_request_at_startup_and_one_lazy_check_on_settings_T30(qapp, s2_context, ollama):
    ctx, service = s2_context
    _enable(service, ollama)
    w = MainWindow(Translator("tr"), service, data_dir=str(ctx.paths.root), schema_version="x")
    try:
        w.show()
        qapp.processEvents()
        assert ollama.requests == []  # nothing is contacted (or loaded) at startup
        w.nav.setCurrentRow(w.stack.indexOf(w.settings))
        qapp.processEvents()
        w.settings.wait_for_tasks()
        assert {r["path"] for r in ollama.requests} == {"/api/version", "/api/tags"}  # health only, no load
        assert "0.0-fake" in w.settings.ai_status.text()
        assert [w.settings.ai_model.itemData(i) for i in range(w.settings.ai_model.count())] == ["", "qwen-test:4b"]
        count = len(ollama.requests)
        w.nav.setCurrentRow(0)
        w.nav.setCurrentRow(w.stack.indexOf(w.settings))
        qapp.processEvents()
        assert len(ollama.requests) == count  # checked once; the button checks again on request
    finally:
        w.close()


def test_settings_page_saves_limits(qapp, s2_context, ollama):
    ctx, service = s2_context
    w = MainWindow(Translator("en"), service, data_dir=str(ctx.paths.root), schema_version="x")
    try:
        page = w.settings
        page.ai_enabled.setChecked(True)
        page.ai_endpoint.setText(ollama.endpoint)
        page.ai_timeout.setValue(45)
        page.ai_unload.setCurrentIndex(page.ai_unload.findData("0"))
        assert page.save_ai_settings()
        s = service.ai_settings()
        assert (s.timeout_s, s.keep_alive, s.model) == (45.0, "0", "")
        assert page.ai_unload.currentText() == "right after each answer"
        assert "GearInspect downloads nothing" in page.ai_model_note.text()
    finally:
        w.close()


def test_running_explanation_can_be_stopped(qapp, s2_context, ollama, tmp_path):
    ctx, service = s2_context
    run = _nok(service, tmp_path)
    _enable(service, ollama, timeout_s=60)
    ollama.delay = 5
    w = MainWindow(Translator("tr"), service, data_dir=str(ctx.paths.root), schema_version="x")
    try:
        h = w.history
        w.refresh_runs()
        h.select_run(str(run.id))
        task = h.explain_selected()
        assert h.explain_button.text() == "Açıklamayı durdur" and h.explain_button.isEnabled()
        deadline = time.monotonic() + 5
        while not any(r["path"] == "/api/chat" for r in ollama.requests) and time.monotonic() < deadline:
            time.sleep(0.05)
        started = time.monotonic()
        assert h.explain_selected() is task  # second click stops it
        _wait(task)
        assert time.monotonic() - started < 3
        assert h.explain_button.text() == "Açıklama" and "durduruldu" in h._message
        assert h.last_explanation is None
        assert service.get_run(str(run.id)).scoped_verdict.verdict == run.scoped_verdict.verdict
    finally:
        ollama.delay = 0
        w.close()
