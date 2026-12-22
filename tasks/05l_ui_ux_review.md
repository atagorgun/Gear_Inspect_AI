# 05L — Comprehensive UI/UX, visual design and function improvements

Part of `tasks/05_ui_and_data_management.md`. **Not started.** Runs after 06B and before 05K
(user decision 2026-12-18). Starts only when the user initiates it. The user will set the UI/UX change
list separately first (2026-12-22). Already noted for it: the Settings page layout problems seen in the
06A/06B Windows check.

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
