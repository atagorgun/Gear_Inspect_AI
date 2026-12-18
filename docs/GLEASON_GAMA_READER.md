# Gleason GAMA report reader (Task 04B) — CANDIDATE

Module: `src/gearinspect/parsers/gleason_gama.py`, `PARSER_VERSION = "04b0.1-candidate"`.
Status: **candidate, not production-validated.** The only real sample (one page of a
manufacturer whitepaper, four reports) is development data: it comes from a single document,
so it is not independent production validation. No values are recorded in this file.

## Recognition (layout only)
- A vendor name or logo is never used. A document that only mentions the name (article,
  catalogue) is `UNKNOWN_LAYOUT`.
- A GAMA report is a **block** anchored at its `PART NUMBER` field that also holds
  `PART NAME`, `SERIAL #` and `UNITS` header fields, plus a recognised section:
  - `GAMA_STANDARD_INVOLUTE`: the standard table (below);
  - `GAMA_ADV_WAVINESS`: advanced waviness / sinusoidal analysis (order/amplitude lists,
    "Sinusoidal Analysis" charts) — recognised and kept apart, **not evaluated**;
  - any other section: `GAMA_SECTION_NOT_SUPPORTED`, no values.
- Block extent: from its anchor to the next anchor to the right / below. Text printed more
  than 1.6 × the header print height inside that area is the surrounding article and is
  ignored (a software heuristic, not an engineering value).
- Document layout: `GLN-GAMA-STD-INVOLUTE` when at least one standard table is found,
  otherwise `GLN-GAMA-ADV-WAVINESS` when only waviness sections are found.
- Several reports on one page: each block is a `SubReport` (`ReportInfo.sub_reports`) with
  its own id, page, region, part number, part name, serial number, date, time, operator,
  unit text and software version, all as printed. Every observation carries the id of its
  report (`Observation.report_id`). The document-level `part_number_raw` is set only when
  every report prints the same part number. A warning `GLN_MULTIPLE_REPORTS_IN_DOCUMENT`
  marks that the document-level aggregate spans several reports (and possibly several parts).

## Standard involute table
- Header row, left to right: `TOL | m | Q | teeth … | (symbol column) | teeth … | Q | m | TOL`.
  Columns are taken from the x-coordinates of this row; values are assigned to the column
  whose range (half-way between column centres) holds them. A value reaching over a
  neighbouring column centre is not attributable (warning). Line order alone is never used.
- The tolerance headers are recognised by the letters `TOL` (in the sample they are printed
  over another word); without both TOL headers, values are read without bounds
  (`GLN_TOLERANCE_COLUMN_NOT_FOUND`).
- Flanks: the heading above the table must have `LEFT` left of and `RIGHT` right of the
  symbol column, and exactly one of `INVOLUTE` / `LEAD`. Only `INVOLUTE` is read; a `LEAD`
  table has not been seen in a real sample and is reported `GLN_SECTION_NOT_SUPPORTED`.
- Tooth numbers: the labels of the header row (the left flank prints them in descending
  order). Repeated labels on one flank leave the tooth unverified (`tooth = None`).
- Rows (symbol in the symbol column):

| Printed | Parameter id | Form | Value kind |
|---|---|---|---|
| `fHα` | `G_FH_ALPHA` | per tooth + mean column | signed deviation |
| `Fα` | `G_F_ALPHA` | per tooth + mean column | magnitude |
| `ffα` | `G_FF_ALPHA` | per tooth + mean column | magnitude |
| `Cα` | `G_C_ALPHA` | per tooth + mean column | unknown (crowning presumed, **not confirmed**) |
| `fHαm` | `G_FH_ALPHA_M` | one value per flank | signed deviation |
| `Vαf` | `G_V_ALPHA_F` | one value per flank | unknown (**meaning not confirmed**) |

  The sheet names no standard, so these ids are separate from the DIN 3962 ids of the
  Klingelnberg sheets although the symbols look the same. Unknown symbols are reported
  (`GLN_ROW_SYMBOL_UNKNOWN`) and skipped.
- Per-tooth values get scope `TOOTH` and the row's TOL of that flank. The `m` column is
  kept as scope `MEAN` **without** a bound (which limit applies to the mean is not printed).
  Single-value rows get scope `FLANK_SUMMARY` and the row's TOL. A `Q` cell is stored as the
  printed grade (`measured_grade`), never as a value.
- A cell with more than one token, or a single-value row with several values on one flank,
  is withheld (`GLN_CELL_AMBIGUOUS`), never guessed.

## Tolerances
Only the report's TOL column. `lo/hi` → two-sided interval; `/hi` → upper only; `lo/` →
lower only; a single non-negative number for a **magnitude** parameter → upper only
(permissible maximum). A single number for a signed parameter, `lo > hi`, or anything else is
not read (no bound, `GLN_TOLERANCE_NOT_READ`). No tolerance means no nominal verdict.

## Numbers and units
Point or comma decimals and the Unicode minus are accepted. Only micrometre sheets
(`UNITS : METRIC (μm)`) are read; for any other unit text the values are kept raw with
`UNIT_NOT_SUPPORTED` and no value or bound (no unit is guessed).

## Evaluation
The reader produces candidate observations only (verification `CANDIDATE`, device verdict
`UNKNOWN`, coverage not verified), so the program verdict is never an automatic OK. A value
inside its printed tolerance is nominally OK even when the part is "noisy": waviness
analysis is a separate section and never changes the standard profile check. Values without
a tolerance stay without a nominal verdict.

## Secondary fixtures (safe rejection)
The Torino thesis figures are scanned images of a different chart/table layout
("Gear Profile/Lead", "PROFILE / LEAD" charts) and are not GAMA reports: they stay
`UNKNOWN_LAYOUT` / OCR-only, with no values. Catalogue, article and academic table fixtures
are not recognised.

## Open questions (not taken as fact)
- Meaning of `Q` column entries (empty in the sample), `Cα`, `Vαf`, and the word printed
  together with `TOL` in the header.
- Which limit, if any, applies to the `m` (mean) column.
- LEAD (helix) tables, pitch/runout pages and non-metric sheets: not seen in a real sample.
- Independent production validation with GAMA reports from other sources (Task 04D).
