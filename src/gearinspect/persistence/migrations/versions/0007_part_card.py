"""05D: part card - verification of part values and notes.

Revision ID: 0007_part_card
Revises: 0006_drawing_reviews

Additive only. Part values themselves are stored in ``part_values`` (0005): every change is a new
row, the latest row of a (part, revision, field) is the current value and a row without a value
means "unknown again". ``part_value_checks`` records that a person verified exactly one value row
(a later change is not verified until checked again). ``part_notes`` holds free notes of a part,
optionally about one revision. Append-only (triggers).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0007_part_card"
down_revision = "0006_drawing_reviews"
branch_labels = None
depends_on = None

NEW_TABLES = ("part_value_checks", "part_notes")


def upgrade() -> None:
    op.create_table(
        "part_value_checks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("value_id", sa.String(36), sa.ForeignKey("part_values.id"), nullable=False),
        sa.Column("author", sa.Text, nullable=False),  # self-reported
        sa.Column("note", sa.Text, nullable=True),
    )
    op.create_index("ix_part_value_checks_value", "part_value_checks", ["value_id"])
    op.create_table(
        "part_notes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("part_id", sa.String(36), sa.ForeignKey("parts.id"), nullable=False),
        sa.Column("revision_id", sa.String(36), sa.ForeignKey("part_revisions.id"), nullable=True),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("author", sa.Text, nullable=False),
    )
    op.create_index("ix_part_notes_part", "part_notes", ["part_id"])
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
    op.drop_index("ix_part_notes_part", "part_notes")
    op.drop_table("part_notes")
    op.drop_index("ix_part_value_checks_value", "part_value_checks")
    op.drop_table("part_value_checks")
