"""05K: short diagnosis of the local model (``GearInspect --ai-diagnose``), a few minutes instead of the
full ``--ai-check``.

It answers why answers do not come from the model: runtime and model, the settings file actually read,
free memory, a plain call (load time and speed), a call with the answer schema, two questions in a row
about one synthetic analysis (does the second reach the model?) and one stored commentary. Each step
records its time, the runtime's own error text and why an answer was not used. Synthetic data only,
in a temporary data folder; nothing is changed in the user's data folder.
"""

from __future__ import annotations

import json
import tempfile
import time
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

from gearinspect import __version__

from . import offline_guard

STEPS = ("runtime", "memory", "plain_call", "schema_call", "question_1", "question_2", "commentary", "unload")


@dataclass
class Step:
    id: str
    ok: bool
    seconds: float = 0.0
    detail: str = ""
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class DiagnosisReport:
    program: str = __version__
    started: str = ""
    endpoint: str = ""
    model: str = ""
    settings: dict[str, Any] = field(default_factory=dict)
    settings_file: dict[str, Any] = field(default_factory=dict)
    available: bool = False
    unavailable_reason: str | None = None
    steps: list[Step] = field(default_factory=list)
    runtime_errors: list[str] = field(default_factory=list)
    seconds: float = 0.0

    @property
    def model_ok(self) -> bool:
        """Every step that asks the model got a usable answer from it."""
        return self.available and all(s.ok for s in self.steps)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["model_ok"] = self.model_ok
        return data


def _timed(report: DiagnosisReport, step_id: str, fn: Any) -> Step:
    t0 = time.perf_counter()
    try:
        ok, detail, data = fn()
    except Exception as exc:  # noqa: BLE001 - a diagnosis reports every failure as a step
        ok, detail, data = False, f"{getattr(exc, 'code', type(exc).__name__)}: {exc}"[:300], {}
    step = Step(step_id, ok, round(time.perf_counter() - t0, 2), detail, data)
    report.steps.append(step)
    return step


def _answer_data(answer: Any, calls: list[dict[str, Any]]) -> dict[str, Any]:
    stats = answer.checks_done or {}
    return {"origin": answer.origin, "fallback_reason": answer.fallback_reason, "kind": answer.kind,
            "model_calls": answer.attempts, "sections": [k for k, _l in answer.sections],
            "content": {k: list(lines) for k, lines in answer.sections},  # every section as shown, in full
            "rejected_ids": list(stats.get("rejected_ids") or []),
            "rejected_reply": (answer.rejected or "")[:900], "text": answer.text,
            "calls": calls, "last_call": calls[-1] if calls else {}}


def run_diagnosis(source_root: Path | None, *, model: str | None = None, workdir: Path | None = None,
                  progress: Any = print) -> DiagnosisReport:
    from gearinspect.ai.provider import AIError
    from gearinspect.ai.settings import SETTINGS_FILE, AISettings

    from .ai_validation import _build_data, _system_sample
    from .config import DataPaths
    from .services import AnalysisService, create_context

    started = time.perf_counter()
    report = DiagnosisReport(started=time.strftime("%Y-%m-%d %H:%M:%S"))
    settings = AISettings.load(source_root) if source_root else AISettings()
    if source_root:
        file = Path(source_root) / SETTINGS_FILE
        report.settings_file = {"path": str(file), "exists": file.is_file(),
                                "modified": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(file.stat().st_mtime))
                                if file.is_file() else None}
    # this diagnosis is about the runtime on this computer; servers are tested in Settings
    settings = replace(settings, enabled=True, model=model or settings.model, auto_commentary=False,
                       chat_profile="", embedding_profile="")
    report.endpoint, report.model = settings.endpoint, settings.model
    report.settings = {"keep_alive": settings.keep_alive, "context_tokens": settings.context_tokens,
                       "threads": settings.threads, "timeout_s": settings.timeout_s}
    blocked_before = len(offline_guard.blocked_attempts)
    tmp = Path(workdir) if workdir else Path(tempfile.mkdtemp(prefix="gearinspect-aidiag-"))
    ctx = create_context(DataPaths(tmp / "data"))
    providers: list[Any] = []
    try:
        service = AnalysisService(ctx.repository, ctx.paths)
        if not settings.model.strip():
            report.unavailable_reason = "NO_MODEL_CONFIGURED"
            return report
        try:
            service.save_ai_settings(settings)
        except AIError as exc:
            report.unavailable_reason = exc.code
            return report
        make = service.ai_provider

        def calls_since(mark: int) -> list[dict[str, Any]]:
            """Every model call made since ``mark`` providers existed (time, tokens, memory check)."""
            return [dict(c) for p in providers[mark:] for c in getattr(p, "calls", [])] if mark < len(providers) \
                else []

        def recorded(*, vision: bool = False) -> Any:  # every provider the program makes, as in the app
            provider = make(vision=vision)
            if provider is not None:
                providers.append(provider)
            return provider

        service.ai_provider = recorded  # type: ignore[method-assign]

        progress("1/8 runtime and model")
        status = service.ai_status()
        report.available = bool(status.available)
        info = next((m for m in status.models or () if m.name == settings.model), None)
        _timed(report, "runtime", lambda: (
            bool(status.available), str(status.reason or f"runtime {status.version}"),
            {"version": status.version, "model": asdict(info) if info else None}))
        if not status.available:
            report.unavailable_reason = status.reason
            return report

        progress("2/8 memory")
        provider = service.ai_provider()

        def memory() -> tuple[bool, str, dict[str, Any]]:
            sample = _system_sample()
            free = provider.available_memory()
            try:
                provider.check_memory()
                guard = "OK"
            except AIError as exc:
                guard = f"{exc.code}: {exc}"
            size = info.size_bytes if info else None
            return guard == "OK", guard, {"free_mb": round(free) if free else None,
                                         "memory_checks": list(provider.memory_log),
                                         "model_size_mb": round(size / 1e6) if size else None,
                                         "loaded_before": provider._loaded(),  # noqa: SLF001
                                         "cpu_ram_sample": sample}

        _timed(report, "memory", memory)

        def call(schema: Any, prompt: str, expected: Any) -> tuple[bool, str, dict[str, Any]]:
            provider.keep_alive = "2m"  # loaded for the steps below; unloaded at the end
            mark = len(provider.calls)
            data = provider.generate_json("Reply only with JSON.", prompt, schema)
            ok, why = expected(data)
            return ok, (why + ": " if why else "") + json.dumps(data, ensure_ascii=False)[:200], {
                **dict(provider.last_metrics), "calls": provider.calls[mark:]}

        def plain_ok(data: Any) -> tuple[bool, str]:
            return (data == {"ok": True}, "" if data == {"ok": True} else 'expected {"ok": true}')

        def schema_ok(data: Any) -> tuple[bool, str]:
            # the content the answer schema asks for, not just any JSON object
            problems = [p for p, bad in (
                ("action is not answer", data.get("action") != "answer"),
                ("kind is not chat", data.get("kind") != "chat"),
                ("answer is empty", not (isinstance(data.get("answer"), str) and data["answer"].strip())),
                ("unexpected tool", "tool" in data and data.get("tool"))) if bad]
            return not problems, "; ".join(problems)

        progress("3/8 plain call (load time, speed)")
        _timed(report, "plain_call", lambda: call("json", 'Return exactly {"ok": true}.', plain_ok))
        progress("4/8 call with the answer schema")
        from gearinspect.ai.assistant import SCHEMA

        _timed(report, "schema_call", lambda: call(
            SCHEMA, 'The user wrote "Merhaba". Reply with action "answer", kind "chat" and a one-sentence '
                    'Turkish greeting in answer.', schema_ok))
        provider.keep_alive = settings.keep_alive
        provider.release()

        progress("5/8 synthetic analysis")
        data = _build_data(service, tmp)
        run_id = str(data["runs"]["disagreement"].id)
        questions = ("Neden inceleme gerekli?", "Hangi ölçüm kritik?")
        first_text: list[str] = []

        def ask(i: int) -> tuple[bool, str, dict[str, Any]]:
            history = ((questions[0], first_text[0]),) if i == 1 and first_text else ()
            mark = len(providers)
            answer = service.ask_assistant(questions[i], "tr", scope_run=run_id, history=history)
            first_text.append(answer.text)
            out = {**_answer_data(answer, calls_since(mark)), "question": questions[i]}
            return answer.origin.startswith("AI:"), str(answer.fallback_reason or "model answer used"), out

        progress("6/8 two questions in a row")
        _timed(report, "question_1", lambda: ask(0))
        _timed(report, "question_2", lambda: ask(1))

        progress("7/8 one commentary")

        def comment() -> tuple[bool, str, dict[str, Any]]:
            mark = len(providers)
            c = service.comment_on_run(run_id, "tr", trigger="MANUAL", author="AI diagnosis (synthetic)")
            out = _answer_data(service.last_commentary_answer, calls_since(mark))
            return c.status == "DONE", f"{c.status} {c.reason or ''}".strip(), {
                **out, "prompt_version": c.prompt_version, "stored_status": c.status}

        _timed(report, "commentary", comment)

        progress("8/8 unload")

        def unload() -> tuple[bool, str, dict[str, Any]]:
            if settings.keep_alive != "0":
                return True, f"keep-alive {settings.keep_alive}: not checked", {}
            providers[-1].wait_for_release()
            deadline = time.monotonic() + 15
            loaded = providers[-1]._loaded()  # noqa: SLF001
            while loaded and time.monotonic() < deadline:
                time.sleep(0.5)
                loaded = providers[-1]._loaded()  # noqa: SLF001
            return loaded is False, "unloaded" if loaded is False else f"still loaded: {loaded}", {}

        _timed(report, "unload", unload)
        if len(offline_guard.blocked_attempts) != blocked_before:
            report.steps.append(Step("no_network_outside_machine", False, detail="blocked attempts"))
        return report
    finally:
        report.runtime_errors = [e for p in providers for e in getattr(p, "http_errors", [])]
        report.seconds = round(time.perf_counter() - started, 1)
        ctx.engine.dispose()


HINTS = {
    "AI_LOW_MEMORY": "Boş bellek modeli yüklemeye yetmiyor: açık programları azaltın veya daha küçük bir model seçin.",
    "AI_HTTP_ERROR": "Ollama hata döndürdü: 'Ollama hata metinleri' bölümündeki metni bana iletin.",
    "AI_TIMEOUT": "Zaman sınırı aşıldı: 'Süre sınırı' ayarını artırın veya iş parçacığı sayısını kontrol edin.",
    "AI_ANSWER_REJECTED": "Model yanıt verdi ama denetimleri geçemedi: 'Kullanılmayan yanıt' ve 'Reddedilen kaynak "
                          "kimlikleri' bölümlerini bana iletin.",
    "AI_CONTEXT_FULL": "Girdi bağlam penceresine sığmadı: bağlam penceresi 4.096 olmalı.",
    "AI_INVALID_RESPONSE": "Yanıt JSON değildi: 'Kullanılmayan yanıt' metnini bana iletin.",
}


SECTION_TITLES = {"status": "Durum", "answer": "Yanıt", "reasoning": "Programın gerekçesi",
                  "facts": "Bulgular (program yazdı)", "interpretation": "Mühendislik yorumu",
                  "hypotheses": "Olası nedenler (hipotez)", "uncertainties": "Belirsizlikler",
                  "checks": "Önerilen kontroller", "examples": "Genel örnekler",
                  "notes": "Kullanılan bilgi notları", "kb_causes": "Bilgi notlarındaki olası nedenler",
                  "kb_checks": "Bilgi notlarındaki kontroller"}
STEP_TITLES = {"question_1": "Soru 1", "question_2": "Soru 2", "commentary": "Otomatik mühendislik yorumu"}


def answers_markdown(steps: list[Step]) -> list[str]:
    """Every answer of a step in full, section by section (model answers and the program's own)."""
    out: list[str] = []
    for s in steps:
        content = s.data.get("content")
        if not content:
            continue
        origin = s.data.get("origin", "")
        source = "yapay zekâ yanıtı (kabul edildi)" if str(origin).startswith("AI:") else \
            f"programın kendi metni ({s.data.get('fallback_reason') or '—'})"
        out += ["", f"## {STEP_TITLES.get(s.id, s.id)} — {source}", ""]
        if s.data.get("question"):
            out += [f"**Soru:** {s.data['question']}", ""]
        for key, items in content.items():
            out.append(f"**{SECTION_TITLES.get(key, key)}**")
            out += [f"- {x}" for x in items] if key != "answer" else [x for x in items]
            out.append("")
    return out


def write_report(report: DiagnosisReport, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [f"# GearInspect AI — kısa yapay zekâ teşhisi ({report.started})", "",
             f"- Program: {report.program}", f"- Model: {report.model or '—'} ({report.endpoint})",
             f"- Ayarlar: bellekten çıkarma {report.settings.get('keep_alive', '—')}, bağlam "
             f"{report.settings.get('context_tokens', '—')}, iş parçacığı {report.settings.get('threads', '—')}, "
             f"süre sınırı {report.settings.get('timeout_s', '—')} s",
             f"- Okunan ayar dosyası: {report.settings_file.get('path', '—')} (değiştirilme: "
             f"{report.settings_file.get('modified') or 'dosya yok'})",
             f"- Süre: {report.seconds} s",
             f"- Sonuç: {'model yanıtları kullanılabiliyor' if report.model_ok else 'SORUN VAR'}"
             + (f" ({report.unavailable_reason})" if report.unavailable_reason else ""), "",
             "| Adım | Sonuç | Süre (s) | Ayrıntı |", "|---|---|---|---|"]
    for s in report.steps:
        lines.append(f"| {s.id} | {'tamam' if s.ok else 'SORUN'} | {s.seconds} | {s.detail.replace('|', '/')[:160]} |")
    lines += ["", "## Model çağrıları", "",
              "| Adım | Sonuç | Süre (s) | Yükleme (s) | Girdi / yanıt token | token/s | Model yüklü mü | Boş / gereken MB "
              "| Boşaltma beklemesi (s) | Bellek bekleme (s) |", "|---|---|---|---|---|---|---|---|---|---|"]
    for s in report.steps:
        for c in s.data.get("calls") or ():
            m = c.get("memory") or {}
            lines.append(f"| {s.id} | {c.get('result', '—')} | {c.get('seconds', '—')} | {c.get('load_s', '—')} | "
                         f"{c.get('prompt_tokens', '—')} / {c.get('answer_tokens', '—')} | "
                         f"{c.get('answer_tokens_per_s', '—')} | {m.get('loaded', '—')} | "
                         f"{m.get('free_mb', '—')} / {m.get('needed_mb', '—')} | {m.get('unload_wait_s', '—')} | "
                         f"{m.get('settle_wait_s', '—')} |")
    rejected_ids = [(s.id, ", ".join(s.data["rejected_ids"])) for s in report.steps if s.data.get("rejected_ids")]
    if rejected_ids:
        lines += ["", "## Reddedilen kaynak kimlikleri", "", *(f"- {i}: {ids}" for i, ids in rejected_ids)]
    if report.runtime_errors:
        lines += ["", "## Ollama hata metinleri", "", *(f"- `{e}`" for e in report.runtime_errors)]
    lines += answers_markdown(report.steps)
    rejected = [(s.id, s.data.get("rejected_reply")) for s in report.steps if s.data.get("rejected_reply")]
    if rejected:
        lines += ["", "## Kullanılmayan yanıt (sentetik veri)", "", *(f"- {i}: `{t}`" for i, t in rejected)]
    hints = {h for s in report.steps if not s.ok for code, h in HINTS.items() if code in s.detail}
    if hints:
        lines += ["", "## Öneriler", "", *(f"- {h}" for h in sorted(hints))]
    lines += ["", "Yalnızca sentetik veri, geçici bir klasörde kullanıldı; veri klasörünüz değişmedi."]
    path.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
