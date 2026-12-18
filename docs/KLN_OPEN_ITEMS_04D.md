# Measurement report readers — open items for Task 04D

## Klingelnberg reader

Status: the Klingelnberg reader stays `04a1.0-candidate` (frozen, `docs/KLN_READER_FREEZE.md`).
Production validation of 04A stays **open**. These items are re-examined in Task 04D; the frozen
code is not changed before then. No values are recorded here.

| # | Topic | What is open | Related |
|---|---|---|---|
| 1 | Tooth-number verification | Labels above tooth columns that are not verified leave values without a tooth number (largest loss in the pair-11 blind run). Numbers must stay verified, never guessed. | `KLN_TOOTH_NUMBER_UNVERIFIED`, `KLN_TECHNICAL_AMBIGUITIES.md` |
| 2 | Cα and ffβ tolerances | Tolerances of crowning (Cα) and of ffβ in some layouts are not read, so those values have no limit and no nominal verdict. | ambiguities doc |
| 3 | L/R sign rule | Direction letters vs signs per flank; values without a determinable sign stay withheld. Needs engineer-confirmed rule. | ambiguities doc |
| 4 | MdK Soll interpretation | Meaning of the nominal (Soll) column in MdK blocks is not confirmed. | ambiguities doc |
| 5 | Kon and MfHβ | Parameters not mapped / semantics not confirmed. | ambiguities doc |
| 6 | Conflicting OCR readings | CONFLICT cells stay user review; consensus rules must not be loosened to raise counts. | `ocr/cells.py` consensus |
| 7 | Independent production validation | Validation on reports from independent sources (not pair 8/9/11, not the same documents), with a new blind protocol fixed before references are seen. | `KLN_BLIND_RUN_PAIR11.md` |

Data status: pair 11 is no longer blind data; it may be used as development and regression data.

## Gleason GAMA reader (`04b0.1-candidate`, `docs/GLEASON_GAMA_READER.md`)

Status: candidate; production validation open. Recorded at the user's request (2026-12-18).

| # | Topic | What is open |
|---|---|---|
| G1 | LEAD (helix) tables | Not read (`GLN_SECTION_NOT_SUPPORTED`); no real sample seen. |
| G2 | Pitch and runout pages | Not recognised; no real sample seen. |
| G3 | Advanced waviness evaluation | Recognised, not evaluated; order/amplitude limits and their meaning are not defined. |
| G4 | Other GAMA / Gleason templates | Only the standard involute table of one software version is known; other layouts, languages and non-metric units are rejected. |
| G5 | Cα and Vαf | Meanings not confirmed; stored without value kind or tolerance. Also the `Q` column and the word printed with `TOL`. |
| G6 | Mean column limits | Which limit applies to the `m` column is not printed; no bound attached. |
| G7 | Independent validation | All four real GAMA reports come from one manufacturer document; independent reports are needed. |
