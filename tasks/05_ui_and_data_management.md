# S5 — UI and data management (subtasks 05A–05L)

Supersedes `tasks/05_archive_batch_review.md` (kept for history). Approved by the user 2026-12-18.
Read UI_DESIGN, DATABASE, ARCHITECTURE, DECISION_ENGINE, SECURITY and TEST_PLAN first.

## Working rules
- One subtask = one branch and one PR. After each PR: list changes, exact test commands and results,
  known gaps, points the user should check manually, and the Windows EXE artifact from CI. Stop and
  wait for the user's approval before the next subtask.
- 04D is suspended: do not change reader code, OCR accuracy or evaluation algorithms. Reader
  statuses stay candidate. No automatic quality approval; the three verdicts stay separate.
- Keep existing user records: migrations are additive, a backup is taken before migration, and an
  existing data folder must open after each subtask (upgrade test).
- Usability before decoration: minimum clicks, collapsible left menu, resizable panels, keyboard
  access, TR/EN everywhere. No buttons for features that do not exist yet.
- No new runtime dependency without user approval. Approved for 05: Lucide SVG icons (ISC, files
  only); charts drawn with QPainter. No pandas, no PyQtGraph.
- Target: small/medium gear manufacturer on one Windows workstation. Lists stay responsive with
  1000 parts and 10 000 runs (filter < 1 s). Heavy work runs in the background; caches are capped.
- No physical delete in 05: archive (hide) only, logged, reversible.
- Real test data never enters the repository, PR, CI artifact or EXE.

## Subtasks

| Task | Content | Depends on |
|---|---|---|
| 05A | Design system and shell: token-based QSS theme (light; dark-ready), Lucide icons, grouped collapsible sidebar, header (page title, job status), status bar (offline, OCR, version, readers CANDIDATE), new home dashboard, rename Library to "Standards and documents", shortcuts. | – |
| 05B | Data foundation: additive migration 0005 (parts, part revisions, drawing documents and reading snapshots, report–part links append-only, labels, archive records); unlinked runs shown as such; manual backup/restore in Settings (SQLite backup API + hash manifest; restore into a separate folder, verified before the active folder is switched). | – |
| 05C | Standalone drawings page: upload, read with the existing reader, inspect, correct, confirm; link to part and revision (user enters an unread revision); no overwrite of revisions; no automatic latest revision; run-attached flow kept. | 05B |
| 05D | Parts library (`tasks/05d_parts_library.md`): searchable list; manual part creation; part card tabs (Summary / Revisions and technical data / Drawings / Reports / Notes / History; Comparison and Statistics only after 05H/05J); gear type and basic gear geometry with manual entry, unknown allowed and never required; link/unlink reports (append-only); uncertain identity separate (T25); no automatic merge without serial. | 05B, 05C |
| 05E | Analysis list (`tasks/05e_analysis_list.md`): filters (date, part, vendor, three verdicts, real/synthetic, drawing, labels), search, sort, paging on table models; detail with three verdict cards and tabs; archive (logged). | 05A, 05B |
| 05F | Batch import queue (`tasks/05f_batch_import.md`): multi-file/folder drop, sequential, per-file status, cancel/retry; modes "store and classify (no reading)" and "store and read"; T11, T31. | 05B |
| 05G | Reference Data Archive (`tasks/05g_reference_archive.md`; see below). | 05B, 05C, 05F |
| 05H | Drawing↔report comparison (`tasks/05h_comparison.md`) for user-confirmed same-part pairs: part number and revision compatibility, linked quantities, drawing requirements vs report limits, differences as conflicts; parameters with different definitions are not compared directly; no verdict. | 05C, 05D |
| 05I | Excel (`tasks/05i_excel.md`): summary formatting, part workbook, filtered-list export, gear-data and comparison sheets; sheet IDs unchanged; T29. | 05D, 05E |
| 05J | Statistics (`tasks/05j_statistics.md`): counts, NOK distribution and trends per part/parameter (QPainter); explicit cohort and denominator; repeats, unknown identity and revisions separated; computed in Python; T25, T26. | 05D, 05E |
| 05L | Comprehensive UI/UX, visual design and function improvements after 06B: every page re-evaluated (home, analyses, parts, drawings, Reference Data Archive, statistics, AI chat), workflows, light/dark theme and personalization, logo and visual identity, usability gaps from earlier subtasks, new feature proposals. Design decisions are taken with the user screen by screen at that stage, not in advance. Keeps PySide6, offline operation and low system requirements (`tasks/05l_ui_ux_review.md`). | 06B |
| 05K | Integration: performance and disk checks, CI/build/smoke/self-test, Turkish manual test guide and EXE, upgrade test with an existing data folder; includes 06A/06B (AI off, unavailable, on). Runs after 06B and 05L (`tasks/06_local_ai.md`). | all, 06A, 06B, 05L |

## 05G Reference Data Archive
- Own menu section with filters, table and preview panels. Bulk upload of real documents with **no
  mandatory fields**; classification, matching and value verification happen later.
- Fields (all optional): document type, vendor/template, part/revision, source and licence note,
  declared OK/NOK label. The label is metadata only and never affects device, program or human verdicts.
- Dedup by hash; "possibly the same document" warning (not automatic merge); related-document links.
- Three value layers: reader output (with reader version) / user corrections / explicitly verified
  reference values (verifier, date, reason).
- Splits: Development / Independent validation / Hold-out. Assignment is per **group**: related
  documents of one part, repeat measurements and copies (same hash or marked as possibly the same)
  always share one split, so they cannot leak between sets. Blind entry for the independent set;
  sealing with a hash manifest; independent → development is logged and irreversible; development →
  independent is refused.
- ZIP export, streamed to a local folder only: PDFs, `manifest.csv`, `expected_measurements.csv`,
  `expected_drawings.csv`, `values.json`, `export_info.json`; compatible with
  `tools/real_data_validation.py`.
- No model training, no cloud, no GitHub upload. Thumbnails cached in `derived/` with a size cap.

## Gate (per subtask)
Existing tests and safety mechanisms pass on Python 3.12 and 3.13; new tests for the subtask pass;
Windows CI builds the EXE; PROGRESS updated; user approval recorded before the next subtask.
