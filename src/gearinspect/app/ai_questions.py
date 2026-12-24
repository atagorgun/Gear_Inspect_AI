"""P4: the eight engineering questions on a real analysis with the local model
(``GearInspect --ai-questions``), to be run on the engineer's own computer.

It asks the eight questions of the P4 request about one stored analysis: the newest one, or the one
named with ``--run`` (its id or its first 8 characters). Nothing is written to the database. Each
answer is measured automatically:
- was the model's own answer used, or why not (e.g. the input did not fit the context window);
- how the token budget was shared and how often a smaller package was needed;
- for "nearest to the limit": are the table rows exactly the program's top five by tolerance use;
- no raw codes (CANDIDATE, UNKNOWN, UNREADABLE, ...), no ids and no long file name in the main text;
- no production-error hypotheses or draft notes for a ranking or list question.

The report (JSON and Markdown) shows every answer in full, with a form for the engineer's score.
The answers are about the engineer's own data: the report stays in the data folder's ``logs``.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

from gearinspect import __version__

QUESTIONS: tuple[tuple[str, str], ...] = (
    ("Q1", "Bu raporu mühendislik açısından yorumla."),
    ("Q2", "Tolerans sınırına en yakın 5 ölçüm hangileri?"),
    ("Q3", "Hangi ölçümler tolerans dışında?"),
    ("Q4", "Neden inceleme gerekli?"),
    ("Q5", "Sol ve sağ diş yanaklarını karşılaştır."),
    ("Q6", "Hangi parametreler diğerlerine göre daha kritik?"),
    ("Q7", "Hangi değerleri manuel olarak doğrulamam gerekiyor?"),
    ("Q8", "Profil ve helis ölçümlerini ayrı ayrı değerlendir."),
)
LIST_ONLY = {"Q2", "Q3", "Q7"}
_RAW = re.compile(r"\b(CANDIDATE|UNKNOWN|UNREADABLE|UNVERIFIED|OCR_PENDING|REVIEW_REQUIRED|INSUFFICIENT_DATA)\b")
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


@dataclass
class Answer:
    id: str
    question: str
    origin: str
    fallback_reason: str | None
    seconds: float
    model_calls: int
    context_plan: dict[str, int]
    context_retries: int
    main_text: str
    details_text: str
    checks: dict[str, bool]

    @property
    def ok(self) -> bool:
        return all(self.checks.values())


@dataclass
class QuestionsReport:
    program: str = __version__
    started: str = ""
    endpoint: str = ""
    model: str = ""
    context_tokens: int = 0
    model_max_context: int | None = None
    run: str = ""
    available: bool = False
    unavailable_reason: str | None = None
    answers: list[Answer] = field(default_factory=list)
    seconds: float = 0.0

    @property
    def all_ok(self) -> bool:
        return self.available and bool(self.answers) and all(a.ok for a in self.answers)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["all_ok"] = self.all_ok
        data["answers_from_model"] = sum(a.origin.startswith("AI:") for a in self.answers)
        return data


def measure(qid: str, answer: Any, expected_top: list[int], file_name: str | None) -> dict[str, bool]:
    sections = dict(answer.sections)
    main = answer.main_text or answer.text
    out = {
        "model_answer_used": answer.origin.startswith("AI:"),
        "no_context_error": answer.fallback_reason != "AI_CONTEXT_FULL",
        "no_raw_codes": not _RAW.search(main),
        "no_ids": not _UUID.search(main),
        "no_long_file_name": not file_name or file_name not in main,
    }
    if qid in LIST_ONLY:
        out["no_hypotheses_or_notes"] = not ({"hypotheses", "notes", "kb_causes"} & set(sections))
    if qid == "Q2":
        shown = [int(m.group(1)) for line in sections.get("table", ()) for m in [re.search(r"%(\d+)", line)] if m]
        out["top5_complete_and_ordered"] = shown == expected_top
    return out


def run_questions(source_root: Path, *, model: str | None = None, run: str | None = None,
                  progress: Any = print) -> QuestionsReport:
    from gearinspect.ai.provider import AIError

    from . import tolerance_analysis
    from .config import DataPaths
    from .services import AnalysisService, create_context

    started = time.perf_counter()
    report = QuestionsReport(started=time.strftime("%Y-%m-%d %H:%M:%S"))
    ctx = create_context(DataPaths(source_root))
    service = AnalysisService(ctx.repository, ctx.paths)
    settings = replace(service.ai_settings(), enabled=True)
    if model:
        settings = replace(settings, model=model)
    service.ai_settings = lambda: settings  # type: ignore[method-assign] # nothing is saved
    report.endpoint, report.model, report.context_tokens = settings.endpoint, settings.model, settings.context_tokens
    if not settings.model.strip():
        report.unavailable_reason = "NO_MODEL_CONFIGURED"
        return report
    rows = [r for r in service.analysis_index() if r.is_latest and not r.archived]
    if run:
        rows = [r for r in rows if r.id == run or r.id.startswith(run)]
    if not rows:
        report.unavailable_reason = "NO_ANALYSIS"
        return report
    row = max(rows, key=lambda r: r.created_at)
    report.run = row.id[:8]
    provider = service.ai_provider()
    status = service.ai_status()
    report.available = status.available and provider is not None
    if not report.available:
        report.unavailable_reason = status.reason or "AI_UNAVAILABLE"
        return report
    try:
        report.model_max_context = provider.model_max_context()  # type: ignore[union-attr]
    except AIError:
        report.model_max_context = None
    analysis = tolerance_analysis.analyse(service.measurement_views(row.id))
    expected_top = [r.usage_pct for r in analysis.ranking[:5] if r.usage_pct is not None]
    for qid, question in QUESTIONS:
        progress(f"{qid}: {question}")
        t0 = time.perf_counter()
        answer = service.ask_assistant(question, "tr", scope_run=row.id)
        stats = answer.checks_done or {}
        report.answers.append(Answer(
            qid, question, answer.origin, answer.fallback_reason, round(time.perf_counter() - t0, 1),
            answer.attempts, dict(stats.get("context_plan") or {}), int(stats.get("context_retries") or 0),
            answer.main_text or answer.text, answer.details_text,
            measure(qid, answer, expected_top, row.file_name)))
    report.seconds = round(time.perf_counter() - started, 1)
    return report


def write_report(report: QuestionsReport, target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [f"# Yapay zekâ — 8 mühendislik sorusu (P4, {report.started})", "",
             f"- Program {report.program}; model `{report.model or '—'}`; bağlam penceresi {report.context_tokens} "
             f"(modelin üst sınırı: {report.model_max_context or 'bildirilmedi'}); analiz {report.run or '—'}",
             f"- Model kullanılabilir: {'evet' if report.available else 'hayır (' + str(report.unavailable_reason) + ')'}",
             f"- Modelin kendi yanıtı kullanılan soru: {sum(a.origin.startswith('AI:') for a in report.answers)}/"
             f"{len(report.answers)}; toplam süre {report.seconds} s", "",
             "| Soru | Kaynak | Süre (s) | Bağlam (veri / pencere) | Küçültme | Otomatik kontroller |",
             "|---|---|---|---|---|---|"]
    for a in report.answers:
        source = "yapay zekâ" if a.origin.startswith("AI:") else f"program ({a.fallback_reason or '—'})"
        failed = [k for k, v in a.checks.items() if not v]
        lines.append(f"| {a.id} | {source} | {a.seconds} | {a.context_plan.get('data', '—')} / "
                     f"{a.context_plan.get('window', '—')} | {a.context_retries} | "
                     f"{'tamam' if not failed else 'BAŞARISIZ: ' + ', '.join(failed)} |")
    for a in report.answers:
        lines += ["", f"## {a.id} — {a.question}", "", a.main_text, "", "<details><summary>Ayrıntılar</summary>", "",
                  a.details_text or "—", "", "</details>", "",
                  "Mühendis puanı (1-5): doğruluk ___ · faydalılık ___ · gereksiz bilgi yok ___ · not: ________"]
    md = target.with_suffix(".md")
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return md
