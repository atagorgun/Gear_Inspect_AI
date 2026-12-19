# 05E — Analysis list: filters, search, sort, paging, three verdict cards, archive

Part of `tasks/05_ui_and_data_management.md`. No reader, OCR, evaluation or migration change.

## Scope
- The Analyses page lists **every** run (before 05E only the 50 newest). The list is built from light
  columns (`Repository.run_index_rows`: no snapshot is parsed) and filtered, sorted and paged in Python
  (`app/analysis_list.py`), so 10 000 runs filter well below one second (T45).
- Search box (file name, part code, revision, label, vendor, run id; every word must match) and a
  collapsible filter panel: date range (UTC date as listed), part (or "not linked"), vendor (or "not
  recognised"), program / device / human verdict, with or without drawing, real or synthetic, label,
  archived (hide / show too / only) and "latest of each correction chain only". "Clear filters".
- Sorting by clicking a column header (again: reverse); pages of 200 rows with ‹ › and "N of M".
- Detail: three separate cards **Device | Program | Human**, each exactly as stored; the drawing
  verdict is shown as a separate line of the program card (separate scope). Existing tabs plus a new
  "Record history" tab (runs and corrections of the chain, part links, labels, archive records).
- Labels: "Labels…" ticks existing labels or adds new ones; labels belong to the whole correction
  chain, are append-only ADD/REMOVE records with the self-reported name and never affect a verdict.
- Archive: "Archive…" / "Restore…" with name and mandatory reason; hides the whole correction chain;
  nothing is deleted or changed (T47). The same logged archive is added to the parts library and the
  drawings page ("Show archived too"), closing the gaps noted in 05C/05D. Archiving a part or a drawing
  changes none of its links, readings, values or analyses.
- Opening an analysis from elsewhere (home, parts library) clears filters it does not pass so the run
  is always visible.

## Not in scope
Recording a human disposition (only PENDING exists; the card says so), archive of notes (notes stay
append-only), dark theme or visual redesign (05L).

## Acceptance (tests: `tests/test_05e_analysis_list.py`)
Index rows equal stored verdicts; every filter; search; sort and paging; archive of a chain (reason and
name required, logged, restorable, snapshots unchanged); labels (chain-wide, case-insensitive, logged,
snapshots unchanged); record history; 10 000-run filter under one second; UI flows (filter panel,
search, sort toggle, cards, archive and labels, reveal of a filtered-out run); archive of parts and
drawings from their pages.
