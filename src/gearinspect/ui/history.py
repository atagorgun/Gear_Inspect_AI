"""History: runs, per-row results, source evidence, corrections and Excel export."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any
from uuid import UUID

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from gearinspect.app.corrections import CorrectionError
from gearinspect.app.services import AnalysisService
from gearinspect.localization import SUPPORTED_LANGUAGES, Translator
from gearinspect.persistence.repository import RunSummary

from .common import heading, item, limits_text, um
from .dialogs import ExplanationDialog, ReviewDialog, explanation_text
from .tasks import BackgroundTask

_log = logging.getLogger(__name__)
RENDER_SCALE = 2.0
CONTEXT_POINTS = 60  # page band shown above/below the evidence region
CONTEXT_LEFT_POINTS = 230  # enough to include the row label to the left of a value
CONTEXT_RIGHT_POINTS = 120

RUN_COLUMNS = ("history.col.date", "history.col.data", "history.col.program", "history.col.device",
               "history.col.human", "history.col.scope", "history.col.rows")
RESULT_COLUMNS = ("results.col.parameter", "results.col.tooth", "results.col.flank", "results.col.raw",
                  "results.col.limits", "results.col.device", "results.col.nominal",
                  "results.col.verdict", "results.col.margin", "results.col.reasons")


class HistoryPage(QWidget):
    refresh_requested = Signal()
    run_created = Signal(str)  # a correction produced a new run

    def __init__(self, tr: Translator, service: AnalysisService) -> None:
        super().__init__()
        self._tr = tr
        self._service = service
        self._runs: list[RunSummary] = []
        self._selected_id: str | None = None
        self._selected_obs: str | None = None
        self._snapshot: dict[str, Any] | None = None
        self._page_cache: dict[tuple[str, int], bytes | None] = {}
        self._message: str = ""
        self._tasks: list[BackgroundTask] = []
        self.last_explanation: str | None = None

        self.heading = heading(QLabel())
        self.refresh = QPushButton()
        self.refresh.clicked.connect(self.refresh_requested)
        self.runs_table = QTableWidget(0, len(RUN_COLUMNS))
        self.runs_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.runs_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.runs_table.itemSelectionChanged.connect(self._on_select_run)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.results_table = QTableWidget(0, len(RESULT_COLUMNS))
        self.results_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.results_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.results_table.itemSelectionChanged.connect(self._on_select_row)

        self.evidence_text = QLabel()
        self.evidence_text.setWordWrap(True)
        self.evidence_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.evidence_image = QLabel()
        self.evidence_image.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        scroll = QScrollArea()
        self._evidence_scroll = scroll
        scroll.setWidget(self.evidence_image)
        scroll.setWidgetResizable(True)
        self.confirm_button = QPushButton()
        self.confirm_button.clicked.connect(lambda: self._review("confirm"))
        self.correct_button = QPushButton()
        self.correct_button.clicked.connect(lambda: self._review("correct"))
        self.export_language = QComboBox()
        self.export_language.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        for code in SUPPORTED_LANGUAGES:
            self.export_language.addItem(code, code)
        self.export_button = QPushButton()
        self.export_button.clicked.connect(self._export_clicked)
        self.explain_button = QPushButton()
        self.explain_button.clicked.connect(self.explain_selected)
        self.cross_check_button = QPushButton()
        self.cross_check_button.clicked.connect(self.cross_check_selected)
        self.message = QLabel()
        self.message.setWordWrap(True)

        top = QHBoxLayout()
        top.addWidget(self.heading)
        top.addStretch(1)
        top.addWidget(self.explain_button)
        top.addWidget(self.export_language)
        top.addWidget(self.export_button)
        top.addWidget(self.refresh)
        actions = QHBoxLayout()
        actions.addWidget(self.confirm_button)
        actions.addWidget(self.correct_button)
        actions.addWidget(self.cross_check_button)
        actions.addStretch(1)
        evidence = QWidget()
        ev_layout = QVBoxLayout(evidence)
        ev_layout.setContentsMargins(0, 0, 0, 0)
        ev_layout.addWidget(self.evidence_text)
        ev_layout.addLayout(actions)
        ev_layout.addWidget(scroll, 1)
        lower = QSplitter(Qt.Orientation.Horizontal)
        lower.addWidget(self.results_table)
        lower.addWidget(evidence)
        lower.setSizes([650, 450])
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.runs_table, 2)
        layout.addWidget(self.summary)
        layout.addWidget(lower, 4)
        layout.addWidget(self.message)

    # -- data ------------------------------------------------------------------
    def set_runs(self, runs: list[RunSummary]) -> None:
        self._runs = runs
        self._render()

    def select_run(self, run_id: str) -> None:
        self._selected_id = run_id
        self._selected_obs = None
        self._render()

    def _on_select_run(self) -> None:
        rows = self.runs_table.selectionModel().selectedRows()
        if rows:
            new_id = self._runs[rows[0].row()].id
            if new_id != self._selected_id:
                self._selected_id, self._selected_obs = new_id, None
            self._render_details()

    def _on_select_row(self) -> None:
        rows = self.results_table.selectionModel().selectedRows()
        if rows:
            self._selected_obs = self.results_table.item(rows[0].row(), 0).data(Qt.ItemDataRole.UserRole)
        self._render_evidence()

    # -- rendering -------------------------------------------------------------
    def _render(self) -> None:
        t = self._tr.t
        self.runs_table.blockSignals(True)
        self.runs_table.clearSelection()
        self.runs_table.setHorizontalHeaderLabels([t(k) for k in RUN_COLUMNS])
        self.runs_table.setRowCount(len(self._runs))
        for i, r in enumerate(self._runs):
            values = (
                r.created_at[:19].replace("T", " "),
                t("history.synthetic") if r.is_synthetic else t("history.real"),
                t("verdict." + r.program_verdict),
                t("device." + r.device_verdict),
                t("disposition." + r.human_disposition),
                t("scope." + r.requirement_scope),
                str(r.result_count),
            )
            for j, v in enumerate(values):
                self.runs_table.setItem(i, j, item(v))
            if r.id == self._selected_id:
                self.runs_table.selectRow(i)
        self.runs_table.resizeColumnsToContents()
        self.runs_table.blockSignals(False)
        self._render_details()

    def _render_details(self) -> None:
        t = self._tr.t
        self.results_table.blockSignals(True)
        self.results_table.clearSelection()
        self.results_table.setHorizontalHeaderLabels([t(k) for k in RESULT_COLUMNS])
        snap = self._service.run_snapshot(self._selected_id) if self._selected_id else None
        self._snapshot = snap
        if snap is None:
            self.summary.setText(t("history.select_run"))
            self.results_table.setRowCount(0)
            self.results_table.blockSignals(False)
            self._render_evidence()
            return
        sv = snap["scoped_verdict"]
        missing = ", ".join(sv["missing_parameters"]) or t("history.none")
        text = t("history.run_summary", scope=t("scope." + sv["scope"]), policy=sv["policy_id"],
                 verdict=t("verdict." + sv["verdict"]), missing=missing)
        if sv["nominal_only"]:
            text += "\n" + t("history.nominal_only")
        info = snap.get("report_info")
        if info:
            text += "\n" + t("history.report_info", layout=info["layout"] or "—",
                             part=info["part_number_raw"] or "—", language=info["language"] or "—")
        if snap.get("parent_run_id"):
            text += "\n" + t("history.parent", parent=snap["parent_run_id"][:8])
        if snap["is_synthetic"]:
            text = f"[{t('history.synthetic')}] " + text
        self.summary.setText(text)
        obs_by_id = {o["id"]: o for o in snap["observations"]}
        self.results_table.setRowCount(len(snap["results"]))
        for i, r in enumerate(snap["results"]):
            o = obs_by_id[r["observation_id"]]
            values = (
                r["parameter_id"],
                "" if o["tooth"] is None else str(o["tooth"]),
                t("flank." + o["flank"]),
                f"{o['raw_value'] or '—'} {o['raw_unit'] or ''}".strip(),
                limits_text(r["evaluated_bound"]),
                t("device." + r["device_result"]),
                t("verdict." + r["nominal_verdict"]) if r["nominal_verdict"] else "—",
                t("verdict." + r["verdict"]),
                um(r["margin"]["value"]) if r["margin"] else "—",
                "; ".join(t("reason." + c) for c in r["reason_codes"]),
            )
            for j, v in enumerate(values):
                self.results_table.setItem(i, j, item(v, o["id"] if j == 0 else None))
            if o["id"] == self._selected_obs:
                self.results_table.selectRow(i)
        self.results_table.resizeColumnsToContents()
        self.results_table.blockSignals(False)
        self._render_evidence()

    def _observation(self) -> dict[str, Any] | None:
        if not self._snapshot or not self._selected_obs:
            return None
        return next((o for o in self._snapshot["observations"] if o["id"] == self._selected_obs), None)

    def _render_evidence(self) -> None:
        t = self._tr.t
        o = self._observation()
        has_run = self._snapshot is not None
        self.export_button.setEnabled(has_run)
        self.explain_button.setEnabled(has_run and not self._busy())
        ai = self._service.ai_settings() if o is not None else None  # small local file
        self.cross_check_button.setEnabled(o is not None and o["value"] is not None and not self._busy()
                                           and ai is not None and ai.enabled and bool(ai.vision_model.strip()))
        self.correct_button.setEnabled(o is not None)
        self.confirm_button.setEnabled(o is not None and o["value"] is not None)
        self.evidence_image.clear()
        if o is None:
            self.evidence_text.setText(t("evidence.select_row"))
            return
        ev = o["evidence"][0] if o["evidence"] else None
        if ev is None:
            self.evidence_text.setText(t("evidence.none"))
            return
        bbox = ev.get("bbox")
        region = (f"{bbox['x0']}, {bbox['y0']} – {bbox['x1']}, {bbox['y1']}" if bbox else "—")
        self.evidence_text.setText(t("evidence.info", page=ev["page_index"] + 1, region=region,
                                     text=ev["original_text"], method=ev["extraction_method"],
                                     state=o["verification_state"]))
        pixmap = self._evidence_pixmap(ev)
        if pixmap is None:
            self.evidence_text.setText(self.evidence_text.text() + "\n" + t("evidence.no_image"))
        else:
            self.evidence_image.setPixmap(pixmap)

    def _evidence_pixmap(self, ev: dict[str, Any]) -> QPixmap | None:
        doc_id = self._snapshot.get("document_id") if self._snapshot else None
        if not doc_id:
            return None
        key = (doc_id, ev["page_index"])
        if key not in self._page_cache:
            try:
                self._page_cache[key] = self._service.page_image(doc_id, ev["page_index"], RENDER_SCALE)
            except Exception:  # rendering is optional; evidence text stays visible
                _log.exception("page render failed")
                self._page_cache[key] = None
        png = self._page_cache[key]
        if png is None:
            return None
        pixmap = QPixmap()
        pixmap.loadFromData(png, "PNG")
        bbox = ev.get("bbox")
        if not bbox or ev.get("rotation", 0) != 0:
            return pixmap  # S2 highlights unrotated pages only
        s = RENDER_SCALE
        x0, y0, x1, y1 = (float(bbox[k]) * s for k in ("x0", "y0", "x1", "y1"))
        painter = QPainter(pixmap)
        painter.setPen(QPen(QColor(220, 0, 0), 3))
        painter.drawRect(QRect(int(x0) - 3, int(y0) - 3, int(x1 - x0) + 6, int(y1 - y0) + 6))
        painter.end()
        top = max(0, int(y0 - CONTEXT_POINTS * s))
        height = min(pixmap.height() - top, int((y1 - y0) + 2 * CONTEXT_POINTS * s))
        left = max(0, int(x0 - CONTEXT_LEFT_POINTS * s))
        width = min(pixmap.width() - left, int((x1 - x0) + (CONTEXT_LEFT_POINTS + CONTEXT_RIGHT_POINTS) * s))
        crop = pixmap.copy(left, top, width, height)
        available = self._evidence_scroll.viewport().width() - 4
        if 100 < available < crop.width():  # fit the panel so the highlight is always visible
            crop = crop.scaledToWidth(available, Qt.TransformationMode.SmoothTransformation)
        return crop

    # -- actions ---------------------------------------------------------------
    def _review(self, mode: str) -> None:
        o = self._observation()
        if o is None or self._selected_id is None:
            return
        dialog = ReviewDialog(self._tr, mode, f"{o['parameter_id']}: {o['raw_value'] or '—'} {o['raw_unit'] or ''}",
                              self, ocr_context=self.ocr_context(o))
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.apply_review(mode, dialog.values())

    def ocr_context(self, o: dict[str, Any]) -> str | None:
        """For OCR-read rows: the value, unit and limits the confirmation covers."""
        if not any(str(e.get("extraction_method", "")).startswith("OCR") for e in o["evidence"]):
            return None
        result = next((r for r in (self._snapshot or {}).get("results", [])
                       if r.get("observation_id") == o["id"]), None)
        limits = limits_text(result["evaluated_bound"]) if result is not None else "—"
        return f"{o['raw_value'] or '—'} {o['raw_unit'] or '?'} · {limits}"

    # -- advisory AI -------------------------------------------------------------
    def _busy(self) -> bool:
        return any(t.running for t in self._tasks)

    def _run(self, fn: Any, done: Any) -> BackgroundTask:
        task = BackgroundTask(fn, self)
        task.done.connect(done)
        task.done.connect(lambda *_a: self._task_finished(task))
        self._tasks.append(task)
        task.start()
        self._render_evidence()
        return task

    def _task_finished(self, task: BackgroundTask) -> None:
        if task in self._tasks:
            self._tasks.remove(task)
        self._render_evidence()

    def wait_for_tasks(self, ms: int = 10000) -> None:
        for task in list(self._tasks):
            task.cancel()
            task.wait(ms)

    def explain_selected(self) -> BackgroundTask | None:
        """Explanation of the selected run in the background (advisory, never stored)."""
        if self._selected_id is None:
            return None
        run_id, language = self._selected_id, self._tr.language
        self._show_message(self._tr.t("explain.running"))
        holder: list[BackgroundTask] = []
        task = self._run(lambda: self._service.explain(run_id, language, cancel=lambda: holder[0].cancelled),
                         self._explain_done)
        holder.append(task)
        return task

    def _explain_done(self, result: Any, error: Any) -> None:
        if error is not None:
            self._show_message(self._tr.t("explain.failed", detail=type(error).__name__))
            return
        self.last_explanation = explanation_text(self._tr, result)
        self._show_message("")
        if self.isVisible():
            ExplanationDialog(self._tr, self.last_explanation, self).exec()

    def cross_check_selected(self) -> BackgroundTask | None:
        """Second reading of the selected value with the local vision model (display only)."""
        o = self._observation()
        if o is None or self._selected_id is None:
            return None
        run_id, obs_id = self._selected_id, UUID(o["id"])
        self._show_message(self._tr.t("crosscheck.running"))
        holder: list[BackgroundTask] = []
        task = self._run(lambda: self._service.cross_check_value(run_id, obs_id,
                                                                 cancel=lambda: holder[0].cancelled),
                         self._cross_check_done)
        holder.append(task)
        return task

    def _cross_check_done(self, result: Any, error: Any) -> None:
        t = self._tr.t
        if error is not None:
            self._show_message(t("crosscheck.failed", detail=getattr(error, "code", type(error).__name__)))
            return
        reading, status = result
        value = f"{reading.raw_value} {reading.raw_unit or ''}".strip() if reading is not None else "—"
        self._show_message(t("crosscheck.result", status=t("crosscheck.status." + status.value), value=value))

    def apply_review(self, mode: str, values: dict[str, str]) -> str | None:
        """Create a new run from a correction/confirmation. Returns the new run id."""
        o = self._observation()
        if o is None or self._selected_id is None:
            return None
        try:
            fn = self._service.correct_value if mode == "correct" else self._service.confirm_value
            new_run = fn(self._selected_id, UUID(o["id"]), **values)
        except CorrectionError as exc:
            self._show_message(self._tr.t("review.invalid", detail=str(exc)))
            return None
        self._show_message(self._tr.t("review.saved", run=str(new_run.id)[:8]))
        self._selected_id, self._selected_obs = str(new_run.id), None
        self.run_created.emit(str(new_run.id))
        return str(new_run.id)

    def _export_clicked(self) -> None:
        if self._selected_id is None:
            return
        language = str(self.export_language.currentData())
        default = self._service.default_export_path(self._selected_id, language)
        name, _ = QFileDialog.getSaveFileName(self, self._tr.t("export.title"), str(default), "Excel (*.xlsx)")
        if name:
            # The file dialog already asked before replacing an existing file.
            self.export_selected(Path(name), language, overwrite=True)

    def export_selected(self, path: Path, language: str, *, overwrite: bool = False) -> Path | None:
        if self._selected_id is None:
            return None
        try:
            out = self._service.export_excel(self._selected_id, path, language, overwrite=overwrite)
        except Exception as exc:
            _log.exception("export failed")
            self._show_message(self._tr.t("export.failed", detail=type(exc).__name__))
            return None
        self._show_message(self._tr.t("export.done", path=str(out)))
        return out

    def _show_message(self, text: str) -> None:
        self._message = text
        self.message.setText(text)
        if not self.isVisible():
            return
        if text.startswith(self._tr.t("review.invalid", detail="")[:10]):
            QMessageBox.warning(self, self._tr.t("app.title"), text)

    def retranslate(self) -> None:
        t = self._tr.t
        self.heading.setText(t("history.heading"))
        self.refresh.setText(t("history.refresh"))
        self.confirm_button.setText(t("review.confirm_button"))
        self.correct_button.setText(t("review.correct_button"))
        self.export_button.setText(t("export.button"))
        self.explain_button.setText(t("explain.button"))
        self.cross_check_button.setText(t("crosscheck.button"))
        for i, code in enumerate(SUPPORTED_LANGUAGES):
            self.export_language.setItemText(i, t("export.language", language=t("lang." + code)))
        self.message.setText(self._message)
        self._render()
