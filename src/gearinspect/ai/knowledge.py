"""Engineering notes for the assistant (05K): ``knowledge/gear_measurement.json``.

Qualitative notes per measured parameter or engine reason code: what it means, possible causes and
useful checks. Each entry names its source, its scope and its review status; until an engineer has
reviewed an entry it is a draft and the assistant presents it as possible causes, never as fact.
The notes do not limit what the model may discuss: they are one source among its general knowledge.
The file holds no values, tolerances, formulas or clause numbers (checked by a test).
"""

from __future__ import annotations

import json
from functools import lru_cache
from importlib import resources
from typing import Any

FILE = "gear_measurement.json"
MAX_NOTES = 4


@lru_cache(maxsize=1)
def load() -> dict[str, Any]:
    text = resources.files("gearinspect.ai").joinpath("knowledge", FILE).read_text(encoding="utf-8")
    return json.loads(text)


def _lang(value: Any, language: str) -> Any:
    if isinstance(value, dict) and ("tr" in value or "en" in value):
        return value.get(language) or value.get("en")
    if isinstance(value, list):
        return [_lang(v, language) for v in value]
    return value


def notes_for(parameters: list[str], reasons: list[str], language: str) -> list[dict[str, Any]]:
    """Entries for the given parameter ids and reason codes, in the given language (bounded)."""
    data = load()
    statuses = data.get("statuses", {})
    wanted_p, wanted_r = set(parameters), set(reasons)
    out = []
    for entry in data["entries"]:
        if not (wanted_p & set(entry.get("parameters", ())) or wanted_r & set(entry.get("reasons", ()))):
            continue
        out.append({
            "note_id": entry["id"],
            "status": entry["status"],
            "status_text": _lang(statuses.get(entry["status"], {}), language),
            "source": _lang(entry["source"], language),
            "scope": _lang(entry["scope"], language),
            "meaning": _lang(entry["meaning"], language),
            "possible_causes": _lang(entry["possible_causes"], language),
            "checks": _lang(entry["checks"], language),
        })
    return out[:MAX_NOTES]


def entry(note_id: str) -> dict[str, Any] | None:
    return next((e for e in load()["entries"] if e["id"] == note_id), None)
