"""Read-only data access for the assistant's allowlisted tools (task 06B).

Every question opens its own read-only SQLite connection (``mode=ro`` and ``PRAGMA
query_only``): a write through this path fails in SQLite itself, whatever code calls it.
The figures are the ones the rest of the program shows: verdicts as stored, 05J statistics
from ``gearinspect.analytics.statistics`` (never recomputed by the model), drawing
requirements with their verification state. Text written by people or read from documents
(notes, raw values) is returned as quoted data only.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine
from sqlalchemy.pool import NullPool

from gearinspect.ai import explanation
from gearinspect.ai.tools import ALL, DRAWING, PART, RUN, SourceBook, ToolError, validate_call
from gearinspect.analytics import statistics as stats_mod
from gearinspect.domain.enums import Verdict
from gearinspect.domain.parts import normalize_part_code
from gearinspect.persistence.parts_repository import PartsRepository
from gearinspect.persistence.repository import Repository

MAX_NOT_OK = 20
MAX_REPORTS = 20
MAX_NOTES = 10
MAX_DRAWINGS = 5
MAX_REQUIREMENTS = 30
MAX_PARAMETERS = 15


def open_read_only(db_file: Path) -> Engine:
    """An engine whose connections cannot write (refused by SQLite, not by convention)."""
    db_file = Path(db_file)
    if not db_file.is_file():
        raise ToolError("DATABASE_NOT_FOUND")
    uri = db_file.resolve().as_uri() + "?mode=ro"

    def connect() -> sqlite3.Connection:
        con = sqlite3.connect(uri, uri=True, check_same_thread=False)
        con.execute("PRAGMA query_only=ON")
        return con

    return create_engine("sqlite+pysqlite://", creator=connect, poolclass=NullPool)


def _region(evidence: Any) -> str:
    box = getattr(evidence, "bbox", None)
    if box is None:
        return ""
    return ",".join(str(round(float(getattr(box, k)), 1)) for k in ("x0", "y0", "x1", "y1"))


class AssistantData:
    """Runs one validated tool call against the read-only database."""

    def __init__(self, db_file: Path) -> None:
        from .services import AnalysisService  # lazy: services imports the ai package

        self.engine = open_read_only(db_file)
        self._repo = Repository(self.engine)
        self._parts = PartsRepository(self.engine)
        self._service = AnalysisService(self._repo, None)

    def close(self) -> None:
        self.engine.dispose()

    def __enter__(self) -> AssistantData:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    # -- dispatch --------------------------------------------------------------------------
    def run(self, name: Any, arguments: Any, book: SourceBook) -> tuple[dict[str, Any], dict[str, Any]]:
        """(cleaned arguments, data). Raises ToolError for refused calls and missing records."""
        spec, args = validate_call(name, arguments)
        handler = getattr(self, "_tool_" + spec.name)
        return args, handler(book, **args)

    # -- helpers -------------------------------------------------------------------------------
    def _part(self, code: str) -> Any:
        wanted = normalize_part_code(code)
        for ov in self._service.part_overview():
            if wanted and ov.part.normalized_code == wanted:
                return ov
        raise ToolError("PART_NOT_FOUND")

    def _part_source(self, book: SourceBook, ov: Any) -> str:
        return book.add(PART, ov.part.id, ov.part.raw_code)

    @staticmethod
    def _run_row(book: SourceBook, row: Any) -> dict[str, Any]:
        return {
            "source": book.add(RUN, row.id, row.file_name or row.id[:8], date=row.created_at),
            "run_id": row.id, "analysed_at": row.created_at, "file": row.file_name,
            "part_code": row.part_code, "revision": row.revision, "vendor": row.vendor,
            "program_verdict": row.program_verdict, "device_verdict": row.device_verdict,
            "human_disposition": row.human_disposition, "drawing_verdict": row.drawing_verdict,
            "synthetic": row.is_synthetic, "result_rows": row.result_count,
        }

    # -- tools ---------------------------------------------------------------------------------
    def _tool_find_parts(self, book: SourceBook, *, text: str, limit: int) -> dict[str, Any]:
        needle = text.casefold()
        found = [ov for ov in self._service.part_overview()
                 if not needle or any(needle in (s or "").casefold() for s in (ov.part.raw_code, ov.name, ov.customer))]
        found.sort(key=lambda ov: ov.part.normalized_code)
        return {"matching": len(found), "shown": min(limit, len(found)), "parts": [
            {"source": self._part_source(book, ov), "part_code": ov.part.raw_code, "name": ov.name,
             "customer": ov.customer, "revisions": ov.revisions, "linked_reports": ov.reports,
             "linked_drawings": ov.drawings} for ov in found[:limit]]}

    def _tool_find_runs(self, book: SourceBook, *, text: str, part_code: str, verdict: str,
                        limit: int) -> dict[str, Any]:
        rows = [r for r in self._service.analysis_index() if r.is_latest]
        archived = sum(1 for r in rows if r.archived)
        rows = [r for r in rows if not r.archived]
        if text:
            rows = [r for r in rows if text.casefold() in r.search_text]
        if part_code:
            wanted = normalize_part_code(part_code)
            rows = [r for r in rows if r.part_code and normalize_part_code(r.part_code) == wanted]
        if verdict:
            rows = [r for r in rows if r.program_verdict == verdict]
        return {"matching": len(rows), "shown": min(limit, len(rows)), "archived_left_out": archived,
                "runs": [self._run_row(book, r) for r in rows[:limit]]}

    def _tool_get_run_summary(self, book: SourceBook, *, run_id: str) -> dict[str, Any]:
        run = self._repo.get_run(run_id.lower())
        listed = self._service.analysis_index([run_id.lower()])
        if run is None or not listed:
            raise ToolError("RUN_NOT_FOUND")
        row = listed[0]
        data = explanation.build_input(run)  # the engine's results, exactly as the explanation sees them
        observations = {o.id: o for o in run.observations}
        label = row.file_name or row.id[:8]
        not_ok = []
        results = {str(r.id): r for r in run.results}
        for item in data["results"]:
            if item["verdict"] == Verdict.OK.value:
                continue
            result = results[item["result_id"]]
            obs = observations.get(result.observation_id)
            ev = obs.evidence[0] if obs is not None and obs.evidence else None
            page = ev.page_number if ev is not None else None
            not_ok.append({
                "source": book.add(RUN, row.id, label, date=row.created_at, page=page, region=_region(ev)),
                **{k: item[k] for k in ("parameter", "tooth", "flank", "verdict", "reasons", "value", "lower_limit",
                                        "upper_limit", "excess", "device_result", "verification")},
                "page": page, "source_text": item["source_text"]})
        summary = {**self._run_row(book, row), "is_latest": row.is_latest, "archived": row.archived,
                   "scope": data["scope"], "policy": data["policy"], "coverage_verified": data["coverage_verified"],
                   "nominal_only": data["nominal_only"], "ocr_source": data["ocr_source"],
                   "missing_parameters": data["missing_parameters"], "result_counts": data["result_counts"],
                   "overall_reasons": data["overall_reasons"]}
        if "drawing" in data:
            summary["drawing"] = data["drawing"]
        return {"run": summary, "not_ok_total": len(not_ok), "not_ok_shown": min(MAX_NOT_OK, len(not_ok)),
                "not_ok_results": not_ok[:MAX_NOT_OK]}

    def _tool_get_part_history(self, book: SourceBook, *, part_code: str) -> dict[str, Any]:
        ov = self._part(part_code)
        part_id = ov.part.id
        source = self._part_source(book, ov)
        reports = sorted(self._service.part_reports(part_id), key=lambda r: r.run.created_at, reverse=True)
        drawings = self._service.part_drawings(part_id)
        notes = sorted(self._service.part_notes(part_id), key=lambda n: n.created_at, reverse=True)
        return {
            "part": {"source": source, "part_code": ov.part.raw_code, "name": ov.name, "customer": ov.customer,
                     "revisions": [r.revision_raw for r in self._parts.revisions(part_id)]},
            "reports_total": len(reports), "reports_shown": min(MAX_REPORTS, len(reports)),
            "reports": [{"source": book.add(RUN, r.run.id, r.file_name or r.run.id[:8], date=r.run.created_at),
                         "run_id": r.run.id, "analysed_at": r.run.created_at, "file": r.file_name,
                         "revision": r.link.revision.revision_raw if r.link.revision else None,
                         "vendor": r.vendor, "program_verdict": r.run.program_verdict,
                         "device_verdict": r.run.device_verdict, "human_disposition": r.run.human_disposition,
                         "drawing_verdict": r.run.drawing_verdict, "synthetic": r.run.is_synthetic}
                        for r in reports[:MAX_REPORTS]],
            "drawings": [{"source": book.add(DRAWING, row.document_id, row.original_name, date=row.imported_at),
                          "name": row.original_name, "imported_at": row.imported_at, "synthetic": row.synthetic,
                          "linked_revision": link.revision.revision_raw if link.revision else None}
                         for row, link in drawings],
            "notes_total": len(notes),
            "notes": [{"source": source, "quoted_text": n.text, "author_self_reported": n.author,
                       "created_at": n.created_at} for n in notes[:MAX_NOTES]],
        }

    def _tool_get_statistics(self, book: SourceBook, *, part_code: str, data: str, revision: str,
                             vendor: str) -> dict[str, Any]:
        ov = self._part(part_code)
        records = self._service.part_statistics_records(ov.part.id)
        rev = stats_mod.ALL if revision.upper() == ALL else (
            stats_mod.UNKNOWN_REVISION if revision.upper() == "UNKNOWN" else revision)
        cohort = stats_mod.Cohort(revision=rev, data=data, vendor=stats_mod.ALL if vendor.upper() == ALL else vendor)
        st = stats_mod.part_statistics(records, cohort)

        def named(counts: dict[str, int], empty: str) -> dict[str, int]:
            return {(empty if k == "" else "UNKNOWN" if k == stats_mod.UNKNOWN_REVISION else k): v
                    for k, v in sorted(counts.items())}

        return {
            "source": self._part_source(book, ov), "part_code": ov.part.raw_code,
            "cohort": {"data": data, "revision": revision or ALL, "vendor": vendor or ALL},
            "counting_note": "every count is a number of reports (analyses), not of produced pieces",
            "reports": st.reports, "outside_cohort": dict(sorted(st.outside.items())),
            "documents": st.documents, "reanalysed_documents": st.reanalysed_documents,
            "reports_with_one_serial": st.identified_reports, "distinct_serials_lower_bound": st.pieces,
            "repeat_reports": st.repeat_reports, "reports_without_serial": st.unknown_identity,
            "reports_with_several_serials": st.several_serials,
            "program_verdicts": named(st.program, ""), "device_verdicts": named(st.device, ""),
            "human_dispositions": named(st.human, ""), "drawing_verdicts": named(st.drawing, "REPORT_ONLY"),
            "by_revision": named(st.by_revision, ""), "by_vendor": named(st.by_vendor, "NOT_RECOGNISED"),
            "parameters": [{"parameter": p.parameter_id, "reports": p.reports, "evaluated_reports": p.evaluated,
                            "nok_reports": p.nok, "unresolved_reports": p.unresolved}
                           for p in st.parameters[:MAX_PARAMETERS]],
            "warnings": list(st.warnings),
            "report_sources": [book.add(RUN, r.run_id, r.run_id[:8], date=r.created_at)
                               for r in st.records[:MAX_REPORTS]],
        }

    def _tool_get_drawing_requirements(self, book: SourceBook, *, part_code: str) -> dict[str, Any]:
        ov = self._part(part_code)
        drawings = self._service.part_drawings(ov.part.id)
        out = []
        for row, link in drawings[:MAX_DRAWINGS]:
            src = book.add(DRAWING, row.document_id, row.original_name, date=row.imported_at)
            view = self._service.drawing_view(row.document_id)
            item: dict[str, Any] = {"source": src, "name": row.original_name,
                                    "linked_revision": link.revision.revision_raw if link.revision else None}
            if view is None:
                item["reading"] = "NOT_READ"
                out.append(item)
                continue
            reqs = []
            for req in view.requirements[:MAX_REQUIREMENTS]:
                ev = req.evidence[0] if req.evidence else None
                page = ev.page_number if ev is not None else None
                reqs.append({"source": book.add(DRAWING, row.document_id, row.original_name, date=row.imported_at,
                                                page=page, region=_region(ev)),
                             "parameter": req.parameter_id, "flank": req.flank.value,
                             "value_kind": req.value_kind.value, "lower_as_written": req.raw_lower,
                             "upper_as_written": req.raw_upper, "unit_as_written": req.raw_unit,
                             "origin": req.origin.value, "verification": req.verification_state.value, "page": page})
            item.update({"part_number_read": view.info.part_number_raw, "revision_read": view.info.revision_raw,
                         "synthetic_format": view.info.synthetic_format,
                         "requirements_total": len(view.requirements), "requirements": reqs})
            out.append(item)
        return {"part_code": ov.part.raw_code, "part_source": self._part_source(book, ov),
                "drawings_total": len(drawings), "drawings": out}
