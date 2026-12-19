"""Real-data validation harness for Task 04 (developer tool, not part of the application).

Runs the REAL import / OCR / parser / evaluation pipeline on a validation
package kept OUTSIDE the repository and compares the outcome with the package's
hand-checked partial reference CSVs. Nothing is derived from fixture names or
expected values: the expected rows are only read for the comparison.

Usage (the package path comes from the command line or GEARINSPECT_REAL_DATA)::

    python tools/real_data_validation.py --data <package dir> --out <results dir>

Outputs, both written to ``--out`` (refused inside the repository):

* ``results.json`` - per fixture and per expected row, INCLUDING measured
  values: local only, never commit or upload it;
* ``summary.md``   - aggregate counts and stable codes only, no values, no
  document text: this is the part that may be shared.

Row outcomes (``RowOutcome``): MATCHED, VALUE_MISMATCH / FLANK_MISMATCH /
SIGN_MISMATCH / UNIT_MISMATCH (critical: wrong value would be evaluated),
FALSE_OK (critical: software OK where the reference is NOK or has no limit),
STATUS_MISMATCH, NOT_EXTRACTED (the pipeline produced no matching observation),
UNMAPPED_PARAMETER (no software parameter exists for the reference name).
Expected rows the pipeline cannot reach are never silently skipped.

``token_seen`` is a WEAK diagnostic, not a parse: whether the expected number
appears as a word anywhere on the expected page after text-layer/OCR reading.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import tempfile
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from gearinspect.app.config import DataPaths  # noqa: E402
from gearinspect.app.importer import DocumentStore  # noqa: E402
from gearinspect.app.pipeline import CancelToken, DrawingError, JobStatus, analyze_pdf, import_drawing  # noqa: E402
from gearinspect.app.services import create_context  # noqa: E402
from gearinspect.domain.enums import Flank, Verdict  # noqa: E402
from gearinspect.domain.parameters import BY_ID  # noqa: E402
from gearinspect.ocr.tesseract import OcrProvider  # noqa: E402
from gearinspect.parsers.ocr_fallback import OCR_METHOD, page_from_ocr, settings_key  # noqa: E402
from gearinspect.ocr.tesseract import OcrPage, parse_tsv  # noqa: E402
from gearinspect.parsers.pdf_text import PdfText, extract_text  # noqa: E402
from gearinspect.parsers.registry import detect  # noqa: E402

DATA_ENV = "GEARINSPECT_REAL_DATA"
DRAWING_TYPES = frozenset({"text drawing", "OCR drawing"})
MICRO = Decimal("0.001")

# Reference parameter names -> software parameter ids of the parameter catalogue
# (gearinspect.domain.parameters), PER detected layout: the same printed symbol has a
# different meaning on a cylindrical (DIN 3962) and a bevel (DIN 3965) sheet. Names
# without a mapping are reported as UNMAPPED_PARAMETER (missing feature).
_CYL = {
    "Falpha": "F_ALPHA", "fHalpha": "FH_ALPHA", "ffalpha": "FF_ALPHA",
    "Fbeta": "F_BETA", "fHbeta": "FH_BETA", "ffbeta": "FF_BETA",
    "fp max": "FP_MAX", "fu max": "FU_MAX", "Rp": "RP", "Fp": "FP_TOTAL", "Fp z/8": "FP_Z8",
    "Fr": "FR", "Rs": "RS", "MdK": "MDK",
    # Crowning rows (reference names used by the pair-11 references; mapping added after the
    # pair-11 blind run, which keeps its pre-registered result: docs/KLN_BLIND_RUN_PAIR11.md)
    "Calpha": "C_ALPHA", "Cbeta": "C_BETA",
}
_BEVEL = {
    "fp max": "B_FP_MAX", "fu max": "B_FU_MAX", "Rp": "B_RP", "Fp": "B_FP", "Fp z/8": "B_FP_Z8",
    "calculated runout (not acc. DIN)": "B_RUNOUT_CALC", "Fr": "B_FR", "Rs": "B_RS",
}
PARAMETER_MAPS: dict[str | None, dict[str, str]] = {"KLN-DIN3962-CYL": _CYL, "KLN-DIN3965-BEVEL-T2T": _BEVEL}
PARAMETER_MAP: dict[str, str] = {"Falpha": "F_ALPHA", "fHalpha": "FH_ALPHA", "Fbeta": "F_BETA"}  # no layout read
# Gleason GAMA standard involute table (Task 04B): own parameter ids, the sheet names no standard.
_GAMA = {"fHalpha": "G_FH_ALPHA", "Falpha": "G_F_ALPHA", "ffalpha": "G_FF_ALPHA", "fHalpham": "G_FH_ALPHA_M"}
PARAMETER_MAPS["GLN-GAMA-STD-INVOLUTE"] = _GAMA


def unsupported_names(names: set[str], maps: list[dict[str, str]] | None = None) -> list[str]:
    """Reference parameter names that no parameter map knows: reported at the start of a run
    so that a naming gap is never silently counted as a missing measurement."""
    known = set().union(*(maps or list(PARAMETER_MAPS.values()) + [PARAMETER_MAP]))
    return sorted(n for n in names if n not in known and n not in PARAMETER_IDS)


PARAMETER_IDS = frozenset(BY_ID)  # software parameter ids (05G exports use them as reference names)

PREVIOUS_BASELINE = "0/92 reference rows matched (S4 real-data run before Task 04A)"
FLANK_MAP = {"L": Flank.LEFT, "R": Flank.RIGHT, "": None}
UNIT_FACTOR = {"um": MICRO, "µm": MICRO, "μm": MICRO, "mm": Decimal(1)}


class RowOutcome(StrEnum):
    MATCHED = "MATCHED"
    VALUE_MISMATCH = "VALUE_MISMATCH"
    SIGN_MISMATCH = "SIGN_MISMATCH"
    UNIT_MISMATCH = "UNIT_MISMATCH"
    FLANK_MISMATCH = "FLANK_MISMATCH"
    FALSE_OK = "FALSE_OK"
    STATUS_MISMATCH = "STATUS_MISMATCH"
    VALUE_WITHHELD = "VALUE_WITHHELD"  # found, but the reader kept no value (CONFLICT/UNREADABLE): fail closed
    NOT_EXTRACTED = "NOT_EXTRACTED"
    UNMAPPED_PARAMETER = "UNMAPPED_PARAMETER"


CRITICAL = frozenset({RowOutcome.VALUE_MISMATCH, RowOutcome.SIGN_MISMATCH, RowOutcome.UNIT_MISMATCH,
                      RowOutcome.FLANK_MISMATCH, RowOutcome.FALSE_OK})


@dataclass(frozen=True)
class ExpectedRow:
    file: str
    page: int
    case: str
    parameter: str
    flank: str
    tooth: str
    value: str
    lower: str
    upper: str
    unit: str
    status: str
    notes: str = ""

    def canonical(self, text: str) -> Decimal | None:
        """Reference number in mm (None when empty)."""
        if not text.strip():
            return None
        return Decimal(text) * UNIT_FACTOR[self.unit]


@dataclass
class RowResult:
    row: ExpectedRow
    outcome: RowOutcome
    token_seen: bool
    software_value_mm: str | None = None
    software_verdict: str | None = None
    nominal_verdict: str | None = None
    limits_match: bool | None = None  # read limits equal the reference limits (None: not compared)
    read_state: str | None = None
    confidence: str | None = None


@dataclass
class FixtureResult:
    fixture: str
    kind: str  # report | drawing
    manifest_type: str
    status: str  # DONE / FAILED / MISSING_FILE
    code: str | None
    vendor: str | None
    layout: str | None
    pages: int = 0
    ocr_pages: list[int] = field(default_factory=list)
    ocr_mean_confidence: dict[int, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    observations: int = 0
    requirements: int = 0
    review_required: bool = True
    seconds: float = 0.0
    rows: list[RowResult] = field(default_factory=list)
    read_states: dict[str, int] = field(default_factory=dict)
    cell_confidence_mean: str | None = None
    nominal: dict[str, int] = field(default_factory=dict)
    final: dict[str, int] = field(default_factory=dict)
    drawing_fields: dict[str, dict[str, Any]] = field(default_factory=dict)
    # Separate reports of one document (Task 04B): label, kind and counts only.
    reports: list[dict[str, Any]] = field(default_factory=list)
    unreferenced_observations: int = 0  # read, but no reference row checks them (unverified)
    sheets: int = 0  # drawings recognised in the document (Task 04C)
    gear_fields: int = 0
    conflicts: dict[str, int] = field(default_factory=dict)
    symbol_notes: dict[str, int] = field(default_factory=dict)
    drawing_probe: str | None = None  # reports only: outcome of the drawing reader on this document
    drawing_probe_seconds: float = 0.0


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return [{(k or "").strip(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(fh)]


def load_expected(path: Path) -> list[ExpectedRow]:
    rows = []
    for r in read_csv(path):
        rows.append(ExpectedRow(r["file"], int(r["page_in_fixture"]), r["case"], r["parameter"], r["flank"],
                                r["tooth"], r["value"], r["lower"], r["upper"], r["unit"],
                                r["expected_row_status"], r.get("notes", "")))
    return rows


def _number(text: str) -> Decimal | None:
    t = text.strip().strip("|[](){};:,").replace("−", "-").replace(",", ".")
    if t.startswith("±"):
        return None
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


def token_seen(pdf: PdfText | None, row: ExpectedRow) -> bool:
    """Weak diagnostic: the expected number (as printed, any trailing zeros) is a word on that page."""
    if pdf is None or not (1 <= row.page <= pdf.page_count):
        return False
    want = Decimal(row.value)
    return any(_number(w.text) == want for w in pdf.pages[row.page - 1].words)


def _limits_match(row: ExpectedRow, bound: Any) -> bool | None:
    lo, hi = row.canonical(row.lower), row.canonical(row.upper)
    if lo is None and hi is None:
        return bound is None or (bound.lower is None and bound.upper is None)
    if bound is None:
        return False
    got_lo = bound.lower.value if bound.lower is not None else None
    got_hi = bound.upper.value if bound.upper is not None else None
    # An upper-only limit is listed in the reference with lower 0 (a convention, not printed).
    lo_ok = got_lo == lo or (got_lo is None and lo == 0 and str(bound.limit_type) == "UPPER_ONLY")
    return lo_ok and got_hi == hi


def case_reports(reports: Any, case: str, cases: set[str]) -> set[Any] | None:
    """Ids of the separate reports a reference ``case`` names (None: the document is one report).

    A report belongs to a case when its printed serial number or part name contains the case
    word and no other case word of the same file. Harness bookkeeping only: the reader never
    sees the reference cases.
    """
    if not reports or len(reports) < 2:
        return None

    def words(r: Any) -> set[str]:
        return set(re.findall(r"[a-z0-9]+", f"{r.serial_raw or ''} {r.part_name_raw or ''}".casefold()))

    want = case.casefold()
    others = {c.casefold() for c in cases} - {want}
    return {r.id for r in reports if want in words(r) and not (others & words(r))}


def compare_row(row: ExpectedRow, observations: list[Any], results: dict[Any, Any],
                pdf: PdfText | None, layout: str | None = None, used: set[Any] | None = None,
                report_ids: set[Any] | None = None) -> RowResult:
    """Classify one reference row against the pipeline's observations (never guesses a match).

    Candidates: same parameter id (per detected layout), same page, same tooth when the
    reference names one (otherwise per-flank/whole-gear values, not per-tooth or mean
    values), same flank. Repeated rows (e.g. MdK) take the observations in order.
    """
    used = used if used is not None else set()
    seen = token_seen(pdf, row)
    # A reference name is either a printed name (mapped per layout) or, in packages exported from the
    # Reference Data Archive (05G), the software parameter id itself.
    param = PARAMETER_MAPS.get(layout, PARAMETER_MAP).get(row.parameter)
    if param is None and row.parameter in PARAMETER_IDS:
        param = row.parameter
    if param is None:
        return RowResult(row, RowOutcome.UNMAPPED_PARAMETER, seen)
    want_flank = FLANK_MAP.get(row.flank)
    tooth = int(row.tooth) if row.tooth else None
    cands = [o for o in observations if o.parameter_id == param and o.id not in used
             and (report_ids is None or getattr(o, "report_id", None) in report_ids)
             and (not getattr(o, "evidence", ()) or o.evidence[0].page_index == row.page - 1)
             and (o.tooth == tooth if tooth is not None
                  else str(getattr(o, "scope", "")) not in ("TOOTH", "MEAN"))]
    if not cands:
        return RowResult(row, RowOutcome.NOT_EXTRACTED, seen)
    same_flank = [o for o in cands if want_flank is None or o.flank == want_flank]
    want = row.canonical(row.value)
    if not same_flank:
        # Wrong flank = THIS row's value was attached to another flank. An observation of
        # the other flank holding a different value (e.g. the other flank's own tooth, whose
        # label was verified while this flank's was not) is no flank error: nothing was
        # extracted for this flank (Task 04A.1 refinement, reported in REAL_DATA_VALIDATION).
        if any(o.value is not None and o.value.value == want for o in cands):
            return RowResult(row, RowOutcome.FLANK_MISMATCH, seen)
        return RowResult(row, RowOutcome.NOT_EXTRACTED, seen)
    obs = next((o for o in same_flank if o.value is not None and o.value.value == want), None)
    if obs is None:
        o = same_flank[0]
        used.add(o.id)
        got = o.value.value if o.value is not None else None
        state = getattr(o, "read_state", None) or str(getattr(o, "verification_state", ""))
        if got is None:
            return RowResult(row, RowOutcome.VALUE_WITHHELD, seen, None, _verdict(results, o), None,
                             _limits_match(row, getattr(o, "report_bound", None)), state, _conf(o))
        if want is not None and got == -want:
            outcome = RowOutcome.SIGN_MISMATCH
        elif want is not None and got in (want * 1000, want / 1000):
            outcome = RowOutcome.UNIT_MISMATCH
        else:
            outcome = RowOutcome.VALUE_MISMATCH
        res = results.get(o.id)
        return RowResult(row, outcome, seen, str(got), _verdict(results, o),
                         str(res.nominal_verdict) if getattr(res, "nominal_verdict", None) else None,
                         _limits_match(row, getattr(o, "report_bound", None)), state, _conf(o))
    used.add(obs.id)
    res = results.get(obs.id)
    verdict = str(res.verdict) if res is not None else None
    nominal = str(res.nominal_verdict) if getattr(res, "nominal_verdict", None) is not None else None
    if verdict == Verdict.OK and row.status in ("NOK", "NO_LIMIT"):
        outcome = RowOutcome.FALSE_OK
    elif row.status == "OK" and verdict != Verdict.OK or row.status == "NOK" and verdict != Verdict.NOK:
        outcome = RowOutcome.STATUS_MISMATCH
    else:
        outcome = RowOutcome.MATCHED
    return RowResult(row, outcome, seen, str(obs.value.value), verdict, nominal,
                     _limits_match(row, getattr(obs, "report_bound", None)), getattr(obs, "read_state", None), _conf(obs))


def _verdict(results: dict[Any, Any], obs: Any) -> str | None:
    res = results.get(obs.id)
    return str(res.verdict) if res is not None else None


def _conf(obs: Any) -> str | None:
    c = [e.confidence for e in getattr(obs, "evidence", ()) if e.confidence is not None]
    return str(min(c)) if c else None


def _read_pages(data: bytes, repository: Any, document_id: Any, ocr: OcrProvider | None) -> PdfText:
    """Page words as the pipeline saw them: text layer, with stored OCR output (no second OCR run)."""
    pdf = extract_text(data)
    status = ocr.status() if ocr is not None else None
    if document_id is None or status is None or not status.available:
        return pdf
    stored = repository.ocr_pages(document_id, settings_key(status.version, ocr.settings))
    pages = list(pdf.pages)
    for index, rec in stored.items():
        pages[index] = page_from_ocr(pages[index], OcrPage(parse_tsv(rec.tsv), rec.tsv, rec.dpi))
    return PdfText(tuple(pages))


def _ocr_info(repository: Any, document_id: Any, ocr: OcrProvider | None) -> dict[int, str]:
    status = ocr.status() if ocr is not None else None
    if document_id is None or status is None or not status.available:
        return {}
    stored = repository.ocr_pages(document_id, settings_key(status.version, ocr.settings))
    return {i + 1: str(r.mean_confidence) for i, r in sorted(stored.items())}


DRAWING_FIELDS = ("z", "module_mm", "pressure_angle_deg", "helix_angle_deg", "profile_shift",
                  "pitch_diameter_mm", "outside_diameter_mm", "root_diameter_mm", "bore_mm", "span_mm",
                  "span_teeth", "over_wires_mm", "wire_diameter_mm", "chordal_thickness_mm",
                  "general_dim_tolerance_mm", "material")


# Reference CSV column -> (gear data key, expected unit or kind). The mapping only tells the harness
# which drawing field a reference column describes; the reader never sees the reference file.
DRAWING_FIELD_MAP: dict[str, tuple[str, str]] = {
    "z": ("teeth", "count"), "module_mm": ("module", "mm"), "pressure_angle_deg": ("pressure_angle", "deg"),
    "helix_angle_deg": ("helix_angle", "deg"), "profile_shift": ("profile_shift", "ratio"),
    "pitch_diameter_mm": ("pitch_diameter", "mm"), "outside_diameter_mm": ("outside_diameter", "mm"),
    "root_diameter_mm": ("root_diameter", "mm"), "bore_mm": ("bore_diameter", "mm"),
    "span_mm": ("span_dimension", "mm"), "span_teeth": ("span_teeth", "count"),
    "over_wires_mm": ("over_pins_dimension", "mm"), "wire_diameter_mm": ("pin_diameter", "mm"),
    "chordal_thickness_mm": ("chordal_tooth_thickness", "mm"),
    "general_dim_tolerance_mm": ("general_tolerance", "tolerance"), "material": ("material", "text"),
}


class FieldOutcome(StrEnum):
    CORRECT = "CORRECT"
    WRONG_VALUE = "WRONG_VALUE"
    WRONG_UNIT = "WRONG_UNIT"  # same number, other unit/kind: a unit or symbol misread
    REJECTED = "REJECTED"  # found but withheld (conflict / unreadable / unit unknown)
    MISSING = "MISSING"  # no drawing field for this parameter


_SYMBOL_NOTES = ("SYMBOL_GLYPH_ASSUMED_DIAMETER", "SYMBOL_GLYPH_ASSUMED_DEGREE", "DEGREE_SYMBOL_VARIANT",
                 "DECIMAL_COMMA", "DIAMETER_MARK", "UNIT_FROM_UNITS_ROW", "MODULE_IN_MM")


def compare_drawing_field(name: str, want: str, info: Any) -> dict[str, Any]:
    """One reference column against the drawing's effective READ fields (gear table / title / notes).

    Calculated fields and figure captions are never counted as read values; dimensions in views
    are not assigned to gear parameters by the reader, so they do not count either.
    """
    from gearinspect.domain.enums import DrawingSection, FieldReadState, ValueOrigin
    from gearinspect.domain.gear_data import effective_fields

    key, kind = DRAWING_FIELD_MAP[name]
    out: dict[str, Any] = {"expected": want, "key": key, "outcome": FieldOutcome.MISSING.value, "extracted": None,
                           "read_state": None, "notes": [], "tolerance_ok": None}
    if info is None:
        return out
    fields = [f for f in effective_fields(info) if f.key == key and f.origin is ValueOrigin.DIRECT_READ
              and f.section not in (DrawingSection.CAPTION, DrawingSection.DIMENSION)]
    if not fields:
        return out
    withheld = {FieldReadState.CONFLICT, FieldReadState.UNREADABLE, FieldReadState.UNIT_UNKNOWN}
    usable = [f for f in fields if f.read_state not in withheld]
    out["read_state"] = ",".join(sorted({f.read_state.value for f in fields}))
    out["notes"] = sorted({n for f in fields for n in f.notes})
    if not usable:
        out["outcome"] = FieldOutcome.REJECTED.value
        return out
    outcomes = []
    for f in usable:
        if kind == "text":
            got = f.text_value or ""
            out["extracted"] = got
            ok = " ".join(got.split()).casefold() == " ".join(want.split()).casefold()
            outcomes.append(FieldOutcome.CORRECT if ok else FieldOutcome.WRONG_VALUE)
            continue
        target = _number(want)
        if kind == "tolerance":
            got_hi = f.tol_upper.value if f.tol_upper is not None else None
            got_lo = f.tol_lower.value if f.tol_lower is not None else None
            out["extracted"] = f"{got_lo}/{got_hi}"
            ok = target is not None and got_hi == target and got_lo == -target
            out["tolerance_ok"] = bool(ok and f.tolerance_kind.value == "GENERAL")
            outcomes.append(FieldOutcome.CORRECT if out["tolerance_ok"] else FieldOutcome.WRONG_VALUE)
            continue
        if f.value is None:
            outcomes.append(FieldOutcome.WRONG_VALUE)
            continue
        out["extracted"] = f"{f.value.value} {f.value.unit}"
        unit_ok = {"mm": "mm", "deg": "deg", "count": "1", "ratio": "1"}[kind] == f.value.unit
        if target is not None and f.value.value == target:
            outcomes.append(FieldOutcome.CORRECT if unit_ok else FieldOutcome.WRONG_UNIT)
        else:
            outcomes.append(FieldOutcome.WRONG_VALUE)
    worst = next((o for o in (FieldOutcome.WRONG_VALUE, FieldOutcome.WRONG_UNIT) if o in outcomes), None)
    out["outcome"] = (worst or FieldOutcome.CORRECT).value
    return out


def run_fixture(root: Path, entry: dict[str, str], expected: list[ExpectedRow], drawings: dict[str, dict[str, str]],
                ocr: OcrProvider | None, *, drawing_probe: bool = True) -> FixtureResult:
    rel = entry["fixture"]
    path = root / rel
    kind = "drawing" if entry["type"] in DRAWING_TYPES else "report"
    res = FixtureResult(rel, kind, entry["type"], "MISSING_FILE", None, None, None)
    if not path.is_file():
        return res
    tmp = Path(tempfile.mkdtemp(prefix="gi-realval-"))
    ctx = create_context(DataPaths(tmp))
    store = DocumentStore(tmp)
    started = time.monotonic()
    document_id = None
    observations: list[Any] = []
    results: dict[Any, Any] = {}
    sub_reports: list[Any] = []
    drawing_info: Any = None
    if kind == "drawing":
        try:
            extraction = import_drawing(path, repository=ctx.repository, store=store, ocr=ocr,
                                        cancel=CancelToken(), step=lambda _s: None)
            res.status, res.requirements = "DONE", len(extraction.requirements)
            document_id = extraction.info.document_id
            drawing_info = extraction.info
            gear_data = extraction.info.gear_data or ()
            res.sheets = len(extraction.info.sheets or ())
            res.gear_fields = len(gear_data)
            res.conflicts = dict(Counter(c.kind.value for c in extraction.info.conflicts or ()))
            res.symbol_notes = dict(Counter(n for f in gear_data for n in f.notes if n in _SYMBOL_NOTES))
            res.warnings = list(extraction.warnings)
        except DrawingError as exc:
            res.status, res.code = "FAILED", str(exc.code)
    else:
        outcome = analyze_pdf(path, repository=ctx.repository, store=store, ocr=ocr)
        res.status, res.code, document_id = str(outcome.status), outcome.code, outcome.document_id
        res.warnings = list(outcome.warnings)
        if outcome.status is JobStatus.DONE and outcome.run is not None:
            observations = list(outcome.run.observations)
            results = {r.observation_id: r for r in outcome.run.results}
            res.observations = len(observations)
            res.review_required = outcome.run.scoped_verdict.verdict is not Verdict.OK
            info = outcome.run.report_info
            sub_reports = list(getattr(info, "sub_reports", None) or ())
    res.seconds = round(time.monotonic() - started, 2)
    if kind == "report" and drawing_probe:
        # False-recognition check: a measurement report or article page must not be read as a drawing.
        probe_started = time.monotonic()
        try:
            probe = import_drawing(path, repository=ctx.repository, store=store, ocr=ocr,
                                   cancel=CancelToken(), step=lambda _s: None)
            res.drawing_probe, res.sheets = "RECOGNISED_AS_DRAWING", len(probe.info.sheets or ()) or 1
        except DrawingError as exc:
            res.drawing_probe = str(exc.code)
        res.drawing_probe_seconds = round(time.monotonic() - probe_started, 2)
    if document_id is None:
        doc = ctx.repository.find_document_by_sha256(_sha(path))
        document_id = doc["id"] if doc else None
    if document_id is not None:
        doc = ctx.repository.get_document(document_id)
        if doc:
            res.vendor, res.layout = doc.get("vendor"), doc.get("layout")
    pdf = _read_pages(path.read_bytes(), ctx.repository, document_id, ocr)
    res.pages = pdf.page_count
    res.ocr_pages = [p.index + 1 for p in pdf.pages if p.source == OCR_METHOD]
    res.ocr_mean_confidence = _ocr_info(ctx.repository, document_id, ocr)
    if res.vendor is None:
        probe = detect(pdf).probe
        res.vendor = probe.vendor if probe else None
    used: set[Any] = set()
    mine = [r for r in expected if r.file == rel]
    cases = {r.case for r in mine}
    for row in mine:
        ids = case_reports(sub_reports, row.case, cases)
        if ids is not None and not ids:
            res.warnings.append(f"HARNESS_CASE_NOT_MAPPED_TO_A_REPORT:{row.case}")
        res.rows.append(compare_row(row, observations, results, pdf, res.layout, used, ids))
    res.warnings = list(dict.fromkeys(res.warnings))
    res.unreferenced_observations = sum(1 for o in observations if o.id not in used)
    for r in sub_reports:
        own = [o for o in observations if o.report_id == r.id]
        res.reports.append({"label": r.label, "kind": r.kind, "observations": len(own),
                            "withheld": sum(1 for o in own if o.value is None),
                            "used_by_reference": sum(1 for o in own if o.id in used)})
    res.read_states = dict(Counter(getattr(o, "read_state", None) or "-" for o in observations))
    confs = [e.confidence for o in observations for e in o.evidence if e.confidence is not None]
    res.cell_confidence_mean = str(sum(confs) / len(confs))[:5] if confs else None
    res.nominal = dict(Counter(str(r.nominal_verdict) for r in results.values()))
    res.final = dict(Counter(str(r.verdict) for r in results.values()))
    if rel in drawings:
        words = {(_number(w.text) or w.text) for p in pdf.pages for w in p.words}
        for name in DRAWING_FIELDS:
            want = drawings[rel].get(name, "")
            if not want:
                continue
            num = _number(want)
            res.drawing_fields[name] = compare_drawing_field(name, want, drawing_info)
            res.drawing_fields[name]["token_seen"] = ((num in words) if num is not None
                                                      else any(t in words for t in want.split()))
    ctx.engine.dispose()
    return res


def _sha(path: Path) -> str:
    from gearinspect.app.importer import sha256_hex
    return sha256_hex(path.read_bytes())


_HAS_VALUE = (RowOutcome.MATCHED, RowOutcome.STATUS_MISMATCH, RowOutcome.FALSE_OK, RowOutcome.VALUE_MISMATCH,
              RowOutcome.SIGN_MISMATCH, RowOutcome.UNIT_MISMATCH)
_VALUE_RIGHT = (RowOutcome.MATCHED, RowOutcome.STATUS_MISMATCH, RowOutcome.FALSE_OK)


def row_metrics(rows: list[RowResult]) -> dict[str, int]:
    """Counts asked for per fixture/group (values never included)."""
    c = Counter(x.outcome for x in rows)
    right = [x for x in rows if x.outcome in _VALUE_RIGHT]

    def nominal_ok(x: RowResult) -> bool:
        if x.row.status == "NO_LIMIT":
            return x.nominal_verdict in (None, "None")
        return x.nominal_verdict == x.row.status

    return {
        "expected": len(rows),
        "read_with_value": sum(c[o] for o in _HAS_VALUE),
        "value_withheld": c[RowOutcome.VALUE_WITHHELD],
        "not_extracted": c[RowOutcome.NOT_EXTRACTED] + c[RowOutcome.UNMAPPED_PARAMETER],
        "correct_value": len(right),
        "wrong_value": c[RowOutcome.VALUE_MISMATCH],
        "wrong_flank": c[RowOutcome.FLANK_MISMATCH],
        "wrong_sign": c[RowOutcome.SIGN_MISMATCH],
        "wrong_unit": c[RowOutcome.UNIT_MISMATCH],
        "limits_correct": sum(1 for x in right if x.limits_match),
        "nominal_verdict_correct": sum(1 for x in right if nominal_ok(x)),
        "ref_nok": sum(1 for x in rows if x.row.status == "NOK"),
        "missed_nok_nominal": sum(1 for x in rows if x.row.status == "NOK" and x.nominal_verdict != "NOK"),
        "false_ok_final": sum(1 for x in rows if x.software_verdict == "OK" and x.row.status in ("NOK", "NO_LIMIT")),
        "false_ok_nominal": sum(1 for x in rows if x.nominal_verdict == "OK" and x.row.status in ("NOK", "NO_LIMIT")),
        "final_ok": sum(1 for x in rows if x.software_verdict == "OK"),
    }


METRIC_COLUMNS = ("expected", "read_with_value", "value_withheld", "not_extracted", "correct_value", "wrong_value",
                  "wrong_flank", "wrong_sign", "wrong_unit", "limits_correct", "nominal_verdict_correct", "ref_nok",
                  "missed_nok_nominal", "false_ok_nominal", "false_ok_final")


def parse_groups(specs: list[str]) -> list[tuple[str, str, int | None]]:
    """``NAME=fixture-prefix[:page]`` (repeatable): evaluation groups chosen by the operator."""
    out = []
    for spec in specs:
        name, _, target = spec.partition("=")
        prefix, _, page = target.partition(":")
        out.append((name, prefix, int(page) if page else None))
    return out


def summarize(results: list[FixtureResult], ocr_status: Any, groups: list[tuple[str, str, int | None]] = ()) -> str:
    """Aggregate, value-free summary (safe to share)."""
    lines = ["# Real-data validation summary (aggregate, no values)", ""]
    if ocr_status is None:
        lines.append("- OCR: disabled")
    else:
        lines.append(f"- OCR available: {ocr_status.available}; version: {ocr_status.version}; "
                     f"languages: {','.join(ocr_status.languages)}; missing: {','.join(ocr_status.missing_languages) or '-'}")
    lines.append(f"- previous baseline: {PREVIOUS_BASELINE}")
    lines += ["", "| fixture | kind | status | code | layout | OCR pages | obs | cell conf. | s |",
              "|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r.fixture} | {r.kind} | {r.status} | {r.code or '-'} | {r.layout or '-'} | "
                     f"{','.join(map(str, r.ocr_pages)) or '-'} | {r.observations} | {r.cell_confidence_mean or '-'} | "
                     f"{r.seconds} |")
    lines += ["", "## Reference rows per fixture", "", "| fixture | " + " | ".join(METRIC_COLUMNS) + " |",
              "|---|" + "---|" * len(METRIC_COLUMNS)]
    for r in results:
        if r.rows:
            m = row_metrics(r.rows)
            lines.append(f"| {r.fixture} | " + " | ".join(str(m[k]) for k in METRIC_COLUMNS) + " |")
    if groups:
        lines += ["", "## Evaluation groups", "", "| group | " + " | ".join(METRIC_COLUMNS) + " |",
                  "|---|" + "---|" * len(METRIC_COLUMNS)]
        for name in dict.fromkeys(g[0] for g in groups):
            rows = [x for r in results for x in r.rows for g, prefix, page in groups
                    if g == name and r.fixture.startswith(prefix) and (page is None or x.row.page == page)]
            m = row_metrics(rows)
            lines.append(f"| {name} | " + " | ".join(str(m[k]) for k in METRIC_COLUMNS) + " |")
    rows = [x for r in results for x in r.rows]
    total = Counter(x.outcome for x in rows)
    nok = [x for x in rows if x.row.status == "NOK"]
    caught = sum(1 for x in nok if x.outcome is RowOutcome.MATCHED)
    lines += ["", "## Row totals", "", f"- reference rows: {len(rows)}"]
    for o in RowOutcome:
        lines.append(f"- {o}: {total[o]}")
    m = row_metrics(rows)
    lines += [f"- critical (false OK / wrong value, flank, sign or unit): {sum(total[o] for o in CRITICAL)}",
              f"- NOK rows caught (final verdict NOK): {caught}/{len(nok)}",
              f"- NOK rows caught by the nominal comparison: {m['ref_nok'] - m['missed_nok_nominal']}/{m['ref_nok']}",
              f"- false OK: final {m['false_ok_final']}, nominal {m['false_ok_nominal']}",
              f"- weak token presence: {sum(1 for x in rows if x.token_seen)}/{len(rows)}"]
    lines += [f"- observations read but not checked by any reference row (unverified): "
              f"{sum(r.unreferenced_observations for r in results)}"]
    sep = [(r.fixture, x) for r in results for x in r.reports]
    if sep:
        lines += ["", "## Separate reports in one document", "",
                  "| fixture | report | kind | observations | withheld | checked by reference |", "|---|---|---|---|---|---|"]
        lines += [f"| {f} | {x['label']} | {x['kind']} | {x['observations']} | {x['withheld']} | "
                  f"{x['used_by_reference']} |" for f, x in sep]
    drawings = [r for r in results if r.kind == "drawing"]
    if drawings:
        cols = [o.value for o in FieldOutcome]
        lines += ["", "## Drawing reader (Task 04C) per fixture", "",
                  "| fixture | status | drawings | gear fields | expected | " + " | ".join(cols)
                  + " | tolerance ok | unit/symbol notes | conflicts | s |",
                  "|---|---|---|---|---|" + "---|" * len(cols) + "---|---|---|---|"]
        for r in drawings:
            c = Counter(f["outcome"] for f in r.drawing_fields.values())
            tol = [f["tolerance_ok"] for f in r.drawing_fields.values() if f["tolerance_ok"] is not None]
            notes = ", ".join(f"{k}:{v}" for k, v in sorted(r.symbol_notes.items())) or "-"
            conf = ", ".join(f"{k}:{v}" for k, v in sorted(r.conflicts.items())) or "-"
            lines.append(f"| {r.fixture} | {r.status} {r.code or ''} | {r.sheets} | {r.gear_fields} | "
                         f"{len(r.drawing_fields)} | " + " | ".join(str(c[k]) for k in cols)
                         + f" | {sum(tol)}/{len(tol)} | {notes} | {conf} | {r.seconds} |")
        dr = [f for r in results for f in r.drawing_fields.values()]
        total = Counter(f["outcome"] for f in dr)
        lines += ["", f"- reference drawing fields: {len(dr)}; "
                  + "; ".join(f"{k}: {total[k]}" for k in cols)
                  + f"; weak token presence: {sum(1 for f in dr if f['token_seen'])}/{len(dr)}"]
    probed = [r for r in results if r.drawing_probe is not None]
    if probed:
        lines += ["", "## Drawing reader on non-drawing documents (false recognition check)", "",
                  "| fixture | drawing reader outcome | s |", "|---|---|---|"]
        lines += [f"| {r.fixture} | {r.drawing_probe} | {r.drawing_probe_seconds} |" for r in probed]
        lines.append(f"- recognised as drawings: {sum(1 for r in probed if r.sheets)}/{len(probed)}")
    return "\n".join(lines) + "\n"


def _inside_repo(path: Path) -> bool:
    try:
        path.resolve().relative_to(REPO_ROOT)
        return True
    except ValueError:
        return False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", type=Path, default=os.environ.get(DATA_ENV))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--no-ocr", action="store_true", help="run without OCR (tests the no-OCR fallback)")
    ap.add_argument("--no-drawing-probe", action="store_true",
                    help="do not run the drawing reader on report fixtures (false recognition check)")
    ap.add_argument("--only", action="append", default=[], help="fixture path prefix (repeatable)")
    ap.add_argument("--group", action="append", default=[],
                    help="evaluation group NAME=fixture-prefix[:page] (repeatable), e.g. dev/test/hold-out")
    args = ap.parse_args(argv)
    if args.data is None:
        ap.error(f"--data or {DATA_ENV} is required")
    if _inside_repo(args.out):
        ap.error("--out must be outside the repository (results contain measured values)")
    root = Path(args.data)
    manifest = read_csv(root / "manifest.csv")
    expected = load_expected(root / "expected_measurements.csv")
    drawings = {r["fixture"]: r for r in read_csv(root / "expected_drawings.csv")}
    unsupported = unsupported_names({r.parameter for r in expected})
    if unsupported:
        print(f"WARNING: reference parameter names without a mapping (rows reported as UNMAPPED_PARAMETER): "
              f"{', '.join(unsupported)}", file=sys.stderr, flush=True)
    ocr = None if args.no_ocr else OcrProvider()
    ocr_status = ocr.status() if ocr is not None else None
    results = []
    for entry in manifest:
        if args.only and not any(entry["fixture"].startswith(p) for p in args.only):
            continue
        r = run_fixture(root, entry, expected, drawings, ocr, drawing_probe=not args.no_drawing_probe)
        results.append(r)
        print(f"{r.fixture}: {r.status} {r.code or ''} vendor={r.vendor} ocr={r.ocr_pages} "
              f"obs={r.observations} rows={len(r.rows)} {r.seconds}s", flush=True)
    known = {e["fixture"] for e in manifest}
    orphans = sorted({r.file for r in expected} - known)
    args.out.mkdir(parents=True, exist_ok=True)
    payload = {"ocr": asdict(ocr_status) if ocr_status else None, "orphan_expected_files": orphans,
               "unsupported_reference_names": unsupported,
               "fixtures": [asdict(r) for r in results]}
    (args.out / "results.json").write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    summary = summarize(results, ocr_status, parse_groups(args.group))
    if orphans:
        summary += f"\n- reference rows for files not in the manifest: {len(orphans)}\n"
    summary += f"\n- reference parameter names without a mapping: {len(unsupported)}\n"
    (args.out / "summary.md").write_text(summary, encoding="utf-8")
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
