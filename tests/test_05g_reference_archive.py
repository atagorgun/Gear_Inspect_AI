"""05G: Reference Data Archive - groups and splits (T41, T42), declared label as metadata (T48), value
layers, blind entry, seals, ZIP export read by tools/real_data_validation.py, thumbnails (SYNTHETIC only)."""

import csv
import io
import json
import os
import sys
import zipfile
from pathlib import Path

import pytest
from conftest import sign_in_as
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from gearinspect.app import batch
from gearinspect.app.batch import BatchControl, BatchMode, ItemStatus, QueueItem
from gearinspect.app.reference import DRAWING_COLUMNS, ItemFilter, possible_duplicates, trim_cache
from gearinspect.domain.reference import (
    LinkKind,
    ReferenceRecordError,
    Split,
    ValueEntry,
    ValueKey,
    ValueLayer,
    is_blind,
    joined_split,
    split_change_refusal,
    validate_value,
)

ROOT = Path(__file__).resolve().parents[1]
DRAWING = ROOT / "examples" / "drawings" / "SYNTHETIC_UNVERIFIED_EN_DRAWING.pdf"


def _store(service, path):
    out = service.store_document(path)
    return str(out.document_id)


@pytest.fixture
def archive(s2_context, write_report):
    ctx, service = s2_context
    docs = [_store(service, write_report(name, "en")) for name in ("nok", "ok", "missing")]
    ids = [service.reference.register(d, author="Ayşe")[0] for d in docs]
    return service, ids


# -- pure rules ------------------------------------------------------------------------------
def test_split_rules_T42():
    assert split_change_refusal(Split.UNASSIGNED, Split.INDEPENDENT) is None
    assert split_change_refusal(Split.UNASSIGNED, Split.DEVELOPMENT) is None
    assert split_change_refusal(Split.INDEPENDENT, Split.DEVELOPMENT) is None  # logged, irreversible
    assert split_change_refusal(Split.HOLDOUT, Split.DEVELOPMENT) is None
    assert split_change_refusal(Split.DEVELOPMENT, Split.INDEPENDENT) == "SPLIT_DEV_TO_PROTECTED_REFUSED"
    assert split_change_refusal(Split.DEVELOPMENT, Split.HOLDOUT) == "SPLIT_DEV_TO_PROTECTED_REFUSED"
    assert split_change_refusal(Split.INDEPENDENT, Split.HOLDOUT) == "SPLIT_PROTECTED_SWAP_REFUSED"
    assert split_change_refusal(Split.INDEPENDENT, Split.UNASSIGNED) == "SPLIT_UNASSIGN_REFUSED"
    assert split_change_refusal(Split.DEVELOPMENT, Split.DEVELOPMENT) == "SPLIT_UNCHANGED"
    assert joined_split(Split.UNASSIGNED, Split.HOLDOUT) is Split.HOLDOUT
    with pytest.raises(ReferenceRecordError, match="SPLIT_MISMATCH"):
        joined_split(Split.DEVELOPMENT, Split.INDEPENDENT)
    assert is_blind(Split.INDEPENDENT) and is_blind(Split.HOLDOUT) and not is_blind(Split.DEVELOPMENT)


def test_value_validation_never_guesses():
    key, entry = validate_value(ValueKey(" F_ALPHA ", 1, "", "l", " 3 "), ValueEntry("0.0124", "", "0.010", "mm", "nok"))
    assert key == ValueKey("F_ALPHA", 1, "", "L", "3") and entry.status == "NOK" and entry.value == "0.0124"
    for bad, code in ((ValueEntry("0,012"), "VALUE_NOT_NUMBER"), (ValueEntry(""), "VALUE_REQUIRED"),
                      (ValueEntry("1", lower="2", upper="1"), "LIMITS_REVERSED"),
                      (ValueEntry("1", lower="x"), "LIMIT_NOT_NUMBER"), (ValueEntry("1", status="maybe"), "STATUS_INVALID")):
        with pytest.raises(ReferenceRecordError, match=code):
            validate_value(ValueKey("F_ALPHA"), bad)
    with pytest.raises(ReferenceRecordError, match="FLANK_INVALID"):
        validate_value(ValueKey("F_ALPHA", flank="X"), ValueEntry("1"))
    assert validate_value(ValueKey("material"), ValueEntry(" Steel  C45 "))[1].value == "Steel C45"


# -- archive records ------------------------------------------------------------------------------
def test_register_is_deduplicated_and_metadata_is_optional(archive, s2_context, write_report):
    service, ids = archive
    items = service.reference.items()
    assert len(items) == 3 and all(i.split is Split.UNASSIGNED and i.group_size == 1 for i in items)
    assert all(v is None for v in items[0].meta.values())  # no mandatory field
    doc = service.reference.item(ids[0]).document_id
    again = service.reference.register(doc, author="Ayşe")
    assert again == (ids[0], True)
    with pytest.raises(ReferenceRecordError, match="ALREADY_IN_ARCHIVE"):
        service.reference.records.add_item(doc, author="Ayşe")
    with pytest.raises(ReferenceRecordError, match="AUTHOR_REQUIRED"):
        service.reference.records.set_meta(ids[0], {"vendor": "x"}, author=" ")
    service.reference.records.set_meta(ids[0], {"doc_type": "REPORT", "vendor": " Klingelnberg  P40 ",
                                                "declared_label": "nok"}, author="Ayşe")
    service.reference.records.set_meta(ids[0], {"doc_type": "REPORT", "vendor": "Klingelnberg P40",
                                                "declared_label": "OK"}, author="Can")
    item = service.reference.item(ids[0])
    assert item.meta["vendor"] == "Klingelnberg P40" and item.declared_label == "OK"
    assert [h["declared_label"] for h in service.reference.records.meta_history(ids[0])] == ["NOK", "OK"]
    assert [i.id for i in service.reference.items(ItemFilter(label="OK"))] == [ids[0]]
    assert len(service.reference.items(ItemFilter(label=""))) == 2
    assert [i.id for i in service.reference.items(ItemFilter(text="klingelnberg"))] == [ids[0]]


def test_declared_label_is_metadata_only_T48(s2_context, write_report):
    ctx, service = s2_context
    outcome = service.analyze_pdf(write_report("nok", "en"))
    run = outcome.run
    before = (run.scoped_verdict.verdict, run.device_verdict, run.human_disposition)
    index_before = service.analysis_index()
    item_id, _ = service.reference.register(str(outcome.document_id), author="Ayşe")
    service.reference.records.set_meta(item_id, {"declared_label": "OK"}, author="Ayşe")
    service.reference.records.add_value(item_id, ValueLayer.VERIFIED, ValueKey("F_ALPHA", 1, "", "R", "8"),
                                        ValueEntry("0.0124", "", "0.010", "mm", "OK"), author="Ayşe",
                                        reason="checked on the sheet")
    again = service.get_run(str(run.id))
    assert (again.scoped_verdict.verdict, again.device_verdict, again.human_disposition) == before
    after = service.analysis_index()
    def verdicts(rows):
        return [(r.id, r.program_verdict, r.device_verdict, r.human_disposition) for r in rows]

    assert verdicts(after) == verdicts(index_before)


def test_groups_share_one_split_and_changes_are_logged_T41_T42(archive):
    service, (a, b, c) = archive
    ref = service.reference
    ref.set_split(a, Split.INDEPENDENT, author="Ayşe")
    group = ref.join(b, a, LinkKind.REPEAT, author="Ayşe")  # b (unassigned) joins a's group
    items = {i.id: i for i in ref.items()}
    assert items[a].group_id == items[b].group_id == group
    assert items[b].split is Split.INDEPENDENT and items[a].group_size == 2  # T41: same split per group
    ref.set_split(c, Split.DEVELOPMENT, author="Ayşe")
    with pytest.raises(ReferenceRecordError, match="SPLIT_MISMATCH"):  # a copy cannot sit in two sets
        ref.join(c, a, LinkKind.POSSIBLE_COPY, author="Ayşe")
    with pytest.raises(ReferenceRecordError, match="SPLIT_DEV_TO_PROTECTED_REFUSED"):
        ref.set_split(c, Split.INDEPENDENT, author="Ayşe")
    with pytest.raises(ReferenceRecordError, match="REASON_REQUIRED"):
        ref.set_split(a, Split.DEVELOPMENT, author="Ayşe")
    assert ref.set_split(a, Split.DEVELOPMENT, author="Ayşe", reason="needed for reader development") is True
    items = {i.id: i for i in ref.items()}
    assert items[a].split is items[b].split is Split.DEVELOPMENT  # the whole group moved
    with pytest.raises(ReferenceRecordError, match="SPLIT_DEV_TO_PROTECTED_REFUSED"):  # irreversible
        ref.set_split(b, Split.INDEPENDENT, author="Ayşe")
    log = ref.records.split_history(group)
    assert [(r["old_split"], r["new_split"]) for r in log] == [("UNASSIGNED", "INDEPENDENT"),
                                                              ("INDEPENDENT", "DEVELOPMENT")]
    assert log[1]["reason"] == "needed for reader development" and log[1]["author"] == "Ayşe"
    ref.join(c, a, LinkKind.RELATED, author="Ayşe")  # both development now
    assert {i.group_id for i in ref.items()} == {group}
    assert [link["kind"] for link in ref.records.links_of(a)] == ["REPEAT", "RELATED"]


def test_archive_tables_are_append_only(archive):
    service, ids = archive
    with service.repository.engine.begin() as conn:
        # triggers fire per row: only tables that hold rows here are tried
        for table in ("reference_items", "reference_memberships", "reference_groups"):
            with pytest.raises(DBAPIError, match="append-only"):
                conn.execute(text(f"DELETE FROM {table}"))
            with pytest.raises(DBAPIError, match="append-only"):
                conn.execute(text(f"UPDATE {table} SET created_at = 'x'"))


def test_three_value_layers_reader_correction_verified(s2_context, write_report):
    ctx, service = s2_context
    outcome = service.analyze_pdf(write_report("nok", "en"))
    ref = service.reference
    item_id, _ = ref.register(str(outcome.document_id), author="Ayşe")
    assert ref.import_reader_values(item_id, author="Ayşe") == 4
    assert ref.import_reader_values(item_id, author="Ayşe") == 0  # unchanged reading adds nothing
    reader = [v for v in ref.records.current_values(item_id) if v.layer is ValueLayer.READER]
    assert len(reader) == 4 and all(v.reader_version.startswith("synthetic-gi-synth-1") for v in reader)
    assert {v.source_run_id for v in reader} == {str(outcome.run.id)}
    key = ValueKey("F_ALPHA", 1, "", "R", "8")
    with pytest.raises(ReferenceRecordError, match="REASON_REQUIRED"):
        ref.records.add_value(item_id, ValueLayer.VERIFIED, key, ValueEntry("0.0124"), author="Ayşe")
    ref.records.add_value(item_id, ValueLayer.CORRECTION, key, ValueEntry("0.0125", unit="mm"), author="Can")
    ref.records.add_value(item_id, ValueLayer.VERIFIED, key, ValueEntry("0.0124", "", "0.010", "mm", "NOK"),
                          author="Ayşe", reason="read on the printed sheet")
    ref.records.add_value(item_id, ValueLayer.CORRECTION, key, None, author="Can", reason="was a typo")
    layers = {(v.layer, v.key) for v in ref.records.current_values(item_id)}
    assert (ValueLayer.VERIFIED, key) in layers and (ValueLayer.READER, key) in layers
    assert (ValueLayer.CORRECTION, key) not in layers  # cleared, history kept
    history = ref.records.value_history(item_id)
    assert [v.layer for v in history[-3:]] == [ValueLayer.CORRECTION, ValueLayer.VERIFIED, ValueLayer.CORRECTION]
    assert history[-1].entry is None and history[-2].author == "Ayşe" and history[-2].reason
    assert ref.item(item_id).value_counts == {"READER": 4, "VERIFIED": 1}
    stored = ref.item(_store_only(service, write_report("ok", "en")))
    with pytest.raises(ReferenceRecordError, match="NO_READING"):
        ref.import_reader_values(stored.id, author="Ayşe")


def _store_only(service, path):
    return service.reference.register(_store(service, path), author="Ayşe")[0]


def test_reader_layer_of_a_drawing_uses_reference_columns(s2_context, tmp_path):
    from test_04c_drawing_reader import drawing_pdf

    ctx, service = s2_context
    path = tmp_path / "gear.pdf"
    path.write_bytes(drawing_pdf())
    out = service.read_drawing(path)
    item_id, _ = service.reference.register(str(out.document_id), author="Ayşe")
    service.reference.import_reader_values(item_id, author="Ayşe")
    params = {v.key.parameter for v in service.reference.records.current_values(item_id)}
    assert params and params <= set(DRAWING_COLUMNS)


def test_seal_detects_later_changes(archive):
    service, (a, b, c) = archive
    ref = service.reference
    with pytest.raises(ReferenceRecordError, match="NOTHING_TO_SEAL"):
        ref.seal(Split.HOLDOUT, author="Ayşe")
    ref.set_split(a, Split.INDEPENDENT, author="Ayşe")
    ref.records.add_value(a, ValueLayer.VERIFIED, ValueKey("F_ALPHA", 1), ValueEntry("0.01"), author="Ayşe",
                          reason="sheet")
    seal_id, digest = ref.seal(Split.INDEPENDENT, author="Ayşe", note="before validation")
    assert len(digest) == 64 and ref.check_seal(seal_id) == []
    ref.records.add_value(b, ValueLayer.VERIFIED, ValueKey("F_ALPHA", 1), ValueEntry("0.02"), author="Ayşe",
                          reason="sheet")
    assert ref.check_seal(seal_id) == []  # b is not in the sealed set
    ref.records.add_value(a, ValueLayer.VERIFIED, ValueKey("F_ALPHA", 1), ValueEntry("0.03"), author="Ayşe",
                          reason="re-read")
    assert ref.check_seal(seal_id) == [a]
    ref.set_split(c, Split.INDEPENDENT, author="Ayşe")
    assert ref.check_seal(seal_id) == sorted([a, c])


def test_possible_duplicates_are_only_flagged(archive, s2_context, tmp_path):
    service, ids = archive
    items = service.reference.items()
    assert possible_duplicates(items) == {}
    ctx, _ = s2_context
    # same name, different content: flagged, never merged
    original = Path(service.repository.get_document(items[0].document_id)["original_name"])
    copy = tmp_path / f"{original.stem} (2).pdf"
    copy.write_bytes(DRAWING.read_bytes())  # other content: another hash
    new_id = _store_only(service, copy)
    dups = possible_duplicates(service.reference.items())
    assert new_id in dups and items[0].id in dups[new_id]
    assert service.reference.item(new_id).group_id != items[0].group_id


def test_export_zip_is_read_by_the_validation_tool(s2_context, write_report, tmp_path):
    ctx, service = s2_context
    ref = service.reference
    outcome = service.analyze_pdf(write_report("nok", "en"))
    report = ref.register(str(outcome.document_id), author="Ayşe")[0]
    ref.records.set_meta(report, {"doc_type": "REPORT", "source_note": "=HYPERLINK(1)"}, author="Ayşe")
    ref.records.add_value(report, ValueLayer.VERIFIED, ValueKey("F_ALPHA", 1, "", "R", "8"),
                          ValueEntry("0.0124", "", "0.010", "mm", "NOK"), author="Ayşe", reason="sheet")
    ref.records.add_value(report, ValueLayer.VERIFIED, ValueKey("F_BETA", None, "", "R", "8"),
                          ValueEntry("0.010", unit="mm"), author="Ayşe", reason="no page noted")
    drawing_out = service.read_drawing(DRAWING)
    drawing = ref.register(str(drawing_out.document_id), author="Ayşe")[0]
    ref.records.set_meta(drawing, {"doc_type": "DRAWING"}, author="Ayşe")
    ref.records.add_value(drawing, ValueLayer.VERIFIED, ValueKey("z"), ValueEntry("17"), author="Ayşe", reason="x")
    ref.set_split(report, Split.INDEPENDENT, author="Ayşe")
    ref.seal(Split.INDEPENDENT, author="Ayşe")
    with pytest.raises(ReferenceRecordError, match="EXPORT_FOLDER_MISSING"):
        ref.export_zip([report], tmp_path / "missing")
    out_dir = tmp_path / "export"
    out_dir.mkdir()
    result = ref.export_zip([report, drawing], out_dir)
    assert result.path.parent == out_dir and result.path.suffix == ".zip" and not list(out_dir.glob("*.part"))
    assert (result.items, result.measurement_rows, result.drawing_rows) == (2, 1, 1)
    assert result.skipped_rows == [{"fixture": "files/0001_report_0.pdf", "parameter": "F_BETA",
                                    "reason": "PAGE_MISSING"}]
    with zipfile.ZipFile(result.path) as zf:
        names = set(zf.namelist())
        assert {"manifest.csv", "expected_measurements.csv", "expected_drawings.csv", "values.json",
                "export_info.json"} <= names
        manifest = list(csv.DictReader(io.StringIO(zf.read("manifest.csv").decode())))
        assert [m["type"] for m in manifest] == ["report", "text drawing"]
        assert manifest[0]["notes"] == "'=HYPERLINK(1)"  # never a live formula
        pdf = zf.read(manifest[0]["fixture"])
        assert pdf == (ctx.paths.root / service.repository.get_document(str(outcome.document_id))["stored_path"]
                       ).read_bytes()
        info = json.loads(zf.read("export_info.json"))
        assert info["format"] == "gearinspect-reference-export/1" and len(info["seals"]) == 1
        values = json.loads(zf.read("values.json"))
        assert {v["layer"] for v in values[0]["values"]} == {"VERIFIED"}
        zf.extractall(tmp_path / "package")
    sys.path.insert(0, str(ROOT / "tools"))
    import real_data_validation as tool

    assert list(DRAWING_COLUMNS) == list(tool.DRAWING_FIELD_MAP)
    assert {k: v[0] for k, v in tool.DRAWING_FIELD_MAP.items()} == DRAWING_COLUMNS
    results = tmp_path.parent / f"{tmp_path.name}_results"
    assert tool.main(["--data", str(tmp_path / "package"), "--out", str(results), "--no-ocr",
                      "--no-drawing-probe"]) == 0
    payload = json.loads((results / "results.json").read_text())
    rows = payload["fixtures"][0]["rows"]
    assert [r["outcome"] for r in rows] == ["MATCHED"] and payload["unsupported_reference_names"] == []
    assert payload["fixtures"][1]["drawing_fields"]["z"]["expected"] == "17"


def test_thumbnail_is_cached_in_derived_with_a_size_cap(archive, s2_context, tmp_path):
    service, ids = archive
    ctx, _ = s2_context
    item = service.reference.item(ids[0])
    png = service.reference.thumbnail(item)
    assert png and png.startswith(b"\x89PNG")
    cached = ctx.paths.root / "derived" / "thumbnails" / f"{item.sha256}.png"
    assert cached.read_bytes() == png
    folder = tmp_path / "cache"
    folder.mkdir()
    for n in range(5):
        p = folder / f"{n}.png"
        p.write_bytes(b"x" * 100)
        os.utime(p, (n, n))
    trim_cache(folder, 250)
    assert sorted(p.name for p in folder.glob("*.png")) == ["3.png", "4.png"]


def test_queue_registers_stored_files_in_the_worker(s2_context, write_report):
    ctx, service = s2_context
    paths = [write_report("nok", "en"), write_report("ok", "en")]

    def register(it):
        from dataclasses import replace

        _id, existed = service.reference.register(it.document_id, author="Ayşe")
        return replace(it, note="IN_ARCHIVE_ALREADY" if existed else "ADDED_TO_ARCHIVE")

    items = batch.run_queue([QueueItem(p) for p in paths], BatchMode.STORE_ONLY, service, BatchControl(),
                            after=register)
    assert [i.note for i in items] == ["ADDED_TO_ARCHIVE"] * 2 and len(service.reference.items()) == 2
    again = batch.run_queue([QueueItem(paths[0])], BatchMode.STORE_ONLY, service, BatchControl(), after=register)
    assert again[0].status is ItemStatus.STORED and again[0].note == "IN_ARCHIVE_ALREADY"


# -- UI ----------------------------------------------------------------------------------------------
@pytest.fixture
def qapp():
    from PySide6 import QtWidgets

    if not os.environ.get("QT_QPA_PLATFORM"):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _wait(panel, qapp):
    panel.wait()
    for _ in range(50):
        qapp.processEvents()
        if not panel.running:
            break
    assert not panel.running


def test_reference_page_upload_blind_entry_and_export(s2_context, write_report, qapp, tmp_path):
    from gearinspect.localization import Translator
    from gearinspect.ui import main_window as mw

    ctx, service = s2_context
    outcome = service.analyze_pdf(write_report("nok", "en"))
    w = mw.MainWindow(Translator("tr"), service, data_dir=str(ctx.paths.root), schema_version="x")
    try:
        assert mw.PAGE_KEYS[mw.REFERENCE] == "nav.reference"
        w.nav.setCurrentRow(mw.REFERENCE)
        page = w.reference
        assert w.header.title.text() == "Referans veri arşivi"
        upload = page.upload
        assert page.add_paths([write_report("ok", "en")]) == 1
        assert upload.start() is None and "oturum açın" in page.message.text()  # a signed-in name is needed
        sign_in_as("Ayşe")
        job = upload.start()
        assert job is not None and not w.new_analysis.start.isEnabled() and w.new_analysis.batch.blocked
        _wait(upload, qapp)
        assert upload.items[0].note == "ADDED_TO_ARCHIVE" and "arşivine eklendi" in upload.table.item(0, 3).text()
        assert not w.new_analysis.batch.blocked
        assert page.table.rowCount() == 1
        report_item = service.reference.register(str(outcome.document_id), author="Ayşe")[0]
        page.select_item(report_item)
        assert page.table.rowCount() == 2 and page.thumb.pixmap() is not None
        assert page.import_reader() is None and "4 okuyucu" in page.message.text()
        assert page.values_table.rowCount() == 4
        assert page.set_split(Split.INDEPENDENT) is None
        assert page.values_table.rowCount() == 0 and "Kör giriş" in page.blind_note.text()  # blind entry
        assert "4 okuyucu değeri gizli" in page.blind_note.text()
        assert page.save_value(ValueLayer.VERIFIED, ValueKey("F_ALPHA", 1, "", "R", "8"), ValueEntry("0,0124"),
                               "sheet") == "VALUE_NOT_NUMBER"
        assert "ondalık nokta" in page.message.text()
        assert page.save_value(ValueLayer.VERIFIED, ValueKey("F_ALPHA", 1, "", "R", "8"),
                               ValueEntry("0.0124", "", "0.010", "mm", "NOK"), "sheet") is None
        assert page.values_table.rowCount() == 1 and page.values_table.item(0, 6).text() == "0.0124"
        assert page.set_split(Split.DEVELOPMENT) == "REASON_REQUIRED"
        assert page.set_split(Split.DEVELOPMENT, "reader work") is None and "geri alınamaz" in page.message.text()
        assert page.set_split(Split.INDEPENDENT) == "SPLIT_DEV_TO_PROTECTED_REFUSED"
        assert page.save_meta({"declared_label": "OK", "doc_type": "REPORT"}) is None
        assert page.seal(Split.DEVELOPMENT) is None and page.seals_table.rowCount() == 1
        assert page.check_seal(page.seals_table.item(0, 0).data(0x0100)) == []
        page.search.setText("zzz-no-match")
        assert page.table.rowCount() == 0 and not page.export_button.isEnabled()
        page.search.clear()
        out = tmp_path / "out"
        out.mkdir()
        path = page.export(out)
        assert isinstance(path, Path) and path.is_file() and "2 belge" in page.message.text()
        w.set_language("en")
        assert page.detail.tabText(2) == "Values" and w.nav.item(mw.REFERENCE).text() == "Reference data"
    finally:
        w.close()


def test_migration_0008_is_additive_and_downgradable(archive, s2_context):
    from gearinspect.persistence.database import current_revision, head_revision
    from test_05c_drawings_page import LATER, _alembic
    from gearinspect.app.backup import db_digest

    service, ids = archive
    ctx, _ = s2_context
    assert current_revision(ctx.engine) == head_revision() == "0008_reference_archive"
    before = {k: v for k, v in db_digest(ctx.paths.database_file).items() if k not in LATER | {"alembic_version"}}
    _alembic(ctx.engine, "downgrade", "0007_part_card")
    after = db_digest(ctx.paths.database_file)
    assert not LATER & set(after)
    assert {k: v for k, v in after.items() if k != "alembic_version"} == before  # documents etc. untouched
    _alembic(ctx.engine, "upgrade", "head")
    assert current_revision(ctx.engine) == "0008_reference_archive" and service.reference.items() == []
