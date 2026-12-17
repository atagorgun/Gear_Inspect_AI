"""Isolated SYNTHETIC rule set ``GI-SYNTH-RULES-1`` for automated development only.

The grade names (S1..S5) and limit values are invented. They do not come from,
and must not be read as, any standard (ISO 1328, DIN 3962, AGMA ...). The
registry refuses this rule set for any non-synthetic analysis.
"""

from __future__ import annotations

from gearinspect.domain.enums import GearType, LimitType, ValueKind

from .registry import ParameterRule, ReferenceExample, RuleRecord

SYNTHETIC_STANDARD = "GI-SYNTH-RULES-1"
SYNTHETIC_EDITION = "2026"

SYNTHETIC_GRADE_RULE = RuleRecord(
    rule_id="SYNTH-GRADE-TABLE",
    version="1",
    standard=SYNTHETIC_STANDARD,
    edition=SYNTHETIC_EDITION,
    clause="synthetic table T1 (invented)",
    synthetic=True,
    parameters=(
        ParameterRule("F_ALPHA", ValueKind.NONNEGATIVE_MAGNITUDE, "µm", LimitType.UPPER_ONLY),
        ParameterRule("F_BETA", ValueKind.NONNEGATIVE_MAGNITUDE, "µm", LimitType.UPPER_ONLY),
        ParameterRule("FH_ALPHA", ValueKind.SIGNED_DEVIATION, "µm", LimitType.INTERVAL),
    ),
    geometries=frozenset({GearType.SPUR_EXTERNAL, GearType.HELICAL_EXTERNAL,
                          GearType.SPUR_INTERNAL, GearType.HELICAL_INTERNAL}),
    inputs="none (table independent of geometry size; synthetic)",
    applicability="synthetic test data only",
    rounding="none: exact table values",
    grades=("S1", "S2", "S3", "S4", "S5"),
    table={
        "S1": {"F_ALPHA": "4", "F_BETA": "5", "FH_ALPHA": "3"},
        "S2": {"F_ALPHA": "6", "F_BETA": "7", "FH_ALPHA": "5"},
        "S3": {"F_ALPHA": "8", "F_BETA": "10", "FH_ALPHA": "7"},
        "S4": {"F_ALPHA": "11", "F_BETA": "14", "FH_ALPHA": "10"},
        "S5": {"F_ALPHA": "15", "F_BETA": "20", "FH_ALPHA": "14"},
    },
    reference_examples=(
        ReferenceExample("F_ALPHA", "4", "µm", "S1"),  # equality passes
        ReferenceExample("F_ALPHA", "4.001", "µm", "S2"),
        ReferenceExample("F_ALPHA", "15", "µm", "S5"),
        ReferenceExample("F_ALPHA", "15.1", "µm", None),
        ReferenceExample("FH_ALPHA", "-7", "µm", "S3"),
        ReferenceExample("FH_ALPHA", "-12", "µm", "S5"),
        ReferenceExample("F_BETA", "10", "µm", "S3"),
    ),
    reviewer="none (synthetic, not engineer-validated)",
    validated_on="",
    mandatory_parameters=frozenset({"F_ALPHA", "F_BETA", "FH_ALPHA"}),
)

SYNTHETIC_RULES = (SYNTHETIC_GRADE_RULE,)
