"""Turns stored library documents into searchable passages: page by page, resumable and cancellable."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

from gearinspect.ocr.tesseract import OcrProvider, OcrSettings
from gearinspect.parsers.ocr_fallback import OCR_METHOD, apply_ocr, pages_needing_ocr
from gearinspect.parsers.pdf_text import TEXT_LAYER, PdfText

from . import terms
from .chunker import _FOOT_NUMBER, TABLE_UNRELIABLE, Chunk, PageLine, Position, chunk_page
from .pdf_pages import iter_pages, page_lines

INDEX_VERSION = 2  # raise when chunking or normalisation changes: documents are then indexed again
# 1: 06C  2: two-column reading order, parent clauses, running heads left out
LOW_OCR_CONFIDENCE = 0.70

PENDING, PROCESSING, PAUSED = "PENDING", "PROCESSING", "PAUSED"
READY, PARTIAL, REVIEW, FAILED = "READY", "PARTIAL", "REVIEW", "FAILED"
USABLE = (READY, PARTIAL, REVIEW)
FINISHED = (*USABLE, FAILED)


class RunningHeads:
    """Leaves out the title or licence line that stands at the top or foot of page after page."""

    def __init__(self) -> None:
        self._seen: dict[str, int] = {}

    def strip(self, lines: list[PageLine], height: float) -> list[PageLine]:
        kept = []
        for line in lines:
            text = " ".join(line.text.split())
            edge = height and (line.bottom < height * 0.09 or line.top > height * 0.91)
            if not edge or len(text) < 8:
                kept.append(line)
                continue
            key = re.sub(r"\d+|\W+", " ", text).strip().casefold()
            self._seen[key] = self._seen.get(key, 0) + 1
            if self._seen[key] <= 2 or not key or _FOOT_NUMBER.match(text):  # the printed page number is read first
                kept.append(line)
        return kept


def needs_indexing(doc: dict[str, Any]) -> bool:
    """Not yet indexed, interrupted, or indexed by an older version (archived documents never)."""
    if doc["archived"]:
        return False
    return doc["status"] not in FINISHED or doc["index_version"] != INDEX_VERSION


def index_document(library_id: str, *, knowledge: Any, repository: Any, store: Any, ocr: OcrProvider | None = None,
                   cancel: Callable[[], bool] = lambda: False,
                   progress: Callable[[int, int], None] = lambda _done, _total: None) -> str:
    """Index one document and return its status. Continues after the last finished page."""
    doc = knowledge.document(library_id)
    if doc is None or doc["archived"]:
        return FAILED
    total = int(doc["page_count"])
    state = knowledge.state(library_id)
    start = 0
    position = Position()
    failed = flagged = 0
    if state and state["index_version"] == INDEX_VERSION and state["status"] in (PROCESSING, PAUSED):
        start = int(state["pages_done"])
        position = Position(state["clause"], state["heading"], knowledge.outline(library_id))
        failed, flagged = int(state["failed_pages"]), int(state["flagged"])
    else:
        knowledge.remove_index(library_id)
    knowledge.set_state(library_id, status=PROCESSING, pages_done=start, page_count=total, failed_pages=failed,
                        flagged=flagged, index_version=INDEX_VERSION, clause=position.clause,
                        heading=position.heading, message=None)
    source = repository.get_document(doc["document_id"])
    try:
        data = store.read(source["stored_path"])
    except (OSError, ValueError, TypeError) as exc:
        knowledge.set_state(library_id, status=FAILED, message=f"FILE_UNREADABLE:{type(exc).__name__}")
        return FAILED
    stored = knowledge.page_texts(library_id)
    engine = status = None
    if ocr is not None:
        status = ocr.status()
        engine = ocr.engine() if status.available else None
    heads = RunningHeads()
    try:
        for page, tables in iter_pages(data, start):
            if cancel():
                knowledge.set_state(library_id, status=PAUSED)
                return PAUSED
            index = page.index
            lines: list[PageLine] = []
            method, confidence = TEXT_LAYER, None
            unread = bool(pages_needing_ocr(PdfText((page,))))
            if unread and engine is not None:
                try:
                    outcome = _ocr_page(data, page, engine, status.version, ocr, cancel)
                except Exception:  # noqa: BLE001 - OCR failure of one page is recorded, not fatal
                    outcome = None
                if outcome is not None:
                    page, record = outcome
                    method = page.source
                    confidence = str(record.mean_confidence) if record and record.mean_confidence is not None else None
            if page.words:
                lines = heads.strip(page_lines(page, tables), float(page.height))
            elif index in stored:  # text read at import time (for example OCR) without positions
                method, text = stored[index]
                lines = [PageLine(t, i * 12.0, i * 12.0 + 10.0) for i, t in enumerate(text.splitlines()) if t.strip()]
            if not lines:
                failed += 1
            result = chunk_page(lines, tables, position, height=float(page.height) if page.words else 0.0,
                                ocr=method == OCR_METHOD)
            position = result.position
            if lines and index not in stored:
                knowledge.add_page_text(library_id, index, method, "\n".join(x.text for x in lines))
            rows = [_row(c, result.printed_page, method, confidence) for c in result.chunks]
            low = confidence is not None and float(confidence) < LOW_OCR_CONFIDENCE
            flagged += sum(1 for c in result.chunks if low or TABLE_UNRELIABLE in c.flags)
            knowledge.add_page_chunks(library_id, index, rows, {
                "pages_done": index + 1, "failed_pages": failed, "flagged": flagged,
                "clause": position.clause, "heading": position.heading})
            progress(index + 1, total)
    except MemoryError:
        knowledge.set_state(library_id, status=PAUSED, message="LOW_MEMORY")
        return PAUSED
    return _finish(knowledge, library_id)


def _finish(knowledge: Any, library_id: str) -> str:
    """The document's final status, with the reason."""
    state = knowledge.state(library_id)
    failed, flagged = int(state["failed_pages"]), int(state["flagged"])
    chunks = knowledge.chunk_count(library_id)
    if not chunks:
        final, message = FAILED, "NO_TEXT"
    elif failed:
        final, message = PARTIAL, None
    elif flagged > max(2, chunks * 0.2):
        final, message = REVIEW, None
    else:
        final, message = READY, None
    knowledge.set_state(library_id, status=final, message=message)
    return final


def _ocr_page(data: bytes, page: Any, engine: Any, version: str, ocr: OcrProvider,
              cancel: Callable[[], bool]) -> tuple[Any, Any] | None:
    """OCR one page. ``apply_ocr`` takes pages by their position in the file, so the pages before this
    one are stand-ins that need no OCR (they have a word)."""
    from gearinspect.parsers.pdf_text import PageText, Word

    index = page.index
    filler = Word("-", 0, 0, 0, 0)  # type: ignore[arg-type]
    pages = [PageText(i, page.width, page.height, 0, (filler,)) for i in range(index)] + [page]
    outcome = apply_ocr(data, PdfText(tuple(pages)), engine, version, ocr.settings or OcrSettings(), cancel=cancel)
    read = outcome.pdf.pages[index]
    if not read.words:
        return None
    return read, (outcome.records[0] if outcome.records else None)


def _row(chunk: Chunk, printed: str, method: str, confidence: str | None) -> dict[str, Any]:
    return {"printed_page": printed, "clause": chunk.clause, "heading": chunk.heading, "kind": chunk.kind,
            "text": chunk.text, "norm": terms.normalize("\n".join(x for x in (chunk.parents, chunk.heading, chunk.text) if x)),
            "bbox": json.dumps([round(v, 2) for v in chunk.bbox]) if chunk.bbox else None,
            "method": method, "confidence": confidence, "flags": json.dumps(sorted(chunk.flags))}


def unread_pages(knowledge: Any, doc: dict[str, Any]) -> list[int]:
    """Page indexes with no text (scanned without OCR, a picture, or a broken page)."""
    read = knowledge.index_summary(doc["id"])["pages"]
    return [i for i in range(int(doc["page_count"])) if i not in read]


def retry_unread(library_id: str, *, knowledge: Any, repository: Any, store: Any, ocr: OcrProvider | None = None,
                 cancel: Callable[[], bool] = lambda: False,
                 progress: Callable[[int, int], None] = lambda _done, _total: None) -> int:
    """Read only the pages that could not be read before (for example after OCR was installed); the passages
    of the other pages stay as they are. Returns how many pages now have text."""
    doc = knowledge.document(library_id)
    if doc is None or doc["archived"] or doc["status"] not in FINISHED:
        return 0
    wanted = unread_pages(knowledge, doc)
    if not wanted or ocr is None:
        return 0
    status = ocr.status()
    engine = ocr.engine() if status.available else None
    if engine is None:
        return 0
    data = store.read(repository.get_document(doc["document_id"])["stored_path"])
    done = flagged = 0
    outline = knowledge.outline(library_id)
    for n, index in enumerate(wanted, 1):
        if cancel():
            break
        page, tables = next(iter_pages(data, index))
        try:
            outcome = _ocr_page(data, page, engine, status.version, ocr, cancel)
        except Exception:  # noqa: BLE001 - this page stays unread
            outcome = None
        progress(n, len(wanted))
        if outcome is None:
            continue
        page, record = outcome
        confidence = str(record.mean_confidence) if record and record.mean_confidence is not None else None
        lines = page_lines(page, tables)
        if not lines:
            continue
        before = knowledge.last_position(library_id, index)
        result = chunk_page(lines, tables, Position(*before, outline=outline), height=float(page.height),
                            ocr=page.source == OCR_METHOD)
        knowledge.add_page_text(library_id, index, page.source, "\n".join(x.text for x in lines))
        if confidence is not None and float(confidence) < LOW_OCR_CONFIDENCE:
            flagged += len(result.chunks)
        done += 1
        state = knowledge.state(library_id)
        knowledge.add_page_chunks(library_id, index, [_row(c, result.printed_page, page.source, confidence)
                                                      for c in result.chunks],
                                  {"failed_pages": max(0, int(state["failed_pages"]) - 1),
                                   "flagged": int(state["flagged"]) + flagged})
        flagged = 0
    if done:
        _finish(knowledge, library_id)
    return done
