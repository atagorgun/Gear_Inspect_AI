"""SQLAlchemy Core schema (S1 subset of docs/DATABASE.md).

Decimal values and snapshots are stored as TEXT; IDs as UUID strings; times as
ISO 8601 UTC text. Tables are append-only (enforced by triggers in the
migration). Later tasks extend the schema only through new migrations.
"""

from __future__ import annotations

from sqlalchemy import (
    Boolean,
    Column,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
)

metadata = MetaData()

documents = Table(
    "documents",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("sha256", String(64), nullable=False, unique=True),
    Column("original_name", Text, nullable=False),
    Column("media_type", String(100), nullable=False),
    Column("size_bytes", Integer, nullable=False),
    Column("stored_path", Text, nullable=True),
    Column("import_time", String(40), nullable=False),
    Column("source_kind", String(20), nullable=False),
    Column("vendor", String(100), nullable=True),
    Column("layout", String(100), nullable=True),
    Column("language", String(20), nullable=True),
)

analysis_runs = Table(
    "analysis_runs",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("parent_run_id", String(36), ForeignKey("analysis_runs.id"), nullable=True),
    Column("document_id", String(36), ForeignKey("documents.id"), nullable=True),
    Column("created_at", String(40), nullable=False),
    Column("engine_version", String(40), nullable=False),
    Column("policy_id", String(100), nullable=False),
    Column("policy_version", String(40), nullable=False),
    Column("requirement_scope", String(40), nullable=False),
    Column("program_verdict", String(40), nullable=False),
    Column("device_verdict", String(20), nullable=False),
    Column("human_disposition", String(20), nullable=False),
    Column("is_synthetic", Boolean, nullable=False),
    Column("snapshot_json", Text, nullable=False),
    Column("drawing_document_id", String(36), nullable=True),  # S4
    Column("drawing_verdict", String(40), nullable=True),  # S4: drawing scope, kept apart
    Index("ix_analysis_runs_created_at", "created_at"),
    Index("ix_analysis_runs_program_verdict", "program_verdict"),
    Index("ix_analysis_runs_parent_run_id", "parent_run_id"),  # 0005
)

analysis_results = Table(
    "analysis_results",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("run_id", String(36), ForeignKey("analysis_runs.id"), nullable=False),
    Column("observation_id", String(36), nullable=False),
    Column("parameter_id", String(100), nullable=False),
    Column("verdict", String(40), nullable=False),
    Column("nominal_verdict", String(40), nullable=True),
    Column("policy_verdict", String(40), nullable=True),
    Column("normalized_value", Text, nullable=True),
    Column("unit", String(10), nullable=True),
    Column("margin", Text, nullable=True),
    Column("reason_codes", Text, nullable=False),
    Column("snapshot_json", Text, nullable=False),
    Column("requirement_scope", String(40), nullable=False, server_default="REPORT_LIMITS"),  # S4
    Column("requirement_id", String(36), nullable=True),  # S4: drawing rows
    Index("ix_analysis_results_run_id", "run_id"),
    Index("ix_analysis_results_parameter_verdict", "parameter_id", "verdict"),
)

corrections = Table(
    "corrections",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("created_at", String(40), nullable=False),
    Column("kind", String(40), nullable=False),
    Column("source_run_id", String(36), ForeignKey("analysis_runs.id"), nullable=False),
    Column("new_run_id", String(36), ForeignKey("analysis_runs.id"), nullable=False),
    Column("old_observation_id", String(36), nullable=False),
    Column("new_observation_id", String(36), nullable=False),
    Column("author", Text, nullable=False),
    Column("reason", Text, nullable=False),
    Column("snapshot_json", Text, nullable=False),
    Index("ix_corrections_source_run_id", "source_run_id"),
    Index("ix_corrections_new_run_id", "new_run_id"),
)

ocr_pages = Table(
    "ocr_pages",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("document_id", String(36), ForeignKey("documents.id"), nullable=False),
    Column("page_index", Integer, nullable=False),
    Column("engine", String(40), nullable=False),
    Column("engine_version", String(40), nullable=False),
    Column("settings_key", String(200), nullable=False),
    Column("dpi", Integer, nullable=False),
    Column("word_count", Integer, nullable=False),
    Column("mean_confidence", String(20), nullable=True),
    Column("image_sha256", String(64), nullable=True),
    Column("created_at", String(40), nullable=False),
    Column("tsv", Text, nullable=False),
    Index("ux_ocr_pages_document_page_settings", "document_id", "page_index", "settings_key", unique=True),
)

requirement_reviews = Table(
    "requirement_reviews",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("created_at", String(40), nullable=False),
    Column("drawing_document_id", String(36), ForeignKey("documents.id"), nullable=False),
    Column("requirement_key", Text, nullable=False),
    Column("action", String(40), nullable=False),
    Column("source_run_id", String(36), ForeignKey("analysis_runs.id"), nullable=False),
    Column("new_run_id", String(36), ForeignKey("analysis_runs.id"), nullable=False),
    Column("author", Text, nullable=False),
    Column("reason", Text, nullable=False),
    Column("snapshot_json", Text, nullable=False),
    Index("ix_requirement_reviews_drawing", "drawing_document_id"),
)

library_documents = Table(
    "library_documents",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("document_id", String(36), ForeignKey("documents.id"), nullable=False),
    Column("title", Text, nullable=False),
    Column("edition", Text, nullable=True),
    Column("category", String(40), nullable=False),
    Column("authority", String(40), nullable=False),
    Column("access_status", String(40), nullable=False),
    Column("language", String(20), nullable=True),
    Column("page_count", Integer, nullable=False),
    Column("imported_at", String(40), nullable=False),
    Column("imported_by", Text, nullable=False),
    Column("note", Text, nullable=True),
)

library_pages = Table(
    "library_pages",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("library_id", String(36), ForeignKey("library_documents.id"), nullable=False),
    Column("page_index", Integer, nullable=False),
    Column("source", String(40), nullable=False),
    Column("text", Text, nullable=False),
    Index("ux_library_pages_doc_page", "library_id", "page_index", unique=True),
)

# -- 05B: parts foundation (migration 0005; all append-only) --------------------------------

parts = Table(
    "parts",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("created_at", String(40), nullable=False),
    Column("raw_code", Text, nullable=False),
    Column("normalized_code", String(200), nullable=False),
    Column("created_by", Text, nullable=False),
    Column("note", Text, nullable=True),
    Index("ix_parts_normalized_code", "normalized_code"),
)

part_revisions = Table(
    "part_revisions",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("created_at", String(40), nullable=False),
    Column("part_id", String(36), ForeignKey("parts.id"), nullable=False),
    Column("revision_raw", Text, nullable=False),
    Column("revision_normalized", String(100), nullable=False),
    Column("source", String(20), nullable=False),
    Column("source_document_id", String(36), ForeignKey("documents.id"), nullable=True),
    Column("author", Text, nullable=False),
    Column("note", Text, nullable=True),
    Index("ux_part_revisions_part_rev", "part_id", "revision_normalized", unique=True),
)

part_values = Table(
    "part_values",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("created_at", String(40), nullable=False),
    Column("part_id", String(36), ForeignKey("parts.id"), nullable=False),
    Column("revision_id", String(36), ForeignKey("part_revisions.id"), nullable=True),
    Column("field_key", String(80), nullable=False),
    Column("value_text", Text, nullable=True),
    Column("unit", String(40), nullable=True),
    Column("source", String(20), nullable=False),
    Column("source_document_id", String(36), ForeignKey("documents.id"), nullable=True),
    Column("author", Text, nullable=False),
    Column("reason", Text, nullable=True),
    Index("ix_part_values_part_field", "part_id", "field_key"),
)

drawing_documents = Table(
    "drawing_documents",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("created_at", String(40), nullable=False),
    Column("document_id", String(36), ForeignKey("documents.id"), nullable=False, unique=True),
    Column("imported_by", Text, nullable=False),
    Column("note", Text, nullable=True),
)

drawing_readings = Table(
    "drawing_readings",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("created_at", String(40), nullable=False),
    Column("drawing_document_id", String(36), ForeignKey("drawing_documents.id"), nullable=False),
    Column("reader_version", String(60), nullable=False),
    Column("snapshot_json", Text, nullable=False),
    Index("ix_drawing_readings_drawing", "drawing_document_id"),
)

drawing_reviews = Table(
    "drawing_reviews",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("created_at", String(40), nullable=False),
    Column("drawing_document_id", String(36), ForeignKey("documents.id"), nullable=False),
    Column("review_key", Text, nullable=False),
    Column("action", String(40), nullable=False),
    Column("reading_id", String(36), ForeignKey("drawing_readings.id"), nullable=True),
    Column("author", Text, nullable=False),
    Column("reason", Text, nullable=False),
    Column("snapshot_json", Text, nullable=False),
    Index("ix_drawing_reviews_document", "drawing_document_id"),
)

part_value_checks = Table(  # 0007
    "part_value_checks",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("created_at", String(40), nullable=False),
    Column("value_id", String(36), ForeignKey("part_values.id"), nullable=False),
    Column("author", Text, nullable=False),
    Column("note", Text, nullable=True),
    Index("ix_part_value_checks_value", "value_id"),
)

part_notes = Table(  # 0007
    "part_notes",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("created_at", String(40), nullable=False),
    Column("part_id", String(36), ForeignKey("parts.id"), nullable=False),
    Column("revision_id", String(36), ForeignKey("part_revisions.id"), nullable=True),
    Column("text", Text, nullable=False),
    Column("author", Text, nullable=False),
    Index("ix_part_notes_part", "part_id"),
)

part_links = Table(
    "part_links",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("created_at", String(40), nullable=False),
    Column("object_type", String(20), nullable=False),
    Column("object_id", String(36), nullable=False),
    Column("action", String(20), nullable=False),
    Column("part_id", String(36), ForeignKey("parts.id"), nullable=True),
    Column("revision_id", String(36), ForeignKey("part_revisions.id"), nullable=True),
    Column("author", Text, nullable=False),
    Column("reason", Text, nullable=True),
    Index("ix_part_links_object", "object_type", "object_id"),
    Index("ix_part_links_part", "part_id"),
)

labels = Table(
    "labels",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("created_at", String(40), nullable=False),
    Column("name", Text, nullable=False),
    Column("normalized_name", String(200), nullable=False, unique=True),
    Column("created_by", Text, nullable=False),
)

label_assignments = Table(
    "label_assignments",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("created_at", String(40), nullable=False),
    Column("label_id", String(36), ForeignKey("labels.id"), nullable=False),
    Column("object_type", String(20), nullable=False),
    Column("object_id", String(36), nullable=False),
    Column("action", String(20), nullable=False),
    Column("author", Text, nullable=False),
    Index("ix_label_assignments_object", "object_type", "object_id"),
)

archive_records = Table(
    "archive_records",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("created_at", String(40), nullable=False),
    Column("object_type", String(20), nullable=False),
    Column("object_id", String(36), nullable=False),
    Column("action", String(20), nullable=False),
    Column("author", Text, nullable=False),
    Column("reason", Text, nullable=False),
    Index("ix_archive_records_object", "object_type", "object_id"),
)


def _ref_table(name: str, *columns: object) -> Table:  # 0008 (05G)
    return Table(name, metadata, Column("id", String(36), primary_key=True),
                 Column("created_at", String(40), nullable=False), *columns)


reference_items = _ref_table(
    "reference_items",
    Column("document_id", String(36), ForeignKey("documents.id"), nullable=False, unique=True),
    Column("created_by", Text, nullable=False),
)
reference_item_meta = _ref_table(
    "reference_item_meta",
    Column("item_id", String(36), ForeignKey("reference_items.id"), nullable=False),
    Column("doc_type", String(20), nullable=True),
    Column("vendor", Text, nullable=True),
    Column("part_code", Text, nullable=True),
    Column("part_revision", Text, nullable=True),
    Column("source_note", Text, nullable=True),
    Column("licence_note", Text, nullable=True),
    Column("declared_label", String(10), nullable=True),
    Column("author", Text, nullable=False),
    Index("ix_reference_item_meta_item", "item_id"),
)
reference_groups = _ref_table("reference_groups", Column("created_by", Text, nullable=False))
reference_memberships = _ref_table(
    "reference_memberships",
    Column("item_id", String(36), ForeignKey("reference_items.id"), nullable=False),
    Column("group_id", String(36), ForeignKey("reference_groups.id"), nullable=False),
    Column("author", Text, nullable=False),
    Column("reason", Text, nullable=True),
    Index("ix_reference_memberships_item", "item_id"),
)
reference_links = _ref_table(
    "reference_links",
    Column("item_id", String(36), ForeignKey("reference_items.id"), nullable=False),
    Column("other_item_id", String(36), ForeignKey("reference_items.id"), nullable=False),
    Column("kind", String(20), nullable=False),
    Column("author", Text, nullable=False),
    Column("note", Text, nullable=True),
)
reference_split_log = _ref_table(
    "reference_split_log",
    Column("group_id", String(36), ForeignKey("reference_groups.id"), nullable=False),
    Column("old_split", String(20), nullable=False),
    Column("new_split", String(20), nullable=False),
    Column("author", Text, nullable=False),
    Column("reason", Text, nullable=True),
    Index("ix_reference_split_log_group", "group_id"),
)
reference_values = _ref_table(
    "reference_values",
    Column("item_id", String(36), ForeignKey("reference_items.id"), nullable=False),
    Column("layer", String(20), nullable=False),
    Column("action", String(10), nullable=False),
    Column("parameter", Text, nullable=False),
    Column("page", Integer, nullable=True),
    Column("case_name", Text, nullable=False),
    Column("flank", String(5), nullable=False),
    Column("tooth", String(10), nullable=False),
    Column("value", Text, nullable=True),
    Column("lower", Text, nullable=True),
    Column("upper", Text, nullable=True),
    Column("unit", Text, nullable=True),
    Column("status", String(20), nullable=True),
    Column("reader_version", Text, nullable=True),
    Column("source_run_id", String(36), nullable=True),
    Column("author", Text, nullable=False),
    Column("reason", Text, nullable=True),
    Index("ix_reference_values_item", "item_id"),
)
reference_seals = _ref_table(
    "reference_seals",
    Column("split", String(20), nullable=False),
    Column("author", Text, nullable=False),
    Column("note", Text, nullable=True),
    Column("manifest_json", Text, nullable=False),
    Column("manifest_sha256", String(64), nullable=False),
)

APPEND_ONLY_TABLES = ("documents", "analysis_runs", "analysis_results", "corrections", "ocr_pages",
                      "requirement_reviews", "library_documents", "library_pages",
                      "parts", "part_revisions", "part_values", "drawing_documents", "drawing_readings",
                      "part_links", "labels", "label_assignments", "archive_records", "drawing_reviews",
                      "part_value_checks", "part_notes",
                      "reference_items", "reference_item_meta", "reference_groups", "reference_memberships",
                      "reference_links", "reference_split_log", "reference_values", "reference_seals")

ai_commentaries = Table(  # 0009 (05K)
    "ai_commentaries",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("created_at", String(40), nullable=False),
    Column("run_id", String(36), ForeignKey("analysis_runs.id"), nullable=False),
    Column("language", String(5), nullable=False),
    Column("trigger", String(10), nullable=False),
    Column("status", String(20), nullable=False),
    Column("reason", Text, nullable=True),
    Column("origin", Text, nullable=False),
    Column("model", Text, nullable=True),
    Column("model_digest", Text, nullable=True),
    Column("prompt_version", Text, nullable=False),
    Column("program_version", Text, nullable=False),
    Column("question", Text, nullable=False),
    Column("text", Text, nullable=False),
    Column("sections_json", Text, nullable=False),
    Column("sources_json", Text, nullable=False),
    Column("settings_json", Text, nullable=False),
    Column("author", Text, nullable=False),
    Index("ix_ai_commentaries_run", "run_id"),
)
