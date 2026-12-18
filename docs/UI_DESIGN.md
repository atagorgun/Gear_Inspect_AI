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

## Shell and navigation (05A, 2026-12-18)

Usability first: the most common work (new analysis, open a recent run, find a part) takes at most
two clicks from Home. Every page is reachable by keyboard.

- **Sidebar** grouped, icon + text, collapsible to icons (Ctrl+B). Target structure:
  Home; ANALYSIS (New analysis, Analyses); PARTS (Parts library, Drawings, Comparison);
  DATA (Statistics, Reference Data Archive, Standards and documents); Settings.
  Only pages that exist are shown; each subtask adds its own entry (no placeholder pages).
- **Header**: page title and job status. **Status bar**: offline (from configuration), OCR
  availability, version, "Readers: CANDIDATE" while any reader is a candidate.
- **Home dashboard**: quick actions, PDF drop zone (forwards to New analysis), recent runs
  (double-click opens), pending items (review / insufficient data), data-folder disk use, candidate
  warning. Counts come from the database; nothing is estimated.
- **Panels**: list/detail and content/evidence areas use splitters the user can resize; the PDF
  evidence pane can be collapsed. Layouts work at 1366×768 and 1920×1080.
- **Theme**: colours, spacing, radii and font sizes are tokens (`ui/theme.py`); QSS is generated
  from them. Light theme now; a dark token set can be added later without page changes. Verdict
  colours are always paired with text (never colour alone).
- **Icons**: Lucide SVG subset (ISC), bundled; no icon fonts, no downloads.
- **Shortcuts**: Ctrl+1…Ctrl+9 sidebar pages in order, Ctrl+N new analysis, Ctrl+B sidebar.
- **Delete**: no physical delete in S5; archive (hide) with a logged reason; archived items can be
  shown with a filter and restored.
- **Analysis detail (05E)**: three separate cards Device | Program | Human, tabs, collapsible
  evidence pane. **Parts library (05D)**: list + part card tabs (Summary, Revisions, Reports,
  Comparison, Statistics, Notes); gear type and basic geometry can be entered manually; unknown is
  allowed and shown as unknown. **Reference Data Archive (05G)**: filters, table, preview; upload
  never asks for mandatory fields.
- Renamed: "Library" → "Standards and documents"; "History" → "Analyses".
