# Gleason: status of the GAMA reader and what scanned reports need (P4, item 8)

Status: **assessment only.** P4 adds no Gleason reading behaviour and claims no production support.
No values from a real Gleason file are recorded in this repository.

## 1. Text-layer GAMA reader (`parsers/gleason_gama.py`, `04b0.1-candidate`)

| Item | State |
|---|---|
| Recognition | layout only (`PART NUMBER`/`PART NAME`/`SERIAL #`/`UNITS` block plus a known section); never by name or logo |
| Sections read | standard involute table (`fHα`, `Fα`, `ffα`, `Cα`, `fHαm`, `Vαf`), left/right flank, per-tooth and mean columns, TOL column |
| Sections recognised, not evaluated | advanced waviness / sinusoidal analysis |
| Not seen in a real sample | LEAD (helix) tables, pitch/runout pages, non-metric sheets — reported as not supported |
| Output | candidate observations only: verification `CANDIDATE`, device verdict unknown, coverage not verified, so never an automatic OK |
| Tests | `tests/test_04b_gleason_gama.py`: 36 passed (P4 run, Linux, Python 3.12) |
| Evidence | one page of a manufacturer document (four reports): development data, **not independent validation** |

The reader needs a PDF **text layer**. A scanned GAMA sheet has none, so it goes to the OCR route.

## 2. The two Gleason files of 04F (re-checked in P4)

Both are still refused with `IMAGE_QUALITY_INSUFFICIENT` whatever brand is chosen (Klingelnberg,
Gleason or automatic). The characters are too small to be resolved, so no value is read and none is
invented. This matches the user's decision to accept their rejection. The files stay outside the
repository.

## 3. What high-quality scanned Gleason reports need

The 04F infrastructure for ruled tables, used by the P65 Klingelnberg sheet, is generic:
- a template in `parsers/data/templates/*.json` with the header words, row labels, columns and units;
- the shared vocabulary `report_terms.json`;
- cell-by-cell OCR with a consensus of several readings;
- the tooth-label checks added in P4;
- the image-quality gate (`parsers/image_quality.py`);
- partial reading with coverage, and correction with the cell image.

A scanned GAMA standard involute table could be read through this route once these points are met:

1. **A real, readable sample.** The sheet must have about 10 px of character height at the working
   resolution (`LOW_CHAR_PX`); 300 dpi scans of an A4 sheet usually give that. Without such a sample,
   no template is written: column positions and wording of a scanned GAMA sheet are not known.
2. **A template for the GAMA table.** The column order is `TOL | m | Q | teeth … | symbol | teeth … |
   Q | m | TOL`, with `LEFT` / `RIGHT` and `INVOLUTE` (or `LEAD`) headings. The template would mirror
   the text-layer reader's rules:
   - TOL `lo/hi` gives a two-sided limit, `/hi` an upper limit only;
   - the `m` column has no limit;
   - `Q` is a grade, never a value.
3. **Greek symbols.** OCR often misreads `α` / `β` and subscripts. Row labels must be matched through
   the vocabulary, and an unknown label is skipped, not guessed. Same rule as the text-layer reader
   (`GLN_ROW_SYMBOL_UNKNOWN`).
4. **Units.** Only `UNITS : METRIC (μm)` would be read. Any other unit text keeps the raw values
   without a value or limit.
5. **Tooth labels.** The header-row labels are checked with the same two independent readings as the
   P65 sheet (P4). A label that is not confirmed stays empty.
6. **Validation before any claim.** The reader must be tested blind against a hand-made ground truth
   of each sample, on several reports from more than one source. Its version stays *candidate* until
   an engineer has reviewed it.

## 4. Decision

No Gleason template and no scanned-Gleason reading are added in P4. When a readable scanned GAMA
report is available (as a local file, never in the repository), the next step is a template
proposal and a blind test, presented to the user before any coding (see `docs/DECISIONS.md`,
2026-12-24).
