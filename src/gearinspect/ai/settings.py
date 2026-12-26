"""AI settings, stored in the user's data folder (``settings/ai.json``).

AI is OFF until the user enables it and names a model that is already
installed in the local runtime. The Ollama endpoint here is always this computer; other servers are
profiles (``ai/profiles.py``) and are used only in the working mode the user chose. When a model fails
there is no fallback to another server, and nothing is downloaded by GearInspect. No key is stored here.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

DEFAULT_ENDPOINT = "http://127.0.0.1:11434"
# 06A: bounded choices; anything else in the file falls back to the default
TIMEOUT_RANGE_S = (10.0, 600.0)
KEEP_ALIVE_CHOICES = ("0", "5m", "15m", "30m")  # "0": unload right after each answer
# 05K: context window (tokens) and CPU threads; bounded so a model cannot take the whole machine.
CONTEXT_CHOICES = (2048, 4096, 8192)
THREAD_CHOICES = ("auto", "2", "4", "6", "8")  # "auto": the runtime decides
INTERPRETATION_CHOICES = ("auto", "select", "free")  # local Ollama model: see ``OllamaProvider`` in services
SETTINGS_FILE = Path("settings") / "ai.json"


@dataclass(frozen=True, slots=True)
class AISettings:
    enabled: bool = False
    endpoint: str = DEFAULT_ENDPOINT
    model: str = ""  # text model for explanations
    vision_model: str = ""  # optional; candidate readings of image regions
    embedding_model: str = ""  # 06C: optional local embedding model for searching by meaning
    timeout_s: float = 120.0
    keep_alive: str = "0"  # 05K: unload right after each answer (user decision); files keep their own value
    context_tokens: int = 4096  # num_ctx sent with every request (no silent default of the runtime)
    threads: str = "auto"  # num_thread; a number leaves the other cores to other programs
    auto_commentary: bool = True  # P5: comment on each finished analysis in the background (can be switched off)
    # Where a model may run: "LOCAL" (default), "INTERNAL" or "EXTERNAL" (ai/profiles.py)
    mode: str = "LOCAL"
    chat_profile: str = ""  # id of a profile; "" = the Ollama model of this computer named above
    embedding_profile: str = ""  # the same for the search model
    interpretation: str = "auto"
    # P5: whether a person saved that choice; files written before P5 stored the old default "off"
    auto_commentary_set: bool = field(default=False, compare=False)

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
            timeout = float(settings.timeout_s)
        except (TypeError, ValueError):
            return cls()
        if not (TIMEOUT_RANGE_S[0] <= timeout <= TIMEOUT_RANGE_S[1]):
            settings = replace(settings, timeout_s=cls().timeout_s)
        if settings.keep_alive not in KEEP_ALIVE_CHOICES:
            settings = replace(settings, keep_alive=cls().keep_alive)
        if settings.context_tokens not in CONTEXT_CHOICES or isinstance(settings.context_tokens, bool):
            settings = replace(settings, context_tokens=cls().context_tokens)
        if settings.threads not in THREAD_CHOICES:
            settings = replace(settings, threads=cls().threads)
        if settings.mode not in ("LOCAL", "INTERNAL", "EXTERNAL"):
            settings = replace(settings, mode="LOCAL")
        if settings.interpretation not in INTERPRETATION_CHOICES:
            settings = replace(settings, interpretation="auto")
        texts = (settings.endpoint, settings.model, settings.vision_model, settings.embedding_model,
                 settings.chat_profile, settings.embedding_profile)
        if not all(isinstance(v, str) for v in texts) \
                or not isinstance(settings.enabled, bool):
            return cls()
        if not isinstance(settings.auto_commentary, bool):
            settings = replace(settings, auto_commentary=True)
        if raw.get("auto_commentary_set") is not True:
            settings = replace(settings, auto_commentary=True)
        return settings

    def save(self, data_root: Path) -> Path:
        path = Path(data_root) / SETTINGS_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        tmp.replace(path)
        return path
