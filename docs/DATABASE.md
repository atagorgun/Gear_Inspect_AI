# Persistence

SQLite local, foreign_keys ON per connection, migrations via Alembic, transaction boundaries per import/analysis. Consider WAL after testing local filesystem and backups. No network filesystem SQLite. Use relative paths within configurable data root, managed by storage service. Files content-addressed by SHA-256, originals immutable; file imports staged and atomically finalized with cleanup/reconciliation if DB transaction fails. File paths never built from untrusted names.

## Logical tables (implement progressively)
- documents (hash unique, metadata); parts (normalized code with original text); part_instances (confirmed identity or provisional ID, no automatic conflation of missing serials).
- drawings (part_id, revision, document_id, status); geometry_snapshots (scope, evidence); requirements (drawing_id or source, payload, authority, version); measurement_reports (document_id, vendor, layout, parser version, instance link); observations (report_id, extraction version, raw/canonical values, semantic types); evidence (document, page, bbox); observation_evidence and requirement_evidence links; measurement_curves (data/source quality/scale/method).
- analysis_runs (input snapshot, versions, scope, parent, verdict, completeness); analysis_results (run, observation, requirement, evaluated bounds, verdict, rationale); result evidence links; engineer_reviews (append-only); corrections (append-only, status/scope); audit_log (event, actor self-reported, object, time, reason).
- standards (standard ID, edition, source document, applicability); engineering_rules (version, validation status, source, test manifest); knowledge_documents, knowledge_chunks, FTS/embedding indices; chat_history (optional local retention); jobs; settings.

Index part code, revision, instance/report date, report hash, analysis run/parameter/verdict, correction scope; unique constraints only when identity is truly known. Original and canonical Decimal values as TEXT; don't rely on lexical SQL sort for numeric calculations. Convert in controlled analytics. Exact same file can be reused but reanalysis allowed with new settings or corrections; file dedup is not part dedup. Keep repeated measurement sessions distinct; history queries select an explicit first/latest/approved session policy and separate unresolved identities.

## Data directory
```
GearInspectAI_Data/
  database/inspection.db
  documents/          # immutable hash-based content
  derived/            # thumbnails/curve cache, rebuildable
  models/             # runtime manifests and approved local model files or paths
  exports/
  backups/
  logs/
```
Use configurable writable user directory, not app install folder. Backup DB using SQLite backup API or quiesced consistent snapshot with document manifest; verify hashes, schema version and restore into separate directory first. No automatic deletion; explicit user action and retention policy. Avoid copying model weights in every backup. No auth claim from audit log. New revision never rewrites old run; show exact revision or unresolved state. Do not auto-use latest revision just because part code matches.

## Implemented migrations
- `0001_initial`: documents, analysis_runs, analysis_results (append-only triggers).
- `0002_corrections`: corrections (append-only).
- `0003_ocr_pages` (S3): `ocr_pages` — raw Tesseract TSV per document page with engine, engine_version, settings_key, dpi, word_count, mean_confidence, image_sha256, created_at; unique (document_id, page_index, settings_key); append-only triggers. Reused when the settings key matches, never edited.
- `0004_drawings_library` (S4): `analysis_runs.drawing_document_id`, `analysis_runs.drawing_verdict`; `analysis_results.requirement_scope` (default REPORT_LIMITS) and `requirement_id` — drawing rows are stored as separate result rows with scope DRAWING_REQUIREMENTS; `requirement_reviews` (append-only reading confirmations: drawing document, requirement key, source/new run, self-reported author, reason, snapshot); `library_documents` (title, edition as printed, category, authority and access status as stated, page count, importer, note) and `library_pages` (page text and source: text layer or OCR), both append-only; `library_fts` FTS5 table (unicode61, diacritics removed) created only when the SQLite build has FTS5 — search falls back to a substring match otherwise. Runs without a drawing are written exactly as before (drawing columns NULL).

## Planned for S5 (05B onward; not implemented yet)
Migration `0005` is additive only; existing tables and rows are not rewritten, and an automatic
backup is taken before it runs. Runs without a part link are shown as "not linked to a part".
- `parts` (raw code as printed, normalized code for search, name, gear type, created_at); a similar
  normalized code only produces a **suggestion**, never an automatic merge.
- `part_gear_values` (part, revision or NULL, field key, value text, unit, origin READ / ENTERED,
  author, reason, time) append-only; unknown fields have no row (never zero-filled, never required).
- `part_revisions` (part, revision text as written, source: read / entered); revisions are never
  overwritten and the latest is never chosen automatically.
- `drawing_documents` (document, part, revision, status) and `drawing_readings` (reader version,
  snapshot JSON, time); corrections append to the existing `requirement_reviews` log.
- `report_part_links` append-only (run, part, revision, action LINK / UNLINK, self-reported author,
  time, reason).
- `labels` and `item_labels`; `archive_records` append-only (object, action ARCHIVE / RESTORE, author,
  reason, time). No physical delete.
- Reference Data Archive (05G): `reference_items` (document, optional metadata, declared label as
  metadata only), `reference_groups` (related documents, repeat measurements, copies) with the split
  assigned per group, `reference_values` in three layers (reader output with reader version / user
  correction / verified reference with verifier, date, reason), `reference_split_log` append-only,
  seal manifests (hash list).
- Backup/restore (05B): backup = SQLite backup API + document hash manifest into `backups/<stamp>/`.
  Restore = copy into a new sibling folder, verify every hash, schema version and that the database
  opens; only then does the user switch the active data folder (setting), and the previous folder
  stays untouched.
