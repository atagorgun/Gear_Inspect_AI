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

from gearinspect.domain.models import AnalysisRun, Correction, Document
from gearinspect.domain.quantities import decimal_to_str
from gearinspect.domain.serialization import from_jsonable, to_json, to_jsonable

from .schema import analysis_results, analysis_runs, corrections, documents, ocr_pages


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


class Repository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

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
        if correction.new_run_id != new_run.id:
            raise ValueError("correction does not belong to the new run")
        with self._engine.begin() as conn:
            self._insert_run(conn, new_run)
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
            for r in run.results
        ]
        conn.execute(analysis_runs.insert().values(**run_row))
        if result_rows:
            conn.execute(analysis_results.insert(), result_rows)

    def get_run_snapshot(self, run_id: UUID | str) -> dict[str, Any] | None:
        with self._engine.connect() as conn:
            value = conn.execute(
                select(analysis_runs.c.snapshot_json).where(analysis_runs.c.id == str(run_id))
            ).scalar_one_or_none()
        return json.loads(value) if value is not None else None

    def list_runs(self, limit: int = 50) -> list[RunSummary]:
        count = (
            select(func.count())
            .where(analysis_results.c.run_id == analysis_runs.c.id)
            .scalar_subquery()
        )
        query = (
            select(analysis_runs, count.label("result_count"))
            .order_by(analysis_runs.c.created_at.desc())
            .limit(limit)
        )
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
            )
            for row in rows
        ]


def snapshot_equals(run: AnalysisRun, stored: dict[str, Any]) -> bool:
    """True if a stored snapshot is exactly the serialized run."""
    return to_jsonable(run) == stored
