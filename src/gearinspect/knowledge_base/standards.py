"""Standard numbers and edition years as written; a year that is not written is never assumed."""

from __future__ import annotations

import re
from dataclasses import dataclass

_STANDARD = re.compile(r"\b(ISO/TR|ISO|DIN EN ISO|DIN|ANSI/AGMA|AGMA|VDI/VDE|VDI|JIS|GB/T|TS)[\s\-]{0,2}"
                       r"([A-Z]?\s?\d{3,5}(?:-[A-Z]?\d{1,3}){0,2})(?:\s?[:\-]\s?((?:19|20)\d{2}))?", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class StandardRef:
    body: str
    number: str
    year: str | None

    @property
    def key(self) -> tuple[str, str]:
        """Same standard, whatever the edition."""
        body = self.body.replace("DIN EN ", "").replace("ANSI/", "")
        return body, self.number

    @property
    def text(self) -> str:
        return f"{self.body} {self.number}" + (f":{self.year}" if self.year else "")


def find(text: str) -> list[StandardRef]:
    out: dict[tuple[str, str, str | None], StandardRef] = {}
    for m in _STANDARD.finditer(text or ""):
        ref = StandardRef(m.group(1).upper(), m.group(2).replace(" ", "").upper(), m.group(3))
        out.setdefault((*ref.key, ref.year), ref)
    return list(out.values())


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
