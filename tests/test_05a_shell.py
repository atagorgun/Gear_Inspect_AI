"""05A: design system and application shell (offscreen; SYNTHETIC data only)."""

import os
import re
from pathlib import Path

import pytest

if not os.environ.get("QT_QPA_PLATFORM"):
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from gearinspect.app.disk_usage import folder_usage, format_bytes  # noqa: E402
from gearinspect.localization import Translator  # noqa: E402
from gearinspect.parsers.drawing_gear import READER_VERSION as DRAWING_VERSION  # noqa: E402
from gearinspect.parsers.gleason_gama import PARSER_VERSION as GLEASON_VERSION  # noqa: E402
from gearinspect.parsers.klingelnberg import PARSER_VERSION as KLN_VERSION  # noqa: E402
from gearinspect.ui import main_window as mw  # noqa: E402
from gearinspect.ui.svg_icons import ICON_NAMES, icon, svg_source  # noqa: E402
from gearinspect.ui.theme import THEMES, build_qss, tokens  # noqa: E402

SRC = Path(__file__).resolve().parents[1] / "src" / "gearinspect"


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def window(qapp, s2_context):
    ctx, service = s2_context
    w = mw.MainWindow(Translator("tr"), service, data_dir=str(ctx.paths.root), schema_version="x")
    w.new_analysis.brand.set_brand("KLINGELNBERG")  # 04D-1: brand chosen first
    w.wait_for_tasks()
    w.settings.wait_for_tasks()
    qapp.processEvents()
    yield w
    w.close()


def _wait(qapp, w):
    w.wait_for_tasks()
    w.settings.wait_for_tasks()
    qapp.processEvents()


# -- sidebar -------------------------------------------------------------------------------


def test_sidebar_lists_only_existing_pages_in_groups(window):
    assert window.nav.count() == window.stack.count() == len(mw.PAGE_KEYS)
    assert {e.group for e in mw.NAV_ENTRIES if e.group} == set(mw.NAV_GROUPS)
    assert [lbl.text() for lbl in window.nav.group_labels.values()] == ["ANALİZ", "PARÇALAR", "VERİ"]
    for row in range(window.nav.count()):
        window.nav.item(row).click()
        assert window.stack.currentIndex() == row == window.nav.currentRow()
        assert window.header.title.text() == window.nav.item(row).text()
        assert not window.nav.item(row).icon().isNull()


def test_sidebar_collapses_to_icons_and_keeps_labels(window):
    t = tokens()
    assert window.nav.width() == t.nav_width and not window.nav.collapsed
    window.nav.toggle.click()
    assert window.nav.collapsed and window.nav.width() == t.nav_width_collapsed
    assert all(b.toolButtonStyle().name == "ToolButtonIconOnly" for b in window.nav.buttons)
    assert all(b.toolTip() == b.text() and b.text() for b in window.nav.buttons)  # names stay as tooltips
    assert all(not lbl.isVisibleTo(window.nav) for lbl in window.nav.group_labels.values())
    window.nav.set_collapsed(False)
    assert window.nav.width() == t.nav_width


def test_keyboard_shortcuts_and_arrow_keys(window):
    keys = {s.key().toString(): s for s in window._shortcuts}
    assert {"Ctrl+1", "Ctrl+2", "Ctrl+3", "Ctrl+4", "Ctrl+5", "Ctrl+N", "Ctrl+B"} <= set(keys)
    keys["Ctrl+3"].activated.emit()
    assert window.stack.currentIndex() == mw.HISTORY
    keys["Ctrl+N"].activated.emit()
    assert window.stack.currentIndex() == mw.NEW_ANALYSIS
    keys["Ctrl+B"].activated.emit()
    assert window.nav.collapsed
    keys["Ctrl+B"].activated.emit()
    assert not window.nav.collapsed
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent

    window.nav.setCurrentRow(mw.HOME)
    window.nav.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier))
    assert window.nav.currentRow() == mw.NEW_ANALYSIS
    window.nav.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Up, Qt.KeyboardModifier.NoModifier))
    assert window.nav.currentRow() == mw.HOME
    assert all(b.focusPolicy() == Qt.FocusPolicy.StrongFocus for b in window.nav.buttons)


# -- language, header, status bar -----------------------------------------------------------


def test_language_switch_is_instant_everywhere(window):
    window.nav.setCurrentRow(mw.LIBRARY)
    assert window.header.title.text() == "Standartlar ve Dokümanlar"
    assert window.readers_label.text() == "Okuyucular: ADAY"
    assert window.offline_label.text() == "Çevrimdışı"
    window.set_language("en")
    assert window.header.title.text() == "Standards and documents"
    assert [lbl.text() for lbl in window.nav.group_labels.values()] == ["ANALYSIS", "PARTS", "DATA"]
    assert window.readers_label.text() == "Readers: CANDIDATE"
    assert window.offline_label.text() == "Offline"
    assert window.home.new_button.text() == "New analysis"
    assert window.home.tile_review.caption.text() == "Need review"
    assert window.header.job.text() == "No job running"
    window.set_language("tr")
    assert window.header.job.text() == "Çalışan iş yok"
    assert window.stack.currentIndex() == mw.LIBRARY  # page kept


def test_status_bar_shows_reader_versions_from_the_readers(window):
    tip = window.readers_label.toolTip()
    for version in (KLN_VERSION, GLEASON_VERSION, DRAWING_VERSION):
        assert version in tip and "candidate" in version  # statuses are read, not changed
    assert "doğrulanmış değildir" in tip


def test_ocr_state_is_checked_in_background(window):
    # The test service has no OCR program configured: shown as not available, never as ready.
    assert window.ocr_label.text() == "OCR: kullanılamıyor"
    assert window.settings._ocr_checked


# -- home dashboard ---------------------------------------------------------------------------


def test_home_shows_candidate_warning_and_settings_disk_use(window, qapp):
    assert "ADAY" in window.home.candidate_warning.text()
    assert window.home.candidate_warning.isVisibleTo(window.home)  # never only in a tool tip
    _wait(qapp, window)
    # 05L: the data folder use moved from Home to Settings
    assert window.settings.data_folder.disk_label.text().startswith("Toplam ")
    assert "database" in window.settings.data_folder.disk_label.text()


def test_recent_and_pending_runs_open_the_analysis(window, qapp, s2_context, write_report):
    ctx, service = s2_context
    run = service.analyze_pdf(write_report("disagreement", "tr")).run
    assert run.scoped_verdict.verdict.value == "REVIEW_REQUIRED"
    window.refresh_runs()
    assert window.home.recent_table.rowCount() == 1
    assert window.home.recent_table.item(0, 1).text() == "SENTETİK"
    assert window.home.recent_table.item(0, 2).text() == "İNCELEME GEREKLİ"
    assert "İnceleme bekleyen: 1" in window.home.pending_counts.text()
    assert window.home.tile_review.value.text() == "1" and window.home.tile_runs.value.text() == "1"
    assert window.home.tile_review.property("tone") == "warning"
    assert window.home.pending_list.count() == 1
    entry = window.home.pending_list.item(0)
    window.home.pending_list.itemActivated.emit(entry)
    assert window.stack.currentIndex() == mw.HISTORY
    assert window.history._selected_id == str(run.id)


def test_open_items_count_only_the_latest_run_of_a_chain(s2_context, write_report):
    ctx, service = s2_context
    run = service.analyze_pdf(write_report("nok", "en")).run
    service.correct_value(str(run.id), run.observations[0].id, raw_value="9,6", raw_unit="µm",
                          decimal_separator=",", author="Synthetic Tester", reason="re-read")
    items = service.open_items()
    assert items.total_runs == 2 and items.latest_runs == 1 and items.synthetic_latest == 1
    missing = service.analyze_pdf(write_report("missing", "en")).run
    assert missing.scoped_verdict.verdict.value == "INSUFFICIENT_DATA"
    items = service.open_items()
    assert items.insufficient_data == 1 and [p.id for p in items.pending] == [str(missing.id)]


def test_dropped_pdf_is_selected_on_new_analysis_without_starting(window, write_report, tmp_path):
    first, second = write_report("ok", "tr"), write_report("nok", "tr")
    window.open_files([first])
    assert window.stack.currentIndex() == mw.NEW_ANALYSIS
    assert window.new_analysis.current_file == first and not window.new_analysis.running
    # 05F: several files go to the batch queue; nothing starts by itself
    window.open_files([first, second])
    assert window.new_analysis.current_file == first and not window.new_analysis.running
    assert [i.path for i in window.new_analysis.batch.items] == [first, second]
    assert not window.new_analysis.batch.running
    assert window.new_analysis.result_label.text() == Translator("tr").t("new.added_to_queue")


def test_header_follows_the_job(window, qapp, write_report):
    window.new_analysis.start_analysis(write_report("ok", "tr"))
    assert window.header.job.text().startswith("Analiz:")
    assert window.header.job.property("running") == "true"
    window.new_analysis.wait_for_job()
    for _ in range(50):
        qapp.processEvents()
        if not window.new_analysis.running:
            break
    assert window.header.job.text() == "Çalışan iş yok"
    window.wait_for_tasks()


# -- layout -------------------------------------------------------------------------------------


@pytest.fixture
def long_path_window(qapp, tmp_path):
    """Data folder with a long path (as on Windows CI or a deep install folder)."""
    from gearinspect.app.config import DataPaths
    from gearinspect.app.services import AnalysisService, create_context

    ctx = create_context(DataPaths(tmp_path / ("very_long_folder_name_" * 8) / "GearInspectAI_Data"))
    w = mw.MainWindow(Translator("tr"), AnalysisService(ctx.repository, ctx.paths),
                      data_dir=str(ctx.paths.root), schema_version="x")
    w.new_analysis.brand.set_brand("KLINGELNBERG")  # 04D-1: brand chosen first
    yield w
    w.close()
    ctx.engine.dispose()


# 05L: 1280 x 720 is also 1920 x 1080 at 150 % Windows display scaling, 1536 x 864 the same at 125 %
@pytest.mark.parametrize("size", [(1280, 720), (1366, 768), (1536, 864), (1920, 1080)])
def test_every_page_fits_common_screens(long_path_window, qapp, size):
    window = long_path_window
    assert len(window.settings.data_dir_value.text()) > 150
    assert window.settings.data_dir_value.toolTip() == window.settings.data_dir_value.text()
    usable = (size[0], size[1] - 40)  # Windows taskbar
    window.resize(*usable)
    window.show()
    for language, collapsed in (("tr", False), ("en", False), ("tr", True)):
        window.set_language(language)
        window.nav.set_collapsed(collapsed)
        for row in range(window.nav.count()):
            window.nav.setCurrentRow(row)
            qapp.processEvents()
            page = window.stack.currentWidget()
            # Measured per part (QMainWindow.minimumSizeHint is updated one event late).
            width = window.nav.width() + max(page.minimumSizeHint().width(), window.header.minimumSizeHint().width())
            height = (window.header.minimumSizeHint().height() + page.minimumSizeHint().height()
                      + window.statusBar().minimumSizeHint().height())
            widest = sorted(((c.minimumSizeHint().width(), type(c).__name__,
                              c.text()[:25] if hasattr(c, "text") and callable(c.text) else "")
                             for c in page.findChildren(QtWidgets.QWidget)), reverse=True)[:6]
            assert width <= usable[0] and height <= usable[1], (language, collapsed, row, width, height, widest)
        assert window.statusBar().minimumSizeHint().width() <= usable[0]
    assert window.minimumWidth() <= 1366


# -- theme and icons ------------------------------------------------------------------------------


def test_theme_tokens_build_a_complete_style_sheet():
    for t in THEMES.values():
        qss = build_qss(t)
        assert "{" in qss and qss.count("{") == qss.count("}")
        assert "None" not in qss
    colours = [v for k, v in vars(tokens()).items() if isinstance(v, str) and k != "name"]
    assert all(re.fullmatch(r"#[0-9a-f]{6}", c) for c in colours)


def test_no_literal_colours_outside_the_theme():
    for path in (SRC / "ui").glob("*.py"):
        if path.name == "theme.py":
            continue
        assert "setStyleSheet(" not in path.read_text(encoding="utf-8"), path.name


def test_icons_are_bundled_with_licence(qapp):
    for name in ICON_NAMES:
        assert svg_source(name), name
        assert not icon(name, "#000000").isNull(), name
    assert icon("does-not-exist", "#000000").isNull()
    licence = (SRC / "ui" / "icons" / "LICENSE-lucide.txt").read_text(encoding="utf-8")
    assert "ISC License" in licence
    assert sorted(p.stem for p in (SRC / "ui" / "icons").glob("*.svg")) == sorted(ICON_NAMES)


# -- disk use ---------------------------------------------------------------------------------------


def test_folder_usage_counts_files_per_top_folder(tmp_path):
    (tmp_path / "documents" / "ab").mkdir(parents=True)
    (tmp_path / "documents" / "ab" / "x.bin").write_bytes(b"1" * 300)
    (tmp_path / "database").mkdir()
    (tmp_path / "database" / "inspection.db").write_bytes(b"2" * 100)
    (tmp_path / "top.txt").write_bytes(b"3")
    usage = folder_usage(tmp_path)
    assert usage.total_bytes == 401 and usage.files == 3 and usage.unreadable == 0
    assert usage.by_folder == (("documents", 300), ("database", 100), (".", 1))
    assert folder_usage(tmp_path / "missing").total_bytes == 0


def test_format_bytes():
    assert format_bytes(0, True) == "0 B"
    assert format_bytes(1536, True) == "1,5 KB"
    assert format_bytes(1536, False) == "1.5 KB"
    assert format_bytes(5 * 1024 ** 3, False) == "5.0 GB"
