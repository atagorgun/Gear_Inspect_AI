"""Data-directory configuration (docs/DATABASE.md "Data directory").

Runtime data lives in a writable per-user directory, never in the install
folder. Resolution order: explicit argument > GEARINSPECT_DATA_DIR >
location file (written only when the user makes a verified restored folder
active, 05B) > default. An unusable location file is ignored (default used).
"""

from __future__ import annotations

import json
import logging
import os
import sys
from dataclasses import dataclass
from pathlib import Path

DATA_DIR_ENV = "GEARINSPECT_DATA_DIR"
DATA_DIR_NAME = "GearInspectAI_Data"
LOCATION_FILE_NAME = "gearinspect_data_location.json"
LOCATION_FILE_ENV = "GEARINSPECT_LOCATION_FILE"  # tests only: where the location file is kept

_log = logging.getLogger(__name__)
SUBDIRECTORIES = ("database", "documents", "derived", "models", "exports", "backups", "logs")


def default_data_root() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "GearInspectAI" / DATA_DIR_NAME
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / DATA_DIR_NAME


def location_file() -> Path:
    """Outside every data folder: next to the default data folder."""
    override = os.environ.get(LOCATION_FILE_ENV)
    if override:
        return Path(override)
    return default_data_root().parent / LOCATION_FILE_NAME


def active_data_root_from_location() -> Path | None:
    """Folder chosen by the user (restored and verified), if the location file names a usable one."""
    path = location_file()
    if not path.is_file():
        return None
    try:
        root = Path(json.loads(path.read_text(encoding="utf-8"))["data_root"])
    except (OSError, ValueError, KeyError, TypeError):
        _log.warning("data location file unreadable; using the default data folder")
        return None
    if not (root / "database" / "inspection.db").is_file():
        _log.warning("data location file names a folder without a database; using the default data folder")
        return None
    return root


def set_active_data_root(root: Path | None) -> Path:
    """Use ``root`` from the next start (None: back to the default). Data folders are not touched."""
    path = location_file()
    if root is None:
        if path.exists():
            path.unlink()
        return path
    if not (Path(root) / "database" / "inspection.db").is_file():
        raise ValueError("folder has no database")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps({"data_root": str(Path(root).resolve())}, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    return path


def resolve_data_root(explicit: str | os.PathLike[str] | None = None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    env = os.environ.get(DATA_DIR_ENV)
    if env:
        return Path(env).expanduser().resolve()
    return active_data_root_from_location() or default_data_root()


@dataclass(frozen=True, slots=True)
class DataPaths:
    root: Path

    def __post_init__(self) -> None:
        object.__setattr__(self, "root", Path(self.root))

    @property
    def database_file(self) -> Path:
        return self.root / "database" / "inspection.db"

    def ensure(self) -> DataPaths:
        """Create the directory layout if missing. Never deletes anything."""
        for name in SUBDIRECTORIES:
            (self.root / name).mkdir(parents=True, exist_ok=True)
        return self
