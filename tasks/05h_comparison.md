# 05H — Drawing ↔ report comparison

Part of `tasks/05_ui_and_data_management.md`. No reader, OCR, evaluation or migration change. Nothing is
written: the comparison is computed when shown.

## Scope
- Part card tab "Comparison": choose one read drawing and one measurement report that are linked to the
  part (the person's confirmation that they belong together). A pair not linked to the same part is
  refused (`NOT_SAME_PART`), never guessed from part numbers.
- Rows (`domain/comparison.py`, no verdict): identity — part number and drawing revision as printed, and
  the revisions of the two part links; linked quantities — gear data the report measures under a known
  parameter (`gear_data.REPORT_LINKS`, nominal and limits); requirements — each drawing requirement
  (with the person's confirmations applied) against the report limits of the same parameter id and a
  compatible flank, grouped by flank and report limits; report limits that no requirement names.
- Status per row: same / different (conflict) / only on the drawing / only in the report / not
  comparable, with reasons. Not comparable: a part number or revision missing on either side (T43, never
  "latest revision"), different value kind or method, no drawing limit, the same printed symbol under
  different parameter ids (T44). Unconfirmed drawing requirements are compared but marked.

## Not in scope
A verdict, resolving a conflict, a separate sidebar page (the comparison needs a part, so it lives in
the part card), Excel output (05I).

## Acceptance (tests: `tests/test_05h_comparison.py`)
Limits compared without verdict; unknown and different revisions flagged (T43); different definitions
not compared (value kind, method, same symbol with different ids) (T44); only-drawing / only-report rows;
same-part rule; part card tab.
