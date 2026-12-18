"""Disk use of the data folder, per top-level subfolder (read-only; for the home dashboard)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class FolderUsage:
    total_bytes: int
    by_folder: tuple[tuple[str, int], ...]  # (subfolder name, bytes), largest first
    files: int
    unreadable: int  # entries that could not be read (permissions, removed while scanning)


def folder_usage(root: Path) -> FolderUsage:
    """Walk ``root`` without following links. Never raises for single unreadable entries."""
    sizes: dict[str, int] = {}
    files = unreadable = 0

    def on_error(_exc: OSError) -> None:
        nonlocal unreadable
        unreadable += 1

    for dirpath, _dirs, names in os.walk(root, onerror=on_error, followlinks=False):
        rel = Path(dirpath).relative_to(root)
        top = rel.parts[0] if rel.parts else "."
        for name in names:
            try:
                st = os.lstat(os.path.join(dirpath, name))
            except OSError:
                unreadable += 1
                continue
            files += 1
            key = top if rel.parts else "."
            sizes[key] = sizes.get(key, 0) + st.st_size
    ordered = tuple(sorted(sizes.items(), key=lambda kv: (-kv[1], kv[0])))
    return FolderUsage(total_bytes=sum(sizes.values()), by_folder=ordered, files=files, unreadable=unreadable)


def format_bytes(n: int, decimal_comma: bool) -> str:
    units = ("B", "KB", "MB", "GB", "TB")
    value, unit = float(n), 0
    while value >= 1024 and unit < len(units) - 1:
        value /= 1024
        unit += 1
    text = f"{int(value)} {units[unit]}" if unit == 0 else f"{value:.1f} {units[unit]}"
    return text.replace(".", ",") if decimal_comma else text
