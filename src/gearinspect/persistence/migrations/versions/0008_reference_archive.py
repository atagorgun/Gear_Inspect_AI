"""05G: Reference Data Archive.

Revision ID: 0008_reference_archive
Revises: 0007_part_card

Additive only; every new table is append-only (triggers). Current state is always the latest row:

* ``reference_items``        one archive entry per stored document (dedup by the document hash);
* ``reference_item_meta``    optional metadata, a new row per change (the declared OK/NOK label is
                             metadata only and never reaches a verdict);
* ``reference_groups``       groups of related documents / repeat measurements / copies;
* ``reference_memberships``  the group of an item (latest row per item);
* ``reference_links``        why two items were put together (related, repeat, possible copy);
* ``reference_split_log``    split of a group (latest row per group; no row = unassigned);
* ``reference_values``       values in three layers (reader / correction / verified);
* ``reference_seals``        hash manifests of a split at one moment.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0008_reference_archive"
down_revision = "0007_part_card"
branch_labels = None
depends_on = None

NEW_TABLES = ("reference_items", "reference_item_meta", "reference_groups", "reference_memberships",
              "reference_links", "reference_split_log", "reference_values", "reference_seals")


def _id() -> sa.Column:
    return sa.Column("id", sa.String(36), primary_key=True)


def _at() -> sa.Column:
    return sa.Column("created_at", sa.String(40), nullable=False)


def _item(name: str = "item_id") -> sa.Column:
    return sa.Column(name, sa.String(36), sa.ForeignKey("reference_items.id"), nullable=False)


def upgrade() -> None:
    op.create_table(
        "reference_items", _id(), _at(),
        sa.Column("document_id", sa.String(36), sa.ForeignKey("documents.id"), nullable=False, unique=True),
        sa.Column("created_by", sa.Text, nullable=False),
    )
    op.create_table(
        "reference_item_meta", _id(), _at(), _item(),
        sa.Column("doc_type", sa.String(20), nullable=True),
        sa.Column("vendor", sa.Text, nullable=True),
        sa.Column("part_code", sa.Text, nullable=True),
        sa.Column("part_revision", sa.Text, nullable=True),
        sa.Column("source_note", sa.Text, nullable=True),
        sa.Column("licence_note", sa.Text, nullable=True),
        sa.Column("declared_label", sa.String(10), nullable=True),
        sa.Column("author", sa.Text, nullable=False),
    )
    op.create_index("ix_reference_item_meta_item", "reference_item_meta", ["item_id"])
    op.create_table(
        "reference_groups", _id(), _at(),
        sa.Column("created_by", sa.Text, nullable=False),
    )
    op.create_table(
        "reference_memberships", _id(), _at(), _item(),
        sa.Column("group_id", sa.String(36), sa.ForeignKey("reference_groups.id"), nullable=False),
        sa.Column("author", sa.Text, nullable=False),
        sa.Column("reason", sa.Text, nullable=True),
    )
    op.create_index("ix_reference_memberships_item", "reference_memberships", ["item_id"])
    op.create_table(
        "reference_links", _id(), _at(), _item(), _item("other_item_id"),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("author", sa.Text, nullable=False),
        sa.Column("note", sa.Text, nullable=True),
    )
    op.create_table(
        "reference_split_log", _id(), _at(),
        sa.Column("group_id", sa.String(36), sa.ForeignKey("reference_groups.id"), nullable=False),
        sa.Column("old_split", sa.String(20), nullable=False),
        sa.Column("new_split", sa.String(20), nullable=False),
        sa.Column("author", sa.Text, nullable=False),
        sa.Column("reason", sa.Text, nullable=True),
    )
    op.create_index("ix_reference_split_log_group", "reference_split_log", ["group_id"])
    op.create_table(
        "reference_values", _id(), _at(), _item(),
        sa.Column("layer", sa.String(20), nullable=False),
        sa.Column("action", sa.String(10), nullable=False),
        sa.Column("parameter", sa.Text, nullable=False),
        sa.Column("page", sa.Integer, nullable=True),
        sa.Column("case_name", sa.Text, nullable=False),
        sa.Column("flank", sa.String(5), nullable=False),
        sa.Column("tooth", sa.String(10), nullable=False),
        sa.Column("value", sa.Text, nullable=True),
        sa.Column("lower", sa.Text, nullable=True),
        sa.Column("upper", sa.Text, nullable=True),
        sa.Column("unit", sa.Text, nullable=True),
        sa.Column("status", sa.String(20), nullable=True),
        sa.Column("reader_version", sa.Text, nullable=True),
        sa.Column("source_run_id", sa.String(36), nullable=True),
        sa.Column("author", sa.Text, nullable=False),
        sa.Column("reason", sa.Text, nullable=True),
    )
    op.create_index("ix_reference_values_item", "reference_values", ["item_id"])
    op.create_table(
        "reference_seals", _id(), _at(),
        sa.Column("split", sa.String(20), nullable=False),
        sa.Column("author", sa.Text, nullable=False),
        sa.Column("note", sa.Text, nullable=True),
        sa.Column("manifest_json", sa.Text, nullable=False),
        sa.Column("manifest_sha256", sa.String(64), nullable=False),
    )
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
    op.drop_index("ix_reference_values_item", "reference_values")
    op.drop_index("ix_reference_split_log_group", "reference_split_log")
    op.drop_index("ix_reference_memberships_item", "reference_memberships")
    op.drop_index("ix_reference_item_meta_item", "reference_item_meta")
    for table in reversed(NEW_TABLES):
        op.drop_table(table)
