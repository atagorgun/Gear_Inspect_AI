"""Allowlisted, typed, read-only assistant tools (task 06B; docs/AI_DESIGN.md "Tools").

This module holds the contract only: tool specifications, argument validation and the source
book. The data access lives in ``gearinspect.app.assistant_data`` and opens a read-only
database connection. The local model can only *name* a tool and give arguments; the
application validates both, runs the tool and decides which sources exist. Nothing the model
writes is executed as code or SQL. Unknown tools and unknown or malformed arguments are
refused with a stable code, and the refusal is shown in the answer's tool log.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from gearinspect.domain.enums import Verdict

MAX_LIMIT = 20
MAX_TEXT_ARG = 80
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_RUN_ID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
                     r"|^[0-9a-fA-F]{8}$")  # 05K: the short id shown in the program (first 8 characters)

# Source kinds (what a double-click on a source opens).
RUN = "RUN"
PART = "PART"
DRAWING = "DRAWING"
LIBRARY = "LIBRARY"  # 06C: a page of a library document (ids K1, K2, ...)

ALL = "ALL"
DATA_CHOICES = ("REAL", "SYNTHETIC")


class ToolError(Exception):
    """A refused tool call (stable ``code``; never contains database text)."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


@dataclass(frozen=True, slots=True)
class Source:
    """A record an answer may cite. Ids (S1, S2, ...) are given by the application, never the model."""

    id: str
    kind: str  # RUN / PART / DRAWING / LIBRARY
    object_id: str  # run id, part id or document id
    label: str  # file name or part code, as stored
    date: str = ""  # analysis time (runs) or import time (drawings); "" = not applicable
    page: int | None = None  # 1-based page where the cited data was read
    region: str = ""  # "x0,y0,x1,y1" in PDF points where available


@dataclass(frozen=True, slots=True)
class ToolResult:
    tool: str
    arguments: dict[str, Any]
    data: dict[str, Any]  # JSON-ready; every record carries a "source" id
    sources: tuple[Source, ...]


@dataclass(frozen=True, slots=True)
class ToolCall:
    """One entry of the answer's tool log (refused calls included)."""

    tool: str
    arguments: dict[str, Any]
    status: str  # OK or the refusal code


class SourceBook:
    """Hands out S1, S2, ... for the records the tools return (one id per kind, object, page), and
    R1, R2, ... for single result rows (05K: a fact the model cites is printed by the program from
    the row itself, so it cannot be attached to the wrong record)."""

    def __init__(self) -> None:
        self._by_key: dict[tuple[str, str, int | None], Source] = {}
        self._results: dict[str, tuple[str, dict[str, Any]]] = {}
        self._result_keys: dict[tuple[Any, ...], str] = {}

    def add_result(self, source_id: str, key: tuple[Any, ...], row: dict[str, Any]) -> str:
        ref = self._result_keys.get(key)
        if ref is None:
            ref = f"R{len(self._results) + 1}"
            self._result_keys[key] = ref
            self._results[ref] = (source_id, row)
        return ref

    def result(self, ref: str) -> tuple[str, dict[str, Any]] | None:
        return self._results.get(ref)

    def result_ids(self) -> list[str]:
        return list(self._results)

    def add(self, kind: str, object_id: str, label: str, *, date: str = "", page: int | None = None,
            region: str = "") -> str:
        key = (kind, str(object_id), page)
        found = self._by_key.get(key)
        if found is None:
            found = Source(f"S{len(self._by_key) + 1}", kind, str(object_id), label or "—", date, page, region)
            self._by_key[key] = found
        return found.id

    def get(self, source_id: str) -> Source | None:
        return next((s for s in self._by_key.values() if s.id == source_id), None)

    def all(self) -> tuple[Source, ...]:
        return tuple(self._by_key.values())


# -- argument specification ------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Arg:
    kind: str  # "text", "limit", "run_id", "choice"
    required: bool = False
    default: Any = None
    choices: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    description: str  # shown to the model (English; the answer language is chosen separately)
    args: Mapping[str, Arg] = field(default_factory=dict)
    one_of: tuple[str, ...] = ()  # at least one of these arguments must be given (05K)


_VERDICTS = tuple(v.value for v in Verdict)

TOOL_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec("find_parts", "Parts in the parts library whose code, name or customer contains the text.",
             {"text": Arg("text", default=""), "limit": Arg("limit", default=10)}),
    ToolSpec("find_runs", "Analyses (latest run of each correction chain), newest first. Optional filters: "
                          "text in file name/part/revision/label, part code, program verdict.",
             {"text": Arg("text", default=""), "part_code": Arg("text", default=""),
              "verdict": Arg("choice", default="", choices=("", *_VERDICTS)), "limit": Arg("limit", default=10)}),
    ToolSpec("get_run_summary", "One analysis: device, program and human verdicts, the engine's reason codes, "
                                "missing data, drawing comparison, every result that is not OK, results that use "
                                "most of their limit, device/program disagreements, verification state, source pages "
                                "and engineering notes. Give run_id (full or the first 8 characters) or the file name.",
             {"run_id": Arg("run_id", default=""), "file": Arg("text", default="")}, one_of=("run_id", "file")),
    ToolSpec("get_part_history", "One part: name, customer, revisions, linked reports (verdicts as stored), "
                                 "linked drawings and notes (notes are quoted text written by people).",
             {"part_code": Arg("text", required=True)}),
    ToolSpec("get_statistics", "Statistics of the reports linked to a part for an explicit cohort (data REAL or "
                               "SYNTHETIC; revision or ALL; vendor or ALL). Counts are reports, not pieces.",
             {"part_code": Arg("text", required=True), "data": Arg("choice", required=True, choices=DATA_CHOICES),
              "revision": Arg("text", default=ALL), "vendor": Arg("text", default=ALL)}),
    ToolSpec("get_drawing_requirements", "Requirements read from the drawings linked to a part, with "
                                         "verification state and source page.",
             {"part_code": Arg("text", required=True)}),
)
TOOLS: dict[str, ToolSpec] = {s.name: s for s in TOOL_SPECS}


def validate_call(name: Any, arguments: Any) -> tuple[ToolSpec, dict[str, Any]]:
    """The tool and its cleaned arguments, or ToolError. Nothing is coerced silently."""
    if not isinstance(name, str) or name not in TOOLS:
        raise ToolError("TOOL_UNKNOWN")
    spec = TOOLS[name]
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        raise ToolError("TOOL_ARGUMENTS_INVALID")
    unknown = [k for k in arguments if k not in spec.args]
    if unknown:
        raise ToolError("TOOL_ARGUMENT_UNKNOWN", str(unknown[0])[:40])
    clean: dict[str, Any] = {}
    for key, arg in spec.args.items():
        if key not in arguments:
            if arg.required:
                raise ToolError("TOOL_ARGUMENT_MISSING", key)
            clean[key] = arg.default
            continue
        clean[key] = _check(key, arg, arguments[key])
    if spec.one_of and not any(clean.get(k) for k in spec.one_of):
        raise ToolError("TOOL_ARGUMENT_MISSING", spec.one_of[0])
    return spec, clean


def _check(key: str, arg: Arg, value: Any) -> Any:
    if arg.kind == "limit":
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MAX_LIMIT:
            raise ToolError("TOOL_ARGUMENT_INVALID", key)
        return value
    if not isinstance(value, str):
        raise ToolError("TOOL_ARGUMENT_INVALID", key)
    if len(value) > MAX_TEXT_ARG or _CONTROL.search(value):
        raise ToolError("TOOL_ARGUMENT_INVALID", key)
    text = value.strip()
    if arg.required and not text:
        raise ToolError("TOOL_ARGUMENT_MISSING", key)
    if arg.kind == "run_id" and text and not _RUN_ID.match(text):
        raise ToolError("TOOL_ARGUMENT_INVALID", key)
    if arg.kind == "choice" and text not in arg.choices:
        raise ToolError("TOOL_ARGUMENT_INVALID", key)
    return text


def catalogue() -> list[dict[str, Any]]:
    """Tool list for the model's prompt."""
    out = []
    for spec in TOOL_SPECS:
        args = {}
        for key, arg in spec.args.items():
            kind = {"limit": f"integer 1-{MAX_LIMIT}", "run_id": "run id as returned by a tool (or its first 8 characters)",
                    "text": f"text (max {MAX_TEXT_ARG})"}.get(arg.kind, "one of " + ", ".join(repr(c) for c in arg.choices))
            args[key] = kind + (" (required)" if arg.required else " (one of " + "/".join(spec.one_of) + ")"
                                if key in spec.one_of else "")
        out.append({"name": spec.name, "description": spec.description, "arguments": args})
    return out

