"""Standard rules of the company: import, check, approve, withdraw, and the calculation for one analysis.

A rule is usable only while (1) every worked example in it gives exactly the expected value, and (2) a person
approved that very file (its SHA-256). Library documents, AI answers and imported PDFs never become rules.
The calculation is a fifth, separate result: it changes neither the device's result, nor the program's result
by the report limits or by the drawing, nor a person's decision.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import Engine, text

from gearinspect.domain.enums import (
    FieldReadState,
    GearType,
    LimitType,
    ReferencePlane,
    RequirementScope,
    ValueOrigin,
    Verdict,
    VerificationState,
)
from gearinspect.domain.evaluation import evaluate_against
from gearinspect.domain.gear_data import effective_fields
from gearinspect.domain.models import AnalysisRun, Bound
from gearinspect.domain.quantities import Quantity, QuantityError, decimal_to_str, parse_decimal
from gearinspect.rules import definition
from gearinspect.rules.definition import RuleError, StandardRule, Verification

IMPORTED, APPROVED, WITHDRAWN = "IMPORTED", "APPROVED", "WITHDRAWN"
# standards people ask for; none has a rule in the program (docs/STANDARD_RULES.md)
KNOWN_WITHOUT_RULE = ("ISO 1328-1", "ISO 1328-2", "DIN 3962", "ANSI/AGMA 2015-1", "ISO 14253-1")


@dataclass(frozen=True, slots=True)
class RuleState:
    rule: StandardRule
    verification: Verification
    state: str  # IMPORTED / APPROVED / WITHDRAWN
    imported_by: str
    decided_by: str | None
    decided_at: str | None

    @property
    def active(self) -> bool:
        return self.state == APPROVED and self.verification.passed


@dataclass(frozen=True, slots=True)
class CheckRow:
    observation_id: str
    parameter_id: str
    flank: str
    tooth: int | None
    value_um: str | None
    tolerance_um: str | None  # calculated from the rule; None = the rule gives none here
    signed: bool  # ± tolerance
    verdict: str
    reasons: tuple[str, ...]
    report_tolerance_um: str | None  # the limit printed in the report, where it has the same form
    difference_um: str | None  # printed minus calculated
    report_verdict: str
    grade: int | None  # tightest grade of the rule this value meets


@dataclass(frozen=True, slots=True)
class StandardCheck:
    created_at: str
    author: str
    rule_id: str
    rule_version: str
    rule_label: str
    rule_sha256: str
    synthetic: bool
    gear_type: str
    grade: int
    inputs: dict[str, str]
    verdict: str
    missing: tuple[str, ...]  # parameters of the rule that this analysis does not contain
    rows: tuple[CheckRow, ...]


class StandardRules:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    # -- the rule log ------------------------------------------------------------------------------------
    def states(self) -> list[RuleState]:
        """Every imported rule file with its present state, newest first."""
        with self._engine.connect() as conn:
            rows = conn.execute(text("SELECT created_at, action, sha256, content, author FROM standard_rules "
                                     "ORDER BY id")).mappings().all()
        out: dict[str, RuleState] = {}
        for r in rows:
            if r["action"] == IMPORTED:
                try:
                    rule = definition.load(bytes(r["content"]))
                except RuleError:
                    continue  # written by another program version: never used
                if rule.sha256 == r["sha256"]:
                    out[r["sha256"]] = RuleState(rule, definition.verify(rule), IMPORTED, r["author"], None, None)
            elif r["sha256"] in out:
                old = out[r["sha256"]]
                out[r["sha256"]] = RuleState(old.rule, old.verification, r["action"], old.imported_by, r["author"],
                                             r["created_at"])
        return list(out.values())[::-1]

    def active(self, *, synthetic: bool = False) -> list[StandardRule]:
        """Rules that may be used; a synthetic (invented) rule only for synthetic reports."""
        return [s.rule for s in self.states() if s.active and (synthetic or not s.rule.synthetic)]

    def _log(self, action: str, sha256: str, author: str, note: str, content: bytes | None = None) -> None:
        with self._engine.begin() as conn:
            conn.execute(text("INSERT INTO standard_rules (created_at, action, sha256, content, author, note) "
                              "VALUES (:t, :a, :s, :c, :u, :n)"),
                         {"t": datetime.now(timezone.utc).isoformat(), "a": action, "s": sha256, "c": content,
                          "u": author, "n": note})

    def import_file(self, raw: bytes, *, author: str) -> RuleState:
        rule = definition.load(raw)
        author = _name(author)
        states = {s.rule.sha256: s for s in self.states()}
        if rule.sha256 in states:
            raise RuleError("RULE_ALREADY_IMPORTED", rule.rule_id)
        if any(s.rule.rule_id == rule.rule_id and s.rule.version == rule.version for s in states.values()):
            raise RuleError("RULE_VERSION_EXISTS", f"{rule.rule_id} {rule.version}")  # changed content: new version
        self._log(IMPORTED, rule.sha256, author, "", raw)
        return self._state(rule.sha256)

    def approve(self, sha256: str, *, author: str, confirmed: bool, note: str = "") -> RuleState:
        """``confirmed``: the person states that they may use the source and checked formulas and examples."""
        found = self._state(sha256)
        author = _name(author)
        if not confirmed:
            raise RuleError("RULE_NOT_CONFIRMED")
        if not found.verification.passed:
            raise RuleError("RULE_EXAMPLES_FAILED")
        if found.state == APPROVED:
            raise RuleError("RULE_ALREADY_APPROVED")
        same = [s for s in self.states() if s.active and s.rule.label == found.rule.label and s.rule.sha256 != sha256
                and s.rule.synthetic == found.rule.synthetic]
        if same:  # two active rules for one standard and edition would leave the choice to chance
            raise RuleError("RULE_STANDARD_ACTIVE", same[0].rule.rule_id)
        self._log(APPROVED, sha256, author, note)
        return self._state(sha256)

    def withdraw(self, sha256: str, *, author: str, note: str = "") -> RuleState:
        if self._state(sha256).state != APPROVED:
            raise RuleError("RULE_NOT_ACTIVE")
        self._log(WITHDRAWN, sha256, _name(author), note)
        return self._state(sha256)

    def _state(self, sha256: str) -> RuleState:
        found = next((s for s in self.states() if s.rule.sha256 == sha256), None)
        if found is None:
            raise RuleError("RULE_NOT_FOUND")
        return found

    # -- one analysis -----------------------------------------------------------------------------------------
    def check(self, run: AnalysisRun, sha256: str, *, gear_type: str, grade: int, inputs: Mapping[str, str],
              author: str) -> StandardCheck:
        """Calculate and store. ``inputs``: the numbers as the person typed them (decimal point or comma)."""
        rule = next((r for r in self.active(synthetic=run.is_synthetic) if r.sha256 == sha256), None)
        if rule is None:
            raise RuleError("RULE_NOT_ACTIVE")
        result = calculate(run, rule, gear_type=gear_type, grade=grade, inputs=parse_inputs(rule, inputs),
                           author=_name(author))
        with self._engine.begin() as conn:
            conn.execute(text("INSERT INTO standard_checks (created_at, run_id, rule_sha256, author, result_json) "
                              "VALUES (:t, :r, :s, :u, :j)"),
                         {"t": result.created_at, "r": str(run.id), "s": rule.sha256, "u": result.author,
                          "j": json.dumps(asdict(result), ensure_ascii=False)})
        return result

    def checks(self, run_ids: Iterable[str]) -> list[StandardCheck]:
        """Stored calculations of these analysis versions, oldest first."""
        out = []
        with self._engine.connect() as conn:
            for run_id in run_ids:
                out += conn.execute(text("SELECT id, result_json FROM standard_checks WHERE run_id = :r"),
                                    {"r": str(run_id)}).all()
        return [_check(json.loads(j)) for _id, j in sorted(out)]


@dataclass(frozen=True, slots=True)
class Geometry:
    gear_type: str | None
    values: dict[str, str]


_FROM_DRAWING = {  # rule input -> (gear data key, plane that must be printed)
    "mn": ("module", ReferencePlane.NORMAL), "z": ("teeth", None), "d": ("pitch_diameter", None),
    "b": ("face_width", None), "beta": ("helix_angle", None),
    "alpha_n": ("pressure_angle", ReferencePlane.NORMAL), "x": ("profile_shift", None)}


def drawing_geometry(run: AnalysisRun) -> Geometry:
    """Suggestions for the entry form: only values of the attached drawing that a person verified, one
    value each. Everything else stays empty; the person who calculates checks and completes them."""
    if run.drawing is None:
        return Geometry(None, {})
    info = run.drawing.drawing
    fields = effective_fields(info)
    out = {}
    for key, (name, plane) in _FROM_DRAWING.items():
        found = {f.value.value for f in fields
                 if f.key == name and f.value is not None and f.verification_state is VerificationState.HUMAN_VERIFIED
                 and f.read_state in (FieldReadState.READ, FieldReadState.AGREED, FieldReadState.SINGLE_READING)
                 and f.origin is not ValueOrigin.CALCULATED and (plane is None or f.plane is plane)}
        if len(found) == 1:
            out[key] = decimal_to_str(found.pop())
    return Geometry(info.gear_type.value if info.gear_type is not GearType.UNKNOWN else None, out)


def _name(author: str) -> str:
    if not (author or "").strip():
        raise RuleError("AUTHOR_MISSING")
    return author.strip()


def _check(d: dict[str, Any]) -> StandardCheck:
    rows = tuple(CheckRow(**{**r, "reasons": tuple(r["reasons"])}) for r in d["rows"])
    return StandardCheck(**{**d, "rows": rows, "missing": tuple(d["missing"])})


def parse_inputs(rule: StandardRule, typed: Mapping[str, str]) -> dict[str, Decimal]:
    out = {}
    for key in rule.inputs:
        raw = (typed.get(key) or "").strip()
        if not raw:
            raise RuleError("INPUT_MISSING", key)
        try:
            value = parse_decimal(raw, decimal_separator="," if "," in raw else ".")
        except QuantityError:
            raise RuleError("INPUT_NOT_A_NUMBER", key) from None
        if value < 0 and key not in definition.MAY_BE_NEGATIVE or value == 0 and key not in (*definition.MAY_BE_NEGATIVE,):
            raise RuleError("INPUT_NOT_POSITIVE", key)
        if key == "z" and value != value.to_integral_value():
            raise RuleError("INPUT_NOT_WHOLE", key)
        out[key] = value
    wrong = definition.out_of_range(rule, out)
    if wrong:
        raise RuleError("OUT_OF_RANGE", ", ".join(wrong))
    return out


def _bound(tolerance_um: Decimal, limit: LimitType) -> Bound:
    upper = Quantity.of(tolerance_um, "µm")
    if limit is LimitType.UPPER_ONLY:
        return Bound(limit_type=limit, upper=upper)
    return Bound(limit_type=limit, lower=Quantity(-upper.value, upper.unit), upper=upper)


def _printed(bound: Bound | None, limit: LimitType) -> Decimal | None:
    """The report's own tolerance in µm, only when it has the same form as the rule's."""
    if bound is None or bound.upper is None or bound.upper.unit != "mm":
        return None
    if limit is LimitType.UPPER_ONLY:
        return bound.upper.to("µm") if bound.lower is None else None
    if bound.lower is None or bound.lower.value != -bound.upper.value:
        return None
    return bound.upper.to("µm")


def _um(value: Decimal | None) -> str | None:
    return None if value is None else decimal_to_str(value.normalize() + 0)


def calculate(run: AnalysisRun, rule: StandardRule, *, gear_type: str, grade: int, inputs: Mapping[str, Decimal],
              author: str) -> StandardCheck:
    if GearType(gear_type) not in rule.gear_types:
        raise RuleError("GEAR_TYPE_NOT_COVERED", gear_type)
    if grade not in rule.grades:
        raise RuleError("GRADE_NOT_COVERED", str(grade))
    if rule.synthetic and not run.is_synthetic:
        raise RuleError("RULE_NOT_ACTIVE")
    own = {r.observation_id: r for r in run.results}
    rows = []
    for o in run.observations:
        p = rule.parameter(o.parameter_id)
        if p is None:
            continue
        limit = definition.tolerance(rule, p.parameter_id, grade, inputs)
        # the same checks as for every other limit: an unverified or unreadable value is never judged
        result = evaluate_against(o, _bound(limit, p.limit_type) if limit is not None else None, run.policy,
                                  scope=RequirementScope.REPORT_LIMITS, compare_device=False)
        reached = None
        if result.verdict in (Verdict.OK, Verdict.NOK):
            limits = [(definition.tolerance(rule, p.parameter_id, g, inputs), g) for g in rule.grades]
            for t, g in sorted((x for x in limits if x[0] is not None), key=lambda x: x[0]):  # tightest first
                if evaluate_against(o, _bound(t, p.limit_type), run.policy, compare_device=False,
                                    scope=RequirementScope.REPORT_LIMITS).verdict is Verdict.OK:
                    reached = g
                    break
        printed = _printed(o.report_bound, p.limit_type)
        rows.append(CheckRow(
            str(o.id), o.parameter_id, o.flank.value, o.tooth,
            _um(o.value.to("µm")) if o.value is not None and o.value.unit == "mm" else None, _um(limit),
            p.limit_type is LimitType.INTERVAL, result.verdict.value, tuple(c.value for c in result.reason_codes),
            _um(printed), _um(printed - limit) if printed is not None and limit is not None else None,
            own[o.id].verdict.value if o.id in own else Verdict.INSUFFICIENT_DATA.value, reached))
    missing = tuple(p.parameter_id for p in rule.parameters if p.parameter_id not in {r.parameter_id for r in rows})
    found = {r.verdict for r in rows}
    if Verdict.NOK.value in found:
        verdict = Verdict.NOK
    elif found - {Verdict.OK.value}:
        verdict = Verdict.REVIEW_REQUIRED
    elif not found or missing:
        verdict = Verdict.INSUFFICIENT_DATA  # nothing beyond its tolerance, but not everything was measured
    else:
        verdict = Verdict.OK
    return StandardCheck(datetime.now(timezone.utc).isoformat(), author, rule.rule_id, rule.version, rule.label,
                         rule.sha256, rule.synthetic, gear_type, grade,
                         {k: decimal_to_str(v) for k, v in inputs.items()}, verdict.value, missing, tuple(rows))


def template() -> bytes:
    """A rule file to start from. Every number in it is invented and marks the file as synthetic."""
    data = {
        "schema": definition.SCHEMA, "synthetic": True, "rule_id": "MY-RULE", "version": "1",
        "standard": "GI-SYNTH-STANDARD", "edition": "2026", "title": "Invented example - replace every value",
        "source": "none (invented)", "permission": "none needed (invented)",
        "examples_source": "calculated by hand from the invented formula",
        "gear_types": ["SPUR_EXTERNAL", "HELICAL_EXTERNAL"], "inputs": ["mn", "d"], "grades": [5, 6, 7],
        "applicability": {"mn": {"min": "1", "max": "10"}, "d": {"over": "10", "to": "500"}},
        "definitions": [{"name": "size", "formula": "mn + d / 100"}],
        "parameters": [
            {"parameter": "F_ALPHA", "clause": "invented 1", "limit": "UPPER", "formula": "(size + 4) * 2 ** (grade - 5)"},
            {"parameter": "FH_ALPHA", "clause": "invented 2", "limit": "PLUS_MINUS", "table": [
                {"if": {"mn": {"min": "1", "to": "5"}}, "values": {"5": "6", "6": "9", "7": "12"}},
                {"if": {"mn": {"over": "5", "to": "10"}}, "values": {"5": "8", "6": "12", "7": "16"}}]}],
        "rounding": {"mode": "HALF_UP", "steps": [{"up_to": "10", "quantum": "0.5"}, {"quantum": "1"}]},
        "examples": [
            {"parameter": "F_ALPHA", "grade": 5, "inputs": {"mn": "2", "d": "100"}, "expected_um": "7"},
            {"parameter": "F_ALPHA", "grade": 6, "inputs": {"mn": "2.2", "d": "100"}, "expected_um": "14"},
            {"parameter": "FH_ALPHA", "grade": 5, "inputs": {"mn": "2", "d": "100"}, "expected_um": "6"},
            {"parameter": "FH_ALPHA", "grade": 7, "inputs": {"mn": "6", "d": "100"}, "expected_um": "16"}]}
    return json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
