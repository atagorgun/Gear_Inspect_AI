# S6 — Local AI (06A, 06B, 06C)

Approved as roadmap by the user on 2026-12-18. Status (2026-12-22): **06A and 06B done** (PR #20,
merged; `tasks/06a_ollama.md`, `tasks/06b_assistant.md`); no real local model tested yet. **06C not
started** (later, with 04D). The program never downloads a model. Supersedes `tasks/06_chat_and_analytics.md`. Read AI_DESIGN, SECURITY,
DATABASE and DECISION_ENGINE first. Each subtask is one PR with a Windows EXE and waits for approval.

Order: … → 05J → **06A** → **06B** → **05L** (UI/UX review, `tasks/05l_ui_ux_review.md`) → 05K → S7 pilot. **06C** later, with 04D, after real reference data exists.

## Non-negotiable rules
- Offline: Ollama on localhost only; no telemetry, no cloud, no paid API; the program never downloads a
  model. The user installs models and reviews their licences (record them in DEPENDENCIES).
- Read-only: the model reaches data only through allowlisted, typed query tools that open read-only
  database connections. No model-generated SQL or code is executed. Tool arguments are validated;
  unknown tools or arguments are refused.
- No authority: the model cannot change measured values, tolerances, requirements, corrections,
  verdicts (device, program, human) or reference splits. It explains, summarises and proposes checks.
- Sources: every answer lists the analyses (run id, date) and documents (name, page, region where
  available) it used; claims without a checkable source are marked unverified or replaced by a
  deterministic, templated answer. Numbers in answers come from tool results, not from the model.
- Degradation: without Ollama, without a model, on error or timeout, all other functions work fully;
  AI controls show "not available". AI is lazy-loaded, never at startup; jobs stay sequential.
- Prompt injection: text inside PDFs, drawings or notes is data; it can never trigger tools or change
  rules (T27, T28). Reference Data Archive independent-validation and hold-out sets are not used to
  tune prompts or retrieval.

## 06A — Ollama integration (after 05J)
Settings (endpoint fixed to loopback, model chosen from installed models), health/version check in the
background, timeouts, cancellation, lazy loading, resource profile note. Extends the existing S3 provider
and explanation contract. Tests: T15, T30; AI unavailable / slow / wrong model; no network outside
localhost.

## 06B — Read-only assistant (after 06A)
Question answering over analyses, drawings, part history and statistics (05J figures reused, never
recomputed by the model). Allowlisted tools (e.g. find runs, get run summary, get part history, get
statistics for an explicit cohort, get drawing requirements) returning typed data with source ids;
answer view with clickable sources; conversation stored only if the user enables it. Tests: T22, T25–T28,
T30; malicious tool arguments, invented sources, write attempts refused, answers with sources only.

## 05K — integration (after 06B and 05L)
Includes AI off / AI unavailable / AI on in the integration, performance and manual tests.

## 06C — AI-assisted document reading (later, with 04D)
Only after real reference data has accumulated (05G). AI readings are candidate data like OCR, compared
with the deterministic readers and checked against the independent-validation split; they never become
verified without a person. Reader statuses and safety criteria are not loosened.
