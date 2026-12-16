"""Engine creation and migrations for the local SQLite database."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from alembic.util import CommandError
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import URL

SCRIPT_LOCATION = "gearinspect.persistence:migrations"


class DatabaseVersionError(RuntimeError):
    """The database was written by a newer GearInspect version; it is left untouched."""

    def __init__(self, revision: str) -> None:
        super().__init__(f"database schema {revision!r} is newer than this application supports")
        self.revision = revision


def create_sqlite_engine(db_file: Path) -> Engine:
    """Engine for a local SQLite file with foreign keys ON for every connection.

    The database must be on a local disk; SQLite on network shares is not supported.
    """
    db_file.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(URL.create("sqlite+pysqlite", database=str(db_file)))

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _record) -> None:  # type: ignore[no-untyped-def]
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


def _alembic_config() -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", SCRIPT_LOCATION)
    return cfg


def head_revision() -> str:
    head = ScriptDirectory.from_config(_alembic_config()).get_current_head()
    assert head is not None
    return head


def current_revision(engine: Engine) -> str | None:
    with engine.connect() as conn:
        return MigrationContext.configure(conn).get_current_revision()


def migrate(engine: Engine) -> None:
    """Upgrade the schema to the latest revision inside one transaction."""
    cfg = _alembic_config()
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")


def is_known_revision(revision: str) -> bool:
    try:
        return ScriptDirectory.from_config(_alembic_config()).get_revision(revision) is not None
    except CommandError:
        return False


def backup_database(db_file: Path, backup_dir: Path, label: str) -> Path:
    """Consistent copy of the database (SQLite online backup), never overwriting."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    target = backup_dir / f"inspection_{stamp}_before_{label}.db"
    n = 2
    while target.exists():
        target = backup_dir / f"inspection_{stamp}_before_{label}_{n}.db"
        n += 1
    source = sqlite3.connect(str(db_file))
    try:
        dest = sqlite3.connect(str(target))
        try:
            source.backup(dest)
        finally:
            dest.close()
    finally:
        source.close()
    return target


def open_database(db_file: Path, backup_dir: Path | None = None) -> Engine:
    """Open (and if needed upgrade) the database.

    - A database from a newer application version is refused (fail closed,
      nothing is changed), so an older program cannot damage newer records.
    - Before an existing database is upgraded, a backup copy is written to
      ``backup_dir`` (default: ``<data>/backups``).
    """
    existed = db_file.exists() and db_file.stat().st_size > 0
    engine = create_sqlite_engine(db_file)
    try:
        if existed:
            current = current_revision(engine)
            if current is not None and not is_known_revision(current):
                raise DatabaseVersionError(current)
            if current != head_revision():
                engine.dispose()  # release the file for the backup copy (Windows)
                backup_database(db_file, backup_dir or db_file.parent.parent / "backups",
                                f"upgrade_from_{current or 'empty'}")
        migrate(engine)
    except Exception:
        engine.dispose()
        raise
    return engine
