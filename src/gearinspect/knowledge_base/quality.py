"""Which indexed pieces may serve as technical evidence. The index keeps everything; the filter runs
when passages are chosen, so documents already indexed are covered without reading them again."""

from __future__ import annotations

import re

_WORD = re.compile(r"[^\W\d_]{3,}")
_TOKEN = re.compile(r"[^\W\d_]+|\d+(?:[.,]\d+)?")
_VOWEL = re.compile(r"[aeiouyäöüıâîûéè]", re.IGNORECASE)
_SYMBOL = re.compile(r"(?<!\w)[fFcCvVrR](?:[hHfFpP])?[αβ]|[αβ]|\b[fF]_?(?:ALPHA|BETA)\b")
_CONTENTS_TITLE = re.compile(r"^[\W\d]*(?:table of contents|contents|içindekiler|inhalt(?:sverzeichnis)?)\b",
                             re.IGNORECASE)
_LEADER = re.compile(r"(?:\.\s?){4,}\s*\d{1,4}")
_TOC_ENTRY = re.compile(r"(?<![\d.])\d{1,2}(?:\.\d{1,2})+\s+[^\d.=]{3,60}?\s\d{1,4}(?![\d.,])")
_LEGAL = re.compile(r"©|\(c\)\s?(?:19|20)\d\d|all rights reserved|licensed to|licen[cs]e agreement|single.user|"
                    r"(?:reproduction|copying|networking)[^.]{0,40}(?:prohibited|permitted)|no reproduction|"
                    r"copyright (?:office|by|©)|tüm hakları|her hakkı saklı|alle rechte vorbehalten|urheberrecht",
                    re.IGNORECASE)


# the running head or foot of a licensed page: it stands above real text and is taken off, not judged
_HEAD_MARK = re.compile(
    r"(?:\b(?:ISO|DIN|AGMA)(?:/T[RS])?\s?[\d\-]{3,}(?::\d{4})?\s?(?:\([A-Z]\))?\s+)?"
    r"©\s?(?:ISO|DIN|AGMA|IEC)\b(?:\s+(?:ISO|DIN|AGMA)(?:/T[RS])?\s?[\d\-]{3,}(?::\d{4})?\s?(?:\([A-Z]\))?"
    r"|\s+(?:19|20)\d{2})?(?:\s*[-–—]\s*all rights reserved)?", re.IGNORECASE)
_LICENCE_LINE = re.compile(r"licensed to|no reproduction|single.user licen[cs]e|networking permitted", re.IGNORECASE)


def clean(text: str) -> str:
    """The text without page heads and licence footers."""
    lines = []
    for line in text.splitlines():
        if len(line) < 160 and _LICENCE_LINE.search(line):
            continue
        line = _HEAD_MARK.sub(" ", line).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def problem(text: str, kind: str = "TEXT", heading: str = "") -> str | None:
    """A stable code when the piece is no evidence on its own, else None."""
    text = clean(text)
    body = " ".join(text.split())
    words = _WORD.findall(body)
    if len(words) < 3 and not (len(words) >= 2 and _SYMBOL.search(body)):
        return "NO_TEXT"  # a page number, table rules, a lone symbol
    if _CONTENTS_TITLE.match(body) or _CONTENTS_TITLE.match(heading) or len(_LEADER.findall(body)) >= 2 \
            or (len(body) < 250 and _LEADER.search(body)) \
            or len(_TOC_ENTRY.findall(body)) >= 4:
        return "CONTENTS"
    if _LEGAL.search(body) and (len(body) < 700 or len(_LEGAL.findall(body)) > 1):
        return "LEGAL"
    tokens = _TOKEN.findall(body)
    alpha = [t for t in tokens if t[0].isalpha()]
    if kind == "TABLE":
        rows = [r for r in text.splitlines() if "|" in r]
        if rows and not _WORD.search(rows[0]) and not re.match(r"\s*(?:Table|Tabelle|Tablo|Çizelge)", text):
            return "TABLE_NO_HEADER"
        return None
    if len(tokens) >= 8 and sum(t[0].isdigit() for t in tokens) > 0.6 * len(tokens):
        return "NUMBERS_ONLY"
    letters = sum(c.isalpha() for c in body)
    if letters < 0.55 * len(body.replace(" ", "")):
        return "GARBLED"
    if len(alpha) >= 8:
        single = sum(len(t) == 1 and not _SYMBOL.match(t) for t in alpha)
        mute = sum(len(t) >= 3 and not _VOWEL.search(t) and not t.isupper() for t in alpha)
        if single > 0.35 * len(alpha) or mute > 0.3 * len(alpha):
            return "GARBLED"
    return None
