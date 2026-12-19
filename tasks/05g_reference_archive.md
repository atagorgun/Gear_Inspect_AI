# 05G — Reference Data Archive

Part of `tasks/05_ui_and_data_management.md`. No reader, OCR or evaluation change. Migration 0008
(additive, downgradable). The archive never changes a run, a verdict or a part.

## Scope
- Sidebar DATA → "Reference data": upload box (the 05F queue in "store and classify" mode by default;
  "store and read" is available), search and filters (set, document type, declared label), list (file,
  type, part/revision, set, declared label, number of verified values, "possibly the same document"),
  detail tabs Document / Group and set / Values / Seals, ZIP export of the listed documents.
- Bulk upload with no mandatory field except the self-reported name for the records. Every stored or
  read file is registered once per content hash (a file already in the archive is reported, not added
  twice). Registration runs in the queue worker.
- Optional metadata (new row per change): document type, vendor/template, part number, revision, source,
  licence/permission note, declared OK/NOK label. The label is metadata only (T48).
- "Possibly the same document": same file name (ignoring case, copy markers like "(2)") or same size
  with a different hash; shown as a note, never merged.
- Groups: every document starts in its own group. "Put in the same group" (related document, repeat
  measurement, possibly the same document) joins the two whole groups; the reason is logged.
- Sets (splits) per group: Unassigned → any; Independent/Hold-out → Development with a reason, logged and
  irreversible; Development → Independent/Hold-out refused; Independent ↔ Hold-out and back to Unassigned
  refused; groups in different sets cannot be joined (T41, T42).
- Values in three layers: reader output (copied from the latest original analysis run of a report or
  the latest drawing reading, with the reader version and run id), corrections, verified reference
  values (verifier, date, reason required). Clearing a slot appends a row. Numbers need a decimal point
  (never guessed). Blind entry: for groups in Independent or Hold-out the reader layer is hidden.
- Seals: hash manifest (SHA-256 of a canonical JSON of item id, document hash, group and verified values)
  per set; "Check selected seal" lists documents added, removed or changed since.
- ZIP export into a local folder chosen by the person (written as `.part`, renamed when complete):
  `files/NNNN_<name>.pdf`, `manifest.csv`, `expected_measurements.csv` (verified values of reports;
  rows without a page are skipped and listed in `export_info.json`), `expected_drawings.csv` (verified
  drawing columns), `values.json` (all layers with author, date, reason, reader version),
  `export_info.json` (format, application version, counts, seals of the exported sets). CSV text cells
  that would start a formula are written as text. The package is read by
  `tools/real_data_validation.py`, which now also accepts software parameter ids as reference names.
- First-page thumbnails cached in `derived/thumbnails/<sha256>.png`, capped at 50 MB (oldest removed).

## Not in scope
Model training, upload, cloud; automatic merging; reading or OCR from the archive page (use "store and
read" or New analysis / Drawings, then "Take reader output"); archive of archive entries; editing the
validation tool's printed-name maps.

## Acceptance (tests: `tests/test_05g_reference_archive.py`)
Split rules and joins (T41, T42), value validation, dedup and optional metadata, declared label leaves
every verdict unchanged (T48), append-only triggers, three layers incl. reader import from a report and a
drawing, blind display, seals, possible duplicates only flagged, ZIP export read by the validation tool
(row MATCHED), thumbnail cache cap, queue registration in the worker, UI flow, migration 0008 additive
and downgradable.
