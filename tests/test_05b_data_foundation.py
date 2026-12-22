"""05B: migration 0005, parts/links/labels/archive, backup and verified restore (SYNTHETIC data only)."""

import json
import os
import shutil
import sqlite3
from collections import namedtuple

import pytest
from sqlalchemy import text

from conftest import obs
from gearinspect.app import config
from gearinspect.app.backup import (
    BackupError,
    create_backup,
    db_digest,
    default_restore_target,
    restore_backup,
    verify_backup,
)
from gearinspect.app.config import DataPaths
from gearinspect.app.services import AnalysisService, create_context
from gearinspect.domain.engine import analyze_report_limits
from gearinspect.domain.models import NOMINAL_ONLY_POLICY, CoverageSpec
from gearinspect.domain.parts import (
    ObjectType,
    ValueSource,
    is_similar_code,
    normalize_part_code,
    normalize_revision,
)
from gearinspect.domain.serialization import to_jsonable
from gearinspect.persistence.database import (
    _alembic_config,
    create_sqlite_engine,
    current_revision,
    head_revision,
    open_database,
)
from gearinspect.persistence.parts_repository import PartRecordError, PartsRepository
from gearinspect.persistence.repository import Repository

NEW_TABLES = ("parts", "part_revisions", "part_values", "drawing_documents", "drawing_readings",
              "part_links", "labels", "label_assignments", "archive_records")
OLD_TABLES = ("documents", "analysis_runs", "analysis_results", "corrections", "ocr_pages",
              "requirement_reviews", "library_documents", "library_pages")


def _run(parent=None):
    return analyze_report_limits((obs("7"), obs("8", tooth=2)), policy=NOMINAL_ONLY_POLICY,
                                 coverage=CoverageSpec(), is_synthetic=True, parent_run_id=parent)


def _alembic(engine, command_name, target):
    from alembic import command

    cfg = _alembic_config()
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        getattr(command, command_name)(cfg, target)


@pytest.fixture
def populated(s2_context, write_report):
    """Data folder with SYNTHETIC analyses, a correction and stored documents."""
    ctx, service = s2_context
    first = service.analyze_pdf(write_report("nok", "tr")).run
    corrected = service.correct_value(str(first.id), first.observations[0].id, raw_value="9,6", raw_unit="µm",
                                      decimal_separator=",", author="Synthetic Tester", reason="re-read")
    other = service.analyze_pdf(write_report("missing", "en")).run
    return ctx, service, first, corrected, other


# -- migration 0005 ---------------------------------------------------------------------------------


def test_upgrade_from_0004_is_lossless_and_backs_up_first_T37(tmp_path):
    db = tmp_path / "data" / "database" / "inspection.db"
    engine = create_sqlite_engine(db)
    _alembic(engine, "upgrade", "0004_drawings_library")
    repo = Repository(engine)
    parent = _run()
    repo.save_run(parent)
    child = _run(parent=parent.id)
    repo.save_run(child)
    engine.dispose()
    before = db_digest(db)

    upgraded = open_database(db, tmp_path / "data" / "backups")
    assert current_revision(upgraded) == head_revision()
    after = db_digest(db)
    for table in OLD_TABLES:
        assert after[table] == before[table], table  # not a single row changed
    for table in NEW_TABLES:
        assert after[table]["rows"] == 0
    assert list((tmp_path / "data" / "backups").glob("inspection_*_before_upgrade_from_0004_drawings_library.db"))
    repo = Repository(upgraded)
    assert repo.get_run_snapshot(parent.id) == to_jsonable(parent)
    assert PartsRepository(upgraded).run_links([str(parent.id), str(child.id)]) == {}  # "not linked"
    upgraded.dispose()


def test_downgrade_to_0004_and_upgrade_again_keeps_old_data(tmp_path):
    db = tmp_path / "x.db"
    engine = open_database(db)
    run = _run()
    Repository(engine).save_run(run)
    parts = PartsRepository(engine)
    part = parts.create_part("SYN-PART-1", created_by="Synthetic Tester")
    parts.link_run(str(run.id), part.id, author="Synthetic Tester")
    old = {t: v for t, v in db_digest(db).items() if t in OLD_TABLES}
    _alembic(engine, "downgrade", "0004_drawings_library")
    assert current_revision(engine) == "0004_drawings_library"
    with engine.connect() as conn:
        names = set(conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'")).scalars())
    assert not names & set(NEW_TABLES)
    assert {t: v for t, v in db_digest(db).items() if t in OLD_TABLES} == old
    _alembic(engine, "upgrade", "head")
    assert current_revision(engine) == head_revision()
    assert Repository(engine).get_run_snapshot(run.id) == to_jsonable(run)
    engine.dispose()


@pytest.mark.parametrize("table", NEW_TABLES)
def test_new_tables_are_append_only(s2_context, table):
    ctx, _service = s2_context
    with ctx.engine.connect() as conn:
        triggers = set(conn.execute(text("SELECT name FROM sqlite_master WHERE type='trigger'")).scalars())
    assert {f"{table}_no_update", f"{table}_no_delete"} <= triggers


def test_append_only_triggers_refuse_update_and_delete(s2_context):
    ctx, service = s2_context
    part = service.parts.create_part("SYN-TRIG-1", created_by="Synthetic Tester")
    service.parts.create_label("syn", created_by="Synthetic Tester")
    for statement in ("UPDATE parts SET raw_code = 'X'", "DELETE FROM parts",
                      "UPDATE labels SET name = 'X'", "DELETE FROM labels"):
        with pytest.raises(Exception, match="append-only"):
            with ctx.engine.begin() as conn:
                conn.execute(text(statement))
    assert service.parts.get_part(part.id).raw_code == "SYN-TRIG-1"


# -- parts, revisions, links ---------------------------------------------------------------------------


def test_part_code_normalization_and_similarity():
    assert normalize_part_code(" syn-ab_12.3 / x ") == "SYNAB123X"
    assert normalize_part_code("ışık-1") == "IŞIK1"
    assert is_similar_code("SYNAB123", "SYNAB123")
    assert is_similar_code("SYNAB123", "SYNAB124")  # one character
    assert is_similar_code("SYNAB123", "SYNAB1234")
    assert not is_similar_code("SYNAB123", "SYNAB456")
    assert not is_similar_code("AB1", "AB2")  # too short to call similar
    assert normalize_revision("  b  2 ") == "B 2"


def test_similar_part_number_only_produces_a_suggestion_T40(s2_context):
    parts = s2_context[1].parts
    first = parts.create_part("SYN-GEAR-100", created_by="Synthetic Tester")
    with pytest.raises(PartRecordError) as exc:
        parts.create_part("SYN-GEAR-100", created_by="Synthetic Tester")
    assert exc.value.code == "PART_CODE_EXISTS"
    with pytest.raises(PartRecordError) as exc:
        parts.create_part("syn gear 100", created_by="Synthetic Tester")
    assert exc.value.code == "PART_SIMILAR_EXISTS"
    assert [p.id for p in parts.suggestions("SYN-GEAR-101")] == [first.id]
    assert len(parts.list_parts()) == 1  # nothing was merged or created
    second = parts.create_part("SYN-GEAR-101", created_by="Synthetic Tester", accept_similar=True)
    assert second.id != first.id and len(parts.list_parts()) == 2  # a person decided; still two parts
    with pytest.raises(PartRecordError) as exc:
        parts.create_part("X-1", created_by=" ")
    assert exc.value.code == "AUTHOR_REQUIRED"


def test_revisions_are_never_overwritten_and_none_is_latest(s2_context):
    parts = s2_context[1].parts
    part = parts.create_part("SYN-REV-1", created_by="Synthetic Tester")
    a = parts.add_revision(part.id, "B", author="Synthetic Tester")
    with pytest.raises(PartRecordError) as exc:
        parts.add_revision(part.id, " b ", author="Synthetic Tester")
    assert exc.value.code == "REVISION_EXISTS"
    with pytest.raises(PartRecordError) as exc:
        parts.add_revision(part.id, "C", author="Synthetic Tester", source=ValueSource.READ)
    assert exc.value.code == "SOURCE_DOCUMENT_REQUIRED"
    b = parts.add_revision(part.id, "A", author="Synthetic Tester")
    assert [r.id for r in parts.revisions(part.id)] == [a.id, b.id]  # order added, not "latest letter"


def test_run_link_applies_to_the_correction_chain_and_keeps_history(populated):
    ctx, service, first, corrected, other = populated
    parts = service.parts
    part = parts.create_part("SYN-LINK-1", created_by="Synthetic Tester")
    rev = parts.add_revision(part.id, "B", author="Synthetic Tester")
    assert service.run_part_links([str(first.id), str(corrected.id), str(other.id)]) == {}
    parts.link_run(str(first.id), part.id, revision_id=rev.id, author="Synthetic Tester", reason="same drawing no.")
    links = service.run_part_links([str(first.id), str(corrected.id), str(other.id)])
    assert links[str(corrected.id)].part.id == part.id and links[str(corrected.id)].revision.id == rev.id
    assert str(other.id) not in links
    with pytest.raises(PartRecordError) as exc:
        parts.unlink_run(str(corrected.id), author="Synthetic Tester", reason="")
    assert exc.value.code == "REASON_REQUIRED"
    parts.unlink_run(str(corrected.id), author="Synthetic Tester", reason="wrong part")
    links = service.run_part_links([str(first.id), str(corrected.id)])
    assert links[str(first.id)].part is None and links[str(corrected.id)].part is None
    history = parts.link_history(str(first.id))
    assert [h["action"] for h in history] == ["LINK", "UNLINK"]  # nothing overwritten
    other_part = parts.create_part("SYN-OTHER-9", created_by="Synthetic Tester")
    with pytest.raises(PartRecordError) as exc:
        parts.link_run(str(first.id), other_part.id, revision_id=rev.id, author="Synthetic Tester")
    assert exc.value.code == "REVISION_NOT_OF_PART"
    with pytest.raises(PartRecordError):
        parts.link_run("00000000-0000-0000-0000-000000000000", part.id, author="Synthetic Tester")


def test_labels_and_archive_are_histories_T47(populated):
    _ctx, service, first, _corrected, _other = populated
    parts = service.parts
    label = parts.create_label("Müşteri iadesi", created_by="Synthetic Tester")
    assert parts.create_label("  müşteri   iadesi ", created_by="Synthetic Tester") == label
    parts.set_label(label, ObjectType.RUN, str(first.id), on=True, author="Synthetic Tester")
    assert parts.labels_of(ObjectType.RUN, str(first.id)) == ["Müşteri iadesi"]
    parts.set_label(label, ObjectType.RUN, str(first.id), on=False, author="Synthetic Tester")
    assert parts.labels_of(ObjectType.RUN, str(first.id)) == []
    with pytest.raises(PartRecordError):
        parts.set_archived(ObjectType.RUN, str(first.id), archived=True, author="Synthetic Tester", reason=" ")
    parts.set_archived(ObjectType.RUN, str(first.id), archived=True, author="Synthetic Tester", reason="test run")
    assert parts.archived_ids(ObjectType.RUN) == {str(first.id)}
    assert service.repository.get_run(first.id) is not None  # hidden, never deleted
    parts.set_archived(ObjectType.RUN, str(first.id), archived=False, author="Synthetic Tester", reason="needed")
    assert parts.archived_ids(ObjectType.RUN) == set()


# -- backup and restore ------------------------------------------------------------------------------------


def _file_hashes(root):
    import hashlib

    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (root / "documents").rglob("*") if p.is_file() and ".staging" not in p.parts}


def test_backup_then_restore_gives_identical_data_and_leaves_active_folder_T32_T38(populated, tmp_path):
    ctx, service, first, corrected, other = populated
    part = service.parts.create_part("SYN-BACKUP-1", created_by="Synthetic Tester")
    service.parts.link_run(str(first.id), part.id, author="Synthetic Tester")
    active = ctx.paths.root
    digest_before = db_digest(ctx.paths.database_file)
    files_before = _file_hashes(active)

    result = service.create_backup()
    assert result.path.parent == active / "backups" and result.path.name.startswith("full_")
    assert not list((active / "backups").glob("*.partial"))
    report = verify_backup(result.path)
    assert report.ok, report.problems
    assert report.runs == 3 and report.documents == 2 and report.schema_revision == head_revision()

    restored = service.restore_backup(result.path)
    assert restored.ok and restored.target.parent == active.parent
    assert restored.target.name.startswith(active.name + "_restored_")
    assert db_digest(restored.target / "database" / "inspection.db") == digest_before  # identical content
    assert _file_hashes(restored.target) == files_before  # identical documents
    assert db_digest(ctx.paths.database_file) == digest_before and _file_hashes(active) == files_before
    assert not config.location_file().exists()  # nothing switched automatically

    other_ctx = create_context(DataPaths(restored.target))
    try:
        other_service = AnalysisService(other_ctx.repository, other_ctx.paths)
        for run in (first, corrected, other):
            assert other_ctx.repository.get_run_snapshot(run.id) == ctx.repository.get_run_snapshot(run.id)
        assert other_service.run_part_links([str(corrected.id)])[str(corrected.id)].part.raw_code == "SYN-BACKUP-1"
    finally:
        other_ctx.engine.dispose()


def test_damaged_backup_is_refused_and_nothing_is_written_T39(populated, tmp_path):
    ctx, service, *_ = populated
    backup = service.create_backup().path
    damaged = tmp_path / "damaged"
    shutil.copytree(backup, damaged)
    doc = next((damaged / "documents").rglob("*.pdf"))
    doc.write_bytes(doc.read_bytes() + b"x")
    report = verify_backup(damaged)
    assert not report.ok and any(p.startswith("HASH_MISMATCH: documents/") for p in report.problems)
    target = tmp_path / "restore_here"
    with pytest.raises(BackupError) as exc:
        restore_backup(damaged, target, active_root=ctx.paths.root)
    assert exc.value.code == "RESTORE_SOURCE_INVALID"
    assert not target.exists() and not target.with_name("restore_here.partial").exists()

    doc.unlink()
    assert any(p.startswith("FILE_MISSING") for p in verify_backup(damaged).problems)
    (damaged / "documents" / "extra.bin").write_bytes(b"1")
    assert any(p.startswith("FILE_NOT_IN_MANIFEST") for p in verify_backup(damaged).problems)
    (damaged / "manifest.json").write_text("{", encoding="utf-8")
    assert verify_backup(damaged).problems[0].startswith("MANIFEST_UNREADABLE")


def test_backup_from_a_newer_schema_is_not_restored(populated, tmp_path):
    ctx, service, *_ = populated
    copy = tmp_path / "newer"
    shutil.copytree(service.create_backup().path, copy)
    conn = sqlite3.connect(copy / "database" / "inspection.db")
    conn.execute("UPDATE alembic_version SET version_num = '9999_future'")
    conn.commit()
    conn.close()
    assert any(p.startswith("HASH_MISMATCH: database/") for p in verify_backup(copy).problems)
    # A consistent backup written by a newer program version: manifest matches, schema is unknown here.
    import hashlib

    db = copy / "database" / "inspection.db"
    manifest = json.loads((copy / "manifest.json").read_text(encoding="utf-8"))
    for entry in manifest["files"]:
        if entry["path"] == "database/inspection.db":
            entry["size"] = db.stat().st_size
            entry["sha256"] = hashlib.sha256(db.read_bytes()).hexdigest()
    manifest["schema_revision"] = "9999_future"
    manifest["database_digest"] = db_digest(db)
    (copy / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    problems = verify_backup(copy).problems
    assert problems == ("SCHEMA_UNKNOWN: 9999_future",)
    with pytest.raises(BackupError):
        restore_backup(copy, tmp_path / "t", active_root=ctx.paths.root)


def test_restore_never_overwrites_or_targets_the_active_folder(populated, tmp_path):
    ctx, service, *_ = populated
    backup = service.create_backup().path
    existing = tmp_path / "existing"
    existing.mkdir()
    for target, code in ((existing, "RESTORE_TARGET_EXISTS"),
                         (ctx.paths.root / "inside", "RESTORE_TARGET_NOT_ALLOWED"),
                         (backup / "inside", "RESTORE_TARGET_NOT_ALLOWED")):
        with pytest.raises(BackupError) as exc:
            restore_backup(backup, target, active_root=ctx.paths.root)
        assert exc.value.code == code
    assert default_restore_target(ctx.paths.root) != ctx.paths.root


def test_backup_without_space_leaves_nothing(populated, monkeypatch):
    ctx, service, *_ = populated
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr("gearinspect.app.backup.shutil.disk_usage", lambda _p: usage(10, 10, 0))
    with pytest.raises(BackupError) as exc:
        service.create_backup()
    assert exc.value.code == "BACKUP_NO_SPACE"
    assert not [p for p in (ctx.paths.root / "backups").iterdir() if p.name.startswith("full_")]


def test_backup_excludes_rebuildable_and_log_folders(populated):
    ctx, service, *_ = populated
    (ctx.paths.root / "derived" / "thumb.png").write_bytes(b"x")
    (ctx.paths.root / "logs" / "gearinspect.log").write_text("x", encoding="utf-8")
    manifest = json.loads((service.create_backup().path / "manifest.json").read_text(encoding="utf-8"))
    tops = {e["path"].split("/")[0] for e in manifest["files"]}
    assert tops <= {"database", "documents", "settings"}


# -- active data folder (location file) ----------------------------------------------------------------------


def test_location_file_switches_only_to_a_folder_with_a_database(tmp_path, monkeypatch):
    monkeypatch.delenv(config.DATA_DIR_ENV, raising=False)
    restored = tmp_path / "restored"
    with pytest.raises(ValueError):
        config.set_active_data_root(restored)  # no database there
    (restored / "database").mkdir(parents=True)
    (restored / "database" / "inspection.db").write_bytes(b"")
    written = config.set_active_data_root(restored)
    assert written == config.location_file() and config.resolve_data_root() == restored.resolve()
    assert config.resolve_data_root(tmp_path / "cli") == (tmp_path / "cli").resolve()  # explicit wins
    monkeypatch.setenv(config.DATA_DIR_ENV, str(tmp_path / "env"))
    assert config.resolve_data_root() == (tmp_path / "env").resolve()  # environment wins
    monkeypatch.delenv(config.DATA_DIR_ENV)
    shutil.rmtree(restored)
    assert config.resolve_data_root() == config.default_data_root()  # unusable entry ignored
    config.location_file().write_text("{not json", encoding="utf-8")
    assert config.resolve_data_root() == config.default_data_root()
    config.set_active_data_root(None)
    assert not config.location_file().exists()


# -- UI ------------------------------------------------------------------------------------------------------


@pytest.fixture
def qapp():
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    if not os.environ.get("QT_QPA_PLATFORM"):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _wait(task, qapp):
    assert task is not None
    task.wait()
    qapp.processEvents()


def test_settings_backup_restore_and_activate_flow(populated, qapp):
    from gearinspect.localization import Translator
    from gearinspect.ui.main_window import SettingsPage

    ctx, service, *_ = populated
    page = SettingsPage(Translator("tr"), str(ctx.paths.root), "x", service)
    try:
        page.retranslate()
        page.show_category("data")  # 05L: backup is under "Data storage"
        assert page.backup_group.isVisibleTo(page) and not page.activate_button.isVisibleTo(page)
        _wait(page.start_backup(), qapp)
        assert page.backup_status.text().startswith("Yedek alındı ve doğrulandı")
        backup = next((ctx.paths.root / "backups").glob("full_*"))
        _wait(page.verify_folder(backup), qapp)
        assert page.backup_status.text().startswith("Yedek doğrulandı: ") and "3 analiz" in page.backup_status.text()
        _wait(page.restore_folder(backup), qapp)
        assert "Etkin veri klasörü değiştirilmedi" in page.backup_status.text()
        assert page.activate_button.isVisibleTo(page) and not config.location_file().exists()
        assert page.activate_restored(ask=False)
        assert config.resolve_data_root() == page._restored.resolve()
        assert page.default_folder_button.isVisibleTo(page)
        assert page.use_default_folder() and not config.location_file().exists()
    finally:
        page.wait_for_tasks()


def test_settings_reports_a_damaged_backup(populated, qapp, tmp_path):
    from gearinspect.localization import Translator
    from gearinspect.ui.main_window import SettingsPage

    ctx, service, *_ = populated
    page = SettingsPage(Translator("en"), str(ctx.paths.root), "x", service)
    try:
        page.retranslate()
        bad = tmp_path / "bad"
        bad.mkdir()
        _wait(page.verify_folder(bad), qapp)
        assert page.backup_status.text().startswith("Backup could not be verified (1 problems)")
        _wait(page.restore_folder(bad), qapp)
        assert "nothing was copied" in page.backup_status.text()
        assert not page.activate_button.isVisibleTo(page)
    finally:
        page.wait_for_tasks()


def test_analyses_list_shows_part_link_state(populated, qapp):
    from gearinspect.localization import Translator
    from gearinspect.ui.history import RUN_COLUMNS, HistoryPage

    ctx, service, first, corrected, other = populated
    page = HistoryPage(Translator("tr"), service)
    column = RUN_COLUMNS.index("history.col.part")
    page.set_runs(service.recent_runs())
    texts = {page.runs_table.item(i, column).text() for i in range(page.runs_table.rowCount())}
    assert texts == {"parçaya bağlanmamış"}
    part = service.parts.create_part("SYN-UI-7", created_by="Synthetic Tester")
    rev = service.parts.add_revision(part.id, "C", author="Synthetic Tester")
    service.parts.link_run(str(first.id), part.id, revision_id=rev.id, author="Synthetic Tester")
    page.set_runs(service.recent_runs())
    texts = sorted(page.runs_table.item(i, column).text() for i in range(page.runs_table.rowCount()))
    assert texts == ["SYN-UI-7 · Rev. C", "SYN-UI-7 · Rev. C", "parçaya bağlanmamış"]
