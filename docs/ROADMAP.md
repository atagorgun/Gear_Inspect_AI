# Roadmap and gates

Each stage has a task file. Run one task at a time, record actual results, wait for user approval before advancing. An incomplete real-world validation gate may coexist with development using synthetic data, but must be explicitly marked BLOCKED for actual use; never advertise unsupported vendor compatibility. S1–S2 first runnable slice; S3–S7 full gear pilot. No production release without independent validation.

| Stage | Goal | Gate |
|---|---|---|
| S1 / v0.1a | Minimal app, domain, DB and tests | Launch, bilingual switch, synthetic deterministic tests |
| S2 / v0.1 | PDF/evidence, Klingelnberg adapter, Excel | End-to-end synthetic; real template validation separate |
| S3 / v0.2 | Gleason, OCR, optional AI, graph explanation | Held-out extraction, offline and AI fallback tests |
| S4 / v0.3 | Drawing PDF, standard library, achieved grade, alternative limits; gear/spline scope | Authorized edition-specific rules and real coverage verified; missing rules explicitly unsupported |
| S5 / v0.4 | UI and data management, split into 05A–05K (`tasks/05_ui_and_data_management.md`): design system and shell, data foundation and backup, drawings and revisions, parts library, analysis list, batch import, Reference Data Archive, drawing↔report comparison, Excel, statistics, integration | Per subtask (see task file); revision/identity/dedup/cancel/history/backup/leakage tests |
| S6 / v0.5 | Local chat and approved feedback retrieval (deterministic statistics base delivered by 05J) | Tool, citation, cohort and prompt injection tests |
| S7 / v1.0 pilot | Offline installer, performance, independent validation | Clean offline deployment; engineer sign-off for supported scope |
| S8 / future | DWG, CMM, merged reports, optional intranet server | Separate approved specifications and validation |

Deferred: drawing-only checklist, drawing inconsistency checks beyond conflicts affecting current inspection, custom company rule editor, functional assessment (not requested), optional independent tolerance calculator. No role/login system. Do not move these into first runnable slice. Introduce libraries only when needed. TR/EN infrastructure begins S1, TR/EN/DE reader coverage validated incrementally.

## Priority change (2026-12-18, user decision)

- Task 04D (report reader improvements and production validation of the readers) is **suspended**,
  not cancelled. Open items K1–K7, G1–G7 and D1–D9 stay in `docs/KLN_OPEN_ITEMS_04D.md`. Reader code
  is not changed and reader statuses stay candidate (`04a1.0-candidate`, `04b0.1-candidate`,
  `04c0.1-candidate`). No OCR accuracy or evaluation-algorithm work in 05.
- S5 is re-scoped into subtasks 05A–05K. Each subtask is one PR with its own Windows EXE for manual
  testing; the next subtask starts only after the user approves the previous one.
- Order: 05A → 05B → (05C, 05E, 05F) → 05D → (05G, 05H, 05I, 05J) → 05K; dependencies are listed in the
  task file. S6 (chat) and S7 (pilot) follow after 05K.
- The old S5 task file `tasks/05_archive_batch_review.md` is kept for history and superseded.
