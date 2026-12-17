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


def glyph_skeleton(raster: Raster, box: tuple[int, int, int, int], threshold: int = 170,
                   ref_width: int | None = None) -> str:
    """Shape classes of the glyphs in a text group, left to right (e.g. "P#.#" for "±6.5")."""
    crop = clean_crop(raster, box)
    if crop is None:
        return ""
    comps = [c for c in _components(crop, threshold) if c[4] >= 2]
    if not comps:
        return ""
    top = min(c[1] for c in comps)
    bottom = max(c[3] for c in comps)
    height = bottom - top + 1
    comps = [c for c in comps if c[4] >= 3 or (c[3] - c[1] + 1) * 4 > height]  # scan specks
    def dot_like(c: tuple[int, int, int, int, int]) -> bool:
        return ((c[3] - c[1] + 1) * 10 <= height * 3 and (c[2] - c[0] + 1) * 10 <= height * 4
                and (c[3] - top) * 10 >= height * 7)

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
    classes = []
    for col in columns:
        x0, x1 = min(k[0] for k in col), max(k[2] for k in col)
        y0, y1 = min(k[1] for k in col), max(k[3] for k in col)
        w, h = x1 - x0 + 1, y1 - y0 + 1
        low = sorted(col, key=lambda k: k[3])[-1]
        low_h, low_w = low[3] - low[1] + 1, low[2] - low[0] + 1
        if h * 10 <= height * 3 and w * 10 <= height * 4 and (y1 - top) * 10 >= height * 7:
            classes.append(DOT)
        elif h * 4 <= height and (y0 - top) * 10 >= height * 2 and (y1 - top) * 10 <= height * 8 and w * 10 >= height * 2:
            classes.append(MINUS)
        elif len(col) == 2 and _is_plus_over_bar(crop, col, height, top):
            classes.append(PLUS_MINUS)
        elif ref_width and len(col) == 1 and w * 100 > ref_width * WIDE_GLYPH_PCT:
            # One blob wider than any digit of this height: two characters touching (e.g. a
            # decimal point fused with the next digit, "6.5" seen as "65"). Matches no reading.
            classes.append(WIDE)
        else:
            classes.append(GLYPH)
    return "".join(classes)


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
