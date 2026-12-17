# 04A — Real Klingelnberg measurement report reader

Split from Task 04 by the user (2026-12-17). Siblings, not started: 04B Gleason GAMA reader, 04C real drawing reader and geometry model, 04D independent real-data validation and integration tests. Task 05 is not started.

Scope: extend the measurement model (Fα, fHα, ffα, Fβ, fHβ, ffβ, fp/fu max, Fp, Rp, Fr, Rs, MdK, Fp z/8 and related rows, with symbol, value, nominal, limits, unit, tooth, flank, measured/required grade, page, evidence box and read confidence), recognise KTH P40 cylindrical sheets and BELON bevel "Tooth to Tooth" sheets by layout (not by name), read their tables cell by cell, keep measured values and tolerance columns apart, fail closed on unreadable/conflicting/low-trust values, and report per-fixture results against the reference CSVs (CSV values only in the comparison, never in code).

Gate: the reader may not be marked production-validated until independent validation (04D) passes. Real data stay outside the repository.
