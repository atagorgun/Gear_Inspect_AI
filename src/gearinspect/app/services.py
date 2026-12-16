"""Application services used by the UI. The UI never computes verdicts itself."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import Engine

from gearinspect.domain.engine import analyze_report_limits
from gearinspect.domain.enums import DeviceVerdict
from gearinspect.domain.models import NOMINAL_ONLY_POLICY, AnalysisRun
from gearinspect.persistence.database import open_database
from gearinspect.persistence.repository import Repository, RunSummary

from . import synthetic_demo
from .config import DataPaths


@dataclass
class AppContext:
    paths: DataPaths
    engine: Engine
    repository: Repository


def create_context(paths: DataPaths) -> AppContext:
    """Create the data folders, open/migrate the database and wire services."""
    paths.ensure()
    engine = open_database(paths.database_file)
    return AppContext(paths=paths, engine=engine, repository=Repository(engine))


class AnalysisService:
    def __init__(self, repository: Repository) -> None:
        self._repo = repository

    def run_synthetic_demo(self) -> AnalysisRun:
        """Evaluate the SYNTHETIC demo dataset and store it marked as synthetic."""
        doc = synthetic_demo.demo_document()
        existing = self._repo.find_document_by_sha256(doc.sha256)
        if existing is None:
            self._repo.add_document(doc)
            doc_id = doc.id
        else:
            doc_id = UUID(existing["id"])
        run = analyze_report_limits(
            synthetic_demo.demo_observations(doc_id),
            policy=NOMINAL_ONLY_POLICY,
            coverage=synthetic_demo.demo_coverage(),
            device_verdict=DeviceVerdict.NOK,
            is_synthetic=True,
            document_id=doc_id,
        )
        self._repo.save_run(run)
        return run

    def recent_runs(self, limit: int = 50) -> list[RunSummary]:
        return self._repo.list_runs(limit)

    def run_snapshot(self, run_id: str) -> dict[str, Any] | None:
        return self._repo.get_run_snapshot(run_id)
