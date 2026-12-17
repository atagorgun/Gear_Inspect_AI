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
