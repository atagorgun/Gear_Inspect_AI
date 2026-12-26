# System architecture

## Data flow
Import immutable document -> identify vendor/layout/language -> extract candidates -> normalize -> verify -> resolve requirements -> deterministic evaluation -> scoped aggregate -> optional AI explanation -> persist snapshot -> UI/Excel. Drawing/knowledge parsing may occur independently. Re-analysis creates a new run linked to previous run; never rewrites historical results.

## Package boundaries
```
src/gearinspect/
  app/             # orchestration, jobs, commands, bootstrap
  ui/              # Qt Widgets, models, evidence viewer
  domain/          # enums, immutable data contracts, pure decisions
  parsers/         # interfaces, pdf, klingelnberg, gleason, drawing
  engineering/     # rule registry, gears, splines, future gdt
  persistence/     # SQLAlchemy repositories, migrations, file store
  ai/              # provider interface, vision, retrieval, typed tools
  analytics/       # cohort queries, deterministic statistics
  reporting/       # workbook generation
  localization/    # TR/EN resources
  security/        # import validation, config, update verification
```
Do not create empty packages for all future stages unless needed. Domain imports no Qt, DB, AI or network code. App services depend on typed ports, implemented by adapters. UI reads view models and invokes app services; never owns calculations. DB and export take analysis snapshot IDs. Parser returns candidates plus warnings; verifier returns typed observations; resolver emits requirement bindings; evaluator emits deterministic results. Use stable error/reason codes and localized presentation.

## Technology baseline
Python 3.12 or 3.13 x64 (both tested; 3.14 not yet); PySide6 Qt Widgets/QSS (PySide6-Essentials); Pydantic; SQLite, SQLAlchemy and Alembic; pdfplumber (text/layout), pypdfium2 (render); PaddleOCR candidate, OpenCV later; NumPy/SciPy only when needed, Decimal for limit arithmetic; analytics computed in plain Python (no pandas); charts drawn with QPainter (no PyQtGraph; decision 2026-12-18); Lucide SVG icons via QtSvg; openpyxl for Excel; pytest; local Git. Pin versions after Windows compatibility tests, not by guessing newest versions. Lock dependencies and hashes for deployment. Prefer smallest sufficient set at each stage. Use `pyproject.toml`, a venv, editable install in development. Proposed startup `python -m gearinspect`.

AI provider: model- and runtime-independent (decision 2026-12-23). The program talks only to the
`AIProvider` interface (`ai/provider.py`); Ollama is the only adapter today. LM Studio, llama.cpp and
authorized in-house services may be added as adapters later, and nothing stored depends on the model.
Ollama localhost first, llama.cpp alternative; Qwen3-VL 8B / Qwen3.5 9B candidates, 4B fallback, Qwen3-Embedding 0.6B candidate. These are provisional, exact artifacts/license/compatibility/quality must be verified before adoption. SQLite FTS5 plus local vector search; start with FTS and add embeddings once tested. No LangChain requirement. DWG candidates ACadSharp or LibreDWG only after legal and technical evaluation. Future FastAPI intranet interface; no server required in pilot.

## Jobs and resource control
UI thread only renders. Worker thread/process for parsing, OCR and export; CPU/GPU heavy operations serialized by default. Use independent DB sessions per worker, transactional writes. Job states QUEUED/RUNNING/NEEDS_INPUT/CANCEL_REQUESTED/CANCELED/FAILED/DONE; partial data cannot become finalized OK. Per-job error reporting and recovery after crash. Timeouts for inference and bounded context/image size. Caches keyed by document hash, parser version, model config, ruleset and drawing revision as applicable. No AI loaded on startup.

## Deployment
Local single-workstation default. Intranet inference is a future separate trust boundary; do not place SQLite file on SMB share. Future server owns its database and exposes typed API. AI runtime failure degrades to deterministic analysis where sufficient verified data exists; display which functions unavailable. Hardware profiles (estimates): 16 GB RAM/CPU or 4 GB VRAM light; 32 GB RAM/8–12 GB VRAM normal; 64 GB RAM/24 GB+ VRAM heavy. No speed promise; benchmark with CAD running.

## UI structure (S5)
`ui/theme.py` holds design tokens and builds the QSS; `ui/svg_icons.py` loads the bundled SVG icons in `ui/icons/`;
`ui/shell.py` holds the sidebar, header and status widgets. Large lists use `QAbstractTableModel`
with paging and filtering in SQL/Python, not widget items (05E onward). Pages receive services, never
database sessions. Disk-use and OCR checks run in `BackgroundTask` threads.

## AI providers (0.4.0; replaces "Ollama is the only adapter" above)
```
app/services.ai_provider()
  -> ai/profiles.usable(profile, mode, policy)      which server may be used
  -> ai/ollama.py                                   this computer
     ai/remote.py  Anthropic | OpenAI Chat | OpenAI Responses | Ollama server
       -> ai/http_client.py -> app/offline_guard permit
  -> ai/outgoing.Gate                               names replaced, preview and approval
```
Everything above `AIProvider` is independent of the model. A provider reports context size and whether it takes a
schema; prompts are cut to the budget (`ai/context_budget.py`). Stored comments keep provider, model and run
version. Chat model and search model are chosen separately.

## Standard rules (0.4.0)
`rules/formula.py` (decimal arithmetic) and `rules/definition.py` (file format, examples, tolerance) are pure.
`app/standard_rules.py` stores files, approvals and calculations. The older `rules/registry.py` still serves the
grade written on drawings and holds only the synthetic rule set.
