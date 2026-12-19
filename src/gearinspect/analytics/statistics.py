"""05J part statistics: counts, NOK distribution and trends for an explicit cohort (R18, T25, T26).

Plain Python over stored analyses; nothing here computes or changes a verdict. Every count states its
denominator. The unit of counting is the measurement report (the latest run of a correction chain
that a person linked to the part); a correction is not a new measurement.

* T25 — reports are not pieces. A piece is identified only by a serial number printed in the report;
  exactly one distinct serial per report is required. Reports without a serial (or with several) are
  "unknown identity" and are never counted as distinct pieces. Several reports with the same serial
  are repeat measurements; the same document analysed in more than one chain is listed separately.
* T26 — revisions and measuring systems are not silently mixed. The cohort chooses one revision
  (or "unknown revision") or all of them; "all" with more than one revision, an unknown revision or
  several vendors gives a warning and a breakdown. A parameter whose reports state different value
  kinds (signed deviation vs magnitude) or dimensions is not drawn as one trend.
* Real and synthetic analyses are never counted together.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal

from gearinspect.domain.enums import Verdict
from gearinspect.domain.models import AnalysisRun
from gearinspect.domain.quantities import Dimension, Quantity

ALL = "__all__"
UNKNOWN_REVISION = "__unknown__"
REAL, SYNTHETIC = "REAL", "SYNTHETIC"
_DISPLAY_UNIT = {Dimension.LENGTH: "µm", Dimension.ANGLE: "deg", Dimension.DIMENSIONLESS: "1"}
_DECIDED = (Verdict.OK, Verdict.NOK)


@dataclass(frozen=True, slots=True)
class ResultValue:
    """One report-limit result row, value in the display unit (µm / deg / 1)."""

    parameter_id: str
    flank: str
    value_kind: str
    verdict: str
    value: Decimal | None
    unit: str
    lower: Decimal | None
    upper: Decimal | None


@dataclass(frozen=True, slots=True)
class ReportRecord:
    """A linked report as the statistics see it (built from the stored analysis)."""

    run_id: str
    document_id: str | None
    created_at: str  # analysis time (UTC); not the production or measurement date
    report_date: str  # date printed in the report, as text ("" = not stated); never parsed
    revision: str | None  # revision of the part link; None = unknown
    vendor: str | None
    is_synthetic: bool
    program_verdict: str
    device_verdict: str
    human_disposition: str
    drawing_verdict: str | None
    serials: tuple[str, ...]  # distinct serials printed in the report
    results: tuple[ResultValue, ...]


def _shown(q: Quantity | None) -> tuple[Decimal | None, str]:
    if q is None:
        return None, ""
    unit = _DISPLAY_UNIT[q.dimension]
    return q.to(unit).normalize() + 0, unit


def report_record(run: AnalysisRun, *, revision: str | None, vendor: str | None,
                  document_id: str | None) -> ReportRecord:
    obs = {o.id: o for o in run.observations}
    results = []
    for r in run.results:  # report-limit rows only; drawing rows have their own scope
        o = obs.get(r.observation_id)
        value, unit = _shown(r.normalized_value)
        bound = r.evaluated_bound
        lower, lunit = _shown(bound.lower if bound else None)
        upper, uunit = _shown(bound.upper if bound else None)
        results.append(ResultValue(
            parameter_id=r.parameter_id, flank=o.flank.value if o else "", value_kind=o.value_kind.value if o else "",
            verdict=r.verdict.value, value=value, unit=unit or lunit or uunit,
            lower=lower, upper=upper))
    subs = (run.report_info.sub_reports if run.report_info else None) or ()
    serials = tuple(sorted({s.serial_raw.strip() for s in subs if s.serial_raw and s.serial_raw.strip()}))
    dates = sorted({s.date_raw.strip() for s in subs if s.date_raw and s.date_raw.strip()})
    drawing = run.drawing.scoped_verdict.verdict.value if run.drawing is not None else None
    return ReportRecord(
        run_id=str(run.id), document_id=str(run.document_id) if run.document_id else None,
        created_at=run.created_at.isoformat(), report_date=", ".join(dates), revision=revision, vendor=vendor,
        is_synthetic=run.is_synthetic, program_verdict=run.scoped_verdict.verdict.value,
        device_verdict=run.device_verdict.value, human_disposition=run.human_disposition.value,
        drawing_verdict=drawing, serials=serials, results=tuple(results))


@dataclass(frozen=True, slots=True)
class Cohort:
    revision: str = ALL  # ALL, UNKNOWN_REVISION or the revision text
    data: str = REAL  # REAL or SYNTHETIC: never both
    vendor: str = ALL  # ALL or the vendor text ("" = not recognised)


@dataclass(frozen=True, slots=True)
class ParameterStat:
    parameter_id: str
    reports: int  # reports in the cohort with at least one row of this parameter
    evaluated: int  # ... with at least one OK or NOK row
    nok: int  # ... with at least one NOK row
    unresolved: int  # ... with a row that is neither OK, NOK nor not applicable
    rows: int
    nok_rows: int
    value_kinds: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class TrendPoint:
    order: int  # position in analysis-date order (1 = oldest)
    run_id: str
    created_at: str
    report_date: str
    flank: str
    value: Decimal  # the row with the largest absolute value of this flank in this report, sign kept
    lower: Decimal | None
    upper: Decimal | None
    verdict: str


@dataclass(frozen=True, slots=True)
class Trend:
    parameter_id: str
    unit: str
    points: tuple[TrendPoint, ...]
    refused: str | None = None  # MIXED_VALUE_KINDS / MIXED_UNITS / NO_VALUES


@dataclass(frozen=True, slots=True)
class PartStatistics:
    cohort: Cohort
    reports: int  # the denominator of every report count
    outside: dict[str, int]  # linked reports left out by the cohort, by reason
    documents: int
    reanalysed_documents: int  # documents with more than one linked analysis chain
    identified_reports: int  # reports with exactly one printed serial
    pieces: int  # distinct serials among them (a lower bound, not a production count)
    repeat_reports: int  # identified reports beyond the first of each serial
    unknown_identity: int  # no serial printed
    several_serials: int  # more than one serial printed: identity unknown
    program: dict[str, int]
    device: dict[str, int]
    human: dict[str, int]
    drawing: dict[str, int]  # "" = report-only analysis
    by_revision: dict[str, int]  # UNKNOWN_REVISION key for unknown
    by_vendor: dict[str, int]  # "" = not recognised
    parameters: tuple[ParameterStat, ...]
    warnings: tuple[str, ...]
    records: tuple[ReportRecord, ...] = field(default=(), repr=False)


def in_cohort(rec: ReportRecord, cohort: Cohort) -> str | None:
    """None when the report belongs to the cohort, otherwise the reason it is left out."""
    if rec.is_synthetic != (cohort.data == SYNTHETIC):
        return "DATA"
    if cohort.revision != ALL:
        rev = UNKNOWN_REVISION if rec.revision is None else rec.revision
        if rev != cohort.revision:
            return "REVISION"
    if cohort.vendor != ALL and (rec.vendor or "") != cohort.vendor:
        return "VENDOR"
    return None


def default_cohort(records: Iterable[ReportRecord]) -> Cohort:
    """Real data when there is any, otherwise synthetic; all revisions and vendors (with warnings)."""
    records = list(records)
    if records and all(r.is_synthetic for r in records):
        return Cohort(data=SYNTHETIC)
    return Cohort()


def part_statistics(records: Iterable[ReportRecord], cohort: Cohort) -> PartStatistics:
    records = list(records)
    chosen, outside = [], Counter()
    for rec in records:
        reason = in_cohort(rec, cohort)
        if reason is None:
            chosen.append(rec)
        else:
            outside[reason] += 1
    chosen.sort(key=lambda r: (r.created_at, r.run_id))

    docs = Counter(r.document_id or r.run_id for r in chosen)
    identified = [r for r in chosen if len(r.serials) == 1]
    serials = Counter(r.serials[0].casefold() for r in identified)
    by_revision = Counter(UNKNOWN_REVISION if r.revision is None else r.revision for r in chosen)
    by_vendor = Counter(r.vendor or "" for r in chosen)

    per_param: dict[str, dict[str, set | int]] = defaultdict(
        lambda: {"reports": set(), "evaluated": set(), "nok": set(), "unresolved": set(), "rows": 0, "nok_rows": 0,
                 "kinds": set()})
    for rec in chosen:
        for v in rec.results:
            p = per_param[v.parameter_id]
            p["reports"].add(rec.run_id)  # type: ignore[union-attr]
            p["rows"] += 1  # type: ignore[operator]
            p["kinds"].add(v.value_kind)  # type: ignore[union-attr]
            if v.verdict in (Verdict.OK.value, Verdict.NOK.value):
                p["evaluated"].add(rec.run_id)  # type: ignore[union-attr]
            if v.verdict == Verdict.NOK.value:
                p["nok"].add(rec.run_id)  # type: ignore[union-attr]
                p["nok_rows"] += 1  # type: ignore[operator]
            elif v.verdict not in (Verdict.OK.value, Verdict.NOT_APPLICABLE.value):
                p["unresolved"].add(rec.run_id)  # type: ignore[union-attr]
    parameters = tuple(sorted(
        (ParameterStat(parameter_id=pid, reports=len(p["reports"]), evaluated=len(p["evaluated"]),  # type: ignore[arg-type]
                       nok=len(p["nok"]), unresolved=len(p["unresolved"]), rows=p["rows"],  # type: ignore[arg-type]
                       nok_rows=p["nok_rows"], value_kinds=tuple(sorted(p["kinds"])))  # type: ignore[arg-type]
         for pid, p in per_param.items()),
        key=lambda s: (-s.nok, s.parameter_id)))

    warnings = []
    if not chosen:
        warnings.append("NO_REPORTS")
    if cohort.revision == ALL and len(by_revision) > 1:
        warnings.append("MIXED_REVISIONS")
    if by_revision.get(UNKNOWN_REVISION) and (cohort.revision == ALL or cohort.revision == UNKNOWN_REVISION):
        warnings.append("UNKNOWN_REVISION")
    if len(by_vendor) > 1:
        warnings.append("MIXED_VENDORS")
    if any(n > 1 for n in docs.values()):
        warnings.append("REANALYSED_DOCUMENTS")
    if len(identified) < len(chosen):
        warnings.append("UNKNOWN_IDENTITY")
    if len(identified) > len(serials):
        warnings.append("REPEATS")
    if any(len(s.value_kinds) > 1 for s in parameters):
        warnings.append("MIXED_VALUE_KINDS")

    return PartStatistics(
        cohort=cohort, reports=len(chosen), outside=dict(outside), documents=len(docs),
        reanalysed_documents=sum(1 for n in docs.values() if n > 1),
        identified_reports=len(identified), pieces=len(serials), repeat_reports=len(identified) - len(serials),
        unknown_identity=sum(1 for r in chosen if not r.serials),
        several_serials=sum(1 for r in chosen if len(r.serials) > 1),
        program=dict(Counter(r.program_verdict for r in chosen)),
        device=dict(Counter(r.device_verdict for r in chosen)),
        human=dict(Counter(r.human_disposition for r in chosen)),
        drawing=dict(Counter(r.drawing_verdict or "" for r in chosen)),
        by_revision=dict(by_revision), by_vendor=dict(by_vendor), parameters=parameters,
        warnings=tuple(warnings), records=tuple(chosen))


def trend(stats: PartStatistics, parameter_id: str) -> Trend:
    """One point per report and flank of the cohort, in analysis-date order. A report is a point,
    not a piece; nothing is averaged or fitted."""
    rows = [(i, rec, v) for i, rec in enumerate(stats.records, start=1) for v in rec.results
            if v.parameter_id == parameter_id]
    kinds = {v.value_kind for _, _, v in rows}
    units = {v.unit for _, _, v in rows if v.value is not None}
    if len(kinds) > 1:
        return Trend(parameter_id, "", (), "MIXED_VALUE_KINDS")
    if len(units) > 1:
        return Trend(parameter_id, "", (), "MIXED_UNITS")
    best: dict[tuple[int, str], tuple[ReportRecord, ResultValue]] = {}
    for i, rec, v in rows:
        if v.value is None:
            continue
        key = (i, v.flank)
        if key not in best or abs(v.value) > abs(best[key][1].value):  # type: ignore[arg-type]
            best[key] = (rec, v)
    points = tuple(TrendPoint(order=i, run_id=rec.run_id, created_at=rec.created_at, report_date=rec.report_date,
                              flank=flank, value=v.value, lower=v.lower, upper=v.upper,  # type: ignore[arg-type]
                              verdict=v.verdict)
                   for (i, flank), (rec, v) in sorted(best.items()))
    if not points:
        return Trend(parameter_id, "", (), "NO_VALUES")
    return Trend(parameter_id, units.pop(), points)
