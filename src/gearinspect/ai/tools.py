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
_RUN_ID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")

# Source kinds (what a double-click on a source opens).
RUN = "RUN"
PART = "PART"
DRAWING = "DRAWING"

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
    kind: str  # RUN / PART / DRAWING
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
    """Hands out S1, S2, ... for the records the tools return (one id per kind, object, page)."""

    def __init__(self) -> None:
        self._by_key: dict[tuple[str, str, int | None], Source] = {}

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


_VERDICTS = tuple(v.value for v in Verdict)

TOOL_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec("find_parts", "Parts in the parts library whose code, name or customer contains the text.",
             {"text": Arg("text", default=""), "limit": Arg("limit", default=10)}),
    ToolSpec("find_runs", "Analyses (latest run of each correction chain), newest first. Optional filters: "
                          "text in file name/part/revision/label, part code, program verdict.",
             {"text": Arg("text", default=""), "part_code": Arg("text", default=""),
              "verdict": Arg("choice", default="", choices=("", *_VERDICTS)), "limit": Arg("limit", default=10)}),
    ToolSpec("get_run_summary", "One analysis: device, program and human verdicts, drawing verdict, result "
                                "counts and the results that are not OK, with source pages.",
             {"run_id": Arg("run_id", required=True)}),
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
    if arg.kind == "run_id" and not _RUN_ID.match(text):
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
            kind = {"limit": f"integer 1-{MAX_LIMIT}", "run_id": "run id as returned by a tool",
                    "text": f"text (max {MAX_TEXT_ARG})"}.get(arg.kind, "one of " + ", ".join(repr(c) for c in arg.choices))
            args[key] = kind + (" (required)" if arg.required else "")
        out.append({"name": spec.name, "description": spec.description, "arguments": args})
    return out

