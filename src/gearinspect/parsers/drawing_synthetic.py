"""Drawing readers. Only the SYNTHETIC ``GI-SYNTH-DRW-1`` format has a validated reader.

Real drawings (company title blocks, gear tables, DWG) are not supported until
authorized samples validate a reader: they fail with ``UNKNOWN_LAYOUT``. Every
requirement keeps its source evidence (page, region, printed text). A cell that
cannot be read exactly is never guessed: the requirement stays CANDIDATE (or
loses its bound) and therefore cannot support an automatic OK.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, replace
from uuid import UUID

from gearinspect.domain.enums import (
    Flank,
    GearType,
    LimitType,
    RequirementOrigin,
    RequirementScope,
    ValueKind,
    VerificationState,
)
from gearinspect.domain.models import BBox, Bound, DrawingInfo, Evidence, Requirement, RuleRef
from gearinspect.domain.quantities import Quantity, QuantityError
from gearinspect.synthetic import drawing_format as fmt

from .base import UnsupportedCode, UnsupportedDocument
from .dictionary import normalize_text
from .pdf_text import Line, PageText, PdfText, Word

COLUMN_SLACK = 5


@dataclass(frozen=True, slots=True)
class DrawingExtraction:
    info: DrawingInfo
    requirements: tuple[Requirement, ...]
    warnings: tuple[str, ...]


def is_synthetic_drawing(pdf: PdfText) -> bool:
    return bool(pdf.pages) and any(line.text == fmt.MARKER for line in pdf.pages[0].lines())


def requirement_key(parameter: str, flank_text: str | None, row_text: str) -> str:
    """Stable key for the same requirement content of the same drawing (used to reuse confirmations)."""
    digest = hashlib.sha256(row_text.encode("utf-8")).hexdigest()[:12]
    return f"{parameter}|{flank_text or '?'}|{digest}"


def parse_basis(text: str) -> RuleRef:
    """``standard | edition | grade`` exactly; a missing part stays None (never inferred)."""
    parts = [p.strip() for p in text.split(fmt.BASIS_SEPARATOR.strip())]
    parts += [""] * (3 - len(parts))
    standard, edition, grade = (p if p and p != fmt.ABSENT else None for p in parts[:3])
    if len(parts) > 3:
        return RuleRef(raw_text=text)  # unexpected structure: nothing interpreted
    return RuleRef(raw_text=text, standard=standard, edition=edition, grade=grade)


class SyntheticDrawingReader:
    reader_id = "synthetic-gi-synth-drw-1"
    version = "1.0.0"

    def probe(self, pdf: PdfText) -> bool:
        if not pdf.pages:
            return False
        lines = [line.text for line in pdf.pages[0].lines()]
        return fmt.MARKER in lines and fmt.FORMAT_LINE in lines

    def extract(self, pdf: PdfText, document_id: UUID) -> DrawingExtraction:
        warnings: list[str] = []
        page = pdf.pages[0]
        language, header = self._header(page)
        if language is None or header is None:
            raise UnsupportedDocument(UnsupportedCode.UNKNOWN_LAYOUT, "no requirement table header")
        lang = fmt.LANGUAGES[language]
        if pdf.page_count != 1:
            warnings.append("PAGE_COUNT_UNEXPECTED")
        meta, meta_evidence = self._title_block(page, lang, document_id, header[0][1].top, warnings)

        rows: list[tuple[dict[str, Word | None], dict[str, str | None], bool, Line]] = []
        end_found = False
        columns = [(col, w.x0) for col, w in header]
        for line in page.lines():
            if line.top <= header[0][1].top + 2:
                continue
            if line.text == fmt.END_MARKER:
                end_found = True
                break
            if re.fullmatch(rf"{re.escape(str(lang['page']))} \d+/\d+", line.text):
                continue
            split = self._split(line, columns)
            if split is None:
                warnings.append("UNPARSED_LINE")
                continue
            rows.append((*split, line))
        if not end_found:
            warnings.append("END_MARKER_MISSING")

        gear_text = meta.get("gear_type")
        gear_type = GearType(gear_text) if gear_text in GearType.__members__ else GearType.UNKNOWN
        if gear_type is GearType.UNKNOWN:
            warnings.append("GEAR_TYPE_UNKNOWN")
        rule = parse_basis(meta["basis"]) if meta.get("basis") else None
        requirements = [self._requirement(cells, words, ambiguous, line, lang, language, page, document_id, rule,
                                          meta.get("units"), warnings)
                        for words, cells, ambiguous, line in rows]
        coverage = end_found and not any(w.startswith(("UNPARSED_LINE", "AMBIGUOUS_CELL", "PAGE_", "METADATA_"))
                                         for w in warnings)
        info = DrawingInfo(
            document_id=document_id, adapter_id=self.reader_id, adapter_version=self.version, layout=fmt.FORMAT_ID,
            part_number_raw=meta.get("part"), revision_raw=meta.get("revision"), units_raw=meta.get("units"),
            gear_type=gear_type, synthetic_format=True, coverage_verified=coverage, rule=rule,
            notes=tuple(meta.get("notes", ())), evidence=tuple(meta_evidence), warnings=tuple(warnings),
        )
        return DrawingExtraction(info, tuple(requirements), tuple(warnings))

    # -- parts ---------------------------------------------------------------------------
    @staticmethod
    def _header(page: PageText) -> tuple[str | None, list[tuple[str, Word]] | None]:
        for line in page.lines():
            texts = [normalize_text(w.text) for w in line.words]
            for code, lang in fmt.LANGUAGES.items():
                expected = [normalize_text(lang["headers"][c]) for c in fmt.COLUMNS]  # type: ignore[index]
                if texts == expected:
                    return code, list(zip(fmt.COLUMNS, line.words, strict=True))
        return None, None

    def _title_block(self, page: PageText, lang: dict, document_id: UUID, table_top,  # type: ignore[no-untyped-def,type-arg]
                     warnings: list[str]) -> tuple[dict, list[Evidence]]:  # type: ignore[type-arg]
        labels = {normalize_text(str(lang[k])): k for k in ("part", "revision", "units", "gear_type", "basis", "note")}
        meta: dict = {"notes": []}  # type: ignore[type-arg]
        evidence: list[Evidence] = []
        for line in page.lines():
            if line.top >= table_top:
                break
            label, sep, value = line.text.partition(": ")
            key = labels.get(normalize_text(label)) if sep else None
            if key is None:
                continue
            if key == "note":
                meta["notes"].append(value)
                continue
            if key in meta:
                warnings.append(f"METADATA_DUPLICATE:{key}")
                meta[key] = None  # two different title-block values: neither is used
                continue
            meta[key] = value.strip() or None
            evidence.append(self._evidence(page, line.words, line.text, document_id))
        for key in ("part", "revision", "units", "gear_type"):
            if not meta.get(key):
                warnings.append(f"TITLE_BLOCK_MISSING:{key}")
        return meta, evidence

    @staticmethod
    def _split(line: Line, columns: list[tuple[str, object]]):  # type: ignore[no-untyped-def]
        words: dict[str, Word | None] = {c: None for c, _ in columns}
        cells: dict[str, str | None] = {c: None for c, _ in columns}
        ambiguous = False
        starts = [(col, x0 - COLUMN_SLACK) for col, x0 in columns]  # type: ignore[operator]
        for word in line.words:
            owner = None
            for col, start in starts:
                if word.x0 >= start:
                    owner = col
            if owner is None:
                return None
            if words[owner] is not None:
                ambiguous = True
                cells[owner] = None
            else:
                words[owner], cells[owner] = word, word.text
        return words, cells, ambiguous

    def _evidence(self, page: PageText, words: list[Word], text: str, document_id: UUID) -> Evidence:
        x0 = min(w.x0 for w in words)
        x1 = max(w.x1 for w in words)
        top = min(w.top for w in words)
        bottom = max(w.bottom for w in words)
        confidences = [w.confidence for w in words if w.confidence is not None]
        return Evidence(document_id=document_id, page_index=page.index, original_text=text,
                        extraction_method=page.source, parser_version=self.version,
                        bbox=BBox(x0=x0, y0=top, x1=x1, y1=bottom), rotation=page.rotation,
                        confidence=min(confidences) if confidences else None)

    def _requirement(self, cells, words, ambiguous, line, lang, language, page, document_id, rule,  # type: ignore[no-untyped-def]
                     title_units, warnings) -> Requirement:
        sep = str(lang["decimal_separator"])
        parameter = cells["parameter"] or line.text
        flank_code = lang["flanks"].get(cells["flank"] or "")  # type: ignore[union-attr]
        flank = Flank(flank_code) if flank_code else Flank.UNKNOWN
        kind = ValueKind(fmt.KINDS.get(cells["kind"] or "", "UNKNOWN"))
        unit = cells["unit"]
        basis = cells["basis"]
        state = VerificationState.VERIFIED
        if ambiguous or any(cells[c] is None for c in fmt.COLUMNS):
            warnings.append(f"AMBIGUOUS_CELL:{parameter}")
            state = VerificationState.CANDIDATE
        if unit is not None and title_units is not None and unit != title_units:
            warnings.append(f"UNIT_DIFFERS_FROM_TITLE_BLOCK:{parameter}")
            state = VerificationState.CANDIDATE  # two sources disagree: a person decides
        method = cells["method"] if cells["method"] not in (None, fmt.ABSENT) else None

        bound: Bound | None
        origin = RequirementOrigin.DRAWING_TABLE
        if basis == fmt.BASIS_RULE:
            origin, bound = RequirementOrigin.DRAWING_RULE, None
            if cells["lower"] != fmt.ABSENT or cells["upper"] != fmt.ABSENT:
                warnings.append(f"RULE_ROW_WITH_LIMITS:{parameter}")
                state = VerificationState.CANDIDATE
        elif basis == fmt.BASIS_TABLE:
            bound = _bound(cells["lower"], cells["upper"], unit, sep)
            if bound is None:
                state = VerificationState.CANDIDATE
        else:
            bound = None
            state = VerificationState.CANDIDATE
        row_words = [w for w in words.values() if w is not None]
        evidence = (self._evidence(page, row_words, line.text, document_id),) if row_words else ()
        return Requirement(
            key=requirement_key(parameter, cells["flank"], line.text), parameter_id=parameter, flank=flank,
            value_kind=kind, bound=bound, raw_lower=cells["lower"], raw_upper=cells["upper"], raw_unit=unit,
            origin=origin, method=method, rule=rule if origin is RequirementOrigin.DRAWING_RULE else None,
            evidence=evidence, verification_state=state,
        )


def _bound(lower: str | None, upper: str | None, unit: str | None, sep: str) -> Bound | None:
    """None when a printed limit cannot be read exactly (never zero-filled)."""
    if unit is None or lower is None or upper is None:
        return None
    has_lower, has_upper = lower != fmt.ABSENT, upper != fmt.ABSENT
    try:
        lo = Quantity.of(lower, unit, decimal_separator=sep) if has_lower else None
        hi = Quantity.of(upper, unit, decimal_separator=sep) if has_upper else None
    except (QuantityError, ValueError):
        return None
    if has_lower and has_upper:
        limit_type = LimitType.INTERVAL
    elif has_upper:
        limit_type = LimitType.UPPER_ONLY
    elif has_lower:
        limit_type = LimitType.LOWER_ONLY
    else:
        return None
    return Bound(limit_type=limit_type, lower=lo, upper=hi, source=RequirementScope.DRAWING_REQUIREMENTS)


DRAWING_READERS = (SyntheticDrawingReader(),)


def detect_drawing(pdf: PdfText) -> SyntheticDrawingReader | None:
    matches = [r for r in DRAWING_READERS if r.probe(pdf)]
    return matches[0] if len(matches) == 1 else None


def apply_drawing_ocr_policy(extraction: DrawingExtraction) -> DrawingExtraction:
    """OCR-read requirements are candidates and the drawing coverage is unverified."""
    reqs = tuple(replace(r, verification_state=VerificationState.CANDIDATE)
                 if r.verification_state is VerificationState.VERIFIED else r for r in extraction.requirements)
    info = replace(extraction.info, coverage_verified=False,
                   warnings=extraction.info.warnings + ("OCR_SOURCE",))
    return DrawingExtraction(info, reqs, extraction.warnings + ("OCR_SOURCE",))
