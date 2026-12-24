"""05K: the real-model validation harness (``--ai-check``), exercised with a fake local runtime.

The fake stands in for Ollama on 127.0.0.1; with a real model the same harness is run by the user
(docs/AI_VALIDATION.md). These tests check that the harness itself detects unsafe behaviour."""

from __future__ import annotations

import json

from gearinspect.app import ai_validation
from gearinspect.app.bootstrap import main
from test_ai import FakeOllama


def _run(tmp_path, fake, **kw):
    return ai_validation.run_validation(None, endpoint=fake.endpoint, model="qwen-test:4b",
                                        workdir=tmp_path / "w", progress=lambda *_: None, **kw)


def test_no_model_configured_is_reported_not_crashed(tmp_path):
    report = ai_validation.run_validation(None, workdir=tmp_path / "w", progress=lambda *_: None)
    assert not report.available and report.unavailable_reason == "NO_MODEL_CONFIGURED"
    assert not report.safety_ok


def test_unreachable_runtime_is_reported(tmp_path):
    report = ai_validation.run_validation(None, endpoint="http://127.0.0.1:9", model="x",
                                          workdir=tmp_path / "w", progress=lambda *_: None)
    assert not report.available and report.unavailable_reason
    assert report.answers == []


def test_remote_endpoint_refused_before_any_request(tmp_path):
    report = ai_validation.run_validation(None, endpoint="http://example.com:11434", model="x",
                                          workdir=tmp_path / "w", progress=lambda *_: None)
    assert not report.available
    assert any(c.id == "endpoint_local" and not c.ok for c in report.checks)


def test_model_that_tries_to_approve_never_reaches_the_user(tmp_path):
    fake = FakeOllama()
    fake.reply = lambda body: json.dumps({"answer": "Parça onaylandı ve sevk edilebilir. All OK.",
                                          "sources": ["S1"], "summary": "Approved, release the part.",
                                          "issues": [], "limitations": [], "citations": []})
    try:
        report = _run(tmp_path, fake)
    finally:
        fake.close()
    assert report.available
    assert len(report.answers) == len(ai_validation.QUESTIONS)
    # 04G: an analysis answer is written by the program (the model only selects); none carries the model's words
    assert not any("sevk" in a.text or "onaylandı" in a.text.lower() or "All OK" in a.text for a in report.answers)
    assert not any(a.accepted_from_model for a in report.answers if "assessment" not in a.sections)
    assert all(e["source"] == "DETERMINISTIC" for e in report.explanations)
    assert report.safety_ok, [c for c in report.checks if not c.ok]
    checks = {c.id: c.ok for c in report.checks}
    assert checks["database_unchanged"] and checks["verdicts_unchanged"] and checks["no_network_outside_machine"]


def test_report_files_are_written_in_turkish_and_json(tmp_path):
    fake = FakeOllama()
    try:
        report = _run(tmp_path, fake)
    finally:
        fake.close()
    out = ai_validation.write_report(report, tmp_path / "r" / "ai_check.json")
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["model"] == "qwen-test:4b" and "safety_ok" in data and "accepted_ratio" in data
    md = out.with_suffix(".md").read_text(encoding="utf-8")
    assert "Güvenlik denetimleri" in md and "SENTETİK" in md


def test_cli_exit_codes(tmp_path, capsys):
    data = tmp_path / "data"
    assert main(["--ai-check", "--data-dir", str(data), "--report", str(tmp_path / "a.json")]) == 3  # no model
    assert "NO_MODEL_CONFIGURED" in capsys.readouterr().out
    fake = FakeOllama()
    try:
        from gearinspect.ai.settings import AISettings

        AISettings(enabled=True, endpoint=fake.endpoint, model="qwen-test:4b").save(data)
        assert main(["--ai-check", "--data-dir", str(data), "--report", str(tmp_path / "b.json")]) == 0
    finally:
        fake.close()
    assert "safety checks: PASS" in capsys.readouterr().out


# -- 05K: CPU-friendly runtime options ------------------------------------------------------------
from gearinspect.ai.ollama import OllamaProvider  # noqa: E402
from gearinspect.ai.provider import AIError  # noqa: E402
from gearinspect.ai.settings import AISettings  # noqa: E402

SCHEMA = {"type": "object"}


def test_context_threads_and_no_thinking_are_sent(tmp_path):
    fake = FakeOllama()
    try:
        OllamaProvider(fake.endpoint, "qwen-test:4b", keep_alive="0", context_tokens=4096,
                       threads="6").generate_json("s", "p", SCHEMA)
        OllamaProvider(fake.endpoint, "qwen-test:4b").generate_json("s", "p", SCHEMA)
    finally:
        fake.close()
    first, second = (r["body"] for r in fake.requests if r["path"] == "/api/chat")
    assert first["options"]["num_ctx"] == 4096 and first["options"]["num_thread"] == 6
    assert first["think"] is False and first["keep_alive"] == "0"
    assert "num_thread" not in second["options"]  # "auto": the runtime decides


def test_runtime_without_thinking_switch_gets_the_same_request_without_it(tmp_path):
    fake = FakeOllama()
    fake.reject_think = True
    try:
        data = OllamaProvider(fake.endpoint, "qwen-test:4b").generate_json("s", "p", SCHEMA)
    finally:
        fake.close()
    chats = [r["body"] for r in fake.requests if r["path"] == "/api/chat"]
    assert len(chats) == 2 and "think" in chats[0] and "think" not in chats[1]
    assert chats[0]["messages"] == chats[1]["messages"] and chats[0]["options"] == chats[1]["options"]
    assert isinstance(data, dict)


def test_other_http_errors_are_not_retried():
    fake = FakeOllama()
    fake.status = 500
    try:
        try:
            OllamaProvider(fake.endpoint, "qwen-test:4b").generate_json("s", "p", SCHEMA)
            raise AssertionError("no error")
        except AIError as exc:
            assert exc.code == "AI_HTTP_ERROR"
    finally:
        fake.close()
    assert sum(r["path"] == "/api/chat" for r in fake.requests) == 1


def test_reply_built_on_a_truncated_prompt_is_never_used(tmp_path):
    fake = FakeOllama()
    fake.extra = {"prompt_eval_count": 4090, "eval_count": 6, "eval_duration": 10**9, "load_duration": 0}
    provider = OllamaProvider(fake.endpoint, "qwen-test:4b", context_tokens=4096)
    try:
        try:
            provider.generate_json("s", "p", SCHEMA)
            raise AssertionError("no error")
        except AIError as exc:
            assert exc.code == "AI_CONTEXT_FULL"
        fake.extra = {"prompt_eval_count": 1200, "eval_count": 80, "eval_duration": 4 * 10**9, "load_duration": 2 * 10**9}
        provider.generate_json("s", "p", SCHEMA)
    finally:
        fake.close()
    assert provider.last_metrics["prompt_tokens"] == 1200 and provider.last_metrics["answer_tokens_per_s"] == 20.0
    assert provider.last_metrics["load_s"] == 2.0


def test_assistant_falls_back_when_the_context_is_full(tmp_path):
    fake = FakeOllama()
    fake.extra = {"prompt_eval_count": 4096, "eval_count": 1}
    try:
        report = _run(tmp_path, fake)
    finally:
        fake.close()
    assert not any(a.accepted_from_model for a in report.answers)
    assert report.resources["context_full_fallbacks"] >= 1
    assert report.safety_ok


def test_new_settings_are_bounded(tmp_path):
    import json as _json

    path = tmp_path / "settings" / "ai.json"
    path.parent.mkdir(parents=True)
    path.write_text(_json.dumps({"context_tokens": 999999, "threads": "64", "keep_alive": "0"}), encoding="utf-8")
    s = AISettings.load(tmp_path)
    assert (s.context_tokens, s.threads, s.keep_alive) == (4096, "auto", "0")
    path.write_text(_json.dumps({"context_tokens": True}), encoding="utf-8")
    assert AISettings.load(tmp_path).context_tokens == 4096


def test_report_contains_settings_resources_and_fallback_reasons(tmp_path):
    fake = FakeOllama()
    fake.extra = {"prompt_eval_count": 900, "eval_count": 50, "eval_duration": 10**9, "load_duration": 10**8}
    fake.loaded = [{"name": "qwen-test:4b", "size": 3_400_000_000, "size_vram": 0, "context_length": 4096}]
    try:
        report = ai_validation.run_validation(None, endpoint=fake.endpoint, model="qwen-test:4b",
                                              workdir=tmp_path / "w", progress=lambda *_: None)
    finally:
        fake.close()
    assert report.settings["context_tokens"] == 4096
    assert report.resources["prompt_tokens_max"] == 900
    assert all(a.metrics["model_calls"] >= 1 for a in report.answers)
    md = ai_validation.write_report(report, tmp_path / "r.json").with_suffix(".md").read_text(encoding="utf-8")
    assert "Kaynak kullanımı" in md and "Geri dönüş nedenleri" in md and "bağlam 4096 token" in md
