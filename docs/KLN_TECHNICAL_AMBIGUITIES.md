# Klingelnberg sheets: open technical ambiguities (Task 04A.1)

Status: **open, for engineering review**. Nothing in this list is a confirmed meaning.
The reader keeps every item below either without a value, without a limit, or as a
CANDIDATE that always needs review; none of them can produce an OK.

This document is value-free: it quotes printed labels and headings only, never a
measured value, tolerance or reference number. "Page" is the page of the PDF (1-based).
Label text is given as printed on the sheet (OCR spelling in brackets where it differs).

Sheet types concerned:

* **KTH cylindrical sheets** (`KLN-DIN3962-CYL`, German): page 1 = profile and helix
  ("Profil" / "Flankenlinie") tables, page 2 = pitch / runout table.
* **Bevel sheets** (`KLN-DIN3965-BEVEL-T2T`, English): "Tooth to Tooth" table on each page.

| # | Item | Source (page / table / printed text) | Current reader interpretation | What is not confirmed | Effect in the software |
|---|---|---|---|---|---|
| A1 | Left/right flank naming | KTH page 2, heading row above the pitch table: "linke Flanke / BROMS" and "rechte Flanke / DRIV"; KTH page 1, column groups under the header "Toleranz \| Mittel \| Messwert [µm] \| Qual \| Toleranz \| Messwert [µm] \| Mittel \| Qual" | First column group = left flank ("links"), second = right flank ("rechts"); the words "BROMS"/"DRIV" are kept as raw text only | Whether "linke/rechte Flanke" on this machine is the same convention as the drawing's left/right (viewing side), and whether "BROMS"/"DRIV" (coast/drive?) is a fixed assignment | Flank is recorded with `flank_raw`; no mapping to drive/coast is made |
| A2 | L/R sign letter in helix values | KTH page 1, helix table rows "fHβm", "fHβ" ("£fH£m", "fHE" in OCR): values printed as a letter "L" or "R" followed by a number | The letter is a direction marker whose sign mapping is unknown | Whether "L"/"R" means a sign (+/−), a helix hand, or a deviation direction, and whether it depends on the gear's helix hand | Value withheld: `DIRECTION_LETTER_SIGN_UNKNOWN`, warning `KLN_DIRECTION_LETTER_UNMAPPED` |
| A3 | Sign of profile slope values | KTH page 1, profile table rows "fHαm", "fHα" with tolerance printed as "±" | A printed minus is kept as the sign; the tolerance is read as a symmetric interval | Sign convention (material plus/minus, tip/root direction) of the measuring machine vs. the drawing | Nominal comparison against the printed interval only; review required |
| A4 | MdK "Soll" limits | KTH page 2, right-hand block of the rows "Fr" and "Rs": cell texts "Soll" (two numbers) and "Ist" (three numbers) | The two "Soll" numbers are read as the lower and upper limit of the dimension over balls (smaller = lower) | Whether "Soll" is a limit pair, a nominal with a tolerance, or upper/lower in a fixed order; which ball diameter applies (not printed in the table) | Note `KLN_MDK_SOLL_READ_AS_LIMITS`; observations are CANDIDATE; label "MdK" only confirmed when it appears on the page (else `KLN_MDK_LABEL_NOT_CONFIRMED`) |
| A5 | MdK "Ist" triple | same block, "Ist" followed by three numbers | Three separate measurements `MDK#1..#3`, each compared on its own | Whether these are repeated measurements, different positions/teeth, or min/mean/max | Each kept separately; no averaging |
| A6 | "Kon" | KTH page 1, last helix-table row, first cell "Kon", value cell with a direction letter | Printed item of unknown meaning (taper/conicity?) | Meaning, unit basis and whether it has a limit | `KLN_KON`, scope UNKNOWN, no limit, flank UNKNOWN |
| A7 | "MfHβ" | KTH page 1, same row, right-hand cell "MfHβ" ("M£Hß" in OCR) | Printed item of unknown meaning (mean helix slope?) | Meaning and relation to "fHβm" | `KLN_MFH_BETA`, scope UNKNOWN, no limit, flank UNKNOWN |
| A8 | Crowning rows | KTH page 1, row "Cα" (only on some sheets) and helix row "Cβ" (label not legible in OCR, identified by position) with a "-a/b" style tolerance | Read as crowning with an interval tolerance | Whether the printed interval is a report limit or a target band; row label confirmed only by position | Note `KLN_ROW_LABEL_UNCONFIRMED` when the label is not read |
| A9 | "Messwert" vs "Messwert korr.(-e)" | KTH page 2 header: "Messwert Qual. \| zul. Wert Qual. \| Messwert korr.(-e)" | The uncorrected "Messwert" is the measured value; "korr." is not used | What correction "korr.(-e)" applies and which column the drawing requirement refers to | Only "Messwert" is read |
| A10 | "Var" values | KTH page 1, rows "fHαm"/"fHβm", tooth columns: "Var" followed by a number | Variation of the slope values over the measured teeth | Definition (range? standard deviation?) | `FH_ALPHA_VAR` / `FH_BETA_VAR`, no limit |
| A11 | Bold italic print | KTH pages 1-2: some values printed in bold italic | Probably the machine's out-of-limit marker | Not confirmed; not used as a verdict either way | The reader treats bold italic only as an OCR problem (glyph width) |
| A12 | Faint grey print | KTH pages 1-2: some values (e.g. in the "Fpz/8" row and tooth columns) printed in light grey | Unknown (not evaluated? outside evaluation range? lower priority?) | Meaning of the grey print | Value read but flagged `ACCEPTED_FAINT_PRINT` + warning `KLN_FAINT_PRINT`; still CANDIDATE |
| A13 | Tooth numbers above the tables | KTH page 1, strip above the profile and helix tables: numbers, the word "Zahn", numbers | Labels of the measured teeth, one above each tooth column | Not printed inside the columns; assignment by position only | Each label verified separately (see DOCUMENT_PARSING.md); unverified → no tooth number, warning `KLN_TOOTH_NUMBER_UNVERIFIED` |
| A14 | Bevel unit | Bevel pages 1-2, "Tooth to Tooth" table: no unit printed | µm, from the sheet layout (charts are in µm) | Unit of the table itself | Note `KLN_UNIT_FROM_LAYOUT` |
| A15 | Bevel "Perm." | Bevel table columns "Perm." for each side | Permissible maximum (upper limit only) | Whether it is an upper limit, and whether it refers to the same flank column | `UPPER_ONLY` bound |
| A16 | Bevel "Calculated Run Out (not acc. to DIN)" | Bevel table, row with that label | Read as a separate, non-standard item | How it relates to "Pitch Line Run Out" and to any drawing requirement | Separate parameter, never merged with runout |

## How these are to be resolved

Each item needs an engineering decision recorded in `docs/DECISIONS.md` (with the
source document, the edition of any standard used, and who decided). Until then the
reader output for these items stays CANDIDATE / without limit, and the final verdict
of any report using them stays REVIEW_REQUIRED.
