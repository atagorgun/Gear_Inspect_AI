"""05G Reference Data Archive storage (append-only; the current state is the latest row)."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import Engine, literal_column, select

from gearinspect.domain.reference import (
    DeclaredLabel,
    LinkKind,
    RefDocType,
    ReferenceRecordError,
    Split,
    ValueAction,
    ValueEntry,
    ValueKey,
    ValueLayer,
    is_irreversible,
    joined_split,
    split_change_refusal,
    validate_value,
)

from .schema import (
    documents,
    reference_groups,
    reference_item_meta,
    reference_items,
    reference_links,
    reference_memberships,
    reference_seals,
    reference_split_log,
    reference_values,
)

META_FIELDS = ("doc_type", "vendor", "part_code", "part_revision", "source_note", "licence_note",
               "declared_label")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _author(author: str) -> str:
    text = (author or "").strip()
    if not text:
        raise ReferenceRecordError("AUTHOR_REQUIRED")
    return text


def _ordered(table: Any) -> tuple[Any, Any]:
    return table.c.created_at, literal_column(f"{table.name}.rowid")


@dataclass(frozen=True, slots=True)
class ReferenceItem:
    id: str
    document_id: str
    file_name: str
    sha256: str
    size_bytes: int
    added_at: str
    created_by: str
    meta: dict[str, str | None]
    group_id: str
    split: Split
    group_size: int
    value_counts: dict[str, int] = field(default_factory=dict)

    @property
    def declared_label(self) -> str | None:
        return self.meta.get("declared_label")


@dataclass(frozen=True, slots=True)
class StoredValue:
    id: str
    created_at: str
    layer: ValueLayer
    key: ValueKey
    entry: ValueEntry | None  # None: cleared
    reader_version: str | None
    source_run_id: str | None
    author: str
    reason: str | None


class ReferenceRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    # -- items -----------------------------------------------------------------------------
    def item_for_document(self, document_id: str) -> str | None:
        with self._engine.connect() as conn:
            found = conn.execute(select(reference_items.c.id)
                                 .where(reference_items.c.document_id == str(document_id))).scalar()
        return str(found) if found else None

    def add_item(self, document_id: str, *, author: str) -> str:
        """Archive entry for a stored document (one per document hash) in a new, unassigned group."""
        who = _author(author)
        existing = self.item_for_document(document_id)
        if existing is not None:
            raise ReferenceRecordError("ALREADY_IN_ARCHIVE", existing)
        item_id, group_id, now = str(uuid4()), str(uuid4()), _now()
        with self._engine.begin() as conn:
            if conn.execute(select(documents.c.id).where(documents.c.id == str(document_id))).first() is None:
                raise ReferenceRecordError("DOCUMENT_NOT_FOUND", str(document_id))
            conn.execute(reference_items.insert().values(id=item_id, created_at=now, document_id=str(document_id),
                                                         created_by=who))
            conn.execute(reference_groups.insert().values(id=group_id, created_at=now, created_by=who))
            conn.execute(reference_memberships.insert().values(id=str(uuid4()), created_at=now, item_id=item_id,
                                                               group_id=group_id, author=who, reason=None))
        return item_id

    def _memberships(self, conn: Any) -> dict[str, str]:
        rows = conn.execute(select(reference_memberships.c.item_id, reference_memberships.c.group_id)
                            .order_by(*_ordered(reference_memberships))).all()
        return {r.item_id: r.group_id for r in rows}

    def _splits(self, conn: Any) -> dict[str, Split]:
        rows = conn.execute(select(reference_split_log.c.group_id, reference_split_log.c.new_split)
                            .order_by(*_ordered(reference_split_log))).all()
        return {r.group_id: Split(r.new_split) for r in rows}

    def _metas(self, conn: Any) -> dict[str, dict[str, str | None]]:
        rows = conn.execute(select(reference_item_meta).order_by(*_ordered(reference_item_meta))).all()
        return {r.item_id: {k: getattr(r, k) for k in META_FIELDS} for r in rows}

    def items(self) -> list[ReferenceItem]:
        """Every archive entry, newest first, with its current metadata, group and split."""
        with self._engine.connect() as conn:
            rows = conn.execute(
                select(reference_items, documents.c.original_name, documents.c.sha256, documents.c.size_bytes)
                .join(documents, documents.c.id == reference_items.c.document_id)
                .order_by(reference_items.c.created_at.desc(), literal_column("reference_items.rowid").desc())
            ).all()
            groups, splits, metas = self._memberships(conn), self._splits(conn), self._metas(conn)
            counts: dict[str, Counter[str]] = defaultdict(Counter)
            for item_id, layer_values in self._current_values(conn).items():
                for (layer, _key), value in layer_values.items():
                    if value.entry is not None:
                        counts[item_id][layer] += 1
        sizes = Counter(groups.values())
        empty = {k: None for k in META_FIELDS}
        return [ReferenceItem(id=r.id, document_id=r.document_id, file_name=r.original_name, sha256=r.sha256,
                              size_bytes=r.size_bytes, added_at=r.created_at, created_by=r.created_by,
                              meta=metas.get(r.id, dict(empty)), group_id=groups[r.id],
                              split=splits.get(groups[r.id], Split.UNASSIGNED), group_size=sizes[groups[r.id]],
                              value_counts=dict(counts.get(r.id, {})))
                for r in rows]

    def get_item(self, item_id: str) -> ReferenceItem | None:
        return next((i for i in self.items() if i.id == item_id), None)

    # -- metadata (all optional) -----------------------------------------------------------
    def set_meta(self, item_id: str, values: dict[str, str | None], *, author: str) -> None:
        who = _author(author)
        clean: dict[str, str | None] = {}
        for key in META_FIELDS:
            text = " ".join((values.get(key) or "").split()) or None
            clean[key] = text
        if clean["doc_type"] is not None:
            clean["doc_type"] = RefDocType(clean["doc_type"]).value
        if clean["declared_label"] is not None:
            clean["declared_label"] = DeclaredLabel(clean["declared_label"].upper()).value
        self._require_item(item_id)
        with self._engine.begin() as conn:
            conn.execute(reference_item_meta.insert().values(id=str(uuid4()), created_at=_now(), item_id=item_id,
                                                             author=who, **clean))

    def meta_history(self, item_id: str) -> list[dict[str, Any]]:
        with self._engine.connect() as conn:
            rows = conn.execute(select(reference_item_meta).where(reference_item_meta.c.item_id == item_id)
                                .order_by(*_ordered(reference_item_meta))).all()
        return [dict(r._mapping) for r in rows]

    def _require_item(self, item_id: str) -> None:
        with self._engine.connect() as conn:
            if conn.execute(select(reference_items.c.id).where(reference_items.c.id == item_id)).first() is None:
                raise ReferenceRecordError("ITEM_NOT_FOUND", item_id)

    # -- groups and splits -----------------------------------------------------------------
    def group_of(self, item_id: str) -> str:
        with self._engine.connect() as conn:
            group = self._memberships(conn).get(item_id)
        if group is None:
            raise ReferenceRecordError("ITEM_NOT_FOUND", item_id)
        return group

    def members(self, group_id: str) -> list[str]:
        with self._engine.connect() as conn:
            return sorted(i for i, g in self._memberships(conn).items() if g == group_id)

    def split_of(self, group_id: str) -> Split:
        with self._engine.connect() as conn:
            return self._splits(conn).get(group_id, Split.UNASSIGNED)

    def set_split(self, group_id: str, new: Split, *, author: str, reason: str | None = None) -> bool:
        """Change the split of a group by the rules of ``split_change_refusal``.

        Returns True when the change is irreversible (protected -> development), which needs a reason.
        """
        who = _author(author)
        old = self.split_of(group_id)
        refusal = split_change_refusal(old, Split(new))
        if refusal:
            raise ReferenceRecordError(refusal, f"{old} -> {new}")
        irreversible = is_irreversible(old, Split(new))
        text = (reason or "").strip() or None
        if irreversible and text is None:
            raise ReferenceRecordError("REASON_REQUIRED")
        with self._engine.begin() as conn:
            conn.execute(reference_split_log.insert().values(id=str(uuid4()), created_at=_now(), group_id=group_id,
                                                             old_split=old.value, new_split=Split(new).value,
                                                             author=who, reason=text))
        return irreversible

    def split_history(self, group_id: str) -> list[dict[str, Any]]:
        with self._engine.connect() as conn:
            rows = conn.execute(select(reference_split_log).where(reference_split_log.c.group_id == group_id)
                                .order_by(*_ordered(reference_split_log))).all()
        return [dict(r._mapping) for r in rows]

    def join(self, item_id: str, other_item_id: str, kind: LinkKind, *, author: str, note: str | None = None) -> str:
        """Put two items (and their whole groups) into one group; returns the group id.

        The groups must share a split (or one of them be unassigned): a copy or a repeat of a
        validation document can never sit in the development set, and the other way round.
        """
        who = _author(author)
        if item_id == other_item_id:
            raise ReferenceRecordError("SAME_ITEM")
        a, b = self.group_of(item_id), self.group_of(other_item_id)
        split_a, split_b = self.split_of(a), self.split_of(b)
        joined_split(split_a, split_b)  # raises SPLIT_MISMATCH
        # keep the group that already has a split (or the other item's group)
        target, source = (a, b) if split_b is Split.UNASSIGNED and split_a is not Split.UNASSIGNED else (b, a)
        now = _now()
        with self._engine.begin() as conn:
            conn.execute(reference_links.insert().values(id=str(uuid4()), created_at=now, item_id=item_id,
                                                         other_item_id=other_item_id, kind=LinkKind(kind).value,
                                                         author=who, note=(note or "").strip() or None))
            if source != target:
                moved = [i for i, g in self._memberships(conn).items() if g == source]
                for member in moved:
                    conn.execute(reference_memberships.insert().values(
                        id=str(uuid4()), created_at=now, item_id=member, group_id=target, author=who,
                        reason=f"JOIN:{LinkKind(kind).value}"))
        return target

    def links_of(self, item_id: str) -> list[dict[str, Any]]:
        with self._engine.connect() as conn:
            rows = conn.execute(select(reference_links)
                                .where((reference_links.c.item_id == item_id)
                                       | (reference_links.c.other_item_id == item_id))
                                .order_by(*_ordered(reference_links))).all()
        return [dict(r._mapping) for r in rows]

    # -- values ----------------------------------------------------------------------------
    def add_value(self, item_id: str, layer: ValueLayer, key: ValueKey, entry: ValueEntry | None, *, author: str,
                  reason: str | None = None, reader_version: str | None = None,
                  source_run_id: str | None = None) -> str:
        """Append one value row; ``entry`` None clears the slot. VERIFIED needs a reason."""
        who = _author(author)
        layer = ValueLayer(layer)
        text = (reason or "").strip() or None
        if layer is ValueLayer.VERIFIED and text is None:
            raise ReferenceRecordError("REASON_REQUIRED")
        if layer is ValueLayer.READER and not (reader_version or "").strip():
            raise ReferenceRecordError("READER_VERSION_REQUIRED")
        if entry is not None:
            key, entry = validate_value(key, entry)
        elif not key.parameter.strip():
            raise ReferenceRecordError("PARAMETER_REQUIRED")
        self._require_item(item_id)
        value_id = str(uuid4())
        with self._engine.begin() as conn:
            conn.execute(reference_values.insert().values(
                id=value_id, created_at=_now(), item_id=item_id, layer=layer.value,
                action=(ValueAction.SET if entry is not None else ValueAction.CLEAR).value,
                parameter=key.parameter.strip(), page=key.page, case_name=key.case, flank=key.flank, tooth=key.tooth,
                value=entry.value if entry else None, lower=(entry.lower or None) if entry else None,
                upper=(entry.upper or None) if entry else None, unit=(entry.unit or None) if entry else None,
                status=(entry.status or None) if entry else None, reader_version=reader_version,
                source_run_id=source_run_id, author=who, reason=text))
        return value_id

    @staticmethod
    def _stored(r: Any) -> StoredValue:
        key = ValueKey(r.parameter, r.page, r.case_name, r.flank, r.tooth)
        entry = None if r.action == ValueAction.CLEAR.value else ValueEntry(
            r.value or "", r.lower or "", r.upper or "", r.unit or "", r.status or "")
        return StoredValue(r.id, r.created_at, ValueLayer(r.layer), key, entry, r.reader_version, r.source_run_id,
                           r.author, r.reason)

    def _current_values(self, conn: Any, item_id: str | None = None
                        ) -> dict[str, dict[tuple[str, tuple[Any, ...]], StoredValue]]:
        query = select(reference_values).order_by(*_ordered(reference_values))
        if item_id is not None:
            query = query.where(reference_values.c.item_id == item_id)
        out: dict[str, dict[tuple[str, tuple[Any, ...]], StoredValue]] = defaultdict(dict)
        for r in conn.execute(query).all():
            v = self._stored(r)
            out[r.item_id][(v.layer.value, v.key.as_tuple())] = v
        return out

    def current_values(self, item_id: str) -> list[StoredValue]:
        """Values in force (cleared slots left out), ordered by layer and slot."""
        with self._engine.connect() as conn:
            found = self._current_values(conn, item_id).get(item_id, {})
        order = {layer.value: i for i, layer in enumerate(ValueLayer)}
        return sorted((v for v in found.values() if v.entry is not None),
                      key=lambda v: (order[v.layer.value], v.key.as_tuple()))

    def all_current_values(self) -> dict[str, list[StoredValue]]:
        with self._engine.connect() as conn:
            found = self._current_values(conn)
        return {item: [v for v in slots.values() if v.entry is not None] for item, slots in found.items()}

    def value_history(self, item_id: str) -> list[StoredValue]:
        with self._engine.connect() as conn:
            rows = conn.execute(select(reference_values).where(reference_values.c.item_id == item_id)
                                .order_by(*_ordered(reference_values))).all()
        return [self._stored(r) for r in rows]

    # -- seals -----------------------------------------------------------------------------
    def add_seal(self, split: Split, manifest_json: str, manifest_sha256: str, *, author: str,
                 note: str | None = None) -> str:
        who = _author(author)
        seal_id = str(uuid4())
        with self._engine.begin() as conn:
            conn.execute(reference_seals.insert().values(id=seal_id, created_at=_now(), split=Split(split).value,
                                                         author=who, note=(note or "").strip() or None,
                                                         manifest_json=manifest_json, manifest_sha256=manifest_sha256))
        return seal_id

    def seals(self) -> list[dict[str, Any]]:
        with self._engine.connect() as conn:
            rows = conn.execute(select(reference_seals).order_by(*_ordered(reference_seals))).all()
        return [dict(r._mapping) for r in rows]
