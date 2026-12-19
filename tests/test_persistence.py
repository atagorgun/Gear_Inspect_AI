"""SQLite persistence and migration (S1 subset). Uses a temporary test DB only."""

import hashlib
from datetime import datetime, timezone

import pytest
from conftest import SYNTHETIC_DOC_ID, obs
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError, OperationalError

from gearinspect.app.config import SUBDIRECTORIES, DataPaths
from gearinspect.app.services import AnalysisService, create_context
from gearinspect.domain.engine import analyze_report_limits
from gearinspect.domain.enums import DeviceVerdict, SourceKind
from gearinspect.domain.models import NOMINAL_ONLY_POLICY, CoverageSpec, Document
from gearinspect.domain.serialization import to_jsonable
from gearinspect.persistence.database import current_revision, head_revision, open_database
from gearinspect.persistence.repository import Repository
from gearinspect.persistence.schema import metadata


@pytest.fixture
def engine(tmp_path):
    eng = open_database(tmp_path / "database" / "test.db")
    yield eng
    eng.dispose()  # release the file (Windows keeps open SQLite files locked)


def _document(content: bytes = b"synthetic") -> Document:
    return Document(
        id=SYNTHETIC_DOC_ID,
        sha256=hashlib.sha256(content).hexdigest(),
        original_name="synthetic.txt",
        media_type="text/plain",
        size_bytes=len(content),
        source_kind=SourceKind.SYNTHETIC,
        import_time=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


def _run(parent=None):
    return analyze_report_limits(
        [obs("12"), obs("8", parameter="F_BETA")],
        policy=NOMINAL_ONLY_POLICY,
        coverage=CoverageSpec(mandatory_parameters=frozenset({"F_ALPHA"}), coverage_verified=True),
        device_verdict=DeviceVerdict.NOK,
        is_synthetic=True,
        parent_run_id=parent,
    )


def test_migration_creates_schema_matching_metadata(engine):
    assert current_revision(engine) == head_revision() == "0008_reference_archive"
    insp = inspect(engine)
    for table in metadata.tables.values():
        assert table.name in insp.get_table_names()
        assert {c["name"] for c in insp.get_columns(table.name)} == {c.name for c in table.columns}


def test_migration_is_idempotent(tmp_path):
    db = tmp_path / "x.db"
    open_database(db).dispose()
    engine = open_database(db)  # second start must not fail or duplicate
    assert current_revision(engine) == head_revision()
    engine.dispose()


def test_foreign_keys_enabled(engine):
    with engine.connect() as conn:
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1


def test_run_snapshot_roundtrip(engine):
    repo = Repository(engine)
    run = _run()
    repo.save_run(run)
    stored = repo.get_run_snapshot(run.id)
    assert stored == to_jsonable(run)
    assert stored["observations"][0]["value"]["value"] == "0.012"  # Decimal as TEXT
    [summary] = repo.list_runs()
    assert summary.program_verdict == "NOK"
    assert summary.device_verdict == "NOK"
    assert summary.human_disposition == "PENDING"
    assert summary.is_synthetic and summary.result_count == 2


def test_runs_and_results_are_append_only(engine):
    repo = Repository(engine)
    run = _run()
    repo.save_run(run)
    for statement in (
        "UPDATE analysis_runs SET program_verdict='OK'",
        "DELETE FROM analysis_runs",
        "UPDATE analysis_results SET verdict='OK'",
        "DELETE FROM analysis_results",
    ):
        with pytest.raises((OperationalError, IntegrityError)):
            with engine.begin() as conn:
                conn.execute(text(statement))
    assert repo.get_run_snapshot(run.id)["scoped_verdict"]["verdict"] == "NOK"


def test_reanalysis_creates_new_linked_run(engine):
    repo = Repository(engine)
    first = _run()
    repo.save_run(first)
    second = _run(parent=first.id)
    repo.save_run(second)
    assert repo.get_run_snapshot(second.id)["parent_run_id"] == str(first.id)
    assert repo.get_run_snapshot(first.id) == to_jsonable(first)  # original unchanged
    assert len(repo.list_runs()) == 2


def test_parent_run_foreign_key_enforced(engine):
    import uuid

    with pytest.raises(IntegrityError):
        Repository(engine).save_run(_run(parent=uuid.uuid4()))


def test_document_hash_unique(engine):
    repo = Repository(engine)
    repo.add_document(_document())
    assert repo.find_document_by_sha256(_document().sha256)["source_kind"] == "SYNTHETIC"
    with pytest.raises(IntegrityError):
        repo.add_document(_document())


def test_data_directory_layout_and_demo_service(tmp_path):
    root = tmp_path / "Veri Klasörü"  # non-ASCII path with space (Windows usernames)
    ctx = create_context(DataPaths(root))
    for name in SUBDIRECTORIES:
        assert (root / name).is_dir()
    assert ctx.paths.database_file.is_file()
    service = AnalysisService(ctx.repository)
    run1 = service.run_synthetic_demo()
    run2 = service.run_synthetic_demo()  # same synthetic document reused, new run
    assert run1.is_synthetic and run1.document_id == run2.document_id
    assert run1.scoped_verdict.verdict.value == "NOK"
    assert "INCOMPLETE_COVERAGE" in service.run_snapshot(str(run1.id))["scoped_verdict"]["reason_codes"]
    assert len(service.recent_runs()) == 2
    ctx.engine.dispose()


def test_upgrade_from_s1_database_keeps_runs(tmp_path):
    """A database created by S1 (revision 0001) upgrades in place without data loss."""
    from alembic import command

    from gearinspect.persistence.database import _alembic_config, create_sqlite_engine

    db = tmp_path / "s1.db"
    engine = create_sqlite_engine(db)
    cfg = _alembic_config()
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0001_initial")
    run = _run()
    Repository(engine).save_run(run)
    engine.dispose()

    upgraded = open_database(db)
    assert current_revision(upgraded) == head_revision()
    assert Repository(upgraded).get_run_snapshot(run.id) == to_jsonable(run)
    assert "corrections" in inspect(upgraded).get_table_names()
    upgraded.dispose()
