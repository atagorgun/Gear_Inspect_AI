"""A standard rule as data: what an engineer enters from a standard they are licensed to use.

The program ships no such rule: it contains no formula, table or clause of any real standard. A rule file
(JSON, docs/STANDARD_RULES.md) names its standard, edition and clauses, the geometry it needs, its range,
the formula or table of each parameter, the rounding and worked examples from an independent source. It can
be used only after every example gives exactly the expected value and a person approved that very content.

This module is pure: reading, checking and calculating. Installing and approving is in ``app/standard_rules``.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, ROUND_UP, Decimal
from typing import Any

from gearinspect.domain.enums import GearType, LimitType
from gearinspect.domain.parameters import BY_ID
from gearinspect.domain.quantities import QuantityError, parse_decimal

from . import formula
from .formula import FormulaError

SCHEMA = 1
MIN_EXAMPLES = 2  # per parameter
MAX_FILE_BYTES = 512 * 1024
# the geometry a rule may ask for: key -> unit. A rule lists only what it uses.
INPUTS: dict[str, str] = {
    "mn": "mm", "z": "1", "d": "mm", "b": "mm", "beta": "deg", "alpha_n": "deg", "x": "1",
    "l_alpha": "mm", "l_beta": "mm"}
MAY_BE_NEGATIVE = frozenset(("x", "beta"))
_ROUNDINGS = {"HALF_UP": ROUND_HALF_UP, "HALF_EVEN": ROUND_HALF_EVEN, "UP": ROUND_UP}
_GEARS = (GearType.SPUR_EXTERNAL, GearType.HELICAL_EXTERNAL, GearType.SPUR_INTERNAL, GearType.HELICAL_INTERNAL)


class RuleError(ValueError):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail = code, detail


@dataclass(frozen=True, slots=True)
class Range:
    """over < value <= to, or min <= value <= max: a rule says which, as its standard does."""

    lower: Decimal | None
    lower_included: bool
    upper: Decimal | None

    def holds(self, value: Decimal) -> bool:
        if self.lower is not None and (value < self.lower or (value == self.lower and not self.lower_included)):
            return False
        return self.upper is None or value <= self.upper


@dataclass(frozen=True, slots=True)
class RoundingStep:
    up_to: Decimal | None  # results up to this value (None: every other result)
    quantum: Decimal


@dataclass(frozen=True, slots=True)
class ParameterDefinition:
    parameter_id: str
    clause: str
    limit_type: LimitType  # UPPER_ONLY, or INTERVAL for a signed deviation (± tolerance)
    formula: str | None
    table: tuple[tuple[tuple[tuple[str, Range], ...], tuple[tuple[int, Decimal], ...]], ...]


@dataclass(frozen=True, slots=True)
class Example:
    parameter_id: str
    grade: int
    inputs: tuple[tuple[str, Decimal], ...]
    expected: Decimal  # µm


@dataclass(frozen=True, slots=True)
class StandardRule:
    rule_id: str
    version: str
    standard: str
    edition: str
    title: str
    source: str  # the document the engineer used
    permission: str  # why it may be used (licence, own calculation rule ...)
    examples_source: str
    synthetic: bool
    gear_types: tuple[GearType, ...]
    inputs: tuple[str, ...]
    grades: tuple[int, ...]  # most to least stringent
    applicability: tuple[tuple[str, Range], ...]
    definitions: tuple[tuple[str, str], ...]  # intermediate values, in order
    parameters: tuple[ParameterDefinition, ...]
    rounding_mode: str
    rounding: tuple[RoundingStep, ...]
    examples: tuple[Example, ...]
    sha256: str

    @property
    def label(self) -> str:
        return f"{self.standard}:{self.edition}"

    def parameter(self, parameter_id: str) -> ParameterDefinition | None:
        return next((p for p in self.parameters if p.parameter_id == parameter_id), None)


# -- reading ----------------------------------------------------------------------------------------------
def _text(data: Mapping[str, Any], key: str, *, limit: int = 300) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise RuleError("RULE_FIELD", key)
    return value.strip()


def _decimal(value: Any, where: str) -> Decimal:
    """Numbers are written as text ("1.5"), so no binary fraction is ever involved."""
    try:
        return parse_decimal(value)
    except (TypeError, QuantityError):
        raise RuleError("RULE_NUMBER", where) from None


def _range(data: Any, where: str) -> Range:
    if not isinstance(data, dict) or not data or set(data) - {"over", "min", "to", "max"} \
            or {"over", "min"} <= set(data) or {"to", "max"} <= set(data):
        raise RuleError("RULE_RANGE", where)
    lower = data.get("over", data.get("min"))
    upper = data.get("to", data.get("max"))
    out = Range(None if lower is None else _decimal(lower, where), "min" in data,
                None if upper is None else _decimal(upper, where))
    if out.lower is not None and out.upper is not None and out.lower >= out.upper:
        raise RuleError("RULE_RANGE", where)
    return out


def _parameter(data: Any, inputs: tuple[str, ...], known: set[str], grades: tuple[int, ...]) -> ParameterDefinition:
    if not isinstance(data, dict):
        raise RuleError("RULE_FIELD", "parameters")
    pid = _text(data, "parameter")
    if pid not in BY_ID:
        raise RuleError("RULE_PARAMETER", pid)
    if data.get("limit") not in ("UPPER", "PLUS_MINUS"):
        raise RuleError("RULE_FIELD", f"{pid}.limit")
    text, rows = data.get("formula"), data.get("table")
    if (text is None) == (rows is None):
        raise RuleError("RULE_FORMULA_OR_TABLE", pid)
    table = []
    if text is not None:
        _check_formula(text, known | {"grade"}, pid)
    else:
        if not isinstance(rows, list) or not rows:
            raise RuleError("RULE_TABLE", pid)
        for n, row in enumerate(rows, 1):
            where = f"{pid} #{n}"
            if not isinstance(row, dict) or not isinstance(row.get("if"), dict) or not isinstance(row.get("values"), dict):
                raise RuleError("RULE_TABLE", where)
            if set(row["if"]) - set(inputs):
                raise RuleError("RULE_INPUT", where)
            values = {k: _decimal(v, where) for k, v in row["values"].items()}
            if not values or any(v <= 0 for v in values.values()) or not set(values) <= {str(g) for g in grades}:
                raise RuleError("RULE_TABLE", where)
            table.append((tuple((k, _range(v, where)) for k, v in row["if"].items()),
                          tuple((int(k), v) for k, v in values.items())))
    return ParameterDefinition(pid, _text(data, "clause"),
                               LimitType.UPPER_ONLY if data["limit"] == "UPPER" else LimitType.INTERVAL, text,
                               tuple(table))


def _check_formula(text: Any, known: set[str], where: str) -> None:
    try:
        unknown = formula.names(text) - known
    except FormulaError as exc:
        raise RuleError(exc.code, f"{where}: {exc.detail}") from None
    if unknown:
        raise RuleError("FORMULA_UNKNOWN_NAME", f"{where}: {', '.join(sorted(unknown))}")


def load(raw: bytes) -> StandardRule:
    """A rule from its file. Raises RuleError for anything unclear: a rule is never completed or guessed."""
    if len(raw) > MAX_FILE_BYTES:
        raise RuleError("RULE_FILE_SIZE")
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise RuleError("RULE_FILE_FORMAT") from None
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise RuleError("RULE_FILE_FORMAT")
    if not isinstance(data.get("synthetic"), bool):
        raise RuleError("RULE_FIELD", "synthetic")
    gears = data.get("gear_types")
    if not isinstance(gears, list) or not gears or any(g not in {x.value for x in _GEARS} for g in gears):
        raise RuleError("RULE_FIELD", "gear_types")
    inputs = data.get("inputs")
    if not isinstance(inputs, list) or not inputs or any(i not in INPUTS for i in inputs) or len(set(inputs)) != len(inputs):
        raise RuleError("RULE_INPUT", "inputs")
    grades = data.get("grades")
    if not isinstance(grades, list) or not grades or any(type(g) is not int for g in grades) \
            or len(set(grades)) != len(grades) or len(grades) > 30:
        raise RuleError("RULE_FIELD", "grades")
    known = set(inputs)
    definitions = []
    for d in data.get("definitions") or []:
        name = _text(d, "name", limit=30) if isinstance(d, dict) else ""
        if not name.isidentifier() or name in known or name == "grade" or name in formula.FUNCTIONS:
            raise RuleError("RULE_FIELD", f"definitions.{name}")
        _check_formula(d.get("formula"), known | {"grade"}, name)
        known.add(name)
        definitions.append((name, d["formula"]))
    ranges = data.get("applicability")
    if not isinstance(ranges, dict) or set(ranges) != set(inputs):  # every input needs its stated range
        raise RuleError("RULE_APPLICABILITY", ", ".join(sorted(set(inputs) ^ set(ranges or {}))))
    params = data.get("parameters")
    if not isinstance(params, list) or not params:
        raise RuleError("RULE_FIELD", "parameters")
    parameters = tuple(_parameter(p, tuple(inputs), known, tuple(grades)) for p in params)
    if len({p.parameter_id for p in parameters}) != len(parameters):
        raise RuleError("RULE_PARAMETER", "parameters")
    rounding = data.get("rounding")
    if not isinstance(rounding, dict) or rounding.get("mode") not in _ROUNDINGS or not isinstance(rounding.get("steps"), list) \
            or not rounding["steps"] or not all(isinstance(s, dict) for s in rounding["steps"]):
        raise RuleError("RULE_ROUNDING")
    steps = tuple(RoundingStep(None if s.get("up_to") is None else _decimal(s["up_to"], "rounding"),
                               _decimal(s.get("quantum"), "rounding")) for s in rounding["steps"])
    bounds = [s.up_to for s in steps[:-1] if s.up_to is not None]
    if steps[-1].up_to is not None or len(bounds) != len(steps) - 1 or bounds != sorted(set(bounds)) \
            or any(s.quantum <= 0 for s in steps):
        raise RuleError("RULE_ROUNDING")
    examples = []
    for n, e in enumerate(data.get("examples") or [], 1):
        where = f"examples #{n}"
        if not isinstance(e, dict) or not isinstance(e.get("inputs"), dict) or set(e["inputs"]) != set(inputs) \
                or e.get("grade") not in grades or e.get("parameter") not in {p.parameter_id for p in parameters}:
            raise RuleError("RULE_EXAMPLE", where)
        examples.append(Example(e["parameter"], e["grade"], tuple((k, _decimal(v, where)) for k, v in e["inputs"].items()),
                                _decimal(e.get("expected_um"), where)))
    return StandardRule(
        _text(data, "rule_id", limit=80), _text(data, "version", limit=30), _text(data, "standard", limit=80),
        _text(data, "edition", limit=30), _text(data, "title"), _text(data, "source"), _text(data, "permission"),
        _text(data, "examples_source"), data["synthetic"], tuple(GearType(g) for g in gears), tuple(inputs),
        tuple(grades), tuple((k, _range(v, k)) for k, v in ranges.items()), tuple(definitions), parameters,
        rounding["mode"], steps, tuple(examples), hashlib.sha256(raw).hexdigest())


# -- calculating --------------------------------------------------------------------------------------------
def out_of_range(rule: StandardRule, inputs: Mapping[str, Decimal]) -> tuple[str, ...]:
    """Inputs that are missing or outside the range the rule states."""
    ranges = dict(rule.applicability)
    return tuple(k for k in rule.inputs if k not in inputs or not ranges[k].holds(inputs[k]))


def rounded(rule: StandardRule, value: Decimal) -> Decimal:
    step = next(s for s in rule.rounding if s.up_to is None or value <= s.up_to)
    count = (value / step.quantum).quantize(Decimal(1), rounding=_ROUNDINGS[rule.rounding_mode])
    return count * step.quantum


def tolerance(rule: StandardRule, parameter_id: str, grade: int, inputs: Mapping[str, Decimal]) -> Decimal | None:
    """The tolerance in µm, or None where the rule gives no value. Raises RuleError outside the rule."""
    p = rule.parameter(parameter_id)
    if p is None or grade not in rule.grades:
        return None
    wrong = out_of_range(rule, inputs)
    if wrong:
        raise RuleError("OUT_OF_RANGE", ", ".join(wrong))
    values = {k: inputs[k] for k in rule.inputs} | {"grade": Decimal(grade)}
    if p.formula is None:
        rows = [dict(v) for cond, v in p.table if all(r.holds(values[k]) for k, r in cond)]
        if len(rows) > 1:
            raise RuleError("RULE_TABLE", f"{parameter_id}: overlapping rows")
        return rows[0].get(grade) if rows else None  # a table value is printed rounded already
    try:
        for name, text in rule.definitions:
            values[name] = formula.evaluate(text, values)
        result = formula.evaluate(p.formula, values)
    except FormulaError as exc:
        raise RuleError(exc.code, exc.detail) from None
    if result <= 0:
        raise RuleError("RULE_RESULT", parameter_id)
    return rounded(rule, result)


@dataclass(frozen=True, slots=True)
class ExampleResult:
    example: Example
    computed: Decimal | None
    error: str | None

    @property
    def passed(self) -> bool:
        return self.computed is not None and self.computed == self.example.expected


@dataclass(frozen=True, slots=True)
class Verification:
    results: tuple[ExampleResult, ...]
    too_few: tuple[str, ...]  # parameters with fewer than MIN_EXAMPLES different examples

    @property
    def passed(self) -> bool:
        return bool(self.results) and not self.too_few and all(r.passed for r in self.results)


def verify(rule: StandardRule) -> Verification:
    """Every worked example, exactly. Passing shows the entry reproduces the examples; whether the examples and
    the source are right is what the approving engineer answers for."""
    results = []
    for e in rule.examples:
        try:
            results.append(ExampleResult(e, tolerance(rule, e.parameter_id, e.grade, dict(e.inputs)), None))
        except RuleError as exc:
            results.append(ExampleResult(e, None, exc.code))
    distinct = {(e.parameter_id, e.grade, e.inputs) for e in rule.examples}
    few = tuple(p.parameter_id for p in rule.parameters
                if sum(1 for d in distinct if d[0] == p.parameter_id) < MIN_EXAMPLES)
    return Verification(tuple(results), few)
