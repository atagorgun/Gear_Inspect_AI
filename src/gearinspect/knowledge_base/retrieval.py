"""What to look up for one analysis. The program builds the query from the stored run."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from gearinspect.domain import notation
from gearinspect.domain.enums import Verdict
from gearinspect.analytics.limit_usage import limit_usage

from . import standards, terms
from .search import Passage, search

NEAR_LIMIT_PERCENT = 80  # for choosing which parameters to read about; no acceptance meaning
MAX_PARAMETERS = 5
ANALYSIS_PASSAGES = 4


@dataclass(frozen=True, slots=True)
class RunQuery:
    parameters: tuple[str, ...]  # outside the limit first, then close to it
    standards: tuple[standards.StandardRef, ...]  # as printed on the report or drawing
    brand: str | None


def of_run(run: Any) -> RunQuery:
    observations = {o.id: o for o in run.observations}
    outside: list[tuple[float, str]] = []
    near: list[tuple[float, str]] = []
    results = list(run.results) + list(run.drawing.results if run.drawing is not None else ())
    for r in results:
        usage = limit_usage(r.normalized_value, r.evaluated_bound).percent
        share = float(usage) if usage is not None else 0.0
        if r.verdict is Verdict.NOK:
            outside.append((share, r.parameter_id))
        elif usage is not None and share >= NEAR_LIMIT_PERCENT:
            near.append((share, r.parameter_id))
    ordered = [p for _s, p in sorted(outside, reverse=True)] + [p for _s, p in sorted(near, reverse=True)]
    parameters = tuple(dict.fromkeys(p for p in ordered if p in notation.BY_NOTATION_ID))[:MAX_PARAMETERS]
    printed = " ; ".join(dict.fromkeys(o.standard_ref for o in observations.values() if o.standard_ref))
    info = run.report_info
    brand = (info.selected_brand or info.vendor) if info is not None else None
    return RunQuery(parameters, tuple(standards.find(printed)), brand)


def allowed_documents(knowledge: Any, query: RunQuery) -> tuple[set[str], set[str]]:
    """(library ids that may be searched, ids to rank first). When the report names a standard with its
    year, other years of that standard are left out; without a year every edition stays, labelled."""
    named = {r.key: r.year for r in query.standards}
    allowed: set[str] = set()
    prefer: set[str] = set()
    for doc in knowledge.documents():
        if not doc["ai_enabled"]:
            continue
        ref = standards.of_document(doc)
        if ref is not None and ref.key in named:
            if named[ref.key] and ref.year and ref.year != named[ref.key]:
                continue
            prefer.add(doc["id"])
        brand = (doc.get("brand") or "").casefold()
        if brand and query.brand:
            if brand not in query.brand.casefold() and query.brand.casefold() not in brand:
                continue  # a manual of another device
            prefer.add(doc["id"])
        allowed.add(doc["id"])
    return allowed, prefer


def for_run(knowledge: Any, run: Any, *, provider: Any = None, limit: int = ANALYSIS_PASSAGES,
            cancel: Any = None) -> tuple[RunQuery, tuple[Passage, ...]]:
    query = of_run(run)
    if not query.parameters:
        return query, ()
    allowed, prefer = allowed_documents(knowledge, query)
    concepts: dict[str, terms.Concept] = {}
    passages: list[Passage] = []
    for parameter in query.parameters:  # one look-up per parameter, so one of them cannot crowd out the rest
        own = terms.for_parameter(parameter)
        concepts.update((c.id, c) for c in own)
        found = search(knowledge, f"{notation.view(parameter).name('en')} causes", concepts=own, provider=provider,
                       library_ids=sorted(allowed), prefer=prefer, limit=2, cancel=cancel)
        for p in found.passages:
            if all(p.chunk_id != x.chunk_id for x in passages):
                passages.append(p)
        if len(passages) >= limit:
            break
    return query, tuple(passages[:limit])
