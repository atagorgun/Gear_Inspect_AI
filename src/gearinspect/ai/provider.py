"""Typed AI provider contract (health, structured generation, cancel, timeout)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


class AIError(Exception):
    """Stable ``code`` for the UI and logs; never contains document text."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


class AICancelled(Exception):
    pass


@dataclass(frozen=True, slots=True)
class ModelInfo:
    name: str
    size_bytes: int | None = None
    digest: str | None = None
    family: str | None = None
    parameter_size: str | None = None
    quantization: str | None = None
    remote: bool = False  # an Ollama "cloud" model, served elsewhere: never used through the local runtime
    context_tokens: int | None = None  # as reported by the server
    max_output_tokens: int | None = None


@dataclass(frozen=True, slots=True)
class AIStatus:
    available: bool
    provider: str
    endpoint: str | None = None
    version: str | None = None
    model: str | None = None
    models: tuple[ModelInfo, ...] = ()
    reason: str | None = None  # stable code when not available (or a note when available)
    seconds: float | None = None  # response time of the check


class AIProvider(ABC):
    name: str
    # may the model write its own assessment (checked by the program), or only choose prepared findings?
    free_interpretation: bool = False

    def shares(self, level: str) -> bool:  # noqa: ARG002 - a model on this computer may see everything it needs
        """May this kind of content (``profiles.SHARE_LEVELS``) be sent to the model?"""
        return True

    @abstractmethod
    def health(self) -> AIStatus: ...

    def context_window(self) -> int | None:
        """P4: the context window (tokens) the next call will use; None = not known (a default is used)."""
        return getattr(self, "context_tokens", None)

    @abstractmethod
    def generate_json(self, system: str, prompt: str, schema: dict[str, Any], *,
                      images: tuple[bytes, ...] = (), timeout: float | None = None,
                      cancel: Callable[[], bool] | None = None) -> dict[str, Any]:
        """One structured answer matching ``schema`` (JSON object). Raises AIError/AICancelled."""
