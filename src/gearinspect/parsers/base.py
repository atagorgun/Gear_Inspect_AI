"""Vendor/layout adapter contract (docs/DOCUMENT_PARSING.md).

``probe`` decides whether an adapter recognises a document; ``extract`` returns
candidate observations with evidence, coverage and warnings. Adapters contain
no verdict logic.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from gearinspect.domain.enums import DeviceVerdict
from gearinspect.domain.models import CoverageSpec, Observation, ReportInfo

from .pdf_text import PdfText


class UnsupportedCode(StrEnum):
    UNKNOWN_LAYOUT = "UNKNOWN_LAYOUT"
    AMBIGUOUS_LAYOUT = "AMBIGUOUS_LAYOUT"
    NO_TEXT_LAYER = "NO_TEXT_LAYER"
    VENDOR_TEMPLATE_NOT_VALIDATED = "VENDOR_TEMPLATE_NOT_VALIDATED"
    OCR_UNAVAILABLE = "OCR_UNAVAILABLE"  # scanned pages, but no usable OCR engine


class UnsupportedDocument(Exception):
    def __init__(self, code: UnsupportedCode, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else str(code))
        self.code = code


@dataclass(frozen=True, slots=True)
class ProbeResult:
    matched: bool
    layout: str | None = None
    vendor: str | None = None


@dataclass(frozen=True, slots=True)
class Extraction:
    observations: tuple[Observation, ...]
    coverage: CoverageSpec
    device_verdict: DeviceVerdict
    report_info: ReportInfo
    warnings: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SourceContext:
    """Original document bytes and the local OCR engine, for layouts read from page images.

    ``engine`` is a :class:`gearinspect.ocr.tesseract.TesseractEngine` or None when no
    OCR engine is available. The bytes are only read, never changed.
    """

    data: bytes
    engine: object | None
    languages: str = "eng+deu"
    cancel: Callable[[], bool] | None = None


class VendorAdapter(ABC):
    adapter_id: str
    version: str
    synthetic: bool = False

    @abstractmethod
    def probe(self, pdf: PdfText) -> ProbeResult: ...

    @abstractmethod
    def extract(self, pdf: PdfText, document_id: UUID) -> Extraction: ...

    def extract_with_source(self, pdf: PdfText, document_id: UUID, source: SourceContext | None) -> Extraction:
        """Like :meth:`extract`, for adapters that also need the page images (default: ignores them)."""
        return self.extract(pdf, document_id)
