# 04C — Real technical drawing reader

Started at the user's request (2026-12-18) after PR #11 and PR #12 were merged. 04D and
Task 05 are not started. The Klingelnberg reader stays frozen (`04a1.0-candidate`) and the
Gleason GAMA reader stays a candidate (`04b0.1-candidate`).

Scope:
1. New development branch; priority fixtures: the DamenCNC and Materials drawings and the 37
   reference fields of `expected_drawings.csv` (package kept outside the repository).
2. Backward-compatible drawing data model: part number/name, revision, gear type
   (spur/helical/internal/external/bevel), teeth, module and pressure angle with normal/
   transverse plane, helix angle and hand, profile shift, face width, pitch/outside/root/base/
   bore diameters, over pins/balls with pin/ball diameter, span dimension and teeth, tooth
   thickness parameters, quality grade and standard, nominal values with lower/upper
   tolerances, general tolerances, material, hardness, heat treatment, roughness. Each field
   keeps source page, evidence region, raw text, unit, read state and confidence. Full GD&T and
   view dimension reading is not required in this prototype.
3. Text layer first, existing OCR for image drawings; gear tables by coordinates and row/column
   structure; title block, gear table, general notes and dimensions kept apart; several
   drawings on one page not mixed; EN/DE/TR labels and symbol variants; article text alone is
   not a drawing; diameter and degree symbols, negative values and decimal separators handled.
4. Tolerances: symmetric, asymmetric, max/min, limit dimensions, general tolerance notes; fit
   codes kept raw; no numeric limits without a validated standard; general tolerance never
   applied to profile/helix/pitch deviations; nominal, tolerance and measured values separate.
5. Conflicts shown, never resolved silently: drawing table and article caption are separate
   sources; spur d = m·z consistency check; a calculated value is never shown as read; read,
   calculated, user-entered and verified values kept apart.
6. UI (minimal changes): view the gear parameters, inspect the source location, correct or add
   values, save them, tell the original reading from the correction.
7. Prepared for later integration with the report readers: no automatic matching of unconfirmed
   drawing/report pairs; tolerance differences can be shown; no automatic part conformity.
8. Per-fixture real-data report (recognition, expected/correct/wrong/missing/rejected fields,
   unit and symbol interpretations, tolerance extraction, conflicts, time). Reference values are
   not in the reader; development results are not presented as independent validation.
9. No damage to the Klingelnberg/Gleason readers, frozen hashes kept, Windows/offline kept,
   minimal dependencies (none added), no paid/cloud services, no real files in commits; all
   synthetic/regression tests, Windows CI, build, smoke test and self-test run.

Gate: development gate only (`docs/REAL_DATA_VALIDATION.md`, Task 04C section). The user
reviews the PR; production validation stays open (04D).
