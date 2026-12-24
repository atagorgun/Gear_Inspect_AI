# Task 04G: Analysis, verification, decision display and assistant improvements after 04F

Started 2026-12-24 by the user after the build-74 EXE test. P3 (the Excel redesign) waits, and PR #25
is not merged without approval. Commits use the working label "P4". This is **not** the roadmap's
package P4 (readers with real reports).

## Scope (the user's nine points)

1. **Device information.** These are kept apart:
   - the brand the user chose;
   - the brand and model found in the report;
   - the recognised template;
   - the device's own verdict;
   - the program's verdict.

   The chosen brand is stored with the analysis and shown. A device verdict not printed in the
   report reads "Rapordan belirlenemedi". No raw codes are shown, and a model that was not found is
   never guessed.
2. **Three views per measurement.**
   - A. Nominal numeric comparison: within tolerance, outside tolerance, no limit, not read, or not
     comparable. It shows tolerance usage %, remaining tolerance and the excess. It is for
     information only.
   - B. Data state: awaiting OCR verification, confirmed by a person, entered by hand, tooth number
     missing, flank missing, or conflicting readings.
   - C. Final decision: the engine's verdict, unchanged.

   A missing tooth number does not hide the numeric comparison. The analysis summary gives separate
   counts: within, outside, not comparable and awaiting verification. The engine's safety rules are
   not relaxed.
3. **Correction and verification.**
   - Correctable fields: value, unit, tooth number, flank, scope, parameter, and the printed limits.
     The original value and the cell image are kept, with author, time and reason.
   - One tooth number can be given to a table column, after a preview and the user's confirmation.
   - Selected values can be confirmed in bulk, after a preview. Unread values are left out, and
     missing data is never filled in.
   - After a correction or confirmation, the new analysis version opens with clear feedback. Earlier
     versions are kept.
4. **P65 tooth numbers.**
   - Reading improved: labels above the table are read after rulings and dots are removed, and each
     one is confirmed by a second, independent reading.
   - Profile and lead tables are checked separately. A wrong number is never given: an unconfirmed
     label stays empty.
   - Values with unknown tooth numbers are never treated as the same physical measurement.
5. **Context window.**
   - The model's maximum context is detected, and the configured window never goes above it.
   - Separate token budgets for the system rules, the question, earlier questions, tool data and the
     answer, estimated from the text's structure.
   - Only the data relevant to the question is sent, without repeated file names. JSON is never cut.
   - After a context error the question is sent again with a smaller package, twice at most.
6. **Deterministic analytics.** Computed by the program, not the model:
   - tolerance usage %, remaining tolerance and excess;
   - a full ranking of every comparable measurement;
   - comparisons per parameter, tooth, flank and group;
   - counts of unverified and missing values, with warnings.

   Usage share and absolute distance are never mixed. The model only interprets the results.
7. **Answer layout.**
   - Main part: direct answer, a short table printed by the program, engineering commentary, checks,
     and a missing-data warning.
   - Details (collapsible): sources and notes.
   - Never shown: raw codes, ids, long file names.
   - A ranking question gets no production-error hypotheses and no draft notes.
   - The program's own answer uses the same layout and still says that the AI was not used.
8. **Gleason.** An assessment of the text-layer GAMA reader and of what scanned reports need
   (`docs/GLEASON_SCANNED_REPORTS.md`). No support is claimed and no value is invented.
9. **Tests.**
   - Real P65 checks, run in a scratch folder outside the repository.
   - Synthetic tests in the repository.
   - The `--ai-questions` scenario, with the eight questions, for the real model on Windows.

## Exit gate

- Full tests pass on Python 3.12 and 3.13, flake8 is clean on the new files, and the frozen-module
  hashes are unchanged.
- The real P65 re-test covers tooth numbers, verification, bulk confirmation, the updated decisions,
  the ranking and the kept versions. Results are reported as counts only; the data stays outside the
  repository.
- Windows CI passes and one EXE artifact is built.
- With the real model: the user runs `GearInspect.exe --ai-questions`. **No real model is available
  in the development environment.**
