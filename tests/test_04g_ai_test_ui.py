"""04G: Settings → AI → "Test the AI" (the eight questions with progress, cancel and reports)."""

from __future__ import annotations

import json
import time

import pytest
from test_ai import FakeOllama

from gearinspect.ai.settings import AISettings
from gearinspect.localization import Translator
from gearinspect.ui import main_window as mw


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, s2_context, write_report):
    ctx, service = s2_context
    service.analyze_pdf(write_report("nok", "tr"))
    fake = FakeOllama()
    service.save_ai_settings(AISettings(enabled=True, endpoint=fake.endpoint, model="qwen-test:4b"))
    w = mw.MainWindow(Translator("tr"), service, data_dir=str(ctx.paths.root), schema_version="x")
    yield w, ctx, fake
    w.close()
    fake.close()


def test_the_eight_questions_run_with_progress_and_write_both_reports(window, tmp_path, qapp):
    w, ctx, fake = window
    fake.reply = lambda body: json.dumps({"action": "answer", "kind": "chat", "answer": "Merhaba."})
    dialog = w.settings.open_ai_test()
    assert dialog.analysis.count() == 1 and dialog.start_button.isEnabled() and not dialog.cancel_button.isEnabled()
    task = dialog.start()
    assert task is not None and dialog.running and dialog.start() is None  # never a second test
    assert w.settings.open_ai_test() is dialog and not dialog.start_button.isEnabled()
    assert not w._ai_idle() and "session.busy.ai_test" in w.running_jobs()  # noqa: SLF001
    assert task.wait(60000)
    qapp.processEvents()
    assert not dialog.running and dialog.progress.value() == 8 and dialog.start_button.isEnabled()
    items = [dialog.questions.item(i).text() for i in range(8)]
    assert all(t.startswith(f"Q{i + 1}: ") and "kontroller tamam" in t for i, t in enumerate(items)), items
    assert "Yapay zekâ — 8 mühendislik sorusu" in dialog.results.toPlainText()
    assert dialog.report_path.parent == ctx.paths.root / "logs"
    assert dialog.report_path.is_file() and dialog.report_path.with_suffix(".md").is_file()
    assert dialog.export(str(tmp_path))
    assert (tmp_path / dialog.report_path.name).is_file() and len(list(tmp_path.glob("ai_questions_*"))) == 2


def test_a_running_test_can_be_cancelled(window, qapp):
    w, _ctx, fake = window
    fake.delay = 0.3
    dialog = w.settings.open_ai_test()
    task = dialog.start()
    deadline = time.monotonic() + 20
    while not dialog._state.get("answers") and time.monotonic() < deadline:  # noqa: SLF001
        qapp.processEvents()
        time.sleep(0.02)
    dialog.cancel()
    assert task.wait(60000)
    qapp.processEvents()
    assert not dialog.running and 0 < dialog.progress.value() < 8 and "iptal edildi" in dialog.status.text()
    assert "test iptal edildi" in dialog.results.toPlainText()


def test_without_an_enabled_model_the_test_cannot_start(window):
    w, _ctx, _fake = window
    w.settings._service.save_ai_settings(AISettings(enabled=False))  # noqa: SLF001
    dialog = w.settings.open_ai_test()
    assert not dialog.start_button.isEnabled() and dialog.start() is None
    assert "Önce yapay zekâyı açıp" in dialog.status.text()
