# 05B — Data foundation (parts, links, labels, archive, backup/restore)

Part of `tasks/05_ui_and_data_management.md`. No reader change, no OCR change, no evaluation change.

## Scope
- Additive migration `0005_parts_foundation` (details: `docs/DATABASE.md`): parts, part revisions,
  part values, drawing documents and reading snapshots, part links (runs and drawings,
  LINK / UNLINK history), labels and label assignments, archive records. All append-only.
  Existing rows are not rewritten; the automatic pre-upgrade backup runs first.
- `persistence/parts_repository.py`: create part (similar code → suggestion only, a person
  confirms), add revision (never overwritten, no automatic latest), link/unlink a run per
  correction chain with self-reported author and reason, labels, archive/restore with reason.
  Pages that use these records come in 05C–05E; 05B only shows the link state.
- Analyses list: new column "Part" — "not linked to a part" or "part · Rev. x".
- Settings → "Backup and restore": back up now, verify a backup, restore into a new folder,
  make the restored folder active at next start, return to the default folder
  (`app/backup.py`, pointer file in `app/config.py`). Long operations run in the background.

## Not in scope
Part pages, drawing page, filters, labels UI, archive UI (05C–05E); scheduled or automatic
backups; deleting old backups (no automatic deletion).

## Acceptance (tests: `tests/test_05b_data_foundation.py`)
- A 0004 (0.3.0) database upgrades losslessly: every existing table digest identical, backup taken (T37).
- Downgrade to 0004 and upgrade again keeps existing data.
- Backup → restore: identical database digest, document hashes and run snapshots; active folder
  unchanged and not switched (T32, T38).
- Damaged, incomplete or unlisted files, newer schema → restore refused, nothing written (T39).
- Restore target existing or inside the active folder/backup → refused.
- Similar part number → suggestion only (T40); archive is hide-with-log (T47, data layer).
