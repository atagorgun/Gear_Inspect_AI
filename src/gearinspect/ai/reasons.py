"""One place that turns a stable AI code ("AI_TIMEOUT:120 s", "AI_CERTIFICATE_INVALID") into a sentence."""

from __future__ import annotations

from gearinspect.localization import Translator

_PREFIXES = ("ai.code.", "assistant.reason.", "commentary.reason.")


def known(tr: Translator, code: str) -> str | None:
    return next((tr.t(p + code) for p in _PREFIXES if tr.has(p + code)), None)


def text(tr: Translator, reason: str | None, *, detail: bool = True) -> str:
    """The sentence for ``reason``; the technical detail follows in brackets unless ``detail`` is False."""
    code, _sep, more = (reason or "").partition(":")
    shown = known(tr, code.strip()) or code.strip() or "—"
    more = more.strip()
    return f"{shown} ({more})" if detail and more else shown
