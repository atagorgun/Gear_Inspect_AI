"""Drawing documents and their reading snapshots (05C). Append-only.

A drawing document is a stored original (``documents``) that was read as a technical drawing.
Every reading is kept as a snapshot exactly as the reader produced it (no person's decision
applied); decisions are kept in their own logs and applied when the drawing is shown.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Engine, literal_column, select

from gearinspect.domain.models import DrawingInfo, Requirement
from gearinspect.domain.serialization import from_jsonable, to_jsonable

from .schema import analysis_runs, documents, drawing_documents, drawing_readings

SNAPSHOT_FORMAT = 1


@dataclass(frozen=True)
class StoredReading:
    id: str
    drawing_id: str
    created_at: str
    reader_version: str
    info: DrawingInfo
    requirements: tuple[Requirement, ...]
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class DrawingRow:
    """One drawing for the list (registered drawing, or a drawing only known from analyses)."""

    document_id: str
    drawing_id: str | None  # None: only used in an analysis before 05C, never read on the page
    original_name: str
    synthetic: bool
    imported_at: str
    reading: StoredReading | None


def reader_version(info: DrawingInfo) -> str:
    return f"{info.adapter_id} {info.adapter_version}"[:60]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _snapshot(info: DrawingInfo, requirements: tuple[Requirement, ...], warnings: tuple[str, ...]) -> str:
    return json.dumps({"format": SNAPSHOT_FORMAT, "info": to_jsonable(info),
                       "requirements": [to_jsonable(r) for r in requirements], "warnings": list(warnings)},
                      ensure_ascii=False, sort_keys=True)


def _reading(row: Any) -> StoredReading:
    data = json.loads(row.snapshot_json)
    return StoredReading(id=row.id, drawing_id=row.drawing_document_id, created_at=row.created_at,
                         reader_version=row.reader_version, info=from_jsonable(DrawingInfo, data["info"]),
                         requirements=tuple(from_jsonable(Requirement, r) for r in data["requirements"]),
                         warnings=tuple(data.get("warnings", ())))


class DrawingRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def register(self, document_id: UUID | str, *, imported_by: str = "", note: str | None = None) -> str:
        """The drawing record of a stored document (created once; returns its id)."""
        with self._engine.begin() as conn:
            found = conn.execute(select(drawing_documents.c.id)
                                 .where(drawing_documents.c.document_id == str(document_id))).scalar()
            if found:
                return str(found)
            if conn.execute(select(documents.c.id).where(documents.c.id == str(document_id))).first() is None:
                raise KeyError(str(document_id))
            drawing_id = str(uuid4())
            conn.execute(drawing_documents.insert().values(id=drawing_id, created_at=_now(),
                                                           document_id=str(document_id),
                                                           imported_by=imported_by.strip(), note=note))
        return drawing_id

    def drawing_id(self, document_id: UUID | str) -> str | None:
        with self._engine.connect() as conn:
            found = conn.execute(select(drawing_documents.c.id)
                                 .where(drawing_documents.c.document_id == str(document_id))).scalar()
        return str(found) if found else None

    def save_reading(self, drawing_id: str, info: DrawingInfo, requirements: tuple[Requirement, ...],
                     warnings: tuple[str, ...] = ()) -> str:
        reading_id = str(uuid4())
        with self._engine.begin() as conn:
            conn.execute(drawing_readings.insert().values(
                id=reading_id, created_at=_now(), drawing_document_id=drawing_id,
                reader_version=reader_version(info), snapshot_json=_snapshot(info, requirements, warnings)))
        return reading_id

    def readings(self, document_id: UUID | str) -> list[StoredReading]:
        """All readings of the drawing, oldest first."""
        drawing_id = self.drawing_id(document_id)
        if drawing_id is None:
            return []
        with self._engine.connect() as conn:
            rows = conn.execute(select(drawing_readings)
                                .where(drawing_readings.c.drawing_document_id == drawing_id)
                                .order_by(drawing_readings.c.created_at,
                                          literal_column("drawing_readings.rowid"))).all()
        return [_reading(r) for r in rows]

    def latest_reading(self, document_id: UUID | str) -> StoredReading | None:
        found = self.readings(document_id)
        return found[-1] if found else None

    def has_reading_from(self, document_id: UUID | str, version: str) -> bool:
        drawing_id = self.drawing_id(document_id)
        if drawing_id is None:
            return False
        with self._engine.connect() as conn:
            return conn.execute(select(drawing_readings.c.id)
                                .where(drawing_readings.c.drawing_document_id == drawing_id)
                                .where(drawing_readings.c.reader_version == version)).first() is not None

    def list_drawings(self) -> list[DrawingRow]:
        """Registered drawings and drawings used by analyses (newest first)."""
        with self._engine.connect() as conn:
            registered = conn.execute(
                select(drawing_documents.c.id, drawing_documents.c.document_id, drawing_documents.c.created_at,
                       documents.c.original_name, documents.c.source_kind, documents.c.import_time)
                .join(documents, documents.c.id == drawing_documents.c.document_id)).all()
            used = conn.execute(
                select(documents.c.id, documents.c.original_name, documents.c.source_kind, documents.c.import_time)
                .where(documents.c.id.in_(select(analysis_runs.c.drawing_document_id)
                                          .where(analysis_runs.c.drawing_document_id.is_not(None))))).all()
            latest: dict[str, Any] = {}
            for row in conn.execute(select(drawing_readings).order_by(
                    drawing_readings.c.created_at, literal_column("drawing_readings.rowid"))).all():
                latest[row.drawing_document_id] = row
        out: dict[str, DrawingRow] = {}
        for r in registered:
            reading = latest.get(r.id)
            out[r.document_id] = DrawingRow(document_id=r.document_id, drawing_id=r.id,
                                            original_name=r.original_name, synthetic=r.source_kind == "SYNTHETIC",
                                            imported_at=r.import_time,
                                            reading=_reading(reading) if reading is not None else None)
        for r in used:
            if r.id not in out:
                out[r.id] = DrawingRow(document_id=r.id, drawing_id=None, original_name=r.original_name,
                                       synthetic=r.source_kind == "SYNTHETIC", imported_at=r.import_time,
                                       reading=None)
        return sorted(out.values(), key=lambda d: d.imported_at, reverse=True)
