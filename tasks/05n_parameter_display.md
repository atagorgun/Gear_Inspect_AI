# 05N — Parameter display system (package P2, done 2026-12-23)

User decision 2026-12-23 (`docs/DECISIONS.md`), requirement R28.

## Scope
- No raw catalogue codes in front of people. Every parameter is shown with:
  - its symbol: correct case, Greek letters, real subscripts (`fHα` → f<sub>Hα</sub>);
  - its Turkish or English name.
- The tooltip carries:
  - a short description;
  - the group;
  - the standard named on the report sheet (no edition assumed);
  - the symbol printed by the device;
  - the catalogue id (for tracing only).
- Groups: profile, helix, pitch, runout, tooth thickness, dimension, other. The analysis detail lists
  rows grouped in this order and has a group column.
- One system for all outputs:
  - screens: analysis detail, drawing requirements, drawings page, reference archive, statistics,
    review dialogs;
  - Excel: rich-text subscripts, with the id kept in a machine column `parameter_id`;
  - AI text shown to people;
  - statistics.
- The standard of the report and the device's own symbol are kept. When the device printed a different
  symbol, it is shown next to the catalogue symbol ("cihazda: …"). No report is forced into one
  standard edition.
- Database ids, snapshots and the AI's input are unchanged:
  - the model still receives and writes ids, and the validators check the ids;
  - only the text shown to a person is translated (`notation.humanize`);
  - the AI quality checks recognise the shown label as the same parameter (`notation.with_named_ids`).

## Not changed
- Frozen readers, the decision engine and the parameter catalogue
  (`parameters.py`: ids, printed symbols, names, standards).
- No migration and no new dependency (openpyxl rich text is part of the existing openpyxl).

## Delivered
- `src/gearinspect/domain/notation.py`: segments, groups, descriptions, `view`, `sort_key`,
  `plain_label`, `inline_label`, `humanize`.
- `src/gearinspect/ui/param_display.py`: plain text, HTML, tooltip, `SymbolDelegate`.
- `docs/PARAMETER_DISPLAY.md`: the engineer review sheet.
- Tests: `tests/test_p2_display_layers.py`, plus updated Excel and AI display assertions.

## Open (engineer review)
- Names, descriptions, groups and notation wait for a gear engineer (`engineer_reviewed=False`).
- Unconfirmed items (Kon, MfHβ, GAMA Cα, Vαf) stay uninterpreted until their meaning is confirmed from a
  source.
