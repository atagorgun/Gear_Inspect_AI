"""Offscreen bilingual smoke test of the Qt shell (no display required)."""

import os

import pytest

if not os.environ.get("QT_QPA_PLATFORM"):
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from gearinspect.app.config import DataPaths  # noqa: E402
from gearinspect.app.services import AnalysisService, create_context  # noqa: E402
from gearinspect.localization import Translator  # noqa: E402
from gearinspect.ui.main_window import MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def window(qapp, tmp_path):
    ctx = create_context(DataPaths(tmp_path / "data"))
    w = MainWindow(Translator("tr"), AnalysisService(ctx.repository),
                   data_dir=str(ctx.paths.root), schema_version="0001_initial")
    yield w
    w.close()
    ctx.engine.dispose()


def _nav(w):
    return [w.nav.item(i).text() for i in range(w.nav.count())]


def test_navigation_and_default_turkish(window):
    assert _nav(window) == ["Ana sayfa", "Yeni analiz", "Analizler", "Asistan", "Parça kütüphanesi", "Teknik resimler", "Standartlar ve Dokümanlar", "Referans veri arşivi", "Ayarlar"]
    for i in range(5):
        window.nav.setCurrentRow(i)
        assert window.stack.currentIndex() == i


def test_unsupported_actions_are_disabled(window):
    page = window.new_analysis
    # PDF selection works; the drawing is optional (S4) and the start button waits for a chosen file.
    assert page.select_pdf.isEnabled()
    assert page.add_drawing.isEnabled() and page.add_drawing.toolTip()
    assert not page.clear_drawing.isEnabled()
    assert not page.start.isEnabled()


def test_language_switch_keeps_state(window):
    window.nav.setCurrentRow(2)
    window.run_demo()
    window.history.runs_table.selectRow(0)
    before_rows = window.history.results_table.rowCount()
    assert before_rows == 4
    window.settings.language_combo.setCurrentIndex(1)  # English
    assert _nav(window) == ["Home", "New analysis", "Analyses", "Assistant", "Parts library", "Drawings", "Standards and documents", "Reference data", "Settings"]
    assert window.stack.currentIndex() == 2
    assert window.history.results_table.rowCount() == before_rows
    assert "SYNTHETIC" in window.history.summary.text()
    assert window.windowTitle().startswith("GearInspect AI")
    window.set_language("tr")
    assert "SENTETİK" in window.history.summary.text()


def test_demo_is_marked_synthetic_and_listed(window):
    window.run_demo()
    assert window.home.recent_table.rowCount() == 1
    assert window.home.recent_table.item(0, 1).text() == "SENTETİK"
    # 05L: the demo button and its warning moved to Settings
    assert "SENTETİK DEMO" in window.settings.data_folder.demo_warning.text()
    assert "Sentetik demo analizi kaydedildi" in window.settings.data_folder.message.text()
    assert window.history.runs_table.item(0, 1).text() == "SENTETİK"
