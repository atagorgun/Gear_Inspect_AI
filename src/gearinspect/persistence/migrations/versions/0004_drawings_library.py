"""S4: drawing verdict columns, requirement confirmations, standards/document library.

Revision ID: 0004_drawings_library
Revises: 0003_ocr_pages

Existing rows are not changed: new columns are nullable or have a default that
states the only scope older runs had (REPORT_LIMITS). The full-text index
(SQLite FTS5) is created only when the SQLite build supports it; library pages
are kept in a plain append-only table as well, so search works without FTS5.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004_drawings_library"
down_revision = "0003_ocr_pages"
branch_labels = None
depends_on = None

NEW_APPEND_ONLY = ("requirement_reviews", "library_documents", "library_pages")


def fts5_available(conn) -> bool:  # type: ignore[no-untyped-def]
    try:
        conn.exec_driver_sql("CREATE VIRTUAL TABLE temp.__gi_fts5_probe USING fts5(x)")
        conn.exec_driver_sql("DROP TABLE temp.__gi_fts5_probe")
        return True
    except Exception:  # noqa: BLE001 - any failure means: not available
        return False


def upgrade() -> None:
    with op.batch_alter_table("analysis_runs", recreate="never") as batch:
        batch.add_column(sa.Column("drawing_document_id", sa.String(36), nullable=True))
        batch.add_column(sa.Column("drawing_verdict", sa.String(40), nullable=True))
    with op.batch_alter_table("analysis_results", recreate="never") as batch:
        batch.add_column(sa.Column("requirement_scope", sa.String(40), nullable=False,
                                   server_default="REPORT_LIMITS"))
        batch.add_column(sa.Column("requirement_id", sa.String(36), nullable=True))

    op.create_table(
        "requirement_reviews",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("drawing_document_id", sa.String(36), sa.ForeignKey("documents.id"), nullable=False),
        sa.Column("requirement_key", sa.Text, nullable=False),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("source_run_id", sa.String(36), sa.ForeignKey("analysis_runs.id"), nullable=False),
        sa.Column("new_run_id", sa.String(36), sa.ForeignKey("analysis_runs.id"), nullable=False),
        sa.Column("author", sa.Text, nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("snapshot_json", sa.Text, nullable=False),
    )
    op.create_index("ix_requirement_reviews_drawing", "requirement_reviews", ["drawing_document_id"])

    op.create_table(
        "library_documents",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("document_id", sa.String(36), sa.ForeignKey("documents.id"), nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("edition", sa.Text, nullable=True),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("authority", sa.String(40), nullable=False),
        sa.Column("access_status", sa.String(40), nullable=False),
        sa.Column("language", sa.String(20), nullable=True),
        sa.Column("page_count", sa.Integer, nullable=False),
        sa.Column("imported_at", sa.String(40), nullable=False),
        sa.Column("imported_by", sa.Text, nullable=False),
        sa.Column("note", sa.Text, nullable=True),
    )
    op.create_table(
        "library_pages",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("library_id", sa.String(36), sa.ForeignKey("library_documents.id"), nullable=False),
        sa.Column("page_index", sa.Integer, nullable=False),
        sa.Column("source", sa.String(40), nullable=False),
        sa.Column("text", sa.Text, nullable=False),
    )
    op.create_index("ux_library_pages_doc_page", "library_pages", ["library_id", "page_index"], unique=True)
    for table in NEW_APPEND_ONLY:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER {table}_no_{action.lower()} BEFORE {action} ON {table} "
                f"BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END"
            )
    conn = op.get_bind()
    if fts5_available(conn):
        # Search index only (rebuildable from library_pages); unicode61 folds case and diacritics.
        conn.exec_driver_sql(
            "CREATE VIRTUAL TABLE library_fts USING fts5(text, library_id UNINDEXED, page_index UNINDEXED, "
            "tokenize = 'unicode61 remove_diacritics 2')"
        )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS library_fts")
    for table in NEW_APPEND_ONLY:
        for action in ("update", "delete"):
            op.execute(f"DROP TRIGGER IF EXISTS {table}_no_{action}")
    op.drop_table("library_pages")
    op.drop_table("library_documents")
    op.drop_index("ix_requirement_reviews_drawing", "requirement_reviews")
    op.drop_table("requirement_reviews")
    with op.batch_alter_table("analysis_results", recreate="never") as batch:
        batch.drop_column("requirement_id")
        batch.drop_column("requirement_scope")
    with op.batch_alter_table("analysis_runs", recreate="never") as batch:
        batch.drop_column("drawing_verdict")
        batch.drop_column("drawing_document_id")
