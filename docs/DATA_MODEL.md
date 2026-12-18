# Domain data model

Use immutable typed records (Pydantic or frozen dataclasses with validation); UUID identifiers, explicit optional fields. Decimals serialized as strings; no binary float for decision comparisons. Dates ISO 8601 with timezone when known; preserve original text and date precision. Canonical length unit mm, deviations commonly displayed µm (1 µm = 0.001 mm); angles degrees. Dimensionless grades and counts separate types. Do not infer units from magnitude. Distinguish absolute dimensions from deviations and signed slope from magnitude.

| Record | Required shape / semantics |
|---|---|
| Document | id, sha256, original_name, media_type, size, stored_path, import_time, source_kind (public/synthetic/authorized), vendor/layout/language nullable |
| Evidence | document_id, page_index (0-based), bbox in PDF points with declared top-left coordinate convention and rotation transform, original_text, extraction_method, parser_version, confidence nullable; display page_index+1 |
| Part | id, part_number, kind; no assumed geometry without revision |
| PartInstance | id, part_id, serial/batch nullable, identity_state (confirmed/provisional), manufacturing_date nullable |
| Geometry | scope/source, internal/external, involute/spline, tooth count positive, module type/value, pressure angle type/value, helix angle/hand, b,d,da,df,db,x, evaluation ranges, nominal modifications; all optional with evidence |
| Observation | id, report_id, parameter_id, raw_label, characteristic_id nullable, value/units, value_kind, scope, flank, tooth/segment, method, nominal/ref geometry, lower/upper report limits nullable, device_result, uncertainty nullable, evidence, verification_state |
| Requirement | id, drawing_rev or report/standard origin, characteristic_id, parameter, limits/nominal, method, scope, edition, rule_id/version, evidence, authority_state, coverage |
| Binding | observation_id, requirement_id, applicability (confirmed/conflict/unknown/not_applicable), rationale, evidence |
| Result | id, run_id, observation_ids, requirement_id, normalized values, evaluated limits, nominal verdict, uncertainty-policy verdict, reason codes, margin, grade outcome, evidence refs |
| AnalysisRun | id, input snapshot, part/instance, drawing rev, parser/rule/model versions, decision policy, scope, coverage, program verdict, timestamp, parent_run_id nullable |
| Review | run_id, self-reported reviewer, date, disposition, rationale, supporting authority/evidence, supersedes_id nullable |
| Correction | target observation/requirement/interpretation, old/new snapshot, author, date, reason, scope, verification, status, evidence |

Observation scope enum: TOOTH, FLANK_SUMMARY, ALL_TEETH_SUMMARY, MEAN, SEGMENT, FEATURE, UNKNOWN. Flank enum LEFT/RIGHT/BOTH/UNKNOWN/NA. Value kind ABSOLUTE_DIMENSION, SIGNED_DEVIATION, NONNEGATIVE_MAGNITUDE, GRADE, BOOLEAN, UNKNOWN. Verification: CANDIDATE, VERIFIED, HUMAN_VERIFIED, CONFLICT, UNREADABLE. VERIFIED means supported parser/format validation with evidence, not just high OCR confidence. Device verdict can be UNKNOWN. Requirement scope REPORT_LIMITS or DRAWING_REQUIREMENTS; don't mix silently.

Example synthetic normalized value: `parameter_id=F_ALPHA`, `tooth=8`, `flank=RIGHT`, `raw_value="12,4"`, `raw_unit="µm"`, `canonical_value="0.0124"`, `canonical_unit="mm"`, `upper_limit="0.010"`, `device_result=NOK`. Synthetic fixtures always marked and isolated from production history. Unknown bounds represented null with limit_type; null is not zero. Reject NaN, infinities, invalid enum, inverted bounds, physically impossible magnitude and mismatched dimensions.

## S2 implementation notes (2026-12-16)
- `Document.source_kind`: SYNTHETIC (GI-SYNTH-1 banner present) or AUTHORIZED (user import); PUBLIC is reserved for authorized public samples. Stored at `documents/<sha256[:2]>/<sha256>.pdf`.
- `Evidence` from the PDF text layer: `page_index` 0-based, `bbox` in PDF points with top-left origin (x0, y0=top, x1, y1=bottom) as reported by pdfplumber for the unrotated page, `rotation` of the page, `original_text` = the word, `extraction_method = PDF_TEXT_LAYER`, `parser_version` = adapter version.
- `ReportInfo` (new, on `AnalysisRun`): adapter id/version, layout, language, vendor, part number as printed (raw, identity not confirmed), synthetic flag and reader notes (coverage warnings).
- `Correction` (new, table `corrections`, append-only): kind (VALUE_CORRECTION / VALUE_CONFIRMATION), source run, new run, old and new observation snapshots, self-reported author, reason, time. The new run carries `parent_run_id`.

## 04C gear drawing data (2026-12-18)
`DrawingInfo` optionally carries `sheets` (`DrawingSheet`), `gear_data` (`GearDataField`), `conflicts` (`DrawingConflict`) and `part_name_raw`; all are omitted from JSON when empty, so older snapshots are unchanged. Field origin (`ValueOrigin`: DIRECT_READ / CALCULATED / USER_ENTERED) is separate from verification (CANDIDATE / HUMAN_VERIFIED / CONFLICT / UNREADABLE). Person's entries supersede a field instead of changing it; `effective_fields` gives the fields in force. Details: `docs/DRAWING_READER.md`.
