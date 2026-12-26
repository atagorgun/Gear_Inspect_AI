"""05C: standalone drawings page — read, inspect, correct, confirm, link to part and revision (SYNTHETIC only)."""

import os
from pathlib import Path

import pytest
from conftest import sign_in_as
from sqlalchemy import func, select, text

from gearinspect.app import pipeline
from gearinspect.app.backup import db_digest
from gearinspect.app.drawings import GearDataReviewError, RequirementReviewError
from gearinspect.app.pipeline import JobStatus
from gearinspect.domain.enums import DrawingSection, ValueOrigin, VerificationState
from gearinspect.domain.gear_data import effective_fields
from gearinspect.persistence.database import _alembic_config, current_revision, head_revision, open_database
from gearinspect.persistence.drawing_repository import DrawingRepository
from gearinspect.persistence.parts_repository import PartRecordError
from gearinspect.persistence.schema import analysis_runs, drawing_readings, drawing_reviews
from test_04c_drawing_reader import SPUR_ROWS, drawing_pdf

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DRAWINGS = EXAMPLES / "drawings"
UNVERIFIED = DRAWINGS / "SYNTHETIC_UNVERIFIED_EN_DRAWING.pdf"  # one CANDIDATE requirement
UNVERIFIED_REPORT = DRAWINGS / "SYNTHETIC_UNVERIFIED_EN_REPORT.pdf"


def _count(engine, table) -> int:
    with engine.connect() as conn:
        return conn.execute(select(func.count()).select_from(table)).scalar_one()


@pytest.fixture
def gear_pdf(tmp_path):
    path = tmp_path / "gear_drawing.pdf"
    path.write_bytes(drawing_pdf())
    return path


def _field(view, key):
    return next(f for f in effective_fields(view.info) if f.key == key and f.section is DrawingSection.GEAR_TABLE)


# -- reading ------------------------------------------------------------------------------------------


def test_standalone_reading_is_stored_without_any_run(s2_context):
    ctx, service = s2_context
    out = service.read_drawing(UNVERIFIED)
    assert out.status is JobStatus.DONE and not out.reused_reading
    assert _count(ctx.engine, analysis_runs) == 0  # no analysis, no verdict
    [row] = service.list_drawings()
    assert row.document_id == str(out.document_id) and row.synthetic and row.reading is not None
    view = service.drawing_view(out.document_id)
    assert view.info.part_number_raw == "SYN-0001" and view.info.revision_raw == "B"
    assert view.reading.reader_version == f"{view.info.adapter_id} {view.info.adapter_version}"
    states = [r.verification_state for r in view.requirements]
    assert VerificationState.CANDIDATE in states  # read values stay candidates


def test_same_file_is_not_read_twice_but_read_again_adds_a_reading(s2_context):
    ctx, service = s2_context
    first = service.read_drawing(UNVERIFIED)
    again = service.read_drawing(UNVERIFIED)
    assert again.reused_reading and again.document_id == first.document_id
    assert _count(ctx.engine, drawing_readings) == 1
    reread = service.reread_drawing(first.document_id)
    assert reread.status is JobStatus.DONE and not reread.reused_reading
    readings = service.drawing_readings(first.document_id)
    assert len(readings) == 2 and readings[0].id != readings[1].id  # the earlier reading is kept
    assert service.drawing_view(first.document_id).reading_count == 2


def test_unreadable_files_are_refused_with_a_code(s2_context, tmp_path):
    _ctx, service = s2_context
    bad = tmp_path / "x.pdf"
    bad.write_bytes(b"not a pdf")
    assert service.read_drawing(bad).code == "NOT_A_PDF"
    report = service.read_drawing(EXAMPLES / "SYNTHETIC_NOK_EN.pdf")
    assert report.status is JobStatus.FAILED and report.code == "DRAWING_UNKNOWN_LAYOUT"
    assert service.list_drawings() == []  # nothing registered as a drawing


def test_analysis_records_the_drawing_reading_once(s2_context):
    ctx, service = s2_context
    for _ in range(2):
        assert service.analyze_pdf(UNVERIFIED_REPORT, drawing=UNVERIFIED).run is not None
    [row] = service.list_drawings()
    assert row.reading is not None and _count(ctx.engine, drawing_readings) == 1


def test_drawing_used_before_05c_is_listed_and_can_be_read(s2_context, monkeypatch):
    _ctx, service = s2_context
    monkeypatch.setattr(pipeline, "_record_reading", lambda *a, **k: None)  # behaves like 0.3.0
    run = service.analyze_pdf(UNVERIFIED_REPORT, drawing=UNVERIFIED).run
    monkeypatch.undo()
    [row] = service.list_drawings()
    assert row.document_id == str(run.drawing.drawing.document_id)
    assert row.drawing_id is None and row.reading is None and service.drawing_view(row.document_id) is None
    assert service.reread_drawing(row.document_id).status is JobStatus.DONE
    assert service.list_drawings()[0].reading is not None


# -- decisions on the page ----------------------------------------------------------------------------


def test_requirement_confirmed_on_the_page_applies_to_a_later_analysis(s2_context):
    ctx, service = s2_context
    doc = service.read_drawing(UNVERIFIED).document_id
    cand = next(r for r in service.drawing_view(doc).requirements if r.verification_state is VerificationState.CANDIDATE)
    with pytest.raises(RequirementReviewError):
        service.confirm_drawing_requirement(doc, cand.id, author="Synthetic Tester", reason=" ")
    review = service.confirm_drawing_requirement(doc, cand.id, author="Synthetic Tester", reason="checked")
    assert review.source_run_id is None and review.new_run_id is None
    assert _count(ctx.engine, analysis_runs) == 0 and _count(ctx.engine, drawing_reviews) == 1
    again = next(r for r in service.drawing_view(doc).requirements if r.id == cand.id)
    assert again.verification_state is VerificationState.HUMAN_VERIFIED
    with pytest.raises(RequirementReviewError, match="already confirmed"):
        service.confirm_drawing_requirement(doc, cand.id, author="Synthetic Tester", reason="again")
    run = service.analyze_pdf(UNVERIFIED_REPORT, drawing=UNVERIFIED).run
    in_run = next(r for r in run.drawing.requirements if r.key == cand.key)
    assert in_run.verification_state is VerificationState.HUMAN_VERIFIED
    verified = next(r for r in service.drawing_view(doc).requirements
                    if r.verification_state is VerificationState.VERIFIED)
    with pytest.raises(RequirementReviewError):
        service.confirm_drawing_requirement(doc, verified.id, author="Synthetic Tester", reason="x")


def test_confirmation_made_in_an_analysis_shows_on_the_page(s2_context):
    _ctx, service = s2_context
    run = service.analyze_pdf(UNVERIFIED_REPORT, drawing=UNVERIFIED).run
    cand = next(r for r in run.drawing.requirements if r.verification_state is VerificationState.CANDIDATE)
    service.confirm_requirement(str(run.id), cand.id, author="Synthetic Tester", reason="in analysis")
    doc = run.drawing.drawing.document_id
    view = service.drawing_view(doc)
    assert next(r for r in view.requirements if r.key == cand.key).verification_state is VerificationState.HUMAN_VERIFIED
    [decision] = service.drawing_decisions(doc)
    assert decision.new_run_id is not None


def test_gear_value_corrected_on_the_page_keeps_the_reading_and_carries_into_analyses(s2_context, gear_pdf):
    ctx, service = s2_context
    doc = service.read_drawing(gear_pdf).document_id
    view = service.drawing_view(doc)
    module = _field(view, "module")
    with pytest.raises(GearDataReviewError):
        service.correct_drawing_value(doc, field_id=module.id, raw_value="1.8 mm", author="", reason="x")
    with pytest.raises(GearDataReviewError, match="not understood"):
        service.correct_drawing_value(doc, field_id=module.id, raw_value="abc", author="Synthetic Tester", reason="x")
    service.correct_drawing_value(doc, field_id=module.id, raw_value="1.8 mm", author="Synthetic Tester",
                                  reason="checked on paper")
    view = service.drawing_view(doc)
    entered = _field(view, "module")
    assert entered.origin is ValueOrigin.USER_ENTERED and entered.raw_value == "1.8 mm"
    assert entered.supersedes == module.id
    assert view.reading.info == service.drawing_readings(doc)[-1].info  # stored reading unchanged
    assert any(f.id == module.id for f in view.info.gear_data)  # the read value is kept, only hidden
    assert _count(ctx.engine, analysis_runs) == 0
    run = service.analyze_pdf(EXAMPLES / "SYNTHETIC_NOK_DE.pdf", drawing=gear_pdf).run
    in_run = next(f for f in effective_fields(run.drawing.drawing) if f.key == "module"
                  and f.section is DrawingSection.GEAR_TABLE)
    assert in_run.raw_value == "1.8 mm" and in_run.origin is ValueOrigin.USER_ENTERED
    assert run.drawing.scoped_verdict.verdict.value == "INSUFFICIENT_DATA"  # still no acceptance


def test_gear_value_confirmation_and_refusals_on_the_page(s2_context, gear_pdf, tmp_path):
    _ctx, service = s2_context
    doc = service.read_drawing(gear_pdf).document_id
    teeth = _field(service.drawing_view(doc), "teeth")
    service.confirm_drawing_value(doc, teeth.id, author="Synthetic Tester", reason="read on drawing")
    confirmed = _field(service.drawing_view(doc), "teeth")
    assert confirmed.verification_state is VerificationState.HUMAN_VERIFIED
    with pytest.raises(GearDataReviewError, match="already confirmed"):
        service.confirm_drawing_value(doc, confirmed.id, author="Synthetic Tester", reason="again")
    rows = [r for r in SPUR_ROWS if r[0] != "Pitch diameter Ø"]
    other = tmp_path / "no_pitch.pdf"
    other.write_bytes(drawing_pdf(rows))
    doc2 = service.read_drawing(other).document_id
    calc = next(f for f in effective_fields(service.drawing_view(doc2).info) if f.origin is ValueOrigin.CALCULATED)
    with pytest.raises(GearDataReviewError, match="calculated"):
        service.correct_drawing_value(doc2, field_id=calc.id, raw_value="1 mm", author="Synthetic Tester", reason="x")
    synthetic = service.read_drawing(UNVERIFIED).document_id
    with pytest.raises(GearDataReviewError, match="no gear data"):
        service.confirm_drawing_value(synthetic, teeth.id, author="Synthetic Tester", reason="x")
    kinds = [d.action for d in service.drawing_decisions(doc)]
    assert kinds == ["GEAR_DATA_CONFIRMATION"]


# -- parts and revisions -----------------------------------------------------------------------------


def test_link_with_read_identity_and_revision_sources(s2_context):
    _ctx, service = s2_context
    doc = str(service.read_drawing(UNVERIFIED).document_id)
    parts = service.parts
    same = parts.create_part("syn 0001", created_by="Synthetic Tester")
    rev_read = service.add_drawing_revision(doc, same.id, "B", author="Synthetic Tester")
    assert rev_read.source == "READ"  # exactly the text read from this drawing
    rev_typed = service.add_drawing_revision(doc, same.id, "C", author="Synthetic Tester")
    assert rev_typed.source == "ENTERED"
    with pytest.raises(PartRecordError) as exc:
        service.add_drawing_revision(doc, same.id, " b ", author="Synthetic Tester")
    assert exc.value.code == "REVISION_EXISTS"
    assert [r.revision_raw for r in parts.revisions(same.id)] == ["B", "C"]  # no "latest" chosen

    service.link_drawing(doc, same.id, author="Synthetic Tester")  # revision may stay unknown
    link = service.drawing_links([doc])[doc]
    assert link.part.id == same.id and link.revision is None
    with pytest.raises(PartRecordError) as exc:
        service.link_drawing(doc, same.id, revision_id=rev_typed.id, author="Synthetic Tester")
    assert exc.value.code == "REVISION_DIFFERS_FROM_DRAWING"
    service.link_drawing(doc, same.id, revision_id=rev_read.id, author="Synthetic Tester")
    assert service.drawing_links([doc])[doc].revision.id == rev_read.id

    other = parts.create_part("SYN-OTHER-77", created_by="Synthetic Tester")
    with pytest.raises(PartRecordError) as exc:
        service.link_drawing(doc, other.id, author="Synthetic Tester")
    assert exc.value.code == "PART_DIFFERS_FROM_DRAWING"
    with pytest.raises(PartRecordError) as exc:
        service.link_drawing(doc, other.id, author="Synthetic Tester", accept_mismatch=True)
    assert exc.value.code == "MISMATCH_REASON_REQUIRED"
    service.link_drawing(doc, other.id, author="Synthetic Tester", reason="reading wrong", accept_mismatch=True)
    assert service.drawing_links([doc])[doc].part.id == other.id
    with pytest.raises(PartRecordError):
        service.unlink_drawing(doc, author="Synthetic Tester", reason="")
    service.unlink_drawing(doc, author="Synthetic Tester", reason="not this part")
    assert service.drawing_links([doc])[doc].part is None
    assert [h["action"] for h in service.drawing_link_history(doc)] == ["LINK", "LINK", "LINK", "UNLINK"]


def test_unread_identity_links_without_mismatch_and_revision_is_entered(s2_context, gear_pdf):
    _ctx, service = s2_context
    doc = str(service.read_drawing(gear_pdf).document_id)
    part = service.parts.create_part("SYN-GEAR-31", created_by="Synthetic Tester")
    rev = service.add_drawing_revision(doc, part.id, "A", author="Synthetic Tester")
    assert rev.source == "ENTERED"  # nothing was read: the person entered it
    service.link_drawing(doc, part.id, revision_id=rev.id, author="Synthetic Tester")
    assert service.drawing_links([doc])[doc].revision.revision_raw == "A"


def test_unregistered_drawing_cannot_be_linked(s2_context, monkeypatch):
    _ctx, service = s2_context
    monkeypatch.setattr(pipeline, "_record_reading", lambda *a, **k: None)
    run = service.analyze_pdf(UNVERIFIED_REPORT, drawing=UNVERIFIED).run
    part = service.parts.create_part("SYN-0001", created_by="Synthetic Tester")
    with pytest.raises(PartRecordError) as exc:
        service.parts.link_drawing(str(run.drawing.drawing.document_id), part.id, author="Synthetic Tester")
    assert exc.value.code == "DRAWING_NOT_FOUND"


# -- migration 0006 ----------------------------------------------------------------------------------------


def _alembic(engine, command_name, target):
    from alembic import command

    cfg = _alembic_config()
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        getattr(command, command_name)(cfg, target)


# tables of later migrations (dropped by the same downgrade)
LATER = {"reference_items", "reference_item_meta", "reference_groups", "reference_memberships",
         "reference_links", "reference_split_log", "reference_values", "reference_seals",
         "ai_commentaries",  # 0009 (05K)
         "library_settings", "kb_state", "kb_chunks", "kb_vectors", "kb_fts", "kb_fts_data", "kb_fts_idx",
         "kb_fts_content", "kb_fts_docsize", "kb_fts_config",  # 0010 (06C)
         "standard_rules", "standard_checks"}  # 0011


def test_migration_0006_is_additive_and_downgradable(s2_context, tmp_path):
    ctx, service = s2_context
    doc = service.read_drawing(UNVERIFIED).document_id
    cand = next(r for r in service.drawing_view(doc).requirements if r.verification_state is VerificationState.CANDIDATE)
    service.confirm_drawing_requirement(doc, cand.id, author="Synthetic Tester", reason="checked")
    assert current_revision(ctx.engine) == head_revision() == "0011_standard_rules"
    # Downgrading below 0006 also removes the (here empty) 0007/0008 tables; every older table must be unchanged.
    newer = {"drawing_reviews", "part_value_checks", "part_notes"} | LATER
    before = {k: v for k, v in db_digest(ctx.paths.database_file).items() if k not in newer}
    _alembic(ctx.engine, "downgrade", "0005_parts_foundation")
    after = db_digest(ctx.paths.database_file)
    assert "drawing_reviews" not in after
    assert {k: v for k, v in after.items() if k != "alembic_version"} == \
        {k: v for k, v in before.items() if k != "alembic_version"}
    _alembic(ctx.engine, "upgrade", "head")
    with pytest.raises(Exception, match="append-only"):
        with ctx.engine.begin() as conn:
            conn.execute(text("INSERT INTO drawing_reviews VALUES ('r', 't', :d, 'k', 'CONFIRM', NULL, 'a', 'b', '{}')"),
                         {"d": str(doc)})
            conn.execute(text("DELETE FROM drawing_reviews"))


def test_upgrade_from_0005_keeps_everything(tmp_path):
    db = tmp_path / "data" / "database" / "inspection.db"
    engine = open_database(db)
    _alembic(engine, "downgrade", "0005_parts_foundation")
    engine.dispose()
    before = db_digest(db)
    upgraded = open_database(db, tmp_path / "data" / "backups")
    assert current_revision(upgraded) == head_revision()
    after = db_digest(db)
    for table, digest in before.items():
        if table != "alembic_version":
            assert after[table] == digest, table
    assert after["drawing_reviews"]["rows"] == 0
    assert list((tmp_path / "data" / "backups").glob("*_before_upgrade_from_0005_parts_foundation.db"))
    upgraded.dispose()


# -- UI --------------------------------------------------------------------------------------------------------


@pytest.fixture
def qapp():
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    if not os.environ.get("QT_QPA_PLATFORM"):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _page(service, language="tr"):
    from gearinspect.localization import Translator
    from gearinspect.ui.drawings import DrawingsPage

    return DrawingsPage(Translator(language), service)


def _read(page, paths, qapp):
    task = page.read_files(paths)
    assert task is not None
    task.wait()
    qapp.processEvents()


def test_page_reads_shows_and_confirms(s2_context, qapp, gear_pdf):
    _ctx, service = s2_context
    page = _page(service)
    try:
        page.refresh()
        assert "Henüz teknik resim yok" in page.summary.text()
        _read(page, [UNVERIFIED, gear_pdf], qapp)
        assert page.list_table.rowCount() == 2
        assert "Okundu: SYNTHETIC_UNVERIFIED_EN_DRAWING.pdf" in page.message.text()
        texts = {page.list_table.item(i, 3).text() for i in range(2)}
        assert texts == {"parçaya bağlanmamış"}
        doc = next(r.document_id for r in page._rows if r.synthetic and r.original_name.startswith("SYNTHETIC_UNV"))
        page.select_drawing(doc)
        assert "SYN-0001" in page.summary.text() and "Aday:" in page.summary.text()
        cand = next(r for r in page._view.requirements if r.verification_state is VerificationState.CANDIDATE)
        page.select_requirement(str(cand.id))
        assert page.confirm_req_button.isEnabled() and "Sayfa" in page.evidence_text.text()
        assert page.confirm_requirement({"author": "Synthetic Tester", "reason": "checked"})
        assert "analiz oluşturulmadı" in page.message.text()
        assert "Gereksinim onayı" in page.history_text.text() and "teknik resim sayfası" in page.history_text.text()

        gear_doc = next(r.document_id for r in page._rows if r.original_name == "gear_drawing.pdf")
        page.select_drawing(gear_doc)
        module = _field(page._view, "module")
        page.select_gear_field(str(module.id))
        assert page.correct_gear_button.isEnabled() and page.confirm_gear_button.isEnabled()
        assert page.correct_gear({"raw_value": "1.8 mm", "author": "Synthetic Tester", "reason": "paper"})
        assert _field(page._view, "module").raw_value == "1.8 mm"
        page.select_gear_field(str(_field(page._view, "module").id))
        assert not page.correct_gear({"raw_value": "?", "author": "Synthetic Tester", "reason": "x"})
        assert "not understood" in page.message.text()
        _read(page, [gear_pdf], qapp)
        assert "daha önce okunmuştu" in page.message.text()
    finally:
        page.wait_for_tasks()


def test_page_links_part_and_revision_with_mismatch_check(s2_context, qapp):
    _ctx, service = s2_context
    page = _page(service, "en")
    try:
        _read(page, [UNVERIFIED], qapp)
        assert page.create_part("SYN-0001") == "AUTHOR_REQUIRED"
        sign_in_as("Synthetic Tester")
        assert page.create_part("SYN-0001") is None
        assert page.create_part("SYN-0002") == "PART_SIMILAR_EXISTS"  # suggestion only
        assert len(service.parts.list_parts()) == 1
        assert page.add_revision("B") is None
        assert "read from the drawing" in page.revision_combo.currentText()
        assert page.link() is None
        assert page.list_table.item(0, 3).text() == "SYN-0001 · Rev. B"
        assert page.create_part("SYN-0002", accept_similar=True) is None
        assert page.link() == "PART_DIFFERS_FROM_DRAWING"
        assert page.link(accept_mismatch=True) == "MISMATCH_REASON_REQUIRED"
        page.reason_edit.setText("reading checked")
        assert page.link(accept_mismatch=True) is None
        assert page.unlink() is None
        assert page.list_table.item(0, 3).text() == "not linked to a part"
        assert "Unlinked" in page.history_text.text()
    finally:
        page.wait_for_tasks()


def test_main_window_has_the_drawings_page(s2_context, qapp, tmp_path):
    from gearinspect.localization import Translator
    from gearinspect.ui import main_window as mw

    ctx, service = s2_context
    window = mw.MainWindow(Translator("tr"), service, data_dir=str(ctx.paths.root), schema_version="x")
    try:
        assert mw.PAGE_KEYS[mw.DRAWINGS] == "nav.drawings"
        service.analyze_pdf(UNVERIFIED_REPORT, drawing=UNVERIFIED)
        window.nav.setCurrentRow(mw.DRAWINGS)
        assert window.stack.currentWidget() is window.drawings
        assert window.drawings.list_table.rowCount() == 1  # drawing from the analysis is listed
        assert window.header.title.text() == "Teknik resimler"
        window.set_language("en")
        assert window.drawings.upload_button.text() == "Upload drawing…"
    finally:
        window.wait_for_tasks()
        window.close()
