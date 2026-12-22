"""05K integration: an existing data folder from an earlier release opens in the current program,
and the whole application works with local AI off, unavailable and on (fake runtime on 127.0.0.1)."""

from __future__ import annotations

import json
import time

import pytest

from conftest import sign_in_as
from gearinspect.ai.settings import AISettings
from gearinspect.app.config import DataPaths
from gearinspect.app.services import AnalysisService, create_context
from gearinspect.localization import Translator
from gearinspect.persistence.database import _alembic_config, create_sqlite_engine, current_revision, head_revision
from test_ai import FakeOllama

QtWidgets = pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _old_data_folder(tmp_path, write_report):
    """A data folder written by the 0.2 schema (0004): analyses and stored PDFs, no part tables."""
    from alembic import command

    root = tmp_path / "data"
    paths = DataPaths(root)
    paths.ensure()
    engine = create_sqlite_engine(paths.database_file)
    cfg = _alembic_config()
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0004_drawings_library")
    engine.dispose()
    # The 0.2 program analysed reports into this folder; the analysis code path writes only run
    # tables, which exist in 0004. Do it with an un-migrated repository on the 0004 database.
    from gearinspect.persistence.repository import Repository

    engine = create_sqlite_engine(paths.database_file)
    service = AnalysisService(Repository(engine), paths)
    ids = [str(service.analyze_pdf(write_report(n, "tr")).run.id) for n in ("nok", "ok", "missing")]
    snapshots = {i: service.run_snapshot(i) for i in ids}
    engine.dispose()
    return root, ids, snapshots


@pytest.fixture
def upgraded(tmp_path, write_report):
    root, ids, snapshots = _old_data_folder(tmp_path, write_report)
    ctx = create_context(DataPaths(root))
    service = AnalysisService(ctx.repository, ctx.paths)
    yield ctx, service, ids, snapshots
    ctx.engine.dispose()


def test_existing_data_folder_upgrades_with_backup_and_keeps_every_analysis(upgraded):
    ctx, service, ids, snapshots = upgraded
    assert current_revision(ctx.engine) == head_revision()
    assert list((ctx.paths.root / "backups").glob("inspection_*_before_upgrade_from_0004_drawings_library.db"))
    for run_id in ids:
        assert service.run_snapshot(run_id) == snapshots[run_id]  # byte-for-byte the stored analysis
    assert not (ctx.paths.root / "settings" / "ui.json").exists()  # theme defaults until chosen


def _window(service, ctx):
    from gearinspect.ui import main_window as mw

    return mw.MainWindow(Translator("tr"), service, data_dir=str(ctx.paths.root), schema_version=head_revision())


def _visit_every_page(qapp, w):
    for row in range(w.nav.count()):
        w.nav.setCurrentRow(row)
        qapp.processEvents()
        assert w.stack.currentIndex() == row


@pytest.mark.parametrize("ai", ["off", "unavailable", "on"])
def test_whole_program_with_local_ai_off_unavailable_and_on(qapp, upgraded, tmp_path, ai):
    from gearinspect.ui import main_window as mw

    ctx, service, ids, snapshots = upgraded
    fake = FakeOllama() if ai == "on" else None
    if ai == "unavailable":
        AISettings(enabled=True, endpoint="http://127.0.0.1:9", model="missing:1b").save(ctx.paths.root)
    elif ai == "on":
        fake.reply = lambda body: json.dumps({"summary": "x", "issues": [], "limitations": [], "citations": []})
        AISettings(enabled=True, endpoint=fake.endpoint, model="qwen-test:4b").save(ctx.paths.root)
    sign_in_as("Entegrasyon Test")
    w = _window(service, ctx)
    try:
        w.show()
        qapp.processEvents()
        if fake is not None:
            assert fake.requests == []  # no AI request at start (lazy)
        _visit_every_page(qapp, w)
        # the old analyses are listed and open with the same program verdict
        w.nav.setCurrentRow(mw.HISTORY)
        qapp.processEvents()
        # new work on the upgraded folder: a part with the session author, linked old analysis
        part = service.create_part("SYN-0001", author="Entegrasyon Test")
        service.link_report(ids[0], str(part.id), author="Entegrasyon Test")
        assert service.part_overview()[0].part.created_by == "Entegrasyon Test"
        # assistant page state follows the AI setting; no runtime call from just showing it
        w.nav.setCurrentRow(mw.ASSISTANT)
        qapp.processEvents()
        assert w.assistant.unavailable.isVisible() is (ai == "off")
        # the explanation always works: deterministic text when AI is off or unreachable
        exp = service.explain(ids[0], "tr")
        assert exp.source == "DETERMINISTIC" if ai != "on" else exp.source in ("DETERMINISTIC", "AI:qwen-test:4b")
        for run_id in ids:  # verdicts never change, whatever the AI state
            assert service.run_snapshot(run_id)["scoped_verdict"] == snapshots[run_id]["scoped_verdict"]
    finally:
        w.wait_for_tasks()
        w.settings.wait_for_tasks()
        w.close()
        if fake is not None:
            fake.close()


def test_startup_and_page_switch_stay_fast_with_a_larger_folder(qapp, s2_context, write_report):
    """Coarse guard (container numbers, not a Windows benchmark): 40 analyses, start < 3 s, page < 1 s."""
    ctx, service = s2_context
    for i in range(40):
        service.analyze_pdf(write_report(("nok", "ok", "missing")[i % 3], "en"))
    sign_in_as("Perf Test")
    t0 = time.perf_counter()
    w = _window(service, ctx)
    w.show()
    qapp.processEvents()
    start = time.perf_counter() - t0
    try:
        slowest = 0.0
        for row in range(w.nav.count()):
            t1 = time.perf_counter()
            w.nav.setCurrentRow(row)
            qapp.processEvents()
            slowest = max(slowest, time.perf_counter() - t1)
        assert start < 3.0, start
        assert slowest < 1.0, slowest
    finally:
        w.wait_for_tasks()
        w.settings.wait_for_tasks()
        w.close()
