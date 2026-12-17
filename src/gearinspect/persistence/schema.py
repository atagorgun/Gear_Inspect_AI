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

APPEND_ONLY_TABLES = ("documents", "analysis_runs", "analysis_results", "corrections", "ocr_pages",
                      "requirement_reviews", "library_documents", "library_pages")
