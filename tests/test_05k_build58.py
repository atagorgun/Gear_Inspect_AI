"""05K after build58 (user's Windows check): AI_HTTP_ERROR, the same summary for different questions,
an instant (non-AI) second answer, the program's template instead of the AI commentary, and
"hypotheses_[" in the text. No real model: a scripted local fake runtime."""

from __future__ import annotations

import json
import re
import time

import pytest

from gearinspect.ai import assistant
from gearinspect.ai.ollama import OllamaProvider
from gearinspect.ai.provider import AIError
from gearinspect.ai.settings import AISettings
from test_ai import FakeOllama

SCHEMA = {"type": "object", "properties": {"x": {"type": "string"}}}


@pytest.fixture
def fake():
    f = FakeOllama()
    f.reply = lambda body: json.dumps({"x": "y"})
    yield f
    f.close()


# -- runtime errors ------------------------------------------------------------------------------
def test_runtime_error_text_is_kept_and_memory_errors_are_named(fake):
    p = OllamaProvider(fake.endpoint, "qwen-test:4b")
    fake.chat_errors = [(500, "model requires more system memory (5.1 GiB) than is available (3.2 GiB)")]
    with pytest.raises(AIError) as exc:
        p.generate_json("s", "p", SCHEMA)
    assert exc.value.code == "AI_LOW_MEMORY" and "more system memory" in str(exc.value)
    fake.chat_errors = [(500, "llama runner process has terminated: exit status 2")]
    with pytest.raises(AIError) as exc:
        p.generate_json("s", "p", SCHEMA)
    assert exc.value.code == "AI_HTTP_ERROR" and "llama runner process has terminated" in str(exc.value)
    assert len(p.http_errors) == 2 and "500" in p.http_errors[1]


def test_a_format_error_is_retried_once_with_plain_json(fake):
    p = OllamaProvider(fake.endpoint, "qwen-test:4b")
    fake.chat_errors = [(500, "failed to load grammar from json schema")]
    assert p.generate_json("s", "p", SCHEMA) == {"x": "y"}
    chats = [r["body"] for r in fake.requests if r["path"] == "/api/chat"]
    assert chats[0]["format"] == SCHEMA and chats[1]["format"] == "json" and "think" not in chats[1]
    assert p.last_metrics["format_fallback"] is True and p.format_fallbacks == 1


def test_the_next_question_waits_until_the_model_was_unloaded(fake):
    first = OllamaProvider(fake.endpoint, "qwen-test:4b")
    fake.delay = 0.6  # the unload request takes time
    first.release()
    time.sleep(0.2)  # the unload request has reached the runtime
    fake.delay = 0.0
    second = OllamaProvider(fake.endpoint, "qwen-test:4b")  # a new provider object for the next question
    second.generate_json("s", "p", SCHEMA)
    assert second.last_metrics["waited_for_unload_s"] > 0.2
    paths = [r["path"] for r in fake.requests if r["path"] in ("/api/generate", "/api/chat")]
    assert paths == ["/api/generate", "/api/chat"]  # never at the same time


# -- reply format written into the text -----------------------------------------------------------
@pytest.mark.parametrize("text,leak", [
    ("Olası neden: hypotheses_[takım aşınması]", True),
    ('interpretation: ["profil sapması"]', True),
    ('{"answer": "x"}', True),
    ("checks=[ölçümü tekrarlayın]", True),
    ("Kontroller: aynı dişi tekrar ölçün.", False),
    ("F_ALPHA sağ yanakta sınırın üzerinde; cihaz yine de uygun bildirdi.", False),
    ("Profil eğimi (fHα) ve biçim (ffα) ayrı değerlendirilmeli.", False),
])
def test_field_names_and_json_in_a_text_are_rejected_and_corrected(text, leak):
    reply = {"kind": "general", "answer": "Genel bilgi.", "hypotheses": [text], "source_ids": []}
    problems = assistant.validate(reply, [], assistant.SourceBook(), "q")
    assert ("FORMAT_IN_TEXT" in problems) is leak, problems
    if leak:
        assert assistant.correctable(problems)


def test_the_prompt_shows_no_reply_template_to_copy():
    captured = {}

    class P:
        model = name = "m"

        def generate_json(self, system, prompt, schema, cancel=None):
            captured["prompt"] = prompt
            return {"action": "answer", "kind": "chat", "answer": "Merhaba."}

    assistant.ask("Merhaba", scope_part=None, run_tool=lambda *a: (_ for _ in ()).throw(AssertionError()),
                  provider=P(), tr=assistant.Translator("tr"))
    assert '"hypotheses":[]' not in captured["prompt"] and "never inside a text" in captured["prompt"]


# -- different questions, different answers --------------------------------------------------------
@pytest.fixture
def run(s2_context, write_report):
    ctx, service = s2_context
    path = write_report("disagreement", "tr")
    target = path.with_name("disagreement.pdf")
    path.rename(target)
    return ctx, service, str(service.analyze_pdf(target).run.id)


QUESTIONS = {
    "Neden inceleme gerekli?": ({"reasoning", "facts"}, {"kb_causes", "kb_checks"}),
    "Bu sapmanın olası nedenleri neler?": ({"uncertainties"}, {"kb_causes", "hypotheses", "reasoning"}),
    "Hangi kontroller yapılmalı?": ({"kb_checks"}, {"kb_causes", "reasoning"}),
    # P4: the measurements nearest their limit are the program's short table (no notes, no reasons)
    "Sınıra yakın ölçüm var mı?": ({"table"}, {"kb_causes", "kb_checks", "reasoning", "notes"}),
}


def test_without_a_model_each_question_gets_the_part_it_asks_for(run):
    _ctx, service, run_id = run
    texts = set()
    for question, (present, absent) in QUESTIONS.items():
        answer = service.ask_assistant(question, "tr", scope_run=run_id)
        keys = {k for k, _l in answer.sections}
        assert present <= keys and not absent & keys, (question, keys)
        texts.add(answer.text)
    assert len(texts) == len(QUESTIONS)  # no two questions get the same text
    near = service.ask_assistant("Sınıra yakın ölçüm var mı?", "tr", scope_run=run_id).text
    # 05N: the person reads the symbol and name, never the catalogue id
    assert "Fβ (Toplam helis sapması)" in near and "F_BETA" not in near and "%100" in near.replace(" ", "")


def _model(body):
    prompt = body["messages"][1]["content"]
    if "get_run_summary" not in prompt.split("TOOL RESULTS SO FAR", 1)[1]:
        return json.dumps({"action": "answer", "kind": "chat", "answer": "Merhaba."})
    refs = re.findall(r'"ref":"(R\d+)"', prompt)[:2]
    return json.dumps({"action": "answer", "kind": "data", "answer": "En kritik sonuç ilk bulgudur.",
                       "facts": refs, "source_ids": ["S1"],
                       "interpretation": ["Aşım tek bir yanakta; cihaz ile program aynı sonucu vermiyor."],
                       "hypotheses": ["Takım aşınması veya bağlama hatası olası bir nedendir."],
                       "uncertainties": ["Cihazın değerlendirme ayarı raporda yok."],
                       "checks": ["Aynı dişi doğrulanmış bağlamayla tekrar ölçün."]}, ensure_ascii=False)


def test_engine_reasons_are_not_repeated_under_every_answer(run, fake):
    _ctx, service, run_id = run
    service.save_ai_settings(AISettings(enabled=True, endpoint=fake.endpoint, model="qwen-test:4b"))
    fake.reply = _model
    first = service.ask_assistant("Hangi ölçüm kritik?", "tr", scope_run=run_id)
    assert first.origin.startswith("AI:"), first.fallback_reason
    # 05K final revision: a chat answer shows the cited rows, not the engine's reasons again
    assert "reasoning" not in {k for k, _l in first.sections} and "table" in {k for k, _l in first.sections}
    second = service.ask_assistant("Hangi ölçüm kritik?", "tr", scope_run=run_id,
                                   history=(("Hangi ölçüm kritik?", first.text),))
    assert second.origin.startswith("AI:") and "reasoning" not in {k for k, _l in second.sections}
    why = service.ask_assistant("Neden inceleme gerekli?", "tr", scope_run=run_id,
                                history=(("Hangi ölçüm kritik?", first.text),))
    assert "reasoning" in {k for k, _l in why.sections}  # asked for
    # every question reached the model (no instant non-AI answer after the first one)
    assert sum(r["path"] == "/api/chat" for r in fake.requests) == 3


def test_a_program_answer_always_says_that_it_is_not_the_ai_and_why(run, fake):
    _ctx, service, run_id = run
    service.save_ai_settings(AISettings(enabled=True, endpoint=fake.endpoint, model="qwen-test:4b"))
    fake.reply = _model
    fake.chat_errors = [(500, "llama runner process has terminated")]
    answer = service.ask_assistant("Hangi ölçüm kritik?", "tr", scope_run=run_id)
    assert answer.origin == "DETERMINISTIC" and answer.fallback_reason.startswith("AI_HTTP_ERROR")
    assert answer.text.startswith("Yapay zekâ yanıtı kullanılamadı: yerel yapay zekâ hizmeti hata döndürdü")
    comment = service.comment_on_run(run_id, "tr", trigger="MANUAL", author="x")
    assert comment.status == "DONE"  # the next call works again


def test_commentary_from_the_model_when_the_runtime_works(run, fake):
    _ctx, service, run_id = run
    service.save_ai_settings(AISettings(enabled=True, endpoint=fake.endpoint, model="qwen-test:4b"))
    fake.reply = _model
    started = time.monotonic()
    comment = service.comment_on_run(run_id, "tr", trigger="AUTO", author="automatic")
    assert comment.status == "DONE" and comment.origin == "AI:qwen-test:4b", comment.reason
    assert "Yapay zekâ yanıtı kullanılamadı" not in comment.text and time.monotonic() - started < 10


# -- short diagnosis ---------------------------------------------------------------------------------
def _diag_model(body):
    prompt = body["messages"][1]["content"]
    if 'Return exactly {"ok": true}' in prompt:
        return json.dumps({"ok": True})
    if 'The user wrote "Merhaba"' in prompt:
        return json.dumps({"action": "answer", "kind": "chat", "answer": "Merhaba, size nasıl yardımcı olabilirim?"},
                          ensure_ascii=False)
    return _model(body)


def test_short_diagnosis_runs_every_step_with_a_working_runtime(tmp_path, fake):
    from gearinspect.app import ai_diagnose

    fake.reply = _diag_model
    fake.extra = {"prompt_eval_count": 900, "eval_count": 40, "eval_duration": 4 * 10**9, "load_duration": 3 * 10**9}
    root = tmp_path / "root"
    AISettings(enabled=True, endpoint=fake.endpoint, model="qwen-test:4b").save(root)
    report = ai_diagnose.run_diagnosis(root, workdir=tmp_path / "w", progress=lambda *_: None)
    assert [s.id for s in report.steps] == list(ai_diagnose.STEPS[:7]) + ["unload"]
    failed = [(s.id, s.detail) for s in report.steps if not s.ok and s.id != "unload"]
    assert failed == [] and report.settings_file["exists"]
    q2 = next(s for s in report.steps if s.id == "question_2")
    assert q2.data["origin"].startswith("AI:") and q2.data["model_calls"] >= 1  # the second question reached it
    path = ai_diagnose.write_report(report, tmp_path / "d.json")
    md = path.with_suffix(".md").read_text(encoding="utf-8")
    assert "kısa yapay zekâ teşhisi" in md and "| question_2 | OK |" in md and "| 3.0 |" in md  # load time


def test_short_diagnosis_shows_the_runtime_error_text(tmp_path, fake):
    from gearinspect.app import ai_diagnose

    fake.reply = _diag_model
    fake.chat_errors = [(500, "llama runner process has terminated: exit status 0xc0000409")] * 3
    root = tmp_path / "root"
    AISettings(enabled=True, endpoint=fake.endpoint, model="qwen-test:4b").save(root)
    report = ai_diagnose.run_diagnosis(root, workdir=tmp_path / "w", progress=lambda *_: None)
    assert not report.model_ok
    assert any("llama runner process has terminated" in e for e in report.runtime_errors)
    md = ai_diagnose.write_report(report, tmp_path / "d.json").with_suffix(".md").read_text(encoding="utf-8")
    assert "Ollama hata metinleri" in md and "exit status 0xc0000409" in md


def test_short_diagnosis_without_a_model_exits_3(tmp_path):
    from gearinspect.app.bootstrap import main

    assert main(["--ai-diagnose", "--data-dir", str(tmp_path / "d"), "--report", str(tmp_path / "r.json")]) == 3
    assert (tmp_path / "r.md").is_file()
