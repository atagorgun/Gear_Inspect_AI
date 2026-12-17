"""Safe PDF text/layout extraction (pdfplumber) and page rendering (pypdfium2).

Coordinates are PDF points with a top-left origin (pdfplumber convention),
matching :class:`gearinspect.domain.models.Evidence`. The heavy libraries are
imported lazily so application start-up stays fast.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

MAX_PAGES = 500
LINE_TOLERANCE = 2.0  # points: words whose tops differ less are on one line
MAX_RENDER_PIXELS = 60_000_000  # bound memory when rendering a page for OCR
TEXT_LAYER = "PDF_TEXT_LAYER"


class PdfErrorCode(StrEnum):
    NOT_A_PDF = "NOT_A_PDF"
    ENCRYPTED_PDF = "ENCRYPTED_PDF"
    CORRUPT_PDF = "CORRUPT_PDF"
    TOO_MANY_PAGES = "TOO_MANY_PAGES"
    EMPTY_PDF = "EMPTY_PDF"


class PdfError(Exception):
    def __init__(self, code: PdfErrorCode, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else str(code))
        self.code = code


def _d(value: float) -> Decimal:
    return Decimal(str(round(float(value), 2)))


@dataclass(frozen=True, slots=True)
class Word:
    text: str
    x0: Decimal
    top: Decimal
    x1: Decimal
    bottom: Decimal
    confidence: Decimal | None = None  # OCR only (0..1); never a verification
    line_key: tuple[int, ...] | None = None  # OCR engine's own line grouping


@dataclass(frozen=True, slots=True)
class Line:
    words: tuple[Word, ...]

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)

    @property
    def top(self) -> Decimal:
        return min(w.top for w in self.words)


@dataclass(frozen=True, slots=True)
class PageText:
    index: int  # 0-based
    width: Decimal
    height: Decimal
    rotation: int
    words: tuple[Word, ...]
    source: str = TEXT_LAYER  # extraction method of every word on this page

    def lines(self) -> list[Line]:
        """Group words into lines (same baseline region), left to right.

        OCR pages use the engine's own line grouping, because word tops of one
        printed line vary more in an image than in a text layer.
        """
        if self.words and all(w.line_key is not None for w in self.words):
            groups: dict[tuple[int, ...], list[Word]] = {}
            for w in self.words:
                groups.setdefault(w.line_key, []).append(w)  # type: ignore[arg-type]
            ordered = sorted(groups.values(), key=lambda ws: (min(w.top for w in ws), min(w.x0 for w in ws)))
            return [Line(tuple(sorted(ws, key=lambda w: w.x0))) for ws in ordered]
        lines: list[list[Word]] = []
        for w in sorted(self.words, key=lambda w: (w.top, w.x0)):
            if lines and abs(float(w.top - lines[-1][0].top)) <= LINE_TOLERANCE:
                lines[-1].append(w)
            else:
                lines.append([w])
        return [Line(tuple(sorted(ws, key=lambda w: w.x0))) for ws in lines]


@dataclass(frozen=True, slots=True)
class PdfText:
    pages: tuple[PageText, ...]

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def has_text(self) -> bool:
        return any(p.words for p in self.pages)


def check_signature(data: bytes) -> None:
    if b"%PDF-" not in data[:1024]:
        raise PdfError(PdfErrorCode.NOT_A_PDF)


def extract_text(data: bytes, *, max_pages: int = MAX_PAGES) -> PdfText:
    """Extract words with positions. Encrypted PDFs are rejected (fail closed)."""
    check_signature(data)
    import pdfplumber
    from pdfminer.pdfdocument import PDFPasswordIncorrect

    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if getattr(pdf.doc, "encryption", None):
                raise PdfError(PdfErrorCode.ENCRYPTED_PDF)
            if len(pdf.pages) == 0:
                raise PdfError(PdfErrorCode.EMPTY_PDF)
            if len(pdf.pages) > max_pages:
                raise PdfError(PdfErrorCode.TOO_MANY_PAGES, str(len(pdf.pages)))
            pages = []
            for i, page in enumerate(pdf.pages):
                words = tuple(
                    Word(w["text"], _d(w["x0"]), _d(w["top"]), _d(w["x1"]), _d(w["bottom"]))
                    for w in page.extract_words(keep_blank_chars=False, use_text_flow=False)
                )
                pages.append(PageText(i, _d(page.width), _d(page.height), int(page.rotation or 0), words))
            return PdfText(tuple(pages))
    except PdfError:
        raise
    except Exception as exc:  # pdfminer raises many types for malformed input
        if _is_password_error(exc, PDFPasswordIncorrect):
            raise PdfError(PdfErrorCode.ENCRYPTED_PDF) from exc
        raise PdfError(PdfErrorCode.CORRUPT_PDF, type(exc).__name__) from exc


def _is_password_error(exc: BaseException, password_type: type) -> bool:
    """pdfplumber wraps pdfminer errors; search the wrapped exceptions."""
    seen: set[int] = set()
    stack: list[BaseException] = [exc]
    while stack:
        e = stack.pop()
        if id(e) in seen:
            continue
        seen.add(id(e))
        if isinstance(e, password_type):
            return True
        stack += [x for x in (e.__cause__, e.__context__, *e.args) if isinstance(x, BaseException)]
    return False


def render_page_for_ocr(data: bytes, page_index: int, *, dpi: int) -> tuple[bytes, int]:
    """Grayscale PNG of one page for OCR and the dpi actually used (reduced for huge pages)."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    try:
        page = pdf[page_index]
        width, height = page.get_size()  # points
        pixels = (width * dpi / 72) * (height * dpi / 72)
        if pixels > MAX_RENDER_PIXELS:
            dpi = max(72, int(dpi * (MAX_RENDER_PIXELS / pixels) ** 0.5))
        image = page.render(scale=dpi / 72, grayscale=True).to_pil()
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue(), dpi
    finally:
        pdf.close()


def render_page_png(data: bytes, page_index: int, *, scale: float = 2.0) -> bytes:
    """Render one page to PNG bytes (for the evidence viewer). No rotation applied."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    try:
        page = pdf[page_index]
        image = page.render(scale=scale).to_pil()
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()
    finally:
        pdf.close()
