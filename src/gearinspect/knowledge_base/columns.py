"""Reading order of a page printed in two columns.

Lines are cut at the empty strip between the columns, so text of the two columns is never mixed. The page
is read band by band: a line across the whole width (title, wide table, caption) ends a band; inside a band
the left column is read before the right one. A page without a clear strip is read as one column.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .chunker import PageLine, PageTable

MIN_ROWS = 6  # rows of text on each side of the strip
MIN_GAP = 7.0  # pt between the columns
MAX_CROSSING = 0.35  # of the rows may run across the strip (titles, wide figures)
MIN_FILL = 0.55  # a column's full lines take this much of its text area
MIN_COLUMN = 0.2  # and this much of the page: a list of names and values is no pair of columns


def _spans(row: Any) -> list[tuple[float, float]]:
    return sorted((float(w.x0), float(w.x1)) for w in row.words)


def gutter(rows: Sequence[Any], width: float) -> float | None:
    """The x position between two text columns, or None."""
    if width <= 0 or len(rows) < MIN_ROWS:
        return None
    spans = [_spans(r) for r in rows]
    start, end = min(s[0][0] for s in spans), max(w[1] for s in spans for w in s)
    best: tuple[float, float] | None = None
    x = 0.38 * width
    while x <= 0.62 * width:
        left = right = crossing = both = 0
        fill_left: list[float] = []
        fill_right: list[float] = []
        for words in spans:
            a = [w for w in words if w[1] <= x - MIN_GAP / 2]
            b = [w for w in words if w[0] >= x + MIN_GAP / 2]
            if len(a) + len(b) < len(words):
                crossing += 1
                continue
            left += bool(a)
            right += bool(b)
            both += bool(a) and bool(b)
            if a:
                fill_left.append(a[-1][1] - a[0][0])
            if b:
                fill_right.append(b[-1][1] - b[0][0])
        if left >= MIN_ROWS and right >= MIN_ROWS and both >= MIN_ROWS // 2 \
                and crossing <= MAX_CROSSING * len(spans):
            a_width, b_width = _upper(fill_left), _upper(fill_right)
            fill = min(a_width / (x - start), b_width / (end - x))
            if fill >= MIN_FILL and min(a_width, b_width) >= MIN_COLUMN * width and (best is None or crossing < best[0]):
                best = (crossing, x)
        x += 2.0
    return best[1] if best else None


def _upper(values: list[float]) -> float:
    """The length most full lines reach (upper quartile)."""
    ordered = sorted(values)
    return ordered[(3 * len(ordered)) // 4] if ordered else 0.0


def _line(words: Sequence[Any], block: int) -> PageLine:
    ordered = sorted(words, key=lambda w: w.x0)
    return PageLine(" ".join(w.text for w in ordered), float(min(w.top for w in ordered)),
                    float(max(w.bottom for w in ordered)), float(ordered[0].x0),
                    float(max(w.x1 for w in ordered)), block)


def ordered_lines(rows: Sequence[Any], width: float, tables: Sequence[PageTable] = ()) -> list[PageLine]:
    """The page's lines with the block each belongs to (blocks are read in order)."""
    rows = [r for r in rows if r.words]

    def in_table(row: Any) -> bool:
        mid = float(sum(w.top + w.bottom for w in row.words)) / (2 * len(row.words))
        x0, x1 = float(min(w.x0 for w in row.words)), float(max(w.x1 for w in row.words))
        return any(t.bbox[1] <= mid <= t.bbox[3] and x1 > t.bbox[0] and x0 < t.bbox[2]
                   and t.bbox[2] - t.bbox[0] > 0.6 * width for t in tables)

    split = gutter([r for r in rows if not in_table(r)], width)
    if split is None:
        return [_line(r.words, 0) for r in rows]
    out: list[PageLine] = []
    band = 0
    open_band = False
    for row in rows:
        left = [w for w in row.words if float(w.x1) <= split]
        right = [w for w in row.words if float(w.x0) >= split]
        if in_table(row) or len(left) + len(right) < len(row.words):
            if open_band:
                band, open_band = band + 3, False
            out.append(_line(row.words, band))
            continue
        if not open_band:
            band, open_band = band + 3, True
        if left:
            out.append(_line(left, band + 1))
        if right:
            out.append(_line(right, band + 2))
    return out
