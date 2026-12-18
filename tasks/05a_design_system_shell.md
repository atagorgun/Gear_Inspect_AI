# 05A — Design system and application shell

Part of `tasks/05_ui_and_data_management.md`. No database change, no reader change.

## Scope
- Theme: colours, spacing, radii and font sizes defined once as tokens (`ui/theme.py`); QSS built
  from the tokens. Light theme now; a dark token set can be added without touching pages.
- Icons: a small subset of Lucide SVG files (ISC licence) shipped as package data, rendered with
  QtSvg (part of PySide6-Essentials). Version, licence and file hashes recorded in DEPENDENCIES.
- Sidebar: grouped (Home; ANALYSIS: New analysis, Analyses; DATA: Standards and documents;
  Settings), icon + text, collapsible to icons only (Ctrl+B, state remembered for the session).
  Only implemented pages are shown; later groups appear when their subtask adds a page.
- Header: page title and current job status (idle / running file name). Status bar: offline
  (configuration-based), OCR availability (checked in the background), version, "Readers: CANDIDATE".
- Home dashboard: quick actions (new analysis, synthetic demo), drop zone that forwards PDFs to the
  new-analysis page, recent runs (double-click opens the run), pending items (runs needing review
  or with insufficient data), data-folder disk use (computed in the background), candidate warning.
- Rename "Library" to "Standards and documents"; "History" to "Analyses".
- Shortcuts: Ctrl+1…Ctrl+5 pages, Ctrl+N new analysis, Ctrl+B sidebar.

## Acceptance
Existing functions and tests work; TR/EN switch is instant; keyboard navigation; usable at 1366×768
and 1920×1080; no fake buttons; startup time measured before and after and not noticeably worse.
