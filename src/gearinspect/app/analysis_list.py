"""Analyses list (05E): one light row per run, filters, search, sort and paging.

Pure Python over rows that were loaded once (no snapshot is parsed), so a filter or a sort over
10 000 runs stays well below one second. Nothing here computes or changes a verdict: the three
verdicts (device, program, human) and the drawing verdict are shown exactly as stored.

Labels and archive state belong to a run's whole correction chain (the root run id), like part
links (05B): a correction creates a new run of the same chain, which keeps them.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from enum import Enum

PAGE_SIZE = 200


class DrawingFilter(str, Enum):
    ANY = "ANY"
    WITH = "WITH"
    WITHOUT = "WITHOUT"


class DataFilter(str, Enum):
    ANY = "ANY"
    REAL = "REAL"
    SYNTHETIC = "SYNTHETIC"


class ArchivedFilter(str, Enum):
    HIDE = "HIDE"  # default: archived chains are hidden
    SHOW = "SHOW"  # archived and active together
    ONLY = "ONLY"


PART_ANY = ""
PART_UNLINKED = "__unlinked__"
VENDOR_ANY = ""
VENDOR_UNKNOWN = "__unknown__"


@dataclass(frozen=True, slots=True)
class RunRow:
    id: str
    root_id: str
    is_latest: bool  # latest run of its correction chain
    created_at: str
    program_verdict: str
    device_verdict: str
    human_disposition: str
    drawing_verdict: str | None
    requirement_scope: str
    policy_id: str
    is_synthetic: bool
    result_count: int
    file_name: str | None
    vendor: str | None
    has_drawing: bool
    part_id: str | None
    part_code: str | None
    revision: str | None
    labels: tuple[str, ...]
    archived: bool
    search_text: str  # casefolded file name, part code, revision, labels, vendor, run id


@dataclass(frozen=True, slots=True)
class RunFilter:
    text: str = ""
    date_from: str | None = None  # YYYY-MM-DD, inclusive (UTC date of the run, as listed)
    date_to: str | None = None
    part: str = PART_ANY  # part id, PART_UNLINKED or PART_ANY
    vendor: str = VENDOR_ANY
    program: frozenset[str] = field(default_factory=frozenset)  # empty = any
    device: frozenset[str] = field(default_factory=frozenset)
    human: frozenset[str] = field(default_factory=frozenset)
    drawing: DrawingFilter = DrawingFilter.ANY
    data: DataFilter = DataFilter.ANY
    labels: frozenset[str] = field(default_factory=frozenset)  # every chosen label must be present
    archived: ArchivedFilter = ArchivedFilter.HIDE
    latest_only: bool = False

    def is_default(self) -> bool:
        return self == RunFilter()

    def cleared(self) -> RunFilter:
        """Every filter off; the search text stays."""
        return replace(RunFilter(), text=self.text)


def build_rows(index: Iterable[dict], *, roots: dict[str, str], links: dict[str, object],
               labels: dict[str, list[str]], archived: set[str]) -> list[RunRow]:
    """Rows from `Repository.run_index_rows()` plus chain roots, part links, labels and archive state."""
    index = list(index)
    parents = {r["parent_run_id"] for r in index if r["parent_run_id"]}
    out = []
    for r in index:
        run_id = r["id"]
        root = roots.get(run_id, run_id)
        link = links.get(run_id)
        part = getattr(link, "part", None)
        revision = getattr(link, "revision", None)
        names = tuple(labels.get(root, ()))
        words = [r["original_name"] or "", part.raw_code if part else "", revision.revision_raw if revision else "",
                 " ".join(names), r["vendor"] or "", run_id]
        out.append(RunRow(
            id=run_id, root_id=root, is_latest=run_id not in parents, created_at=r["created_at"],
            program_verdict=r["program_verdict"], device_verdict=r["device_verdict"],
            human_disposition=r["human_disposition"], drawing_verdict=r["drawing_verdict"],
            requirement_scope=r["requirement_scope"], policy_id=r["policy_id"],
            is_synthetic=bool(r["is_synthetic"]), result_count=int(r["result_count"]),
            file_name=r["original_name"], vendor=r["vendor"], has_drawing=r["drawing_document_id"] is not None,
            part_id=part.id if part else None, part_code=part.raw_code if part else None,
            revision=revision.revision_raw if revision else None, labels=names, archived=root in archived,
            search_text=" ".join(words).casefold()))
    return out


def matches(row: RunRow, f: RunFilter) -> bool:
    if f.archived is ArchivedFilter.HIDE and row.archived:
        return False
    if f.archived is ArchivedFilter.ONLY and not row.archived:
        return False
    if f.latest_only and not row.is_latest:
        return False
    day = row.created_at[:10]
    if f.date_from and day < f.date_from:
        return False
    if f.date_to and day > f.date_to:
        return False
    if f.part == PART_UNLINKED and row.part_id is not None:
        return False
    if f.part not in (PART_ANY, PART_UNLINKED) and row.part_id != f.part:
        return False
    if f.vendor == VENDOR_UNKNOWN and row.vendor:
        return False
    if f.vendor not in (VENDOR_ANY, VENDOR_UNKNOWN) and row.vendor != f.vendor:
        return False
    if f.program and row.program_verdict not in f.program:
        return False
    if f.device and row.device_verdict not in f.device:
        return False
    if f.human and row.human_disposition not in f.human:
        return False
    if f.drawing is DrawingFilter.WITH and not row.has_drawing:
        return False
    if f.drawing is DrawingFilter.WITHOUT and row.has_drawing:
        return False
    if f.data is DataFilter.REAL and row.is_synthetic:
        return False
    if f.data is DataFilter.SYNTHETIC and not row.is_synthetic:
        return False
    if f.labels and not f.labels.issubset(row.labels):
        return False
    if f.text:
        return all(word in row.search_text for word in f.text.casefold().split())
    return True


def filter_rows(rows: Iterable[RunRow], f: RunFilter) -> list[RunRow]:
    return [r for r in rows if matches(r, f)]


# Sort keys per list column (see ui.history.RUN_COLUMNS). Text keys sort case-insensitively;
# an empty value sorts last in ascending order. Ties keep the newest run first.
SORT_KEYS = ("date", "data", "program", "drawing", "device", "human", "scope", "rows", "part", "file")


def _key(row: RunRow, key: str) -> tuple:
    if key == "date":
        return (row.created_at,)
    if key == "rows":
        return (row.result_count,)
    if key == "data":
        return (row.is_synthetic,)
    value = {
        "program": row.program_verdict, "drawing": row.drawing_verdict, "device": row.device_verdict,
        "human": row.human_disposition, "scope": row.requirement_scope,
        "part": f"{row.part_code or ''} {row.revision or ''}".strip(), "file": row.file_name,
    }[key]
    return (value is None or value == "", (value or "").casefold())


def sort_rows(rows: list[RunRow], key: str = "date", descending: bool = True) -> list[RunRow]:
    if key not in SORT_KEYS:
        raise ValueError(key)
    newest_first = sorted(rows, key=lambda r: r.created_at, reverse=True)
    return sorted(newest_first, key=lambda r: _key(r, key), reverse=descending)


def page_count(total: int, size: int = PAGE_SIZE) -> int:
    return max(1, -(-total // size))


def page(rows: list[RunRow], index: int, size: int = PAGE_SIZE) -> list[RunRow]:
    index = min(max(index, 0), page_count(len(rows), size) - 1)
    return rows[index * size:(index + 1) * size]
