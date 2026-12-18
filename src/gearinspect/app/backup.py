"""Manual backup and verified restore of the data folder (05B). No Qt.

Backup  = consistent database copy (SQLite online backup API) + original documents + settings, with a
          manifest of SHA-256 hashes and a per-table digest of the database content. Written to a
          ``.partial`` folder and renamed only when complete; existing backups are never overwritten.
Verify  = every file hash, database integrity check, known schema, table digests, and every stored
          document of the database present with its recorded hash.
Restore = verify first; copy into a **new** folder (never an existing one, never the active one);
          verify the copy again. The active data folder is not touched. Switching to the restored
          folder is a separate, explicit step (``config.set_active_data_root``) after a restart.

Excluded (rebuildable or not data): derived/, models/, exports/, logs/, backups/, documents/.staging.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .config import SUBDIRECTORIES, DataPaths

BACKUP_FORMAT = "gearinspect-backup-1"
MANIFEST = "manifest.json"
DB_RELATIVE = "database/inspection.db"
COPIED_FOLDERS = ("documents", "settings")
SKIPPED_NAMES = {".staging"}
SPACE_MARGIN = 1.10  # require 10 % more free space than the copy needs


class BackupError(RuntimeError):
    """Refused or failed; ``code`` is a stable reason code (translated in the UI)."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


@dataclass(frozen=True, slots=True)
class BackupResult:
    path: Path
    files: int
    total_bytes: int
    schema_revision: str | None


@dataclass(frozen=True, slots=True)
class VerifyReport:
    path: Path
    ok: bool
    problems: tuple[str, ...]  # stable codes with detail, e.g. "HASH_MISMATCH: documents/ab/…"
    files: int = 0
    total_bytes: int = 0
    schema_revision: str | None = None
    created_at: str | None = None
    app_version: str | None = None
    runs: int | None = None
    documents: int | None = None


@dataclass(frozen=True, slots=True)
class RestoreReport:
    target: Path
    verify_source: VerifyReport
    verify_copy: VerifyReport
    extra: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.verify_source.ok and self.verify_copy.ok


Cancel = Callable[[], bool]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def _source_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for folder in COPIED_FOLDERS:
        base = root / folder
        if not base.is_dir():
            continue
        for dirpath, dirnames, names in os.walk(base, followlinks=False):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIPPED_NAMES)
            for name in sorted(names):
                path = Path(dirpath) / name
                if path.is_file() and not path.is_symlink():
                    files.append(path)
    return files


def db_digest(db_file: Path) -> dict[str, dict[str, object]]:
    """Row count and SHA-256 of every table's rows (rowid order), read-only."""
    conn = sqlite3.connect(f"{db_file.resolve().as_uri()}?mode=ro", uri=True)
    try:
        tables = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        digest: dict[str, dict[str, object]] = {}
        for table in tables:
            h = hashlib.sha256()
            count = 0
            try:
                cursor = conn.execute(f'SELECT * FROM "{table}" ORDER BY rowid')  # noqa: S608 - names from sqlite_master
            except sqlite3.OperationalError:
                cursor = conn.execute(f'SELECT * FROM "{table}"')  # noqa: S608
            for row in cursor:
                h.update(repr(tuple(row)).encode("utf-8"))
                h.update(b"\n")
                count += 1
            digest[table] = {"rows": count, "sha256": h.hexdigest()}
        return digest
    finally:
        conn.close()


def _schema_revision(db_file: Path) -> str | None:
    conn = sqlite3.connect(f"{db_file.resolve().as_uri()}?mode=ro", uri=True)
    try:
        try:
            row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
        except sqlite3.OperationalError:
            return None
        return row[0] if row else None
    finally:
        conn.close()


def estimate_backup_bytes(paths: DataPaths) -> int:
    db = paths.database_file
    total = db.stat().st_size if db.exists() else 0
    return total + sum(p.stat().st_size for p in _source_files(paths.root))


def create_backup(paths: DataPaths, *, app_version: str, cancel: Cancel | None = None,
                  target_parent: Path | None = None) -> BackupResult:
    """Write a complete, verified-on-write backup folder; never overwrites an existing one."""
    db = paths.database_file
    if not db.is_file():
        raise BackupError("BACKUP_NO_DATABASE", str(db))
    parent = target_parent or (paths.root / "backups")
    parent.mkdir(parents=True, exist_ok=True)
    needed = estimate_backup_bytes(paths)
    free = shutil.disk_usage(parent).free
    if free < needed * SPACE_MARGIN:
        raise BackupError("BACKUP_NO_SPACE", f"{needed} > {free}")
    name = f"full_{_stamp()}"
    target = parent / name
    n = 2
    while target.exists() or target.with_name(target.name + ".partial").exists():
        target = parent / f"{name}_{n}"
        n += 1
    work = target.with_name(target.name + ".partial")
    work.mkdir()
    try:
        entries: list[dict[str, object]] = []
        db_copy = work / DB_RELATIVE
        db_copy.parent.mkdir(parents=True)
        source = sqlite3.connect(str(db))
        try:
            dest = sqlite3.connect(str(db_copy))
            try:
                source.backup(dest)
            finally:
                dest.close()
        finally:
            source.close()
        entries.append({"path": DB_RELATIVE, "size": db_copy.stat().st_size, "sha256": _sha256(db_copy)})
        for src in _source_files(paths.root):
            if cancel and cancel():
                raise BackupError("CANCELED")
            rel = src.relative_to(paths.root).as_posix()
            dst = work / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            digest = _sha256(dst)
            if digest != _sha256(src):  # file changed or copy damaged while copying
                raise BackupError("BACKUP_COPY_MISMATCH", rel)
            entries.append({"path": rel, "size": dst.stat().st_size, "sha256": digest})
        revision = _schema_revision(db_copy)
        content = db_digest(db_copy)
        manifest = {
            "format": BACKUP_FORMAT,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "app_version": app_version,
            "schema_revision": revision,
            "source_root": str(paths.root),
            "files": entries,
            "database_digest": content,
            "counts": {"runs": content.get("analysis_runs", {}).get("rows"),
                       "documents": content.get("documents", {}).get("rows")},
        }
        (work / MANIFEST).write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        report = verify_backup(work)
        if not report.ok:
            raise BackupError("BACKUP_VERIFY_FAILED", "; ".join(report.problems[:5]))
        work.rename(target)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)  # only our own unfinished folder
        raise
    total = sum(int(e["size"]) for e in entries)  # type: ignore[call-overload]
    return BackupResult(path=target, files=len(entries), total_bytes=total, schema_revision=revision)


def verify_backup(folder: Path, *, cancel: Cancel | None = None) -> VerifyReport:
    """Check a backup (or restored) folder against its manifest. Never changes anything."""
    from gearinspect.persistence.database import is_known_revision

    problems: list[str] = []
    manifest_file = folder / MANIFEST
    try:
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return VerifyReport(folder, False, (f"MANIFEST_UNREADABLE: {type(exc).__name__}",))
    if manifest.get("format") != BACKUP_FORMAT:
        return VerifyReport(folder, False, (f"FORMAT_UNKNOWN: {manifest.get('format')}",))
    listed: dict[str, dict[str, object]] = {}
    total = 0
    for entry in manifest.get("files", []):
        rel = str(entry.get("path", ""))
        if not rel or rel.startswith("/") or ".." in Path(rel).parts:
            problems.append(f"PATH_INVALID: {rel}")
            continue
        listed[rel] = entry
        path = folder / rel
        if cancel and cancel():
            return VerifyReport(folder, False, ("CANCELED",))
        if not path.is_file():
            problems.append(f"FILE_MISSING: {rel}")
            continue
        size = path.stat().st_size
        total += size
        if size != entry.get("size") or _sha256(path) != entry.get("sha256"):
            problems.append(f"HASH_MISMATCH: {rel}")
    for folder_name in ("database", *COPIED_FOLDERS):
        base = folder / folder_name
        if base.is_dir():
            for path in base.rglob("*"):
                if path.is_file():
                    rel = path.relative_to(folder).as_posix()
                    if rel not in listed:
                        problems.append(f"FILE_NOT_IN_MANIFEST: {rel}")
    db = folder / DB_RELATIVE
    revision = None
    runs = documents = None
    if DB_RELATIVE not in listed or not db.is_file():
        problems.append("DATABASE_MISSING")
    elif not any(p.startswith("HASH_MISMATCH: " + DB_RELATIVE) for p in problems):
        try:
            conn = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)
            try:
                check = conn.execute("PRAGMA integrity_check").fetchone()
                if not check or check[0] != "ok":
                    problems.append(f"DATABASE_INTEGRITY: {check[0] if check else '?'}")
                stored = conn.execute("SELECT stored_path, sha256 FROM documents").fetchall()
            finally:
                conn.close()
            revision = _schema_revision(db)
            if revision is None or not is_known_revision(revision):
                problems.append(f"SCHEMA_UNKNOWN: {revision}")
            if revision != manifest.get("schema_revision"):
                problems.append("SCHEMA_NOT_AS_RECORDED")
            content = db_digest(db)
            if content != manifest.get("database_digest"):
                problems.append("DATABASE_DIGEST_MISMATCH")
            runs = int(content.get("analysis_runs", {}).get("rows", 0))  # type: ignore[call-overload]
            documents = int(content.get("documents", {}).get("rows", 0))  # type: ignore[call-overload]
            for stored_path, sha in stored:
                if not stored_path:
                    continue
                entry = listed.get(Path(stored_path).as_posix())
                if entry is None:
                    problems.append(f"DOCUMENT_MISSING: {stored_path}")
                elif entry.get("sha256") != sha:
                    problems.append(f"DOCUMENT_HASH_DIFFERS: {stored_path}")
        except sqlite3.DatabaseError as exc:
            problems.append(f"DATABASE_UNREADABLE: {type(exc).__name__}")
    return VerifyReport(folder, not problems, tuple(problems), files=len(listed), total_bytes=total,
                        schema_revision=revision, created_at=manifest.get("created_at"),
                        app_version=manifest.get("app_version"), runs=runs, documents=documents)


def default_restore_target(active_root: Path) -> Path:
    """A new sibling folder next to the active data folder (never the active folder itself)."""
    base = active_root.parent / f"{active_root.name}_restored_{_stamp()}"
    target, n = base, 2
    while target.exists() or target.with_name(target.name + ".partial").exists():
        target = base.with_name(f"{base.name}_{n}")
        n += 1
    return target


def restore_backup(backup: Path, target: Path, *, active_root: Path | None = None,
                   cancel: Cancel | None = None) -> RestoreReport:
    """Verify ``backup``, copy it into the new folder ``target`` and verify the copy.

    Refused (nothing written) if the backup does not verify, if ``target`` exists, or if it is the
    active data folder or lies inside it or inside the backup.
    """
    source_report = verify_backup(backup, cancel=cancel)
    if not source_report.ok:
        raise BackupError("RESTORE_SOURCE_INVALID", "; ".join(source_report.problems[:5]))
    target = Path(target)
    resolved = target.resolve()
    if target.exists():
        raise BackupError("RESTORE_TARGET_EXISTS", str(target))
    for guarded in (backup, active_root):
        if guarded is None:
            continue
        g = Path(guarded).resolve()
        if resolved == g or g in resolved.parents:
            raise BackupError("RESTORE_TARGET_NOT_ALLOWED", str(target))
    manifest = json.loads((backup / MANIFEST).read_text(encoding="utf-8"))
    needed = sum(int(e["size"]) for e in manifest["files"])
    target.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(target.parent).free < needed * SPACE_MARGIN:
        raise BackupError("BACKUP_NO_SPACE", str(needed))
    work = target.with_name(target.name + ".partial")
    if work.exists():
        raise BackupError("RESTORE_TARGET_EXISTS", str(work))
    work.mkdir()
    try:
        for entry in manifest["files"]:
            if cancel and cancel():
                raise BackupError("CANCELED")
            rel = str(entry["path"])
            dst = work / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(backup / rel, dst)
        shutil.copy2(backup / MANIFEST, work / MANIFEST)
        copy_report = verify_backup(work, cancel=cancel)
        if not copy_report.ok:
            raise BackupError("RESTORE_COPY_INVALID", "; ".join(copy_report.problems[:5]))
        for name in SUBDIRECTORIES:
            (work / name).mkdir(exist_ok=True)
        (work / MANIFEST).rename(work / "backups" / f"restored_from_{backup.name}_{MANIFEST}")
        work.rename(target)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)  # only our own unfinished folder
        raise
    return RestoreReport(target=target, verify_source=source_report,
                         verify_copy=VerifyReport(target, True, (), files=copy_report.files,
                                                  total_bytes=copy_report.total_bytes,
                                                  schema_revision=copy_report.schema_revision,
                                                  created_at=copy_report.created_at,
                                                  app_version=copy_report.app_version,
                                                  runs=copy_report.runs, documents=copy_report.documents))
