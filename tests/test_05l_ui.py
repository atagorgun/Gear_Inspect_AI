"""05L: design system, branding, display-only decimal comma and the redesigned pages."""

from __future__ import annotations

import pytest
from conftest import sign_in_as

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
    # 05M: KIZILELMA photographs (CC BY-SA 4.0 by Ata Barış, CC BY 4.0 by Erişim)
    for needed in ("CC BY-SA 4.0", "CC BY 4.0", "Ata Barış", "Erişim", "not an officially approved Baykar product"):
        assert needed in text
    assert set(branding.CREDITS) == set(branding.PHOTOS)
    for key, credit in branding.CREDITS.items():
        assert "Kızılelma" in credit and branding.PHOTOS[key] in text  # every photo has a full attribution
        licence = credit.rsplit("·", 1)[1].strip()
        assert licence in ("CC BY-SA 4.0", "CC BY 4.0") and licence in text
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
    w.new_analysis.brand.set_brand("KLINGELNBERG")  # 04D-1: brand chosen first
    yield w
    w.wait_for_tasks()
    w.settings.wait_for_tasks()
    w.close()


def test_home_hero_photo_credit_and_independence_note_only_in_about(window):
    home = window.home
    assert not hasattr(home, "brand_note")  # 05L rev 2: the note lives in Settings → About only
    assert all("Baykar ürünü" not in w.text() for w in home.findChildren(QtWidgets.QLabel))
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


# -- Analyses: list / detail and the document viewer (stage 3) -------------------------------------


def _wheel(view, steps: int):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent

    centre = QPointF(view.viewport().width() / 2, view.viewport().height() / 2)
    event = QWheelEvent(centre, view.viewport().mapToGlobal(centre), QPoint(0, 0), QPoint(0, 120 * steps),
                        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    view.wheelEvent(event)


def test_list_detail_keeps_search_filter_sort_and_scroll(window, s2_context, write_report, qapp):
    _ctx, service = s2_context
    ids = [str(service.analyze_pdf(write_report(name, "en")).run.id)
           for name in ("nok", "ok", "nok", "ok", "nok", "ok", "nok", "ok")]
    window.refresh_runs()
    window.resize(1280, 680)
    window.show()
    window.nav.setCurrentRow(2)
    h = window.history
    assert not h.screens.in_detail
    h.sort_by("program", descending=False)
    h.search.setText("report_")
    h.filter_toggle.setChecked(True)
    h.runs_table.setMinimumHeight(0)
    h.runs_table.setFixedHeight(90)
    qapp.processEvents()
    bar = h.runs_table.verticalScrollBar()
    bar.setValue(bar.maximum())
    before = (bar.value(), h.search.text(), h._sort, h.filter_toggle.isChecked())
    assert before[0] > 0
    h.runs_table.selectRow(h.runs_table.rowCount() - 1)
    h.runs_table.cellActivated.emit(h.runs_table.rowCount() - 1, 0)
    assert h.screens.in_detail and h.detail_header.title.full_text() == "SYN-0001"  # P5: the part is the title
    assert "report_" in h.detail_header.subtitle.text()
    h.detail_header.back_button.click()
    assert not h.screens.in_detail
    assert (bar.value(), h.search.text(), h._sort, h.filter_toggle.isChecked()) == before
    # a reload (for example after a correction elsewhere) keeps the list where it was
    window.refresh_runs()
    assert bar.value() == before[0] and h.search.text() == before[1]
    window.open_run(ids[0])  # from elsewhere: straight to the detail screen
    assert h.screens.in_detail and h._selected_id == ids[0]


def test_row_jumps_to_evidence_in_viewer_with_zoom_and_window(window, s2_context, write_report, qapp):
    _ctx, service = s2_context
    run = service.analyze_pdf(write_report("nok", "en")).run
    window.refresh_runs()
    window.resize(1366, 728)
    window.show()
    window.open_run(str(run.id))
    h = window.history
    h.open_selected()
    h.tabs.setCurrentIndex(1)  # P5: measurements beside the document
    qapp.processEvents()
    h.results_table.selectRow(1)
    viewer = h.viewer
    assert viewer.document_id == str(run.document_id) and viewer.page_count >= 1
    assert viewer.highlight_item is not None
    region = viewer.highlight_item.sceneBoundingRect()
    assert viewer.view.mapToScene(viewer.view.viewport().rect()).boundingRect().intersects(region)
    zoom = viewer.zoom
    _wheel(viewer.view, 2)
    assert viewer.zoom > zoom * 1.2
    _wheel(viewer.view, -4)
    assert viewer.zoom < zoom
    viewer.fit_page()
    assert viewer.zoom > 0
    assert viewer.view.dragMode() == viewer.view.DragMode.ScrollHandDrag  # drag to pan
    # the preview can be hidden and shown again
    h.preview_toggle.click()
    assert not h.evidence_panel.isVisible()
    h.preview_toggle.click()
    assert h.evidence_panel.isVisible()
    # the same view in a separate, maximisable window follows the selection
    win = h.open_viewer_window()
    assert win.viewer.document_id == viewer.document_id and win.viewer.highlight_item is not None
    assert win.windowFlags() & win.windowFlags().WindowMaximizeButtonHint
    h.results_table.selectRow(0)
    assert win.viewer.state()[2] == viewer.state()[2]
    win.close()


def test_demo_run_without_stored_file_shows_viewer_state(window, qapp):
    window.run_demo()
    h = window.history
    window.open_run(h.filtered_rows[0].id)
    h.results_table.selectRow(0)
    assert h.viewer.document_id is None
    assert h.viewer.empty.title.text()  # an explanation, not an empty or black area


# -- Parts and Drawings: list / detail (stage 4) ---------------------------------------------------


def test_parts_list_and_detail_screens(window, qapp):
    window.resize(1280, 680)
    window.show()
    window.nav.setCurrentRow(4)
    p = window.parts
    sign_in_as("Synthetic Tester")
    assert p.create_part("SYN-0001") is None
    p.search.setText("SYN")
    assert not p.screens.in_detail and p.list_table.rowCount() == 1
    p.list_table.selectRow(0)
    p.list_table.cellActivated.emit(0, 0)
    assert p.screens.in_detail and p.card_title.text() == "SYN-0001"
    assert [p.tabs.tabText(i) for i in range(p.tabs.count())][4:6] == ["Karşılaştırma", "İstatistikler"]
    p.detail_header.back_button.click()
    assert not p.screens.in_detail and p.search.text() == "SYN"


def test_drawings_detail_viewer_and_link_form_on_demand(window, s2_context, qapp):
    from pathlib import Path

    from PySide6.QtCore import QTimer

    _ctx, service = s2_context
    root = Path(__file__).resolve().parents[1] / "examples" / "drawings"
    service.analyze_pdf(root / "SYNTHETIC_GRADE_TR_REPORT.pdf", drawing=root / "SYNTHETIC_GRADE_TR_DRAWING.pdf")
    window.resize(1366, 728)
    window.show()
    window.nav.setCurrentRow(5)
    d = window.drawings
    d.refresh()
    assert not d.screens.in_detail and not d.link_group.isVisible()
    d.list_table.selectRow(0)
    d.list_table.cellActivated.emit(0, 0)
    assert d.screens.in_detail
    qapp.processEvents()
    assert d.viewer.document_id == d._selected  # the whole drawing, before a value is chosen
    d.tabs.setCurrentIndex(2)
    d.req_table.selectRow(0)
    assert d.viewer.highlight_item is not None
    assert "SYNTHETIC_GRADE_TR_DRAWING.pdf" in d.detail_header.title.text()
    # the part link form opens only when asked for
    seen = []
    QTimer.singleShot(0, lambda: (seen.append(d.link_group.isVisible()), d.link_dialog.accept()))
    d.link_edit_button.click()
    assert seen == [True]
    win = d.open_viewer_window()
    assert win.viewer.document_id == d.viewer.document_id
    win.close()
    d.detail_header.back_button.click()
    assert not d.screens.in_detail


# -- Standards library and reference archive (stage 5) ----------------------------------------------


def test_library_add_form_opens_on_demand(window, qapp):
    from PySide6.QtCore import QTimer

    window.resize(1280, 680)
    window.show()
    window.nav.setCurrentRow(6)
    lib = window.library
    assert not lib.import_group.isVisible() and lib.search_box.isVisible() and lib.docs_table.isVisible()
    assert lib.notice.isVisible()  # "imported documents are not rules" stays on the page, not in a tooltip
    seen = []
    QTimer.singleShot(0, lambda: (seen.append(lib.import_group.isVisible()), lib.import_dialog.reject()))
    lib.add_button.click()
    assert seen == [True]


def test_reference_archive_list_upload_and_detail_screens(window, s2_context, qapp):
    from pathlib import Path

    _ctx, service = s2_context
    out = service.analyze_pdf(Path(__file__).resolve().parents[1] / "examples" / "SYNTHETIC_NOK_TR.pdf")
    item_id, _ = service.reference.register(str(out.document_id), author="Synthetic Tester")
    window.resize(1280, 680)
    window.show()
    window.nav.setCurrentRow(7)
    ref = window.reference
    ref.refresh()
    assert [ref.list_tabs.tabText(i) for i in range(2)] == ["Arşiv", "Arşive belge ekle"]
    assert not ref.screens.in_detail and ref.table.rowCount() == 1
    ref.table.selectRow(0)
    ref.table.cellActivated.emit(0, 0)
    assert ref.screens.in_detail and ref.detail_header.title.text() == "SYNTHETIC_NOK_TR.pdf"
    labels = [ref.meta_form.itemAt(i, ref.meta_form.ItemRole.LabelRole).widget().text()
              for i in range(ref.meta_form.rowCount())]
    assert all(labels) and len(labels) == ref.meta_form.rowCount()  # every field has its name
    ref.detail_header.back_button.click()
    assert not ref.screens.in_detail
    ref.select_item(item_id)
    assert ref.screens.in_detail


def test_checkbox_indicator_is_styled_with_a_visible_box_and_check_mark(qapp):
    """The transparent check box background hid Fusion's indicator: the box is drawn by the theme."""
    import re
    from pathlib import Path

    from gearinspect.ui.theme import build_qss

    t = tokens()
    qss = build_qss(t)
    box = re.search(r"QCheckBox::indicator, QRadioButton::indicator \{([^}]*)\}", qss)
    assert box and f"border: 1px solid {t.border_strong}" in box.group(1) and f"background: {t.surface}" in box.group(1)
    checked = re.search(r"QCheckBox::indicator:checked \{([^}]*)\}", qss)
    assert checked and t.accent in checked.group(1)
    image = re.search(r"image: url\(([^)]+)\)", checked.group(1))
    assert image and Path(image.group(1)).name == "check.svg" and Path(image.group(1)).is_file()


# -- Assistant and Settings (stage 6) ----------------------------------------------------------------


def test_assistant_state_screen_leads_to_settings_without_a_request(window, qapp):
    window.resize(1280, 680)
    window.show()
    window.nav.setCurrentRow(3)
    page = window.assistant
    assert not window._service.assistant_available()
    assert page.stack.currentWidget() is page.unavailable and page.unavailable.title.text() == "Yerel yapay zekâ hazır değil"
    page.settings_button.click()
    assert window.nav.currentRow() == 8
    window.nav.setCurrentRow(3)
    asked = []
    window.settings.check_ai = lambda: asked.append(True)  # the test button asks the settings page to test
    page.test_button.click()
    assert asked == [True] and window.nav.currentRow() == 8
    assert window.settings.category_stack.currentIndex() == window.settings.category_keys().index("ai")


def test_settings_categories(window, qapp):
    window.resize(1280, 680)
    window.show()
    window.nav.setCurrentRow(8)
    s = window.settings
    assert s.category_keys() == ["general", "appearance", "ocr", "ai", "data", "system", "about"]
    assert [s.categories.item(i).text() for i in range(s.categories.count())] == [
        "Genel", "Görünüm ve dil", "OCR", "Yerel yapay zekâ", "Veri depolama", "Sistem ve tanılama", "Hakkında"]
    for key, widget in (("appearance", s.language_combo), ("appearance", s.theme_combo),
                        ("appearance", s.animations_box), ("ocr", s.ocr_group), ("ai", s.ai_group),
                        ("data", s.data_folder), ("data", s.backup_group), ("system", s.versions),
                        ("about", s.disclaimer), ("about", s.prototype_note)):
        s.show_category(key)
        qapp.processEvents()
        assert widget.isVisible(), key
    assert "Baykar" in s.disclaimer.text() and "CC BY-SA 4.0" in s.credits.text()
    s.show_category("appearance")
    assert "7,5" in s.number_value.text()  # the display-only decimal comma is explained


# -- small screens -----------------------------------------------------------------------------------


def test_detail_header_moves_actions_below_the_title_when_narrow(qapp):
    from PySide6.QtWidgets import QPushButton

    from gearinspect.ui.widgets import DetailHeader

    header = DetailHeader()
    header.set("SYNTHETIC_A_VERY_LONG_FILE_NAME_FOR_A_MEASUREMENT_REPORT_" * 2 + ".pdf", "subtitle")
    for text in ("Add drawing…", "Explanation", "Export to Excel…", "Archive…"):
        header.actions.addWidget(QPushButton(text))
    header.resize(1400, 80)
    header.show()
    qapp.processEvents()
    assert not header.actions_wrapped
    header.resize(520, 80)
    qapp.processEvents()
    assert header.actions_wrapped
    assert header.minimumSizeHint().width() < header._actions_box.sizeHint().width() + 60  # never title + actions
    assert header.title.text().endswith(".pdf") and header.title.toolTip() == header.title.text()
    header.resize(1400, 80)
    qapp.processEvents()
    assert not header.actions_wrapped
