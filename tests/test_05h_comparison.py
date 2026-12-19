"""05H: drawing <-> report comparison for a pair linked to the same part; no verdict (T43, T44). SYNTHETIC only."""

import os
from dataclasses import replace
from pathlib import Path

import pytest

from gearinspect.domain.comparison import RowStatus, Topic, compare_pair
from gearinspect.domain.enums import MatchState, ValueKind
from gearinspect.persistence.parts_repository import PartRecordError

DRAWINGS = Path(__file__).resolve().parents[1] / "examples" / "drawings"
AUTHOR = "Synthetic Tester"


def _pair(service, name):
    drawing = service.read_drawing(DRAWINGS / f"SYNTHETIC_{name}_DRAWING.pdf")
    report = service.analyze_pdf(DRAWINGS / f"SYNTHETIC_{name}_REPORT.pdf")
    return service.drawing_view(drawing.document_id), report.run


def _rows(result, topic=None, key=None):
    return [r for r in result.rows if (topic is None or r.topic is topic) and (key is None or r.key == key)]


def test_limits_are_compared_without_a_verdict(s2_context):
    _ctx, service = s2_context
    view, run = _pair(service, "STRICTER_EN")
    result = compare_pair(view.info, view.requirements, run.observations, run.report_info)
    assert result.part_match is MatchState.MATCH and result.revision_match is MatchState.MATCH
    req = _rows(result, Topic.REQUIREMENT)
    assert {r.status for r in req} == {RowStatus.DIFFERENT} and len(result.conflicts) == 4
    fh = next(r for r in req if r.key == "FH_ALPHA")
    assert (fh.drawing, fh.report, fh.reasons) == ("-0.013 … 0.013 mm", "-0.010 … 0.010 mm", ("LIMITS_DIFFER",))
    assert not hasattr(result, "verdict") and all("OK" not in r.status.value for r in result.rows)
    view_u, run_u = _pair(service, "UNVERIFIED_EN")
    same = [r for r in _rows(compare_pair(view_u.info, view_u.requirements, run_u.observations, run_u.report_info),
                             Topic.REQUIREMENT) if r.status is RowStatus.SAME]
    assert same and all("REQUIREMENT_UNVERIFIED" in r.reasons for r in same)  # shown, still not confirmed


def test_unknown_or_different_revision_is_flagged_never_assumed_T43(s2_context):
    _ctx, service = s2_context
    view, run = _pair(service, "REV_UNKNOWN_DE")
    result = compare_pair(view.info, view.requirements, run.observations, run.report_info)
    rev = _rows(result, Topic.IDENTITY, "revision")[0]
    assert result.revision_match is MatchState.UNKNOWN
    assert (rev.drawing, rev.report, rev.status, rev.reasons) == ("B", "", RowStatus.NOT_COMPARABLE,
                                                                  ("REVISION_UNKNOWN",))
    other = replace(view.info, revision_raw="C")
    view2, run2 = _pair(service, "STRICTER_EN")
    diff = compare_pair(other, view2.requirements, run2.observations, run2.report_info,
                        drawing_link_revision="C", report_link_revision="B")
    assert diff.revision_match is MatchState.MISMATCH
    assert [r.status for r in _rows(diff, Topic.IDENTITY) if r.key != "part_number"] == [RowStatus.DIFFERENT] * 2
    unknown_link = compare_pair(view2.info, view2.requirements, run2.observations, run2.report_info,
                                drawing_link_revision="B", report_link_revision=None)
    assert _rows(unknown_link, Topic.IDENTITY, "link_revision")[0].status is RowStatus.NOT_COMPARABLE


def test_parameters_with_different_definitions_are_not_compared_T44(s2_context):
    _ctx, service = s2_context
    view, run = _pair(service, "STRICTER_EN")
    # value kind differs (signed deviation vs magnitude): not comparable
    reqs = tuple(replace(r, value_kind=ValueKind.SIGNED_DEVIATION) if r.parameter_id == "F_BETA" else r
                 for r in view.requirements)
    result = compare_pair(view.info, reqs, run.observations, run.report_info)
    beta = _rows(result, Topic.REQUIREMENT, "F_BETA")
    assert beta and all(r.status is RowStatus.NOT_COMPARABLE and r.reasons[0] == "VALUE_KIND_DIFFERS" for r in beta)
    # a method named by the drawing that the report does not state: not comparable
    reqs = tuple(replace(r, method="single flank") if r.parameter_id == "F_BETA" else r for r in view.requirements)
    beta = _rows(compare_pair(view.info, reqs, run.observations, run.report_info), Topic.REQUIREMENT, "F_BETA")
    assert all(r.status is RowStatus.NOT_COMPARABLE and r.reasons[0] == "METHOD_DIFFERS" for r in beta)
    # same printed symbol, different parameter (cylindrical fp max vs bevel fp max): never compared directly
    req = replace(next(r for r in view.requirements if r.parameter_id == "F_BETA"), parameter_id="FP_MAX")
    obs = replace(next(o for o in run.observations if o.parameter_id == "F_BETA"), parameter_id="B_FP_MAX")
    result = compare_pair(view.info, (req,), (obs,), run.report_info)
    rows = _rows(result, Topic.REQUIREMENT)
    assert [(r.key, r.status, r.reasons[0]) for r in rows] == [
        ("FP_MAX", RowStatus.NOT_COMPARABLE, "DIFFERENT_DEFINITION"),
        ("B_FP_MAX", RowStatus.NOT_COMPARABLE, "DIFFERENT_DEFINITION")]
    # a report value without any drawing requirement and a requirement without a measurement
    lone = compare_pair(view.info, (), run.observations, run.report_info)
    assert {r.status for r in _rows(lone, Topic.REQUIREMENT)} == {RowStatus.ONLY_REPORT}
    missing = compare_pair(view.info, view.requirements, (), run.report_info)
    assert {r.status for r in _rows(missing, Topic.REQUIREMENT)} == {RowStatus.ONLY_DRAWING}


def test_only_pairs_linked_to_the_same_part_are_compared(s2_context):
    _ctx, service = s2_context
    view, run = _pair(service, "STRICTER_EN")
    part = service.create_part("SYN-0001", author=AUTHOR, revision="B")
    other = service.create_part("SYN-9999", author=AUTHOR)
    doc, run_id = str(view.document_id), str(run.id)
    with pytest.raises(PartRecordError, match="NOT_SAME_PART"):
        service.part_comparison(part.id, doc, run_id)
    rev = service.parts.revisions(part.id)[0]
    service.parts.link_drawing(doc, part.id, author=AUTHOR, revision_id=rev.id)
    service.parts.link_run(run_id, other.id, author=AUTHOR)
    with pytest.raises(PartRecordError, match="NOT_SAME_PART"):
        service.part_comparison(part.id, doc, run_id)
    service.parts.link_run(run_id, part.id, author=AUTHOR, revision_id=rev.id, reason="same part")
    result = service.part_comparison(part.id, doc, run_id)
    assert _rows(result, Topic.IDENTITY, "link_revision")[0].status is RowStatus.SAME
    assert result.counts == {"SAME": 3, "DIFFERENT": 4}
    before = service.get_run(run_id)
    assert (before.scoped_verdict.verdict, before.human_disposition) == \
        (run.scoped_verdict.verdict, run.human_disposition)  # nothing written


@pytest.fixture
def qapp():
    from PySide6 import QtWidgets

    if not os.environ.get("QT_QPA_PLATFORM"):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_part_card_comparison_tab(s2_context, qapp):
    from gearinspect.localization import Translator
    from gearinspect.ui.parts import PartsPage

    _ctx, service = s2_context
    view, run = _pair(service, "STRICTER_EN")
    part = service.create_part("SYN-0001", author=AUTHOR, revision="B")
    page = PartsPage(Translator("tr"), service)
    try:
        page.retranslate()
        page.refresh()
        page.select_part(part.id)
        tab = page.comparison
        assert page.tabs.tabText(4) == "Karşılaştırma" and "Karar verilmez" in tab.scope_note.text()
        assert "en az bir okunmuş" in tab.summary.text() and tab.table.rowCount() == 0
        rev = service.parts.revisions(part.id)[0]
        service.parts.link_drawing(str(view.document_id), part.id, author=AUTHOR, revision_id=rev.id)
        service.parts.link_run(str(run.id), part.id, author=AUTHOR, revision_id=rev.id)
        page.refresh()
        page.select_part(part.id)
        assert tab.result is not None and tab.table.rowCount() == 7
        assert "Farklı (çakışma): 4" in tab.summary.text()
        statuses = {tab.table.item(r, 5).text() for r in range(tab.table.rowCount())}
        assert statuses == {"aynı", "farklı — çakışma"}
    finally:
        page.close()
