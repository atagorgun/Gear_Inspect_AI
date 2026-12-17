"""Reader for the SYNTHETIC ``GI-SYNTH-1`` format (gearinspect.synthetic).

It is the only format with a validated reader in S2, used for end-to-end tests
and trials. Fail-closed rules: an unreadable cell never gets a guessed value;
ambiguous cells, stray lines, missing headers/page numbers or a missing end
marker leave the coverage unverified; duplicated measurement keys are
CONFLICT.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, replace
from uuid import UUID

from gearinspect.domain.enums import (
    DeviceVerdict,
    Flank,
    LimitType,
    ObservationScope,
    ValueKind,
    VerificationState,
)
from gearinspect.domain.models import BBox, Bound, CoverageSpec, Evidence, Observation, ReportInfo
from gearinspect.domain.quantities import Quantity, QuantityError
from gearinspect.synthetic import report_format as fmt

from .dictionary import VOCABULARY, normalize_text
from .base import Extraction, ProbeResult, UnsupportedCode, UnsupportedDocument, VendorAdapter
from .pdf_text import TEXT_LAYER, Line, PageText, PdfText, Word

EXTRACTION_METHOD = TEXT_LAYER  # per page: PageText.source (text layer or OCR)
COLUMN_SLACK = 5  # points left of a header's x0 still belonging to that column


@dataclass
class _Cell:
    text: str | None
    word: Word | None
    ambiguous: bool = False


def _page_first_lines(page: PageText) -> list[str]:
    return [line.text for line in page.lines()]


class SyntheticAdapter(VendorAdapter):
    adapter_id = "synthetic-gi-synth-1"
    version = "1.0.0"
    synthetic = True

    def probe(self, pdf: PdfText) -> ProbeResult:
        if not pdf.pages:
            return ProbeResult(False)
        lines = _page_first_lines(pdf.pages[0])
        if fmt.MARKER in lines and fmt.FORMAT_LINE in lines:
            return ProbeResult(True, layout=fmt.FORMAT_ID, vendor=None)
        return ProbeResult(False)

    # -- extraction ------------------------------------------------------------
    def extract(self, pdf: PdfText, document_id: UUID) -> Extraction:
        warnings: list[str] = []
        language, headers = self._find_headers(pdf, warnings)
        if language is None:
            raise UnsupportedDocument(UnsupportedCode.UNKNOWN_LAYOUT, "no table header found")
        lang = {**fmt.LANGUAGES[language], "code": language}
        meta = self._metadata(pdf.pages[0], lang, warnings)
        self._check_page_numbers(pdf, lang, warnings)

        rows: list[tuple[PageText, dict[str, _Cell], Line]] = []
        end_found = False
        for page in pdf.pages:
            header = headers.get(page.index)
            if header is None or end_found:
                continue
            columns = [(col, w.x0) for col, w in header]
            for line in page.lines():
                if line.top <= header[0][1].top + 2:
                    continue
                text = line.text
                if text == fmt.END_MARKER:
                    end_found = True
                    break
                if re.fullmatch(rf"{re.escape(str(lang['page']))} \d+/\d+", text):
                    continue
                cells = self._split(line, columns)
                if cells is None or not cells["parameter"].text:
                    warnings.append(f"UNPARSED_LINE:p{page.index + 1}")
                    continue
                rows.append((page, cells, line))
        if not end_found:
            warnings.append("END_MARKER_MISSING")

        observations = self._observations(rows, lang, document_id, warnings)
        coverage_ok = end_found and meta["mandatory"] is not None and not any(
            w.startswith(("UNPARSED_LINE", "AMBIGUOUS_CELL", "PAGE_", "MISSING_TABLE_HEADER", "METADATA_"))
            for w in warnings)
        coverage = CoverageSpec(mandatory_parameters=frozenset(meta["mandatory"] or ()),
                                coverage_verified=coverage_ok)
        info = ReportInfo(
            adapter_id=self.adapter_id, adapter_version=self.version, layout=fmt.FORMAT_ID,
            language=language, vendor=None, part_number_raw=meta["part"], synthetic_format=True,
            coverage_notes=tuple(warnings), drawing_revision_raw=meta["drawing_revision"],
        )
        return Extraction(tuple(observations), coverage, meta["overall"], info, tuple(warnings))

    def _find_headers(self, pdf: PdfText, warnings: list[str]):  # type: ignore[no-untyped-def]
        language: str | None = None
        headers: dict[int, list[tuple[str, Word]]] = {}
        for page in pdf.pages:
            found = None
            for line in page.lines():
                texts = [normalize_text(w.text) for w in line.words]
                for code, lang in fmt.LANGUAGES.items():
                    expected = [normalize_text(lang["headers"][c]) for c in fmt.COLUMNS]  # type: ignore[index]
                    if texts == expected:
                        found = (code, list(zip(fmt.COLUMNS, line.words, strict=True)))
                        break
                if found:
                    break
            if found is None:
                warnings.append(f"MISSING_TABLE_HEADER:p{page.index + 1}")
                continue
            if language is None:
                language = found[0]
            elif found[0] != language:
                warnings.append(f"MISSING_TABLE_HEADER:p{page.index + 1}:language")
                continue
            headers[page.index] = found[1]
        return language, headers

    def _metadata(self, page: PageText, lang: dict, warnings: list[str]) -> dict:  # type: ignore[type-arg]
        meta: dict = {"part": None, "overall": DeviceVerdict.UNKNOWN, "mandatory": None,  # type: ignore[type-arg]
                      "drawing_revision": None}
        for line in page.lines():
            label, sep, value = line.text.partition(": ")
            if not sep:
                continue
            label = normalize_text(label)
            if label == normalize_text(lang["part"]):
                meta["part"] = value
            elif label == normalize_text(lang["drawing_revision"]):
                meta["drawing_revision"] = value.strip() or None
            elif label == normalize_text(lang["overall"]):
                code = VOCABULARY.lookup(fmt.FORMAT_ID, lang["code"], "result", value)
                if code is None:
                    warnings.append("METADATA_OVERALL_UNREADABLE")
                else:
                    meta["overall"] = DeviceVerdict(code)
            elif label == normalize_text(lang["mandatory"]):
                names = value.split()
                meta["mandatory"] = names if names else None
        if meta["mandatory"] is None:
            warnings.append("METADATA_MANDATORY_MISSING")
        return meta

    def _check_page_numbers(self, pdf: PdfText, lang: dict, warnings: list[str]) -> None:  # type: ignore[type-arg]
        pattern = re.compile(rf"{re.escape(str(lang['page']))} (\d+)/(\d+)")
        for page in pdf.pages:
            numbers = [pattern.fullmatch(line.text) for line in page.lines()]
            found = [m for m in numbers if m]
            if len(found) != 1 or int(found[0].group(1)) != page.index + 1 or int(found[0].group(2)) != pdf.page_count:
                warnings.append(f"PAGE_NUMBER_INCONSISTENT:p{page.index + 1}")

    @staticmethod
    def _split(line: Line, columns: list[tuple[str, object]]) -> dict[str, _Cell] | None:
        cells = {col: _Cell(None, None) for col, _ in columns}
        starts = [(col, x0 - COLUMN_SLACK) for col, x0 in columns]  # type: ignore[operator]
        for word in line.words:
            owner = None
            for col, start in starts:
                if word.x0 >= start:
                    owner = col
            if owner is None:
                return None  # text left of the table: not a table row
            cell = cells[owner]
            if cell.word is not None:
                cell.ambiguous = True
                # Keep a split parameter label visible as printed (e.g. OCR lost an
                # underscore: "F ALPHA"); it is never mapped to a known parameter.
                cell.text = f"{cell.text} {word.text}" if owner == "parameter" and cell.text else None
            else:
                cell.word, cell.text = word, word.text
        return cells

    # -- mapping ---------------------------------------------------------------
    def _observations(self, rows, lang, document_id, warnings):  # type: ignore[no-untyped-def]
        sep = str(lang["decimal_separator"])
        built = []
        keys: dict[tuple, list[int]] = defaultdict(list)  # type: ignore[type-arg]
        for page, cells, _line in rows:
            for col, cell in cells.items():
                if cell.ambiguous:
                    warnings.append(f"AMBIGUOUS_CELL:p{page.index + 1}:{cells['parameter'].text}:{col}")

            def ev(col: str) -> Evidence | None:
                cell = cells[col]
                if cell.word is None:
                    return None
                w = cell.word
                return Evidence(document_id=document_id, page_index=page.index, original_text=w.text,
                                extraction_method=page.source, parser_version=self.version,
                                bbox=BBox(x0=w.x0, y0=w.top, x1=w.x1, y1=w.bottom),
                                rotation=page.rotation, confidence=w.confidence)

            unit_text = cells["unit"].text
            value_text = cells["value"].text
            value, state = None, VerificationState.VERIFIED
            if value_text is None:
                state = VerificationState.UNREADABLE
            elif unit_text is not None:
                value = _quantity(value_text, unit_text, sep)
                if value is None:
                    state = VerificationState.UNREADABLE
            if any(c.ambiguous for c in cells.values()):
                state = VerificationState.UNREADABLE if value is None else VerificationState.CONFLICT

            tooth_text = cells["tooth"].text
            if tooth_text == fmt.ALL_TEETH:
                scope, tooth = ObservationScope.ALL_TEETH_SUMMARY, None
            elif tooth_text is not None and tooth_text.isdigit():
                scope, tooth = ObservationScope.TOOTH, int(tooth_text)
            else:
                scope, tooth = ObservationScope.UNKNOWN, None

            flank = Flank(VOCABULARY.lookup(fmt.FORMAT_ID, lang["code"], "flank", cells["flank"].text) or "UNKNOWN")
            kind = ValueKind(fmt.KINDS.get(cells["kind"].text or "", "UNKNOWN"))
            device = DeviceVerdict(VOCABULARY.lookup(fmt.FORMAT_ID, lang["code"], "result", cells["result"].text)
                                   or "UNKNOWN")
            evidence = tuple(e for e in (ev("value"), ev("lower"), ev("upper"), ev("unit")) if e)
            if not evidence and ev("parameter"):
                evidence = (ev("parameter"),)  # type: ignore[assignment]

            obs = Observation(
                parameter_id=cells["parameter"].text,
                raw_label=cells["parameter"].text,
                value_kind=kind,
                raw_value=value_text,
                raw_unit=unit_text,
                value=value,
                report_bound=_bound(cells["lower"].text, cells["upper"].text, unit_text, sep),
                scope=scope,
                flank=flank,
                tooth=tooth,
                device_result=device,
                evidence=evidence,  # type: ignore[arg-type]
                verification_state=state,
            )
            keys[(obs.parameter_id, tooth_text, cells["flank"].text)].append(len(built))
            built.append(obs)

        for key, indexes in keys.items():
            if len(indexes) > 1:
                warnings.append(f"DUPLICATE_ROW:{key[0]}:{key[1]}:{key[2]}")
                for i in indexes:
                    o = built[i]
                    built[i] = replace(o, verification_state=VerificationState.CONFLICT)
        return built


def _quantity(text: str, unit: str, sep: str) -> Quantity | None:
    try:
        return Quantity.of(text, unit, decimal_separator=sep)
    except QuantityError:
        return None


def _bound(lower: str | None, upper: str | None, unit: str | None, sep: str) -> Bound:
    """Empty cell = unreadable (present but unknown); ABSENT marker = no limit."""
    has_lower, has_upper = lower != fmt.ABSENT, upper != fmt.ABSENT
    if has_lower and has_upper:
        limit_type = LimitType.INTERVAL
    elif has_upper:
        limit_type = LimitType.UPPER_ONLY
    elif has_lower:
        limit_type = LimitType.LOWER_ONLY
    else:
        limit_type = LimitType.UNKNOWN

    def q(text: str | None, present: bool) -> Quantity | None:
        if not present or text is None or unit is None:
            return None
        return _quantity(text, unit, sep)

    return Bound(limit_type=limit_type, lower=q(lower, has_lower), upper=q(upper, has_upper))
