"""Ruled measurement tables on a page image: grid, colour annotations and cell readings (Task 04F).

Used by the template-driven readers (:mod:`gearinspect.parsers.template_reader`). The frozen
Klingelnberg reader keeps its own grid code; this module only CALLS the cell-level OCR
helpers of :mod:`gearinspect.ocr.cells` (they are not changed).

Three images of one page are kept apart:

* ``original``: the page image exactly as stored in the PDF (grey). Evidence boxes refer to it
  and it is never altered.
* ``structure``: a copy with coloured pixels (e.g. red callout frames drawn over a sheet)
  painted white. It is used ONLY to find the table rulings.
* ``working``: the original, with coloured pixels painted white only where they lie OUTSIDE the
  inner area of every table cell (on rulings and margins). Inside a cell nothing is removed:
  a value printed in colour by the device (e.g. a red NOK value) is read as printed, and the
  cell is flagged (``colour_ink``) so that the value always goes to human review.

Nothing here knows a vendor or a template.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from decimal import Decimal

from gearinspect.ocr import cells as oc

INK = 160  # grey level below which a pixel is ink for ruling detection
MIN_LINE_SHARE = Decimal("0.25")  # a horizontal ruling spans at least this share of the image width
LINE_GAP = 2  # ink gaps up to this many pixels do not break a ruling
MIN_ROW_PX = 8  # smallest plausible table row height in pixels
MAX_ROW_FACTOR = 6  # a row is at most this many times the median row height
VERTICAL_SHARE = Decimal("0.85")  # a vertical ruling covers this share of the row interior
BROKEN_VERTICAL_SHARE = Decimal("0.5")  # ... or this share where the same ruling is complete in other rows
VERTICAL_SUPPORT_ROWS = 2  # rows in which a ruling must be complete to count as a table column
COLOUR_SATURATION = 80  # HSV saturation (0-255) above which a pixel is coloured
COLOUR_MIN_VALUE = 60  # ... and not near black (dark pixels carry no reliable hue)
COLOUR_INK_MIN_PIXELS = 4  # coloured pixels inside a cell interior that make it "colour ink"
CELL_INTERIOR_INSET = 2
MIN_VALUE_AGREE = 3  # of len(oc.VARIANTS) readings (same rule as the frozen reader)
MIN_SHORT_AGREE = 2
SHORT_GLYPHS = 2
VALUE_WHITELIST = "0123456789.,-+/±"


# -- page images -----------------------------------------------------------------------
@dataclass(frozen=True)
class PageImages:
    original: oc.Raster  # as stored, grey; evidence coordinates refer to this image
    colour_mask: object | None  # PIL "L" image (255 = coloured pixel) or None (grey page)
    colour_pixels: int = 0

    @property
    def has_colour(self) -> bool:
        return self.colour_mask is not None and self.colour_pixels > 0

    def structure(self) -> oc.Raster:
        """The image used to find rulings: coloured pixels painted white."""
        if not self.has_colour:
            return self.original
        from PIL import Image

        white = Image.new("L", self.original.image.size, 255)  # type: ignore[attr-defined]
        image = Image.composite(white, self.original.image, self.colour_mask)
        return replace(self.original, image=_heal_rulings(image, self.colour_mask))


MAX_HEAL_GAP_SHARE = Decimal("0.6")  # a covered gap is bridged only up to this share of the image size


def _heal_rulings(image, mask):  # type: ignore[no-untyped-def]
    """Bridge rulings that a coloured annotation lies on: along a pixel row (and column), a run
    of coloured pixels whose neighbours on BOTH ends are ruling ink is painted black. A coloured
    mark between white pixels (a red value, a callout) stays white; only ruling continuity is
    restored, and only in this structure image."""
    from PIL import Image

    w, h = image.size
    px = bytearray(image.tobytes())
    m = mask.tobytes()

    def bridge(length: int, count: int, at) -> None:  # type: ignore[no-untyped-def]
        limit = int(length * MAX_HEAL_GAP_SHARE)
        for line in range(count):
            i = 0
            while i < length:
                if m[at(line, i)] != 255:
                    i += 1
                    continue
                j = i
                while j < length and m[at(line, j)] == 255:
                    j += 1
                if 0 < i and j < length and j - i <= limit and px[at(line, i - 1)] < INK and px[at(line, j)] < INK:
                    for k in range(i, j):
                        px[at(line, k)] = 0
                i = j

    bridge(w, h, lambda y, x: y * w + x)  # along pixel rows (horizontal rulings)
    bridge(h, w, lambda x, y: y * w + x)  # along pixel columns (vertical rulings)
    return Image.frombytes("L", (w, h), bytes(px))


def page_images(data: bytes, page_index: int) -> PageImages:
    """The page image (as :func:`oc.page_raster` selects it) and its colour mask."""
    raster = oc.page_raster(data, page_index)
    rgb = _page_rgb(data, page_index, raster)
    if rgb is None:
        return PageImages(raster, None, 0)
    mask = colour_mask(rgb)
    count = int(sum(mask.histogram()[255:]))  # type: ignore[attr-defined]
    return PageImages(raster, mask if count else None, count)


def _page_rgb(data: bytes, page_index: int, raster: oc.Raster):  # type: ignore[no-untyped-def]
    """The same page image in colour (same pixel grid as ``raster``); None if not available."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as pdfium_raw

    pdf = pdfium.PdfDocument(data)
    try:
        page = pdf[page_index]
        if raster.source == oc.EMBEDDED_RASTER:
            for obj in page.get_objects(filter=[pdfium_raw.FPDF_PAGEOBJ_IMAGE]):
                image = obj.get_bitmap(render=False).to_pil()
                if image.size == raster.image.size:  # type: ignore[attr-defined]
                    return image.convert("RGB") if image.mode != "L" else None
            return None
        image = page.render(scale=oc.RENDER_DPI / 72).to_pil()
        return image.convert("RGB") if image.size == raster.image.size else None  # type: ignore[attr-defined]
    finally:
        pdf.close()


def colour_mask(rgb):  # type: ignore[no-untyped-def]
    """255 where a pixel is clearly coloured (saturated, not near black), widened by one pixel
    to take in the anti-aliased fringe of a coloured stroke."""
    from PIL import Image, ImageChops, ImageFilter

    _h, s, v = rgb.convert("HSV").split()
    sat = s.point(lambda x: 255 if x > COLOUR_SATURATION else 0)
    bright = v.point(lambda x: 255 if x > COLOUR_MIN_VALUE else 0)
    mask = ImageChops.multiply(sat, bright)
    return mask.filter(ImageFilter.MaxFilter(3)).point(lambda x: 255 if x else 0).convert("L") if mask.getbbox() \
        else Image.new("L", rgb.size, 0)


# -- grid ------------------------------------------------------------------------------
def _ink_rows(image) -> list[list[bool]]:  # type: ignore[no-untyped-def]
    w, h = image.size
    data = image.tobytes()
    return [[data[y * w + x] < INK for x in range(w)] for y in range(h)]


def _longest_run(row: list[bool]) -> tuple[int, int]:
    best = (0, 0)
    start = None
    gap = 0
    last = -1
    for x, on in enumerate(row):
        if on:
            if start is None:
                start = x
            last = x
            gap = 0
        elif start is not None:
            gap += 1
            if gap > LINE_GAP:
                if last - start > best[1] - best[0]:
                    best = (start, last)
                start = None
    if start is not None and last - start > best[1] - best[0]:
        best = (start, last)
    return best


def horizontal_rulings(image) -> list[tuple[int, int, int]]:  # type: ignore[no-untyped-def]
    """(y, x0, x1) of long horizontal ink runs, adjacent pixel rows merged."""
    rows = _ink_rows(image)
    min_len = int(image.size[0] * MIN_LINE_SHARE)
    hits = []
    for y, row in enumerate(rows):
        a, b = _longest_run(row)
        if b - a >= min_len:
            hits.append((y, a, b))
    lines: list[list[tuple[int, int, int]]] = []
    for hit in hits:
        if lines and hit[0] - lines[-1][-1][0] <= 2:
            lines[-1].append(hit)
        else:
            lines.append([hit])
    return [((g[0][0] + g[-1][0]) // 2, min(h[1] for h in g), max(h[2] for h in g)) for g in lines]


def _column_share(image, top: int, bottom: int, x0: int, x1: int) -> dict[int, Decimal]:  # type: ignore[no-untyped-def]
    inset = max(2, (bottom - top) // 6)
    y0, y1 = top + inset, bottom - inset
    if y1 <= y0:
        return {}
    w = image.size[0]
    data = image.tobytes()
    span = Decimal(y1 - y0)
    return {x: Decimal(sum(1 for y in range(y0, y1) if data[y * w + x] < INK)) / span
            for x in range(max(0, x0), min(w, x1 + 1))}


MAX_RULING_PX = 8  # a vertical ruling is a thin line; a wider dark block (a blot, a filled box) is not one


def _group_xs(xs: list[int], max_width: int | None = MAX_RULING_PX) -> list[int]:
    groups: list[list[int]] = []
    for x in sorted(xs):
        if groups and x - groups[-1][-1] <= 2:
            groups[-1].append(x)
        else:
            groups.append([x])
    return [(g[0] + g[-1]) // 2 for g in groups if max_width is None or g[-1] - g[0] + 1 <= max_width]


def vertical_rulings(image, top: int, bottom: int, x0: int, x1: int) -> list[int]:  # type: ignore[no-untyped-def]
    """x of vertical rulings crossing the row interior between ``top`` and ``bottom``."""
    share = _column_share(image, top, bottom, x0, x1)
    return _group_xs([x for x, v in share.items() if v >= VERTICAL_SHARE])


def table_bands(structure: oc.Raster) -> list[oc.Band]:
    """Row bands of ruled tables: two consecutive rulings a plausible row height apart,
    with vertical rulings across the row. Row heights are judged relative to each other
    (the page resolution is not trusted: screenshots and scans carry arbitrary DPI)."""
    image = structure.image
    lines = horizontal_rulings(image)
    pairs = [(a, b) for a, b in zip(lines, lines[1:], strict=False)
             if b[0] - a[0] >= MIN_ROW_PX
             and min(a[2], b[2]) - max(a[1], b[1]) >= (max(a[2], b[2]) - min(a[1], b[1])) // 3]
    heights = sorted(b[0] - a[0] for a, b in pairs)
    if not heights:
        return []
    median = heights[len(heights) // 2]
    rows = [(a, b) for a, b in pairs if b[0] - a[0] <= median * MAX_ROW_FACTOR]
    shares = [_column_share(image, a[0], b[0], min(a[1], b[1]) - 3, max(a[2], b[2]) + 3) for a, b in rows]
    complete = [_group_xs([x for x, v in sh.items() if v >= VERTICAL_SHARE]) for sh in shares]
    # A ruling broken in one row (e.g. where a coloured mark was removed) is still a column
    # boundary when the same ruling is complete in other rows of the page; text strokes
    # never line up like that across rows.
    support: list[int] = []
    for xs in complete:
        support += xs
    columns = [x for x in _group_xs(support, None)
               if sum(1 for xs in complete if any(abs(x - y) <= 2 for y in xs)) >= VERTICAL_SUPPORT_ROWS]
    bands: list[oc.Band] = []
    for (a, b), sh, xs in zip(rows, shares, complete, strict=True):
        extra = [x for x in columns if not any(abs(x - y) <= 2 for y in xs)
                 and max((sh.get(x + d, Decimal(0)) for d in (-1, 0, 1)), default=Decimal(0)) >= BROKEN_VERTICAL_SHARE]
        xs = sorted(xs + extra)
        if len(xs) < 2:
            continue
        index = len(bands)
        cells = tuple(oc.Cell(index, i, (l + CELL_INTERIOR_INSET, a[0] + CELL_INTERIOR_INSET,
                                         r - CELL_INTERIOR_INSET, b[0] - CELL_INTERIOR_INSET + 1))
                      for i, (l, r) in enumerate(zip(xs, xs[1:], strict=False)) if r - l > 6)
        bands.append(oc.Band(index, a[0], b[0], xs[0], xs[-1], cells, tuple(xs)))
    return bands


# -- reading --------------------------------------------------------------------------
@dataclass(frozen=True)
class Group:
    """One text group of a cell (separated from its neighbours by a wide blank gap)."""

    box: tuple[int, int, int, int]
    skeleton: str
    number_skeleton: str | None
    readings: tuple[oc.CellText, ...]
    ink_top: int  # first and last ink row (working-image pixels): glyph height
    ink_bottom: int
    mark: Mark | None = None  # a lower-case mark printed after the value (split off)
    plus_minus: bool = False  # a "±" glyph printed before the number (recognised by its shape)

    @property
    def height(self) -> int:
        return self.ink_bottom - self.ink_top + 1

    def value(self, min_agree: int = MIN_VALUE_AGREE) -> oc.Consensus:
        c = oc.consensus(list(self.readings), self.number_skeleton or self.skeleton, min_agree=min_agree)
        if self.plus_minus and c.state == oc.ACCEPTED and c.text and c.text[0] not in "+-±":
            return replace(c, text="±" + c.text)
        if self.plus_minus and c.state == oc.ACCEPTED:
            return replace(c, state=oc.UNREADABLE, text=None)  # a sign after "±": not a printed form we know
        return c


@dataclass
class PageGrid:
    """All ruled cells of one page with their general and per-group numeric readings."""

    images: PageImages
    working: oc.Raster
    bands: list[oc.Band]
    general: dict[oc.Cell, oc.CellText] = field(default_factory=dict)
    groups: dict[oc.Cell, list[Group]] = field(default_factory=dict)
    colour_cells: set[oc.Cell] = field(default_factory=set)
    ref_width: int | None = None
    scale: int = 1  # enlargement of the working image over the page image
    pitch: Decimal | None = None  # character advance (working-image pixels) of monospaced print

    def text(self, cell: oc.Cell) -> str:
        return self.general[cell].text if cell in self.general else ""

    def bbox_points(self, box: tuple[int, int, int, int]) -> tuple[Decimal, Decimal, Decimal, Decimal]:
        """Page points of a box in working-image pixels."""
        return self.working.to_points(box)


def _interiors(bands: list[oc.Band]) -> list[tuple[int, int, int, int]]:
    return [c.box for b in bands for c in b.cells]


def working_raster(images: PageImages, bands: list[oc.Band]) -> tuple[oc.Raster, set[oc.Cell]]:
    """Original image with coloured pixels removed only outside cell interiors; the cells whose
    interior holds coloured ink."""
    if not images.has_colour:
        return images.original, set()
    from PIL import Image, ImageDraw

    keep = Image.new("L", images.original.image.size, 0)  # type: ignore[attr-defined]
    draw = ImageDraw.Draw(keep)
    for x0, y0, x1, y1 in _interiors(bands):
        draw.rectangle((x0, y0, x1 - 1, y1 - 1), fill=255)
    from PIL import ImageChops

    inside = ImageChops.multiply(images.colour_mask, keep)  # type: ignore[arg-type]
    outside = ImageChops.subtract(images.colour_mask, inside)  # type: ignore[arg-type]
    white = Image.new("L", keep.size, 255)
    image = Image.composite(white, images.original.image, outside)  # type: ignore[arg-type]
    colour_cells: set[oc.Cell] = set()
    for band in bands:
        for cell in band.cells:
            crop = inside.crop(cell.box)
            if sum(crop.histogram()[255:]) >= COLOUR_INK_MIN_PIXELS:
                colour_cells.add(cell)
    return replace(images.original, image=image), colour_cells


TARGET_TEXT_PX = 20  # working images are enlarged until table text is about this high (pixels)
MAX_ENLARGE = 4
DEFAULT_GAP_FACTOR = Decimal("0.9")  # same as oc.split_cell's default


def scale_raster(raster: oc.Raster, k: int) -> oc.Raster:
    """The raster enlarged ``k`` times (Lanczos); its point mapping stays exact, so evidence
    boxes computed on it still refer to the same place on the page."""
    if k <= 1:
        return raster
    from PIL import Image

    image = raster.image.resize((raster.image.size[0] * k, raster.image.size[1] * k),  # type: ignore[attr-defined]
                                resample=Image.Resampling.LANCZOS)
    return replace(raster, image=image, dpi=raster.dpi * k, x_scale=raster.x_scale / k, y_scale=raster.y_scale / k)


def scale_bands(bands: list[oc.Band], k: int) -> list[oc.Band]:
    if k <= 1:
        return bands
    out = []
    for b in bands:
        cells = tuple(oc.Cell(c.band, c.col, (c.box[0] * k + 1, c.box[1] * k + 1, c.box[2] * k - 1, c.box[3] * k - 1))
                      for c in b.cells)
        out.append(oc.Band(b.index, b.top * k, b.bottom * k, b.x0 * k, b.x1 * k, cells, tuple(x * k for x in b.xs)))
    return out


def enlargement(raster: oc.Raster, bands: list[oc.Band]) -> int:
    h = text_height(raster, bands)
    if h is None or h >= TARGET_TEXT_PX:
        return 1
    return min(MAX_ENLARGE, -(-TARGET_TEXT_PX // h))


@dataclass(frozen=True)
class Mark:
    """A small lower-case glyph printed after a value in the same cell (e.g. "x")."""

    box: tuple[int, int, int, int]
    text: str | None  # as the general reading of the cell shows it; None = not legible


def trailing_mark(raster: oc.Raster, box: tuple[int, int, int, int]) -> tuple[tuple[int, int, int, int], Mark] | None:
    """Split off a lower-case mark printed after a value: a separate last glyph column that is
    clearly lower than the value's glyphs and sits on the same baseline. None if there is none."""
    crop = oc.clean_crop(raster, box)
    if crop is None:
        return None
    runs, _top, _bottom = oc.ink_columns(raster, box)
    if len(runs) < 2:
        return None
    w, h = crop.size  # type: ignore[attr-defined]
    data = crop.tobytes()  # type: ignore[attr-defined]

    def rows(a: int, b: int) -> tuple[int, int] | None:
        ys = [y for y in range(h) if any(data[y * w + x] < 150 for x in range(a, b + 1))]
        return (ys[0], ys[-1]) if ys else None

    (a, b), prev_end = runs[-1], runs[-2][1]
    mark = rows(a, b)
    value = rows(runs[0][0], prev_end)
    if mark is None or value is None:
        return None
    hv = value[1] - value[0] + 1
    hm = mark[1] - mark[0] + 1
    if a - prev_end < hv // 2 or hm * 10 > hv * 8 or abs(mark[1] - value[1]) > max(1, hv // 6) \
            or mark[0] < value[0] + hv // 5:
        return None
    pad = max(2, hv // 4)
    x0 = box[0]
    value_box = (x0, box[1], min(box[2], x0 + prev_end + pad + 1), box[3])
    return value_box, Mark((x0 + a - 1, box[1], min(box[2], x0 + b + 2), box[3]), None)


def plus_minus_prefix(raster: oc.Raster, box: tuple[int, int, int, int]) -> tuple[int, int, int, int] | None:
    """The box of the number after a leading "±" glyph, or None if the group does not start
    with one.

    Shape test on the first ink column run, row by row: a vertical stem, a solid cross bar
    reaching well to BOTH sides of that stem, the stem again in the same place, then a solid
    bar at the bottom. A plus alone has no bottom bar; "1" has its flag on one side only;
    "2", "4" and "7" have no centred stem above a solid bar."""
    crop = oc.clean_crop(raster, box)
    if crop is None:
        return None
    runs, _t, _b = oc.ink_columns(raster, box)
    if len(runs) < 2:
        return None
    a, b = runs[0]
    w = b - a + 1
    width, height = crop.size  # type: ignore[attr-defined]
    data = crop.tobytes()  # type: ignore[attr-defined]
    rows: list[tuple[int, int, int]] = []  # (ink count, x0, x1) of the longest ink run, glyph-relative
    for y in range(height):
        best = (0, 0, -1)
        start = None
        for x in range(a, b + 2):
            ink = x <= b and data[y * width + x] < 150
            if ink and start is None:
                start = x
            elif not ink and start is not None:
                if x - start > best[0]:
                    best = (x - start, start - a, x - 1 - a)
                start = None
        if best[0]:
            rows.append(best)
    while len(rows) > 8 and rows[-1][0] * 100 < w * 75 and max(r[0] for r in rows[-3:]) * 100 >= w * 75:
        rows.pop()  # one or two edge rows of the bottom bar, softened by resampling
    if len(rows) < 8:
        return None

    def kind(r: tuple[int, int, int]) -> str:
        return "W" if r[0] * 100 >= w * 75 else ("N" if r[0] * 100 <= w * 45 else "M")

    parts: list[tuple[str, list[tuple[int, int, int]]]] = []
    for r in rows:
        k = kind(r)
        if k == "M":
            continue
        if parts and parts[-1][0] == k:
            parts[-1][1].append(r)
        else:
            parts.append((k, [r]))
    if [k for k, _ in parts] != ["N", "W", "N", "W"] or kind(rows[-1]) != "W":
        return None
    top, bar, lower = parts[0][1], parts[1][1], parts[2][1]
    centre = sorted(r[1] + r[2] for r in top)[len(top) // 2]  # twice the stem centre
    if any(abs(r[1] + r[2] - centre) * 100 > w * 30 for r in lower):
        return None  # the stem below the bar is not the stem above it
    if any(r[1] * 2 > centre - w // 2 or (w - 1 - r[2]) * 2 > (2 * (w - 1) - centre) - w // 2 for r in bar):
        return None  # the cross bar does not reach well to both sides of the stem
    gap = runs[1][0] - b
    return (box[0] + b + max(1, gap // 2), box[1], box[2], box[3])


# -- glyph skeleton for fixed-pitch (monospaced) print ------------------------------------
# In a monospaced font every character, the decimal point included, takes the same advance.
# The glyph count of a group then follows from where its ink sits, not from how wide each
# piece is: the frozen width-based skeleton miscounts narrow "1"s and wide digit pairs there.
# A template states that its values are printed monospaced; the pitch is measured on the page.
SMALL_GLYPH_PCT = 35  # a piece at most this % of the text height is a point or a minus
MAX_SLOT_ERROR_PCT = 30  # a piece more than this % of the pitch off its character slot: no skeleton


def _pieces(raster: oc.Raster, box: tuple[int, int, int, int]) -> tuple[list[tuple[int, int, int, int]], int, int]:
    """Ink pieces (x0, y0, x1, y1) of a group, merged where they overlap in x; ink top, bottom."""
    crop = oc.clean_crop(raster, box)
    if crop is None:
        return [], 0, 0
    comps = sorted(c for c in oc._components(crop, 170) if c[4] >= 4)  # noqa: SLF001 - shared pure helper
    merged: list[list[int]] = []
    for x0, y0, x1, y1, _n in comps:
        if merged and x0 <= merged[-1][2]:
            m = merged[-1]
            m[1], m[2], m[3] = min(m[1], y0), max(m[2], x1), max(m[3], y1)
        else:
            merged.append([x0, y0, x1, y1])
    if not merged:
        return [], 0, 0
    return [(a, b, c, d) for a, b, c, d in merged], min(m[1] for m in merged), max(m[3] for m in merged)


PITCH_MIN_PCT = 60  # character advance of monospaced print, % of the digit height (searched range)
PITCH_MAX_PCT = 120
PITCH_STEP = Decimal("0.1")


def _centres(pieces: list[tuple[int, int, int, int]], height: int, pitch: Decimal) -> list[tuple[Decimal, str]]:
    """Glyph centres (x) and classes of a group's pieces; a wide piece of touching glyphs gives
    one centre per character advance it spans."""
    out: list[tuple[Decimal, str]] = []
    for x0, y0, x1, y1 in pieces:
        width = Decimal(x1 - x0 + 1)
        if (y1 - y0 + 1) * 100 <= height * SMALL_GLYPH_PCT:
            out.append((Decimal(x0 + x1) / 2, "small"))
            continue
        n = int((width / pitch).to_integral_value()) or 1
        out += [(Decimal(x0) + width * (2 * i + 1) / (2 * n), oc.GLYPH) for i in range(n)]
    return out


def _phase_fit(centres: list[Decimal], pitch: Decimal) -> tuple[Decimal, list[Decimal]]:
    """(phase, offsets in advances) of glyph centres on a comb of the given pitch: the phase is
    the circular mean of the fractional positions, so no single glyph's shape anchors it."""
    import math

    angles = [float((c / pitch) % 1) * 2 * math.pi for c in centres]
    phase = Decimal(math.atan2(sum(math.sin(a) for a in angles), sum(math.cos(a) for a in angles))
                    / (2 * math.pi)) % 1
    return phase, [(c / pitch) - phase for c in centres]


def measure_pitch(raster: oc.Raster, boxes: list[tuple[int, int, int, int]]) -> Decimal | None:
    """Character advance of monospaced print, measured on the page: the pitch (searched in a
    range around the digit height) on whose comb the glyph centres of the groups of usual text
    size sit best. Ties go to the larger pitch (half a pitch fits every comb as well)."""
    measured = [_pieces(raster, box) for box in boxes]
    heights = sorted(b - t + 1 for pieces, t, b in measured if pieces)
    if not heights:
        return None
    usual = heights[len(heights) // 2]  # text in another size (e.g. a smaller header) has another pitch
    groups = [(pieces, b - t + 1) for pieces, t, b in measured
              if len(pieces) >= 3 and abs(b - t + 1 - usual) * 100 <= usual * 15
              and all(x1 - x0 + 1 <= usual for x0, _y0, x1, _y1 in pieces)]
    if len(groups) < 3:
        return None
    best: tuple[Decimal, Decimal] | None = None
    pitch = Decimal(usual * PITCH_MAX_PCT) / 100
    low = Decimal(usual * PITCH_MIN_PCT) / 100
    while pitch >= low:
        errors = []
        for pieces, height in groups:
            _phase, offsets = _phase_fit([c for c, _k in _centres(pieces, height, pitch)], pitch)
            errors += [abs(o - o.to_integral_value()) for o in offsets]
        score = sum(errors, Decimal(0)) / len(errors)
        if best is None or score < best[0] - Decimal("0.005"):
            best = (score, pitch)
        pitch -= PITCH_STEP
    if best is None or best[0] * 100 > MAX_SLOT_ERROR_PCT / 2:
        return None  # no comb fits: the print is not monospaced as the template says
    return best[1]


def mono_skeleton(raster: oc.Raster, box: tuple[int, int, int, int], pitch: Decimal) -> str:
    """Skeleton ("#" digit, "." point, "-" minus) of a group printed at a fixed ``pitch``.
    Empty (unreadable) when a glyph is off its character slot, two glyphs share a slot or a
    slot inside the group is empty."""
    pieces, top, bottom = _pieces(raster, box)
    if not pieces:
        return ""
    height = bottom - top + 1
    glyphs = []
    spans = [p for p in pieces for _ in range(_count(p, height, pitch))]  # one piece per centre
    for (centre, cls), (x0, y0, x1, y1) in zip(_centres(pieces, height, pitch), spans, strict=True):
        if cls == "small":
            centre_y = Decimal(y0 + y1) / 2 - top
            if centre_y * 3 >= height * 2:
                cls = oc.DOT
            elif height <= centre_y * 4 <= height * 3:
                cls = oc.MINUS
            else:
                return ""
        glyphs.append((centre, cls))
    _phase, offsets = _phase_fit([c for c, _k in glyphs], pitch)
    slots: dict[int, str] = {}
    for offset, (_c, cls) in zip(offsets, glyphs, strict=True):
        slot = int(offset.to_integral_value())
        if abs(offset - slot) * 100 > MAX_SLOT_ERROR_PCT or slot in slots:
            return ""
        slots[slot] = cls
    first = min(slots)
    if sorted(slots) != list(range(first, first + len(slots))):
        return ""
    return "".join(slots[i] for i in range(first, first + len(slots)))


def _count(piece: tuple[int, int, int, int], height: int, pitch: Decimal) -> int:
    x0, y0, x1, y1 = piece
    if (y1 - y0 + 1) * 100 <= height * SMALL_GLYPH_PCT:
        return 1
    return int((Decimal(x1 - x0 + 1) / pitch).to_integral_value()) or 1


def read_grid(images: PageImages, bands: list[oc.Band], engine: object, *, languages: str,
              cancel: Callable[[], bool] | None = None, gap_factor: Decimal = DEFAULT_GAP_FACTOR,
              marks: tuple[str, ...] = (), monospaced: bool = False) -> PageGrid:
    """Read every cell (general reading) and every text group (independent numeric readings).

    Small print is read from an enlarged working image (evidence boxes are mapped back to the
    page). ``marks``: lower-case marks the template knows may follow a value (e.g. "x"); a mark
    is split off only when the cell's general reading shows it at the end."""
    working, colour_cells = working_raster(images, bands)
    working = oc.erase_rulings(working, bands)
    k = enlargement(working, bands)
    working = scale_raster(working, k)
    bands = scale_bands(bands, k)
    cells = [c for b in bands for c in b.cells]
    coloured = {(c.band, c.col) for c in colour_cells}
    grid = PageGrid(images, working, bands, colour_cells={c for c in cells if (c.band, c.col) in coloured})
    grid.scale = k
    grid.general = oc.read_cells(engine, working, cells, languages=languages, cancel=cancel)  # type: ignore[arg-type]
    split = {cell: oc.split_cell(working, cell, gap_factor=gap_factor) for cell in cells}
    ref = oc.median_width([w for bs in split.values() for box in bs for w in oc.glyph_widths(working, box)])
    grid.ref_width = ref
    cuts = [px for bs in split.values() for box in bs for px in oc.separate_touching(working, box, ref_width=ref)]
    working = oc.whiten(working, cuts)
    grid.working = working
    pitch = measure_pitch(working, [b for bs in split.values() for b in bs]) if monospaced else None
    grid.pitch = pitch
    entries: list[tuple[oc.Cell, tuple[int, int, int, int], str, str | None, Mark | None, bool]] = []
    for cell in cells:
        general = grid.text(cell).split()
        for box in split[cell]:
            mark = None
            if marks and general and general[-1].casefold() in marks:
                found = trailing_mark(working, box)
                if found is not None:
                    box, mark = found[0], Mark(found[1].box, general[-1].casefold())
            rest = plus_minus_prefix(working, box)
            pm = rest is not None
            box = rest or box
            if monospaced:
                # No pitch measured: no skeleton, so nothing in the group is accepted (fail closed).
                skeleton = mono_skeleton(working, box, pitch) if pitch else ""
                number = None
                if not skeleton and oc.glyph_skeleton(working, box, ref_width=ref):
                    skeleton = "?"  # ink is there, but its glyphs could not be placed: kept, unreadable
            else:
                skeleton = oc.glyph_skeleton(working, box, ref_width=ref)
                number = oc.single_number_skeleton(working, box, ref_width=ref)
            if skeleton:
                entries.append((cell, box, skeleton, number, mark, pm))
    pseudo = [oc.Cell(cell.band, cell.col * 100 + i, box) for i, (cell, box, *_rest) in enumerate(entries)]
    reads = [oc.read_cells(engine, working, pseudo, languages="eng", whitelist=VALUE_WHITELIST,  # type: ignore[arg-type]
                           variant=v, cancel=cancel) for v in oc.VARIANTS]
    short = [p for p, e in zip(pseudo, entries, strict=True) if e[2].count(oc.GLYPH) <= SHORT_GLYPHS]
    extra = [oc.read_cells(engine, working, short, languages="eng", whitelist=VALUE_WHITELIST,  # type: ignore[arg-type]
                           variant=v, cancel=cancel, psm=8) for v in oc.VARIANTS[:2]]
    for p, (cell, box, skeleton, number, mark, pm) in zip(pseudo, entries, strict=True):
        votes = tuple(r[p] for r in reads) + tuple(r[p] for r in extra if p in r)
        top, bottom = _ink_extent(working, box)
        grid.groups.setdefault(cell, []).append(Group(box, skeleton, number, votes, top, bottom, mark, pm))
    return grid


def _ink_extent(raster: oc.Raster, box: tuple[int, int, int, int]) -> tuple[int, int]:
    _runs, top, bottom = oc.ink_columns(raster, box)
    return box[1] + top, box[1] + bottom


# -- measurements of the printed text -------------------------------------------------
def text_height(raster: oc.Raster, bands: list[oc.Band]) -> int | None:
    """Median ink height (pixels) of the text groups inside the table cells; None if none."""
    heights = []
    for band in bands:
        for cell in band.cells:
            for box in oc.split_cell(raster, cell):
                top, bottom = _ink_extent(raster, box)
                if bottom >= top:
                    heights.append(bottom - top + 1)
    if not heights:
        return None
    heights.sort()
    return heights[len(heights) // 2]
