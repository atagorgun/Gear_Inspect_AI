# 04D-1 — Device brand selection and four-brand archive (package P1, started 2026-12-23)

User decision 2026-12-23 (`docs/DECISIONS.md`), requirement R27.

## Scope
- The user selects the measuring-device brand before a new analysis: Klingelnberg, Gleason, Höfler,
  Wenzel. There is no default brand.
- Only that brand's readers (plus the SYNTHETIC test format, always marked synthetic) may read the
  report. The program never switches brand by itself; a report in another brand's layout stops with
  `BRAND_MISMATCH`.
- Höfler and Wenzel have no reader (no real sample seen). They are listed with "no reader yet". An
  analysis cannot start for them (`BRAND_NO_READER`, checked before anything is stored).
- The selected brand is recorded with the analysis (`ReportInfo.selected_brand`, omitted when not
  chosen, so older snapshots keep their shape). The recognised vendor and layout stay separate.
- Batch import (read mode) uses the same choice; store-only mode takes the brand as an optional label.
- The Reference Data Archive accepts all four brands:
  - brand label at upload (new entries only; existing metadata is never overwritten);
  - brand choice in the metadata form (older free-text values stay selectable and are kept);
  - brand column and brand filter.
- The brand appears in the analysis detail and in the Excel summary (only when chosen).

## Not changed
- Frozen reader modules (`docs/KLN_READER_FREEZE.md` hashes unchanged), the Gleason reader, the
  decision engine and the aggregation.
- Routing passes the brand's adapters to `registry.detect`, which already accepted an adapter tuple.
- No migration and no new dependency.

## Delivered
- `src/gearinspect/parsers/devices.py`: brand ids, reader states, profiles, routing helpers.
- Pipeline, service, batch and job plumbing (`brand=`).
- UI: `ui/brand_select.py` (shared selector), New analysis (single and batch tabs share one choice),
  Reference archive upload, metadata, column and filter.
- TR/EN texts (`brand.*`, `error.BRAND_*`, `reference.col.brand`, …).
- Tests: `tests/test_04d1_devices.py` (16 tests). Existing UI tests and the self-test now select a
  brand before starting an analysis, which is the new required behaviour.

## Open (needs real samples, P4)
- Höfler and Wenzel readers and their parameter mapping: only after real sample reports.
- Klingelnberg and Gleason open items K1–K7 and G1–G7 (`docs/KLN_OPEN_ITEMS_04D.md`) with the real
  reports in the local archive.
