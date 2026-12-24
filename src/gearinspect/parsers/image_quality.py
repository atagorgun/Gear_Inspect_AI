"""Is a page image good enough to read? (Task 04F)

Low resolution alone never rejects a report (user decision 2026-12-24). Three things are
measured on the page image and judged together:

1. the real height of the printed characters, in pixels of the stored image (the DPI that the
   file claims is not used: screenshots and photos carry arbitrary values);
2. whether a ruled table can be found on the page (``table_grid``);
3. what the page OCR made of the page: mean word confidence and the share of words that look
   like printed text (letters, digits, usual punctuation).

``INSUFFICIENT`` only when the characters are too small to carry their shape AND neither a
table grid nor a usable OCR result was found. ``LOW`` (reading goes on, with a warning) when
the characters are small. The pixel thresholds are engineering choices, documented in
docs/REPORT_TEMPLATES.md with the samples they were checked on; the Tesseract documentation
("Improving the quality of the output", rescaling) states that accuracy falls off for
x-heights below about 10 pixels and that text below about 8 pixels is mostly lost as noise.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from gearinspect.ocr import cells as oc

from .pdf_text import PageText

MIN_CHAR_PX = 6  # character height below which glyph shapes are not resolved (insufficient with poor OCR)
MIN_CHAR_COMPONENTS = 50  # fewer separate character shapes than this on a page: characters are not resolved
MIN_TABLE_ROWS = 3  # ruled table rows needed to call a table readable
LOW_CHAR_PX = 10  # below this: reading continues, warning "low image quality"
POOR_OCR_CONFIDENCE = Decimal("0.60")
POOR_WORD_SHARE = Decimal("0.30")
MAX_COMPONENT_PIXELS = 2_500_000  # larger images are measured on a reduced copy (heights scaled back)
_WORD = re.compile(r"^[0-9A-Za-zÄÖÜäöüßÇĞİÖŞÜçğıöşü.,:;/()\[\]%±+\-]{2,}$")


class Quality(StrEnum):
    OK = "OK"
    LOW = "LOW"
    INSUFFICIENT = "INSUFFICIENT"


@dataclass(frozen=True)
class PageQuality:
    page_index: int
    char_height_px: int | None  # median height of character-like ink components (stored image)
    char_components: int  # separate character-like ink components found
    table_rows: int  # ruled table rows found
    ocr_confidence: Decimal | None  # mean OCR word confidence (0..1); None = no OCR words
    word_share: Decimal | None  # share of OCR words that look like printed text
    quality: Quality

    def code(self) -> str:
        return (f"IMAGE_QUALITY:p{self.page_index + 1}:{self.quality.value}:char_px={self.char_height_px}"
                f":chars={self.char_components}"
                f":table_rows={self.table_rows}:ocr_conf={self.ocr_confidence}:words={self.word_share}")


def char_shapes(raster: oc.Raster) -> tuple[int | None, int]:
    """(median height, count) of the ink components that have the shape of a character:
    at least 3 pixels high and 6 pixels of ink, at most 60 high, not much wider than high.
    Characters printed too small for their shapes to survive merge into blobs and lines, so
    the count collapses as well as the height."""
    image = raster.image
    w, h = image.size  # type: ignore[attr-defined]
    factor = 1
    while (w // factor) * (h // factor) > MAX_COMPONENT_PIXELS:
        factor += 1
    if factor > 1:
        from PIL import Image

        image = image.resize((w // factor, h // factor), resample=Image.Resampling.BOX)  # type: ignore[attr-defined]
    comps = oc._components(image, 150)  # noqa: SLF001 - pure helper of the shared OCR module
    heights = sorted((y1 - y0 + 1) * factor for x0, y0, x1, y1, n in comps
                     if n >= 6 and 3 <= y1 - y0 + 1 <= 60 and (x1 - x0 + 1) * 5 <= 6 * (y1 - y0 + 1))
    if not heights:
        return None, 0
    return heights[len(heights) // 2], len(heights)


def ocr_measures(page: PageText) -> tuple[Decimal | None, Decimal | None]:
    words = [w for w in page.words if w.text.strip()]
    if not words:
        return None, None
    confs = [w.confidence for w in words if getattr(w, "confidence", None) is not None]
    conf = (sum(confs, Decimal(0)) / len(confs)).quantize(Decimal("0.01")) if confs else None
    good = sum(1 for w in words if _WORD.match(w.text.strip()))
    return conf, (Decimal(good) / len(words)).quantize(Decimal("0.01"))


def judge(char_px: int | None, chars: int, table_rows: int, conf: Decimal | None, share: Decimal | None) -> Quality:
    small = char_px is None or char_px < MIN_CHAR_PX or chars < MIN_CHAR_COMPONENTS
    poor_ocr = conf is None or conf < POOR_OCR_CONFIDENCE or share is None or share < POOR_WORD_SHARE
    if small and table_rows < MIN_TABLE_ROWS and poor_ocr:
        return Quality.INSUFFICIENT
    if char_px is not None and char_px < LOW_CHAR_PX:
        return Quality.LOW
    return Quality.OK


def assess_page(data: bytes, page_index: int, page: PageText) -> PageQuality:
    from . import table_grid as tg

    images = tg.page_images(data, page_index)
    raster = images.structure()
    char_px, chars = char_shapes(raster)
    rows = len(tg.table_bands(raster))
    conf, share = ocr_measures(page)
    return PageQuality(page_index, char_px, chars, rows, conf, share, judge(char_px, chars, rows, conf, share))
