"""Local AI settings, stored in the user's data folder (``settings/ai.json``).

AI is OFF until the user enables it and names a model that is already
installed in the local runtime. Only loopback endpoints are accepted; there
is no cloud fallback and nothing is downloaded by GearInspect.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path

DEFAULT_ENDPOINT = "http://127.0.0.1:11434"
SETTINGS_FILE = Path("settings") / "ai.json"


@dataclass(frozen=True, slots=True)
class AISettings:
    enabled: bool = False
    endpoint: str = DEFAULT_ENDPOINT
    model: str = ""  # text model for explanations
    vision_model: str = ""  # optional; candidate readings of image regions
    timeout_s: float = 120.0
    keep_alive: str = "5m"  # runtime unloads the model after this idle time

    @classmethod
    def load(cls, data_root: Path) -> AISettings:
        path = Path(data_root) / SETTINGS_FILE
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        if not isinstance(raw, dict):
            return cls()
        known = {k: raw[k] for k in cls.__dataclass_fields__ if k in raw}
        try:
            settings = replace(cls(), **known)
            float(settings.timeout_s)
        except (TypeError, ValueError):
            return cls()
        return settings

    def save(self, data_root: Path) -> Path:
        path = Path(data_root) / SETTINGS_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        tmp.replace(path)
        return path
