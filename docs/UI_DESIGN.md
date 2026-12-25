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
  Home; ANALYSIS (New analysis, Analyses, Assistant); PARTS (Parts library, Drawings, Comparison);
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
  evidence pane. **Parts library (05D)**: list + part card tabs (Summary, Revisions and technical data,
  Drawings, Measurement reports, Notes, History; Comparison and Statistics tabs only once 05H/05J exist); gear type and basic geometry can be entered manually; unknown is
  allowed and shown as unknown. **Reference Data Archive (05G)**: filters, table, preview; upload
  never asks for mandatory fields.
- Renamed: "Library" → "Standards and documents"; "History" → "Analyses".

## Drawings page (05C, 2026-12-18)
Sidebar group PARTS (first entry; Parts library and Comparison join it in 05D/05H). The page never
shows a verdict; a scope note says so.
- Top: "Upload drawing…" (several PDFs, read one after another in the background), "Read again"
  (stored original; adds a reading), "Refresh". A file read before is shown, not read again.
- Left: list of drawings (file, part no. and revision read, linked part, reader, upload time),
  including drawings that were only used in analyses. Right: tabs Summary and part / Gear data /
  Requirements / History, and below them the evidence of the selected value on the page image
  (resizable splitter).
- Gear data and requirements use the same table, dialogs and rules as the Analyses page; a decision
  here creates no run and applies to later analyses of the same drawing.
- Part link: choose an existing part or "New part…" (prefilled with the part number read; a similar
  code asks for confirmation, never merges), revision "— unknown —" by default, an existing revision,
  or "New revision…" (prefilled with the revision read; recorded as read only if the text is exactly
  what was read, otherwise as entered). If the part number or revision read differs from the choice,
  the link needs an explicit confirmation and a reason. Unlink needs a reason. Name field is shared by
  the link actions; correction dialogs ask for name and reason as before.

## Parts library (05D, 2026-12-19)
Sidebar group PARTS: "Parts library" (Ctrl+4), then "Drawings" (Ctrl+5). Loaded when shown.
- Top: search (code, name, customer), "New part" (dialog: code required; name, customer, first
  revision optional), "Refresh", "Your name" (self-reported, used for every action on the page).
- Left: part list (code, name, customer, revision / drawing / report counts). Right: part card or an
  empty-state hint. Resizable splitter.
- Card header: code and name, "Start new analysis" (primary), "Upload drawing", and the revision that
  new analyses and drawings from the card are linked to.
- Tabs: Summary / Revisions and technical data / Drawings / Measurement reports / Notes / History.
  Values are shown in one table layout (field, value, source, verification, last change) with
  "Enter / change…", "Verify", "Set unknown…". Comparison and statistics are not offered as tabs
  before 05H/05J; a muted line says so. No verdict is shown or computed on this page.


## Analyses list (05E, 2026-12-19)
- Every run is listed (light index, no snapshot parsed); search box, collapsible "Filters" panel
  (date, part / not linked, vendor, program / device / human verdict, drawing, real/synthetic, label,
  archived hide/show/only, latest of each correction chain), sortable column headers, pages of 200.
- Detail: three separate verdict cards Device | Program | Human (text plus colour; the drawing verdict
  is a separate line in the program card), then the existing tabs and "Record history".
- "Labels…" and "Archive…/Restore…" next to the cards. Archive asks for name and reason, hides the
  whole correction chain and deletes nothing. Parts library and drawings page have the same archive
  action and a "Show archived too" check box.

## Batch import (05F, 2026-12-19)
- On New analysis, below the single-file flow: "Batch import" box with Add files / Add folder, mode
  (store and classify, no reading / store and read), Start, Cancel, Retry failed, Remove finished and a
  table File / Detected kind (layout, not verified) / Status / Result. One dropped PDF is still a single
  analysis; several files or a folder go to the queue (never started automatically).
- Header shows "Batch n/N: stage" while the queue runs; single analysis and queue never run together.

## Reference data archive (05G, 2026-12-19)
- Sidebar DATA → "Reference data". Top: short note and the name field; upload box (05F queue, store and
  classify by default, kept small). Below, list (search; set, type and declared-label filters; export of
  the listed documents) and detail tabs Document (thumbnail, details, optional metadata, declared label
  note), Group and set (set rules, possible duplicates, join), Values (three layers, blind note, one
  entry form), Seals (seal a set, check a seal).

## Part card comparison (05H, 2026-12-19)
- Tab "Comparison" after "Measurement reports": a scope note (no verdict), drawing and report pickers
  (only documents linked to the part), a one-line count summary and one table Topic / Item / Flank /
  Drawing states / Report states / Result / Note. No separate sidebar page.

## Excel buttons (05I, 2026-12-19)
- Part card action row: "Part workbook…" beside "Archive…" (interface language).
- Analyses list bar: "Export list…" after the count (language of the selector beside "Export to Excel…").
  No other new controls.

## Part card statistics (05J, 2026-12-19)
- Tab "Statistics" after "Comparison": scope note, cohort row (Revision, Data, Vendor), summary lines each
  with its denominator, a warning banner only when a warning applies, then the parameter table (left)
  and the trend chart of the selected parameter (right, QPainter; flank by colour and marker shape, NOK
  ringed, limits as dashes, x axis labelled "analysis-date order (not production date)").
- No sidebar Statistics page yet (see DECISIONS 05J).

## Assistant page (06B)
- Sidebar group ANALYSIS, after Analyses. It is loaded when shown and sends no AI request on opening.
- When local AI is off or has no model, an orange "not available" banner appears and Ask is disabled.
- Layout, top to bottom:
  - an information banner (read-only, checked, not saved);
  - scope (all analyses or one part);
  - question;
  - Ask, which becomes Stop while a question runs;
  - origin line (checked model answer, or template with the reason);
  - plain-text answer;
  - sources ([S1] kind · name · date · page); double-click or Enter opens the analysis, part or drawing;
  - query log.


## 05L redesign (2026-12-22)

Decisions: `docs/DECISIONS.md` (2026-12-22, 05L). Light theme only, Segoe UI, corporate identity
(Baykar logo and licensed photos, with a visible note that the tool is not an officially approved
Baykar product).

**Design system** (`ui/theme.py`, `ui/widgets.py`)
- Tokens: dark navy sidebar (`navy #0b1f3a`), accent blue `#1559b7`, controlled red (`brand_red #c8102e`)
  for the brand rule and the Home call to action only, light grey work area `#eef1f5`, white surfaces.
  Status colours keep their meaning (OK green, review amber, NOK red, info blue) and are always paired with text.
- The theme is installed for the whole application (Fusion, light palette, light colour scheme,
  style sheet): no page depends on the Windows dark/light setting. Literal colours live only in `theme.py`.
- Shared widgets: `StatTile`, `VerdictCard`, `StateView` (empty / unavailable states with actions),
  `DetailHeader` (back, elided title, actions that move under the title on narrow screens),
  `ListDetail` (list and detail in one window; the list keeps its state), `FormDialog`, banners.
- Tabs: flat underline style. Check boxes and radio buttons are styled explicitly (visible box and check mark).
- Numbers: decimal comma in Turkish, display only (`ui/common.num`).

**Screens**
- Home: hero panel (photo with credit, "New analysis", PDF drop), the reader-status warning, four
  indicators (analyses, review pending, insufficient data, synthetic), recent analyses table
  (double-click opens), pending items. Demo and data folder moved to Settings → Data storage.
- New analysis: tabs Single analysis (three steps: report, optional drawing, start) and Batch import.
- Analyses: full-width list (search, filters on demand, sort, paging, export). Detail screen: three
  separate verdict cards (device, program, human) with their scopes in full, labels and archive, tabs
  Report limits / Drawing requirements / Gear data (drawing) / Record history, the review actions of
  the open tab, and the document viewer.
- Document viewer (`ui/pdf_viewer.py`, pypdfium2): mouse-wheel zoom around the pointer, drag to pan,
  fit width / page, page navigation, the selected value's region outlined and centred, re-rendered at
  the zoom's resolution; hideable and resizable panel; the same view in a separate maximisable window.
- Parts and Drawings: list and detail screens; the parts tabs (incl. comparison and statistics) are
  unchanged; the drawing part link form opens on demand; drawings use the document viewer.
- Standards and documents: search and the library fill the page; "Add document…" opens the import form.
- Reference data: Archive and Add-to-archive (upload queue) tabs; an item opens in its detail screen
  (document, group and set, values, seals).
- Assistant: chat (plain-text bubbles, session memory only, "New chat"), scope bar, input at the
  bottom, the selected answer's origin, sources and tool calls beside it; a state screen with
  "Go to Settings" and "Test connection" when local AI is off or has no model (no request on opening).
- Settings: categories General, Appearance and language, OCR, Local AI, Data storage, System and diagnostics.

**Screen sizes**: every page fits 1280×720, 1366×768, 1536×864 and 1920×1080 minus the task bar
(1280×720 and 1536×864 are 1920×1080 at 150 % and 125 % display scaling), checked by
`tests/test_05a_shell.py::test_every_page_fits_common_screens` on Linux and Windows CI.

### 05L revision 2 (2026-12-22)
- **Sign-in** (`ui/login.py`, `app/session.py`): photo panel (Bayraktar Kızılelma, credit; 05M) with blueprint
  texture and the wordmark; form with first name, last name, password (hidden, show/hide button), TR/EN,
  Enter signs in, errors in a red banner. Prototype only (shared password); not authentication.
- **User menu** in the header (top right): the signed-in name, "Change user", "Sign out". Home greets the user.
- **Themes:** Light, Dark, Use the system theme (Settings → Appearance and language), applied immediately
  and saved. Icons and charts follow the theme; PDF pages keep their original look.
- **Animations:** slow blueprint gear in the Home hero (only while visible, about 12 frames/s) and a
  140 ms page fade; "Background animations and page transitions" in Settings turns both off.
- **Identity:** page header rule (navy → blue, short red segment), red edge on detail headers, faint
  blueprint texture on empty and unavailable states. Never behind data.
- **Less text:** the independence note only in Settings → About (with version, prototype sign-in note
  and photo credits); secondary notes shortened or moved to tool tips.

## Package P2 (2026-12-23)
- **Parameter display (05N):** parameters appear as symbol and name, e.g. "fHα — Profil eğim sapması",
  everywhere a parameter is listed. The parameter column draws real subscripts through
  `param_display.SymbolDelegate`, while the item text stays plain for copy and sort. The tooltip holds:
  - the description;
  - the group;
  - the standard named on the sheet;
  - the device's printed symbol;
  - the catalogue id.

  The analysis detail groups the rows (profile, helix, pitch, runout, tooth thickness, dimension,
  other) and has a group column.
- **Verdict layers (04E):** the detail shows four cards: device, program on report limits, program on
  the drawing, and human. Card titles wrap; verdict values do not. The "Rapor limitleri" tab opens with
  a resizable text panel (same pattern as the drawing tab) that names:
  - the overall state;
  - missing, unverified, conflicting and not-comparable items;
  - the decision rule and the uncertainty.
- **Visual identity (05M):** KIZILELMA photographs on the home hero and the sign-in screen. Layout,
  fades and credit positions are unchanged from 05L.

## P5 (2026-12-25)
Analysis detail opens on Overview (counts, four verdicts, short assessment, two charts, details folded);
"Verify all" sits in the header. Long explanations are tool tips. Illustrations decorate page titles and
empty states only, never measurement data.
