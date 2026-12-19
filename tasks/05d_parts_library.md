# 05D — Parts library and part card

Part of `tasks/05_ui_and_data_management.md`. No reader, OCR or evaluation change.

## Scope (05D plan plus the user's additions of 2026-12-19)
- Sidebar group PARTS → "Parts library" (Ctrl+4; Drawings moves to Ctrl+5). Searchable list (part
  code, name, customer) with counts of revisions, linked drawings and linked reports.
- A part can be created by hand without any drawing or report. Only the part code is required;
  name, customer and a first revision are optional. A similar code is a suggestion that needs
  confirmation, never a merge.
- Basic part information: part code, name, customer (part level); gear type, internal/external,
  straight/helical teeth, normal module, number of teeth, normal pressure angle, helix angle,
  profile shift coefficient, face width, material, quality grade (per revision). Every field is
  optional; unknown stays empty. Values are kept as written (decimal comma accepted), with only
  geometric plausibility checks (positive length, angle below 90°, whole tooth count).
- Geometry and technical data belong to a revision; each revision has its own values and a separate
  group holds values whose revision is unknown. Values of different revisions are never mixed.
- Value states shown apart: entered by hand / read from a document (with the document) / entered on
  the drawing page; and separately "verified by <name>, <date>". A change creates a new value (the
  old one stays in the history) and needs a reason; a changed value is not verified until checked
  again; "Set unknown" needs a reason.
- Part card tabs: Summary (part information, counts), Revisions and technical data (requirements
  of the revision's drawings are listed with their drawing), Drawings, Measurement reports
  (device, program, human and drawing decisions in separate columns), Notes, History.
- From the card: "Start new analysis" (New analysis opens with the part shown; after the run is
  stored it is linked to the part and revision — refused, with a message, if the report's part
  number or revision differs) and "Upload drawing" (read, then linked; a difference needs
  confirmation and a reason). "Link report…" and "Remove link…" (reason) for existing reports.
- "Take values into revision…" from a linked drawing: preview first; only fields without a value
  are filled (READ, source = the drawing); a different existing value is shown, never replaced;
  conflicting, unreadable, transverse-plane or plane-unstated values are not taken.
- Comparison (05H) and statistics (05J) are not shown as tabs; the summary says they are not
  available yet.
- Migration `0007_part_card` (additive): `part_value_checks`, `part_notes`, append-only.

## Not in scope
Comparison, statistics, archive UI (05E), Excel part workbook (05I), reader changes.

## Acceptance (tests: `tests/test_05d_parts_library.py`)
Field catalogue and value checks; manual part without documents; revision separation and the
unknown-revision group; change with reason and history; manual / read / verified states;
notes; report link with part-number and revision mismatch checks; drawing value import never
overwrites; counts; migration 0007 additive and downgradable; UI flows (create, edit, verify,
set unknown, notes, search), upload from the card, start analysis from the card links the run
or refuses a report of another part.
