"""06C: the source-use check of "Test the AI".

Runs on a temporary data folder with its own synthetic documents, so the right answer is known and the
user's data is neither read nor changed. Two things are reported separately: whether the search finds
the right document (no model needed, or with the chosen search model), and what the chat model does
with the passages (how many statements pass the source checks). It says nothing about the content of
the user's own documents.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from gearinspect import __version__
from gearinspect.localization import Translator

# (document key, title, lines) - invented text for this test only, not from any standard or book
DOCUMENTS = (
    ("profile_en", "RAG test: profile guide", (
        "5.1 Total profile deviation",
        "The total profile deviation describes the distance of the measured profile from the design profile.",
        "5.2 Profile slope deviation",
        "The profile slope deviation describes a tilt of the measured profile, for example from a wrong base circle.")),
    ("grinding_de", "RAG test: Schleifen (Deutsch)", (
        "4 Profil-Formabweichung beim Schleifen",
        "Eine steigende Profil-Formabweichung nach dem Schleifen kann auf ein verschlissenes Abrichtwerkzeug",
        "oder auf Schwingungen der Maschine hinweisen.")),
    ("helix_en", "RAG test: helix notes", (
        "3 Helix slope deviation",
        "A helix slope deviation can follow from a misaligned workpiece axis or a wrong lead setting.")),
    ("coolant_en", "RAG test: coolant manual", (
        "7 Coolant", "The coolant filter is cleaned weekly and the pump pressure is checked.")),
)
# (id, question, documents that answer it; empty = nothing should be found)
QUESTIONS = (
    ("R1", "Toplam profil sapması (Fα) nedir?", ("profile_en",)),
    ("R2", "F_ALPHA", ("profile_en",)),
    ("R3", "Profil-Gesamtabweichung", ("profile_en",)),
    ("R4", "Profil eğim sapması neden yüksek çıkabilir?", ("profile_en",)),
    ("R5", "Taşlama sonrası profil form sapması neden artabilir?", ("grinding_de",)),
    ("R6", "Helis eğim sapmasının olası üretim nedenleri nelerdir?", ("helix_en",)),
    ("R7", "Salgı (Fr) nasıl değerlendirilir?", ()),
)
TOP = 3


def _build(folder: Path, service_factory: Callable[[Path], Any]) -> tuple[Any, dict[str, str]]:
    from gearinspect.synthetic.pdf_writer import TextItem, build_pdf

    from . import library

    service = service_factory(folder / "data")
    keys: dict[str, str] = {}
    for key, title, lines in DOCUMENTS:
        path = folder / f"{key}.pdf"
        path.write_bytes(build_pdf([[TextItem(50, 60 + 18 * i, line) for i, line in enumerate(lines)]]))
        service.add_library_document(path, library.LibraryImport(
            title=title, category=library.LibraryCategory.OTHER, authority=library.LibraryAuthority.UNKNOWN,
            access_status=library.AccessStatus.INTERNAL, imported_by="rag-check", authorized=True))
        keys[title] = key
    return service, keys


def run(service: Any, data_root: Path, *, progress: Callable[[str], None] = lambda _line: None,
        cancel: Callable[[], bool] = lambda: False) -> Path | None:
    """Run the check with the service's AI settings; writes ``logs/rag_check_*.md`` (and .json) and
    returns the Markdown path, or None when cancelled."""
    from gearinspect.ai.provider import AICancelled
    from gearinspect.knowledge_base import answer as knowledge_answer

    from .config import DataPaths
    from .services import AnalysisService, create_context

    settings = service.ai_settings()
    folder = Path(tempfile.mkdtemp(prefix="gearinspect_rag_"))
    contexts: list[Any] = []

    def factory(root: Path) -> AnalysisService:
        ctx = create_context(DataPaths(root))
        contexts.append(ctx)
        sandbox = AnalysisService(ctx.repository, ctx.paths)
        sandbox.ai_settings = lambda: settings  # type: ignore[method-assign] # the user's models, nothing saved
        return sandbox

    rows: list[dict[str, Any]] = []
    started = time.perf_counter()
    try:
        sandbox, keys = _build(folder, factory)
        progress("index")
        sandbox.index_library(cancel=cancel)
        provider = sandbox.ai_provider() if service.assistant_available() else None
        tr = Translator("tr")
        for qid, question, expected in QUESTIONS:
            if cancel():
                return None
            progress(f"{qid}: {question}")
            t0 = time.perf_counter()
            found = sandbox.find_passages(question, limit=TOP, cancel=cancel)
            titles = [keys.get(p.title, "?") for p in found.passages]
            row: dict[str, Any] = {
                "id": qid, "question": question, "expected": list(expected), "found": titles,
                "retrieval_ok": (not titles) if not expected else bool(set(expected) & set(titles)),
                "semantic": found.semantic, "search_s": round(time.perf_counter() - t0, 2)}
            if provider is not None and found.passages and expected:
                t1 = time.perf_counter()
                statements, problem, dropped = knowledge_answer.model_statements(
                    question, found.passages, provider, tr, cancel=cancel)
                cited = [keys.get(found.passages[int(s.source[1:]) - 1].title, "?") for s in statements]
                row.update(model_s=round(time.perf_counter() - t1, 1), accepted=len(statements), dropped=dropped,
                           problem=problem, cites_expected=bool(set(cited) & set(expected)),
                           statements=[f"{s.text} [{s.source}]" for s in statements])
            rows.append(row)
    except AICancelled:
        return None
    finally:
        for ctx in contexts:
            ctx.engine.dispose()
        shutil.rmtree(folder, ignore_errors=True)
    return _write(Path(data_root), rows, settings, round(time.perf_counter() - started, 1))


def _write(data_root: Path, rows: list[dict[str, Any]], settings: Any, seconds: float) -> Path:
    asked = [r for r in rows if "accepted" in r]
    report = {
        "program": __version__, "model": settings.model, "search_model": settings.embedding_model or None,
        "seconds": seconds, "rows": rows,
        "retrieval_passed": sum(r["retrieval_ok"] for r in rows), "retrieval_total": len(rows),
        "model_asked": len(asked), "model_with_a_checked_statement": sum(r["accepted"] > 0 for r in asked),
        "model_cited_expected": sum(r["cites_expected"] for r in asked),
    }
    target = data_root / "logs" / f"rag_check_{time.strftime('%Y%m%d_%H%M%S')}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [f"# Kaynak kullanımı testi (RAG) — {time.strftime('%Y-%m-%d %H:%M')}", "",
             f"- Program {__version__}; sohbet modeli `{settings.model or '—'}`; arama modeli "
             f"`{settings.embedding_model or 'yok (kelime araması)'}`; süre {seconds} s",
             "- Sentetik test belgeleriyle çalışır; kendi belgelerinizin içeriği hakkında bir şey söylemez.", "",
             f"## Arama başarısı: {report['retrieval_passed']}/{report['retrieval_total']}", "",
             "| Soru | Beklenen | Bulunan | Sonuç |", "|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['id']} {r['question']} | {', '.join(r['expected']) or 'hiçbiri'} | "
                     f"{', '.join(r['found']) or '—'} | {'tamam' if r['retrieval_ok'] else 'BAŞARISIZ'} |")
    lines += ["", "## Model cevabı (arama sonucundan ayrı ölçülür)", ""]
    if not asked:
        lines.append("Model sorulmadı (yapay zekâ kapalı ya da model seçilmemiş).")
    else:
        lines.append(f"Kaynak denetiminden geçen cümle üretilen soru: {report['model_with_a_checked_statement']}/"
                     f"{len(asked)}; beklenen belgeye atıf: {report['model_cited_expected']}/{len(asked)}. "
                     "Cümlelerin teknik doğruluğunu bir mühendis değerlendirmelidir.")
        for r in asked:
            lines += ["", f"### {r['id']} — {r['question']} ({r['model_s']} s; kabul {r['accepted']}, "
                      f"elenen {r['dropped']}{'; ' + r['problem'] if r['problem'] else ''})"]
            lines += [f"- {s}" for s in r["statements"]] or ["- —"]
    md = target.with_suffix(".md")
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return md
