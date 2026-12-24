"""Append-only repository for documents and analysis snapshots.

There are intentionally no update or delete methods: a correction or
re-analysis is stored as a new run linked through ``parent_run_id``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Engine, func, select

from gearinspect.domain.models import (
    GEAR_DATA_ACTIONS,
    AnalysisRun,
    Correction,
    Document,
    GearDataField,
    GearDataReview,
    RequirementReview,
)
from gearinspect.domain.quantities import decimal_to_str
from gearinspect.domain.serialization import from_jsonable, to_json, to_jsonable

from .schema import (
    analysis_results,
    analysis_runs,
    corrections,
    documents,
    library_documents,
    library_pages,
    ocr_pages,
    drawing_reviews,
    requirement_reviews,
)


@dataclass(frozen=True, slots=True)
class RunSummary:
    id: str
    created_at: str
    program_verdict: str
    device_verdict: str
    human_disposition: str
    requirement_scope: str
    policy_id: str
    is_synthetic: bool
    result_count: int
    drawing_verdict: str | None = None  # S4; None = report-only analysis


@dataclass(frozen=True, slots=True)
class OpenItems:
    """Counts for the home dashboard (05A). Only the latest run of each correction chain counts."""

    total_runs: int
    latest_runs: int
    synthetic_latest: int
    review_required: int  # latest runs whose program or drawing verdict is REVIEW_REQUIRED, human PENDING
    insufficient_data: int  # same for INSUFFICIENT_DATA (and no REVIEW_REQUIRED)
    pending: tuple[RunSummary, ...]  # most recent open runs, for the dashboard list


class Repository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    @property
    def engine(self) -> Engine:
        return self._engine

    # -- documents -------------------------------------------------------
    def add_document(self, doc: Document) -> None:
        with self._engine.begin() as conn:
            conn.execute(documents.insert().values(**to_jsonable(doc)))

    def find_document_by_sha256(self, sha256: str) -> dict[str, Any] | None:
        with self._engine.connect() as conn:
            row = conn.execute(select(documents).where(documents.c.sha256 == sha256)).mappings().first()
        return dict(row) if row else None

    def get_document(self, document_id: UUID | str) -> dict[str, Any] | None:
        with self._engine.connect() as conn:
            row = conn.execute(select(documents).where(documents.c.id == str(document_id))).mappings().first()
        return dict(row) if row else None

    # -- OCR output ------------------------------------------------------
    def save_ocr_pages(self, document_id: UUID | str, records: Any) -> None:
        """Store original OCR output (append-only). Pages already stored are skipped."""
        records = list(records)
        if not records:
            return
        existing = {(r.page_index, r.settings_key) for r in self.ocr_pages(document_id).values()}
        rows = [
            {"id": str(uuid4()), "document_id": str(document_id), "page_index": r.page_index,
             "engine": r.engine, "engine_version": r.engine_version, "settings_key": r.settings_key,
             "dpi": r.dpi, "word_count": r.word_count,
             "mean_confidence": decimal_to_str(r.mean_confidence) if r.mean_confidence is not None else None,
             "image_sha256": r.image_sha256, "created_at": datetime.now(timezone.utc).isoformat(), "tsv": r.tsv}
            for r in records if (r.page_index, r.settings_key) not in existing
        ]
        if rows:
            with self._engine.begin() as conn:
                conn.execute(ocr_pages.insert(), rows)

    def ocr_pages(self, document_id: UUID | str, settings_key: str | None = None) -> dict[int, Any]:
        """Stored OCR records by page index (first stored record per page and settings)."""
        from gearinspect.parsers.ocr_fallback import OcrPageRecord  # parsers <- persistence only here

        query = select(ocr_pages).where(ocr_pages.c.document_id == str(document_id)).order_by(ocr_pages.c.created_at)
        if settings_key is not None:
            query = query.where(ocr_pages.c.settings_key == settings_key)
        with self._engine.connect() as conn:
            rows = conn.execute(query).mappings().all()
        result: dict[int, Any] = {}
        for row in rows:
            result.setdefault(row["page_index"], OcrPageRecord(
                row["page_index"], row["engine"], row["engine_version"], row["settings_key"], row["dpi"],
                row["tsv"], row["word_count"],
                Decimal(row["mean_confidence"]) if row["mean_confidence"] is not None else None,
                row["image_sha256"]))
        return result

    # -- analysis runs ---------------------------------------------------
    def save_run(self, run: AnalysisRun) -> None:
        """Persist the run and all of its results in one transaction."""
        with self._engine.begin() as conn:
            self._insert_run(conn, run)

    def save_correction(self, correction: Correction, new_run: AnalysisRun) -> None:
        """Persist the new run and its correction record atomically."""
        self.save_corrections([correction], new_run)

    def save_corrections(self, records: list[Correction], new_run: AnalysisRun) -> None:
        """Persist the new run and all of its correction records (one per changed observation) atomically."""
        if not records or any(c.new_run_id != new_run.id for c in records):
            raise ValueError("correction does not belong to the new run")
        with self._engine.begin() as conn:
            self._insert_run(conn, new_run)
            for correction in records:
                self._insert_correction(conn, correction)

    def _insert_correction(self, conn, correction: Correction) -> None:  # type: ignore[no-untyped-def]
        conn.execute(corrections.insert().values(
            id=str(correction.id),
            created_at=correction.created_at.isoformat(),
            kind=correction.kind.value,
            source_run_id=str(correction.source_run_id),
            new_run_id=str(correction.new_run_id),
            old_observation_id=str(correction.old_observation.id),
            new_observation_id=str(correction.new_observation.id),
            author=correction.author,
            reason=correction.reason,
            snapshot_json=to_json(correction),
        ))

    def corrections_for_runs(self, run_ids: list[str]) -> list[Correction]:
        with self._engine.connect() as conn:
            rows = conn.execute(
                select(corrections.c.snapshot_json)
                .where(corrections.c.new_run_id.in_(run_ids))
                .order_by(corrections.c.created_at)
            ).scalars().all()
        return [from_jsonable(Correction, json.loads(r)) for r in rows]

    def get_run(self, run_id: UUID | str) -> AnalysisRun | None:
        snapshot = self.get_run_snapshot(run_id)
        return from_jsonable(AnalysisRun, snapshot) if snapshot is not None else None

    def run_lineage(self, run_id: UUID | str) -> list[str]:
        """IDs from ``run_id`` back to its original run (parent chain)."""
        chain: list[str] = []
        current: str | None = str(run_id)
        with self._engine.connect() as conn:
            while current and current not in chain:
                chain.append(current)
                current = conn.execute(
                    select(analysis_runs.c.parent_run_id).where(analysis_runs.c.id == current)
                ).scalar_one_or_none()
        return chain

    def _insert_run(self, conn: Any, run: AnalysisRun) -> None:
        run_row = {
            "id": str(run.id),
            "parent_run_id": str(run.parent_run_id) if run.parent_run_id else None,
            "document_id": str(run.document_id) if run.document_id else None,
            "created_at": run.created_at.isoformat(),
            "engine_version": run.engine_version,
            "policy_id": run.policy.id,
            "policy_version": run.policy.version,
            "requirement_scope": run.scoped_verdict.scope.value,
            "program_verdict": run.scoped_verdict.verdict.value,
            "device_verdict": run.device_verdict.value,
            "human_disposition": run.human_disposition.value,
            "is_synthetic": run.is_synthetic,
            "snapshot_json": to_json(run),
        }
        if run.drawing is not None:  # S4 columns only when used (report-only rows keep the S1-S3 shape)
            run_row["drawing_document_id"] = str(run.drawing.drawing.document_id)
            run_row["drawing_verdict"] = run.drawing.scoped_verdict.verdict.value
        result_rows = [
            {
                "id": str(r.id),
                "run_id": str(run.id),
                "observation_id": str(r.observation_id),
                "parameter_id": r.parameter_id,
                "verdict": r.verdict.value,
                "nominal_verdict": r.nominal_verdict.value if r.nominal_verdict else None,
                "policy_verdict": r.policy_verdict.value if r.policy_verdict else None,
                "normalized_value": decimal_to_str(r.normalized_value.value) if r.normalized_value else None,
                "unit": r.normalized_value.unit if r.normalized_value else None,
                "margin": decimal_to_str(r.margin.value) if r.margin else None,
                "reason_codes": json.dumps([c.value for c in r.reason_codes]),
                "snapshot_json": to_json(r),
            }
            for r in run.results + (run.drawing.results if run.drawing else ())
        ]
        report_rows = result_rows[:len(run.results)]  # requirement_scope: column default REPORT_LIMITS
        drawing_rows = [{**row, "requirement_scope": r.requirement_scope.value, "requirement_id": str(r.requirement_id)}
                        for row, r in zip(result_rows[len(run.results):], run.drawing.results if run.drawing else (),
                                          strict=True)]
        conn.execute(analysis_runs.insert().values(**run_row))
        for rows in (report_rows, drawing_rows):
            if rows:
                conn.execute(analysis_results.insert(), rows)

    def get_run_snapshot(self, run_id: UUID | str) -> dict[str, Any] | None:
        with self._engine.connect() as conn:
            value = conn.execute(
                select(analysis_runs.c.snapshot_json).where(analysis_runs.c.id == str(run_id))
            ).scalar_one_or_none()
        return json.loads(value) if value is not None else None

    def list_runs(self, limit: int = 50) -> list[RunSummary]:
        return self._run_summaries(None, limit)

    def _run_summaries(self, where: Any, limit: int | None = None) -> list[RunSummary]:
        count = (
            select(func.count())
            .where(analysis_results.c.run_id == analysis_runs.c.id)
            .where(analysis_results.c.requirement_scope == "REPORT_LIMITS")
            .scalar_subquery()
        )
        query = (
            select(analysis_runs, count.label("result_count"))
            .order_by(analysis_runs.c.created_at.desc())
        )
        if where is not None:
            query = query.where(where)
        if limit is not None:
            query = query.limit(limit)
        with self._engine.connect() as conn:
            rows = conn.execute(query).mappings().all()
        return [
            RunSummary(
                id=row["id"],
                created_at=row["created_at"],
                program_verdict=row["program_verdict"],
                device_verdict=row["device_verdict"],
                human_disposition=row["human_disposition"],
                requirement_scope=row["requirement_scope"],
                policy_id=row["policy_id"],
                is_synthetic=bool(row["is_synthetic"]),
                result_count=int(row["result_count"]),
                drawing_verdict=row["drawing_verdict"],
            )
            for row in rows
        ]

    def run_index_rows(self) -> list[dict[str, Any]]:
        """Light columns of every run for the Analyses list (05E): no snapshot is read.

        Report-limit result counts come from one grouped query; file name and vendor from the
        report document. Newest first."""
        cols = (analysis_runs.c.id, analysis_runs.c.parent_run_id, analysis_runs.c.document_id,
                analysis_runs.c.created_at, analysis_runs.c.program_verdict, analysis_runs.c.device_verdict,
                analysis_runs.c.human_disposition, analysis_runs.c.drawing_verdict,
                analysis_runs.c.drawing_document_id, analysis_runs.c.requirement_scope,
                analysis_runs.c.policy_id, analysis_runs.c.is_synthetic,
                documents.c.original_name, documents.c.vendor)
        query = (select(*cols).select_from(analysis_runs.outerjoin(documents,
                                                                    documents.c.id == analysis_runs.c.document_id))
                 .order_by(analysis_runs.c.created_at.desc()))
        counts_q = (select(analysis_results.c.run_id, func.count())
                    .where(analysis_results.c.requirement_scope == "REPORT_LIMITS")
                    .group_by(analysis_results.c.run_id))
        with self._engine.connect() as conn:
            rows = conn.execute(query).mappings().all()
            counts = dict(conn.execute(counts_q).all())
        return [dict(r, result_count=int(counts.get(r["id"], 0))) for r in rows]

    def runs_by_ids(self, run_ids: list[str]) -> list[RunSummary]:
        """Summaries of the given runs, newest first (05D part card)."""
        if not run_ids:
            return []
        return self._run_summaries(analysis_runs.c.id.in_([str(r) for r in run_ids]))

    def open_items(self, limit: int = 10) -> OpenItems:
        """Runs that still wait for a person: latest in their chain, human disposition PENDING and a
        program or drawing verdict of REVIEW_REQUIRED / INSUFFICIENT_DATA. Read-only."""
        cols = (analysis_runs.c.id, analysis_runs.c.parent_run_id, analysis_runs.c.program_verdict,
                analysis_runs.c.drawing_verdict, analysis_runs.c.human_disposition,
                analysis_runs.c.is_synthetic, analysis_runs.c.created_at)
        with self._engine.connect() as conn:
            rows = conn.execute(select(*cols).order_by(analysis_runs.c.created_at.desc())).all()
        parents = {r.parent_run_id for r in rows if r.parent_run_id}
        latest = [r for r in rows if r.id not in parents]
        review, insufficient, open_ids = 0, 0, []
        for r in latest:
            if r.human_disposition != "PENDING":
                continue
            verdicts = {r.program_verdict, r.drawing_verdict}
            if "REVIEW_REQUIRED" in verdicts:
                review += 1
            elif "INSUFFICIENT_DATA" in verdicts:
                insufficient += 1
            else:
                continue
            if len(open_ids) < limit:
                open_ids.append(r.id)
        pending: tuple[RunSummary, ...] = ()
        if open_ids:
            by_id = {s.id: s for s in self._run_summaries(analysis_runs.c.id.in_(open_ids))}
            pending = tuple(by_id[i] for i in open_ids if i in by_id)
        return OpenItems(total_runs=len(rows), latest_runs=len(latest),
                         synthetic_latest=sum(1 for r in latest if r.is_synthetic),
                         review_required=review, insufficient_data=insufficient, pending=pending)

    # -- drawing requirement confirmations (S4) ---------------------------
    def save_requirement_review(self, review: RequirementReview, new_run: AnalysisRun) -> None:
        if review.new_run_id != new_run.id:
            raise ValueError("review does not belong to the new run")
        with self._engine.begin() as conn:
            self._insert_run(conn, new_run)
            conn.execute(requirement_reviews.insert().values(
                id=str(review.id), created_at=review.created_at.isoformat(),
                drawing_document_id=str(review.drawing_document_id), requirement_key=review.requirement_key,
                action=review.action, source_run_id=str(review.source_run_id), new_run_id=str(review.new_run_id),
                author=review.author, reason=review.reason, snapshot_json=to_json(review)))

    def confirmed_requirement_keys(self, drawing_document_id: UUID | str) -> frozenset[str]:
        """Requirement keys a person confirmed for this drawing, in an analysis or on the drawings page."""
        with self._engine.connect() as conn:
            keys = conn.execute(
                select(requirement_reviews.c.requirement_key)
                .where(requirement_reviews.c.drawing_document_id == str(drawing_document_id))
                .where(requirement_reviews.c.action == "CONFIRM")
            ).scalars().all()
            page = conn.execute(
                select(drawing_reviews.c.review_key)
                .where(drawing_reviews.c.drawing_document_id == str(drawing_document_id))
                .where(drawing_reviews.c.action == "CONFIRM")
            ).scalars().all()
        return frozenset(keys) | frozenset(page)

    def save_drawing_review(self, review: RequirementReview | GearDataReview, *,
                            reading_id: UUID | str | None) -> None:
        """A decision made on the drawings page (05C): no run is created or changed."""
        if review.source_run_id is not None or review.new_run_id is not None:
            raise ValueError("a drawings-page decision has no run")
        key = review.requirement_key if isinstance(review, RequirementReview) else review.slot
        with self._engine.begin() as conn:
            conn.execute(drawing_reviews.insert().values(
                id=str(review.id), created_at=review.created_at.isoformat(),
                drawing_document_id=str(review.drawing_document_id), review_key=key, action=review.action,
                reading_id=str(reading_id) if reading_id else None, author=review.author, reason=review.reason,
                snapshot_json=to_json(review)))

    def drawing_review_history(self, drawing_document_id: UUID | str) -> list[RequirementReview | GearDataReview]:
        """Every person's decision about this drawing (analyses and drawings page), oldest first."""
        out: list[tuple[str, RequirementReview | GearDataReview]] = []
        with self._engine.connect() as conn:
            for table in (requirement_reviews, drawing_reviews):
                rows = conn.execute(
                    select(table.c.created_at, table.c.action, table.c.snapshot_json)
                    .where(table.c.drawing_document_id == str(drawing_document_id))
                ).all()
                for created, action, snap in rows:
                    cls = GearDataReview if action in GEAR_DATA_ACTIONS else RequirementReview
                    out.append((created, from_jsonable(cls, json.loads(snap))))
        out.sort(key=lambda x: x[0])
        return [r for _c, r in out]

    def requirement_reviews_for_runs(self, run_ids: list[str]) -> list[RequirementReview]:
        with self._engine.connect() as conn:
            rows = conn.execute(
                select(requirement_reviews.c.snapshot_json)
                .where(requirement_reviews.c.new_run_id.in_(run_ids))
                .where(requirement_reviews.c.action == "CONFIRM")
                .order_by(requirement_reviews.c.created_at)
            ).scalars().all()
        return [from_jsonable(RequirementReview, json.loads(r)) for r in rows]

    # -- drawing gear-data corrections / confirmations (Task 04C) -------------
    # Kept in the append-only requirement_reviews table (action GEAR_DATA_*): one log of every
    # person's decision about a drawing, no schema change.
    def save_gear_data_review(self, review: GearDataReview, new_run: AnalysisRun) -> None:
        if review.new_run_id != new_run.id:
            raise ValueError("review does not belong to the new run")
        with self._engine.begin() as conn:
            self._insert_run(conn, new_run)
            conn.execute(requirement_reviews.insert().values(
                id=str(review.id), created_at=review.created_at.isoformat(),
                drawing_document_id=str(review.drawing_document_id), requirement_key=review.slot,
                action=review.action, source_run_id=str(review.source_run_id), new_run_id=str(review.new_run_id),
                author=review.author, reason=review.reason, snapshot_json=to_json(review)))

    def gear_data_reviews(self, drawing_document_id: UUID | str) -> list[GearDataReview]:
        """Gear-data decisions about this drawing from analyses and the drawings page, oldest first."""
        rows: list[tuple[str, str]] = []
        with self._engine.connect() as conn:
            for table in (requirement_reviews, drawing_reviews):
                rows += conn.execute(
                    select(table.c.created_at, table.c.snapshot_json)
                    .where(table.c.drawing_document_id == str(drawing_document_id))
                    .where(table.c.action.in_(GEAR_DATA_ACTIONS))
                ).all()
        rows.sort(key=lambda r: r[0])
        return [from_jsonable(GearDataReview, json.loads(snap)) for _c, snap in rows]

    def gear_data_corrections(self, drawing_document_id: UUID | str
                              ) -> list[tuple[str, GearDataField, str | None]]:
        """(slot, entry, replaced signature) of every earlier decision on this drawing, oldest first."""
        return [(r.slot, r.entry, r.replaced_signature) for r in self.gear_data_reviews(drawing_document_id)]

    # -- library (S4) -------------------------------------------------------
    def add_library_document(self, row: dict[str, Any], pages: list[tuple[int, str, str]],
                             fts: bool) -> None:
        """Metadata + page texts (append-only) and, when available, the FTS5 index rows."""
        with self._engine.begin() as conn:
            conn.execute(library_documents.insert().values(**row))
            if pages:
                conn.execute(library_pages.insert(), [
                    {"id": str(uuid4()), "library_id": row["id"], "page_index": i, "source": source, "text": text}
                    for i, source, text in pages])
                if fts:
                    conn.exec_driver_sql(
                        "INSERT INTO library_fts(text, library_id, page_index) VALUES (?, ?, ?)",
                        [(text, row["id"], i) for i, _s, text in pages])

    def library_documents(self) -> list[dict[str, Any]]:
        with self._engine.connect() as conn:
            rows = conn.execute(select(library_documents).order_by(library_documents.c.imported_at.desc())
                                ).mappings().all()
        return [dict(r) for r in rows]

    def library_page_sources(self) -> dict[tuple[str, int], str]:
        with self._engine.connect() as conn:
            rows = conn.execute(select(library_pages.c.library_id, library_pages.c.page_index,
                                       library_pages.c.source)).all()
        return {(r[0], int(r[1])): r[2] for r in rows}

    def library_document_for(self, document_id: UUID | str) -> dict[str, Any] | None:
        with self._engine.connect() as conn:
            row = conn.execute(select(library_documents)
                               .where(library_documents.c.document_id == str(document_id))).mappings().first()
        return dict(row) if row else None

    def has_fts(self) -> bool:
        with self._engine.connect() as conn:
            found = conn.exec_driver_sql(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'library_fts'").first()
        return found is not None

    def search_library_fts(self, match: str, limit: int) -> list[dict[str, Any]]:
        sql = ("SELECT f.library_id AS library_id, f.page_index AS page_index, "
               "snippet(library_fts, 0, '[', ']', ' … ', 12) AS snippet, bm25(library_fts) AS score "
               "FROM library_fts AS f WHERE library_fts MATCH ? ORDER BY score LIMIT ?")
        with self._engine.connect() as conn:
            rows = conn.exec_driver_sql(sql, (match, limit)).mappings().all()
        return [dict(r) for r in rows]

    def search_library_like(self, terms: list[str], limit: int) -> list[dict[str, Any]]:
        query = select(library_pages.c.library_id, library_pages.c.page_index, library_pages.c.text)
        for term in terms:
            escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            query = query.where(library_pages.c.text.ilike(f"%{escaped}%", escape="\\"))
        with self._engine.connect() as conn:
            rows = conn.execute(query.limit(limit)).mappings().all()
        return [dict(r) for r in rows]


def snapshot_equals(run: AnalysisRun, stored: dict[str, Any]) -> bool:
    """True if a stored snapshot is exactly the serialized run."""
    return to_jsonable(run) == stored
