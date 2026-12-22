"""05L revision 2: sign-in and session user, light / dark / system theme, animations, simplification.

Synthetic data only. The sign-in is a prototype (shared password, self-reported name); these tests
check that it behaves as specified, not that it is secure.
"""

from __future__ import annotations

import json

import pytest
from conftest import sign_in_as
from PySide6 import QtWidgets
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QColor, QKeyEvent, QPalette

from gearinspect.app.session import PROTOTYPE_PASSWORD, SESSION, LoginError, User, make_user
from gearinspect.app.ui_prefs import PREFS_FILE, UiPrefs
from gearinspect.localization import Translator
from gearinspect.ui import theme
from gearinspect.ui.login import LoginDialog


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def window(qapp, s2_context):
    from gearinspect.ui import main_window as mw

    ctx, service = s2_context
    w = mw.MainWindow(Translator("tr"), service, data_dir=str(ctx.paths.root), schema_version="x")
    yield w
    w.wait_for_tasks()
    w.settings.wait_for_tasks()
    w.close()


# -- session --------------------------------------------------------------------------------------


def test_make_user_validates_names_before_the_password():
    assert make_user("  Ayşe ", " Yılmaz  Kaya ", PROTOTYPE_PASSWORD) == User("Ayşe", "Yılmaz Kaya")
    for first, last, password, code in (("", "Y", "admin", "first_missing"), ("A", "  ", "admin", "last_missing"),
                                        ("A\x00", "Y", "admin", "name_invalid"), ("A" * 61, "Y", "admin", "name_invalid"),
                                        ("A", "Y", "Admin", "password"), ("A", "Y", "", "password")):
        with pytest.raises(LoginError) as err:
            make_user(first, last, password)
        assert err.value.code == code


def test_session_is_memory_only(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    SESSION.sign_in(User("Ayşe", "Yılmaz"))
    assert SESSION.author() == "Ayşe Yılmaz"
    SESSION.sign_out()
    assert SESSION.author() == "" and list(tmp_path.iterdir()) == []


# -- sign-in screen -----------------------------------------------------------------------------------


def test_login_dialog_requires_names_and_the_shared_password(qapp):
    dialog = LoginDialog(Translator("tr"))
    dialog.show()
    assert dialog.password.echoMode() == QtWidgets.QLineEdit.EchoMode.Password
    assert not dialog.try_sign_in() and dialog.error.isVisible() and "Adınızı" in dialog.error.text()
    dialog.first_name.setText("Ayşe")
    assert not dialog.try_sign_in() and "Soyadınızı" in dialog.error.text()
    dialog.last_name.setText("Yılmaz")
    dialog.password.setText("yanlis")
    assert not dialog.try_sign_in() and "Şifre yanlış" in dialog.error.text() and SESSION.user is None
    dialog.password.setText(PROTOTYPE_PASSWORD)
    assert not dialog.error.isVisible()  # editing clears the error
    dialog.reveal.trigger()  # show / hide the password
    assert dialog.password.echoMode() == QtWidgets.QLineEdit.EchoMode.Normal
    dialog.reveal.trigger()
    assert dialog.password.echoMode() == QtWidgets.QLineEdit.EchoMode.Password
    # Enter signs in
    QtWidgets.QApplication.sendEvent(dialog, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return,
                                                       Qt.KeyboardModifier.NoModifier))
    assert dialog.result() == QtWidgets.QDialog.DialogCode.Accepted
    assert SESSION.author() == "Ayşe Yılmaz"


def test_login_dialog_language_and_english_texts(qapp):
    tr = Translator("tr")
    dialog = LoginDialog(tr)
    dialog.language.setCurrentIndex(dialog.language.findData("en"))
    assert tr.language == "en" and dialog.sign_in_button.text() == "Sign in"
    assert dialog.first_label.text() == "First name"


# -- the session replaces the name fields ---------------------------------------------------------------


def test_no_page_asks_for_a_name_any_more(window):
    from gearinspect.ui.analysis_filters import ArchiveDialog, LabelsDialog
    from gearinspect.ui.dialogs import ReviewDialog

    for page in (window.parts, window.drawings, window.reference):
        assert not isinstance(getattr(page, "author_edit", None), QtWidgets.QLineEdit), page
    assert isinstance(window.library.imported_by, QtWidgets.QLabel)
    sign_in_as("Ayşe Yılmaz")
    tr = Translator("tr")
    for dialog in (ArchiveDialog(tr, archive=True, author=""), LabelsDialog(tr, [], [], author=""),
                   ReviewDialog(tr, "x", "confirm")):
        assert isinstance(dialog.author, QtWidgets.QLabel) and dialog.author.text() == "Ayşe Yılmaz"
        assert dialog.values()["author"] == "Ayşe Yılmaz"


def test_new_part_button_works_end_to_end_with_the_session_user(window, qapp, monkeypatch):
    """Windows finding: the button asked for a name that had no input field on the list screen."""
    from gearinspect.ui import parts as parts_module

    window.resize(1280, 680)
    window.show()
    window.nav.setCurrentRow(4)
    page = window.parts
    assert not page.screens.in_detail and page.new_button.isVisible()
    opened = []

    def fake_exec(dialog):
        opened.append(dialog)
        dialog.code.setText("SYN-NEW-01")
        dialog.name.setText("Synthetic pinion")
        return QtWidgets.QDialog.DialogCode.Accepted

    monkeypatch.setattr(parts_module.NewPartDialog, "exec", fake_exec)
    # nobody signed in: a clear message on the screen the user is looking at, no dialog, no record
    page.new_button.click()
    assert not opened and page.message.isVisible() and "oturum açın" in page.message.text()
    assert window._service.parts.list_parts() == []  # noqa: SLF001
    sign_in_as("Ayşe Yılmaz")
    page.new_button.click()
    qapp.processEvents()
    assert len(opened) == 1
    created = window._service.parts.list_parts()  # noqa: SLF001
    assert [p.raw_code for p in created] == ["SYN-NEW-01"]
    assert window._service.parts.get_part(created[0].id).created_by == "Ayşe Yılmaz"  # noqa: SLF001
    assert page.screens.in_detail and page.card_title.text().startswith("SYN-NEW-01")


def test_old_records_keep_their_author_after_a_user_change(window, qapp):
    service = window._service  # noqa: SLF001
    sign_in_as("Ayşe Yılmaz")
    assert window.parts.create_part("SYN-HIST-01") is None
    part = service.parts.list_parts()[0]
    window.sign_out(switch=True, ask=False, login=lambda _switching: (sign_in_as("Mehmet Demir"), True)[1])
    assert SESSION.author() == "Mehmet Demir" and window.header.user.text() == "Mehmet Demir"
    window.parts.select_part(part.id)
    assert window.parts.add_note("synthetic note") is None
    assert service.parts.get_part(part.id).created_by == "Ayşe Yılmaz"
    assert [n.author for n in service.parts.notes(part.id)] == ["Mehmet Demir"]


def test_user_menu_switch_cancel_keeps_user_and_sign_out_cancel_closes(window, qapp):
    sign_in_as("Ayşe Yılmaz")
    window.show()
    window.retranslate()
    assert window.header.user.text() == "Ayşe Yılmaz"
    assert [a.text() for a in window.header.user_menu.actions()] == ["Kullanıcı değiştir", "Oturumu kapat"]
    assert "Hoş geldiniz, Ayşe Yılmaz" == window.home.welcome.text()
    window.assistant._turns.append(object())  # noqa: SLF001 - a chat in memory
    assert not window.sign_out(switch=True, ask=False, login=lambda _s: False)
    assert SESSION.author() == "Ayşe Yılmaz" and window.isVisible() and window.assistant._turns  # noqa: SLF001
    window.sign_out(switch=True, ask=False, login=lambda _s: (sign_in_as("Mehmet Demir"), True)[1])
    assert not window.assistant._turns  # noqa: SLF001 - the previous user's chat is gone
    assert window.sign_out(switch=False, ask=False, login=lambda _s: False)
    assert SESSION.user is None and not window.isVisible()


def test_sign_out_waits_for_running_work(window, monkeypatch):
    sign_in_as("Ayşe Yılmaz")
    monkeypatch.setattr(type(window.new_analysis), "running", property(lambda _self: True))
    shown = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))
    assert not window.sign_out(switch=False, ask=False, login=lambda _s: pytest.fail("no sign-in screen"))
    assert SESSION.author() == "Ayşe Yılmaz" and "bir analiz" in shown[0]


# -- light / dark / system theme ----------------------------------------------------------------------------


def _luminance(hex_colour: str) -> float:
    c = QColor(hex_colour)
    parts = []
    for v in (c.redF(), c.greenF(), c.blueF()):
        parts.append(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def _contrast(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


@pytest.mark.parametrize("name", ["light", "dark"])
def test_text_contrast_meets_wcag_aa(name):
    t = theme.tokens(name)
    pairs = [(t.text, t.window), (t.text, t.surface), (t.text, t.surface_alt), (t.text_muted, t.surface),
             (t.text_muted, t.window), (t.warning_text, t.warning_bg), (t.danger_text, t.danger_bg),
             (t.ok_text, t.ok_bg), (t.accent, t.surface), (t.on_accent, t.navy), (t.sidebar_text, t.navy),
             (t.text, t.selection)]
    for fg, bg in pairs:
        assert _contrast(fg, bg) >= 4.5, (name, fg, bg, round(_contrast(fg, bg), 2))
    assert _contrast(t.on_accent, t.accent_fill) >= 4.5  # primary button text


@pytest.mark.parametrize("name", ["light", "dark"])
def test_verdict_colours_are_distinct_in_both_themes(name):
    t = theme.tokens(name)
    hues = {k: QColor(getattr(t, k)).hslHueF() for k in ("ok_text", "warning_text", "danger_text")}
    assert abs(hues["ok_text"] - hues["danger_text"]) > 0.2 and abs(hues["ok_text"] - hues["warning_text"]) > 0.1
    assert len({t.ok_bg, t.warning_bg, t.danger_bg, t.accent_soft}) == 4


def test_dark_tokens_keep_hex_colours_and_the_same_names():
    from dataclasses import fields

    for f in fields(theme.Tokens):
        value = getattr(theme.DARK, f.name)
        if isinstance(value, str) and f.name != "name":
            assert value.startswith("#") and len(value) == 7 and value == value.lower(), f.name


def test_switching_theme_needs_no_restart_and_reaches_every_widget(window, qapp):
    window.resize(1366, 728)
    window.show()
    s = window.settings
    s.theme_combo.setCurrentIndex(s.theme_combo.findData("dark"))
    qapp.processEvents()
    assert theme.active_theme() == "dark" and qapp.property("gearinspectTheme") == "dark"
    dark = theme.DARK
    assert qapp.palette().color(QPalette.ColorRole.Window).name() == dark.window
    assert qapp.palette().color(QPalette.ColorRole.Text).lightnessF() > 0.8
    assert dark.window in qapp.styleSheet() and theme.LIGHT.window not in qapp.styleSheet()
    # pop-ups and dialogs without a parent follow too; no black or white-on-white areas
    orphan = QtWidgets.QComboBox()
    assert orphan.palette().color(QPalette.ColorRole.Base).name() == dark.surface
    orphan.deleteLater()
    # icons follow the theme without being created again
    icon = window.history.refresh.icon().pixmap(18, 18).toImage()
    opaque = [icon.pixelColor(x, y) for x in range(icon.width()) for y in range(icon.height())
              if icon.pixelColor(x, y).alpha() > 200]
    assert opaque and opaque[0].lightnessF() > 0.7
    for row in range(window.nav.count()):  # every page can be shown in the dark theme
        window.nav.setCurrentRow(row)
        qapp.processEvents()
    s.theme_combo.setCurrentIndex(s.theme_combo.findData("light"))
    assert theme.active_theme() == "light" and qapp.palette().color(QPalette.ColorRole.Window).name() == theme.LIGHT.window


def test_theme_choice_is_saved_and_used_at_the_next_start(window, s2_context, qapp):
    from gearinspect.ui import main_window as mw

    ctx, service = s2_context
    s = window.settings
    s.theme_combo.setCurrentIndex(s.theme_combo.findData("dark"))
    s.animations_box.setChecked(False)
    saved = json.loads((ctx.paths.root / PREFS_FILE).read_text(encoding="utf-8"))
    assert saved == {"theme": "dark", "animations": False}
    theme.set_theme("light")
    again = mw.MainWindow(Translator("tr"), service, data_dir=str(ctx.paths.root), schema_version="x")
    try:
        assert theme.active_theme() == "dark" and again.settings.theme_combo.currentData() == "dark"
        assert not again.animations and not again.home.hero.animated
    finally:
        again.close()


def test_system_theme_resolves_to_light_or_dark(qapp):
    assert theme.resolve_theme("system") in ("light", "dark")
    assert theme.resolve_theme("nonsense") == "light"
    assert UiPrefs.load(None) == UiPrefs()


def test_broken_prefs_file_falls_back_to_defaults(tmp_path):
    (tmp_path / PREFS_FILE).parent.mkdir(parents=True)
    (tmp_path / PREFS_FILE).write_text('{"theme": "neon", "animations": "yes"}', encoding="utf-8")
    assert UiPrefs.load(tmp_path) == UiPrefs()


def test_pdf_pages_are_not_recoloured_by_the_dark_theme(window, s2_context, write_report, qapp):
    _ctx, service = s2_context
    run = service.analyze_pdf(write_report("nok", "en")).run
    window.refresh_runs()
    window.resize(1366, 728)
    window.show()
    window.open_run(str(run.id))
    window.history.results_table.selectRow(1)
    qapp.processEvents()
    viewer = window.history.viewer
    light_page = viewer.page_item.pixmap().toImage()
    window.settings.theme_combo.setCurrentIndex(window.settings.theme_combo.findData("dark"))
    viewer.go_to_page(viewer.page)
    qapp.processEvents()
    dark_page = viewer.page_item.pixmap().toImage()
    assert not light_page.isNull() and light_page == dark_page


# -- animations and simplification -------------------------------------------------------------------------


def test_animations_can_be_turned_off(window, qapp):
    window.resize(1366, 728)
    window.show()
    qapp.processEvents()
    hero = window.home.hero
    assert window.animations and hero.animated and hero._timer.isActive()  # noqa: SLF001
    window.nav.setCurrentRow(2)
    qapp.processEvents()
    assert not hero._timer.isActive()  # noqa: SLF001 - never runs while hidden
    window.settings.animations_box.setChecked(False)
    window.nav.setCurrentRow(0)
    qapp.processEvents()
    assert not hero.animated and not hero._timer.isActive()  # noqa: SLF001
    assert window.stack.currentWidget().graphicsEffect() is None  # no page fade either


def test_independence_note_only_in_about_and_critical_warnings_stay(window, qapp):
    window.resize(1366, 728)
    window.show()
    qapp.processEvents()
    labels = [w for w in window.findChildren(QtWidgets.QLabel) if "Baykar ürünü" in w.text()]
    assert labels == [window.settings.disclaimer]
    home = window.home
    assert home.candidate_warning.isVisible() and home.candidate_warning.text()
    assert window.readers_label.isVisible()
    assert "kimlik doğrulama" in window.settings.prototype_note.text().lower()
