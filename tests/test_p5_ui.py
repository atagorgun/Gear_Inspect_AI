"""P5: verify all, the overview, the short assessment and the automatic queue."""

from __future__ import annotations

import pytest

from gearinspect.ai.settings import AISettings
from gearinspect.domain.enums import VerificationState
from gearinspect.localization import Translator
from gearinspect.ui import main_window as mw
from gearinspect.ui.commentary import CommentaryQueue
from gearinspect.ui.verify_all import VerifyAllDialog


@pytest.fixture
def qapp():
    from PySide6 import QtWidgets

    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _window(ctx, service):
    return mw.MainWindow(Translator("tr"), service, data_dir=str(ctx.paths.root), schema_version="x")


def _unverified(ctx, service, write_report):
    """A synthetic analysis whose values await verification; one unread, one without a tooth number."""
    from dataclasses import replace
    from uuid import uuid4

    from gearinspect.app import corrections
    from gearinspect.domain.enums import CorrectionKind

    run = service.analyze_pdf(write_report("nok", "tr")).run
    changed = {}
    for i, o in enumerate(run.observations):
        extra = {}
        state = VerificationState.CANDIDATE
        if i == 0:
            extra, state = {"value": None, "raw_value": None}, VerificationState.UNREADABLE
        if i == 1:
            extra = {"tooth": None}
        changed[o.id] = replace(o, id=uuid4(), verification_state=state, **extra)
    return corrections._rerun_many(ctx.repository, run, changed,  # noqa: SLF001 - test setup
                                   dict.fromkeys(changed, CorrectionKind.VALUE_CONFIRMATION), "Test", "kurulum")[0]


def test_verify_all_confirms_what_was_read_in_one_new_version(qapp, s2_context, write_report):
    ctx, service = s2_context
    run = _unverified(ctx, service, write_report)
    w = _window(ctx, service)
    try:
        w.refresh_runs()
        w.open_run(str(run.id))
        page = w.history
        plan = page.verify_all_plan()
        assert (len(plan.verify), plan.unread, plan.tooth_missing, plan.conflicting) == (3, 1, 1, 0)
        dialog = VerifyAllDialog(Translator("tr"), plan)
        assert [dialog.counts[k].text() for k in ("verify", "unread", "conflicting", "tooth_missing")] == [
            "3", "1", "0", "1"]
        assert page.verify_all_button.isEnabled()
        new_id = page.verify_all(author="Test Kullanıcı")
        new = service.get_run(new_id)
        assert str(new.parent_run_id) == str(run.id)
        states = [o.verification_state for o in new.observations]
        assert states.count(VerificationState.HUMAN_VERIFIED) == 3 and VerificationState.UNREADABLE in states
        assert sum(o.tooth is None for o in new.observations) == 1  # never filled in
        assert new.human_disposition == run.human_disposition  # not an acceptance
        assert service.get_run(str(run.id)).observations == run.observations  # the earlier version is kept
        assert page.verify_all_plan().verify == () and not page.verify_all_button.isEnabled()
        assert page.overview.tiles["pending"].value.text() == "0"
    finally:
        w.close()


def test_the_overview_shows_a_short_program_assessment_without_a_model(qapp, s2_context, write_report):
    ctx, service = s2_context
    run = service.analyze_pdf(write_report("nok", "tr")).run
    for language in ("tr", "en"):
        brief, comment = service.analysis_brief(str(run.id), language)
        assert comment is None and brief["brief_general"]
        assert len(brief.get("brief_critical", [])) <= 3 and len(brief.get("brief_checks", [])) <= 2
        words = sum(len(line.split()) for lines in brief.values() for line in lines)
        assert words <= 120
    w = _window(ctx, service)
    try:
        w.refresh_runs()
        w.open_run(str(run.id))
        w.history.open_selected()
        assert w.history.tabs.currentIndex() == 0
        assert "Kritik bulgular" in w.history.overview.text.text()
        assert w.history.overview.state.text() == "Program değerlendirmesi"
        assert not w.history.overview.details.isVisibleTo(w.history.overview)
    finally:
        w.close()


def test_corrections_made_one_after_another_are_commented_once(qapp, s2_context, monkeypatch):
    _ctx, service = s2_context
    service.save_ai_settings(AISettings(enabled=True, endpoint="http://127.0.0.1:9", model="m"))
    queue = CommentaryQueue(service, lambda: "tr", lambda: False)  # busy: nothing starts
    assert queue.enqueue("v1")
    queue.version_changed("v2", {"v1"})
    queue.version_changed("v3", {"v1", "v2"})
    assert queue.pending == 0 and queue.waiting_for("v3") and not queue.waiting_for("v2")
    queue._settled()  # noqa: SLF001 - the settle time has passed
    assert queue.pending == 1 and queue.waiting_for("v3")
    queue.cancel()
