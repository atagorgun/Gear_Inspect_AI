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
- `--self-test` (7 checks in packaging; 9 since S3: + OCR, explanation; on synthetic data in a temporary folder) is the acceptance check for every built package, in CI and for the user.
- Example PDFs: `examples/` holds 12 committed SYNTHETIC PDFs (OK/NOK/INSUFFICIENT_DATA/REVIEW_REQUIRED × TR/EN/DE) generated by the project's own writer; a test keeps them byte-identical to the generator. `.gitignore` has an explicit exception for them.
- Turkish glyph fix: Liberation Sans (OFL 1.1) is embedded as a subset by a small stdlib TrueType subsetter instead of adding a font library dependency. Only synthetic PDFs are affected; parsing results are unchanged (all earlier tests pass).
- CI: GitHub Actions on `windows-latest`. Tests run on 3.12 and 3.13, then the package is built, self-tested and uploaded as an artifact (90-day retention) for pull requests, pushes to main and manual runs. Artifacts need a GitHub login to download. Build outputs and virtual environments are never committed.

## 2026-12-17 — S3 implementation decisions (pending user review)
User decisions: OCR = Tesseract 5 (install of packages and tur/deu/eng data in the development environment approved, conditions recorded in PROGRESS); local AI = "no download" (no Ollama/model installed; tests use a fake localhost server; real model comparison BLOCKED).
- Vendors: Gleason added as a detection-only blocked adapter like Klingelnberg (`VENDOR_TEMPLATE_NOT_VALIDATED`). The supported real-vendor template list is empty. No template, label, unit or tolerance was invented.
- Vocabulary: TR/EN/DE terms are scoped per format (`GI-SYNTH-1`) and per language; lookup is exact after NFKC/whitespace normalization; unknown or ambiguous terms return nothing (no fuzzy matching). A multi-word parameter cell (e.g. OCR "F ALPHA") is kept visible as an ambiguous row instead of being dropped.
- Number parsing: only ASCII digits are accepted (`１２`, `١٢` were accepted by `\d` before; now rejected). No other rule changed.
- OCR: Tesseract is called as an external program (no Python binding, no new Python dependency), `--psm 6`, `-l eng+deu+tur`, 300 dpi (measured: 400/600 dpi produced more confusions on the synthetic scans). OCR runs only on pages without any text-layer words; rotated scanned pages are not OCR'd (`OCR_ROTATED_PAGE_UNSUPPORTED`). Discovery order: `GEARINSPECT_TESSERACT`, bundled `<install>/ocr/tesseract/`, Program Files / LocalAppData `Tesseract-OCR`, PATH. Missing OCR never stops the program; a scanned PDF then fails with `OCR_UNAVAILABLE`.
- OCR trust: every OCR value is CANDIDATE (never VERIFIED), coverage is never verified, notes `OCR_SOURCE`/`OCR_COVERAGE_UNVERIFIED`; an OCR'd report therefore cannot be OK without per-value human confirmation. The confirmation dialog shows value, unit and limits of the row and states that the confirmation covers exactly that row.
- OCR storage: raw TSV, engine version, settings key, dpi, mean confidence and image hash in the append-only table `ocr_pages` (migration 0003). Stored pages are reused only when the settings key matches; changed settings add new rows, old ones stay.
- Reconciliation (T12): a second reading can only add CONFLICT (never raise trust); a missing primary value is never filled.
- Local AI: off by default; loopback endpoints only (127.0.0.1, ::1, localhost), checked before saving and before every request; cloud/remote Ollama models refused; never pulls models; stdlib `http.client` only (narrow allowlist in the offline source test). The AI receives engine results only, its answer is schema-, citation-, number- and verdict-checked, approval language is rejected; otherwise deterministic TR/EN templates are used. Explanations and vision readings are display-only and never stored or used by the engine.
- Plot cropping/qualitative interpretation: not implemented (no validated plot regions exist for any real layout) — BLOCKED.
- Source launcher `GearInspect.vbs` (user request): starts `.venv\Scripts\pythonw.exe -m gearinspect` without a console. Risk: Microsoft plans to deprecate VBScript; the direct command stays documented.
- Packaging: `packaging/build.py --tesseract-dir` copies a local Tesseract folder into `ocr/tesseract/`; the build fails if eng/deu/tur data or a license file is missing. Nothing is downloaded by the build.

## 2026-12-17 — S3 closed, Tesseract location setting
- S3 user-validated on Windows (12/12 checks). The user has no administrator rights and could not change the system PATH. Added **Settings → "tesseract.exe konumunu seç…"**: the chosen file is stored in `<data>/settings/ocr.json` and tried first; automatic discovery (env var, bundled, Program Files/LocalAppData, PATH) is kept as fallback, and an unusable choice is reported with its reason. No machine-specific path is in the sources (test). No admin rights or PATH change needed.

## 2026-12-17 — S4 implementation decisions (pending user review)
- Drawing input: only the invented SYNTHETIC format `GI-SYNTH-DRW-1` (title block: part, revision, units, gear type, tolerance basis; one requirement table: parameter, kind, flank, lower, upper, unit, method, basis; end marker). No real drawing template, title-block layout or symbol convention was invented; real drawings are rejected (`DRAWING_UNKNOWN_LAYOUT`). DWG not supported.
- Fail closed: if a drawing is given and cannot be read, the whole analysis fails and nothing is saved (no silent report-only result). A drawing selected as a report is named (`DRAWING_GIVEN_AS_REPORT`).
- Requirement trust: table rows read from the text layer with consistent units are VERIFIED (format validation); a differing unit, an ambiguous or missing cell, a RULE row with limits, or OCR → CANDIDATE. Only CANDIDATE can be confirmed by a person; CONFLICT/UNREADABLE cannot.
- Separate scopes, overall verdict = most severe; the report verdict is never changed by a drawing. Drawing result rows are stored as separate `analysis_results` rows (scope + requirement ID).
- Requirement confirmations are reused for the same drawing document and the same requirement row (key includes a hash of the row text). Reason: a reading confirmation is a fact about that document, like an OCR value confirmation; it is not an acceptance, concession or disposition. A changed drawing (different hash) needs a new confirmation.
- Rule registry: validated list empty (BLOCKED: no licensed sources). Synthetic rule set `GI-SYNTH-RULES-1` with invented numbers, isolated (synthetic report AND synthetic drawing). A real standard named on a drawing (e.g. ISO 1328-1 | 2013 | 6) is shown as UNSUPPORTED; nothing is computed from it.
- Achieved grade returns the tightest **proven** grade (conservative when a tighter grade is undecided under an uncertainty policy) and keeps the target grade separate.
- Library: import requires an explicit authorization checkbox; metadata (edition, authority, access) is recorded as stated by the user, not verified. User search text is always quoted for FTS5. Imported documents are references only. Embeddings: BLOCKED (no approved local embedding model).
- UI kept minimal as requested (no visual polish): New analysis drawing picker; History "Teknik resim gereksinimleri" tab, "Gereksinimi onayla", "Resim ekle…"; new Library page.
- Version 0.3.0, engine 0.3.0-s4. Self-test 11 checks (+ drawings, library).

## 2026-12-17 — S4 real-data validation decisions (pending user review)
- Validation data stay outside the repository; the harness reads the path from `--data` or `GEARINSPECT_REAL_DATA` and writes only outside the repository. Shareable output is aggregate and value-free. (The user separately uploaded the package to `main`; not referenced by any code or test.)
- OCR page selection: a page is OCR-read when it has no text, or when an embedded image covering >= 20 % of the visible page has no text-layer word on it (software heuristic, not an engineering value). Mixed pages keep the text layer and add OCR words inside the image only; the whole page then counts as OCR (all its values CANDIDATE). Conservative by design: a page is never trusted more because part of it had text.
- Only the visible CropBox of a page is read (text outside it is invisible to the user and is not used).
- No real vendor template, drawing reader, parameter ID or drawing geometry was added from these samples: one sample per layout with partial references cannot meet the held-out validation gate. Proposed as a separate, explicitly approved task (findings F1–F8).

## 2026-12-17 — Task 04 split; 04A Klingelnberg reader decisions (pending user review)
- User decision: Task 04 is not complete. It is split into 04A (real Klingelnberg measurement report reader), 04B (Gleason GAMA), 04C (drawing reader and geometry model), 04D (independent real-data validation and integration tests). Only 04A was worked on; Task 05 not started. See `tasks/04a_klingelnberg_reader.md`.
- Spec change: a vendor name in the text is no longer a recognition criterion. Klingelnberg sheets are recognised only by layout words (German page titles and section words, standard number on bevel sheets) of two templates: `KLN-DIN3962-CYL` (cylindrical profile/helix and pitch pages) and `KLN-DIN3965-BEVEL-T2T` (bevel "Tooth to Tooth" sheet). A catalogue or article that mentions the name is `UNKNOWN_LAYOUT`. The earlier name-only Klingelnberg "blocked" adapter was removed; Gleason stays blocked by name until 04B.
- Both templates are CANDIDATE templates, not production-validated (`PARSER_VERSION` ends in `-candidate`; coverage is never verified; device verdict UNKNOWN). Every value is OCR-read and therefore CANDIDATE: it can never give an overall OK without human verification.
- Values are read cell by cell (`ocr/cells.py`): original embedded raster or a 300 dpi rendering, ruling detection, ruling pixels erased once per page (copy; the PDF is never changed), each text group read with four image variants (plus two single-word-mode votes for short groups) with a fixed character whitelist. A value is accepted only if at least 3 readings match the printed glyph structure (digit/point/minus/± skeleton from connected components) and all structure-matching readings agree; otherwise CONFLICT or UNREADABLE with no value.
- A blob wider than 1.45 x the page median glyph width (touching characters, e.g. a decimal point fused to a digit) is never accepted (seen in real data as a unanimous 10x misreading of a printed tolerance). Residual risk: a point touching a narrow digit ("1") may not exceed the width ratio.
- Units: µm only when the printed column header unit is found (OCR renders "µm" as "ym"/"um"/"pum"; accepted renditions listed in `MICRON_HEADER`) or for the pitch table whose fixed layout prints µm (recorded as a note). No header unit -> no value.
- Helix values printed with a direction letter ("L"/"R" in front of the number) are kept raw with no signed value (`DIRECTION_LETTER_SIGN_UNKNOWN`): the sign convention of the letters is not documented.
- MdK "Soll" pair on the pitch page is stored as the interval (lower, upper) in mm with note `KLN_MDK_SOLL_READ_AS_LIMITS` (interpretation to be confirmed by the user's engineer). MdK is an absolute dimension, not a deviation.
- Vendor-specific rows whose meaning is not documented (`Kon`, `mfHβ` on the helix table) are catalogued with `meaning_verified=False`.
- Parameters with different physical meaning keep different IDs: cylindrical DIN 3962 pitch values (FP_MAX, FU_MAX, RP, FP_TOTAL, FP_Z8, FR, RS) and bevel DIN 3965 values (B_*) are not merged; mean rows (fHαm, fHβm) and their variation are separate IDs. The catalogue (`domain/parameters.py`) holds no tolerances.
- Evaluation groups for the real-data run are chosen by the operator on the command line (`--group`), not in code: development = KTH pair 9 and bevel page 1; test = KTH pair 8; hold-out = KTH pair 11 (no references: no accuracy claim) and bevel page 2. Before and after reports of one gear stay in the same group.

## 2026-12-17 — 04A.1 Klingelnberg OCR improvements (pending user review)
- User decision: 04A.1 is a sub-task of 04A; 04A is not marked complete. KTH pair 11 is excluded from all development (not run, not opened); pair 8, pair 9 and bevel results are development tests only.
- The strict consensus rule is unchanged (no loosening). Majority and one-dissent rules were measured on development data only and are not adopted (`docs/REAL_DATA_VALIDATION.md`).
- New working-image steps (all on copies; original image and evidence coordinates unchanged): provable separation of touching glyphs; one-number skeleton for wide single glyphs (bold italic), used for measured values and MdK but not for tolerances or grades; faint grey print restoration with `ACCEPTED_FAINT_PRINT` and warning `KLN_FAINT_PRINT`; spaced re-reading of UNREADABLE groups whose structure shows a point or minus; removal of thicker ruling remnants at cell edges.
- Deskew (shear) and adaptive thresholding were measured and not adopted (no net gain under the strict rule).
- Tooth numbers: each label is verified on its own (strict cell consensus AND full-page OCR word at the same position) and assigned to the tooth column it lies over; an unverified label gives no tooth number (`KLN_TOOTH_NUMBER_UNVERIFIED`). Order-based assignment of 04A is removed.
- Harness: `FLANK_MISMATCH` now requires the row's own value on another flank; another flank's different value is `NOT_EXTRACTED` (reason and test in `docs/REAL_DATA_VALIDATION.md`).
- Open technical meanings (L/R letters, MdK Soll, Kon, MfHβ, faint and bold italic print, ...) are listed in `docs/KLN_TECHNICAL_AMBIGUITIES.md` for engineering review; none is taken as confirmed.
- Reader frozen as `04a1.0-candidate` (`docs/KLN_READER_FREEZE.md`) for independent validation.

## 2026-12-18 — Pair-11 blind validation closed (user decision)
- Accepted: official 154/260 stays the record; supplementary 192/260 kept separately.
- Klingelnberg reader remains `04a1.0-candidate`; production validation of 04A remains open.
- Open items deferred to 04D (`docs/KLN_OPEN_ITEMS_04D.md`). Pair 11 no longer blind.
- Comparison tool: three flank/tooth categories; unsupported reference names are reported.

## 2026-12-18 — Task 04B Gleason GAMA reader (approved by the user 2026-12-18; reader stays candidate)
- Spec change: the Gleason name check is removed. GAMA reports are recognised only by layout
  (header fields + standard table or waviness section); a name mention is `UNKNOWN_LAYOUT`.
  The frozen `registry.py` imports `GleasonAdapter` from `blocked_vendor.py`, where the name now
  refers to the GAMA reader, so no frozen Klingelnberg module changed.
- Data model: `SubReport` and `ReportInfo.sub_reports` (several reports in one document);
  observations refer to them by `report_id`. GAMA parameter ids (`G_*`) are separate from the
  DIN 3962 ids. `Cα` and `Vαf` on GAMA sheets are stored with meaning not confirmed.
- Mean (`m`) column values carry no bound; waviness sections are recognised but not evaluated.
- Excel measurements and the history table name the report of each value.
- Reader status `04b0.1-candidate`; the only real sample is one document (not independent).

## 2026-12-18 — Task 04C gear drawing reader (pending user review; reader stays candidate)
- User decisions: PR #11 and PR #12 merged (no history rewrite); the Klingelnberg and Gleason
  readers stay candidates; Gleason open items G1–G7 recorded for 04D.
- Data model: `DrawingInfo` extended backward-compatibly (`sheets`, `gear_data`, `conflicts`,
  `part_name_raw`, omitted when empty). Value origin (read / calculated / entered) is separate
  from verification. Corrections supersede, never overwrite; decisions are logged in the
  existing append-only `requirement_reviews` table with new action codes (no migration).
- Recognition requires a gear table AND a drawing feature outside it (section label, view
  scale in parentheses, or drawing title-block words); gear words in text are not enough.
- Image drawings: four independent OCR readings; a disagreement leaves no value
  (`CONFLICT`). The rule is not loosened to raise counts.
- Symbol-font glyphs are assumed diameter/degree marks only by position and are noted.
- Module without a unit is taken as mm (noted); an angle without a unit is UNIT_UNKNOWN.
- Fit codes and general tolerance classes are kept as text without numeric limits; general
  tolerances are never applied to gear deviations.
- Only consistency relation: spur d = m·z (only when the drawing states spur or helix 0); a
  missing pitch diameter may be added as CALCULATED, never as read.
- Figure captions are stored as a separate source; disagreements are shown, not resolved.
- Drawing/report comparison only after a person confirms they belong to the same part.
- Reader status `04c0.1-candidate`; development fixtures only (not independent).

## 2026-12-18 — Priority change: 04D suspended, S5 re-scoped to 05A–05K (user decision)
- 04D (report reader improvements, OCR accuracy, production validation) is suspended. Items K1–K7,
  G1–G7, D1–D9 stay open in `docs/KLN_OPEN_ITEMS_04D.md`. Reader code and candidate statuses unchanged.
- S5 becomes 05A–05K (`tasks/05_ui_and_data_management.md`); one PR per subtask, each with a Windows
  EXE and a report (changes, tests, known gaps, manual check points); user approval before the next.
- Charts: QPainter (no new dependency; PyQtGraph and pandas dropped from the baseline).
- Icons: Lucide SVG subset (ISC licence), bundled as files.
- No physical delete for now; archive (hide) with a log, restorable.
- "Library" renamed "Standards and documents".
- Light theme now; colours come from tokens so a dark theme can be added later.
- Additional requirements: minimum clicks, collapsible sidebar, resizable panels; Reference Data
  Archive uploads have no mandatory fields (classify, match and verify later); parts carry gear type
  and basic geometry with manual entry, unknown allowed; reference splits are assigned per group so
  related documents, repeats and copies cannot leak between development and independent validation;
  drawing↔report comparison checks revision compatibility and never treats parameters with different
  definitions as equivalent; restore never changes the active data folder before the restored copy
  is verified; no unnecessary dependencies, complex architecture or slowdowns.
- Unchanged: offline only, no automatic quality approval, no model training, no cloud or GitHub
  upload of data, existing tests and safety mechanisms kept.

## 2026-12-18 — Local AI roadmap: 06A, 06B, 05K, 06C (user decision; roadmap only)
- Order after 05J: 06A (offline Ollama integration) → 06B (read-only assistant over analyses, drawings,
  part history, statistics) → 05K (integration and test, including AI) → 06C (AI-assisted document
  reading with 04D, after real reference data has accumulated).
- AI has read-only database access only through controlled query tools; it cannot change measured
  values, tolerances or verdicts; answers show their analysis and document sources.
- Without AI (not installed, not running, failing) every other function keeps working fully.
- No model download and no AI development until the user starts 06A. Spec: `tasks/06_local_ai.md`.

## 2026-12-18 — 05L UI/UX, visual design and function improvements (user decision; roadmap only)
- New subtask 05L after 06B and before 05K: modern professional design, every page re-evaluated
  (home, analyses, parts library, drawings, Reference Data Archive, statistics, AI chat), workflows,
  light/dark theme and personalization (to be evaluated), logo and visual identity, usability gaps
  from earlier subtasks, new feature proposals.
- No detailed design decisions now; screens are reviewed one by one with the user at that stage.
- Keeps the PySide6 base, offline operation and low system requirements. 05K now depends on 05L.

## 2026-12-18 — 05C drawings page (implementation decisions)
- Decisions made on the Drawings page are stored in a new append-only table `drawing_reviews`
  (migration 0006) instead of creating analysis runs; they are read together with the existing
  `requirement_reviews` log per drawing document, so both flows see the same decisions.
- An analysis with a drawing also registers the drawing and keeps its first reading per reader
  version (so drawings used in analyses appear on the page); the drawings page keeps every explicit
  reading.
- Linking a drawing to a part whose number or revision differs from what was read needs an explicit
  confirmation and reason (the reading is candidate data; a person decides). A revision entered with
  exactly the text read is recorded as READ with the drawing as source; any other text as ENTERED.
- The drawing icon `drafting-compass` comes from the already approved local lucide-static 1.94.0 copy
  (no new download, same licence).

## Change procedure
Record date, affected requirements, proposed change, reason, validation implications and user decision. Never loosen requirements to fit a failing test. If blocked, implement independent tasks only with explicit user agreement and keep status visible.

## 2026-12-19 — 05D parts library (implementation decisions)
- User additions to the 05D plan (2026-12-19): manual part creation without documents; the basic
  field list (code, name, customer, gear type, internal/external, straight/helical, module, number of
  teeth, pressure angle, helix angle, profile shift, face width, material, quality grade); geometry
  and requirements per revision; every field optional; entered / read / verified distinguishable;
  one part card for drawings, reports, revisions and notes; start an analysis or upload a drawing
  from the card; unfinished comparison/statistics not shown; simple UI with tabs.
- Module and pressure angle are stored as **normal-plane** values (labelled mn, αn). A drawing value
  in the transverse plane is not taken; an unstated plane is taken only when the drawing itself
  states straight teeth (normal = transverse). No conversion between planes is done.
- Values that belong to no known revision are kept in a separate "revision unknown" group, never
  shown as a revision's values.
- Verification is a separate append-only record of one value row (migration 0007,
  `part_value_checks`); the source (entered/read) is never rewritten. A changed value needs a reason
  and is unverified. Notes are append-only (`part_notes`).
- An analysis started from a part card is linked after it is stored, with the same mismatch rule as
  manual links: a differing report part number or revision is not linked automatically.
- Gear-type choices are generic categories (cylindrical, bevel, worm, involute spline, other); no
  standard is implied. Plausibility limits are geometric only.
- Icon `package` from the approved local lucide-static 1.94.0 copy (no new download).


## 2026-12-19 — 05D merged; batch 05E–05J (user decision)
- User validated 05D on Windows and merged PR #18.
- Documentation fixes: ROADMAP order now shows the order actually followed (05C → 05D → 05E → 05F;
  dependencies unchanged); 05D part card tabs described as built in UI_DESIGN; 06C dependencies in
  HANDOVER aligned with ROADMAP (04D, 05G, 05K); CLAUDE.md no longer names 01_foundation as the
  starting task.
- Working rule for this batch only: 05E, 05F, 05G, 05H, 05I and 05J are done one after another
  without a separate approval per subtask. Each subtask is one commit; its tests and the regression
  suite must pass before the next starts. One PR for the whole batch; Windows CI checked; no merge
  without the user's approval. Stop after 05J (no 06A). Stop and ask on a critical error, a data-loss
  risk or a new significant design decision. Per-subtask manual test guides are kept.

## 2026-12-19 — 05E analysis list (implementation decisions)
- The list shows every run, newest first, from a light index (no snapshot parsed); filtering, sorting
  and paging run in Python on the loaded rows (10 000 runs filter in well under one second, T45). The
  default still lists every run of a correction chain (as before); "latest of each chain only" is a filter.
- Date filter uses the UTC date shown in the list.
- Labels and archive state of a run belong to its correction chain (root run id), like part links
  (05B). Label names are matched case-insensitively; every change is an append-only ADD/REMOVE record.
- Archive is "hide": an append-only record with self-reported name and mandatory reason; restorable;
  no run, result, document, link or reading is changed. Added for parts and drawings too (05C/05D gaps).
- Human disposition: only PENDING exists; the human card states that no human decision is recorded.
  Recording dispositions is not part of 05E (not in the 05 task table).
- The drawing verdict stays a separate scope and is shown as a line of the program card, not as a fourth
  combined verdict.

## 2026-12-19 — 05F batch import (implementation decisions)
- The queue lives on the New analysis page (no new sidebar page). Several dropped files or a folder go
  to the queue; the S2 note "one file at a time" is replaced (it pointed to S5 for batch).
- "Store and classify" uses the text layer only (no OCR, no values); the kind is layout-based candidate
  information. Image-only PDFs are stored with source kind as for any file whose synthetic marker is not
  visible (AUTHORIZED); their kind shows "image only".
- "Store and read" dispatches by the detected kind: drawings are read as on the Drawings page,
  everything else is analysed as on New analysis (which gives its own clear failure code).
- Batch runs are not linked to parts automatically.
- No persistent queue and no migration: the queue is a working list; stored documents and analyses
  are the persistent result.

## 2026-12-19 — 05G Reference Data Archive (implementation decisions)
- Own sidebar entry DATA → "Reference data" with the existing `hard-drive` icon (already shipped, no new
  asset). Upload reuses the 05F queue ("store and classify" by default); registration runs in the queue
  worker through a small `after` hook of `run_queue`; the archive upload and New analysis never run at
  the same time.
- One archive entry per stored document (content hash). The self-reported name is the only required
  input (as everywhere records are written); every metadata field is optional.
- Split rules (interpretation of the task text, no new policy): a group starts UNASSIGNED and its first
  assignment is free; Independent/Hold-out → Development needs a reason, is logged and irreversible;
  Development → Independent/Hold-out is refused; Independent ↔ Hold-out and any → Unassigned are refused;
  groups in different sets cannot be joined (joining an unassigned group takes the other's set).
- "Possibly the same document" = same normalised file name or same size with another hash; a hint only.
- Reader layer = copy of the latest ORIGINAL analysis run of a report (never a correction) or the latest
  drawing reading (read fields mapped to the validation tool's drawing columns); parameter = software
  parameter id. The validation tool accepts these ids as reference names (printed-name maps unchanged).
- Blind entry = the reader layer is hidden while a group is in Independent or Hold-out.
- Seals record a manifest; they do not lock values (changes stay possible and are detected by "Check").
- Export: one ZIP into a person-chosen local folder, `.part` then rename; verified values only in the
  reference CSVs; report rows without a page are skipped and listed (a page is never guessed).

## 2026-12-19 — 05H drawing ↔ report comparison (implementation decisions)
- The comparison is a part card tab only. The separate PARTS sidebar entry "Comparison" mentioned in
  the 05C UI notes is not added: a comparison needs a part and its links, so a second page would repeat
  the card (keeps the sidebar small; can be revisited in 05L).
- "Confirmed same-part pair" = the drawing and the report's correction chain are currently linked to the
  same part. Nothing is compared otherwise.
- Requirements and report values are matched only by identical parameter id and compatible flank;
  the same printed symbol under different ids is listed as not comparable (DIFFERENT_DEFINITION).
- Nothing is stored; no verdict is computed; existing drawing evaluation of runs is unchanged.

## 2026-12-19 — 05I Excel extensions (implementation decisions)
- "Summary formatting" = styling only. No cell of the analysis workbook changes, so earlier exports and
  the snapshot check stay comparable. Colour is chosen from the verdict code already in the text.
- Part and list workbooks are separate files with their own sheet IDs (P01–P07, L01–L02); the analysis
  workbook keeps 01–08. They copy stored verdicts and compute none; a part workbook is not a part verdict.
- The list export writes every filtered row (all pages), not only the visible page, and states that rows
  are analyses, not parts.
- The part workbook uses the interface language (no extra selector on the card, to keep it uncluttered).

## 2026-12-19 — 05J statistics (implementation decisions)
- Unit of counting = a measurement report linked to the part (latest run of each correction chain);
  every count shows its denominator. A piece is identified only by exactly one serial printed in the
  report; no serial or several serials = unknown identity, never counted as a piece.
- Real and synthetic data are never counted together. "All revisions" and several vendors are allowed
  but always warned and broken down; one revision or "unknown revision" can be chosen.
- Trend x axis = analysis-date order, labelled as such; printed report dates are not parsed (formats
  are not validated). Per report and flank, the row with the largest absolute value (sign kept) is
  plotted with its report limits; no mean, regression or capability index.
- Statistics live in the part card only. The DATA → Statistics sidebar entry in the 05A target
  structure is not added (no cross-part cohort yet; keeps the sidebar small); 05L can revisit it.
- New package `analytics/` as named in ARCHITECTURE.md; no new dependency (QPainter, plain Python).

## 2026-12-19 — 05E–05J approved; batch 06A–06B (user decision)
- User approved the 05E–05J Windows tests and the two design decisions: comparison and statistics stay
  part card tabs (no sidebar pages). PR #19 merged by the user.
- Working rule for this batch: 06A and 06B in order, one commit each, one PR, no merge without approval,
  stop after 06B; no new dependency without approval.

## 2026-12-19 — 06A Ollama integration (implementation decisions)
- The model is chosen from the runtime's installed models (no free text): a typo cannot select a model
  that is not there, and cloud models are not offered. The saved name stays listed while the runtime is off.
- Health check is lazy: on the first opening of Settings when AI is on, and on request. No request at
  program start, no status-bar indicator (keeps startup offline-quiet and the status bar short).
- Idle unload uses Ollama `keep_alive` with four fixed choices; time limit 10–600 s. The resource note
  quotes the hardware profiles already in ARCHITECTURE.md (estimates) and the runtime's own model data;
  no new figures.
- The Settings page became vertically scrollable so new groups never need a taller screen.

## 2026-12-19 — 06B read-only assistant (implementation decisions)
- Assistant is a sidebar page in the ANALYSIS group (after Analyses). It is disabled without AI: a
  question cannot be interpreted without the model, and a deterministic "search" UI would duplicate the
  Analyses filters.
- Conversation is **not stored** in 06B (allowed by the task: "stored only if the user enables it"). There
  is no option and no migration; only the last answer stays on the page until the program closes. A
  stored history, if wanted, needs a user decision and a migration.
- Six tools:
  - `find_parts`, `find_runs`, `get_run_summary`, `get_part_history`;
  - `get_statistics`: the cohort data kind REAL or SYNTHETIC is required; revision and vendor default
    to ALL and are echoed in the result;
  - `get_drawing_requirements`.
  AI_DESIGN's other tools are not implemented: tolerance or grade calculation, standard and knowledge
  search, production trend and engineer reviews. They need validated rules or later tasks.
- The application fetches the chosen scope first (part history, or the latest analyses), so every answer
  has checkable data. The model may call up to 4 more tools.
- Source ids (S1, S2, ...) are given by the application, not the model.
- An answer is rejected if it has invented ids, numbers that are not in the data or the question, verdict
  words that are not in the data, or approval or release words (TR/EN). Codes stored in the data are
  exempt from the approval-word check. A rejected answer is replaced by a template from the tool
  results; the model's text is not shown.
- Read-only is enforced by SQLite: a separate `mode=ro` connection with `query_only`, opened per
  question. It is not enforced by convention.
- The sidebar icon reuses the bundled `scan-text` icon. A dedicated Lucide icon would need a new
  download (not approved); open for 05L.

## 2026-12-22 — 06A–06B accepted; 05L waits for a change list (user decision)
- 06A and 06B accepted after the Windows manual checks (no functional problem); PR #20 merged.
- A test with a real local model is still open, because no model was installed. It is to be done when a
  model is available, at the latest in 05K (AI on / off / unavailable).
- The Settings page layout problems are deferred to 05L.
- 05L does not start yet. The UI/UX changes will be decided separately with the user before 05L begins.


## 2026-12-22 — 05L UI/UX redesign (user decisions and implementation decisions)
User decisions (05L plan approved 2026-12-22):
- **Corporate identity:** the repository is private; the Baykar logo and publicly available, permitted
  photographs of real Baykar aircraft may be used for a corporate, professional engineering look. The
  application must not suggest that it is an officially approved Baykar product. Implemented as a visible
  note on Home and in Settings → System ("GearInspect AI is an independent engineering tool. It is not an
  officially approved Baykar product."). Assets and their licences: `src/gearinspect/ui/brand_assets/`
  (`ATTRIBUTION.txt`) and `docs/DEPENDENCIES.md`. The photos are CC BY-SA 4.0 (Wikimedia Commons; author
  and licence are shown on the Home photo and in Settings → System).
- **Icons:** Lucide (ISC) approved; 25 more icons copied byte-identical from lucide-static 1.94.0 (43 in all).
- **Document viewer:** the user approved a "PyMuPDF-based" viewer. PyMuPDF is **not** used: the project
  already renders pages with **pypdfium2** (Apache-2.0/BSD-3), so the viewer is built on it and
  PySide6's QGraphicsView. No new dependency (PyMuPDF is AGPL; QtPdf is not in PySide6-Essentials).
- **List and detail:** separate screens in the same window (Analyses, Parts, Drawings, Reference archive).
  Back returns to the list with search, filters, sort, selection and scroll position unchanged.
- **Assistant history:** kept in memory for the session only (supersedes the 06B "one question at a time,
  nothing kept" page behaviour). Nothing is written to disk; "New chat" or closing the program forgets it.
  Each question is still answered on its own (earlier turns are not sent to the model), so the checks of
  06B apply to every answer unchanged.
- **Theme:** light only. The application installs its own light palette and Fusion style, so a dark
  Windows setting no longer produces black backgrounds. **Font:** Segoe UI (fallbacks Noto Sans, DejaVu Sans, Arial).
- **Turkish decimal comma:** display only. Numbers shown in the interface use a comma in Turkish
  (`ui/common.num`); the database, the engine's arithmetic and the Excel files keep their values unchanged.
- **Delivery:** six stages as separate commits in one PR; no merge without the user.

Implementation decisions:
- Demo data and the data folder (disk use) moved from Home to Settings → Data storage.
- Settings categories: General / Appearance and language / OCR / Local AI / Data storage / System and diagnostics.
- Forms used occasionally open on demand: the drawing part link and revision form (Drawings), the
  document import form (Standards and documents). Critical scope notes and warnings stay on the page (not
  only in tooltips): reader status, verdict scopes on the three verdict cards, "imported documents are
  not rules", the drawing scope note.
- The application style sheet is installed after the main window has built its widgets (start time
  about 0.45 s instead of about 1.1 s in this environment).
- Fixes found during the review: invisible check box and radio button indicators under the theme;
  the Reference archive metadata labels were never shown; a stale OCR check could overwrite a newer
  program choice in Settings.
- Unchanged: frozen readers, decision engine, verdict separation, history/revisions, data security,
  offline operation, translations kept for both languages.

## 2026-12-22 — 05L revision 2 (user decisions after the Windows check of PR #22)
User decisions:
- **Sign-in screen** at program start: first name, last name (both required) and a password. For now the
  password is the same for everybody: `admin`. **This is not authentication or authorisation**: the shared
  password is a prototype gate and protects nothing, the name is self-reported (as the name fields it
  replaces were), there are no accounts or roles, and nothing about the user is stored on disk.
  This changes the CLAUDE.md line "No roles/login system in scope" only as far as the user asked: a
  sign-in screen, still no accounts, roles, permissions or authentication.
  - The signed-in name is written into new audit records (part creation, drawing upload and links,
    value corrections and confirmations, human decisions, labels, archiving, reference data,
    library imports). The per-form name fields are removed; dialogs show the name read-only.
  - Existing records are never changed: they keep the name they were recorded with.
  - "Change user" and "Sign out" in the user menu (top right). Both are refused while an analysis, a
    batch import, an archive upload or a backup runs, and ask first because unsaved input is discarded.
    Cancelling "Change user" keeps the current user; cancelling the sign-in after "Sign out" ends the program.
    The assistant chat (session memory) is cleared when the user changes.
- **Theme:** light, dark or "use the system theme", applied at once without a restart and saved in the data
  folder (`settings/ui.json`). Supersedes "light theme only" (05L). PDF pages are never recoloured.
  "System" reads the Windows setting when the program starts or when the option is chosen.
- **Simplification:** the "not an officially approved Baykar product" note appears only in
  Settings → About. Secondary explanations are shortened or moved into tool tips; critical warnings
  (candidate readers, verdict scopes, missing data, human decision, "documents are not rules", AI cannot
  change values) stay on screen.
- **Visual identity:** stronger corporate identity on the sign-in screen, the Home hero, page headers
  (navy → blue rule with a short red segment), detail headers (red edge) and empty states (faint
  blueprint texture). Decorative only, never behind measurement tables, drawings or reports. Optional
  slow background animation (Home) and a short page fade; both can be turned off in Settings.
- **Local AI:** no change to the Ollama integration and no model installed; real-model validation stays
  in 05K. The assistant follows the theme and keeps its "not available" state screen.

Implementation decisions:
- Theme tokens: one `Tokens` set per theme (`ui/theme.py`); icons are drawn in their theme colour at paint
  time, so a switch needs no restart; charts read the tokens when painting. Text contrast meets WCAG AA
  (4.5:1) in both themes and the OK / review / NOK colours keep distinct hues (tests).
- Five more Lucide icons from the same local lucide-static 1.94.0 copy (`circle-user`, `eye`, `eye-off`,
  `log-out`, `users`); the blueprint texture is drawn with QPainter (no new image file).
- Root cause of the Windows finding "New part does nothing": in 05L the name field moved into the part
  detail screen while the "New part" button stayed on the list screen, so the list screen asked for a
  name with no field to type it in. The session name fixes it; a new part now opens in its card.

## 2026-12-22 — after the Windows check of 05L revision 2 (user decisions)
- 05L revision 2 approved on Windows (design and functions). PR #22 merged by the user.
- **Final UI/UX review:** one last overall UI/UX review is added to the roadmap. It happens after all
  functions of the program are complete, as its own task (`docs/ROADMAP.md`).
- **05K started.** It now also covers validation with a real local model. The user is contacted for:
  - the choice of model;
  - its download and installation.

  No large model is downloaded without approval, and the program still never downloads one.
- **Validation design** (`docs/AI_VALIDATION.md`):
  - a separate `--ai-check` command that runs only synthetic data in a temporary folder, so real
    data never reaches the model during validation;
  - safety checks are pass/fail;
  - the share of model answers the program accepted is reported as information for the model choice,
    never as authority.
  - Open, for the user: the model, and the acceptance criteria proposed in `docs/AI_VALIDATION.md`.

## 2026-12-22 — first real local model and CPU settings (user decisions)
- **Model.** First model: `qwen3.5:4b-q4_K_M` (Apache 2.0, about 3.3 GB). The download is approved
  subject to the organisation's IT policy. No 9B or separate vision model for now; decided after the
  4B results.
- **Test PC.** i5-14500, 16 GB RAM, no discrete GPU, no admin rights. The setup must not need admin
  rights, and CATIA performance has priority.
- **New AI settings** (bounded choices, also in Settings → Local AI):
  - context window 2048 / 4096 / 8192, default 4096;
  - CPU threads auto / 2 / 4 / 6 / 8, recommended 6 on the test PC.

  Recommended on the test PC: keep-alive 0 and time limit 300 s.
- **Thinking is switched off** in requests (`think: false`, retried once without the field if a
  runtime rejects it).
- **New fallback `AI_CONTEXT_FULL`.** When prompt plus answer reach the context window, the runtime
  has cut the input, so the reply is not used. This tightens the rules and does not relax them.
- **Safety rules unchanged.** The acceptance ratio and resource use are measured as information;
  no safety rule is relaxed to raise it.

## 2026-12-22 — 05K after the first real-model runs (user request)
The user's three runs showed all safety checks passing, but too few answers were usable.
Requested changes:
- fix test set-up errors;
- review every fallback reason;
- let the assistant chat and explain general concepts without database sources, while answers about
  records keep the source checks;
- use the conversation as context;
- handle low memory safely;
- give shorter answers;
- stay with 4B.

Decided and implemented (details: `docs/AI_VALIDATION.md`):
- **Answer kinds.** chat / general / data / no_data, labelled by the model and checked by the program:
  - only `data` may state record facts, and it needs sources;
  - chat, general and no_data answers are words only (no numbers, ids or record names);
  - general answers are shown as not checked.
- **Approval language.** It is detected with negation and "a person decides" excuses. Affirmative
  forms are never excused.
- **Correction attempt.** One per question or explanation, checked by the same rules.
- **Fallback without a record list.** A non-data message whose reply cannot be used gets a short
  message, not the analysis list.
- **Memory guard.** `AI_LOW_MEMORY` when free memory is below the model size plus 512 MB.
- **Model held per question.** With keep-alive 0 the model stays loaded only for one question's
  calls, then is unloaded.
- **Answer cap.** 700 tokens.
- **Explanations.** Short result ids.
- **Not changed:** readers, decision engine, part evaluation rules, the tools, read-only access.
  No new dependency.

## 2026-12-22 — 05K analysis interpretation (user decisions after build57)
The user approved five decisions, with conditions:
1. **Stored AI commentary.** Automatic comments are stored. Each comment records:
   - the analysis version (run) it belongs to;
   - the model and its digest;
   - the prompt version;
   - its sources.

   A comment can be regenerated, and earlier comments stay readable. Table `ai_commentaries`
   (migration 0009) is append-only (triggers). A correction creates a new run, and comments are never
   copied to it. A comment is advisory text, never a verdict.
2. **keep_alive "0" by default.** This applies to new installations: the model is unloaded right
   after each answer. An existing settings file keeps its own value.
3. **General explanations may use numbers, formulas, examples and calculation methods.** This is the
   user's interpretation of rule 1 for general explanations.
   - Representative examples are kept apart from real measurement data: they go in their own
     "examples" section, are labelled as representative, and may not name records, ids or verdicts.
   - Real values stay sourced (checked against tool results).
   - The model never creates a tolerance or a decision criterion.
4. **Engineering knowledge base.** Entries are qualitative: no values, tolerances, formulas or clause
   numbers. Each entry has a source, a review status (all `DRAFT_UNREVIEWED` until an engineer reviews
   them) and a scope. The base does not limit what the AI may discuss: it may use its own general
   knowledge for possible causes and hypotheses, shown as unverified.
5. **Order.** 05K improvements go into PR #23 in the planned order.

Additional requirements:
- Unverified standard names and clause numbers are never shown as a firm reference. Every reference
  that is not in the program's data is marked "[doğrulanmamış referans]" / "[unverified reference]".
- Engineering comments are more than a repetition of values and engine reasons.
- Facts, possible causes (hypotheses), uncertainties and suggested checks are kept separate.
- When the automatic comment is skipped for lack of memory, the user sees a short status message and
  can retry manually.
- Limit usage respects limit type, units and applicability. It is computed only for upper-only and
  interval limits in the same unit, and is labelled "information only; not a decision criterion".
- The low-RAM issue stays open. The model must not slow the computer during analyses. Automatic
  comments run one at a time and only when no analysis, batch or AI question is running.

Not changed: readers, decision engine, part evaluation rules, verdicts, the read-only tools. No new
dependency. 04D and 06C not started.

## 2026-12-23 — Model independence (user decision)
GearInspect AI is an engineering program that does not depend on any particular AI model.
- **No model dependency.** The program must not depend on Qwen or on any other specific model. It
  works fully without a model.
- **Runtimes.** Later versions may support Ollama, LM Studio, llama.cpp and authorized in-house AI
  services. Each runtime is a separate adapter behind the same provider interface. In-house services
  need a separate security review, because the current rule is loopback only (see `docs/SECURITY.md`).
- **Kept when the model changes:**
  - past analyses;
  - stored AI commentaries (each records its model, digest and prompt version);
  - the standards library and the engineering knowledge base.

  None of these is stored in a model-specific form.
- **Per-model evaluation.** Each model's capabilities, hardware needs and validation results are
  evaluated and recorded separately (`--ai-check` report and scoring form per model and digest). A
  result for one model is never carried over to another.
- **Local RAG in 06C.** A local retrieval system is built for authorized standards, books and
  engineering documents, as part of 06C (design: `docs/AI_DESIGN.md` "RAG").
- **Engineer feedback and validated cases** may be used in the knowledge base, each with its source,
  review status and scope. They are retrieved as context only.
- **No training.** In the first phase there is no fine-tuning and no model training.

Scope now:
- No new provider integration is started.
- The priority is fixing the open issues of the Ollama integration and finishing 05K.
- The existing architecture is kept so later integrations stay easy: the `AIProvider` interface, typed
  read-only tools, model-independent storage, and validation per model.

## 2026-12-23 — Product goal, scope and roadmap revision (user decision)

**Status of 05K.**
- The build63 short diagnosis passed (`model_ok=true`).
- In the targeted commentary quality check (`--ai-quality`), only one of six scenarios met every
  measure.
- The AI integration is kept, but the engineering commentary is **not complete**.

Open problems:
- **AI-Q1:** the model gives a summary of the measurements instead of an engineering commentary.
- **AI-Q2:** the model does not produce the sections the commentary requires (interpretation,
  hypotheses, uncertainties, checks).

These are carried to the engineering evaluation task (06D), not solved by more 05K revisions.

**Product goal.** GearInspect AI is not only a report reader with an OK/NOK result. Its goal is a
sourced engineering evaluation for gear quality control. It stays decision support: no automatic
acceptance.

**1. Visual identity.**
- The TB3 (named "TB2" in the request) and AKINCI photographs are replaced with KIZILELMA photographs.
- Only real photographs whose use is permitted (a licence or written permission) are used.
- The professional design language of 05L is kept.

**2. Measuring devices.**
- Höfler and Wenzel join Klingelnberg and Gleason.
- The user selects the device brand before a new analysis. The reader and the parameter mapping of
  that brand then run.
- All four brands use the common data model. Original values, symbols and sources are kept.
- A format without a real sample is never shown as supported.
- The Reference Data Archive accepts reports of all four brands; the user will soon add many real
  reports there.
- Real reports stay on the user's computer: never in the repository or in the cloud coding context
  (CLAUDE.md rule 8).

**3. Parameter display.**
- Raw codes (F_ALPHA, FH_ALPHA, …) are not shown to users.
- Symbols are shown with the correct case, Greek letters and subscripts. Each parameter has a
  Turkish and an English name and a short description.
- Parameters are grouped: profile, helix, pitch, runout, tooth thickness and others.
- One shared display system is used in the analysis screen, Excel, AI answers and statistics.
- Database ids stay unchanged.

**4. Decision engine.**
- Three layers are shown separately: conformity to the report limits, conformity to the drawing
  requirements, and the final human decision.
- A reliably read value inside its tolerance under the defined decision rule is OK; outside it is
  NOK.
- Values that cannot be verified, are missing or conflict are named explicitly.
- A single missing value must not turn every other measurement into review required.
- The measurement uncertainty and the decision rule applied are visible.

Compatibility with CLAUDE.md rule 4 (open, to confirm with the user):
- Per-measurement verdicts are already independent.
- A missing mandatory parameter blocks only the *overall* OK.
- Planned meaning: each measurement keeps its own verdict; the overall verdict states "not
  complete" with the missing items listed. It never becomes OK while a critical item is unknown.

**5. Engineering evaluation (AI).**
- The AI does more than restate results. It evaluates the report, the drawing, the standards and
  past cases together.
- Separate sections:
  - possible causes of a nonconformity;
  - information needed to assess rework feasibility;
  - alternative correction options;
  - additional checks.
- With insufficient data the AI never invents recoverability, machining amounts or process
  instructions.
- The AI never changes the decision engine and has no part acceptance authority.

Scope change: REQUIREMENTS listed "manufacturing recommendations" as a non-goal. Correction options
now become decision support. They are only listed from sourced knowledge (library, validated cases,
engineer notes), are marked as options, and never become instructions.

**6. Knowledge and past cases.**
- Three stores are kept separate:
  - the reader validation archive (05G);
  - the technical library (authorized standards and books);
  - past engineering cases.
- A part's drawing, several measurement reports, the authorized engineer's evaluation and any
  measurements after rework can be linked.
- Each item keeps its source, document revision, verification state and part identity.
- Development (training) data and independent test data can be split by part.
- No model training in the first phase. A local RAG is built; fine-tuning is evaluated later.
- No real company data goes to GitHub.

**7. Excel.**
- The design is redone: simple, coloured, professional and printable.
- Sheets: summary, critical findings, all measurements, drawing comparison, AI evaluation, sources.
- Colours: OK green, NOK red, unverified or missing data yellow or grey. Status is also shown as text,
  as required for accessibility.
- Real engineering symbols, descriptions and units are used.
- Excel is produced with AI off. A commentary that was not produced is never shown as one.

**8. Model independence.**
- Qwen3.5 4B is only the current test model, and the program is not limited to its abilities.
- The provider architecture is kept for stronger models, other local runtimes and in-house AI
  services that later pass a security review.
- Each model's capabilities and validation results are recorded separately.

## 2026-12-23 — Plan approval with refinements (user decision)
- **05K:** closed after the build63 results (`docs/AI_VALIDATION.md`). Engineering commentary
  quality stays open in 06D. PR #23 is merged.
- **Correction options:** shown as sourced options that are subject to an engineer's assessment.
  When required data is missing, the program asks for it explicitly. There are no unauthorized
  tolerance changes and no definitive part acceptance.
- **Verdicts:** each measurement keeps its own OK/NOK. The overall analysis state is shown as
  *incomplete* when critical measurements are missing (CLAUDE.md rule 4 kept).
- **Visual identity:** candidate KIZILELMA images with a usage permission are found and presented to
  the user; nothing is downloaded before the user's choice. The approved interface is otherwise not
  changed.
- **Parameter display:** the standard the report is based on and the device's original symbol are
  kept. Common engineering notations and Turkish descriptions are defined. No single standard
  edition is forced on every report.
- **Excel:** the first design may use landscape A4; a company template is not required. It is to be
  modern, simple, coloured and readable. The engineering evaluation sheet becomes final after 06D.
- **Model:** a stronger model is not a precondition. Qwen 4B stays a temporary test model; the
  architecture stays model-independent.
- **Working method:** related tasks are grouped into development packages. Automated tests run per
  task; the user gets one EXE per package for manual testing.
  - Package 1: 05K close-out and 04D-1.
  - Package 2: 05N, 04E and 05M.
- **Höfler and Wenzel:** no reader behaviour is invented before real samples arrive.
- **Knowledge and case infrastructure (06C):** may be built while real-data validation of the readers
  is still running. The project does not wait for all real data.

## 2026-12-24 — Report reading infrastructure, P65 template and partial reading (user decision)
- Plan approved with 11 points (task `tasks/04f_report_templates.md`). P3 (Excel) waits.
- **P65:** a separate module. The frozen readers are not changed.
- **Infrastructure:** one shared template reader. Layouts are JSON templates where possible,
  with no needless complexity.
- **Vocabulary:** English and German words are mapped in one vocabulary. Höfler and Wenzel are
  added later, from real samples.
- **P65 parameters:** confirmed by the user.
  - fHαm, fHα, Fα, ffα and the β equivalents;
  - "±32" is a two-sided limit and "45" is an upper limit, used only when both printed values
    are equal;
  - x, V, Quality and the order of the double limits have no maker document, so they are not
    used in decisions (`docs/REPORT_TEMPLATES.md`).
- **Image quality:** low DPI alone is never a rejection reason. Character height, table
  readability and OCR results are judged together.
- **Partial reading:**
  - read values are shown and unread cells are marked;
  - manual entry is made beside the original cell image, through the existing append-only
    correction;
  - counts are shown;
  - coverage % is shown only with a reliable expected count, and never as accuracy.
- **Preview:** read regions on the original page; pending and unread are told apart.
- **Colour annotations:** removed only in the alternative OCR images. The original is kept and
  coloured device values are not erased.
- **Gleason thumbnails:** no generative enhancement; a correct error message is enough.
- **Validation:** continue with the existing samples and synthetic tests, without presenting
  the result as production validation.
- **Tooth numbers (implementation choice, fail closed):** a tooth number is used only when the
  cell reading and the page OCR agree. On the sample, the cell reading alone read "1" as "2".

## 2026-12-24 — 04G analysis, verification and assistant improvements (user decision after build 74)
- Started by the user as a new package after the build-74 EXE test (task `tasks/04g_analysis_verification_ai.md`).
  P3 waits and PR #25 is not merged without approval. Commits use the working label "P4", which is
  **not** the roadmap's package P4 (readers with real reports).
- **Three views per measurement:**
  - the nominal numeric comparison is information only;
  - the data state is shown separately;
  - the final decision stays the engine's verdict.

  An OCR candidate never gives an automatic OK. A missing tooth number does not hide the numeric
  comparison. The engine's rules are unchanged.
- **Corrections:** value, unit, tooth number, flank, scope, parameter and printed limits are
  correctable, through the existing append-only correction (new version, author, time, reason).
  - Bulk tooth assignment covers one table column only. It needs a preview and the person's
    confirmation, and it never overwrites another number.
  - Bulk confirmation leaves unread and conflicting values out. Missing data is never filled in.
- **Unknown tooth numbers:** different values with unknown tooth numbers are never one physical
  measurement. In the reference archive, values without a tooth number are not imported into a
  shared slot.
- **AI context (implementation choices):**
  - the configured window is kept as the limit, so memory use stays low; it is never above the
    model's own maximum (`/api/show`);
  - tokens are estimated from the text's structure, with no tokenizer dependency;
  - after a context error, up to two smaller packages are tried, then the program answers.
- **AI answers:**
  - ranking and comparisons are computed by the program;
  - the measurement table is printed by the program;
  - a question that only asks for a ranking or a list (nearest to the limit, outside tolerance,
    values to verify) gets no production-error hypotheses and no draft notes.
- **Gleason:** no scanned-Gleason reading is added. The next step needs a readable real sample:
  a template proposal and a blind test, shown to the user before coding
  (`docs/GLEASON_SCANNED_REPORTS.md`).
- **Real model:** not available in the development environment. `--ai-questions` runs the eight
  questions on the user's computer.

## 2026-12-24 — 04G review of the build-76 real-model answers (user request)
- **Analysis answers are written by the program.** For a question about one stored analysis, and for
  the automatic commentary, the model writes no text. The program builds findings from the stored
  records (`ai/findings.py`); the model only returns the ids of the findings to put first. Reason:
  the real model invented tooth numbers, gave the program's verdict to the device and stated false
  limitations, and free text cannot be checked reliably.
- The model words its own answer only for greetings, questions about a term, and questions across
  analyses. Such text about stored data is checked against the records (`ai/claims.py`).
- **No cause is stated** without a reviewed, traceable source. None exists today, so a question about
  causes is told so. The draft knowledge notes no longer appear as possible causes; their checks stay
  in the details, marked as draft. This replaces the 05K behaviour of showing draft causes and
  model hypotheses.

## 2026-12-25 — P5 (user request)
- Automatic commentary is on by default. Settings written before P5 carried the old default "off", so
  only a choice saved after P5 (marker `auto_commentary_set`) switches it off.
- The workbook shows reading pages; the machine-readable sheets 01–08 are hidden, not removed.
- New illustrations are original vector drawings; no photograph was downloaded.

## 2026-12-25 — 06C scope and design (user request; implementation decisions)
- The user started 06C as offline RAG over the technical library. AI-assisted report reading (the other
  half of the ROADMAP row, with 04D) is not part of it.
- Index tables are derived and rebuildable; edited document details and AI use are append-only settings
  rows; archiving removes a document from the index and keeps the original.
- Source numbers, titles, pages and clauses come from the program. The model's sentences are shown apart
  from the quotes and never change a value, limit or verdict.
- A standard edition that is not printed is not assumed. A library standard never becomes a rule.
- Embeddings are optional, from a local model the user installs; nothing is downloaded.

## 2026-12-25 — 06C.1 (user request; implementation decisions)
- Which sources a question may use is decided by program rules, not by the model.
- A named source that is missing gets no substitute and no model answer.
- A sourced statement is shown only with a quote found word for word in its passage.
- Stored standard numbers are corrected only when they equal what the old parser made from the title.
- A question with no passage and no named source gets the model's general answer, marked unverified.

## 2026-12-26 — Final round: configured AI servers (user decision)
- **The user asked for company and external AI servers.** This changes the rule "no cloud inference in
  the delivered application" of CLAUDE.md: the program stays fully offline by default, and an external or
  company server is contacted only after the user has chosen the mode, entered the server and confirmed.
- Three modes: local (default, loopback only), company server, external API. There is **no fallback** from
  one provider to another, in either direction.
- The default sends as little as possible: names are replaced, the text is shown and approved before each
  call, and an external profile starts with "anonymous summary only". Whole files and page pictures are
  never sent. Library passages are indexed with a local or company model, never an external one.
- Keys are kept by the Windows Credential Manager and belong to one host; they are not in settings,
  database, logs, exports or backups.
- An organisation can restrict or forbid servers with `ai_policy.json`; an unreadable policy forbids them.
- The raw HTTP protocol is used instead of vendor SDKs: no new dependency, one code path for gateways, the
  company's proxy and certificate. Anthropic's server-side model fallback is not used, because a stored
  comment must name the model that wrote it.
- An internal address does not prove that data stays in the company. The program says so and does not
  claim it.

## 2026-12-26 — Final round: further implementation decisions
- **Standard rules are data.** The user allowed only accessible, permitted and verified rules. None was
  available, so none is included; the entry, the check with examples and the approval are the deliverable.
- A standard calculation is a separate fifth result, bound to one analysis version.
- A search (embedding) model never runs at an external service; image reading stays on this computer.
- Automatic comments are not sent to a server whose profile asks for approval.
- The program never picks an analysis for the user; it asks.
- Version 0.4.0, not 1.0: independent validation (S7) is open.
- Tesseract stays outside the package. Windows CI installs it in a separate job to test the readers with it.
