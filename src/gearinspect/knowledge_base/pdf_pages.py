"""Library pages one at a time (low memory), with line positions and detected tables."""

from __future__ import annotations

import io
from collections.abc import Iterator

from gearinspect.parsers import pdf_text
from gearinspect.parsers.pdf_text import PageText, Word

from .chunker import PageLine, PageTable

MAX_LIBRARY_PAGES = 3000


def page_lines(page: PageText) -> list[PageLine]:
    return [PageLine(line.text, float(line.top), float(max(w.bottom for w in line.words)),
                     float(min(w.x0 for w in line.words)), float(max(w.x1 for w in line.words)))
            for line in page.lines() if line.words]


def count_pages(data: bytes) -> int:
    """Page count of an acceptable PDF (signature checked, encrypted or oversized refused)."""
    pdf_text.check_signature(data)
    import pdfplumber

    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if getattr(pdf.doc, "encryption", None):
                raise pdf_text.PdfError(pdf_text.PdfErrorCode.ENCRYPTED_PDF)
            n = len(pdf.pages)
    except pdf_text.PdfError:
        raise
    except Exception as exc:  # pdfminer raises many types for malformed input
        raise pdf_text.PdfError(pdf_text.PdfErrorCode.CORRUPT_PDF, type(exc).__name__) from exc
    if not n:
        raise pdf_text.PdfError(pdf_text.PdfErrorCode.EMPTY_PDF)
    if n > MAX_LIBRARY_PAGES:
        raise pdf_text.PdfError(pdf_text.PdfErrorCode.TOO_MANY_PAGES, str(n))
    return n


def iter_pages(data: bytes, start: int = 0) -> Iterator[tuple[PageText, list[PageTable]]]:
    """(page, tables) from page ``start`` on; a page that cannot be read comes back without words."""
    import pdfplumber

    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for index in range(start, len(pdf.pages)):
            page = pdf.pages[index]
            tables: list[PageTable] = []
            try:
                view, dx, dy, width, height = pdf_text._visible(page)
                words = tuple(
                    Word(w["text"], pdf_text._d(w["x0"]) - dx, pdf_text._d(w["top"]) - dy,
                         pdf_text._d(w["x1"]) - dx, pdf_text._d(w["bottom"]) - dy)
                    for w in view.extract_words(keep_blank_chars=False, use_text_flow=False))
                result = PageText(index, width, height, int(page.rotation or 0), words,
                                  unread_regions=pdf_text._unread_image_regions(view, words, dx, dy, width, height))
                for table in view.find_tables():
                    x0, top, x1, bottom = table.bbox
                    tables.append(PageTable((x0 - float(dx), top - float(dy), x1 - float(dx), bottom - float(dy)),
                                            tuple(tuple(r) for r in table.extract())))
            except Exception:  # noqa: BLE001 - one broken page must not lose the whole book
                result = PageText(index, pdf_text._d(1), pdf_text._d(1), 0, ())
                tables = []
            yield result, tables
            page.close()  # release the page's cached objects
