"""Earlier recorded analyses related to a question or a run. Only what was actually recorded.

One entry per part (re-measurements are not independent examples). Stored AI commentaries are never
read. Documents held back for independent validation or hold-out testing are never used.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from gearinspect.domain.enums import Verdict
from gearinspect.domain.reference import PROTECTED_SPLITS

MAX_CASES = 3
MAX_SCANNED = 500  # newest analyses looked at
MAX_NOTES = 2


@dataclass(frozen=True, slots=True)
class Case:
    run_id: str
    part: str
    file: str
    date: str
    verdict: str
    disposition: str
    parameters: tuple[str, ...]  # out of limit, shared with the question or the run
    notes: tuple[str, ...]  # engineer notes on the part, as written
    analyses: int  # analyses of this part behind this one entry
    same_part: bool


def protected_documents(repository: Any) -> set[str]:
    from gearinspect.app.reference import ReferenceArchive

    return {i.document_id for i in ReferenceArchive(repository, None, None).items() if i.split in PROTECTED_SPLITS}


def _file_name(repository: Any, run: Any) -> str:
    doc = repository.get_document(run.document_id) if run.document_id is not None else None
    return doc["original_name"] if doc else str(run.id)[:8]


def similar(repository: Any, parts: Any, *, parameters: set[str], run_id: str | None = None,
            part_code: str | None = None, brand: str | None = None, limit: int = MAX_CASES) -> list[Case]:
    roots = parts.chain_roots()
    summaries = repository.list_runs(MAX_SCANNED)
    links = parts.run_links([s.id for s in summaries])
    blocked = protected_documents(repository)
    own_root = roots.get(run_id) if run_id else None
    own_part = links.get(run_id).part if run_id and links.get(run_id) else None
    seen_chains: set[str] = set()
    groups: dict[str, list[tuple[Any, Any, Any]]] = {}
    for summary in summaries:  # newest first: the first of a correction chain is its latest version
        root = roots.get(summary.id, summary.id)
        if root in seen_chains or root == own_root:
            continue
        seen_chains.add(root)
        run = repository.get_run(summary.id)
        if run is None or (run.document_id is not None and str(run.document_id) in blocked):
            continue
        link = links.get(summary.id)
        part = link.part if link is not None else None
        raw = run.report_info.part_number_raw if run.report_info is not None else None
        key = part.id if part is not None else (raw or str(run.document_id or root))
        groups.setdefault(key, []).append((summary, run, part))
    out: list[tuple[int, str, Case]] = []
    for entries in groups.values():
        summary, run, part = entries[0]
        nok = {r.parameter_id for _s, other, _p in entries for r in other.results if r.verdict is Verdict.NOK}
        shared = tuple(sorted(nok & parameters))
        raw = run.report_info.part_number_raw if run.report_info is not None else None
        label = part.raw_code if part is not None else (raw or "—")
        same = bool((part is not None and own_part is not None and part.id == own_part.id)
                    or (part_code and label.casefold() == part_code.casefold()))
        if not same and not shared:
            continue
        vendor = run.report_info.vendor if run.report_info is not None else None
        score = 10 * same + 2 * len(shared) + bool(brand and vendor and brand.casefold() == vendor.casefold())
        notes = tuple(n.text for n in (parts.notes(part.id) if part is not None else [])[-MAX_NOTES:])
        out.append((score, summary.created_at, Case(
            summary.id, label, _file_name(repository, run), summary.created_at,
            run.scoped_verdict.verdict.value, run.human_disposition.value, shared, notes, len(entries), same)))
    out.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [c for _s, _d, c in out[:limit]]
