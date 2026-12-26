"""Design system (05A, redesigned in 05L): tokens, palette and the application style sheet.

Every colour, spacing, radius and font size is defined once here. Pages use object names
(``setObjectName``) and dynamic properties, never literal colours.

05L: the theme is applied to the whole application, not only the main window. The Fusion style, a
complete light :class:`QPalette` and a forced light colour scheme keep every surface readable when
Windows runs in dark mode (scroll areas, combo pop-ups, menus, tool tips, spin boxes and dialogs
without a parent used to take the dark system palette). Only a light theme exists (decision
2026-12-22). Verdict colours are always shown together with the verdict text, never alone.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, fields
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication, QStyleFactory, QWidget

# Segoe UI is the Windows UI font (decision 2026-12-22); the fallbacks keep other systems readable.
FONT_FAMILIES = ["Segoe UI", "Noto Sans", "DejaVu Sans", "Arial"]


@dataclass(frozen=True)
class Tokens:
    name: str
    # surfaces
    window: str
    surface: str
    surface_alt: str
    sidebar: str
    border: str
    # text
    text: str
    text_muted: str
    text_inverse: str
    # interaction
    accent: str
    accent_hover: str
    accent_soft: str
    focus: str
    # states (text colour, background)
    warning_text: str
    warning_bg: str
    danger_text: str
    danger_bg: str
    ok_text: str
    ok_bg: str
    # 05L: corporate navy / controlled red accent and the sidebar shades
    navy: str = "#0b1f3a"
    navy_hover: str = "#16304f"
    navy_active: str = "#1d3d63"
    sidebar_text: str = "#d5deea"
    sidebar_muted: str = "#8a9bb3"
    brand_red: str = "#c8102e"
    border_strong: str = "#b9c3cf"
    warning_border: str = "#f0c98a"
    danger_border: str = "#efb1b1"
    info_border: str = "#b9cfe8"
    ok_border: str = "#a9d8b6"
    disabled_text: str = "#9aa5b1"
    selection: str = "#d6e6f8"
    # 05L rev 2: tokens that were literal colours, so the dark theme can change them
    on_accent: str = "#ffffff"  # text and icons on accent / navy / red fills (same in both themes)
    primary_disabled: str = "#9db7d6"
    primary_disabled_text: str = "#f4f7fb"
    brand_red_hover: str = "#a50d26"
    scrollbar: str = "#c3ccd7"
    scrollbar_hover: str = "#9fadbd"
    viewer_bg: str = "#5d6b7c"  # around PDF pages (the pages themselves are never recoloured)
    chart_left: str = "#1d5fa8"
    chart_right: str = "#b45309"
    chart_other: str = "#5b6775"
    texture: str = "#1559b7"  # faint blueprint grid colour on page backgrounds
    accent_fill: str = "#1559b7"  # primary button background (white text on it)
    accent_fill_hover: str = "#0f4793"
    # shape and size
    radius: int = 6
    spacing: int = 8
    font_size: int = 10  # points; Qt scales with the system DPI
    heading_size: int = 15
    nav_width: int = 246
    nav_width_collapsed: int = 56
    icon_size: int = 18


LIGHT = Tokens(
    name="light",
    window="#eef1f5",
    surface="#ffffff",
    surface_alt="#f3f5f8",
    sidebar="#0b1f3a",
    border="#d5dbe3",
    text="#16202c",
    text_muted="#5a6777",
    text_inverse="#eef3f8",
    accent="#1559b7",
    accent_hover="#0f4793",
    accent_soft="#e4eefb",
    focus="#2a7de1",
    warning_text="#7a4300",
    warning_bg="#fff4e0",
    danger_text="#a3111f",
    danger_bg="#fdeaea",
    ok_text="#1e6b35",
    ok_bg="#e4f4e8",
)

DARK = Tokens(
    name="dark",
    window="#10151c",
    surface="#19202a",
    surface_alt="#202834",
    sidebar="#08142a",
    border="#2c3644",
    text="#e7ecf2",
    text_muted="#a3afbd",
    text_inverse="#eef3f8",
    accent="#5b9cf2",
    accent_hover="#82b4f6",
    accent_soft="#1c2d45",
    focus="#6aa6f4",
    warning_text="#f5c983",
    warning_bg="#36290f",
    danger_text="#ffa3a3",
    danger_bg="#3b1a1f",
    ok_text="#94dcaa",
    ok_bg="#16311e",
    navy="#08142a",
    navy_hover="#12284a",
    navy_active="#1a3760",
    brand_red="#d81f3a",
    border_strong="#4a5666",
    warning_border="#6e5524",
    danger_border="#743139",
    info_border="#2f4d74",
    ok_border="#2f5d3c",
    disabled_text="#69778a",
    selection="#23436c",
    primary_disabled="#2c425f",
    primary_disabled_text="#8193aa",
    brand_red_hover="#b5132c",
    scrollbar="#3a4554",
    scrollbar_hover="#56637a",
    viewer_bg="#0b0f14",
    chart_left="#6aa8f5",
    chart_right="#f0a35c",
    chart_other="#a3afbd",
    texture="#5b9cf2",
    accent_fill="#2a64c0",
    accent_fill_hover="#3874d4",
)

# 05L revision 2 (user decision): light, dark, or follow the operating system.
THEMES: dict[str, Tokens] = {"light": LIGHT, "dark": DARK}
THEME_CHOICES = ("light", "dark", "system")
DEFAULT_THEME = "light"
_active = DEFAULT_THEME
_listeners: list[Callable[[Tokens], None]] = []


def active_theme() -> str:
    return _active


def tokens(name: str | None = None) -> Tokens:
    """Tokens of ``name``, or of the theme in use when ``name`` is None."""
    return THEMES.get(name or _active, LIGHT)


def system_theme() -> str:
    """"dark" or "light" as the operating system reports it (light when unknown)."""
    hints = QGuiApplication.styleHints()
    if not hasattr(hints, "colorScheme"):
        return "light"
    if hasattr(hints, "unsetColorScheme"):
        hints.unsetColorScheme()  # read the system value, not our earlier override
    return "dark" if hints.colorScheme() == Qt.ColorScheme.Dark else "light"


def resolve_theme(choice: str) -> str:
    if choice == "system":
        return system_theme()
    return choice if choice in THEMES else DEFAULT_THEME


def on_theme_changed(callback: Callable[[Tokens], None]) -> None:
    """Call ``callback(tokens)`` after a theme switch (widgets that cache colours refresh)."""
    _listeners.append(callback)


def set_theme(choice: str, app: QApplication | None = None) -> Tokens:
    """Switch the whole application to ``choice`` (light / dark / system) without a restart."""
    name = resolve_theme(choice)
    app = app or QApplication.instance()  # type: ignore[assignment]
    t = install_app_theme(app, name, style_sheet=app is not None and app.property("gearinspectStyleSheet") is not None)
    for callback in list(_listeners):
        try:
            callback(t)
        except RuntimeError:  # a deleted widget
            _listeners.remove(callback)
    if app is not None:
        for widget in app.allWidgets():
            widget.update()
    return t


def _check_mark(name: str = "check.svg", folder: str = "gearinspect.ui.icons") -> str:
    """`` image: url(...)`` of a shipped icon, or "" when it is not a plain file (the box still fills)."""
    try:
        from importlib.resources import files

        path = Path(str(files(folder).joinpath(name)))
    except (ModuleNotFoundError, TypeError, ValueError):
        return ""
    return f" image: url({path.as_posix()});" if path.is_file() else ""


def build_qss(t: Tokens) -> str:
    r, s = t.radius, t.spacing
    check = _check_mark()
    arrow = _check_mark("combo-arrow.svg", "gearinspect.ui.art")  # the native arrow of a styled box shows a raised corner
    combo = ("QComboBox::drop-down { border: none; width: 20px; }\n"
             f"QComboBox::down-arrow {{ width: 12px; height: 12px;{arrow} }}"
             if arrow else "")
    up = _check_mark("spin-up.svg", "gearinspect.ui.art")
    if arrow and up:  # the same arrows on number boxes, whose styled buttons lose the native ones
        boxes = ("QSpinBox", "QDoubleSpinBox")
        for part, place, picture in (("up", "top right", up), ("down", "bottom right", arrow)):
            combo += "\n" + ", ".join(f"{b}::{part}-button" for b in boxes) + (
                f" {{ subcontrol-origin: border; subcontrol-position: {place}; border: none; width: 20px; }}\n")
            combo += ", ".join(f"{b}::{part}-arrow" for b in boxes) + f" {{ width: 9px; height: 9px;{picture} }}"
    return f"""
QMainWindow, QDialog {{ background: {t.window}; }}
QWidget {{ color: {t.text}; font-size: {t.font_size}pt; }}
QLabel {{ background: transparent; }}
QToolTip {{ color: {t.text}; background: {t.surface}; border: 1px solid {t.border_strong}; padding: 4px 6px; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; }}
QAbstractScrollArea {{ background: {t.surface}; }}
QScrollArea#plain, QScrollArea#plain > QWidget > QWidget {{ background: {t.window}; border: none; }}

/* sidebar */
QFrame#sidebar {{ background: {t.navy}; border: none; }}
QFrame#sidebar QLabel#navGroup {{ color: {t.sidebar_muted}; font-size: {t.font_size - 1}pt; font-weight: bold;
    padding: {s + 6}px {s + 8}px 3px {s + 8}px; }}
QFrame#sidebar QLabel#navBrand {{ color: {t.text_inverse}; font-weight: bold; font-size: {t.font_size + 1}pt;
    padding: 0 {s + 8}px; }}
QFrame#sidebar QLabel#navProduct {{ color: {t.sidebar_muted}; font-size: {t.font_size - 1}pt;
    padding: 0 {s + 8}px {s}px {s + 8}px; }}
QFrame#sidebar QFrame#navRule {{ background: {t.brand_red}; border: none; }}
QToolButton#navButton {{ color: {t.sidebar_text}; background: transparent; border: none;
    border-left: 3px solid transparent; border-radius: 0; padding: {s - 1}px {s + 2}px; margin: 1px 0;
    text-align: left; }}
QToolButton#navButton:hover {{ background: {t.navy_hover}; color: {t.on_accent}; }}
QToolButton#navButton:checked {{ background: {t.navy_active}; color: {t.on_accent}; border-left-color: {t.brand_red};
    font-weight: bold; }}
QToolButton#navButton:focus {{ outline: none; background: {t.navy_hover}; }}
QToolButton#navToggle {{ background: transparent; border: none; border-radius: {r}px; padding: {s - 2}px; }}
QToolButton#navToggle:hover {{ background: {t.navy_hover}; }}

/* header */
QFrame#headerBar {{ background: {t.surface}; border: none; }}
QToolButton#userButton {{ border: 1px solid {t.border}; border-radius: {r}px; padding: 3px 8px; background: {t.surface_alt}; }}
QToolButton#userButton:hover {{ border-color: {t.accent}; }}
QToolButton#userButton::menu-indicator {{ image: none; width: 0; }}
QLabel#sessionUser {{ font-weight: 600; }}
QWidget#loginForm {{ background: {t.surface}; }}
QLabel#loginTitle {{ font-size: {t.heading_size + 5}pt; font-weight: 600; }}
QLabel#loginProduct {{ color: {t.on_accent}; font-size: {t.heading_size + 9}pt; font-weight: 700; }}
QLabel#loginTagline {{ color: {t.sidebar_text}; font-size: {t.font_size + 1}pt; }}
QLabel#loginCredit {{ color: {t.sidebar_muted}; font-size: {t.font_size - 2}pt; }}
QLabel#pageTitle {{ font-size: {t.heading_size}pt; font-weight: 600; padding: {s - 2}px {s * 2}px; }}
QToolButton#jobStatus {{ border: 1px solid {t.border}; border-radius: {r}px; padding: 4px {s}px;
    background: {t.surface_alt}; }}
QToolButton#jobStatus[running="true"] {{ background: {t.accent_soft}; border-color: {t.accent}; }}

/* content */
QStackedWidget#pageStack > QWidget {{ background: {t.window}; }}
QFrame#card {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: {r + 2}px; }}
QLabel#cardTitle {{ font-weight: bold; font-size: {t.font_size + 1}pt; }}
QLabel#sectionTitle {{ font-weight: bold; color: {t.text_muted}; font-size: {t.font_size - 1}pt; }}
QLabel#muted {{ color: {t.text_muted}; }}
QLabel#detailTitle {{ font-size: {t.font_size + 4}pt; font-weight: 600; }}
QLabel#detailSubtitle {{ color: {t.text_muted}; }}
QLabel#verdictValue {{ font-weight: bold; font-size: {t.font_size + 1}pt; border-radius: {r}px; padding: 1px 6px; }}
QLabel#verdictValue[tone="ok"] {{ color: {t.ok_text}; background: {t.ok_bg}; }}
QLabel#verdictValue[tone="danger"] {{ color: {t.danger_text}; background: {t.danger_bg}; }}
QLabel#verdictValue[tone="warning"] {{ color: {t.warning_text}; background: {t.warning_bg}; }}
QLabel#verdictValue[tone="muted"] {{ color: {t.text_muted}; background: {t.surface_alt}; }}
QLabel#warningBanner {{ color: {t.warning_text}; background: {t.warning_bg}; border: 1px solid {t.warning_border};
    border-radius: {r}px; padding: {s}px; font-weight: bold; }}
QLabel#dangerBanner {{ color: {t.danger_text}; background: {t.danger_bg}; border: 1px solid {t.danger_border};
    border-radius: {r}px; padding: {s}px; font-weight: bold; }}
QLabel#infoBanner {{ color: {t.text}; background: {t.accent_soft}; border: 1px solid {t.info_border};
    border-radius: {r}px; padding: {s}px; }}
QFrame#dropZone {{ background: {t.surface}; border: 2px dashed {t.border_strong}; border-radius: {r + 2}px; }}
QFrame#dropZone[active="true"] {{ border-color: {t.accent}; background: {t.accent_soft}; }}

/* stat tiles and verdict cards */
QFrame#statTile, QFrame#verdictCard {{ background: {t.surface}; border: 1px solid {t.border};
    border-radius: {r + 2}px; }}
QFrame#statTile[tone="warning"], QFrame#verdictCard[tone="warning"] {{ border-left: 4px solid {t.warning_text}; }}
QFrame#statTile[tone="danger"], QFrame#verdictCard[tone="danger"] {{ border-left: 4px solid {t.danger_text}; }}
QFrame#statTile[tone="ok"], QFrame#verdictCard[tone="ok"] {{ border-left: 4px solid {t.ok_text}; }}
QFrame#statTile[tone="accent"], QFrame#verdictCard[tone="muted"] {{ border-left: 4px solid {t.accent}; }}
QLabel#statValue {{ font-size: {t.font_size + 9}pt; font-weight: 600; }}
QLabel#statLabel {{ color: {t.text_muted}; }}

/* hero (Home) */
QFrame#hero {{ background: {t.navy}; border: none; border-radius: {r + 2}px; }}
QFrame#hero QLabel {{ color: {t.on_accent}; }}
QFrame#hero QLabel#heroTitle {{ font-size: {t.font_size + 8}pt; font-weight: 600; }}
QFrame#hero QLabel#heroText {{ color: {t.sidebar_text}; }}
QFrame#hero QLabel#heroNote {{ color: {t.sidebar_muted}; font-size: {t.font_size - 1}pt; }}

/* state view (empty / unavailable / error) */
QFrame#stateView {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: {r + 2}px; }}
QLabel#stateTitle {{ font-size: {t.font_size + 3}pt; font-weight: 600; }}

/* detail header (back + title) */
QFrame#detailHeader {{ background: {t.surface}; border: 1px solid {t.border}; border-left: 3px solid {t.brand_red};
                       border-radius: {r + 2}px; }}

/* buttons */
QPushButton, QToolButton#button {{ background: {t.surface}; border: 1px solid {t.border_strong};
    border-radius: {r}px; padding: 5px {s + 4}px; min-height: 18px; }}
QPushButton:hover, QToolButton#button:hover {{ border-color: {t.accent}; background: {t.accent_soft}; }}
QPushButton:pressed {{ background: {t.selection}; }}
QPushButton:focus {{ border: 1px solid {t.focus}; }}
QPushButton:disabled {{ color: {t.disabled_text}; background: {t.surface_alt}; border-color: {t.border}; }}
QPushButton#primary {{ background: {t.accent_fill}; color: {t.on_accent}; border-color: {t.accent_fill}; font-weight: bold; }}
QPushButton#primary:hover {{ background: {t.accent_fill_hover}; border-color: {t.accent_fill_hover}; }}
QPushButton#primary:disabled {{ background: {t.primary_disabled}; border-color: {t.primary_disabled}; color: {t.primary_disabled_text}; }}
QPushButton#hero {{ background: {t.brand_red}; color: {t.on_accent}; border: none; font-weight: bold;
    font-size: {t.font_size + 1}pt; padding: 8px {s * 2 + 4}px; }}
QPushButton#hero:hover {{ background: {t.brand_red_hover}; }}
QPushButton#flat {{ background: transparent; border: 1px solid transparent; color: {t.accent}; }}
QPushButton#flat:hover {{ background: {t.accent_soft}; border-color: {t.accent_soft}; }}
QToolButton#iconButton {{ background: transparent; border: 1px solid transparent; border-radius: {r}px;
    padding: 4px; }}
QToolButton#iconButton:hover {{ background: {t.accent_soft}; border-color: {t.border}; }}
QToolButton#iconButton:checked {{ background: {t.selection}; border-color: {t.accent}; }}
QToolButton#iconButton:disabled {{ background: transparent; }}

/* inputs */
QLineEdit, QComboBox, QPlainTextEdit, QTextEdit, QTextBrowser, QSpinBox, QDoubleSpinBox, QDateEdit {{
    background: {t.surface}; border: 1px solid {t.border_strong}; border-radius: {r}px; padding: 3px 6px;
    selection-background-color: {t.selection}; selection-color: {t.text}; }}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus,
QDoubleSpinBox:focus, QDateEdit:focus {{ border-color: {t.focus}; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {{ color: {t.disabled_text}; background: {t.surface_alt}; }}
{combo}
QComboBox QAbstractItemView {{ background: {t.surface}; color: {t.text}; border: 1px solid {t.border_strong};
    selection-background-color: {t.selection}; selection-color: {t.text}; outline: none; }}
QMenu {{ background: {t.surface}; color: {t.text}; border: 1px solid {t.border_strong}; padding: 4px; }}
QMenu::item {{ padding: 5px 18px; border-radius: 4px; }}
QMenu::item:selected {{ background: {t.selection}; }}
QCheckBox, QRadioButton {{ background: transparent; spacing: 6px; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 15px; height: 15px; background: {t.surface};
    border: 1px solid {t.border_strong}; }}
QCheckBox::indicator {{ border-radius: 3px; }}
QRadioButton::indicator {{ border-radius: 8px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {t.accent}; }}
QCheckBox::indicator:checked {{ background: {t.selection}; border-color: {t.accent};{check} }}
QRadioButton::indicator:checked {{ background: {t.accent}; border: 4px solid {t.selection}; }}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{ background: {t.window};
    border-color: {t.border}; }}
QGroupBox {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: {r}px;
    margin-top: {s + 6}px; padding-top: {s}px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: {s}px; padding: 0 4px; font-weight: bold; }}

/* lists and tables */
QListWidget, QTableWidget, QTableView, QTreeWidget, QTreeView, QListView {{ background: {t.surface};
    border: 1px solid {t.border}; border-radius: {r}px; alternate-background-color: {t.surface_alt};
    selection-background-color: {t.selection}; selection-color: {t.text}; gridline-color: {t.border}; }}
QTableView::item, QTableWidget::item {{ padding: 2px 4px; }}
QHeaderView {{ background: {t.surface_alt}; }}
QHeaderView::section {{ background: {t.surface_alt}; color: {t.text}; border: none;
    border-bottom: 1px solid {t.border}; border-right: 1px solid {t.border}; padding: 5px 6px; font-weight: bold; }}
QTableCornerButton::section {{ background: {t.surface_alt}; border: none; }}
QListWidget#categoryList {{ background: {t.surface}; border: 1px solid {t.border}; padding: 4px; }}
QListWidget#categoryList::item {{ padding: 7px 10px; border-radius: 4px; }}
QListWidget#categoryList::item:selected {{ background: {t.accent_soft}; color: {t.accent_hover}; font-weight: bold; }}

/* tabs: flat underline style */
QTabWidget::pane {{ border: 1px solid {t.border}; border-radius: {r}px; background: {t.surface}; top: -1px; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{ background: transparent; color: {t.text_muted}; border: none; border-bottom: 2px solid transparent;
    padding: 6px {s + 6}px; margin-right: 2px; }}
QTabBar::tab:hover {{ color: {t.text}; border-bottom-color: {t.border_strong}; }}
QTabBar::tab:selected {{ color: {t.accent_hover}; border-bottom-color: {t.accent}; font-weight: bold; }}
QSplitter::handle {{ background: {t.window}; }}
QSplitter::handle:hover {{ background: {t.accent}; }}

/* scroll bars */
QScrollBar:vertical {{ background: transparent; width: 11px; margin: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 0; }}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{ background: {t.scrollbar}; border-radius: 4px;
    min-height: 24px; min-width: 24px; margin: 2px; }}
QScrollBar::handle:hover {{ background: {t.scrollbar_hover}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* document viewer */
QGraphicsView#pdfView {{ background: {t.viewer_bg}; border: none; }}
QFrame#viewerBar {{ background: {t.surface}; border: none; border-bottom: 1px solid {t.border}; }}

/* assistant chat */
QWidget#chat {{ background: {t.window}; }}
QLabel#bubbleUser {{ padding: 8px 12px; background: {t.accent_soft}; border: 1px solid {t.info_border}; border-radius: {r + 4}px; }}
QLabel#bubbleAssistant {{ padding: 8px 12px; background: {t.surface}; border: 1px solid {t.border}; border-radius: {r + 4}px; }}
QFrame#answerBox {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: {r + 4}px; }}
QLabel#answerText {{ padding: 2px 4px; }}
QLabel#tableHead {{ color: {t.text_muted}; font-weight: bold; padding: 2px 4px; border-bottom: 1px solid {t.border}; }}
QLabel#tableCell {{ padding: 2px 4px; }}
QLabel#bubbleError {{ padding: 8px 12px; background: {t.danger_bg}; border: 1px solid {t.danger_border}; border-radius: {r + 4}px; }}

/* status bar */
QStatusBar {{ background: {t.surface}; border-top: 1px solid {t.border}; }}
QStatusBar QLabel {{ color: {t.text_muted}; padding: 0 {s}px; }}
QStatusBar QLabel#readerStatus {{ color: {t.warning_text}; font-weight: bold; }}
"""


def build_palette(t: Tokens) -> QPalette:
    """A complete palette for ``t``: nothing falls back to the system palette (05L: no black areas)."""
    p = QPalette()
    roles = {
        QPalette.ColorRole.Window: t.window,
        QPalette.ColorRole.WindowText: t.text,
        QPalette.ColorRole.Base: t.surface,
        QPalette.ColorRole.AlternateBase: t.surface_alt,
        QPalette.ColorRole.ToolTipBase: t.surface,
        QPalette.ColorRole.ToolTipText: t.text,
        QPalette.ColorRole.PlaceholderText: t.text_muted,
        QPalette.ColorRole.Text: t.text,
        QPalette.ColorRole.Button: t.surface,
        QPalette.ColorRole.ButtonText: t.text,
        QPalette.ColorRole.BrightText: t.on_accent,
        QPalette.ColorRole.Light: t.surface if t.name == "dark" else "#ffffff",
        QPalette.ColorRole.Midlight: t.surface_alt,
        QPalette.ColorRole.Mid: t.border,
        QPalette.ColorRole.Dark: t.border_strong,
        QPalette.ColorRole.Shadow: t.text_muted,
        QPalette.ColorRole.Highlight: t.selection,
        QPalette.ColorRole.HighlightedText: t.text,
        QPalette.ColorRole.Link: t.accent,
        QPalette.ColorRole.LinkVisited: t.accent_hover,
    }
    for role, colour in roles.items():
        p.setColor(role, QColor(colour))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, role, QColor(t.disabled_text))
    return p


def ui_font(t: Tokens) -> QFont:
    font = QFont()
    font.setFamilies(FONT_FAMILIES)
    font.setPointSize(t.font_size)
    return font


def install_app_theme(app: QApplication | None = None, name: str | None = None, *,
                      style_sheet: bool = True) -> Tokens:
    """Style the whole application (idempotent): Fusion, light palette, light scheme, style sheet, font.

    ``style_sheet=False`` leaves the style sheet for ``install_style_sheet`` (05L: the main window
    builds its widgets first and then installs it once; polishing every widget while it is added
    under an application style sheet made the start several times slower)."""
    t = tokens(name)
    app = app or QApplication.instance()  # type: ignore[assignment]
    if app is None:
        return t
    global _active
    _active = t.name
    if app.property("gearinspectTheme") != t.name:
        hints = QGuiApplication.styleHints()
        if hasattr(hints, "setColorScheme"):  # Qt 6.8+: the chosen theme, not the Windows setting
            hints.setColorScheme(Qt.ColorScheme.Dark if t.name == "dark" else Qt.ColorScheme.Light)
        fusion = QStyleFactory.create("Fusion")
        if fusion is not None:
            app.setStyle(fusion)
            app.setProperty("gearinspectStyle", fusion.name())
        app.setPalette(build_palette(t))
        app.setFont(ui_font(t))
        app.setProperty("gearinspectTheme", t.name)
    if style_sheet:
        install_style_sheet(app, name)
    return t


def suspend_style_sheet(app: QApplication | None = None) -> None:
    """Remove the application style sheet while many widgets are built (05L rev 2: the sign-in screen
    installs it before the main window exists; building under it is several times slower)."""
    app = app or QApplication.instance()  # type: ignore[assignment]
    if app is not None and app.property("gearinspectStyleSheet") is not None:
        app.setStyleSheet("")
        app.setProperty("gearinspectStyleSheet", None)


def install_style_sheet(app: QApplication | None = None, name: str | None = None) -> None:
    """Set the application style sheet once (nothing happens when it is already installed)."""
    t = tokens(name)
    app = app or QApplication.instance()  # type: ignore[assignment]
    if app is None or app.property("gearinspectStyleSheet") == t.name:
        return
    app.setStyleSheet(build_qss(t))
    app.setProperty("gearinspectStyleSheet", t.name)


def apply_theme(widget: QWidget, name: str | None = None, *, style_sheet: bool = True) -> Tokens:
    """Install the application theme; ``widget`` inherits it (kept for callers of the 05A API)."""
    del widget
    if not style_sheet:
        suspend_style_sheet()
    return install_app_theme(None, name, style_sheet=style_sheet)
