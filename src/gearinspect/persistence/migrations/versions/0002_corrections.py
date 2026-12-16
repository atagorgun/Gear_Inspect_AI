"""S2: append-only corrections table (human value corrections/confirmations).

Revision ID: 0002_corrections
Revises: 0001_initial
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_corrections"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "corrections",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("source_run_id", sa.String(36), sa.ForeignKey("analysis_runs.id"), nullable=False),
        sa.Column("new_run_id", sa.String(36), sa.ForeignKey("analysis_runs.id"), nullable=False),
        sa.Column("old_observation_id", sa.String(36), nullable=False),
        sa.Column("new_observation_id", sa.String(36), nullable=False),
        sa.Column("author", sa.Text, nullable=False),  # self-reported, not authentication
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("snapshot_json", sa.Text, nullable=False),
    )
    op.create_index("ix_corrections_source_run_id", "corrections", ["source_run_id"])
    op.create_index("ix_corrections_new_run_id", "corrections", ["new_run_id"])
    for action in ("UPDATE", "DELETE"):
        op.execute(
            f"CREATE TRIGGER corrections_no_{action.lower()} BEFORE {action} ON corrections "
            "BEGIN SELECT RAISE(ABORT, 'corrections is append-only'); END"
        )


def downgrade() -> None:
    for action in ("update", "delete"):
        op.execute(f"DROP TRIGGER IF EXISTS corrections_no_{action}")
    op.drop_table("corrections")
