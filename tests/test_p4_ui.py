"""P4 analysis detail: device information, the three views per measurement, corrections that open the
new analysis version with feedback, bulk confirmation and a tooth number per column (synthetic data)."""

from __future__ import annotations

from uuid import UUID

import pytest

from gearinspect.app import measurement_view as mv
from gearinspect.localization import Translator
from gearinspect.ui.history import RESULT_COLUMNS


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _page(service, language="tr"):
    from gearinspect.ui.history import HistoryPage

    page = HistoryPage(Translator(language), service)
    page.retranslate()
    page.reload()
    return page


def _col(key):
    return RESULT_COLUMNS.index(key)


def _row_of(page, obs_id):
    t = page.results_table
    return next(i for i in range(t.rowCount()) if t.item(i, 0).data(256) == obs_id)  # Qt.UserRole


def test_detail_separates_device_information_and_never_shows_raw_codes(s2_context, write_report, qapp):
    _, service = s2_context
    run = service.analyze_pdf(write_report("nok", "tr"), brand="GLEASON").run
    page = _page(service)
    page.select_run(str(run.id))
    text = page.summary.text()
    assert "Seçilen cihaz markası: Gleason" in text
    assert "Rapordan tespit edilen marka: Rapordan belirlenemedi · Model: Rapordan belirlenemedi" in text
    assert "Programın kararı (rapor limitleri):" in text and "Sayısal karşılaştırma (bilgi amaçlı" in text
    assert "UNKNOWN" not in text and "BİLİNMİYOR" not in text
    assert page.cards["device"].value.text() in ("Rapordan belirlenemedi", "OK", "NOK")


def test_each_row_shows_numeric_result_data_state_and_final_decision(s2_context, write_report, qapp):
    _, service = s2_context
    run = service.analyze_pdf(write_report("nok", "tr")).run
    page = _page(service)
    page.select_run(str(run.id))
    views = {v.observation_id: v for v in service.measurement_views(str(run.id))}
    t = page.results_table
    assert t.horizontalHeaderItem(_col("results.col.numeric")).text() == "Sayısal sonuç"
    for i in range(t.rowCount()):
        v = views[t.item(i, 0).data(256)]
        numeric = t.item(i, _col("results.col.numeric")).text()
        assert numeric == Translator("tr").t("numeric." + v.numeric)
        assert t.item(i, _col("results.col.final")).text() == Translator("tr").t("final." + v.final)
        if v.usage_pct is not None:
            assert t.item(i, _col("results.col.usage")).text() == f"%{v.usage_pct}"
    s = mv.summarise(list(views.values()))
    assert f"{s.within} tolerans içinde · {s.outside} tolerans dışında" in page.summary.text()


def test_correcting_a_tooth_number_opens_the_new_version_with_feedback(s2_context, write_report, qapp):
    _, service = s2_context
    run = service.analyze_pdf(write_report("nok", "tr")).run
    page = _page(service)
    page.select_run(str(run.id))
    page.results_table.selectRow(0)
    old_obs = page._selected_obs
    before = page._observation()
    new_id = page.apply_changes({"tooth": (before["tooth"] or 0) + 40}, author="Ayşe", reason="baskıdan")
    assert new_id and new_id != str(run.id) and page._selected_id == new_id
    assert service.run_snapshot(str(run.id)) is not None  # the earlier version is kept
    o = page._observation()
    assert o is not None and o["id"] != old_obs and o["tooth"] == (before["tooth"] or 0) + 40
    row = _row_of(page, o["id"])
    assert page.results_table.item(row, _col("results.col.tooth")).text() == str(o["tooth"])
    assert page.message.text().startswith("Düzeltme kaydedildi.") and "önceki sürüm korunuyor" in page.message.text()
    assert "Sayısal değer" in page.message.text()


def test_confirming_shows_what_the_final_decision_still_needs(s2_context, write_report, qapp):
    from dataclasses import replace

    from gearinspect.domain.enums import VerificationState

    _, service = s2_context
    run = service.analyze_pdf(write_report("nok", "tr")).run
    # an OCR-like candidate without a tooth number, saved as a new run of the same chain
    target = next(o for o in run.observations if o.tooth is not None and o.value is not None)
    changed = replace(target, tooth=None, verification_state=VerificationState.CANDIDATE)
    from gearinspect.app.drawings import rerun

    candidate = rerun(service.repository, run, tuple(changed if o.id == target.id else o for o in run.observations))
    service.repository.save_run(candidate)
    page = _page(service)
    page.select_run(str(candidate.id))
    page.results_table.selectRow(_row_of(page, str(target.id)))
    new_id = page.apply_review("confirm", {"author": "Ayşe", "reason": "baskıyla aynı"})
    assert new_id and page._selected_id == new_id
    msg = page.message.text()
    assert msg.startswith("Ölçüm doğrulandı.") and "Nihai karar için eksik: diş numarası eksik" in msg
    row = _row_of(page, page._selected_obs)
    assert page.results_table.item(row, _col("results.col.data")).text().startswith("Kullanıcı doğruladı")
    assert page.results_table.item(row, _col("results.col.final")).text() == "İnceleme gerekli"


def test_bulk_confirm_previews_and_leaves_unread_values_out(s2_context, write_report, qapp):
    _, service = s2_context
    run = service.analyze_pdf(write_report("nok", "tr")).run
    page = _page(service)
    page.select_run(str(run.id))
    ids = [o["id"] for o in page._snapshot["observations"]]
    ok, left = page.bulk_preview(ids)
    assert {o["id"] for o in ok} | {o["id"] for o in left} == set(ids)
    assert all(o["value"] is not None for o in ok) and all(o not in ok for o in left)
    if not ok:
        return
    new_id = page.confirm_many([o["id"] for o in ok], author="Ayşe", reason="kontrol edildi")
    assert new_id and page._selected_id == new_id
    snap = service.run_snapshot(new_id)
    states = {o["id"]: o["verification_state"] for o in snap["observations"]}
    assert sum(1 for s in states.values() if s == "HUMAN_VERIFIED") >= len(ok)
    assert page.message.text().startswith(f"{len(ok)} ölçüm doğrulandı.")


def test_tooth_button_needs_a_known_position(s2_context, write_report, qapp):
    _, service = s2_context
    run = service.analyze_pdf(write_report("nok", "tr")).run
    page = _page(service)
    page.select_run(str(run.id))
    page.results_table.selectRow(0)
    o = page._observation()
    mates = service.column_mates(str(run.id), UUID(o["id"]))
    assert page.assign_tooth_button.isEnabled() == (o["scope"] == "TOOTH" and bool(o["evidence"]))
    assert all(isinstance(m, str) for m in mates)


def test_gear_value_dialog_opens(qapp):
    """Regression: the drawing gear-data dialog referred to a name it does not have (04F)."""
    from gearinspect.ui.dialogs import GearValueDialog

    dialog = GearValueDialog(Translator("tr"), "z: 31", None)
    assert dialog.windowTitle()


def test_answer_details_are_folded_under_the_bubble(s2_context, qapp):
    """P4: the bubble shows the main part; reasons, records and notes open on request."""
    from gearinspect.ai.assistant import AssistantAnswer
    from gearinspect.ui.assistant_page import AssistantPage, Turn

    _, service = s2_context
    page = AssistantPage(Translator("tr"), service)
    answer = AssistantAnswer("Ana yanıt\n\nGerekçe", (), "DETERMINISTIC", (), "AI_UNAVAILABLE",
                             main_text="Ana yanıt", details_text="Gerekçe")
    page._turns = [Turn("Neden?", "", answer)]  # noqa: SLF001
    page._render_chat()  # noqa: SLF001
    page.show()
    assert page.bubbles[1].text() == "Ana yanıt"
    [toggle] = page.details_toggles
    details = [w for w in page.findChildren(type(page.bubbles[1])) if w.text() == "Gerekçe"]
    assert len(details) == 1 and not details[0].isVisible() and toggle.text() == "Kaynaklar ve ayrıntılar"
    toggle.click()
    assert details[0].isVisible() and toggle.text() == "Ayrıntıları gizle"
