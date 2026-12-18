# Task 04 — real-data validation (2026-12-17)

Aggregate results only: no measured values, no document text, no images. The
validation package (`manifest.csv`, partial hand-checked references
`expected_measurements.csv` / `expected_drawings.csv`, 25 PDF fixtures from
public academic/catalogue sources) is read from a folder **outside** the
repository by `tools/real_data_validation.py`; its `results.json` (which
contains values) stays local.

> Note: the package was also uploaded by the user to `main` of this public
> repository (folder `Gear_Inspect_AI_Gercek_Test_Verileri/`, commits 4458cd3
> and 23136aa), although its own task file says not to publish PDFs or
> measurement CSVs because redistribution rights are not verified. No code,
> test or document added here references or copies those files. Removing them
> from public history needs a history rewrite of `main` — a user decision.

## How it was run

```
python tools/real_data_validation.py --data <package> --out <folder outside repo>
python tools/real_data_validation.py --data <package> --out <folder> --no-ocr   # OCR fallback check
```

Environment: Linux container, Python 3.12.3, Tesseract 5.3.4 with `eng`, `deu`,
`tur` (+`osd`) — the language data the application requires were present. The
real import → OCR → vendor detection → parser → evaluation path of the
application was used (`analyze_pdf`, `import_drawing`); nothing is generated
from fixture names or expected values.

## Result (after the fixes below)

| Group | Fixtures | Pipeline outcome | OCR | Rows in reference |
|---|---|---|---|---|
| 01 KTH (Klingelnberg DIN 3962 prints inside a thesis) | 12 | FAILED `UNKNOWN_LAYOUT` (vendor not recognised) | both pages OCR-read (`OCR_IMAGE_PAGE`), mean confidence 0.56–0.64 | 16 (pair8 gear_before) |
| 01 Klingelnberg bevel, DIN 3965 | 1 | FAILED `VENDOR_TEMPLATE_NOT_VALIDATED` (vendor recognised, reading blocked) | both pages, 0.72–0.74 | 28 |
| 02 Gleason whitepaper p.6 | 1 | FAILED `UNKNOWN_LAYOUT` (the "Gleason" logo is not text) | text layer, no OCR | 48 |
| 03 drawings | 4 | FAILED `DRAWING_UNKNOWN_LAYOUT` | DamenCNC text layer; Materials pages OCR-read, 0.53–0.76 | 37 fields (3 drawings) |
| 04 secondary (stress) | 7 | FAILED: 4× `UNKNOWN_LAYOUT`, 3× `VENDOR_TEMPLATE_NOT_VALIDATED` | 4 fixtures OCR-read | — |

Row-level comparison (denominator = 92 reference rows):

| Measure | Result |
|---|---|
| matched rows | **0 / 92** |
| not extracted (pipeline produced no observation) | 36 / 92 |
| unmapped parameter (no software parameter for the reference name, e.g. `fp max`, `fu max`, `Fp`, `Fp z/8`, `Fr`, `Rp`, `Rs`, `MdK`, `ffalpha`, runout) | 56 / 92 |
| critical errors: false OK, wrong value / flank / sign / unit | **0** |
| NOK rows caught | **0 / 8** |
| weak diagnostic — expected number appears as a word on the page | 58 / 92 (Gleason 48/48 text layer; KTH 9/16 OCR; bevel 1/28 OCR) |
| drawing fields extracted by a reader | **0 / 37** (weak token presence 11/37) |
| run time per fixture | 0.1–7.6 s (OCR pages ≈ 3 s each) |

Without an OCR engine (`--no-ocr`): the 12 KTH fixtures and 3 Torino fixtures
now report `OCR_UNAVAILABLE` and the 3 Materials drawings
`DRAWING_OCR_UNAVAILABLE` (before: `UNKNOWN_LAYOUT` / `DRAWING_UNKNOWN_LAYOUT`);
the image-only bevel report already reported `OCR_UNAVAILABLE`.

**Conclusion.** Every real fixture fails closed — no false OK, no wrong value —
but the application reads **none** of the real reports or drawings. Task 04
cannot be closed as "validated on real data": real vendor templates, real
drawing readers and the drawing geometry model do not exist yet.

## Fixed (synthetic regression tests in `tests/test_real_validation.py`)

1. **Scanned report inside a text page was never OCR-read.** The KTH pages have
   a text layer with only the thesis page number; the measurement sheet is an
   embedded image. The page counted as "has text", OCR never ran and the
   content was silently ignored. Now a page with an embedded image covering
   ≥ 20 % of the page and no text-layer word on it is OCR-read. The text layer
   is kept unchanged; only OCR words inside the unread image are added; the
   page counts as OCR-read (every value CANDIDATE, warning `OCR_IMAGE_PAGE:pN`
   stored in the coverage notes). The 20 % is a software heuristic for choosing
   OCR, not an engineering value.
2. **Misleading error without OCR.** Such pages reported `UNKNOWN_LAYOUT`; now
   `OCR_UNAVAILABLE` (drawings: `DRAWING_OCR_UNAVAILABLE`), which tells the user
   to install/select Tesseract.
3. **CropBox ignored.** For cropped pages (Materials m2/m3) pdfplumber returned
   MediaBox coordinates and text outside the visible area, while PDFium renders
   only the CropBox for OCR and evidence. OCR words, text-layer words and
   evidence regions were offset against each other and invisible text was read.
   Now only the visible CropBox is read, in its own coordinates.

## Open findings (not fixed: they need a scoped task, not a small fix)

| # | Finding | Why not fixed now |
|---|---|---|
| F1 | No reader for the real Klingelnberg layouts (DIN 3962 "Stirnrad Profil/Flankenlinie" + pitch/runout sheet; DIN 3965 bevel "Tooth to Tooth") | New vendor templates are S3 scope with a held-out gate; one bevel sample and one partially-referenced KTH set are not enough to validate a template. |
| F2 | Whole-page Tesseract on these grid tables is unreliable: values with lost signs/digits, grid lines read as characters (see weak presence 1/28 on the bevel report). Table-cell OCR (crop per cell, grid removal) would be needed, and every value would still be a CANDIDATE. | Design + validation work; must never turn OCR guesses into values. |
| F3 | Vendor detection is a name-mention check: real Klingelnberg KTH prints are not recognised (name only in rotated/logo text), the Gleason report is not recognised (logo is vector art), while a catalogue page (Tandler), a paper (Safarov) and a thesis figure (Torino grinding) are "recognised" because they mention the vendor. Outcome is still fail-closed. | Needs layout-based detection from the real layouts (F1). |
| F4 | Gleason GAMA sheet: two reports side by side share text lines; tooth columns run 4-3-2-1 on the left flank; Fig. 4 (waviness) is a different analysis; doubled glyphs in bold text ("OONN"). A reader must split by x position and keep the two parts separate. | Reader not in scope (F1). |
| F5 | The reference parameters `fp max`, `fu max`, `Fp`, `Fp z/8`, `Fr`, `Rp`, `Rs`, `MdK` (3 repeats), runout and `ffalpha` have no software parameter ID; only `F_ALPHA`, `FH_ALPHA`, `F_BETA` exist (synthetic). | Parameter vocabulary must come with real templates and validated semantics; IDs are not invented here. |
| F6 | Drawing gear data (z, m, α, β, x, diameters, span/over-wires, material, general tolerance) is not modelled at all; the drawing model covers tolerance requirements only. "General dimension tolerance must not be applied to flank quality" is therefore trivially respected. | New domain model — scope decision. |
| F7 | Materials p.5: the figure captions swap m2/m3; the original page holds two drawings. Not detectable without a drawing reader; the cropped fixtures are separate documents and are not merged. | Needs F6. |
| F8 | KTH "Messwert korr." columns, MdK repeats, NO_LIMIT rows (Rp, Fp z/8, Rs) and the "0 lower limit" convention can only be checked once a reader exists. The evaluation engine already treats a missing limit as not-OK (INSUFFICIENT/REVIEW) and does not zero-fill. | Depends on F1. |

## Gate status

Task 04 real-data validation: **BLOCKED** — 0/92 reference rows and 0/37
drawing fields are read; 0 critical errors. The synthetic S4 gate items are
unchanged. Task 05 not started.

---

# Task 04A — real Klingelnberg reader: real-data results (2026-12-17)

Same package, same harness (extended with per-fixture and per-group metrics).
Still aggregate and value-free; reference CSVs are used only by the harness for
comparison, never by the reader. Status of the reader: **CANDIDATE, not
production-validated**.

```
python tools/real_data_validation.py --data <package> --out <outside> \
  --group dev=01_primary/KTH_P40_pair9 --group test=01_primary/KTH_P40_pair8 \
  --group holdout=01_primary/KTH_P40_pair11 \
  --group bevel_dev=01_primary/Klingelnberg_bevel_original:1 \
  --group bevel_holdout=01_primary/Klingelnberg_bevel_original:2
```

## Evaluation groups and their honesty limits
- **dev** KTH pair 9 (4 reports; no reference rows) and bevel page 1: used to build and tune the reader.
- **test** KTH pair 8 (4 reports; references only for gear_before, 16 rows): its page images had been viewed once before the split. After the first full run it was **used for debugging** (one critical wrong value, see below), so it is **no longer an independent group**.
- **holdout** KTH pair 11 (4 reports): never inspected, but it has **no reference rows**, so no accuracy can be claimed for it (only recognition / read counts).
- **bevel_holdout** bevel page 2 (14 rows): not used for tuning; its reader output was printed once during development (no change was made from it). It is the only held-out group with references, and it is a different page of the same document as bevel_dev.
- Before/after reports of one gear stay in one group.

=> The independent-validation condition for production use is **not met** (04D).

## Results with OCR (Tesseract 5.3.4, eng+deu)

Recognition: 13/13 Klingelnberg fixtures recognised with the right template (12 × `KLN-DIN3962-CYL`, 1 × `KLN-DIN3965-BEVEL-T2T`); all 12 secondary/catalogue/article/drawing fixtures and the Gleason report are **not** recognised as Klingelnberg. Every KTH report now yields profile, helix and pitch tables (91–100 observations per report); bevel 28.

| Group | ref. rows | value read | correct value | wrong value / flank / sign / unit | withheld (CONFLICT/UNREADABLE) | not extracted | limits correct | nominal verdict correct | ref NOK | NOK caught (nominal) | false OK (final / nominal) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| test (pair8 gear_before) | 16 | 6 | 6 | 0 / 0 / 0 / 0 | 6 | 4 | 6 | 6 | 8 | 2 | 0 / 0 |
| bevel_dev (p1) | 14 | 11 | 11 | 0 / 0 / 0 / 0 | 3 | 0 | 8 | 8 | 0 | – | 0 / 0 |
| bevel_holdout (p2) | 14 | 11 | 11 | 0 / 0 / 0 / 0 | 3 | 0 | 8 | 8 | 0 | – | 0 / 0 |
| **Klingelnberg total (04A)** | **44** | **28** | **28** | **0** | **12** | **4** | **22** | **22** | **8** | **2** | **0 / 0** |
| dev, holdout (KTH 9, 11) | 0 | – | – | – | – | – | – | – | – | – | – |
| Gleason (04B scope) | 48 | 0 | 0 | 0 | 0 | 48 | – | – | 0 | – | 0 / 0 |

- Comparison with the previous run: **0/92 → 28/92** reference rows read with the correct value (28/44 of the Klingelnberg rows); critical errors 0 → 0 (one critical wrong value found in the intermediate run was fixed, below).
- Final software verdict of every Klingelnberg observation: REVIEW_REQUIRED (OCR values are CANDIDATE; no automatic OK). The nominal comparison is kept separately: 0 false nominal OK.
- The 6 reference NOK rows not caught by the nominal comparison are all **withheld or unassigned, never OK**: 2 fHα rows read correctly but tooth numbers not confirmed (tooth left unknown), 3 bold-italic out-of-limit values (Fp L/R, Fr) and 1 MdK value withheld because their glyphs touch (`W`).
- "limits correct" < "correct value": tolerance cells that could not be read are left without a bound (no invented limits).
- Cell OCR mean confidence 0.65–0.71 (KTH), 0.82 (bevel); this is Tesseract's own figure and is not used for acceptance.
- Processing time: 20–23 s per KTH report (2 pages), 27 s for the bevel report (Linux container, 1 job).
- Without OCR (`--no-ocr`): all 13 Klingelnberg fixtures `OCR_UNAVAILABLE` (fail closed), 0 values.

## Fixed during 04A on real data (regression tests in `tests/test_04a_klingelnberg.py`)
1. Name-based recognition replaced by layout markers; catalogue/article mentions no longer match.
2. Ruling lines erased pixel-exactly once per page (erasing per crop cut digit bars; clipped the last digit of tolerances).
3. Dotted grid remnants and skewed underline remnants removed before splitting cells.
4. **Touching decimal point** made a printed tolerance read unanimously without its point (10× limit). Points are now separate glyph columns and blobs wider than 1.45 × the page median glyph width are never accepted.
5. Printed grade "5" read as "3" in single-line mode in all variants: short groups get two single-word-mode votes; disagreement → no grade.
6. Helix table has no header row: columns are taken from the profile header rulings.
7. **Critical (test group, intermediate run): a faintly printed value left only the quality digit in a "Messwert Qual." cell, and the grade was read as the value (Fp z/8).** Groups are now assigned by overlap with the header words; a grade alone gives an explicit UNREADABLE value.
8. Profile tables with an extra crowning row "Cα" (9/12 KTH reports) were skipped (row count mismatch, fail closed); now a separate template variant with its own parameter `C_ALPHA`.

## Open findings / residual risks
- Tooth numbers: confirmed only when cell digits and full-page OCR agree; on the helix table this fails on all sheets, on the profile table on some (values then have tooth = unknown).
- Direction-letter helix values (letter L/R printed before the number) have no signed value until the sign convention is documented (needs the user's engineer).
- Bold-italic values (printed out of limit) touch each other and are withheld: safe but these are exactly the NOK values; a reader for them needs more validated samples.
- A decimal point touching a narrow digit ("1") may stay below the width ratio; not observed, not excluded.
- Very faint values without a grade beside them are not detected as ink and show up as missing (never as a value). Coverage is never verified, so missing values cannot produce OK.
- MdK "Soll" pair interpreted as limits (note `KLN_MDK_SOLL_READ_AS_LIMITS`), to be confirmed.
- The Gleason report is `UNKNOWN_LAYOUT` (its name is vector art); one article (Torino grinding) is still blocked by the Gleason name check (`VENDOR_TEMPLATE_NOT_VALIDATED`, fail closed) until 04B replaces it.

## Gate status (04A)
Reader implemented and fail-closed on real data (0 critical errors, 0 false OK), **but not production-validated**: no independent group with references remains for KTH, the bevel hold-out is one page of the development document, and NOK values are mostly withheld. 04B/04C/04D and Task 05 not started.

# Task 04A.1 — Klingelnberg OCR and reading improvements: real-data results (2026-12-17)

Same package (outside the repository), same harness. Aggregate and value-free.
Reader version frozen as `04a1.0-candidate` (see `docs/KLN_READER_FREEZE.md`).
Status: **CANDIDATE, not production-validated.**

## Scope of the runs and honesty limits
- **KTH pair 11 was not run, opened or inspected at any time in 04A.1** (user decision:
  its new references are prepared separately for independent validation). All
  scratch tools assert that no pair-11 file is read.
- Pair 8, pair 9 and both bevel pages were used for development and debugging in
  04A.1. **All numbers below are development-test results, not independent
  validation.** The bevel "holdout" page of 04A was also looked at in 04A.1.
- Runs: `--only 01_primary/KTH_P40_pair8 --only 01_primary/KTH_P40_pair9
  --only 01_primary/Klingelnberg_bevel --only 02_gleason --only 04_secondary`.

## Results (strict unanimity rule, as shipped)

| Metric | 04A baseline | 04A.1 |
|---|---|---|
| Klingelnberg recognition | 13/13 (incl. pair 11) | 9/9 run (pair 11 not run); 8 non-Klingelnberg fixtures still rejected (fail closed) |
| Correct reference value, total | 28/44 | **36/44** |
| — KTH (pair 8 gear_before) | 6/16 | **13/16** |
| — bevel (pages 1+2) | 22/28 | **23/28** |
| Values read and wrong (value / flank / sign / unit) | 0 | **0** (every value that was read is correct: 36/36) |
| Withheld (CONFLICT / UNREADABLE) | 12 | 6 |
| Not extracted | 4 | 2 |
| Correct tolerance limits | 22 | **31** |
| Reference NOK caught by the nominal comparison | 2/8 | **7/8** |
| False OK (final / nominal) | 0 / 0 | **0 / 0** |

- The one NOK row not caught: a profile slope value of tooth 19, left flank. The value
  is read, but the tooth label above the column has one dissenting digit reading, so
  the label stays unverified and the value has no tooth number (never guessed).
- Target "≥95 % correct reading of readable reference values": 36/44 = 82 % of all
  reference rows; of the values the reader gives, 36/36 are correct. The remaining 8
  rows are withheld or unassigned, never wrong. **Target not reached** (reasons below).
- Final software verdict of every Klingelnberg observation is still REVIEW_REQUIRED.

## Harness classification refinement (reported, test added)
The first 04A.1 run counted 2 rows as `FLANK_MISMATCH`. Analysis: no value was put on a
wrong flank. The left-flank tooth-19 label was unverified, so the left values got no
tooth number, while the right flank's own tooth-19 values (correct, different numbers)
existed; the harness counted "an observation of that tooth on another flank" as a
flank error. A flank error now requires that THIS row's value appears on another flank;
otherwise the row is `NOT_EXTRACTED`. Regression test:
`tests/test_real_validation.py::test_compare_other_flank_with_its_own_value_is_not_a_flank_error`
(the existing wrong-flank test still passes).

## What changed in the reader (synthetic tests in `tests/test_04a1_cell_ocr.py`)
1. **Bold italic out-of-limit values**: their glyphs are wider than 1.45 × the page
   median and were marked `W` (never accepted). They were not touching. A group that
   shows exactly one separate decimal point and whose wide blobs each have glyph height,
   are not wider than high and have one vertical stem is given a one-number skeleton
   (`single_number_skeleton`), used for measured values and MdK only (tolerances and
   grades keep the strict skeleton). Readings must still be unanimous.
2. **Touching glyphs separated** only where provable (`separate_touching`): a blob joined
   only diagonally (splits under 4-connectivity into glyph parts and ≤1 point), or a
   thin neck between two glyph-height parts in a blob ≥1.4× wider than high. Solid
   blobs stay `W`.
3. **Faint grey print** (`faint_print` / `restore_faint`): components that are faint
   throughout, thin and apart from normal print are darkened in the working copy, with
   the whole light text line (keeps faint points and minus signs). Values read from it are
   `ACCEPTED_FAINT_PRINT` with warning `KLN_FAINT_PRINT` (meaning of the grey print unknown).
4. **Spaced re-reading** (`spaced_sheet`): groups whose structure shows a decimal point or
   minus sign but whose readings all dropped it (UNREADABLE only, never CONFLICT) are read
   again with the glyph columns spread apart; additional votes under the same strict rule.
5. **Thicker ruling remnants** along the top/bottom edge of a cell are removed before
   splitting (a minus sign is at mid height and never that long).
6. **Tooth numbers by position**: every label above a tooth column is verified on its own
   (strict consensus of single-line + single-character/word readings AND the full-page OCR
   word at the same position). A column gets a tooth number only from the one verified label
   over it; unverified → no tooth number + `KLN_TOOTH_NUMBER_UNVERIFIED`. On the 8 dev
   reports 103/128 labels are verified (04A: 0 — every table failed); none conflicts with the
   printed sequence.
7. Original images and all evidence coordinates are unchanged; every step works on a
   copy of the working raster.

Effect on all value groups of the dev pages (pair 8, pair 9, bevel; 2 892 groups):
120 groups newly ACCEPTED (87 new groups, 33 previously UNREADABLE), 0 previously
accepted value groups lost (1 header text group, a standard number, is no longer
accepted; it carries no value).

## Pre-processing methods evaluated
| Method | Result | Adopted |
|---|---|---|
| Character separation (diagonal / neck cut) | fixes truly touching glyphs | yes, provable cases only |
| Italic slant: one-number skeleton for wide single glyphs | fixes all bold italic NOK values on dev pages | yes, gated (one point, one stem, aspect) |
| Italic deskew (shear 0.2, as one extra vote on every value group of the dev pages) | 11 UNREADABLE → ACCEPTED, but 61 ACCEPTED → CONFLICT (the sheared reading disagrees with the four others); bold italic values were already unanimous after the skeleton fix | no |
| Morphology (3×3 closing of faint strokes, only over pixels with ink trace) | needed for faint print; unrestricted closing fattened strokes into `W` | yes, restricted |
| Adaptive (local mean) thresholding (one extra vote, same measurement) | 9 UNREADABLE → ACCEPTED, 6 UNREADABLE → CONFLICT, 6 ACCEPTED → CONFLICT | no (no net gain under the strict rule) |
| Alternative scaling / spacing | spreading glyph columns restored lost decimal points and minus signs | yes (spaced re-reading) |
| Tesseract numeric settings | digit whitelist kept; psm 10 for one-glyph and psm 8 for multi-glyph tooth labels; psm 8 extra votes kept for short value groups | yes |

## Unanimity rule: measurement of alternatives (development data only)
All value groups of the dev pages under the final code: 1 564 ACCEPTED, 160 CONFLICT,
1 168 UNREADABLE. Of the 160 conflicts, a simple majority (≥3 agreeing, more than all
others) would accept 104, "at most one dissent" 68; 67 conflicts come only from the
extra single-word votes (all single-line variants agree) — these votes were added in
04A because single-line mode misread a printed digit in all variants.

Reference rows (pair 8 gear_before + bevel, same code, rule swapped in a scratch wrapper):

| Rule | correct value | wrong value/flank/sign/unit | NOK caught | false OK |
|---|---|---|---|---|
| strict unanimity (shipped) | 36/44 | 0 | 7/8 | 0 |
| at most one dissent | 40/44 | 0 | 8/8 | 0 |
| simple majority | 41/44 | 0 | 8/8 | 0 |

The alternatives produced no wrong value on these 44 rows, but the rows are development
data and 44 rows cannot show a low error rate; the conflicts they would accept include
known digit confusions. **The strict rule is kept** (user instruction: no loosening of
safety criteria to increase the readable count); a looser rule can only be considered
after independent validation with references. Conflicting values stay for user review.

## Why the targets were not fully reached
- 8 reference rows have no value: 6 withheld because the readings disagree or do
  not match the glyph structure (bevel digit confusions between similar digits, a faint
  value whose thin strokes are partly lost), 2 without a verified tooth number. Accepting them requires relaxing the
  unanimity rule or the tooth-label verification, which was not done.
- Tolerance cells still not read on dev pages: some "Cα" and "ffβ" tolerances and the bevel
  rows "Ro" and "Fp z/8" (permissible cell blob `W`), left without a limit.

## Gate status (04A.1)
Development gate: improvements implemented and measured on real dev data, 0 critical
errors, 0 false OK. **Not production-validated**; independent validation (pair 11 with
the user's new references, 04D) is pending. 04B/04C/04D and Task 05 not started.

# Task 04B — Gleason GAMA reader (development run, 2026-12-18)

Reader: `gleason_gama.py` `04b0.1-candidate` (text layer, no OCR), see
`docs/GLEASON_GAMA_READER.md`. Run on branch `claude/04b-gleason-gama` (from main `347939d`
plus the 04B changes), Tesseract 5.3.4 for the OCR fixtures. Outputs stayed outside the
repository (results.json SHA-256 `604b1a0a…9da7`, summary.md `c8bf8ded…50dc`).

**Honesty limit:** the four GAMA reports come from one page of one manufacturer document;
the reader was developed on that page. These are development results, not independent
production validation. No value is recorded here.

| Item | Result |
|---|---|
| Recognition | `GLN-GAMA-STD-INVOLUTE`; 4 reports on the page: 2 × standard involute, 2 × advanced waviness |
| Reports kept apart | each with its own serial number, date and time; reference rows compared only with the report their case names |
| Reference rows (48: fHα, Fα, ffα × 4 teeth × 2 flanks × 2 reports) | 48 read with value, **48 correct** |
| Wrong value / flank / sign / unit | 0 / 0 / 0 / 0 |
| Limits equal to the reference | 48 / 48 (two-sided fHα, upper-only Fα and ffα) |
| Nominal verdict | 48 / 48 equal to the reference (all within tolerance, including the noisy part) |
| False OK (nominal / final) | 0 / 0 |
| Final program verdict | REVIEW_REQUIRED for every observation (candidate reader; harness counts these as STATUS_MISMATCH, by design) |
| Withheld / not extracted | 0 / 0 |
| Observations without a reference row (unverified) | 40: mean columns, fHαm, Cα, Vαf (Cα and Vαf meanings not confirmed, no printed tolerance) |
| Waviness reports | recognised, 0 observations, `GLN_ADV_WAVINESS_NOT_EVALUATED` |

Regression and safe rejection in the same run:

| Fixture group | Result |
|---|---|
| Klingelnberg (frozen `04a1.0-candidate`) | unchanged from 04A.1: 36/44 correct (KTH 13/16, bevel 23/28), limits 31, NOK by nominal comparison 7/8, 0 critical, 0 false OK; pair-11 observation counts equal to the frozen blind output |
| Secondary fixtures (7) | all `UNKNOWN_LAYOUT`, 0 observations. Torino grinding, previously `VENDOR_TEMPLATE_NOT_VALIDATED` by the Gleason name check, is now `UNKNOWN_LAYOUT` (the name check was removed). The Torino figures are scanned images of a different layout, not GAMA reports |
| Drawings (4) | unchanged, `DRAWING_UNKNOWN_LAYOUT` (04C scope) |

Gate status (04B): **development gate met on the one available document; production
validation BLOCKED** until GAMA reports from independent sources are validated (Task 04D).

# Task 04C — Gear drawing reader (development run, 2026-12-18)

Reader: `drawing_gear.py` `04c0.1-candidate`, see `docs/DRAWING_READER.md`. Run on branch
`claude/04c-drawing-reader` (from main `7dffa78` plus the 04C changes), Tesseract 5.3.4
(eng/deu/tur). Outputs stayed outside the repository (results.json SHA-256 `1712d5a5abc9…`,
summary.md `05ec66feb6e9…`).

**Honesty limit:** the reader and its recognition rules were developed and tuned on these same
four drawing fixtures (three of them from one article). These are development results, not
independent validation. No value is recorded here. The reader never reads the reference file;
the harness maps reference columns to gear data keys only for the comparison.

| Fixture | Recognition | Drawings | Expected fields | Correct | Wrong value | Wrong unit/symbol | Withheld (conflict) | Missing | General tolerance | Conflicts shown | Time |
|---|---|---|---|---|---|---|---|---|---|---|---|
| DamenCNC (text layer) | drawing | 1 | 9 | 9 | 0 | 0 | 0 | 0 | 1/1 correct | – | 5.1 s |
| Materials m2 (image, OCR) | drawing | 1 | 14 | 13 | 0 | 0 | 0 | 1 | – | – | 4.0 s |
| Materials m3 (image, OCR) | drawing | 1 | 14 | 12 | 0 | 0 | 1 | 1 | – | 1 OCR disagreement | 4.3 s |
| Materials p05 (page with two drawings) | drawing | 2 | no reference rows | – | – | – | – | – | – | 1 OCR disagreement, 2 table ↔ caption module disagreements | 8.3 s |
| **Total** | 4/4 | 5 | **37** | **34** | **0** | **0** | **1** | **2** | 1/1 | | |

- Missing (2): the bore diameter of m2 and m3 is dimensioned only in the section view, not in
  the gear table; the reader stores view diameters unassigned and does not guess (04D item D1).
- Withheld (1): one diameter of m3 is read differently by one of the four OCR readings; it stays
  `CONFLICT` without value (04D item D3).
- Unit/symbol interpretations (all noted on the fields, all correct on these fixtures): DamenCNC
  symbol-font glyphs taken as diameter (5) and degree (1) marks, lengths from the Units row (6);
  Materials module without unit taken as mm (1 per table).
- Materials p05: the two drawing tables and the two figure captions disagree on the module (the
  captions are swapped relative to the tables); both are shown as `SOURCE_DISAGREEMENT`, the
  table values and the caption values are kept as separate sources, nothing is resolved.
- Spur d = m·z: consistent on every table that states a spur gear (no geometry conflict).

False recognition check (drawing reader run on every non-drawing fixture): 0/21 recognised as
drawings (13 Klingelnberg, 1 Gleason, 7 secondary articles/catalogue pages), all
`DRAWING_UNKNOWN_LAYOUT`, 0.2–21 s each.

Regression in the same run: Klingelnberg unchanged (36/44 correct: KTH 13/16, bevel 23/28),
Gleason unchanged (48/48), 0 critical, 0 false OK; secondary fixtures `UNKNOWN_LAYOUT` as a
report.

Gate status (04C): **development gate met on the development fixtures; production validation
BLOCKED** until drawings from independent sources are validated (Task 04D, items D1–D9).
