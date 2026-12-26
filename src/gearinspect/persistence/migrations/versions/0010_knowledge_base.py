"""06C: knowledge base (document settings log and rebuildable search index).

Revision ID: 0010_knowledge_base
Revises: 0009_ai_commentary

Additive only. ``library_settings`` is append-only: the newest row of a document holds its edited
metadata, whether the AI may use it and whether it is archived. ``kb_state``, ``kb_chunks``,
``kb_fts`` and ``kb_vectors`` are derived from the stored originals and can be rebuilt at any time;
rows are replaced or removed there, never in the records above.
"""

from __future__ import annotations

from alembic import op

revision = "0010_knowledge_base"
down_revision = "0009_ai_commentary"
branch_labels = None
depends_on = None

_TABLES = (
    """CREATE TABLE library_settings (
        id INTEGER PRIMARY KEY AUTOINCREMENT, library_id VARCHAR(36) NOT NULL REFERENCES library_documents(id),
        created_at VARCHAR(40) NOT NULL, author TEXT NOT NULL, title TEXT NOT NULL, edition TEXT,
        standard_number TEXT, category VARCHAR(40) NOT NULL, authority VARCHAR(40) NOT NULL,
        brand VARCHAR(40), ai_enabled INTEGER NOT NULL, archived INTEGER NOT NULL)""",
    "CREATE INDEX ix_library_settings_doc ON library_settings (library_id)",
    """CREATE TABLE kb_state (
        library_id VARCHAR(36) PRIMARY KEY REFERENCES library_documents(id), status VARCHAR(20) NOT NULL,
        pages_done INTEGER NOT NULL, page_count INTEGER NOT NULL, failed_pages INTEGER NOT NULL,
        flagged INTEGER NOT NULL, index_version INTEGER NOT NULL, clause TEXT NOT NULL, heading TEXT NOT NULL,
        message TEXT, updated_at VARCHAR(40) NOT NULL)""",
    """CREATE TABLE kb_chunks (
        id INTEGER PRIMARY KEY AUTOINCREMENT, library_id VARCHAR(36) NOT NULL REFERENCES library_documents(id),
        page_index INTEGER NOT NULL, seq INTEGER NOT NULL, printed_page TEXT NOT NULL, clause TEXT NOT NULL,
        heading TEXT NOT NULL, kind VARCHAR(10) NOT NULL, text TEXT NOT NULL, norm TEXT NOT NULL, bbox TEXT,
        method VARCHAR(40) NOT NULL, confidence TEXT, flags TEXT NOT NULL)""",
    "CREATE INDEX ix_kb_chunks_doc ON kb_chunks (library_id, page_index)",
    """CREATE TABLE kb_vectors (
        chunk_id INTEGER NOT NULL REFERENCES kb_chunks(id) ON DELETE CASCADE, provider VARCHAR(200) NOT NULL,
        vector BLOB NOT NULL, PRIMARY KEY (chunk_id, provider))""",
)


def upgrade() -> None:
    conn = op.get_bind()
    for statement in _TABLES:
        conn.exec_driver_sql(statement)
    for action in ("UPDATE", "DELETE"):
        op.execute(f"CREATE TRIGGER library_settings_no_{action.lower()} BEFORE {action} ON library_settings "
                   "BEGIN SELECT RAISE(ABORT, 'library_settings is append-only'); END")
    try:
        conn.exec_driver_sql("CREATE VIRTUAL TABLE kb_fts USING fts5(norm, tokenize = 'unicode61 remove_diacritics 2')")
    except Exception:  # noqa: BLE001 - SQLite without FTS5: the plain search is used
        pass


def downgrade() -> None:
    for table in ("kb_fts", "kb_vectors", "kb_chunks", "kb_state", "library_settings"):
        op.execute(f"DROP TABLE IF EXISTS {table}")
