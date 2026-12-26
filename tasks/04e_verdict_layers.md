# 04E — Verdict layers and decision rule visibility (package P2, done 2026-12-23)

User decision 2026-12-23 (`docs/DECISIONS.md`, item 2), requirement R29.

## Scope
- The analysis detail shows four separate cards:
  1. the device verdict, as printed;
  2. the program verdict on the report limits;
  3. the program verdict on the drawing requirements, shown as "—" with "not evaluated" when no drawing
     is attached;
  4. the human disposition.
- Nothing is combined into one verdict.
- Each measurement keeps its own OK/NOK (the engine already evaluates each row alone; a missing value
  never turns another row into review). The program card counts them, e.g. "2 UYGUN (OK) · 1 UYGUN
  DEĞİL (NOK)".
- When critical data is missing, the layer is shown as **EKSİK** (incomplete; the engine's
  INSUFFICIENT_DATA). An overall OK stays impossible while a critical item is missing, unverified or
  conflicting (CLAUDE.md rule 4, unchanged).
- A text panel above the report-limit rows names:
  - the overall state;
  - missing mandatory measurements and unverified coverage;
  - unverified, conflicting and not-comparable rows (parameter, tooth, flank);
  - the drawing layer's own gaps;
  - the decision rule and its version (nominal comparison: uncertainty not used);
  - how many values carry a sourced uncertainty;
  - that unknown uncertainty is never zero;
  - that the company decision rule and uncertainty source are still open.

## Not changed
- Decision engine, aggregation, verdict codes, stored snapshots.
- `app/verdict_layers.py` only reads a stored snapshot. Its overall state uses the same rule as
  `AnalysisRun.overall_verdict`, and a test checks this for every synthetic scenario.
- Correction options and engineering evaluation stay in 06D.
- No migration and no new dependency.

## Delivered
- `src/gearinspect/app/verdict_layers.py`: layers, counts, named rows, rule, uncertainty.
- `ui/common.py`: `layer_verdict_text`, `layer_counts_text`, `layers_text`.
- `ui/history.py`: four cards and the report-layer panel.
- Tests: `tests/test_p2_display_layers.py`.

## Open
- The company decision rule and the uncertainty source (ROADMAP: needed before any guard-band rule is
  used).
- The Excel presentation of the layers comes with the Excel redesign (05O).
