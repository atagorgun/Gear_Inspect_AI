"""Template-driven reader for ruled measurement tables (Task 04F, CANDIDATE).

A report template is a JSON file in ``parsers/data/templates`` that names, in the words of the
shared vocabulary (:mod:`gearinspect.parsers.report_terms`):

* how the page is recognised (title and other printed words);
* the column grid of the value rows (label, value columns per flank, limit column ...);
* the header words above the value columns and the unit printed there;
* the tables (one per section, e.g. profile and lead) and their rows, by the role of the
  printed symbol (mean slope, slope, total, form) and the kind of limit printed for the row;
* the cell layout of mean rows, how many limit values a limit cell holds and when they apply;
* printed items that are NOT evaluated (their meaning is not documented).

One engine reads every template, so a new layout of the same kind is a new JSON file, not new
code. The frozen readers (``docs/KLN_READER_FREEZE.md``) are not touched; only their pure helper
functions are called.

Fail closed: a value is used only when its independent readings agree (``ocr.cells.consensus``);
anything else is kept WITHOUT a value (UNREADABLE / CONFLICT) so that a person can enter it while
seeing the cell. Limits are used only when the printed form matches the template; nothing is
filled in from neighbouring cells, symmetry or other teeth.
"""

from __future__ import annotations

import re

import json
from collections.abc import Callable
from dataclasses import replace, dataclass, field
from decimal import Decimal
from functools import cache
from importlib import resources
from uuid import UUID

from gearinspect.domain.enums import DeviceVerdict, Flank, LimitType, ObservationScope, VerificationState
from gearinspect.domain.models import BBox, Bound, CoverageSpec, Evidence, Observation, ReportInfo
from gearinspect.domain.parameters import BY_ID
from gearinspect.domain.quantities import Quantity
from gearinspect.ocr import cells as oc

from . import report_terms as rt
from . import table_grid as tg
from .base import Extraction, ProbeResult, SourceContext, UnsupportedCode, UnsupportedDocument, VendorAdapter
from .klingelnberg import identify_rows, parse_tolerance, to_decimal  # pure helpers of the frozen reader
from .pdf_text import PageText, PdfText
from .read_outcomes import ReadCode, ReadFailure

METHOD = "OCR_CELL"  # starts with "OCR": the OCR trust policy applies
PARSER_VERSION = "04f1.0-candidate"
TEMPLATE_DIR = "templates"
EDGE_TOLERANCE = 4  # pixels (page image) between a ruling and the template grid
TOOTH_DIGITS = "0123456789"


# -- templates -------------------------------------------------------------------------
@dataclass(frozen=True)
class RowSpec:
    role: str
    layout: str  # "MEAN" or "TEETH"
    limit: str | None = None  # "TWO_SIDED" or "UPPER" (TEETH rows)


@dataclass(frozen=True)
class TableSpec:
    section: str
    header_row: bool
    rows: tuple[RowSpec, ...]


@dataclass(frozen=True)
class Template:
    id: str
    vendor: str
    language: str
    status: str
    title: str
    require: tuple[tuple[str, str], ...]
    min_require: int
    gap_factor: Decimal
    marks: tuple[str, ...]
    ocr_languages: str  # Tesseract language data for this template's report language
    monospaced: bool  # values printed in a fixed-pitch font (glyph skeleton from the pitch)
    columns: tuple[str, ...]
    header_terms: tuple[tuple[str, str, int, int], ...]
    header_unit: str
    mean_row: dict[str, tuple[int, int]]
    limit_values: int
    limit_apply: str
    tooth_caption: str
    tables: tuple[TableSpec, ...]
    not_evaluated: dict[str, str] = field(default_factory=dict)

    @property
    def terms(self) -> rt.Terms:
        return rt.terms(self.vendor, self.language)

    def tooth_columns(self) -> list[tuple[int, Flank]]:
        return [(i, Flank.LEFT if c == "L_TOOTH" else Flank.RIGHT)
                for i, c in enumerate(self.columns) if c in ("L_TOOTH", "R_TOOTH")]

    def expected_values(self) -> int:
        """Value cells the template expects (measured values only; limits are not counted)."""
        teeth = len(self.tooth_columns())
        means = sum(1 for k in self.mean_row if k.endswith("_MEAN"))
        return sum(teeth if r.layout == "TEETH" else means for t in self.tables for r in t.rows)


def _span(value: list[int]) -> tuple[int, int]:
    a, b = value
    if a > b:
        raise ValueError("column span must be ascending")
    return int(a), int(b)


def parse_template(data: dict) -> Template:  # type: ignore[type-arg]
    """Validate and build a template; ValueError on anything unknown (never partially loaded)."""
    if data.get("schema") != 1:
        raise ValueError("unsupported template schema")
    vocab = rt.terms(data["vendor"], data["language"])
    roles = rt.symbol_roles()
    page = data["page"]
    vocab.forms("title", page["title"])
    require = tuple((f, c) for f, c in page["require"])
    for f, c in require:
        vocab.forms(f, c)
    columns = tuple(data["columns"])
    if not columns or columns[0] != "LABEL":
        raise ValueError("the first column must be LABEL")
    allowed = {"LABEL", "L_EXTRA", "L_TOOTH", "LIMITS", "R_TOOTH", "R_EXTRA"}
    if set(columns) - allowed:
        raise ValueError(f"unknown column roles: {sorted(set(columns) - allowed)}")
    header_terms = []
    for f, c, span in data["header"]["terms"]:
        vocab.forms(f, c)
        a, b = _span(span)
        if not 0 < a <= b < len(columns):
            raise ValueError("header span outside the columns")
        header_terms.append((f, c, a, b))
    mean_row = {k: _span(v) for k, v in data["mean_row"].items()}
    if set(mean_row) - {"L_MEAN", "L_AUX", "LIMITS", "R_MEAN", "R_AUX"}:
        raise ValueError("unknown mean-row cell")
    tables = []
    for t in data["tables"]:
        vocab.forms("section", t["section"])
        rows = []
        for r in t["rows"]:
            if r["role"] not in roles or t["section"] not in roles[r["role"]].parameters:
                raise ValueError(f"no parameter for {r['role']} in {t['section']}")
            if r["layout"] not in ("MEAN", "TEETH"):
                raise ValueError("row layout must be MEAN or TEETH")
            if r["layout"] == "TEETH" and r.get("limit") not in ("TWO_SIDED", "UPPER"):
                raise ValueError("TEETH rows need limit TWO_SIDED or UPPER")
            if roles[r["role"]].parameters[t["section"]] not in BY_ID:
                raise ValueError("parameter not in the catalogue")
            rows.append(RowSpec(r["role"], r["layout"], r.get("limit")))
        tables.append(TableSpec(t["section"], bool(t["header_row"]), tuple(rows)))
    if data["limits"]["apply"] != "ONLY_WHEN_EQUAL":
        raise ValueError("only ONLY_WHEN_EQUAL limits are supported")
    vocab.forms("caption", data["tooth_labels"]["caption"])
    ocr_languages = data["reading"]["ocr_languages"]
    if not isinstance(ocr_languages, str) or not re.fullmatch(r"[a-z]{3}(\+[a-z]{3})*", ocr_languages):
        raise ValueError("reading.ocr_languages must be Tesseract codes such as 'eng' or 'eng+deu'")
    unit = data["header"]["unit"]
    if unit not in ("um", "mm"):
        raise ValueError("header unit must be um or mm")
    return Template(
        id=data["id"], vendor=data["vendor"], language=data["language"], status=data["status"],
        title=page["title"], require=require, min_require=int(page.get("min_require", len(require))),
        gap_factor=Decimal(str(data["reading"]["gap_factor"])), marks=tuple(m.casefold() for m in data["reading"]["marks"]),
        ocr_languages=ocr_languages, monospaced=_flag(data["reading"], "monospaced"),
        columns=columns, header_terms=tuple(header_terms), header_unit=unit, mean_row=mean_row,
        limit_values=int(data["limits"]["values"]), limit_apply=data["limits"]["apply"],
        tooth_caption=data["tooth_labels"]["caption"], tables=tuple(tables),
        not_evaluated=dict(data.get("not_evaluated", {})))


def _flag(section: dict[str, object], key: str) -> bool:
    value = section.get(key, False)
    if not isinstance(value, bool):
        raise ValueError(f"{key} must be true or false")
    return value


@cache
def templates() -> tuple[Template, ...]:
    folder = resources.files("gearinspect.parsers").joinpath("data", TEMPLATE_DIR)
    out = []
    for entry in sorted(folder.iterdir(), key=lambda e: e.name):
        if entry.name.endswith(".json"):
            out.append(parse_template(json.loads(entry.read_text(encoding="utf-8"))))
    return tuple(out)


def templates_of(vendor: str) -> tuple[Template, ...]:
    return tuple(t for t in templates() if t.vendor == vendor)


# -- page recognition -------------------------------------------------------------------
def page_words_text(page: PageText) -> str:
    return " ".join(w.text for w in page.words)


def recognise(template: Template, page: PageText) -> tuple[bool, str]:
    """(recognised, reason code). The title alone is not enough: other printed words are
    required too, searched in the page text without the title."""
    vocab = template.terms
    text = page_words_text(page)
    if not vocab.found_in("title", template.title, text):
        return False, "TITLE_NOT_FOUND"
    rest = rt.fold(text)
    for form in vocab.forms("title", template.title):
        rest = rest.replace(rt.fold(form), " ")
    found = sum(1 for f, c in template.require if any(rt.fold(x) in rest for x in vocab.forms(f, c)))
    if found < template.min_require:
        return False, f"PAGE_WORDS_MISSING:{found}/{len(template.require)}"
    return True, "RECOGNISED"


# -- reading ---------------------------------------------------------------------------
@dataclass
class Outcome:
    observations: list[Observation] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    tables_read: int = 0


def _close(a: int, b: int) -> bool:
    return abs(a - b) <= EDGE_TOLERANCE


def reference_grid(bands: list[oc.Band], ncols: int) -> tuple[int, ...] | None:
    """The column rulings shared by the full value rows (rows with exactly ``ncols`` cells)."""
    full = [b.xs for b in bands if len(b.cells) == ncols and len(b.xs) == ncols + 1]
    if not full:
        return None
    counts: dict[tuple[int, ...], int] = {}
    for xs in full:
        key = next((k for k in counts if all(_close(a, b) for a, b in zip(k, xs, strict=True))), xs)
        counts[key] = counts.get(key, 0) + 1
    best = max(counts.items(), key=lambda kv: kv[1])
    return best[0]


def table_blocks(bands: list[oc.Band], grid: tuple[int, ...]) -> list[list[oc.Band]]:
    """Runs of touching bands that span the grid's outer rulings and hold at least one full row."""
    def spans(b: oc.Band) -> bool:
        return _close(b.xs[0], grid[0]) and _close(b.xs[-1], grid[-1])

    def full(b: oc.Band) -> bool:
        return len(b.xs) == len(grid) and all(_close(a, c) for a, c in zip(b.xs, grid, strict=True))

    blocks: list[list[oc.Band]] = []
    for band in sorted(bands, key=lambda b: b.top):
        attached = blocks and abs(band.top - blocks[-1][-1].bottom) <= 2 and (spans(band) or _close(band.xs[0], grid[0]))
        if attached:
            blocks[-1].append(band)
        elif _close(band.xs[0], grid[0]):
            blocks.append([band])
    out = []
    for block in blocks:
        if not any(full(x) for x in block):
            continue
        heights = sorted(b.bottom - b.top for b in block if full(b))
        row = heights[len(heights) // 2]
        # bands of another height at the start (e.g. the strip between a chart frame and the
        # table) are not table rows
        while block and abs((block[0].bottom - block[0].top) - row) * 10 > row * 4:
            block = block[1:]
        out.append(block)
    return out


def _assign_sections(template: Template, page: PageText, raster: oc.Raster,
                     blocks: list[list[oc.Band]]) -> tuple[dict[str, list[oc.Band]], list[str]]:
    """Blocks to the template's tables, in page order (the template states the order). The
    printed section caption above a block confirms it where the page OCR found the word;
    otherwise the assignment rests on the order and on each table's structure (a table with a
    header row must start with a header row; a table without one must not), checked when read."""
    vocab = template.terms
    out: dict[str, list[oc.Band]] = {}
    notes: list[str] = []
    if len(blocks) != len(template.tables):
        return out, notes
    previous_bottom = Decimal(0)
    for spec, block in zip(template.tables, blocks, strict=True):
        top_pt = raster.to_points((0, block[0].top, 1, block[0].top + 1))[1]
        captions = [w for w in page.words if previous_bottom <= w.top < top_pt
                    and any(rt.fold(w.text) == rt.fold(f) for f in vocab.forms("section", spec.section))]
        notes.append(f"SECTION_{'CAPTION_CONFIRMED' if captions else 'BY_ORDER'}:{spec.section}")
        out[spec.section] = block
        previous_bottom = raster.to_points((0, block[-1].bottom, 1, block[-1].bottom + 1))[1]
    return out, notes


class Reader:
    """Reads one recognised page with one template."""

    def __init__(self, template: Template, source: SourceContext, page_index: int, page: PageText,
                 document_id: UUID, out: Outcome) -> None:
        self.t = template
        self.source = source
        self.index = page_index
        self.page = page
        self.document_id = document_id
        self.out = out
        self.p = page_index + 1

    def warn(self, code: str) -> None:
        self.out.warnings.append(f"TPL_{code}:p{self.p}")

    def note(self, code: str) -> None:
        self.out.notes.append(f"TPL_{code}:p{self.p}")

    def read(self) -> None:
        images = tg.page_images(self.source.data, self.index)
        if images.has_colour:
            self.note(f"COLOUR_REMOVED_FOR_GRID:{images.colour_pixels}")
        bands = tg.table_bands(images.structure())
        grid_xs = reference_grid(bands, len(self.t.columns))
        if grid_xs is None:
            self.warn("TABLE_GRID_NOT_FOUND")
            return
        blocks = table_blocks(bands, grid_xs)
        sections, notes = _assign_sections(self.t, self.page, images.original, blocks)
        for n in notes:
            self.note(n)
        if not sections:
            self.warn(f"TABLES_NOT_MATCHED:{len(blocks)}/{len(self.t.tables)}")
            return
        wanted = [b for block in sections.values() for b in block]
        grid = tg.read_grid(images, wanted, self.source.engine, languages=self.t.ocr_languages,
                            cancel=self.source.cancel, gap_factor=self.t.gap_factor, marks=self.t.marks,
                            monospaced=self.t.monospaced)
        k = grid.scale
        xs = tuple(x * k for x in grid_xs)
        by_index = {b.index: b for b in grid.bands}
        header_unit: str | None = None
        header_ok = False
        for spec in self.t.tables:
            block = sections.get(spec.section)
            if block is None:
                self.warn(f"TABLE_NOT_FOUND:{spec.section}")
                continue
            rows = [by_index[b.index] for b in block]
            top = rows[0]  # tooth numbers are printed above the table, header row included
            looks_like_header = len(rows[0].cells) * 2 < len(self.t.columns)
            if looks_like_header != spec.header_row:  # order and structure disagree: not guessed
                self.warn(f"TABLE_STRUCTURE_MISMATCH:{spec.section}")
                continue
            if spec.header_row:
                header, rows = rows[0], rows[1:]
                header_ok, header_unit = self._header(grid, header, xs)
                if not header_ok:
                    self.warn(f"HEADER_NOT_CONFIRMED:{spec.section}")
                    continue
            elif not header_ok:
                self.warn(f"HEADER_NOT_CONFIRMED:{spec.section}")
                continue
            self._table(grid, spec, rows, xs, header_unit, top)

    # -- header ------------------------------------------------------------------------
    def _header(self, grid: tg.PageGrid, band: oc.Band, xs: tuple[int, ...]) -> tuple[bool, str | None]:
        """The header words must stand over their columns, left to right (page OCR words), or
        - if the page OCR missed them - all appear in order in the reading of the header row."""
        vocab = self.t.terms
        cell = oc.Cell(band.index, 9000, (xs[1] + 2, band.top + 1, xs[-1] - 2, band.bottom))
        reading = oc.read_cells(self.source.engine, grid.working, [cell], languages=self.t.ocr_languages,  # type: ignore[arg-type]
                                cancel=self.source.cancel)[cell].text
        text = " ".join([reading] + [grid.text(c) for c in band.cells])
        unit = rt.unit_in_header(text)
        y0, y1 = grid.bbox_points((0, band.top, 1, band.bottom))[1::2]
        words = [w for w in self.page.words if y0 - 2 <= (w.top + w.bottom) / 2 <= y1 + 2]
        positioned = True
        for f, c, a, b in self.t.header_terms:
            lo = grid.bbox_points((xs[a], 0, xs[a] + 1, 1))[0]
            hi = grid.bbox_points((xs[b + 1], 0, xs[b + 1] + 1, 1))[0]
            if not any(lo <= (w.x0 + w.x1) / 2 <= hi and vocab.found_in(f, c, w.text) for w in words):
                positioned = False
        if positioned:
            self.note("HEADER_CONFIRMED_BY_POSITION")
        else:
            # the header row read as one strip, or cell by cell (left to right)
            cells = " ".join(grid.text(c) for c in sorted(band.cells, key=lambda c: c.box[0]))
            if not any(self._in_order(rt.fold(r)) for r in (reading, cells)):
                return False, unit
            self.note("HEADER_CONFIRMED_BY_ORDER")
        if unit != self.t.header_unit:
            self.warn(f"UNIT_NOT_CONFIRMED:{unit or 'none'}")
            return True, None
        return True, unit

    def _in_order(self, folded: str) -> bool:
        pos = 0
        for f, c, _a, _b in self.t.header_terms:
            hits = [i for x in self.t.terms.forms(f, c) if (i := folded.find(rt.fold(x), pos)) >= 0]
            if not hits:
                return False
            pos = min(hits) + 1
        return True

    # -- table -------------------------------------------------------------------------
    def _table(self, grid: tg.PageGrid, spec: TableSpec, rows: list[oc.Band], xs: tuple[int, ...],
               unit: str | None, top: oc.Band) -> None:
        while rows and not any(grid.groups.get(c) or grid.text(c).strip() for c in rows[-1].cells):
            rows = rows[:-1]
        roles = rt.symbol_roles()
        patterns = [(r.role, roles[r.role].pattern) for r in spec.rows]
        first = [self._cell_at(r, xs, 0, 0, grid.scale) for r in rows]
        labels = [grid.text(c) if c is not None else "" for c in first]
        found = identify_rows(labels, patterns)
        if found is None:
            self.warn(f"ROWS_MISMATCH:{spec.section}:{len(rows)}/{len(spec.rows)}")
            return
        ids, unconfirmed = found
        self.out.notes += [f"TPL_ROW_LABEL_UNCONFIRMED:p{self.p}:{spec.section}:{r}" for r in unconfirmed]
        teeth = self._tooth_labels(grid, top, xs)
        self.out.tables_read += 1
        for band, role_id, row in zip(rows, ids, spec.rows, strict=True):
            pid = roles[role_id].parameters[spec.section]
            label = labels[rows.index(band)]
            if row.layout == "MEAN":
                self._mean_row(grid, band, xs, pid, label, unit, spec.section)
            else:
                self._teeth_row(grid, band, xs, pid, label, unit, row, teeth, spec.section)

    def _cell_at(self, band: oc.Band, xs: tuple[int, ...], a: int, b: int, k: int) -> oc.Cell | None:
        """The cell of ``band`` that covers grid columns a..b exactly (no more, no less)."""
        tol = EDGE_TOLERANCE * k + 2 * tg.CELL_INTERIOR_INSET * k
        for c in band.cells:
            if abs(c.box[0] - xs[a]) <= tol and abs(c.box[2] - xs[b + 1]) <= tol:
                return c
        return None

    def _mean_row(self, grid: tg.PageGrid, band: oc.Band, xs: tuple[int, ...], pid: str, label: str,
                  unit: str | None, section: str) -> None:
        for key, (a, b) in self.t.mean_row.items():
            cell = self._cell_at(band, xs, a, b, grid.scale)
            if key.endswith("_MEAN"):
                flank = Flank.LEFT if key.startswith("L") else Flank.RIGHT
                if cell is None:
                    self.warn(f"CELL_NOT_FOUND:{pid}:{flank.value}")
                    continue
                self._value(grid, cell, pid, label, unit, None, ObservationScope.MEAN, flank, None)
            elif cell is not None and grid.text(cell).strip():
                if key == "LIMITS":
                    self.warn(f"MEAN_ROW_LIMIT_NOT_USED:{pid}")
                else:  # printed item whose meaning is not documented: kept as a note only
                    self.note(f"NOT_EVALUATED:{section}:{pid}:{key}:{grid.text(cell).strip()}")

    def _teeth_row(self, grid: tg.PageGrid, band: oc.Band, xs: tuple[int, ...], pid: str, label: str,
                   unit: str | None, row: RowSpec, teeth: dict[int, int | None], section: str) -> None:
        if len(band.xs) != len(xs) or not all(abs(a - b) <= EDGE_TOLERANCE * grid.scale for a, b in zip(band.xs, xs, strict=True)):
            self.warn(f"ROW_COLUMNS_MISMATCH:{pid}")
            # The row is not read, but its expected cells are listed (unread, with the place where
            # the template expects them) so that nothing silently disappears from the counts.
            inset = tg.CELL_INTERIOR_INSET * grid.scale
            for i, role in enumerate(self.t.columns):
                if role in ("L_TOOTH", "R_TOOTH"):
                    place = oc.Cell(band.index, 8000 + i, (xs[i] + inset, band.top + inset, xs[i + 1] - inset, band.bottom))
                    flank = Flank.LEFT if role == "L_TOOTH" else Flank.RIGHT
                    self._value(grid, place, pid, label, unit, None, ObservationScope.TOOTH, flank, teeth.get(i),
                                expected=True, unread="ROW_COLUMNS_MISMATCH")
            return
        cells = sorted(band.cells, key=lambda c: c.box[0])
        bound = self._limits(grid, cells[self.t.columns.index("LIMITS")], row, unit, pid)
        for i, role in enumerate(self.t.columns):
            cell = cells[i]
            if role in ("L_EXTRA", "R_EXTRA") and grid.text(cell).strip():
                self.warn(f"UNEXPECTED_TEXT:{pid}:{role}")
            if role not in ("L_TOOTH", "R_TOOTH"):
                continue
            flank = Flank.LEFT if role == "L_TOOTH" else Flank.RIGHT
            tooth = teeth.get(i)
            if tooth is None:
                self.warn(f"TOOTH_NUMBER_UNVERIFIED:{section}:{flank.value}")
            self._value(grid, cell, pid, label, unit, bound, ObservationScope.TOOTH, flank, tooth, expected=True)

    def _limits(self, grid: tg.PageGrid, cell: oc.Cell, row: RowSpec, unit: str | None, pid: str) -> Bound | None:
        groups = grid.groups.get(cell, [])
        if len(groups) != self.t.limit_values:
            self.warn(f"LIMITS_NOT_READ:{pid}:{len(groups)}")
            return None
        values = []
        for g in groups:
            c = g.value()
            if c.state != oc.ACCEPTED or c.text is None:
                self.warn(f"LIMITS_NOT_READ:{pid}:{c.state}")
                return None
            values.append(c.text)
        if len(set(values)) != 1:  # which value belongs to which flank is not documented
            self.warn(f"LIMITS_DIFFER_NOT_USED:{pid}")
            return None
        if unit is None:
            self.warn(f"LIMITS_UNIT_UNKNOWN:{pid}")
            return None
        text = values[0]
        if row.limit == "TWO_SIDED":
            lo_hi = parse_tolerance(text) if text.startswith("±") else None
            if lo_hi is None:
                self.warn(f"LIMIT_FORM_UNEXPECTED:{pid}")
                return None
            return Bound(limit_type=LimitType.INTERVAL, lower=Quantity.of(lo_hi[0], unit),
                         upper=Quantity.of(lo_hi[1], unit))
        number = to_decimal(text)
        if number is None or number < 0:
            self.warn(f"LIMIT_FORM_UNEXPECTED:{pid}")
            return None
        return Bound(limit_type=LimitType.UPPER_ONLY, upper=Quantity.of(number, unit))

    # -- values ------------------------------------------------------------------------
    def _value(self, grid: tg.PageGrid, cell: oc.Cell, pid: str, label: str, unit: str | None, bound: Bound | None,
               scope: ObservationScope, flank: Flank, tooth: int | None, *, expected: bool = False,
               unread: str | None = None) -> None:
        groups = [] if unread else grid.groups.get(cell, [])
        spec = BY_ID[pid]
        box = cell.box
        state = VerificationState.UNREADABLE
        value = None
        raw = None
        mark = None
        cons: oc.Consensus | None = None
        if unread:
            read_state = unread
        elif not groups:
            if not expected and not grid.text(cell).strip():
                return  # nothing printed where nothing is required
            read_state = "BLANK_EXPECTED_VALUE" if not grid.text(cell).strip() else "NO_TEXT_GROUP"
        elif len(groups) != 1:
            read_state = "MULTIPLE_TEXT_GROUPS"
        else:
            g = groups[0]
            box = g.box
            mark = g.mark.text if g.mark else None
            cons = g.value()
            read_state = cons.state
            if cons.state == oc.ACCEPTED and cons.text is not None:
                raw = cons.text
                number = to_decimal(cons.text)
                if number is None:
                    read_state = "NOT_A_NUMBER"
                elif unit is None:
                    read_state = "UNIT_NOT_READ"
                else:
                    value = Quantity.of(number, unit)
                    state = VerificationState.CANDIDATE
            elif cons.state == oc.CONFLICT:
                state = VerificationState.CONFLICT
        if cell in grid.colour_cells:
            read_state = "COLOUR_INK_IN_CELL"  # possibly a device colour mark or an annotation: review
            self.warn(f"COLOUR_INK_IN_CELL:{pid}:{flank.value}")
        if mark is not None:
            self.note(f"NOT_EVALUATED:{pid}:{flank.value}:{tooth}:MARK:{mark}")
        if cons is not None and cons.state != oc.ACCEPTED:
            original = "readings: " + " | ".join(cons.readings)
        else:
            original = (raw or "") + (f" {mark}" if mark else "")
        x0, y0, x1, y1 = grid.bbox_points(box)
        evidence = Evidence(document_id=self.document_id, page_index=self.index, original_text=original or "(blank)",
                            extraction_method=METHOD, parser_version=PARSER_VERSION,
                            bbox=BBox(x0=x0, y0=y0, x1=x1, y1=y1),
                            confidence=cons.confidence if cons is not None else None)
        self.out.observations.append(Observation(
            parameter_id=pid, raw_label=label.strip() or spec.symbol, value_kind=spec.value_kind, raw_value=raw,
            raw_unit=unit if raw is not None else None, value=value, report_bound=bound, scope=scope, flank=flank,
            tooth=tooth, method=METHOD, evidence=(evidence,), verification_state=state, standard_ref=None,
            flank_raw="left flank" if flank is Flank.LEFT else "right flank", read_state=read_state))

    # -- tooth numbers -----------------------------------------------------------------
    def _tooth_labels(self, grid: tg.PageGrid, first: oc.Band, xs: tuple[int, ...]) -> dict[int, int | None]:
        """Tooth numbers printed above the table, by column.

        A label counts only when (1) its digit readings agree under the strict consensus rule of
        the values (glyph skeleton included) and (2) a second, independent reading at the same
        place gives the same number: the full-page OCR word or a reading of the whole label row
        (:func:`label_confirmed`); a second reading that gives another number rejects it. Rule (1)
        alone is not enough: on the P65 sample a "1" was read as "2" unanimously. Specks of the
        dotted grid line through the label row are removed and the row is cut at the rulings
        before reading (working copy only). A column with no confirmed label, or several, gets
        no tooth number. Nothing is inferred from the order, spacing or symmetry of the other
        labels, and nothing is taken from another table."""
        out: dict[int, int | None] = {i: None for i, _f in self.t.tooth_columns()}
        height = first.bottom - first.top
        region = (xs[1], max(0, first.top - height * 13 // 10), xs[-2], first.top - 1)
        region = without_rulings(grid.working, region)
        working = without_dots(grid.working, region, grid.scale)
        boxes = oc.split_cell(working, oc.Cell(first.index, 9999, region))
        cells = [oc.Cell(first.index, 10000 + i, b) for i, b in enumerate(boxes)]
        if not cells:
            return out
        engine = self.source.engine
        general = oc.read_cells(engine, working, cells, languages=self.t.ocr_languages,  # type: ignore[arg-type]
                                cancel=self.source.cancel)
        skeletons = {c: (tg.mono_skeleton(working, c.box, grid.pitch) if grid.pitch
                         else oc.glyph_skeleton(working, c.box, ref_width=grid.ref_width)) for c in cells}
        votes: list[dict[oc.Cell, oc.CellText]] = [
            oc.read_cells(engine, working, cells, languages="eng", whitelist=TOOTH_DIGITS,  # type: ignore[arg-type]
                          variant=v, cancel=self.source.cancel, psm=7) for v in oc.VARIANTS]
        single = [c for c in cells if skeletons[c] == oc.GLYPH]
        several = [c for c in cells if skeletons[c] != oc.GLYPH]
        for psm, todo in ((10, single), (8, several)):
            if todo:
                votes += [oc.read_cells(engine, working, todo, languages="eng", whitelist=TOOTH_DIGITS,  # type: ignore[arg-type]
                                        variant=v, cancel=self.source.cancel, psm=psm) for v in oc.VARIANTS[:2]]
        strip = self._strip_words(working, region)
        labels: list[tuple[int, int]] = []
        for c in cells:
            if self.t.terms.found_in("caption", self.t.tooth_caption, general[c].text):
                continue
            cons = oc.consensus([v[c] for v in votes if c in v], skeletons[c], min_agree=tg.MIN_VALUE_AGREE)
            if cons.state != oc.ACCEPTED or not cons.text or not cons.text.isdigit():
                continue
            x0, y0, x1, y1 = grid.bbox_points(c.box)
            page = [rt.fold(w.text) for w in self.page.words
                    if x0 - 1 <= (w.x0 + w.x1) / 2 <= x1 + 1 and y0 - 2 <= (w.top + w.bottom) / 2 <= y1 + 2]
            line = [t for x, t in strip if c.box[0] - grid.scale <= x <= c.box[2] + grid.scale]
            if label_confirmed(cons.text, page, line):
                labels.append(((c.box[0] + c.box[2]) // 2, int(cons.text)))
        for i, _flank in self.t.tooth_columns():
            over = [n for x, n in labels if xs[i] <= x <= xs[i + 1]]
            out[i] = over[0] if len(over) == 1 else None
        return out

    def _strip_words(self, working: oc.Raster, region: tuple[int, int, int, int]) -> list[tuple[int, str]]:
        """The label row read as one line: (x centre in working pixels, word) pairs."""
        import io

        from PIL import Image

        from gearinspect.ocr.tesseract import OcrSettings

        engine = self.source.engine
        if engine is None:
            return []
        crop = working.image.crop(region)  # type: ignore[attr-defined]
        k = STRIP_ENLARGE
        big = crop.resize((crop.width * k, crop.height * k), Image.LANCZOS)
        padded = Image.new("L", (big.width + 2 * STRIP_PAD, big.height + 2 * STRIP_PAD), 255)
        padded.paste(big, (STRIP_PAD, STRIP_PAD))
        buf = io.BytesIO()
        padded.save(buf, format="PNG")
        page = engine.recognize(buf.getvalue(), OcrSettings(languages=("eng",), dpi=300, psm=7),  # type: ignore[attr-defined]
                                cancel=self.source.cancel)
        return [(region[0] + (w.left + w.width // 2 - STRIP_PAD) // k, rt.fold(w.text)) for w in page.words]


def without_rulings(raster: oc.Raster, region: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """``region`` without the ruling and blank rows along its top and bottom edge.

    A ruling row is more than half ink; a blank row has ink in under 1 % of its width."""
    x0, y0, x1, y1 = region
    px = raster.image.load()  # type: ignore[attr-defined]

    def edge(y: int) -> bool:
        ink = sum(1 for x in range(x0, x1) if px[x, y] < 160)
        return ink * 2 > x1 - x0 or ink * 100 < x1 - x0

    while y1 > y0 and edge(y1):
        y1 -= 1
    while y0 < y1 and edge(y0):
        y0 += 1
    return x0, y0, x1, y1 + 1


STRIP_ENLARGE = 2  # the label row is read once more as one text line, enlarged this many times
STRIP_PAD = 20


def label_confirmed(number: str, page: list[str], line: list[str]) -> bool:
    """True if a tooth label read as ``number`` by the cell consensus is confirmed.

    ``page`` and ``line`` are the words the page OCR and the label-row reading found at the same
    place. One of them must read ``number`` exactly; neither may read another number (a word
    with other characters gives no number and is not counted either way)."""
    others = [w for w in page + line if w.isdigit()]
    return number in others and all(w == number for w in others)


DOT_PX = 6  # an ink speck of at most this many page-image pixels is a grid dot, never a character part


def without_dots(raster: oc.Raster, region: tuple[int, int, int, int], scale: int) -> oc.Raster:
    """A copy of ``raster`` in which the small separate specks inside ``region`` (the dots of a
    dotted grid line running through a label row) are painted white. Only for reading labels;
    the stored page images are not changed. Ink touching a character stays."""
    from PIL import ImageDraw

    crop = raster.image.crop(region)  # type: ignore[attr-defined]
    specks = [c for c in oc._components(crop, 200) if c[4] <= DOT_PX * scale * scale]
    if not specks:
        return raster
    image = raster.image.copy()  # type: ignore[attr-defined]
    draw = ImageDraw.Draw(image)
    x, y = region[0], region[1]
    for x0, y0, x1, y1, _n in specks:
        draw.rectangle((x + x0, y + y0, x + x1, y + y1), fill=255)
    return replace(raster, image=image)


# -- adapter ---------------------------------------------------------------------------
class TemplateAdapter(VendorAdapter):
    """All JSON templates of one vendor (candidate reader, not production-validated)."""

    version = PARSER_VERSION

    def __init__(self, vendor: str) -> None:
        self.vendor_name = vendor
        self.adapter_id = f"template:{vendor.casefold()}"
        self._templates = templates_of(vendor)

    @property
    def templates(self) -> tuple[Template, ...]:
        return self._templates

    def _match(self, pdf: PdfText) -> tuple[Template, list[int]] | None:
        for template in self._templates:
            pages = [i for i, p in enumerate(pdf.pages) if recognise(template, p)[0]]
            if pages:
                return template, pages
        return None

    def probe(self, pdf: PdfText) -> ProbeResult:
        found = self._match(pdf)
        if found is None:
            return ProbeResult(False)
        return ProbeResult(True, layout=found[0].id, vendor=self.vendor_name)

    def diagnose(self, pdf: PdfText) -> tuple[str, ...]:
        """Why each template of the vendor did or did not match (first page that got furthest)."""
        out = []
        for template in self._templates:
            reasons = [recognise(template, p)[1] for p in pdf.pages]
            best = "RECOGNISED" if "RECOGNISED" in reasons else next(
                (r for r in reasons if r.startswith("PAGE_WORDS_MISSING")), reasons[0] if reasons else "NO_PAGES")
            out.append(f"{template.id}:{best}")
        return tuple(out)

    def extract(self, pdf: PdfText, document_id: UUID) -> Extraction:
        return self.extract_with_source(pdf, document_id, None)

    def extract_with_source(self, pdf: PdfText, document_id: UUID, source: SourceContext | None) -> Extraction:
        found = self._match(pdf)
        if found is None:
            raise UnsupportedDocument(UnsupportedCode.UNKNOWN_LAYOUT)
        template, pages = found
        if source is None or source.engine is None:
            raise UnsupportedDocument(UnsupportedCode.OCR_UNAVAILABLE, "the tables are read from page images")
        out = Outcome()
        for index in pages:
            Reader(template, source, index, pdf.pages[index], document_id, out).read()
        if out.tables_read == 0:
            raise ReadFailure(ReadCode.TABLE_NOT_FOUND, ";".join(dict.fromkeys(out.warnings)))
        warnings = tuple(dict.fromkeys(out.warnings))
        notes = tuple(dict.fromkeys((f"TPL_CANDIDATE_TEMPLATE_NOT_PRODUCTION_VALIDATED:{template.id}",
                                     *out.notes, *warnings)))
        info = ReportInfo(adapter_id=self.adapter_id, adapter_version=self.version, layout=template.id,
                          language=template.language, vendor=self.vendor_name, part_number_raw=None,
                          synthetic_format=False, coverage_notes=notes,
                          expected_values=template.expected_values() * len(pages))
        return Extraction(tuple(out.observations), CoverageSpec(coverage_verified=False), DeviceVerdict.UNKNOWN,
                          info, warnings)


def adapter_factory(vendor: str) -> Callable[[], TemplateAdapter]:
    def make() -> TemplateAdapter:
        return TemplateAdapter(vendor)

    make.__name__ = f"TemplateAdapter[{vendor}]"
    return make
