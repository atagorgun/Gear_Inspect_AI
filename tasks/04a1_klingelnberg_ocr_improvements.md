# 04A.1 — Klingelnberg OCR and measurement reading improvements

Created by the user's request (2026-12-17) as a sub-task of 04A, before 04B.
Task 04A stays open (not marked complete). 04B, 04C, 04D and Task 05 are not started.

Scope:
1. PR order: #7 (S4 fixes) before #8 (04A), then this sub-task (stacked on #8).
2. Read bold / italic out-of-limit values: character separation, italic handling,
   morphology, adaptive threshold, alternative scaling, numeric Tesseract settings,
   decimal point and minus preserved; original image and evidence coordinates kept.
3. Measure whether the unanimity rule rejects correct values; compare alternatives;
   do not relax safety criteria; conflicts stay for user review.
4. Tooth numbers from table geometry and headers; never guessed.
5. Tolerance extraction; technical ambiguities listed in a separate document
   (`docs/KLN_TECHNICAL_AMBIGUITIES.md`), no unconfirmed meaning taken as fact.
6. Targets measured against the 04A baseline; no hardcoded or sample-specific values.
7. KTH pair 11 not used at all; pair 8 / bevel results are development tests.
   Reader version frozen at the end (`docs/KLN_READER_FREEZE.md`).
8. Windows/offline kept, no paid/cloud services, no new dependencies, no real data in
   commits, no history rewrite; CI, build, smoke and self-test run.

Gate: development gate only (see `docs/REAL_DATA_VALIDATION.md`, Task 04A.1 section).
Production validation remains blocked until independent validation passes.
