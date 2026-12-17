"""Rule records, the registry and rule resolution (docs/GEAR_RULES.md "Rule registry").

A rule record declares everything GEAR_RULES requires. Limits come from a
per-grade table: there is no formula, no interpolation and no extrapolation.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from gearinspect.domain.enums import GearType, LimitType, ReasonCode, RequirementScope, ValueKind
from gearinspect.domain.models import Bound, RuleRef
from gearinspect.domain.quantities import Quantity


@dataclass(frozen=True, slots=True)
class ParameterRule:
    """How one parameter is toleranced by a rule."""

    parameter_id: str
    value_kind: ValueKind
    unit: str
    tolerance_type: LimitType  # UPPER_ONLY (magnitude) or INTERVAL (symmetric signed deviation)


@dataclass(frozen=True, slots=True)
class ReferenceExample:
    """Independent reference example: parameter, value, expected achieved grade (None: no grade)."""

    parameter_id: str
    value: str
    unit: str
    expected_grade: str | None


@dataclass(frozen=True, slots=True)
class RuleRecord:
    rule_id: str
    version: str
    standard: str
    edition: str
    clause: str
    synthetic: bool
    parameters: tuple[ParameterRule, ...]
    geometries: frozenset[GearType]
    inputs: str  # input definitions the table depends on ("none" for the synthetic table)
    applicability: str
    rounding: str
    grades: tuple[str, ...]  # ordered from most to least stringent
    table: dict[str, dict[str, str]]  # grade -> parameter -> limit value (text, exact Decimal)
    reference_examples: tuple[ReferenceExample, ...] = ()
    reviewer: str = ""
    validated_on: str = ""
    mandatory_parameters: frozenset[str] = field(default_factory=frozenset)

    def parameter(self, parameter_id: str) -> ParameterRule | None:
        return next((p for p in self.parameters if p.parameter_id == parameter_id), None)

    def bound(self, grade: str, parameter_id: str) -> Bound | None:
        """Exact table bound for ``grade``; None when the rule does not define it."""
        prule = self.parameter(parameter_id)
        value = self.table.get(grade, {}).get(parameter_id)
        if prule is None or value is None:
            return None
        limit = Quantity.of(value, prule.unit)  # exact text -> canonical unit, no rounding
        if prule.tolerance_type is LimitType.UPPER_ONLY:
            return Bound(limit_type=LimitType.UPPER_ONLY, upper=limit, source=RequirementScope.DRAWING_REQUIREMENTS)
        return Bound(limit_type=LimitType.INTERVAL, lower=Quantity(-limit.value, limit.unit), upper=limit,
                     source=RequirementScope.DRAWING_REQUIREMENTS)


# Validated, edition-specific rules. Empty until authorized sources and engineer-validated
# reference examples exist (docs/DECISIONS.md, open blockers).
VALIDATED_RULES: tuple[RuleRecord, ...] = ()


@dataclass(frozen=True, slots=True)
class Resolution:
    rule: RuleRecord | None
    reason: ReasonCode | None  # None when usable


class RuleRegistry:
    def __init__(self, rules: tuple[RuleRecord, ...] = VALIDATED_RULES,
                 synthetic_rules: tuple[RuleRecord, ...] = ()) -> None:
        self._rules = tuple(rules)
        self._synthetic = tuple(synthetic_rules)
        if any(r.synthetic for r in self._rules) or any(not r.synthetic for r in self._synthetic):
            raise ValueError("synthetic and validated rules must be kept apart")

    @property
    def validated_rules(self) -> tuple[RuleRecord, ...]:
        return self._rules

    def resolve(self, ref: RuleRef | None, *, allow_synthetic: bool, gear_type: GearType) -> Resolution:
        """Exact standard + edition match only; a missing edition is never inferred."""
        if ref is None or not ref.standard:
            return Resolution(None, ReasonCode.UNSUPPORTED_RULE)
        if not ref.edition:
            return Resolution(None, ReasonCode.UNSUPPORTED_RULE)
        candidates = [r for r in self._rules if r.standard == ref.standard and r.edition == ref.edition]
        synthetic = [r for r in self._synthetic if r.standard == ref.standard and r.edition == ref.edition]
        if synthetic and not allow_synthetic:
            return Resolution(None, ReasonCode.UNSUPPORTED_RULE)  # synthetic rules never for real data
        candidates += synthetic
        if len(candidates) != 1:
            return Resolution(None, ReasonCode.UNSUPPORTED_RULE)
        rule = candidates[0]
        if gear_type not in rule.geometries:
            return Resolution(rule, ReasonCode.GEOMETRY_UNSUPPORTED)
        return Resolution(rule, None)


def default_registry() -> RuleRegistry:
    from .synthetic import SYNTHETIC_RULES

    return RuleRegistry(VALIDATED_RULES, SYNTHETIC_RULES)
