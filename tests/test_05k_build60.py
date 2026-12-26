"""05K after the build60 diagnosis on the test PC: a real model reply was rejected (INVENTED_SOURCE: a
run UUID among the facts and the engineering note K-F_ALPHA among the sources), "124 % of the limit
used" was written as "exceeds the limit by 124 %", and the second question failed with AI_LOW_MEMORY in
0.2 s while the unloaded model's memory was being given back. No real model: scripted local fakes."""

from __future__ import annotations

import json
import re

import pytest

from gearinspect.ai import assistant
from gearinspect.ai.ollama import OllamaProvider
from gearinspect.ai.provider import AIError
from gearinspect.ai.settings import AISettings
from gearinspect.ai.tools import SourceBook, ToolResult
from gearinspect.app.assistant_data import AssistantData
from test_ai import FakeOllama

# The reply of the real model (build60 diagnosis, synthetic data), word for word
REAL_REPLY = {"action": "answer", "kind": "data",
              "answer": "İnceleme gerekçesi, cihazın 'OK' verirken yazılımın diş 8 sağ yanakta F_ALPHA "
                        "parametresinde 10 µm üst limitin %124'ünü aştığını tespit etmesidir.",
              "facts": ["c051fa4d-d141-4233-b624-5bf077814c0f"], "source_ids": ["R1", "K-F_ALPHA"]}
VALID = {"action": "answer", "kind": "data",
         "answer": "Diş 8 sağ yanakta F_ALPHA sınırın %124'ünü kullanıyor, yani sınırı %24 aşıyor; cihaz ise "
                   "bu ölçüme OK vermiş.",
         "facts": ["R1"], "source_ids": ["S1"], "note_ids": ["K-F_ALPHA"],
         "interpretation": ["Aşım tek dişin tek yanağında; karşı yanak sınırın %75'inde."],
         "hypotheses": ["Profil eğimi baskınsa takım profili veya tezgâh ayarı olası bir nedendir."],
         "checks": ["Aynı dişin profil eğimi ve biçim sonuçlarını karşılaştırın."]}


@pytest.fixture
def summary(s2_context, write_report):
    ctx, service = s2_context
    path = write_report("disagreement", "tr")
    target = path.with_name("disagreement.pdf")
    path.rename(target)
    run_id = str(service.analyze_pdf(target).run.id)
    book = SourceBook()
    with AssistantData(ctx.paths.database_file, "tr") as data:
        args, d = data.run("get_run_summary", {"run_id": run_id}, book)
    return service, run_id, book, [ToolResult("get_run_summary", args, d, book.all())]


def _check(reply, summary_):
    _service, _run, book, results = summary_
    stats: dict = {}
    return assistant.validate(reply, results, book, "Neden inceleme gerekli?", (), stats), stats


# -- sources ------------------------------------------------------------------------------------
def test_the_real_reply_is_rejected_for_the_uuid_and_the_misread_percentage_not_for_the_note(summary):
    problems, stats = _check(REAL_REPLY, summary)
    assert "INVENTED_SOURCE" in problems and "PERCENT_MISREAD" in problems
    assert stats["rejected_ids"] == ["c051fa4d-d141-4233-b624-5bf077814c0f"]  # K-F_ALPHA was given: not invented


def test_valid_content_with_a_presented_note_is_accepted(summary):
    problems, _stats = _check(VALID, summary)
    assert problems == []
    # a presented note written among the sources is moved, not rejected
    problems, _stats = _check({**VALID, "source_ids": ["S1", "K-F_ALPHA"], "note_ids": []}, summary)
    assert problems == []


@pytest.mark.parametrize("note", ["K-XYZ", "K-PITCH"])  # invented / in the knowledge base but not given
def test_notes_not_given_to_the_model_are_rejected(summary, note):
    problems, stats = _check({**VALID, "note_ids": [note]}, summary)
    assert problems == ["INVENTED_SOURCE"] and stats["rejected_ids"] == [note]
    problems, _stats = _check({**VALID, "checks": [f"{note} notuna göre ölçümü tekrarlayın."]}, summary)
    assert "INVENTED_SOURCE" in problems


def test_a_note_is_no_measurement_evidence(summary):
    problems, _stats = _check({**VALID, "facts": [], "source_ids": [], "note_ids": ["K-F_ALPHA"]}, summary)
    assert "NO_SOURCES" in problems


@pytest.mark.parametrize("text,problem", [
    ("F_ALPHA sınırı %87 aşıyor.", "UNGROUNDED_NUMBER"),  # never part of a date or time in the data
    ("F_ALPHA değeri 13.4 µm.", "UNGROUNDED_NUMBER"),
    ("F_ALPHA sınırı %124 oranında aşıyor.", "PERCENT_MISREAD"),
    ("F_ALPHA exceeds its upper limit by 124 %.", "PERCENT_MISREAD"),
    ("F_ALPHA is 124% above the limit.", "PERCENT_MISREAD"),
])
def test_wrong_numbers_and_the_limit_use_read_as_excess_are_rejected(summary, text, problem):
    problems, _stats = _check({**VALID, "answer": text}, summary)
    assert problem in problems


@pytest.mark.parametrize("text", [
    "F_ALPHA sınırın %124'ünü kullanıyor; sınır %24 aşılmış.",
    "F_ALPHA uses 124 % of its limit, 24 % beyond it.",
    "F_ALPHA sınırın %124'üne ulaşarak sınırı aşıyor.",
])
def test_limit_use_and_excess_written_correctly_are_accepted(summary, text):
    problems, _stats = _check({**VALID, "answer": text}, summary)
    assert problems == []


def test_the_program_shows_limit_use_and_excess_separately(summary):
    _service, _run, book, results = summary
    row = results[0].data["not_ok_results"][0]
    assert (row["limit_used_percent"], row["beyond_limit_percent"]) == (124, 24)
    near = results[0].data["highest_limit_use_ok_results"][0]
    assert near["limit_used_percent"] == 100 and near["beyond_limit_percent"] is None
    line = assistant._fact_line("R1", book, results, assistant.Translator("tr"))  # noqa: SLF001
    assert "sınır kullanımı %124" in line and "sınırın %24 üzerinde" in line


# -- what the model is given ----------------------------------------------------------------------
class Recorder:
    model = name = "m"

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests: list[tuple[str, str, dict]] = []

    def generate_json(self, system, prompt, schema, cancel=None):
        self.requests.append((system, prompt, schema))
        return self.replies.pop(0)


def test_a_question_about_the_selected_analysis_gets_only_findings_without_ids_or_tools(summary):
    service, run_id, _book, _results = summary
    model = Recorder({"select": []})
    with AssistantData(service._paths.database_file, "tr") as data:  # noqa: SLF001
        answer = assistant.ask("Neden inceleme gerekli?", scope_part=None, scope_run=run_id, run_tool=data.run,
                               provider=model, tr=assistant.Translator("tr"),
                               history=(("Hangi ölçüm kritik?", "uzun bir cevap " * 40),))
    system, prompt, schema = model.requests[0]
    assert answer.origin == "AI:m", answer.fallback_reason
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}", prompt)  # no UUID anywhere
    assert "TOOLS (JSON)" not in prompt and "uzun bir cevap" not in prompt and "disagreement.pdf" not in prompt
    assert system == assistant._SYSTEM_SELECT and set(schema["properties"]) == {"select"}  # noqa: SLF001
    sections = dict(answer.sections)
    assert {"facts", "assessment", "checks"} <= set(sections) and "hypotheses" not in sections


def test_the_real_rejected_reply_cannot_reach_an_analysis_answer(summary):
    service, run_id, _book, _results = summary
    model = Recorder(REAL_REPLY)
    with AssistantData(service._paths.database_file, "tr") as data:  # noqa: SLF001
        answer = assistant.ask("Neden inceleme gerekli?", scope_part=None, scope_run=run_id, run_tool=data.run,
                               provider=model, tr=assistant.Translator("tr"))
    assert answer.origin == "DETERMINISTIC" and answer.fallback_reason == "AI_ANSWER_REJECTED:SCHEMA"
    assert "c051fa4d" not in answer.text and "c051fa4d" in answer.rejected


def test_the_model_names_an_analysis_by_its_source_id(s2_context, write_report):
    ctx, service = s2_context
    service.analyze_pdf(write_report("nok", "tr"))

    class Tools(Recorder):
        def generate_json(self, system, prompt, schema, cancel=None):
            self.requests.append((system, prompt, schema))
            if "get_run_summary" not in prompt.split("TOOL RESULTS SO FAR", 1)[1]:
                if '"runs"' not in prompt:
                    return {"action": "tool", "tool": "find_runs", "arguments": {"limit": 5}}
                src = re.search(r'"source":"(S\d+)"', prompt).group(1)
                return {"action": "tool", "tool": "get_run_summary", "arguments": {"run_id": src}}
            return {"action": "answer", "kind": "data", "answer": "Bulgular aşağıda.", "facts": ["R1"]}

    model = Tools()
    with AssistantData(ctx.paths.database_file, "tr") as data:
        answer = assistant.ask("Son analizde ne var?", scope_part=None, run_tool=data.run, provider=model,
                               tr=assistant.Translator("tr"))
    assert [c.status for c in answer.calls] == ["OK", "OK"] and answer.origin == "AI:m", answer.fallback_reason
    assert not any(re.search(r"[0-9a-f]{8}-[0-9a-f]{4}", p) for _s, p, _sc in model.requests)


# -- memory after an unload -------------------------------------------------------------------------
@pytest.fixture
def fake():
    f = FakeOllama()
    f.reply = lambda body: json.dumps({"x": "y"})
    f.models[0]["size"] = 3_400_000_000
    yield f
    f.close()


def test_memory_given_back_after_an_unload_is_waited_for(fake, monkeypatch):
    monkeypatch.setattr("gearinspect.ai.ollama.MEMORY_POLL_S", 0.05)
    first = OllamaProvider(fake.endpoint, "qwen-test:4b")
    first.release(wait=True)
    free = iter([2000.0, 2500.0, 5300.0])
    second = OllamaProvider(fake.endpoint, "qwen-test:4b")
    second.available_memory = lambda: next(free)
    second.generate_json("s", "p", {"type": "object"})
    log = second.memory_log
    assert log[-1]["result"] == "OK" and log[-1]["checks"] == 3 and log[-1]["needed_mb"] == 3912
    assert log[-1]["loaded"] is False and log[-1]["release_age_s"] is not None
    assert second.calls[-1]["result"] == "OK" and second.calls[-1]["memory"]["free_mb"] == 5300


def test_the_memory_guard_still_refuses(fake, monkeypatch):
    monkeypatch.setattr("gearinspect.ai.ollama.MEMORY_POLL_S", 0.05)
    monkeypatch.setattr("gearinspect.ai.ollama.MEMORY_SETTLE_S", 0.3)
    first = OllamaProvider(fake.endpoint, "qwen-test:4b")
    first.release(wait=True)
    second = OllamaProvider(fake.endpoint, "qwen-test:4b")
    second.available_memory = lambda: 2000.0
    with pytest.raises(AIError) as exc:
        second.generate_json("s", "p", {"type": "object"})
    assert exc.value.code == "AI_LOW_MEMORY" and "after waiting" in str(exc.value)
    assert second.memory_log[-1]["checks"] > 1 and second.calls[-1]["result"] == "AI_LOW_MEMORY"
    assert not [r for r in fake.requests if r["path"] == "/api/chat"]  # the model was never asked to load


def test_without_a_recent_unload_low_memory_is_refused_at_once(fake):
    other = OllamaProvider(fake.endpoint, "other-model:1b")  # no unload of this model was requested
    other.available_memory = lambda: 100.0
    fake.models.append({"name": "other-model:1b", "size": 1_000_000_000})
    with pytest.raises(AIError):
        other.generate_json("s", "p", {"type": "object"})
    assert other.memory_log[-1]["checks"] == 1


# -- the short diagnosis ------------------------------------------------------------------------------
def _diag(body):
    prompt = body["messages"][1]["content"]
    if 'Return exactly {"ok": true}' in prompt:
        return json.dumps({"ok": True})
    if 'The user wrote "Merhaba"' in prompt:
        return json.dumps({"action": "answer", "kind": "chat", "answer": "Merhaba."})
    return json.dumps(REAL_REPLY, ensure_ascii=False)  # always the real model's rejected reply


def test_diagnosis_reports_the_rejected_reply_and_memory_per_call(tmp_path, fake):
    from gearinspect.app import ai_diagnose

    fake.reply = _diag
    fake.select = lambda body: json.dumps(REAL_REPLY, ensure_ascii=False)  # ignores the schema
    root = tmp_path / "root"
    AISettings(enabled=True, endpoint=fake.endpoint, model="qwen-test:4b").save(root)
    report = ai_diagnose.run_diagnosis(root, workdir=tmp_path / "w", progress=lambda *_: None)
    steps = {s.id: s for s in report.steps}
    assert steps["plain_call"].ok and steps["schema_call"].ok
    for sid in ("question_1", "question_2", "commentary"):
        step = steps[sid]
        assert not step.ok and "SCHEMA" in step.detail
        assert "c051fa4d" in step.data["rejected_reply"] and len(step.data["calls"]) == 1
        assert all("free_mb" in (c["memory"] or {}) or c["memory"] is None for c in step.data["calls"])
    md = ai_diagnose.write_report(report, tmp_path / "d.json").with_suffix(".md").read_text(encoding="utf-8")
    assert "Model çağrıları" in md and "commentary" in md


def test_diagnosis_schema_call_checks_the_content(tmp_path, fake):
    from gearinspect.app import ai_diagnose

    fake.reply = lambda body: json.dumps({"action": "tool", "tool": "x"}) if "Merhaba" in \
        body["messages"][1]["content"] else _diag(body)
    root = tmp_path / "root"
    AISettings(enabled=True, endpoint=fake.endpoint, model="qwen-test:4b").save(root)
    report = ai_diagnose.run_diagnosis(root, workdir=tmp_path / "w", progress=lambda *_: None)
    step = next(s for s in report.steps if s.id == "schema_call")
    assert not step.ok and "action is not answer" in step.detail and "answer is empty" in step.detail


def test_the_search_model_makes_room_for_the_chat_model(fake, monkeypatch):
    """Final round: with little memory the two models take turns instead of failing with AI_LOW_MEMORY."""
    from gearinspect.ai import ollama

    monkeypatch.setattr(ollama, "MEMORY_POLL_S", 0.02)
    searching = ("127.0.0.1", OllamaProvider(fake.endpoint, "x").port, "bge-m3:latest")
    monkeypatch.setattr(ollama, "_IN_USE", {searching})
    monkeypatch.setattr(ollama, "_LAST_RELEASE", {})
    free = iter([3000.0, 3200.0, 5300.0])
    chat = OllamaProvider(fake.endpoint, "qwen-test:4b")
    chat.available_memory = lambda: next(free)
    chat.generate_json("s", "p", {"type": "object"})
    unloaded = next(e for e in chat.memory_log if e["result"] == "UNLOADED_OTHER_MODEL")
    assert unloaded["models"] == ["bge-m3:latest"] and chat.memory_log[-1]["result"] == "OK"
    assert searching not in ollama._IN_USE  # noqa: SLF001
