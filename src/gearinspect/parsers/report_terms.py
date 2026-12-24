"""Shared report vocabulary: printed words -> concepts, per vendor and language (Task 04F).

The data lives in ``parsers/data/report_terms.json`` so that a new template can reuse or add
words without code. Entries are scoped to a vendor and a language (the rule of
``parsers/dictionary.py``: synonyms are never shared across vendors); only the deviation
symbols, which are standard notation, are shared.

Matching is on a normalised form only (NFKC, case folded, whitespace and punctuation
removed): never fuzzy, so a near miss stays unknown.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from functools import cache
from importlib import resources

FILE = "report_terms.json"


def fold(text: str) -> str:
    """Comparison form: NFKC, case folded, only letters and digits kept."""
    t = unicodedata.normalize("NFKC", text).casefold()
    return "".join(ch for ch in t if ch.isalnum())


@dataclass(frozen=True)
class Terms:
    vendor: str
    language: str
    fields: dict[str, dict[str, tuple[str, ...]]]  # field -> concept -> printed forms

    def forms(self, field: str, concept: str) -> tuple[str, ...]:
        try:
            return self.fields[field][concept]
        except KeyError:
            raise KeyError(f"no term {field}/{concept} for {self.vendor}/{self.language}") from None

    def found_in(self, field: str, concept: str, text: str) -> bool:
        """True if one printed form of the concept occurs in ``text`` (normalised)."""
        t = fold(text)
        return any(fold(f) and fold(f) in t for f in self.forms(field, concept))

    def concept_of(self, field: str, text: str) -> str | None:
        """The one concept whose form occurs in ``text``; None if none or several."""
        hits = [c for c in self.fields.get(field, {}) if self.found_in(field, c, text)]
        return hits[0] if len(hits) == 1 else None


@dataclass(frozen=True)
class SymbolRole:
    role: str
    pattern: re.Pattern[str]
    parameters: dict[str, str]  # section concept -> parameter id


@cache
def _data() -> dict:  # type: ignore[type-arg]
    text = resources.files("gearinspect.parsers").joinpath("data", FILE).read_text(encoding="utf-8")
    data = json.loads(text)
    if data.get("schema") != 1:
        raise ValueError("unsupported report_terms schema")
    return data


def terms(vendor: str, language: str) -> Terms:
    raw = _data()["vendors"][vendor][language]
    return Terms(vendor, language, {f: {c: tuple(v) for c, v in cs.items()} for f, cs in raw.items()})


def vendors() -> tuple[str, ...]:
    return tuple(_data()["vendors"])


@cache
def symbol_roles() -> dict[str, SymbolRole]:
    roles = _data()["symbols"]["roles"]
    return {name: SymbolRole(name, re.compile(r["pattern"]), {k: v for k, v in r.items() if k != "pattern"})
            for name, r in roles.items()}


def unit_in_header(text: str) -> str | None:
    """Unit printed in brackets in a column header ("[µm]", "[mm]"); None if not legible.

    Only the bracket form is read; the letters before the closing "m]" decide. Anything
    else (no bracket, other letters) is unknown, never assumed."""
    units = _data()["units"]
    t = unicodedata.normalize("NFKC", text).casefold()
    found: set[str] = set()
    for m in re.finditer(r"[\[\(]\s*([^\s\[\]\(\)]{1,3}?)m\s*[\]\)]", t):
        inner = m.group(1)
        for unit, spec in units.items():
            if inner in spec["bracket_inner_before_m"]:
                found.add(unit)
    return found.pop() if len(found) == 1 else None
