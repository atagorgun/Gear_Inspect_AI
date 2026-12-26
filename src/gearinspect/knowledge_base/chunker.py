"""Cuts one page into meaningful passages: clause headings, paragraphs and whole tables.

The position in the document (clause number, heading) is carried from page to page. A passage is never
cut through a table; a long table is split between rows with its caption and header row repeated.
Passages that cannot be trusted are flagged; nothing numeric is ever derived from them.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field

MAX_CHARS = 900
MIN_CHARS = 120  # a shorter piece joins the next one of the same section

TEXT, TABLE = "TEXT", "TABLE"
FORMULA_UNVERIFIED = "FORMULA_UNVERIFIED"
TABLE_UNRELIABLE = "TABLE_UNRELIABLE"
OCR_TEXT = "OCR_TEXT"

_CLAUSE = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,4})\.?\s+([^\W\d_].{0,89})$")
_ANNEX = re.compile(r"^(?:Annex|Anhang|Ek)\s+([A-Z])\b.{0,80}$")
_CHAPTER = re.compile(r"^(?:Chapter|Kapitel|Bölüm)\s+(\d{1,2})\b.{0,80}$", re.IGNORECASE)
_CAPTION = re.compile(r"^(?:Table|Tabelle|Tablo|Çizelge)\s*[A-Z]?\.?\d", re.IGNORECASE)
_FOOTNOTE = re.compile(r"^(?:NOTE\b|Note\b|NOT\b|ANMERKUNG\b|Anmerkung\b|Dipnot\b|\*|[a-z]\)\s|[a-z]\s{2,})")
_PAGE_NUMBER = re.compile(r"^(?:(?:Page|Seite|Sayfa)\s+)?(\d{1,4}|[ivxlc]{1,7})$", re.IGNORECASE)
# the foot of a standard's page: "© ISO 2013 – All rights reserved 5" or the number in front of it
_FOOT_NUMBER = re.compile(r"^(?:(\d{1,4}|[ivxlc]{1,7})\s+©.{4,60}|©.{4,60}?\s(\d{1,4}|[ivxlc]{1,7}))$", re.IGNORECASE)
_FORMULA = re.compile(r"=.*(?:[√∑∫±×·^²³]|\b(?:log|sin|cos|tan)\b|\d\s*[*/]\s*\w)|[√∑∫]")


@dataclass(frozen=True, slots=True)
class PageLine:
    text: str
    top: float
    bottom: float
    x0: float = 0.0
    x1: float = 0.0
    block: int = 0  # reading order: column or full-width band (columns.py)


@dataclass(frozen=True, slots=True)
class PageTable:
    bbox: tuple[float, float, float, float]  # x0, top, x1, bottom
    rows: tuple[tuple[str | None, ...], ...]


@dataclass(slots=True)
class Position:
    clause: str = ""
    heading: str = ""
    outline: dict[str, str] = field(default_factory=dict)  # clause number -> title, for the parent clauses

    def parents(self) -> str:
        """Titles of the clauses above the current one ("5.2.1": those of 5 and 5.2)."""
        parts = self.clause.split(".")
        above = (".".join(parts[:n]) for n in range(1, len(parts)))
        return " / ".join(self.outline[c] for c in above if c in self.outline)


@dataclass(slots=True)
class Chunk:
    text: str
    kind: str = TEXT
    clause: str = ""
    heading: str = ""
    bbox: tuple[float, float, float, float] | None = None
    flags: set[str] = field(default_factory=set)
    parents: str = ""  # titles of the clauses above: searched, not shown as this passage's own text


@dataclass(slots=True)
class PageChunks:
    chunks: list[Chunk]
    printed_page: str
    position: Position


def heading_of(line: str) -> tuple[str, str] | None:
    """(clause number, title) when the line reads like a heading."""
    line = line.strip()
    if len(line) > 100 or line.endswith((".", ",", ";", ":")):
        return None
    for pattern, prefix in ((_ANNEX, "Annex "), (_CHAPTER, "")):
        m = pattern.match(line)
        if m:
            return prefix + m.group(1), line
    m = _CLAUSE.match(line)
    if m and len(line.split()) <= 12 and not re.search(r"\d[.,]\d+\s|\s\d+\s+\d+", m.group(2)):
        return m.group(1), m.group(2).strip()
    letters = [c for c in line if c.isalpha()]
    if 4 <= len(letters) and len(line) <= 70 and all(c.isupper() for c in letters):
        return "", line
    return None


def _union(lines: list[PageLine]) -> tuple[float, float, float, float] | None:
    if not lines:
        return None
    return (min(x.x0 for x in lines), min(x.top for x in lines), max(x.x1 for x in lines),
            max(x.bottom for x in lines))


def _printed_page(lines: list[PageLine], height: float) -> tuple[str, list[PageLine]]:
    for line in [*lines[:2], *lines[-2:]]:
        if not height or not (line.bottom < height * 0.1 or line.top > height * 0.88):
            continue
        m = _PAGE_NUMBER.match(line.text.strip()) or _FOOT_NUMBER.match(line.text.strip())
        if m:
            return next(g for g in m.groups() if g), [x for x in lines if x is not line]
    return "", lines


def _split_long(text: str) -> list[str]:
    if len(text) <= MAX_CHARS:
        return [text]
    parts, current = [], ""
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        while len(sentence) > MAX_CHARS:  # no sentence end: cut at a space
            cut = sentence.rfind(" ", 0, MAX_CHARS)
            cut = cut if cut > MIN_CHARS else MAX_CHARS
            parts.append((current + " " + sentence[:cut]).strip() if current else sentence[:cut])
            current, sentence = "", sentence[cut:].strip()
        if current and len(current) + len(sentence) + 1 > MAX_CHARS:
            parts.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    return [*parts, current] if current else parts


def _table_chunks(table: PageTable, caption: str, notes: list[str], position: Position) -> list[Chunk]:
    rows = [[" ".join((c or "").split()) for c in row] for row in table.rows]
    rows = [r for r in rows if any(r)]
    if not rows:
        return []
    width = max(len(r) for r in rows)
    empty = sum(1 for r in rows for c in [*r, *[""] * (width - len(r))] if not c)
    flags = {TABLE_UNRELIABLE} if width < 2 or len(rows) < 2 or empty > 0.4 * width * len(rows) else set()
    header, body = " | ".join(rows[0]), [" | ".join(r) for r in rows[1:]]
    out: list[Chunk] = []
    batch: list[str] = []

    def flush() -> None:
        text = "\n".join(x for x in (caption, header, *batch, *notes) if x)
        out.append(Chunk(text, TABLE, position.clause, position.heading, table.bbox, set(flags),
                         position.parents()))

    size = 0
    for row in body:
        if batch and size + len(row) > MAX_CHARS:
            flush()
            batch, size = [], 0
        batch.append(row)
        size += len(row)
    flush()
    return out


def chunk_page(lines: list[PageLine], tables: list[PageTable], position: Position, *, height: float = 0.0,
               ocr: bool = False) -> PageChunks:
    """Passages of one page in reading order; ``position`` is where the previous page ended."""
    lines = sorted((x for x in lines if x.text.strip()), key=lambda x: (x.block, x.top, x.x0))
    printed, lines = _printed_page(lines, height)
    usable = [t for t in tables if t.rows and any(any(r) for r in t.rows)]

    def table_of(line: PageLine) -> int | None:
        mid = (line.top + line.bottom) / 2
        return next((i for i, t in enumerate(usable) if t.bbox[1] <= mid <= t.bbox[3]
                     and line.x1 > t.bbox[0] and line.x0 < t.bbox[2]), None)

    heights = [x.bottom - x.top for x in lines if x.bottom > x.top]
    line_height = statistics.median(heights) if heights else 10.0
    position = Position(position.clause, position.heading, dict(position.outline))
    chunks: list[Chunk] = []
    para: list[PageLine] = []

    def flush() -> None:
        if not para:
            return
        text = ""
        for line in para:
            piece = line.text.strip()
            if text.endswith("-") and piece[:1].islower():
                text = text[:-1] + piece
            else:
                text = f"{text} {piece}".strip()
        box = _union(para)
        for part in _split_long(text):
            chunks.append(Chunk(part, TEXT, position.clause, position.heading, box, parents=position.parents()))
        para.clear()

    done: set[int] = set()
    i = 0
    while i < len(lines):
        line = lines[i]
        index = table_of(line)
        if index is not None:
            if index not in done:
                done.add(index)
                caption = ""
                if para and _CAPTION.match(para[-1].text.strip()):
                    caption = para.pop().text.strip()
                elif chunks and _CAPTION.match(chunks[-1].text):
                    caption = chunks.pop().text
                flush()
                after = [x for x in lines[i:] if x.top >= usable[index].bbox[3] - 1]
                notes = []
                for x in after[:4]:
                    if not _FOOTNOTE.match(x.text.strip()):
                        break
                    notes.append(x.text.strip())
                chunks.extend(_table_chunks(usable[index], caption, notes, position))
                skip = {id(x) for x in after[: len(notes)]}
                lines = [x for x in lines if id(x) not in skip]
            i += 1
            continue
        found = heading_of(line.text)
        if found:
            flush()
            position.clause, position.heading = found[0] or position.clause, found[1]
            if found[0]:
                position.outline[found[0]] = found[1]
            para.append(line)
            i += 1
            continue
        # a new block starts a new paragraph unless the sentence runs on in the next column
        broken = para and line.block != para[-1].block and not (
            line.text.strip()[:1].islower() and not para[-1].text.rstrip().endswith((".", ":", ";")))
        if para and (broken or line.top - para[-1].bottom > 1.4 * line_height) and not heading_of(para[-1].text):
            flush()
        para.append(line)
        if sum(len(x.text) for x in para) > MAX_CHARS * 1.5:
            flush()
        i += 1
    flush()

    merged: list[Chunk] = []
    for chunk in chunks:
        last = merged[-1] if merged else None
        # a heading with no text of its own ("5 ..." right above "5.1 ...") is not a passage: it joins the next
        bare = bool(last) and "\n" not in last.text and heading_of(last.text) is not None
        if (last and last.kind == TEXT and chunk.kind == TEXT and len(last.text) < MIN_CHARS
                and (bare or last.heading == chunk.heading) and len(last.text) + len(chunk.text) < MAX_CHARS):
            last.text = f"{last.text}\n{chunk.text}"
            last.clause, last.heading, last.parents = chunk.clause, chunk.heading, chunk.parents
            if last.bbox and chunk.bbox:
                last.bbox = (min(last.bbox[0], chunk.bbox[0]), min(last.bbox[1], chunk.bbox[1]),
                             max(last.bbox[2], chunk.bbox[2]), max(last.bbox[3], chunk.bbox[3]))
            continue
        merged.append(chunk)
    for chunk in merged:
        if chunk.kind == TEXT and _FORMULA.search(chunk.text):
            chunk.flags.add(FORMULA_UNVERIFIED)
        if ocr:
            chunk.flags.add(OCR_TEXT)
    return PageChunks(merged, printed, position)
