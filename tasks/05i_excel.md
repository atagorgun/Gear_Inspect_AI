# 05I — Excel extensions

Part of `tasks/05_ui_and_data_management.md`. No reader, OCR, evaluation, migration or dependency
change (openpyxl was already used). No workbook computes or changes a verdict.

## Scope
- Analysis workbook (`reporting/excel.py`): summary formatting only — bold, shaded header rows,
  header repeated on printed pages, landscape, fit to page width; verdict cells on sheet 01 get a
  light background chosen from the code at the end of the text (`[OK]`, `[NOK]`, `[REVIEW_REQUIRED]`,
  `[INSUFFICIENT_DATA]`). The text with its code is always written (colour is never the only signal).
  Sheet IDs 01–08, cell contents and the snapshot check (`verify_workbook`) are unchanged.
- Part workbook (`reporting/workbooks.py`, part card button "Part workbook…", interface language):
  P01 Part (notice: no verdict, report-only OK covers only that report's limits), P02 Values (every field
  of the part and of each revision; unknown written as unknown, never zero), P03 Drawings, P04 Reports
  (verdicts copied as stored, text + code, machine column `run_id`), P05 Gear data of every linked
  drawing (same columns as the analysis workbook sheet 02), P06 Comparison of every linked drawing ×
  report pair (05H rows; a pair without a reading is listed with the reason), P07 Notes.
- Filtered-list workbook (Analyses page button "Export list…", language chosen beside "Export to
  Excel…"): L01 every row of the filtered list (all pages, list order; verdicts text + code; machine
  columns `run_id`, `chain_root_id`), L02 the filter, counts and the note that rows are analyses, not parts.
- All three: text cells through the formula-escaping writer (T29), temporary file → re-open and check
  (the part's report ids / the list's run ids) → rename; no overwrite without the file dialog's question.

## Not in scope
Batch summary workbook, charts, statistics (05J), PDF output, a language choice on the part card.

## Acceptance (tests: `tests/test_05i_excel.py`)
Run workbook keeps sheet IDs and passes the snapshot check with the new formatting; part workbook has
gear data and comparison sheets, verdicts as stored, unknown values explicit (TR and EN, no missing
keys); empty part and refusals; formula-like part code, name, revision, note author, label stay literal
(T29); list export equals the filtered list; both UI buttons work.
