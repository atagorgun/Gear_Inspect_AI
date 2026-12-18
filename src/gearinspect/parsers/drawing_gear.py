"""Reader for gear data tables on real technical drawings (Task 04C, CANDIDATE).

What it reads: gear parameter tables (label / value rows, EN/DE/TR labels), the general
tolerance note and the units row printed in such a table, diameter dimensions printed
on the views (kept UNASSIGNED: never mapped to a gear parameter by guess), and figure
captions printed next to a drawing (kept as a separate source: CAPTION).

Recognition: a gear table is at least ``MIN_TABLE_ROWS`` stacked rows whose label is a
known gear parameter name. A table alone is not enough: the same drawing (page or image
region) must also show a drawing feature outside the table: a section view label such as
"A-A", a view scale in parentheses such as "(2:1)", or a title block (three or more
title-block words, one of them drawing-specific such as "Drawn" or "Revision"). A gear parameter named in article text never makes a drawing.

Several drawings on one page: every embedded drawing image and every gear table is its
own ``DrawingSheet``; values are never combined across sheets.

Sources and trust:
* text layer: words are read exactly; a value is READ (one exact reading);
* image drawings: the drawing region is rendered at ``OCR_DPI`` and read independently
  several times (full-region OCR in two page-segmentation modes, plus the value cell of
  every table row cut out and read at two scales). Equal values from two or more readings
  are AGREED, a value from one reading only is SINGLE_READING, and different values are a
  CONFLICT (no value is chosen, the readings are shown);
* every field stays a CANDIDATE: this reader is not validated for production use.

The reader contains no reference value and no tolerance rule. Fonts: some CAD exports
print the diameter and degree signs with a small symbol font whose text maps to ordinary
letters (e.g. "n" and "_"). A glyph of such a font (a font used for at most three
different characters on the page, none of them digits) next to a label or number is
treated as the diameter / degree sign the layout implies, with a note
(SYMBOL_GLYPH_ASSUMED_DIAMETER / SYMBOL_GLYPH_ASSUMED_DEGREE) that the UI shows.
"""

from __future__ import annotations

import io
import re
import statistics
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from decimal import Decimal
from uuid import UUID

from gearinspect.domain.enums import (
    DrawingConflictKind,
    DrawingSection,
    FieldReadState,
    GearType,
    ReferencePlane,
    ValueOrigin,
    VerificationState,
)
from gearinspect.domain.gear_data import effective_fields, refresh_derived
from gearinspect.domain.models import BBox, DrawingConflict, DrawingInfo, DrawingSheet, Evidence, GearDataField
from gearinspect.domain.quantities import Quantity, QuantityError

from .base import UnsupportedCode, UnsupportedDocument
from .drawing_synthetic import DrawingExtraction
from .gear_values import (
    CAPTION_START,
    DIAMETER_MARKS,
    LabelEntry,
    ParsedValue,
    caption_mentions,
    is_label_suffix,
    match_label,
    normalize_label,
    parse_value,
)
from .pdf_text import TEXT_LAYER, PdfText, _visible, extract_text, render_page_for_ocr

READER_ID = "drawing-gear-table"
READER_VERSION = "04c0.1-candidate"
LAYOUT = "GEAR_TABLE_GENERIC"
OCR_DPI = 600  # measured on the development drawings: 300 dpi lost whole table rows
PAGE_PSMS = (11, 3)  # sparse text / automatic layout: two independent page readings
CELL_PSM = 7  # one text line: the cut-out value cell
CELL_SCALES = (1, 2)
OCR_LANGUAGES = "eng+deu+tur"
OCR_METHOD = "OCR_TESSERACT"
MIN_TABLE_ROWS = 3
VALUE_GAP_FACTOR = 3.0  # value words end at a horizontal gap wider than this many text heights
FIRST_GAP_FACTOR = 25.0  # label-to-value gap of a table with a wide value column
CAPTION_REACH_PT = 60.0  # a caption starts at most this far below its drawing
_TITLE_WORDS = frozenset({"scale", "massstab", "olcek", "drawn", "gezeichnet", "cizen", "checked", "gepruft",
                          "kontrol", "approved", "sheet", "blatt", "revno", "revision", "rev", "edition",
                          "itemref", "quantity", "date", "datum", "tarih", "signature"})
# words only a drawing's title block has (a measurement report also prints date, sheet, checked)
_DRAWING_TITLE_WORDS = frozenset({"drawn", "gezeichnet", "cizen", "approved", "revno", "revision", "itemref"})
_SECTION_LABEL = re.compile(r"^[A-Z]\s?-\s?[A-Z](\(\d+:\d+\))?$")
# view scale in parentheses, e.g. "A-A(2:1)" or "B(5:1)"; a bare "13:47" may be a time of day
_SCALE_RATIO = re.compile(r"\(\d{1,3}:\d{1,3}\)")


# -- words ----------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class TW:
    """A word in visible-page points (top-left origin)."""

    text: str
    x0: float
    top: float
    x1: float
    bottom: float
    symbol: bool = False  # glyph of a small symbol font (text layer only)
    conf: float | None = None

    @property
    def h(self) -> float:
        return max(1.0, self.bottom - self.top)

    @property
    def cy(self) -> float:
        return (self.top + self.bottom) / 2


@dataclass
class Reading:
    method: str  # e.g. PDF_TEXT_LAYER, OCR_TESSERACT:psm11
    words: list[TW]


def text_layer_words(data: bytes, page_index: int) -> list[TW]:
    """Upright text-layer words, split at font changes; symbol-font glyphs flagged."""
    import pdfplumber

    with pdfplumber.open(io.BytesIO(data)) as pdf:
        page = pdf.pages[page_index]
        view, dx, dy, _w, _h = _visible(page)
        fonts: dict[str, set[str]] = {}
        for c in view.chars:
            if c["text"].strip():
                fonts.setdefault(c["fontname"], set()).add(c["text"])
        symbol_fonts = {f for f, glyphs in fonts.items()
                        if len(glyphs) <= 3 and not any(g.isdigit() for g in glyphs) and len(fonts) > 1}
        out = []
        for w in view.extract_words(keep_blank_chars=False, use_text_flow=False, extra_attrs=["fontname"]):
            if not w.get("upright", True):
                continue
            out.append(TW(w["text"], float(w["x0"]) - float(dx), float(w["top"]) - float(dy),
                          float(w["x1"]) - float(dx), float(w["bottom"]) - float(dy),
                          symbol=w["fontname"] in symbol_fonts))
        return out


# -- rows and tables --------------------------------------------------------------------------
@dataclass
class Row:
    entry: LabelEntry
    label: list[TW]
    suffix: list[TW]
    value: list[TW]
    diameter_mark: bool
    symbol_suffix: bool
    notes: list[str] = field(default_factory=list)

    @property
    def key(self) -> str:
        return self.entry.key

    @property
    def plane(self) -> ReferencePlane:
        return self.entry.plane

    @property
    def raw_label(self) -> str:
        return " ".join(w.text for w in self.label + self.suffix)

    @property
    def raw_value(self) -> str:
        return " ".join(w.text for w in self.value if not w.symbol)

    @property
    def top(self) -> float:
        return min(w.top for w in self.label)

    @property
    def bottom(self) -> float:
        return max(w.bottom for w in self.label)

    @property
    def h(self) -> float:
        return statistics.median(w.h for w in self.label)

    @property
    def cy(self) -> float:
        return (self.top + self.bottom) / 2

    def words(self) -> list[TW]:
        return self.label + self.suffix + self.value


TALL_FACTOR = 1.8  # a word this many times taller than the median is a symbol glyph or ruling remnant
ROW_SPLIT = 0.45  # text heights between word centres that start a new row


def visual_rows(words: list[TW]) -> list[list[TW]]:
    """Words grouped into rows by their vertical centres (one-dimensional clustering).

    A new row starts where the next centre is more than ``ROW_SPLIT`` text heights below the
    previous one. Unusually tall boxes (symbol glyphs with a large font ascent, OCR'd ruling
    remnants) do not take part in forming rows; each joins the row nearest to its centre.
    """
    if not words:
        return []
    median_h = statistics.median(w.h for w in words)
    normal = sorted((w for w in words if w.h <= TALL_FACTOR * median_h), key=lambda w: w.cy)
    tall = [w for w in words if w.h > TALL_FACTOR * median_h]
    rows: list[list[TW]] = []
    for w in normal:
        if rows and w.cy - rows[-1][-1].cy <= ROW_SPLIT * median_h:
            rows[-1].append(w)
        else:
            rows.append([w])
    centres = [statistics.mean(x.cy for x in r) for r in rows]
    for w in tall:
        if not rows:
            break
        i = min(range(len(rows)), key=lambda i: abs(centres[i] - w.cy))
        if abs(centres[i] - w.cy) <= median_h:
            rows[i].append(w)
    return [sorted(r, key=lambda w: w.x0) for r in rows]


def find_rows(words: list[TW]) -> list[Row]:
    """Label/value rows of gear parameters anywhere in ``words``."""
    out: list[Row] = []
    for line in visual_rows(words):
        i = 0
        while i < len(line):
            match = match_label([w.text for w in line[i:]])
            if match is None or line[i].symbol:
                i += 1
                continue
            entry, used = match
            label = line[i:i + used]
            j = i + used
            suffix: list[TW] = []
            while j < len(line) and (line[j].symbol or is_label_suffix(line[j].text)
                                     or line[j].text in DIAMETER_MARKS):
                suffix.append(line[j])
                j += 1
            h = statistics.median(w.h for w in label)
            value: list[TW] = []
            prev = (suffix or label)[-1]
            while j < len(line):
                w = line[j]
                if w.x0 - prev.x1 > (VALUE_GAP_FACTOR if value else FIRST_GAP_FACTOR) * h:
                    break
                if value and match_label([x.text for x in line[j:]]) is not None:
                    break
                value.append(w)
                prev = w
                j += 1
            notes: list[str] = []
            mark = any(w.text in DIAMETER_MARKS for w in suffix) or bool(value and value[0].text[:1] in DIAMETER_MARKS)
            if not mark and any(w.symbol for w in suffix):
                mark = True
                notes.append("SYMBOL_GLYPH_ASSUMED_DIAMETER")
            if entry.needs_diameter_mark and not mark:
                i += 1
                continue
            symbol_suffix = bool(value and value[-1].symbol)
            out.append(Row(entry, label, suffix, value, mark, symbol_suffix, notes))
            i = j
    return out


def _span(row: Row) -> tuple[float, float]:
    ws = row.words()
    return min(w.x0 for w in ws), max(w.x1 for w in ws)


def find_tables(rows: list[Row]) -> list[list[Row]]:
    """Clusters of at least MIN_TABLE_ROWS rows stacked closely and overlapping horizontally."""
    clusters: list[list[Row]] = []
    for row in sorted(rows, key=lambda r: r.top):
        x0, x1 = _span(row)
        for c in clusters:
            last = c[-1]
            cx0 = min(_span(r)[0] for r in c)
            cx1 = max(_span(r)[1] for r in c)
            if row.top - last.bottom <= 3.5 * max(row.h, last.h) and min(x1, cx1) > max(x0, cx0):
                c.append(row)
                break
        else:
            clusters.append([row])
    return [c for c in clusters if len(c) >= MIN_TABLE_ROWS]


def _box(words: list[TW]) -> tuple[float, float, float, float]:
    return min(w.x0 for w in words), min(w.top for w in words), max(w.x1 for w in words), max(w.bottom for w in words)


def drawing_indicators(words: list[TW]) -> list[str]:
    """Drawing features found among ``words`` (which must not include table words)."""
    found: list[str] = []
    title = {normalize_label(w.text) for w in words} & _TITLE_WORDS
    if len(title) >= 3 and title & _DRAWING_TITLE_WORDS:
        found.append("TITLE_BLOCK_WORDS")
    if any(_SECTION_LABEL.match(w.text) for w in words):
        found.append("SECTION_VIEW_LABEL")
    if any(_SCALE_RATIO.search(w.text) for w in words):
        found.append("SCALE_RATIO")
    return found


# -- OCR ----------------------------------------------------------------------------------------
class _Ocr:
    """High-resolution renders of the pages and the OCR readings of drawing regions."""

    def __init__(self, data: bytes, engine: object, cancel: Callable[[], bool] | None) -> None:
        self.data = data
        self.engine = engine
        self.cancel = cancel
        self._renders: dict[int, tuple[object, int]] = {}

    def image(self, page_index: int):  # type: ignore[no-untyped-def]
        from PIL import Image

        if page_index not in self._renders:
            png, dpi = render_page_for_ocr(self.data, page_index, dpi=OCR_DPI)
            self._renders[page_index] = (Image.open(io.BytesIO(png)).convert("L"), dpi)
        return self._renders[page_index]

    def _check(self) -> None:
        if self.cancel is not None and self.cancel():
            from gearinspect.ocr.tesseract import OcrCancelled

            raise OcrCancelled()

    def region_readings(self, page_index: int, region: tuple[float, float, float, float]) -> list[Reading]:
        from gearinspect.ocr.tesseract import recognize_batch

        image, dpi = self.image(page_index)
        k = dpi / 72.0
        x0, top, x1, bottom = region
        px = (max(0, int(x0 * k)), max(0, int(top * k)), min(image.width, int(x1 * k) + 1),
              min(image.height, int(bottom * k) + 1))
        crop = image.crop(px)
        buf = io.BytesIO()
        crop.save(buf, format="PNG")
        out = []
        for psm in PAGE_PSMS:
            self._check()
            (page,) = recognize_batch(self.engine, [buf.getvalue()], languages=OCR_LANGUAGES, psm=psm,  # type: ignore[arg-type]
                                      dpi=dpi, cancel=self.cancel)
            words = [TW(w.text, (px[0] + w.left) / k, (px[1] + w.top) / k, (px[0] + w.left + w.width) / k,
                        (px[1] + w.top + w.height) / k, conf=float(w.confidence)) for w in page.words]
            out.append(Reading(f"{OCR_METHOD}:psm{psm}", words))
        return out

    def cell_readings(self, page_index: int, boxes: list[tuple[float, float, float, float]]) -> list[list[str]]:
        """For each box: the text read at every CELL_SCALES scale (rulings removed first)."""
        from PIL import Image, ImageOps

        from gearinspect.ocr.tesseract import recognize_batch

        image, dpi = self.image(page_index)
        k = dpi / 72.0
        pngs: list[bytes] = []
        for x0, top, x1, bottom in boxes:
            crop = _unrule(image.crop((int(x0 * k), int(top * k), int(x1 * k) + 1, int(bottom * k) + 1)))
            for scale in CELL_SCALES:
                c = crop if scale == 1 else crop.resize((crop.width * scale, crop.height * scale),
                                                        Image.Resampling.LANCZOS)
                c = ImageOps.expand(c, border=40, fill=255)
                buf = io.BytesIO()
                c.save(buf, format="PNG")
                pngs.append(buf.getvalue())
        self._check()
        pages = recognize_batch(self.engine, pngs, languages=OCR_LANGUAGES, psm=CELL_PSM, dpi=dpi,  # type: ignore[arg-type]
                                cancel=self.cancel) if pngs else []
        texts = [" ".join(w.text for w in sorted(p.words, key=lambda w: (w.line_key, w.left))) for p in pages]
        n = len(CELL_SCALES)
        return [texts[i * n:(i + 1) * n] for i in range(len(boxes))]


def _unrule(crop):  # type: ignore[no-untyped-def]
    """Paint table rulings white: pixel rows/columns that are mostly ink across the crop."""
    crop = crop.copy()
    px = crop.load()
    w, h = crop.size
    for y in range(h):
        if sum(1 for x in range(w) if px[x, y] < 160) > 0.8 * w:
            for x in range(w):
                px[x, y] = 255
    for x in range(w):  # a glyph stroke is shorter than the crop (which has a margin above and below)
        if sum(1 for y in range(h) if px[x, y] < 160) > 0.85 * h:
            for y in range(h):
                px[x, y] = 255
    return crop


# -- reader -------------------------------------------------------------------------------------
@dataclass
class _Slot:
    """One table row across readings: its label and every reading of its value."""

    key: str
    plane: ReferencePlane
    rows: list[tuple[str, Row]]  # (method, row)
    cell_texts: list[tuple[str, str]] = field(default_factory=list)  # (method, text)

    @property
    def ref(self) -> Row:
        return self.rows[0][1]


@dataclass
class _Sheet:
    sheet: DrawingSheet
    fields: list[GearDataField]
    conflicts: list[DrawingConflict]
    indicators: list[str]


class GearDrawingReader:
    reader_id = READER_ID
    version = READER_VERSION

    def extract(self, data: bytes, document_id: UUID, *, engine: object | None = None,
                cancel: Callable[[], bool] | None = None, pdf: PdfText | None = None) -> DrawingExtraction:
        """Read every gear-table drawing of the document (raises UnsupportedDocument if none)."""
        started = time.monotonic()
        pdf = pdf or extract_text(data)
        warnings: list[str] = []
        ocr = _Ocr(data, engine, cancel) if engine is not None else None
        sheets: list[_Sheet] = []
        for page in pdf.pages:
            text_words = text_layer_words(data, page.index) if page.words else []
            regions = list(page.unread_regions) if page.words else (
                [(Decimal(0), Decimal(0), page.width, page.height)])
            # text-layer drawings
            if text_words:
                sheets += self._text_sheets(page.index, text_words, document_id, len(sheets), warnings)
            # image drawings (scanned / pasted): read each region on its own
            for region in regions:
                if ocr is None:
                    warnings.append(f"OCR_UNAVAILABLE:p{page.index + 1}")
                    continue
                box = tuple(float(v) for v in region)
                sheet = self._image_sheet(page.index, box, ocr, document_id,  # type: ignore[arg-type]
                                          sum(1 for s in sheets if s.sheet.page_index == page.index), warnings)
                if sheet is not None:
                    self._attach_captions(sheet, text_words, document_id)
                    sheets.append(sheet)
        sheets = [s for s in sheets if s.indicators]
        if not sheets:
            if any(w.startswith("OCR_UNAVAILABLE") for w in warnings):
                raise UnsupportedDocument(UnsupportedCode.OCR_UNAVAILABLE, "drawing image needs OCR")
            raise UnsupportedDocument(UnsupportedCode.UNKNOWN_LAYOUT, "no gear data table on a drawing")
        fields = [f for s in sheets for f in s.fields]
        conflicts = [c for s in sheets for c in s.conflicts]
        units = next((f.text_value for f in fields if f.key == "units" and f.text_value), None)
        info = DrawingInfo(
            document_id=document_id, adapter_id=READER_ID, adapter_version=READER_VERSION, layout=LAYOUT,
            part_number_raw=None, revision_raw=None, units_raw=units, gear_type=_gear_type(fields),
            synthetic_format=False, coverage_verified=False,
            notes=(f"READ_TIME_MS:{int((time.monotonic() - started) * 1000)}",),
            warnings=tuple(dict.fromkeys(warnings)) + ("READER_CANDIDATE_NOT_VALIDATED",),
            sheets=tuple(s.sheet for s in sheets), gear_data=tuple(fields), conflicts=tuple(conflicts),
        )
        info = refresh_derived(info)
        return DrawingExtraction(info, (), info.warnings)

    # -- text layer ---------------------------------------------------------------------------
    def _text_sheets(self, page_index: int, words: list[TW], document_id: UUID, start: int,
                     warnings: list[str]) -> list[_Sheet]:
        tables = find_tables(find_rows(words))
        out: list[_Sheet] = []
        table_words = {id(w) for t in tables for r in t for w in r.words()}
        others = [w for w in words if id(w) not in table_words]
        indicators = drawing_indicators(others)
        dims = _diameter_dimensions(others)
        for n, table in enumerate(tables):
            bbox = None
            if len(tables) > 1:
                bx = _box([w for r in table for w in r.words()])
                bbox = BBox(x0=_d(bx[0]), y0=_d(bx[1]), x1=_d(bx[2]), y1=_d(bx[3]))
                warnings.append(f"SEVERAL_TABLES_ON_PAGE:p{page_index + 1}")
            sheet = DrawingSheet(page_index=page_index, index_on_page=start + n, bbox=bbox, source=TEXT_LAYER)
            slots = [_Slot(r.key, r.plane, [(TEXT_LAYER, r)]) for r in table]
            fields, conflicts = self._fields(sheet, slots, document_id, ocr=False)
            if len(tables) == 1:  # dimensions belong to the only drawing of the page
                fields += [self._dimension_field(sheet, d, fields, document_id) for d in dims]
            out.append(_Sheet(sheet, fields, conflicts, list(indicators)))
        if not indicators and tables:
            warnings.append(f"GEAR_TABLE_WITHOUT_DRAWING:p{page_index + 1}")
        return out

    # -- image regions ------------------------------------------------------------------------
    def _image_sheet(self, page_index: int, region: tuple[float, float, float, float], ocr: _Ocr,
                     document_id: UUID, index_on_page: int, warnings: list[str]) -> _Sheet | None:
        readings = ocr.region_readings(page_index, region)
        slots: list[_Slot] = []
        table_words: set[int] = set()
        for reading in readings:
            for table in find_tables(find_rows(reading.words)):
                for row in table:
                    table_words.update(id(w) for w in row.words())
                    slot = next((s for s in slots if s.key == row.key and s.plane is row.plane
                                 and abs(s.ref.cy - row.cy) <= 1.5 * max(s.ref.h, row.h)), None)
                    if slot is None:
                        slots.append(_Slot(row.key, row.plane, [(reading.method, row)]))
                    elif all(m != reading.method for m, _ in slot.rows):
                        slot.rows.append((reading.method, row))
        if len(slots) < MIN_TABLE_ROWS:
            return None
        indicators: list[str] = []
        for reading in readings:
            indicators += drawing_indicators([w for w in reading.words if id(w) not in table_words])
        indicators = list(dict.fromkeys(indicators))
        if not indicators:
            warnings.append(f"GEAR_TABLE_WITHOUT_DRAWING:p{page_index + 1}")
        # value cells cut out and read again, at two scales
        values = [w for s in slots for _, r in s.rows for w in r.value if w.h <= TALL_FACTOR * r.h]
        vx1 = max((w.x1 for w in values), default=0.0)
        # value column: where most value words start (rulings and noise left of it are not read)
        starts = [w.x0 for s in slots for _, r in s.rows for w in r.value[:1]
                  if w.h <= TALL_FACTOR * r.h and w.text[:1].isalnum()]
        vx0 = min(starts) if starts else None
        boxes = []
        for s in slots:
            label_x1 = max(w.x1 for _, r in s.rows for w in r.label + r.suffix)
            h = s.ref.h
            right = min(max(vx1, label_x1 + 8 * h) + 1.0 * h, region[2])
            left = label_x1 + 0.4 * h
            if vx0 is not None and vx0 - 0.6 * h > left:
                left = vx0 - 0.6 * h
            left = min(left, right - h)
            boxes.append((left, s.ref.top - 0.35 * h, right, s.ref.bottom + 0.35 * h))
        for s, texts in zip(slots, ocr.cell_readings(page_index, boxes), strict=True):
            s.cell_texts = [(f"{OCR_METHOD}:cell-x{scale}", t) for scale, t in zip(CELL_SCALES, texts, strict=True)]
        x0, top, x1, bottom = region
        sheet = DrawingSheet(page_index=page_index, index_on_page=index_on_page,
                             bbox=BBox(x0=_d(x0), y0=_d(top), x1=_d(x1), y1=_d(bottom)), source=OCR_METHOD)
        slots.sort(key=lambda s: s.ref.top)
        fields, conflicts = self._fields(sheet, slots, document_id, ocr=True)
        return _Sheet(sheet, fields, conflicts, indicators)

    # -- fields -------------------------------------------------------------------------------
    def _fields(self, sheet: DrawingSheet, slots: list[_Slot], document_id: UUID, *,
                ocr: bool) -> tuple[list[GearDataField], list[DrawingConflict]]:
        fields: list[GearDataField] = []
        conflicts: list[DrawingConflict] = []
        units_slot = next((s for s in slots if s.key == "units"), None)
        units_row = None
        if units_slot is not None:
            f = self._field(sheet, units_slot, document_id, None, ocr)
            fields.append(f)
            units_row = f.text_value if f.read_state is not FieldReadState.CONFLICT else None
        for s in slots:
            if s is units_slot:
                continue
            f = self._field(sheet, s, document_id, units_row, ocr)
            fields.append(f)
            if f.read_state is FieldReadState.CONFLICT:
                conflicts.append(DrawingConflict(key=f.key, kind=DrawingConflictKind.OCR_DISAGREEMENT,
                                                 field_ids=(f.id,), sheet_id=sheet.id,
                                                 detail=" | ".join(f.readings)))
        # the same parameter twice in one table with different values
        seen: dict[tuple[str, ReferencePlane], GearDataField] = {}
        for f in fields:
            k = (f.key, f.plane)
            if k in seen and _comparable(seen[k]) != _comparable(f):
                conflicts.append(DrawingConflict(key=f.key, kind=DrawingConflictKind.DUPLICATE_VALUE,
                                                 field_ids=(seen[k].id, f.id), sheet_id=sheet.id,
                                                 detail=f"{seen[k].raw_value} | {f.raw_value}"))
            seen.setdefault(k, f)
        return fields, conflicts

    def _field(self, sheet: DrawingSheet, slot: _Slot, document_id: UUID, units_row: str | None,
               ocr: bool) -> GearDataField:
        parsed: list[tuple[str, str, ParsedValue, Row | None]] = []
        for method, row in slot.rows:
            parsed.append((method, row.raw_value, parse_value(row.raw_value, slot.key, units_row=units_row,
                                                              symbol_suffix=row.symbol_suffix,
                                                              diameter_mark=row.diameter_mark), row))
        for method, text in slot.cell_texts:
            parsed.append((method, text, parse_value(text, slot.key, units_row=units_row), None))
        valid = [p for p in parsed if p[2].comparable() is not None]
        distinct = list(dict.fromkeys(p[2].comparable() for p in valid))
        ref = slot.ref
        readings = tuple(f"{m}: {t}" for m, t, _, _ in parsed)
        notes = list(dict.fromkeys(n for _, _, _, r in parsed if r is not None for n in r.notes))
        if len(distinct) > 1:
            state, chosen = FieldReadState.CONFLICT, None
        elif len(distinct) == 1:
            chosen = valid[0]
            state = FieldReadState.READ if not ocr else (
                FieldReadState.AGREED if len(valid) >= 2 else FieldReadState.SINGLE_READING)
        else:
            chosen = None
            state = (FieldReadState.UNIT_UNKNOWN if any(p[2].read_state is FieldReadState.UNIT_UNKNOWN
                                                        for p in parsed) else FieldReadState.UNREADABLE)
        source_row = chosen[3] if chosen is not None and chosen[3] is not None else ref
        ev_words = source_row.words() if chosen is not None and chosen[3] is not None else ref.label + ref.suffix
        method = chosen[0] if chosen is not None else slot.rows[0][0]
        confs = [w.conf for w in ev_words if w.conf is not None]
        evidence = Evidence(
            document_id=document_id, page_index=sheet.page_index,
            original_text=f"{ref.raw_label} {chosen[1] if chosen is not None else ref.raw_value}".strip(),
            extraction_method=method, parser_version=READER_VERSION, bbox=_bbox(ev_words),
            confidence=Decimal(str(round(min(confs), 3))) if confs else None)
        verification = {FieldReadState.CONFLICT: VerificationState.CONFLICT,
                        FieldReadState.UNREADABLE: VerificationState.UNREADABLE}.get(state,
                                                                                     VerificationState.CANDIDATE)
        pv = chosen[2] if chosen is not None else ParsedValue(state)
        return GearDataField(
            key=slot.key, sheet_id=sheet.id, section=DrawingSection.GEAR_TABLE, origin=ValueOrigin.DIRECT_READ,
            read_state=state, raw_label=ref.raw_label, raw_value=chosen[1] if chosen is not None else ref.raw_value,
            raw_unit=pv.raw_unit, value=pv.value, text_value=pv.text_value, plane=slot.plane,
            tolerance_kind=pv.tolerance_kind, tolerance_raw=pv.tolerance_raw, tol_lower=pv.tol_lower,
            tol_upper=pv.tol_upper, limits=pv.limits, fit_raw=pv.fit_raw, standard_raw=pv.standard_raw,
            verification_state=verification, confidence=evidence.confidence, evidence=(evidence,),
            readings=readings if ocr else (), notes=tuple(dict.fromkeys(notes + list(pv.notes))))

    def _dimension_field(self, sheet: DrawingSheet, dim: tuple[list[TW], str, list[str]],
                         fields: list[GearDataField], document_id: UUID) -> GearDataField:
        words, number, notes = dim
        units = next((f.text_value for f in fields if f.key == "units" and f.text_value), None)
        value = None
        state = FieldReadState.UNIT_UNKNOWN
        notes = list(notes) + ["NOT_ASSIGNED_TO_A_GEAR_PARAMETER"]
        if units == "mm":
            try:
                value = Quantity.of(number, "mm")
                state = FieldReadState.READ
                notes.append("UNIT_FROM_UNITS_ROW")
            except (QuantityError, ValueError):
                state = FieldReadState.UNREADABLE
        text = " ".join(w.text for w in words)
        ev = Evidence(document_id=document_id, page_index=sheet.page_index, original_text=text,
                      extraction_method=TEXT_LAYER, parser_version=READER_VERSION, bbox=_bbox(words))
        return GearDataField(key="diameter_dimension", sheet_id=sheet.id, section=DrawingSection.DIMENSION,
                             origin=ValueOrigin.DIRECT_READ, read_state=state, raw_value=text, value=value,
                             evidence=(ev,), notes=tuple(notes))

    # -- captions -----------------------------------------------------------------------------
    def _attach_captions(self, sheet: _Sheet, text_words: list[TW], document_id: UUID) -> None:
        if sheet.sheet.bbox is None or not text_words:
            return
        b = sheet.sheet.bbox
        x0, bottom, x1 = float(b.x0), float(b.y1), float(b.x1)
        lines = [ln for ln in visual_rows(text_words)
                 if bottom - 5 <= ln[0].top <= bottom + CAPTION_REACH_PT
                 and min(x1, max(w.x1 for w in ln)) > max(x0, min(w.x0 for w in ln))]
        caption = next((ln for ln in lines if CAPTION_START.match(" ".join(w.text for w in ln))), None)
        if caption is None:
            return
        text = " ".join(w.text for w in caption)
        ev = Evidence(document_id=document_id, page_index=sheet.sheet.page_index, original_text=text,
                      extraction_method=TEXT_LAYER, parser_version=READER_VERSION, bbox=_bbox(caption))
        sheet.sheet = replace(sheet.sheet, label=text)
        cap = GearDataField(key="caption", sheet_id=sheet.sheet.id, section=DrawingSection.CAPTION,
                            origin=ValueOrigin.DIRECT_READ, read_state=FieldReadState.READ, raw_value=text,
                            text_value=text, evidence=(ev,), notes=("DOCUMENT_TEXT_NOT_DRAWING",))
        sheet.fields.append(cap)
        sheet.fields[:] = [replace(f, sheet_id=sheet.sheet.id) for f in sheet.fields]
        sheet.conflicts[:] = [replace(c, sheet_id=sheet.sheet.id) for c in sheet.conflicts]
        for key, number in caption_mentions(text):
            parsed = parse_value(number, key)
            mention = GearDataField(
                key=key, sheet_id=sheet.sheet.id, section=DrawingSection.CAPTION, origin=ValueOrigin.DIRECT_READ,
                read_state=parsed.read_state, raw_label=text, raw_value=number, value=parsed.value, evidence=(ev,),
                notes=tuple(parsed.notes) + ("DOCUMENT_TEXT_NOT_DRAWING",))
            sheet.fields.append(mention)
            table = [f for f in sheet.fields if f.key == key and f.section is DrawingSection.GEAR_TABLE
                     and f.value is not None]
            for t in table:
                if mention.value is not None and t.value != mention.value:
                    sheet.conflicts.append(DrawingConflict(
                        key=key, kind=DrawingConflictKind.SOURCE_DISAGREEMENT, field_ids=(t.id, mention.id),
                        sheet_id=sheet.sheet.id,
                        detail=f"gear table: {t.raw_value} | caption: {number} ({text})"))


def _diameter_dimensions(words: list[TW]) -> list[tuple[list[TW], str, list[str]]]:
    """Diameter dimensions on the views: "Ø12" or a symbol glyph directly before a number."""
    out = []
    for line in visual_rows(words):
        for i, w in enumerate(line):
            m = re.fullmatch(r"[øØ⌀∅]\s?(\d+(?:\.\d+)?)", w.text)
            if m:
                out.append(([w], m.group(1), []))
                continue
            if w.symbol and i + 1 < len(line):
                nxt = line[i + 1]
                if re.fullmatch(r"\d+(?:\.\d+)?", nxt.text) and nxt.x0 - w.x1 <= 0.5 * w.h:
                    out.append(([w, nxt], nxt.text, ["SYMBOL_GLYPH_ASSUMED_DIAMETER"]))
    return out


def _comparable(f: GearDataField) -> object:
    return (f.value, f.text_value, f.tolerance_raw, f.read_state.value)


def _gear_type(fields: list[GearDataField]) -> GearType:
    """Only a stated combination gives a gear type; a spur gear of unstated body stays UNKNOWN."""
    forms = {f.text_value for f in fields if f.key == "gear_form" and f.text_value}
    bodies = {n.split(":", 1)[1] for f in fields if f.key == "gear_form" for n in f.notes
              if n.startswith("GEAR_BODY:")}
    if forms == {"BEVEL"}:
        return GearType.BEVEL
    if len(forms) == 1 and len(bodies) == 1:
        form, body = forms.pop(), bodies.pop()
        return {("SPUR", "EXTERNAL"): GearType.SPUR_EXTERNAL, ("SPUR", "INTERNAL"): GearType.SPUR_INTERNAL,
                ("HELICAL", "EXTERNAL"): GearType.HELICAL_EXTERNAL,
                ("HELICAL", "INTERNAL"): GearType.HELICAL_INTERNAL}.get((form, body), GearType.UNKNOWN)
    return GearType.UNKNOWN


def _d(v: float) -> Decimal:
    return Decimal(str(round(v, 2)))


def _bbox(words: list[TW]) -> BBox | None:
    if not words:
        return None
    x0, top, x1, bottom = _box(words)
    return BBox(x0=_d(x0), y0=_d(top), x1=_d(x1), y1=_d(bottom))


def table_fields(info: DrawingInfo) -> list[GearDataField]:
    return [f for f in effective_fields(info) if f.section is DrawingSection.GEAR_TABLE]


__all__ = ["GearDrawingReader", "LAYOUT", "READER_ID", "READER_VERSION", "find_rows", "find_tables"]
