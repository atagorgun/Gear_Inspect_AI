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
    PART_FIELD_BY_KEY,
    ArchiveAction,
    LabelAction,
    LinkAction,
    FieldScope,
    ObjectType,
    PartValueError,
    ValueSource,
    is_similar_code,
    parse_part_value,
    part_field,
    same_part_value,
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
    part_notes,
    part_revisions,
    part_value_checks,
    part_values,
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


@dataclass(frozen=True, slots=True)
class PartValue:
    """Current value of one field of a part (``revision_id`` None: part-level field, or a
    revision-level value whose revision is unknown). ``value_text`` None = unknown."""

    id: str
    part_id: str
    revision_id: str | None
    field_key: str
    value_text: str | None
    unit: str | None
    source: str  # READ / ENTERED
    source_document_id: str | None
    author: str
    reason: str | None
    created_at: str
    verified_by: str | None = None
    verified_at: str | None = None


@dataclass(frozen=True, slots=True)
class PartNote:
    id: str
    part_id: str
    revision_id: str | None
    text: str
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

    # -- part values (05D): append-only; latest row per (revision, field) is the current value ----
    def _check_slot(self, part_id: str, revision_id: str | None, key: str) -> None:
        if self.get_part(part_id) is None:
            raise PartRecordError("PART_NOT_FOUND", part_id)
        try:
            spec = part_field(key)
        except PartValueError as exc:
            raise PartRecordError(exc.code, exc.detail) from None
        if spec.scope is FieldScope.PART and revision_id is not None:
            raise PartRecordError("FIELD_IS_PART_LEVEL", key)
        if revision_id is not None and revision_id not in {r.id for r in self.revisions(part_id)}:
            raise PartRecordError("REVISION_NOT_OF_PART", revision_id)

    def _value_rows(self, part_id: str) -> list[Any]:
        with self._engine.connect() as conn:
            return list(conn.execute(select(part_values).where(part_values.c.part_id == part_id)
                                     .order_by(part_values.c.created_at, literal_column("part_values.rowid"))).all())

    def current_values(self, part_id: str) -> dict[tuple[str | None, str], PartValue]:
        """Current value per (revision id or None, field key); fields never entered are absent."""
        latest: dict[tuple[str | None, str], Any] = {}
        for row in self._value_rows(part_id):
            latest[(row.revision_id, row.field_key)] = row
        if not latest:
            return {}
        ids = [r.id for r in latest.values()]
        with self._engine.connect() as conn:
            checks = conn.execute(select(part_value_checks).where(part_value_checks.c.value_id.in_(ids))
                                  .order_by(part_value_checks.c.created_at)).all()
        checked = {c.value_id: c for c in checks}
        out: dict[tuple[str | None, str], PartValue] = {}
        for slot, row in latest.items():
            check = checked.get(row.id) if row.value_text is not None else None
            out[slot] = PartValue(id=row.id, part_id=row.part_id, revision_id=row.revision_id,
                                  field_key=row.field_key, value_text=row.value_text, unit=row.unit,
                                  source=row.source, source_document_id=row.source_document_id,
                                  author=row.author, reason=row.reason, created_at=row.created_at,
                                  verified_by=check.author if check else None,
                                  verified_at=check.created_at if check else None)
        return out

    def set_value(self, part_id: str, key: str, text: str, *, author: str, revision_id: str | None = None,
                  reason: str | None = None, source: ValueSource = ValueSource.ENTERED,
                  source_document_id: str | None = None) -> PartValue:
        """Record a value. A different current value is replaced only with a reason (both kept)."""
        who = _required(author, "AUTHOR_REQUIRED")
        self._check_slot(part_id, revision_id, key)
        try:
            value = parse_part_value(key, text)
        except PartValueError as exc:
            raise PartRecordError(exc.code, exc.detail) from None
        if source is ValueSource.READ and not source_document_id:
            raise PartRecordError("SOURCE_DOCUMENT_REQUIRED")
        current = self.current_values(part_id).get((revision_id, key))
        why = (reason or "").strip() or None
        if current is not None and current.value_text is not None:
            if same_part_value(key, current.value_text, value):
                raise PartRecordError("VALUE_UNCHANGED", value)
            if why is None:
                raise PartRecordError("REASON_REQUIRED")
        return self._insert_value(part_id, revision_id, key, value, part_field(key).unit, source,
                                  source_document_id, who, why)

    def clear_value(self, part_id: str, key: str, *, author: str, reason: str,
                    revision_id: str | None = None) -> PartValue:
        """Mark a field unknown again (the earlier value stays in the history)."""
        who = _required(author, "AUTHOR_REQUIRED")
        why = _required(reason, "REASON_REQUIRED")
        self._check_slot(part_id, revision_id, key)
        current = self.current_values(part_id).get((revision_id, key))
        if current is None or current.value_text is None:
            raise PartRecordError("VALUE_ALREADY_UNKNOWN", key)
        return self._insert_value(part_id, revision_id, key, None, None, ValueSource.ENTERED, None, who, why)

    def _insert_value(self, part_id: str, revision_id: str | None, key: str, value: str | None,
                      unit: str | None, source: ValueSource, source_document_id: str | None, author: str,
                      reason: str | None) -> PartValue:
        row = {"id": str(uuid4()), "created_at": _now(), "part_id": part_id, "revision_id": revision_id,
               "field_key": key, "value_text": value, "unit": unit, "source": source.value,
               "source_document_id": source_document_id, "author": author, "reason": reason}
        with self._engine.begin() as conn:
            conn.execute(part_values.insert().values(**row))
        return PartValue(**row)

    def verify_value(self, value_id: str, *, author: str, note: str | None = None) -> None:
        """A person checked exactly this value row. A later change is not verified."""
        who = _required(author, "AUTHOR_REQUIRED")
        with self._engine.connect() as conn:
            row = conn.execute(select(part_values).where(part_values.c.id == value_id)).first()
        if row is None:
            raise PartRecordError("VALUE_NOT_FOUND", value_id)
        current = self.current_values(row.part_id).get((row.revision_id, row.field_key))
        if current is None or current.id != value_id:
            raise PartRecordError("VALUE_NOT_CURRENT", value_id)
        if current.value_text is None:
            raise PartRecordError("VALUE_ALREADY_UNKNOWN", row.field_key)
        if current.verified_by is not None:
            raise PartRecordError("VALUE_ALREADY_VERIFIED", row.field_key)
        with self._engine.begin() as conn:
            conn.execute(part_value_checks.insert().values(id=str(uuid4()), created_at=_now(), value_id=value_id,
                                                           author=who, note=(note or "").strip() or None))

    def value_history(self, part_id: str) -> list[dict[str, Any]]:
        """Every value row and every verification of the part, oldest first."""
        rows = [dict(r._mapping, kind="VALUE") for r in self._value_rows(part_id)]
        ids = [r["id"] for r in rows]
        if ids:
            with self._engine.connect() as conn:
                checks = conn.execute(select(part_value_checks).where(part_value_checks.c.value_id.in_(ids))).all()
            by_id = {r["id"]: r for r in rows}
            for c in checks:
                v = by_id[c.value_id]
                rows.append({"kind": "CHECK", "created_at": c.created_at, "author": c.author, "note": c.note,
                             "field_key": v["field_key"], "revision_id": v["revision_id"],
                             "value_text": v["value_text"], "unit": v["unit"]})
        return sorted(rows, key=lambda r: r["created_at"])

    def part_level_values(self) -> dict[str, dict[str, str]]:
        """Current part-level values (name, customer ...) of every part, for the list and search."""
        with self._engine.connect() as conn:
            rows = conn.execute(select(part_values).where(part_values.c.revision_id.is_(None))
                                .order_by(part_values.c.created_at, literal_column("part_values.rowid"))).all()
        out: dict[str, dict[str, str]] = {}
        for row in rows:
            spec = PART_FIELD_BY_KEY.get(row.field_key)
            if spec is None or spec.scope is not FieldScope.PART:
                continue
            values = out.setdefault(row.part_id, {})
            if row.value_text is None:
                values.pop(row.field_key, None)
            else:
                values[row.field_key] = row.value_text
        return out

    # -- notes (05D) ---------------------------------------------------------------------------
    def add_note(self, part_id: str, text: str, *, author: str, revision_id: str | None = None) -> PartNote:
        body = _required(text, "NOTE_EMPTY")
        who = _required(author, "AUTHOR_REQUIRED")
        if self.get_part(part_id) is None:
            raise PartRecordError("PART_NOT_FOUND", part_id)
        if revision_id is not None and revision_id not in {r.id for r in self.revisions(part_id)}:
            raise PartRecordError("REVISION_NOT_OF_PART", revision_id)
        row = {"id": str(uuid4()), "created_at": _now(), "part_id": part_id, "revision_id": revision_id,
               "text": body, "author": who}
        with self._engine.begin() as conn:
            conn.execute(part_notes.insert().values(**row))
        return PartNote(**row)

    def notes(self, part_id: str) -> list[PartNote]:
        with self._engine.connect() as conn:
            rows = conn.execute(select(part_notes).where(part_notes.c.part_id == part_id)
                                .order_by(part_notes.c.created_at, literal_column("part_notes.rowid"))).all()
        return [PartNote(id=r.id, part_id=r.part_id, revision_id=r.revision_id, text=r.text, author=r.author,
                         created_at=r.created_at) for r in rows]

    # -- what belongs to a part (05D) -------------------------------------------------------------
    def drawings_of_part(self, part_id: str) -> dict[str, RunLink]:
        """Drawings currently linked to the part (document id -> link)."""
        return {doc: link for doc, link in self.drawing_links().items()
                if link.part is not None and link.part.id == part_id}

    def runs_of_part(self, part_id: str) -> dict[str, RunLink]:
        """Latest run of every correction chain currently linked to the part (run id -> link)."""
        roots = self._roots()
        with self._engine.connect() as conn:
            created = dict(conn.execute(select(analysis_runs.c.id, analysis_runs.c.created_at)).all())
        latest_of_chain: dict[str, str] = {}
        for run_id, root in roots.items():
            best = latest_of_chain.get(root)
            if best is None or (created.get(run_id, ""), run_id) > (created.get(best, ""), best):
                latest_of_chain[root] = run_id
        links = self.run_links(list(latest_of_chain.values()))
        return {run: link for run, link in links.items() if link.part is not None and link.part.id == part_id}

    def chain_roots(self) -> dict[str, str]:
        """Run id -> id of the first run of its correction chain."""
        return self._roots()

    def link_records_of_part(self, part_id: str) -> list[dict[str, Any]]:
        """Link and unlink records of every object that was ever linked to the part, oldest first."""
        with self._engine.connect() as conn:
            objects = {(r.object_type, r.object_id) for r in conn.execute(
                select(part_links.c.object_type, part_links.c.object_id).where(part_links.c.part_id == part_id))}
            if not objects:
                return []
            rows = conn.execute(select(part_links).where(part_links.c.object_id.in_({o for _t, o in objects}))
                                .order_by(part_links.c.created_at, literal_column("part_links.rowid"))
                                ).mappings().all()
        return [dict(r) for r in rows if (r["object_type"], r["object_id"]) in objects]

    def part_counts(self) -> dict[str, dict[str, int]]:
        """Per part: revisions, linked drawings, linked report chains, notes (for the list)."""
        out: dict[str, dict[str, int]] = {}

        def bump(part_id: str, what: str) -> None:
            out.setdefault(part_id, {"revisions": 0, "drawings": 0, "reports": 0, "notes": 0})[what] += 1

        with self._engine.connect() as conn:
            for (part_id,) in conn.execute(select(part_revisions.c.part_id)).all():
                bump(part_id, "revisions")
            for (part_id,) in conn.execute(select(part_notes.c.part_id)).all():
                bump(part_id, "notes")
        for link in self.drawing_links().values():
            if link.part is not None:
                bump(link.part.id, "drawings")
        roots = self._roots()
        seen: set[tuple[str, str]] = set()
        for run_id, link in self.run_links().items():
            if link.part is not None and (link.part.id, roots.get(run_id, run_id)) not in seen:
                seen.add((link.part.id, roots.get(run_id, run_id)))
                bump(link.part.id, "reports")
        return out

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

    def all_labels(self) -> list[tuple[str, str]]:
        """(label id, name) of every label, by name."""
        with self._engine.connect() as conn:
            rows = conn.execute(select(labels.c.id, labels.c.name)).all()
        return sorted(((r.id, r.name) for r in rows), key=lambda x: x[1].casefold())

    def labels_by_object(self, object_type: ObjectType) -> dict[str, list[str]]:
        """Current label names per object id (latest ADD/REMOVE record per label wins)."""
        with self._engine.connect() as conn:
            rows = conn.execute(
                select(label_assignments.c.object_id, label_assignments.c.label_id, label_assignments.c.action,
                       labels.c.name)
                .join(labels, labels.c.id == label_assignments.c.label_id)
                .where(label_assignments.c.object_type == object_type.value)
                .order_by(label_assignments.c.created_at, literal_column("label_assignments.rowid"))).all()
        state: dict[str, dict[str, tuple[bool, str]]] = {}
        for row in rows:
            state.setdefault(row.object_id, {})[row.label_id] = (row.action == LabelAction.ADD.value, row.name)
        result = {}
        for obj, per in state.items():
            names = sorted((name for on, name in per.values() if on), key=str.casefold)
            if names:
                result[obj] = names
        return result

    def label_history(self, object_type: ObjectType, object_id: str) -> list[dict[str, Any]]:
        with self._engine.connect() as conn:
            rows = conn.execute(
                select(label_assignments.c.created_at, label_assignments.c.action, label_assignments.c.author,
                       labels.c.name)
                .join(labels, labels.c.id == label_assignments.c.label_id)
                .where(label_assignments.c.object_type == object_type.value)
                .where(label_assignments.c.object_id == str(object_id))
                .order_by(label_assignments.c.created_at, literal_column("label_assignments.rowid"))).mappings().all()
        return [dict(r) for r in rows]

    def archive_history(self, object_type: ObjectType, object_id: str) -> list[dict[str, Any]]:
        with self._engine.connect() as conn:
            rows = conn.execute(
                select(archive_records.c.created_at, archive_records.c.action, archive_records.c.author,
                       archive_records.c.reason)
                .where(archive_records.c.object_type == object_type.value)
                .where(archive_records.c.object_id == str(object_id))
                .order_by(archive_records.c.created_at, literal_column("archive_records.rowid"))).mappings().all()
        return [dict(r) for r in rows]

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
