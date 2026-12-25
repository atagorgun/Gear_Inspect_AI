"""Standard numbers and edition years as written; a year that is not written is never assumed."""

from __future__ import annotations

import re
from dataclasses import dataclass

_SEP = r"[\s\-_]"
_BODY = (rf"DIN{_SEP}EN{_SEP}ISO|DIN{_SEP}EN|DIN{_SEP}ISO|ISO[\s\-_/]{{0,2}}TR|ISO[\s\-_/]{{0,2}}TS|"
         rf"ANSI[\s\-_/]AGMA|VDI[\s\-_/]VDE|GB[\s\-_/]?T|ISO|DIN|AGMA|VDI|JIS|TS")
# a part number is at most three digits and is never the start of a longer number (a year)
_PART = r"(?:-[A-Z]?\d{1,3}(?!\d))"
_STANDARD = re.compile(
    rf"(?<![A-Za-z])({_BODY}){_SEP}{{0,2}}(\d{{3,5}}(?!\d){_PART}{{0,2}})"
    r"(?:(?:\s?[:\-_]\s?|\s\(?)((?:19|20)\d{2})(?!\d))?", re.IGNORECASE)
# 0.3.0 build 85 and earlier: kept only to recognise (and correct) numbers it stored wrongly
_OLD_STANDARD = re.compile(r"\b(ISO/TR|ISO|DIN EN ISO|DIN|ANSI/AGMA|AGMA|VDI/VDE|VDI|JIS|GB/T|TS)[\s\-]{0,2}"
                           r"([A-Z]?\s?\d{3,5}(?:-[A-Z]?\d{1,3}){0,2})(?:\s?[:\-]\s?((?:19|20)\d{2}))?",
                           re.IGNORECASE)
_CANONICAL = {"DINENISO": "DIN EN ISO", "DINEN": "DIN EN", "DINISO": "DIN ISO", "ISOTR": "ISO/TR",
              "ISOTS": "ISO/TS", "ANSIAGMA": "ANSI/AGMA", "VDIVDE": "VDI/VDE", "GBT": "GB/T"}


@dataclass(frozen=True, slots=True)
class StandardRef:
    body: str
    number: str
    year: str | None

    @property
    def key(self) -> tuple[str, str]:
        """Same standard, whatever the edition."""
        body = "ISO" if self.body in ("DIN EN ISO", "DIN ISO") else self.body.replace("ANSI/", "")
        return body, self.number

    @property
    def text(self) -> str:
        return f"{self.body} {self.number}" + (f":{self.year}" if self.year else "")


def find(text: str) -> list[StandardRef]:
    out: dict[tuple[str, str, str | None], StandardRef] = {}
    for m in _STANDARD.finditer(text or ""):
        compact = re.sub(r"[\s\-_/]", "", m.group(1)).upper()
        ref = StandardRef(_CANONICAL.get(compact, compact), m.group(2).upper(), m.group(3))
        out.setdefault((*ref.key, ref.year), ref)
    return list(out.values())


def corrected(stored: str, *titles: str) -> str | None:
    """The right number for a ``stored`` value that the old parser derived from a title, else None (a
    value the user typed is never changed)."""
    for title in titles:
        old = _OLD_STANDARD.search(title or "")
        if old is None:
            continue
        year = f":{old.group(3)}" if old.group(3) else ""
        if stored == f"{old.group(1).upper()} {old.group(2).replace(' ', '').upper()}{year}":
            new = find(title)
            return new[0].text if new and new[0].text != stored else None
    return None


def of_document(doc: dict) -> StandardRef | None:
    """The standard a library document is, from its standard-number field or its title; the year from the
    edition field when the number carries none."""
    found = find(doc.get("standard_number") or "") or find(doc.get("title") or "")
    if not found:
        return None
    ref = found[0]
    if ref.year is None:
        m = re.fullmatch(r"\s*((?:19|20)\d{2})(?:-\d{2})?\s*", doc.get("edition") or "")
        if m:
            ref = StandardRef(ref.body, ref.number, m.group(1))
    return ref
