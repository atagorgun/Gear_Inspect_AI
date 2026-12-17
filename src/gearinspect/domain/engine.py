"""Entry point of the deterministic engine for S1 (report limits only)."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from uuid import UUID

from .aggregation import aggregate
from .enums import DeviceVerdict, RequirementScope
from .evaluation import evaluate_report_limits
from .models import AnalysisRun, CoverageSpec, DecisionPolicy, Observation, ReportInfo

ENGINE_VERSION = "0.3.0-s4"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def analyze_report_limits(
    observations: Iterable[Observation],
    *,
    policy: DecisionPolicy,
    coverage: CoverageSpec,
    device_verdict: DeviceVerdict = DeviceVerdict.UNKNOWN,
    is_synthetic: bool,
    document_id: UUID | None = None,
    parent_run_id: UUID | None = None,
    report_info: ReportInfo | None = None,
    clock: Callable[[], datetime] = _utc_now,
) -> AnalysisRun:
    """Evaluate observations against their report limits and build an immutable run.

    The scope is REPORT_LIMITS: a resulting OK says nothing about drawing
    conformity. ``is_synthetic`` must be stated explicitly by the caller.
    """
    obs = tuple(observations)
    results = tuple(evaluate_report_limits(o, policy) for o in obs)
    scoped = aggregate(
        results,
        scope=RequirementScope.REPORT_LIMITS,
        coverage=coverage,
        policy=policy,
        device_verdict=device_verdict,
    )
    return AnalysisRun(
        created_at=clock(),
        engine_version=ENGINE_VERSION,
        policy=policy,
        coverage=coverage,
        observations=obs,
        results=results,
        scoped_verdict=scoped,
        device_verdict=device_verdict,
        is_synthetic=is_synthetic,
        document_id=document_id,
        parent_run_id=parent_run_id,
        report_info=report_info,
    )
