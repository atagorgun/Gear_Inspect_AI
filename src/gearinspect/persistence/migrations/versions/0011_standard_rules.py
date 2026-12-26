"""Final round: standard rules entered by the company, and the checks made with them.

Revision ID: 0011_standard_rules
Revises: 0010_knowledge_base

Additive only; both tables are append-only (triggers). ``standard_rules`` is a log: a row imports a rule
file (its exact bytes and SHA-256), approves that very content or withdraws it. ``standard_checks`` holds
one independent calculation for one analysis version with everything it used; it never changes a verdict.
"""

from __future__ import annotations

from alembic import op

revision = "0011_standard_rules"
down_revision = "0010_knowledge_base"
branch_labels = None
depends_on = None

_TABLES = (
    """CREATE TABLE standard_rules (
        id INTEGER PRIMARY KEY AUTOINCREMENT, created_at VARCHAR(40) NOT NULL, action VARCHAR(20) NOT NULL,
        sha256 VARCHAR(64) NOT NULL, content BLOB, author TEXT NOT NULL, note TEXT NOT NULL)""",
    "CREATE INDEX ix_standard_rules_sha ON standard_rules (sha256)",
    """CREATE TABLE standard_checks (
        id INTEGER PRIMARY KEY AUTOINCREMENT, created_at VARCHAR(40) NOT NULL,
        run_id VARCHAR(36) NOT NULL REFERENCES analysis_runs(id), rule_sha256 VARCHAR(64) NOT NULL,
        author TEXT NOT NULL, result_json TEXT NOT NULL)""",
    "CREATE INDEX ix_standard_checks_run ON standard_checks (run_id)",
)


def upgrade() -> None:
    conn = op.get_bind()
    for statement in _TABLES:
        conn.exec_driver_sql(statement)
    for table in ("standard_rules", "standard_checks"):
        for action in ("UPDATE", "DELETE"):
            op.execute(f"CREATE TRIGGER {table}_no_{action.lower()} BEFORE {action} ON {table} "
                       f"BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END")


def downgrade() -> None:
    for table in ("standard_checks", "standard_rules"):
        op.execute(f"DROP TABLE IF EXISTS {table}")
