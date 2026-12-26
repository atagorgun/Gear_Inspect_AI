"""P5: the overview of one analysis - the first thing a person sees.

Top to bottom: five counts, the four separate verdicts, the short assessment (the local model's choice
of the program's findings, or the program's own text), two small charts, and the long explanations
folded away under "Show details". Nothing is computed here beyond what is shown from the program's
views; no verdict is combined or changed.
"""

from __future__ import annotations

from html import escape
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from gearinspect.ai import findings
from gearinspect.app import tolerance_analysis
from gearinspect.domain import notation
from gearinspect.localization import Translator

from .charts import Bar, BarChart
from .common import num_units
from .widgets import set_tone

TILES = (("within", "ok"), ("outside", "danger"), ("pending", "warning"), ("unread", "warning"),
         ("coverage", "accent"))
SECTIONS = (("brief_general", None), ("brief_critical", "overview.critical"), ("brief_checks", "overview.checks"),
            ("brief_missing", None))


class Tile(QFrame):
    def __init__(self, tone: str) -> None:
        super().__init__()
        self.setObjectName("statTile")
        self._tone = tone
        self.value = QLabel("—")
        self.value.setObjectName("statValue")
        self.caption = QLabel()
        self.caption.setObjectName("statLabel")
        self.caption.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 4, 10, 6)
        layout.setSpacing(0)
        layout.addWidget(self.value)
        layout.addWidget(self.caption)

    def show_value(self, text: str, highlight: bool) -> None:
        self.value.setText(text)
        set_tone(self, self._tone if highlight else "muted")


def assessment_html(tr: Translator, brief: dict[str, list[str]]) -> str:
    """The short assessment as simple rich text: paragraphs and two short lists."""
    out = []
    for key, title in SECTIONS:
        lines = brief.get(key) or []
        if not lines:
            continue
        if title:
            out.append(f"<p style='margin:6px 0 2px 0'><b>{escape(tr.t(title))}</b></p><ul style='margin:0'>"
                       + "".join(f"<li>{escape(num_units(x))}</li>" for x in lines) + "</ul>")
        elif key == "brief_missing":
            out.append(f"<p style='margin:6px 0 0 0'>⚠ {escape(num_units(' '.join(lines)))}</p>")
        else:
            out.append(f"<p style='margin:0'>{escape(num_units(' '.join(lines)))}</p>")
    return "".join(out)


class OverviewPanel(QWidget):
    regenerate_requested = Signal()
    source_requested = Signal(str, int, str, str)  # 06C: document, page, region, title

    def __init__(self, tr: Translator, cards: list[QFrame], details: list[QWidget]) -> None:
        super().__init__()
        self._tr = tr
        self.tiles = {key: Tile(tone) for key, tone in TILES}
        tiles = QHBoxLayout()
        tiles.setSpacing(8)
        for tile in self.tiles.values():
            tiles.addWidget(tile, 1)
        self.cards_row = QGridLayout()
        self.cards_row.setSpacing(8)
        for i, card in enumerate(cards):
            self.cards_row.addWidget(card, 0, i)
            self.cards_row.setColumnStretch(i, 1)

        assessment = QFrame()
        assessment.setObjectName("card")
        self.title = QLabel()
        self.title.setObjectName("cardTitle")
        self.busy = QProgressBar()
        self.busy.setRange(0, 0)
        self.busy.setTextVisible(False)
        self.busy.setFixedSize(70, 8)
        self.state = QLabel()
        self.state.setObjectName("muted")
        self.regenerate = QPushButton()
        self.regenerate.setObjectName("flat")
        self.regenerate.clicked.connect(self.regenerate_requested)
        head = QHBoxLayout()
        head.addWidget(self.title)
        head.addStretch(1)
        head.addWidget(self.busy)
        head.addWidget(self.state)
        head.addWidget(self.regenerate)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.TextFormat.RichText)
        self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box = QVBoxLayout(assessment)
        box.setContentsMargins(12, 8, 12, 10)
        box.addLayout(head)
        box.addWidget(self.text)
        # 06C: the documents the assessment's background information came from (folded away)
        self.sources_toggle = QToolButton()
        self.sources_toggle.setCheckable(True)
        self.sources_toggle.setObjectName("button")
        self.sources_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.sources_toggle.toggled.connect(self._toggle_sources)
        self.sources_text = QLabel()
        self.sources_text.setWordWrap(True)
        self.sources_text.setTextFormat(Qt.TextFormat.RichText)
        self.sources_text.linkActivated.connect(self._open_source)
        self._sources: list[dict[str, Any]] = []
        box.addWidget(self.sources_toggle, 0, Qt.AlignmentFlag.AlignLeft)
        box.addWidget(self.sources_text)
        self.sources_toggle.setVisible(False)
        self.sources_text.setVisible(False)

        self.top_title = QLabel()
        self.top_title.setObjectName("sectionTitle")
        self.top_chart = BarChart()
        self.group_title = QLabel()
        self.group_title.setObjectName("sectionTitle")
        self.group_chart = BarChart()
        charts = QHBoxLayout()
        charts.setSpacing(8)
        self.chart_frames = []
        for title, chart in ((self.top_title, self.top_chart), (self.group_title, self.group_chart)):
            frame = QFrame()
            frame.setObjectName("card")
            inner = QVBoxLayout(frame)
            inner.setContentsMargins(12, 8, 12, 8)
            inner.addWidget(title)
            inner.addWidget(chart)
            inner.addStretch(1)
            charts.addWidget(frame, 1)
            self.chart_frames.append(frame)

        self.details_toggle = QToolButton()
        self.details_toggle.setCheckable(True)
        self.details_toggle.setObjectName("button")
        self.details_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.details_toggle.toggled.connect(self._toggle_details)
        self.details = QWidget()
        below = QVBoxLayout(self.details)
        below.setContentsMargins(0, 0, 0, 0)
        for widget in details:
            below.addWidget(widget)
        self.details.setVisible(False)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(2, 8, 8, 8)
        layout.setSpacing(8)
        layout.addLayout(tiles)
        layout.addLayout(self.cards_row)
        layout.addWidget(assessment)
        layout.addLayout(charts)
        layout.addWidget(self.details_toggle, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.details)
        layout.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        self.busy.setVisible(False)
        self.retranslate()

    def _toggle_sources(self, on: bool) -> None:
        self.sources_text.setVisible(on and bool(self._sources))

    def _open_source(self, link: str) -> None:
        if link.isdigit() and int(link) < len(self._sources):
            s = self._sources[int(link)]
            self.source_requested.emit(str(s["object_id"]), int(s.get("page") or 1), str(s.get("region") or ""),
                                       str(s.get("title") or s.get("label") or ""))

    def show_sources(self, comment: Any) -> None:
        self._sources = [s for s in (comment.sources if comment is not None else ()) if s.get("kind") == "LIBRARY"]
        sections = dict(comment.sections) if comment is not None else {}
        lines = [f"<li>{escape(num_units(x))}</li>" for x in sections.get("knowledge_ai", ())]
        links = [f'<p><a href="{i}">[{escape(str(s.get("id")))}] {escape(str(s.get("label")))}</a></p>'
                 for i, s in enumerate(self._sources)]
        head = f"<p><i>{escape(self._tr.t('overview.sources_note'))}</i></p><ul>{''.join(lines)}</ul>" if lines else ""
        self.sources_text.setText(head + "".join(links))
        self.sources_toggle.setVisible(bool(self._sources))
        self.sources_toggle.setText(self._tr.t("overview.sources", n=len(self._sources)))
        self._toggle_sources(self.sources_toggle.isChecked())

    def _toggle_details(self, on: bool) -> None:
        self.details.setVisible(on)
        self.details_toggle.setText(self._tr.t("overview.hide_details" if on else "overview.show_details"))

    def retranslate(self) -> None:
        t = self._tr.t
        for key, tile in self.tiles.items():
            tile.caption.setText(t(f"overview.tile.{key}"))
            tile.setToolTip(t(f"overview.tile.{key}_tip"))
        self.title.setText(t("overview.assessment"))
        self.regenerate.setText(t("commentary.regenerate"))
        self.top_title.setText(t("overview.chart.top"))
        self.group_title.setText(t("overview.chart.groups"))
        for chart in (self.top_chart, self.group_chart):
            chart.setToolTip(t("overview.chart.tip"))
        self._toggle_details(self.details_toggle.isChecked())

    # -- data --------------------------------------------------------------
    def show_counts(self, views: list[Any], reading: Any) -> None:
        within = sum(v.numeric == "WITHIN" for v in views)
        outside = sum(v.numeric == "OUTSIDE" for v in views)
        pending = sum(v.pending for v in views)
        unread = sum(v.numeric == "NOT_READ" for v in views)
        for key, number in (("within", within), ("outside", outside), ("pending", pending), ("unread", unread)):
            self.tiles[key].show_value(str(number), number > 0)
        read = len(views) - unread
        expected = reading.expected if reading is not None and reading.expected else len(views)
        read = min(read, expected)
        coverage = f"{read}/{expected}" if expected else "—"
        self.tiles["coverage"].show_value(coverage, bool(expected) and read < expected)

    def show_charts(self, views: list[Any]) -> None:
        analysis = tolerance_analysis.analyse(views)
        ranked = [r for r in analysis.ranking if r.usage_pct is not None]
        bars = []
        for r in ranked[:5]:
            row = {"parameter": r.parameter_id, "flank": r.flank, "tooth": r.tooth}
            bars.append(Bar(findings.where(row, self._tr), r.usage_pct,
                            "danger" if r.numeric == "OUTSIDE" else "accent"))
        self.top_chart.set_bars(bars)
        groups: dict[tuple[str, str], int] = {}
        for r in ranked:
            group = notation.view(r.parameter_id).group.value
            if group in ("PROFILE", "HELIX") and r.flank in ("LEFT", "RIGHT"):
                groups[(group, r.flank)] = max(groups.get((group, r.flank), 0), r.usage_pct)
        self.group_chart.set_bars([
            Bar(f"{self._tr.t('param.group.' + g)} · {self._tr.t('flank.' + f)}", pct, f.lower())
            for (g, f), pct in sorted(groups.items(), key=lambda kv: (kv[0][0] != "PROFILE", kv[0][1]))])
        self.chart_frames[0].setVisible(bool(self.top_chart.bars))
        self.chart_frames[1].setVisible(bool(self.group_chart.bars))

    def show_assessment(self, brief: dict[str, list[str]], comment: Any, preparing: bool) -> None:
        t = self._tr.t
        self.text.setText(assessment_html(self._tr, brief) or escape(t("overview.no_assessment")))
        self.busy.setVisible(preparing)
        if preparing:
            state, tip = t("overview.preparing"), ""
        elif comment is not None and comment.from_model:
            state, tip = t("overview.by_model"), t("overview.by_model_tip", model=comment.model or "—",
                                                   when=comment.created_at[:16].replace("T", " "))
        else:
            state, tip = t("overview.by_program"), t("overview.by_program_tip")
        self.state.setText(state)
        self.state.setToolTip(tip)
        self.show_sources(comment)
