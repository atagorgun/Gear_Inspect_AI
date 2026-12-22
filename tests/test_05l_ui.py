"""05L: design system, branding, display-only decimal comma and the redesigned pages."""

from __future__ import annotations

import pytest

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtGui import QColor, QPalette  # noqa: E402

from gearinspect.localization import Translator  # noqa: E402
from gearinspect.ui import branding  # noqa: E402
from gearinspect.ui import common  # noqa: E402
from gearinspect.ui.theme import install_app_theme, tokens  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _lightness(colour: QColor) -> float:
    return colour.lightnessF()


# -- design system ----------------------------------------------------------------------------------


def test_app_theme_is_light_even_with_a_dark_system_palette(qapp):
    dark = QPalette()
    for role in (QPalette.ColorRole.Window, QPalette.ColorRole.Base, QPalette.ColorRole.Button):
        dark.setColor(role, QColor("#202020"))
    qapp.setProperty("gearinspectTheme", None)
    qapp.setPalette(dark)
    install_app_theme(qapp)
    palette = qapp.palette()
    for role in (QPalette.ColorRole.Window, QPalette.ColorRole.Base, QPalette.ColorRole.Button,
                 QPalette.ColorRole.ToolTipBase, QPalette.ColorRole.AlternateBase):
        assert _lightness(palette.color(role)) > 0.85, role
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText):
        assert _lightness(palette.color(role)) < 0.25, role
    assert qapp.property("gearinspectStyle") == "fusion"
    assert "QComboBox QAbstractItemView" in qapp.styleSheet() and "QToolTip" in qapp.styleSheet()
    # widgets without a parent (dialogs, pop-ups) get the light palette too
    orphan = QtWidgets.QComboBox()
    assert _lightness(orphan.palette().color(QPalette.ColorRole.Base)) > 0.85
    orphan.deleteLater()


def test_scroll_area_viewports_are_not_left_dark(qapp):
    install_app_theme(qapp)
    area = QtWidgets.QScrollArea()
    area.setWidget(QtWidgets.QLabel("x"))
    area.ensurePolished()
    assert _lightness(area.viewport().palette().color(QPalette.ColorRole.Window)) > 0.85
    area.deleteLater()


# -- branding ------------------------------------------------------------------------------------------


def test_brand_assets_are_local_and_attributed(qapp):
    assert not branding.logo_pixmap(20).isNull()
    for name in branding.PHOTOS:
        pixmap = branding.photo(name)
        assert not pixmap.isNull() and pixmap.width() <= 1600, name
    text = " ".join(branding.attribution_text().split())
    for needed in ("CC BY-SA 4.0", "Ata Barış", "CeeGee", "not an officially approved Baykar product"):
        assert needed in text
    for credit in branding.CREDITS.values():
        assert "CC BY-SA 4.0" in credit
    for language in ("tr", "en"):
        disclaimer = Translator(language).t("brand.disclaimer")
        assert "Baykar" in disclaimer and "GearInspect AI" in disclaimer


# -- decimal comma (display only) -------------------------------------------------------------------


@pytest.fixture
def turkish_numbers():
    before = common.number_language()
    common.set_number_language("tr")
    yield
    common.set_number_language(before)


def test_decimal_comma_is_display_only(turkish_numbers):
    assert common.num("12.5") == "12,5"
    assert common.num("[-0.003 … 0.010] µm") == "[-0,003 … 0,010] µm"
    assert common.num("0.5mm") == "0,5mm"
    for unchanged in ("1.2.3", "v0.3.0", "DRW-001.pdf", "2026-12-22 06:28:54", "12"):
        assert common.num(unchanged) == unchanged
    assert common.um("0.0125") == "12,5"
    common.set_number_language("en")
    assert common.um("0.0125") == "12.5"


def test_tokens_keep_hex_colours():
    t = tokens()
    assert t.brand_red.startswith("#") and t.navy.startswith("#")


# -- Home and New analysis (stage 2) ------------------------------------------------------------------


@pytest.fixture
def window(qapp, s2_context):
    from gearinspect.ui import main_window as mw

    ctx, service = s2_context
    w = mw.MainWindow(Translator("tr"), service, data_dir=str(ctx.paths.root), schema_version="x")
    yield w
    w.wait_for_tasks()
    w.settings.wait_for_tasks()
    w.close()


def test_home_hero_states_independence_and_photo_credit(window):
    home = window.home
    assert "Baykar" in home.brand_note.text() and home.brand_note.isVisibleTo(home)
    assert "CC BY-SA 4.0" in home.credit.text()
    assert home.new_button.objectName() == "hero"
    home.new_button.click()
    assert window.stack.currentWidget() is window.new_analysis
    window.nav.setCurrentRow(0)
    home.tile_runs.clicked.emit()
    assert window.stack.currentWidget() is window.history


def test_new_analysis_tabs_route_single_and_batch_files(window, tmp_path):
    page = window.new_analysis
    one = tmp_path / "a.pdf"
    two = tmp_path / "b.pdf"
    for p in (one, two):
        p.write_bytes(b"%PDF-1.4\n")
    window.open_files([one])
    assert page.tabs.currentIndex() == 0 and page.current_file == one and page.start.isEnabled()
    window.open_files([one, two])
    assert page.tabs.currentIndex() == 1
    assert page.tabs.tabText(1) == "Toplu içe aktarma (2)"
    assert not page.batch.running  # nothing starts by itself
    # the drawing scope note is on the page, not only in a tool tip
    page.tabs.setCurrentIndex(0)
    assert "rapor limitlerinden ayrı" in page.drawing_note.text() and page.drawing_note.isVisibleTo(page)
