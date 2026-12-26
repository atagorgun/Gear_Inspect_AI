"""Final round: Settings > AI with server profiles, the approval window and the status bar (mock servers)."""

from __future__ import annotations

import json
import time

import pytest
import server_mocks as mocks
from PySide6.QtWidgets import QApplication, QLineEdit

from gearinspect.ai import profiles as pf
from gearinspect.ai import remote
from gearinspect.ai.outgoing import Outgoing
from gearinspect.app import secret_store
from gearinspect.localization import Translator
from gearinspect.ui import main_window as mw
from gearinspect.ui.ai_profiles import Approver, OutgoingDialog, ProfileDialog
from gearinspect.ui.tasks import BackgroundTask

KEY = "k-test-123456789"


@pytest.fixture
def window(s2_context):
    QApplication.instance() or QApplication([])
    ctx, service = s2_context
    remote._REFUSED.clear()  # noqa: SLF001
    w = mw.MainWindow(Translator("tr"), service, data_dir=str(ctx.paths.root), schema_version="x")
    yield w, ctx, service
    w.close()
    secret_store._session.clear()  # noqa: SLF001


@pytest.fixture
def server():
    s = mocks.MockServer(mocks.anthropic(lambda b: {"reply": "Bağlantı çalışıyor"}))
    yield s
    s.close()


def test_a_server_is_added_tested_and_used_without_leaving_the_program(window, server):
    w, ctx, service = window
    page = w.settings
    assert page.ai_mode.currentData() == "LOCAL" and page.ai_provider.count() == 1
    assert w.offline_label.text() == "Çevrimdışı"
    page.ai_mode.setCurrentIndex(page.ai_mode.findData("INTERNAL"))
    assert "kanıtlamaz" in page.ai_mode_note.text()  # the trust boundary is said where it is chosen
    dialog = ProfileDialog(w._tr, service, None, page, kinds=("lm_studio", "corporate", "anthropic_compatible"))
    dialog.kind.setCurrentIndex(dialog.kind.findData("anthropic_compatible"))
    assert dialog.protocol.currentData() == "anthropic" and dialog.auth_header.text() == "x-api-key"
    assert dialog.anonymize.isChecked() and dialog.preview.isChecked() and dialog.advanced.isHidden()
    dialog.name.setText("Kurum")
    assert dialog.contact("test") is None and "geçersiz" in dialog.status.text()  # no address yet
    dialog.base_url.setText(f"http://127.0.0.1:{server.port}")
    dialog.key.setText("wrong")
    assert dialog.key.echoMode() == QLineEdit.EchoMode.Password
    assert dialog.contact("models").wait(15000) and "anahtarı kabul etmedi" in dialog.status.text()
    dialog.key.setText(KEY)
    assert dialog.contact("models").wait(15000)
    assert [dialog.model.itemText(i) for i in range(dialog.model.count())] == ["model-a", "model-b"]
    dialog.model.setEditText("model-b")
    assert dialog.context.value() == 200000  # from the server, not typed
    assert dialog.contact("sample").wait(15000) and "Bağlantı çalışıyor" in dialog.status.text()
    assert "report" not in json.dumps(server.posts[-1]["body"])
    assert dialog.save() and page.edit_profile(None, dialog=dialog)
    assert dialog.key.text() == ""
    page.ai_enabled.setChecked(True)
    asked = []
    page.confirm_mode = lambda mode: asked.append(mode) or False
    assert not page.save_ai_settings() and service.ai_settings().mode == "LOCAL"  # said no
    page.confirm_mode = lambda mode: True
    assert page.save_ai_settings() and asked == ["INTERNAL"] and not page.ai_unsaved_changes()
    assert "model-b" in page.ai_active.text() and w.offline_label.text() == "Kurum sunucusu: Kurum"
    assert page.check_ai().wait(15000) and "Bağlantı başarılı: Kurum" in page.ai_status.text()
    w.approver._show = lambda item: True  # noqa: SLF001 - the user presses "send"
    service.ai_provider().generate_json("s", "q", {"type": "object", "properties": {}})
    page._render_provider()  # noqa: SLF001
    assert "120 token" in page.ai_active.text() and "30 token" in page.ai_active.text()
    assert KEY not in (ctx.paths.root / "settings" / "ai_profiles.json").read_text(encoding="utf-8")
    page.ai_mode.setCurrentIndex(page.ai_mode.findData("LOCAL"))
    assert page.ai_provider.count() == 1 and page.save_ai_settings()
    assert w.offline_label.text() == "Çevrimdışı" and len(service.ai_profiles()) == 1  # kept, not used
    assert page.delete_profile(service.ai_profiles()[0].id, ask=False) and service.ai_profiles() == []


def test_external_kinds_are_offered_only_in_the_external_mode(window):
    w, _ctx, service = window
    page = w.settings
    for mode, external in (("LOCAL", False), ("INTERNAL", False), ("EXTERNAL", True)):
        page.ai_mode.setCurrentIndex(page.ai_mode.findData(mode))
        places = page._allowed_places()  # noqa: SLF001
        assert (pf.EXTERNAL in places) is external


def test_the_approval_window_shows_what_is_sent_and_defaults_to_no(window):
    w, _ctx, _service = window
    item = Outgoing("Kurum", "ai.example.internal", "m", pf.INTERNAL, "SYSTEM", "THE QUESTION")
    dialog = OutgoingDialog(w._tr, item)  # noqa: SLF001
    assert "THE QUESTION" in dialog.text.toPlainText() and "SYSTEM" in dialog.text.toPlainText()
    assert dialog.refuse_button.isDefault() and dialog.text.isReadOnly()
    seen = []
    approver = Approver(w._tr, w, show=lambda i: seen.append(i) or True)  # noqa: SLF001
    task = BackgroundTask(lambda: approver.approve(item))
    results = []
    task.done.connect(lambda r, e: results.append((r, e)))
    task.start()
    deadline = time.monotonic() + 10
    while not results and time.monotonic() < deadline:  # the window thread answers the waiting one
        QApplication.processEvents()
    assert results == [(True, None)] and seen == [item]
    approver.close()
    assert approver.approve(item) is False


@pytest.mark.parametrize("language", ["tr", "en"])
def test_every_ai_code_in_the_sources_has_a_sentence(language):
    import re
    from pathlib import Path

    from gearinspect.ai import reasons

    src = Path(mw.__file__).resolve().parents[1]
    codes = {c for p in src.rglob("*.py") for c in re.findall(r'"(AI_[A-Z_]+)"', p.read_text(encoding="utf-8"))}
    tr = Translator(language)
    missing = sorted(c for c in codes if reasons.known(tr, c) is None)
    assert not missing
    for place in pf.PLACES:
        assert tr.has("aiprofile.kind_note." + place) and tr.has("settings.ai.mode." + place)
    for family, values in (("aiprofile.kind.", pf.KINDS), ("aiprofile.share.", pf.SHARE_LEVELS),
                           ("aiprofile.protocol.", pf.PROTOCOLS), ("aiprofile.auth.", pf.AUTH_METHODS)):
        assert all(tr.has(family + v) for v in values)
