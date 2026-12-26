"""What leaves this computer: names are replaced, and the person sees and approves the text first.

``Gate`` wraps the client of a configured server. Every question passes through it: identifying words the
program knows (part codes, customers, projects, serial numbers, file names, people) and typical patterns
(e-mail addresses, file paths, record ids) are replaced by neutral labels, the text is shown for approval
when the profile asks for that, and the labels in the reply are turned back. A model on this computer is
never wrapped. Replacing names lowers the risk; it cannot recognise every identifying detail in free text,
which is why the approval step exists.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from .provider import AIError, AIProvider, AIStatus

_PATTERNS = (
    ("KISI", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    ("DOSYA", re.compile(r"(?:[A-Za-z]:\\|\\\\)[^\s\"'<>|]+")),
    ("DOSYA", re.compile(r"[^\s\"'<>|/\\\[\]()]+\.(?:pdf|xlsx?|docx?|png|jpe?g|tiff?|txt)\b", re.IGNORECASE)),
    ("KAYIT", re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.IGNORECASE)),
)
_LABEL = re.compile(r"\[([A-Z]+-\d+)\]|(?<![\w-])([A-Z]+-\d+)(?![\w-])")
MIN_TERM = 3


class Anonymizer:
    """Replaces known names; the same name always gets the same label within one conversation step."""

    def __init__(self, terms: Iterable[tuple[str, str]]) -> None:
        """``terms``: (label, text) pairs, for example ("PARCA", "AB-1234-01")."""
        unique = {(text or "").strip(): label for label, text in terms}
        self._terms = sorted(((t, label) for t, label in unique.items() if len(t) >= MIN_TERM),
                             key=lambda x: -len(x[0]))
        self._labels: dict[str, str] = {}
        self._original: dict[str, str] = {}
        self._counts: dict[str, int] = {}

    def _label(self, kind: str, text: str) -> str:
        key = text.casefold()
        if key not in self._labels:
            self._counts[kind] = self._counts.get(kind, 0) + 1
            self._labels[key] = f"[{kind}-{self._counts[kind]}]"
            self._original[self._labels[key]] = text
        return self._labels[key]

    def hide(self, text: str) -> str:
        for term, kind in self._terms:
            # whole words only; a number is not replaced inside a longer number or a decimal value
            pattern = r"(?<![\w])(?<!\d[.,])" + re.escape(term) + r"(?![\w])(?![.,]\d)"
            text = re.sub(pattern, lambda m, k=kind: self._label(k, m.group(0)), text, flags=re.IGNORECASE)
        for kind, compiled in _PATTERNS:
            text = compiled.sub(lambda m, k=kind: self._label(k, m.group(0)), text)
        return text

    def restore(self, value: Any) -> Any:
        if isinstance(value, str):
            # in one pass and with whole numbers: PARCA-1 is not a part of PARCA-10; brackets may be missing
            return _LABEL.sub(lambda m: self._original.get(f"[{m.group(1) or m.group(2)}]", m.group(0)), value)
        if isinstance(value, list):
            return [self.restore(v) for v in value]
        if isinstance(value, dict):
            return {k: self.restore(v) for k, v in value.items()}
        return value


@dataclass(frozen=True, slots=True)
class Outgoing:
    """One text about to be sent, as it will be sent."""

    profile_name: str
    host: str
    model: str
    place: str
    system: str
    prompt: str


# returns True (send), False (do not send); called in the thread that asks the model
Approve = Callable[[Outgoing], bool]


class Unavailable(AIProvider):
    """Stands for a configured model that may not be used now; every question gets the reason."""

    name = "unavailable"
    model = ""
    keep_alive = ""

    def __init__(self, reason: str, model: str = "") -> None:
        self.reason, self.model = reason, model

    def installed_models(self) -> tuple[()]:
        return ()

    def health(self) -> AIStatus:
        return AIStatus(False, self.name, reason=self.reason)

    def generate_json(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
        raise AIError(self.reason)


class Gate(AIProvider):
    def __init__(self, inner: Any, *, anonymizer: Anonymizer | None, approve: Approve | None,
                 preview: bool) -> None:
        self._inner = inner
        self._anonymizer = anonymizer
        self._approve = approve
        self._preview = preview
        self.sent = 0

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__") or name == "_inner":
            raise AttributeError(name)
        return getattr(self._inner, name)

    @property
    def name(self) -> str:  # type: ignore[override]
        return self._inner.name

    @property
    def free_interpretation(self) -> bool:  # type: ignore[override]
        return self._inner.free_interpretation

    def ask_nobody(self) -> None:
        """For automatic work: a text that needs approval is then not sent at all."""
        self._approve = None

    def shares(self, level: str) -> bool:
        return self._inner.shares(level)

    def health(self) -> AIStatus:
        return self._inner.health()

    def context_window(self) -> int | None:
        return self._inner.context_window()

    def generate_json(self, system: str, prompt: str, schema: dict[str, Any], *,
                      images: tuple[bytes, ...] = (), timeout: float | None = None,
                      cancel: Callable[[], bool] | None = None) -> dict[str, Any]:
        if images:  # a picture of a report page cannot be made anonymous
            raise AIError("AI_SHARING_FORBIDS", "images")
        if self._anonymizer is not None:
            system, prompt = self._anonymizer.hide(system), self._anonymizer.hide(prompt)
        if self._preview:
            if self._approve is None:
                raise AIError("AI_APPROVAL_REQUIRED")
            p = self._inner.profile
            if not self._approve(Outgoing(p.name, p.host, self._inner.model, p.place, system, prompt)):
                raise AIError("AI_NOT_APPROVED")
        self.sent += 1
        reply = self._inner.generate_json(system, prompt, schema, timeout=timeout, cancel=cancel)
        return self._anonymizer.restore(reply) if self._anonymizer is not None else reply
