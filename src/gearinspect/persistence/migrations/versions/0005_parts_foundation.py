"""05B: parts, revisions, drawing documents, part links, labels and archive records.

Revision ID: 0005_parts_foundation
Revises: 0004_drawings_library

Additive only: no existing table or row is changed. Every new table is append-only (triggers):
links, labels and archive state are histories whose latest entry is the current state. Existing
runs have no link and are shown as "not linked to a part".
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0005_parts_foundation"
down_revision = "0004_drawings_library"
branch_labels = None
depends_on = None

NEW_TABLES = ("parts", "part_revisions", "part_values", "drawing_documents", "drawing_readings",
              "part_links", "labels", "label_assignments", "archive_records")


def _id() -> sa.Column:
    return sa.Column("id", sa.String(36), primary_key=True)


def _created() -> sa.Column:
    return sa.Column("created_at", sa.String(40), nullable=False)


def upgrade() -> None:
    op.create_table(
        "parts", _id(), _created(),
        sa.Column("raw_code", sa.Text, nullable=False),  # exactly as written
        sa.Column("normalized_code", sa.String(200), nullable=False),  # search/suggestions only
        sa.Column("created_by", sa.Text, nullable=False),  # self-reported
        sa.Column("note", sa.Text, nullable=True),
    )
    op.create_index("ix_parts_normalized_code", "parts", ["normalized_code"])
    op.create_table(
        "part_revisions", _id(), _created(),
        sa.Column("part_id", sa.String(36), sa.ForeignKey("parts.id"), nullable=False),
        sa.Column("revision_raw", sa.Text, nullable=False),
        sa.Column("revision_normalized", sa.String(100), nullable=False),
        sa.Column("source", sa.String(20), nullable=False),  # READ / ENTERED
        sa.Column("source_document_id", sa.String(36), sa.ForeignKey("documents.id"), nullable=True),
        sa.Column("author", sa.Text, nullable=False),
        sa.Column("note", sa.Text, nullable=True),
    )
    op.create_index("ux_part_revisions_part_rev", "part_revisions", ["part_id", "revision_normalized"],
                    unique=True)
    op.create_table(
        "part_values", _id(), _created(),
        sa.Column("part_id", sa.String(36), sa.ForeignKey("parts.id"), nullable=False),
        sa.Column("revision_id", sa.String(36), sa.ForeignKey("part_revisions.id"), nullable=True),
        sa.Column("field_key", sa.String(80), nullable=False),
        sa.Column("value_text", sa.Text, nullable=True),  # NULL = withdrawn (unknown again)
        sa.Column("unit", sa.String(40), nullable=True),
        sa.Column("source", sa.String(20), nullable=False),  # READ / ENTERED
        sa.Column("source_document_id", sa.String(36), sa.ForeignKey("documents.id"), nullable=True),
        sa.Column("author", sa.Text, nullable=False),
        sa.Column("reason", sa.Text, nullable=True),
    )
    op.create_index("ix_part_values_part_field", "part_values", ["part_id", "field_key"])
    op.create_table(
        "drawing_documents", _id(), _created(),
        sa.Column("document_id", sa.String(36), sa.ForeignKey("documents.id"), nullable=False, unique=True),
        sa.Column("imported_by", sa.Text, nullable=False),
        sa.Column("note", sa.Text, nullable=True),
    )
    op.create_table(
        "drawing_readings", _id(), _created(),
        sa.Column("drawing_document_id", sa.String(36), sa.ForeignKey("drawing_documents.id"), nullable=False),
        sa.Column("reader_version", sa.String(60), nullable=False),
        sa.Column("snapshot_json", sa.Text, nullable=False),
    )
    op.create_index("ix_drawing_readings_drawing", "drawing_readings", ["drawing_document_id"])
    op.create_table(
        "part_links", _id(), _created(),
        sa.Column("object_type", sa.String(20), nullable=False),  # RUN / DRAWING
        sa.Column("object_id", sa.String(36), nullable=False),
        sa.Column("action", sa.String(20), nullable=False),  # LINK / UNLINK
        sa.Column("part_id", sa.String(36), sa.ForeignKey("parts.id"), nullable=True),
        sa.Column("revision_id", sa.String(36), sa.ForeignKey("part_revisions.id"), nullable=True),
        sa.Column("author", sa.Text, nullable=False),
        sa.Column("reason", sa.Text, nullable=True),
    )
    op.create_index("ix_part_links_object", "part_links", ["object_type", "object_id"])
    op.create_index("ix_part_links_part", "part_links", ["part_id"])
    op.create_table(
        "labels", _id(), _created(),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("normalized_name", sa.String(200), nullable=False, unique=True),
        sa.Column("created_by", sa.Text, nullable=False),
    )
    op.create_table(
        "label_assignments", _id(), _created(),
        sa.Column("label_id", sa.String(36), sa.ForeignKey("labels.id"), nullable=False),
        sa.Column("object_type", sa.String(20), nullable=False),
        sa.Column("object_id", sa.String(36), nullable=False),
        sa.Column("action", sa.String(20), nullable=False),  # ADD / REMOVE
        sa.Column("author", sa.Text, nullable=False),
    )
    op.create_index("ix_label_assignments_object", "label_assignments", ["object_type", "object_id"])
    op.create_table(
        "archive_records", _id(), _created(),
        sa.Column("object_type", sa.String(20), nullable=False),
        sa.Column("object_id", sa.String(36), nullable=False),
        sa.Column("action", sa.String(20), nullable=False),  # ARCHIVE / RESTORE
        sa.Column("author", sa.Text, nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
    )
    op.create_index("ix_archive_records_object", "archive_records", ["object_type", "object_id"])
    # Find correction children quickly (open items, link lineage); additive index on an old table.
    op.create_index("ix_analysis_runs_parent_run_id", "analysis_runs", ["parent_run_id"])
    for table in NEW_TABLES:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER {table}_no_{action.lower()} BEFORE {action} ON {table} "
                f"BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END"
            )


def downgrade() -> None:
    for table in NEW_TABLES:
        for action in ("update", "delete"):
            op.execute(f"DROP TRIGGER IF EXISTS {table}_no_{action}")
    op.drop_index("ix_analysis_runs_parent_run_id", "analysis_runs")
    for table in reversed(NEW_TABLES):
        op.drop_table(table)
