# Gear and spline rules

Scope: cylindrical involute straight/helical external/internal gears; involute splines with explicit method/type. Non-involute, bevel, worm and unsupported geometry are not evaluated as cylindrical involute. Internal/external is explicit, not guessed from sign of tooth count. Store original convention separately. No functional strength/life or fit recommendation in pilot.

| Family | Candidate identifiers (verify exact standard/vendor meaning) |
|---|---|
| Profile | F_ALPHA, FF_ALPHA, FH_ALPHA, FH_ALPHA_MEAN |
| Helix | F_BETA, FF_BETA, FH_BETA, FH_BETA_MEAN |
| Pitch | FP_SINGLE, FP_TOTAL, FP_SEGMENT, FU_ADJACENT |
| Runout | FR_RADIAL (do not equate to composite deviation) |
| Thickness | RS_VARIATION, W_SPAN, M_OVER_PINS / BETWEEN_PINS, S_THICKNESS |
| Modifications | C_ALPHA, C_BETA, TIP_RELIEF, END_RELIEF |
| Spline | effective/actual tooth thickness or space width, gauge result, fit class; method-specific |

Symbols may differ by edition and manufacturer; do not map merely by similarity. Evaluate appropriate signed limits versus magnitudes, absolute dimensions versus deviations, measurement span/number of teeth, pin diameter, evaluation range, side, filter and method when applicable. For internal gears, over/between pin conventions differ. Preserve per-tooth and summary measurements independently. Do not aggregate signed slope by averaging away violations.

## Rule registry
Candidate standards: ISO 1328-1, ISO 1328-2, DIN 3962, DIN 3967, DIN 3960, ISO 21771, DIN 5480, ISO 4156, DIN 58405, applicable AGMA and ISO/TR 10064; ISO 14253-1 for applicable decision policies. This is a candidate list, not a claim of coverage or applicability. Editions, ranges, withdrawals, contractual precedence and licenses TBD. No formulas supplied in this pack. Rule records must declare standard/edition/clause, parameter, supported geometry, input definitions/units, applicability bounds, rounding, tolerance type, version, independent reference examples, validation reviewer/date. Unsupported -> explicit status. Report limits can be checked independently without standard support; cannot claim standard grade or compliance.

## Achieved grade
For a verified standard rule, iterate only its allowed discrete grades ordered from most stringent to least stringent using correct per-grade bounds and prescribed rounding. Choose tightest grade satisfying the relevant decision policy. Return `NO_SUPPORTED_GRADE`, `UNSUPPORTED`, `INSUFFICIENT` or a grade with edition, input snapshot, evaluated bounds and measurement coverage. Never interpolate/extrapolate or convert DIN to ISO automatically. For group/overall grade, use standard-defined aggregation and mandatory coverage; if only subset tested, report scoped limiting grade, not complete part grade. Separate target from achieved, no automatic acceptance based on lower quality. Spline fit classes are not interchangeable with gear quality grades.

## S4 registry status (2026-12-17)
- `rules/registry.py`: `RuleRecord` declares standard, edition, clause, version, synthetic flag, supported geometries, grades (most → least stringent), per-parameter rules (value kind, unit, tolerance type, per-grade values), mandatory parameters, independent reference examples, reviewer and validation date. `VALIDATED_RULES = ()`: **no real standard rule exists** (no licensed, edition-specific, engineer-validated source was provided). Real standard support is BLOCKED.
- `rules/synthetic.py`: `GI-SYNTH-RULES-1` edition 2026, grades S1–S5, F_ALPHA/F_BETA upper limits and FH_ALPHA symmetric limits. The numbers are invented for tests, are not derived from any standard and are refused unless both report and drawing are synthetic. External/internal spur/helical only; involute splines → GEOMETRY_UNSUPPORTED.
- The registry keeps validated and synthetic rules apart (mixing raises an error). Imported library documents never become rules.

## Rules entered as data (0.4.0, 2026-12-26)
A company can enter a rule from a document it is licensed to use, prove it with worked examples and approve it:
`docs/STANDARD_RULES.md`. `VALIDATED_RULES` stays empty; the program still contains no formula or table of a real
standard. A rule from a library passage or an AI answer is not possible.
