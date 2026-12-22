# 05L — Comprehensive UI/UX, visual design and function improvements

Part of `tasks/05_ui_and_data_management.md`. **Implemented 2026-12-22 (one PR, six stage commits);
waiting for the user's Windows manual check (`docs/MANUAL_TEST_05L.md`) and merge.** Runs after 06B and
before 05K. Plan approved by the user on 2026-12-22 with decisions recorded in `docs/DECISIONS.md`
(2026-12-22, 05L) and the result described in `docs/UI_DESIGN.md` ("05L redesign").

## Stages (one commit each)
1. Design system, light theme fix (no black backgrounds under a dark Windows setting), corporate
   identity (logo, photos with credits, "not an officially approved Baykar product" note), shell.
2. Home and New analysis (Single / Batch tabs; demo and data folder moved to Settings).
3. Analyses list and detail screens; document viewer on pypdfium2 (zoom, pan, fit, pages, separate window).
4. Parts and Drawings list and detail screens; drawing part link form on demand.
5. Standards and documents (add form on demand) and Reference archive (upload tab, detail screen).
6. Assistant chat (session memory only) and categorized Settings.
Then: screen-size checks (1280×720 … 1920×1080, Windows scaling), start-time fix, screenshots, docs.

## Revision 2 (2026-12-22, after the user's Windows check; same PR #22)
- Sign-in screen (first name, last name, shared prototype password `admin`; not authentication),
  user menu (change user, sign out), the session name replaces every per-form name field.
- Root cause and fix of "New part does nothing" (name field on the detail screen, button on the list).
- Light / dark / system theme, applied without a restart and saved; contrast checked (WCAG AA).
- Simplification: independence note only in Settings → About; secondary notes shortened or in tool tips.
- Corporate identity on headers, detail headers, empty states, sign-in and Home; optional animations.
- No change to the Ollama integration (real-model test stays in 05K).

## Not done here (left for later, needs the user)
- A real local-model test of the assistant chat (no model installed; 05K).
- Manual check on Windows at 100 / 125 / 150 % scaling (`docs/MANUAL_TEST_05L.md`).

## Scope (as given by the user)
- Professional, modern application design.
- Every page re-evaluated visually and functionally.
- Home, analyses, parts library, drawings, Reference Data Archive, statistics and the AI chat screen.
- User experience and workflows.
- Light/dark theme and personalization options (to be evaluated).
- Application logo and visual identity.
- Usability gaps found in earlier subtasks.
- Evaluation of new feature proposals.

## How decisions are taken
No detailed design decisions in advance. At that stage the screens are reviewed one by one with the
user and decided together; each decision is recorded in `docs/DECISIONS.md` and `docs/UI_DESIGN.md`.

## Constraints
Existing PySide6 base; offline operation; low system requirements; no new dependency without user
approval; safety rules, verdict separation and reader statuses unchanged.

## Collected observations (input only, not decisions)
Earlier subtasks add short notes here when they notice a usability gap they do not fix themselves.
- 05E: the Analyses page is dense at 1366×768 with the filter panel open (list, three cards, tabs and the
  evidence buttons share the height); the evidence action buttons are cramped. Consider a separate
  detail view or a collapsible evidence pane.
- 05D/05E: numbers are shown with a decimal point also in Turkish.
- 05G: the Reference data page is dense (upload box, list and four detail tabs on one page; value table
  columns are narrow at 1366×768). Consider a separate upload dialog and a wider value editor.
