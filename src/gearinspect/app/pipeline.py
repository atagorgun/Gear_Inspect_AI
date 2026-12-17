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
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from uuid import UUID

from gearinspect.domain.engine import analyze_report_limits
from gearinspect.domain.enums import SourceKind
from gearinspect.domain.models import NOMINAL_ONLY_POLICY, AnalysisRun, DecisionPolicy, Document
from gearinspect.ocr.tesseract import OcrCancelled, OcrProvider, OcrSettings
from gearinspect.parsers.base import UnsupportedCode, UnsupportedDocument
from gearinspect.parsers.ocr_fallback import (
    OcrOutcome,
    apply_ocr,
    apply_ocr_trust_policy,
    pages_needing_ocr,
    settings_key,
)
from gearinspect.parsers.pdf_text import PdfError, extract_text
from gearinspect.parsers.registry import detect
from gearinspect.persistence.repository import Repository

from .importer import DocumentImportError, DocumentStore, read_source, sha256_hex


class Stage(StrEnum):
    VALIDATING = "VALIDATING"
    READING_PDF = "READING_PDF"
    RUNNING_OCR = "RUNNING_OCR"
    DETECTING_FORMAT = "DETECTING_FORMAT"
    STORING = "STORING"
    EXTRACTING = "EXTRACTING"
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


def analyze_pdf(
    path: Path,
    *,
    repository: Repository,
    store: DocumentStore,
    policy: DecisionPolicy = NOMINAL_ONLY_POLICY,
    cancel: CancelToken | None = None,
    progress: Callable[[Stage], None] = lambda _stage: None,
    ocr: OcrProvider | None = None,
) -> JobOutcome:
    cancel = cancel or CancelToken()
    doc_id: UUID | None = None
    reused = False

    def step(stage: Stage) -> None:
        if cancel.cancelled:
            raise _Cancelled
        progress(stage)

    try:
        step(Stage.VALIDATING)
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

        step(Stage.DETECTING_FORMAT)
        detection = detect(pdf)

        step(Stage.STORING)
        if existing is not None:
            doc_id, reused = UUID(existing["id"]), True
            store.store(data, sha)  # verifies the preserved original still matches its hash
        else:
            relative, created = store.store(data, sha)
            doc = Document(
                sha256=sha,
                original_name=Path(path).name,
                media_type="application/pdf",
                size_bytes=len(data),
                source_kind=SourceKind.SYNTHETIC if detection.synthetic_marker else SourceKind.AUTHORIZED,
                import_time=datetime.now(timezone.utc),
                stored_path=relative,
                vendor=detection.probe.vendor if detection.probe else None,
                layout=detection.probe.layout if detection.probe else None,
            )
            try:
                repository.add_document(doc)
            except Exception:
                if created:
                    store.discard_new(relative)
                raise
            doc_id = doc.id
        if ocr_outcome is not None:
            repository.save_ocr_pages(doc_id, ocr_outcome.records)  # original OCR output, unchanged

        if detection.adapter is None:
            code = str(detection.unsupported)
            if detection.unsupported is UnsupportedCode.NO_TEXT_LAYER and not ocr_available:
                code = str(UnsupportedCode.OCR_UNAVAILABLE)
            return JobOutcome(JobStatus.FAILED, code, document_id=doc_id, reused_document=reused,
                              warnings=ocr_outcome.warnings if ocr_outcome else ())

        step(Stage.EXTRACTING)
        extraction = detection.adapter.extract(pdf, doc_id)
        if ocr_outcome is not None and ocr_outcome.used_ocr:
            extraction = apply_ocr_trust_policy(extraction, ocr_outcome.warnings)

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

        step(Stage.SAVING)  # last cancellation point; saving is one transaction
        repository.save_run(run)
        return JobOutcome(JobStatus.DONE, run=run, document_id=doc_id, reused_document=reused,
                          warnings=extraction.warnings)
    except (_Cancelled, OcrCancelled):
        return JobOutcome(JobStatus.CANCELED, "CANCELED", document_id=doc_id, reused_document=reused)
    except DocumentImportError as exc:
        return JobOutcome(JobStatus.FAILED, str(exc.code), document_id=doc_id)
    except PdfError as exc:
        return JobOutcome(JobStatus.FAILED, str(exc.code), document_id=doc_id)
    except UnsupportedDocument as exc:
        return JobOutcome(JobStatus.FAILED, str(exc.code), document_id=doc_id, reused_document=reused)
