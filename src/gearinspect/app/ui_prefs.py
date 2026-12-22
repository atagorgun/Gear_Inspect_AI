"""Interface preferences kept in the data folder (``settings/ui.json``; 05L revision 2).

Only appearance: theme choice (light / dark / system) and whether decorative animations run.
Unknown or broken values fall back to the defaults; nothing here affects data or verdicts.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path

PREFS_FILE = Path("settings") / "ui.json"
THEME_CHOICES = ("light", "dark", "system")


@dataclass(frozen=True, slots=True)
class UiPrefs:
    theme: str = "light"
    animations: bool = True

    @classmethod
    def load(cls, data_root: Path | None) -> UiPrefs:
        if data_root is None:
            return cls()
        try:
            raw = json.loads((Path(data_root) / PREFS_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        if not isinstance(raw, dict):
            return cls()
        prefs = cls()
        if raw.get("theme") in THEME_CHOICES:
            prefs = replace(prefs, theme=raw["theme"])
        if isinstance(raw.get("animations"), bool):
            prefs = replace(prefs, animations=raw["animations"])
        return prefs

    def save(self, data_root: Path) -> Path:
        if self.theme not in THEME_CHOICES:
            raise ValueError(self.theme)
        path = Path(data_root) / PREFS_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        tmp.replace(path)
        return path
