"""S1 initial schema: documents, analysis_runs, analysis_results (append-only).

Revision ID: 0001_initial
Revises:
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None

_APPEND_ONLY = ("documents", "analysis_runs", "analysis_results")


def upgrade() -> None:
    op.create_table(
        "documents",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("sha256", sa.String(64), nullable=False, unique=True),
        sa.Column("original_name", sa.Text, nullable=False),
        sa.Column("media_type", sa.String(100), nullable=False),
        sa.Column("size_bytes", sa.Integer, nullable=False),
        sa.Column("stored_path", sa.Text, nullable=True),
        sa.Column("import_time", sa.String(40), nullable=False),
        sa.Column("source_kind", sa.String(20), nullable=False),
        sa.Column("vendor", sa.String(100), nullable=True),
        sa.Column("layout", sa.String(100), nullable=True),
        sa.Column("language", sa.String(20), nullable=True),
    )
    op.create_table(
        "analysis_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("parent_run_id", sa.String(36), sa.ForeignKey("analysis_runs.id"), nullable=True),
        sa.Column("document_id", sa.String(36), sa.ForeignKey("documents.id"), nullable=True),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("engine_version", sa.String(40), nullable=False),
        sa.Column("policy_id", sa.String(100), nullable=False),
        sa.Column("policy_version", sa.String(40), nullable=False),
        sa.Column("requirement_scope", sa.String(40), nullable=False),
        sa.Column("program_verdict", sa.String(40), nullable=False),
        sa.Column("device_verdict", sa.String(20), nullable=False),
        sa.Column("human_disposition", sa.String(20), nullable=False),
        sa.Column("is_synthetic", sa.Boolean, nullable=False),
        sa.Column("snapshot_json", sa.Text, nullable=False),
    )
    op.create_index("ix_analysis_runs_created_at", "analysis_runs", ["created_at"])
    op.create_index("ix_analysis_runs_program_verdict", "analysis_runs", ["program_verdict"])
    op.create_table(
        "analysis_results",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("analysis_runs.id"), nullable=False),
        sa.Column("observation_id", sa.String(36), nullable=False),
        sa.Column("parameter_id", sa.String(100), nullable=False),
        sa.Column("verdict", sa.String(40), nullable=False),
        sa.Column("nominal_verdict", sa.String(40), nullable=True),
        sa.Column("policy_verdict", sa.String(40), nullable=True),
        sa.Column("normalized_value", sa.Text, nullable=True),
        sa.Column("unit", sa.String(10), nullable=True),
        sa.Column("margin", sa.Text, nullable=True),
        sa.Column("reason_codes", sa.Text, nullable=False),
        sa.Column("snapshot_json", sa.Text, nullable=False),
    )
    op.create_index("ix_analysis_results_run_id", "analysis_results", ["run_id"])
    op.create_index(
        "ix_analysis_results_parameter_verdict", "analysis_results", ["parameter_id", "verdict"]
    )
    # Analysis versions are immutable: corrections create new runs (S5).
    for table in _APPEND_ONLY:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER {table}_no_{action.lower()} BEFORE {action} ON {table} "
                f"BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END"
            )


def downgrade() -> None:
    for table in _APPEND_ONLY:
        for action in ("update", "delete"):
            op.execute(f"DROP TRIGGER IF EXISTS {table}_no_{action}")
    op.drop_table("analysis_results")
    op.drop_table("analysis_runs")
    op.drop_table("documents")
