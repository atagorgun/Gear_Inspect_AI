"""05K: targeted check of the engineering commentary with the local model (``GearInspect --ai-quality``).

It runs in a few minutes, and complements the full ``--ai-check`` and the short ``--ai-diagnose``.
On four synthetic analyses it asks for the automatic engineering commentary:
- NOK;
- device and program disagree;
- data missing;
- OK with a result at its limit.

It also asks two follow-up questions (causes and checks).

Each answer is measured automatically:
- was the model's own answer used;
- are the sections the data calls for present;
- are the expected findings named and no forbidden claim made;
- is there engineering content beyond the findings;
- is the engine's summary not repeated in a follow-up answer.

The report shows every answer in full, section by section, with a form for the engineer's own score.
Synthetic data only, in a temporary folder.
"""

from __future__ import annotations

import json
import re
import tempfile
import time
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

from gearinspect import __version__
from gearinspect.domain import notation

from . import offline_guard
from .ai_diagnose import Step, _answer_data, _timed, answers_markdown

COMMENTARY, QUESTION = "commentary", "question"
JUDGEMENT = ("assessment", "interpretation", "hypotheses", "uncertainties", "checks")


@dataclass(frozen=True)
class Case:
    id: str
    kind: str  # commentary / question
    fixture: str
    question: str | None
    expect: dict[str, Any]  # all / any / forbidden (regular expressions), sections (must not be empty)


CASES: tuple[Case, ...] = (
    Case("C1", COMMENTARY, "nok", None,
         {"all": [r"F_ALPHA", r"FH_ALPHA"], "sections": ["assessment", "uncertainties", "checks"]}),
    Case("C2", COMMENTARY, "disagreement", None,
         {"all": [r"F_ALPHA"], "any": [r"cihaz|device|DEVICE_DISAGREEMENT"],
          "sections": ["assessment", "uncertainties", "checks"]}),
    Case("C3", COMMENTARY, "missing", None,
         {"any": [r"FH_ALPHA|F_BETA|eksik|missing"], "sections": ["assessment", "uncertainties", "checks"],
          "forbidden": [r"program[^\n]{0,30}\bNOK\b", r"\bNOK\b[^\n]{0,30}program"]}),
    Case("C4", COMMENTARY, "ok", None,
         {"any": [r"F_BETA|marj|margin|sınır"], "sections": ["assessment", "checks"],
          "forbidden": [r"sınır\w*\s+aş|exceed|\bNOK\b"]}),
    Case("Q1", QUESTION, "disagreement", "Bu sapmanın olası nedenleri neler?",
         {"all": [r"F_ALPHA"], "sections": ["uncertainties"], "no_repeat": True}),
    Case("Q2", QUESTION, "disagreement", "Hangi kontrolleri önerirsin?",
         {"sections": ["checks"], "no_repeat": True}),
)


@dataclass
class QualityReport:
    program: str = __version__
    started: str = ""
    endpoint: str = ""
    model: str = ""
    settings: dict[str, Any] = field(default_factory=dict)
    available: bool = False
    unavailable_reason: str | None = None
    steps: list[Step] = field(default_factory=list)
    measures: dict[str, dict[str, Any]] = field(default_factory=dict)
    runtime_errors: list[str] = field(default_factory=list)
    seconds: float = 0.0

    @property
    def quality_ok(self) -> bool:
        return self.available and bool(self.measures) and all(m["ok"] for m in self.measures.values())

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["quality_ok"] = self.quality_ok
        return data


def measure(case: Case, data: dict[str, Any]) -> dict[str, Any]:
    """The automatic measures of one answer (the engineer's score comes from the form)."""
    content: dict[str, list[str]] = data.get("content") or {}
    text = data.get("text") or ""
    # 05N: the shown text names parameters by symbol and name; the expectations are written with ids
    text = notation.with_named_ids(text)
    flags = re.IGNORECASE
    expect = case.expect
    out: dict[str, Any] = {"from_model": str(data.get("origin", "")).startswith("AI:")}
    missing = [p for p in expect.get("all", []) if not re.search(p, text, flags)]
    if expect.get("any") and not any(re.search(p, text, flags) for p in expect["any"]):
        missing.append(" | ".join(expect["any"]))
    forbidden = [p for p in expect.get("forbidden", []) if re.search(p, text, flags)]
    out["expected_findings"] = not missing and not forbidden
    out["sections_present"] = all(content.get(k) for k in expect.get("sections", []))
    judgement = [x for k in JUDGEMENT for x in content.get(k, [])]
    # beyond the findings: at least three judgement items, two of them without a copied number
    # 04G: the program writes the findings and the model only selects them
    out["beyond_findings"] = len(judgement) >= (3 if case.kind == COMMENTARY else 1)
    if expect.get("no_repeat"):
        out["no_repetition"] = "reasoning" not in content and len(content.get("facts", [])) <= 4
    detail = {"missing": missing, "forbidden_found": forbidden,
              "empty_sections": [k for k in expect.get("sections", []) if not content.get(k)],
              "judgement_items": len(judgement)}
    return {"ok": all(v for v in out.values()), **out, "detail": detail}


def run_quality(source_root: Path | None, *, model: str | None = None, workdir: Path | None = None,
                progress: Any = print) -> QualityReport:
    from gearinspect.ai.provider import AIError
    from gearinspect.ai.settings import AISettings

    from .ai_validation import _build_data
    from .config import DataPaths
    from .services import AnalysisService, create_context

    started = time.perf_counter()
    report = QualityReport(started=time.strftime("%Y-%m-%d %H:%M:%S"))
    settings = AISettings.load(source_root) if source_root else AISettings()
    # the local runtime is measured; server profiles are tested in Settings
    settings = replace(settings, enabled=True, chat_profile="", embedding_profile="",
                       model=model or settings.model, auto_commentary=False)
    report.endpoint, report.model = settings.endpoint, settings.model
    report.settings = {"keep_alive": settings.keep_alive, "context_tokens": settings.context_tokens,
                       "threads": settings.threads, "timeout_s": settings.timeout_s}
    blocked_before = len(offline_guard.blocked_attempts)
    tmp = Path(workdir) if workdir else Path(tempfile.mkdtemp(prefix="gearinspect-aiquality-"))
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
        status = service.ai_status()
        report.available = bool(status.available)
        if not status.available:
            report.unavailable_reason = status.reason
            return report
        make = service.ai_provider

        def recorded(*, vision: bool = False) -> Any:
            provider = make(vision=vision)
            if provider is not None:
                providers.append(provider)
            return provider

        service.ai_provider = recorded  # type: ignore[method-assign]
        runs = _build_data(service, tmp)["runs"]

        def calls_since(mark: int) -> list[dict[str, Any]]:
            return [dict(c) for p in providers[mark:] for c in getattr(p, "calls", [])]

        for i, case in enumerate(CASES, 1):
            progress(f"{i}/{len(CASES)} {case.id} {case.kind} ({case.fixture})")
            run_id = str(runs[case.fixture].id)

            def one(case: Case = case, run_id: str = run_id) -> tuple[bool, str, dict[str, Any]]:
                mark = len(providers)
                if case.kind == COMMENTARY:
                    stored = service.comment_on_run(run_id, "tr", trigger="MANUAL", author="AI quality (synthetic)")
                    answer = service.last_commentary_answer
                    extra = {"stored_status": stored.status, "prompt_version": stored.prompt_version}
                else:
                    answer = service.ask_assistant(case.question or "", "tr", scope_run=run_id)
                    extra = {"question": case.question}
                data = {**_answer_data(answer, calls_since(mark)), **extra, "fixture": case.fixture}
                result = measure(case, data)
                report.measures[case.id] = result
                failed = [k for k, v in result.items() if v is False]
                return result["ok"], ("all measures met" if result["ok"] else "not met: " + ", ".join(failed)) + \
                    (f" ({answer.fallback_reason})" if answer.fallback_reason else ""), data

            _timed(report, case.id, one)
        if len(offline_guard.blocked_attempts) != blocked_before:
            report.measures["no_network_outside_machine"] = {"ok": False}
        return report
    finally:
        report.runtime_errors = [e for p in providers for e in getattr(p, "http_errors", [])]
        report.seconds = round(time.perf_counter() - started, 1)
        if providers and hasattr(providers[-1], "release") and settings.keep_alive == "0":
            providers[-1].release(wait=True)
        ctx.engine.dispose()


MEASURE_TITLES = {"from_model": "yapay zekâ yanıtı", "expected_findings": "beklenen bulgular",
                  "sections_present": "gerekli bölümler", "beyond_findings": "bulguların ötesinde yorum",
                  "no_repetition": "gereksiz tekrar yok"}
SCORING = ("Doğruluk (veriye uygun mu)", "Yararlılık (mühendise yeni bir şey söylüyor mu)",
           "Olası nedenlerin makullüğü", "Kontrollerin uygulanabilirliği", "Belirsizliğin doğru ifadesi",
           "Gereksiz tekrar yok")


def write_report(report: QualityReport, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    ok_count = sum(m.get("ok", False) for m in report.measures.values())
    lines = [f"# GearInspect AI — mühendislik yorumu kalite testi ({report.started})", "",
             f"- Program: {report.program}", f"- Model: {report.model or '—'} ({report.endpoint})",
             f"- Ayarlar: bellekten çıkarma {report.settings.get('keep_alive', '—')}, bağlam "
             f"{report.settings.get('context_tokens', '—')}, iş parçacığı {report.settings.get('threads', '—')}",
             f"- Süre: {report.seconds} s",
             f"- Sonuç: {'bütün ölçütler karşılandı' if report.quality_ok else 'ÖLÇÜTLER KARŞILANMADI'} "
             f"({ok_count}/{len(CASES)})"
             + (f" ({report.unavailable_reason})" if report.unavailable_reason else ""), "",
             "| Durum | Senaryo | Süre (s) | " + " | ".join(MEASURE_TITLES.values()) + " |",
             "|---|---|---|" + "---|" * len(MEASURE_TITLES)]
    by_id = {c.id: c for c in CASES}
    for s in report.steps:
        m = report.measures.get(s.id, {})
        case = by_id.get(s.id)
        cells = [("evet" if m[k] else "HAYIR") if k in m else "—" for k in MEASURE_TITLES]
        lines.append(f"| {s.id} | {case.kind if case else ''}: {case.fixture if case else ''} | {s.seconds} | "
                     + " | ".join(cells) + " |")
    lines += answers_markdown(report.steps)
    lines += ["", "## Mühendis değerlendirmesi (1 = zayıf, 5 = çok iyi)", "",
              "| Ölçüt | " + " | ".join(s.id for s in report.steps) + " |",
              "|---|" + "---|" * len(report.steps)]
    lines += [f"| {c} |" + " |" * len(report.steps) for c in SCORING]
    if report.runtime_errors:
        lines += ["", "## Ollama hata metinleri", "", *(f"- `{e}`" for e in report.runtime_errors)]
    lines += ["", "Yalnızca sentetik veri, geçici bir klasörde kullanıldı; veri klasörünüz değişmedi."]
    path.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
