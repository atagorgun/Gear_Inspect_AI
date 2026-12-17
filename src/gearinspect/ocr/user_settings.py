"""OCR program chosen by the user (``<data>/settings/ocr.json``).

Only the path of an already installed ``tesseract(.exe)`` is stored. Nothing is
installed, no administrator right and no PATH change is needed, and no
machine-specific path is part of the source code. An empty setting means
automatic discovery (unchanged).
"""

from __future__ import annotations

import json
from pathlib import Path

SETTINGS_FILE = Path("settings") / "ocr.json"


def load_program(data_root: Path) -> Path | None:
    try:
        raw = json.loads((Path(data_root) / SETTINGS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    value = raw.get("tesseract_program") if isinstance(raw, dict) else None
    return Path(value) if isinstance(value, str) and value.strip() else None


def save_program(data_root: Path, program: Path | None) -> Path:
    path = Path(data_root) / SETTINGS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"tesseract_program": str(program) if program else ""}, indent=2),
                   encoding="utf-8")
    tmp.replace(path)
    return path
