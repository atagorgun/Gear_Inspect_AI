"""Text normalisation and TR/EN/DE engineering term expansion for searching (no values, no rules)."""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources

from gearinspect.domain import notation

# "F α", "f Hα", "F_α", "f_Hβ" as PDF text often yields them -> one token
_SPLIT_SYMBOL = re.compile(r"(?<!\w)([fcv])\s*[_ ]?\s*(h|f|p)?\s*[_ ]?\s*([αβ])(?!\w)")
_HYPHEN_BREAK = re.compile(r"(\w)[-‐]\n(\w)")
_ID = re.compile(r"(?<![a-z0-9])(f|fh|ff)_(alpha|beta)(?![a-z0-9])")
_GREEK = {"alpha": "α", "beta": "β"}
_WORD = re.compile(r"\w+", re.UNICODE)
# words of almost every gear text: alone they do not make a passage relevant
GENERIC = frozenset(("GEAR", "MEASUREMENT", "FLANK", "CAUSE", "ERROR", "MANUFACTURING"))
_STOP = frozenset((
    "ve", "ile", "bir", "bu", "şu", "o", "mi", "mı", "mu", "mü", "ne", "nedir", "neden", "nasıl", "için", "göre",
    "olabilir", "arasındaki", "fark", "farkı", "yüksek", "çıkabilir", "hangi", "mevcut", "var", "daha", "önce",
    "the", "a", "an", "of", "and", "or", "is", "are", "what", "why", "how", "between", "difference", "does",
    "do", "this", "that", "can", "be", "high", "in", "on", "for", "to", "with", "which",
    "der", "die", "das", "und", "oder", "ist", "was", "wie", "warum",
))


def normalize(text: str) -> str:
    """Lower case, NFKC (subscript letters become letters), joined symbols and hyphenation."""
    text = _HYPHEN_BREAK.sub(r"\1\2", text.replace("­", ""))
    text = unicodedata.normalize("NFKC", text).replace("İ", "i").casefold().replace("ı", "i")
    text = _ID.sub(lambda m: m.group(1) + _GREEK[m.group(2)], text)
    return _SPLIT_SYMBOL.sub(lambda m: m.group(1) + (m.group(2) or "") + m.group(3), text)


@dataclass(frozen=True, slots=True)
class Concept:
    """One thing the user asked about and every spelling that means it."""

    id: str
    phrases: tuple[str, ...]  # normalised
    specific: bool  # a parameter or an engineering term, not a plain word of the question


@lru_cache(maxsize=1)
def _raw() -> dict:
    return json.loads(resources.files(__package__).joinpath("glossary.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def glossary() -> tuple[Concept, ...]:
    raw = _raw()
    out = []
    for group in raw["groups"]:
        words = [*group["symbols"], *group["tr"], *group["en"], *group["de"]]
        if group["id"] in notation.BY_NOTATION_ID:
            view = notation.view(group["id"])
            words += [view.name("tr") or "", view.name("en") or ""]
        phrases = dict.fromkeys(normalize(w).replace("-", " ").replace("_", " ") for w in words if w)
        out.append(Concept(group["id"], tuple(phrases), True))
    return tuple(out)


def translations(text: str, language: str, limit: int = 12) -> list[tuple[str, str]]:
    """(word in the text, its usual word in ``language``) for the glossary terms of a source text, so that a
    model does not translate them word by word."""
    if language not in ("tr", "en"):
        return []
    raw = _raw()
    hay = " ".join(normalize(text).replace("-", " ").split())
    out = []
    for group in raw["groups"]:
        if group["id"] in GENERIC or not group[language]:
            continue
        for other in ("en", "de", "tr"):
            hit = next((w for w in group[other] if other != language
                        and _has(hay, normalize(w).replace("-", " "))), None)
            if hit:
                out.append((hit, group[language][0]))
                break
    return out[:limit]


def corrected_words(text: str, language: str) -> str:
    """Known mistranslations replaced by the technical term."""
    for wrong, right in _raw().get("wrong", {}).get(language, {}).items():
        text = re.sub(re.escape(wrong), right, text, flags=re.IGNORECASE)
    return text


def _has(haystack: str, phrase: str) -> bool:
    """``phrase`` as whole words; a phrase of five letters or more also matches with a suffix (TR, DE)."""
    tail = r"" if len(phrase) >= 5 else r"(?!\w)"
    return re.search(r"(?<!\w)" + re.escape(phrase) + tail, haystack) is not None


def concepts(query: str) -> list[Concept]:
    """The glossary concepts named in ``query``, then its remaining content words."""
    text = " ".join(normalize(query).replace("-", " ").split())
    found: list[Concept] = []
    matched: list[str] = []
    for concept in glossary():
        hits = [p for p in concept.phrases if _has(text, p)]
        if hits:
            found.append(concept)
            matched += hits
    # a general group ("profile deviation") inside a specific one ("total profile deviation") adds nothing
    rest = text
    for phrase in sorted(matched, key=len, reverse=True):
        rest = rest.replace(phrase, " ")
    for word in _WORD.findall(rest):
        if len(word) >= 3 and word not in _STOP and not word.isdigit():
            found.append(Concept(word, (word,), False))
    return found[:12]


def for_parameter(parameter_id: str) -> list[Concept]:
    base = parameter_id.removeprefix("G_").removeprefix("B_")
    own = [c for c in glossary() if c.id == base]
    group = {"α": "PROFILE", "β": "HELIX"}.get(normalize(notation.view(parameter_id).symbol)[-1:], "")
    if not group and base.startswith(("FP", "FU", "RP")):
        group = "PITCH"
    return own + [c for c in glossary() if c.id == group]


def fts_query(items: list[Concept]) -> str:
    """OR of every spelling, each quoted (user text is never FTS5 syntax); prefix match for long words."""
    phrases: list[str] = []
    for concept in items:
        for phrase in concept.phrases:
            quoted = '"' + phrase.replace('"', '""') + '"'
            phrases.append(quoted + ("*" if len(phrase) >= 5 else ""))
    return " OR ".join(dict.fromkeys(phrases))


def matched(items: list[Concept], text: str) -> list[str]:
    """Ids of the concepts that occur in the normalised ``text``."""
    hay = " ".join(text.replace("-", " ").split())
    return [c.id for c in items if any(_has(hay, p) for p in c.phrases)]
