"""05B: parts, revisions, report–part links, labels and archive records (append-only).

Nothing here updates or deletes a row. Current state = the latest record (link, label, archive).
A run's part link applies to its whole correction chain: a correction creates a new run, and the
new run keeps the link of its original.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import Engine, literal_column, select

from gearinspect.domain.parts import (
    ArchiveAction,
    LabelAction,
    LinkAction,
    ObjectType,
    ValueSource,
    is_similar_code,
    normalize_part_code,
    normalize_revision,
)

from .schema import (
    analysis_runs,
    archive_records,
    drawing_documents,
    label_assignments,
    labels,
    part_links,
    part_revisions,
    parts,
)


class PartRecordError(ValueError):
    """Refused input; ``code`` is a stable reason code (translated in the UI)."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


@dataclass(frozen=True, slots=True)
class PartSummary:
    id: str
    raw_code: str
    normalized_code: str
    created_at: str
    created_by: str
    note: str | None


@dataclass(frozen=True, slots=True)
class RevisionSummary:
    id: str
    part_id: str
    revision_raw: str
    source: str
    created_at: str


@dataclass(frozen=True, slots=True)
class RunLink:
    """Current link of a run's correction chain (None part = explicitly unlinked)."""

    part: PartSummary | None
    revision: RevisionSummary | None
    linked_run_id: str  # the run the latest link record was written for
    author: str
    created_at: str


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _required(value: str | None, code: str) -> str:
    text = (value or "").strip()
    if not text:
        raise PartRecordError(code)
    return text


def _part(row: Any) -> PartSummary:
    return PartSummary(id=row.id, raw_code=row.raw_code, normalized_code=row.normalized_code,
                       created_at=row.created_at, created_by=row.created_by, note=row.note)


def _revision(row: Any) -> RevisionSummary:
    return RevisionSummary(id=row.id, part_id=row.part_id, revision_raw=row.revision_raw, source=row.source,
                           created_at=row.created_at)


class PartsRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    # -- parts -------------------------------------------------------------------------
    def suggestions(self, raw_code: str) -> list[PartSummary]:
        """Existing parts whose code may be the same part. Only a hint for a person."""
        wanted = normalize_part_code(raw_code)
        if not wanted:
            return []
        with self._engine.connect() as conn:
            rows = conn.execute(select(parts).order_by(parts.c.created_at)).all()
        return [_part(r) for r in rows if is_similar_code(wanted, r.normalized_code)]

    def create_part(self, raw_code: str, *, created_by: str, note: str | None = None,
                    accept_similar: bool = False) -> PartSummary:
        """New part. Refused if the same code text exists; if only a similar code exists, the caller
        must have shown the suggestions and pass ``accept_similar=True`` (never merged automatically)."""
        raw = _required(raw_code, "PART_CODE_EMPTY")
        author = _required(created_by, "AUTHOR_REQUIRED")
        normalized = normalize_part_code(raw)
        if not normalized:
            raise PartRecordError("PART_CODE_EMPTY")
        similar = self.suggestions(raw)
        if any(p.raw_code == raw for p in similar):
            raise PartRecordError("PART_CODE_EXISTS", raw)
        if similar and not accept_similar:
            raise PartRecordError("PART_SIMILAR_EXISTS", ", ".join(p.raw_code for p in similar))
        row = {"id": str(uuid4()), "created_at": _now(), "raw_code": raw, "normalized_code": normalized,
               "created_by": author, "note": (note or "").strip() or None}
        with self._engine.begin() as conn:
            conn.execute(parts.insert().values(**row))
        return PartSummary(**row)

    def get_part(self, part_id: str) -> PartSummary | None:
        with self._engine.connect() as conn:
            row = conn.execute(select(parts).where(parts.c.id == part_id)).first()
        return _part(row) if row else None

    def list_parts(self) -> list[PartSummary]:
        with self._engine.connect() as conn:
            rows = conn.execute(select(parts).order_by(parts.c.normalized_code, parts.c.created_at)).all()
        return [_part(r) for r in rows]

    # -- revisions -------------------------------------------------------------------------
    def add_revision(self, part_id: str, revision_raw: str, *, author: str,
                     source: ValueSource = ValueSource.ENTERED, source_document_id: str | None = None,
                     note: str | None = None) -> RevisionSummary:
        """Add a revision; an existing revision is never overwritten (same text → refused)."""
        if self.get_part(part_id) is None:
            raise PartRecordError("PART_NOT_FOUND", part_id)
        raw = _required(revision_raw, "REVISION_EMPTY")
        who = _required(author, "AUTHOR_REQUIRED")
        normalized = normalize_revision(raw)
        if any(r.revision_raw and normalize_revision(r.revision_raw) == normalized
               for r in self.revisions(part_id)):
            raise PartRecordError("REVISION_EXISTS", raw)
        if source is ValueSource.READ and not source_document_id:
            raise PartRecordError("SOURCE_DOCUMENT_REQUIRED")
        row = {"id": str(uuid4()), "created_at": _now(), "part_id": part_id, "revision_raw": raw,
               "revision_normalized": normalized, "source": source.value,
               "source_document_id": source_document_id, "author": who, "note": (note or "").strip() or None}
        with self._engine.begin() as conn:
            conn.execute(part_revisions.insert().values(**row))
        return RevisionSummary(id=row["id"], part_id=part_id, revision_raw=raw, source=source.value,
                               created_at=row["created_at"])

    def revisions(self, part_id: str) -> list[RevisionSummary]:
        """All revisions in the order they were added (no 'latest revision' is chosen)."""
        with self._engine.connect() as conn:
            rows = conn.execute(select(part_revisions).where(part_revisions.c.part_id == part_id)
                                .order_by(part_revisions.c.created_at)).all()
        return [_revision(r) for r in rows]

    # -- run links (per correction chain) ---------------------------------------------------
    def _roots(self) -> dict[str, str]:
        with self._engine.connect() as conn:
            parent = dict(conn.execute(select(analysis_runs.c.id, analysis_runs.c.parent_run_id)).all())
        roots: dict[str, str] = {}

        def root(run_id: str) -> str:
            path: list[str] = []
            current = run_id
            while current not in roots and parent.get(current) and current not in path:
                path.append(current)
                current = parent[current]
            found = roots.get(current, current)
            for item in (*path, current):
                roots[item] = found
            return found

        for run_id in parent:
            root(run_id)
        return roots

    def link_run(self, run_id: str, part_id: str, *, author: str, revision_id: str | None = None,
                 reason: str | None = None) -> None:
        who = _required(author, "AUTHOR_REQUIRED")
        if self.get_part(part_id) is None:
            raise PartRecordError("PART_NOT_FOUND", part_id)
        if revision_id is not None and revision_id not in {r.id for r in self.revisions(part_id)}:
            raise PartRecordError("REVISION_NOT_OF_PART", revision_id)
        self._insert_link(run_id, LinkAction.LINK, part_id, revision_id, who, (reason or "").strip() or None)

    def unlink_run(self, run_id: str, *, author: str, reason: str) -> None:
        who = _required(author, "AUTHOR_REQUIRED")
        why = _required(reason, "REASON_REQUIRED")
        self._insert_link(run_id, LinkAction.UNLINK, None, None, who, why)

    def _insert_link(self, run_id: str, action: LinkAction, part_id: str | None, revision_id: str | None,
                     author: str, reason: str | None, object_type: ObjectType = ObjectType.RUN) -> None:
        with self._engine.begin() as conn:
            if object_type is ObjectType.RUN:
                exists = conn.execute(select(analysis_runs.c.id).where(analysis_runs.c.id == str(run_id))).first()
                if not exists:
                    raise PartRecordError("RUN_NOT_FOUND", str(run_id))
            else:
                exists = conn.execute(select(drawing_documents.c.id)
                                      .where(drawing_documents.c.document_id == str(run_id))).first()
                if not exists:
                    raise PartRecordError("DRAWING_NOT_FOUND", str(run_id))
            conn.execute(part_links.insert().values(
                id=str(uuid4()), created_at=_now(), object_type=object_type.value, object_id=str(run_id),
                action=action.value, part_id=part_id, revision_id=revision_id, author=author, reason=reason))

    # -- drawings (05C): object id = the drawing's document id --------------------------------------
    def link_drawing(self, document_id: str, part_id: str, *, author: str, revision_id: str | None = None,
                     reason: str | None = None) -> None:
        who = _required(author, "AUTHOR_REQUIRED")
        if self.get_part(part_id) is None:
            raise PartRecordError("PART_NOT_FOUND", part_id)
        if revision_id is not None and revision_id not in {r.id for r in self.revisions(part_id)}:
            raise PartRecordError("REVISION_NOT_OF_PART", revision_id)
        self._insert_link(document_id, LinkAction.LINK, part_id, revision_id, who, (reason or "").strip() or None,
                          ObjectType.DRAWING)

    def unlink_drawing(self, document_id: str, *, author: str, reason: str) -> None:
        who = _required(author, "AUTHOR_REQUIRED")
        why = _required(reason, "REASON_REQUIRED")
        self._insert_link(document_id, LinkAction.UNLINK, None, None, who, why, ObjectType.DRAWING)

    def drawing_links(self, document_ids: list[str] | None = None) -> dict[str, RunLink]:
        """Current link per drawing document (absent = not linked to a part)."""
        with self._engine.connect() as conn:
            query = (select(part_links).where(part_links.c.object_type == ObjectType.DRAWING.value)
                     .order_by(part_links.c.created_at, literal_column("part_links.rowid")))
            if document_ids is not None:
                query = query.where(part_links.c.object_id.in_([str(d) for d in document_ids]))
            rows = conn.execute(query).all()
            part_rows = {r.id: _part(r) for r in conn.execute(select(parts)).all()}
            rev_rows = {r.id: _revision(r) for r in conn.execute(select(part_revisions)).all()}
        latest: dict[str, Any] = {}
        for row in rows:
            latest[row.object_id] = row
        return {doc: RunLink(part=part_rows.get(row.part_id) if row.action == LinkAction.LINK.value else None,
                             revision=rev_rows.get(row.revision_id) if row.revision_id else None,
                             linked_run_id=doc, author=row.author, created_at=row.created_at)
                for doc, row in latest.items()}

    def drawing_link_history(self, document_id: str) -> list[dict[str, Any]]:
        with self._engine.connect() as conn:
            rows = conn.execute(select(part_links).where(part_links.c.object_type == ObjectType.DRAWING.value)
                                .where(part_links.c.object_id == str(document_id))
                                .order_by(part_links.c.created_at, literal_column("part_links.rowid"))
                                ).mappings().all()
        return [dict(r) for r in rows]

    def run_links(self, run_ids: list[str] | None = None) -> dict[str, RunLink]:
        """Current link per run (runs without any link record are absent = not linked)."""
        roots = self._roots()
        with self._engine.connect() as conn:
            rows = conn.execute(select(part_links, literal_column("part_links.rowid").label("seq"))
                                .where(part_links.c.object_type == ObjectType.RUN.value)
                                .order_by(part_links.c.created_at, literal_column("part_links.rowid"))).all()
            part_rows = {r.id: _part(r) for r in conn.execute(select(parts)).all()}
            rev_rows = {r.id: _revision(r) for r in conn.execute(select(part_revisions)).all()}
        latest: dict[str, Any] = {}
        for row in rows:
            latest[roots.get(row.object_id, row.object_id)] = row
        wanted = run_ids if run_ids is not None else list(roots)
        result: dict[str, RunLink] = {}
        for run_id in wanted:
            row = latest.get(roots.get(str(run_id), str(run_id)))
            if row is None:
                continue
            result[str(run_id)] = RunLink(
                part=part_rows.get(row.part_id) if row.action == LinkAction.LINK.value else None,
                revision=rev_rows.get(row.revision_id) if row.revision_id else None,
                linked_run_id=row.object_id, author=row.author, created_at=row.created_at)
        return result

    def link_history(self, run_id: str) -> list[dict[str, Any]]:
        """Every link record of the run's correction chain, oldest first (audit view)."""
        roots = self._roots()
        root = roots.get(str(run_id), str(run_id))
        chain = {r for r, rt in roots.items() if rt == root} | {str(run_id)}
        with self._engine.connect() as conn:
            rows = conn.execute(select(part_links).where(part_links.c.object_type == ObjectType.RUN.value)
                                .where(part_links.c.object_id.in_(chain))
                                .order_by(part_links.c.created_at, literal_column("part_links.rowid"))
                                ).mappings().all()
        return [dict(r) for r in rows]

    # -- labels ------------------------------------------------------------------------------
    def create_label(self, name: str, *, created_by: str) -> str:
        text = _required(name, "LABEL_EMPTY")
        who = _required(created_by, "AUTHOR_REQUIRED")
        normalized = " ".join(text.split()).casefold()
        with self._engine.begin() as conn:
            found = conn.execute(select(labels.c.id).where(labels.c.normalized_name == normalized)).scalar()
            if found:
                return str(found)
            label_id = str(uuid4())
            conn.execute(labels.insert().values(id=label_id, created_at=_now(), name=text,
                                                normalized_name=normalized, created_by=who))
        return label_id

    def set_label(self, label_id: str, object_type: ObjectType, object_id: str, *, on: bool, author: str) -> None:
        who = _required(author, "AUTHOR_REQUIRED")
        with self._engine.begin() as conn:
            conn.execute(label_assignments.insert().values(
                id=str(uuid4()), created_at=_now(), label_id=label_id, object_type=object_type.value,
                object_id=str(object_id), action=(LabelAction.ADD if on else LabelAction.REMOVE).value,
                author=who))

    def labels_of(self, object_type: ObjectType, object_id: str) -> list[str]:
        with self._engine.connect() as conn:
            rows = conn.execute(
                select(label_assignments.c.label_id, label_assignments.c.action, labels.c.name)
                .join(labels, labels.c.id == label_assignments.c.label_id)
                .where(label_assignments.c.object_type == object_type.value)
                .where(label_assignments.c.object_id == str(object_id))
                .order_by(label_assignments.c.created_at, literal_column("label_assignments.rowid"))).all()
        state: dict[str, tuple[bool, str]] = {}
        for row in rows:
            state[row.label_id] = (row.action == LabelAction.ADD.value, row.name)
        return sorted(name for on, name in state.values() if on)

    # -- archive (hide; never delete) ------------------------------------------------------------
    def set_archived(self, object_type: ObjectType, object_id: str, *, archived: bool, author: str,
                     reason: str) -> None:
        who = _required(author, "AUTHOR_REQUIRED")
        why = _required(reason, "REASON_REQUIRED")
        with self._engine.begin() as conn:
            conn.execute(archive_records.insert().values(
                id=str(uuid4()), created_at=_now(), object_type=object_type.value, object_id=str(object_id),
                action=(ArchiveAction.ARCHIVE if archived else ArchiveAction.RESTORE).value,
                author=who, reason=why))

    def archived_ids(self, object_type: ObjectType) -> set[str]:
        with self._engine.connect() as conn:
            rows = conn.execute(select(archive_records.c.object_id, archive_records.c.action)
                                .where(archive_records.c.object_type == object_type.value)
                                .order_by(archive_records.c.created_at,
                                          literal_column("archive_records.rowid"))).all()
        state: dict[str, bool] = {}
        for row in rows:
            state[row.object_id] = row.action == ArchiveAction.ARCHIVE.value
        return {k for k, v in state.items() if v}
