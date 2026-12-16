"""SYNTHETIC demonstration data - NOT a real measurement report.

The numbers are the illustrative fixture values of docs/DECISION_ENGINE.md and
docs/TEST_PLAN.md. They are not standard tolerances, not vendor data and must
never be used for an actual part. Runs built from them are stored with
``is_synthetic=True`` and shown with a SYNTHETIC label in the UI.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from uuid import UUID

from gearinspect.domain.enums import (
    DeviceVerdict,
    Flank,
    LimitType,
    ObservationScope,
    SourceKind,
    ValueKind,
    VerificationState,
)
from gearinspect.domain.models import Bound, CoverageSpec, Document, Evidence, Observation
from gearinspect.domain.quantities import Quantity

SYNTHETIC_PARSER_VERSION = "synthetic-fixture-0"
_DEMO_CONTENT = b"GearInspect AI SYNTHETIC demo dataset v1 - not a real report"


def demo_document(now: datetime | None = None) -> Document:
    return Document(
        sha256=hashlib.sha256(_DEMO_CONTENT).hexdigest(),
        original_name="SYNTHETIC_DEMO (no file)",
        media_type="application/x-gearinspect-synthetic",
        size_bytes=len(_DEMO_CONTENT),
        source_kind=SourceKind.SYNTHETIC,
        import_time=now or datetime.now(timezone.utc),
        vendor=None,
    )


def _obs(
    doc_id: UUID,
    parameter: str,
    raw_value: str,
    *,
    kind: ValueKind,
    bound: Bound,
    tooth: int | None,
    flank: Flank,
    device: DeviceVerdict,
    scope: ObservationScope = ObservationScope.TOOTH,
) -> Observation:
    return Observation(
        parameter_id=parameter,
        raw_label=f"{parameter} (synthetic)",
        value_kind=kind,
        raw_value=raw_value,
        raw_unit="µm",
        value=Quantity.of(raw_value, "µm", decimal_separator=","),
        report_bound=bound,
        scope=scope,
        flank=flank,
        tooth=tooth,
        device_result=device,
        evidence=(
            Evidence(
                document_id=doc_id,
                page_index=0,
                original_text=raw_value,
                extraction_method="SYNTHETIC_FIXTURE",
                parser_version=SYNTHETIC_PARSER_VERSION,
            ),
        ),
        verification_state=VerificationState.VERIFIED,
    )


def _upper(v: str) -> Bound:
    return Bound(limit_type=LimitType.UPPER_ONLY, upper=Quantity.of(v, "µm"))


def demo_observations(doc_id: UUID) -> tuple[Observation, ...]:
    mag = ValueKind.NONNEGATIVE_MAGNITUDE
    return (
        _obs(doc_id, "F_ALPHA", "12,4", kind=mag, bound=_upper("10"), tooth=8,
             flank=Flank.RIGHT, device=DeviceVerdict.NOK),
        _obs(doc_id, "F_ALPHA", "8", kind=mag, bound=_upper("10"), tooth=8,
             flank=Flank.LEFT, device=DeviceVerdict.OK),
        _obs(doc_id, "F_BETA", "10", kind=mag, bound=_upper("10"), tooth=8,
             flank=Flank.RIGHT, device=DeviceVerdict.OK),
        _obs(doc_id, "FH_ALPHA", "−12", kind=ValueKind.SIGNED_DEVIATION,
             bound=Bound(limit_type=LimitType.INTERVAL, lower=Quantity.of("-10", "µm"),
                         upper=Quantity.of("10", "µm")),
             tooth=8, flank=Flank.LEFT, device=DeviceVerdict.NOK),
    )


def demo_coverage() -> CoverageSpec:
    # The synthetic "template" has no verified coverage, so it can never be OK.
    return CoverageSpec(
        mandatory_parameters=frozenset({"F_ALPHA", "F_BETA", "FH_ALPHA", "FP_SINGLE"}),
        coverage_verified=False,
    )
