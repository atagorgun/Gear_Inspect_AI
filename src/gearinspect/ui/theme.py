"""Design tokens and the Qt style sheet built from them (05A).

Every colour, spacing, radius and font size used by the shell is defined once here. Pages use
object names (``setObjectName``) and properties, never literal colours, so a dark token set can be
added later by defining another :class:`Tokens` value in ``THEMES`` without touching the pages.
Verdict colours are always shown together with the verdict text, never as the only signal.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtWidgets import QWidget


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
    # shape and size
    radius: int = 6
    spacing: int = 8
    font_size: int = 10  # points; Qt scales with the system DPI
    heading_size: int = 15
    nav_width: int = 240
    nav_width_collapsed: int = 52
    icon_size: int = 18


LIGHT = Tokens(
    name="light",
    window="#f4f6f8",
    surface="#ffffff",
    surface_alt="#eef1f4",
    sidebar="#1f2a37",
    border="#d4dae1",
    text="#1b2430",
    text_muted="#5b6775",
    text_inverse="#e8edf2",
    accent="#1d5fa8",
    accent_hover="#174d89",
    accent_soft="#e3edf8",
    focus="#2b7de0",
    warning_text="#7a4300",
    warning_bg="#fff4e0",
    danger_text="#9b1c1c",
    danger_bg="#fde8e8",
    ok_text="#1e6b35",
    ok_bg="#e4f4e8",
)

THEMES: dict[str, Tokens] = {"light": LIGHT}  # a "dark" entry can be added later
DEFAULT_THEME = "light"


def tokens(name: str = DEFAULT_THEME) -> Tokens:
    return THEMES.get(name, LIGHT)


def build_qss(t: Tokens) -> str:
    r, s = t.radius, t.spacing
    return f"""
QMainWindow, QDialog {{ background: {t.window}; }}
QWidget {{ color: {t.text}; font-size: {t.font_size}pt; }}
QLabel {{ background: transparent; }}

/* sidebar */
QFrame#sidebar {{ background: {t.sidebar}; border: none; }}
QFrame#sidebar QLabel#navGroup {{ color: #93a1b1; font-size: {t.font_size - 1}pt; font-weight: bold;
    padding: {s + 4}px {s + 4}px 2px {s + 4}px; }}
QFrame#sidebar QLabel#navBrand {{ color: {t.text_inverse}; font-weight: bold; font-size: {t.font_size + 1}pt;
    padding: {s}px {s + 4}px; }}
QToolButton#navButton {{ color: {t.text_inverse}; background: transparent; border: none; border-radius: {r}px;
    padding: {s - 2}px {s}px; margin: 1px {s - 2}px; text-align: left; }}
QToolButton#navButton:hover {{ background: #2d3b4c; }}
QToolButton#navButton:checked {{ background: {t.accent}; color: #ffffff; }}
QToolButton#navButton:focus {{ outline: none; border: 1px solid {t.focus}; }}
QToolButton#navToggle {{ background: transparent; border: none; border-radius: {r}px; padding: {s - 2}px; }}
QToolButton#navToggle:hover {{ background: #2d3b4c; }}

/* header */
QFrame#headerBar {{ background: {t.surface}; border: none; border-bottom: 1px solid {t.border}; }}
QLabel#pageTitle {{ font-size: {t.heading_size}pt; font-weight: bold; padding: {s}px {s * 2}px; }}
QToolButton#jobStatus {{ border: 1px solid {t.border}; border-radius: {r}px; padding: 4px {s}px;
    background: {t.surface_alt}; }}
QToolButton#jobStatus[running="true"] {{ background: {t.accent_soft}; border-color: {t.accent}; }}

/* content */
QStackedWidget#pageStack > QWidget {{ background: {t.window}; }}
QFrame#card {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: {r + 2}px; }}
QLabel#cardTitle {{ font-weight: bold; font-size: {t.font_size + 1}pt; }}
QLabel#muted {{ color: {t.text_muted}; }}
QLabel#verdictValue {{ font-weight: bold; font-size: {t.font_size + 1}pt; border-radius: {r}px; padding: 1px 6px; }}
QLabel#verdictValue[tone="ok"] {{ color: {t.ok_text}; background: {t.ok_bg}; }}
QLabel#verdictValue[tone="danger"] {{ color: {t.danger_text}; background: {t.danger_bg}; }}
QLabel#verdictValue[tone="warning"] {{ color: {t.warning_text}; background: {t.warning_bg}; }}
QLabel#verdictValue[tone="muted"] {{ color: {t.text_muted}; background: {t.surface_alt}; }}
QLabel#warningBanner {{ color: {t.warning_text}; background: {t.warning_bg}; border: 1px solid #f0c98a;
    border-radius: {r}px; padding: {s}px; font-weight: bold; }}
QLabel#infoBanner {{ color: {t.text}; background: {t.accent_soft}; border: 1px solid #b9cfe8;
    border-radius: {r}px; padding: {s}px; }}
QFrame#dropZone {{ background: {t.surface}; border: 2px dashed {t.border}; border-radius: {r + 2}px; }}
QFrame#dropZone[active="true"] {{ border-color: {t.accent}; background: {t.accent_soft}; }}

QPushButton {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: {r}px;
    padding: 5px {s + 4}px; }}
QPushButton:hover {{ border-color: {t.accent}; }}
QPushButton:focus {{ border: 1px solid {t.focus}; }}
QPushButton:disabled {{ color: #9aa5b1; background: {t.surface_alt}; }}
QPushButton#primary {{ background: {t.accent}; color: #ffffff; border-color: {t.accent}; font-weight: bold; }}
QPushButton#primary:hover {{ background: {t.accent_hover}; }}
QPushButton#primary:disabled {{ background: #9db7d6; border-color: #9db7d6; }}

QLineEdit, QComboBox, QPlainTextEdit, QTextEdit {{ background: {t.surface}; border: 1px solid {t.border};
    border-radius: {r}px; padding: 3px 6px; }}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus, QTextEdit:focus {{ border-color: {t.focus}; }}
QGroupBox {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: {r}px;
    margin-top: {s + 6}px; padding-top: {s}px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: {s}px; padding: 0 4px; font-weight: bold; }}
QListWidget, QTableWidget, QTableView, QTreeWidget {{ background: {t.surface}; border: 1px solid {t.border};
    border-radius: {r}px; alternate-background-color: {t.surface_alt};
    selection-background-color: {t.accent_soft}; selection-color: {t.text}; }}
QHeaderView::section {{ background: {t.surface_alt}; border: none; border-bottom: 1px solid {t.border};
    padding: 4px 6px; font-weight: bold; }}
QTabWidget::pane {{ border: 1px solid {t.border}; border-radius: {r}px; background: {t.surface}; }}
QTabBar::tab {{ background: {t.surface_alt}; border: 1px solid {t.border}; border-bottom: none;
    padding: 5px {s + 4}px; border-top-left-radius: {r}px; border-top-right-radius: {r}px; }}
QTabBar::tab:selected {{ background: {t.surface}; font-weight: bold; }}
QSplitter::handle {{ background: {t.border}; }}
QSplitter::handle:hover {{ background: {t.accent}; }}

/* status bar */
QStatusBar {{ background: {t.surface}; border-top: 1px solid {t.border}; }}
QStatusBar QLabel {{ color: {t.text_muted}; padding: 0 {s}px; }}
QStatusBar QLabel#readerStatus {{ color: {t.warning_text}; font-weight: bold; }}
"""


def apply_theme(widget: QWidget, name: str = DEFAULT_THEME) -> Tokens:
    """Style ``widget`` and its children (dialogs with this parent included)."""
    t = tokens(name)
    widget.setStyleSheet(build_qss(t))
    return t
