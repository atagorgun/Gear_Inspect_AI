"""Runtime facts: version/build information and install-folder resources.

Works both from a source checkout and from the PyInstaller package. In the
package, read-only resources (examples, licenses) sit next to GearInspect.exe;
user data never lives there (see config.py).
"""

from __future__ import annotations

import json
import sys
from functools import cache
from importlib.resources import files
from pathlib import Path
from typing import Any

from gearinspect import __version__

BUILD_INFO_FILE = "_build_info.json"  # written by the packaging build only


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def install_dir() -> Path:
    """Folder of GearInspect.exe (package) or the repository root (source checkout)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[3]


def examples_dir() -> Path | None:
    path = install_dir() / "examples"
    return path if path.is_dir() else None


def licenses_dir() -> Path | None:
    path = install_dir() / "licenses"
    return path if path.is_dir() else None


@cache
def build_info() -> dict[str, Any]:
    """Build metadata embedded by the packaging step; empty for source runs."""
    try:
        text = files("gearinspect").joinpath(BUILD_INFO_FILE).read_text(encoding="utf-8")
    except (FileNotFoundError, OSError):
        return {}
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def version_text() -> str:
    """e.g. ``0.2.0 (build 12, 3f2a9c1, 2026-12-16)`` or ``0.2.0 (dev)``."""
    info = build_info()
    if not info:
        return f"{__version__} (dev)"
    parts = [f"build {info['build_number']}" if info.get("build_number") else None,
             str(info["commit"])[:7] if info.get("commit") else None,
             str(info["built_at"])[:10] if info.get("built_at") else None]
    details = ", ".join(p for p in parts if p)
    return f"{__version__} ({details})" if details else __version__
