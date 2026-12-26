"""05K: analysis interpretation - limit usage, knowledge base, claim-record binding, labels, stored
commentary, settings and the UI entry points. No real model: a scripted local fake answers."""

from __future__ import annotations

import json
import re
import sqlite3
from decimal import Decimal

import pytest
from sqlalchemy.exc import DBAPIError

from gearinspect.ai import assistant, guard, knowledge
from gearinspect.ai.explanation import _short_ids_out
from gearinspect.ai.settings import AISettings
from gearinspect.ai.tools import SourceBook, ToolError, ToolResult
from gearinspect.analytics.limit_usage import limit_usage
from gearinspect.app.assistant_data import AssistantData
from gearinspect.domain.enums import LimitType
from gearinspect.domain.models import Bound
from gearinspect.domain.quantities import Quantity
from gearinspect.localization import Translator
from test_ai import FakeOllama


def _q(v: str, unit: str = "µm") -> Quantity:
    return Quantity.of(v, unit)


# -- limit usage ----------------------------------------------------------------------------------
@pytest.mark.parametrize("value,bound,percent,side,reason", [
    ("8", Bound(limit_type=LimitType.UPPER_ONLY, lower=None, upper=_q("10")), 80, "UPPER", None),
    ("12.4", Bound(limit_type=LimitType.UPPER_ONLY, lower=None, upper=_q("10")), 124, "UPPER", None),
    ("-9", Bound(limit_type=LimitType.INTERVAL, lower=_q("-10"), upper=_q("10")), 90, "LOWER", None),
    ("5", Bound(limit_type=LimitType.INTERVAL, lower=_q("0"), upper=_q("10")), 0, None, None),  # the middle of the tolerance
    ("9", Bound(limit_type=LimitType.INTERVAL, lower=_q("0"), upper=_q("10")), 80, "UPPER", None),
    ("3", Bound(limit_type=LimitType.LOWER_ONLY, lower=_q("1"), upper=None), None, None, "LIMIT_TYPE_NOT_APPLICABLE"),
    ("3", Bound(limit_type=LimitType.UNKNOWN, lower=None, upper=None), None, None, "LIMIT_TYPE_NOT_APPLICABLE"),
    ("-3", Bound(limit_type=LimitType.UPPER_ONLY, lower=None, upper=_q("10")), None, None, "NEGATIVE_MAGNITUDE"),
    ("3", Bound(limit_type=LimitType.UPPER_ONLY, lower=None, upper=_q("0")), None, None, "LIMIT_NOT_POSITIVE"),
    ("3", Bound(limit_type=LimitType.INTERVAL, lower=_q("5"), upper=_q("5")), None, None, "LIMIT_NOT_POSITIVE"),
])
def test_limit_usage_respects_limit_type_and_never_invents_a_limit(value, bound, percent, side, reason):
    u = limit_usage(_q(value), bound)
    assert (u.percent, u.side, u.reason) == (percent, side, reason)


def test_limit_usage_needs_the_same_unit_and_a_value():
    assert limit_usage(_q("3", "°"), Bound(limit_type=LimitType.UPPER_ONLY, lower=None, upper=_q("10"))).reason == "UNIT_MISMATCH"
    assert limit_usage(None, Bound(limit_type=LimitType.UPPER_ONLY, lower=None, upper=_q("10"))).reason == "VALUE_OR_LIMIT_MISSING"


# -- knowledge base -------------------------------------------------------------------------------
def test_knowledge_base_entries_are_qualitative_and_say_where_they_come_from():
    kb = knowledge.load()
    assert kb["entries"]
    for e in kb["entries"]:
        assert e["status"] in kb["statuses"], e["id"]
        for field in ("source", "scope", "meaning"):
            assert e[field]["tr"] and e[field]["en"], (e["id"], field)
        for field in ("possible_causes", "checks"):
            assert e[field] and all(item["tr"] and item["en"] for item in e[field]), (e["id"], field)
        text = json.dumps(e, ensure_ascii=False)
        # no tolerance, formula or clause number is stored as knowledge (rule 1)
        assert not re.search(r"\d", text.replace(e["id"], "")), e["id"]
        assert not guard.standard_refs(text), e["id"]


def test_notes_for_parameters_and_reasons_are_labelled_unreviewed():
    notes = knowledge.notes_for(["F_ALPHA"], ["DEVICE_DISAGREEMENT"], "tr")
    ids = [n["note_id"] for n in notes]
    assert "K-F_ALPHA" in ids and "K-DEVICE_DISAGREEMENT" in ids
    assert all(n["status"] == "DRAFT_UNREVIEWED" and n["status_text"] for n in notes)
    assert knowledge.notes_for(["NOT_A_PARAMETER"], [], "en") == []


# -- standard references --------------------------------------------------------------------------
def test_unverified_standard_references_are_marked_not_removed():
    text = "DIN 8675 madde 4.2 bunu söyler; ISO 1328-1 de geçer."
    marked = guard.mark_unverified_refs(text, set(), "[doğrulanmamış referans]")
    assert marked.count("[doğrulanmamış referans]") == 2 and "DIN 8675 madde 4.2 [doğrulanmamış" in marked
    known = guard.normalized_refs(["ISO 1328-1"])
    assert guard.mark_unverified_refs("ISO 1328-1", known, "[x]") == "ISO 1328-1"


# -- binding: a claim must belong to the record it names ---------------------------------------------
RUN_A, RUN_B = "0a000000-0000-4000-8000-000000000001", "0b000000-0000-4000-8000-000000000002"


def _two_runs():
    book = SourceBook()
    a = book.add("RUN", RUN_A, "nok.pdf")
    b = book.add("RUN", RUN_B, "missing.pdf")
    data = {"matching": 2, "shown": 2, "runs": [
        {"source": a, "run_id": RUN_A, "file": "nok.pdf", "program_verdict": "NOK"},
        {"source": b, "run_id": RUN_B, "file": "missing.pdf", "program_verdict": "INSUFFICIENT_DATA"}]}
    return [ToolResult("find_runs", {}, data, book.all())], book


@pytest.mark.parametrize("text,ok", [
    ("nok.pdf: NOK. missing.pdf: INSUFFICIENT_DATA.", True),
    ("nok.pdf is NOK; missing.pdf has INSUFFICIENT_DATA (missing parameters).", True),
    ("nok.pdf: NOK. missing.pdf: NOK.", False),  # build57 D1: the incomplete report listed as NOK
    ("missing.pdf NOK sonucunu verdi.", False),
])
def test_a_verdict_must_belong_to_the_record_it_is_written_for(text, ok):
    results, book = _two_runs()
    problems = assistant.validate({"answer": text, "source_ids": ["S1", "S2"], "kind": "data"}, results, book, "q")
    assert ("MISATTRIBUTED_FACT" not in problems) is ok, problems


def test_examples_must_not_carry_record_data_but_general_answers_may_calculate():
    results, book = _two_runs()
    reply = {"answer": "nok.pdf: NOK.", "source_ids": ["S1"], "kind": "data",
             "examples": ["Örnek: nok.pdf değeri NOK"]}
    assert "EXAMPLE_MIXED_WITH_RECORDS" in assistant.validate(reply, results, book, "q")
    general = {"answer": "Örneğin sınır 10 µm ve değer 8 µm ise kullanım 8/10 = %80 olur.", "kind": "general",
               "examples": ["Temsili: 12 µm / 10 µm = %120."], "source_ids": []}
    assert assistant.validate(general, [], SourceBook(), "Sınır kullanımı nasıl hesaplanır?") == []


# -- labels instead of internal ids ---------------------------------------------------------------
def test_explanation_names_results_instead_of_cutting_ids_out():
    names = {"R1": "F_ALPHA diş 8 Sağ", "R2": "FH_ALPHA diş 8 Sol"}
    out = _short_ids_out("R1 ve R2 sonuçlarında limit aşıldı. F_ALPHA (R1) yüksek.", names)
    assert out == "F_ALPHA diş 8 Sağ ve FH_ALPHA diş 8 Sol sonuçlarında limit aşıldı. F_ALPHA yüksek."
    assert not re.search(r"\bR\d\b", out)


# -- analysis scope -------------------------------------------------------------------------------
@pytest.fixture
def runs(s2_context, write_report):
    ctx, service = s2_context
    out = {}
    for name in ("disagreement", "missing", "nok"):
        path = write_report(name, "tr")
        target = path.with_name(f"{name}.pdf")
        path.rename(target)
        out[name] = str(service.analyze_pdf(target).run.id)
    return ctx, service, out


def test_run_summary_by_short_id_or_file_name_and_one_is_required(runs):
    ctx, _service, ids = runs
    with AssistantData(ctx.paths.database_file, "tr") as data:
        _a, by_short = data.run("get_run_summary", {"run_id": ids["disagreement"][:8]}, SourceBook())
        _a, by_file = data.run("get_run_summary", {"file": "DISAGREEMENT.pdf"}, SourceBook())
        assert by_short["run"]["run_id"] == by_file["run"]["run_id"] == ids["disagreement"]
        row = by_file["not_ok_results"][0]
        assert (row["parameter"], row["verdict"], row["device_result"], row["limit_used_percent"]) == \
            ("F_ALPHA", "REVIEW_REQUIRED", "OK", 124)
        assert by_file["highest_limit_use_ok_results"][0]["limit_used_percent"] == 100
        assert {n["note_id"] for n in by_file["engineering_notes"]} >= {"K-DEVICE_DISAGREEMENT"}
        with pytest.raises(ToolError, match="TOOL_ARGUMENT_MISSING"):
            data.run("get_run_summary", {}, SourceBook())


def test_without_a_model_the_program_explains_why_review_is_needed(runs):
    ctx, service, ids = runs
    answer = service.ask_assistant("Neden inceleme gerekli?", "tr", scope_run=ids["disagreement"])
    assert answer.origin == "DETERMINISTIC"
    keys = [k for k, _lines in answer.sections]
    assert {"reasoning", "facts"} <= set(keys) and not {"kb_causes", "kb_checks"} & set(keys)  # what was asked
    text = answer.text
    assert "DEVICE_DISAGREEMENT" in text or "cihaz" in text.lower()
    assert "Fα (Toplam profil sapması)" in text and "%124" in text.replace(" ", "")  # 05N: symbol and name
    assert "F_ALPHA" not in text
    assert not re.search(r"\b[SR]\d+\b", text)  # internal ids are never shown


def _engineer_reply(body):
    prompt = body["messages"][1]["content"]
    if "TOOL RESULTS SO FAR" in prompt and re.search(r'"ref":\s?"R1"', prompt):
        return json.dumps({
            "action": "answer", "kind": "data",
            "answer": "İnceleme gerekli: program ile cihaz farklı karar verdi.",
            "facts": ["R1"],
            "interpretation": ["Profil toplam sapması sınırın üzerinde; cihaz yine de uygun bildirdi."],
            "hypotheses": ["Cihazda farklı bir sınır veya değerlendirme aralığı kullanılmış olabilir."],
            "uncertainties": ["Cihazın hangi sınırı kullandığı raporda yok."],
            "checks": ["Cihazın değerlendirme ayarlarını ve sınır kaynağını kontrol edin."],
            "source_ids": ["S1", "S2"]}, ensure_ascii=False)
    return json.dumps({"action": "answer", "kind": "chat", "answer": "Merhaba."})


@pytest.fixture
def fake():
    f = FakeOllama()
    f.models[0]["digest"] = "sha256:abcdef1234567890"
    yield f
    f.close()


def test_scoped_question_gets_separated_facts_hypotheses_and_checks(runs, fake):
    ctx, service, ids = runs
    service.save_ai_settings(AISettings(enabled=True, endpoint=fake.endpoint, model="qwen-test:4b"))
    fake.reply = _engineer_reply
    answer = service.ask_assistant("Neden inceleme gerekli?", "tr", scope_run=ids["disagreement"])
    assert answer.origin == "AI:qwen-test:4b", answer.fallback_reason
    keys = [k for k, _l in answer.sections]
    assert keys.index("assessment") < keys.index("checks") < keys.index("facts") and "hypotheses" not in keys
    assert "Fα (Toplam profil sapması)" in answer.text and not re.search(r"\b[SR]\d+\b", answer.text)
    assert "F_ALPHA" not in answer.text  # 05N: the model wrote the id; the person reads symbol and name
    prompt = [r for r in fake.requests if r["path"] == "/api/chat"][0]["body"]["messages"][1]["content"]
    assert "FINDINGS:" in prompt and "disagreement.pdf" not in prompt and "get_run_summary" not in prompt


# -- stored commentary ----------------------------------------------------------------------------
def test_commentary_is_stored_with_model_digest_prompt_and_sources(runs, fake):
    ctx, service, ids = runs
    service.save_ai_settings(AISettings(enabled=True, endpoint=fake.endpoint, model="qwen-test:4b"))
    fake.reply = _engineer_reply
    run = ids["disagreement"]
    first = service.comment_on_run(run, "tr", trigger="MANUAL", author="Ayşe")
    assert first.status == "DONE" and first.origin == "AI:qwen-test:4b"
    assert (first.model, first.model_digest, first.prompt_version) == \
        ("qwen-test:4b", "sha256:abcdef1234567890", assistant.PROMPT_VERSION)
    assert first.sources and first.sections and first.author == "Ayşe" and first.settings["keep_alive"] == "0"
    second = service.comment_on_run(run, "tr", trigger="MANUAL", author="Ayşe")
    stored = service.run_commentaries(run)
    assert [c.id for c in stored] == [first.id, second.id]  # earlier comments stay readable
    assert service.run_commentaries(ids["nok"]) == []  # a comment belongs to one analysis version
    # the verdicts are untouched
    assert service.get_run(run).scoped_verdict.verdict.value == "REVIEW_REQUIRED"
    with sqlite3.connect(ctx.paths.database_file) as conn:
        for sql in ("UPDATE ai_commentaries SET text='x'", "DELETE FROM ai_commentaries"):
            with pytest.raises(sqlite3.DatabaseError, match="append-only"):
                conn.execute(sql)


def test_commentary_without_model_or_memory_is_stored_as_skipped(runs, fake, monkeypatch):
    _ctx, service, ids = runs
    off = service.comment_on_run(ids["missing"], "tr", trigger="AUTO", author="automatic")
    assert (off.status, off.reason, off.origin) == ("SKIPPED", "AI_UNAVAILABLE", "DETERMINISTIC")
    assert off.text  # the program's own summary
    service.save_ai_settings(AISettings(enabled=True, endpoint=fake.endpoint, model="qwen-test:4b"))
    from gearinspect.ai.ollama import OllamaProvider
    from gearinspect.ai.provider import AIError

    def low(self):
        raise AIError("AI_LOW_MEMORY", "100 MB free")

    monkeypatch.setattr(OllamaProvider, "check_memory", low)
    skipped = service.comment_on_run(ids["missing"], "tr", trigger="AUTO", author="automatic")
    assert skipped.status == "SKIPPED" and skipped.reason.startswith("AI_LOW_MEMORY")
    assert not [r for r in fake.requests if r["path"] == "/api/chat"]  # the model was never asked
    assert len(service.run_commentaries(ids["missing"])) == 2


def test_migration_0009_is_additive_and_downgradable(runs):
    from gearinspect.app.backup import db_digest
    from gearinspect.persistence.database import current_revision, head_revision
    from test_05c_drawings_page import _alembic

    ctx, service, ids = runs
    service.comment_on_run(ids["nok"], "en", trigger="MANUAL", author="x")
    assert current_revision(ctx.engine) == head_revision() == "0011_standard_rules"
    before = {k: v for k, v in db_digest(ctx.paths.database_file).items()
              if not k.startswith(("kb_", "library_settings", "standard_")) and k not in {"ai_commentaries", "alembic_version"}}
    _alembic(ctx.engine, "downgrade", "0008_reference_archive")
    after = db_digest(ctx.paths.database_file)
    assert "ai_commentaries" not in after
    assert {k: v for k, v in after.items() if k != "alembic_version"} == before
    _alembic(ctx.engine, "upgrade", "head")
    assert service.run_commentaries(ids["nok"]) == []
    with pytest.raises(DBAPIError):
        with ctx.engine.begin() as conn:
            service.comment_on_run(ids["nok"], "en", trigger="MANUAL", author="x")
            conn.exec_driver_sql("DELETE FROM ai_commentaries")


# -- settings -------------------------------------------------------------------------------------
def test_new_installations_unload_the_model_and_comment_automatically(tmp_path):
    s = AISettings()
    assert s.keep_alive == "0" and s.auto_commentary is True  # P5: on unless switched off
    (tmp_path / "settings").mkdir()
    (tmp_path / "settings" / "ai.json").write_text(json.dumps({"enabled": True, "auto_commentary": "yes"}))
    assert AISettings.load(tmp_path).auto_commentary is True
    # a file written before P5 holds the old default "off"; a choice saved since then is kept
    (tmp_path / "settings" / "ai.json").write_text(json.dumps({"enabled": True, "auto_commentary": False}))
    assert AISettings.load(tmp_path).auto_commentary is True
    AISettings(enabled=True, auto_commentary=False, auto_commentary_set=True).save(tmp_path)
    assert AISettings.load(tmp_path).auto_commentary is False


# -- UI -------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_settings_page_warns_about_unsaved_ai_changes(qapp, s2_context):
    from gearinspect.ui.main_window import SettingsPage

    ctx, service = s2_context
    page = SettingsPage(Translator("tr"), str(ctx.paths.root), "x", service)
    page.retranslate()
    page.show()
    page._load_ai_settings()  # noqa: SLF001
    assert not page.ai_unsaved_changes() and page.ai_unsaved.isHidden()
    page.ai_unload.setCurrentIndex(page.ai_unload.findData("15m"))
    assert page.ai_unsaved_changes() and not page.ai_unsaved.isHidden()
    assert "Kaydet" in page.ai_unsaved.text()
    page.ai_unload.setCurrentIndex(page.ai_unload.findData("0"))
    assert page.ai_unsaved.isHidden()
    page.close()


def test_analysis_detail_commentary_tab_and_ask_the_assistant(qapp, runs, fake):
    from gearinspect.ui import main_window as mw

    ctx, service, ids = runs
    service.save_ai_settings(AISettings(enabled=True, endpoint=fake.endpoint, model="qwen-test:4b"))
    fake.reply = _engineer_reply
    w = mw.MainWindow(Translator("tr"), service, data_dir=str(ctx.paths.root), schema_version="x")
    try:
        w.open_run(ids["disagreement"])
        panel = w.history.commentary
        assert "henüz" in panel.text.toPlainText()
        task = panel.generate_now()
        assert task is not None and task.wait(15000)
        qapp.processEvents()
        assert "İNCELEME GEREKLİ" in panel.text.toPlainText()
        assert "qwen-test:4b" in panel.meta.text() and assistant.PROMPT_VERSION in panel.meta.text()
        panel.ask.click()
        assert w.stack.currentWidget() is w.assistant
        assert w.assistant.scope.currentData() == "run:" + ids["disagreement"]
        assert "disagreement.pdf" in w.assistant.scope.currentText()
    finally:
        w.history.wait_for_tasks()
        w.close()


def test_automatic_commentary_waits_for_idle_and_reports_a_skip(qapp, runs):
    from gearinspect.ui import main_window as mw

    ctx, service, ids = runs
    service.save_ai_settings(AISettings(enabled=True, endpoint="http://127.0.0.1:9", model="m",
                                        auto_commentary=True))
    w = mw.MainWindow(Translator("tr"), service, data_dir=str(ctx.paths.root), schema_version="x")
    try:
        queue = w.commentary_queue
        busy = {"on": True}
        queue._idle = lambda: not busy["on"]  # noqa: SLF001 - an analysis is running
        assert queue.enqueue(ids["nok"]) and not queue.running and queue.pending == 1
        busy["on"] = False
        task = queue.try_start()
        assert task is not None and task.wait(15000)
        qapp.processEvents()
        stored = service.run_commentaries(ids["nok"])
        assert stored and stored[-1].trigger == "AUTO" and stored[-1].status == "SKIPPED"
        assert "yeniden deneyebilirsiniz" in w.statusBar().currentMessage()
        service.save_ai_settings(AISettings(enabled=True, endpoint="http://127.0.0.1:9", model="m",
                                            auto_commentary=False, auto_commentary_set=True))
        assert not queue.enqueue(ids["missing"])  # switched off in Settings
    finally:
        w.commentary_queue.wait()
        w.close()
