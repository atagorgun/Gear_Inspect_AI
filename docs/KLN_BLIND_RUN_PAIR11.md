# Blind run of the frozen Klingelnberg reader on KTH pair 11 (pre-registration)

Recorded 2026-12-17, **before** any pair-11 reference value was seen. Value-free: no
measured value, tolerance or document text is in this file or in the repository.
Status of the reader: `04a1.0-candidate`, **not production-validated**.

## Reader and environment
- `main` at `5afebde23791f63aff73a59d3272982c7d8fd68a` (merge of PR #9); reader sources identical
  to the freeze commit `6570601`; source tree clean.
- `PARSER_VERSION = 04a1.0-candidate`; all five module SHA-256 values of
  `docs/KLN_READER_FREEZE.md` verified OK before the run.
- Tesseract 5.3.4 (`deu`, `eng`, `osd`, `tur`); Linux container; Python 3.12.3.
- No change to parser, OCR rules, acceptance criteria or templates; pair 11 had never been
  run or inspected before.

## Run
The unchanged application pipeline (`analyze_pdf`) on the four fixtures
`01_primary/KTH_P40_pair11_{gear_before,gear_after,pinion_before,pinion_after}.pdf`, by a
scratch exporter kept outside the repository (SHA-256
`92c18e540b9d52212c363a4266f4f02169e7c3605ce7f729dcc4032227b86162`). It records every
observation (read or withheld) with value, unit, limits, flank, tooth, scope, grades, read
state, evidence page/box/text, nominal and final verdict, the warnings, and every table text
group of the page images with its readings and consensus state.

Outputs (outside the repository, read-only; real values, never to be committed):

| File | SHA-256 |
|---|---|
| `pair11_blind_results.json` | `8d817d2c0612f8ac42a295c401501195b48772ae18ed667f381d944f5cc98233` |
| `pair11_blind_observations.csv` | `f3817c0563b2d3fc843254e7ac840fc5c841ed2cc82d57f9510cd1f061a07790` |
| `pair11_blind_cells.csv` | `1ff1105719e1f4af178e733f2feb08092b69fd5fced6686fd0336b529f078ee3` |

## Aggregate counts (value-free)
| Fixture | status | observations | with value | withheld | with limit | tooth values / with tooth no. | nominal OK / NOK / none | final |
|---|---|---|---|---|---|---|---|---|
| gear_before | DONE | 94 | 78 | 16 | 86 | 56 / 44 | 66 / 6 / 22 | all REVIEW_REQUIRED |
| gear_after | DONE | 104 | 86 | 18 | 81 | 64 / 52 | 64 / 1 / 39 | all REVIEW_REQUIRED |
| pinion_before | DONE | 104 | 84 | 20 | 86 | 64 / 48 | 69 / 3 / 32 | all REVIEW_REQUIRED |
| pinion_after | DONE | 104 | 81 | 23 | 86 | 64 / 48 | 69 / 3 / 32 | all REVIEW_REQUIRED |
| **total** | 4/4 recognised (`KLN-DIN3962-CYL`) | **406** | **329** | **77** | 339 | 248 / 192 | 268 / 13 / 125 | 406 REVIEW_REQUIRED |

Withheld = CONFLICT, UNREADABLE or direction-letter values without a sign. Tooth values
without a tooth number (56) are values whose label above the column was not verified.
No two observations share a key except those without a tooth number.

## Comparison rules (fixed before the references are seen)
`tools/blind_compare.py` (committed with this file, tests in `tests/test_blind_compare.py`)
compares the frozen JSON with the reference CSV; no OCR runs again. A match needs the same
parameter, source page, flank and tooth number; a value in any other cell is never a match.
Outcomes are kept apart: MATCHED; critical VALUE / SIGN / UNIT / FLANK mismatch and FALSE_OK;
AMBIGUOUS_DUPLICATE (several observations of one key); VALUE_WITHHELD; NOT_EXTRACTED;
UNMAPPED_PARAMETER. Repeated MdK rows are paired in order of the characteristic id, never by
value. Observations are classified as USED, EXTRA_ON_REFERENCED_KEY, DUPLICATE_KEY or
UNREFERENCED. A wrong flank is counted only when the row's own value sits on the other flank
of the same parameter, page and tooth (the 04A.1 harness refinement).
