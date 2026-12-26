"""06C / 06C.1: a check of source use, on synthetic documents or on the user's own library.

Synthetic mode builds its own documents and one synthetic report in a temporary folder and knows what
each question should find, so every measure is pass/fail. Library mode asks the user's own documents
(read only) and reports which documents and passages each question used; whether an answer is
technically right has to be judged by an engineer. Reports stay in the local ``logs`` folder.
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
from gearinspect.knowledge_base import answer as knowledge_answer
from gearinspect.knowledge_base import quality, router, standards
from gearinspect.localization import Translator

# Invented numbers, names and texts: nothing here is real standard content.
DOCUMENTS: tuple[tuple[str, str, tuple[tuple[str, ...], ...]], ...] = (
    ("std_2013", "ISO 99991-1-2013 synthetic profile", (
        ("1 Contents", "4.1 Total profile deviation .............. 2", "4.2 Profile form deviation .............. 2"),
        ("4.1 Total profile deviation",
         "The total profile deviation is the distance of the measured profile from the design profile.",
         "4.2 Profile form deviation",
         "The profile form deviation is the waviness left after the mean line of the profile is removed."))),
    ("std_1995", "ISO 99991-1-1995 synthetic profile", (
        ("4.1 Total profile deviation",
         "This older synthetic edition calls the total profile deviation the overall involute error."),)),
    ("book", "Mustermann synthetic gear handbook", (
        ("7 Causes of profile errors",
         "Profile form deviation can be caused by a worn dressing tool or by vibration during gear grinding."),)),
    ("junk", "Synthetic licence and tables", (
        ("This synthetic copy is licensed to a test user. All rights reserved. Profile deviation text.",),
        ("| 3 |", "17"),)),
    ("coolant", "Synthetic coolant manual", (
        ("7 Coolant", "The coolant filter is cleaned weekly and the pump pressure is checked."),)),
)

# Each case: question, documents that may be used (empty: none), and what must hold.
CASES: tuple[dict[str, Any], ...] = (
    {"id": "R1", "q": "Toplam profil sapması (Fα) nedir?", "docs": ("std_2013", "std_1995", "book")},
    {"id": "R2", "q": "ISO 99991-1:2013'e göre toplam profil sapması (Fα) nedir?", "docs": ("std_2013",),
     "page": 2, "section": "4.1"},
    {"id": "R3", "q": "ISO 99991-1:1995'e göre toplam profil sapması nedir?", "docs": ("std_1995",), "page": 1},
    {"id": "R4", "q": "Mustermann'a göre profil hatalarının olası üretim nedenleri nelerdir?", "docs": ("book",),
     "section": "7"},
    {"id": "R5", "q": "ISO 99992-9'a göre profil sapması nasıl ölçülür?", "docs": (), "note": "kb.source_missing"},
    {"id": "R6", "q": "ISO 99991-1:2020'ye göre profil sapması nedir?", "docs": (), "note": "kb.edition_missing"},
    {"id": "R7", "q": "Schultze'ye göre profil sapması nedir?", "docs": (), "note": "kb.source_missing"},
    {"id": "R8", "q": "Salgı (Fr) nasıl değerlendirilir?", "docs": ()},
    {"id": "R9", "q": "Toplam profil sapması (Fα) ile profil form sapması (ffα) arasındaki fark nedir?",
     "docs": ("std_2013", "std_1995", "book")},
)
MULTI = ("- ISO 99991-1:2013'e göre profil sapması nedir?\n- Mustermann'a göre profil hatalarının nedenleri "
         "nelerdir?\n- Hangi ölçümler tolerans dışında?")
DEFAULT_LIBRARY_QUESTIONS = (
    "ISO 1328-1'e göre Fα ile ffα arasındaki fark nedir?",
    "Dudley'e göre profil hatalarının olası üretim nedenleri nelerdir?",
    "ISO/TR 10064-1'e göre profil sapması nasıl ölçülür?",
    "ISO 14253-1'e göre belirsizlik kararı nasıl etkiler?",
    "Taşlama sonrası profil form sapması neden artabilir?",
)
MEASURES = ("found", "answered", "document", "edition", "page", "support", "irrelevant", "junk", "not_found", "independent",
            "separate", "no_summary", "contradiction")


def split_questions(text: str) -> list[str]:
    """Library mode: one question per line."""
    return [line.strip(" -•\t") for line in (text or "").splitlines() if line.strip(" -•\t")]


def run(service: Any, data_root: Path, *, progress: Callable[[str], None] = lambda _line: None,
        cancel: Callable[[], bool] = lambda: False, questions: list[str] | None = None) -> Path | None:
    """``questions``: ask the user's own library instead of the synthetic documents. Writes
    ``logs/rag_check_*.md`` (and .json); returns the Markdown path, or None when cancelled."""
    from gearinspect.ai.provider import AICancelled

    started = time.perf_counter()
    try:
        if questions is not None:
            report = _library(service, questions, progress, cancel)
        else:
            report = _synthetic(service, progress, cancel)
    except AICancelled:
        return None
    if report is None:
        return None
    report = {"program": __version__, "model": service.ai_label()[2],
              "search_model": getattr(service.embedding_provider(), "model", None),
              "prompt_version": knowledge_answer.PROMPT_VERSION,
              "seconds": round(time.perf_counter() - started, 1), **report}
    return _write(Path(data_root), report)


def _ask(service: Any, provider: Any, question: str, tr: Translator, cancel: Callable[[], bool]) -> dict[str, Any]:
    """One question as the assistant searches it: route, sources, passages and checked statements."""
    started = time.perf_counter()
    route = router.route(question)
    context = service._knowledge_context(question, route=route, cancel=cancel)  # noqa: SLF001
    row: dict[str, Any] = {
        "question": question, "intent": route.intent, "requested": route.request.label or None,
        "notes": [tr.t(key, **dict(values)) for key, values in context.notes],
        "note_keys": [key for key, _v in context.notes],
        "passages": [{"k": f"K{n}", "document": p.title, "standard": p.standard, "edition": p.edition,
                      "page": p.page_index + 1, "section": " ".join(x for x in (p.clause, p.heading) if x),
                      "problem": quality.problem(p.text, p.kind, p.heading), "text": p.text}
                     for n, p in enumerate(context.passages, 1)],
        "search_s": round(time.perf_counter() - started, 2)}
    if context.named and not context.passages and context.searched:
        row["notes"].append(tr.t("kb.source_no_passage", name=context.label))
    if provider is not None and context.passages:
        started = time.perf_counter()
        rejected: list[str] = []
        statements, problem, dropped = knowledge_answer.model_statements(
            question, context.passages, provider, tr, cancel=cancel, rejected=rejected)
        row.update(model_s=round(time.perf_counter() - started, 1), dropped=dropped, rejected=rejected,
                   problem=problem, statements=[{"text": s.text, "source": s.source, "quote": s.quote,
                                                 "sentences": list(s.sentences)}
                                                for s in statements])
    return row


def _library(service: Any, questions: list[str], progress: Callable[[str], None],
             cancel: Callable[[], bool]) -> dict[str, Any] | None:
    provider = service.ai_provider() if service.assistant_available() else None
    tr = Translator("tr")
    rows = []
    for message in questions:
        for question in router.split(message):
            if cancel():
                return None
            progress(question)
            row = _ask(service, provider, question, tr, cancel)
            row["id"] = f"K{len(rows) + 1}"
            row["checks"] = _library_checks(row)
            rows.append(row)
    documents = []
    for d in service.knowledge_documents():
        ref = standards.of_document(d)
        documents.append({"title": d["title"], "standard": ref.text if ref else None, "status": d["status"],
                          "ai": bool(d["ai_enabled"])})
    return {"mode": "library", "documents": documents, "rows": rows}


def _library_checks(row: dict[str, Any]) -> dict[str, bool]:
    """What can be checked without knowing the right answer."""
    request = router.requested(row["question"])
    missing = any(k in ("kb.source_missing", "kb.source_disabled", "kb.edition_missing") for k in row["note_keys"])
    if missing:  # the source asked for is not in the library: saying so is the right answer
        return {"not_found": not row["passages"]}
    # 06C.2: an empty result is a failure, never a success
    checks = {"found": bool(row["passages"])}
    if "statements" in row:
        checks["answered"] = bool(row["statements"])
    if not row["passages"]:
        return checks
    checks["junk"] = not any(p["problem"] for p in row["passages"])
    if request.standards:
        keys = {r.key[1] for r in request.standards}
        found = [standards.find(f"{p['standard'] or ''}") or standards.find(p["document"]) for p in row["passages"]]
        if not request.names:
            checks["document"] = all(f and f[0].number in keys for f in found)
        years = {r.year for r in request.standards if r.year}
        if years:
            checks["edition"] = all(f and f[0].year in (None, *years) for f in found)
    return checks


def _synthetic(service: Any, progress: Callable[[str], None], cancel: Callable[[], bool]) -> dict[str, Any] | None:
    from gearinspect.synthetic.generator import render, scenario
    from gearinspect.synthetic.pdf_writer import TextItem, build_pdf

    from . import library
    from .config import DataPaths
    from .services import AnalysisService, create_context

    settings = service.ai_settings()
    available = service.assistant_available()
    folder = Path(tempfile.mkdtemp(prefix="gearinspect_rag_"))
    contexts: list[Any] = []
    try:
        ctx = create_context(DataPaths(folder / "data"))
        contexts.append(ctx)
        sandbox = AnalysisService(ctx.repository, ctx.paths)
        sandbox.ai_settings = lambda: settings  # type: ignore[method-assign] # the user's models, nothing saved
        sandbox.ai_provider = service.ai_provider  # type: ignore[method-assign]
        sandbox.embedding_provider = service.embedding_provider  # type: ignore[method-assign]
        keys: dict[str, str] = {}
        for key, title, pages in DOCUMENTS:
            path = folder / f"{key}.pdf"
            path.write_bytes(build_pdf([[TextItem(50, 60 + 22 * i, line) for i, line in enumerate(lines)]
                                        for lines in pages]))
            sandbox.add_library_document(path, library.LibraryImport(
                title=title, category=library.LibraryCategory.OTHER, authority=library.LibraryAuthority.UNKNOWN,
                access_status=library.AccessStatus.INTERNAL, imported_by="rag-check", authorized=True))
            keys[title] = key
        progress("index")
        sandbox.index_library(cancel=cancel)
        provider = sandbox.ai_provider() if available else None
        tr = Translator("tr")
        rows = []
        for case in CASES:
            if cancel():
                return None
            progress(f"{case['id']}: {case['q']}")
            row = _ask(sandbox, provider, case["q"], tr, cancel)
            row["id"], row["expected"] = case["id"], list(case["docs"])
            row["found"] = [keys.get(p["document"], "?") for p in row["passages"]]
            row["checks"] = _case_checks(case, row)
            rows.append(row)
        # an analysis is chosen: an independent question, several questions, and no unasked summaries
        report = scenario("nok", "tr")
        target = folder / "SYNTHETIC_RAG_nok.pdf"
        target.write_bytes(render(report))
        run_id = str(sandbox.analyze_pdf(target).run.id)
        for qid, message in (("A1", CASES[1]["q"]), ("A2", MULTI)):
            if cancel():
                return None
            progress(f"{qid}: {message.splitlines()[0]}")
            answer = sandbox.ask_assistant(message, "tr", scope_run=run_id, cancel=cancel)
            parts = answer.parts or (answer,)
            keys_of = [[k for k, _v in p.sections] for p in parts]
            if qid == "A1":
                checks = {"independent": "table" not in keys_of[0] and "assessment" not in keys_of[0]
                          and not any(c.tool == "get_run_summary" for c in answer.calls)}
            else:
                checks = {"separate": len(parts) == 3,
                          "no_summary": len(parts) == 3 and all("table" not in k for k in keys_of[:2])
                          and "table" in keys_of[2] and all(s.kind == "LIBRARY" for p in parts[:2]
                                                            for s in p.sources)}
            rows.append({"id": qid, "question": message, "analysis_selected": True, "checks": checks,
                         "answer": answer.text, "passages": []})
    finally:
        for c in contexts:
            c.engine.dispose()
        shutil.rmtree(folder, ignore_errors=True)
    return {"mode": "synthetic", "rows": rows}


def _case_checks(case: dict[str, Any], row: dict[str, Any]) -> dict[str, bool]:
    wanted, found = set(case["docs"]), row["found"]
    checks = {"junk": "junk" not in found and not any(p["problem"] for p in row["passages"]),
              "irrelevant": set(found) <= wanted}
    if wanted:
        checks["found"] = bool(found)
        checks["document"] = bool(wanted & set(found))
        if row.get("statements") is not None:
            checks["answered"] = bool(row["statements"])
    if case["id"] in ("R2", "R3"):
        checks["edition"] = bool(found) and set(found) == wanted
    if "page" in case or "section" in case:
        first = row["passages"][0] if row["passages"] else None
        checks["page"] = bool(first) and first["page"] == case.get("page", first["page"]) \
            and first["section"].startswith(case.get("section", ""))
    if "note" in case:
        checks["not_found"] = case["note"] in row["note_keys"] and not found
    if row.get("statements") is not None and not row.get("problem"):
        texts = {p["k"]: p["text"] for p in row["passages"]}
        checks["support"] = bool(row["statements"]) and all(s["source"] in texts for s in row["statements"])
        checks["contradiction"] = all(
            knowledge_answer.quoted_in(s["quote"], texts.get(s["source"], "")) for s in row["statements"])
    return checks


def _write(data_root: Path, report: dict[str, Any]) -> Path:
    rows = report["rows"]
    measures = {m: [sum(bool(r["checks"][m]) for r in rows if m in r["checks"]),
                    sum(m in r["checks"] for r in rows)] for m in MEASURES}
    report["measures"] = {m: v for m, v in measures.items() if v[1]}
    target = data_root / "logs" / f"rag_check_{time.strftime('%Y%m%d_%H%M%S')}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    tr = Translator("tr")
    synthetic = report["mode"] == "synthetic"
    lines = [f"# Kaynak kullanımı testi (RAG) — {time.strftime('%Y-%m-%d %H:%M')}", "",
             f"- Program {report['program']}; sohbet modeli `{report['model'] or '—'}`; arama modeli "
             f"`{report['search_model'] or 'yok (kelime araması)'}`; süre {report['seconds']} s",
             "- Sentetik test belgeleriyle çalışır; kendi belgelerinizin içeriği hakkında bir şey söylemez."
             if synthetic else
             "- Kendi kütüphanenizle çalışır. Bu dosya belgelerinizden alıntı içerir; bilgisayarınızda kalır.",
             "- Cümlelerin teknik doğruluğunu bir mühendis değerlendirmelidir.", "",
             "## Ölçümler (geçen / denetlenen)", "", "| Ölçüm | Sonuç |", "|---|---|"]
    failed = [r["id"] for r in rows if not all(r["checks"].values())]
    lines[-2:-2] = [f"**Sonuç: {len(rows) - len(failed)}/{len(rows)} soru denetimleri geçti."
                    + (f" Geçemeyenler: {', '.join(failed)}." if failed else "") + "**", ""]
    lines += [f"| {tr.t('rag.measure.' + m)} | {ok}/{total} |" for m, (ok, total) in report["measures"].items()]
    for r in rows:
        bad = [tr.t("rag.measure." + m) for m, ok in r["checks"].items() if not ok]
        lines += ["", f"## {r['id']} — {' / '.join(r['question'].splitlines())}", ""]
        lines.append(f"- Otomatik denetim: {'BAŞARISIZ: ' + ', '.join(bad) if bad else 'tamam'}")
        if r.get("analysis_selected"):
            lines += ["- Bir analiz seçiliyken soruldu.", "", "```", r["answer"], "```"]
            continue
        lines.append(f"- Soru türü: {r['intent']}; istenen kaynak: {r['requested'] or '—'}")
        lines += [f"- {note}" for note in r["notes"]]
        for p in r["passages"]:
            lines += ["", f"**[{p['k']}] {p['document']}** — sayfa {p['page']}"
                      + (f", bölüm {p['section']}" if p["section"] else ""), "",
                      "> " + " ".join(p["text"].split())]
        if not r["passages"]:
            lines.append("- Kullanılan bölüm yok.")
        if "statements" in r:
            lines += ["", f"Model cümleleri ({r['model_s']} s; elenen {r['dropped']}"
                      + (f": {', '.join(r['rejected'])}" if r["rejected"] else "")
                      + (f"; {r['problem']}" if r["problem"] else "") + "):", ""]
            lines += [f"- {s['text']} [{s['source']}] — alıntı: “{s['quote']}”" for s in r["statements"]] or ["- —"]
    md = target.with_suffix(".md")
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return md
