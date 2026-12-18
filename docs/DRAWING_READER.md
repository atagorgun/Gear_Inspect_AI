# Gear drawing reader (Task 04C, `04c0.1-candidate`)

Reads the gear data of real technical drawings into **candidate** values for a person to
review. It does not decide conformity, does not release parts and does not link a drawing to
a measurement report by itself. Status: candidate; production validation is open (Task 04D).

Code: `parsers/drawing_gear.py` (recognition, rows, tables, OCR consensus, captions),
`parsers/gear_values.py` (labels and value text), `domain/gear_data.py` (key catalogue,
corrections, consistency check, report comparison), `app/drawings.py` (corrections and
confirmations as new runs), `ui/history.py` (gear data tab), `reporting/excel.py` (sheet 02).

## Data model (backward compatible)

`DrawingInfo` gains four optional fields that are left out of the JSON when empty, so older
snapshots stay byte-identical: `sheets`, `gear_data`, `conflicts`, `part_name_raw`.

* `DrawingSheet` — one drawing in the document: page, index on the page, region, label (for
  example the figure caption under it). Several drawings on one page are separate sheets and
  their values are never mixed.
* `GearDataField` — one value: key (see `GEAR_KEYS`), sheet, section (title block, gear table,
  general notes, dimension, caption), **origin** (read from the drawing, calculated by the
  program, entered by a person), read state, raw label/value/unit as printed, value in a
  canonical unit or text value, reference plane (normal / transverse / not stated), tolerance
  kind and raw tolerance text, printed deviations, resulting absolute limits (source: drawing
  requirements), fit code, standard text, verification state, confidence, evidence (document,
  page, region, raw text, method), all OCR readings, notes, `derived_from` (calculated values),
  and `supersedes`/author/reason/time (person's entries).
* `DrawingConflict` — kind (`SOURCE_DISAGREEMENT`, `OCR_DISAGREEMENT`, `GEOMETRY_INCONSISTENT`,
  `DUPLICATE_VALUE`, `TOLERANCE_DIFFERENCE`), the fields involved and a detail text. Conflicts
  are listed, never resolved by the program.

Supported keys: part number, part name, revision, gear type (spur/helical/bevel) and body
(internal/external), number of teeth, module and pressure angle (normal/transverse), helix
angle and hand, profile shift coefficient, face width, pitch/outside/root/base/bore diameters,
dimension over pins or balls and pin/ball diameter, span dimension and number of teeth spanned,
tooth thickness, chordal thickness and height, quality grade with its standard text, general
tolerance, material, hardness, heat treatment, surface roughness, units. Not every key is read
from every drawing; what is not read stays absent (never zero-filled).

## Recognition

A document region is a drawing only if **both** hold:

1. a gear data table: at least three stacked label rows recognised by the label dictionary
   (English, German, Turkish; accents, `ß`, dotless `ı` and punctuation normalised); and
2. at least one drawing feature outside the table: a section-view label (`A-A`), a view scale
   in parentheses (`(2:1)`), or title-block words including at least one word only a drawing
   title block carries (drawn, approved, revision, …).

Gear parameters mentioned in article text, a measurement report or a catalogue table are
therefore not a drawing. These rules were tuned on the development fixtures (see below).

## Reading

* Text layer first (pdfplumber words split at font changes). Rows are formed by clustering
  word centres; a value is the run of words to the right of a recognised label.
* Small symbol fonts (at most three glyphs, no digits, more than one font on the page): a glyph
  right after a label is taken as a diameter mark (`SYMBOL_GLYPH_ASSUMED_DIAMETER`), after a
  number as a degree mark (`SYMBOL_GLYPH_ASSUMED_DEGREE`). Both are noted on the field.
* Drawings that are images: the reader renders the page at 600 dpi and reads each image region
  four times (page OCR in two segmentation modes, cell crops at two scales). Equal readings give
  `AGREED`; one usable reading gives `SINGLE_READING`; different readings give `CONFLICT` with
  **no value** and an `OCR_DISAGREEMENT` conflict. Unparseable readings are ignored, not voted.
  Without OCR the drawing is rejected as `DRAWING_OCR_UNAVAILABLE` (fail closed).
* `READ`, `AGREED` and `SINGLE_READING` are read states only. Every such value has the
  verification state `CANDIDATE`; no read state, OCR agreement or confidence verifies a value.
  A value becomes `HUMAN_VERIFIED` only when a person confirms it (name and reason recorded,
  new run). `SINGLE_READING` is shown with its own label in the gear data tab and in Excel so
  the user can see that only one OCR reading supports the value; the read state is kept after
  confirmation.
* Numbers: decimal point or comma (`DECIMAL_COMMA`), Unicode minus, degree sign variants
  (`DEGREE_SYMBOL_VARIANT`), `Ø`/`⌀` marks. A length without unit takes the drawing's *Units*
  row (`UNIT_FROM_UNITS_ROW`); a module without unit is taken as mm (`MODULE_IN_MM`); an angle
  without unit or symbol is `UNIT_UNKNOWN` (no value). Malformed numbers and unknown suffixes are
  `UNREADABLE`.
* Figure captions (text line starting *Figure / Fig. / Abbildung / Abb. / Şekil / Resim* right
  below an image drawing) are stored as `CAPTION` fields: document text, not drawing values. A
  module or tooth count mentioned there that differs from the table gives `SOURCE_DISAGREEMENT`.
* Diameter dimensions on the views are stored as `diameter_dimension` with
  `NOT_ASSIGNED_TO_A_GEAR_PARAMETER`; the reader does not guess which parameter they are.
* Full GD&T symbol and view dimension reading is out of scope for this prototype.

## Tolerances

Symmetric `±`, asymmetric `+a/−b`, `max`/`min`, limit dimensions `a … b`, fit codes (`H7`,
`h6`: stored raw, `FIT_CODE_NOT_EVALUATED`, no limits), and general tolerance notes (stored with
`ToleranceKind.GENERAL` and `NOT_APPLIED_TO_GEAR_DEVIATIONS`; never applied to profile, helix
or pitch deviations). A general tolerance standard (for example an ISO 2768 class) is kept as
text; no numeric limits are derived from it. Nominal, printed deviations and limits are separate
fields; measured values never enter a drawing field.

## Calculated values and consistency

Only one relation is used: pitch diameter = module × number of teeth, and only when the drawing
itself states a spur gear or a helix angle of 0. A printed pitch diameter that does not match
gives `GEOMETRY_INCONSISTENT` (both values stay as read). If no pitch diameter is printed, a
`CALCULATED` field is added with `derived_from`; it is never shown as read. Caption values are
not used.

## Corrections and confirmations

* **Correct** (also *add a missing value*): a person enters the value as text; it is parsed by
  the same rules (unparseable text is refused). A new `USER_ENTERED` field supersedes the read
  field, which stays in the snapshot. Calculated values and captions cannot be corrected.
* **Confirm**: a `HUMAN_VERIFIED` copy of a read value supersedes the candidate.
* Each decision creates a new immutable run and is logged in the append-only
  `requirement_reviews` table (`GEAR_DATA_CORRECTION` / `GEAR_DATA_CONFIRMATION`; no migration).
* When the same drawing document is read again, a decision is applied again only if the
  reading it replaced is unchanged (signature check); otherwise the new reading stays.
* Names are self-reported (no login).

## Measurement report integration (prepared, not automatic)

`compare_with_report(info, observations, identity_confirmed=...)` returns nothing unless a
person confirmed that drawing and report belong to the same part. With confirmation, linked
quantities (currently dimension over balls ↔ report `MDK`) with different nominal or limits give
`TOLERANCE_DIFFERENCE` conflicts for display. No part conformity is decided here.

## Development results (not independent validation)

The reader was developed and tuned on the same four drawing fixtures it is measured on, so the
numbers in `docs/REAL_DATA_VALIDATION.md` (Task 04C section) are development results only.
Independent drawings are needed (Task 04D, `docs/KLN_OPEN_ITEMS_04D.md`).
