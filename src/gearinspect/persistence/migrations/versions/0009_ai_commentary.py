"""05K: stored AI commentary of an analysis.

Revision ID: 0009_ai_commentary
Revises: 0008_reference_archive

Additive only; the table is append-only (triggers). One row per attempt to comment on one analysis
version (run): the analysis it belongs to, the model and its digest, the prompt version, the
sources, the text shown and, for an attempt that was skipped or failed, why. A comment is advisory
text: it is never a verdict and never changes a measurement. A correction creates a new run; the
comments of the earlier run stay with it.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0009_ai_commentary"
down_revision = "0008_reference_archive"
branch_labels = None
depends_on = None

TABLE = "ai_commentaries"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("analysis_runs.id"), nullable=False),
        sa.Column("language", sa.String(5), nullable=False),
        sa.Column("trigger", sa.String(10), nullable=False),  # AUTO / MANUAL
        sa.Column("status", sa.String(20), nullable=False),  # DONE / SKIPPED / FAILED
        sa.Column("reason", sa.Text, nullable=True),  # skip or fallback code
        sa.Column("origin", sa.Text, nullable=False),  # "AI:<model>" or DETERMINISTIC
        sa.Column("model", sa.Text, nullable=True),
        sa.Column("model_digest", sa.Text, nullable=True),
        sa.Column("prompt_version", sa.Text, nullable=False),
        sa.Column("program_version", sa.Text, nullable=False),
        sa.Column("question", sa.Text, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("sections_json", sa.Text, nullable=False),
        sa.Column("sources_json", sa.Text, nullable=False),
        sa.Column("settings_json", sa.Text, nullable=False),
        sa.Column("author", sa.Text, nullable=False),  # self-reported user, or "automatic"
    )
    op.create_index("ix_ai_commentaries_run", TABLE, ["run_id"])
    for action in ("UPDATE", "DELETE"):
        op.execute(f"CREATE TRIGGER {TABLE}_no_{action.lower()} BEFORE {action} ON {TABLE} "
                   f"BEGIN SELECT RAISE(ABORT, '{TABLE} is append-only'); END")


def downgrade() -> None:
    for action in ("update", "delete"):
        op.execute(f"DROP TRIGGER IF EXISTS {TABLE}_no_{action}")
    op.drop_index("ix_ai_commentaries_run", TABLE)
    op.drop_table(TABLE)
