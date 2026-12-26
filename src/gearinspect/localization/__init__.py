"""TR/EN user-interface strings. All user-facing text comes from these catalogs."""

from __future__ import annotations

import json
import logging
import re
from functools import cache
from importlib.resources import files

SUPPORTED_LANGUAGES = ("tr", "en")

_WITH_UNIT = re.compile(r"(?<![\w.,])(-?\d+)\.(\d+)(?=\s?(?:µm|mm|°|%))")


def unit_numbers(text: str, language: str) -> str:
    """Decimal comma in Turkish running text, only for numbers followed by a unit (never "clause 7.2")."""
    return _WITH_UNIT.sub(r"\1,\2", text) if language == "tr" else text


DEFAULT_LANGUAGE = "tr"

_log = logging.getLogger(__name__)


@cache
def load_catalog(language: str) -> dict[str, str]:
    if language not in SUPPORTED_LANGUAGES:
        raise ValueError(f"unsupported language: {language!r}")
    text = files(__name__).joinpath(f"{language}.json").read_text(encoding="utf-8")
    data = json.loads(text)
    if not isinstance(data, dict) or not all(isinstance(v, str) for v in data.values()):
        raise ValueError(f"invalid catalog {language}")
    return data


class Translator:
    """Looks up localized strings by stable key. Switching language keeps no state."""

    def __init__(self, language: str = DEFAULT_LANGUAGE) -> None:
        self._language = DEFAULT_LANGUAGE
        self.set_language(language)

    @property
    def language(self) -> str:
        return self._language

    def set_language(self, language: str) -> None:
        load_catalog(language)  # validate before switching
        self._language = language

    def has(self, key: str) -> bool:
        return key in load_catalog(self._language)

    def t(self, key: str, **kwargs: object) -> str:
        text = load_catalog(self._language).get(key)
        if text is None:
            _log.warning("missing translation key %s for %s", key, self._language)
            return f"[{key}]"
        return text.format(**kwargs) if kwargs else text
