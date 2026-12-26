"""Local reference library: import authorized documents and search them with citations (S4).

An imported document is a *reference* only. It never becomes a rule: rules
come solely from the rule registry (``gearinspect.rules``), where each one
needs a validated, edition-specific source and independent tests. Search
results carry document, page and text so the user can open the source.

Import is refused unless the user explicitly confirms that they are
authorized to store the document locally (licensed standards stay with the
licensee; nothing is uploaded). Text comes from the PDF text layer; OCR text
(scanned pages) is stored and marked as OCR. Search runs on SQLite FTS5
when available, else on a plain substring match. User text is never passed
to FTS5 as query syntax: each term is quoted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from uuid import uuid4

from gearinspect.domain.enums import SourceKind
from gearinspect.domain.models import Document
from gearinspect.ocr.tesseract import OcrProvider, OcrSettings
from gearinspect.parsers.ocr_fallback import apply_ocr, pages_needing_ocr
from gearinspect.parsers.pdf_text import PageText, extract_text
from gearinspect.persistence.repository import Repository

from .importer import DocumentStore, read_source, sha256_hex


class LibraryCategory(StrEnum):
    STANDARD = "STANDARD"
    COMPANY_SPEC = "COMPANY_SPEC"
    CUSTOMER_SPEC = "CUSTOMER_SPEC"
    VENDOR_MANUAL = "VENDOR_MANUAL"
    OTHER = "OTHER"
    # 06C
    ISO_STANDARD = "ISO_STANDARD"
    DIN_STANDARD = "DIN_STANDARD"
    AGMA_STANDARD = "AGMA_STANDARD"
    BOOK = "BOOK"
    ARTICLE = "ARTICLE"
    QUALITY_PROCEDURE = "QUALITY_PROCEDURE"
    ENGINEER_NOTE = "ENGINEER_NOTE"
    MANUFACTURER_DOC = "MANUFACTURER_DOC"


MAX_LIBRARY_BYTES = 300 * 1024 * 1024  # books and scanned standards are larger than reports


class LibraryAuthority(StrEnum):
    """What the document claims to be; recorded as stated by the user, not verified by the software."""

    NORMATIVE = "NORMATIVE"
    INFORMATIVE = "INFORMATIVE"
    UNKNOWN = "UNKNOWN"


class AccessStatus(StrEnum):
    LICENSED = "LICENSED"  # licensed copy held by the user's organization
    PUBLIC = "PUBLIC"  # publicly and legally available
    INTERNAL = "INTERNAL"  # the organization's own document


class LibraryErrorCode(StrEnum):
    NOT_AUTHORIZED = "LIBRARY_NOT_AUTHORIZED"
    TITLE_REQUIRED = "LIBRARY_TITLE_REQUIRED"
    IMPORTER_REQUIRED = "LIBRARY_IMPORTER_REQUIRED"
    DUPLICATE = "LIBRARY_DUPLICATE"
    NO_TEXT = "LIBRARY_NO_TEXT"


class LibraryError(ValueError):
    def __init__(self, code: LibraryErrorCode) -> None:
        super().__init__(str(code))
        self.code = code


@dataclass(frozen=True, slots=True)
class LibraryImport:
    title: str
    category: LibraryCategory
    authority: LibraryAuthority
    access_status: AccessStatus
    imported_by: str  # self-reported
    authorized: bool  # explicit user confirmation that local storage is permitted
    edition: str | None = None  # as printed; never inferred
    language: str | None = None
    note: str | None = None


@dataclass(frozen=True, slots=True)
class LibraryHit:
    library_id: str
    title: str
    edition: str | None
    page_index: int
    snippet: str
    source: str  # extraction method of the page (text layer or OCR)


_TERM = re.compile(r"\w[\w.\-/]*", re.UNICODE)
MAX_TERMS = 8


def query_terms(query: str) -> list[str]:
    """Plain words from user input (FTS5 operators and punctuation are not interpreted)."""
    return _TERM.findall(query)[:MAX_TERMS]


def fts_match(terms: list[str]) -> str:
    """Each term as a quoted FTS5 string (AND of all terms)."""
    return " ".join('"' + t.replace('"', '""') + '"' for t in terms)


def page_text(page: PageText) -> str:
    return "\n".join(line.text for line in page.lines())


def _document_record(path: Path, data: bytes, sha: str, existing: dict | None, *, repository: Repository,
                     store: DocumentStore) -> str:
    """The stored original and its document record (reused when the file is already known)."""
    if existing is not None:
        store.store(data, sha)
        return str(existing["id"])
    relative, created = store.store(data, sha)
    doc = Document(sha256=sha, original_name=Path(path).name, media_type="application/pdf",
                   size_bytes=len(data), source_kind=SourceKind.AUTHORIZED,
                   import_time=datetime.now(timezone.utc), stored_path=relative)
    try:
        repository.add_document(doc)
    except Exception:
        if created:
            store.discard_new(relative)
        raise
    return str(doc.id)


def _library_row(library_id: str, document_id: str, meta: LibraryImport, page_count: int) -> dict:
    return {
        "id": library_id, "document_id": str(document_id), "title": meta.title.strip(),
        "edition": (meta.edition or "").strip() or None, "category": meta.category.value,
        "authority": meta.authority.value, "access_status": meta.access_status.value,
        "language": meta.language, "page_count": page_count,
        "imported_at": datetime.now(timezone.utc).isoformat(), "imported_by": meta.imported_by.strip(),
        "note": (meta.note or "").strip() or None,
    }


def import_document(path: Path, meta: LibraryImport, *, repository: Repository, store: DocumentStore,
                    ocr: OcrProvider | None = None) -> str:
    """Store the original and its page texts; returns the library id. Nothing is stored on refusal."""
    if not meta.authorized:
        raise LibraryError(LibraryErrorCode.NOT_AUTHORIZED)
    if not meta.title.strip():
        raise LibraryError(LibraryErrorCode.TITLE_REQUIRED)
    if not meta.imported_by.strip():
        raise LibraryError(LibraryErrorCode.IMPORTER_REQUIRED)
    data = read_source(Path(path))
    sha = sha256_hex(data)
    pdf = extract_text(data)
    ocr_records: tuple = ()  # type: ignore[type-arg]
    if pages_needing_ocr(pdf) and ocr is not None:
        status = ocr.status()
        if status.available:
            outcome = apply_ocr(data, pdf, ocr.engine(), status.version, ocr.settings or OcrSettings())
            pdf, ocr_records = outcome.pdf, outcome.records
    pages = [(p.index, p.source, page_text(p)) for p in pdf.pages]
    pages = [p for p in pages if p[2].strip()]
    if not pages:
        raise LibraryError(LibraryErrorCode.NO_TEXT)

    existing = repository.find_document_by_sha256(sha)
    if existing is not None and repository.library_document_for(existing["id"]) is not None:
        raise LibraryError(LibraryErrorCode.DUPLICATE)
    document_id = _document_record(path, data, sha, existing, repository=repository, store=store)
    if ocr_records:
        repository.save_ocr_pages(document_id, ocr_records)  # original OCR output, unchanged
    library_id = str(uuid4())
    row = _library_row(library_id, document_id, meta, len(pdf.pages))
    repository.add_library_document(row, pages, fts=repository.has_fts())
    return library_id


def register_document(path: Path, meta: LibraryImport, *, repository: Repository, store: DocumentStore) -> str:
    """06C: store the original and its metadata at once; its text is read later by the background indexer.
    Same refusals as ``import_document``; the same file is never stored twice."""
    from gearinspect.knowledge_base.pdf_pages import count_pages

    if not meta.authorized:
        raise LibraryError(LibraryErrorCode.NOT_AUTHORIZED)
    if not meta.title.strip():
        raise LibraryError(LibraryErrorCode.TITLE_REQUIRED)
    if not meta.imported_by.strip():
        raise LibraryError(LibraryErrorCode.IMPORTER_REQUIRED)
    data = read_source(Path(path), max_bytes=MAX_LIBRARY_BYTES)
    sha = sha256_hex(data)
    existing = repository.find_document_by_sha256(sha)
    if existing is not None and repository.library_document_for(existing["id"]) is not None:
        raise LibraryError(LibraryErrorCode.DUPLICATE)
    pages = count_pages(data)
    document_id = _document_record(path, data, sha, existing, repository=repository, store=store)
    library_id = str(uuid4())
    repository.add_library_document(_library_row(library_id, document_id, meta, pages), [], fts=False)
    return library_id


def _like_snippet(text: str, term: str, width: int = 60) -> str:
    i = text.lower().find(term.lower())
    if i < 0:
        return text[:width * 2].strip()
    start, end = max(0, i - width), min(len(text), i + len(term) + width)
    return ("… " if start else "") + text[start:i] + "[" + text[i:i + len(term)] + "]" + text[i + len(term):end] + (
        " …" if end < len(text) else "")


def search(query: str, *, repository: Repository, limit: int = 50) -> list[LibraryHit]:
    """Citations (document, page, snippet) for all terms of ``query``; empty for an empty query."""
    terms = query_terms(query)
    if not terms:
        return []
    docs = {d["id"]: d for d in repository.library_documents()}
    sources = repository.library_page_sources()
    hits: list[LibraryHit] = []
    if repository.has_fts():
        rows = repository.search_library_fts(fts_match(terms), limit)
        snippets = [(r["library_id"], r["page_index"], r["snippet"]) for r in rows]
    else:
        rows = repository.search_library_like(terms, limit)
        snippets = [(r["library_id"], r["page_index"], _like_snippet(r["text"], terms[0])) for r in rows]
    for library_id, page_index, snippet in snippets:
        doc = docs.get(library_id)
        if doc is None:
            continue
        hits.append(LibraryHit(library_id=library_id, title=doc["title"], edition=doc["edition"],
                               page_index=int(page_index), snippet=" ".join(snippet.split()),
                               source=sources.get((library_id, int(page_index)), "")))
    return hits
