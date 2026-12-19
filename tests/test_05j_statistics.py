"""05J: part statistics with explicit cohort and denominator; repeats, unknown identity and revisions
kept apart (T25, T26). SYNTHETIC only."""

from __future__ import annotations

import os
from dataclasses import replace
from decimal import Decimal

import pytest

from gearinspect.analytics.statistics import (
    ALL,
    REAL,
    SYNTHETIC,
    UNKNOWN_REVISION,
    Cohort,
    ReportRecord,
    ResultValue,
    default_cohort,
    part_statistics,
    trend,
)

AUTHOR = "Synthetic Tester"


def _value(pid="F_ALPHA", flank="LEFT", verdict="OK", value="5", kind="MAGNITUDE", upper="10"):
    return ResultValue(pid, flank, kind, verdict, Decimal(value), "µm", None, Decimal(upper) if upper else None)


def _rec(n, *, serials=(), revision="B", vendor="Klingelnberg", synthetic=False, doc=None, results=None,
         program="OK"):
    return ReportRecord(
        run_id=f"run{n:02d}", document_id=doc or f"doc{n:02d}", created_at=f"2026-12-{n:02d}T10:00:00+00:00",
        report_date="", revision=revision, vendor=vendor, is_synthetic=synthetic, program_verdict=program,
        device_verdict="OK", human_disposition="PENDING", drawing_verdict=None, serials=tuple(serials),
        results=tuple(results if results is not None else [_value()]))


def test_reports_are_not_pieces_T25():
    records = [
        _rec(1, serials=["SN-1"]), _rec(2, serials=["sn-1"]),  # same piece measured twice (case ignored)
        _rec(3, serials=["SN-2"]),
        _rec(4),  # no serial printed: identity unknown
        _rec(5, serials=["SN-3", "SN-4"]),  # several serials: identity unknown, never split or guessed
        _rec(6, serials=["SN-5"], doc="doc01"),  # same document analysed again in another chain
    ]
    s = part_statistics(records, Cohort())
    assert s.reports == 6 and s.documents == 5 and s.reanalysed_documents == 1
    assert (s.identified_reports, s.pieces, s.repeat_reports) == (4, 3, 1)
    assert (s.unknown_identity, s.several_serials) == (1, 1)
    assert {"UNKNOWN_IDENTITY", "REPEATS", "REANALYSED_DOCUMENTS"} <= set(s.warnings)
    assert s.pieces < s.reports  # the report count is never presented as a production count


def test_revisions_vendors_and_data_are_separated_T26():
    records = [_rec(1, revision="A"), _rec(2, revision="B", program="NOK"), _rec(3, revision=None),
               _rec(4, vendor="Gleason"), _rec(5, synthetic=True)]
    s = part_statistics(records, Cohort())
    assert s.reports == 4 and s.outside == {"DATA": 1}  # synthetic never counted with real data
    assert {"MIXED_REVISIONS", "UNKNOWN_REVISION", "MIXED_VENDORS"} <= set(s.warnings)
    assert s.by_revision == {"A": 1, "B": 2, UNKNOWN_REVISION: 1}
    b = part_statistics(records, Cohort(revision="B", vendor="Klingelnberg"))
    assert b.reports == 1 and b.program == {"NOK": 1} and b.outside == {"DATA": 1, "REVISION": 2, "VENDOR": 1}
    assert "MIXED_REVISIONS" not in b.warnings and "MIXED_VENDORS" not in b.warnings
    unknown = part_statistics(records, Cohort(revision=UNKNOWN_REVISION))
    assert unknown.reports == 1 and "UNKNOWN_REVISION" in unknown.warnings
    syn = part_statistics(records, Cohort(data=SYNTHETIC))
    assert syn.reports == 1 and syn.outside == {"DATA": 4}
    assert default_cohort(records) == Cohort(data=REAL)
    assert default_cohort([r for r in records if r.is_synthetic]) == Cohort(data=SYNTHETIC)
    assert part_statistics([], Cohort()).warnings == ("NO_REPORTS",)


def test_nok_distribution_states_its_denominators():
    records = [
        _rec(1, results=[_value(verdict="NOK", value="12"), _value(flank="RIGHT", verdict="OK")]),
        _rec(2, results=[_value(verdict="OK"), _value("F_BETA", verdict="INSUFFICIENT_DATA", value="3")]),
        _rec(3, results=[_value("F_BETA", verdict="NOK", value="14")]),
    ]
    s = part_statistics(records, Cohort())
    stats = {p.parameter_id: p for p in s.parameters}
    alpha, beta = stats["F_ALPHA"], stats["F_BETA"]
    assert (alpha.reports, alpha.evaluated, alpha.nok, alpha.unresolved, alpha.rows, alpha.nok_rows) == (2, 2, 1, 0, 3, 1)
    assert (beta.reports, beta.evaluated, beta.nok, beta.unresolved) == (2, 1, 1, 1)


def test_trend_one_point_per_report_and_flank_and_refuses_mixed_kinds():
    records = [
        _rec(2, results=[_value(value="-7"), _value(value="4"), _value(flank="RIGHT", value="3")]),
        _rec(1, results=[_value(value="12", verdict="NOK")]),
    ]
    s = part_statistics(records, Cohort())
    tr = trend(s, "F_ALPHA")
    assert tr.unit == "µm" and tr.refused is None
    assert [(p.order, p.run_id, p.flank, p.value, p.verdict) for p in tr.points] == [
        (1, "run01", "LEFT", Decimal("12"), "NOK"),  # analysis-date order
        (2, "run02", "LEFT", Decimal("-7"), "OK"),  # largest absolute value, sign kept
        (2, "run02", "RIGHT", Decimal("3"), "OK")]
    mixed = part_statistics(records + [_rec(3, results=[_value(kind="SIGNED_DEVIATION")])], Cohort())
    assert trend(mixed, "F_ALPHA").refused == "MIXED_VALUE_KINDS" and "MIXED_VALUE_KINDS" in mixed.warnings
    assert trend(s, "F_BETA").refused == "NO_VALUES"


def test_service_records_use_stored_verdicts_and_change_nothing(s2_context, write_report):
    _ctx, service = s2_context
    part = service.create_part("SYN-0001", author=AUTHOR, revision="B")
    rev = service.parts.revisions(part.id)[0]
    runs = [service.analyze_pdf(write_report(name, "en")).run for name in ("nok", "ok", "missing")]
    service.parts.link_run(str(runs[0].id), part.id, author=AUTHOR, revision_id=rev.id)
    service.parts.link_run(str(runs[1].id), part.id, author=AUTHOR)
    records = service.part_statistics_records(part.id)
    assert {r.run_id for r in records} == {str(runs[0].id), str(runs[1].id)}  # linked reports only
    s = part_statistics(records, default_cohort(records))
    assert s.cohort.data == SYNTHETIC and s.reports == 2
    assert s.by_revision == {"B": 1, UNKNOWN_REVISION: 1}
    assert s.program == {runs[0].scoped_verdict.verdict.value: 1, runs[1].scoped_verdict.verdict.value: 1} \
        if runs[0].scoped_verdict.verdict != runs[1].scoped_verdict.verdict else {runs[0].scoped_verdict.verdict.value: 2}
    assert s.unknown_identity == 2 and s.pieces == 0  # synthetic reports print no serial
    nok = next(r for r in records if r.run_id == str(runs[0].id))
    assert any(v.verdict == "NOK" for v in nok.results)
    for run in runs[:2]:
        after = service.get_run(str(run.id))
        assert after.scoped_verdict.verdict == run.scoped_verdict.verdict


@pytest.fixture
def qapp():
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    if not os.environ.get("QT_QPA_PLATFORM"):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_part_card_statistics_tab(s2_context, write_report, qapp):
    from gearinspect.localization import Translator
    from gearinspect.ui.parts import PartsPage

    _ctx, service = s2_context
    part = service.create_part("SYN-0001", author=AUTHOR, revision="B")
    rev = service.parts.revisions(part.id)[0]
    for name in ("nok", "ok"):
        run = service.analyze_pdf(write_report(name, "tr")).run
        service.parts.link_run(str(run.id), part.id, author=AUTHOR, revision_id=rev.id)
    page = PartsPage(Translator("tr"), service)
    try:
        page.retranslate()
        page.refresh()
        page.select_part(part.id)
        tab = page.statistics
        assert page.tabs.tabText(5) == "İstatistikler" and "parça adedi değildir" in tab.scope_note.text()
        assert tab.data_combo.currentData() == SYNTHETIC  # only synthetic data linked
        assert "Kapsam: 2 rapor" in tab.summary.text() and "parça kimliği bilinmeyen 2 rapor" in tab.summary.text()
        assert tab.table.rowCount() == len(tab.stats.parameters) > 0
        assert tab.trend is not None and tab.trend.points  # first parameter selected and drawn
        tab.chart.resize(500, 220)
        tab.chart.grab()  # paints without error
        tab.set_cohort(Cohort(data=REAL))
        assert tab.stats.reports == 0 and "Bu kapsamda bağlı rapor yok" in tab.warnings.text()
        assert tab.table.rowCount() == 0 and tab.trend is None
        tab.set_cohort(Cohort(revision="B", data=SYNTHETIC, vendor=ALL))
        assert tab.stats.reports == 2
        page._tr.set_language("en")
        page.retranslate()
        assert tab.stats.reports == 2 and "Cohort: 2 reports" in tab.summary.text()
    finally:
        page.close()
