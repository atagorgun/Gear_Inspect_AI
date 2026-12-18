# 04B — Gleason GAMA measurement report reader

Started at the user's request (2026-12-18) after the pair-11 blind run was closed.
04C, 04D and Task 05 are not started. The Klingelnberg reader stays frozen
(`04a1.0-candidate`, `docs/KLN_READER_FREEZE.md`).

Scope:
1. Recognise GAMA reports by layout (header fields, sections, symbols, columns, coordinates),
   never by a vendor name; a name in an article or catalogue is not a report.
2. Several reports on one page, each with its own part, serial number, date and values.
3. Text layer first; geometric column assignment; separate left/right flank, tooth, value,
   mean, grade and tolerance columns; signs, decimal separators and units; source page and
   evidence coordinates.
4. Shared data model where possible, Gleason-specific parameter ids where the same symbol
   may mean something else; `SubReport` added to `ReportInfo`.
5. One- and two-sided tolerances; no automatic OK for missing tolerances or unclear
   identity; noisy parts are not NOK when the standard profile values are within
   tolerance; waviness analysis is kept apart; a partly read report is never all OK.
6. Candidate status until production validation.
7. Real-data targets: all 48 Gleason reference rows, no value/flank/tooth/sign/unit errors,
   no false OK, correct limits, no mixing of reports; missing, rejected and unverified
   observations reported separately; secondary fixtures inspected, safe rejection kept.
8. No reference values in code; the Gleason reports come from one document and are not
   independent validation. Windows/offline, minimal dependencies (none added), no real data
   in commits, no history rewrite; CI, build, smoke and self-test run.

Gate: development gate only (`docs/REAL_DATA_VALIDATION.md`, Task 04B section). The user
reviews the PR; production validation stays open.
