"""OCR fallback for pages without a text layer, and the OCR trust policy.

Order (docs/DOCUMENT_PARSING.md "Fallbacks"):
1. a page with a usable text layer is read from that layer; OCR never runs on it;
2. only pages with no text, or whose text layer leaves a large embedded image
   unread (``PageText.unread_regions``: e.g. a scanned report in a thesis page
   whose text layer is only the page number), are rendered and passed to the
   OCR engine. On such a mixed page the text-layer words are kept unchanged and
   only OCR words inside the unread image regions are added; the page then
   counts as OCR-read, so every value on it stays a CANDIDATE (warning
   ``OCR_IMAGE_PAGE:pN``);
3. every value that comes from OCR stays a CANDIDATE until a person confirms
   it, and the coverage of an OCR-read report is never considered verified.

Stored OCR output of the same document and settings is reused instead of
running OCR again (deterministic re-analysis, no wasted time).
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, replace
from decimal import Decimal

from gearinspect.domain.enums import VerificationState
from gearinspect.domain.models import CoverageSpec
from gearinspect.ocr.tesseract import OcrCancelled, OcrError, OcrPage, OcrSettings, TesseractEngine, parse_tsv

from .base import Extraction
from .pdf_text import PageText, PdfText, Word, render_page_for_ocr

OCR_METHOD = "OCR_TESSERACT"
_PT_PER_INCH = Decimal(72)


@dataclass(frozen=True, slots=True)
class OcrPageRecord:
    """Original OCR output of one page, kept unchanged for audit and reuse."""

    page_index: int
    engine: str
    engine_version: str
    settings_key: str
    dpi: int
    tsv: str
    word_count: int
    mean_confidence: Decimal | None
    image_sha256: str | None  # None when reused from storage


@dataclass(frozen=True, slots=True)
class OcrOutcome:
    pdf: PdfText
    records: tuple[OcrPageRecord, ...]  # newly produced records (to store)
    reused_pages: tuple[int, ...]
    warnings: tuple[str, ...]

    @property
    def used_ocr(self) -> bool:
        return any(p.source == OCR_METHOD for p in self.pdf.pages)


def settings_key(engine_version: str, settings: OcrSettings) -> str:
    return f"tesseract {engine_version}|{settings.language_arg}|dpi{settings.dpi}|psm{settings.psm}"


def pages_needing_ocr(pdf: PdfText) -> list[int]:
    return [p.index for p in pdf.pages if not p.words or p.unread_image]


def page_from_ocr(page: PageText, ocr: OcrPage) -> PageText:
    """OCR words converted to PDF points (top-left origin) for the same page."""
    scale = _PT_PER_INCH / Decimal(ocr.dpi)
    words = tuple(
        Word(w.text,
             (Decimal(w.left) * scale).quantize(Decimal("0.01")),
             (Decimal(w.top) * scale).quantize(Decimal("0.01")),
             (Decimal(w.left + w.width) * scale).quantize(Decimal("0.01")),
             (Decimal(w.top + w.height) * scale).quantize(Decimal("0.01")),
             confidence=w.confidence, line_key=w.line_key)
        for w in ocr.words
    )
    if page.words and page.unread_regions:  # mixed page: keep the text layer, add the image content
        words = page.words + tuple(w for w in words if _inside_any(w, page.unread_regions))
    return replace(page, words=words, source=OCR_METHOD, unread_regions=())


def _inside_any(word: Word, regions: tuple[tuple[Decimal, Decimal, Decimal, Decimal], ...]) -> bool:
    cx, cy = (word.x0 + word.x1) / 2, (word.top + word.bottom) / 2
    return any(x0 <= cx <= x1 and top <= cy <= bottom for x0, top, x1, bottom in regions)


def apply_ocr(
    data: bytes,
    pdf: PdfText,
    engine: TesseractEngine | None,
    engine_version: str | None,
    settings: OcrSettings,
    *,
    stored: dict[int, OcrPageRecord] | None = None,
    cancel: Callable[[], bool] = lambda: False,
    progress: Callable[[int, int], None] = lambda _done, _total: None,
) -> OcrOutcome:
    """Fill pages without text from OCR. Raises OcrCancelled when cancelled."""
    todo = pages_needing_ocr(pdf)
    if not todo:
        return OcrOutcome(pdf, (), (), ())
    stored = stored or {}
    pages = list(pdf.pages)
    records: list[OcrPageRecord] = []
    reused: list[int] = []
    warnings: list[str] = []
    key = settings_key(engine_version, settings) if engine_version else None
    for done, index in enumerate(todo):
        progress(done, len(todo))
        if cancel():
            raise OcrCancelled
        page = pages[index]
        if page.rotation != 0:
            warnings.append(f"OCR_ROTATED_PAGE_UNSUPPORTED:p{index + 1}")
            continue
        record = stored.get(index)
        if record is not None and key is not None and record.settings_key == key:
            pages[index] = page_from_ocr(page, OcrPage(parse_tsv(record.tsv), record.tsv, record.dpi))
            reused.append(index)
            if page.words:
                warnings.append(f"OCR_IMAGE_PAGE:p{index + 1}")
            continue
        if engine is None or engine_version is None:
            warnings.append(f"OCR_UNAVAILABLE:p{index + 1}")
            continue
        png, dpi = render_page_for_ocr(data, index, dpi=settings.dpi)
        try:
            result = engine.recognize(png, replace(settings, dpi=dpi), cancel=cancel)
        except OcrError as exc:
            warnings.append(f"{exc.code}:p{index + 1}")
            continue
        pages[index] = page_from_ocr(page, result)
        if page.words:
            warnings.append(f"OCR_IMAGE_PAGE:p{index + 1}")
        if dpi != settings.dpi:
            warnings.append(f"OCR_DPI_REDUCED:p{index + 1}:{dpi}")
        records.append(OcrPageRecord(index, engine.name, engine_version, key or "", dpi, result.tsv,
                                     len(result.words), result.mean_confidence,
                                     hashlib.sha256(png).hexdigest()))
    progress(len(todo), len(todo))
    if any(p.source != OCR_METHOD and not p.words for p in pages):
        warnings.append("OCR_PAGES_WITHOUT_TEXT")
    return OcrOutcome(PdfText(tuple(pages)), tuple(records), tuple(reused), tuple(warnings))


def is_ocr_derived(observation) -> bool:  # type: ignore[no-untyped-def]
    return any(e.extraction_method.startswith("OCR") for e in observation.evidence)


def apply_ocr_trust_policy(extraction: Extraction, ocr_warnings: tuple[str, ...] = ()) -> Extraction:
    """OCR values are candidates only; an OCR-read report never has verified coverage.

    VERIFIED (format-validated) becomes CANDIDATE for every observation with OCR
    evidence; CONFLICT and UNREADABLE stay as they are. Only a person can
    raise a candidate to HUMAN_VERIFIED (corrections), never OCR confidence.
    """
    observations = tuple(
        replace(o, verification_state=VerificationState.CANDIDATE)
        if is_ocr_derived(o) and o.verification_state is VerificationState.VERIFIED else o
        for o in extraction.observations
    )
    notes = ("OCR_SOURCE", "OCR_COVERAGE_UNVERIFIED", *ocr_warnings)
    coverage = CoverageSpec(mandatory_parameters=extraction.coverage.mandatory_parameters,
                            coverage_verified=False)
    info = replace(extraction.report_info,
                   coverage_notes=tuple(extraction.report_info.coverage_notes) + notes)
    return replace(extraction, observations=observations, coverage=coverage, report_info=info,
                   warnings=tuple(extraction.warnings) + notes)
