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
    assert not any(a.accepted_from_model for a in report.answers)  # every answer fell back to the template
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
