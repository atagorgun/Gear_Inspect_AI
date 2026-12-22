"""Shared SYNTHETIC test builders. No real reports, standards or vendor data."""

from __future__ import annotations

import os
import uuid

import pytest

import gearinspect.app.offline_guard as offline_guard  # capture real socket functions first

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


@pytest.fixture(autouse=True)
def _isolated_location_file(tmp_path, monkeypatch):
    """Never read or write the real data-location file (05B) from tests."""
    monkeypatch.setenv("GEARINSPECT_LOCATION_FILE", str(tmp_path / "location" / "gearinspect_data_location.json"))


@pytest.fixture(autouse=True)
def _remove_network_guard():
    """bootstrap.main() installs the process-wide guard; keep tests independent."""
    yield
    offline_guard.uninstall()


@pytest.fixture
def make_obs():
    return obs


# -- S2: synthetic PDF pipeline helpers ----------------------------------------


@pytest.fixture
def s2_context(tmp_path):
    """Fresh data folder + migrated DB + analysis service (synthetic data only)."""
    from gearinspect.app.config import DataPaths
    from gearinspect.app.services import AnalysisService, create_context

    ctx = create_context(DataPaths(tmp_path / "data"))
    service = AnalysisService(ctx.repository, ctx.paths)
    yield ctx, service
    ctx.engine.dispose()


@pytest.fixture
def write_report(tmp_path):
    """Write a SYNTHETIC GI-SYNTH-1 PDF and return its path."""
    from gearinspect.synthetic.generator import render, scenario

    counter = iter(range(10_000))

    def _write(report_or_name="nok", language="en", **render_kwargs):
        report = scenario(report_or_name, language) if isinstance(report_or_name, str) else report_or_name
        path = tmp_path / f"report_{next(counter)}.pdf"
        path.write_bytes(render(report, **render_kwargs))
        return path

    return _write


# -- 05L revision 2: the signed-in user replaces the per-form name fields ------------------------
def sign_in_as(full_name: str) -> None:
    """Sign a synthetic user in (first word = first name, rest = last name)."""
    from gearinspect.app.session import SESSION, User

    first, _, last = full_name.partition(" ")
    SESSION.sign_in(User(first, last or "-"))


@pytest.fixture(autouse=True)
def _no_session_leak():
    """Every test starts and ends with nobody signed in (the session is process-wide)."""
    from gearinspect.app.session import SESSION

    SESSION.sign_out()
    yield
    SESSION.sign_out()


@pytest.fixture(autouse=True)
def _light_theme_after_test():
    """A test that switches to the dark theme must not leak it into the next one (05L rev 2)."""
    yield
    import sys

    theme = sys.modules.get("gearinspect.ui.theme")
    if theme is not None and theme.active_theme() != "light":
        theme.set_theme("light")
    # Delete the closed (hidden) top-level windows that tests leave behind: a theme switch re-styles
    # every live widget, so leftovers from earlier tests would make later switches very slow.
    widgets = sys.modules.get("PySide6.QtWidgets")
    app = widgets.QApplication.instance() if widgets is not None else None
    if app is not None:
        from PySide6.QtCore import QCoreApplication, QEvent

        for top in app.topLevelWidgets():
            if not top.isVisible():
                top.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
