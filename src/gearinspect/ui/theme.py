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

from dataclasses import dataclass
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
    # shape and size
    radius: int = 6
    spacing: int = 8
    font_size: int = 10  # points; Qt scales with the system DPI
    heading_size: int = 15
    nav_width: int = 232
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

THEMES: dict[str, Tokens] = {"light": LIGHT}  # light only (decision 2026-12-22)
DEFAULT_THEME = "light"


def tokens(name: str = DEFAULT_THEME) -> Tokens:
    return THEMES.get(name, LIGHT)


def _check_mark() -> str:
    """`` image: url(...)`` of the shipped check icon, or "" when it is not a plain file (the box still fills)."""
    try:
        from importlib.resources import files

        path = Path(str(files("gearinspect.ui.icons").joinpath("check.svg")))
    except (ModuleNotFoundError, TypeError, ValueError):
        return ""
    return f" image: url({path.as_posix()});" if path.is_file() else ""


def build_qss(t: Tokens) -> str:
    r, s = t.radius, t.spacing
    check = _check_mark()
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
QToolButton#navButton:hover {{ background: {t.navy_hover}; color: #ffffff; }}
QToolButton#navButton:checked {{ background: {t.navy_active}; color: #ffffff; border-left-color: {t.brand_red};
    font-weight: bold; }}
QToolButton#navButton:focus {{ outline: none; background: {t.navy_hover}; }}
QToolButton#navToggle {{ background: transparent; border: none; border-radius: {r}px; padding: {s - 2}px; }}
QToolButton#navToggle:hover {{ background: {t.navy_hover}; }}

/* header */
QFrame#headerBar {{ background: {t.surface}; border: none; border-bottom: 1px solid {t.border}; }}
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
QFrame#hero QLabel {{ color: #ffffff; }}
QFrame#hero QLabel#heroTitle {{ font-size: {t.font_size + 8}pt; font-weight: 600; }}
QFrame#hero QLabel#heroText {{ color: {t.sidebar_text}; }}
QFrame#hero QLabel#heroNote {{ color: {t.sidebar_muted}; font-size: {t.font_size - 1}pt; }}

/* state view (empty / unavailable / error) */
QFrame#stateView {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: {r + 2}px; }}
QLabel#stateTitle {{ font-size: {t.font_size + 3}pt; font-weight: 600; }}

/* detail header (back + title) */
QFrame#detailHeader {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: {r + 2}px; }}

/* buttons */
QPushButton, QToolButton#button {{ background: {t.surface}; border: 1px solid {t.border_strong};
    border-radius: {r}px; padding: 5px {s + 4}px; min-height: 18px; }}
QPushButton:hover, QToolButton#button:hover {{ border-color: {t.accent}; background: {t.accent_soft}; }}
QPushButton:pressed {{ background: {t.selection}; }}
QPushButton:focus {{ border: 1px solid {t.focus}; }}
QPushButton:disabled {{ color: {t.disabled_text}; background: {t.surface_alt}; border-color: {t.border}; }}
QPushButton#primary {{ background: {t.accent}; color: #ffffff; border-color: {t.accent}; font-weight: bold; }}
QPushButton#primary:hover {{ background: {t.accent_hover}; border-color: {t.accent_hover}; }}
QPushButton#primary:disabled {{ background: #9db7d6; border-color: #9db7d6; color: #f4f7fb; }}
QPushButton#hero {{ background: {t.brand_red}; color: #ffffff; border: none; font-weight: bold;
    font-size: {t.font_size + 1}pt; padding: 8px {s * 2 + 4}px; }}
QPushButton#hero:hover {{ background: #a50d26; }}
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
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{ background: #c3ccd7; border-radius: 4px;
    min-height: 24px; min-width: 24px; margin: 2px; }}
QScrollBar::handle:hover {{ background: #9fadbd; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* document viewer */
QGraphicsView#pdfView {{ background: #5d6b7c; border: none; }}
QFrame#viewerBar {{ background: {t.surface}; border: none; border-bottom: 1px solid {t.border}; }}

/* assistant chat */
QWidget#chat {{ background: {t.window}; }}
QLabel#bubbleUser {{ padding: 8px 12px; background: {t.accent_soft}; border: 1px solid {t.info_border}; border-radius: {r + 4}px; }}
QLabel#bubbleAssistant {{ padding: 8px 12px; background: {t.surface}; border: 1px solid {t.border}; border-radius: {r + 4}px; }}
QLabel#bubbleError {{ padding: 8px 12px; background: {t.danger_bg}; border: 1px solid {t.danger_border}; border-radius: {r + 4}px; }}

/* status bar */
QStatusBar {{ background: {t.surface}; border-top: 1px solid {t.border}; }}
QStatusBar QLabel {{ color: {t.text_muted}; padding: 0 {s}px; }}
QStatusBar QLabel#readerStatus {{ color: {t.warning_text}; font-weight: bold; }}
"""


def build_palette(t: Tokens) -> QPalette:
    """A complete light palette: nothing falls back to the (possibly dark) system palette."""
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
        QPalette.ColorRole.BrightText: "#ffffff",
        QPalette.ColorRole.Light: "#ffffff",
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


def install_app_theme(app: QApplication | None = None, name: str = DEFAULT_THEME, *,
                      style_sheet: bool = True) -> Tokens:
    """Style the whole application (idempotent): Fusion, light palette, light scheme, style sheet, font.

    ``style_sheet=False`` leaves the style sheet for ``install_style_sheet`` (05L: the main window
    builds its widgets first and then installs it once; polishing every widget while it is added
    under an application style sheet made the start several times slower)."""
    t = tokens(name)
    app = app or QApplication.instance()  # type: ignore[assignment]
    if app is None:
        return t
    if app.property("gearinspectTheme") != t.name:
        hints = QGuiApplication.styleHints()
        if hasattr(hints, "setColorScheme"):  # Qt 6.8+: do not follow a dark Windows setting
            hints.setColorScheme(Qt.ColorScheme.Light)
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


def install_style_sheet(app: QApplication | None = None, name: str = DEFAULT_THEME) -> None:
    """Set the application style sheet once (nothing happens when it is already installed)."""
    t = tokens(name)
    app = app or QApplication.instance()  # type: ignore[assignment]
    if app is None or app.property("gearinspectStyleSheet") == t.name:
        return
    app.setStyleSheet(build_qss(t))
    app.setProperty("gearinspectStyleSheet", t.name)


def apply_theme(widget: QWidget, name: str = DEFAULT_THEME, *, style_sheet: bool = True) -> Tokens:
    """Install the application theme; ``widget`` inherits it (kept for callers of the 05A API)."""
    del widget
    return install_app_theme(None, name, style_sheet=style_sheet)
