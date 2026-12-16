# Decision register

## Agreed user requirements
Klingelnberg and Gleason; likely PDFs with graphs; straight, helical, internal, spline; optional drawing PDF and eventual DWG; report-only analysis allowed; standards and technical sources added later; design workstation (CATIA/ANSYS class), intranet server fallback; decision support only; gear engineers and operators; Excel output; no functional assessment initially; batch, archive, chat/history, approved learning; no user roles; multilingual document reader, TR/EN UI; Python/C beginner, coding by Claude Code; free runtime components; achieved grade required. Drawing-only checklist, drawing audit, combined CMM/gear and custom rules deferred. Standalone calculator not needed now. CMM vendor unknown. No real reports currently available.

## Proposed design decisions (not independently validated)
Working name GearInspect AI; Windows x64 default; English agent-facing docs and Turkish start instructions; Python 3.12, PySide6, SQLite and typed domain; local AI candidates not final; report-only nominal comparison plus explicit policy statuses; scoped four-state verdict; immutable snapshots and human disposition; self-reported review names (not authentication); SHA-256 dedup; small synthetic first milestone; deferred DWG/CMM/server. These follow earlier design discussions. Revisit if actual constraints require change, record rationale before modifying architecture.

## Open blockers
- Authorized original, legible PDF samples for each vendor/layout and each gear type, including OK/NOK, mixed units, graphs and scanned variants; drawing pairs and known revisions. Public images useful for layout exploration but not sufficient for actual PDF support. No fixtures shipped as real vendor reports.
- Licensed standards, exact editions, company document precedence, measuring methods, uncertainty and decision rules; independent reference calculations. No standard formula implemented or inferred here. Standards may cost money.
- Target Windows version, CPU/GPU, RAM/VRAM, driver and IT rules; actual model/runtime/OCR compatibility and licenses, benchmark data. Proposed profiles and candidates are not verified requirements.
- DWG reader completeness/license; CMM hardware/software/export format; intranet trust/transport/storage if needed.
- Part identity/re-measurement policy and data retention/backup practices to confirm with real workflow.
- Development environment and Claude Code availability/fees; no code or actual tests yet. Runtime free target does not guarantee every external dependency/source/service is cost-free.

## Change procedure
Record date, affected requirements, proposed change, reason, validation implications and user decision. Never loosen requirements to fit a failing test. If blocked, implement independent tasks only with explicit user agreement and keep status visible.
