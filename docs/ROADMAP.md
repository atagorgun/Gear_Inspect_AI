# Roadmap and gates

Each stage has a task file. Run one task at a time, record actual results, wait for user approval before advancing. An incomplete real-world validation gate may coexist with development using synthetic data, but must be explicitly marked BLOCKED for actual use; never advertise unsupported vendor compatibility. S1–S2 first runnable slice; S3–S7 full gear pilot. No production release without independent validation.

| Stage | Goal | Gate |
|---|---|---|
| S1 / v0.1a | Minimal app, domain, DB and tests | Launch, bilingual switch, synthetic deterministic tests |
| S2 / v0.1 | PDF/evidence, Klingelnberg adapter, Excel | End-to-end synthetic; real template validation separate |
| S3 / v0.2 | Gleason, OCR, optional AI, graph explanation | Held-out extraction, offline and AI fallback tests |
| S4 / v0.3 | Drawing PDF, standard library, achieved grade, alternative limits; gear/spline scope | Authorized edition-specific rules and real coverage verified; missing rules explicitly unsupported |
| S5 / v0.4 | UI and data management, split into 05A–05L (`tasks/05_ui_and_data_management.md`): design system and shell, data foundation and backup, drawings and revisions, parts library, analysis list, batch import, Reference Data Archive, drawing↔report comparison, Excel, statistics, UI/UX and visual design review (05L), integration | Per subtask (see task file); revision/identity/dedup/cancel/history/backup/leakage tests |
| S6 / v0.5 | Local AI: 06A Ollama integration, 06B read-only assistant with sources, 06C AI-assisted reading with 04D (`tasks/06_local_ai.md`; statistics base delivered by 05J) | Tool, citation, cohort and prompt injection tests |
| S7 / v1.0 pilot | Offline installer, performance, independent validation | Clean offline deployment; engineer sign-off for supported scope |
| S8 / future | DWG, CMM, merged reports, optional intranet server | Separate approved specifications and validation |

Deferred: drawing-only checklist, drawing inconsistency checks beyond conflicts affecting current inspection, custom company rule editor, functional assessment (not requested), optional independent tolerance calculator. No role/login system. Do not move these into first runnable slice. Introduce libraries only when needed. TR/EN infrastructure begins S1, TR/EN/DE reader coverage validated incrementally.

## Priority change (2026-12-18, user decision)

- Task 04D (report reader improvements and production validation of the readers) is **suspended**,
  not cancelled. Open items K1–K7, G1–G7 and D1–D9 stay in `docs/KLN_OPEN_ITEMS_04D.md`. Reader code
  is not changed and reader statuses stay candidate (`04a1.0-candidate`, `04b0.1-candidate`,
  `04c0.1-candidate`). No OCR accuracy or evaluation-algorithm work in 05.
- S5 is re-scoped into subtasks 05A–05L (05L added 2026-12-18). Each subtask is one PR with its own Windows EXE for manual
  testing; the next subtask starts only after the user approves the previous one.
- Order (updated 2026-12-19): 05A → 05B → 05C → 05D (done, in this order) → 05E → 05F → 05G → 05H →
  05I → 05J (done 2026-12-19, PR #19) → **06A → 06B** (done; PR #20 merged 2026-12-22) → **05L** (done; PR #22 merged 2026-12-22) → **05K** (started 2026-12-22) → S7 pilot; a final UI/UX review once all functions are complete; **06C** only after real reference data has
  accumulated, together with 04D (depends on 04D, 05G, 05K). 05E and 05F were planned in parallel with
  05C but were done after 05D; their dependencies (05A, 05B) were met either way, so no dependency changed.
  Dependencies are listed in `tasks/05_ui_and_data_management.md` and `tasks/06_local_ai.md`.

## 05L — UI/UX, visual design and function improvements (2026-12-18, user decision; implemented 2026-12-22)
After 06B, before 05K. Scope:
- professional, modern application design; every page re-evaluated visually and functionally
  (home, analyses, parts library, drawings, Reference Data Archive, statistics, AI chat);
- user experience and workflows; light/dark theme and personalization options to be evaluated;
- application logo and visual identity;
- usability gaps found in earlier subtasks (collected in `tasks/05l_ui_ux_review.md` as they come up);
- evaluation of new feature proposals.
No design decisions are taken in advance: screens are reviewed one by one with the user at that stage.
Constraints: existing PySide6 base, offline operation and low system requirements are kept.

## Final UI/UX review (2026-12-22, user decision)
After all functions of the program are complete, one last overall UI/UX review of every screen and
workflow is done as its own task, before the final release. Scope and design are decided with the user
then; 05L-approved design stays the baseline until then.

## Local AI plan (2026-12-18, user decision; roadmap only, nothing implemented or downloaded yet)

| Task | Content | Depends on |
|---|---|---|
| 06A | Fully offline local AI through Ollama on localhost: settings, health check, model selection from models the user installed, lazy loading, timeouts, cancellation. No model download by the program. | 05J |
| 06B | Assistant that answers questions about analyses, drawings, part history and statistics through allowlisted **read-only** query tools; every answer shows its analysis and document sources. | 06A, 05D, 05J |
| 05L | Comprehensive UI/UX, visual design and function improvements (see below). | 06B |
| 05K | General integration and test, now including 06A/06B (AI off, AI unavailable, AI on), 05L, and validation with a real local model chosen and installed by the user (`docs/AI_VALIDATION.md`). | 05L |
| 06C | AI-assisted document reading, coordinated with 04D, only after real reference data has accumulated in the Reference Data Archive (05G); AI output stays candidate data checked against the independent-validation split. Also (user decision 2026-12-23): a local RAG over authorized standards, books and engineering documents, and engineer feedback and validated past cases in the knowledge base, each with its source; no fine-tuning or model training. | 04D, 05G, 05K |

06C status (2026-12-25, user request): the local RAG part is implemented and awaits the Windows test
(`docs/RAG_DESIGN.md`); AI-assisted reading is not started.

Rules for all AI work:
- Model independence (user decision 2026-12-23):
  - The program depends on no particular model or runtime.
  - Other runtimes (LM Studio, llama.cpp, authorized in-house services) may be added later as
    adapters; none is started now. Ollama issues and 05K come first.
  - Each model is validated separately.
- Read-only access to the database, only through typed, allowlisted query tools; no SQL or code generated
  by the model is ever executed. The model cannot change measured values, tolerances, requirements,
  corrections or any verdict (device, program, human); it can only explain and point to sources.
- Every answer cites the analysis runs and documents (document, page, region where available) it used;
  an answer whose sources cannot be checked is shown as unverified or replaced by a templated answer.
- Without Ollama, with no model, or when the model fails or times out, every other function of the
  program works fully; AI features show "not available" and nothing else changes.
- Offline only: localhost endpoint, no telemetry, no cloud, no model download by the program; the user
  installs models and reviews their licences.

- The old S5 task file `tasks/05_archive_batch_review.md` is kept for history and superseded.

## Revised order (2026-12-23, user decision; `docs/DECISIONS.md` "Product goal, scope and roadmap revision")
Product goal: a sourced engineering evaluation for gear quality control (R26). Every task below is
its own PR with a Windows EXE and a manual guide. A task starts only on the user's go-ahead.

| # | Task | Content | Depends on | Blocked by (user input) |
|---|---|---|---|---|
| 1 | **05K close-out** (PR #23) | Docs only: build62/63 results, open problems AI-Q1 and AI-Q2, the decisions of 2026-12-23. The engineering commentary is not marked complete. Merge on approval. | — | build63 `ai_quality.md`/`.json` (to record the failed measures) |
| 2 | **04D-1** Device brand selection and archive | Brand chosen before an analysis (Klingelnberg, Gleason, Höfler, Wenzel); routing to that brand's reader (the frozen registry is opened under 04D); Höfler and Wenzel shown as "no reader yet, archive only"; the Reference Data Archive accepts all four brands. | 05K | — |
| 3 | **05N** Parameter display system | One catalogue of symbol (case, Greek letters, subscripts), TR/EN name, short description and group, used by the screen, Excel, AI and statistics. Database ids unchanged. | 05K | engineer review of names, descriptions, groups and notation |
| 4 | **04E** Verdict layers and decision rule | Report-limit, drawing and human layers shown separately; per-measurement verdicts never pulled into review by an unrelated missing value; missing, unverified and conflicting items named; decision rule and uncertainty visible. CLAUDE.md rule 4 kept. | 05N | company decision rule and uncertainty source |
| 5 | **05O** Excel redesign | Sheets: summary, critical findings, all measurements, drawing comparison, AI evaluation, sources; colours with status text; works with AI off. | 05N, 04E | layout preferences |
| 6 | **05M** Visual identity | KIZILELMA photographs (licence or written permission). Independent: done as soon as the images are available. | — | images and permission |
| 7 | **04D-2** Klingelnberg and Gleason with real reports | Open items K1–K7 and G1–G7 on the reports the user adds to the archive; independent validation by part. | 04D-1 | real reports in the local archive |
| 8 | **04D-3 / 04D-4** Höfler and Wenzel readers | One reader per brand, only after real samples; until then not shown as supported. | 04D-1, 05N | real samples, layout export |
| 9 | **06C** Knowledge and case infrastructure | Three separate stores; part-level case links; provenance; split by part; local RAG over the technical library; no training. | 04D-1, 05G, 05K | authorized library documents; first cases |
| 10 | **06D** Engineering evaluation | Sections: causes, information for rework feasibility, correction options (sourced), checks; quality gate `--ai-quality` extended; capability record per model; solves AI-Q1/AI-Q2. | 06C, 05N, 04E | model/hardware choice for a stronger model |
| 11 | Final UI/UX review, then S7 pilot | As planned. | all | — |

06C reading assistance (AI-assisted document reading) stays tied to 04D and to real reference data,
as decided before.

### Packages (2026-12-23, user decision)
Related tasks are delivered together: automated tests per task, one EXE and one manual guide per
package.

| Package | Tasks | Notes |
|---|---|---|
| P1 | 05K close-out, 04D-1 | done: 05K closed (PR #23 merged); 04D-1 brand selection and four-brand archive (PR #24 merged) |
| P2 | 05N, 04E, 05M | done 2026-12-23 (PR #24 merged with P1 and 05M; P2 PR waits for approval): parameter display, verdict layers, KIZILELMA images |
| P3 | 05O, 06C (infrastructure) | Excel redesign; knowledge stores, cases, RAG with synthetic and authorized data while reader validation runs |
| P4 | 04D-2, 04D-3/4 | readers with real reports as they arrive (Höfler/Wenzel only with real samples) |
| P5 | 06D | engineering evaluation; final Excel evaluation sheet |

### Knowledge and case infrastructure in parallel with reader validation (assessment 2026-12-23)
06C infrastructure does not have to wait for all real reports:
- its inputs are already in place: 04D-1 (brand on analyses and archive entries), 05G (archive with
  part-level splits) and 05K (stored commentaries);
- the stores, the part-level case links (drawing, reports, engineer evaluation, post-rework
  measurements), provenance and the RAG index can be built and tested with synthetic and authorized
  public documents;
- what waits for real data is only the content: real cases, the technical library documents the
  user is licensed to keep locally, and the reader results of 04D-2/3/4.

Order: P2, then P3 (05O and the 06C infrastructure) while the user fills the archive. 06D starts once
06C can retrieve sourced context.

### 04F report reading infrastructure (user decision 2026-12-24)
Inserted before P3, which waits:
- the shared template reader and vocabulary, and the P65 profile/lead template (CANDIDATE);
- image-quality outcome and partial reading review.

The work is on the P2 PR branch, in the same PR (#25). New layouts are added as JSON templates
from real samples, as they arrive (04D-2/3/4).

### 04G analysis, verification and assistant improvements (user decision 2026-12-24)
Inserted after 04F, before P3, which still waits (`tasks/04g_analysis_verification_ai.md`). It covers:
- device information kept apart;
- three views per measurement (numeric comparison, data state, final decision);
- extended correction, bulk tooth assignment and bulk confirmation with feedback;
- P65 tooth numbers;
- token budgets and the model's context window;
- the program's tolerance ranking and comparisons;
- the default answer layout;
- the Gleason assessment.

Same branch and PR (#25). The commits are labelled "P4"; this is not the package P4 in the table above.

## Final round, version 0.4.0 (user request 2026-12-26)
Done: AI providers and company servers, 06C.2, answer shapes, standard rules as data, workbook and screen review,
upgrade and backup check, user guide. S7 remains open: independent validation of the readers, engineer sign-off,
test on a clean company computer, code signing, licence notices for a bundled Tesseract.

After this round, on the user's request only: bug fixes, new report layouts from real samples (04D-2/3/4), rules
entered by an engineer, adapters for Bedrock or Entra ID if the company needs them.
