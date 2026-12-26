"""What was read of each library document, in numbers, and which documents look like the same one."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from gearinspect.parsers.ocr_fallback import OCR_METHOD

from . import indexer, standards
from .search import provider_key

SAME_TEXT = 0.9  # share of common passages


@dataclass(frozen=True, slots=True)
class DocumentState:
    pages: int
    read: int
    ocr: int
    unread: tuple[int, ...]  # page numbers from 1
    passages: int
    vectors: int | None  # None: no search model is set
    updated_at: str | None
    reasons: tuple[str, ...]  # stable codes: why PARTIAL, REVIEW or FAILED
    duplicates: tuple[str, ...]  # titles of documents with the same content or the same standard and edition


def state(knowledge: Any, doc: dict[str, Any], embedder: Any = None) -> DocumentState:
    summary = knowledge.index_summary(doc["id"], provider_key(embedder) if embedder is not None else None)
    pages = summary["pages"]
    total = int(doc["page_count"])
    finished = doc["status"] in indexer.FINISHED
    unread = tuple(i + 1 for i in range(total) if i not in pages) if finished else ()
    stored = knowledge.state(doc["id"]) or {}
    reasons = []
    if unread:
        reasons.append("UNREAD_PAGES")
    if int(stored.get("flagged") or 0) and doc["status"] == indexer.REVIEW:
        reasons.append("WEAK_TEXT")
    message = str(stored.get("message") or "")
    if message and doc["status"] in (indexer.FAILED, indexer.PAUSED):
        reasons.append(message.split(":")[0])
    return DocumentState(total, len(pages), sum(m == OCR_METHOD for m in pages.values()), unread, summary["chunks"],
                         summary["vectors"] if embedder is not None else None, stored.get("updated_at"),
                         tuple(reasons), duplicates(knowledge, doc))


def duplicates(knowledge: Any, doc: dict[str, Any]) -> tuple[str, ...]:
    """Shown to the user; nothing is ever deleted because of it."""
    ref = standards.of_document(doc)
    own: frozenset[str] | None = None
    out = []
    for other in knowledge.documents():
        if other["id"] == doc["id"]:
            continue
        theirs = standards.of_document(other)
        if ref is not None and theirs is not None and ref.year and (ref.body, ref.key, ref.year) == (
                theirs.body, theirs.key, theirs.year):
            out.append(other["title"])
            continue
        if abs(int(other["page_count"]) - int(doc["page_count"])) > 2:
            continue
        own = frozenset(knowledge.fingerprint(doc["id"])) if own is None else own
        text = frozenset(knowledge.fingerprint(other["id"]))
        if own and text and len(own & text) >= SAME_TEXT * max(len(own), len(text)):
            out.append(other["title"])
    return tuple(out)
