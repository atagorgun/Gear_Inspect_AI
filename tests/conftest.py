"""Shared SYNTHETIC test builders. No real reports, standards or vendor data."""

from __future__ import annotations

import os
import uuid

import pytest

from gearinspect.domain.enums import (
    DeviceVerdict,
    Flank,
    LimitType,
    ObservationScope,
    ValueKind,
    VerificationState,
)
from gearinspect.domain.models import Bound, Evidence, Observation
from gearinspect.domain.quantities import Quantity

SYNTHETIC_DOC_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")

# Qt must never need a display in automated tests.
if not os.environ.get("QT_QPA_PLATFORM"):
    os.environ["QT_QPA_PLATFORM"] = "offscreen"


def q(value: str, unit: str = "µm") -> Quantity:
    return Quantity.of(value, unit)


def upper(value: str, unit: str = "µm") -> Bound:
    return Bound(limit_type=LimitType.UPPER_ONLY, upper=q(value, unit))


def lower(value: str, unit: str = "µm") -> Bound:
    return Bound(limit_type=LimitType.LOWER_ONLY, lower=q(value, unit))


def interval(lo: str, hi: str, unit: str = "µm") -> Bound:
    return Bound(limit_type=LimitType.INTERVAL, lower=q(lo, unit), upper=q(hi, unit))


def evidence(text: str = "synthetic") -> Evidence:
    return Evidence(
        document_id=SYNTHETIC_DOC_ID,
        page_index=0,
        original_text=text,
        extraction_method="SYNTHETIC_FIXTURE",
        parser_version="test-0",
    )


_UNSET = object()


def obs(
    value: str | None = "8",
    unit: str | None = "µm",
    *,
    bound: Bound | None | object = _UNSET,
    kind: ValueKind = ValueKind.NONNEGATIVE_MAGNITUDE,
    parameter: str = "F_ALPHA",
    device: DeviceVerdict = DeviceVerdict.UNKNOWN,
    uncertainty: str | None = None,
    verification: VerificationState = VerificationState.VERIFIED,
    scope: ObservationScope = ObservationScope.TOOTH,
    flank: Flank = Flank.RIGHT,
    tooth: int | None = 8,
    with_evidence: bool = True,
) -> Observation:
    return Observation(
        parameter_id=parameter,
        raw_label=parameter,
        value_kind=kind,
        raw_value=value,
        raw_unit=unit,
        value=None if value is None or unit is None else Quantity.of(value, unit),
        report_bound=upper("10") if bound is _UNSET else bound,  # type: ignore[arg-type]
        scope=scope,
        flank=flank,
        tooth=tooth,
        device_result=device,
        uncertainty=None if uncertainty is None else q(uncertainty, unit or "µm"),
        evidence=(evidence(value or ""),) if with_evidence else (),
        verification_state=verification,
    )


@pytest.fixture
def make_obs():
    return obs
