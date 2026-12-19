# 05F — Batch import queue

Part of `tasks/05_ui_and_data_management.md`. No reader, OCR, evaluation or migration change.

## Scope
- New analysis page, section "Batch import (several files or a folder)": "Add files…", "Add folder…"
  (searched recursively, PDF only, name order; a folder with more than 5000 PDFs is refused), mode,
  "Start queue", "Cancel queue", "Retry failed", "Remove finished"; table File / Detected kind / Status /
  Result. Dropping several files or a folder on New analysis (or several PDFs on Home) adds them to the
  queue without starting; one dropped PDF is still selected for a single analysis.
- Modes: **Store and classify (no reading)** — the original is stored once (content hash; a file imported
  before is reused, T11), its kind (measurement report with layout, drawing, image only, not recognised)
  is detected from the text layer only; no value is read, no OCR, no analysis. **Store and read** —
  reports are analysed exactly as on New analysis, drawings read exactly as on the Drawings page; every
  analysis stored separately; the same content again gives a new analysis reusing the stored original (T11).
- Strictly sequential, in a background thread; the header shows "Batch n/N: stage". A single analysis
  and the queue never run at the same time.
- Cancel: the running file stops through the pipeline's own cancellation (nothing partial is saved, T31);
  files not started are marked "not started"; "Retry failed" re-queues failed and cancelled files.
  One broken file is marked failed (INTERNAL_ERROR) and the queue goes on.
- Double-click on an analysed file opens it on the Analyses page.

## Not in scope
Persistent queue across restarts; OCR in store-only mode; automatic part linking of batch runs;
Reference Data Archive metadata (05G uses this queue).

## Acceptance (tests: `tests/test_05f_batch.py`)
Folder collection and skipping; classification (report, synthetic drawing, gear-table drawing, table
without drawing features, image only, not a PDF); store-only keeps originals, no run, reuse (T11);
store-and-read for reports, drawings, duplicates (T11) and OCR-unavailable failures; cancel mid-file
and before start (T31) and retry; a broken file does not stop the queue; UI flow in the main window.
