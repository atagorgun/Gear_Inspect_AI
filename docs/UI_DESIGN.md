# Desktop UI (TR/EN)

Qt Widgets; simple sidebar, main content area, optional collapsible evidence pane. Default screen shows new analysis and recent results only. Keyboard navigation, status text + color, scalable layout, avoid clutter. All user-facing strings via translation resource keys, not hard-coded business logic. Default Turkish; switch English without losing current data. Original report language remains unchanged; display/export language independently selected. Keep raw labels on demand. No roles/accounts.

| Screen | Required behavior |
|---|---|
| Home | New inspection, recent results, queued jobs, offline indicator based on configuration not fake connectivity status |
| New analysis | Drag/drop PDF(s), optional drawing PDF, start; auto detect vendor/type/language; ask only critical unknowns; later CMM/DWG disabled/hidden until implemented |
| Jobs | Stage progress, per-file state, cancel/retry; no invented %; navigation usable while processing |
| Result overview | Part/rev/date/device, separate device/program/human verdicts, scope, coverage, short deterministic or AI summary, blockers |
| Measurements | Sort/filter by parameter, tooth/flank, values, limits, unit, margins, reason; show original labels; select row to locate PDF page/bbox |
| NOK and grades | Violations and unresolved rows; target/achieved grade only when validated; parameter breakdown |
| Graphs | Original source plots, verified findings and qualitative AI observations separated |
| Drawing | Exact revision, matched/unmatched requirements, differences and source evidence; add drawing and rerun |
| References | Document IDs/page/section, rule/policy version, unsupported cases |
| Human review | Self-reported name, disposition, rationale, evidence; correction old/new; explicit rerun; never overwrite prior run |
| Archive | Part code, instances, revisions, reports, filters, duplicates/reanalysis, history |
| Production | Cohort/filter/denominator, trends and defects, missing identities and repeated measures warning |
| AI chat | Scope selector, sources clickable, local model availability, cancellation |
| Library | Import legal docs, metadata, index state, separately verified rules status |
| Settings | Language, theme, data location, backup, model/CPU/GPU profile, export language/location, system versions; advanced intranet later |

First screen should not display all measurements; show summary and drilldown. No unsupported buttons pretending to work. Show UNKNOWN and not evaluated separately from 0 or OK. Failure state gives retry, source review or unsupported reason. Progress stages from actual task events; no fake analysis. Error messages translated; raw diagnostic details accessible without exposing sensitive content by default.
