# 06B — Read-only assistant

Part of `tasks/06_local_ai.md` (after 06A). No reader, OCR, evaluation, migration or dependency change.

## Scope
- Sidebar page "Assistant" (ANALYSIS group, after Analyses):
  - scope: all analyses, or one part from the parts library;
  - question box (max. 500 characters); "Ask" turns into "Stop" while a question runs;
  - answer view (plain text; model output is never rendered as markup);
  - origin line (checked model answer or template, with the reason);
  - source list: double-click or Enter opens the analysis, part or drawing;
  - query log (which tools ran, which were refused).
- The page is disabled ("not available") unless local AI is on with a model chosen (06A settings).
  Opening it sends no AI request.
- Allowlisted typed tools (`ai/tools.py`), run by `app/assistant_data.py` on a **read-only** SQLite
  connection (`mode=ro` + `PRAGMA query_only`):
  - `find_parts`, `find_runs`, `get_run_summary`, `get_part_history`;
  - `get_statistics`: explicit cohort; `data` = REAL or SYNTHETIC is required. The figures are the 05J
    figures from `analytics/statistics.py` and are never recomputed.
  - `get_drawing_requirements`.
  Arguments are validated (types, ranges, lengths, enums, run-id format). Unknown tools or arguments are
  refused and logged. Results are bounded.
- Sources: the application gives every returned record an id (S1, S2, ...). Each id stands for an
  analysis (date, page, region), a part, or a drawing (page, region).
- Answer loop (`ai/assistant.py`):
  - the chosen scope is fetched by the application first;
  - the model may then call up to 4 tools and must answer with JSON (Ollama `format` schema).
- An answer is shown only if all of these hold:
  - it cites at least one source, and only ids that the tools returned;
  - every number in it occurs in the tool results or in the question;
  - every verdict word in it occurs in the data;
  - it contains no approval or release language.
- Otherwise the program shows a template built from the tool results, with every source. The same
  happens on a time-out, error or schema error, or when the tool budget is used up.
- Text from documents and notes reaches the model only inside the tool results, as quoted data.
- The conversation is not stored (no option, no migration). Only the last answer is kept on the page
  until the program closes.

## Not in scope
- Storing conversations; a cross-part statistics question beyond one part's cohort; Cp/Cpk.
- Answers without AI (the page is disabled); retrieval over standards (S7+).
- Write tools of any kind.

## Acceptance (tests: `tests/test_06b_assistant.py`; `test_ui_smoke` nav lists)
- Malicious or malformed tool calls are refused.
- The read-only connection refuses writes, including writes through the application's own code. The
  database file is byte-identical after the tools run.
- Tool figures equal the stored verdicts and the 05J statistics; reports are not pieces (T25);
  synthetic and real data are kept apart (T26).
- A grounded answer shows only its cited sources.
- These answers fall back to the template (T22, T28):
  - invented source ids;
  - ungrounded numbers;
  - verdict words that are not in the data;
  - approval language (TR and EN).
- Injected note text cannot trigger tools or change rules (T27).
- Tool budget, schema errors, time-out and cancellation behave as described.
- Without AI nothing is requested (T15, T30).
- End-to-end run against a fake runtime on 127.0.0.1 only.
- Page check: not available → available, template fallback, sources open the records, stop, TR/EN.
