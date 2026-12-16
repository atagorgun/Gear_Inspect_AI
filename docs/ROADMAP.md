# Roadmap and gates

Each stage has a task file. Run one task at a time, record actual results, wait for user approval before advancing. An incomplete real-world validation gate may coexist with development using synthetic data, but must be explicitly marked BLOCKED for actual use; never advertise unsupported vendor compatibility. S1–S2 first runnable slice; S3–S7 full gear pilot. No production release without independent validation.

| Stage | Goal | Gate |
|---|---|---|
| S1 / v0.1a | Minimal app, domain, DB and tests | Launch, bilingual switch, synthetic deterministic tests |
| S2 / v0.1 | PDF/evidence, Klingelnberg adapter, Excel | End-to-end synthetic; real template validation separate |
| S3 / v0.2 | Gleason, OCR, optional AI, graph explanation | Held-out extraction, offline and AI fallback tests |
| S4 / v0.3 | Drawing PDF, standard library, achieved grade, alternative limits; gear/spline scope | Authorized edition-specific rules and real coverage verified; missing rules explicitly unsupported |
| S5 / v0.4 | Part archive, batch, review/corrections | Revision/identity/dedup/cancel/history tests |
| S6 / v0.5 | Local chat, production analytics, approved feedback retrieval | Tool, citation, cohort and prompt injection tests |
| S7 / v1.0 pilot | Offline installer, performance, independent validation | Clean offline deployment; engineer sign-off for supported scope |
| S8 / future | DWG, CMM, merged reports, optional intranet server | Separate approved specifications and validation |

Deferred: drawing-only checklist, drawing inconsistency checks beyond conflicts affecting current inspection, custom company rule editor, functional assessment (not requested), optional independent tolerance calculator. No role/login system. Do not move these into first runnable slice. Introduce libraries only when needed. TR/EN infrastructure begins S1, TR/EN/DE reader coverage validated incrementally.
