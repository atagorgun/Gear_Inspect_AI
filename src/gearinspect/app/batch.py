"""05F: batch import queue - several files or folders, one after another, per-file status.

Two modes:

* ``STORE_ONLY`` ("store and classify, no reading"): the original is stored once (content hash; a file
  imported before is reused, T11) and its kind is detected from the text layer only (report layout,
  drawing, image-only, unknown). No value is read, no OCR runs, no analysis is created.
* ``STORE_AND_READ``: reports are analysed exactly as on New analysis (``analyze_pdf``), drawings are
  read exactly as on the Drawings page (``read_drawing``). Every analysis is stored separately; a file
  imported before gives a new analysis that reuses the stored original (T11).

Files are processed strictly one after another. Cancel stops the running file through the pipeline's
own cancellation (which never saves a partial run, T31) and marks every file not started yet as
cancelled; nothing of a cancelled file is evaluated. Retry puts failed and cancelled files back.

The detected kind is layout-based candidate information shown to the person; it never sets a verdict.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import Any
from uuid import UUID

from gearinspect.domain.enums import SourceKind
from gearinspect.domain.models import Document
from gearinspect.parsers import devices
from gearinspect.parsers.drawing_gear import drawing_indicators, find_rows, find_tables, text_layer_words
from gearinspect.parsers.drawing_synthetic import detect_drawing, is_synthetic_drawing
from gearinspect.parsers.pdf_text import PdfError, PdfText, extract_text
from gearinspect.parsers.registry import detect
from gearinspect.persistence.repository import Repository
from gearinspect.synthetic import drawing_format as drawing_fmt

from .importer import DocumentImportError, DocumentStore, read_source, sha256_hex
from .pipeline import CancelToken, JobStatus

MAX_FOLDER_FILES = 5000  # a folder with more PDFs is refused (the person picks a smaller folder)


class BatchMode(StrEnum):
    STORE_ONLY = "STORE_ONLY"
    STORE_AND_READ = "STORE_AND_READ"


class DocumentKind(StrEnum):
    REPORT = "REPORT"  # a supported report layout was recognised
    DRAWING = "DRAWING"  # synthetic drawing format or a text-layer gear table with drawing features
    NO_TEXT_LAYER = "NO_TEXT_LAYER"  # image only: the kind needs OCR (done only when reading)
    UNKNOWN = "UNKNOWN"


class ItemStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    STORED = "STORED"  # STORE_ONLY finished
    DONE = "DONE"  # STORE_AND_READ finished (analysis stored or drawing read)
    FAILED = "FAILED"
    CANCELED = "CANCELED"


FINISHED = (ItemStatus.STORED, ItemStatus.DONE, ItemStatus.FAILED, ItemStatus.CANCELED)
RETRYABLE = (ItemStatus.FAILED, ItemStatus.CANCELED)


@dataclass(frozen=True, slots=True)
class Classification:
    kind: DocumentKind
    vendor: str | None = None
    layout: str | None = None
    synthetic: bool = False


@dataclass(frozen=True, slots=True)
class QueueItem:
    path: Path
    status: ItemStatus = ItemStatus.QUEUED
    code: str | None = None  # error or cancel code
    kind: DocumentKind | None = None
    vendor: str | None = None
    layout: str | None = None
    document_id: str | None = None
    reused_document: bool = False
    run_id: str | None = None
    program_verdict: str | None = None
    stage: str | None = None
    note: str | None = None  # result of the ``after`` step (e.g. 05G: already in the reference archive)


def collect_pdfs(paths: Iterable[Path]) -> tuple[list[Path], list[Path]]:
    """(PDF files, skipped entries). Folders are searched recursively in name order; files that are not
    PDF are skipped; the same path is listed once."""
    found: list[Path] = []
    skipped: list[Path] = []
    seen: set[Path] = set()

    def add(p: Path) -> None:
        key = p.resolve()
        if key not in seen:
            seen.add(key)
            found.append(p)

    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            pdfs = sorted((c for c in p.rglob("*") if c.is_file() and c.suffix.lower() == ".pdf"),
                          key=lambda c: str(c.relative_to(p)).casefold())
            if len(pdfs) > MAX_FOLDER_FILES:
                skipped.append(p)
                continue
            for c in pdfs:
                add(c)
        elif p.suffix.lower() == ".pdf":
            add(p)
        else:
            skipped.append(p)
    return found, skipped


def classify(pdf: PdfText, data: bytes) -> Classification:
    """Kind of a document from its text layer only (no OCR, no value reading)."""
    report = detect(pdf, devices.all_adapters())
    synthetic = report.synthetic_marker or is_synthetic_drawing(pdf)
    if report.adapter is not None and report.probe is not None:
        return Classification(DocumentKind.REPORT, report.probe.vendor, report.probe.layout, synthetic)
    if detect_drawing(pdf) is not None:
        return Classification(DocumentKind.DRAWING, None, drawing_fmt.FORMAT_ID, synthetic)
    if not pdf.has_text:
        return Classification(DocumentKind.NO_TEXT_LAYER, synthetic=synthetic)
    for page in pdf.pages:
        if not page.words:
            continue
        words = text_layer_words(data, page.index)
        tables = find_tables(find_rows(words))
        if not tables:
            continue
        table_words = {id(w) for t in tables for r in t for w in r.words()}
        if drawing_indicators([w for w in words if id(w) not in table_words]):
            return Classification(DocumentKind.DRAWING, synthetic=synthetic)
    if any(p.unread_image for p in pdf.pages):
        return Classification(DocumentKind.NO_TEXT_LAYER, synthetic=synthetic)
    return Classification(DocumentKind.UNKNOWN, synthetic=synthetic)


@dataclass(frozen=True, slots=True)
class StoreOutcome:
    status: JobStatus
    code: str | None = None
    document_id: UUID | None = None
    reused: bool = False
    classification: Classification | None = None


def store_and_classify(path: Path, *, repository: Repository, store: DocumentStore,
                       cancel: CancelToken | None = None) -> StoreOutcome:
    """Store the original once (hash) and detect its kind. Nothing is read or evaluated."""
    cancel = cancel or CancelToken()
    try:
        data = read_source(Path(path))
        if cancel.cancelled:
            return StoreOutcome(JobStatus.CANCELED, "CANCELED")
        sha = sha256_hex(data)
        pdf = extract_text(data)
        found = classify(pdf, data)
        if cancel.cancelled:  # last point before anything is written
            return StoreOutcome(JobStatus.CANCELED, "CANCELED")
        existing = repository.find_document_by_sha256(sha)
        if existing is not None:
            store.store(data, sha)  # verifies the preserved original still matches its hash
            return StoreOutcome(JobStatus.DONE, document_id=UUID(existing["id"]), reused=True, classification=found)
        relative, created = store.store(data, sha)
        doc = Document(sha256=sha, original_name=Path(path).name, media_type="application/pdf",
                       size_bytes=len(data),
                       source_kind=SourceKind.SYNTHETIC if found.synthetic else SourceKind.AUTHORIZED,
                       import_time=datetime.now(timezone.utc), stored_path=relative,
                       vendor=found.vendor, layout=found.layout)
        try:
            repository.add_document(doc)
        except Exception:
            if created:
                store.discard_new(relative)
            raise
        return StoreOutcome(JobStatus.DONE, document_id=doc.id, classification=found)
    except (DocumentImportError, PdfError) as exc:
        return StoreOutcome(JobStatus.FAILED, str(exc.code))


def classify_file(path: Path) -> Classification | None:
    """Kind of a file on disk (None: not readable as a PDF)."""
    try:
        data = read_source(Path(path))
        return classify(extract_text(data), data)
    except (DocumentImportError, PdfError):
        return None


class BatchControl:
    """Cancel for a running queue: stops the current file and every file not started yet."""

    def __init__(self) -> None:
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._current: CancelToken | None = None

    def new_token(self) -> CancelToken:
        with self._lock:
            self._current = CancelToken()
            if self._stop.is_set():
                self._current.cancel()
            return self._current

    def cancel(self) -> None:
        with self._lock:
            self._stop.set()
            if self._current is not None:
                self._current.cancel()

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()


def process_item(item: QueueItem, mode: BatchMode, service: Any, token: CancelToken,
                 progress: Callable[[str], None] = lambda _s: None, brand: str | None = None) -> QueueItem:
    """Process one file. ``service`` is an AnalysisService (store_document, analyze_pdf, read_drawing).

    ``brand`` (04D-1): the device brand the user selected for the queue; reports are read only by that
    brand's readers. Drawings and STORE_ONLY ignore it."""
    if mode is BatchMode.STORE_ONLY:
        out = service.store_document(item.path, cancel=token)
        c = out.classification
        status = {JobStatus.DONE: ItemStatus.STORED, JobStatus.CANCELED: ItemStatus.CANCELED}.get(
            out.status, ItemStatus.FAILED)
        return replace(item, status=status, code=out.code, kind=c.kind if c else None,
                       vendor=c.vendor if c else None, layout=c.layout if c else None,
                       document_id=str(out.document_id) if out.document_id else None, reused_document=out.reused,
                       stage=None)
    found = classify_file(item.path)
    item = replace(item, kind=found.kind if found else None, vendor=found.vendor if found else None,
                   layout=found.layout if found else None)

    def step(stage: Any) -> None:
        progress(getattr(stage, "value", str(stage)))

    if found is not None and found.kind is DocumentKind.DRAWING:
        d = service.read_drawing(item.path, cancel=token, progress=step)
        status = {JobStatus.DONE: ItemStatus.DONE, JobStatus.CANCELED: ItemStatus.CANCELED}.get(
            d.status, ItemStatus.FAILED)
        return replace(item, status=status, code=d.code, stage=None,
                       document_id=str(d.document_id) if d.document_id else None,
                       reused_document=d.reused_reading)
    o = (service.analyze_pdf(item.path, cancel=token, progress=step) if brand is None
         else service.analyze_pdf(item.path, cancel=token, progress=step, brand=brand))
    status = {JobStatus.DONE: ItemStatus.DONE, JobStatus.CANCELED: ItemStatus.CANCELED}.get(
        o.status, ItemStatus.FAILED)
    return replace(item, status=status, code=o.code, stage=None,
                   document_id=str(o.document_id) if o.document_id else None, reused_document=o.reused_document,
                   run_id=str(o.run.id) if o.run is not None else None,
                   program_verdict=o.run.scoped_verdict.verdict.value if o.run is not None else None)


def run_queue(items: list[QueueItem], mode: BatchMode, service: Any, control: BatchControl,
              on_update: Callable[[int, QueueItem], None] = lambda _i, _it: None,
              after: Callable[[QueueItem], QueueItem] | None = None,
              brand: str | None = None) -> list[QueueItem]:
    """Process every QUEUED item in order; returns the final list. Never raises for one file: an
    unexpected error marks that file FAILED (INTERNAL_ERROR) and the queue continues.

    ``after`` runs in the same worker for every stored or finished file (05G: register it in the
    reference archive)."""
    result = list(items)
    for index, item in enumerate(result):
        if item.status is not ItemStatus.QUEUED:
            continue
        if control.stopped:
            result[index] = replace(item, status=ItemStatus.CANCELED, code="NOT_STARTED")
            on_update(index, result[index])
            continue
        token = control.new_token()
        result[index] = replace(item, status=ItemStatus.RUNNING, code=None, stage=None)
        on_update(index, result[index])

        def progress(stage: str, _i: int = index) -> None:
            result[_i] = replace(result[_i], stage=stage)
            on_update(_i, result[_i])

        try:
            result[index] = process_item(result[index], mode, service, token, progress, brand)
            if after is not None and result[index].document_id and result[index].status in (
                    ItemStatus.STORED, ItemStatus.DONE):
                result[index] = after(result[index])
        except Exception:  # noqa: BLE001 - one broken file never stops the queue
            import logging

            logging.getLogger(__name__).exception("batch item failed")
            result[index] = replace(result[index], status=ItemStatus.FAILED, code="INTERNAL_ERROR", stage=None)
        on_update(index, result[index])
    return result


def retry(items: list[QueueItem]) -> list[QueueItem]:
    """Failed and cancelled files go back to the queue (results of finished files stay)."""
    return [replace(i, status=ItemStatus.QUEUED, code=None, stage=None) if i.status in RETRYABLE else i
            for i in items]


def counts(items: Iterable[QueueItem]) -> dict[str, int]:
    out: dict[str, int] = {s.value: 0 for s in ItemStatus}
    for i in items:
        out[i.status.value] += 1
    return out


@dataclass
class Queue:
    """The list shown on New analysis. Adding a path already in the list is ignored."""

    items: list[QueueItem] = field(default_factory=list)

    def add(self, paths: Iterable[Path]) -> tuple[int, list[Path]]:
        pdfs, skipped = collect_pdfs(paths)
        known = {i.path.resolve() for i in self.items}
        added = 0
        for p in pdfs:
            if p.resolve() not in known:
                self.items.append(QueueItem(p))
                known.add(p.resolve())
                added += 1
        return added, skipped

    def clear_finished(self) -> None:
        self.items = [i for i in self.items if i.status not in FINISHED]

    def pending(self) -> int:
        return sum(1 for i in self.items if i.status is ItemStatus.QUEUED)
