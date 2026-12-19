"""05C: decisions about a drawing made on the standalone drawings page (no analysis run).

Revision ID: 0006_drawing_reviews
Revises: 0005_parts_foundation

Additive only. Requirement confirmations and gear-data corrections/confirmations made in an
analysis stay in ``requirement_reviews`` (they create a new run); the same decisions made on the
drawings page, without a run, go to ``drawing_reviews``. Both logs are read together, per drawing
document, so a decision applies to every later reading or analysis of that exact drawing.
Append-only (triggers).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006_drawing_reviews"
down_revision = "0005_parts_foundation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "drawing_reviews",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("drawing_document_id", sa.String(36), sa.ForeignKey("documents.id"), nullable=False),
        sa.Column("review_key", sa.Text, nullable=False),  # requirement key or gear-data slot
        sa.Column("action", sa.String(40), nullable=False),  # CONFIRM / GEAR_DATA_*
        sa.Column("reading_id", sa.String(36), sa.ForeignKey("drawing_readings.id"), nullable=True),
        sa.Column("author", sa.Text, nullable=False),  # self-reported
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("snapshot_json", sa.Text, nullable=False),
    )
    op.create_index("ix_drawing_reviews_document", "drawing_reviews", ["drawing_document_id"])
    for action in ("UPDATE", "DELETE"):
        op.execute(
            f"CREATE TRIGGER drawing_reviews_no_{action.lower()} BEFORE {action} ON drawing_reviews "
            "BEGIN SELECT RAISE(ABORT, 'drawing_reviews is append-only'); END"
        )


def downgrade() -> None:
    for action in ("update", "delete"):
        op.execute(f"DROP TRIGGER IF EXISTS drawing_reviews_no_{action}")
    op.drop_index("ix_drawing_reviews_document", "drawing_reviews")
    op.drop_table("drawing_reviews")
