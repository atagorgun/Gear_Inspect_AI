# GearInspect AI — Handover for a new session (2026-12-19)

Read this file first, then `CLAUDE.md` (mandatory rules). The user writes Turkish; answer in Turkish.

## 1. Purpose, architecture and core requirements
- **Purpose:** a Windows-first, fully offline, bilingual (TR/EN) decision-support assistant for gear
  measurement reports and drawings (Klingelnberg, Gleason; CMM later).
  - It never accepts parts by itself.
  - Device verdict, program (software) verdict and human disposition are kept separate.
- **Stack:**
  - Python 3.12 and 3.13, `src/gearinspect` layout.
  - PySide6 Qt Widgets; SQLite with SQLAlchemy Core and Alembic.
  - PyMuPDF; optional external Tesseract OCR.
  - PyInstaller EXE built by GitHub Actions (Windows).
- **Layers:**
  - `domain/` is pure: Decimal from strings, no Qt, no DB.
  - `parsers/` and `ocr/` are the readers. They are frozen (see §7).
  - `persistence/` holds the append-only tables (triggers) and the migrations.
  - `app/` holds services, the pipeline, backup and config.
  - `ui/` only renders data and calls services.
  - `localization/` holds `tr.json` and `en.json`.
  - `ai/` is the optional localhost Ollama integration. It is off by default; AI development starts in 06A.
- **Core requirements:** `docs/REQUIREMENTS.md`, `ARCHITECTURE.md`, `DECISION_ENGINE.md`, `SECURITY.md`,
  `TEST_PLAN.md`, `ROADMAP.md`, `DATABASE.md`, `UI_DESIGN.md`.

## 2. Completed work
- **S1–S3:**
  - foundation, PDF reading and verdicts;
  - OCR (Tesseract) and the local-AI scaffold;
  - Windows EXE and CI.
  - User-validated.
- **S4:** drawings, synthetic rules and grades.
- **Readers (all still CANDIDATE, not production-validated):**
  - 04A/04A.1 Klingelnberg reader (`04a1.0-candidate`);
  - 04B Gleason GAMA reader (`04b0.1-candidate`);
  - 04C/04C.1 drawing gear-table reader (`04c0.1-candidate`).
- **05A:** design system and shell. PR #15, merged.
- **05B:** data foundation (parts, links, labels, archive, backup and restore). PR #16, merged.
- **05C:** standalone Drawings page. PR #17, merged.
- **05D:** Parts library and part card. PR #18, user-validated on Windows and merged (2026-12-19).
- Details, commands and test counts for every task are in `docs/PROGRESS.md`.

## 3. Roadmap and dependencies
- 04D (further Klingelnberg work) is **suspended**. Open items K1–K7, G1–G7 and D1–D9 are listed in
  `docs/KLN_OPEN_ITEMS_04D.md`.
- Order: 05A → 05B → 05C → 05D (done) → 05E → 05F → 05G → 05H → 05I → 05J → 06A → 06B → 05L → 05K → S7.
  06C comes later, together with 04D (depends on 04D, 05G, 05K).
- Dependency table: `tasks/05_ui_and_data_management.md`.

| Task | Content | Depends on |
|---|---|---|
| 05E | Analysis list filters and search; detail with three verdict cards; archive (logged) | 05A, 05B |
| 05F | Batch import queue | 05B |
| 05G | Reference Data Archive (splits, sealing, ZIP export) | 05B, 05C, 05F |
| 05H | Drawing↔report comparison (no verdict) | 05C, 05D |
| 05I | Excel extensions | 05D, 05E |
| 05J | Statistics (QPainter) | 05D, 05E |
| 06A | Local Ollama, offline | 05J |
| 06B | Read-only assistant with cited sources | 06A |
| 05L | Full UI/UX and visual review, screen by screen with the user | 06B |
| 05K | Integration and test, EXE, manual guide | all, 05L |
| 06C | AI-assisted reading | 04D, 05G, 05K |

AI rules for the 06 tasks (`tasks/06_local_ai.md`):
- AI never changes values, tolerances or verdicts.
- The app works fully without AI.
- No model download and no AI development until the user starts 06A.

## 4. Not completed
- 05D: merge only after user approval.
- 05E–05L, 06A–06C, 05K, S7: not started.
- 04D: suspended.

## 5. Next task and how to start it
1. Wait for the user's 05D Windows result. The checklist is `docs/MANUAL_TEST_05D.md`.
2. Merge PR #18 only after the user's explicit approval:
   `gh api -X PUT repos/atagorgun/Gear_Inspect_AI/pulls/18/merge -f merge_method=merge`.
3. Next subtask: **05E**, and only when the user explicitly asks. Every subtask follows the same routine:
   - its own branch from main and its own PR;
   - a Windows CI run and the EXE artifact;
   - a Turkish manual test guide `docs/MANUAL_TEST_05X.md`;
   - a `tasks/05x_*.md` task file and a `docs/PROGRESS.md` entry;
   - a final report in Turkish covering changes, tests, known gaps, manual check points and the EXE;
   - **no next subtask without user approval.**

## 6. PRs, branches and CI
- **Open PR:** #18 `claude/05d-parts-library` → main (05D).
  - Head commit 83cab72; Windows CI run 38 passed all 3 jobs.
  - 858 passed and 11 skipped on each of Python 3.12 and 3.13; EXE smoke test OK; BUILD OK.
  - Artifact: `GearInspect-0.3.0-build38-windows-x64`.
  - Local runs: Python 3.12 868 passed and 1 skipped; Python 3.13 869 passed.
  - This handover file is committed on the same branch.
- **main:** 74ebd59 (merge of PR #17).
- **Other remote branches:** older task branches, already merged or historical:
  - `claude/04b…`, `04c…`, `04c1…`, `05a…`, `05b…`, `05c…`;
  - `task-04a…`, `blind-compare…`, `compare-fixes…`, `hopeful-bohr-6xaig7`.
  - Do not delete them without the user's approval.
- **GitHub access:** only `gh api` REST works, no GraphQL. CI is polled with
  `gh api "repos/atagorgun/Gear_Inspect_AI/actions/runs?branch=<b>&per_page=3"`.
  PR builds use the merge ref, so the commit shown inside the app differs from the PR head.
- **Commit footer:**
  ```
  Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_01HGsyiizrTBsZ8vbxdozo3Y
  ```
  A new session gets its own session link from its system reminder.

## 7. Known issues and technical limits
- **Frozen modules.** Their SHA-256 must not change:

  | Module | SHA-256 prefix |
  |---|---|
  | `parsers/klingelnberg.py` | e8bdfbd0b7fd |
  | `parsers/base.py` | 421ab81e543b |
  | `parsers/registry.py` | 2310bc144e5c |
  | `ocr/cells.py` | 06c2bca267e4 |
  | `ocr/tesseract.py` | 91f68475feb7 |

  Reader statuses stay candidate.
- **Drawing reader:**
  - The real gear-table reader does not read part number or revision.
  - Gear type can be "unknown" even when a gear form row is printed.
- **Analysis and links:**
  - A drawing used in an analysis whose report fails is still registered.
  - A report link check uses the part number read from the report; a report without a part number is linked without a check.
- **Parts library (05D):**
  - Numbers are shown with a decimal point even in Turkish (left to 05L).
  - "Take values into revision" does not copy drawing requirements into the part.
  - Notes are append-only; parts, notes and drawings cannot be archived yet (05E).
- **Startup:** window construction is about 0.12 s (offscreen). Keep startup and disk use low.
- **Migrations:** head is `0007_part_card`; 0001–0007 are all additive. Existing tests assert the head
  revision; update those assertions when a migration is added (never weaken other checks).
- **Local environment:**
  - `.venv` is Python 3.12 without PyInstaller; `.venv313` is Python 3.13 with PyInstaller.
  - Tests: `QT_QPA_PLATFORM=offscreen .venv/bin/python -W error::DeprecationWarning -m pytest -q`.
  - Build: `.venv313/bin/python packaging/build.py`.

## 8. Design decisions and user preferences
- **Full log:** `docs/DECISIONS.md`. Summary below.
- **UI:**
  - QPainter charts; no pandas or PyQtGraph.
  - Lucide SVG icons (ISC), only from the approved local copy of lucide-static 1.94.0; no new downloads.
  - Light theme now, with dark-ready tokens.
  - Minimum clicks, collapsible menu, resizable panels, tabs instead of crowded screens.
  - Unfinished features are never shown as working.
- **Data handling:**
  - No physical delete: archive with a log. Append-only history everywhere; corrections create new records.
  - "Kütüphane" is named "Standartlar ve Dokümanlar".
  - Reference Data Archive uploads have no mandatory fields.
  - Splits are assigned per group.
  - A restore never switches the active folder before it is verified.
- **Parts:**
  - Parts are created manually; unknown is allowed and never required or zero-filled.
  - Technical data is kept per revision, with a separate "revision unknown" group.
  - Entered, read and verified values are shown apart; a change needs a reason and drops the verification.
  - Module and pressure angle are normal-plane values; transverse-plane values are not imported.
  - A similar part code is a suggestion only. A part-number or revision mismatch needs confirmation and a reason.
  - No automatic latest revision.
- **05L:** do not take its design decisions in advance; they are made with the user, screen by screen.
- **Dependencies:** no new dependency without the user's approval; no paid APIs or cloud services.

## 9. Security and validation rules (must be kept)
- **Offline:** no network at runtime, no telemetry, no model downloads, no license checks; AI only on localhost.
- **Real data:**
  - Real validation data lives OUTSIDE the repo. Never commit real PDFs, images, OCR output,
    measurement CSVs or reference files; never put them in a PR, a CI artifact or the EXE.
  - Do not redistribute, recopy or rewrite Git history; repository visibility is the user's decision.
  - Do not hardcode reference CSV values or values from real samples in parsers, templates, tests or docs.
  - Tests use synthetic data only. Docs and tests contain no real drawing values.
- **Validation:**
  - Do not mark any reader production-validated without independent validation.
  - Never relax safety criteria to read more values. Conflicting values go to user review.
  - Never guess tooth numbers or treat unverified technical meanings as certain.
- **Engine:**
  - No invented values, tolerances, formulas or clauses.
  - OCR and LLM output is untrusted. Fail closed.
  - No automatic quality approval, not even for tests.
- **Data and tests:**
  - Never modify original PDFs.
  - Preserve existing user records; schema changes are additive, with an automatic pre-upgrade backup.
  - Never weaken or skip tests; report exact commands and results; no production-readiness claims.
- **Git and privacy:**
  - No model identifiers in commits or PRs; keep the user's email private.
  - Commit or push only when the user asks; never merge without approval.

## 10. Files the new session should read
- **Rules and requirements:** `CLAUDE.md`, `README.md`, `docs/REQUIREMENTS.md`, `docs/ARCHITECTURE.md`,
  `docs/DECISION_ENGINE.md`, `docs/SECURITY.md`.
- **Plan and status:** `docs/ROADMAP.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md` (latest entries at the end),
  `docs/TEST_PLAN.md`.
- **Data and UI:** `docs/DATABASE.md`, `docs/UI_DESIGN.md`, `docs/DEPENDENCIES.md`.
- **Tasks:** `tasks/05_ui_and_data_management.md`, `tasks/05d_parts_library.md`, `tasks/05l_ui_ux_review.md`,
  `tasks/06_local_ai.md`, `docs/KLN_OPEN_ITEMS_04D.md`.
- **Latest manual guide:** `docs/MANUAL_TEST_05D.md`.
- **Code entry points:**
  - UI: `src/gearinspect/app/services.py`, `ui/main_window.py`, `ui/parts.py`, `ui/drawings.py`, `ui/history.py`.
  - Data: `persistence/parts_repository.py`, `persistence/repository.py`, `persistence/migrations/versions/`.
  - Domain and pipeline: `domain/parts.py`, `app/pipeline.py`.
- **Tests and build:** `tests/test_05[a-d]_*.py`, `.github/workflows/`, `packaging/build.py`.
