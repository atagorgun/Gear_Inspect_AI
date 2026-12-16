"""Data-directory configuration (docs/DATABASE.md "Data directory").

Runtime data lives in a writable per-user directory, never in the install
folder. Resolution order: explicit argument > GEARINSPECT_DATA_DIR > default.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

DATA_DIR_ENV = "GEARINSPECT_DATA_DIR"
DATA_DIR_NAME = "GearInspectAI_Data"
SUBDIRECTORIES = ("database", "documents", "derived", "models", "exports", "backups", "logs")


def default_data_root() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "GearInspectAI" / DATA_DIR_NAME
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / DATA_DIR_NAME


def resolve_data_root(explicit: str | os.PathLike[str] | None = None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    env = os.environ.get(DATA_DIR_ENV)
    if env:
        return Path(env).expanduser().resolve()
    return default_data_root()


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
