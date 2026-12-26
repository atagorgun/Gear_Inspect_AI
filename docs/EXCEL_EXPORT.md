# Excel workbook

Mandatory .xlsx via openpyxl, no macros or external links; created from immutable run snapshot, not LLM-generated spreadsheet. Turkish or English selected independently. Stable sheet IDs/names under 31 characters, localized headers, freeze panes, filters, legible widths, numeric formats and units, print-friendly summary. Explicit verdict text (not color-only). Preserve Decimal source strings in raw columns if spreadsheet float precision could alter interpretation; numeric display for charts only within validated precision. Avoid rounding that changes apparent decision. No recalculation in Excel needed to reproduce verdict; include inputs and rule/version.

| Sheet | Fields |
|---|---|
| 01 Summary | Part/instance/revision, device and software scope/verdict, human disposition, date, coverage, counts, blockers, summary |
| 02 Geometry | Raw and normalized geometry, source and verification |
| 03 Measurements | IDs, parameter/raw label, tooth/flank/scope, actual, units, report/drawing bounds, nominal/policy verdict, margin, grade, source refs |
| 04 Nonconformities | Confirmed NOK and separate unresolved rows, reason codes and recommendations |
| 05 AI Assessment | Generated or deterministic summary, model/version, evidence, limitations, proposed checks |
| 06 Graphs | Original plot crops if permitted and reasonable size; source and observations; unavailable status |
| 07 References | Source document hash/name, page, region, standard/edition, rule/policy, run versions |
| 08 Human Review | Pending or disposition, name, time, reason, corrections and history links |

S2 may populate only available sheets/fields; optional fields marked not available, not fabricated. No automatic file open or external hyperlinks. Escape formula injection in all untrusted string cells (=,+,-,@ and control-prefix variants); negative numeric data remains numeric. Use safe filenames, unique output or explicit overwrite confirmation, temp file then atomic save. Verify workbook reopens and all verdicts match snapshot. Export failures leave original analysis intact. Batch summary optional later.

S4 (2026-12-17): drawing data is added to the existing sheets only for runs with a drawing — 01 drawing and overall verdict, part/revision match, drawing verdict reasons, differing limits, missing requirements, grade (synthetic rule marked); 03 drawing rows with their own result ID and verdict code plus requirement scope/raw text/page/verification columns (report rows get scope REPORT_LIMITS); 04 drawing NOK/unresolved rows and missing requirements labelled with the drawing scope; 07 rule/standard text, drawing document name/hash, reader, tolerance basis as read; 08 requirement confirmations. The workbook check also verifies drawing verdict codes and the overall verdict. Report-only exports are unchanged (verified cell by cell against 0.2.0 except the engine version).

04C (2026-12-18): sheet 02 lists the drawing's gear data when the run has a gear drawing — one row per field in force: drawing number and page, section, parameter name and key, plane, text as printed, value and unit (exact text, no conversion), tolerance kind and raw text, printed lower/upper deviation, origin (read / calculated / entered by a person) with its code, read state (read fields only), verification, the original reading of a corrected field, evidence region, notes and the conflicts the field is part of. Runs without gear data keep the previous "not available" text.

05I (2026-12-19): summary formatting of the analysis workbook only (bold shaded headers, print title row, landscape fit to width, light background on sheet 01 verdict cells chosen from the code in the text; text and code always written). Sheet IDs, contents and the snapshot check are unchanged. Two more workbooks, both with formula escaping (T29), temporary file, re-open check and rename, and no verdict of their own:

| Workbook | Sheets |
|---|---|
| Part (part card, interface language) | P01 Part (notice, code, name, created, archive state, revisions, counts) · P02 Values (part and every revision; unknown explicit; source, check, person, time, reason) · P03 Drawings (file, linked revision, data kind, reader, part number/revision in document, link) · P04 Reports (date, file, vendor, part/revision in report, linked revision, device/program/drawing/human verdict as stored with code, `run_id`) · P05 Gear data (every linked drawing; columns of sheet 02) · P06 Comparison (every linked drawing × report pair, 05H rows, status with code) · P07 Notes |
| Analyses list (Analyses page, language beside "Export to Excel…") | L01 Analyses (every filtered row in list order, verdicts with code, part, revision, file, vendor, labels, chain position, archive, `run_id`, `chain_root_id`) · L02 Filter (notice that rows are analyses not parts, counts, every filter setting) |

Check before rename: the part workbook's `run_id` column equals the part's linked reports; the list's `run_id` column equals the filtered rows in order.


## Reading pages (P5 / 05O, 2026-12-25)
The run workbook opens on visible pages: Summary (A4 landscape, key counts, the four decisions kept
separate, five highest tolerance uses, numeric-comparison chart, short assessment), Measurements
(filterable table, frozen header, real numbers, data bars), Program Assessment, AI Assessment (only the
current comment of the exported version; otherwise it says none is ready), Drawing (only for runs with
one) and Records. Sheets 01–08 described above are unchanged but hidden; `verify_workbook` still checks
them against the snapshot and checks the measurement page's row count. Unknown values stay empty.

## 0.4.0 (2026-12-26)
- Order: Summary, Measurements, Program Assessment, AI Assessment, Drawing (with a drawing), Standard Evaluation
  (after a calculation for exactly this analysis version), Sources and Records.
- The chart colours each bar by the outcome of its measurement. The drawing page lists the gear data read from
  the drawing. The AI page names analysis version, model, program version and server.
- Running text uses the decimal mark of the chosen language; cells stay real numbers.
- Cell looks are copied from a cache, which includes the mark "text, not a formula" (tested). 2400 rows: about
  5 s instead of 14.5 s on the development computer.
