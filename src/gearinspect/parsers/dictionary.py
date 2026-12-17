"""Scoped TR/EN/DE report vocabulary with Unicode normalization.

Terms map printed labels to stable concepts (flank, device result, column
headers). Every entry is scoped to one format/vendor and one language:
synonyms are never shared across vendors or standards (DOCUMENT_PARSING.md).
Only formats with a validated template have entries; today that is the
SYNTHETIC format GI-SYNTH-1. No vendor vocabulary is invented.

Matching is exact after normalization (NFKC, whitespace collapsed); there is
no fuzzy matching, because a near-miss (e.g. OCR reading ``sag`` for
``sağ``) must stay unknown instead of being guessed. The original text is
always kept by the caller.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from gearinspect.synthetic import report_format as fmt


def normalize_text(text: str) -> str:
    """Canonical form for comparison only (never stored in place of the source text).

    NFKC unifies composed/decomposed letters (``ğ`` vs ``g`` + combining breve),
    the micro sign and Greek mu, and full-width forms. Case is preserved:
    ``i.O.`` and ``I.O.`` are different printed tokens and Turkish casing
    (``I``/``ı``, ``İ``/``i``) must not be folded by a generic rule.
    """
    return " ".join(unicodedata.normalize("NFKC", text).split())


@dataclass(frozen=True, slots=True)
class Term:
    scope: str  # format or vendor id, e.g. "GI-SYNTH-1"
    language: str  # "tr", "en", "de"
    field: str  # "flank", "result", "header"
    text: str  # printed form
    concept: str  # stable machine value


class Vocabulary:
    def __init__(self, terms: tuple[Term, ...]) -> None:
        self.terms = terms
        index: dict[tuple[str, str, str, str], set[str]] = {}
        for t in terms:
            index.setdefault((t.scope, t.language, t.field, normalize_text(t.text)), set()).add(t.concept)
        self._index = index

    def lookup(self, scope: str, language: str, field: str, text: str | None) -> str | None:
        """Concept for ``text``, or None if unknown or ambiguous (never guessed)."""
        if text is None:
            return None
        concepts = self._index.get((scope, language, field, normalize_text(text)))
        if not concepts or len(concepts) != 1:
            return None
        return next(iter(concepts))

    def languages(self, scope: str) -> tuple[str, ...]:
        return tuple(sorted({t.language for t in self.terms if t.scope == scope}))


def _synthetic_terms() -> tuple[Term, ...]:
    terms: list[Term] = []
    for language, lang in fmt.LANGUAGES.items():
        for text, concept in lang["flanks"].items():  # type: ignore[attr-defined]
            terms.append(Term(fmt.FORMAT_ID, language, "flank", text, concept))
        for text, concept in lang["results"].items():  # type: ignore[attr-defined]
            terms.append(Term(fmt.FORMAT_ID, language, "result", text, concept))
        for column, text in lang["headers"].items():  # type: ignore[attr-defined]
            terms.append(Term(fmt.FORMAT_ID, language, "header", text, column))
    return tuple(terms)


VOCABULARY = Vocabulary(_synthetic_terms())
