# Requirements

Priority codes: M = mandatory at named milestone; L = later. First runnable slice (S1–S2) is intentionally smaller than full gear pilot (S3–S7). Each requirement must have a corresponding test or documented manual check.

| ID | Requirement | Milestone |
|---|---|---|
| R01 | Windows-first desktop, offline, no cloud or paid runtime API | S1 |
| R02 | TR/EN UI and independent report language selection | S1 |
| R03 | Drag/drop or file picker for measurement PDF; drawing optional | S2 |
| R04 | Klingelnberg PDF adapter; unsupported layouts explicit | S2 |
| R05 | Evidence per extracted value; review/correct/recompute | S2 |
| R06 | Deterministic nominal limits and scoped OK/NOK/review/insufficient | S2 |
| R07 | Excel export with evidence and original/software/human decisions | S2 |
| R08 | Gleason PDF adapter; multilingual TR/EN/DE reading | S3 |
| R09 | Local AI explanations, optional graph interpretation, OCR fallback | S3 |
| R10 | Straight/helical external/internal and involute spline support, explicitly per validated rule/template | S4 |
| R11 | Optional drawing PDF, revision matching and alternate applicable tolerance evaluation | S4 |
| R12 | Import legal standards, books, articles and company procedures; local retrieval with citations | S4 |
| R13 | Achieved grade per parameter and scoped aggregate from verified edition-specific rules | S4 |
| R14 | Part/revision archive, unique instances, history, duplicate detection | S5 |
| R15 | Queue for multiple PDFs, cancellation, progress, individual errors | S5 |
| R16 | Human review and correction with history; no account/role system | S5 |
| R17 | AI chat over active report, part history and knowledge base (read-only tools, cited sources) | S6 (06B) |
| R18 | Historical counts, trends, repeated NOK patterns with cohort/filter disclosure | S5 (05J) |
| R19 | Approved corrections retrieval; no automatic model fine-tuning or rule updates | S6 |
| R20 | Offline installer, dependency/model licenses, backup/restore, validation | S7 |
| R21 | DWG reading, DXF optional, CMM, combined inspection | Later |
| R22 | Drawing-only checklist, drawing consistency audit, custom company rule editor | Later |
| R23 | Private-network inference server if required, authenticated transport design | Later |
| R24 | Standalone tolerance calculator | Not requested now; optional later |
| R25 | Model independence: no dependency on a specific model or runtime; later adapters (LM Studio, llama.cpp, authorized in-house services); stored data kept when the model changes; validation per model; no fine-tuning in the first phase (decision 2026-12-23) | Architecture now; adapters later |
| R26 | Product goal: sourced engineering evaluation for gear quality control, beyond reading reports and OK/NOK; decision support only (decision 2026-12-23) | All later tasks |
| R27 | Device brands Klingelnberg, Gleason, Höfler, Wenzel; brand chosen by the user before a new analysis; per-brand reader and parameter mapping on the common data model; original values, symbols and sources kept; a format without a real sample is never shown as supported; Reference Data Archive accepts all four | 04D |
| R28 | Parameter display: no raw codes in the UI; symbols with correct case, Greek letters and subscripts; TR/EN names and short descriptions; groups (profile, helix, pitch, runout, tooth thickness, other); one display system for screen, Excel, AI and statistics; database ids unchanged | 05N |
| R29 | Verdict presentation: report-limit conformity, drawing conformity and human decision shown separately; OK/NOK per reliably read value under the defined decision rule; unverified, missing or conflicting values named; a single missing value does not turn other measurements into review; uncertainty and decision rule visible (overall OK still blocked by unknown critical items, CLAUDE.md rule 4) | 04E |
| R30 | Engineering evaluation: separate sections for possible causes, information needed for rework feasibility, alternative correction options (sourced only) and additional checks; nothing invented with insufficient data; no change to the engine and no acceptance authority | 06D |
| R31 | Knowledge stores kept apart: reader validation archive, technical library, engineering cases; part-level links (drawing, reports, engineer evaluation, post-rework measurements) with source, revision, verification state and part id; development/test split by part; local RAG; no training in the first phase; no real data on GitHub | 06C |
| R32 | Excel redesign: summary, critical findings, all measurements, drawing comparison, AI evaluation and sources sheets; OK green, NOK red, unverified/missing yellow/grey (with text); real symbols and units; works with AI off and never shows a missing commentary as one | 05O |
| R33 | Visual identity: KIZILELMA photographs with a licence or written permission instead of TB3/AKINCI; 05L design language kept | 05M |

## Personas and non-goals
Primary user: gear engineer; secondary: machine operator. Both can analyze; no login or role system requested. Human review records a self-reported name and date, not verified identity. No autonomous release, manufacturing instructions or machining amounts (sourced correction *options* are decision support since 2026-12-23, R30), functional/life assessment, automatic repair or control of measuring equipment. First version is report analysis, not replacement for measurement software.

## Output semantics
Report-only: explicit scope and source; technical drawing not required. Drawing mode: compare applicable requirements even if device OK. A verified alternate requirement may explain a discrepancy but never invent a concession. Missing data and unresolved conflicts are visible. Human verdict remains separate. All actual supported vendor templates, languages, measurement methods and standards editions must be listed; no blanket compatibility claims.

## Nonfunctional
Responsive UI, cancelable queued processing, no large model on startup; logs avoid raw documents by default. No hidden downloads. Local storage and portable backups. Aim for zero false OK in the validated test corpus; no claim of zero errors outside it. Benchmark real hardware before specifying latency. Accessibility: keyboard, readable labels, status text in addition to color. Excel is mandatory; PDF output not required.
