"""S3: append-only original OCR output per document page.

Revision ID: 0003_ocr_pages
Revises: 0002_corrections
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_ocr_pages"
down_revision = "0002_corrections"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ocr_pages",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("document_id", sa.String(36), sa.ForeignKey("documents.id"), nullable=False),
        sa.Column("page_index", sa.Integer, nullable=False),
        sa.Column("engine", sa.String(40), nullable=False),
        sa.Column("engine_version", sa.String(40), nullable=False),
        sa.Column("settings_key", sa.String(200), nullable=False),
        sa.Column("dpi", sa.Integer, nullable=False),
        sa.Column("word_count", sa.Integer, nullable=False),
        sa.Column("mean_confidence", sa.String(20), nullable=True),
        sa.Column("image_sha256", sa.String(64), nullable=True),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("tsv", sa.Text, nullable=False),  # engine output, unchanged
    )
    op.create_index("ux_ocr_pages_document_page_settings", "ocr_pages",
                    ["document_id", "page_index", "settings_key"], unique=True)
    for action in ("UPDATE", "DELETE"):
        op.execute(
            f"CREATE TRIGGER ocr_pages_no_{action.lower()} BEFORE {action} ON ocr_pages "
            "BEGIN SELECT RAISE(ABORT, 'ocr_pages is append-only'); END"
        )


def downgrade() -> None:
    for action in ("update", "delete"):
        op.execute(f"DROP TRIGGER IF EXISTS ocr_pages_no_{action}")
    op.drop_table("ocr_pages")
