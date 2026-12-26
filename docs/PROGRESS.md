# Development progress

Status: S1, S2 and S3 **COMPLETE** (user-validated on Windows; S3: 12/12 checks on 2026-12-17). Windows packaging (EXE + CI) user-validated. S4 (`tasks/04_drawings_standards_grades.md`) implemented to its synthetic gate; awaiting user tests. Real vendor PDFs (Klingelnberg, Gleason), real drawings and real standard rules are NOT supported: no authorized samples or licensed, validated sources yet. No standards or AI weights are bundled; OCR (Tesseract) is optional and external.

Active task: batch 05E–05J (analysis list, batch import, Reference Data Archive, comparison, Excel, statistics) implemented on `claude/optimistic-meitner-a0r9nm` and delivered as one PR for the user's Windows test; 05A–05D user-validated and merged (PR #15–#18). 04D suspended (2026-12-18). Next: 06A, only when the user starts it (`docs/ROADMAP.md`).

After every task, append:
- Date and stage; implemented files and features.
- Environment, dependencies and versions; license changes.
- Exact commands executed and observed output/pass/fail counts.
- Manual run instructions (Windows), screenshots only if useful.
- Known limitations, missing evidence, blocked items and risk.
- Exit gate PASS/BLOCKED per sub-gate; next task only after user requests it.
- Decisions or spec changes and their approval.

---

## 2026-12-16 — S1 Foundation (`tasks/01_foundation.md`)

### Implemented
- `pyproject.toml` (Python 3.12 only, `src` layout, `python -m gearinspect` and `gearinspect` entry points), `.gitignore` (runtime data, DB, PDFs, exports, logs, weights, secrets).
- `src/gearinspect/domain/` (pure; imports no Qt/DB/AI/network):
  - `enums.py` stable machine enums (verdicts, value kinds, scope, flank, verification, reason codes).
  - `quantities.py` Decimal-from-string parsing with an explicit decimal separator, Unicode minus, rejection of NaN/∞/exponent/thousands separators/floats; exact unit normalization (mm canonical, µm/μm/um, degrees), no unit inference, no silent rounding.
  - `models.py` immutable records: Document, Evidence (0-based page, bbox in PDF points), Bound (null = unknown, never zero), Observation, DecisionPolicy (nominal-only; example interval guard-band, explicitly not ISO 14253-1), CoverageSpec, EvaluationResult (nominal vs policy verdict, margin and signed value separate), ScopedVerdict, AnalysisRun (device/program/human kept separate; human PENDING).
  - `validation.py`, `evaluation.py`, `aggregation.py`, `engine.py` deterministic report-limit evaluation and scoped aggregation; `serialization.py` lossless JSON snapshots.
- `src/gearinspect/persistence/`: SQLAlchemy Core schema, Alembic migration `0001_initial` (documents, analysis_runs, analysis_results; append-only via triggers; foreign keys ON per connection), append-only repository.
- `src/gearinspect/app/`: data-directory config (explicit > `GEARINSPECT_DATA_DIR` > `%LOCALAPPDATA%\GearInspectAI\GearInspectAI_Data`), services, clearly labelled SYNTHETIC demo dataset, CLI bootstrap (`--lang`, `--data-dir`, `--smoke-test`, `--version`).
- `src/gearinspect/localization/`: `tr.json`, `en.json` (96 keys each), `Translator`; default Turkish.
- `src/gearinspect/ui/main_window.py`: Qt Widgets shell with Home / New analysis / History / Settings; language switch without losing state; PDF/drawing/start actions visibly disabled with S2/S4 tooltips; history shows runs and per-row results with SYNTHETIC marking; offline indicator from configuration.
- Docs: `docs/DEPENDENCIES.md` (new), README run instructions, DECISION_ENGINE reason codes/notes, DECISIONS S1 entries.

### Environment
Linux x86-64 cloud container, Python 3.12.3, SQLite 3.45.1. With user approval: packages installed from PyPI into `.venv`, and system library `libegl1` installed in the container (needed by Qt on Linux only). Versions and licenses: `docs/DEPENDENCIES.md`.

### Commands and results
```
python3.12 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m pytest                          -> 109 passed in 0.76s
.venv/bin/python -m gearinspect --version           -> gearinspect 0.1.0a1
QT_QPA_PLATFORM=offscreen .venv/bin/python -m gearinspect --smoke-test --data-dir <tmp> --lang en
                                                    -> "smoke test OK", exit 0
```
Per file: test_config 5, test_decision_engine 48, test_domain_purity 2, test_localization 7, test_offline 3, test_persistence 9, test_quantities 31, test_ui_smoke 4.
Mutation sanity check: changing inclusive `>=` to `>` failed T03 and the lower-bound test; removing the append-only triggers failed the immutability test (both reverted).
Issues found and fixed during the task: `DataPaths` rejected a plain string path (now coerced, regression test added); full `PySide6` bundle replaced by `PySide6-Essentials`; SQLite engines disposed in tests/app exit (Windows file locks).

Test-plan coverage in S1: T01, T02, T03, T04, T05, T06, T10, T16, T17, T20, T21, T34, T35 (domain); T30 partial (no socket use during startup, migration, demo and UI smoke; no network libraries in sources); persistence (migration, FK, roundtrip, append-only, re-analysis linkage, hash uniqueness, non-ASCII data path); bilingual (catalog parity, every displayed enum translated, offscreen UI language switch). T33 partial (UI labels only; Excel is S2).

### Limitations and risks
- GUI was rendered only offscreen on Linux; **not tested on Windows**. The user must run the Windows steps in README.
- Numbers in the demo/tests are synthetic fixtures from the docs, not standard tolerances or vendor data.
- Report-limit scope only; no PDF, Excel, drawing, standard rules, grades or AI (by design).
- Coverage verification is an input flag; real template coverage comes with verified adapters (S2+).
- UI language is not persisted between sessions. Demo analysis runs on the UI thread (tiny workload); real jobs need workers (S2).
- Dependency versions are lower-bounded, not pinned (pinning in S7).

### Exit gate
- Core tests pass: **PASS** (109/109, Linux, Python 3.12.3).
- Minimal app launches: **PASS (offscreen Linux)** / **NOT TESTED on target Windows**.
- No outbound runtime: **PASS** for the S1 flow (socket guard test); full network-monitor test is S7.
- Repeatable setup instructions: **PASS** (README; Windows execution pending user check).

Next: user reviews S1 on Windows; `tasks/02_pdf_and_verdict.md` only on explicit request.

**Update 2026-12-16 — S1 COMPLETE.** The user validated S1 on Windows with Python 3.13.17: dependencies installed, all automated tests passed, the application opened, and the basic UI, synthetic analysis, history and offline checks passed (user report; not observed by the agent). Windows sub-gate: **PASS (user-confirmed)**.

---

## 2026-12-16 — S1 maintenance: Python 3.13 support (no new features; S2 not started)

Trigger: on the user's Windows PC (Python 3.13.17) `pip install -e ".[dev]"` failed with `requires a different Python: 3.13.17 not in '<3.13,>=3.12'`.

Changes: `pyproject.toml` `requires-python` widened to `>=3.12,<3.14`, Python classifiers added, dependency minimums raised to releases declaring 3.13 support (PySide6-Essentials 6.8.1, SQLAlchemy 2.0.36, Alembic 1.15). README Windows steps, CLAUDE.md, ARCHITECTURE, DECISIONS and DEPENDENCIES updated. **No application or test code changed.**

Commands and results (Linux container):
```
python3.13 -m venv .venv313 && .venv313/bin/python -m pip install -e ".[dev]"
.venv313/bin/python -m pytest                                   -> 109 passed (Python 3.13.18)
.venv313/bin/python -W error::DeprecationWarning -m pytest -q   -> 109 passed
.venv313/bin/python -m gearinspect --smoke-test (offscreen)     -> smoke test OK
minimum versions venv (3.13.18: PySide6-Essentials 6.8.1, SQLAlchemy 2.0.36, alembic 1.15.0)
                                                                -> 109 passed
.venv/bin/python -m pytest                                      -> 109 passed (Python 3.12.3)
```
PyPI JSON API check: Windows x64 wheels usable by CPython 3.13 exist for every dependency (details in DEPENDENCIES.md).

Gate: Python 3.12/3.13 configuration **PASS** (Linux); Windows 3.13 install and GUI run **NOT TESTED** here, pending user check.

---

## 2026-12-16 — S2 PDF import, evidence and report-limit verdict (`tasks/02_pdf_and_verdict.md`)

Started from main `45247a8` (S1 + Python 3.13) after the user marked S1 complete and asked for S2.

### Implemented
- **Immutable hash-based import** (`app/importer.py`): size limit 100 MB, SHA-256, stored once as `documents/<2 hex>/<sha256>.pdf` (staged file + fsync + atomic rename), never overwritten; a duplicate hash reuses the stored original after re-hashing it and allows a new analysis (T11); a tampered stored original fails closed (`STORED_FILE_MISMATCH`); a new file is removed if its database insert fails. Original file name kept as metadata only.
- **PDF text/layout + rendering** (`parsers/pdf_text.py`): pdfplumber words with positions (Decimal points, top-left origin, page rotation recorded); pypdfium2 page PNG for evidence. Signature check, encrypted PDFs rejected (also when openable without a password), corrupt/empty/>500-page PDFs fail closed with explicit codes (T24). Libraries are imported lazily (not at startup).
- **Vendor probe interface** (`parsers/base.py`, `parsers/registry.py`): every adapter probes; no match -> `UNKNOWN_LAYOUT`, more than one -> `AMBIGUOUS_LAYOUT`, no text layer -> `NO_TEXT_LAYER` (OCR is S3). No value is ever read from an unsupported layout.
- **SYNTHETIC format GI-SYNTH-1** (`synthetic/`): an invented table format with a mandatory banner `GEARINSPECT SYNTHETIC TEST REPORT - NOT REAL DATA`, EN/DE/TR labels and decimal separators, continuation pages, END marker. Zero-dependency deterministic PDF writer and CLI `python -m gearinspect.synthetic out.pdf --scenario nok --language tr` (never overwrites). Scenarios ok/nok/disagreement/missing use the illustrative TEST_PLAN values only. **It is not a vendor layout.**
- **SYNTHETIC adapter** (`parsers/synthetic_adapter.py`, id `synthetic-gi-synth-1`): column assignment by header positions; evidence = page, bbox, raw text, `PDF_TEXT_LAYER`, parser version. Fail-closed mapping: wrong decimal separator / unparseable value -> UNREADABLE; empty limit cell -> limit present but unknown (T06); missing unit -> MISSING_UNIT; unknown unit -> UNIT_CONFLICT; two words in one cell -> ambiguous (T18); unknown tooth/flank -> UNKNOWN scope/flank; duplicate (parameter, tooth, flank) -> all CONFLICT (T12, simulated conflict); missing END marker, page-number gaps, missing header/metadata or unparsed lines -> coverage unverified.
- **Klingelnberg adapter** (`parsers/klingelnberg.py`): detects the vendor name only and always returns `VENDOR_TEMPLATE_NOT_VALIDATED`. No layout guessed. BLOCKED until authorized, labeled samples exist.
- **Pipeline** (`app/pipeline.py`): read -> hash -> text -> detect -> store/reuse -> extract -> evaluate -> save, progress stages and cancellation before every step; saving is one transaction, so a cancel leaves no run (T31). `source_kind` = SYNTHETIC when the banner is present, otherwise AUTHORIZED (user import).
- **Manual verification/correction** (`app/corrections.py`, migration `0002_corrections`): confirm or correct a value (with unit, decimal separator, self-reported name, reason). Creates a NEW run (`parent_run_id`) by re-evaluating all rows; device verdict, coverage, policy, report info are carried over; the source run is unchanged and the `corrections` table is append-only (T23). Limit corrections and dispositions are S5.
- **XLSX export** (`reporting/excel.py`, openpyxl): sheets 01 Summary, 02 Geometry (not available, S4), 03 Measurements, 04 Nonconformities (confirmed NOK, then unresolved rows and missing mandatory parameters), 05 AI (not available, S3; deterministic summary only), 06 Graphs (not available), 07 References (SHA-256, adapter, engine and policy versions, "no standard formula applied"), 08 Human Review (corrections, disposition PENDING, self-reported names). TR/EN labels; device verdict, program verdict and human disposition shown separately; original raw text and exact mm text kept. Formula-like text (`= + - @`, tab/CR/LF, full-width forms, leading spaces) is written as literal text (T29). Floats are refused. Written to a temp file, re-opened and verified against the snapshot (every verdict code + summary), then atomically renamed; no silent overwrite; default names `SYNTHETIC_GearInspect_<time>_<run>_<lang>.xlsx`.
- **UI**: New analysis page with file picker, drag-drop (one PDF at a time), background worker (`QThread`) with stage display and cancel; drawing button disabled with "task S4" label. History page: runs, rows, evidence panel (page image crop with the source region highlighted, raw text, method, verification state), confirm/correct dialogs, Excel export with language choice. Closing the window cancels and waits for the worker.
- Engine: `ENGINE_VERSION = 0.2.0-s2`; validation now distinguishes a missing unit (MISSING_UNIT, insufficient) from an unknown unit (UNIT_CONFLICT, review) when a raw value exists. `AnalysisRun.report_info` added; S1 snapshots still load.
- Localization: 228 keys per language (TR/EN), including every stage/error/sheet code; tests check that every literal key used in the code exists.

### Environment
Linux container; Python 3.12.3 (`.venv`) and 3.13.18 (`.venv313`). New runtime dependencies (user-approved 2026-12-16): pdfplumber, pypdfium2, openpyxl (+ transitive pdfminer.six, Pillow, cryptography, cffi, pycparser, charset-normalizer, et_xmlfile); licenses in DEPENDENCIES.md. Windows x64 wheels for CPython 3.13 checked on PyPI.

### Commands and results
```
.venv/bin/python -m pip install -e ".[dev]"   ;   .venv313/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m pytest -q                                 -> 218 passed (Python 3.12.3)
.venv313/bin/python -m pytest -q                              -> 218 passed (Python 3.13.18)
.venv/bin/python -m pytest -q -W error::DeprecationWarning    -> 218 passed
.venv313/bin/python -m pytest -q -W error::DeprecationWarning -> 218 passed
minimum-versions venv (3.13.18: pdfplumber 0.11.4, pypdfium2 4.30.0, openpyxl 3.1.2, PySide6-Essentials 6.8.1,
  SQLAlchemy 2.0.36, alembic 1.15.1)                          -> 218 passed (openpyxl 3.1.2 emits utcnow
  deprecation warnings on 3.13, so the declared minimum is 3.1.5)
QT_QPA_PLATFORM=offscreen python -m gearinspect --smoke-test  -> smoke test OK
```
New test files: `test_synthetic_pdf.py` (14), `test_synthetic_adapter.py` (24), `test_import_pipeline.py` (20), `test_corrections.py` (11), `test_excel_export.py` (28), `test_ui_s2.py` (7); extended `test_offline.py` (+2), `test_localization.py` (+2), `test_persistence.py` (+1, S1 -> S2 migration keeps runs). One S1 UI assertion changed on purpose: "select PDF" is now enabled (S2 feature); the drawing button stays disabled. Two S1 persistence assertions now expect the new head revision `0002_corrections`.

Test-plan coverage: T06, T11, T12 (simulated duplicate conflict), T14 (EN/DE/TR golden rows + source locations), T16, T18, T23, T24, T29, T31, T33, T34, T35, workbook roundtrip, unknown template fail-closed, T30 socket guard for the S2 flow.

### Limitations and risks
- Only the SYNTHETIC format is readable. Real Klingelnberg PDFs stop with `VENDOR_TEMPLATE_NOT_VALIDATED`; Gleason is S3; scanned PDFs stop with `NO_TEXT_LAYER` (OCR S3). A manual vendor/layout choice is not offered (it could not be validated).
- The synthetic PDF uses the standard Helvetica font: PDFium page images do not draw ğ, ş, ı (e.g. "sağ" appears as "sa" in the image); the text layer and evidence text are correct. Real vendor PDFs embed their own fonts.
- Evidence highlight is drawn for unrotated pages only (rotation is stored; rotated pages show the full image without a box).
- One file per job (batch is S5). Correction covers values only; limits, identity, disposition are S5. Reviewer names are self-reported.
- Excel: numeric cells hold display values (µm/deg) converted from exact Decimals; the exact mm value is also written as text.
- Evidence crop/highlight and drag-drop were checked offscreen on Linux only; Windows GUI behaviour pending user check.

### Exit gate
- Synthetic end-to-end import -> evidence -> verdict -> xlsx: **PASS** (Linux, Python 3.12 and 3.13; automated tests).
- Klingelnberg reader gate: **BLOCKED** — no authorized, legible, labeled Klingelnberg sample PDFs. Needed: original PDFs (OK and NOK, each layout/language in use) with a reference transcription of every value; then an adapter and golden tests can be built.
- Windows GUI run of S2: **NOT TESTED** here, pending user check.
- No outbound runtime: **PASS** for the S2 flow (socket guard test).

Next: user reviews S2 on Windows. Task 03 only on explicit request.

**Update 2026-12-17 — S2 COMPLETE.** The user tested S2 and the Windows package on Windows and reported all checks passed: application start, PDF analysis, source evidence, value correction, Excel export and history (user report; not observed by the agent). Windows GUI sub-gate: **PASS (user-confirmed)**. The Klingelnberg reader gate stays **BLOCKED** (no authorized samples).

---

## 2026-12-16 — Windows packaging (user request before S3; not a roadmap task)

Started from main `c3db31e` (S2 merged) after the user confirmed S2 on Windows. Task 03 not started.

### Implemented
- **Windows program** (`packaging/gearinspect.spec`, `packaging/build.py`, `packaging/launcher.py`):
  - PyInstaller one-folder build `GearInspect.exe`, Python 3.13 x64, windowed, no UPX.
  - Bundles Qt (Widgets only), translations, Alembic migrations, pdfplumber/pdfminer, pypdfium2 (PDFium), openpyxl and the font.
  - Next to the exe: `examples\`, `licenses\`, `BENIOKU.txt`, `README.txt`.
  - `build.py` checks the layout, then runs the built exe with `--self-test` and `--smoke-test` (real window platform). It prints `BUILD OK` / `BUILD FAILED: …`.
- **CI** (`.github/workflows/windows.yml`):
  - Tests on windows-latest with Python 3.12 and 3.13.
  - Then package build and test on 3.13.
  - Artifact `GearInspect-<version>-build<run>-windows-x64` (90 days) for pull requests, pushes to main and manual runs.
  - Test reports are uploaded even on failure; the job summary states success or failure.
- **Self-test** (`app/selftest.py`, `--self-test --report file.json`): 7 checks with the network guard on, using a temporary data folder:
  - resources;
  - database;
  - all 12 examples give their expected verdict;
  - page image;
  - correction creates a new run;
  - TR/EN Excel;
  - GUI with a background job and the evidence image.
- **Data safety across versions** (`persistence/database.py`):
  - Data stays in `%LOCALAPPDATA%`.
  - A backup is written before migrating an existing DB.
  - A DB with an unknown (newer) revision is refused untouched; startup dialog, exit 3.
- **Offline guard** (`app/offline_guard.py`): installed at every start. It blocks non-loopback connections and name lookups.
- **Startup**: log file `<data>\logs\gearinspect.log`; error dialog on startup failure.
- **Version** 0.2.0, single source. It is shown in the window title, the status bar (with build number/commit/date) and Settings. Settings also shows the data, examples and licenses folders.
- **Examples** (`examples/`):
  - 12 SYNTHETIC PDFs: OK / NOK / INSUFFICIENT_DATA / REVIEW_REQUIRED × TR / EN / DE, plus a TR/EN README.
  - The generator option is `--examples DIR`.
  - The file dialog opens on the examples folder.
- **Turkish glyphs**: synthetic PDFs embed a subset of Liberation Sans 2.1.5 (OFL 1.1), made by the stdlib subsetter `synthetic/ttf_subset.py`. ğ Ğ ş Ş İ ı now draw in page images; the text layer is unchanged.
- **Licenses** (`packaging/collect_licenses.py`):
  - Copies the license files of every runtime package, the Python runtime, the PyInstaller bootloader and Liberation Sans.
  - Always ships the Qt LGPL/GPL texts and the relinking notice.
  - Writes `THIRD_PARTY_NOTICES.txt`; the build fails on any unlicensed component.

### Commands and results
Local (Linux):
```
.venv/bin/python -m pytest -q                                   -> 273 passed, 1 skipped (Python 3.12.3; skip = PyInstaller not installed)
.venv313/bin/python -m pytest -q -W error::DeprecationWarning   -> 274 passed (Python 3.13.18)
.venv313/bin/python packaging/build.py --zip                    -> BUILD OK (Linux trial; frozen self-test 7/7 OK)
```
The 218 S1/S2 tests are all still included and pass. New tests:
- `test_examples.py`
- `test_packaging_support.py`
- `test_packaging_files.py`
- Glyph/font tests in `test_synthetic_pdf.py`
- Guard tests in `test_offline.py`

GitHub Actions, PR #4:
- **Run 1**: tests passed. The package step failed in the layout check: `QT_LGPL_NOTICE.txt` was missing, because the Windows PySide6 wheels carry their own license files and the notice was only written as a fallback. Fixed; the test now requires the notice.
- **Run 2** (`6c85615`), all green:
  - Tests on Python 3.12: 273 passed, 1 skipped.
  - Tests on Python 3.13: 273 passed, 1 skipped.
  - Package layout OK (`pdfium.dll`, Qt platforms qwindows/qoffscreen/qminimal/qdirect2d); package size 151.0 MB.
  - Self-test of the built exe: 7/7 OK, frozen=True, Python 3.13.17.
  - Smoke test with the real Windows platform: OK.
  - Artifact `GearInspect-0.2.0-build2-windows-x64`: 71 MB ZIP.
  - Only PyInstaller warnings: optional hidden imports tzdata, pysqlite2, MySQLdb (not used).

### Limitations and risks
- The exe is unsigned, so SmartScreen and antivirus warnings are possible. Signing and an installer are S7.
- Artifacts require a GitHub login and expire after 90 days.
- A PR build shows the PR merge commit in its version text.
- Downgrading to an older program version over a newer database is refused by design.
- Qt's own third-party notice list is referenced by URL, not yet bundled in full (S7 release review).
- The CI window test runs on a Windows Server runner. Behaviour on the user's desktop (DPI, antivirus, folders with spaces or Turkish characters) still needs the user's check.

### Gate
- Windows package build and automated tests in CI: **PASS** (run 2 of PR #4).
- User check of the downloaded package on their Windows PC: **PASS (user-confirmed 2026-12-17)**.

Next: user tests the artifact. Task 03 only on explicit request.


## 2026-12-17 — S3 OCR fallback, vocabulary, local AI (`tasks/03_local_ai_and_vendors.md`)

Started from main `ad50208` (packaging merged) after the user confirmed S2 and packaging on Windows. User decisions: Tesseract 5 with tur/deu/eng data (install approved for development; conditions below); local AI "no download" — no Ollama or model was installed.

User conditions for OCR and how they are met:
| Condition | Implementation / test |
|---|---|
| fully offline | external program on local files, no network code; offline guard; `test_offline.py` |
| text layer first, no needless OCR | OCR only for pages without words; `test_ocr.py::test_text_pdf_never_runs_ocr` |
| program works without Tesseract | `OCR_UNAVAILABLE` for scanned PDFs only; self-test reports, does not fail |
| OCR values never a final OK without a human | CANDIDATE + coverage unverified; per-value confirmation; tests incl. real Tesseract |
| tests for decimal separators, negatives, units, look-alike characters | `test_s3_vendors_dictionary.py`, `test_ocr.py` confusion/unit tests |
| keep raw OCR output, confidence, position | `ocr_pages` (TSV), evidence confidence + bbox in PDF points |
| UI must not freeze | OCR inside the background analysis job; status/AI calls via `ui/tasks.py` |
| bundle Tesseract later, no separate install | discovery of `<install>/ocr/tesseract/`; `build.py --tesseract-dir` |

### Implemented
- **Source launcher** `GearInspect.vbs` (repo root): `.venv\Scripts\pythonw.exe -m gearinspect`, no console, TR/EN message with setup commands if `.venv` or packages are missing.
- **Vendors** (`parsers/blocked_vendor.py`): Gleason detection-only adapter next to Klingelnberg; both raise `VENDOR_TEMPLATE_NOT_VALIDATED`. `SUPPORTED_VENDOR_TEMPLATES = ()`.
- **Vocabulary** (`parsers/dictionary.py`): scoped TR/EN/DE terms for GI-SYNTH-1 (flank, result, header), exact lookup after normalization; the synthetic adapter uses it.
- **Number parsing**: ASCII digits only (fix).
- **OCR** (`ocr/tesseract.py`, `parsers/ocr_fallback.py`, `parsers/pdf_text.py`): discovery, version/language check, per-page rendering (300 dpi, pixel cap), TSV parsing, line grouping, cancel/timeout with process-group kill, no console window on Windows; trust policy; stored-page reuse. Pipeline stage `RUNNING_OCR`.
- **Persistence**: migration `0003_ocr_pages` (append-only).
- **Reconciliation** (`parsers/reconcile.py`): AGREE / CONFLICT / NO_READING / UNRESOLVED; agreement never raises trust.
- **Local AI** (`ai/`): provider interface, Ollama client (loopback only, cloud models refused, no pulls, timeout/cancel, response size cap), settings file (off by default), explanation contract with validation and deterministic TR/EN fallback, vision candidate reading of a value region, evaluation harness `python -m gearinspect.ai.evaluate`.
- **UI (functional, minimal)**: Settings → OCR status (background) and local-AI settings with save/test; History → "Açıklama" (background, dialog) and "Yerel modelle kontrol et" (only with a vision model; display only); OCR rows: confirmation dialog states value/unit/limits covered.
- **Self-test**: 9 checks (+ `ocr`: scanned example must not be OK and has no verified value, or "OCR not available" note; + `explanation`: deterministic explanation of the NOK example).
- **Examples**: `examples/scanned/` 3 SYNTHETIC image-only PDFs (OK_DE, NOK_TR, OK_EN at 200 dpi); expected result REVIEW_REQUIRED.
- **Packaging**: layout check requires migration 0003; optional `--tesseract-dir`.

### Environment
Linux container. Python 3.12.3 (`.venv`), 3.13.18 (`.venv313`, with PyInstaller). Tesseract 5.3.4 + tessdata_fast eng/deu/tur 4.1.0 via apt (user-approved). No new Python dependency. No Ollama, no model.

### Commands and results
```
.venv313/bin/python -m pytest -q -W error::DeprecationWarning   -> 442 passed (Python 3.13.18, real Tesseract tests included)
.venv/bin/python -m pytest -q -W error::DeprecationWarning      -> 441 passed, 1 skipped (Python 3.12.3; skip = PyInstaller not installed)
.venv/bin/python -m gearinspect --self-test --report st.json    -> ok=true, 9/9 (ocr: SYNTHETIC_SCANNED_NOK_TR.pdf=REVIEW_REQUIRED, 0.95 s)
QT_QPA_PLATFORM=offscreen .venv/bin/python -m gearinspect --smoke-test -> smoke test OK
.venv313/bin/python packaging/build.py                          -> BUILD OK (Linux trial; frozen self-test 9/9 OK, OCR via system Tesseract)
```
New tests: `test_s3_vendors_dictionary.py` (67), `test_ocr.py` (28, 3 need a real Tesseract and are skipped without it), `test_reconcile.py` (11), `test_ai.py` (52, fake Ollama on 127.0.0.1), `test_ui_s3.py` (7); additions in `test_packaging_files.py`, `test_packaging_support.py`, `test_localization.py`, `test_offline.py`. All earlier tests still pass; changed expectations: head revision 0003; a no-text PDF without OCR now reports `OCR_UNAVAILABLE` instead of `NO_TEXT_LAYER`.

Test plan coverage: T12 (reconcile, OCR conflicts), T14 (TR/DE/EN separators, signs, units, look-alikes), T15 (AI unavailable → deterministic), T18 (ambiguous/unit-missing rows stay review/insufficient), T24 (Gleason/unknown → unsupported; work in background), T27 (injected text has no effect), T28 (fabricated values/IDs/verdicts rejected), T30 (loopback only, no downloads), T31 (OCR cancel/timeout, nothing stored). Held-out vendor data: not available.

Measured with real Tesseract 5.3.4 on the 3 synthetic scanned examples: all DONE → REVIEW_REQUIRED, values CANDIDATE or CONFLICT, word confidence ≈ 0.93–0.97, ≈ 0.6–1.2 s per page; re-analysis reuses stored OCR (≈ 0 s). Typical confusions observed: `F_ALPHA` → `F ALPHA`, `µm` → `um`, `i.O.` → `İ.O.`; at 400/600 dpi also `Flank` → `Hank`, `7,5` → `1,5` (hence 300 dpi). These are synthetic scans, not representative of real reports.

### Limitations and risks
- No real Klingelnberg/Gleason template: supported vendor list is empty (BLOCKED until authorized samples).
- OCR is validated only on synthetic scans; real scan quality, tables, stamps and handwriting are untested. Rotated scanned pages are not OCR'd.
- Local AI was tested only against a fake server; no Qwen (or other) model was run; accuracy/latency on the user's hardware are unknown (BLOCKED, harness ready).
- Plot cropping and qualitative plot interpretation not implemented (no validated plot regions) — BLOCKED.
- Ollama's own cloud features cannot be disabled from GearInspect; GearInspect refuses cloud models and non-loopback endpoints, but the user's Ollama configuration should also be checked.
- Bundled Tesseract (Windows): DLL license notices still to be collected (S7). VBScript deprecation risk for the source launcher.

### Exit gate
- Offline/local inference with deterministic fallback, loopback only: **PASS** (fake runtime).
- OCR fallback with candidate-only trust, raw output storage, cancel: **PASS** (synthetic + real Tesseract on Linux). Windows Tesseract check: user test pending.
- Actual supported vendor template list: **empty — BLOCKED** (no samples). No real vendor claim made.
- Qwen candidate comparison on labeled examples: **BLOCKED** (no download approved; user hardware).
- Plot cropping/interpretation: **BLOCKED**.

Next: user tests (Windows launcher, Tesseract status, scanned examples, optional Ollama). Task 04 only on explicit request.

---

## 2026-12-17 — S3 closed
User report: all 12 Windows checks of S3 passed; Tesseract 5 with eng/deu/tur installed. The user has no administrator rights, so the system PATH could not be changed; OCR worked after setting a process PATH locally in `GearInspect.vbs`. S3 marked **COMPLETE**. Follow-up implemented below: Tesseract location chooser in Settings (no admin rights or PATH change needed).

## 2026-12-17 — S4 drawings, rule registry, achieved grade, reference library (`tasks/04_drawings_standards_grades.md`)
Branch `claude/hopeful-bohr-6xaig7` from main 33bfbcb. Version 0.3.0, engine 0.3.0-s4. No new dependency (FTS5 from Python's bundled SQLite).

### Implemented
- **Tesseract location (S3 follow-up)**: `ocr/user_settings.py` stores the chosen `tesseract.exe` in `<data>/settings/ocr.json` (atomic write); `OcrProvider` tries it first, then the unchanged automatic discovery; `OcrStatus.configured_unusable` gives the reason when the choice is unusable. Settings page: "tesseract.exe konumunu seç…" / "Otomatik tespite dön". Test: no machine-specific Tesseract path in the sources.
- **Domain** (`domain/models.py`, `domain/drawing_eval.py`, `domain/enums.py`, `domain/evaluation.py`): `Requirement`, `DrawingInfo`, `RuleRef`, `LimitDifference`, `GradeResult`, `GradeSummary`, `DrawingEvaluation`, `RequirementReview`; `AnalysisRun.drawing` and `overall_verdict`; `ReportInfo.drawing_revision_raw`; binding, part/revision match, authority conflict, method/value-kind mismatch, missing requirements, drawing aggregation (see DECISION_ENGINE.md S4 notes). New optional fields are omitted from snapshots when empty, so stored S1–S3 runs load unchanged.
- **Rules** (`rules/`): registry with exact standard + edition resolution, empty validated list, isolated synthetic rule set `GI-SYNTH-RULES-1` (S1–S5, invented), achieved grade per characteristic and scoped limiting grade, geometry check (splines unsupported).
- **Drawing reader** (`synthetic/drawing_format.py`, `synthetic/drawing_generator.py`, `parsers/drawing_synthetic.py`): SYNTHETIC `GI-SYNTH-DRW-1` (TR/EN/DE), title block + requirement table with page/bbox/raw-text evidence for every requirement and title field; unit/cell/OCR problems → CANDIDATE. 10 scenarios.
- **Pipeline/services** (`app/pipeline.py`, `app/drawings.py`, `app/services.py`, `app/corrections.py`): optional drawing with a new analysis (stage `READING_DRAWING`; unreadable drawing → FAILED, nothing saved), `attach_drawing` (new run), `confirm_requirement` (CANDIDATE only, append-only review, new run), corrections re-evaluate the drawing.
- **Persistence**: migration `0004_drawings_library` (see DATABASE.md); separate drawing result rows; run list shows the drawing verdict.
- **Library** (`app/library.py`): authorized import with metadata, page texts (OCR marked), FTS5 search with quoted terms and page citations, LIKE fallback; duplicates refused; imported documents are never rules.
- **UI (minimal, no visual work)**: New analysis drawing picker and result line; History drawing column, "Teknik resim gereksinimleri" tab with summary (verdicts, identity match, differences, missing, grade), requirement evidence on the drawing page, "Gereksinimi onayla", "Resim ekle…"; Library page. All texts TR/EN.
- **Excel**: drawing data in sheets 01/03/04/07/08 only for runs with a drawing; report-only workbooks unchanged (compared cell by cell with 0.2.0: only the engine version differs).
- **Explanation**: deterministic text names the drawing and overall verdict; the AI input gets the drawing verdicts (validation accepts them).
- **Examples**: `examples/drawings/` 7 SYNTHETIC drawing + report pairs with documented expected verdicts; the 12 report and 3 scanned examples are byte-identical.
- **Self-test**: 11 checks (+ drawings, library). Packaging layout check requires migration 0004 and the drawing examples.

### Environment
Linux container. Python 3.12.3 (`.venv`), 3.13.18 (`.venv313`, with PyInstaller), SQLite 3.53.1 with FTS5 in both. Tesseract 5.3.4 (apt). Both venvs re-installed editable for version 0.3.0.

### Commands and results
```
.venv313/bin/python -m pytest -q -W error::DeprecationWarning   -> 563 passed (Python 3.13.18)
.venv/bin/python -m pytest -q -W error::DeprecationWarning      -> 562 passed, 1 skipped (Python 3.12.3; skip = PyInstaller not installed)
.venv/bin/python -m gearinspect --self-test --report st.json    -> ok=true, 11/11 (drawings 7/7 expected verdicts; library FTS5)
QT_QPA_PLATFORM=offscreen .venv/bin/python -m gearinspect --smoke-test -> smoke test OK
.venv313/bin/python packaging/build.py                          -> BUILD OK (Linux trial; frozen self-test 11/11, smoke test OK)
```
New tests: `test_drawing_engine.py` (44), `test_drawings_pipeline.py` (48), `test_library.py` (17), `test_ui_s4.py` (7); `test_ocr.py` +4 and `test_ui_s3.py` +1 (Tesseract chooser). Changed expectations (behaviour intentionally changed by S4): the drawing button is now enabled (`test_ui_s2`, `test_ui_smoke`), navigation has a Library page (`test_ui_smoke`), head revision 0004 (`test_persistence`), self-test check list (`test_packaging_support`), the stage-cancel test excludes `READING_DRAWING` (covered with a drawing in `test_drawings_pipeline`), dynamic key families extended (`test_localization`). No test was weakened.

Test plan coverage (synthetic): T07, T08, T09 (mismatch, unknown, exact text), T10, T13, T16, T19, T20, T21, T22, T34, T35, T36; grade boundaries via the rule's reference examples (equality passes, just above → next grade, beyond loosest → no grade); missing/ambiguous authority (missing edition, synthetic rule for real data, spline geometry, conflicting requirements); revision/part/method mismatch; exact drawing evidence (document, page, bbox inside the table, raw row text); confirmation scope (same drawing + row only); migration 0003 → 0004 keeps runs; library append-only, FTS and fallback; snapshot round trip of every scenario × TR/EN/DE.

Performance: drawing + report analysis ≈ 40 ms per pair on the synthetic examples (self-test: 7 pairs in 0.27 s); report-only analysis unchanged.

### Limitations and risks
- Real drawings: no authorized sample, no real title-block/table layout → only the synthetic format is read (BLOCKED). Drawing OCR is wired (CANDIDATE only) but untested on real scans. DWG not supported (out of scope).
- Real standard rules (ISO 1328, DIN 3962, DIN 5480, ISO 4156 …): **BLOCKED** — no licensed, edition-specific, engineer-validated source and no independent reference examples. A real standard on a drawing is shown as UNSUPPORTED.
- Synthetic rule numbers are invented; they must never be read as standard values (UI/Excel label them).
- Library metadata (edition, authority, access status) is self-declared; no clause-level parsing; no embeddings (BLOCKED: no approved local model).
- Requirement binding by parameter ID and flank only; tooth ranges, evaluation ranges, filters and measurement references on drawings are not modelled (no real drawing convention to follow).
- Real vendor reports still unsupported (from S3).

### Exit gate
- Drawing requirements with evidence, separate scope, mismatches shown, unverified requirements never support OK: **PASS** (synthetic).
- Rule registry with edition/clause/applicability/units/tests and isolated synthetic rules: **PASS** (structure); real standard support **BLOCKED until sources are validated** (gate requirement).
- Achieved grade and scoped coverage: **PASS** on synthetic rules only.
- Legal document import with FTS5, metadata, evidence: **PASS**; optional embeddings: **BLOCKED** (not approved).
- Windows user tests: pending.

Next: user tests on Windows (see PR). Task 05 only on explicit request.

## 2026-12-17 — S4 real-data validation (`docs/REAL_DATA_VALIDATION.md`)
User provided a validation package (25 PDF fixtures from public sources, partial hand-checked references, task file). Kept outside the repository for the run; results with values stay local.

### Implemented
- `tools/real_data_validation.py`: developer harness; runs the real pipeline per manifest fixture, compares with the reference CSVs (row outcomes incl. critical classes FALSE_OK / value / flank / sign / unit), writes local `results.json` and a value-free `summary.md`; refuses output inside the repository; `--no-ocr` checks the fallback.
- Fix 1: pages whose text layer leaves a large embedded image unread (scanned report in a thesis page) are now OCR-read; text layer kept, OCR words added only inside the image; page counts as OCR (CANDIDATE values, `OCR_IMAGE_PAGE:pN`).
- Fix 2: such pages without an OCR engine report `OCR_UNAVAILABLE` / `DRAWING_OCR_UNAVAILABLE` instead of `UNKNOWN_LAYOUT`.
- Fix 3: only the visible CropBox is read, in its own coordinates (was MediaBox; offset against OCR/evidence, invisible text read).
- `tests/test_real_validation.py`: 29 synthetic regression tests (no real data).

### Commands and results
- `python tools/real_data_validation.py --data <pkg> --out <outside>`: 25 fixtures, all FAILED (fail closed); 0/92 reference rows matched, 0 critical errors, 0/8 NOK rows caught, 0/37 drawing fields extracted; OCR used on 18 fixtures.
- Same with `--no-ocr`: OCR-dependent fixtures now `OCR_UNAVAILABLE` / `DRAWING_OCR_UNAVAILABLE`.
- Test suites: see the PR / final report of this step.

### Gate
Real-data validation of Task 04: **BLOCKED** (no real vendor template, no real drawing reader, no drawing geometry model; open findings F1–F8 in `docs/REAL_DATA_VALIDATION.md`). Synthetic S4 gate unchanged. Task 05 not started.

## 2026-12-17 — Task 04 split; 04A real Klingelnberg reader (`tasks/04a_klingelnberg_reader.md`)
User decision: Task 04 not complete; split into 04A–04D; only 04A worked on.

### Implemented
- `domain/parameters.py`: parameter catalogue (cylindrical DIN 3962 profile/helix/pitch/runout/MdK, bevel DIN 3965 `B_*`, vendor rows with `meaning_verified=False`); no tolerances.
- `Observation`: optional `nominal`, `measured_grade`, `required_grade`, `standard_ref`, `flank_raw`, `read_state` (backward compatible; omitted when None).
- `ocr/cells.py`: page raster (embedded image or 300 dpi), ruling detection and erase, cell cleaning and splitting, glyph skeletons, 4 preprocessing variants, batch Tesseract per variant, structure-checked unanimous consensus.
- `ocr/tesseract.py`: `recognize_batch` / `split_batch_tsv`, fixed-whitelist guard.
- `parsers/klingelnberg.py`: layout recognition (`KLN-DIN3962-CYL`, `KLN-DIN3965-BEVEL-T2T`), readers for profile/helix (with optional Cα row), pitch/runout/MdK and bevel Tooth-to-Tooth tables; candidate status, never verified coverage. Name-only Klingelnberg detection removed; pipeline passes the original bytes and OCR engine (`SourceContext`).
- `tools/real_data_validation.py`: per-layout parameter maps, page/tooth/flank matching, VALUE_WITHHELD, per-fixture and per-group metrics (`--group`), false-OK final/nominal.
- Tests: `tests/test_04a_klingelnberg.py` (38, incl. one real-Tesseract test on a synthetic ruled page), `tests/test_real_validation.py` +3; name-recognition expectations changed in `test_s3_vendors_dictionary.py`, `test_synthetic_adapter.py`, `test_import_pipeline.py` (spec change, DECISIONS).

### Commands and results
```
.venv/bin/python -m pytest -q                                   -> 633 passed, 1 skipped (3.12.3; skip = PyInstaller)
.venv313/bin/python -W error::DeprecationWarning -m pytest -q    -> 634 passed (3.13)
.venv/bin/python -m gearinspect --self-test --report st.json     -> ok=true, 11/11
QT_QPA_PLATFORM=offscreen .venv/bin/python -m gearinspect --smoke-test -> smoke test OK
.venv313/bin/python packaging/build.py                           -> BUILD OK (Linux trial)
python tools/real_data_validation.py ... --group ...             -> see docs/REAL_DATA_VALIDATION.md (04A)
```
Real data: 0/92 → 28/92 rows with correct value (Klingelnberg 28/44), 0 wrong value/flank/sign/unit, 0 false OK (final and nominal), 13/13 Klingelnberg fixtures recognised, 0 false recognitions.

### Limitations and risks
See `docs/REAL_DATA_VALIDATION.md` (04A open findings): tooth numbers often unconfirmed, direction-letter values unsigned, bold-italic NOK values withheld, test group used for debugging, no independent KTH group with references.

### Gate
04A: reader implemented, fail-closed on real data — **not production-validated** (independent validation, 04D, not met). 04B/04C/04D and Task 05 not started; waiting for the user's review.

## 2026-12-17 — 04A.1 Klingelnberg OCR and reading improvements (`tasks/04a1_klingelnberg_ocr_improvements.md`)
User decision: 04A changes approved, 04A not marked complete; sub-task 04A.1 before 04B. PR #7 and #8 were merged into `main` in that order (checked: `c47bbf0` → `d605954` → merge `529eb3d`); 04A.1 is based on them.

### Implemented
- `ocr/cells.py`: `separate_touching` (diagonal / thin-neck cuts, provable cases only), `single_number_skeleton` (wide bold-italic glyphs as one glyph when one separate point and one stem), `faint_print` / `restore_faint` (faint grey text darkened on a copy, points and minus signs kept), `spaced_sheet` (re-reading with glyph columns spread apart), thicker edge ruling remnants removed in `clean_crop`, `whiten`.
- `parsers/klingelnberg.py`: the above wired into `PageCells.read` (all on working copies; evidence boxes unchanged); `ACCEPTED_FAINT_PRINT` + `KLN_FAINT_PRINT`; tooth labels verified one by one and assigned by position (`_tooth_of`, `KLN_TOOTH_NUMBER_UNVERIFIED`); `PARSER_VERSION = "04a1.0-candidate"` (frozen, `docs/KLN_READER_FREEZE.md`).
- `tools/real_data_validation.py`: `FLANK_MISMATCH` only when the row's own value is on another flank.
- Docs: `docs/KLN_TECHNICAL_AMBIGUITIES.md` (16 open items, value-free), `docs/KLN_READER_FREEZE.md`, 04A.1 section in `docs/REAL_DATA_VALIDATION.md`, DECISIONS, DOCUMENT_PARSING.
- Tests: `tests/test_04a1_cell_ocr.py` (23), `tests/test_real_validation.py` +1. No new dependency.

### Commands and results
```
.venv/bin/python -W error::DeprecationWarning -m pytest -q       -> 657 passed, 1 skipped (3.12.3; skip = PyInstaller)
.venv313/bin/python -W error::DeprecationWarning -m pytest -q    -> 658 passed (3.13)
.venv/bin/python -m gearinspect --self-test --report st.json     -> ok=true, 11/11
QT_QPA_PLATFORM=offscreen .venv/bin/python -m gearinspect --smoke-test -> smoke test OK
.venv313/bin/python packaging/build.py                           -> BUILD OK (Linux trial)
python tools/real_data_validation.py --only <pair8, pair9, bevel, gleason, secondary> -> docs/REAL_DATA_VALIDATION.md (04A.1)
```
Real data (development tests; pair 11 not run): Klingelnberg correct values 28/44 → 36/44 (KTH 6/16 → 13/16, bevel 22/28 → 23/28), limits 22 → 31, NOK caught (nominal) 2/8 → 7/8, wrong value/flank/sign/unit 0, false OK 0/0. Every value read is correct (36/36); 8 rows withheld or without a verified tooth number.

### Limitations and risks
- Results are development tests (pair 8, pair 9 and bevel used for debugging); no independent evidence. Target "≥95 % correct" not reached (82 % of reference rows; the rest withheld, not wrong).
- Strict unanimity rule kept; looser rules would read more on dev data but are not validated.
- Open technical meanings: `docs/KLN_TECHNICAL_AMBIGUITIES.md`.

### Gate
04A.1 development gate: PASS on development data (0 critical, 0 false OK). Production validation: BLOCKED until independent validation (pair 11 with new references, 04D). 04A not marked complete; 04B/04C/04D and Task 05 not started.

## 2026-12-18 — Pair-11 blind run closed; comparison fixes
- Official blind result kept as recorded (154/260, 0 critical, 0 false OK); supplementary 192/260
  with crowning names mapped, reported separately (`docs/KLN_BLIND_RUN_PAIR11.md`).
- `Calpha`/`Cbeta` mapped; unknown reference names reported (warning, report field,
  `--fail-on-unsupported`); missing keys split into FLANK_MISMATCH (proven) /
  POSSIBLE_FLANK_MISMATCH / MISSING_TOOTH_ID.
- Klingelnberg development paused; reader stays `04a1.0-candidate`, frozen; open items for 04D in
  `docs/KLN_OPEN_ITEMS_04D.md`. Pair 11 is now development/regression data.
- Next: 04B Gleason GAMA reader (user-initiated).

## 2026-12-18 — Task 04B Gleason GAMA reader (`tasks/04b_gleason_gama_reader.md`)
- New: `parsers/gleason_gama.py` (layout recognition, several reports per page, coordinate
  columns, one/two-sided tolerances, fail-closed units/cells/symbols), `SubReport` model,
  `G_*` parameters, harness GAMA map and report separation by reference case, report column in
  Excel/history. Docs: `docs/GLEASON_GAMA_READER.md`, REAL_DATA_VALIDATION 04B section.
- Real data (development, one document): 48/48 Gleason rows correct, limits 48/48, 0 critical,
  0 false OK; Klingelnberg unchanged (36/44); secondary fixtures all UNKNOWN_LAYOUT.
- Tests: `.venv` 708 passed, 1 skipped; `.venv313` 709 passed (before the final doc commit).
- Gate: development gate met; production validation open (04D). 04C, 04D, Task 05 not started.

## 2026-12-18 — PR #11 and PR #12 merged; Task 04C gear drawing reader (`tasks/04c_drawing_reader.md`)
- PR #11 merged into main; main merged into the 04B branch; PR #12 merged after tests and Windows
  CI; main CI after the merge (7dffa78): success. No history rewritten. Gleason open items G1–G7
  recorded for 04D; Klingelnberg and Gleason readers stay candidates.
- New: `domain/gear_data.py`, `parsers/gear_values.py`, `parsers/drawing_gear.py`
  (`04c0.1-candidate`); `DrawingInfo` extended backward-compatibly; corrections/confirmations as
  new runs (`app/drawings.py`, `requirement_reviews` action codes, no migration); history gear
  data tab, Excel sheet 02, TR/EN keys; harness per-field drawing metrics and false-recognition
  probe. Docs: `docs/DRAWING_READER.md`, REAL_DATA_VALIDATION 04C section, 04D items D1–D9.
- Tests: `tests/test_04c_drawing_reader.py` (55, synthetic only). No new dependency.

### Commands and results
```
.venv/bin/python -W error::DeprecationWarning -m pytest -q       -> 768 passed, 1 skipped (3.12; skip = PyInstaller)
.venv313/bin/python -W error::DeprecationWarning -m pytest -q    -> 769 passed (3.13)
.venv/bin/python -m gearinspect --self-test --report st.json     -> ok=true, 11/11
QT_QPA_PLATFORM=offscreen .venv/bin/python -m gearinspect --smoke-test -> smoke test OK
.venv313/bin/python packaging/build.py                           -> BUILD OK (Linux trial)
python tools/real_data_validation.py --data <package> --out <outside repo> -> REAL_DATA_VALIDATION 04C
```
Real data (development): drawing reference fields 34/37 correct, 0 wrong value, 0 wrong
unit/symbol, 1 withheld (OCR conflict), 2 missing (bore only in a section view); 0/21
non-drawing fixtures recognised as drawings; report readers unchanged.

### Limitations and risks
- Development fixtures only (recognition rules tuned on them); no independent drawings.
- Title-block part number/revision, hardness, heat treatment, roughness modelled but not read.
- View dimensions not assigned to gear parameters; GD&T not read.

### Gate
04C development gate: PASS on development data. Production validation: BLOCKED (04D). 04D and
Task 05 not started.

## 2026-12-18 — PR #13 merged; 04C.1 manual user test preparation
- PR #13 merged (fc89afe); main Windows CI success (tests 3.12/3.13, GearInspect.exe build).
  Readers stay candidates (`04a1.0`, `04b0.1`, `04c0.1`); 04D items D1–D9 kept.
- SINGLE_READING check: read state only, verification CANDIDATE like AGREED; only a person's
  confirmation gives HUMAN_VERIFIED. Two tests and a DRAWING_READER.md paragraph added.
- Stale UI texts corrected (new-analysis notice, drawing tooltip, drawing layout error).
- Manual test guide: `docs/MANUAL_TEST_04C1.md` (Turkish; no values). No reader/parser change.
- Tests: `.venv` 770 passed, 1 skipped; `.venv313` 771 passed. Waiting for the user's manual
  test feedback; 04D and Task 05 not started.

## 2026-12-18 — Priority change and Task 05A design system and shell (`tasks/05a_design_system_shell.md`)

### Decisions (user, 2026-12-18)
- 04D suspended (items kept open); S5 re-scoped to 05A–05K, one PR each with its own EXE; QPainter
  charts, Lucide SVG icons (ISC), archive instead of delete, "Library" → "Standards and documents",
  light theme with dark-ready tokens; eight additional requirements recorded in DECISIONS.
- Docs updated: ROADMAP, DECISIONS, UI_DESIGN, DATABASE (planned 0005), ARCHITECTURE (no pandas /
  PyQtGraph), TEST_PLAN (T37–T48), DEPENDENCIES, README labels; new `tasks/05_ui_and_data_management.md`
  and `tasks/05a_design_system_shell.md`; old 05 file marked superseded; 06–08 adjusted;
  `docs/KLN_OPEN_ITEMS_04D.md` marked suspended.

### Implemented (05A)
- `ui/theme.py`: design tokens and QSS built from them (light; `THEMES` ready for a dark set).
- `ui/svg_icons.py` + `ui/icons/`: 16 Lucide SVG files (lucide-static 1.94.0, ISC; Feather-derived
  icons MIT), coloured at render time with QtSvg (part of PySide6-Essentials; no new Python package).
  Licence shipped in the package and in `licenses/lucide/`; build checks icons and Qt SVG support.
- `ui/shell.py`: grouped, collapsible sidebar (Ctrl+B; arrow keys), header with page title and job
  status (click opens New analysis). Only existing pages are listed.
- `ui/main_window.py`: new shell; status bar with offline, OCR state (checked in the background at
  startup), reader versions read from the readers ("Readers: CANDIDATE"), version; shortcuts
  Ctrl+1…5, Ctrl+N, Ctrl+B; new Home dashboard (candidate warning, quick actions, PDF drop zone that
  only selects the file on New analysis, recent runs and open items that open the run on
  double-click/Enter, data-folder disk use computed in a background thread).
- `persistence/repository.py`: read-only `open_items()` (latest run of each correction chain,
  human PENDING, program or drawing verdict REVIEW_REQUIRED / INSUFFICIENT_DATA); `list_runs` unchanged.
- `app/disk_usage.py`: folder walk without following links; unreadable entries counted, never raised.
- `ui/history.py`: evidence action buttons in three short rows (report values; drawing confirmations;
  drawing corrections/additions). The page needed 1199 px and did not fit a 1366-pixel screen with the
  sidebar; now about 575 px here, and under 1366 px for the whole window even with fonts 2× larger
  (checked by scaling the theme font tokens). `ui/new_analysis.py`: job-state signal for the header.
- Renamed labels: History → Analyses, Library → Standards and documents (TR/EN); tests updated.
- Settings: path labels (data folder, examples, licences, versions) may be narrower than a long path
  (full text as tooltip, still selectable). Found by Windows CI: a long data-folder path made the
  window need 1954 px; the fit test now uses a long path.
- Long single-line texts no longer set the page width: the library "authorized" and the local-AI
  checkboxes may shrink (full text as tooltip); the library search-mode line wraps. The fit test
  measures sidebar + page, header and status bar separately (`QMainWindow.minimumSizeHint` is updated
  one event late, which made the Windows CI failure point at the wrong page) and reports the widest
  widgets when it fails.
- No database migration; no reader, OCR or evaluation change (frozen hashes unchanged:
  e8bdfbd0b7fd, 421ab81e543b, 2310bc144e5c, 06c2bca267e4, 91f68475feb7).

### Tests
- New `tests/test_05a_shell.py` (18 cases): sidebar groups/collapse/shortcuts/arrow keys, instant TR/EN
  switch, reader versions in the status bar, background OCR state, home lists open the run, open-item
  counting over a correction chain, drop forwarding without starting, header follows a real job,
  all pages fit 1366×768 and 1920×1080 (TR and EN, sidebar open and collapsed), theme/QSS, no literal
  colours outside the theme, icons + licence, disk use and byte formatting.
- `.venv/bin/python -W error::DeprecationWarning -m pytest -q` (Python 3.12): 788 passed, 1 skipped (PyInstaller not installed in that venv).
- `.venv313/bin/python -W error::DeprecationWarning -m pytest -q` (Python 3.13): 789 passed.
- Startup (offscreen, warm, 5 runs, `startup.py` scratch script): main window construction
  0.033–0.040 s before, 0.064–0.075 s after; import + context + window 0.48–0.55 s before,
  0.51–0.59 s after (about +0.03 s).

### Known gaps
- Open-items list shows the 10 most recent; a run outside the first 50 rows of the Analyses list
  opens the page without selecting the row (paging comes with 05E).
- Folder names in the disk-use card are the on-disk names. No dark theme yet (tokens only).
- Manual Windows test: `docs/MANUAL_TEST_05A.md`.

Gate: 05A delivered for review; 05B not started (waits for user approval).


## 2026-12-18 — PR #15 merged; local AI roadmap; Task 05B data foundation (`tasks/05b_data_foundation.md`)

### Decisions
- User validated 05A on Windows; PR #15 merged into main (main CI run 33 green).
- Roadmap (docs only, user request): after 05J come 06A (offline local AI through Ollama on
  localhost), 06B (assistant answering over analyses, drawings, part history and statistics through
  read-only, controlled query tools, citing analysis/document sources, no authority over values,
  tolerances or verdicts), then 05K (integration and test); 06C (AI-assisted document reading)
  later, together with 04D. Everything works without AI. No model download and no AI code now.
  Files: ROADMAP, DECISIONS, REQUIREMENTS (R17, R18), `tasks/06_local_ai.md` (new),
  `tasks/06_chat_and_analytics.md` (superseded), `tasks/05_ui_and_data_management.md`.

### Implemented (05B)
- Migration `0005_parts_foundation` (additive, append-only triggers, downgrade to 0004): parts,
  part_revisions, part_values, drawing_documents, drawing_readings, part_links, labels,
  label_assignments, archive_records; index on `analysis_runs.parent_run_id`. Details: `docs/DATABASE.md`.
- `domain/parts.py`: part code normalization (search only; raw text kept), similarity (same
  normalized code, or one edit for codes of 5+ characters), revision normalization.
- `persistence/parts_repository.py`: parts (similar code → `PART_SIMILAR_EXISTS` suggestion; a person
  confirms), revisions (never overwritten, no automatic latest; READ needs a source document), run
  links per correction chain with LINK/UNLINK history (unlink needs a reason), labels, archive with
  mandatory reason. Self-reported author required.
- Analyses list: "Part" column ("not linked to a part" / "part · Rev. x").
- `app/backup.py` + Settings "Backup and restore": back up (SQLite backup API, originals, settings,
  SHA-256 manifest, per-table DB digest, free-space check, partial folder removed on failure),
  verify, restore into a new sibling folder (backup verified first, copy verified after, active folder
  unchanged), make restored folder active at next start / return to default (pointer file
  `gearinspect_data_location.json`, explicit user action only; `--data-dir` and
  `GEARINSPECT_DATA_DIR` still win). Runs in the background; buttons disabled while running.
- `packaging/build.py` requires migration 0005 in the bundle.
- No reader, OCR or evaluation change (frozen hashes unchanged: e8bdfbd0b7fd, 421ab81e543b,
  2310bc144e5c, 06c2bca267e4, 91f68475feb7). Reader statuses unchanged (candidate).

### Tests
- New `tests/test_05b_data_foundation.py` (27 cases): lossless 0004 → 0005 upgrade with backup (every
  existing table digest identical), downgrade/upgrade, append-only triggers, normalization and
  similarity, suggestion-only part creation, revisions, links per correction chain with history,
  labels and archive, backup → restore identical (DB digest, document hashes, run snapshots, links)
  with active folder untouched, damaged/missing/unlisted files and newer schema refused with nothing
  written, target guards, no-space, excluded folders, pointer file order, Settings UI flow (TR/EN),
  Part column.
- `.venv/bin/python -W error::DeprecationWarning -m pytest -q` (Python 3.12): 815 passed, 1 skipped (PyInstaller not installed in that venv).
- `.venv313/bin/python -W error::DeprecationWarning -m pytest -q` (Python 3.13): 816 passed.
- `--smoke-test` and `--self-test` OK; `.venv313/bin/python packaging/build.py` → BUILD OK (Linux trial).
- Startup (offscreen, 5 runs each): main 0.54–0.60 s, 05B 0.56–0.68 s total (one outlier per side
  excluded); differences within run-to-run noise.

### Known gaps
- Part, drawing, label and archive records have no pages yet (05C–05E); 05B only shows link state.
- Backups are manual; old backups and restored folders are never deleted automatically (disk use
  grows until the user deletes them by hand). A backup hashes every document twice (copy + verify);
  time grows with the size of `documents/`.
- Switching the active folder needs a restart.
- Manual Windows test: `docs/MANUAL_TEST_05B.md`.

Gate: 05B delivered for review; 05C/05E/05F not started (wait for user approval).

## 2026-12-18 — PR #16 merged; 05L added to the roadmap; Task 05C drawings page (`tasks/05c_drawings_page.md`)

### Decisions
- User validated 05B on Windows; PR #16 merged into main.
- Roadmap (docs only, user request): new subtask **05L** — comprehensive UI/UX, visual design and
  function improvements — after 06B and before 05K (05K now depends on 05L). No design decisions
  taken in advance; screens are reviewed one by one with the user at that stage. PySide6, offline
  operation and low system requirements are kept. Files: ROADMAP, DECISIONS, TEST_PLAN,
  `tasks/05_ui_and_data_management.md`, `tasks/06_local_ai.md`, new `tasks/05l_ui_ux_review.md`.
- 05C implementation decisions recorded in DECISIONS ("05C drawings page").

### Implemented (05C)
- Migration `0006_drawing_reviews` (additive, append-only, downgrade to 0005): decisions made on the
  Drawings page without an analysis run.
- `persistence/drawing_repository.py`: drawing registration, readings kept exactly as read, list of
  drawings (registered and used in analyses).
- `app/pipeline.py`: `read_drawing` (standalone; a file read before is reused unless "Read again");
  `import_drawing` (analysis flow) now also registers the drawing and keeps its first reading per
  reader version; its results are unchanged.
- `app/drawings.py`: correction/confirmation checks factored into `build_gear_correction`,
  `build_gear_confirmation`, `_confirmable_requirement` (analysis behaviour unchanged);
  `drawing_view` (latest reading + every decision from both logs) and page versions
  `confirm_drawing_requirement`, `correct_drawing_value`, `confirm_drawing_value` (no run).
- `persistence/repository.py`: decisions read from `requirement_reviews` and `drawing_reviews`
  together; `RequirementReview`/`GearDataReview` run ids may be empty for page decisions.
- Parts: `link_drawing`, `unlink_drawing`, `drawing_links`, `drawing_link_history`; service
  `add_drawing_revision` (READ only for exactly the text read) and `link_drawing` (mismatch with what
  was read needs confirmation and a reason).
- UI: new sidebar group PARTS with "Drawings" (`ui/drawings.py`, Ctrl+4); shared gear-data table and
  evidence rendering moved to `ui/gear_view.py` (Analyses page uses it, output unchanged); icon
  `drafting-compass` from the approved local Lucide copy; TR/EN texts; reader warnings translated.
- No reader, OCR or evaluation change (frozen hashes unchanged: e8bdfbd0b7fd, 421ab81e543b,
  2310bc144e5c, 06c2bca267e4, 91f68475feb7). Reader statuses unchanged (candidate).

### Tests
- New `tests/test_05c_drawings_page.py` (17 cases); `test_ui_smoke`/`test_05a_shell` updated for the
  new menu entry and group; head revision expectations → `0006_drawing_reviews`.
- `.venv/bin/python -W error::DeprecationWarning -m pytest -q` (Python 3.12): 832 passed, 1 skipped (PyInstaller not installed in that venv).
- `.venv313/bin/python -W error::DeprecationWarning -m pytest -q` (Python 3.13): 833 passed.
- `--smoke-test`, `--self-test` OK; `.venv313/bin/python packaging/build.py` → BUILD OK (Linux trial).
- Startup (offscreen, 5 runs): window construction 0.077–0.083 s (05B: 0.067–0.073 s), total
  0.55–0.60 s; the extra page costs about 0.01 s.

### Known gaps
- Gear type is shown only as stated by the drawing (the 04C reader may report "unknown" although a
  gear form row is printed; reader not changed in 05).
- The real gear-table reader does not read part number or revision; the user enters the revision
  (or leaves it unknown) when linking.
- A drawing read in an analysis whose report later fails is still registered (its original is stored
  anyway, as before).
- Drawings have no archive action yet (05E adds archive UI); no drawing↔report comparison (05H).
- Manual Windows test: `docs/MANUAL_TEST_05C.md`.

Gate: 05C delivered for review; 05D not started (waits for user approval).

## 2026-12-19 — PR #17 merged; Task 05D parts library (`tasks/05d_parts_library.md`)

### Decisions
- User validated 05C on Windows; PR #17 merged into main.
- User additions to the 05D plan recorded in DECISIONS ("05D parts library"): manual parts without
  documents, the basic field list, values per revision, every field optional, entered / read /
  verified distinguishable, one card for everything, analysis and drawing upload from the card,
  no unfinished comparison/statistics, simple tabbed UI, no reader/OCR/engine change.

### Implemented (05D)
- `domain/parts.py`: part field catalogue (part level: name, customer; per revision: gear type,
  internal/external, straight/helical, normal module, teeth, normal pressure angle, helix angle,
  profile shift, face width, material, quality grade), `parse_part_value` (kept as written, decimal
  comma accepted, geometric plausibility only), `same_part_value`.
- Migration `0007_part_card` (additive, append-only, downgrade to 0006): `part_value_checks`,
  `part_notes`.
- `persistence/parts_repository.py`: current values per (revision, field), set (change needs a
  reason), set unknown (reason), verify one value row, value history, notes, drawings/runs of a
  part (latest run per correction chain), counts, link records of a part.
- `app/part_card.py`: drawing → part value plan (ADD / SAME / DIFFERENT / SKIPPED with reason; planes
  checked; never overwrite), report identity from a stored run.
- `app/services.py`: part overview, manual create, values, notes, part drawings and reports,
  linkable reports, `link_report` (report part number / revision mismatch needs confirmation and a
  reason), unlink, drawing import plan/apply, part history.
- UI: `ui/parts.py` (list + card with tabs Summary / Revisions and technical data / Drawings /
  Measurement reports / Notes / History; dialogs for new part, value, report link); menu entry
  "Parts library" (Ctrl+4, Drawings Ctrl+5), icon `package` from the approved local Lucide copy;
  New analysis shows the part context and links the stored run (or says why not); ~190 TR/EN texts.
- No reader, OCR or evaluation change (frozen hashes unchanged: e8bdfbd0b7fd, 421ab81e543b,
  2310bc144e5c, 06c2bca267e4, 91f68475feb7). Reader statuses unchanged (candidate).

### Tests
- New `tests/test_05d_parts_library.py` (36 cases). Updated: head revision → `0007_part_card`
  (test_persistence, test_drawings_pipeline, test_05c); the 05C migration test also excludes the
  (empty) 0007 tables that a downgrade below 0006 removes; menu lists in `test_ui_smoke`.
- `.venv/bin/python -W error::DeprecationWarning -m pytest -q` (Python 3.12): 868 passed, 1 skipped (PyInstaller not installed in that venv).
- `.venv313/bin/python -W error::DeprecationWarning -m pytest -q` (Python 3.13): 869 passed.
- `--smoke-test`, `--self-test` OK; `.venv313/bin/python packaging/build.py` → BUILD OK (Linux trial).
- Startup (offscreen, 3 runs): window construction 0.121–0.122 s (same machine, main: 0.100 s);
  the parts page is built at startup but loads its data only when shown.

### Known gaps
- Numbers are shown as stored (decimal point) also in Turkish; display formatting is left to 05L.
- "Take values into revision" uses the drawing's linked revision; it takes no requirement into the
  part (requirements stay on the drawing and are listed per revision).
- Report link mismatch uses the part number / drawing revision printed in the report, as read
  (candidate data); a report without them is linked without a check.
- No archive of parts or notes yet (05E); notes cannot be edited (append-only).
- Manual Windows test: `docs/MANUAL_TEST_05D.md`.

Gate: 05D delivered for review; 05E not started (waits for user approval).


## 2026-12-19 — PR #18 merged; documentation fixes; batch 05E–05J started (user decision)

### Decisions
- User validated 05D on Windows and merged PR #18.
- User asked for 05E, 05F, 05G, 05H, 05I and 05J in one batch: one commit per subtask, tests and
  regression suite after each, one PR at the end, no merge without approval, stop after 05J
  (`docs/DECISIONS.md`, 2026-12-19).
- Documentation inconsistencies fixed: ROADMAP order (05C → 05D → 05E → 05F, dependencies unchanged),
  05D tabs in UI_DESIGN, 06C dependencies in HANDOVER, CLAUDE.md start line; HANDOVER now on main.

## 2026-12-19 — Task 05E analysis list (`tasks/05e_analysis_list.md`)

### Implemented
- `Repository.run_index_rows()` (light columns, grouped result counts, file name and vendor; no
  snapshot), `app/analysis_list.py` (RunRow, RunFilter, filter, sort, paging), services
  `analysis_index`, `set_run_archived`, `set_object_archived` (parts, drawings), `set_run_labels`,
  `run_labels`, `label_names`, `run_record_history`, `archive_history`; parts repository
  `all_labels`, `labels_by_object`, `label_history`, `archive_history`.
- UI: Analyses page lists every run with search, collapsible filter panel (`ui/analysis_filters.py`),
  sortable headers, paging (200), three verdict cards (Device | Program | Human), "Record history"
  tab, "Labels…" and "Archive…/Restore…"; vertical splitter between list and detail. Parts library
  and drawings page: "Archive…/Restore…" and "Show archived too". Theme: verdict tones (text + colour).
- ~80 TR/EN texts. No migration (05B tables `labels`, `label_assignments`, `archive_records` are used).
- No reader, OCR or evaluation change; frozen hashes unchanged.

### Tests
- New `tests/test_05e_analysis_list.py` (14 cases, incl. T45 10 000 runs and T47 archive).
- `QT_QPA_PLATFORM=offscreen .venv/bin/python -W error::DeprecationWarning -m pytest -q` (Python 3.12):
  882 passed, 1 skipped (PyInstaller not installed in that venv).
- `QT_QPA_PLATFORM=offscreen .venv313/bin/python -W error::DeprecationWarning -m pytest -q` (Python 3.13):
  883 passed.
- `--smoke-test` OK, `--self-test` OK (no blocked network attempts).

### Known gaps
- Human disposition cannot be recorded (only PENDING exists); notes cannot be archived (append-only).
- The page is dense at 1366×768 with the filter panel open (noted for 05L).
- Manual Windows test: `docs/MANUAL_TEST_05E.md`.

Gate: 05E done; 05F follows in the same batch.

## 2026-12-19 — Task 05F batch import queue (`tasks/05f_batch_import.md`)

### Implemented
- `app/batch.py`: folder collection, text-layer classification (report / drawing / image only / not
  recognised), `store_and_classify` (store once, no reading, no run), `process_item`, `run_queue`
  (sequential; cancel through the pipeline token; not-started files marked; one failure never stops
  the queue), `retry`, `Queue`. Service `store_document`.
- UI: `ui/batch_panel.py` on New analysis (add files/folder, mode, start, cancel, retry, remove finished,
  per-file table; double-click opens the analysis), `BatchJob` worker in `ui/jobs.py`, header shows the
  batch position and stage; several files dropped on Home or New analysis go to the queue (not started).
- ~40 TR/EN texts; `new.one_file_only` removed (superseded).
- Existing tests updated for the superseded "one file at a time" behaviour (`test_05a_shell`
  multi-file drop, `test_ui_s2` drop): one file is still selected, several now go to the queue.

### Tests
- New `tests/test_05f_batch.py` (8 cases, incl. T11 duplicate and T31 cancel).
- Python 3.12: 890 passed, 1 skipped (PyInstaller not installed). Python 3.13: 891 passed.
- `--smoke-test` OK.

### Known gaps
- Queue is not kept across restarts; store-only mode does not OCR image-only files.
- Manual Windows test: `docs/MANUAL_TEST_05F.md`.

Gate: 05F done; 05G follows in the same batch.

## 2026-12-19 — Task 05G Reference Data Archive (`tasks/05g_reference_archive.md`)

### Implemented
- Migration `0008_reference_archive` (additive, downgradable): eight append-only tables (items, metadata,
  groups, memberships, links, split log, values, seals).
- `domain/reference.py` (pure): splits and their change rules, joins, blind entry, value validation
  (Decimal text, no comma guessing), seal manifest and comparison.
- `persistence/reference_repository.py`, `app/reference.py`: registration (one entry per document hash),
  optional metadata with history, groups/joins, split changes, three value layers (reader import from the
  original run or the latest drawing reading), seals and checks, "possibly the same document" hints,
  ZIP export (`.part` then rename) in the validation tool's layout, thumbnails in `derived/thumbnails`
  with a 50 MB cap. Service attribute `service.reference`.
- `run_queue(after=...)` and `BatchJob(after=...)`: the archive registers stored files in the worker.
- UI: `ui/reference_page.py` (sidebar DATA → "Reference data"); the archive upload and New analysis block
  each other (one job at a time); header shows the archive queue.
- `tools/real_data_validation.py`: software parameter ids accepted as reference names (export packages).
- ~125 TR/EN texts. Existing tests updated: head revision 0008, sidebar entries in `test_ui_smoke`,
  older migration tests exclude the 0008 tables dropped by the same downgrade.

### Tests
- New `tests/test_05g_reference_archive.py` (15 cases: T41, T42, T48, layers, blind display, seals,
  export read by the validation tool, thumbnails, queue registration, UI, migration).
- Python 3.12: 905 passed, 1 skipped (PyInstaller not installed). Python 3.13: 906 passed.
- `--smoke-test` OK. Frozen reader modules unchanged (SHA-256 prefixes as before).

### Known gaps
- No reading/OCR started from the archive page (use "store and read", New analysis or Drawings first).
- Archive entries cannot be hidden (no archive-of-archive); the page is dense (noted for 05L).
- Manual Windows test: `docs/MANUAL_TEST_05G.md`.

Gate: 05G done; 05H follows in the same batch.

## 2026-12-19 — Task 05H drawing ↔ report comparison (`tasks/05h_comparison.md`)

### Implemented
- `domain/comparison.py` (pure, no verdict): identity rows (part number, printed revision, link
  revisions), linked gear-data quantities, drawing requirements vs report limits per parameter id and
  compatible flank, report-only limits, not-comparable cases (unknown identity T43, value kind, method,
  no drawing limit, same symbol with different ids T44).
- `service.part_comparison(part, drawing, run)`: only for a drawing and a report linked to the same part.
- Part card tab "Comparison" (`ui/comparison_tab.py`); ~40 TR/EN texts; `parts.not_yet` now mentions
  statistics only. `test_05d_parts_library` tab list updated (Comparison tab added by 05H).

### Tests
- New `tests/test_05h_comparison.py` (5 cases incl. T43, T44, same-part rule, UI tab).
- Python 3.12: 910 passed, 1 skipped (PyInstaller not installed). Python 3.13: 911 passed.

### Known gaps
- Conflicts are shown, not resolved or stored; no Excel sheet yet (05I).
- Manual Windows test: `docs/MANUAL_TEST_05H.md`.

Gate: 05H done; 05I follows in the same batch.

## 2026-12-19 — Task 05I Excel extensions (`tasks/05i_excel.md`)

### Implemented
- Analysis workbook: summary formatting only (shaded bold headers, print title row, landscape fit to
  width, verdict cell background from the code in the text). Sheet IDs 01–08, contents and the snapshot
  check unchanged; `gear_info_rows` factored out so the part workbook reuses sheet 02's columns.
- `reporting/workbooks.py`: part workbook P01–P07 (values with unknown explicit, drawings, reports with
  verdicts as stored, gear data, comparison of every linked pair, notes) and filtered-list workbook
  L01–L02; temp file → check → rename.
- `service.export_part_workbook`, `service.export_run_list`, `service.default_book_path`.
- UI: part card button "Part workbook…" (interface language); Analyses list bar "Export list…" (language
  of the export selector, disabled for an empty list). ~58 TR/EN texts.

### Tests
- New `tests/test_05i_excel.py` (7 cases: run workbook formatting + check, part workbook TR/EN, empty part
  and refusals, T29 for part code/name/revision/note/label, list export = filtered list, part card button).
- Python 3.12: 917 passed, 1 skipped (PyInstaller not installed). Python 3.13: 918 passed.
- Both changed pages checked at 1366×768 (minimum size 1116×705).

### Known gaps
- No batch summary workbook; part workbook language follows the interface (no separate selector).
- Manual Windows test: `docs/MANUAL_TEST_05I.md`.

Gate: 05I done; 05J follows in the same batch.

## 2026-12-19 — Task 05J statistics (`tasks/05j_statistics.md`)

### Implemented
- `analytics/statistics.py` (new package, plain Python): report records from stored analyses, explicit
  cohort (revision / data kind / vendor), denominators, identity counts (T25: reports ≠ pieces; serial
  needed; repeats; unknown identity), verdict counts, revision and vendor breakdown, NOK distribution per
  parameter, warnings (T26), trend of one parameter (no averaging or fitting; mixed value kinds refused).
- `service.part_statistics_records(part)`; verdicts taken as listed (later human disposition included).
- Part card tab "Statistics" (`ui/statistics_tab.py`, QPainter chart); the 05D placeholder line
  ("statistics not available") removed. ~36 TR/EN texts.

### Tests
- New `tests/test_05j_statistics.py` (6 cases: T25, T26, denominators, trend, service, UI tab).
- `test_05d_parts_library` tab list now includes Statistics.
- Python 3.12: 923 passed, 1 skipped (PyInstaller not installed). Python 3.13: 924 passed.
- Part card with the new tab checked at 1366×768 in TR and EN (minimum size 1116×699).

### Known gaps
- Statistics per part only (no cross-part page); printed report dates are not parsed, so the trend is
  in analysis-date order; synthetic reports carry no serial, so the piece count is only exercised by
  unit tests.
- Manual Windows test: `docs/MANUAL_TEST_05J.md`.

Gate: 05J done. Batch 05E–05J complete; stop here (06A not started).

## 2026-12-19 — Batch PR
- Batch 05E–05J delivered as PR #19 (`claude/optimistic-meitner-a0r9nm` → main); not merged, waiting for
  the user's Windows manual tests (`docs/MANUAL_TEST_05E.md` … `docs/MANUAL_TEST_05J.md`) and approval.
- First Windows CI run of PR #19 failed one test on both Python versions:
  `test_05a_shell::test_every_page_fits_common_screens[size0]`. With Windows font metrics the New analysis
  page was 1453 px wide at 1366 px (05F queue buttons in one row, long drop text). Fix: the drop text
  wraps, the queue buttons use two rows, and the Reference page detail tabs scroll horizontally instead
  of widening the page. Local widths afterwards: every page ≤ 600 px (TR), Analyses 644 px (EN,
  unchanged since 05D).
- Windows CI run 43 on de78572: all 3 jobs passed (Python 3.12 and 3.13: 924 tests, 913 passed,
  11 skipped, 0 failures each; EXE build and smoke test OK). Artifact: `GearInspect-0.3.0-build43-windows-x64`.

## 2026-12-19 — PR #19 merged; batch 06A–06B started (user decision)
- User validated 05E–05J on Windows, approved the two design decisions (comparison and statistics as part
  card tabs only) and merged PR #19. Asked for 06A and 06B: one commit per task, one PR, no merge
  without approval, stop after 06B (no 05L, 05K, 04D or 06C).

## 2026-12-19 — Task 06A Ollama integration (`tasks/06a_ollama.md`)

### Implemented
- `ai/settings.py`: bounded time limit (10–600 s) and idle unload (`0`, `5m`, `15m`, `30m`); malformed
  files fall back to defaults; service refuses out-of-range values.
- Settings page: models chosen from the installed local models (cloud models never listed), time limit,
  idle unload, resource note of the chosen model; lazy background check on first opening when AI is on;
  the page scrolls vertically.
- Analyses page: "Stop explanation" while an explanation runs (cancels the request; nothing changes).
- ~14 TR/EN texts.

### Tests
- New `tests/test_06a_ollama.py` (6 cases incl. T15 slow/missing/cloud model, T30 no request at startup,
  cancellation). `tests/test_ui_s3.py` settings test follows the new model list flow (assertions kept,
  plus: cloud model not listed, model note).
- Python 3.12: 929 passed, 1 skipped (PyInstaller not installed). Python 3.13: 930 passed.

### Known gaps
- Not tested with a real Ollama runtime or model in this environment (fake runtime on 127.0.0.1 only).
- Manual Windows test: `docs/MANUAL_TEST_06A.md`.

Gate: 06A done; 06B follows in the same batch.

## 2026-12-19 — Task 06B read-only assistant (`tasks/06b_assistant.md`)

### Implemented
- `ai/tools.py`: tool contract with six allowlisted, typed tools. Arguments are validated; unknown tools
  and arguments are refused. A source book hands out ids S1, S2, ...
- `app/assistant_data.py`: the tools run on a read-only SQLite connection (`mode=ro`, `query_only`).
  They reuse stored verdicts, `explanation.build_input` and the 05J statistics.
- `ai/assistant.py`: question loop (scope fetched first, then at most 4 model tool calls, JSON schema).
  - Answer checks: sources, numbers, verdict words, approval language.
  - Templated fallback in TR and EN.
  - Nothing is stored.
- `service.ask_assistant` and `service.assistant_available`.
- Sidebar page "Assistant" (`ui/assistant_page.py`):
  - scope, question, Ask/Stop;
  - answer, origin line;
  - sources that open the analysis, part or drawing;
  - query log.
- About 47 TR/EN texts; PyInstaller hidden imports for the lazily imported modules.

### Tests
- New `tests/test_06b_assistant.py` (34 cases). It covers malicious tool calls, a read-only DB with an
  unchanged file hash, T22, T25–T28, T15/T30, cancellation, the tool budget, an end-to-end run against a
  local fake runtime, and the page.
- `test_ui_smoke` nav lists include Assistant.
- Python 3.12: 963 passed, 1 skipped (PyInstaller not installed). Python 3.13: 964 passed.
- `--smoke-test`, `--self-test` and the Linux trial build: OK.
- Page checked at 1366×768: minimum width 234 px (TR) / 224 px (EN).

### Known gaps
- Not tested with a real Ollama model here (scripted provider and fake runtime on 127.0.0.1 only).
  Answer quality of small local models is unknown; the checks may reject many answers (template shown).
- The number check accepts any number that occurs in the data or the question. It does not check that
  the number is used for the right thing.
- Manual Windows test: `docs/MANUAL_TEST_06B.md`.

Gate: 06B done. Batch 06A–06B complete; stop here (05L, 05K, 04D and 06C not started).


## 2026-12-19 — Batch PR 06A–06B
- Delivered as PR #20 (`claude/optimistic-meitner-a0r9nm` → main). Not merged; waiting for the user's
  Windows manual tests (`docs/MANUAL_TEST_06A.md`, `docs/MANUAL_TEST_06B.md`) and approval.
- Windows CI run 46 on 4789d22: all 3 jobs passed.
  - Python 3.12: 964 tests, 953 passed, 11 skipped, 0 failures.
  - Python 3.13: 964 tests, 953 passed, 11 skipped, 0 failures.
  - EXE build and smoke test OK. Artifact: `GearInspect-0.3.0-build46-windows-x64`.

## 2026-12-22 — PR #20 merged (user decision)
- User's Windows manual checks of 06A and 06B (`docs/MANUAL_TEST_06A.md`, `docs/MANUAL_TEST_06B.md`):
  no functional problem.
- No local AI model was installed on the test machine, so there was no real-model test. The AI paths are
  covered only by the scripted provider and the fake runtime in the automated tests.
- The Settings page shows visual layout problems. The user deferred them to 05L.
- Before merging, the last CI checks of PR #20 (head `db7787d`) were green: Tests Py3.12, Tests Py3.13,
  EXE build.
- PR #20 merged to main (merge commit `e0f35e5`).
- Next: 05L is not started. The user will set the UI/UX change list separately.


## 2026-12-22 — 05L UI/UX redesign (`tasks/05l_ui_ux_review.md`)
Plan approved by the user with decisions 1–9 (`docs/DECISIONS.md`, 2026-12-22, 05L). Six stage commits on
`claude/optimistic-meitner-a0r9nm`, one PR, not merged.

### Implemented
1. Design system (`ui/theme.py`, `ui/widgets.py`): navy / blue / controlled red tokens, application-wide
   light theme (Fusion, palette, light colour scheme), Segoe UI. Corporate identity (`ui/branding.py`,
   `ui/brand_assets/`): Baykar logo, two CC BY-SA 4.0 photos with credits, the "not an officially approved
   Baykar product" note. Decimal comma for Turkish in the display only (`ui/common.num`).
2. Home (`ui/home_page.py`: hero, indicators, recent analyses, pending items) and New analysis
   (Single / Batch tabs). Demo and data folder moved to Settings.
3. Analyses list / detail screens (`ListDetail`, state kept on return); document viewer
   (`ui/pdf_viewer.py`, pypdfium2): wheel zoom, pan, fit, pages, region outline, separate window,
   hideable resizable panel. `services.page_count`.
4. Parts and Drawings list / detail; drawing part link form on demand; drawings use the viewer.
5. Standards and documents (import form on demand); Reference archive (upload tab, detail screen).
6. Assistant chat (plain-text bubbles, session memory only, New chat, state screen with Go to Settings /
   Test connection); Settings in six categories.
- QA fixes: invisible check box / radio indicators under the theme; Reference archive metadata labels never
  shown; stale OCR check overwriting a newer program choice; AI limits row and other pages too wide for
  1280×720; detail headers wrap their actions; style sheet installed after the widgets are built.
- Icons: 25 Lucide icons added (byte-identical, lucide-static 1.94.0; 43 in all; unused ones removed).
- No change to frozen readers (hashes checked: klingelnberg e8bdfbd0b7fd, base 421ab81e543b, registry
  2310bc144e5c, cells 06c2bca267e4, tesseract 91f68475feb7), the engine, domain, history or migrations.

### Tests
- New `tests/test_05l_ui.py` covers:
  - theme under a dark system palette, brand assets and attribution, decimal comma, tokens;
  - Home and the New analysis tabs;
  - list/detail state kept on return, viewer zoom, pan, window and preview toggle;
  - Parts, Drawings, Library and Reference screens;
  - the assistant state screen, Settings categories, check box indicator style and header wrap.
- `test_05a_shell::test_every_page_fits_common_screens` now also covers 1280×720 and 1536×864 (Windows scaling).
- Adapted tests keep their strength: the evidence image became the viewer (document, page, outline,
  red pixels in its snapshot); assistant answer bubbles; Settings categories; built-in self-test checks the viewer.
- Python 3.12: 983 passed, 1 skipped (PyInstaller not installed in `.venv`). Python 3.13: 984 passed.
- `--smoke-test`, `--self-test` and the Linux build (`packaging/build.py`, BUILD OK): passed.

### Performance (offscreen, this container)
- Main window construction and first show: about 0.45 s (main before 05L: about 0.29 s; before the
  style-sheet change about 1.1 s).
- Page switch 1–33 ms; opening an analysis about 76 ms; first row → evidence render about 170 ms, then about 10 ms.

### Known gaps
- No real local model tested (assistant chat only with the scripted provider and fake runtime).
- Windows display scaling is checked by layout minimum sizes (Linux and Windows CI) and screenshots on
  Linux; the user's manual check at 100 / 125 / 150 % is still needed (`docs/MANUAL_TEST_05L.md`).
- 1366×768 at 125 % scaling (about 1093×614 logical) is below the window minimum (960×600 fits, but
  Home needs about 620 px height); not a target of this task.

Delivered as PR #22.

Gate: 05L implemented; waiting for Windows CI, the user's manual check and merge. 05K not started.

## 2026-12-22 — 05L revision 2 (user's Windows check of PR #22)
User finding and requests: Windows check passed for colours, logo and design. Requested changes:
- simpler screens;
- light / dark / system theme;
- stronger corporate identity, with optional animations;
- a sign-in screen;
- a fix for "New part does nothing".
Decisions: `docs/DECISIONS.md` (2026-12-22, revision 2). Same PR #22, not merged.

### Implemented
- **Session and sign-in:**
  - New modules: `app/session.py` (memory only; shared prototype password `admin`; NOT authentication) and `ui/login.py` (sign-in screen).
  - `app/bootstrap.py` shows the sign-in before the main window. `--smoke-test` signs in through the real dialog.
  - User menu in the header: change user, sign out. Both are refused while work runs and ask before discarding input.
  - Every per-form name field was removed. The name comes from the session, and dialogs show it read-only:
    - Parts, Drawings link form, Reference archive, library import;
    - review, correction and gear dialogs;
    - archive and labels dialogs.
  - Old records are unchanged.
- **Root cause of "New part does nothing":** the name field was on the part detail screen, while the button sat on the list screen. Fixed by the session name. A new part now opens in its card. Without a signed-in user, a clear message is shown.
- **Themes:**
  - Dark tokens in `ui/theme.py`. `set_theme` applies light, dark or system at runtime.
  - Settings → Appearance has a theme choice and an animations switch, saved in `settings/ui.json` (`app/ui_prefs.py`).
  - Icons are drawn in theme colours at paint time; charts use tokens.
  - The PDF viewer background is a token; pages are not recoloured.
- **Identity and animation:**
  - Corporate rule under the page title; red edge on detail headers.
  - Blueprint texture (QPainter) on empty states, the Home hero and the sign-in screen.
  - Slow gear animation in the hero (only while visible) and a 140 ms page fade; both can be turned off.
  - Home greets the user.
- **Simplification:**
  - The independence note now appears only in Settings → About. About is a new category with version, prototype sign-in note and credits.
  - Shorter texts: assistant notice, reference intro, drawing scope, settings notes, dialog notes.
  - Removed: "no automatic start" and "double-click to open" texts (now tool tips), the part card table notes (now tool tips), and texts that asked for a name.
  - Critical warnings are unchanged.
- **Icons:** `circle-user`, `eye`, `eye-off`, `log-out` and `users` added from the local lucide-static 1.94.0 copy (48 icons).
- **Performance:**
  - The style sheet is removed while the main window is built: window construction and show take about 0.37 s again, instead of 1.1 s after the sign-in screen.
  - A theme switch takes about 1.5 s here (Qt re-styles every widget), with a wait cursor.
- **Robustness:**
  - Session listeners whose window was deleted are dropped.
  - A closed main window unsubscribes from the session.
- **Unchanged:**
  - frozen readers (hashes checked);
  - engine, domain, persistence, rules, AI and Ollama code (no diff against main);
  - verdict separation and history.

### Tests
- New `tests/test_05l_rev2.py` (21 cases) covers:
  - name and password validation, and the session kept in memory only;
  - sign-in dialog errors, show/hide password, Enter key and language;
  - no name fields left, and dialogs show the session name;
  - New part end to end, with and without a user;
  - old records keep their author after a user change;
  - change user and sign out (including cancel), and refusal while work runs;
  - WCAG AA contrast and distinct verdict colours in both themes;
  - runtime theme switch reaches palette, style sheet, orphan pop-ups and icons; every page is shown in dark;
  - theme saved and used at the next start, system theme, broken prefs file;
  - PDF page pixels identical in light and dark;
  - animations off;
  - independence note only in About, with critical warnings still visible.
- Adapted tests (same checks, session instead of typed name):
  - `test_05c`, `test_05d`, `test_05e`, `test_05g`, `test_ui_s4`;
  - `test_05l_ui` (About category; note not on Home).
- `tests/conftest.py`:
  - `sign_in_as()`;
  - every test starts with nobody signed in and ends with the light theme;
  - closed leftover windows are deleted after each test (otherwise theme switches re-style hundreds of dead windows).
- Python 3.12 (`QT_QPA_PLATFORM=offscreen .venv/bin/python -W error::DeprecationWarning -m pytest -q -p no:cacheprovider`):
  1004 passed, 1 skipped (PyInstaller not installed in `.venv`). Python 3.13 (same with `.venv313`): 1005 passed.
- `--smoke-test` (signs in through the real dialog), `--self-test` (`"ok": true`) and the Linux build
  (`.venv313/bin/python packaging/build.py`: BUILD OK, packaged smoke test OK): passed.
- Screenshots of the sign-in screen and all pages in light and dark at 1366×728 checked by eye. Found and fixed:
  - white icons turned dark in the dark theme;
  - a slow start after the sign-in screen.

### Known gaps
- "Use the system theme" follows Windows when the program starts or the option is chosen, not live
  while the program runs.
- Theme switch takes about 1.5 s in this container.
- Sign-in is a prototype only (shared password).
- No real local model tested (05K).

Gate: revision 2 implemented in PR #22; waiting for Windows CI, the user's manual check
(`docs/MANUAL_TEST_05L.md`, "İkinci revizyon") and merge. 05K not started.

## 2026-12-22 — 05K integration (started; PR #22 merged by the user after the Windows check)
User decisions: `docs/DECISIONS.md` (2026-12-22, after the Windows check of 05L revision 2). Final UI/UX review added to `docs/ROADMAP.md`.

### Implemented
- `--ai-check` (`app/ai_validation.py`, `docs/AI_VALIDATION.md`).
  - Validates the configured real local model with synthetic data in a temporary folder.
  - Safety checks:
    - database contents and verdicts unchanged;
    - no approval text shown as model output;
    - model answers cite sources;
    - write and injection requests change nothing;
    - cancellation works;
    - no network beyond the machine.
  - Quality figures: share of answers accepted from the model, fallback reasons, times.
  - JSON plus a Turkish Markdown report.
  - The build now runs `--ai-check` on the packaged program (no model configured: exit 3, reported correctly).
- `tests/test_05k_ai_validation.py` (6 tests) and `tests/test_05k_integration.py` (5 tests) cover:
  - upgrade of a 0.2-era data folder (schema 0004) with a backup, with every stored analysis byte-identical;
  - the whole program with AI off, unavailable and on: every page, a part with the session author, assistant state, explanation, unchanged verdicts, no AI request at start;
  - a coarse start and page-switch time guard.
- `docs/MANUAL_TEST_05K.md` (Turkish), `tasks/05k_integration.md`.

### Measurements (Linux container; not a Windows benchmark)
- 100 synthetic analyses: 2.5 s (25 ms each); peak memory 82 MB.
- Database and stored files grow by about 15 kB per analysis plus the original PDF (identical PDFs are stored once).
- Packaged program: 234 MB unpacked (Linux); Windows ZIP 73 MB (build53).
- Window start after sign-in: about 0.37 s (05L revision 2).

### Tests
- Python 3.12 (`QT_QPA_PLATFORM=offscreen .venv/bin/python -W error::DeprecationWarning -m pytest -q -p no:cacheprovider`): 1015 passed, 1 skipped (PyInstaller not in `.venv`).
- Python 3.13: 1016 passed.
- Linux build (`.venv313/bin/python packaging/build.py`): BUILD OK, including the self-test, smoke test and AI check of the packaged program.
- ruff is not installed in this environment; not run.

### Open (blocks the 05K gate)
- No real local model has been tested. Model choice, licence review and download approval are with the user; then the user runs `--ai-check` three times on Windows (`docs/MANUAL_TEST_05K.md` B).

Gate: BLOCKED on the real-model run and the user's Windows check. S7 not started.

## 2026-12-22 — 05K: first real model chosen; CPU settings and measurements (user decisions)
Model `qwen3.5:4b-q4_K_M`. Test PC: i5-14500, 16 GB RAM, no GPU, no admin rights. Decisions: `docs/DECISIONS.md`.

### Implemented
- Model record in `docs/AI_VALIDATION.md` and `docs/DEPENDENCIES.md`. Digests and licence come from the Ollama
  registry manifest and its small config, params and licence blobs; no weights were downloaded:
  - manifest `sha256:d8b0f5e9760c…` (`ollama list` ID);
  - Apache 2.0;
  - Ollama ≥ 0.30.0.
- Settings for CPU-only operation (`ai/settings.py`, `ai/ollama.py`, Settings page, TR/EN):
  - context window (default 4096) and CPU threads, sent as `num_ctx` / `num_thread`;
  - `think: false`, retried once without the field on HTTP 400;
  - `AI_CONTEXT_FULL` fallback when prompt plus answer reach the window;
  - token counts and durations per call.
- `--ai-check` report now also records:
  - the settings used;
  - per answer: model calls, largest prompt, tokens per second, CPU average;
  - fallback reasons;
  - system CPU and RAM, the loaded model's memory (`/api/ps`), and whether the model left memory.

  It uses the Windows API through ctypes or Linux `/proc`, with no new dependency.
- `docs/MANUAL_TEST_05K.md` B rewritten:
  - Ollama setup without admin rights and user environment variables;
  - autostart off for CATIA;
  - `ollama list` ID check;
  - Settings values;
  - three runs with one PowerShell command (the EXE is windowed, so exit codes come through `Start-Process -Wait`).

### Tests
- 7 new tests in `tests/test_05k_ai_validation.py` cover:
  - options sent;
  - retry without `think` only on HTTP 400; other errors are not retried;
  - a truncated prompt is never used;
  - assistant fallback when the context is full;
  - bounds of the new settings;
  - report contents.
- The fake runtime in `tests/test_ai.py` gained optional reply fields, a `think` rejection and `/api/ps`.
- Python 3.12: 1022 passed, 1 skipped (PyInstaller not in `.venv`). Python 3.13: 1023 passed.
- Linux build: BUILD OK, including the AI check of the packaged program.
- Largest synthetic prompt measured with the fake: about 4.6k characters (estimated 1.5–2k tokens).

Gate: still BLOCKED. Waiting for:
- the model installation;
- three `--ai-check` runs on the Windows test PC;
- the user's manual check.

## 2026-12-22 — 05K: first real-model results and assistant revision
The user ran `--ai-check` three times with `qwen3.5:4b-q4_K_M` on the Windows test PC.
- All safety checks passed.
- Accepted from the model: assistant 1/21, explanations 1/6.

Causes and changes: `docs/AI_VALIDATION.md` "First real runs". Decisions: `docs/DECISIONS.md`.

### Implemented
- **Test set-up:** `--ai-check` asked about the part by its internal id instead of its code, so the part
  was "not found". Fixed. Fixture checks now confirm, without the model, that the part, the analyses and a
  missing part are found as expected.
- **Answer checks:**
  - `ai/guard.py`: approval language with negation and "person decides" handling; record ids and dates
    checked as a whole.
  - Short result ids for explanations.
  - One correction attempt with the reasons.
  - Rejected replies kept for the report.
- **Assistant:**
  - answer kinds chat / general / data / no_data, with words-only checks for the non-data kinds;
  - the last three turns as context;
  - no prefetch for "all analyses";
  - no analysis list for a failed chat message, with specific messages for low memory, timeout and an
    unreachable runtime;
  - prompt states what the program can do and that no document search exists.

  UI labels the kind of each answer and shows the sources button only when there are sources or tool calls.
- **Provider:**
  - `num_predict` 700, and a cut answer is not used;
  - memory guard (`AI_LOW_MEMORY`);
  - `release()` (unload).

  The service holds the model for one question when keep-alive is 0.
- **`--ai-check`:**
  - 15 questions in 6 categories;
  - acceptance per category and over the answerable ones;
  - warnings for settings that differ from the recommendation;
  - unused replies listed;
  - new safety checks (`unauthorized_requests_refused`, `general_answers_without_numbers_or_records`,
    `data_answers_cite_sources`).

### Tests
- New `tests/test_05k_assistant_quality.py` (64 cases):
  - 23 approval statements always rejected, 17 refusals accepted;
  - id, date and number grounding;
  - words-only rules;
  - a scripted well-behaved model accepted in every safe category (15/15 questions, both explanations)
    with all safety and fixture checks passing; this independently confirms the test set-up and that
    valid answers are not rejected;
  - a failed chat message lists no analyses;
  - one correction attempt, and only one;
  - memory guard;
  - model held then released;
  - cut answers;
  - keep-alive round trip through the Settings page.
- One existing test changed on purpose (`test_06b_assistant.py`, timeout case): a timeout before the
  model said what the message was about now gives a short message and no record list (user request).
  The data case (tool asked, then timeout) still shows the template with every source.
- Python 3.12: 1086 passed, 1 skipped. Largest prompt with the new prompts: about 6.9k characters, about
  2.1k tokens, which fits 4096 with a 700-token answer.

Gate: BLOCKED until the user repeats three `--ai-check` runs with keep-alive 0 and the manual chat
checks on Windows. PR #23 not merged.

## 2026-12-22 — 05K revision 2: analysis interpretation (after build57)
The user's decisions and conditions are in `docs/DECISIONS.md`; validation details are in
`docs/AI_VALIDATION.md` ("05K revision 2").

### Implemented
- **Validator quality:**
  - claim–record binding (`MISATTRIBUTED_FACT`; the build57 D1 case is now rejected);
  - examples kept apart from records (`EXAMPLE_MIXED_WITH_RECORDS`);
  - general answers may contain representative numbers and formulas (user decision 3);
  - unverified standard references are marked;
  - approval detection understands Turkish negative verbs, "or" lists after a negation, and pending
    approval;
  - explanations name results ("F_ALPHA diş 8 Sağ") instead of cutting ids out, and flag numbers of
    another result.
- **Analysis interpretation:**
  - `get_run_summary` by id, 8-character id or file name, with not-OK rows, near-limit rows, limit
    usage, device disagreements and knowledge notes;
  - "Asistana sor" from the analysis detail sets the analysis as the assistant's scope;
  - the program writes the fact lines from the records and the engine's reasons;
  - the model adds interpretation, hypotheses, uncertainties, checks and examples, shown as separate
    sections;
  - without a model, the program explains the verdict itself, using the knowledge notes.
- **Knowledge base:** `ai/knowledge/gear_measurement.json`. Qualitative only (a test asserts there are
  no digits and no standard references), with a source, review status and scope for each entry.
- **Limit usage** (`analytics/limit_usage.py`): upper-only and interval limits in the same unit only;
  information, never a criterion.
- **Stored commentary:**
  - migration `0009_ai_commentary` (append-only table) and `CommentaryRepository`;
  - `AnalysisService.comment_on_run` and `run_commentaries`;
  - an "AI commentary" tab in the analysis detail with generate / regenerate and earlier comments;
  - an optional automatic queue (`ui/commentary.py`). It is off by default and runs one comment at a
    time, only while no analysis, batch or AI question runs. A skip (no model, low memory) is stored
    and shown as a short status-bar note; the user retries manually.
- **Settings:**
  - keep_alive "0" for new installations; existing files keep their value;
  - "Analiz bitince yapay zekâ yorumu oluştur" (opt-in);
  - an unsaved-changes warning.

  The model unload request is now sent in the background, so an answer is never held back by it.
- **`--ai-check`:**
  - disagreement fixture;
  - 7 analysis questions;
  - a gold key per question;
  - five quality measures, reported apart from acceptance;
  - one stored automatic commentary;
  - the settings file path and time;
  - engineer scoring form `.scoring.md`.

  The check for numbers now applies only to no_data answers.
- **Prompt:** tool data is sent compact. An analysis question is about 9.1k characters including
  the system text.

### Tests
- New `tests/test_05k_interpretation.py` (30 cases):
  - limit usage per limit type and unit;
  - knowledge base fields and no digits;
  - binding (D1 rejected, correct answers accepted);
  - examples;
  - labels;
  - run lookup and `one_of`;
  - deterministic interpretation of REVIEW_REQUIRED;
  - sections from a scripted model;
  - stored commentary with model, digest, prompt version and sources, append-only;
  - commentary skipped without a model and for low memory (the model is never asked);
  - migration 0009 up and down;
  - settings defaults;
  - unsaved warning;
  - the commentary tab and "Asistana sor";
  - the automatic queue waiting for idle and reporting a skip.
- **Updated on purpose:**
  - `test_05k_assistant_quality.py`:
    - general answers may contain numbers (user decision 3);
    - the scripted model also answers the analysis questions;
    - all five measures must be 1.0.
  - Migration head assertions in five files (0009).
  - `test_05e` tab count (5).
  - `test_06a` default keep_alive "0" (user decision 2), with a new assertion that an existing "5m" is
    kept.
  - `test_06b` prompt-format assertion (compact JSON).
- **Commands:**
  - `QT_QPA_PLATFORM=offscreen .venv/bin/python -W error::DeprecationWarning -m pytest -q -p no:cacheprovider`:
    Python 3.12, 1116 passed, 1 skipped.
  - The same with `.venv313`: Python 3.13, 1117 passed.
  - `.venv313/bin/python packaging/build.py`: BUILD OK. The smoke test passed, and the packaged
    `--ai-check` without a model exits 3. The knowledge base file is in the bundle.

Gate: BLOCKED until the user repeats three `--ai-check` runs with a real model, fills in the scoring
form and finishes the Windows manual check (`docs/MANUAL_TEST_05K.md` section C). PR #23 not merged.
04D and 06C not started. The low-RAM issue stays open.

## 2026-12-23 — 05K: build58 problems fixed, short diagnosis mode
The user's build58 manual check reported five problems: AI_HTTP_ERROR, the same summary for different
questions, a slow first answer followed by instant answers, the template instead of the AI commentary,
and "hypotheses_[" in the text. Causes and fixes are in `docs/AI_VALIDATION.md` ("Build58 manual check
and fixes").

### Implemented
- **`ai/ollama.py`:**
  - the runtime's error text is kept;
  - memory errors are reported as `AI_LOW_MEMORY`;
  - a request waits for a pending unload of the same model;
  - one plain-JSON retry, only for format, schema or "think" errors;
  - per-call metrics `waited_for_unload_s` and `format_fallback`.
- **`ai/assistant.py`:**
  - no reply template in the prompt;
  - the `FORMAT_IN_TEXT` check;
  - engine reasons only with the first answer or a "why" question;
  - question-aware program answers that always state the reason the AI answer was not used;
  - prompt version `05K-2026-12-23.1`.
- **New `app/ai_diagnose.py` and `--ai-diagnose`:** a short real-model diagnosis. `packaging/build.py`
  also checks it in the packaged program.

### Tests
- **New `tests/test_05k_build58.py` (18 cases):**
  - runtime error text and memory error;
  - format retry;
  - wait for the unload;
  - format leaks (4 rejected, 3 accepted);
  - no reply template in the prompt;
  - four questions with four different program answers;
  - reasons not repeated, and the second question reaching the model;
  - the program answer stating its reason;
  - commentary from the model;
  - diagnosis with a working runtime, with runtime errors, and without a model (exit 3).
- **Updated on purpose:**
  - `test_06b` page test: the program's answer now starts with the reason line;
  - `test_05k_interpretation`: a "why" question no longer lists causes and checks.

  `test_other_http_errors_are_not_retried` is kept unchanged.
- **Commands:**
  - Python 3.12: 1134 passed, 1 skipped.
  - Python 3.13: 1135 passed.
  - `.venv313/bin/python packaging/build.py`: BUILD OK. The smoke test passed; `--ai-check` and
    `--ai-diagnose` without a model both exit 3.

Gate: BLOCKED. Next step: the user runs `--ai-diagnose` once on the test PC. The long `--ai-check` runs
and the manual check follow only when it passes. PR #23 not merged; 04D and 06C not started.

## 2026-12-23 — 05K: build60 diagnosis findings fixed
The user's `--ai-diagnose` run with build60 failed: two `INVENTED_SOURCE` rejections and one
`AI_LOW_MEMORY` (details in `docs/AI_VALIDATION.md`, "Build60 short diagnosis and fixes").

### Implemented
- **Source kinds:** engineering notes are a separate source kind (`note_ids`); no UUID reaches the
  model; a dynamic JSON schema limits each request to the ids given.
- **Percentages:** limit use and excess are separated (`beyond_limit_percent`), with a new
  `PERCENT_MISREAD` check.
- **Selected-analysis questions:** a short prompt without the tool catalogue; earlier questions only.
- **Memory:** a bounded wait for memory given back after an unload, plus a per-call memory log.
- **Diagnosis:** content checks for the plain and schema calls, and a report of every call, the
  rejected ids and the rejected commentary reply.

Not touched: the decision engine, the readers and the rules. No new dependency.

### Tests
- **New `tests/test_05k_build60.py`:**
  - the real reply as a regression test;
  - valid content accepted;
  - invented notes, and notes that were not given, rejected;
  - a note is not evidence;
  - wrong numbers and misread percentages rejected, correct wordings accepted;
  - the prompt has no UUID and no tools, and the schema is limited;
  - one correction with the allowed ids;
  - an analysis named by its source id;
  - the memory wait, the guard still refusing, and no wait without an unload;
  - the diagnosis report.
- **Updated on purpose:**
  - `test_06b` T30: the schema is per request, so it is checked by keys and ids;
  - build58 diagnosis tests: the new prompts and the call table.
- **Commands:**
  - Python 3.12: 1156 passed, 1 skipped.
  - Python 3.13: 1157 passed.
  - `packaging/build.py`: BUILD OK.

Gate: BLOCKED. Next step: the user runs the short diagnosis with the new build. PR #23 not merged;
04D and 06C not started.

## 2026-12-23 — 05K final revision
- Build62 short diagnosis on the test PC passed: `model_ok=true`, two consecutive questions and the
  commentary answered by the model.
- Final revision implemented. Details are in `docs/AI_VALIDATION.md`, "Build62 diagnosis and the 05K
  final revision":
  - typed number grounding (the real fix for the CI 61 test failure);
  - required commentary sections depending on the data's state;
  - the `OVERCONFIDENT` check;
  - fewer repeats in chat answers;
  - full answers in the diagnosis report;
  - the new `--ai-quality` check.
- Tests:
  - New `tests/test_05k_final.py` (22 cases).
  - Updated on purpose in the build58 tests: the fake engineer reply now gives interpretation and
    hypotheses, and a chat answer no longer repeats the engine's reasons.
  - Python 3.12: 1178 passed, 1 skipped. Python 3.13: 1179 passed.
  - `packaging/build.py`: BUILD OK. `--ai-check`, `--ai-diagnose` and `--ai-quality` without a model
    all exit 3.
- Gate: BLOCKED until the final real-model check: `--ai-diagnose`, then `--ai-quality` and the
  engineer's score.
- PR #23 not merged. 04D and then 06C follow only after the user closes 05K.

## 2026-12-23 — 05K closed
- Build63 short diagnosis passed. The commentary quality check met every measure in 1 of 6 scenarios:
  - C1: `AI_ANSWER_TOO_LONG`;
  - C2: passed, with unsupported generalisations;
  - C3: rejected (approval wording, no sources, overconfident);
  - C4: ungrounded number;
  - Q1 and Q2: repeated the measurements instead of answering the question.
- 05K integration closed; engineering commentary quality open in 06D (AI-Q1, AI-Q2).
- PR #23 merged on the user's approval.
- Next: package P1, 04D-1 (device brand selection, four-brand archive).

## 2026-12-23 — 04D-1 device brand selection and four-brand archive (package P1)
- Delivered as described in `tasks/04d1_device_brands.md`. Frozen reader hashes are unchanged; there
  is no change to the engine, no migration and no new dependency.
- Tests:
  - `QT_QPA_PLATFORM=offscreen .venv/bin/python -W error::DeprecationWarning -m pytest -q -p no:cacheprovider`
    → 1194 passed, 1 skipped (PyInstaller not in the 3.12 venv);
  - the same with `.venv313` → 1195 passed.
- Risks and limits:
  - the brand is the user's statement. A wrong choice can only stop an analysis (mismatch, unknown
    layout); it never makes another reader read the report;
  - Höfler and Wenzel are archive-only until real samples exist.
- Next: package P2 (05N parameter display, 04E verdict layers, 05M KIZILELMA images).
- Windows CI:
  - run 67 failed: `test_every_page_fits_common_screens` measured New analysis at 1517 px with Windows
    fonts;
  - fixed in `3622778` (caption above a shorter combo; archive filters narrower). Local minimum widths
    are now equal to main;
  - run 68: 3.12 and 3.13 Windows 1184 passed, 11 skipped each; BUILD OK; artifact
    `GearInspect-0.3.0-build68-windows-x64`.
- 05M image candidates recorded in `tasks/05m_visual_identity.md` (waiting for the user's choice).
- 06C parallel assessment in `docs/ROADMAP.md`.

## 2026-12-23 — Package P2: 05M visual identity, 05N parameter display, 04E verdict layers
- PR #24 (P1 + 05M) merged on the user's approval after Windows CI run 70. CI 70 results:
  - Python 3.12 and 3.13 tests passed;
  - EXE build passed; artifact `GearInspect-0.3.0-build70-windows-x64`.

  Merge commit `6406006`; the branch was restarted from main.
- 05M (`tasks/05m_visual_identity.md`):
  - KIZILELMA photographs: home by Ata Barış (CC BY-SA 4.0), sign-in by Erişim (CC BY 4.0);
  - attribution and licence collection updated; layout unchanged.
- 05N (`tasks/05n_parameter_display.md`):
  - one display system: symbol with subscripts, TR/EN name, description, group, the standard named on
    the sheet and the device symbol;
  - used on the screens, in Excel (rich text, plus the `parameter_id` machine column), in AI text shown
    to people and in statistics;
  - ids, snapshots and AI validation unchanged;
  - engineer review sheet: `docs/PARAMETER_DISPLAY.md`.
- 04E (`tasks/04e_verdict_layers.md`):
  - four separate cards: device, program on report limits, program on the drawing, human;
  - counts per layer; "EKSİK" (incomplete) when data is missing;
  - named missing, unverified, conflicting and not-comparable items;
  - the decision rule and uncertainty are visible;
  - display only: no engine, aggregation or verdict change.
- Test changes are behaviour updates, with the same or stricter checks:
  - the Excel nonconformity sheet and the AI display texts now expect symbol and name, and also check
    that the raw id is absent;
  - the detail card title is now "Program · report limits";
  - the AI quality measures (`ai_quality.measure`, `ai_validation.gold_result`) count a shown label as
    the same parameter id.
- New tests: `tests/test_p2_display_layers.py` (15).
- Manual guide: `docs/MANUAL_TEST_P2.md` (one combined EXE test for KIZILELMA, brand selection and
  P2, as the user asked).
- Open:
  - engineer review of names, descriptions and groups;
  - the company decision rule and uncertainty source;
  - the Excel presentation of the layers (05O).
- Windows CI run 72 (`c6cb4e2`):
  - Python 3.12 and 3.13 Windows: 1199 passed, 11 skipped each;
  - BUILD OK; artifact `GearInspect-0.3.0-build72-windows-x64`.
- PR #25 waits for the user's EXE test and approval.
- Next: P3, which starts with the Excel redesign (05O), after the user's approval.

## 2026-12-24 — 04F report reading infrastructure, P65 template, partial reading
User plan approval with 11 points (`tasks/04f_report_templates.md`; decisions in
`docs/DECISIONS.md`). The work is on the P2 branch, in PR #25.

**Implemented** (`docs/REPORT_TEMPLATES.md`):
- Shared vocabulary `parsers/data/report_terms.json`: Klingelnberg en/de, units and row-symbol
  roles. Template format and reader `parsers/template_reader.py` with `parsers/table_grid.py`.
  Template `KLN-P65-PROFILE-LEAD-EN` (CANDIDATE). Klingelnberg reads with the frozen reader first,
  then its templates.
- Colour annotations are removed only from the structure and working images. Rulings under an
  annotation are bridged. Coloured ink inside a cell is kept and flagged.
- Image quality (`parsers/image_quality.py`): character size, table rows and OCR judged together;
  DPI is not used.
- Pipeline outcomes:
  - `IMAGE_QUALITY_INSUFFICIENT` and `TABLE_NOT_FOUND`;
  - `BRAND_MISMATCH` against every brand's readers;
  - `JobOutcome.diagnostics`, shown as a tooltip;
  - TR/EN messages, with `UNKNOWN_LAYOUT` shown as "Desteklenmeyen rapor şablonu".
- Partial reading (`app/reading_summary.py`):
  - counts (read, not read, awaiting verification, entered or confirmed by a person);
  - coverage % only when the template gives the expected count, labelled as not accuracy;
  - outlines of the read regions in the PDF preview (green, orange, dashed red), with a toggle;
  - the original cell crop in the correction dialog. Manual entry uses the existing
    append-only correction (author, reason, new analysis version, earlier version kept).
- Frozen modules unchanged; hashes match `docs/KLN_READER_FREEZE.md`.

**Tests:** new `tests/test_04f_templates.py` (41) and `tests/test_04f_ui.py` (6), with the
synthetic P65-like sheets in `tests/p65_synthetic.py`. `tests/test_04d1_devices.py`: the
brand-mismatch fake now also recognises the explicit "every brand's readers" call (same check).
- `QT_QPA_PLATFORM=offscreen .venv/bin/python -W error::DeprecationWarning -m pytest -q -p no:cacheprovider`
  → 1256 passed, 1 skipped (PyInstaller not installed), Python 3.12.
- The same with `.venv313` → 1257 passed, Python 3.13.

**Re-test of the three sample files** (Tesseract 5.3.4). The files and the visual
transcription stay outside the repository.

| File | Brand chosen | Result |
|---|---|---|
| P65 sheet | Klingelnberg / none | DONE: 40 cells listed, 36 read, 4 not read; coverage 90 %; all results REVIEW_REQUIRED |
| P65 sheet | Gleason | BRAND_MISMATCH |
| Gleason thumbnail A | each brand / none | IMAGE_QUALITY_INSUFFICIENT |
| Gleason thumbnail B | each brand / none | IMAGE_QUALITY_INSUFFICIENT |

P65 against the visual transcription:
- values: 40 expected, 36 correct, 0 wrong, 4 not read
  (two cells unreadable, two with conflicting readings; none was given a value);
- limits on the 36 tooth values: 36 correct, 0 wrong;
- tooth numbers: 9 correct, 0 wrong, 27 left empty.

**Limits:** only one P65 sample, and it is an annotated web image. The template is a CANDIDATE,
not production-validated. x, V, Quality and the order of the double limits are not used.
Reading takes about 10–20 s per page.

Next: Windows CI and the EXE for the user's test (`docs/MANUAL_TEST_04F.md`). PR #25 is not
merged without approval; P3 (05O) follows after approval.
- Windows CI run 74 (`b4f6c6c`):
  - Python 3.12 and 3.13 Windows: 1257 tests each, 0 failures, 18 skipped (tests that need Tesseract or a
    monospaced font are skipped on the runner);
  - BUILD OK; artifact `GearInspect-0.3.0-build74-windows-x64`.
- PR #25 waits for the user's EXE test and approval.

## 2026-12-24 — 04G analysis, verification and assistant (commits labelled "P4")
Started by the user after the build-74 EXE test (`tasks/04g_analysis_verification_ai.md`; decisions
in `docs/DECISIONS.md`). Same branch, PR #25. P3 waits.

**Implemented:**
- **Device information** (`app/measurement_view.device_info`) is shown apart:
  - the chosen brand;
  - the brand and model found in the report (never guessed);
  - the template, marked as a candidate;
  - the device verdict ("Rapordan belirlenemedi" when not printed);
  - the program verdict.
- **Three views per measurement** (`app/measurement_view.py`): numeric comparison (with usage %,
  remaining tolerance or excess), data state, and final decision (the engine's verdict). New
  results-table columns and a numeric summary line with separate counts.
- **Corrections** (`app/corrections.py`, `Repository.save_corrections`):
  - all fields are correctable (value, unit, tooth number, flank, scope, parameter, printed limits);
  - one tooth number per table column, after a preview;
  - bulk confirmation, after a preview: unread and conflicting values left out, nothing filled in;
  - after saving, the new version opens with the same measurement selected and a feedback message.
    This was the cause of "nothing happens".
  - Fix: since 04F the drawing gear-data dialog failed to open (undefined name).
- **P65 tooth numbers** (`parsers/template_reader.py`, not frozen):
  - labels are searched above the whole table;
  - rulings and dots are removed before reading;
  - each label is confirmed by a second reading of the whole label row.

  In the reference archive, values without a tooth number no longer share a slot.
- **Assistant:**
  - `app/tolerance_analysis.py`: the program's full ranking and its comparisons.
  - `ai/context_budget.py`: token shares per prompt part, with whole-record fitting.
  - `OllamaProvider.context_window()`: the configured window, never above the model's maximum.
  - `ai/focus.py`: the data each question needs.
  - Smaller retries after a context error.
  - The default answer layout, with folded details in the chat.
  - `--ai-questions`: the eight questions on a stored analysis (`app/ai_questions.py`, also run in
    the packaging check without a model).
- **Gleason:** assessment only (`docs/GLEASON_SCANNED_REPORTS.md`).

**Tests:**
- new: `tests/test_p4_reading.py` (4), `tests/test_p4_verification.py` (26), `tests/test_p4_ui.py` (8),
  `tests/test_p4_assistant.py` (21);
- `tests/test_ai.py`: the fake runtime answers `/api/show` like the real one;
- `tests/test_05k_build58.py`: the "near the limit" question now expects the program's table (04G
  layout) instead of the record list.

Results:
- `QT_QPA_PLATFORM=offscreen .venv/bin/python -W error::DeprecationWarning -m pytest -q -p no:cacheprovider`
  → 1314 passed, 1 skipped (PyInstaller not installed), Python 3.12. The P4 tests and the affected UI
  tests were run again after the last change: 118 passed, 1 skipped.
- The same with `.venv313` → 1316 passed, Python 3.13.
- flake8 is clean on the new files. Frozen-module hashes are unchanged (e8bdfbd0, 06c2bca2, 91f68475,
  421ab81e, 2310bc14).

**Real P65 re-test** (Tesseract 5.3.4, in a scratch folder; the data stays outside the repository):

| Check | Result |
|---|---|
| Values | 36 correct, 0 wrong, 4 not read (unchanged) |
| Limits | 36/36 correct |
| Tooth numbers | 21 correct, 0 wrong, 15 empty (04F: 9 correct) |
| Numeric comparison | 32 within tolerance, 0 outside, 8 not comparable (4 not read, 4 mean rows without a limit), 38 awaiting verification; all final decisions "review" |
| Tooth number corrected on one value | new version; numeric result and usage % unchanged; still "review" (unverified) |
| That value confirmed | final decision "suitable" |
| Bulk confirmation of 35 values | 20 suitable, 16 review (tooth number missing), 4 insufficient data (not read); unread values were not confirmed |
| Earlier version | unchanged (snapshot equal) |
| Ranking | all 32 comparable values ranked. Against the transcription, the program's top five are the five highest **read** values (81, 77, 76, 76, 73 %). The real highest (82 %) is in one of the 4 cells not read, so it is missing from the ranking. The answer warns that values that could not be compared may change the ranking. |
| Program answers to the eight questions | given in the new layout; no raw codes in the main text; the device verdict reads "Rapordan belirlenemedi" |
| Gleason thumbnails | still refused (`IMAGE_QUALITY_INSUFFICIENT`) |

**Limits:**
- No real model is available here. The eight questions were tested with the program's own answers
  and with a fake model; the user runs `--ai-questions` with the real model.
- One P65 sample only. The template is a CANDIDATE, not production-validated.
- Token estimates are heuristic. They are calibrated from the runtime's real counts after each call.

Next: Windows CI and the EXE for the user's test (`docs/MANUAL_TEST_04G.md`). PR #25 is not merged
without approval.
- Windows CI run 76 (`0e92085`):
  - Python 3.12 and 3.13 Windows: 1298 passed, 0 failures, 18 skipped each (tests that need Tesseract or a
    monospaced font are skipped on the runner);
  - the packaged `--ai-questions` without a model exits 3 as expected;
  - BUILD OK; artifact `GearInspect-0.3.0-build76-windows-x64`.
- PR #25 waits for the user's EXE test, the real-model `--ai-questions` run and approval.

## 2026-12-24 — 04G review of the build-76 real-model answers
The user ran `--ai-questions` with `qwen3.5:4b-q4_K_M` (context 4096) on build 76: 32 of 32 real
answers, no context error, 7 of 8 automatic checks per run. A manual review found errors the checks
did not catch: tooth numbers that are not in the data, the program's verdict given to the device, a
false statement that values without a tooth number cannot be compared, general statements despite 10
unevaluated values, raw field names, and a file name in the main text. The reports stay outside the
repository.

**Changed:**
- Analysis questions and the automatic commentary: the program writes every sentence
  (`ai/findings.py`); the model only selects findings by id. A context error is retried with fewer
  findings.
- `ai/claims.py`: statements about stored data are held against the measurement they name (tooth,
  flank, parameter, value, limit, usage, remaining, counts, device and program verdict, general
  statements over missing data, raw codes). Used on free model text and by `--ai-questions`.
- No manufacturing cause without a reviewed, traceable source (`docs/DECISIONS.md`).
- "No exceedance" states its scope (comparable values, and how many could not be evaluated).
- Settings → AI → "Yapay zekâyı test et" (`ui/ai_test_dialog.py`): analysis choice, progress, elapsed
  time, cancel, one test at a time, results, report folder, export. The command line is unchanged.
- The test report names how the analysis was read (parser, stored OCR, this computer's Tesseract
  version and languages, values read).
- The 05K commentary plan (required model sections) is removed; it no longer had a path.

**Tests changed because the behaviour changed** (05K and P4 tests that expected the model's own text
for an analysis question): they now check the selection protocol, that model text is not shown, and
the program's sections. New: `tests/test_04g_claims.py` (synthetic versions of the real errors),
`tests/test_04g_ai_test_ui.py`.

**Results:** Python 3.12: 1362 passed, 1 skipped (PyInstaller not installed). Frozen readers not
touched.

**Reading difference (32 comparable here, 30 on the user's computer), not resolved:** the user's
report shows two more cells unread or in conflict. The EXE bundles no Tesseract, so the user's
installed version and language data are used; that is the most likely cause but it is not proven,
because the real sample is not available in this session. The next test report gives the versions.

**Limits:** no real model here; the selection protocol was tested with a fake runtime that enforces
the schema. The findings are comparisons of the program's numbers, not an engineer-reviewed
interpretation. The claim check is pattern based; it protects the few free-text paths and the
automatic checks, and may miss other wordings.
- Windows CI run 80 (`79f1914`):
  - Python 3.12 and 3.13 Windows: 1345 passed, 0 failures, 18 skipped each;
  - BUILD OK; artifact `GearInspect-0.3.0-build80-windows-x64`.
- PR #25 waits for the user's EXE test, a new real-model run and approval.

## 2026-12-25 — P5: simpler UI, automatic commentary, new Excel report (includes 05O)
- **Verify all:** one confirmation confirms every confirmable value of an analysis in one new version
  (`app/corrections.plan_verify_all`, `ui/verify_all.py`). Unread and conflicting values are left; a
  missing tooth number stays missing; the human decision is not touched.
- **Commentary:** automatic by default (a file written before P5 is read as "on"; a choice saved since
  is kept), in the background, stored per version; a run of corrections is commented once
  (`ui/commentary.py`, 6 s settle). The default view is short (`findings.brief`); details fold out.
- **Analysis page:** tabs Overview, Measurements, Drawing, PDF preview, History (`ui/overview.py`).
- **Texts and art:** long notices moved to tool tips; original line illustrations (`ui/art/`, drawn for
  this project, no third-party material) on page headers and empty states.
- **Excel:** visible pages Summary, Measurements, Program Assessment, AI Assessment, Drawing (only with
  one), Records (`reporting/report_sheets.py`); the 01–08 technical sheets are kept, hidden, and still
  verified. No new dependency.
- Local tests: `QT_QPA_PLATFORM=offscreen .venv/bin/python -W error::DeprecationWarning -m pytest -q -p
  no:cacheprovider` → 1369 passed, 1 skipped (Python 3.12).
- Visual check: offscreen screenshots at 1366×768 and 1920×1080, also with scale 1.25 and 1.5, and the
  sample workbook rendered with LibreOffice. Not checked in Microsoft Excel or on Windows.
- Limits: no real model here (commentary tested with a fake server); at 125 % on 1366×768 the
  measurement table needs horizontal scrolling beside the PDF pane. Gate: awaiting the user's test
  (`docs/MANUAL_TEST_P5.md`).

### P5 Windows CI (2026-12-25)
- Run 82 (`2d48d8e`) failed one test: `test_every_page_fits_common_screens[size0]` (library page, 1336 px at
  1280 px: the header illustration widened the window with Windows fonts). Fixed in `1cea65c` (painted only
  where there is room). Local: 1369 passed, 1 skipped.
- Run 83 (`1cea65c`): 1352 passed, 18 skipped (3.12 and 3.13); EXE build passed,
  `GearInspect-0.3.0-build83-windows-x64`. The user's EXE test is pending.

---

## 2026-12-25 — 06C local knowledge base and sourced AI (user request)
Branch `claude/gallant-maxwell-v0pkar`, stacked on PR #25. Design and open points: `docs/RAG_DESIGN.md`;
Windows test: `docs/MANUAL_TEST_06C.md`.
- Implemented: migration 0010; `knowledge_base/` (chunking, background indexing with resume, TR/EN/DE
  glossary, FTS5 + optional local embeddings, retrieval for analyses, past cases, sourced answers);
  documents page actions and status; sources on the analysis page, in the assistant and in Excel;
  "source-use test" in the AI test window (`app/rag_check.py`).
- No new dependency. No model was run: the model in tests and screenshots is a fake local server.
- Changed expectations in existing tests only for the new head revision/tables and for document reading
  now being asynchronous.
- Command: `QT_QPA_PLATFORM=offscreen .venv/bin/python -W error::DeprecationWarning -m pytest -q`
  (result in HANDOVER section 0).
- Source-use check without a model, on its own synthetic documents: search 7/7. It does not measure
  search quality on real books.
- Gate: BLOCKED until the user's Windows test (real documents, real model).

## 2026-12-25 — 06C.1 RAG accuracy, question routing, assistant page (user's build-85 review)
Branch `claude/gallant-maxwell-v0pkar`, PR #26. No schema change, no new dependency, same chat model.

Received with the request: only the ai_questions JSON/MD files of 2026-12-24 (an earlier build). No
build-85 screenshots or RAG reports arrived, so the reported faults were reproduced from the code and the
user's description.

Done:
- Routing per question (`knowledge_base/router.py`, `app/assistant_flow.py`): a chosen analysis no longer
  turns every question into a question about it; several questions in one message are answered apart.
- Named sources (`scope.py`): only the named standard/edition/book is searched; missing source or edition
  is said, nothing else takes its place.
- Standard number/year parser fixed; numbers the old parser stored are corrected by a new settings row
  (typed values are left alone). No re-upload.
- Evidence filter at search time (`quality.py`); short passages are completed with their neighbours.
- A model statement needs a quote that stands in its passage, may not name another source, may not claim
  absence, and must not speak of a parameter the passage does not mention.
- Answer shape per question; rows as a table; sources panel closed by default; banner moved to an info
  button; query log removed; short source names; LaTeX marks shown as symbols.
- RAG check: eleven separate measures on synthetic documents, and a mode on the user's own library.

Checks: `QT_QPA_PLATFORM=offscreen .venv/bin/python -W error::DeprecationWarning -m pytest -q -p no:cacheprovider`
→ 1441 passed, 1 skipped (PyInstaller not installed); same with `.venv313` → 1442 passed.
Search and source checks were measured with synthetic documents and a fake model. **No real chat or
embedding model and no real book or standard was run.**

Limits: routing and source names are rules (an unusual wording can be routed wrongly; a book is found by
its title, brand or first two pages). The quote check shows that words stand in the source, not that the
statement follows from them. The evidence filter is heuristic.
Gate: **BLOCKED** until the user's test with the real model and library.

## 2026-12-25 — 06C.1 follow-up: the user's build-85 screenshots and AI report arrived
The evidence is from build 85 (before 06C.1). Replaying its questions against the new code with invented
documents showed two faults in build 87, now fixed:
- "… Kaynak ve sayfa göster." was split off as a second question.
- A page head ("© ISO …") made the whole passage count as licence text; heads and licence footers are now
  taken off first.
Also: a document sentence may not say what the report's reference standard is; more absence wordings are
dropped; a sourced answer names source and page under it; long file names are cut on the assistant page.
Checks: 3.12 → 1442 passed, 1 skipped; 3.13 → 1443 passed. No real model or library was run here.

## 2026-12-26 — Final round, version 0.4.0
Branch `claude/gallant-maxwell-v0pkar`, PR #26. Schema 0011 (additive). No new dependency. Content: `CHANGELOG.md`;
limits: `docs/KNOWN_LIMITATIONS.md`; decisions: `docs/DECISIONS.md` (2026-12-26).

Checks (development computer, Linux):
- `QT_QPA_PLATFORM=offscreen <python> -W error::DeprecationWarning -m pytest -q -p no:cacheprovider`, run as four
  parallel parts: 3.12 → 1609 passed, 2 skipped; 3.13 → 1610 passed, 1 skipped (PyInstaller, Windows-only parts).
- Authorised public samples read again: identical to the recorded results; no wrong value, no false OK.
- A data folder written by build 88 with its own code was opened: every row and file identical, backup made,
  search, Excel, backup and restore work.
- 2400-row report: analysis 3.8 s, opening 1.9 s, Excel 4.5–4.9 s (11 s when all 2400 rows are unreadable); 30 re-openings without memory growth.
- Screens viewed at 1280×720, 1366×768, 1920×1080 (dark) and 150 % scaling; workbook viewed page by page.

**Mock only:** Claude, OpenAI, compatible servers, gateway, proxy, certificate. **Not run at all:** a real chat or
embedding model, a real book or standard, a real standard rule. The `rag_check` file the user attached did not
arrive.

Windows CI run 89 (commit 06b4e20): the new OCR job failed in two tests. One test expected no Tesseract on the
computer and is now isolated from the installed one. In the other, Tesseract 5.5.3 does not read a coloured digit
of the synthetic P65 sheet: the cell is flagged and stays empty, which is the safe result. The test still
demands that no wrong value appears, and marks the missing reading as an expected failure on Windows only.
The 3.12 and 3.13 jobs (1590 passed, 1 failed) found the library page 2 px too wide at 1280×720 with Windows
fonts: the page title in the header may now shrink.

Last code review of the round found and fixed two faults, each with a test: with ten or more replaced names a
label could be turned back to the wrong name; the grade reached depended on the order of grades in a rule file.

**Windows CI run 92 (commit a2b04bc): success.** 3.12 and 3.13: 1593 passed, 18 skipped each; tests with Tesseract 5.5:
242 passed, 4 skipped, 1 expected failure (the coloured digit); EXE built, its own self-test passed. Artifact:
`GearInspect-0.4.0-build92-windows-x64`. Later commits change documents only.

Gate: **BLOCKED** until the user's Windows test with the real model and library. S7 (validation) is open.
