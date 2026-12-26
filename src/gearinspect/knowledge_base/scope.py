"""Which documents may answer a question that names its source. Only the named standard, edition, book
or author is searched; when it is not there, that is said and nothing else takes its place."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from . import standards, terms
from .router import Request

TITLE_PAGES = 2  # a book names its author on its first pages


@dataclass(frozen=True, slots=True)
class Scope:
    ids: frozenset[str] | None = None  # None: no source was named
    notes: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = ()  # (message key, values)
    missing: bool = False  # nothing of what was asked for can be used


def _note(key: str, **values: str) -> tuple[str, tuple[tuple[str, str], ...]]:
    return key, tuple(values.items())


def _family(key: tuple[str, str]) -> tuple[str, str]:
    return key[0].split("/")[0] if key[0].startswith("ISO") else key[0], key[1]


def _named(knowledge: Any, doc: dict[str, Any], name: str) -> bool:
    wanted = terms.normalize(name)
    fields = " ".join(str(doc.get(k) or "") for k in ("title", "brand", "standard_number", "edition"))
    if re.search(rf"\b{re.escape(wanted)}", terms.normalize(fields)):
        return True
    if doc.get("standard_number"):
        return False
    pages = knowledge.page_texts(doc["id"])
    front = " ".join(pages[i][1] for i in sorted(pages) if i < TITLE_PAGES)
    return bool(re.search(rf"\b{re.escape(wanted)}\b", terms.normalize(front)))


def resolve(knowledge: Any, request: Request) -> Scope:
    if not request:
        return Scope()
    docs = knowledge.documents()
    usable = [d for d in docs if d["ai_enabled"] and d["status"] in ("READY", "PARTIAL", "REVIEW")]
    ids: set[str] = set()
    notes: list[tuple[str, tuple[tuple[str, str], ...]]] = []
    refs = {d["id"]: standards.of_document(d) for d in docs}
    for wanted in request.standards:
        numbered = [d for d in docs if refs[d["id"]] is not None and (
            refs[d["id"]].key == wanted.key if wanted.body else refs[d["id"]].key[1] == wanted.number)]
        # the document of the body asked for comes first; an adoption or another type is only a candidate
        same = [d for d in numbered if refs[d["id"]].body == wanted.body] or numbered
        same = same or [d for d in docs if refs[d["id"]] is not None and wanted.body and "/" not in wanted.body
                        and _family(refs[d["id"]].key) == _family(wanted.key)]
        if not same:
            notes.append(_note("kb.source_missing", name=wanted.text))
            continue
        chosen = [d for d in same if d in usable]
        if not chosen:
            notes.append(_note("kb.source_disabled", name=wanted.text))
            continue
        if wanted.year:
            exact = [d for d in chosen if refs[d["id"]].year == wanted.year]
            if not exact:
                unknown = [d for d in chosen if refs[d["id"]].year is None]
                if not unknown:
                    have = sorted({refs[d["id"]].text for d in chosen})
                    notes.append(_note("kb.edition_missing", wanted=wanted.text, have=", ".join(have)))
                    continue
                notes.append(_note("kb.edition_unverified", year=wanted.year))
                exact = unknown
            chosen = exact
        elif len({refs[d["id"]].year for d in chosen}) > 1:
            notes.append(_note("kb.editions_several"))
        other = sorted({refs[d["id"]].text for d in chosen if refs[d["id"]].body.replace("ANSI/", "")
                        != wanted.body.replace("ANSI/", "")})
        if other:
            notes.append(_note("kb.source_candidate", wanted=wanted.text.strip(), have=", ".join(other)))
        ids.update(d["id"] for d in chosen)
    for name in request.names:
        same = [d for d in docs if _named(knowledge, d, name)]
        if not same:
            notes.append(_note("kb.source_missing", name=name))
            continue
        chosen = [d for d in same if d in usable]
        if not chosen:
            notes.append(_note("kb.source_disabled", name=name))
            continue
        ids.update(d["id"] for d in chosen)
    return Scope(frozenset(ids), tuple(notes), missing=not ids)
