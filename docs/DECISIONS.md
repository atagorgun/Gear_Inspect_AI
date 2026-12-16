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

## 2026-12-16 — S2 implementation decisions (pending user review)
- New runtime dependencies pdfplumber, pypdfium2, openpyxl (+ transitive) approved by the user for S2; licenses recorded in DEPENDENCIES.md.
- Encrypted PDFs are rejected (fail closed), including those that open without a password; the user must supply an unprotected original.
- Imported files: `source_kind = AUTHORIZED` for user imports (the user is responsible for authorization), `SYNTHETIC` only when the GI-SYNTH-1 banner is present. Synthetic runs stay marked in UI, history and Excel (file name prefix `SYNTHETIC_`).
- GI-SYNTH-1 is an invented test format, not based on any vendor layout. It is never called Klingelnberg or Gleason.
- Klingelnberg: vendor name detection only, then `VENDOR_TEMPLATE_NOT_VALIDATED`. No manual "read anyway" or vendor override, because no layout can be validated without samples. A PDF matching more than one probe is `AMBIGUOUS_LAYOUT`.
- Documents of unsupported layouts are still stored (original preserved, no run); corrupt/encrypted/non-PDF files are not stored.
- Corrections in S2 cover observation values only (value correction or confirmation), each producing a new run with the whole report re-evaluated. Limit/identity corrections and dispositions are S5. The corrected observation keeps the original evidence reference; the old and new values are in the correction record.
- Validation detail (engine 0.2.0-s2): a raw value with no unit -> MISSING_UNIT (INSUFFICIENT_DATA); with an unknown unit -> UNIT_CONFLICT (REVIEW_REQUIRED). Previously both produced MISSING_VALUE. No other engine rule changed.
- Excel: sheet names are localized with stable number prefixes (`01 …` to `08 …`); machine columns `result_id`/`verdict_code` stay in English for verification and downstream tools. Not-yet-available sheets (geometry, AI, graphs) are present and say so.
- Evidence view highlights unrotated pages only; synthetic PDF images lack ğ/ş/ı glyphs (Helvetica without an embedded font), text layer unaffected.
- One PDF per job; batch is S5.

## 2026-12-16 — Windows packaging decisions (pending user review)
User request before S3: a Windows program without Python, built by CI. This is a packaging step only; no engine rule, verdict or parser changed.
- PyInstaller one-folder build, windowed (no console), no UPX, Python 3.13 x64. One-folder keeps Qt/PySide6 as separate replaceable DLLs (LGPL) and starts faster than one-file. Installer (MSI) and code signing stay in S7; the unsigned exe may trigger SmartScreen.
- Version is single-sourced in `gearinspect.__version__` = 0.2.0 (S1 = 0.1, S2 = 0.2). The build adds `_build_info.json` (CI run number, commit, date); it is not committed.
- User data stays outside the install folder (`%LOCALAPPDATA%\GearInspectAI\GearInspectAI_Data`, unchanged since S1). Before any schema migration of an existing database a copy is written to `backups\` (SQLite online backup, never overwritten). A database with a revision unknown to the program (from a newer version) is refused untouched with a message (exit code 3); downgrades are not supported.
- In-process network guard (`app/offline_guard.py`) is installed at every start: non-loopback socket connections and name lookups raise an error and are counted. This is defence in depth, not a firewall; the `--self-test` fails if any attempt occurred.
- `--self-test` (7 checks on synthetic data in a temporary folder) is the acceptance check for every built package, in CI and for the user.
- Example PDFs: `examples/` holds 12 committed SYNTHETIC PDFs (OK/NOK/INSUFFICIENT_DATA/REVIEW_REQUIRED × TR/EN/DE) generated by the project's own writer; a test keeps them byte-identical to the generator. `.gitignore` has an explicit exception for them.
- Turkish glyph fix: Liberation Sans (OFL 1.1) is embedded as a subset by a small stdlib TrueType subsetter instead of adding a font library dependency. Only synthetic PDFs are affected; parsing results are unchanged (all earlier tests pass).
- CI: GitHub Actions on `windows-latest`. Tests run on 3.12 and 3.13, then the package is built, self-tested and uploaded as an artifact (90-day retention) for pull requests, pushes to main and manual runs. Artifacts need a GitHub login to download. Build outputs and virtual environments are never committed.

## Change procedure
Record date, affected requirements, proposed change, reason, validation implications and user decision. Never loosen requirements to fit a failing test. If blocked, implement independent tasks only with explicit user agreement and keep status visible.
