"""P4: the eight engineering questions on a real analysis with the local model
(``GearInspect --ai-questions``), to be run on the engineer's own computer.

It asks the eight questions of the P4 request about one stored analysis: the newest one, or the one
named with ``--run`` (its id or its first 8 characters). Nothing is written to the database. Each
answer is measured automatically:
- did the local model take part (its selection of findings, or its reply), or why not;
- how the token budget was shared and how often a smaller package was needed;
- for "nearest to the limit": are the table rows the program's top five measurements (parameter, flank,
  tooth and value), in order;
- is every statement of the main text true for the stored records: no invented tooth number, no value,
  tolerance use or flank of another measurement, no wrong count, device or program verdict, no general
  statement although values could not be evaluated, no contradiction with the program's table;
- no raw codes (CANDIDATE, verified=false, limit_used_percent, ...), no ids and no file name in the main
  text;
- no production-error hypotheses or draft notes for a ranking or list question.

The report (JSON and Markdown) shows every answer in full, with a form for the engineer's score.
The answers are about the engineer's own data: the report stays in the data folder's ``logs``.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from decimal import Decimal
from pathlib import Path
from typing import Any

from gearinspect import __version__
from gearinspect.ai import claims
from gearinspect.domain import notation
from gearinspect.localization import Translator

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
# check name -> the problems of ai.claims that fail it
CLAIM_CHECKS = {
    "no_raw_codes": ("RAW_TOKEN",),
    "no_invented_tooth": ("INVENTED_TOOTH",),
    "values_match_their_measurement": ("WRONG_VALUE", "WRONG_USAGE"),
    "flanks_match": ("WRONG_FLANK",),
    "counts_match": ("WRONG_COUNT",),
    "device_verdict_correct": ("WRONG_DEVICE_VERDICT",),
    "program_verdict_correct": ("WRONG_PROGRAM_VERDICT",),
    "no_generalization_over_missing_data": ("OVERGENERALIZATION", "FALSE_LIMITATION"),
}
_NONE_OUTSIDE = re.compile(r"aşımı? bulunmadı|dışında (?:ölçüm |değer )?(?:yok|değil|bulunmadı|bulunmamakta)|"
                           r"hiçbir[^.]{0,60}(?:dışında|aşm)", re.IGNORECASE)
_SOME_OUTSIDE = re.compile(r"\b([1-9]\d*) ölçüm tolerans dışında|limiti aşıyor|tolerans aşımı (?:var|tespit)",
                           re.IGNORECASE)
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
    reading: dict[str, Any] = field(default_factory=dict)  # how the analysis was read (OCR), and this computer
    available: bool = False
    cancelled: bool = False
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


def _identifies(line: str, row: Any, tr: Any) -> bool:
    """Is this table line that measurement (parameter, flank, tooth and value)?"""
    flank = tr.t(f"flank.{row.flank}").lower() if tr.has(f"flank.{row.flank}") else "—"
    tooth = row.tooth if row.tooth is not None else "—"
    where = tr.t("assistant.row.where", symbol="\x00", flank=flank, tooth=tooth).split("\x00")[-1]
    value = re.search(r": (-?\d+(?:[.,]\d+)?) µm", line)
    return (notation.view(row.parameter_id).symbol in line and f"{where}:" in line and value is not None
            and Decimal(value.group(1).replace(",", ".")) == row.value_um)


def measure(qid: str, answer: Any, expected_top: list[Any], file_name: str | None,
            summary: dict[str, Any] | None = None) -> dict[str, bool]:
    """``expected_top``: the ranking rows of the stored analysis; ``summary``: its tool data."""
    tr = Translator("tr")
    sections = dict(answer.sections)
    main = answer.main_text or answer.text
    found = set(claims.problems(main, claims.facts(summary or {}), tr))
    outside = ((summary or {}).get("tolerance") or {}).get("counts", {}).get("outside")
    out = {
        "model_answer_used": answer.origin.startswith("AI:"),
        "no_context_error": answer.fallback_reason != "AI_CONTEXT_FULL",
        "no_ids": not _UUID.search(main),
        "no_long_file_name": not file_name or file_name not in main,
        **{name: not found & set(codes) for name, codes in CLAIM_CHECKS.items()},
        "consistent_with_table": outside is None
        or not (_NONE_OUTSIDE if outside else _SOME_OUTSIDE).search(main),
    }
    if qid in LIST_ONLY:
        out["no_hypotheses_or_notes"] = not ({"hypotheses", "notes", "kb_causes"} & set(sections))
    if qid == "Q2":
        table = sections.get("table", ())
        out["top5_complete_and_ordered"] = len(table) == len(expected_top) and all(
            _identifies(line, row, tr) for line, row in zip(table, expected_top, strict=False))
    return out


def run_questions(source_root: Path, *, model: str | None = None, run: str | None = None,
                  progress: Any = print) -> QuestionsReport:
    """The command line's entry: opens the data folder; the local model is switched on for this run only."""
    from .config import DataPaths
    from .services import AnalysisService, create_context

    ctx = create_context(DataPaths(source_root))
    service = AnalysisService(ctx.repository, ctx.paths)
    settings = replace(service.ai_settings(), enabled=True)
    if model:
        settings = replace(settings, model=model)
    service.ai_settings = lambda: settings  # type: ignore[method-assign] # nothing is saved
    return ask_questions(service, ctx.paths.database_file, run=run, progress=progress)


def ask_questions(service: Any, database_file: Path, *, run: str | None = None, progress: Any = print,
                  cancel: Callable[[], bool] | None = None,
                  answered: Callable[[Answer], None] | None = None) -> QuestionsReport:
    """The eight questions on one stored analysis with the service's own AI settings (nothing is written).
    A cancelled run returns the answers given so far, marked as cancelled."""
    from gearinspect.ai.provider import AICancelled, AIError
    from gearinspect.ai.tools import SourceBook

    from . import tolerance_analysis
    from .assistant_data import AssistantData

    started = time.perf_counter()
    report = QuestionsReport(started=time.strftime("%Y-%m-%d %H:%M:%S"))
    settings = service.ai_settings()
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
    report.reading = reading_environment(service, row.id)
    provider = service.ai_provider()
    status = service.ai_status()
    report.available = status.available and provider is not None
    if not report.available:
        report.unavailable_reason = status.reason or "AI_UNAVAILABLE"
        return report
    try:
        ask_runtime = getattr(provider, "model_max_context", provider.context_window)  # type: ignore[union-attr]
        report.model_max_context = ask_runtime()
    except (AIError, AttributeError):
        report.model_max_context = None
    analysis = tolerance_analysis.analyse(service.measurement_views(row.id))
    expected_top = [r for r in analysis.ranking if r.usage_pct is not None][:5]
    with AssistantData(database_file, "tr") as data:
        _args, summary = data.run("get_run_summary", {"run_id": row.id}, SourceBook())
    for qid, question in QUESTIONS:
        if cancel is not None and cancel():
            report.cancelled = True
            break
        progress(f"{qid}: {question}")
        t0 = time.perf_counter()
        try:
            answer = service.ask_assistant(question, "tr", scope_run=row.id, cancel=cancel)
        except AICancelled:
            report.cancelled = True
            break
        stats = answer.checks_done or {}
        report.answers.append(Answer(
            qid, question, answer.origin, answer.fallback_reason, round(time.perf_counter() - t0, 1),
            answer.attempts, dict(stats.get("context_plan") or {}), int(stats.get("context_retries") or 0),
            answer.main_text or answer.text, answer.details_text,
            measure(qid, answer, expected_top, row.file_name, summary)))
        if answered is not None:
            answered(report.answers[-1])
    report.seconds = round(time.perf_counter() - started, 1)
    return report


def reading_environment(service: Any, run_id: str) -> dict[str, Any]:
    """What the values of this analysis depend on: program and OCR versions. Two computers can read a
    different number of values from the same scanned report when these differ."""
    run = service.get_run(run_id)
    pages = service.repository.ocr_pages(run.document_id) if run.document_id else {}
    status = service.ocr_status()
    rows = service.measurement_views(run_id)
    return {
        "analysis_created": run.created_at.isoformat(timespec="seconds"),
        "analysis_engine": run.engine_version,
        "parsers": sorted({e.parser_version for o in run.observations for e in o.evidence}),
        "analysis_ocr": sorted({p.settings_key for p in pages.values()}),
        "computer_ocr": None if status is None else {
            "version": status.version, "source": status.source, "languages": list(status.languages)},
        "values": len(rows), "values_read": sum(v.value is not None for v in rows),
    }


def check_label(name: str, tr: Any = None) -> str:
    """An automatic check in words."""
    return (tr or Translator("tr")).t(f"aitest.check.{name}")


def _reading_line(r: dict[str, Any]) -> str:
    if not r:
        return "—"
    here = r.get("computer_ocr") or {}
    return (f"analiz {r['analysis_created']} (motor {r['analysis_engine']}; okuyucu {', '.join(r['parsers']) or '—'}; "
            f"kayıtlı OCR {', '.join(r['analysis_ocr']) or '—'}); bu bilgisayarda Tesseract "
            f"{here.get('version') or '—'} ({here.get('source') or '—'}; diller "
            f"{', '.join(here.get('languages') or []) or '—'}); {r['values_read']}/{r['values']} değer okunmuş")


def write_report(report: QuestionsReport, target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [f"# Yapay zekâ — 8 mühendislik sorusu (P4, {report.started})", "",
             f"- Program {report.program}; model `{report.model or '—'}`; bağlam penceresi {report.context_tokens} "
             f"(modelin üst sınırı: {report.model_max_context or 'bildirilmedi'}); analiz {report.run or '—'}",
             f"- Okuma ortamı: {_reading_line(report.reading)}",
             f"- Model kullanılabilir: {'evet' if report.available else 'hayır (' + str(report.unavailable_reason) + ')'}",
             f"- Yerel modelin katıldığı soru (seçim veya yanıt): {sum(a.origin.startswith('AI:') for a in report.answers)}/"
             f"{len(report.answers)}; toplam süre {report.seconds} s"
             f"{'; test iptal edildi' if report.cancelled else ''}", "",
             "| Soru | Kaynak | Süre (s) | Bağlam (veri / pencere) | Küçültme | Otomatik kontroller |",
             "|---|---|---|---|---|---|"]
    for a in report.answers:
        source = "yapay zekâ" if a.origin.startswith("AI:") else f"program ({a.fallback_reason or '—'})"
        failed = [k for k, v in a.checks.items() if not v]
        lines.append(f"| {a.id} | {source} | {a.seconds} | {a.context_plan.get('data', '—')} / "
                     f"{a.context_plan.get('window', '—')} | {a.context_retries} | "
                     f"{'tamam' if not failed else 'BAŞARISIZ: ' + ', '.join(check_label(k) for k in failed)} |")
    for a in report.answers:
        lines += ["", f"## {a.id} — {a.question}", "", a.main_text, "", "<details><summary>Ayrıntılar</summary>", "",
                  a.details_text or "—", "", "</details>", "",
                  "Mühendis puanı (1-5): doğruluk ___ · faydalılık ___ · gereksiz bilgi yok ___ · not: ________"]
    md = target.with_suffix(".md")
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return md
