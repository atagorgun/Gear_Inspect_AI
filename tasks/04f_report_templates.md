# Task 04F — Shared report reading infrastructure and the P65 profile/lead template

Started 2026-12-24 by the user's plan approval (11 points). The P3 Excel redesign waits.

## Scope

1. A separate module for the Klingelnberg P65 sheet. The frozen readers stay unchanged.
2. A shared, extensible reading infrastructure, with new layouts defined by configuration
   files where possible and no needless complexity. This is the template reader plus JSON
   templates.
3. English and German titles, column names and symbols in one vocabulary. Höfler and Wenzel
   come later, from real samples.
4. P65 parameters and limits verified from sources and the layout. x, V, Quality and the double
   limits researched; unverifiable meanings are not used in decisions, and the sources are
   documented.
5. Low DPI alone is not a rejection reason. Character height, table readability and OCR
   results are judged together, and readable data is not lost.
6. Partial reading:
   - read values shown, unread cells marked;
   - manual entry beside the original cell image, with source and history kept;
   - counts shown;
   - coverage % only when the expected count is reliable;
   - coverage is never presented as accuracy.
7. A preview of where values were read on the original PDF, built on the evidence viewer.
   Unread and pending cells are told apart.
8. Colour annotations removed only in the alternative OCR image; the original is kept and
   device colour marks are not erased.
9. No generative resolution enhancement for Gleason. The two thumbnails end with a correct
   message.
10. Continue with the existing samples and synthetic tests; do not present the work as
    production-validated.
11. The decision engine and the safety rules are kept. AI never produces or changes values,
    and unknown is never zero.

## Exit gate

- Full tests pass on Python 3.12 and 3.13, and the frozen-module hashes are unchanged.
- The three sample files are re-tested, with a P65 correct/wrong/missing table against the
  visual transcription (kept outside the repository).
- Windows CI passes and the EXE artifact is built.
- One PR with logical commits; it is not merged without the user's approval.

Documentation: `docs/REPORT_TEMPLATES.md`, `docs/MANUAL_TEST_04F.md`.
