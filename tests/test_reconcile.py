"""S3/T12: independent readings of one value - disagreement means CONFLICT, agreement never verifies."""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest

from gearinspect.domain.engine import analyze_report_limits
from gearinspect.domain.enums import (
    DeviceVerdict,
    Flank,
    LimitType,
    ObservationScope,
    ReasonCode,
    ValueKind,
    Verdict,
    VerificationState,
)
from gearinspect.domain.models import NOMINAL_ONLY_POLICY, Bound, CoverageSpec, Evidence, Observation
from gearinspect.domain.quantities import Quantity
from gearinspect.parsers.reconcile import Reading, ReconcileStatus, reconcile

DOC = uuid.uuid4()


def _ev(method, text):
    return Evidence(document_id=DOC, page_index=0, original_text=text, extraction_method=method, parser_version="t")


def _obs(state=VerificationState.VERIFIED, value="8"):
    return Observation(parameter_id="F_ALPHA", raw_label="F_ALPHA", value_kind=ValueKind.NONNEGATIVE_MAGNITUDE,
                       raw_value=value, raw_unit="µm", value=Quantity.of(value, "µm") if value else None,
                       report_bound=Bound(limit_type=LimitType.UPPER_ONLY, upper=Quantity.of("10", "µm")),
                       evidence=(_ev("PDF_TEXT_LAYER", value or ""),), verification_state=state,
                       scope=ObservationScope.TOOTH,
                       tooth=1, flank=Flank.LEFT)


def _verdict(obs):
    run = analyze_report_limits((obs,), policy=NOMINAL_ONLY_POLICY,
                                coverage=CoverageSpec(mandatory_parameters=frozenset({"F_ALPHA"}),
                                                      coverage_verified=True),
                                device_verdict=DeviceVerdict.UNKNOWN,
                                is_synthetic=True)
    return run.results[0]


def test_no_reading_changes_nothing():
    obs = _obs()
    assert reconcile(obs, []) == (obs, ReconcileStatus.NO_READING)


@pytest.mark.parametrize(("raw", "unit", "sep"), [("8", "µm", "."), ("8,0", "µm", ","), ("0.008", "mm", ".")])
def test_agreement_keeps_state_and_adds_evidence(raw, unit, sep):
    for state in (VerificationState.VERIFIED, VerificationState.CANDIDATE):
        obs = _obs(state)
        new, status = reconcile(obs, [Reading(raw, unit, sep, "OCR_TESSERACT", _ev("OCR_TESSERACT", raw))])
        assert status is ReconcileStatus.AGREE
        assert new.verification_state is state  # agreement never verifies a candidate
        assert len(new.evidence) == 2 and new.value == obs.value


@pytest.mark.parametrize("reading", [
    Reading("9", "µm", ".", "OCR_TESSERACT"),  # different digit
    Reading("8", "mm", ".", "OCR_TESSERACT"),  # unit confusion
    Reading("8", None, ".", "VISION_MODEL"),  # unit missing
    Reading("B", "µm", ".", "OCR_TESSERACT"),  # unreadable
    Reading("8,0", "µm", ".", "OCR_TESSERACT"),  # separator mismatch
])
def test_disagreement_is_conflict_and_blocks_ok_T12(reading):
    obs = _obs()
    assert _verdict(obs).verdict is Verdict.OK
    new, status = reconcile(obs, [Reading("8", "µm", ".", "OCR_TESSERACT"), reading])
    assert status is ReconcileStatus.CONFLICT
    assert new.verification_state is VerificationState.CONFLICT
    assert new.value == obs.value  # the primary value is not replaced
    result = _verdict(new)
    assert result.verdict is Verdict.REVIEW_REQUIRED and ReasonCode.VALUE_CONFLICT in result.reason_codes


def test_missing_value_is_never_filled_from_another_reading():
    obs = _obs(VerificationState.UNREADABLE, value=None)
    new, status = reconcile(obs, [Reading("8", "µm", ".", "VISION_MODEL", _ev("VISION_MODEL", "8"))])
    assert status is ReconcileStatus.UNRESOLVED
    assert new.value is None and new.verification_state is VerificationState.UNREADABLE
    assert new.evidence[-1].extraction_method == "VISION_MODEL"
    assert _verdict(new).verdict is not Verdict.OK


def test_unreadable_stays_unreadable_on_conflict():
    obs = _obs(VerificationState.UNREADABLE)
    new, status = reconcile(obs, [Reading("9", "µm", ".", "OCR_TESSERACT")])
    assert status is ReconcileStatus.CONFLICT and new.verification_state is VerificationState.UNREADABLE
    assert Decimal("0.008") == new.value.value
