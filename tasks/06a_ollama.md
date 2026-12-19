# 06A — Ollama integration

Part of `tasks/06_local_ai.md`. No reader, OCR, evaluation, migration or dependency change. Extends the S3
provider (`ai/ollama.py`, stdlib `http.client`, loopback only) and the explanation contract.

## Scope
- Settings (Settings page, "Local AI"):
  - endpoint restricted to loopback (unchanged);
  - text and vision model chosen from the models installed in the local runtime (filled by the check;
    cloud models never listed; the saved model stays listed while the runtime is off);
  - time limit 10–600 s;
  - idle unload: right after each answer / 5 / 15 / 30 min (Ollama `keep_alive`);
  - resource note: the chosen model's size, parameters and quantization as reported by the runtime,
    the hardware profiles from ARCHITECTURE.md (estimates), licence reminder, lazy loading.
- Out-of-range or malformed values in `settings/ai.json` fall back to defaults (AI stays off when the
  file is malformed); the service refuses to save them.
- Health/version check: background thread; once on the first opening of Settings when AI is on, and on
  "Test connection". Nothing is contacted or loaded at program start (T30).
- Cancellation: the Analyses page "Explanation" button turns into "Stop explanation" while it runs;
  stopping closes the request and changes nothing. A time-out falls back to the fixed templates (T15).
- The Settings page scrolls vertically (it no longer needs a tall screen).

## Not in scope
Assistant/chat (06B), model download or installation, non-Ollama runtimes, GPU detection, a status-bar
AI indicator.

## Acceptance (tests: `tests/test_06a_ollama.py`, updated `tests/test_ui_s3.py`)
Bounded settings; time limit and idle unload reach the runtime; slow / not-installed / cloud model fall
back and analysis and Excel keep working (T15); no request at startup, one lazy check (T30); settings page
saves the limits; a running explanation can be stopped.
