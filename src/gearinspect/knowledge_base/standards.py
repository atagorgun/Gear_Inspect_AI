"""Standard numbers and edition years as written; a year that is not written is never assumed."""

from __future__ import annotations

import re
from dataclasses import dataclass

_SEP = r"[\s\-_]"
_ANY = r"[\s\-_/]{0,2}"
_NATIONAL = r"DIN|BS|NF|TS|UNE|UNI|SN|ÖNORM|NEN|PN"
_BODY = (rf"(?:{_NATIONAL}){_SEP}EN{_SEP}ISO(?:{_ANY}T[RS])?|EN{_SEP}ISO(?:{_ANY}T[RS])?|"
         rf"(?:{_NATIONAL}){_SEP}ISO(?:{_ANY}T[RS])?|(?:{_NATIONAL}){_SEP}EN|"
         rf"ANSI{_ANY}AGMA{_SEP}ISO|AGMA{_SEP}ISO|"
         rf"ISO{_ANY}TR|ISO{_ANY}TS|ANSI{_ANY}AGMA|VDI{_ANY}VDE|GB{_ANY}T|ISO|DIN|AGMA|VDI|JIS|(?-i:EN)|TS")
# a part number is at most three digits and is never the start of a longer number (a year)
_PART = r"(?:-[A-Z]?\d{1,3}(?!\d))"
_STANDARD = re.compile(
    rf"(?<![A-Za-z])({_BODY}){_SEP}{{0,2}}(\d{{3,5}}(?!\d){_PART}{{0,2}})"
    r"(?:(?:\s?[:\-_]\s?|\s\(?)((?:19|20)\d{2})(?!\d))?", re.IGNORECASE)
_AGMA_YEAR = re.compile(r"-([A-Z])(\d{2})$")  # AGMA prints the year in the designation: 2000-A88, 1328-1-B14
# 0.3.0 build 85 and earlier: kept only to recognise (and correct) numbers it stored wrongly
_OLD_STANDARD = re.compile(r"\b(ISO/TR|ISO|DIN EN ISO|DIN|ANSI/AGMA|AGMA|VDI/VDE|VDI|JIS|GB/T|TS)[\s\-]{0,2}"
                           r"([A-Z]?\s?\d{3,5}(?:-[A-Z]?\d{1,3}){0,2})(?:\s?[:\-]\s?((?:19|20)\d{2}))?",
                           re.IGNORECASE)
_CANONICAL = {"ANSIAGMA": "ANSI/AGMA", "VDIVDE": "VDI/VDE", "GBT": "GB/T", "ANSIAGMAISO": "ANSI/AGMA ISO"}


_ISO_TYPE = re.compile(r"ISO(/T[RS])?$")


def _body(text: str) -> str:
    """"din en iso ts" -> "DIN EN ISO/TS"."""
    compact = re.sub(r"[\s\-_/]+", " ", text).strip().upper()
    compact = re.sub(r"\bISO ?(T[RS])$", r"ISO/\1", compact)
    compact = re.sub(r"\bISO(T[RS])$", r"ISO/\1", compact)
    return _CANONICAL.get(re.sub(r"[ /]", "", compact), compact)


@dataclass(frozen=True, slots=True)
class StandardRef:
    body: str
    number: str
    year: str | None

    @property
    def key(self) -> tuple[str, str]:
        """Same number of the same family, whatever the edition. A national adoption ("DIN ISO 1328-1") has the
        key of the ISO document it names; whether the texts are identical is not known (``adoption_of``)."""
        iso = _ISO_TYPE.search(self.body)
        body = iso.group(0) if iso else self.body.replace("ANSI/", "")
        return body, _AGMA_YEAR.sub("", self.number) if "AGMA" in self.body else self.number

    def adoption_of(self, other: StandardRef) -> bool:
        """The same document number published by another body: a candidate, not a proven equivalent."""
        return self.key == other.key and self.body.replace("ANSI/", "") != other.body.replace("ANSI/", "")

    @property
    def text(self) -> str:
        printed = "AGMA" in self.body and _AGMA_YEAR.search(self.number)
        return f"{self.body} {self.number}" + (f":{self.year}" if self.year and not printed else "")


def find(text: str) -> list[StandardRef]:
    out: dict[tuple[str, str, str | None], StandardRef] = {}
    for m in _STANDARD.finditer(text or ""):
        body, number, year = _body(m.group(1)), m.group(2).upper(), m.group(3)
        if "AGMA" in body and year is None:
            suffix = _AGMA_YEAR.search(number)
            if suffix:
                two = int(suffix.group(2))
                year = str(1900 + two if two >= 40 else 2000 + two)
        ref = StandardRef(body, number, year)
        out.setdefault((ref.body, *ref.key, ref.year), ref)
    return list(out.values())


# "1328-1:2013'e göre", "1328-1 standardı": a number without its body names candidates, not one document
_BARE = re.compile(r"(?<![\w.\-:/])(\d{3,5}-\d{1,2})(?::((?:19|20)\d{2}))?(?=['’]?\w{0,4}\s+(?:göre|standar\w*|normun\w*)|"
                   r"\s+(?:standard|says))", re.IGNORECASE)


def find_bare(text: str) -> list[StandardRef]:
    """Standard numbers written without ISO, DIN ... (body ""); only where the text speaks of a standard."""
    return [StandardRef("", m.group(1), m.group(2)) for m in _BARE.finditer(text or "")]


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
