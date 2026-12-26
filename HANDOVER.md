# GearInspect AI — Handover for a new session (updated 2026-12-26)

Read this file first, then `CLAUDE.md` (mandatory rules). The user writes Turkish; answer in Turkish.
Section 0 is the current state. Everything after it is background; where it disagrees, section 0 is newer.

## 0. Current state (2026-12-26, version 0.4.0) — start here
**Final development round** (user request 2026-12-26): after it only bug fixes and new report templates are
expected. What it contains: `CHANGELOG.md`. What it does not: `docs/KNOWN_LIMITATIONS.md`.

- **Branch:** `claude/gallant-maxwell-v0pkar`,
  [PR #26](https://github.com/atagorgun/Gear_Inspect_AI/pull/26). Its base is the branch of
  [PR #25](https://github.com/atagorgun/Gear_Inspect_AI/pull/25), whose base is `main`.
  **Merge order: #25 into `main`, then change the base of #26 to `main` and merge it.** Neither may be merged,
  released or rewritten without the user's explicit approval.
- **CI and test EXE:** last entry of `docs/PROGRESS.md`. CI does not start by itself on PR #26:
  `gh api -X POST repos/atagorgun/Gear_Inspect_AI/actions/workflows/windows.yml/dispatches -f ref=<branch>`.

### Waiting for the user
1. Windows test of the new EXE with the existing data folder and the real local model
   (Settings → AI → Test the AI, source-use test).
2. The approval to merge, in the order above.
3. The answers of the company's IT (`docs/IT_BILGI_LISTESI.md`) before a company server can be tried.
4. An engineer who enters and approves a standard rule from a licensed document (`docs/STANDARD_RULES.md`).
5. Real sample reports for Höfler, Wenzel and further layouts (04D).
6. The file `rag_check_20261226_083623` that the user attached did not arrive in the development session.

### Never done with real counterparts
No chat or embedding model, no Claude, OpenAI or company API, and no real standard or book was available in
development. Everything about them rests on mock servers and synthetic documents. Say so in every report.

### Where things are (new in 0.4.0)
| Topic | Code | Document |
|---|---|---|
| Server profiles, policy | `ai/profiles.py` | `docs/AI_PROVIDER_CONFIGURATION.md`, `docs/ENTERPRISE_AI_SETUP.md` |
| Protocols, HTTP, TLS, proxy | `ai/remote.py`, `ai/http_client.py` | same |
| What is sent, names replaced, approval | `ai/outgoing.py`, `app/identifiers.py`, `ui/ai_profiles.py` | `docs/SECURITY.md` |
| Keys | `app/secret_store.py` (Windows Credential Manager; memory only elsewhere) | `docs/SECURITY.md` |
| Which connections are possible at all | `app/offline_guard.py` (permits per host and port) | `docs/SECURITY.md` |
| Question routing, answer shapes | `knowledge_base/router.py`, `app/assistant_flow.py`, `ai/findings.py`, `ai/focus.py`, `app/run_comparison.py` | `docs/RAG_DESIGN.md` |
| Library index (version 2) | `knowledge_base/` | `docs/RAG_DESIGN.md` |
| Standard rules | `rules/formula.py`, `rules/definition.py`, `app/standard_rules.py`, `ui/standard_check.py` | `docs/STANDARD_RULES.md` |
| Workbook reading pages | `reporting/report_sheets.py` | `docs/EXCEL_EXPORT.md` |
| Self-test of the built program | `app/selftest.py` | – |

### How to add
- **A report layout:** real samples first, then a JSON template (`docs/REPORT_TEMPLATES.md`), synthetic test sheet,
  validation with `tools/real_data_validation.py`. The frozen readers stay as they are.
- **An AI protocol or sign-in method:** end of `docs/AI_PROVIDER_CONFIGURATION.md`.
- **A standard:** a rule file in the program, no code.
- **A text on the screen:** a key in both `tr.json` and `en.json`; a test compares them. Never show raw codes or
  ids to the user.
- **A table:** a new additive Alembic migration; adapt the head revision in the tests and
  `test_a_data_folder_of_the_previous_version_opens_unchanged`.
- **A module that is imported late:** name it in `packaging/gearinspect.spec`.

### Standing user rules (verbatim intent)
- do not change the frozen readers (hashes in section 7);
- no new dependency without approval;
- keep the offline and low-resource requirements;
- do not relax the decision or safety rules;
- AI never produces or changes values, and unknown is never zero;
- no real company data, licensed books, API keys or numbers from the user's uploads on GitHub;
- do not clutter the UI; the approved design, theme and pictures stay;
- do not invent readers for Höfler or Wenzel without real samples;
- never contact a company server without details from IT; no scanning, no browser sessions, no switched-off
  certificate check, no automatic change to another AI provider;
- stop and ask on a critical error, a data-loss risk or a new major design decision.

### Commands
```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -W error::DeprecationWarning -m pytest -q -p no:cacheprovider
~/.local/bin/flake8 --max-line-length 130 src tests   # only E12x/E306/E501 remarks are known
.venv/bin/python tools/real_data_validation.py --data Gear_Inspect_AI_Gercek_Test_Verileri --out <folder outside the repository>
python tools/build_guide.py                            # PDF of the user guide (needs "markdown" and Chromium)
```
The suite takes about 4 minutes in one process; run test files in 4 processes to finish in about 80 s. Use
`.venv313` for Python 3.13. Only `gh api` REST works here (no GraphQL, no `gh pr`).

## 0a. Earlier states (2026-12-24 and 2026-12-25)
- **06C.1** (user's build-85 review: routing, named sources, edition parsing, evidence quality, support
  check, assistant page, new RAG test) is on the same branch and PR #26. Details: last entry of
  `docs/PROGRESS.md`; test list `docs/MANUAL_TEST_06C1.md`. Neither PR may be merged without approval.
  The build-85 screenshots and AI report arrived afterwards; two faults they exposed in build 87 are fixed
  in the following commit.
  Windows CI run 88 (`939fec7`): 1425 passed, 18 skipped (3.12 and 3.13); test EXE
  `GearInspect-0.3.0-build88-windows-x64`. This is the build to test (it replaces build 87).
  Windows CI run 87 (`265df35`): 1424 passed, 18 skipped (3.12 and 3.13); test EXE
  `GearInspect-0.3.0-build87-windows-x64`. Waiting for the user's Windows test.
- **06C (local knowledge base + sourced AI)** is on branch `claude/gallant-maxwell-v0pkar`, its own PR
  stacked on PR #25 (base `claude/optimistic-meitner-a0r9nm`). **Neither PR may be merged without the
  user's approval.** Design and open points: `docs/RAG_DESIGN.md`; test list `docs/MANUAL_TEST_06C.md`.
  Local: 3.12 1402 passed, 1 skipped; 3.13 1403 passed (before the last layout fix; 3.12 rerun after
  it). Windows CI run 85 (`3b98a49`): 1385 passed, 18 skipped (3.12 and 3.13); test EXE
  `GearInspect-0.3.0-build85-windows-x64`. Run 84 failed one test (documents page too wide on a 1280 px
  screen), fixed in `3b98a49`. CI does not start by itself on this PR (its base is not `main`): use
  "Run workflow". No real chat or embedding model was run.
  Waiting for the user's Windows test. Further 06C fixes go to this branch.

### P5 (same day, earlier)
- **P5** (Verify all, automatic short commentary, new analysis overview, shorter texts, illustrations,
  new Excel report incl. 05O) is on the same branch and PR #25. Not merged. Test list:
  `docs/MANUAL_TEST_P5.md`; details: last entry of `docs/PROGRESS.md`.
  Windows CI run 83 (`1cea65c`): 1352 passed, 18 skipped (3.12 and 3.13); test EXE
  `GearInspect-0.3.0-build83-windows-x64` (later commits are docs only). It replaces the "Next: P3"
  line below (05O is done; the 06C infrastructure is not started).

### Earlier state (2026-12-24)
- **Branch:** `claude/optimistic-meitner-a0r9nm` (pushed; everything committed).
- **Open PR:** [atagorgun/Gear_Inspect_AI#25](https://github.com/atagorgun/Gear_Inspect_AI/pull/25).
  It holds three packages and is **NOT merged**. Never merge it without the user's explicit approval.
  1. **P2** (05N parameter display, 04E verdict layers).
  2. **04F** (report template reader, shared vocabulary, P65 template, image quality, partial reading).
  3. **04G**, commits labelled "P4". This is not the roadmap's package P4.
     - Device information kept apart (chosen brand / detected brand and model / template / device
       verdict / program verdict).
     - Three views per measurement: numeric comparison, data state, final decision
       (`app/measurement_view.py`).
     - Extended correction: tooth number, flank, scope, parameter and printed limits. Bulk tooth
       assignment per table column, bulk confirmation, and feedback after saving
       (`app/corrections.py`, `ui/history.py`, `ui/dialogs.py`).
     - P65 tooth numbers: 21 of 36 correct, 0 wrong (was 9).
     - Assistant:
       - token budgets (`ai/context_budget.py`);
       - the model's max context from `/api/show` (`ai/ollama.py`);
       - the program's own tolerance ranking (`app/tolerance_analysis.py`);
       - question focus (`ai/focus.py`);
       - smaller retries after a context error;
       - answer layout with folded details.
     - `--ai-questions` (`app/ai_questions.py`): the user's eight questions with the real model.
     - Gleason assessment only (`docs/GLEASON_SCANNED_REPORTS.md`).
- **After the build-76 test (2026-12-24):** the user's real-model run (`qwen3.5:4b-q4_K_M`, 4096) had
  no context errors but wrong statements. Fixed on the same branch (`docs/PROGRESS.md`, last entry):
  analysis answers are written by the program and the model only selects findings (`ai/findings.py`);
  claim checks (`ai/claims.py`); stronger `--ai-questions` checks; Settings → AI → "Yapay zekâyı test
  et". Local: Python 3.12 1362 passed, 1 skipped; 3.13 1363 passed. Windows CI run 80 (`79f1914`): 1345 passed,
  18 skipped each; EXE `GearInspect-0.3.0-build80-windows-x64` (later commits are docs only).
- **Waiting for the user:**
  - the EXE tests in `docs/MANUAL_TEST_P2.md`, `docs/MANUAL_TEST_04F.md` and `docs/MANUAL_TEST_04G.md`
    (Test 6 is the newest);
  - a new real-model run from the settings button; its "Okuma ortamı" line, for the reading
    difference (32 comparable values in development, 30 on the user's computer; cause not proven);
  - approval to merge PR #25.
- **The development environment has no real model** (no Ollama). Real-model results come only from
  the user.
- **Next, only when the user says so:** P3, which starts with 05O, the Excel redesign; then the 06C
  infrastructure. Until then:
  - fix only what the user reports from the EXE test or the AI test;
  - commit the fixes on the same branch and PR, as separate logical commits.
- **Real sample files** (P65 sheet, two Gleason thumbnails) were only in the old session's scratch
  folder and are **not** available in a new session.
  - Ask the user for them if a real re-test is needed.
  - Never commit them or numbers taken from them.
  - Tests and docs use invented values.
- **Standing user rules (verbatim intent):**
  - do not change the frozen readers;
  - no new dependency without approval;
  - keep the offline and low-resource requirements;
  - do not relax the decision or safety rules;
  - AI never produces or changes values, and unknown is never zero;
  - no real company data on GitHub;
  - do not clutter the UI;
  - do not invent readers for Höfler or Wenzel without real samples;
  - no 9B or separate vision model for now;
  - stop and ask on a critical error, a data-loss risk or a new major design decision.
- **Helpers:**
  - tests: `QT_QPA_PLATFORM=offscreen .venv/bin/python -W error::DeprecationWarning -m pytest -q -p no:cacheprovider`
    (about 4 minutes; use `.venv313` for Python 3.13);
  - lint: `~/.local/bin/flake8 --max-line-length 130 <files>`;
  - CI status: `gh api "repos/atagorgun/Gear_Inspect_AI/actions/runs?branch=claude/optimistic-meitner-a0r9nm&per_page=3"`.
  - Only `gh api` REST works (no GraphQL, no `gh pr`).
- **Localization:** every new UI text needs both a `tr.json` and an `en.json` key; a parity test
  checks this. Never show raw codes (UNKNOWN, CANDIDATE, UNREADABLE) or ids to the user.

## 1. Purpose, architecture and core requirements
- **Purpose:** a Windows-first, fully offline, bilingual (TR/EN) decision-support assistant for gear
  measurement reports and drawings (Klingelnberg, Gleason; CMM later).
  - It never accepts parts by itself.
  - Device verdict, program (software) verdict and human disposition are kept separate.
- **Stack:**
  - Python 3.12 and 3.13, `src/gearinspect` layout.
  - PySide6 Qt Widgets; SQLite with SQLAlchemy Core and Alembic.
  - pdfplumber and pypdfium2; optional external Tesseract OCR.
  - PyInstaller EXE built by GitHub Actions (Windows).
- **Layers:**
  - `domain/` is pure: Decimal from strings, no Qt, no DB.
  - `parsers/` and `ocr/` are the readers. They are frozen (see §7).
  - `persistence/` holds the append-only tables (triggers) and the migrations.
  - `app/` holds services, the pipeline, backup and config.
  - `ui/` only renders data and calls services.
  - `localization/` holds `tr.json` and `en.json`.
  - `ai/` is the optional localhost Ollama integration (06A) and the read-only assistant (06B). It is off
    by default; the program works fully without it.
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
- **Batch 05E–05J** (2026-12-19, user decision: one commit per subtask, one PR, no merge without approval):
  - 05E analysis list: filters, search, paging, three verdict cards, labels, archive (logged).
  - 05F batch import queue on New analysis.
  - 05G Reference Data Archive (migration 0008; groups, splits, three value layers, seals, ZIP export).
  - 05H drawing↔report comparison (part card tab, no verdict).
  - 05I Excel: run-workbook formatting, part workbook (P01–P07), filtered-list workbook (L01–L02).
  - 05J statistics (part card tab; `analytics/statistics.py`; T25, T26).
  - Manual Windows guides: `docs/MANUAL_TEST_05E.md` … `docs/MANUAL_TEST_05J.md`.
  - User-validated on Windows; PR #19 merged by the user (2026-12-19).
- **Batch 06A–06B** (2026-12-19, same working rule):
  - 06A Ollama integration: models chosen from the installed models, time limit, idle unload, lazy
    background check, stop button for explanations.
  - 06B read-only assistant: the "Assistant" sidebar page. Six allowlisted tools run on a read-only
    SQLite connection. Answers need checked sources and numbers, otherwise a template is shown. The
    conversation is not stored.
  - Manual Windows guides: `docs/MANUAL_TEST_06A.md`, `docs/MANUAL_TEST_06B.md`.
  - Windows manual checks passed with no functional issue (2026-12-22). No real local model was
    installed, so no real-model test was done. PR #20 merged to main on the user's instruction.
- **05L UI/UX redesign** (2026-12-22, plan and decisions approved by the user; six stage commits, one PR,
  not merged): design system and light theme fix, corporate identity, list/detail screens, pypdfium2
  document viewer, assistant chat (session memory only), categorized Settings, screen-size checks.
  Manual Windows guide: `docs/MANUAL_TEST_05L.md`.
- **05L revision 2** (2026-12-22, after the user's Windows check; same PR #22, not merged): prototype
  sign-in screen (shared password `admin`, self-reported name; NOT authentication) and user menu; the
  session name replaces all per-form name fields (fixes "New part does nothing"); light / dark / system
  theme without restart; simpler texts; stronger corporate identity; optional animations.
  Waiting for the user's Windows check (`docs/MANUAL_TEST_05L.md`, section "İkinci revizyon") and merge.
- Details, commands and test counts for every task are in `docs/PROGRESS.md`.

## 3. Roadmap and dependencies
- 04D (further Klingelnberg work) is **suspended**. Open items K1–K7, G1–G7 and D1–D9 are listed in
  `docs/KLN_OPEN_ITEMS_04D.md`.
- Order: 05A → … → 05J → 06A → 06B → 05L (done, PR #22 merged) → 05K (in progress) → S7; a final
  UI/UX review once all functions are complete.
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
- The program never downloads a model; the user installs models and records their licences.
- The assistant is read-only (no write tool, read-only connection) and never writes the conversation
  anywhere; since 05L the chat is kept in memory for the session only.

### Revised order (user decision 2026-12-23)
The product goal and scope changed (`docs/DECISIONS.md` "Product goal, scope and roadmap revision",
REQUIREMENTS R26–R33). The new order is in `docs/ROADMAP.md` "Revised order":
1. 05K close-out (docs only, PR #23);
2. 04D-1 device brand selection and archive (four brands);
3. 05N parameter display system;
4. 04E verdict layers and decision rule;
5. 05O Excel redesign;
6. 05M KIZILELMA visual identity (done in P2, merged with PR #24);
7. 04D-2 Klingelnberg/Gleason with real reports;
8. 04D-3/4 Höfler and Wenzel readers (after real samples);
9. 06C knowledge and case infrastructure with local RAG;
10. 06D engineering evaluation;
11. final UI/UX review, then S7.

The older order above is history.

## 4. Not completed
- 05K is in progress in its own PR. Automated parts are done: `--ai-check`, upgrade and AI-state
  integration tests, performance and disk figures, `docs/MANUAL_TEST_05K.md`.
- First real runs with `qwen3.5:4b-q4_K_M` (2026-12-22): all safety checks passed, too few answers usable.
  Causes fixed in the same PR (`docs/AI_VALIDATION.md`).
- Model chosen and installed by the user: `qwen3.5:4b-q4_K_M` (licence recorded in `docs/AI_VALIDATION.md`).
- Build57 runs: safety checks passed, acceptance 0.917, but the assistant could not explain an analysis.
- **05K revision 2** (user decisions 2026-12-22, `docs/DECISIONS.md`), on the same branch. It adds:
  - analysis interpretation: "Asistana sor" from an analysis, program-rendered facts, separate
    interpretation / hypotheses / uncertainties / checks;
  - claim-record binding;
  - a qualitative knowledge base (`ai/knowledge/`, all entries DRAFT_UNREVIEWED);
  - limit usage (information only);
  - stored AI commentary (migration 0009, append-only), with an opt-in automatic mode;
  - keep_alive 0 for new installations and an unsaved-settings warning;
  - in `--ai-check`: five quality measures and an engineer scoring form.
- **Waiting for the user:**
  - three `--ai-check` runs with the new build;
  - the filled scoring form;
  - the Windows manual check (`docs/MANUAL_TEST_05K.md`, section C is new).
- **Open:** the low-RAM issue on the test PC (the model must not slow the computer during analyses).
- **Build62/63 (2026-12-23):** the short diagnosis passed (two questions and the commentary from the
  model). The commentary quality check met every measure in one scenario of six. Open problems AI-Q1
  (measurement summary instead of a commentary) and AI-Q2 (required sections missing) are carried to
  06D. The engineering commentary is **not** marked complete.
- S7, 06C and the final UI/UX review are not started. 04D is suspended.

## 5. Next task and how to start it
Status 2026-12-23:
- P1 (05K close-out, 04D-1) and 05M are merged in PR #24.
- P2 (05N, 04E) is on the branch `claude/optimistic-meitner-a0r9nm` with its own PR (#25). It waits for the
  user's single EXE test (`docs/MANUAL_TEST_P2.md`) and approval.
- 04F (2026-12-24, same branch and PR #25): shared report template reader, vocabulary, the P65
  profile/lead template (CANDIDATE), image quality and partial reading review
  (`docs/REPORT_TEMPLATES.md`, `docs/MANUAL_TEST_04F.md`). Real samples and their transcription
  stay outside the repository.

- 04G (2026-12-24, same branch and PR #25; commits labelled "P4", not the roadmap's package P4):
  - device information kept apart;
  - per measurement: numeric comparison, data state and final decision;
  - extended correction, bulk tooth assignment, bulk confirmation and feedback;
  - P65 tooth numbers (21 of 36 confirmed, none wrong);
  - token budgets and the model's context window;
  - the program's tolerance ranking;
  - the answer layout with folded details;
  - the Gleason assessment.

  See `tasks/04g_analysis_verification_ai.md`, `docs/MANUAL_TEST_04G.md` and
  `docs/GLEASON_SCANNED_REPORTS.md`. With the real model, the user runs `--ai-questions`.

Next, after the user's approval: P3, which starts with the Excel redesign (05O); then the 06C
infrastructure.

Rules:
1. Do not start a later package before the user says so.
2. Merge a PR only after the user's explicit approval:
   `gh api -X PUT repos/atagorgun/Gear_Inspect_AI/pulls/<n>/merge -f merge_method=merge`.
3. Routine per package:
   - branch from main and open one PR;
   - Windows CI and the EXE artifact;
   - one Turkish manual guide `docs/MANUAL_TEST_*.md`;
   - task files and a `docs/PROGRESS.md` entry;
   - final report in Turkish.

## 6. PRs, branches and CI
- **Open PR:** #25, with P2 (05N, 04E), 04F and 04G, from `claude/optimistic-meitner-a0r9nm`. Not merged.
- **main:** merge of PR #24 (P1 and 05M), merge commit `6406006`.
- **Other remote branches:** older task branches, already merged or historical:
  - `claude/04b…`, `04c…`, `04c1…`, `05a…`, `05b…`, `05c…`, `05d…`;
  - `task-04a…`, `blind-compare…`, `compare-fixes…`, `hopeful-bohr-6xaig7`.
  - Do not delete them without the user's approval.
- **GitHub access:** only `gh api` REST works, no GraphQL. CI is polled with
  `gh api "repos/atagorgun/Gear_Inspect_AI/actions/runs?branch=<b>&per_page=3"`.
  PR builds use the merge ref, so the commit shown inside the app differs from the PR head.
- **Commit footer:** `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` and a `Claude-Session:`
  line with the session link the new session gets from its system reminder.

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
  - Numbers: since 05L the interface shows a decimal comma in Turkish (display only).
  - "Take values into revision" does not copy drawing requirements into the part.
  - Notes are append-only (parts and drawings can be archived since 05E; notes cannot).
- **Batch 05E–05J limits:**
  - 05G: no reading/OCR started from the archive page.
  - 05H: conflicts are shown, not resolved or stored; comparison is a part card tab only.
  - 05I: no batch summary workbook; the part workbook uses the interface language.
  - 05J: statistics per part only (no sidebar page); trend in analysis-date order (printed dates are
    not parsed); synthetic reports have no serial, so piece counts are exercised only by unit tests.
- **Batch 06A–06B limits:**
  - No real local model has been tested yet (none installed on the test machine).
  - Tested only with a scripted provider and a fake runtime on 127.0.0.1, not with a real model. Small
    models may produce many rejected answers, in which case the template is shown.
  - The number check only proves a number occurs in the data, not that it is used correctly.
  - The assistant can do statistics for one part only. No tolerance or grade tools.
- **Startup:** sign-in screen about 0.07 s, then main window construction and first show about 0.37 s
  offscreen (0.29 s before 05L; the style sheet is removed while the window is built and installed
  afterwards). A theme switch re-styles every widget: about 1.5 s in this container (wait cursor).
- **Migrations:** head is `0011_standard_rules`; 0001–0011 are all additive. Existing tests assert the head
  revision; update those assertions when a migration is added (never weaken other checks).
- **Local environment:**
  - `.venv` is Python 3.12 without PyInstaller; `.venv313` is Python 3.13 with PyInstaller.
  - Tests: `QT_QPA_PLATFORM=offscreen .venv/bin/python -W error::DeprecationWarning -m pytest -q`.
  - Build: `.venv313/bin/python packaging/build.py`.

## 8. Design decisions and user preferences
- **Full log:** `docs/DECISIONS.md`. Summary below.
- **Model independence** (2026-12-23):
  - The program depends on no particular model or runtime. Ollama is the only adapter, behind
    `AIProvider`.
  - Other runtimes come later, as adapters; do not start them now.
  - Stored data is model-independent, and each model is validated separately.
  - Local RAG and engineer feedback with sources come in 06C. No fine-tuning in the first phase.
- **UI:**
  - QPainter charts; no pandas or PyQtGraph.
  - Lucide SVG icons (ISC), only from the approved local copy of lucide-static 1.94.0; no new downloads.
  - Light, dark or system theme (05L revision 2), saved in `settings/ui.json`; the app always installs
    its own complete palette, so nothing falls back to Windows colours. PDF pages are never recoloured.
  - Sign-in screen is a prototype (shared password, self-reported name); no accounts, roles or
    authentication. New records use the signed-in name; old records are never changed.
  - Corporate identity with a visible "not an officially approved Baykar product" note (05L).
  - List and detail screens in the same window; occasional forms open on demand; critical warnings
    and verdict scopes stay on the page, never only in a tooltip (05L).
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
- **05L:** decisions in `docs/DECISIONS.md` (2026-12-22, 05L); result in `docs/UI_DESIGN.md`.
  Document viewer uses pypdfium2 (no PyMuPDF). Assistant chat history in memory for the session only
  (cleared when the user changes). Revision 2 decisions: `docs/DECISIONS.md` (2026-12-22, revision 2).
- **Dependencies:** no new dependency without the user's approval; no paid APIs or cloud services.

## 9. Security and validation rules (must be kept)
- **Offline:** no network at runtime, no telemetry, no model downloads, no license checks; AI on localhost by default; other servers only after the user's setup (section 0).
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
- **Tasks:** `tasks/05_ui_and_data_management.md`, `tasks/05d_parts_library.md` … `tasks/05j_statistics.md`, `tasks/05l_ui_ux_review.md`,
  `tasks/06_local_ai.md`, `tasks/06a_ollama.md`, `tasks/06b_assistant.md`, `docs/KLN_OPEN_ITEMS_04D.md`.
- **Latest manual guides:** `docs/MANUAL_TEST_04G.md`, `docs/MANUAL_TEST_04F.md`, `docs/MANUAL_TEST_P2.md`
  (older: 05E … 05L, 06A, 06B).
- **Latest tasks and specs:** `tasks/04g_analysis_verification_ai.md`, `tasks/04f_report_templates.md`,
  `docs/REPORT_TEMPLATES.md`, `docs/GLEASON_SCANNED_REPORTS.md`, `docs/AI_VALIDATION.md` (end), `docs/KLN_READER_FREEZE.md`.
- **Code entry points:**
  - UI: `src/gearinspect/app/services.py`, `ui/main_window.py`, `ui/parts.py`, `ui/drawings.py`, `ui/history.py`,
    `ui/reference_page.py`, `ui/batch_panel.py`, `ui/comparison_tab.py`, `ui/statistics_tab.py`, `ui/assistant_page.py`.
  - Local AI: `ai/ollama.py`, `ai/settings.py`, `ai/explanation.py`, `ai/tools.py`, `ai/assistant.py`,
    `app/assistant_data.py`.
  - Analytics and reporting: `analytics/statistics.py`, `reporting/excel.py`, `reporting/workbooks.py`.
  - Data: `persistence/parts_repository.py`, `persistence/repository.py`, `persistence/reference_repository.py`,
    `persistence/migrations/versions/`.
  - Domain and pipeline: `domain/parts.py`, `app/pipeline.py`.
- **04F/04G code:** `parsers/template_reader.py`, `parsers/table_grid.py`, `parsers/image_quality.py`,
  `parsers/data/`, `app/reading_summary.py`, `app/measurement_view.py`, `app/corrections.py`,
  `app/tolerance_analysis.py`, `app/ai_questions.py`, `ai/context_budget.py`, `ai/focus.py`, `ui/common.py`.
- **Tests and build:** `tests/test_p4_*.py`, `tests/test_04f_*.py`, `tests/test_05[a-j]_*.py`, `tests/test_06[ab]_*.py`, `.github/workflows/`, `packaging/build.py`.
