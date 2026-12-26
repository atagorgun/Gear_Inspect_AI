"""Hybrid search over indexed passages: terms (FTS5 or plain) and, when available, meaning (embeddings).

Only documents that are in use (AI use on, not archived) are searched for the AI. Nothing is sent
anywhere except to the local embedding model.
"""

from __future__ import annotations

import math
from array import array
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from gearinspect.ai.provider import AIError
from gearinspect.persistence.knowledge_repository import flags_of

from . import quality, standards, terms

CANDIDATES = 60
PER_DOCUMENT = 3
RRF_K = 60
# A passage found only by meaning must be this similar. A model-dependent heuristic, not a measured
# threshold: check it with the embedding model in use (docs/RAG_DESIGN.md).
SEMANTIC_FLOOR = 0.45
SEMANTIC_BAND = 0.08  # and this close to the best match
EMBED_BATCH = 16
SHORT = 220  # a shorter passage is shown with the text around it
CONTEXT_LIMIT = 900
LOW_CONFIDENCE = 0.70


@dataclass(frozen=True, slots=True)
class Passage:
    chunk_id: int
    library_id: str
    document_id: str
    title: str
    edition: str | None
    standard: str | None  # "ISO 1328-1:2013" as recorded or printed in the title
    category: str
    authority: str
    page_index: int
    printed_page: str
    clause: str
    heading: str
    text: str
    kind: str
    method: str
    confidence: str | None
    flags: tuple[str, ...]
    bbox: tuple[float, ...] | None
    matched: tuple[str, ...]  # glossary concepts found in it
    by_meaning: bool  # found only through the embedding model


@dataclass(frozen=True, slots=True)
class SearchResult:
    passages: tuple[Passage, ...]
    semantic: bool  # meaning search took part
    semantic_problem: str | None = None  # stable code when an embedding model is set but did not answer


def provider_key(provider: Any) -> str:
    """Vectors belong to one model build: another model (or an update of it) gets its own vectors."""
    digest = None
    try:
        digest = next((m.digest for m in provider.installed_models()
                       if m.name in (provider.model, f"{provider.model}:latest")), None)
    except (AIError, AttributeError):
        pass
    profile = getattr(provider, "profile", None)
    if profile is not None:  # a configured server: the same model name elsewhere may be another build
        return f"{profile.protocol}:{profile.host}:{provider.model}@{(digest or 'server')[:16]}"
    return f"ollama:{provider.model}@{(digest or 'unknown')[:16]}"


def pack(vector: list[float]) -> bytes:
    norm = math.sqrt(math.sumprod(vector, vector)) or 1.0
    return array("f", (v / norm for v in vector)).tobytes()


def embed_missing(knowledge: Any, provider: Any, *, cancel: Callable[[], bool] = lambda: False,
                  progress: Callable[[int], None] = lambda _n: None) -> int:
    """Vectors for every passage in use that has none yet for this model. Raises AIError."""
    ids = [d["id"] for d in knowledge.documents() if d["ai_enabled"]]
    key = provider_key(provider)
    done = 0
    while not cancel():
        batch = knowledge.missing_vectors(key, ids, EMBED_BATCH)
        if not batch:
            break
        vectors = provider.embed([r["text"] for r in batch], cancel=cancel)
        knowledge.add_vectors(key, [(r["id"], pack(v)) for r, v in zip(batch, vectors, strict=True)])
        done += len(batch)
        progress(done)
    return done


def _meaning(knowledge: Any, provider: Any, query: str, ids: list[str],
             cancel: Callable[[], bool] | None) -> list[tuple[int, float]]:
    stored = knowledge.vectors(provider_key(provider), ids)
    if not stored:
        return []
    target = array("f", pack(provider.embed([query], cancel=cancel)[0]))
    scored = []
    for chunk_id, blob in stored:
        vector = array("f", blob)
        if len(vector) == len(target):
            scored.append((chunk_id, math.sumprod(target, vector)))
    scored.sort(key=lambda x: (-x[1], x[0]))
    if not scored:
        return []
    floor = max(SEMANTIC_FLOOR, scored[0][1] - SEMANTIC_BAND)
    return [x for x in scored[:CANDIDATES] if x[1] >= floor]


def _passage(row: dict[str, Any], doc: dict[str, Any], matched: list[str], by_meaning: bool) -> Passage:
    ref = standards.of_document(doc)
    bbox = row.get("bbox")
    return Passage(
        chunk_id=int(row["id"]), library_id=doc["id"], document_id=doc["document_id"], title=doc["title"],
        edition=doc["edition"], standard=ref.text if ref else None, category=doc["category"],
        authority=doc["authority"], page_index=int(row["page_index"]), printed_page=row["printed_page"],
        clause=row["clause"], heading=row["heading"], text=row["text"], kind=row["kind"], method=row["method"],
        confidence=row["confidence"], flags=tuple(flags_of(row)),
        bbox=tuple(float(v) for v in bbox.strip("[]").split(",")) if bbox else None,
        matched=tuple(matched), by_meaning=by_meaning)


def _with_context(knowledge: Any, row: dict[str, Any]) -> dict[str, Any]:
    """A short passage completed with its neighbours of the same page and section."""
    if len(row["text"]) >= SHORT or row["kind"] != "TEXT":
        return row
    parts = [row]
    for other in knowledge.neighbours(row["library_id"], int(row["id"])):
        same = other["page_index"] == row["page_index"] and other["kind"] == "TEXT" \
            and (other["clause"], other["heading"]) == (row["clause"], row["heading"])
        if same and not quality.problem(other["text"], other["kind"], other["heading"]) \
                and sum(len(x["text"]) for x in parts) + len(other["text"]) <= CONTEXT_LIMIT:
            parts.append(other)
    if len(parts) == 1:
        return row
    parts.sort(key=lambda x: x["id"])
    boxes = [[float(v) for v in x["bbox"].strip("[]").split(",")] for x in parts if x.get("bbox")]
    box = [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes),
           max(b[3] for b in boxes)] if boxes else None
    return {**row, "text": "\n".join(x["text"] for x in parts), "bbox": str(box) if box else None}


def search(knowledge: Any, query: str, *, concepts: list[terms.Concept] | None = None, provider: Any = None,
           library_ids: list[str] | None = None, ai_only: bool = True, prefer: set[str] | None = None,
           limit: int = 6, cancel: Callable[[], bool] | None = None) -> SearchResult:
    """The most relevant passages. ``concepts`` replaces the ones read from ``query``; ``prefer`` = library
    ids ranked first among equals (for example the standard named on the report)."""
    docs = {d["id"]: d for d in knowledge.documents()
            if (d["ai_enabled"] or not ai_only) and (library_ids is None or d["id"] in library_ids)}
    ids = list(docs)
    concepts = terms.concepts(query) if concepts is None else concepts
    if not ids or not (concepts or query.strip()):
        return SearchResult((), False)
    if knowledge.has_fts():
        lexical = knowledge.search_fts(terms.fts_query(concepts), ids, CANDIDATES * 3)
    else:
        lexical = knowledge.search_like([p for c in concepts for p in c.phrases], ids, CANDIDATES * 3)
    meaning: list[tuple[int, float]] = []
    problem = None
    if provider is not None and query.strip():
        try:
            meaning = _meaning(knowledge, provider, query, ids, cancel)
        except AIError as exc:
            problem = exc.code
    rows = knowledge.chunks([*lexical, *(i for i, _s in meaning)])
    specific = {c.id for c in concepts if c.specific and c.id not in terms.GENERIC}
    found: dict[int, list[str]] = {}
    for chunk_id in lexical:
        row = rows.get(chunk_id)
        if row is None:
            continue
        hit = terms.matched(concepts, row["norm"])
        # a passage must be about what was asked: an engineering term when the question names one,
        # else at least two of its words (one word alone matches far too much)
        if (specific and specific & set(hit)) or (not specific and len(hit) >= min(2, len(concepts))
                                                  and not set(hit) <= terms.GENERIC - {"CAUSE"}):
            found[chunk_id] = hit
    weight = {c.id: (3 if c.specific and c.id not in terms.GENERIC else 1) for c in concepts}
    order = {chunk_id: n for n, chunk_id in enumerate(lexical)}
    ranked = sorted(found, key=lambda i: (-sum(weight.get(c, 1) for c in found[i]), order[i]))[:CANDIDATES]
    score: dict[int, float] = {}
    for n, chunk_id in enumerate(ranked):
        score[chunk_id] = 1 / (RRF_K + n)
    for n, (chunk_id, _sim) in enumerate(meaning):
        score[chunk_id] = score.get(chunk_id, 0) + 1 / (RRF_K + n)
    if ai_only:  # page numbers, contents, licence text and garble are never evidence
        for chunk_id in list(score):
            row = rows.get(chunk_id)
            if row is None or quality.problem(row["text"], row["kind"], row["heading"]):
                del score[chunk_id]
    for chunk_id in score:
        row = rows.get(chunk_id)
        if row is None:
            continue
        if prefer and row["library_id"] in prefer:
            score[chunk_id] += 1 / RRF_K
        head = terms.matched(concepts, terms.normalize(row["heading"]))
        if specific & set(head):
            score[chunk_id] += 0.5 / RRF_K  # the section is about what was asked
        full = terms.normalize(query.strip(" ?.!"))
        if len(full) > 8 and full in row["norm"]:
            score[chunk_id] += 0.5 / RRF_K  # the words exactly as asked
        if docs[row["library_id"]]["authority"] == "NORMATIVE":
            score[chunk_id] += 0.1 / RRF_K
        if row["confidence"] is not None and float(row["confidence"]) < LOW_CONFIDENCE:
            score[chunk_id] -= 0.5 / RRF_K
    # every engineering term asked about gets its best passage first (a comparison needs both sides)
    order_by_score = sorted(score, key=lambda i: (-score[i], i))
    first = [next((i for i in order_by_score if c in found.get(i, ())), None)
             for c in (x.id for x in concepts if x.id in specific)]
    order_by_score = list(dict.fromkeys([*(i for i in first if i is not None), *order_by_score]))
    passages: list[Passage] = []
    per_doc: dict[str, int] = {}
    seen: list[tuple[Any, frozenset[str]]] = []
    for chunk_id in order_by_score:
        row = rows.get(chunk_id)
        if row is None or per_doc.get(row["library_id"], 0) >= PER_DOCUMENT:
            continue
        # the same text again: in this document, or in a second copy of the same standard and edition
        ref = standards.of_document(docs[row["library_id"]])
        origin = (ref.key, ref.year) if ref else ()
        words = frozenset(row["norm"].split())
        if any(o == origin and len(words & w) > 0.9 * max(len(words | w), 1) for o, w in seen):
            continue
        seen.append((origin, words))
        per_doc[row["library_id"]] = per_doc.get(row["library_id"], 0) + 1
        if ai_only:
            row = _with_context(knowledge, row)
            row = {**row, "text": quality.clean(row["text"])}
        passages.append(_passage(row, docs[row["library_id"]], found.get(chunk_id, []), chunk_id not in found))
        if len(passages) == limit:
            break
    return SearchResult(tuple(passages), bool(meaning), problem)
