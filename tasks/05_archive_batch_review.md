# S5 — Archive, batch, corrections and human review

> **Superseded (2026-12-18).** Replaced by `tasks/05_ui_and_data_management.md` (subtasks 05A–05K). Kept for history; do not implement from this file.

Read DATABASE, UI_DESIGN and DECISION_ENGINE. Extend tables/migrations, part/instance/revision mapping, safe reuse of verified drawings, hash dedup distinct from part dedup, history and rerun snapshots. Implement sequential multi-file queue with cancellation and per-file errors. Add human disposition and append-only corrections with source/rationale/self-reported reviewer, no login or authorization claim. Reanalysis retains original. Backup/restore prototype. No auto application of previous concessions. Maintain Excel snapshot consistency.

Tests: T09, T11, T22–T23, T25–T26, T31–T33; batch crash/recovery, uncertain identity, repeat measurements, no overwritten files, separate revisions. Gate: correct archive and queue, history integrity, backup/restore tested. Update PROGRESS and stop.
