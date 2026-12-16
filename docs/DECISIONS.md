# Decision register

## Agreed user requirements
Klingelnberg and Gleason; likely PDFs with graphs; straight, helical, internal, spline; optional drawing PDF and eventual DWG; report-only analysis allowed; standards and technical sources added later; design workstation (CATIA/ANSYS class), intranet server fallback; decision support only; gear engineers and operators; Excel output; no functional assessment initially; batch, archive, chat/history, approved learning; no user roles; multilingual document reader, TR/EN UI; Python/C beginner, coding by Claude Code; free runtime components; achieved grade required. Drawing-only checklist, drawing audit, combined CMM/gear and custom rules deferred. Standalone calculator not needed now. CMM vendor unknown. No real reports currently available.

## Proposed design decisions (not independently validated)
Working name GearInspect AI; Windows x64 default; English agent-facing docs and Turkish start instructions; Python 3.12/3.13, PySide6, SQLite and typed domain; local AI candidates not final; report-only nominal comparison plus explicit policy statuses; scoped four-state verdict; immutable snapshots and human disposition; self-reported review names (not authentication); SHA-256 dedup; small synthetic first milestone; deferred DWG/CMM/server. These follow earlier design discussions. Revisit if actual constraints require change, record rationale before modifying architecture.

## Open blockers
- Authorized original, legible PDF samples for each vendor/layout and each gear type, including OK/NOK, mixed units, graphs and scanned variants; drawing pairs and known revisions. Public images useful for layout exploration but not sufficient for actual PDF support. No fixtures shipped as real vendor reports.
- Licensed standards, exact editions, company document precedence, measuring methods, uncertainty and decision rules; independent reference calculations. No standard formula implemented or inferred here. Standards may cost money.
- Target Windows version, CPU/GPU, RAM/VRAM, driver and IT rules; actual model/runtime/OCR compatibility and licenses, benchmark data. Proposed profiles and candidates are not verified requirements.
- DWG reader completeness/license; CMM hardware/software/export format; intranet trust/transport/storage if needed.
- Part identity/re-measurement policy and data retention/backup practices to confirm with real workflow.
- Development environment and Claude Code availability/fees; no code or actual tests yet. Runtime free target does not guarantee every external dependency/source/service is cost-free.

## S1 implementation decisions (2026-12-16, pending user review)
- Domain records are frozen dataclasses (DATA_MODEL allows Pydantic or frozen dataclasses); Pydantic not added. Validation of document data is separate from construction so invalid rows stay visible.
- UI dependency is `PySide6-Essentials` (Qt Widgets) instead of the full `PySide6` bundle, which pulls in WebEngine/Addons that are not needed. Same LGPL obligations.
- Reason codes extended with validation codes (listed in DECISION_ENGINE.md); no existing code changed.
- Persistence uses SQLAlchemy Core (not ORM) with Alembic revision `0001_initial`; `documents`, `analysis_runs`, `analysis_results` are append-only through SQLite triggers. Later stages (e.g. retention/deletion by explicit user action) need a new migration.
- A SYNTHETIC demo button stores runs with `is_synthetic=1`, shown with a SYNTHETIC/SENTETİK label. Analytics (S6) must filter synthetic runs out.
- UI language is held in memory (default Turkish) and not yet persisted between sessions; settings persistence can follow in S2/S5.
- Project license for GearInspect AI itself: open, user decision.

## 2026-12-16 — Python 3.13 support (user decision)
- Affected: R01 environment, pyproject `requires-python`, dependency lower bounds. Change: supported Python widened from 3.12 only to `>=3.12,<3.14`, because the user's Windows workstation has Python 3.13.17 and they chose to keep it. Python 3.14 stays excluded until tested.
- Dependency minimums raised to the first releases whose PyPI metadata declares Python 3.13 support: PySide6-Essentials 6.8.1, SQLAlchemy 2.0.36, Alembic 1.15.0. No application code changed.
- Validation: full suite run on Python 3.12.3 and 3.13.18 (latest allowed versions) and on 3.13.18 with the minimum versions; Windows cp313 wheels confirmed on PyPI. Windows execution itself remains to be confirmed by the user.

## Change procedure
Record date, affected requirements, proposed change, reason, validation implications and user decision. Never loosen requirements to fit a failing test. If blocked, implement independent tasks only with explicit user agreement and keep status visible.
