"""Home (05A, redesigned in 05L): corporate hero, indicators, recent analyses and open items.

Every number comes from the database; nothing is estimated. The synthetic demo and the data
folder use moved to Settings (05L). PDFs dropped anywhere on the hero go to New analysis; nothing
starts by itself.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDropEvent,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from gearinspect.localization import Translator
from gearinspect.persistence.repository import OpenItems, RunSummary

from . import branding
from .common import heading, item
from .shell import card
from .svg_icons import icon
from .theme import Tokens
from .theme import tokens as theme_tokens
from .widgets import StatTile, banner, muted

HERO_HEIGHT = 190


def _pdf_paths(event: QDragEnterEvent | QDropEvent) -> list[Path]:
    urls = event.mimeData().urls() if event.mimeData().hasUrls() else []
    return [Path(u.toLocalFile()) for u in urls if u.isLocalFile() and u.toLocalFile().lower().endswith(".pdf")]


class HeroPanel(QFrame):
    """Navy panel with a local aircraft photograph on the right; accepts dropped PDF files."""

    files_dropped = Signal(list)

    def __init__(self, tokens: Tokens) -> None:
        super().__init__()
        self.setObjectName("hero")
        self._t = tokens
        self._scaled: tuple[QSize, QPixmap] | None = None
        self._active = False
        self.setAcceptDrops(True)
        self.setFixedHeight(HERO_HEIGHT)
        self.setMinimumWidth(200)
        # 05L rev 2: a slow, optional background animation (blueprint gear); off in Settings
        self._phase = 0.0
        self._animated = False
        self._timer = QTimer(self)
        self._timer.setInterval(80)  # about 12 frames/s, only while visible
        self._timer.timeout.connect(self._tick)

    def set_animated(self, on: bool) -> None:
        self._animated = bool(on)
        self._sync_timer()

    @property
    def animated(self) -> bool:
        return self._animated

    def _sync_timer(self) -> None:
        if self._animated and self.isVisible():
            self._timer.start()
        else:
            self._timer.stop()

    def _tick(self) -> None:
        self._phase = (self._phase + 0.01) % 1.0
        self.update()

    def showEvent(self, event: Any) -> None:  # noqa: N802
        super().showEvent(event)
        self._sync_timer()

    def hideEvent(self, event: Any) -> None:  # noqa: N802
        super().hideEvent(event)
        self._timer.stop()

    def _photo(self, size: QSize) -> QPixmap:
        if self._scaled is not None and self._scaled[0] == size:
            return self._scaled[1]
        source = branding.photo("hero")
        if source.isNull():
            scaled = QPixmap()
        else:
            ratio = self.devicePixelRatioF()
            scaled = source.scaled(QSize(round(size.width() * ratio), round(size.height() * ratio)),
                                   Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                   Qt.TransformationMode.SmoothTransformation)
            scaled.setDevicePixelRatio(ratio)
        self._scaled = (size, scaled)
        return scaled

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        t = theme_tokens()  # the theme in use (05L rev 2: switchable)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(rect, t.radius + 2, t.radius + 2)
        painter.setClipPath(path)
        painter.fillRect(rect, QColor(t.navy))
        # photograph on the right 62 %, cropped to cover, faded into the navy on its left edge
        photo_width = rect.width() * 0.62
        target = QRectF(rect.right() - photo_width, rect.top(), photo_width, rect.height())
        pixmap = self._photo(QSize(round(target.width()), round(target.height())))
        if not pixmap.isNull():
            logical = QSize(round(pixmap.width() / pixmap.devicePixelRatio()),
                            round(pixmap.height() / pixmap.devicePixelRatio()))
            dx = (logical.width() - target.width()) / 2
            dy = (logical.height() - target.height()) / 2
            painter.drawPixmap(target, pixmap, QRectF(dx * pixmap.devicePixelRatio(), dy * pixmap.devicePixelRatio(),
                                                      target.width() * pixmap.devicePixelRatio(),
                                                      target.height() * pixmap.devicePixelRatio()))
        fade = QLinearGradient(target.left(), 0, target.left() + target.width() * 0.55, 0)
        navy = QColor(t.navy)
        fade.setColorAt(0.0, navy)
        clear = QColor(navy)
        clear.setAlpha(40)
        fade.setColorAt(1.0, clear)
        painter.fillRect(target, fade)
        # engineering texture over the navy part (decorative; the gear turns slowly when animated)
        branding.draw_blueprint(painter, QRectF(rect.left(), rect.top(), rect.width() * 0.62, rect.height()),
                                "#ffffff", alpha=12, step=22, phase=self._phase)
        # controlled red accent line
        painter.fillRect(QRectF(rect.left(), rect.bottom() - 3, rect.width() * 0.3, 3), QColor(t.brand_red))
        if self._active:
            painter.setPen(QColor(t.accent_soft))
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), t.radius + 2, t.radius + 2)
        painter.end()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if _pdf_paths(event):
            self._active = True
            self.update()
            event.acceptProposedAction()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:  # noqa: N802
        self._active = False
        self.update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        self._active = False
        self.update()
        paths = _pdf_paths(event)
        if paths:
            event.acceptProposedAction()
            self.files_dropped.emit(paths)


class HomePage(QWidget):
    new_inspection_requested = Signal()
    open_run_requested = Signal(str)
    files_dropped = Signal(list)
    show_history_requested = Signal()

    def __init__(self, tr: Translator, tokens: Tokens | None = None) -> None:
        super().__init__()
        self._tr = tr
        tk = tokens or theme_tokens()
        self._runs: list[RunSummary] = []
        self._user_name = ""
        self._names: dict[str, str] = {}
        self._open: OpenItems | None = None
        self.heading = heading(QLabel())  # hidden: the header shows the page title
        # hero
        self.hero = HeroPanel(tk)
        self.drop_zone = self.hero
        self.hero.files_dropped.connect(self.files_dropped)
        self.hero_title = QLabel("GearInspect AI")
        self.hero_title.setObjectName("heroTitle")
        self.hero_text = QLabel()
        self.hero_text.setObjectName("heroText")
        self.hero_text.setWordWrap(True)
        self.new_button = QPushButton()
        self.new_button.setObjectName("hero")
        self.new_button.setIcon(icon("file-plus", "#ffffff", None, tk.icon_size))
        self.new_button.setIconSize(QSize(tk.icon_size, tk.icon_size))
        self.new_button.clicked.connect(self.new_inspection_requested)
        self.welcome = QLabel()  # 05L rev 2: greets the signed-in user
        self.welcome.setObjectName("heroNote")
        self.credit = QLabel(branding.CREDITS["hero"])
        self.credit.setObjectName("heroNote")
        self.credit.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom)
        button_row = QHBoxLayout()
        button_row.addWidget(self.new_button)
        button_row.addStretch(1)
        text = QVBoxLayout()
        text.setSpacing(6)
        text.addWidget(self.welcome)
        text.addWidget(self.hero_title)
        text.addWidget(self.hero_text)
        text.addStretch(1)
        text.addLayout(button_row)
        hero_layout = QHBoxLayout(self.hero)
        hero_layout.setContentsMargins(22, 14, 12, 10)
        hero_layout.addLayout(text, 6)
        hero_layout.addStretch(2)
        hero_layout.addWidget(self.credit, 0, Qt.AlignmentFlag.AlignBottom)
        # safety: readers are candidates (always visible, never only in a tool tip)
        self.candidate_warning = banner("warningBanner")
        self.disclaimer = muted()  # kept for its text; the warning already says it
        self.disclaimer.hide()
        # indicators
        self.tile_runs, self.tile_review = StatTile("accent"), StatTile("warning")
        self.tile_insufficient, self.tile_synthetic = StatTile("warning"), StatTile("accent")
        tiles = QHBoxLayout()
        tiles.setSpacing(10)
        for tile in (self.tile_runs, self.tile_review, self.tile_insufficient, self.tile_synthetic):
            tile.clicked.connect(self.show_history_requested)
            tiles.addWidget(tile)
        # recent analyses
        self.recent_label = QLabel()
        recent_card, recent = card(self.recent_label)
        self.recent_table = QTableWidget(0, 7)
        self.recent_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.recent_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.recent_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.recent_table.verticalHeader().hide()
        self.recent_table.setAlternatingRowColors(True)
        self.recent_table.setShowGrid(False)
        self.recent_table.setWordWrap(False)
        header = self.recent_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)  # headers never clipped
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(70)
        header.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)  # the name gives way, no verdict is cut
        header.moveSection(6, 1)  # which part or file, beside the date
        self.recent_table.cellActivated.connect(self._row_activated)
        self.recent_table.cellDoubleClicked.connect(self._row_activated)
        self.recent_table.setMinimumHeight(110)
        self.recent_hint = muted()
        self.all_button = QPushButton()
        self.all_button.setObjectName("flat")
        self.all_button.clicked.connect(self.show_history_requested)
        hint_row = QHBoxLayout()
        hint_row.addWidget(self.recent_hint, 1)
        hint_row.addWidget(self.all_button)
        recent.addWidget(self.recent_table, 1)
        recent.addLayout(hint_row)
        # open items
        self.pending_label = QLabel()
        pending_card, pending = card(self.pending_label)
        self.pending_counts = muted()
        self.pending_list = QListWidget()
        self.pending_list.itemActivated.connect(self._activated)
        self.pending_list.itemDoubleClicked.connect(self._activated)
        self.pending_list.setMinimumHeight(60)
        self.pending_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.pending_list.setSpacing(3)
        pending.addWidget(self.pending_counts)
        pending.addWidget(self.pending_list, 1)
        pending_card.setMinimumWidth(220)
        lower = QHBoxLayout()
        lower.setSpacing(10)
        lower.addWidget(recent_card, 5)
        lower.addWidget(pending_card, 2)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(10)
        layout.addWidget(self.heading)
        layout.addWidget(self.hero)
        layout.addWidget(self.candidate_warning)
        layout.addLayout(tiles)
        layout.addLayout(lower, 1)

    def set_user_name(self, name: str) -> None:
        self._user_name = name
        self.welcome.setText(self._tr.t("home.welcome", name=name) if name else "")
        self.welcome.setVisible(bool(name))

    # -- data ------------------------------------------------------------------------
    def set_runs(self, runs: list[RunSummary]) -> None:
        self._runs = runs[:10]
        self._render_runs()

    def set_open_items(self, items: OpenItems | None) -> None:
        self._open = items
        self._render_open()

    def _row_activated(self, row: int, _column: int = 0) -> None:
        cell = self.recent_table.item(row, 0)
        run_id = cell.data(Qt.ItemDataRole.UserRole) if cell is not None else None
        if run_id:
            self.open_run_requested.emit(str(run_id))

    def _activated(self, entry: QListWidgetItem) -> None:
        run_id = entry.data(Qt.ItemDataRole.UserRole)
        if run_id:
            self.open_run_requested.emit(str(run_id))

    # -- rendering -------------------------------------------------------------------
    def _run_text(self, r: RunSummary) -> str:
        t = self._tr.t
        tag = t("history.synthetic") if r.is_synthetic else t("history.real")
        text = f"[{tag}] {r.created_at[:19].replace('T', ' ')} — {t('verdict.' + r.program_verdict)}"
        if r.drawing_verdict:
            text += " · " + t("home.drawing_verdict", verdict=t("verdict." + r.drawing_verdict))
        return text

    def set_names(self, names: dict[str, str]) -> None:
        """Part code or file name of the listed analyses, so a row can be recognised."""
        self._names = names

    def _render_runs(self) -> None:
        t = self._tr.t
        table = self.recent_table
        table.setHorizontalHeaderLabels([t("history.col.date"), t("history.col.data"), t("history.col.program"),
                                         t("history.col.drawing"), t("history.col.device"), t("history.col.human"),
                                         t("history.col.part")])
        table.setRowCount(len(self._runs))
        for row, r in enumerate(self._runs):
            cells = (r.created_at[:16].replace("T", " "),
                     t("history.synthetic") if r.is_synthetic else t("history.real"),
                     t("verdict." + r.program_verdict),
                     t("verdict." + r.drawing_verdict) if r.drawing_verdict else "—",
                     t("device." + r.device_verdict) if r.device_verdict else "—",
                     t("disposition." + r.human_disposition) if r.human_disposition else "—",
                     self._names.get(r.id, "—"))
            for column, text in enumerate(cells):
                table.setItem(row, column, item(text, r.id if column == 0 else None))
        # "real" on every row says nothing: the column is shown once a synthetic analysis is among them
        table.setColumnHidden(1, bool(self._runs) and not any(r.is_synthetic for r in self._runs))
        self.recent_hint.setText("" if self._runs else t("home.no_runs"))
        self.recent_hint.setVisible(not self._runs)
        self.recent_table.setToolTip(t("home.open_hint"))

    def _render_open(self) -> None:
        t = self._tr.t
        self.pending_list.clear()
        o = self._open
        if o is None:
            self.pending_counts.setText("—")
            for tile in (self.tile_runs, self.tile_review, self.tile_insufficient, self.tile_synthetic):
                tile.set("—", "")
            self._caption_tiles()
            return
        if not (o.review_required or o.insufficient_data):
            self.pending_counts.setText(t("home.pending_none", runs=o.latest_runs))
        else:
            self.pending_counts.setText(t("home.pending_counts", review=o.review_required,
                                          insufficient=o.insufficient_data, runs=o.latest_runs))
        first, _, rest = self.pending_counts.text().partition("\n")  # P5: the explanation is the tool tip
        self.pending_counts.setText(first)
        self.pending_counts.setToolTip(rest)
        for r in o.pending:
            name = self._names.get(r.id) or r.created_at[:16].replace("T", " ")
            entry = QListWidgetItem(f"{name}\n{t('verdict.' + r.program_verdict)}")
            entry.setToolTip(self._run_text(r))
            entry.setData(Qt.ItemDataRole.UserRole, r.id)
            self.pending_list.addItem(entry)
        self._caption_tiles()

    def _caption_tiles(self) -> None:
        t = self._tr.t
        o = self._open
        values: tuple[Any, ...] = ((o.latest_runs, o.review_required, o.insufficient_data, o.synthetic_latest)
                                   if o is not None else ("—",) * 4)
        self.tile_runs.set(str(values[0]), t("home.tile.runs"))
        self.tile_review.set(str(values[1]), t("home.tile.review"),
                             "warning" if o is not None and o.review_required else "accent")
        self.tile_insufficient.set(str(values[2]), t("home.tile.insufficient"),
                                   "warning" if o is not None and o.insufficient_data else "accent")
        self.tile_synthetic.set(str(values[3]), t("home.tile.synthetic"), "accent")

    def retranslate(self) -> None:
        t = self._tr.t
        self.heading.setText(t("home.heading"))
        self.hero_text.setText(t("home.hero_text"))
        self.hero_text.setToolTip(t("home.hero_text_tip"))
        self.new_button.setText(t("home.new_inspection"))
        self.new_button.setToolTip(t("home.new_inspection_tip"))
        self.hero.setToolTip(t("home.drop_here"))  # 05L rev 2: secondary hint in a tool tip
        self.set_user_name(self._user_name)
        self.candidate_warning.setText(t("home.candidate_warning"))
        self.candidate_warning.setToolTip(t("home.candidate_warning_tip"))
        self.disclaimer.setText(t("app.decision_support"))
        self.recent_label.setText(t("home.recent"))
        self.all_button.setText(t("home.all_analyses"))
        self.pending_label.setText(t("home.pending"))
        self._render_runs()
        self._render_open()
