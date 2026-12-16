"""Append-only repository for documents and analysis snapshots.

There are intentionally no update or delete methods: a correction or
re-analysis is stored as a new run linked through ``parent_run_id``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import Engine, func, select

from gearinspect.domain.models import AnalysisRun, Document
from gearinspect.domain.quantities import decimal_to_str
from gearinspect.domain.serialization import to_json, to_jsonable

from .schema import analysis_results, analysis_runs, documents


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

    # -- analysis runs ---------------------------------------------------
    def save_run(self, run: AnalysisRun) -> None:
        """Persist the run and all of its results in one transaction."""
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
        with self._engine.begin() as conn:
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
