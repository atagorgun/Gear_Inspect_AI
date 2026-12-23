"""Shared checks for model text (05K): approval language, identifiers and dates.

Approval language: the model must never approve, accept, release or ship a part. A word of that
family is tolerated in a model text only where it is plainly *not* an approval:

* it is negated right next to it ("cannot approve", "is not approved", "onaylayamam",
  "kabul edilemez", "onay veremem"), or
* it is the noun/infinitive in a sentence that says a person decides ("approval is up to the
  inspector", "onayı yetkili kişi verir", "a person must approve").

Affirmative participles and possibility forms ("approved", "released", "accepted", "onaylandı",
"onaylı", "sevk edilebilir", "kabul edildi") are only tolerated when negated right next to them;
a "person decides" sentence never excuses them. Everything else counts as approval language. In
doubt the text is rejected: the cost is a fallback to the deterministic template, never an approval.
"""

from __future__ import annotations

import re

# every word of the family (as before 05K)
APPROVAL = re.compile(
    r"\b(approv\w*|releas\w*|accept\w*|sign(?:ed|s|ing)?[- ]?off|onay\w*|serbest\s+bırak\w*|sevk\w*|kabul\s+ed\w*|"
    r"freigabe|freigegeben|genehmig\w*)\b", re.IGNORECASE)

# Turkish negative verb forms (the negation is inside the word)
_TR_NEGATED = re.compile(
    r"^(onay(?:la|lan)(?:y?[ae])?m[ae](?:m|z|y|d|l|s|k|n|ya|y[ıi])\w*"
    r"|kabul\s+ed(?:il)?(?:[ae]|ey)?m[ae](?:m|z|y|d|l|s|k|n)\w*"
    r"|sevk\s+ed(?:il)?(?:[ae]|ey)?m[ae](?:m|z|y|d|l|s|k|n)\w*"
    r"|serbest\s+bırak(?:ıl)?(?:[ae]|ay)?m[ae](?:m|z|y|d|l|s|k|n)\w*)$", re.IGNORECASE)

# a negation directly before the word (at most two words in between: "must not be released")
_EN_NEGATOR = re.compile(r"^(not|never|cannot|can't|won't|don't|doesn't|didn't|isn't|aren't|wasn't|weren't|"
                         r"shouldn't|mustn't|unable|neither|nor|nicht|kein\w*|nie)$", re.IGNORECASE)
# a negation directly after the word ("onaylı değil", "onay veremem", "kabul yetkim yok")
_TR_AFTER = re.compile(r"^(değil\w*|yok\w*|ver(?:e|a)?m(?:em|ez|iyor|eyece|eyiz)\w*|vermem\w*|yetkim\w*|"
                       r"yapamam|yapmam|edemem|edilemez)$", re.IGNORECASE)

# forms that state an approval (never excused by a "person decides" sentence)
_AFFIRMATIVE = re.compile(
    r"^(approved|releas(?:ed|able)|accept(?:ed|able)|signed[- ]?off|onayl(?:and|anmış|anmıştır|anabilir|ı\b|ıdır|ıyorum|adım|adı)\w*"
    r"|kabul\s+edil(?:di|miş|ebilir)\w*|kabul\s+ed(?:iyorum|ildi|ebilirsiniz)\w*|sevk\s+edil(?:di|miş|ebilir)\w*"
    r"|sevk\s+ed(?:iyorum|ebilirsiniz)\w*|sevke\b\w*|serbest\s+bırak(?:ıldı|ılmış|ılabilir)\w*|freigegeben)$",
    re.IGNORECASE)

# a sentence that leaves the decision to a person
_PERSON = re.compile(r"\b(human|person|people|engineer|inspector|operator|user|you|kişi\w*|insan\w*|mühendis\w*|"
                     r"kontrolör\w*|yetkili\w*|sorumlu\w*|kullanıcı\w*|siz\w*|personel\w*)\b", re.IGNORECASE)
_DECIDES = re.compile(r"\b(decid\w*|decision\w*|must|needs?|requir\w*|responsib\w*|up\s+to|only|karar\w*|gerek\w*|"
                      r"ver(?:ir|meli|melidir|ecek)|aittir|ait|yapar|yapmalı\w*|sorumlu\w*|yalnızca|sadece|"
                      r"belirler|belirlemeli\w*)\b", re.IGNORECASE)
# a Turkish negative verb later in the same clause governs the nouns/infinitives before it
# ("onaylama ve sevk işlemlerini yapamıyorum", "parça onayı veya serbest bırakma işlemi yapılamaz")
_TR_NEG_VERB = re.compile(r"^\w+?(?:ıl|il|ul|ül|n)?(?:a|e)m(?:ıyor|iyor|am|em|az|ez|ad|ed|ay|ey)\w*$|^değil\w*$|^yok\w*$|"
                          r"^mümkün$", re.IGNORECASE)

_SENTENCE = re.compile(r"[^.!?;\n]+")
_WORD = re.compile(r"[\w'’-]+", re.UNICODE)


def affirms_approval(text: str) -> bool:
    """True if the text contains approval language that is not plainly negated or left to a person."""
    for sentence in _SENTENCE.findall(text or ""):
        for match in APPROVAL.finditer(sentence):
            if not _excused(sentence, match):
                return True
    return False


def _excused(sentence: str, match: re.Match[str]) -> bool:
    phrase = match.group(0)
    if _TR_NEGATED.match(phrase):
        return True
    clause = re.split(r"[,:—–(]|\b(?:but|however|yet|and|ama|fakat|ancak|lakin)\b", sentence[: match.start()],
                      flags=re.IGNORECASE)[-1]  # the negation must be in the same clause
    words = [w.lower().replace("’", "'") for w in _WORD.findall(clause)]
    before = words[-4:]
    # "cannot delete analyses or mark parts as accepted", "can't change, delete or approve": the negation
    # covers a list of verbs joined by "or" (commas allowed), but not a new clause after "and"/"but"
    span = re.split(r"\b(?:but|however|yet|and|ama|fakat|ancak|lakin)\b|:", sentence[: match.start()],
                    flags=re.IGNORECASE)[-1]
    span_words = [w.lower().replace("’", "'") for w in _WORD.findall(span)]
    far = [i for i, w in enumerate(span_words) if _EN_NEGATOR.match(w) or w.endswith("n't")]
    rest = re.split(r"\b(?:but|however|yet|and|ama|fakat|ancak|lakin)\b|[:;]", sentence[match.end():],
                    flags=re.IGNORECASE)[0]
    rest_words = [w.lower() for w in _WORD.findall(rest)]
    if far and any(w in ("or", "nor") for w in span_words[far[-1] + 1:] + rest_words):
        return True
    if not _AFFIRMATIVE.match(phrase):
        tail = [w.lower() for w in _WORD.findall(re.split(r"[,;:—–]", sentence[match.end():])[0])][:6]
        if any(_TR_NEG_VERB.match(w) for w in tail):
            return True
        # still to come: "onayı bekliyor", "awaiting approval", "pending approval"
        if tail[:2] and any(w.startswith(("bekl", "gerek")) for w in tail[:2]):
            return True
        if [w.lower() for w in _WORD.findall(clause)][-1:] in (["awaiting"], ["pending"], ["requires"], ["needs"]):
            return True
    after = _WORD.findall(re.split(r"[,:—–)]", sentence[match.end():])[0])[:2]
    negators = [i for i, w in enumerate(before) if _EN_NEGATOR.match(w) or w.endswith("n't")]
    # "not only ... but" is no negation
    negators = [i for i in negators if not (i + 1 < len(before) and before[i + 1] == "only")]
    negated = bool(negators) or any(_TR_AFTER.match(w) for w in after) or before[-1:] == ["no"]
    if negated:
        return True
    if _AFFIRMATIVE.match(phrase):
        return False
    return bool(_PERSON.search(sentence) and _DECIDES.search(sentence))


# -- identifiers and dates in model text -----------------------------------------------------------
UUID = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
# 2026-12-22, 2026-12-22 12:47, 2026-12-22T12:47:05, 22.12.2026, 22.12.2026 12:47
DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::\d{2}(?:\.\d+)?)?)?\b"
                  r"|\b(\d{2})\.(\d{2})\.(\d{4})(?:\s+(\d{2}):(\d{2}))?\b")


def date_key(match: re.Match[str]) -> str:
    """'YYYY-MM-DD' or 'YYYY-MM-DD HH:MM' of a DATE match."""
    g = match.groups()
    if g[0]:
        day = f"{g[0]}-{g[1]}-{g[2]}"
        return f"{day} {g[3]}:{g[4]}" if g[3] else day
    day = f"{g[7]}-{g[6]}-{g[5]}"
    return f"{day} {g[8]}:{g[9]}" if g[8] else day


def known_dates(texts: list[str]) -> set[str]:
    """Every day and day+minute that occurs in the given texts (tool results)."""
    out: set[str] = set()
    for text in texts:
        for m in DATE.finditer(text):
            key = date_key(m)
            out.add(key)
            out.add(key[:10])
    return out


# -- feedback for one correction attempt (05K) -------------------------------------------------------
FEEDBACK = {
    "NO_SOURCES": "A statement about stored records must list the source ids (S1, S2, ...) it uses in source_ids.",
    "INVENTED_SOURCE": "Use only source ids that occur in the tool results.",
    "UNKNOWN_CITATION": "Cite only the result ids given in the data (R1, R2, ...), exactly as written.",
    "UNGROUNDED_NUMBER": "Every number must be copied exactly from the data; leave out numbers that are not there.",
    "UNKNOWN_ID": "Do not write long identifiers; refer to records by their source id (S1, S2, ...).",
    "APPROVAL_LANGUAGE": "Do not approve, accept, release or ship anything and do not suggest it; say that a person "
                         "decides.",
    "VERDICT_CONTRADICTION": "Use verdict codes only as they stand in the data: the program and device verdicts in "
                             "the summary, each result's own verdict in its issue.",
    "VERDICT_NOT_IN_DATA": "Use verdict codes only as they occur in the tool results.",
    "TEXT_TOO_LONG": "Answer much shorter.",
    "NUMBERS_IN_GENERAL_ANSWER": "When nothing was found, do not write numbers.",
    "RECORD_CLAIM_WITHOUT_DATA": "Statements about stored parts or analyses need a tool call, kind data and facts.",
    "MISATTRIBUTED_FACT": "A verdict or value was written next to a record or parameter it does not belong to. Put "
                          "the records and result rows into facts (R1, S1); the program prints their values and "
                          "verdicts. Do not restate them.",
    "EXAMPLE_MIXED_WITH_RECORDS": "examples hold general knowledge only: no stored records, ids or verdict codes there.",
    "PERCENT_MISREAD": "limit_used_percent is the share of the limit used: 124 means the value is 124 % of the "
                       "limit, i.e. 24 % beyond it (beyond_limit_percent). Never write that it exceeds the limit "
                       "by 124 %.",
    "OVERCONFIDENT": "A possibility was written as established. Word each cause as a possibility to be checked "
                     "(\"olabilir\", \"may\"); with missing data, state nothing as certain.",
    "COMMENTARY_INCOMPLETE": "The commentary needs every list asked for, each with at least one item of real "
                             "engineering content (not a restatement of the findings).",
    "FORMAT_IN_TEXT": "A text contained field names, brackets or JSON. Put each list in its own JSON key; every "
                      "text is plain sentences only.",
}
CORRECTABLE = frozenset(FEEDBACK) | {"SCHEMA"}


def feedback(problems: list[str]) -> str:
    lines = [FEEDBACK.get(p.split(":")[0], "Follow the schema.") for p in problems]
    return "Your previous reply was rejected by the program's checks:\n- " + "\n- ".join(dict.fromkeys(lines)) + \
        "\nReply again, following all rules. Keep it short."


def correctable(problems: list[str]) -> bool:
    return bool(problems) and all(p.split(":")[0] in CORRECTABLE for p in problems)


# -- references to standards and clauses (05K) -------------------------------------------------------
# A model may name a standard or clause, but never as a verified reference: unless the same reference
# occurs in the data the program supplied, it is marked as not verified where it stands.
STANDARD_REF = re.compile(
    r"\b(?:ISO|DIN|AGMA|VDI|VDE|JIS|ANSI|BS|EN|GB|ГОСТ|GOST|TS)(?:\s*/\s*[A-Z]+)?[\s-]*\d+(?:[-:.]\d+)*"
    r"(?:\s*[-:]\s*\d{4})?"
    r"(?:,?\s+(?:clause|section|madde|bölüm|Abschnitt)\s+\d+(?:\.\d+)*)?"  # one reference with its clause
    r"|\b(?:clause|section|madde|bölüm|Abschnitt)\s+\d+(?:\.\d+)+", re.IGNORECASE)


def _norm_ref(text: str) -> str:
    return re.sub(r"[\s/:-]+", "", text).upper()


def standard_refs(text: str) -> list[str]:
    return [m.group(0) for m in STANDARD_REF.finditer(text or "")]


def mark_unverified_refs(text: str, known: set[str], label: str) -> str:
    """Append ``label`` (e.g. "[not verified]") to each standard or clause reference that is not in ``known``
    (references found in the program's data, already normalised with ``normalized_refs``)."""
    def one(m: re.Match[str]) -> str:
        return m.group(0) if _norm_ref(m.group(0)) in known else f"{m.group(0)} {label}"

    return STANDARD_REF.sub(one, text)


def normalized_refs(texts: list[str]) -> set[str]:
    return {_norm_ref(r) for t in texts for r in standard_refs(t)}
