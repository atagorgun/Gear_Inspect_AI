# 05C — Standalone drawings page

Part of `tasks/05_ui_and_data_management.md`. No reader, OCR or evaluation change.

## Scope
- Sidebar group PARTS → "Drawings". Upload one or more drawing PDFs; each is stored once
  (content hash) and read with the existing drawing readers (synthetic format, 04C gear-table reader;
  both still CANDIDATE). A file read before is shown, not read again; "Read again" reads the stored
  original and adds a reading. Drawings used in analyses are listed too.
- Inspect: summary (reader, readings, part number / revision / name as read, gear type as stated,
  counts of candidate / confirmed / entered / open values, reader warnings), gear-data table,
  requirements table, evidence on the page image, history (readings, decisions, links).
- Correct and confirm on the page: same rules and dialogs as in an analysis; no run is created;
  decisions go to `drawing_reviews` (migration 0006) and are applied to every later reading and
  analysis of exactly that drawing. No verdict on this page.
- Link to a part and revision (`part_links`, object DRAWING): existing part or new part (similar
  code → confirmation, never a merge); revision unknown by default, existing, or new (READ only if
  exactly the text read, else ENTERED; never overwritten; no automatic latest). Mismatch between
  what was read and the choice needs confirmation and a reason. Unlink needs a reason.
- Run-attached flow unchanged: New analysis with a drawing and "Attach drawing" in Analyses work as
  before and now also register the drawing reading.

## Acceptance (tests: `tests/test_05c_drawings_page.py`)
Reading without a run; reuse and re-read; refused files; analysis registers the reading once;
pre-05C drawings listed and readable; page confirmations/corrections create no run, keep the reading,
carry into later analyses, and analysis decisions show on the page; refusals (author/reason,
calculated value, no gear data, already confirmed, non-candidate); link with read identity,
revision sources, mismatch confirmation, unlink history; migration 0006 additive and downgradable;
UI flows in TR/EN; main window entry.
