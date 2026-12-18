"""Gleason GAMA measurement report reader from the PDF text layer (Task 04B, CANDIDATE).

Recognition is by LAYOUT, never by a vendor name or logo: a GAMA report is a block that
starts with the header fields ``PART NUMBER`` / ``PART NAME`` / ``SERIAL #`` / ``UNITS``
and holds a recognised measurement section. A page may carry several reports (e.g. two
reports side by side in an article figure); every block is a separate report with its own
id, part number, serial number, date and values (``Observation.report_id``).

Sections:

* standard involute table (``GAMA_STANDARD_INVOLUTE``): header row
  ``TOL | m | Q | teeth ... | symbol | teeth ... | Q | m | TOL`` below a ``LEFT ... RIGHT``
  / ``INVOLUTE`` heading. Columns are found from the coordinates of the header row; each
  printed value is assigned to the column whose x-range holds it (row order alone is never
  used). Left half = left flank, right half = right flank (from the heading positions).
* advanced waviness / sinusoidal analysis (``GAMA_ADV_WAVINESS``): recognised and kept
  apart, NOT evaluated. Order/amplitude lists are a different analysis from the standard
  profile tolerances and are never mixed with them.
* any other block: recognised as a GAMA header without a supported section, no values.

Tolerances come only from the report's TOL column: ``lo/hi`` = two-sided, ``/hi`` or a
single non-negative number for a magnitude parameter = upper only, ``lo/`` = lower only.
Anything else is not read (no bound, warning). Values without a printed unit, cells with
more than one token and rows whose symbol is not known are withheld, never guessed.

Not production-validated: the only real sample comes from one manufacturer document, so its
results are development evidence, not independent validation (docs/GLEASON_GAMA_READER.md).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from uuid import UUID, uuid4

from gearinspect.domain.enums import (
    DeviceVerdict,
    Flank,
    LimitType,
    ObservationScope,
    VerificationState,
)
from gearinspect.domain.models import (
    BBox,
    Bound,
    CoverageSpec,
    Evidence,
    Observation,
    ReportInfo,
    SubReport,
)
from gearinspect.domain.parameters import BY_ID
from gearinspect.domain.quantities import Quantity

from .base import Extraction, ProbeResult, UnsupportedCode, UnsupportedDocument, VendorAdapter
from .pdf_text import PageText, PdfText, Word

PARSER_VERSION = "04b0.1-candidate"
VENDOR_NAME = "Gleason"  # attributed from the GAMA layout, not from a printed name
TEMPLATE_STANDARD = "GLN-GAMA-STD-INVOLUTE"
TEMPLATE_WAVINESS_ONLY = "GLN-GAMA-ADV-WAVINESS"
METHOD = "PDF_TEXT_LAYER_GEOMETRY"

KIND_STANDARD = "GAMA_STANDARD_INVOLUTE"
KIND_WAVINESS = "GAMA_ADV_WAVINESS"
KIND_UNSUPPORTED = "GAMA_SECTION_NOT_SUPPORTED"

# Printed symbol of an INVOLUTE (profile) table row -> (parameter id, row form).
# "TEETH": one value per tooth column (+ mean column); "SINGLE": one value per flank.
INVOLUTE_ROWS: dict[str, tuple[str, str]] = {
    "fHα": ("G_FH_ALPHA", "TEETH"),
    "Fα": ("G_F_ALPHA", "TEETH"),
    "ffα": ("G_FF_ALPHA", "TEETH"),
    "Cα": ("G_C_ALPHA", "TEETH"),
    "fHαm": ("G_FH_ALPHA_M", "SINGLE"),
    "Vαf": ("G_V_ALPHA_F", "SINGLE"),
}
UNITS = {"μm": "um", "µm": "um"}  # only micrometre sheets are read; other units are not guessed
FONT_RATIO_MAX = Decimal("1.6")  # report print vs. header print: larger text is the surrounding article
_NUMBER = re.compile(r"^[-+−]?\d+(?:[.,]\d+)?$")
_HEADER = {
    "part_number": re.compile(r"^PART NUMBER\s*(?P<v>.*?)\s*(?:OPERATOR\s*(?P<op>.*))?$"),
    "part_name": re.compile(r"^PART NAME\s*(?P<v>.*?)\s*(?:DATE\s*(?P<date>.*))?$"),
    "serial": re.compile(r"^SERIAL\s*#\s*(?P<v>.*)$"),
    "units": re.compile(r"^UNITS\s*:\s*(?P<v>\S+\s*\(\S+\))"),
    "time": re.compile(r"(?:^|\s)TIME\s+(?P<v>\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AP]M)?)"),
    "version": re.compile(r"Version\s*:\s*(?P<v>\S+)"),
}
REQUIRED_HEADER = ("part_number", "part_name", "serial", "units")


def to_decimal(text: str | None) -> Decimal | None:
    """Printed number -> Decimal (comma or point decimal separator, Unicode minus)."""
    if text is None or not _NUMBER.match(text):
        return None
    try:
        return Decimal(text.replace("−", "-").replace(",", "."))
    except InvalidOperation:
        return None


def parse_tolerance(text: str, magnitude: bool) -> tuple[Decimal | None, Decimal | None] | None:
    """TOL cell -> (lower, upper); None when the printed form is not understood."""
    if text.count("/") == 1:
        lo_t, hi_t = text.split("/")
        lo = to_decimal(lo_t) if lo_t else None
        hi = to_decimal(hi_t) if hi_t else None
        if (lo_t and lo is None) or (hi_t and hi is None) or (lo is None and hi is None):
            return None
        if lo is not None and hi is not None and lo > hi:
            return None
        return lo, hi
    if "/" in text:
        return None
    value = to_decimal(text)
    if value is not None and magnitude and value >= 0:
        return None, value  # a single number for a magnitude parameter: permissible maximum
    return None


def make_bound(limits: tuple[Decimal | None, Decimal | None], unit: str) -> Bound:
    lo, hi = limits
    kind = (LimitType.INTERVAL if lo is not None and hi is not None
            else LimitType.UPPER_ONLY if hi is not None else LimitType.LOWER_ONLY)
    return Bound(limit_type=kind, lower=Quantity.of(lo, unit) if lo is not None else None,
                 upper=Quantity.of(hi, unit) if hi is not None else None)


# -- geometry helpers -----------------------------------------------------------------
def _h(w: Word) -> Decimal:
    return w.bottom - w.top


def _cx(w: Word) -> Decimal:
    return (w.x0 + w.x1) / 2


def _rows(words: list[Word], tol: Decimal) -> list[list[Word]]:
    """Words grouped by top (within ``tol``), each row left to right."""
    rows: list[list[Word]] = []
    for w in sorted(words, key=lambda w: (w.top, w.x0)):
        if rows and abs(w.top - rows[-1][0].top) <= tol:
            rows[-1].append(w)
        else:
            rows.append([w])
    return [sorted(r, key=lambda w: w.x0) for r in rows]


def _text(row: list[Word]) -> str:
    return " ".join(w.text for w in row)


def _subsequence(needle: str, text: str) -> bool:
    it = iter(text.upper())
    return all(ch in it for ch in needle)


@dataclass
class Block:
    page: PageText
    anchor: Word
    x0: Decimal
    x1: Decimal
    top: Decimal
    bottom: Decimal
    words: list[Word]
    header: dict[str, str | None] = field(default_factory=dict)

    @property
    def unit_h(self) -> Decimal:
        return _h(self.anchor)


def find_blocks(page: PageText) -> list[Block]:
    """GAMA report blocks of a page, anchored at their ``PART NUMBER`` field."""
    words = sorted(page.words, key=lambda w: (w.top, w.x0))
    anchors = []
    for w in words:
        if w.text != "PART" or _h(w) <= 0:
            continue
        nxt = [v for v in words if v.text.startswith("NUMBER") and abs(v.top - w.top) <= _h(w) / 2
               and Decimal(0) <= v.x0 - w.x1 <= 2 * _h(w)]
        if nxt:
            anchors.append(w)
    blocks = []
    for a in anchors:
        h = _h(a)
        right = [b.x0 for b in anchors if b is not a and b.x0 > a.x0 + 2 * h and abs(b.top - a.top) <= 3 * h]
        x0, x1 = a.x0 - h, (min(right) - h if right else page.width)
        below = [b.top for b in anchors if b.top > a.top + 3 * h and b.x0 - h < x1 and b.x0 + 2 * h > x0]
        top, bottom = a.top - 2 * h, (min(below) - 2 * h if below else page.height)
        inside = [w for w in page.words if x0 <= _cx(w) < x1 and top <= w.top < bottom
                  and _h(w) <= FONT_RATIO_MAX * h]
        block = Block(page, a, x0, x1, top, bottom, inside)
        block.header = read_header(block)
        if all(block.header.get(k) for k in REQUIRED_HEADER):
            blocks.append(block)
    return blocks


def read_header(block: Block) -> dict[str, str | None]:
    h = block.unit_h
    lines = [_text(r) for r in _rows([w for w in block.words if w.top <= block.anchor.top + 10 * h], h / 3)]
    out: dict[str, str | None] = {}
    for line in lines:
        for key, pattern in _HEADER.items():
            m = pattern.search(line) if key in ("time", "version") else pattern.match(line)
            if m is None or out.get(key):
                continue
            out[key] = m.group("v").strip() or None
            if key == "part_number":
                out["operator"] = (m.group("op") or "").strip() or None
            if key == "part_name":
                out["date"] = (m.group("date") or "").strip() or None
    return out


def block_unit(block: Block) -> str | None:
    units = block.header.get("units") or ""
    m = re.search(r"\((\S+)\)", units)
    return UNITS.get(m.group(1)) if m else None


# -- standard involute table ----------------------------------------------------------
@dataclass
class Table:
    header_top: Decimal
    columns: list[tuple[Decimal, str, Flank, int | None]]  # (x centre, role, flank, tooth)
    symbol_x: tuple[Decimal, Decimal]  # x-range of the symbol column
    tolerance_found: bool
    warnings: list[str]


def find_table(block: Block) -> Table | None:
    h = block.unit_h
    for full in _rows(block.words, h / 3):
        ms = [i for i, x in enumerate(full) if x.text == "m"]
        row = full[ms[0]:ms[-1] + 1] if len(ms) >= 2 else []  # TOL headers outside m..m are checked below
        texts = [w.text for w in row]
        if len(row) < 6 or texts[:2] != ["m", "Q"] or texts[-2:] != ["Q", "m"]:
            continue
        middle = row[2:-2]
        if not middle or not all(t.isdigit() for t in (w.text for w in middle)):
            continue
        gaps = [(middle[i + 1].x0 - middle[i].x1, i) for i in range(len(middle) - 1)]
        if not gaps:
            continue
        _gap, split = max(gaps)
        left, right = middle[:split + 1], middle[split + 1:]
        warnings: list[str] = []
        columns: list[tuple[Decimal, str, Flank, int | None]] = []
        for side, teeth in ((Flank.LEFT, left), (Flank.RIGHT, right)):
            labels = [int(w.text) for w in teeth]
            dup = len(set(labels)) != len(labels)
            if dup:
                warnings.append("GLN_TOOTH_NUMBER_UNVERIFIED")
            columns += [(_cx(w), "TOOTH", side, None if dup else int(w.text)) for w in teeth]
        columns += [(_cx(row[0]), "MEAN", Flank.LEFT, None), (_cx(row[1]), "Q", Flank.LEFT, None),
                    (_cx(row[-2]), "Q", Flank.RIGHT, None), (_cx(row[-1]), "MEAN", Flank.RIGHT, None)]
        tol = [w for w in block.words if abs(w.top - row[0].top) <= h and _subsequence("TOL", w.text)
               and (w.x1 <= row[0].x0 or w.x0 >= row[-1].x1)]
        tol_left = [w for w in tol if w.x1 <= row[0].x0]
        tol_right = [w for w in tol if w.x0 >= row[-1].x1]
        found = len(tol_left) == 1 and len(tol_right) == 1
        if found:
            columns += [(_cx(tol_left[0]), "TOL", Flank.LEFT, None), (_cx(tol_right[0]), "TOL", Flank.RIGHT, None)]
        else:
            warnings.append("GLN_TOLERANCE_COLUMN_NOT_FOUND")
        columns.sort(key=lambda c: c[0])
        return Table(row[0].top, columns, (left[-1].x1, right[0].x0), found, warnings)
    return None


def heading_of(block: Block, table: Table) -> tuple[str | None, list[str]]:
    """Section heading above the table: INVOLUTE/LEAD with LEFT left and RIGHT right of the symbol column."""
    h = block.unit_h
    above = [w for w in block.words if table.header_top - 40 * h <= w.top < table.header_top]
    lefts = [w for w in above if w.text == "LEFT" and w.x1 <= table.symbol_x[0]]
    rights = [w for w in above if w.text == "RIGHT" and w.x0 >= table.symbol_x[1]]
    kinds = {w.text for w in above if w.text in ("INVOLUTE", "LEAD")}
    problems = []
    if not lefts or not rights:
        problems.append("GLN_FLANK_HEADING_NOT_READ")
    if len(kinds) != 1:
        problems.append("GLN_SECTION_HEADING_NOT_READ")
        return None, problems
    return kinds.pop(), problems


def _column_of(table: Table, w: Word) -> int | None:
    """Column whose x-range holds the word (ranges split half-way between column centres)."""
    centres = [c[0] for c in table.columns]
    for i, (cx, role, flank, tooth) in enumerate(table.columns):
        lo = (centres[i - 1] + cx) / 2 if i > 0 else Decimal("-1e9")
        hi = (cx + centres[i + 1]) / 2 if i + 1 < len(centres) else Decimal("1e9")
        if lo <= _cx(w) < hi:
            # a word reaching over a neighbouring column centre is not attributable
            if (i > 0 and w.x0 < centres[i - 1]) or (i + 1 < len(centres) and w.x1 > centres[i + 1]):
                return None
            return i
    return None


# -- extraction -------------------------------------------------------------------------
@dataclass
class Result:
    observations: list[Observation] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    reports: list[SubReport] = field(default_factory=list)


def _bbox(w: Word) -> BBox:
    return BBox(x0=w.x0, y0=w.top, x1=w.x1, y1=w.bottom)


def _block_kind(block: Block) -> tuple[str, Table | None]:
    table = find_table(block)
    if table is not None:
        return KIND_STANDARD, table
    h = block.unit_h
    lines = [_text(r) for r in _rows(block.words, h / 3)]
    orders = any(re.match(r"^(INVOLUTE|LEAD)\s*O", a) and re.match(r"^(LEFT|RIGHT)\s*A", b)
                 for a, b in zip(lines, lines[1:], strict=False))
    if orders or any("Sinusoidal" in line for line in lines):
        return KIND_WAVINESS, None
    return KIND_UNSUPPORTED, None


@dataclass
class _Ctx:
    document_id: UUID
    block: Block
    report_id: UUID
    unit: str | None
    tag: str
    result: Result


def _observe(ctx: _Ctx, pid: str, symbol: str, word: Word, scope: ObservationScope, flank: Flank,
             tooth: int | None, bound: Bound | None, grade: str | None = None) -> None:
    spec = BY_ID[pid]
    number = to_decimal(word.text)
    value, state, read_state = None, VerificationState.CANDIDATE, "ACCEPTED_TEXT_LAYER"
    if number is None:
        state, read_state = VerificationState.UNREADABLE, "NOT_A_NUMBER"
    elif ctx.unit is None:
        state, read_state = VerificationState.UNREADABLE, "UNIT_NOT_SUPPORTED"
    else:
        value = Quantity.of(number, ctx.unit)
    evidence = Evidence(document_id=ctx.document_id, page_index=ctx.block.page.index, original_text=word.text,
                        extraction_method=METHOD, parser_version=PARSER_VERSION, bbox=_bbox(word))
    ctx.result.observations.append(Observation(
        parameter_id=pid, raw_label=symbol, value_kind=spec.value_kind, raw_value=word.text,
        raw_unit=ctx.unit, value=value, report_bound=bound, scope=scope,
        flank=flank, tooth=tooth, method=METHOD, evidence=(evidence,), verification_state=state,
        report_id=ctx.report_id, measured_grade=grade, standard_ref=spec.standard_ref,
        flank_raw=flank.value, read_state=read_state))


def _tolerance(ctx: _Ctx, pid: str, cell: list[Word], flank: Flank) -> Bound | None:
    if not cell:
        return None
    if len(cell) != 1:
        ctx.result.warnings.append(f"GLN_TOLERANCE_NOT_READ:{ctx.tag}:{pid}:{flank.value[0]}")
        return None
    limits = parse_tolerance(cell[0].text, BY_ID[pid].value_kind.value == "NONNEGATIVE_MAGNITUDE")
    if limits is None or ctx.unit is None:
        ctx.result.warnings.append(f"GLN_TOLERANCE_NOT_READ:{ctx.tag}:{pid}:{flank.value[0]}")
        return None
    return make_bound(limits, ctx.unit)


def read_standard(ctx: _Ctx, table: Table) -> None:
    block, h = ctx.block, ctx.block.unit_h
    heading, problems = heading_of(block, table)
    ctx.result.warnings += [f"{p}:{ctx.tag}" for p in problems + table.warnings]
    if heading != "INVOLUTE" or "GLN_FLANK_HEADING_NOT_READ" in problems:
        ctx.result.warnings.append(f"GLN_SECTION_NOT_SUPPORTED:{ctx.tag}:{heading or '-'}")
        return
    sx0, sx1 = table.symbol_x
    for row in _rows([w for w in block.words if w.top > table.header_top + h / 3], h / 3):
        symbols = [w for w in row if sx0 < _cx(w) < sx1 and to_decimal(w.text) is None]
        if not symbols:
            if any(sx0 < _cx(w) < sx1 for w in row):
                continue  # a value in the symbol gap (single rows) without symbol: not a table row
            break  # end of the table
        if len(symbols) != 1 or symbols[0].text not in INVOLUTE_ROWS:
            ctx.result.warnings.append(f"GLN_ROW_SYMBOL_UNKNOWN:{ctx.tag}:{'|'.join(w.text for w in symbols)}")
            continue
        symbol = symbols[0]
        pid, form = INVOLUTE_ROWS[symbol.text]
        cells: dict[int, list[Word]] = {}
        loose: dict[Flank, list[Word]] = {Flank.LEFT: [], Flank.RIGHT: []}
        for w in row:
            if w is symbol:
                continue
            col = _column_of(table, w)
            if col is None:
                ctx.result.warnings.append(f"GLN_VALUE_NOT_ATTRIBUTABLE:{ctx.tag}:{pid}")
                continue
            cells.setdefault(col, []).append(w)
            if table.columns[col][1] in ("TOOTH", "MEAN"):  # TOL and Q cells are never values
                loose[Flank.LEFT if _cx(w) < _cx(symbol) else Flank.RIGHT].append(w)
        for flank in (Flank.LEFT, Flank.RIGHT):
            def cell(role: str, side: Flank = flank) -> list[Word]:
                return [x for i, (_c, r, f, _t) in enumerate(table.columns) if r == role and f is side
                        for x in cells.get(i, [])]

            bound = _tolerance(ctx, pid, cell("TOL"), flank)
            grade_cell = cell("Q")
            grade = grade_cell[0].text if len(grade_cell) == 1 else None
            if form == "SINGLE":
                values = loose[flank]
                if len(values) == 1:
                    _observe(ctx, pid, symbol.text, values[0], ObservationScope.FLANK_SUMMARY, flank, None, bound,
                             grade)
                elif values:
                    ctx.result.warnings.append(f"GLN_CELL_AMBIGUOUS:{ctx.tag}:{pid}:{flank.value[0]}")
                continue
            for i, ws in sorted(cells.items()):
                _cx_, role, f, tooth = table.columns[i]
                if f is not flank or role not in ("TOOTH", "MEAN"):
                    continue
                if len(ws) != 1:
                    ctx.result.warnings.append(f"GLN_CELL_AMBIGUOUS:{ctx.tag}:{pid}:{flank.value[0]}")
                    continue
                if role == "MEAN":
                    # mean over the measured teeth; which tolerance applies to it is not printed
                    _observe(ctx, pid, symbol.text, ws[0], ObservationScope.MEAN, flank, None, None, grade)
                else:
                    if tooth is None:
                        ctx.result.warnings.append(f"GLN_TOOTH_NUMBER_UNVERIFIED:{ctx.tag}:{pid}")
                    _observe(ctx, pid, symbol.text, ws[0], ObservationScope.TOOTH, flank, tooth, bound, grade)


def read_document(pdf: PdfText, document_id: UUID) -> tuple[Result, str | None]:
    result = Result()
    kinds: list[str] = []
    for page in pdf.pages:
        for number, block in enumerate(find_blocks(page), start=1):
            kind, table = _block_kind(block)
            kinds.append(kind)
            tag = f"p{page.index + 1}:r{number}"
            report_id = uuid4()
            unit = block_unit(block)
            hdr = block.header
            result.reports.append(SubReport(
                id=report_id, page_index=page.index, kind=kind, label=tag,
                part_number_raw=hdr.get("part_number"), part_name_raw=hdr.get("part_name"),
                serial_raw=hdr.get("serial"), date_raw=hdr.get("date"), time_raw=hdr.get("time"),
                operator_raw=hdr.get("operator"), units_raw=hdr.get("units"),
                software_version_raw=hdr.get("version"),
                bbox=BBox(x0=max(block.x0, Decimal(0)), y0=max(block.top, Decimal(0)),
                          x1=min(block.x1, page.width), y1=min(block.bottom, page.height))))
            before = len(result.observations)
            if kind == KIND_STANDARD and table is not None:
                if unit is None:
                    result.warnings.append(f"GLN_UNIT_NOT_SUPPORTED:{tag}:{hdr.get('units')}")
                read_standard(_Ctx(document_id, block, report_id, unit, tag, result), table)
            elif kind == KIND_WAVINESS:
                result.notes.append(f"GLN_ADV_WAVINESS_NOT_EVALUATED:{tag}")
            else:
                result.warnings.append(f"GLN_SECTION_NOT_SUPPORTED:{tag}")
            result.notes.append(f"GLN_REPORT:{tag}:{kind}:{len(result.observations) - before}")
    if not kinds:
        return result, None
    layout = TEMPLATE_STANDARD if KIND_STANDARD in kinds else (
        TEMPLATE_WAVINESS_ONLY if KIND_WAVINESS in kinds else None)
    return result, layout


class GleasonGamaAdapter(VendorAdapter):
    """Layout-recognised Gleason GAMA reports (candidate reader, not production-validated)."""

    adapter_id = "gleason"
    vendor_name = VENDOR_NAME
    version = PARSER_VERSION

    def probe(self, pdf: PdfText) -> ProbeResult:
        for page in pdf.pages:
            kinds = [_block_kind(b)[0] for b in find_blocks(page)]
            if KIND_STANDARD in kinds:
                return ProbeResult(True, layout=TEMPLATE_STANDARD, vendor=VENDOR_NAME)
            if KIND_WAVINESS in kinds:
                return ProbeResult(True, layout=TEMPLATE_WAVINESS_ONLY, vendor=VENDOR_NAME)
        return ProbeResult(False)

    def extract(self, pdf: PdfText, document_id: UUID) -> Extraction:
        result, layout = read_document(pdf, document_id)
        if layout is None:
            raise UnsupportedDocument(UnsupportedCode.UNKNOWN_LAYOUT)
        warnings = list(dict.fromkeys(result.warnings))
        if len(result.reports) > 1:
            warnings.append(f"GLN_MULTIPLE_REPORTS_IN_DOCUMENT:{len(result.reports)}")
        parts = {r.part_number_raw for r in result.reports}
        notes = tuple(dict.fromkeys(("GLN_CANDIDATE_TEMPLATE_NOT_PRODUCTION_VALIDATED", *result.notes, *warnings)))
        info = ReportInfo(adapter_id=self.adapter_id, adapter_version=self.version, layout=layout, language="en",
                          vendor=VENDOR_NAME, part_number_raw=parts.pop() if len(parts) == 1 else None,
                          synthetic_format=False, coverage_notes=notes, sub_reports=tuple(result.reports))
        return Extraction(tuple(result.observations), CoverageSpec(coverage_verified=False), DeviceVerdict.UNKNOWN,
                          info, tuple(warnings))
