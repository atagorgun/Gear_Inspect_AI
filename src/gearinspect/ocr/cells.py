"""Table- and cell-level OCR for scanned measurement sheets (Task 04A).

Whole-page OCR of ruled tables mixes grid lines with digits (lost signs, "e5.9"
for "38.7"). This module reads tables cell by cell instead:

1. the page's ORIGINAL embedded raster image is used when one image covers the
   page (no re-sampling); otherwise the page is rendered (PDFium, 300 dpi);
2. ruled tables are found from long horizontal lines; each row band gets its
   own vertical lines, so merged cells stay merged;
3. each cell is cropped inside its lines, remaining line pixels are removed,
   the crop is enlarged, contrast-stretched and binarised (light grey print is
   kept), and blank cells are not sent to OCR;
4. all cells of a page are OCR-read in ONE Tesseract process (single-line
   mode), optionally restricted to a fixed numeric character set.

Pure Pillow (already a dependency); the PDF is never modified. Every result
keeps its cell box in PDF points (top-left origin of the visible page) for the
evidence. OCR text is candidate data only.
"""

from __future__ import annotations

import io
from collections.abc import Callable
from dataclasses import dataclass, replace
from decimal import Decimal

from .tesseract import OcrPage, TesseractEngine, recognize_batch

EMBEDDED_RASTER = "EMBEDDED_RASTER"
RENDERED = "RENDERED"
RENDER_DPI = 300
DARK = 128  # grey level below which a pixel is "ink" for line detection
LINE_SEGMENTS = 64  # horizontal resolution of the line search
NUMERIC_WHITELIST = "0123456789.-LR"  # measured values (helix deviations print L/R)
TOLERANCE_WHITELIST = "0123456789.-+/±"
CELL_OCR_DPI = 300


@dataclass(frozen=True)
class Raster:
    image: object  # PIL.Image.Image, mode "L"
    page_index: int
    source: str
    dpi: Decimal  # pixels per inch of the page image
    x_off: Decimal  # points of pixel (0, 0) in visible-page coordinates
    y_off: Decimal
    x_scale: Decimal  # points per pixel
    y_scale: Decimal

    def to_points(self, box: tuple[int, int, int, int]) -> tuple[Decimal, Decimal, Decimal, Decimal]:
        x0, y0, x1, y1 = box
        q = Decimal("0.01")
        return ((self.x_off + x0 * self.x_scale).quantize(q), (self.y_off + y0 * self.y_scale).quantize(q),
                (self.x_off + x1 * self.x_scale).quantize(q), (self.y_off + y1 * self.y_scale).quantize(q))

    def mm_to_px(self, mm: str) -> int:
        return int(Decimal(mm) / Decimal("25.4") * self.dpi)


def page_raster(data: bytes, page_index: int, *, min_share: Decimal = Decimal("0.5")) -> Raster:
    """The page as an image: the original embedded raster if one upright image covers the page."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as pdfium_raw

    pdf = pdfium.PdfDocument(data)
    try:
        page = pdf[page_index]
        left, bottom, right, top = (Decimal(str(round(v, 3))) for v in page.get_cropbox())
        area = (right - left) * (top - bottom)
        best = None
        for obj in page.get_objects(filter=[pdfium_raw.FPDF_PAGEOBJ_IMAGE]):
            m = obj.get_matrix()
            if abs(m.b) > 1e-6 or abs(m.c) > 1e-6 or m.a <= 0 or m.d <= 0:
                continue  # rotated/flipped placement: rendering is safer
            ix0, iy0, ix1, iy1 = (Decimal(str(round(v, 3))) for v in obj.get_bounds())
            share = (min(ix1, right) - max(ix0, left)) * (min(iy1, top) - max(iy0, bottom)) / area
            if share >= min_share and (best is None or share > best[0]):
                best = (share, obj, (ix0, iy0, ix1, iy1))
        if best is not None:
            _, obj, (ix0, iy0, ix1, iy1) = best
            image = obj.get_bitmap(render=False).to_pil().convert("L")
            xs = (ix1 - ix0) / image.width
            ys = (iy1 - iy0) / image.height
            return Raster(image, page_index, EMBEDDED_RASTER, (72 / xs).quantize(Decimal("0.1")),
                          ix0 - left, top - iy1, xs, ys)
        scale = RENDER_DPI / 72
        image = page.render(scale=scale, grayscale=True).to_pil().convert("L")
        step = Decimal(72) / RENDER_DPI
        return Raster(image, page_index, RENDERED, Decimal(RENDER_DPI), Decimal(0), Decimal(0), step, step)
    finally:
        pdf.close()


# -- grid ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Cell:
    band: int
    col: int
    box: tuple[int, int, int, int]  # pixels (x0, top, x1, bottom), inside the ruling


@dataclass(frozen=True)
class Band:
    index: int
    top: int
    bottom: int
    x0: int
    x1: int
    cells: tuple[Cell, ...]
    xs: tuple[int, ...] = ()  # vertical rulings of this band


def _ink(image):  # type: ignore[no-untyped-def]
    return image.point(lambda v: 255 if v < DARK else 0)


def horizontal_lines(image, *, min_segments: int = 6) -> list[tuple[int, int, int]]:  # type: ignore[no-untyped-def]
    """Ruled horizontal lines as (y, x0, x1) in pixels (long ink runs, grouped over adjacent rows)."""
    from PIL import Image

    width, height = image.size
    seg = _ink(image).resize((LINE_SEGMENTS, height), resample=Image.Resampling.BOX)
    px = seg.load()
    seg_w = width / LINE_SEGMENTS
    hits: list[tuple[int, int, int]] = []
    for y in range(height):
        best = (0, 0)
        start = None
        for s in range(LINE_SEGMENTS + 1):
            on = s < LINE_SEGMENTS and px[s, y] >= 230
            if on and start is None:
                start = s
            elif not on and start is not None:
                if s - start > best[1] - best[0]:
                    best = (start, s)
                start = None
        if best[1] - best[0] >= min_segments:
            hits.append((y, int(best[0] * seg_w), int(best[1] * seg_w)))
    lines: list[list[tuple[int, int, int]]] = []
    for hit in hits:
        if lines and hit[0] - lines[-1][-1][0] <= 2:
            lines[-1].append(hit)
        else:
            lines.append([hit])
    return [((g[0][0] + g[-1][0]) // 2, min(h[1] for h in g), max(h[2] for h in g)) for g in lines]


def vertical_lines(image, top: int, bottom: int, x0: int, x1: int) -> list[int]:  # type: ignore[no-untyped-def]
    """x positions of vertical rules crossing the whole band between ``top`` and ``bottom``."""
    from PIL import Image

    width = image.width
    x0, x1 = max(0, x0), min(width, x1)
    inset = max(2, (bottom - top) // 8)
    crop = _ink(image.crop((x0, top + inset, x1, bottom - inset)))
    prof = crop.resize((crop.width, 1), resample=Image.Resampling.BOX).load()
    xs = [x for x in range(crop.width) if prof[x, 0] >= 235]  # ink over (almost) the full band height
    groups: list[list[int]] = []
    for x in xs:
        if groups and x - groups[-1][-1] <= 2:
            groups[-1].append(x)
        else:
            groups.append([x])
    return [x0 + (g[0] + g[-1]) // 2 for g in groups]


def table_bands(raster: Raster, *, min_mm: str = "2.0", max_mm: str = "6.0") -> list[Band]:
    """Row bands of ruled tables: two consecutive horizontal lines a plausible row height apart."""
    image = raster.image
    lo, hi = raster.mm_to_px(min_mm), raster.mm_to_px(max_mm)
    lines = horizontal_lines(image)
    margin = raster.mm_to_px("3")
    bands: list[Band] = []
    for (ya, ax0, ax1), (yb, bx0, bx1) in zip(lines, lines[1:], strict=False):
        if not lo <= yb - ya <= hi:
            continue
        if min(ax1, bx1) - max(ax0, bx0) < (max(ax1, bx1) - min(ax0, bx0)) // 3:
            continue  # the two lines hardly overlap: not one table row
        x0, x1 = min(ax0, bx0), max(ax1, bx1)  # a scanned ruling may be broken: use the union
        xs = vertical_lines(image, ya, yb, x0 - margin, x1 + margin)
        if len(xs) < 2:
            continue
        index = len(bands)
        inset = 2  # rulings are erased pixel-exactly (erase_rulings) before any crop is read
        cells = tuple(Cell(index, i, (a + inset, ya + inset, b - inset, yb - inset + 1))
                      for i, (a, b) in enumerate(zip(xs, xs[1:], strict=False)) if b - a > 6)
        bands.append(Band(index, ya, yb, xs[0], xs[-1], cells, tuple(xs)))
    return bands


# -- cell images --------------------------------------------------------------------
def ink_columns(raster: Raster, box: tuple[int, int, int, int], threshold: int = 150):  # type: ignore[no-untyped-def]
    """(ink x-runs relative to the box, ink top, ink bottom) of a cell.

    Built from connected ink components of at least 4 pixels, so the dots of a
    dotted grid line or scan specks neither join nor create text groups.
    """
    crop = clean_crop(raster, box)
    if crop is None:
        return [], 0, 0
    comps = [c for c in _components(crop, threshold) if c[4] >= 4]
    if not comps:
        return [], 0, 0
    runs: list[list[int]] = []
    for x0, _y0, x1, _y1, _n in sorted(comps):
        if runs and x0 - runs[-1][1] <= 1:
            runs[-1][1] = max(runs[-1][1], x1)
        else:
            runs.append([x0, x1])
    return [(a, b) for a, b in runs], min(c[1] for c in comps), max(c[3] for c in comps)


def split_cell(raster: Raster, cell: Cell, *, gap_factor: Decimal = Decimal("0.9")) -> list[tuple[int, int, int, int]]:
    """Split a ruled cell into text groups separated by wide blank gaps (e.g. "0.6   1": value and grade).

    A gap wider than ``gap_factor`` x the ink height separates groups; the gaps inside
    a number (around the decimal point) are much narrower. Each group keeps its own box.
    """
    x0, y0, x1, y1 = cell.box
    runs, top, bottom = ink_columns(raster, cell.box)
    if not runs:
        return []
    height = max(1, bottom - top + 1)
    limit = height * gap_factor
    groups: list[list[int]] = [[runs[0][0], runs[0][1]]]
    for a, b in runs[1:]:
        if a - groups[-1][1] > limit:
            groups.append([a, b])
        else:
            groups[-1][1] = b
    pad = max(2, height // 4)
    return [(max(x0, x0 + a - pad), y0, min(x1, x0 + b + pad + 1), y1) for a, b in groups]


@dataclass(frozen=True)
class Variant:
    """One cell preprocessing: enlargement, optional blur, binarisation threshold (None = grey)."""

    name: str
    scale: int
    threshold: int | None
    blur: Decimal = Decimal(0)
    thicken: int = 0  # MinFilter size after enlarging (thin scanned strokes); 0 = off


# Independent readings of the same cell; a value is only accepted when ALL readings agree.
# Chosen on the development pages so that each known misreading ("31.1" -> "34.4",
# "52.0" -> "92.0") is contradicted by at least one other variant (docs/REAL_DATA_VALIDATION.md).
VARIANTS = (
    Variant("x3-bin200", 3, 200),
    Variant("x3-bin200-thick3", 3, 200, thicken=3),
    Variant("x3-bin150-thick3", 3, 150, thicken=3),
    Variant("x4-blur-bin180-thick5", 4, 180, Decimal(1), thicken=5),
)


def erase_rulings(raster: Raster, bands: list[Band]) -> Raster:
    """A copy of the page image with the detected table rulings painted white.

    Done once per page, before any cell is cropped, so that no crop ever has to
    guess which of its own pixels are line remnants (a per-crop guess erased the
    bars of digits in narrow crops). Only the pixel rows/columns that are ink along
    (almost) the whole ruling are painted, so a digit touching a line keeps its body.
    """
    from PIL import Image

    image = raster.image.copy()
    px = image.load()
    reach = max(3, raster.mm_to_px("0.3"))
    for band in bands:
        span = band.bottom - band.top
        rows_hit: set[int] = set()
        cols_hit: set[int] = set()
        for y in (band.top, band.bottom):
            for yy in range(max(0, y - reach), min(image.height, y + reach + 1)):
                row = image.crop((band.x0, yy, band.x1, yy + 1)).point(lambda v: 255 if v < DARK + 40 else 0)
                if row.resize((1, 1), resample=Image.Resampling.BOX).getpixel((0, 0)) >= 200:
                    rows_hit.add(yy)
        for x in band.xs:
            for xx in range(max(0, x - reach), min(image.width, x + reach + 1)):
                col = image.crop((xx, band.top + span // 6, xx + 1, band.bottom - span // 6)).point(
                    lambda v: 255 if v < DARK + 40 else 0)
                if col.resize((1, 1), resample=Image.Resampling.BOX).getpixel((0, 0)) >= 200:
                    cols_hit.add(xx)
        # the line's anti-aliased edge pixels (one either side) go with it
        for yy in {y + d for y in rows_hit for d in (-1, 0, 1)}:
            if 0 <= yy < image.height:
                for x in range(band.x0, min(image.width, band.x1 + 1)):
                    px[x, yy] = 255
        for xx in {x + d for x in cols_hit for d in (-1, 0, 1)}:
            if 0 <= xx < image.width:
                for yy in range(max(0, band.top - reach), min(image.height, band.bottom + reach + 1)):
                    px[xx, yy] = 255
    return replace(raster, image=image)


def clean_crop(raster: Raster, box: tuple[int, int, int, int]):  # type: ignore[no-untyped-def]
    """The crop of ``box`` (use a raster from :func:`erase_rulings`); None if tiny.

    Flat, long ink pieces left over from a skewed ruling (longer than the crop is
    high, at most 1/8 of it thick) and the small dots of dotted grid lines along
    the crop edges are painted white: they are not characters.
    """
    from PIL import ImageDraw

    crop = raster.image.crop(box)
    w, h = crop.size
    if w < 4 or h < 4:
        return None
    edge = 4
    flat = [c for c in _components(crop, 200)
            if (c[2] - c[0] + 1 >= h and c[3] - c[1] + 1 <= max(3, h // 8))  # skewed ruling remnant
            # a thicker ruling remnant along the top or bottom edge across (almost) the whole crop
            # (Task 04A.1); a minus sign is at mid height and never this long
            or ((c[2] - c[0] + 1) * 10 >= w * 9 and c[2] - c[0] + 1 >= 2 * h
                and (c[3] - c[1] + 1) * 6 <= h and (c[1] * 5 >= h * 4 or c[3] * 5 <= h))
            or (c[4] <= 6 and (c[1] < edge or c[3] >= h - edge or c[0] < edge or c[2] >= w - edge))]  # grid dots
    if flat:
        crop = crop.copy()
        draw = ImageDraw.Draw(crop)
        for x0, y0, x1, y1, _ in flat:
            draw.rectangle((x0, y0, x1, y1), fill=255)
    return crop


def has_ink(image) -> bool:  # type: ignore[no-untyped-def]
    """True if the crop holds at least one ink component of character size (>= 8 pixels)."""
    return any(c[4] >= 8 for c in _components(image, 150))


def cell_png(raster: Raster, box: tuple[int, int, int, int], variant: Variant = VARIANTS[0]) -> bytes | None:
    """Clean, enlarged, contrast-stretched cell image; None when the cell is blank."""
    from PIL import Image, ImageFilter, ImageOps

    clean = clean_crop(raster, box)
    if clean is None or not has_ink(clean):
        return None
    w, h = clean.size
    big = clean.resize((w * variant.scale, h * variant.scale), resample=Image.Resampling.LANCZOS)
    if variant.blur:
        big = big.filter(ImageFilter.GaussianBlur(float(variant.blur)))
    big = ImageOps.autocontrast(big, cutoff=1)
    if variant.thicken:
        big = big.filter(ImageFilter.MinFilter(variant.thicken))
    if variant.threshold is not None:
        t = variant.threshold
        big = big.point(lambda v: 0 if v < t else 255)
    big = ImageOps.expand(big, border=30, fill=255)
    buf = io.BytesIO()
    big.save(buf, format="PNG")
    return buf.getvalue()


@dataclass(frozen=True)
class CellText:
    text: str  # words joined by single spaces, as read
    confidence: Decimal | None  # lowest word confidence (0..1); None = nothing read
    tsv: str  # original Tesseract output for this cell


def read_cells(engine: TesseractEngine, raster: Raster, cells: list[Cell], *, languages: str,
               whitelist: str | None = None, variant: Variant = VARIANTS[0],
               cancel: Callable[[], bool] | None = None, psm: int = 7) -> dict[Cell, CellText]:
    """OCR the given cells (blank cells give an empty text, no OCR call)."""
    out: dict[Cell, CellText] = {}
    todo: list[tuple[Cell, bytes]] = []
    for cell in cells:
        png = cell_png(raster, cell.box, variant)
        if png is None:
            out[cell] = CellText("", None, "")
        else:
            todo.append((cell, png))
    pages = recognize_batch(engine, [p for _, p in todo], languages=languages, psm=psm, dpi=CELL_OCR_DPI,
                            whitelist=whitelist, cancel=cancel)
    for (cell, _), page in zip(todo, pages, strict=True):
        out[cell] = _cell_text(page)
    return out


def _cell_text(page: OcrPage) -> CellText:
    words = sorted(page.words, key=lambda w: (w.line_key, w.left))
    if not words:
        return CellText("", None, page.tsv)
    return CellText(" ".join(w.text for w in words), min(w.confidence for w in words), page.tsv)


# -- glyph structure check ----------------------------------------------------------
# Tesseract confuses exactly the characters that matter most in a tolerance table:
# "±" read as "4"/"+"/"#", a lost decimal point ("0/6.5" -> "0/65"), a lost minus.
# The cell image itself shows where these marks are: connected ink components are
# grouped into glyph columns and classed by shape. A reading is only accepted when
# its characters match that structure position by position.
GLYPH = "#"  # digit, letter, slash: any full-height glyph
DOT = "."  # decimal point or comma: small blob on the baseline
MINUS = "-"  # short flat bar at mid height
PLUS_MINUS = "P"  # a plus with a flat bar under it
WIDE = "W"  # a blob too wide for one character: touching characters, never accepted
WIDE_GLYPH_PCT = 145  # max. width of one glyph as % of the page's median glyph width


def _components(image, threshold: int) -> list[tuple[int, int, int, int, int]]:  # type: ignore[no-untyped-def]
    """8-connected ink components as (x0, y0, x1, y1, pixels), inclusive pixel bounds."""
    w, h = image.size
    px = image.load()
    seen = bytearray(w * h)
    out = []
    for y in range(h):
        for x in range(w):
            if seen[y * w + x] or px[x, y] >= threshold:
                continue
            stack = [(x, y)]
            seen[y * w + x] = 1
            x0 = x1 = x
            y0 = y1 = y
            n = 0
            while stack:
                cx, cy = stack.pop()
                n += 1
                x0, x1, y0, y1 = min(x0, cx), max(x1, cx), min(y0, cy), max(y1, cy)
                for nx in (cx - 1, cx, cx + 1):
                    for ny in (cy - 1, cy, cy + 1):
                        if 0 <= nx < w and 0 <= ny < h and not seen[ny * w + nx] and px[nx, ny] < threshold:
                            seen[ny * w + nx] = 1
                            stack.append((nx, ny))
            out.append((x0, y0, x1, y1, n))
    return out


def glyph_widths(raster: Raster, box: tuple[int, int, int, int], threshold: int = 170) -> list[int]:
    """Widths of the full-height glyph components of a text group (for :func:`median_width`)."""
    crop = clean_crop(raster, box)
    if crop is None:
        return []
    comps = [c for c in _components(crop, threshold) if c[4] >= 4]
    if not comps:
        return []
    height = max(c[3] for c in comps) - min(c[1] for c in comps) + 1
    return [c[2] - c[0] + 1 for c in comps if (c[3] - c[1] + 1) * 10 >= height * 7]


def median_width(widths: list[int]) -> int | None:
    return sorted(widths)[len(widths) // 2] if len(widths) >= 20 else None


def _dot_like(c: tuple[int, int, int, int, int], height: int, top: int) -> bool:
    return ((c[3] - c[1] + 1) * 10 <= height * 3 and (c[2] - c[0] + 1) * 10 <= height * 4
            and (c[3] - top) * 10 >= height * 7)


def _skeleton_columns(crop, threshold: int, ref_width: int | None  # type: ignore[no-untyped-def]
                      ) -> tuple[list[tuple[str, tuple[int, int, int, int, int]]], int, int]:
    """Glyph columns of a cleaned crop: (class, bounding box with pixel count), text height, top."""
    comps = [c for c in _components(crop, threshold) if c[4] >= 2]
    if not comps:
        return [], 0, 0
    top = min(c[1] for c in comps)
    bottom = max(c[3] for c in comps)
    height = bottom - top + 1
    comps = [c for c in comps if c[4] >= 3 or (c[3] - c[1] + 1) * 4 > height]  # scan specks

    def dot_like(c: tuple[int, int, int, int, int]) -> bool:
        return _dot_like(c, height, top)

    columns: list[list[tuple[int, int, int, int, int]]] = []
    for c in sorted(comps):
        # A decimal point tucked under the previous digit must stay its own column:
        # merging it would turn "6.5" into "65" (a tenfold limit).
        if columns and dot_like(c) and not all(dot_like(k) for k in columns[-1]):
            columns.append([c])
            continue
        if columns and dot_like(columns[-1][-1]) and len(columns[-1]) == 1 and not dot_like(c):
            columns.append([c])
            continue
        if columns:
            cx0 = min(k[0] for k in columns[-1])
            cx1 = max(k[2] for k in columns[-1])
            overlap = min(cx1, c[2]) - max(cx0, c[0]) + 1
            if overlap * 2 > min(cx1 - cx0 + 1, c[2] - c[0] + 1):
                columns[-1].append(c)
                continue
        columns.append([c])
    out = []
    for col in columns:
        x0, x1 = min(k[0] for k in col), max(k[2] for k in col)
        y0, y1 = min(k[1] for k in col), max(k[3] for k in col)
        w, h = x1 - x0 + 1, y1 - y0 + 1
        box = (x0, y0, x1, y1, sum(k[4] for k in col))
        if h * 10 <= height * 3 and w * 10 <= height * 4 and (y1 - top) * 10 >= height * 7:
            cls = DOT
        elif h * 4 <= height and (y0 - top) * 10 >= height * 2 and (y1 - top) * 10 <= height * 8 and w * 10 >= height * 2:
            cls = MINUS
        elif len(col) == 2 and _is_plus_over_bar(crop, col, height, top):
            cls = PLUS_MINUS
        elif ref_width and len(col) == 1 and w * 100 > ref_width * WIDE_GLYPH_PCT:
            # One blob wider than any digit of this height: two characters touching (e.g. a
            # decimal point fused with the next digit, "6.5" seen as "65"). Matches no reading.
            cls = WIDE
        else:
            cls = GLYPH
        out.append((cls, box))
    return out, height, top


def glyph_skeleton(raster: Raster, box: tuple[int, int, int, int], threshold: int = 170,
                   ref_width: int | None = None) -> str:
    """Shape classes of the glyphs in a text group, left to right (e.g. "P#.#" for "±6.5")."""
    crop = clean_crop(raster, box)
    if crop is None:
        return ""
    columns, _, _ = _skeleton_columns(crop, threshold, ref_width)
    return "".join(cls for cls, _ in columns)


# -- touching glyphs (Task 04A.1) -----------------------------------------------------
# Bold/italic values (printed out of limit) and decimal points printed against the next
# digit form one blob. Such a blob is never read as one glyph by default (WIDE). Two
# repairs make it readable without trusting the OCR more:
#   1. separate_touching: the blob is cut apart in the WORKING image (never the original
#      raster or the PDF) when its parts are provably separate glyphs, so that both the
#      glyph skeleton and Tesseract see them apart;
#   2. single_number_skeleton: in a field that holds ONE number and already shows its
#      decimal point separately, a wide blob of glyph shape with a single stem is one
#      (wide, italic) glyph - it cannot hide a second decimal point.
# The readings must still match the new skeleton glyph for glyph and agree unanimously.
STEM_PCT = 60  # a vertical stroke at least this % of the text height
MAX_GLYPH_ASPECT_PCT = 100  # one glyph is at most as wide as it is high
TWO_GLYPH_ASPECT_PCT = 140  # two touching glyphs are at least this much wider than high
SEPARATION_GAP = 1  # pixels removed on each side of a cut


def _label(image, threshold: int, connectivity: int = 8,  # type: ignore[no-untyped-def]
           only: set[tuple[int, int]] | None = None) -> list[list[tuple[int, int]]]:
    """Ink components as pixel lists (optionally restricted to the pixels in ``only``)."""
    w, h = image.size
    px = image.load()
    steps = ((-1, 0), (1, 0), (0, -1), (0, 1)) if connectivity == 4 else tuple(
        (dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy)

    def ink(x: int, y: int) -> bool:
        return px[x, y] < threshold and (only is None or (x, y) in only)

    seen: set[tuple[int, int]] = set()
    out = []
    candidates = sorted(only) if only is not None else [(x, y) for y in range(h) for x in range(w)]
    for start in candidates:
        if start in seen or not ink(*start):
            continue
        seen.add(start)
        stack, pixels = [start], []
        while stack:
            cx, cy = stack.pop()
            pixels.append((cx, cy))
            for dx, dy in steps:
                n = (cx + dx, cy + dy)
                if 0 <= n[0] < w and 0 <= n[1] < h and n not in seen and ink(*n):
                    seen.add(n)
                    stack.append(n)
        out.append(pixels)
    return out


def _bbox(pixels: list[tuple[int, int]]) -> tuple[int, int, int, int, int]:
    xs = [p[0] for p in pixels]
    ys = [p[1] for p in pixels]
    return min(xs), min(ys), max(xs), max(ys), len(pixels)


def _stems(pixels: list[tuple[int, int]], height: int) -> int:
    """Separate runs of columns holding a vertical stroke of at least STEM_PCT of the height."""
    by_x: dict[int, list[int]] = {}
    for x, y in pixels:
        by_x.setdefault(x, []).append(y)
    tall = []
    for x, ys in sorted(by_x.items()):
        ys.sort()
        run = best = 1
        for a, b in zip(ys, ys[1:], strict=False):
            run = run + 1 if b == a + 1 else 1
            best = max(best, run)
        if best * 100 >= height * STEM_PCT:
            tall.append(x)
    return sum(1 for i, x in enumerate(tall) if i == 0 or x != tall[i - 1] + 1)


def _glyph_part(b: tuple[int, int, int, int, int], height: int) -> bool:
    w, h = b[2] - b[0] + 1, b[3] - b[1] + 1
    return h * 10 >= height * 7 and w * 100 <= h * MAX_GLYPH_ASPECT_PCT


def separate_touching(raster: Raster, box: tuple[int, int, int, int], *, ref_width: int | None,
                      threshold: int = 170) -> list[tuple[int, int]]:
    """Page pixels to paint white so that touching glyphs of a WIDE blob come apart.

    Returned only when the parts are certain: (a) the blob is joined only diagonally
    (it splits under 4-connectivity) into glyph-height parts and at most one decimal
    point; or (b) it is clearly two glyphs wide and a thin neck between two glyph-height
    parts can be cut. Otherwise nothing is returned and the blob stays WIDE.
    """
    crop = clean_crop(raster, box)
    if crop is None or not ref_width:
        return []
    columns, height, top = _skeleton_columns(crop, threshold, ref_width)
    if WIDE not in (cls for cls, _ in columns):
        return []
    blobs = _label(crop, threshold)
    cut: set[tuple[int, int]] = set()
    for cls, (x0, y0, x1, y1, _) in columns:
        if cls != WIDE:
            continue
        blob = next((b for b in blobs if _bbox(b)[:4] == (x0, y0, x1, y1)), None)
        if blob is None:
            continue
        cut |= _split_diagonal(crop, blob, threshold, height, top) or _split_neck(blob, height)
    return [(box[0] + x, box[1] + y) for x, y in sorted(cut)]


def _split_diagonal(crop, blob: list[tuple[int, int]], threshold: int, height: int,  # type: ignore[no-untyped-def]
                    top: int) -> set[tuple[int, int]]:
    pieces = [p for p in _label(crop, threshold, 4, set(blob)) if len(p) >= 8]
    if len(pieces) < 2:
        return set()
    boxes = [_bbox(p) for p in pieces]
    dots = [b for b in boxes if _dot_like(b, height, top)]
    glyphs = [b for b in boxes if _glyph_part(b, height)]
    if len(dots) > 1 or len(dots) + len(glyphs) != len(pieces) or not glyphs:
        return set()
    owner = {px: i for i, p in enumerate(pieces) for px in p}
    cut = set()
    for (x, y) in blob:
        mine = owner.get((x, y))
        near = {owner.get((x + dx, y + dy)) for dx in range(-SEPARATION_GAP, SEPARATION_GAP + 1)
                for dy in range(-SEPARATION_GAP, SEPARATION_GAP + 1)} - {None, mine}
        if near:  # a pixel next to another part (or a speck bridging two parts)
            cut.add((x, y))
    return cut


def _split_neck(blob: list[tuple[int, int]], height: int) -> set[tuple[int, int]]:
    x0, _, x1, _, _ = _bbox(blob)
    width = x1 - x0 + 1
    if width * 100 < height * TWO_GLYPH_ASPECT_PCT:
        return set()
    counts: dict[int, int] = {}
    for x, _ in blob:
        counts[x] = counts.get(x, 0) + 1
    middle = range(x0 + width // 4, x1 - width // 4 + 1)
    neck = min(middle, key=lambda x: (counts.get(x, 0), abs(2 * x - x0 - x1)))
    if counts.get(neck, 0) * 4 > height:
        return set()  # no thin neck: not provably two glyphs
    cut = {(x, y) for x, y in blob if abs(x - neck) <= SEPARATION_GAP}
    left = [(x, y) for x, y in blob if x < neck - SEPARATION_GAP]
    right = [(x, y) for x, y in blob if x > neck + SEPARATION_GAP]
    if not left or not right or not (_glyph_part(_bbox(left), height) and _glyph_part(_bbox(right), height)):
        return set()
    return cut


FAINT_LIGHT = 235  # lightest grey still counted as faint print
FAINT_DARK = 150  # "dark" pixel of normal print
FAINT_DARK_PCT = 20  # a faint component has at most this % of dark pixels (normal print: most)
FAINT_MIN_PIXELS = 60  # faint ink of at least this many pixels in one cell
FAINT_GAIN = 4  # contrast gain applied to faint pixels
FAINT_TRACE = 250  # stroke gaps are closed only over pixels with at least this trace of ink


def faint_print(raster: Raster, cell: Cell) -> list[tuple[int, int]]:
    """Page pixels of text printed in light grey (few pixels of normal darkness).

    Some sheets print values in a faint grey that the normal thresholds do not see. Only
    components of the cell that are faint throughout and together have text size count;
    anti-aliased edges of normal print belong to dark components and are excluded.
    """
    from PIL import ImageFilter

    x0, y0, x1, y1 = cell.box
    crop = raster.image.crop(cell.box)
    px = crop.load()
    closed = crop.filter(ImageFilter.MinFilter(3))  # joins the specks of broken thin strokes
    faint, normal = [], []
    for comp in _label(closed, FAINT_LIGHT):
        own = [(x, y) for x, y in comp if px[x, y] < FAINT_LIGHT]
        if len(own) < 5:
            continue
        dark = sum(1 for x, y in own if px[x, y] < FAINT_DARK)
        b = _bbox(own)
        area = (b[2] - b[0] + 1) * (b[3] - b[1] + 1)
        if dark * 100 > len(own) * FAINT_DARK_PCT:
            normal.append(b)
        elif len(own) * 2 <= area:  # thin strokes, not a shaded area
            faint.append((b, own))

    def apart(b: tuple[int, int, int, int, int]) -> bool:  # no overlap with normal print
        return all(b[2] < n[0] - 2 or b[0] > n[2] + 2 or b[3] < n[1] - 2 or b[1] > n[3] + 2 for n in normal)

    pixels = [p for b, own in faint if apart(b) for p in own]
    if len(pixels) < FAINT_MIN_PIXELS:
        return []
    bx0, by0, bx1, by1, _ = _bbox(pixels)
    if (by1 - by0 + 1) * 10 < (y1 - y0) * 4:
        return []  # too flat for text: a grid remnant
    # Every light mark on the text line counts, however small: a faint decimal point or
    # minus sign must come back with its digits (a lost minus would change the sign).
    w, _ = crop.size

    def in_normal(x: int, y: int) -> bool:
        return any(n[0] - 2 <= x <= n[2] + 2 and n[1] - 2 <= y <= n[3] + 2 for n in normal)

    line = [(x, y) for y in range(max(0, by0 - 3), min(crop.size[1], by1 + 4)) for x in range(w)
            if px[x, y] < FAINT_LIGHT and not in_normal(x, y)]
    return [(x0 + x, y0 + y) for x, y in line]


def restore_faint(raster: Raster, pixels: list[tuple[int, int]]) -> Raster:
    """A copy of the working raster with faint print darkened (contrast gain; one-pixel
    gaps of broken strokes closed only where the scan shows a trace of ink, so that the
    strokes are not fattened). The original image is not changed."""
    if not pixels:
        return raster
    image = raster.image.copy()
    px = image.load()
    src = raster.image.load()
    w, h = image.size
    for x, y in pixels:
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                nx, ny = x + dx, y + dy
                if 0 <= nx < w and 0 <= ny < h and src[nx, ny] < FAINT_TRACE:
                    v = max(0, 255 - (255 - src[x, y]) * FAINT_GAIN)
                    if v < px[nx, ny]:
                        px[nx, ny] = v
    return replace(raster, image=image)


def whiten(raster: Raster, pixels: list[tuple[int, int]]) -> Raster:
    """A copy of the working raster with ``pixels`` painted white (evidence boxes unchanged)."""
    if not pixels:
        return raster
    image = raster.image.copy()
    px = image.load()
    for x, y in pixels:
        px[x, y] = 255
    return replace(raster, image=image)


SPACING_PCT = 60  # gap between glyph columns in a spaced re-reading, % of the text height


def spaced_sheet(raster: Raster, boxes: list[tuple[int, int, int, int]], *, ref_width: int | None,
                 threshold: int = 170) -> tuple[Raster, list[tuple[int, int, int, int]]]:
    """A synthetic working image with each group's glyph columns spread apart.

    Tesseract drops a decimal point or a minus sign that sits close to a digit, even
    when the glyph structure shows it as a separate mark. Re-reading the same pixels
    with wider gaps between the columns gives additional, independent readings. Each
    column keeps its own pixels (and their grey levels); nothing is added or redrawn.
    Returns the sheet (same raster metadata, new image) and one box per input group.
    """
    from PIL import Image

    parts = []
    for box in boxes:
        crop = clean_crop(raster, box)
        if crop is None:
            parts.append(None)
            continue
        columns, height, _top = _skeleton_columns(crop, threshold, ref_width)
        blobs = _label(crop, threshold)
        src = crop.load()
        gap = max(4, height * SPACING_PCT // 100)
        widths = [c[2] - c[0] + 1 for _, c in columns]
        image = Image.new("L", (sum(widths) + gap * (len(columns) + 1), crop.size[1]), 255)
        px = image.load()
        x = gap
        for (_cls, (x0, y0, x1, y1, _)), w in zip(columns, widths, strict=True):
            mine = [p for b in blobs if x0 <= _bbox(b)[0] and _bbox(b)[2] <= x1
                    and y0 <= _bbox(b)[1] and _bbox(b)[3] <= y1 for p in b]
            near = {(bx + dx, by + dy) for bx, by in mine for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
            for cx, cy in near:
                if x0 <= cx <= x1 and 0 <= cy < crop.size[1]:
                    px[x + cx - x0, cy] = min(px[x + cx - x0, cy], src[cx, cy])
            x += w + gap
        parts.append(image)
    width = max([p.size[0] for p in parts if p is not None], default=1)
    height = sum(p.size[1] + 20 for p in parts if p is not None) + 20
    sheet = Image.new("L", (width + 40, height), 255)
    out = []
    y = 20
    for p in parts:
        if p is None:
            out.append((0, 0, 1, 1))
            continue
        sheet.paste(p, (20, y))
        out.append((20, y, 20 + p.size[0], y + p.size[1]))
        y += p.size[1] + 20
    return replace(raster, image=sheet), out


def single_number_skeleton(raster: Raster, box: tuple[int, int, int, int], *, ref_width: int | None,
                           threshold: int = 170) -> str | None:
    """Skeleton of a ONE-number field in which wide single glyphs count as one glyph.

    Only when the group already shows exactly one separate decimal point (a number has
    no second one, so a wide blob cannot hide a fused point) and every WIDE blob has
    glyph height, is not wider than high and has at most one vertical stem (two stems
    = two touching glyphs such as "11"). None when this does not apply.
    """
    crop = clean_crop(raster, box)
    if crop is None:
        return None
    columns, height, top = _skeleton_columns(crop, threshold, ref_width)
    classes = [cls for cls, _ in columns]
    if WIDE not in classes or classes.count(DOT) != 1:
        return None
    blobs = _label(crop, threshold)
    out = []
    for cls, (x0, y0, x1, y1, _) in columns:
        if cls == WIDE:
            blob = next((b for b in blobs if _bbox(b)[:4] == (x0, y0, x1, y1)), None)
            if blob is None or not _glyph_part(_bbox(blob), height) or _stems(blob, height) > 1:
                return None
            cls = GLYPH
        out.append(cls)
    return "".join(out)


def _is_plus_over_bar(crop, col, height: int, top: int) -> bool:  # type: ignore[no-untyped-def]
    """"±": an upper component shaped like "+" (full middle row and column, empty corners)
    over a flat bar on the baseline of about the same width."""
    plus, bar = sorted(col, key=lambda k: k[1])
    bw, bh = bar[2] - bar[0] + 1, bar[3] - bar[1] + 1
    pw, ph = plus[2] - plus[0] + 1, plus[3] - plus[1] + 1
    if not (bh * 4 <= height and (bar[3] - top) * 10 >= height * 8 and bar[1] > plus[3]):
        return False
    if not (ph * 2 >= height and bw * 10 >= pw * 7 and pw * 10 >= bw * 7 and pw >= 5 and ph >= 5):
        return False
    px = crop.load()
    ink = lambda x, y: px[x, y] < 170  # noqa: E731
    cy = (plus[1] + plus[3]) // 2
    cx = (plus[0] + plus[2]) // 2
    row = max(sum(ink(x, y) for x in range(plus[0], plus[2] + 1)) for y in range(cy - 1, cy + 2))
    column = max(sum(ink(x, y) for y in range(plus[1], plus[3] + 1)) for x in range(cx - 1, cx + 2))
    qw, qh = max(1, pw // 4), max(1, ph // 4)
    corners = sum(ink(x, y) for x0 in (plus[0], plus[2] - qw + 1) for y0 in (plus[1], plus[3] - qh + 1)
                  for x in range(x0, x0 + qw) for y in range(y0, y0 + qh))
    return row * 10 >= pw * 8 and column * 10 >= ph * 8 and corners * 10 <= 4 * qw * qh


_CHAR_CLASS = {".": DOT, ",": DOT, "-": MINUS, "±": PLUS_MINUS, "+": PLUS_MINUS, "#": PLUS_MINUS, "£": PLUS_MINUS}


def conform(reading: str, skeleton: str) -> str | None:
    """``reading`` normalised to the glyph structure, or None if they do not match.

    "±" printed and read as "+", "#", "£" or a digit becomes "±"; a decimal comma
    becomes ".". Any other difference (missing point, extra or missing glyph,
    lost minus) rejects the reading.
    """
    text = "".join(reading.split())
    if not text or len(text) != len(skeleton):
        return None
    out = []
    for ch, cls in zip(text, skeleton, strict=True):
        got = _CHAR_CLASS.get(ch, GLYPH)
        if cls == PLUS_MINUS and (got == PLUS_MINUS or ch.isdigit()):
            out.append("±")
        elif cls == GLYPH and got == GLYPH and ch not in "±+#£":
            out.append(ch)
        elif cls == DOT and got == DOT:
            out.append(".")
        elif cls == MINUS and got == MINUS:
            out.append("-")
        else:
            return None
    return "".join(out)


ACCEPTED = "ACCEPTED"
CONFLICT = "CONFLICT"
UNREADABLE = "UNREADABLE"
BLANK = "BLANK"


@dataclass(frozen=True)
class Consensus:
    """Outcome of several independent readings of one text group."""

    state: str  # ACCEPTED / CONFLICT / UNREADABLE / BLANK
    text: str | None  # agreed, structure-normalised text (ACCEPTED only)
    readings: tuple[str, ...]  # every raw reading, in variant order
    skeleton: str
    confidence: Decimal | None  # lowest Tesseract confidence among the agreeing readings


def consensus(readings: list[CellText], skeleton: str, *, min_agree: int) -> Consensus:
    """Accept a text only if at least ``min_agree`` readings match the glyph structure and
    ALL structure-matching readings agree. Any disagreement is a CONFLICT (no value)."""
    raw = tuple(r.text for r in readings)
    if not skeleton and not any(raw):
        return Consensus(BLANK, None, raw, skeleton, None)
    matched = [(conform(r.text, skeleton), r) for r in readings]
    good = [(t, r) for t, r in matched if t is not None]
    if len({t for t, _ in good}) > 1:
        return Consensus(CONFLICT, None, raw, skeleton, None)
    if len(good) < min_agree:
        return Consensus(UNREADABLE, None, raw, skeleton, None)
    confs = [r.confidence for _, r in good if r.confidence is not None]
    return Consensus(ACCEPTED, good[0][0], raw, skeleton, min(confs) if confs else None)
