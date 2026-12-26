# Report templates and the shared report vocabulary (Task 04F)

Status: **CANDIDATE**. The P65 template was made from ONE authorized sample sheet (an
annotated web image, not an original device printout). It is tested with that sample and with
synthetic sheets only. It is not production-validated; more real reports are needed
(user, 2026-12-24: continue with the existing samples and synthetic tests, without presenting
the result as production validation).

## Why

The user does not want a new reader written from scratch for every report layout
(2026-12-24). Ruled measurement tables are now read by one shared reader
(`parsers/template_reader.py` with `parsers/table_grid.py`). A layout is described by a JSON
template in `parsers/data/templates/`. The words a report prints are mapped to stable concepts
in one vocabulary, `parsers/data/report_terms.json`, per vendor and language.

The frozen readers (Klingelnberg DIN 3962/3965 in `parsers/klingelnberg.py`, Gleason GAMA)
are unchanged. Klingelnberg reports are read by the frozen reader first, then by the
Klingelnberg templates.

## Shared vocabulary (`report_terms.json`)

| Field | Content |
|---|---|
| `vendors.<vendor>.<lang>` | Printed forms of `title`, `section`, `flank`, `column` and `caption` concepts. |
| `units` | The unit read from a bracketed column header such as `[µm]`. OCR forms of the micro sign are listed; anything else stays unknown. |
| `symbols.roles` | Row symbols by role (`SLOPE_MEAN`, `SLOPE`, `TOTAL`, `FORM`), each mapped to a profile and a lead parameter id. The patterns are the frozen reader's own (a test keeps them equal). |

Matching works on a folded form: NFKC, case-folded, letters and digits only. It is exact, never
fuzzy.

The entries cover only Klingelnberg English (P65 sample) and German (the frozen reader's words,
kept in step by a test). Höfler and Wenzel get entries only when real sample reports exist
(user rule).

## Template format

See `klingelnberg_p65_profile_lead_en.json`. A template is validated strictly when it is
loaded; an invalid template stops the reader (fail closed).

| Key | Meaning |
|---|---|
| `page.title`, `page.require`, `page.min_require` | The title concept must be on the page, plus at least `min_require` of the required section and flank words (searched in the page OCR text). |
| `reading.gap_factor` | Blank gap, in units of the ink height, that separates two text groups in one cell. |
| `reading.marks` | Lower-case marks printed after a value, for example `x`. They are split off and kept as notes, and are not evaluated. |
| `reading.ocr_languages` | Tesseract language data for the report language. |
| `reading.monospaced` | Values are printed in a fixed-pitch font. The glyph check then counts characters by pitch. |
| `columns` | Column roles left to right: `LABEL`, `L_EXTRA`, `L_TOOTH`, `LIMITS`, `R_TOOTH`, `R_EXTRA`. |
| `header` | Column-header concepts over their column spans, and the unit they must show. |
| `mean_row` | Cell spans of the mean rows: mean value, auxiliary text and limit cell. |
| `limits` | How many values the limit cell holds, and how they apply. Only `ONLY_WHEN_EQUAL` exists. |
| `tooth_labels.caption` | Caption concept printed beside the tooth numbers above a table. |
| `tables` | Section, whether the table has a header row, and its rows: role, kind (`MEAN` or `TEETH`) and limit form (`TWO_SIDED` or `UPPER`). |
| `not_evaluated` | Printed items that are deliberately not used, each with the reason. |

`expected_values()` is the number of value cells per page. It is stored as
`ReportInfo.expected_values` and is the denominator of the reading coverage.

## How values are read (unchanged safety rules)

- A value is used only when the existing consensus rule (`ocr.cells.consensus`) accepts it:
  at least three agreeing readings that also match the glyph skeleton.
- Every cell the template expects becomes an observation. A cell that was not read has no
  value and an explicit `read_state`, and is never zero. The read states are `UNREADABLE`,
  `CONFLICT`, `BLANK_EXPECTED_VALUE`, `NO_TEXT_GROUP`, `MULTIPLE_TEXT_GROUPS`,
  `NOT_A_NUMBER`, `UNIT_NOT_READ`, `COLOUR_INK_IN_CELL` and `ROW_COLUMNS_MISMATCH`.
- A limit is used only if both printed limit values were read, are equal, have the template's
  form (`±n` for `TWO_SIDED`, a non-negative number for `UPPER`) and the header unit was read.
- A tooth number is used only when the cell reading and the page OCR word at the same place
  agree. On the sample, the cell reading alone read a "1" as "2" unanimously.
- All values are OCR candidates and wait for verification. AI does not read or change values.

## Colour annotations (user point 8)

Coloured pixels (HSV saturation) are removed only from two copies: the structure image, used
to find rulings, and the working image, used to read text.

- In the structure image, a ruling covered by an annotation is bridged where ruling ink
  continues on both sides.
- In the working image, coloured pixels are removed only outside cell interiors.
- Coloured ink inside a cell is never removed: the value stays and the cell is flagged
  `COLOUR_INK_IN_CELL` for review. A device may print a value in colour.
- The stored original page and the evidence image are never changed. A test checks this.

## Image quality (user point 5)

`parsers/image_quality.py` judges three measurements together:

- the real character height and the number of character shapes in the stored image;
- the ruled-table rows found;
- the page OCR confidence and the share of plausible words.

The DPI value in the file is not used. `INSUFFICIENT` is given only when the characters are not
resolved AND no table is found AND the OCR result is poor. Small characters alone give `LOW`:
the reading goes on with a warning.

The Tesseract documentation ("Improving the quality of the output", section on rescaling,
tesseract-ocr.github.io/tessdoc/ImproveQuality.html) says accuracy falls off below an
x-height of about 10 px and that smaller text is largely lost. The thresholds (6 px, 50
character shapes, 3 table rows, confidence 0.60, word share 0.30) are engineering choices checked
on the three sample files:

| File | Char px | Shapes | Table rows | OCR conf. | Result |
|---|---|---|---|---|---|
| P65 sample | 6 | 610 | 19 | 0.48 | LOW: read, with a warning |
| Gleason thumbnail A | 5 | 16 | 1 | 0.41 | INSUFFICIENT |
| Gleason thumbnail B | 5 | 13 | 1 | 0.38 | INSUFFICIENT |

No generative resolution enhancement is used (user decision 2026-12-24).

## Read outcomes

| Situation | Code | Run saved |
|---|---|---|
| No reader of the brand recognises the layout | `UNKNOWN_LAYOUT`, shown as "Desteklenmeyen rapor şablonu" | no |
| Image too poor to read (see above) | `IMAGE_QUALITY_INSUFFICIENT` | no |
| Page image without OCR engine | `OCR_UNAVAILABLE` | no |
| Layout recognised, measurement table not found or not read | `TABLE_NOT_FOUND` | no |
| Layout of another brand | `BRAND_MISMATCH` (also for OCR text) | no |
| Table read, some cells not read | partial run, counts and coverage shown | yes |

`JobOutcome.diagnostics` gives stable per-layout and per-page reasons, for example
`KLN-P65-PROFILE-LEAD-EN:TITLE_NOT_FOUND` or
`IMAGE_QUALITY:p1:INSUFFICIENT:char_px=5:...`. They are shown as the tooltip of the failure
message.

## P65 sheet: meaning of the printed items (user point 4) and sources

The parameter names were confirmed by the user (2026-12-24) and match the GearKo P26 case study
(gearko-tw.com, "Klingelnberg P26" news item):

| Symbol | Meaning |
|---|---|
| fHαm | mean profile slope deviation |
| fHα | profile slope deviation |
| Fα | total profile deviation |
| ffα | profile form deviation |
| fHβm, fHβ, Fβ, ffβ | the lead (helix) equivalents |

**Limits.** "±32" in the fHα row is used as a two-sided limit, and "45" in the Fα and ffα rows
as an upper limit. Each is printed twice in one limit cell, once per flank, and is used only
when both prints are equal. Which of two different values belongs to which flank is not
documented, so different values are not used.

The layout supports this reading. Signed rows (fH) carry "±", magnitude rows (F, ff) carry a
plain number, and the catalogue gives F and ff as non-negative magnitudes. No maker document
was found that states it.

The limit numbers on the sample are printed in a sans-serif font, while the values are
monospaced. The web image may have been edited, which is one more reason the template is only
a CANDIDATE.

**Not documented, so not used in any decision.** Searched sources: Klingelnberg brochures and
P-series pages, the GearKo P26 case study, the Nidec gear chart column
(nidec.com, "cutting-tool-gearchart"), Gear Solutions articles, the DIN 3962 listing
(GlobalSpec), VDI/VDE 2612 and ZEISS gear-measurement material. None of them defines these
columns of this sheet:

| Item | Observed on the sample (arithmetic only, not a maker statement) | Use |
|---|---|---|
| `x` after a value | marks the largest absolute value per row and flank in every row of the sample; not an out-of-limit mark (a marked value lies inside the ±limit) | note only |
| `V n` in the mean rows | equals max − min of the three tooth values in all four mean rows | note only |
| mean value | equals the mean of the tooth values in all four mean rows | read as the printed fHαm/fHβm value; not recomputed |
| Quality, Qual | no values printed on the sample | not read |
| two values in one limit cell | assumed to be left and right flank | used only when equal |

## Adding a template

1. Add the new printed words to `report_terms.json`, only from a real report you have seen.
2. Write the template JSON (copy the P65 one). Keep `status` at `CANDIDATE`.
3. Add synthetic test sheets that copy the layout with invented values.
4. Compare against the real sample outside the repository, as in `tools/real_data_validation.py`.

Real reports and values derived from them never go into the repository.
