"""05D: parts library - manual parts, per-revision technical data, value states, notes, links (SYNTHETIC only)."""

import os
from pathlib import Path

import pytest
from conftest import sign_in_as
from sqlalchemy import text

from gearinspect.app.backup import db_digest
from gearinspect.domain.parts import PART_FIELDS, FieldScope, PartValueError, parse_part_value, same_part_value
from gearinspect.persistence.database import _alembic_config, current_revision, head_revision
from gearinspect.persistence.parts_repository import PartRecordError
from test_04c_drawing_reader import drawing_pdf

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
UNVERIFIED = EXAMPLES / "drawings" / "SYNTHETIC_UNVERIFIED_EN_DRAWING.pdf"  # part SYN-0001, revision B
UNVERIFIED_REPORT = EXAMPLES / "drawings" / "SYNTHETIC_UNVERIFIED_EN_REPORT.pdf"  # part SYN-0001, revision B
AUTHOR = "Synthetic Tester"


@pytest.fixture
def gear_pdf(tmp_path):
    path = tmp_path / "gear_drawing.pdf"
    path.write_bytes(drawing_pdf())
    return path


def _part(service, code="SYN-0001", **kwargs):
    return service.create_part(code, author=AUTHOR, **kwargs)


# -- field catalogue (pure) -----------------------------------------------------------------------------


def test_required_basic_fields_exist_and_are_scoped():
    scopes = {f.key: f.scope for f in PART_FIELDS}
    for key in ("name", "customer"):
        assert scopes[key] is FieldScope.PART
    for key in ("gear_type", "gear_body", "tooth_form", "module", "teeth", "pressure_angle", "helix_angle",
                "profile_shift", "face_width", "material", "quality_grade"):
        assert scopes[key] is FieldScope.REVISION


@pytest.mark.parametrize("key,raw,stored", [
    ("module", "1,75", "1.75"), ("module", "1.75 mm", "1.75"), ("teeth", "31", "31"),
    ("helix_angle", "0", "0"), ("pressure_angle", "17.5°", "17.5"), ("profile_shift", "-0.15", "-0.15"),
    ("tooth_form", "HELICAL", "HELICAL"), ("material", "  Synthetic   steel ", "Synthetic steel"),
])
def test_values_are_kept_as_written(key, raw, stored):
    assert parse_part_value(key, raw) == stored


@pytest.mark.parametrize("key,raw,code", [
    ("module", "", "VALUE_EMPTY"), ("module", "abc", "VALUE_NOT_A_NUMBER"), ("module", "1,234.5", "VALUE_NOT_A_NUMBER"),
    ("module", "1e3", "VALUE_NOT_A_NUMBER"), ("module", "0", "VALUE_OUT_OF_RANGE"), ("module", "-1", "VALUE_OUT_OF_RANGE"),
    ("teeth", "31.5", "VALUE_NOT_WHOLE"), ("pressure_angle", "90", "VALUE_OUT_OF_RANGE"),
    ("helix_angle", "-1", "VALUE_OUT_OF_RANGE"), ("gear_body", "both", "VALUE_NOT_A_CHOICE"),
    ("unknown_field", "1", "FIELD_UNKNOWN"),
])
def test_invalid_values_are_refused(key, raw, code):
    with pytest.raises(PartValueError) as exc:
        parse_part_value(key, raw)
    assert exc.value.code == code


def test_numbers_compare_as_decimals():
    assert same_part_value("module", "1.5", "1.50") and not same_part_value("module", "1.5", "1.55")
    assert not same_part_value("material", "A", "a")


# -- manual part, no document ---------------------------------------------------------------------------


def test_part_can_be_created_by_hand_with_only_a_code(s2_context):
    ctx, service = s2_context
    part = _part(service)
    assert service.part_values(part.id) == {}  # every field unknown, nothing filled in
    [row] = service.part_overview()
    assert (row.part.raw_code, row.name, row.customer, row.revisions, row.drawings, row.reports) == \
        ("SYN-0001", None, None, 0, 0, 0)
    assert service.list_drawings() == [] and service.recent_runs() == []


def test_optional_name_customer_and_first_revision(s2_context):
    _ctx, service = s2_context
    part = _part(service, name="Synthetic pinion", customer="SYNTHETIC", revision="B")
    values = service.part_values(part.id)
    assert values[(None, "name")].value_text == "Synthetic pinion"
    assert values[(None, "customer")].source == "ENTERED" and values[(None, "customer")].verified_by is None
    [rev] = service.parts.revisions(part.id)
    assert rev.revision_raw == "B" and rev.source == "ENTERED"
    with pytest.raises(PartRecordError, match="AUTHOR_REQUIRED"):
        service.create_part("SYN-7700", author=" ")
    with pytest.raises(PartRecordError, match="PART_SIMILAR_EXISTS"):
        service.create_part("SYN 0001", author=AUTHOR)  # suggestion only, never merged


# -- revisions keep their own values -------------------------------------------------------------------


def test_values_of_revisions_never_mix(s2_context):
    _ctx, service = s2_context
    part = _part(service, revision="B")
    rev_b = service.parts.revisions(part.id)[0]
    rev_c = service.parts.add_revision(part.id, "C", author=AUTHOR)
    service.set_part_value(part.id, "module", "1.25", author=AUTHOR, revision_id=rev_b.id)
    service.set_part_value(part.id, "module", "1.75", author=AUTHOR, revision_id=rev_c.id)
    service.set_part_value(part.id, "teeth", "31", author=AUTHOR)  # revision unknown: kept apart
    values = service.part_values(part.id)
    assert values[(rev_b.id, "module")].value_text == "1.25"
    assert values[(rev_c.id, "module")].value_text == "1.75"
    assert (rev_b.id, "teeth") not in values and (rev_c.id, "teeth") not in values
    assert values[(None, "teeth")].value_text == "31"
    with pytest.raises(PartRecordError, match="FIELD_IS_PART_LEVEL"):
        service.set_part_value(part.id, "name", "x", author=AUTHOR, revision_id=rev_b.id)
    other = _part(service, "SYN-7700")
    with pytest.raises(PartRecordError, match="REVISION_NOT_OF_PART"):
        service.set_part_value(other.id, "module", "1.25", author=AUTHOR, revision_id=rev_b.id)


def test_change_needs_a_reason_and_keeps_history(s2_context):
    ctx, service = s2_context
    part = _part(service)
    service.set_part_value(part.id, "material", "Synthetic steel", author=AUTHOR)
    with pytest.raises(PartRecordError, match="VALUE_UNCHANGED"):
        service.set_part_value(part.id, "material", "Synthetic steel", author=AUTHOR)
    with pytest.raises(PartRecordError, match="REASON_REQUIRED"):
        service.set_part_value(part.id, "material", "Synthetic bronze", author=AUTHOR)
    service.set_part_value(part.id, "material", "Synthetic bronze", author=AUTHOR, reason="drawing changed")
    history = [e for e in service.part_value_history(part.id) if e["kind"] == "VALUE"]
    assert [e["value_text"] for e in history] == ["Synthetic steel", "Synthetic bronze"]
    with pytest.raises(Exception, match="append-only"), ctx.engine.begin() as conn:
        conn.execute(text("UPDATE part_values SET value_text = 'x'"))


def test_manual_read_and_verified_states_are_distinct(s2_context):
    _ctx, service = s2_context
    part = _part(service)
    entered = service.set_part_value(part.id, "teeth", "31", author=AUTHOR)
    assert entered.source == "ENTERED" and entered.verified_by is None
    service.verify_part_value(entered.id, author="Checker")
    current = service.part_values(part.id)[(None, "teeth")]
    assert current.source == "ENTERED" and current.verified_by == "Checker"  # source kept, check added
    with pytest.raises(PartRecordError, match="VALUE_ALREADY_VERIFIED"):
        service.verify_part_value(entered.id, author="Checker")
    changed = service.set_part_value(part.id, "teeth", "33", author=AUTHOR, reason="typo")
    assert service.part_values(part.id)[(None, "teeth")].verified_by is None  # a change is not verified
    with pytest.raises(PartRecordError, match="VALUE_NOT_CURRENT"):
        service.verify_part_value(entered.id, author="Checker")
    with pytest.raises(PartRecordError, match="REASON_REQUIRED"):
        service.clear_part_value(part.id, "teeth", author=AUTHOR, reason="")
    service.clear_part_value(part.id, "teeth", author=AUTHOR, reason="not known")
    assert service.part_values(part.id)[(None, "teeth")].value_text is None  # unknown, never zero
    with pytest.raises(PartRecordError, match="VALUE_NOT_CURRENT"):
        service.verify_part_value(changed.id, author="Checker")
    with pytest.raises(PartRecordError, match="SOURCE_DOCUMENT_REQUIRED"):
        from gearinspect.domain.parts import ValueSource
        service.parts.set_value(part.id, "teeth", "31", author=AUTHOR, source=ValueSource.READ)


def test_notes(s2_context):
    _ctx, service = s2_context
    part = _part(service, revision="B")
    rev = service.parts.revisions(part.id)[0]
    service.add_part_note(part.id, "general synthetic note", author=AUTHOR)
    service.add_part_note(part.id, "revision synthetic note", author=AUTHOR, revision_id=rev.id)
    with pytest.raises(PartRecordError, match="NOTE_EMPTY"):
        service.add_part_note(part.id, "  ", author=AUTHOR)
    notes = service.part_notes(part.id)
    assert [(n.text, n.revision_id) for n in notes] == [("general synthetic note", None),
                                                       ("revision synthetic note", rev.id)]
    assert [e["kind"] for e in service.part_history(part.id)].count("NOTE") == 2


# -- reports and drawings belong to the part card ---------------------------------------------------------


def test_report_link_checks_part_number_and_revision(s2_context):
    _ctx, service = s2_context
    run_id = str(service.analyze_pdf(UNVERIFIED_REPORT).run.id)
    right = _part(service, revision="B")
    wrong = _part(service, "SYN-7700", revision="C")
    assert run_id in [r.run.id for r in service.linkable_reports()]
    with pytest.raises(PartRecordError, match="PART_DIFFERS_FROM_REPORT"):
        service.link_report(run_id, wrong.id, author=AUTHOR)
    with pytest.raises(PartRecordError, match="MISMATCH_REASON_REQUIRED"):
        service.link_report(run_id, wrong.id, author=AUTHOR, accept_mismatch=True)
    rev_c = service.parts.add_revision(right.id, "C", author=AUTHOR)
    with pytest.raises(PartRecordError, match="REVISION_DIFFERS_FROM_REPORT"):
        service.link_report(run_id, right.id, author=AUTHOR, revision_id=rev_c.id)
    rev_b = service.parts.revisions(right.id)[0]
    service.link_report(run_id, right.id, author=AUTHOR, revision_id=rev_b.id)
    [report] = service.part_reports(right.id)
    assert report.run.id == run_id and report.report_part_number == "SYN-0001"
    assert report.link.revision.id == rev_b.id
    assert run_id not in [r.run.id for r in service.linkable_reports()]
    assert report.run.human_disposition == "PENDING"  # linking decides nothing about the part
    service.unlink_report(run_id, author=AUTHOR, reason="wrong part")
    assert service.part_reports(right.id) == []
    kinds = [(e["kind"], e.get("action")) for e in service.part_history(right.id)]
    assert ("LINK", "LINK") in kinds and ("LINK", "UNLINK") in kinds


def test_drawing_values_are_offered_never_overwritten(s2_context, gear_pdf):
    _ctx, service = s2_context
    doc = str(service.read_drawing(gear_pdf).document_id)
    part = _part(service, revision="B")
    rev = service.parts.revisions(part.id)[0]
    with pytest.raises(PartRecordError, match="DRAWING_NOT_OF_PART"):
        service.drawing_import_plan(doc, part.id)
    service.link_drawing(doc, part.id, author=AUTHOR, revision_id=rev.id)
    view = service.drawing_view(doc)
    teeth = next(f for f in view.info.gear_data if f.key == "teeth")
    drawing_teeth = str(teeth.value.value)
    other = str(int(drawing_teeth) + 1)
    service.set_part_value(part.id, "teeth", other, author=AUTHOR, revision_id=rev.id)
    target, rows = service.drawing_import_plan(doc, part.id)
    assert target == rev.id
    by_key = {r.key: r for r in rows}
    assert by_key["teeth"].action == "DIFFERENT" and by_key["teeth"].current == other
    added = service.apply_drawing_import(doc, part.id, author=AUTHOR)
    assert added == sum(1 for r in rows if r.action == "ADD") and added > 0
    values = service.part_values(part.id)
    assert values[(rev.id, "teeth")].value_text == other  # existing value not replaced
    read = [v for v in values.values() if v.source == "READ"]
    assert read and all(v.source_document_id == doc and v.verified_by is None for v in read)
    assert all(v.revision_id == rev.id for v in read if v.field_key != "name")
    for r in rows:
        if r.action == "SKIPPED":
            assert r.reason
            assert values.get((rev.id, r.key)) is None or values[(rev.id, r.key)].source != "READ"
    assert service.apply_drawing_import(doc, part.id, author=AUTHOR) == 0  # nothing new the second time


def test_drawing_linked_without_revision_fills_only_the_unknown_revision_group(s2_context, gear_pdf):
    _ctx, service = s2_context
    doc = str(service.read_drawing(gear_pdf).document_id)
    part = _part(service, revision="B")
    rev = service.parts.revisions(part.id)[0]
    service.link_drawing(doc, part.id, author=AUTHOR)
    service.apply_drawing_import(doc, part.id, author=AUTHOR)
    values = service.part_values(part.id)
    assert values and not any(slot[0] == rev.id for slot in values)


def test_part_overview_counts(s2_context):
    _ctx, service = s2_context
    part = _part(service, name="Synthetic pinion", revision="B")
    doc = str(service.read_drawing(UNVERIFIED).document_id)
    service.link_drawing(doc, part.id, author=AUTHOR)
    service.link_report(str(service.analyze_pdf(UNVERIFIED_REPORT).run.id), part.id, author=AUTHOR)
    service.add_part_note(part.id, "n", author=AUTHOR)
    [row] = service.part_overview()
    assert (row.name, row.revisions, row.drawings, row.reports, row.notes) == ("Synthetic pinion", 1, 1, 1, 1)


# tables of later migrations (dropped by the same downgrade)
LATER = {"reference_items", "reference_item_meta", "reference_groups", "reference_memberships",
         "reference_links", "reference_split_log", "reference_values", "reference_seals",
         "ai_commentaries",  # 0009 (05K)
         "library_settings", "kb_state", "kb_chunks", "kb_vectors", "kb_fts", "kb_fts_data", "kb_fts_idx",
         "kb_fts_content", "kb_fts_docsize", "kb_fts_config",  # 0010 (06C)
         "standard_rules", "standard_checks"}  # 0011


def test_migration_0007_is_additive_and_downgradable(s2_context):
    from alembic import command

    ctx, service = s2_context
    part = _part(service, revision="B")
    service.add_part_note(part.id, "n", author=AUTHOR)
    service.verify_part_value(service.set_part_value(part.id, "teeth", "31", author=AUTHOR).id, author=AUTHOR)
    assert current_revision(ctx.engine) == head_revision() == "0011_standard_rules"
    new = {"part_value_checks", "part_notes"}
    before = {k: v for k, v in db_digest(ctx.paths.database_file).items() if k not in new | LATER | {"alembic_version"}}
    cfg = _alembic_config()
    with ctx.engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "0006_drawing_reviews")
    after = db_digest(ctx.paths.database_file)
    assert not new & set(after)
    assert {k: v for k, v in after.items() if k != "alembic_version"} == before
    with ctx.engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
    service.add_part_note(part.id, "n", author=AUTHOR)  # rows again, so the delete triggers can fire
    service.verify_part_value(service.set_part_value(part.id, "teeth", "33", author=AUTHOR, reason="r").id,
                              author=AUTHOR)
    for table in new:
        with pytest.raises(Exception, match="append-only"), ctx.engine.begin() as conn:
            conn.execute(text(f"DELETE FROM {table}"))


# -- UI --------------------------------------------------------------------------------------------------------


@pytest.fixture
def qapp():
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    if not os.environ.get("QT_QPA_PLATFORM"):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _page(service, language="tr"):
    from gearinspect.localization import Translator
    from gearinspect.ui.parts import PartsPage

    page = PartsPage(Translator(language), service)
    page.retranslate()
    page.refresh()
    return page


def test_page_creates_and_edits_a_part_without_documents(s2_context, qapp):
    _ctx, service = s2_context
    page = _page(service, "en")
    try:
        assert page.card_stack.currentIndex() == 0 and "New part" in page.empty_card.text()
        assert page.create_part("SYN-0001") == "AUTHOR_REQUIRED"
        sign_in_as(AUTHOR)
        assert page.create_part("SYN-0001", name="Synthetic pinion", revision="B") is None
        assert page.list_table.rowCount() == 1 and page.card_stack.currentIndex() == 1
        assert page.card_title.text() == "SYN-0001 — Synthetic pinion"
        tabs = [page.tabs.tabText(i) for i in range(page.tabs.count())]
        assert tabs == ["Summary", "Revisions and technical data", "Drawings", "Measurement reports", "Comparison",
                        "Statistics", "Notes", "History"]  # Comparison since 05H, Statistics since 05J
        rev = service.parts.revisions(page._selected)[0]
        assert page._revision == rev.id and page.revision_combo.currentData() == rev.id
        assert page.set_value("module", "abc") == "VALUE_NOT_A_NUMBER"
        assert page.set_value("module", "1,75") is None
        assert page.set_value("module", "1.25") == "REASON_REQUIRED"
        row = next(r for r in range(page.revision_values.table.rowCount())
                   if page.revision_values.table.item(r, 0).text() == "Normal module mn")
        assert page.revision_values.table.item(row, 1).text() == "1.75 mm"
        assert page.revision_values.table.item(row, 2).text() == "entered by hand"
        assert page.revision_values.table.item(row, 3).text() == "not verified"
        assert page.verify_value("module") is None
        assert page.revision_values.table.item(row, 3).text().startswith("verified by Synthetic Tester")
        page.select_revision(None)  # unknown-revision group shows nothing of revision B
        assert page.revision_values.table.item(row, 1).text() == "unknown"
        page.select_revision(rev.id)
        assert page.clear_value("module", "not known") is None
        assert page.revision_values.table.item(row, 1).text() == "unknown"
        assert page.add_note("synthetic note") is None
        assert "synthetic note" in page.notes_view.text()
        assert "Normal module mn = 1.75 mm" in page.history_view.text()
        page.search.setText("zzz")
        assert page.list_table.rowCount() == 0
        page.search.setText("pinion")
        assert page.list_table.rowCount() == 1
    finally:
        page.wait_for_tasks()


def test_upload_from_card_links_drawing_to_part_and_revision(s2_context, qapp):
    _ctx, service = s2_context
    page = _page(service, "en")
    try:
        sign_in_as(AUTHOR)
        page.create_part("SYN-0001", revision="B")
        task = page.upload_drawings([UNVERIFIED])
        assert task is not None
        task.wait()
        part_id = page._selected
        [(row, link)] = service.part_drawings(part_id)
        assert link.revision is not None and link.revision.revision_raw == "B"
        assert page.drawing_table.rowCount() == 1
        assert "read and linked" in page.message.text()
    finally:
        page.wait_for_tasks()


def test_start_analysis_from_card_links_the_new_run(s2_context, qapp):
    from gearinspect.localization import Translator
    from gearinspect.ui import main_window as mw

    ctx, service = s2_context
    window = mw.MainWindow(Translator("tr"), service, data_dir=str(ctx.paths.root), schema_version="x")
    window.new_analysis.brand.set_brand("KLINGELNBERG")  # 04D-1: brand chosen first
    try:
        assert mw.PAGE_KEYS[mw.PARTS] == "nav.parts"
        window.nav.setCurrentRow(mw.PARTS)
        assert window.header.title.text() == "Parça kütüphanesi"
        page = window.parts
        sign_in_as(AUTHOR)
        page.create_part("SYN-0001", revision="B")
        assert page.start_analysis()
        assert window.stack.currentWidget() is window.new_analysis
        assert window.new_analysis.part_context[0] == page._selected
        assert window.new_analysis.part_label.text().startswith("Bu analiz kaydedildikten sonra SYN-0001")
        window.new_analysis.start_analysis(UNVERIFIED_REPORT)
        window.new_analysis.wait_for_job(30000)
        assert window.new_analysis.part_context is None  # used once
        [report] = service.part_reports(page._selected)
        assert report.link.revision.revision_raw == "B" and report.link.author == AUTHOR
        assert "parçasına bağlandı" in window.new_analysis.result_label.text()
    finally:
        window.wait_for_tasks()
        window.close()


def test_start_analysis_does_not_link_a_report_of_another_part(s2_context, qapp):
    from gearinspect.localization import Translator
    from gearinspect.ui import main_window as mw

    ctx, service = s2_context
    window = mw.MainWindow(Translator("en"), service, data_dir=str(ctx.paths.root), schema_version="x")
    window.new_analysis.brand.set_brand("KLINGELNBERG")  # 04D-1: brand chosen first
    try:
        window.nav.setCurrentRow(mw.PARTS)
        page = window.parts
        sign_in_as(AUTHOR)
        page.create_part("SYN-7700")
        page.start_analysis()
        window.new_analysis.start_analysis(UNVERIFIED_REPORT)  # report says SYN-0001
        window.new_analysis.wait_for_job(30000)
        assert service.part_reports(page._selected) == []
        assert "Not linked to part SYN-7700" in window.new_analysis.result_label.text()
        outcome = service.recent_runs()
        assert outcome and service.run_part_links([outcome[0].id]) == {}
    finally:
        window.wait_for_tasks()
        window.close()

