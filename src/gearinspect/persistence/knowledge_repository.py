"""06C: the knowledge-base tables (migration 0010). Plain SQL; every value is a bound parameter."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Engine

SETTING_FIELDS = ("title", "edition", "standard_number", "category", "authority", "brand", "ai_enabled", "archived")

# A document with its newest settings row (when one exists) and its indexing state.
_DOCUMENTS = """
SELECT d.id AS id, d.document_id AS document_id, d.page_count AS page_count, d.imported_at AS imported_at,
       d.imported_by AS imported_by, d.access_status AS access_status, d.note AS note,
       COALESCE(s.title, d.title) AS title, CASE WHEN s.id IS NULL THEN d.edition ELSE s.edition END AS edition,
       s.standard_number AS standard_number, COALESCE(s.category, d.category) AS category,
       COALESCE(s.authority, d.authority) AS authority, s.brand AS brand,
       COALESCE(s.ai_enabled, 1) AS ai_enabled, COALESCE(s.archived, 0) AS archived,
       k.status AS status, COALESCE(k.pages_done, 0) AS pages_done, COALESCE(k.failed_pages, 0) AS failed_pages,
       COALESCE(k.flagged, 0) AS flagged, k.message AS message, k.index_version AS index_version
FROM library_documents AS d
LEFT JOIN library_settings AS s ON s.id = (SELECT MAX(id) FROM library_settings WHERE library_id = d.id)
LEFT JOIN kb_state AS k ON k.library_id = d.id
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class KnowledgeRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def _rows(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self._engine.connect() as conn:
            return [dict(r) for r in conn.exec_driver_sql(sql, params).mappings().all()]

    def has_fts(self) -> bool:
        return bool(self._rows("SELECT 1 AS x FROM sqlite_master WHERE type = 'table' AND name = 'kb_fts'"))

    def documents(self, *, include_archived: bool = False) -> list[dict[str, Any]]:
        rows = self._rows(_DOCUMENTS + " ORDER BY d.imported_at DESC")
        return [r for r in rows if include_archived or not r["archived"]]

    def document(self, library_id: str) -> dict[str, Any] | None:
        rows = self._rows(_DOCUMENTS + " WHERE d.id = ?", (library_id,))
        return rows[0] if rows else None

    def save_settings(self, library_id: str, author: str, changes: dict[str, Any]) -> None:
        current = self.document(library_id)
        if current is None:
            raise KeyError(library_id)
        unknown = set(changes) - set(SETTING_FIELDS)
        if unknown:
            raise ValueError(f"unknown settings: {sorted(unknown)}")
        values = {k: changes.get(k, current[k]) for k in SETTING_FIELDS}
        columns = ("library_id", "created_at", "author", *SETTING_FIELDS)
        with self._engine.begin() as conn:
            conn.exec_driver_sql(
                f"INSERT INTO library_settings ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
                (library_id, _now(), author, *(values[k] for k in SETTING_FIELDS)))

    # -- indexing state ---------------------------------------------------------------------------
    def state(self, library_id: str) -> dict[str, Any] | None:
        rows = self._rows("SELECT * FROM kb_state WHERE library_id = ?", (library_id,))
        return rows[0] if rows else None

    def set_state(self, library_id: str, **values: Any) -> None:
        current = self.state(library_id) or {
            "library_id": library_id, "status": "PENDING", "pages_done": 0, "page_count": 0, "failed_pages": 0,
            "flagged": 0, "index_version": 0, "clause": "", "heading": "", "message": None}
        current.update(values, updated_at=_now())
        columns = list(current)
        with self._engine.begin() as conn:
            conn.exec_driver_sql(
                f"INSERT OR REPLACE INTO kb_state ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
                tuple(current[c] for c in columns))

    def page_texts(self, library_id: str) -> dict[int, tuple[str, str]]:
        """Stored page text (and reading method) by page index."""
        rows = self._rows("SELECT page_index, source, text FROM library_pages WHERE library_id = ?", (library_id,))
        return {int(r["page_index"]): (r["source"], r["text"]) for r in rows}

    def add_page_text(self, library_id: str, page_index: int, source: str, text: str) -> None:
        """Append the text of a page once (the page search of the library)."""
        from uuid import uuid4

        with self._engine.begin() as conn:
            done = conn.exec_driver_sql("INSERT OR IGNORE INTO library_pages (id, library_id, page_index, source, text) "
                                        "VALUES (?, ?, ?, ?, ?)", (str(uuid4()), library_id, page_index, source, text))
            if done.rowcount and conn.exec_driver_sql(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'library_fts'").first():
                conn.exec_driver_sql("INSERT INTO library_fts(text, library_id, page_index) VALUES (?, ?, ?)",
                                     (text, library_id, page_index))

    # -- chunks -----------------------------------------------------------------------------------
    def add_page_chunks(self, library_id: str, page_index: int, rows: list[dict[str, Any]],
                        state: dict[str, Any]) -> None:
        """One page's passages and the progress, in one transaction (so an interruption can resume)."""
        fts = self.has_fts()
        with self._engine.begin() as conn:
            self._delete_chunks(conn, "library_id = ? AND page_index = ?", (library_id, page_index), fts)
            for seq, row in enumerate(rows):
                values = {"library_id": library_id, "page_index": page_index, "seq": seq, **row}
                columns = list(values)
                done = conn.exec_driver_sql(
                    f"INSERT INTO kb_chunks ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
                    tuple(values[c] for c in columns))
                if fts:
                    conn.exec_driver_sql("INSERT INTO kb_fts(rowid, norm) VALUES (?, ?)", (done.lastrowid, row["norm"]))
            columns = list(state)
            conn.exec_driver_sql(f"UPDATE kb_state SET {', '.join(c + ' = ?' for c in columns)}, updated_at = ? "
                                 "WHERE library_id = ?", (*(state[c] for c in columns), _now(), library_id))

    @staticmethod
    def _delete_chunks(conn: Any, where: str, params: tuple[Any, ...], fts: bool) -> None:
        if fts:
            conn.exec_driver_sql(f"DELETE FROM kb_fts WHERE rowid IN (SELECT id FROM kb_chunks WHERE {where})", params)
        conn.exec_driver_sql(f"DELETE FROM kb_vectors WHERE chunk_id IN (SELECT id FROM kb_chunks WHERE {where})",
                             params)
        conn.exec_driver_sql(f"DELETE FROM kb_chunks WHERE {where}", params)

    def remove_index(self, library_id: str) -> None:
        with self._engine.begin() as conn:
            self._delete_chunks(conn, "library_id = ?", (library_id,), self.has_fts())
            conn.exec_driver_sql("DELETE FROM kb_state WHERE library_id = ?", (library_id,))

    def chunks(self, ids: list[int]) -> dict[int, dict[str, Any]]:
        if not ids:
            return {}
        rows = self._rows(f"SELECT * FROM kb_chunks WHERE id IN ({', '.join('?' * len(ids))})", tuple(ids))
        return {int(r["id"]): r for r in rows}

    def outline(self, library_id: str) -> dict[str, str]:
        """Clause number -> title as read so far (to continue an interrupted document)."""
        rows = self._rows("SELECT clause, heading FROM kb_chunks WHERE library_id = ? AND clause <> '' "
                          "GROUP BY clause ORDER BY MIN(id)", (library_id,))
        return {r["clause"]: r["heading"] for r in rows}

    def last_position(self, library_id: str, page_index: int) -> tuple[str, str]:
        """(clause, heading) in force where ``page_index`` begins."""
        rows = self._rows("SELECT clause, heading FROM kb_chunks WHERE library_id = ? AND page_index < ? "
                          "ORDER BY page_index DESC, seq DESC LIMIT 1", (library_id, page_index))
        return (rows[0]["clause"], rows[0]["heading"]) if rows else ("", "")

    def index_summary(self, library_id: str, provider: str | None = None) -> dict[str, Any]:
        """What was read of one document: pages by method, unread pages, passages and vectors."""
        pages = {int(r["page_index"]): r["source"] for r in self._rows(
            "SELECT page_index, source FROM library_pages WHERE library_id = ?", (library_id,))}
        chunks = self._rows("SELECT page_index, method, COUNT(*) AS n FROM kb_chunks WHERE library_id = ? "
                            "GROUP BY page_index, method", (library_id,))
        pages.update({int(r["page_index"]): r["method"] for r in chunks})
        vectors = 0
        if provider:
            vectors = int(self._rows("SELECT COUNT(*) AS n FROM kb_vectors AS v JOIN kb_chunks AS c ON "
                                     "c.id = v.chunk_id WHERE c.library_id = ? AND v.provider = ?",
                                     (library_id, provider))[0]["n"])
        return {"pages": pages, "chunks": sum(int(r["n"]) for r in chunks), "vectors": vectors}

    def fingerprint(self, library_id: str) -> tuple[str, ...]:
        """The passages' normalised text (to find two files with the same content)."""
        return tuple(r["norm"] for r in self._rows(
            "SELECT norm FROM kb_chunks WHERE library_id = ? AND LENGTH(norm) > 60 ORDER BY id LIMIT 400",
            (library_id,)))

    def neighbours(self, library_id: str, chunk_id: int) -> list[dict[str, Any]]:
        """The passages just before and after one passage of a document, in reading order."""
        before = self._rows("SELECT * FROM kb_chunks WHERE library_id = ? AND id < ? ORDER BY id DESC LIMIT 1",
                            (library_id, chunk_id))
        after = self._rows("SELECT * FROM kb_chunks WHERE library_id = ? AND id > ? ORDER BY id LIMIT 1",
                           (library_id, chunk_id))
        return before + after

    def chunk_count(self, library_id: str | None = None) -> int:
        if library_id is None:
            return int(self._rows("SELECT COUNT(*) AS n FROM kb_chunks")[0]["n"])
        return int(self._rows("SELECT COUNT(*) AS n FROM kb_chunks WHERE library_id = ?", (library_id,))[0]["n"])

    def search_fts(self, match: str, library_ids: list[str], limit: int) -> list[int]:
        if not match or not library_ids:
            return []
        sql = ("SELECT c.id AS id FROM kb_fts JOIN kb_chunks AS c ON c.id = kb_fts.rowid "
               f"WHERE kb_fts MATCH ? AND c.library_id IN ({', '.join('?' * len(library_ids))}) "
               "ORDER BY bm25(kb_fts) LIMIT ?")
        return [int(r["id"]) for r in self._rows(sql, (match, *library_ids, limit))]

    def search_like(self, phrases: list[str], library_ids: list[str], limit: int) -> list[int]:
        if not phrases or not library_ids:
            return []
        escaped = [p.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") for p in phrases[:40]]
        where = " OR ".join("norm LIKE ? ESCAPE '\\'" for _ in escaped)
        sql = (f"SELECT id FROM kb_chunks WHERE ({where}) AND library_id IN ({', '.join('?' * len(library_ids))}) "
               "ORDER BY id LIMIT ?")
        params = (*(f"%{p}%" for p in escaped), *library_ids, limit)
        return [int(r["id"]) for r in self._rows(sql, params)]

    # -- vectors ----------------------------------------------------------------------------------
    def missing_vectors(self, provider: str, library_ids: list[str], limit: int) -> list[dict[str, Any]]:
        if not library_ids:
            return []
        sql = (f"SELECT c.id AS id, c.text AS text FROM kb_chunks AS c WHERE c.library_id IN "
               f"({', '.join('?' * len(library_ids))}) AND NOT EXISTS (SELECT 1 FROM kb_vectors AS v "
               "WHERE v.chunk_id = c.id AND v.provider = ?) ORDER BY c.id LIMIT ?")
        return self._rows(sql, (*library_ids, provider, limit))

    def add_vectors(self, provider: str, vectors: list[tuple[int, bytes]]) -> None:
        with self._engine.begin() as conn:
            for chunk_id, blob in vectors:
                conn.exec_driver_sql("INSERT OR REPLACE INTO kb_vectors (chunk_id, provider, vector) "
                                     "SELECT ?, ?, ? WHERE EXISTS (SELECT 1 FROM kb_chunks WHERE id = ?)",
                                     (chunk_id, provider, blob, chunk_id))

    def vectors(self, provider: str, library_ids: list[str]) -> list[tuple[int, bytes]]:
        if not library_ids:
            return []
        sql = ("SELECT v.chunk_id AS id, v.vector AS vector FROM kb_vectors AS v JOIN kb_chunks AS c ON c.id = "
               f"v.chunk_id WHERE v.provider = ? AND c.library_id IN ({', '.join('?' * len(library_ids))})")
        return [(int(r["id"]), r["vector"]) for r in self._rows(sql, (provider, *library_ids))]


def flags_of(row: dict[str, Any]) -> list[str]:
    return json.loads(row.get("flags") or "[]")
