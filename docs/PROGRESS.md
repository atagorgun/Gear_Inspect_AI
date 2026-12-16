# Development progress

Status: S1 foundation implemented and tested in a Linux cloud container on Python 3.12 and 3.13; Windows run not yet confirmed by the user. No real measurement reports, standards, AI weights or PDF support yet.

Active task: none. `tasks/01_foundation.md` complete pending user review; `tasks/02_pdf_and_verdict.md` starts only when the user requests it.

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
