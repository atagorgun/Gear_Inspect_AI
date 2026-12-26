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

- `0005_parts_foundation` (05B): additive only; existing tables and rows are not rewritten, the
  automatic pre-upgrade backup (`backups/inspection_<stamp>_before_upgrade_from_<rev>.db`) runs first.
  All new tables are append-only (update/delete triggers). Also adds index
  `ix_analysis_runs_parent_run_id` (correction chains).
  - `parts` (raw code exactly as written, normalized code for search/suggestions only, self-reported
    creator, note). A similar normalized code only produces a **suggestion**
    (`PART_SIMILAR_EXISTS`); a person must confirm a second part. Never merged automatically.
  - `part_revisions` (part, revision as written, normalized revision unique per part, source READ /
    ENTERED; READ requires the source document). Never overwritten; no "latest" is chosen.
  - `part_values` (part, revision or NULL, field key, value text, unit, source, source document,
    author, reason). Latest row per key wins; NULL value = withdrawn (unknown again). Unknown fields
    have no row — never zero-filled, never required. Written by 05D.
  - `drawing_documents` (document unique, importer, note) and `drawing_readings` (reader version,
    snapshot JSON). Written by 05C.
  - `part_links` (object type RUN / DRAWING, object id, action LINK / UNLINK, part, revision,
    author, reason). For runs the link applies to the whole correction chain (root run); the
    latest record wins; earlier records stay as history. Runs without a record are shown as
    "not linked to a part".
  - `labels` (name, normalized name unique) and `label_assignments` (ADD / REMOVE history).
  - `archive_records` (object, ARCHIVE / RESTORE, author, mandatory reason). No physical delete.
  - Downgrade to `0004_drawings_library` drops only these tables, triggers and the index.

- `0006_drawing_reviews` (05C): additive only. `drawing_reviews` (append-only): decisions about a
  drawing made on the Drawings page without an analysis run — requirement confirmations (`CONFIRM`)
  and gear-data corrections/confirmations (`GEAR_DATA_*`), with drawing document, requirement key or
  gear-data slot, the reading shown at the time, self-reported author, reason and the decision as
  JSON. The same decisions made in an analysis stay in `requirement_reviews` (they create a new run).
  Both logs are read together per drawing document, so a decision applies to every later reading
  and analysis of exactly that drawing (gear-data entries only where the reading still says what the
  replaced value said). Downgrade to 0005 drops only this table.
- Drawing readings (05C): `drawing_readings.snapshot_json` keeps a reading exactly as the reader
  produced it (`{"format": 1, "info", "requirements", "warnings"}`; no decision applied);
  `reader_version` = reader id + version. The Drawings page keeps every explicit reading ("Read
  again" adds one). An analysis with a drawing registers the drawing and keeps its first reading per
  reader version. Drawings used by analyses before 05C are listed from `analysis_runs` and get a
  reading when the user chooses "Read again".
- Drawing links (05C): `part_links` with object type `DRAWING`, object id = the drawing's document id;
  the drawing must have a reading (`drawing_documents` row) first.

- `0007_part_card` (05D): additive only. `part_value_checks` (append-only): a person verified exactly
  one `part_values` row (value id, self-reported author, optional note); a later value of the same
  field is not verified. `part_notes` (append-only): free notes of a part, optionally about one
  revision. Downgrade to 0006 drops only these two tables.
- Part values (05D): `part_values` holds every entry; the latest row per (part, revision, field) is
  the current value, a row without a value means "unknown again" (reason required). Part-level
  fields (name, customer) have no revision; technical fields are stored with their revision, or
  without one in the separate "revision unknown" group. `source` READ (with the source document)
  or ENTERED; a value typed on the drawing page and taken over is ENTERED with that drawing as
  source. Changing a known value needs a reason.

- `0008_reference_archive` (05G): additive only; eight append-only reference archive tables (see
  "Reference Data Archive" below). Downgrade drops only these tables.
- `0009_ai_commentary` (05K): additive only. One append-only table, `ai_commentaries`, stores one row
  per attempt to comment on one analysis version (run). Each row holds:
  - the trigger: AUTO or MANUAL;
  - the status (DONE / SKIPPED / FAILED) with a reason;
  - the origin, model, model digest, prompt version and program version;
  - the question, the text shown, the sections, the sources and the AI settings used;
  - the self-reported author.

  A comment never changes a verdict, a measurement or a rule, and is not copied to a corrected run.
  Downgrade drops only this table.
## Backup and restore (05B, `app/backup.py`)
- Backup (Settings → "Back up now"): `backups/full_<stamp>/` with `database/inspection.db` (SQLite
  backup API, consistent while the app runs), `documents/` (originals, `.staging` skipped) and
  `settings/`; `derived/`, `logs/`, `exports/`, `models/` and older backups are not copied.
  `manifest.json` (format `gearinspect-backup-1`) lists every file with size and SHA-256, the schema
  revision, a per-table digest of the database (row count + SHA-256 in rowid order), run and
  document counts. Free space is checked first; the copy is written to `*.partial`, verified, then
  renamed; on any failure the partial folder is removed.
- Verify: every listed file present with the same hash, no unlisted files, `PRAGMA integrity_check`,
  schema revision known to this program and equal to the manifest, database digest equal, every
  stored document present with the hash recorded in the database. Read-only.
- Restore: verifies the backup first, copies it into a **new** sibling folder
  (`<data>_restored_<stamp>`; never an existing folder, never inside the active folder or the
  backup), verifies the copy, then renames it. The active data folder is not changed.
- Switching: only on an explicit user action, a pointer file `gearinspect_data_location.json` next to
  the default data folder names the folder to open at the next start (only if it contains
  `database/inspection.db`; unusable entries are ignored). Order: `--data-dir` > `GEARINSPECT_DATA_DIR`
  > pointer file > default. The previous folder stays untouched; "Use the default folder" removes
  the pointer.

## Reference Data Archive (05G, migration 0008, 2026-12-19)
All tables append-only (triggers); current state = latest row.
- `reference_items`: one entry per stored document (`document_id` unique, i.e. per content hash),
  `created_by` (self-reported).
- `reference_item_meta`: optional metadata per change: doc_type (REPORT/DRAWING/OTHER), vendor,
  part_code, part_revision, source_note, licence_note, declared_label (OK/NOK; metadata only, never used
  by any verdict), author.
- `reference_groups`, `reference_memberships` (item → group, latest row per item), `reference_links`
  (why two items were joined: RELATED / REPEAT / POSSIBLE_COPY).
- `reference_split_log`: split per group (old → new, author, reason); no row = UNASSIGNED.
- `reference_values`: layer READER / CORRECTION / VERIFIED, action SET / CLEAR, slot (parameter, page
  from 1, case, flank L/R/"", tooth), value/lower/upper as Decimal text, unit, expected row status,
  reader_version and source_run_id (reader layer), author, reason (required for VERIFIED).
- `reference_seals`: split, author, note, canonical manifest JSON and its SHA-256.
- Thumbnails are derived files in `derived/thumbnails/` (not in the database; capped at 50 MB).

## Knowledge base (06C, migration 0010, 2026-12-25)
`library_settings` (append-only; latest row per document: title, edition, standard number, category,
authority, brand, AI use, archived). Derived, rebuildable: `kb_state`, `kb_chunks` (page, printed page,
clause, heading, kind, text, region, reading method, OCR confidence, flags), `kb_fts` (FTS5, when
available), `kb_vectors` (per chunk and embedding model+digest). Additive; downgrade drops only these.

## Standard rules (0.4.0, migration 0011, 2026-12-26)
Append-only (triggers). `standard_rules` is a log: IMPORT (exact file bytes and SHA-256), APPROVE, WITHDRAW with
author, time and note; the last row of a SHA-256 is its state. `standard_checks` holds one calculation for one
analysis version (`run_id`) with rule, inputs, rows and verdict as JSON; the last one is shown. Additive; the
downgrade drops only these two. An upgrade from 0010 leaves every stored row identical
(`tests/test_standard_rules.py`).

AI profiles are not in the database but in `settings/ai_profiles.json`; keys are in neither.
