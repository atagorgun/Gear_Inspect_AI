"""Packaging support: version/build info, data safety across versions, self-test."""

from __future__ import annotations

import json
import shutil
import sqlite3

import pytest

from gearinspect import __version__
from gearinspect.app import runtime


def test_version_single_source():
    from importlib.metadata import version

    assert version("gearinspect") == __version__
    assert runtime.version_text().startswith(__version__)


def test_version_text_uses_build_info(monkeypatch):
    runtime.build_info.cache_clear()
    monkeypatch.setattr(runtime, "build_info",
                        lambda: {"build_number": "42", "commit": "0123456789abcdef", "built_at": "2026-12-16T10:00:00Z"})
    assert runtime.version_text() == f"{__version__} (build 42, 0123456, 2026-12-16)"
    monkeypatch.setattr(runtime, "build_info", lambda: {})
    assert runtime.version_text() == f"{__version__} (dev)"


def test_source_checkout_resources():
    assert not runtime.is_frozen()
    assert runtime.examples_dir() is not None and (runtime.examples_dir() / "README.md").is_file()


def test_data_folder_is_outside_install_folder(monkeypatch, tmp_path):
    from gearinspect.app import config

    monkeypatch.setattr(config.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    monkeypatch.delenv(config.DATA_DIR_ENV, raising=False)
    root = config.resolve_data_root(None)
    assert root == tmp_path / "Local" / "GearInspectAI" / "GearInspectAI_Data"
    assert runtime.install_dir() not in root.parents


# -- database safety across versions -------------------------------------------------


def _s1_database(path):
    from alembic import command

    from gearinspect.persistence.database import _alembic_config, create_sqlite_engine

    engine = create_sqlite_engine(path)
    cfg = _alembic_config()
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0001_initial")
    engine.dispose()


def test_upgrade_makes_backup_first(tmp_path):
    from gearinspect.persistence.database import current_revision, head_revision, open_database

    db = tmp_path / "database" / "inspection.db"
    _s1_database(db)
    engine = open_database(db, tmp_path / "backups")
    assert current_revision(engine) == head_revision()
    engine.dispose()
    (backup,) = (tmp_path / "backups").glob("*.db")
    assert "before_upgrade_from_0001_initial" in backup.name
    with sqlite3.connect(backup) as conn:
        assert conn.execute("select version_num from alembic_version").fetchone() == ("0001_initial",)
    # Opening again at head: no further backup.
    open_database(db, tmp_path / "backups").dispose()
    assert len(list((tmp_path / "backups").glob("*.db"))) == 1


def test_new_database_needs_no_backup(tmp_path):
    from gearinspect.persistence.database import open_database

    open_database(tmp_path / "database" / "inspection.db", tmp_path / "backups").dispose()
    assert not (tmp_path / "backups").exists() or not list((tmp_path / "backups").iterdir())


def test_database_from_newer_version_is_refused_untouched(tmp_path):
    from gearinspect.persistence.database import DatabaseVersionError, open_database

    db = tmp_path / "database" / "inspection.db"
    open_database(db).dispose()
    with sqlite3.connect(db) as conn:
        conn.execute("update alembic_version set version_num = '9999_future'")
    before = db.read_bytes()
    with pytest.raises(DatabaseVersionError) as err:
        open_database(db, tmp_path / "backups")
    assert err.value.revision == "9999_future"
    assert db.read_bytes() == before


def test_app_reports_newer_database_without_changing_it(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    from gearinspect.app import bootstrap
    from gearinspect.app.config import DataPaths
    from gearinspect.app.services import create_context

    ctx = create_context(DataPaths(tmp_path / "d"))
    db = ctx.paths.database_file
    ctx.engine.dispose()
    with sqlite3.connect(db) as conn:
        conn.execute("update alembic_version set version_num = '9999_future'")
    before = db.read_bytes()
    shown = []
    monkeypatch.setattr(bootstrap, "_startup_error", lambda tr, text: shown.append(text))
    assert bootstrap.main(["--data-dir", str(tmp_path / "d")]) == 3
    assert shown and "9999_future" in shown[0] and db.read_bytes() == before


def test_existing_records_survive_reinstall(tmp_path, write_report):
    """Simulate: version N stores a run, the program folder is replaced, version N+1 opens the data."""
    from gearinspect.app.config import DataPaths
    from gearinspect.app.services import AnalysisService, create_context

    data = tmp_path / "LocalAppData" / "GearInspectAI_Data"
    ctx = create_context(DataPaths(data))
    run = AnalysisService(ctx.repository, ctx.paths).analyze_pdf(write_report("nok")).run
    ctx.engine.dispose()
    shutil.rmtree(tmp_path / "LocalAppData" / "GearInspectAI_Data" / "logs", ignore_errors=True)
    ctx2 = create_context(DataPaths(data))
    assert ctx2.repository.get_run(run.id) == run
    ctx2.engine.dispose()


# -- self-test ----------------------------------------------------------------------


def test_self_test_passes_and_writes_report(tmp_path, capsys):
    pytest.importorskip("PySide6")
    from gearinspect.app.bootstrap import main

    report_file = tmp_path / "report.json"
    assert main(["--self-test", "--report", str(report_file)]) == 0
    report = json.loads(report_file.read_text(encoding="utf-8"))
    assert report["ok"] is True and report["blocked_network_attempts"] == []
    names = [c["name"] for c in report["checks"]]
    assert names == ["resources", "database", "examples", "page_rendering", "correction", "excel_export", "ocr",
                     "explanation", "drawings", "library", "standard_rules", "ai_servers", "gui"]
    assert all(c["ok"] for c in report["checks"])
    assert "deterministic explanation" in report["checks"][7]["detail"]
    assert "SYNTHETIC_REVIEW_REQUIRED_TR.pdf=REVIEW_REQUIRED" in report["checks"][2]["detail"]
    assert report["version"] == __version__


def test_self_test_reports_missing_ocr_without_failing(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    from gearinspect.app import selftest
    from gearinspect.ocr.tesseract import OcrProvider, OcrStatus

    monkeypatch.setattr(OcrProvider, "status", lambda self, refresh=False: OcrStatus(False, reason="OCR_ENGINE_NOT_FOUND"))
    report = selftest.run_self_test(tmp_path / "data")
    check = next(c for c in report.checks if c.name == "ocr")
    assert check.ok and "OCR_ENGINE_NOT_FOUND" in check.detail
    assert report.ok


def test_self_test_fails_when_an_example_is_wrong(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    from gearinspect.app import selftest

    bad = tmp_path / "ex"
    bad.mkdir()
    for p in runtime.examples_dir().glob("*.pdf"):
        shutil.copy(p, bad / p.name)
    shutil.copy(bad / "SYNTHETIC_NOK_EN.pdf", bad / "SYNTHETIC_OK_EN.pdf")  # wrong verdict for its name
    monkeypatch.setattr(selftest.runtime, "examples_dir", lambda: bad)
    report = selftest.run_self_test(tmp_path / "data")
    assert not report.ok
    failed = [c for c in report.checks if not c.ok]
    assert failed[0].name == "examples" and "SYNTHETIC_OK_EN.pdf: expected OK, got NOK" in failed[0].detail


def test_smoke_test_report_file(tmp_path):
    pytest.importorskip("PySide6")
    from gearinspect.app.bootstrap import main

    report = tmp_path / "smoke.txt"
    assert main(["--data-dir", str(tmp_path / "d"), "--smoke-test", "--report", str(report)]) == 0
    text = report.read_text(encoding="utf-8")
    assert "smoke test OK" in text and __version__ in text
    assert (tmp_path / "d" / "logs" / "gearinspect.log").is_file()


def test_window_title_and_settings_show_version(qtbot_free_window):
    w = qtbot_free_window
    assert __version__ in w.windowTitle()
    assert __version__ in w.version_label.text()
    assert __version__ in w.settings.versions.text()
    assert str(runtime.examples_dir()) == w.settings.examples_value.text()


@pytest.fixture
def qtbot_free_window(s2_context):
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from gearinspect.localization import Translator
    from gearinspect.ui.main_window import MainWindow

    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    ctx, service = s2_context
    w = MainWindow(Translator("tr"), service, data_dir=str(ctx.paths.root), schema_version="x")
    yield w
    w.close()
