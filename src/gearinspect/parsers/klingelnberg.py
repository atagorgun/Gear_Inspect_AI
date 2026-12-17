"""Klingelnberg measurement-sheet reader, recognised by LAYOUT, never by the vendor name (Task 04A).

Two templates, kept separate:

* ``KLN-DIN3962-CYL``: cylindrical gear sheets (German), page types
  "Stirnrad Profil/Flankenlinie" (profile and helix tables) and "Stirnrad Teilung"
  (pitch table, runout, dimension over balls);
* ``KLN-DIN3965-BEVEL-T2T``: bevel gear "Tooth to Tooth" sheets (English).

A page is recognised only from its printed structure: the page title words, the
standard number printed on it and - when the tables are read - the column
headers, row order and row labels. A document that merely mentions
"Klingelnberg" (a catalogue, a paper) is NOT recognised.

These sheets are page IMAGES. Tables are read cell by cell
(:mod:`gearinspect.ocr.cells`): every numeric text group is read with several
independent preprocessing variants and checked against the glyph structure of
its own image (sign, decimal point, "±"). A value is used only when the
readings agree; otherwise it is kept as CONFLICT/UNREADABLE with no value.

Status: CANDIDATE reader. Every value is OCR candidate data, coverage is never
verified, and the templates are NOT production-validated
(``SUPPORTED_VENDOR_TEMPLATES`` stays empty). Nothing here holds tolerances,
formulas or reference values: limits are read from the sheet.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from decimal import Decimal, InvalidOperation
from uuid import UUID

from gearinspect.domain.enums import DeviceVerdict, Flank, LimitType, ObservationScope, VerificationState
from gearinspect.domain.models import BBox, Bound, CoverageSpec, Evidence, Observation, ReportInfo
from gearinspect.domain.parameters import BY_ID
from gearinspect.domain.quantities import Quantity
from gearinspect.ocr import cells as oc

from .base import (
    Extraction,
    ProbeResult,
    SourceContext,
    UnsupportedCode,
    UnsupportedDocument,
    VendorAdapter,
)
from .pdf_text import PageText, PdfText

VENDOR_NAME = "Klingelnberg"
TEMPLATE_CYL = "KLN-DIN3962-CYL"
TEMPLATE_BEVEL = "KLN-DIN3965-BEVEL-T2T"
PAGE_PROFILE_HELIX = "CYL_PROFILE_HELIX"
PAGE_PITCH = "CYL_PITCH"
PAGE_BEVEL_T2T = "BEVEL_T2T"
METHOD = "OCR_CELL"  # starts with "OCR": the OCR trust policy applies
PARSER_VERSION = "04a1.0-candidate"  # frozen at the end of Task 04A.1 (docs/KLN_READER_FREEZE.md)
VALUE_WHITELIST = "0123456789.,-+/±LR"
MIN_VALUE_AGREE = 3  # of len(oc.VARIANTS) readings
MIN_GRADE_AGREE = 2
SHORT_GLYPHS = 2  # groups with at most this many glyphs also get single-word-mode votes
# "[µm]" in a column header; Tesseract renders the micro sign as u, y, yu or pu.
MICRON_HEADER = re.compile(r"\[\s*(µ|μ|u|y|yu|pu)m\s*\]?")
_NUMBER = re.compile(r"^-?\d+(\.\d+)?$")


# -- recognition -------------------------------------------------------------------
def _norm(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def page_text(page: PageText) -> str:
    return _norm(" ".join(w.text for w in page.words))


def classify_page(page: PageText) -> str | None:
    """Page type from printed title/standard words; None if the page is not one of the templates."""
    t = page_text(page)
    if "stirnrad" in t:  # page title words; the standard number alone is not trusted (OCR "2962")
        if "profil" in t and "flankenlinie" in t and "links" in t and "rechts" in t:
            return PAGE_PROFILE_HELIX
        if "teilung" in t and any(k in t for k in ("rundlauf", "teilungs-einzelabw", "teilungs-summenabw")):
            return PAGE_PITCH
    if "tooth to tooth" in t and "3965" in t and "transverse pitch" in t:
        return PAGE_BEVEL_T2T
    return None


def _template(kinds: list[str | None]) -> str | None:
    found = {k for k in kinds if k is not None}
    if not found:
        return None
    if found <= {PAGE_PROFILE_HELIX, PAGE_PITCH}:
        return TEMPLATE_CYL
    if found == {PAGE_BEVEL_T2T}:
        return TEMPLATE_BEVEL
    return None  # pages of different templates in one document: not guessed


# -- reading results ---------------------------------------------------------------
@dataclass
class PageResult:
    observations: list[Observation] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Group:
    box: tuple[int, int, int, int]
    skeleton: str
    readings: tuple[oc.CellText, ...]
    number_skeleton: str | None = None  # skeleton when the field holds ONE number (oc.single_number_skeleton)
    faint: bool = False  # printed in faint grey and darkened for reading (meaning of the grey print unknown)

    def value(self, min_agree: int = MIN_VALUE_AGREE, *, single_number: bool = False) -> oc.Consensus:
        skeleton = self.number_skeleton if single_number and self.number_skeleton else self.skeleton
        return oc.consensus(list(self.readings), skeleton, min_agree=min_agree)


class PageCells:
    """All table cells of one page image: a general reading of every cell and
    independent numeric readings of every text group inside a cell."""

    def __init__(self, raster: oc.Raster, bands: list[oc.Band], general: dict[oc.Cell, oc.CellText],
                 groups: dict[oc.Cell, list[Group]], ref_width: int | None = None) -> None:
        self.ref_width = ref_width
        self.raster = raster
        self.bands = bands
        self.general = general
        self.groups = groups

    @classmethod
    def read(cls, source: SourceContext, page_index: int) -> PageCells:
        raster = oc.page_raster(source.data, page_index)
        bands = oc.table_bands(raster)
        raster = oc.erase_rulings(raster, bands)
        engine = source.engine
        cells = [c for b in bands for c in b.cells]
        # Values printed in faint grey are darkened in the working image (Task 04A.1).
        faint_px = [px for c in cells for px in oc.faint_print(raster, c)]
        raster = oc.restore_faint(raster, faint_px)
        general = oc.read_cells(engine, raster, cells, languages=source.languages, cancel=source.cancel)  # type: ignore[arg-type]
        boxes: dict[oc.Cell, list[tuple[tuple[int, int, int, int], str]]] = {}
        pseudo: list[oc.Cell] = []
        split = {cell: oc.split_cell(raster, cell) for cell in cells}
        ref = oc.median_width([w for bs in split.values() for box in bs for w in oc.glyph_widths(raster, box)])
        # Touching glyphs are cut apart in the working image only where provably separate
        # (Task 04A.1); the original page image and all evidence coordinates are unchanged.
        cuts = [px for bs in split.values() for box in bs for px in oc.separate_touching(raster, box, ref_width=ref)]
        raster = oc.whiten(raster, cuts)
        numbers: dict[tuple[int, int, int, int], str | None] = {}
        for cell in cells:
            for gi, box in enumerate(split[cell]):
                skeleton = oc.glyph_skeleton(raster, box, ref_width=ref)
                if skeleton:
                    boxes.setdefault(cell, []).append((box, skeleton))
                    numbers[box] = oc.single_number_skeleton(raster, box, ref_width=ref)
                    pseudo.append(oc.Cell(cell.band, cell.col * 100 + gi, box))
        per_variant = [oc.read_cells(engine, raster, pseudo, languages="eng", whitelist=VALUE_WHITELIST,  # type: ignore[arg-type]
                                     variant=v, cancel=source.cancel) for v in oc.VARIANTS]
        # Short groups (1-2 glyphs: grades, small numbers) get extra votes from a second
        # segmentation mode: single-line mode alone read a printed "5" as "3" in every variant.
        skeletons = [sk for cell in cells for _box, sk in boxes.get(cell, [])]
        short = [p for p, sk in zip(pseudo, skeletons, strict=True) if sk.count(oc.GLYPH) <= SHORT_GLYPHS]
        extra = [oc.read_cells(engine, raster, short, languages="eng", whitelist=VALUE_WHITELIST,  # type: ignore[arg-type]
                               variant=v, cancel=source.cancel, psm=8) for v in oc.VARIANTS[:2]]
        # A group whose structure shows a decimal point or minus sign that no reading kept
        # (UNREADABLE, not CONFLICT) is read again with its glyph columns spread apart:
        # more independent votes under the same strict rule (Task 04A.1).
        def first_votes(i: int) -> tuple[oc.CellText, ...]:
            p = pseudo[i]
            return tuple(r[p] for r in per_variant) + tuple(r[p] for r in extra if p in r)

        flat = [(box, sk) for cell in cells for box, sk in boxes.get(cell, [])]
        respace = [i for i, (box, sk) in enumerate(flat) if (oc.DOT in sk or oc.MINUS in sk)
                   and oc.consensus(list(first_votes(i)), numbers.get(box) or sk,
                                    min_agree=MIN_VALUE_AGREE).state == oc.UNREADABLE]
        spaced: dict[int, tuple[oc.CellText, ...]] = {}
        if respace:
            sheet, sboxes = oc.spaced_sheet(raster, [flat[i][0] for i in respace], ref_width=ref)
            scells = [oc.Cell(-1, i, b) for i, b in zip(respace, sboxes, strict=True)]
            sreads = [oc.read_cells(engine, sheet, scells, languages="eng", whitelist=VALUE_WHITELIST,  # type: ignore[arg-type]
                                    variant=v, cancel=source.cancel) for v in oc.VARIANTS]
            spaced = {c.col: tuple(r[c] for r in sreads) for c in scells}
        groups: dict[oc.Cell, list[Group]] = {}
        index = 0
        for cell in cells:
            for box, skeleton in boxes.get(cell, []):
                votes = first_votes(index) + spaced.get(index, ())
                faint = any(box[0] <= x < box[2] and box[1] <= y < box[3] for x, y in faint_px)
                groups.setdefault(cell, []).append(Group(box, skeleton, votes, numbers.get(box), faint))
                index += 1
        return cls(raster, bands, general, groups, ref)

    def text(self, cell: oc.Cell) -> str:
        return self.general[cell].text if cell in self.general else ""

    def band_text(self, band: oc.Band) -> str:
        return _norm(" ".join(self.text(c) for c in band.cells))

    def rows_after(self, header: oc.Band) -> list[oc.Band]:
        """Bands directly below ``header`` without a gap; trailing all-blank bands dropped."""
        rows: list[oc.Band] = []
        bottom = header.bottom
        for band in self.bands:
            if band.top <= header.top:
                continue
            if abs(band.top - bottom) > 4:
                if band.top > bottom:
                    break
                continue
            rows.append(band)
            bottom = band.bottom
        while rows and not any(self.groups.get(c) for c in rows[-1].cells):
            rows.pop()
        return rows

    def bbox(self, box: tuple[int, int, int, int]) -> BBox:
        x0, y0, x1, y1 = self.raster.to_points(box)
        return BBox(x0=x0, y0=y0, x1=x1, y1=y1)


def _column_map(header: oc.Band, row: oc.Band) -> dict[int, list[oc.Cell]]:
    """Row cells by the header column their centre lies in (header cell index)."""
    out: dict[int, list[oc.Cell]] = {}
    for cell in row.cells:
        cx = (cell.box[0] + cell.box[2]) // 2
        for h in header.cells:
            if h.box[0] - 6 <= cx <= h.box[2] + 6:
                out.setdefault(h.col, []).append(cell)
                break
        else:
            out.setdefault(-1, []).append(cell)  # outside every header column
    return out


def _header_matches(pc: PageCells, band: oc.Band, keys: tuple[tuple[str, ...], ...]) -> bool:
    if len(band.cells) != len(keys):
        return False
    for cell, wanted in zip(band.cells, keys, strict=True):
        t = _norm(pc.text(cell))
        if not all(k in t for k in wanted):
            return False
    return True


# -- value helpers -----------------------------------------------------------------
def to_decimal(text: str | None) -> Decimal | None:
    if text is None or not _NUMBER.match(text):
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def parse_tolerance(text: str | None) -> tuple[Decimal, Decimal] | None:
    """Printed tolerance "±a" -> (-a, a); "a/b" (a may carry a minus) -> (a, b). Else None."""
    if not text:
        return None
    if text.startswith("±"):
        a = to_decimal(text[1:])
        return (-a, a) if a is not None and a >= 0 else None
    if text.count("/") == 1:
        lo, hi = (to_decimal(t) for t in text.split("/"))
        if lo is not None and hi is not None and lo <= hi:
            return lo, hi
    return None


def _grade(group: Group | None) -> str | None:
    if group is None:
        return None
    c = group.value(MIN_GRADE_AGREE)
    return c.text if c.state == oc.ACCEPTED and c.text and c.text.isdigit() else None


@dataclass(frozen=True)
class Reading:
    """One measured value as read: agreed text (or not), source groups, direction letter."""

    consensus: oc.Consensus
    boxes: tuple[tuple[int, int, int, int], ...]
    direction: str | None = None  # "L"/"R" printed before a helix value
    faint: bool = False

    @property
    def text(self) -> str | None:
        return self.consensus.text if self.consensus.state == oc.ACCEPTED else None


def _letter(group: Group, general: str) -> str | None:
    """Direction letter "L"/"R": agreed by the letter readings, or printed first in the
    general reading of the cell and contradicted by no letter reading."""
    c = group.value(MIN_GRADE_AGREE)
    if c.state == oc.ACCEPTED and c.text in ("L", "R"):
        return c.text
    first = general.split()[0] if general.split() else ""
    seen = {r.text.strip() for r in group.readings if r.text.strip()}
    if first in ("L", "R") and seen <= {first}:
        return first
    return None


def read_value(groups: list[Group], *, allow_direction: bool = False, general: str = "") -> Reading | None:
    """The value groups of one cell: a number, optionally preceded by a direction letter."""
    if not groups:
        return None
    direction = None
    boxes = tuple(g.box for g in groups)
    if len(groups) == 2 and groups[0].skeleton in (oc.GLYPH, oc.WIDE):
        c = groups[0].value(MIN_GRADE_AGREE)
        letter = _letter(groups[0], general) if allow_direction else None
        if letter is not None:
            direction = letter
        else:
            return Reading(oc.Consensus(oc.UNREADABLE, None, c.readings, groups[0].skeleton, None), boxes)
        groups = groups[1:]
    if len(groups) == 1 and allow_direction and direction is None:
        c = groups[0].value(single_number=True)
        if c.state == oc.ACCEPTED and c.text and c.text[0] in "LR" and to_decimal(c.text[1:]) is not None:
            # letter and number printed close together: one text group "R0.7"
            return Reading(replace(c, text=c.text[1:]), boxes, c.text[0], groups[0].faint)
    if len(groups) != 1:
        bad = oc.Consensus(oc.UNREADABLE, None, tuple(" ".join(r.text for r in g.readings) for g in groups),
                           " ".join(g.skeleton for g in groups), None)
        return Reading(bad, boxes)
    return Reading(groups[0].value(single_number=True), boxes, direction, groups[0].faint)


@dataclass
class Builder:
    document_id: UUID
    page_index: int
    pc: PageCells
    standard_ref: str | None
    result: PageResult
    page: PageText | None = None

    def observation(self, parameter_id: str, raw_label: str, reading: Reading, *, unit: str | None,
                    bound: Bound | None, scope: ObservationScope, flank: Flank, tooth: int | None = None,
                    flank_raw: str | None = None, measured_grade: str | None = None,
                    required_grade: str | None = None, characteristic_id: str | None = None,
                    signed_letters_ok: bool = False) -> None:
        spec = BY_ID[parameter_id]
        cons = reading.consensus
        text = reading.text
        state = {oc.ACCEPTED: VerificationState.CANDIDATE, oc.CONFLICT: VerificationState.CONFLICT}.get(
            cons.state, VerificationState.UNREADABLE)
        read_state = cons.state
        value = None
        raw_value = text
        if text is not None and reading.direction is not None:
            # Helix values printed with a direction letter ("L 0.6"): the sign convention of the
            # letters is not known, so no signed value is formed (kept raw, needs review).
            raw_value = f"{reading.direction} {text}"
            read_state = "DIRECTION_LETTER_SIGN_UNKNOWN"
            state = VerificationState.UNREADABLE
            self.result.warnings.append(f"KLN_DIRECTION_LETTER_UNMAPPED:p{self.page_index + 1}:{parameter_id}")
        elif text is not None:
            number = to_decimal(text)
            if number is None or unit is None:
                state = VerificationState.UNREADABLE
                read_state = "NOT_A_NUMBER" if number is None else "UNIT_NOT_PRINTED"
            else:
                value = Quantity.of(number, unit)
                if reading.faint:
                    # Grey print: read after darkening; what the grey print means is not documented.
                    read_state = "ACCEPTED_FAINT_PRINT"
                    self.result.warnings.append(f"KLN_FAINT_PRINT:p{self.page_index + 1}:{parameter_id}")
        original = text if text is not None else "readings: " + " | ".join(cons.readings)
        box = (min(b[0] for b in reading.boxes), min(b[1] for b in reading.boxes),
               max(b[2] for b in reading.boxes), max(b[3] for b in reading.boxes))
        evidence = Evidence(document_id=self.document_id, page_index=self.page_index, original_text=original,
                            extraction_method=METHOD, parser_version=PARSER_VERSION, bbox=self.pc.bbox(box),
                            confidence=cons.confidence)
        self.result.observations.append(Observation(
            parameter_id=parameter_id, raw_label=raw_label, value_kind=spec.value_kind, raw_value=raw_value,
            raw_unit=unit if raw_value is not None else None, value=value, report_bound=bound, scope=scope,
            flank=flank, tooth=tooth, characteristic_id=characteristic_id, method=METHOD, evidence=(evidence,),
            verification_state=state, measured_grade=measured_grade, required_grade=required_grade,
            standard_ref=self.standard_ref, flank_raw=flank_raw, read_state=read_state))


def _bound(lo_hi: tuple[Decimal, Decimal] | None, unit: str | None) -> Bound | None:
    if lo_hi is None or unit is None:
        return None
    return Bound(limit_type=LimitType.INTERVAL, lower=Quantity.of(lo_hi[0], unit), upper=Quantity.of(lo_hi[1], unit))


def _upper(text: str | None, unit: str | None) -> Bound | None:
    value = to_decimal(text)
    if value is None or unit is None:
        return None
    return Bound(limit_type=LimitType.UPPER_ONLY, upper=Quantity.of(value, unit))


# -- row identification (order + labels) ---------------------------------------------
def label_key(label: str, *, fold: bool) -> str:
    """Label text for matching: NFKC, no spaces, leading OCR noise (non-alphanumerics) dropped.
    Case is kept unless ``fold``: "Fα" and "fα"-style symbols differ only by case."""
    t = re.sub(r"\s+", "", unicodedata.normalize("NFKC", label))
    t = re.sub(r"^[^0-9A-Za-z]+", "", t)
    return t.casefold() if fold else t


def identify_rows(labels: list[str], patterns: list[tuple[str, re.Pattern[str]]], *,
                  fold: bool = False) -> tuple[list[str], list[str]] | None:
    """Row ids by position in the fixed row order of the table, checked against the labels.

    The row count must equal the template's. A label that names ANOTHER row of the
    table rejects the whole table (shifted or unknown layout). A label that is not
    legible at all is accepted by position and reported.
    """
    if len(labels) != len(patterns):
        return None
    ids, unconfirmed = [], []
    for label, (pid, pattern) in zip(labels, patterns, strict=True):
        t = label_key(label, fold=fold)
        if pattern.search(t):
            ids.append(pid)
            continue
        if any(p.search(t) for other, p in patterns if other != pid):
            return None
        ids.append(pid)
        unconfirmed.append(pid)
    return ids, unconfirmed


# -- cylindrical: profile / helix --------------------------------------------------
CYL_HEADER = (("tole",), ("mitt",), ("mess",), ("qual",), ("tole",), ("mess",), ("mitt",), ("qual",))
# Case-sensitive: "F" (total deviation) and "f" (slope/form) are different symbols.
PROFILE_ROWS = [("FH_ALPHA_M", re.compile(r"^fH.{0,2}m")), ("FH_ALPHA", re.compile(r"^fH(?!.{0,2}m)")),
                ("F_ALPHA", re.compile(r"^F[^f]")), ("FF_ALPHA", re.compile(r"^ff"))]
HELIX_ROWS = [("FH_BETA_M", re.compile(r"^fH.{0,2}m")), ("FH_BETA", re.compile(r"^fH(?!.{0,2}m)")),
              ("F_BETA", re.compile(r"^F[^f]")), ("FF_BETA", re.compile(r"^ff")), ("C_BETA", re.compile(r"^C")),
              ("KLN_KON", re.compile(r"^Kon"))]
# Some sheets print a profile crowning row "Cα" as the last row of the profile table.
PROFILE_ROWS_CROWNING = [*PROFILE_ROWS, ("C_ALPHA", re.compile(r"^C"))]
_MEAN_ROWS = {"FH_ALPHA_M": "FH_ALPHA_VAR", "FH_BETA_M": "FH_BETA_VAR"}


def tooth_labels(source: SourceContext, pc: PageCells, anchor: oc.Band, header: oc.Band,
                 page: PageText | None) -> list[tuple[int, int | None]] | None:
    """Tooth numbers printed above a profile/helix table ("19 13 7 1 Zahn 1 7 13 19"),
    each with the x position (page image pixels) of its centre.

    Every label is verified on its own, by two independent readings: (1) the digit
    readings of its text group (single-line mode, plus single-character mode for one
    glyph or single-word mode for several, in the two variants used for short value
    groups) must be
    unanimous under the strict consensus rule, and (2) the full-page OCR word at the same
    position must read the same number. A label failing either check is kept with number
    None: its column then gets no tooth number. Nothing is inferred from the order,
    spacing or symmetry of the other labels. (Task 04A.1: columns are assigned by the
    label position, see ``_tooth_of``; 04A assigned them by order.)
    """
    if page is None:
        return None
    height = anchor.bottom - anchor.top
    box = (anchor.x0, max(0, anchor.top - height * 13 // 10), anchor.x1, anchor.top - 2)
    lo, hi = header.cells[1].box[0], header.cells[6].box[2]
    boxes = [g for g in oc.split_cell(pc.raster, oc.Cell(anchor.index, 9999, box)) if lo <= (g[0] + g[2]) // 2 <= hi]
    groups = [oc.Cell(anchor.index, 10000 + i, g) for i, g in enumerate(boxes)]
    if not groups:
        return None
    general = oc.read_cells(source.engine, pc.raster, groups, languages=source.languages,  # type: ignore[arg-type]
                            cancel=source.cancel)
    skeletons = {g: oc.glyph_skeleton(pc.raster, g.box, ref_width=pc.ref_width) for g in groups}
    single = [g for g in groups if skeletons[g] == oc.GLYPH]
    several = [g for g in groups if skeletons[g] != oc.GLYPH]
    votes: list[dict[oc.Cell, oc.CellText]] = []
    # Single-line mode often returns nothing for a lone "1"; the second vote set reads
    # one-glyph labels as a single character and longer ones as a single word.
    for psm, todo in ((7, groups), (10, single), (8, several)):
        if todo:
            votes += [oc.read_cells(source.engine, pc.raster, todo, languages="eng", whitelist="0123456789",  # type: ignore[arg-type]
                                    variant=v, cancel=source.cancel, psm=psm)
                      for v in (oc.VARIANTS if psm == 7 else oc.VARIANTS[:2])]
    words = [w for w in page.words if "zahn" in _norm(w.text) or re.fullmatch(r"\d+", _norm(w.text))]
    labels: list[tuple[int, int | None]] = []
    for g in groups:
        gx0, gy0, gx1, gy1 = pc.raster.to_points(g.box)
        here = [_norm(w.text) for w in words
                if gx0 - 1 <= (w.x0 + w.x1) / 2 <= gx1 + 1 and gy0 - 2 <= (w.top + w.bottom) / 2 <= gy1 + 2]
        if "zahn" in _norm(general[g].text) or any("zahn" in t for t in here):
            continue  # the "Zahn" caption between the two flanks
        cons = oc.consensus([v[g] for v in votes if g in v], skeletons[g], min_agree=MIN_VALUE_AGREE)
        ok = cons.state == oc.ACCEPTED and cons.text is not None and cons.text.isdigit() and here == [cons.text]
        labels.append(((g.box[0] + g.box[2]) // 2, int(cons.text) if ok and cons.text else None))
    return labels


def _tooth_of(cell: oc.Cell, labels: list[tuple[int, int | None]]) -> tuple[int | None, bool]:
    """Tooth number of a tooth column: the one label whose centre lies over the cell.
    Returns (number, verified); no label, several labels or an unverified label: None."""
    over = [n for x, n in labels if cell.box[0] <= x <= cell.box[2]]
    if len(over) != 1 or over[0] is None:
        return None, False
    return over[0], True


def _has_columns(band: oc.Band, header: oc.Band) -> bool:
    """Every vertical ruling of ``header`` also crosses ``band`` (same column layout)."""
    return all(any(abs(x - y) <= 3 for y in band.xs) for x in header.xs)


def _contiguous(pc: PageCells, first: oc.Band) -> list[oc.Band]:
    rows = [first]
    for band in pc.bands:
        if band.top > rows[-1].top and abs(band.top - rows[-1].bottom) <= 4:
            rows.append(band)
    while rows and not any(pc.groups.get(c) for c in rows[-1].cells):
        rows.pop()
    return rows


def read_profile_helix(source: SourceContext, pc: PageCells, b: Builder) -> None:
    """Profile table (with its column header row) and, below it, the helix table, which
    prints no header row of its own: its rows must have the profile header's column rulings."""
    headers = [band for band in pc.bands if _header_matches(pc, band, CYL_HEADER)]
    page = b.page_index + 1
    if len(headers) != 1:
        b.result.warnings.append(f"KLN_TABLE_HEADER_NOT_FOUND:p{page}:{len(headers)}")
        return
    header = headers[0]
    profile = pc.rows_after(header)
    tables = [("profile", header, profile, PROFILE_ROWS if len(profile) == len(PROFILE_ROWS)
               else PROFILE_ROWS_CROWNING)]
    end = profile[-1].bottom if profile else header.bottom
    later = [band for band in pc.bands if band.top > end + 4 and _has_columns(band, header)]
    if later:
        tables.append(("helix", later[0], _contiguous(pc, later[0]), HELIX_ROWS))
    else:
        b.result.warnings.append(f"KLN_TABLE_NOT_FOUND:p{page}:helix")
    head = pc.band_text(header)
    unit = "um" if MICRON_HEADER.search(head) else None
    if unit is None:
        b.result.warnings.append(f"KLN_UNIT_NOT_READ:p{page}")
    for table, anchor, rows, rows_spec in tables:
        if not all(_has_columns(r, header) for r in rows):
            b.result.warnings.append(f"KLN_TABLE_COLUMNS_MISMATCH:p{page}:{table}")
            continue
        labels = [pc.text(r.cells[0]) if r.cells else "" for r in rows]
        found = identify_rows(labels, rows_spec)
        if found is None:
            b.result.warnings.append(f"KLN_TABLE_ROWS_MISMATCH:p{page}:{table}:{len(rows)}")
            continue
        ids, unconfirmed = found
        b.result.notes += [f"KLN_ROW_LABEL_UNCONFIRMED:p{page}:{pid}" for pid in unconfirmed]
        teeth = tooth_labels(source, pc, anchor, header, b.page)
        if teeth is None:
            b.result.warnings.append(f"KLN_TOOTH_LABELS_NOT_READ:p{page}:{table}")
        for row, pid in zip(rows, ids, strict=True):
            _cyl_row(pc, b, header, row, pid, unit, teeth)


def _groups(pc: PageCells, cells: list[oc.Cell]) -> list[Group]:
    return [g for c in cells for g in pc.groups.get(c, [])]


def _cyl_row(pc: PageCells, b: Builder, header: oc.Band, row: oc.Band, pid: str, unit: str | None,
             teeth: list[tuple[int, int | None]] | None) -> None:
    cols = _column_map(header, row)
    page = b.page_index + 1
    if -1 in cols:
        b.result.warnings.append(f"KLN_CELL_OUTSIDE_COLUMNS:p{page}:{pid}")
    label = pc.text(row.cells[0])
    left_tol = _groups(pc, cols.get(0, []))
    right_tol = _groups(pc, cols.get(4, []))
    if pid == "KLN_KON":
        # "Kon" / "MfHβ": printed items without tolerance whose meaning is not confirmed.
        for col, item, raw in ((1, "KLN_KON", label), (6, "KLN_MFH_BETA", pc.text(cols[4][0]) if cols.get(4) else "")):
            cells_ = cols.get(col, [])
            reading = read_value(_groups(pc, cells_), allow_direction=True,
                                 general=pc.text(cells_[0]) if cells_ else "")
            if reading is not None:
                b.observation(item, raw, reading, unit=unit, bound=None, scope=ObservationScope.UNKNOWN,
                              flank=Flank.UNKNOWN)
        return
    tol_l = left_tol[-1].value() if len(left_tol) >= 2 else None  # label group(s) first, tolerance last
    tol_r = right_tol[0].value() if right_tol else None
    bound_l = _bound(parse_tolerance(tol_l.text if tol_l else None), unit)
    bound_r = _bound(parse_tolerance(tol_r.text if tol_r else None), unit)
    req_r = _grade(right_tol[1]) if len(right_tol) == 2 else None
    for side, bound in (("L", bound_l), ("R", bound_r)):
        if bound is None:
            b.result.warnings.append(f"KLN_TOLERANCE_NOT_READ:p{page}:{pid}:{side}")
    helix = pid.startswith(("FH_BETA", "KLN"))
    sides = ((Flank.LEFT, "links", bound_l, None, (1, 2, 3)), (Flank.RIGHT, "rechts", bound_r, req_r, (6, 5, 7)))
    for flank, raw_flank, bound, required, (mean_col, teeth_col, qual_col) in sides:
        qual_cells = cols.get(qual_col, [])
        grade = _grade(_groups(pc, qual_cells)[0]) if _groups(pc, qual_cells) else None
        mean_cells = cols.get(mean_col, [])
        mean = read_value(_groups(pc, mean_cells), allow_direction=helix,
                          general=pc.text(mean_cells[0]) if mean_cells else "")
        if pid in _MEAN_ROWS:
            if mean is not None:
                b.observation(pid, label, mean, unit=unit, bound=bound, scope=ObservationScope.MEAN, flank=flank,
                              flank_raw=raw_flank, measured_grade=grade, required_grade=required)
            var = _groups(pc, cols.get(teeth_col, []))
            if var:  # "Var x": the word, then the value
                reading = read_value(var[1:] if len(var) == 2 else var)
                if reading is not None:
                    b.observation(_MEAN_ROWS[pid], "Var", reading, unit=unit, bound=None,
                                  scope=ObservationScope.FLANK_SUMMARY, flank=flank, flank_raw=raw_flank)
            continue
        if mean is not None:
            b.observation(pid, label, mean, unit=unit, bound=bound, scope=ObservationScope.MEAN, flank=flank,
                          flank_raw=raw_flank, measured_grade=grade, required_grade=required)
        tooth_cells = sorted(cols.get(teeth_col, []), key=lambda c: c.box[0])
        for cell in tooth_cells:
            reading = read_value(pc.groups.get(cell, []), allow_direction=helix, general=pc.text(cell))
            if reading is None:
                continue  # blank cell: nothing printed
            tooth, verified = _tooth_of(cell, teeth) if teeth is not None else (None, False)
            if not verified:
                b.result.warnings.append(f"KLN_TOOTH_NUMBER_UNVERIFIED:p{page}:{pid}:{flank.value}")
            b.observation(pid, label, reading, unit=unit, bound=bound, scope=ObservationScope.TOOTH, flank=flank,
                          tooth=tooth, flank_raw=raw_flank, required_grade=required)


# -- cylindrical: pitch / runout / dimension over balls -----------------------------
PITCH_HEADER = ((), ("mess", "qual"), ("zul", "qual"), ("mess", "korr"), ("mess", "qual"), ("zul", "qual"),
                ("mess", "korr"))
PITCH_ROWS = [("FP_MAX", re.compile(r"^fpmax")), ("FU_MAX", re.compile(r"^fumax")), ("RP", re.compile(r"^Rp$")),
              ("FP_TOTAL", re.compile(r"^Fp$")), ("FP_Z8", re.compile(r"^Fpz/?8"))]


def _cell(band: oc.Band, index: int) -> oc.Cell | None:
    return next((c for c in band.cells if c.col == index), None)


def _overlap(a: tuple[int, int, int, int], lo: int, hi: int) -> int:
    return max(0, min(a[2], hi) - max(a[0], lo))


_NO_VALUE = oc.Consensus(oc.UNREADABLE, None, (), "", None)


def _value_and_grade(pc: PageCells, cells: list[oc.Cell], head: oc.Cell | None
                     ) -> tuple[Reading | None, str | None]:
    """Value and quality grade printed in ONE ruled cell ("Messwert  Qual.").

    Each text group is assigned by its horizontal overlap with the header words of
    that cell: the last header word ("Qual.") owns the grade, the others the value.
    A group under neither, or a header that is not two separate word groups, gives
    no value. A grade with no legible value (e.g. a faintly printed number) is an
    explicit UNREADABLE value, never the grade read as the value.
    """
    groups = _groups(pc, cells)
    if not groups:
        return None, None
    words = sorted(pc.groups.get(head, []), key=lambda g: g.box[0]) if head is not None else []
    boxes = tuple(g.box for g in groups)
    if len(words) < 2:
        return Reading(_NO_VALUE, boxes), None
    q_lo, q_hi = words[-1].box[0], words[-1].box[2]
    v_lo, v_hi = words[0].box[0], words[-2].box[2]
    value_groups, grade_groups = [], []
    for g in groups:
        on_value, on_grade = _overlap(g.box, v_lo, v_hi), _overlap(g.box, q_lo, q_hi)
        if on_value == on_grade:  # under neither header word (or equally under both): not assigned
            return Reading(_NO_VALUE, boxes), None
        (value_groups if on_value > on_grade else grade_groups).append(g)
    grade = _grade(grade_groups[0]) if len(grade_groups) == 1 else None
    if not value_groups:
        return Reading(_NO_VALUE, boxes), grade
    return read_value(value_groups), grade


def read_pitch(source: SourceContext, pc: PageCells, b: Builder) -> None:
    page = b.page_index + 1
    headers = [band for band in pc.bands if _header_matches(pc, band, PITCH_HEADER)]
    if len(headers) != 1:
        b.result.warnings.append(f"KLN_TABLE_HEADER_NOT_FOUND:p{page}:{len(headers)}")
        return
    header = headers[0]
    above = [band for band in pc.bands if abs(band.bottom - header.top) <= 4]
    side_text = pc.band_text(above[0]) if above else ""
    if not ("linke" in side_text and "rechte" in side_text):
        b.result.warnings.append(f"KLN_FLANK_HEADING_NOT_READ:p{page}")
        return
    unit = "um"  # the pitch table prints no unit; the sheet's charts are in µm (layout knowledge)
    b.result.notes.append(f"KLN_UNIT_FROM_LAYOUT:p{page}:pitch:um")
    rows = pc.rows_after(header)
    found = identify_rows([pc.text(r.cells[0]) for r in rows], PITCH_ROWS)
    if found is None:
        b.result.warnings.append(f"KLN_TABLE_ROWS_MISMATCH:p{page}:pitch:{len(rows)}")
    else:
        ids, unconfirmed = found
        b.result.notes += [f"KLN_ROW_LABEL_UNCONFIRMED:p{page}:{pid}" for pid in unconfirmed]
        b.result.notes.append(f"KLN_CORRECTED_COLUMN_NOT_USED:p{page}")  # "Messwert korr." is never the value
        for row, pid in zip(rows, ids, strict=True):
            cols = _column_map(header, row)
            label = pc.text(row.cells[0])
            for flank, raw, vcol, zcol in ((Flank.LEFT, "linke Flanke", 1, 2), (Flank.RIGHT, "rechte Flanke", 4, 5)):
                reading, grade = _value_and_grade(pc, cols.get(vcol, []), _cell(header, vcol))
                limit, required = _value_and_grade(pc, cols.get(zcol, []), _cell(header, zcol))
                if reading is None:
                    continue
                bound = _upper(limit.text if limit else None, unit)
                if limit is not None and bound is None:
                    b.result.warnings.append(f"KLN_TOLERANCE_NOT_READ:p{page}:{pid}:{flank.value[0]}")
                b.observation(pid, label, reading, unit=unit, bound=bound, scope=ObservationScope.FLANK_SUMMARY,
                              flank=flank, flank_raw=raw, measured_grade=grade, required_grade=required)
    _runout_and_mdk(pc, b, header, unit)


def _runout_and_mdk(pc: PageCells, b: Builder, header: oc.Band, unit: str) -> None:
    page = b.page_index + 1
    below = [band for band in pc.bands if band.top > header.bottom]
    fr = [band for band in below if band.cells and re.sub(r"\s+", "", _norm(pc.text(band.cells[0]))) == "fr"]
    if len(fr) != 1:
        b.result.warnings.append(f"KLN_RUNOUT_ROW_NOT_FOUND:p{page}")
        return
    fr_band = fr[0]
    cols = _column_map(header, fr_band)
    reading, grade = _value_and_grade(pc, cols.get(1, []), _cell(header, 1))
    limit, required = _value_and_grade(pc, cols.get(2, []), _cell(header, 2))
    if reading is not None:
        b.observation("FR", pc.text(fr_band.cells[0]), reading, unit=unit,
                      bound=_upper(limit.text if limit else None, unit), scope=ObservationScope.ALL_TEETH_SUMMARY,
                      flank=Flank.NA, measured_grade=grade, required_grade=required)
    rs = [band for band in below if abs(band.top - fr_band.bottom) <= 4 and band.cells
          and re.sub(r"\s+", "", _norm(pc.text(band.cells[0]))) == "rs"]
    rs_band = rs[0] if rs else None
    if rs_band is not None:
        reading, grade = _value_and_grade(pc, _column_map(header, rs_band).get(1, []), _cell(header, 1))
        if reading is not None:
            b.observation("RS", pc.text(rs_band.cells[0]), reading, unit=unit, bound=None,
                          scope=ObservationScope.ALL_TEETH_SUMMARY, flank=Flank.NA, measured_grade=grade)
    # Dimension over balls: "Soll a b" (Fr row) and "Ist x y z" (Rs row) in the right-hand block.
    soll = [c for c in fr_band.cells if _norm(pc.text(c)).startswith("soll")]
    ist = [c for c in (rs_band.cells if rs_band else ()) if _norm(pc.text(c)).startswith("ist")]
    if len(soll) != 1 or len(ist) != 1:
        b.result.warnings.append(f"KLN_MDK_NOT_FOUND:p{page}")
        return
    if "mdk" not in page_text_of(pc):
        b.result.notes.append(f"KLN_MDK_LABEL_NOT_CONFIRMED:p{page}")
    soll_values = [g.value(single_number=True) for g in pc.groups.get(soll[0], [])[1:]]
    limits = [to_decimal(c.text) for c in soll_values if c.state == oc.ACCEPTED]
    bound = None
    if len(soll_values) == 2 and len(limits) == 2 and None not in limits:
        lo, hi = min(limits), max(limits)  # type: ignore[type-var]
        bound = Bound(limit_type=LimitType.INTERVAL, lower=Quantity.of(lo, "mm"), upper=Quantity.of(hi, "mm"))
        b.result.notes.append(f"KLN_MDK_SOLL_READ_AS_LIMITS:p{page}")
    else:
        b.result.warnings.append(f"KLN_MDK_LIMITS_NOT_READ:p{page}")
    b.result.notes.append(f"KLN_UNIT_FROM_LAYOUT:p{page}:MdK:mm")
    for i, group in enumerate(pc.groups.get(ist[0], [])[1:], start=1):
        reading = Reading(group.value(single_number=True), (group.box,), None, group.faint)
        b.observation("MDK", "MdK Ist", reading, unit="mm", bound=bound, scope=ObservationScope.FEATURE,
                      flank=Flank.NA, characteristic_id=f"MDK#{i}")


def page_text_of(pc: PageCells) -> str:
    return " ".join(_norm(t.text) for t in pc.general.values())


# -- bevel: Tooth to Tooth ----------------------------------------------------------
BEVEL_HEADER = (("3965",), ("actual",), ("qual",), ("perm",), ("qual",), ("actual",), ("qual",), ("perm",), ("qual",))
BEVEL_ROWS = [("B_FP_MAX", re.compile(r"(?<!total)indexerror.{0,6}max")), ("B_FU_MAX", re.compile(r"spacingerror")),
              ("B_RP", re.compile(r"rangeofpitch")), ("B_FP", re.compile(r"otalindexerror(?!over)")),
              ("B_FP_Z8", re.compile(r"indexerrorover")), ("B_RUNOUT_CALC", re.compile(r"calculated.*out"))]


def read_bevel(source: SourceContext, pc: PageCells, b: Builder) -> None:
    page = b.page_index + 1
    headers = [band for band in pc.bands if _header_matches(pc, band, BEVEL_HEADER)]
    if len(headers) != 1:
        b.result.warnings.append(f"KLN_TABLE_HEADER_NOT_FOUND:p{page}:{len(headers)}")
        return
    header = headers[0]
    above = [band for band in pc.bands if abs(band.bottom - header.top) <= 4]
    sides = [pc.text(c) for c in above[0].cells] if above else []
    if (len(sides) != 3 or not re.search(r"l[ec]ft\s*side", _norm(sides[1]))
            or not re.search(r"r.{1,2}ght\s*side", _norm(sides[2]))):
        b.result.warnings.append(f"KLN_FLANK_HEADING_NOT_READ:p{page}")
        return
    unit = "um"  # the table prints no unit; the sheet's charts are in µm (layout knowledge)
    b.result.notes.append(f"KLN_UNIT_FROM_LAYOUT:p{page}:tooth-to-tooth:um")
    rows = pc.rows_after(header)
    found = identify_rows([pc.text(r.cells[0]) for r in rows], BEVEL_ROWS, fold=True)
    if found is None:
        b.result.warnings.append(f"KLN_TABLE_ROWS_MISMATCH:p{page}:tooth-to-tooth:{len(rows)}")
    else:
        ids, unconfirmed = found
        b.result.notes += [f"KLN_ROW_LABEL_UNCONFIRMED:p{page}:{pid}" for pid in unconfirmed]
        for row, pid in zip(rows, ids, strict=True):
            cols = _column_map(header, row)
            for flank, raw, (vcol, qcol, pcol, rcol) in ((Flank.LEFT, sides[1], (1, 2, 3, 4)),
                                                         (Flank.RIGHT, sides[2], (5, 6, 7, 8))):
                _bevel_value(pc, b, pid, pc.text(row.cells[0]), cols, (vcol, qcol, pcol, rcol), unit, flank, raw)
    for pid, pattern in (("B_FR", "pitchlinerunout"), ("B_RS", "variationoftooththickness")):
        hits = [band for band in pc.bands if band.top > header.bottom and band.cells
                and pattern in re.sub(r"\s+", "", _norm(pc.text(band.cells[0])))]
        if len(hits) != 1:
            b.result.warnings.append(f"KLN_ROW_NOT_FOUND:p{page}:{pid}")
            continue
        cols = _column_map(header, hits[0])
        _bevel_value(pc, b, pid, pc.text(hits[0].cells[0]), cols, (1, 2, 3, 4), unit, Flank.NA, None)


def _bevel_value(pc: PageCells, b: Builder, pid: str, label: str, cols: dict[int, list[oc.Cell]],
                 columns: tuple[int, int, int, int], unit: str, flank: Flank, raw: str | None) -> None:
    vcol, qcol, pcol, rcol = columns
    reading = read_value(_groups(pc, cols.get(vcol, [])))
    if reading is None:
        return
    grade = _groups(pc, cols.get(qcol, []))
    perm = read_value(_groups(pc, cols.get(pcol, [])))
    required = _groups(pc, cols.get(rcol, []))
    bound = _upper(perm.text if perm else None, unit)  # "Perm." = permissible maximum
    if perm is not None and bound is None:
        b.result.warnings.append(f"KLN_TOLERANCE_NOT_READ:p{b.page_index + 1}:{pid}:{flank.value[0]}")
    b.observation(pid, label, reading, unit=unit, bound=bound,
                  scope=ObservationScope.FLANK_SUMMARY if flank is not Flank.NA else ObservationScope.ALL_TEETH_SUMMARY,
                  flank=flank, flank_raw=raw, measured_grade=_grade(grade[0]) if len(grade) == 1 else None,
                  required_grade=_grade(required[0]) if len(required) == 1 else None)


# -- adapter -------------------------------------------------------------------------
_READERS: dict[str, tuple[Callable[[SourceContext, PageCells, Builder], None], str]] = {
    PAGE_PROFILE_HELIX: (read_profile_helix, "DIN 3962"),
    PAGE_PITCH: (read_pitch, "DIN 3962"),
    PAGE_BEVEL_T2T: (read_bevel, "DIN 3965"),
}


class KlingelnbergAdapter(VendorAdapter):
    """Layout-recognised Klingelnberg sheets (candidate reader, not production-validated)."""

    adapter_id = "klingelnberg"
    vendor_name = VENDOR_NAME
    version = PARSER_VERSION

    def probe(self, pdf: PdfText) -> ProbeResult:
        template = _template([classify_page(p) for p in pdf.pages])
        if template is None:
            return ProbeResult(False)
        return ProbeResult(True, layout=template, vendor=VENDOR_NAME)

    def extract(self, pdf: PdfText, document_id: UUID) -> Extraction:
        return self.extract_with_source(pdf, document_id, None)

    def extract_with_source(self, pdf: PdfText, document_id: UUID, source: SourceContext | None) -> Extraction:
        kinds = [classify_page(p) for p in pdf.pages]
        template = _template(kinds)
        if template is None:
            raise UnsupportedDocument(UnsupportedCode.UNKNOWN_LAYOUT)
        if source is None or source.engine is None:
            raise UnsupportedDocument(UnsupportedCode.OCR_UNAVAILABLE, "the sheet tables are read from page images")
        result = PageResult()
        for index, kind in enumerate(kinds):
            if kind is None:
                result.notes.append(f"KLN_PAGE_NOT_RECOGNISED:p{index + 1}")
                continue
            reader, standard = _READERS[kind]
            pc = PageCells.read(source, index)
            builder = Builder(document_id, index, pc, standard, result, pdf.pages[index])
            before = len(result.observations)
            reader(source, pc, builder)
            result.notes.append(f"KLN_PAGE:p{index + 1}:{kind}:{pc.raster.source}:{len(result.observations) - before}")
        result.warnings = list(dict.fromkeys(result.warnings))
        notes = tuple(dict.fromkeys(("KLN_CANDIDATE_TEMPLATE_NOT_PRODUCTION_VALIDATED", *result.notes,
                                     *result.warnings)))
        info = ReportInfo(adapter_id=self.adapter_id, adapter_version=self.version, layout=template,
                          language="de" if template == TEMPLATE_CYL else "en", vendor=VENDOR_NAME,
                          part_number_raw=None, synthetic_format=False, coverage_notes=notes)
        return Extraction(tuple(result.observations), CoverageSpec(coverage_verified=False), DeviceVerdict.UNKNOWN,
                          info, tuple(result.warnings))
