"""Import -> read -> detect -> extract -> evaluate -> save, with cancellation.

Runs in a worker thread (UI) or directly (tests). Progress is reported only
from real stage transitions. Nothing is saved as an analysis unless every
stage finished; the run is written in one transaction, so a cancelled or
failed job can never leave a partial (let alone OK) result. The imported
original itself is preserved once stored, even if analysis is cancelled.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from uuid import UUID

from gearinspect.domain.engine import analyze_report_limits
from gearinspect.domain.enums import SourceKind
from gearinspect.domain.gear_data import apply_corrections
from gearinspect.domain.models import NOMINAL_ONLY_POLICY, AnalysisRun, DecisionPolicy, Document
from gearinspect.ocr.tesseract import OcrCancelled, OcrProvider, OcrSettings
from gearinspect.parsers import devices
from gearinspect.parsers import image_quality
from gearinspect.parsers.base import SourceContext, UnsupportedCode, UnsupportedDocument
from gearinspect.parsers.read_outcomes import ReadCode, ReadFailure
from gearinspect.parsers.ocr_fallback import (
    OcrOutcome,
    apply_ocr,
    apply_ocr_trust_policy,
    pages_needing_ocr,
    settings_key,
)
from gearinspect.parsers.drawing_gear import GearDrawingReader
from gearinspect.parsers.drawing_synthetic import (
    DrawingExtraction,
    apply_drawing_ocr_policy,
    detect_drawing,
    is_synthetic_drawing,
)
from gearinspect.parsers.pdf_text import PdfError, PdfText, extract_text
from gearinspect.parsers.devices import DeviceBrand
from gearinspect.parsers.registry import detect
from gearinspect.persistence.drawing_repository import DrawingRepository, reader_version
from gearinspect.persistence.repository import Repository
from gearinspect.synthetic import drawing_format as drawing_fmt

from .drawings import with_drawing
from .importer import DocumentImportError, DocumentStore, read_source, sha256_hex


class Stage(StrEnum):
    VALIDATING = "VALIDATING"
    READING_PDF = "READING_PDF"
    RUNNING_OCR = "RUNNING_OCR"
    DETECTING_FORMAT = "DETECTING_FORMAT"
    STORING = "STORING"
    EXTRACTING = "EXTRACTING"
    READING_DRAWING = "READING_DRAWING"
    EVALUATING = "EVALUATING"
    SAVING = "SAVING"


class JobStatus(StrEnum):
    DONE = "DONE"
    FAILED = "FAILED"
    CANCELED = "CANCELED"


@dataclass(frozen=True)
class JobOutcome:
    status: JobStatus
    code: str | None = None  # stable error/unsupported code when not DONE
    run: AnalysisRun | None = None
    document_id: UUID | None = None
    reused_document: bool = False
    warnings: tuple[str, ...] = ()
    # Why the report could not be read, layout by layout and page by page (Task 04F): stable codes,
    # shown to the user as details of a failure; empty when there is nothing to explain.
    diagnostics: tuple[str, ...] = ()


class CancelToken:
    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()


class _Cancelled(Exception):
    pass


@dataclass
class _Imported:
    pdf: PdfText
    document_id: UUID
    reused: bool
    ocr_outcome: OcrOutcome | None
    ocr_available: bool
    data: bytes = b""


def _import_pdf(path: Path, *, repository: Repository, store: DocumentStore, ocr: OcrProvider | None,
                cancel: CancelToken, step: Callable[[Stage], None], synthetic_marker: Callable[[PdfText], bool],
                probe: Callable[[PdfText], tuple[str | None, str | None]], detect_stage: Stage) -> _Imported:
    """Validate, read (+ OCR for pages without text), store the original once, keep OCR output."""
    data = read_source(Path(path))
    sha = sha256_hex(data)
    step(Stage.READING_PDF)
    pdf = extract_text(data)
    existing = repository.find_document_by_sha256(sha)

    ocr_outcome: OcrOutcome | None = None
    ocr_available = False
    if pages_needing_ocr(pdf):  # OCR only for pages without a text layer
        step(Stage.RUNNING_OCR)
        status = ocr.status() if ocr is not None else None
        ocr_available = bool(status and status.available)
        settings = ocr.settings if ocr is not None else OcrSettings()
        version = status.version if status is not None and status.available else None
        stored = (repository.ocr_pages(existing["id"], settings_key(version, settings))
                  if existing is not None and version else {})
        ocr_outcome = apply_ocr(data, pdf, ocr.engine() if ocr is not None else None, version, settings,
                                stored=stored, cancel=lambda: cancel.cancelled)
        ocr_available = ocr_available or bool(ocr_outcome.reused_pages)
        pdf = ocr_outcome.pdf

    step(detect_stage)
    step(Stage.STORING)
    if existing is not None:
        doc_id, reused = UUID(existing["id"]), True
        store.store(data, sha)  # verifies the preserved original still matches its hash
    else:
        relative, created = store.store(data, sha)
        vendor, layout = probe(pdf)
        doc = Document(
            sha256=sha, original_name=Path(path).name, media_type="application/pdf", size_bytes=len(data),
            source_kind=SourceKind.SYNTHETIC if synthetic_marker(pdf) else SourceKind.AUTHORIZED,
            import_time=datetime.now(timezone.utc), stored_path=relative, vendor=vendor, layout=layout,
        )
        try:
            repository.add_document(doc)
        except Exception:
            if created:
                store.discard_new(relative)
            raise
        doc_id, reused = doc.id, False
    if ocr_outcome is not None:
        repository.save_ocr_pages(doc_id, ocr_outcome.records)  # original OCR output, unchanged
    return _Imported(pdf, doc_id, reused, ocr_outcome, ocr_available, data)


def _source(imported: _Imported, ocr: OcrProvider | None, cancel: CancelToken) -> SourceContext:
    """Original bytes and the OCR engine for layouts read cell by cell from page images (Task 04A)."""
    status = ocr.status() if ocr is not None else None
    engine = ocr.engine() if ocr is not None and status is not None and status.available else None
    return SourceContext(imported.data, engine, cancel=lambda: cancel.cancelled)


def _quality(imported: _Imported) -> tuple[image_quality.PageQuality, ...]:
    """Image quality of the pages that were read by OCR (page images only)."""
    outcome = imported.ocr_outcome
    if outcome is None or not outcome.used_ocr:
        return ()
    pages = sorted({r.page_index for r in outcome.records} | set(outcome.reused_pages))
    out = []
    for index in pages:
        try:
            out.append(image_quality.assess_page(imported.data, index, imported.pdf.pages[index]))
        except Exception:  # measuring is advisory; never blocks a reading
            continue
    return tuple(out)


def _image_left_unread(pdf: PdfText) -> bool:
    """A large image without text-layer words could not be OCR-read (no engine, or OCR failed)."""
    return any(p.unread_image for p in pdf.pages)


class DrawingErrorCode(StrEnum):
    """Why a drawing given with a report could not be read (the run is then not saved: fail closed)."""

    DRAWING_UNKNOWN_LAYOUT = "DRAWING_UNKNOWN_LAYOUT"
    DRAWING_NO_TEXT_LAYER = "DRAWING_NO_TEXT_LAYER"
    DRAWING_OCR_UNAVAILABLE = "DRAWING_OCR_UNAVAILABLE"
    DRAWING_GIVEN_AS_REPORT = "DRAWING_GIVEN_AS_REPORT"


class DrawingError(Exception):
    def __init__(self, code: DrawingErrorCode) -> None:
        super().__init__(str(code))
        self.code = code


def _read_drawing(path: Path, *, repository: Repository, store: DocumentStore, ocr: OcrProvider | None,
                  cancel: CancelToken, step: Callable[[Stage], None]) -> tuple[_Imported, DrawingExtraction]:
    """Store a drawing PDF and read it: the reading exactly as the reader produced it (no decisions)."""
    imported = _import_pdf(path, repository=repository, store=store, ocr=ocr, cancel=cancel, step=step,
                           synthetic_marker=is_synthetic_drawing,
                           probe=lambda pdf: (None, drawing_fmt.FORMAT_ID if detect_drawing(pdf) else None),
                           detect_stage=Stage.READING_DRAWING)
    if not imported.pdf.has_text:
        raise DrawingError(DrawingErrorCode.DRAWING_NO_TEXT_LAYER if imported.ocr_available
                           else DrawingErrorCode.DRAWING_OCR_UNAVAILABLE)
    reader = detect_drawing(imported.pdf)
    if reader is None:
        return imported, _read_gear_drawing(imported, ocr=ocr, cancel=cancel)
    try:
        extraction = reader.extract(imported.pdf, imported.document_id)
    except UnsupportedDocument as exc:
        raise DrawingError(DrawingErrorCode.DRAWING_UNKNOWN_LAYOUT) from exc
    if imported.ocr_outcome is not None and imported.ocr_outcome.used_ocr:
        extraction = apply_drawing_ocr_policy(extraction)
    return imported, extraction


def _record_reading(repository: Repository, document_id: UUID, extraction: DrawingExtraction, *,
                    always: bool) -> str | None:
    """Keep the reading in the drawing's history (05C). From an analysis only the first reading of a
    reader version is kept; an explicit read on the drawings page is always kept."""
    drawings = DrawingRepository(repository.engine)
    drawing_id = drawings.register(document_id)
    if not always and drawings.has_reading_from(document_id, reader_version(extraction.info)):
        return None
    return drawings.save_reading(drawing_id, extraction.info, extraction.requirements, extraction.warnings)


def import_drawing(path: Path, *, repository: Repository, store: DocumentStore, ocr: OcrProvider | None,
                   cancel: CancelToken, step: Callable[[Stage], None]) -> DrawingExtraction:
    """Store a drawing PDF and read its requirements (raises DrawingError with a stable code).

    Earlier user corrections of the same drawing document (made in an analysis or on the drawings
    page) are applied again as USER_ENTERED fields.
    """
    imported, extraction = _read_drawing(path, repository=repository, store=store, ocr=ocr, cancel=cancel,
                                         step=step)
    _record_reading(repository, imported.document_id, extraction, always=False)
    if extraction.info.gear_data is not None:
        corrections = repository.gear_data_corrections(imported.document_id)
        if corrections:
            info = apply_corrections(extraction.info, corrections)
            extraction = DrawingExtraction(info, extraction.requirements, extraction.warnings)
    return extraction


def _read_gear_drawing(imported: _Imported, *, ocr: OcrProvider | None, cancel: CancelToken) -> DrawingExtraction:
    """Real drawing with a gear data table (Task 04C reader, CANDIDATE values only).

    The reader works on the original bytes (its own text-layer words and its own
    high-resolution OCR of drawing images).
    """
    source = _source(imported, ocr, cancel)
    try:
        return GearDrawingReader().extract(imported.data, imported.document_id, engine=source.engine,
                                           cancel=source.cancel)
    except UnsupportedDocument as exc:
        if exc.code is UnsupportedCode.OCR_UNAVAILABLE or _image_left_unread(imported.pdf):
            raise DrawingError(DrawingErrorCode.DRAWING_OCR_UNAVAILABLE) from exc
        raise DrawingError(DrawingErrorCode.DRAWING_UNKNOWN_LAYOUT) from exc


@dataclass(frozen=True)
class DrawingOutcome:
    """Result of reading a drawing on the drawings page (no analysis run, no verdict)."""

    status: JobStatus
    code: str | None = None
    document_id: UUID | None = None
    reused_reading: bool = False  # the same file was read before: that reading is shown
    warnings: tuple[str, ...] = ()


def read_drawing(path: Path, *, repository: Repository, store: DocumentStore, ocr: OcrProvider | None = None,
                 cancel: CancelToken | None = None, progress: Callable[[Stage], None] = lambda _stage: None,
                 reread: bool = False) -> DrawingOutcome:
    """Store a drawing and keep its reading (05C). A file read before is not read again unless
    ``reread`` (e.g. after OCR was installed); every reading is kept."""
    cancel = cancel or CancelToken()

    def step(stage: Stage) -> None:
        if cancel.cancelled:
            raise _Cancelled
        progress(stage)

    try:
        step(Stage.VALIDATING)
        if not reread:
            existing = repository.find_document_by_sha256(sha256_hex(read_source(Path(path))))
            if existing is not None and DrawingRepository(repository.engine).latest_reading(existing["id"]):
                return DrawingOutcome(JobStatus.DONE, document_id=UUID(existing["id"]), reused_reading=True)
        imported, extraction = _read_drawing(path, repository=repository, store=store, ocr=ocr, cancel=cancel,
                                             step=step)
        step(Stage.SAVING)
        _record_reading(repository, imported.document_id, extraction, always=True)
        return DrawingOutcome(JobStatus.DONE, document_id=imported.document_id, warnings=extraction.warnings)
    except DrawingError as exc:
        return DrawingOutcome(JobStatus.FAILED, str(exc.code))
    except (_Cancelled, OcrCancelled):
        return DrawingOutcome(JobStatus.CANCELED, "CANCELED")
    except (DocumentImportError, PdfError) as exc:
        return DrawingOutcome(JobStatus.FAILED, str(exc.code))


def analyze_pdf(
    path: Path,
    *,
    repository: Repository,
    store: DocumentStore,
    policy: DecisionPolicy = NOMINAL_ONLY_POLICY,
    cancel: CancelToken | None = None,
    progress: Callable[[Stage], None] = lambda _stage: None,
    ocr: OcrProvider | None = None,
    drawing: Path | None = None,
    brand: DeviceBrand | str | None = None,
) -> JobOutcome:
    """Analyse a report; with ``drawing`` also evaluate the drawing requirements in the same run.

    ``brand`` (Task 04D-1): the measuring-device brand the user selected. Only that brand's readers
    (and the SYNTHETIC test format) may read the report; a brand without a reader stops before
    anything is stored, and a report in another brand's layout stops with BRAND_MISMATCH. None keeps
    the automatic detection of earlier versions (tools, older callers).
    """
    cancel = cancel or CancelToken()
    doc_id: UUID | None = None
    reused = False
    selected: DeviceBrand | None = None
    if brand is not None:
        selected = devices.parse_brand(brand)
        if selected is None:
            return JobOutcome(JobStatus.FAILED, devices.BRAND_UNKNOWN)
        if not devices.profile(selected).has_reader:
            return JobOutcome(JobStatus.FAILED, devices.BRAND_NO_READER)

    def step(stage: Stage) -> None:
        if cancel.cancelled:
            raise _Cancelled
        progress(stage)

    try:
        step(Stage.VALIDATING)

        def report_probe(pdf: PdfText) -> tuple[str | None, str | None]:
            d = detect(pdf, devices.all_adapters())
            return (d.probe.vendor, d.probe.layout) if d.probe else (None, None)

        imported = _import_pdf(path, repository=repository, store=store, ocr=ocr, cancel=cancel, step=step,
                               synthetic_marker=lambda pdf: detect(pdf, ()).synthetic_marker, probe=report_probe,
                               detect_stage=Stage.DETECTING_FORMAT)
        doc_id, reused, pdf, ocr_outcome = (imported.document_id, imported.reused, imported.pdf,
                                            imported.ocr_outcome)
        detection = detect(pdf, devices.all_adapters() if selected is None else devices.adapters_for(selected))
        ocr_warnings = ocr_outcome.warnings if ocr_outcome else ()
        if detection.adapter is None and selected is not None and pdf.has_text:
            other = detect(pdf, devices.all_adapters())  # only to name the brand; never used to read
            if other.probe is not None and devices.brand_of_vendor(other.probe.vendor) not in (None, selected):
                return JobOutcome(JobStatus.FAILED, devices.BRAND_MISMATCH, document_id=doc_id,
                                  reused_document=reused, warnings=ocr_warnings,
                                  diagnostics=(f"FOUND:{other.probe.vendor}:{other.probe.layout}",))
        quality = _quality(imported)
        if detection.adapter is None:
            code = str(detection.unsupported)
            diagnostics = tuple(q.code() for q in quality)
            if selected is not None and pdf.has_text:
                diagnostics = devices.diagnose(selected, pdf) + diagnostics
            if detection.unsupported is UnsupportedCode.NO_TEXT_LAYER and not imported.ocr_available:
                code = str(UnsupportedCode.OCR_UNAVAILABLE)
            elif detection.unsupported is UnsupportedCode.UNKNOWN_LAYOUT and _image_left_unread(pdf):
                code = str(UnsupportedCode.OCR_UNAVAILABLE)  # report content is in an unread image
            elif quality and all(q.quality is image_quality.Quality.INSUFFICIENT for q in quality):
                code = str(ReadCode.IMAGE_QUALITY_INSUFFICIENT)  # characters too small, no table, poor OCR
            elif is_synthetic_drawing(pdf):
                code = str(DrawingErrorCode.DRAWING_GIVEN_AS_REPORT)
            return JobOutcome(JobStatus.FAILED, code, document_id=doc_id, reused_document=reused,
                              warnings=ocr_warnings, diagnostics=diagnostics)

        step(Stage.EXTRACTING)
        try:
            extraction = detection.adapter.extract_with_source(pdf, doc_id, _source(imported, ocr, cancel))
        except ReadFailure as exc:
            return JobOutcome(JobStatus.FAILED, str(exc.code), document_id=doc_id, reused_document=reused,
                              warnings=ocr_warnings,
                              diagnostics=tuple(x for x in exc.detail.split(";") if x) + tuple(q.code() for q in quality))
        if not extraction.observations and not (detection.synthetic_marker or detection.adapter.synthetic):
            # A recognised layout whose measurement table could not be found: nothing to evaluate.
            return JobOutcome(JobStatus.FAILED, str(ReadCode.TABLE_NOT_FOUND), document_id=doc_id,
                              reused_document=reused, warnings=ocr_warnings,
                              diagnostics=extraction.warnings + tuple(q.code() for q in quality))
        low = tuple(f"IMAGE_QUALITY_LOW:p{q.page_index + 1}" for q in quality if q.quality is image_quality.Quality.LOW)
        if low and extraction.report_info is not None:
            extraction = replace(extraction, warnings=extraction.warnings + low, report_info=replace(
                extraction.report_info, coverage_notes=extraction.report_info.coverage_notes + low
                + tuple(q.code() for q in quality)))
        if ocr_outcome is not None and ocr_outcome.used_ocr:
            extraction = apply_ocr_trust_policy(extraction, ocr_outcome.warnings)
        if selected is not None and extraction.report_info is not None:
            extraction = replace(extraction, report_info=replace(extraction.report_info,
                                                                 selected_brand=selected.value))

        drawing_extraction: DrawingExtraction | None = None
        if drawing is not None:
            drawing_extraction = import_drawing(drawing, repository=repository, store=store, ocr=ocr,
                                                cancel=cancel, step=step)

        step(Stage.EVALUATING)
        run = analyze_report_limits(
            extraction.observations,
            policy=policy,
            coverage=extraction.coverage,
            device_verdict=extraction.device_verdict,
            is_synthetic=detection.synthetic_marker or detection.adapter.synthetic,
            document_id=doc_id,
            report_info=extraction.report_info,
        )
        if drawing_extraction is not None:
            run = with_drawing(run, drawing_extraction.info, drawing_extraction.requirements,
                               confirmed_keys=repository.confirmed_requirement_keys(
                                   drawing_extraction.info.document_id))

        step(Stage.SAVING)  # last cancellation point; saving is one transaction
        repository.save_run(run)
        return JobOutcome(JobStatus.DONE, run=run, document_id=doc_id, reused_document=reused,
                          warnings=extraction.warnings + (drawing_extraction.warnings if drawing_extraction else ()))
    except DrawingError as exc:
        return JobOutcome(JobStatus.FAILED, str(exc.code), document_id=doc_id, reused_document=reused)
    except (_Cancelled, OcrCancelled):
        return JobOutcome(JobStatus.CANCELED, "CANCELED", document_id=doc_id, reused_document=reused)
    except DocumentImportError as exc:
        return JobOutcome(JobStatus.FAILED, str(exc.code), document_id=doc_id)
    except PdfError as exc:
        return JobOutcome(JobStatus.FAILED, str(exc.code), document_id=doc_id)
    except UnsupportedDocument as exc:
        return JobOutcome(JobStatus.FAILED, str(exc.code), document_id=doc_id, reused_document=reused)


def attach_drawing(
    run_id: UUID | str,
    drawing: Path,
    *,
    repository: Repository,
    store: DocumentStore,
    cancel: CancelToken | None = None,
    progress: Callable[[Stage], None] = lambda _stage: None,
    ocr: OcrProvider | None = None,
) -> JobOutcome:
    """Evaluate a drawing against an existing run -> a NEW run (the source run is unchanged)."""
    from .drawings import rerun  # local: drawings imports the repository layer only

    cancel = cancel or CancelToken()

    def step(stage: Stage) -> None:
        if cancel.cancelled:
            raise _Cancelled
        progress(stage)

    run = repository.get_run(run_id)
    if run is None:
        return JobOutcome(JobStatus.FAILED, "INTERNAL_ERROR")
    try:
        step(Stage.VALIDATING)
        extraction = import_drawing(drawing, repository=repository, store=store, ocr=ocr, cancel=cancel,
                                    step=step)
        step(Stage.EVALUATING)
        new_run = rerun(repository, run, drawing=(extraction.info, extraction.requirements))
        step(Stage.SAVING)
        repository.save_run(new_run)
        return JobOutcome(JobStatus.DONE, run=new_run, document_id=run.document_id,
                          warnings=extraction.warnings)
    except DrawingError as exc:
        return JobOutcome(JobStatus.FAILED, str(exc.code))
    except (_Cancelled, OcrCancelled):
        return JobOutcome(JobStatus.CANCELED, "CANCELED")
    except (DocumentImportError, PdfError) as exc:
        return JobOutcome(JobStatus.FAILED, str(exc.code))
