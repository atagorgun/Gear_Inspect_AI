"""New analysis: pick or drop one measurement PDF (optionally a drawing PDF), run it in the background."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from gearinspect.app import runtime
from gearinspect.app.pipeline import JobOutcome, JobStatus
from gearinspect.app.services import AnalysisService
from gearinspect.localization import Translator
from gearinspect.persistence.parts_repository import PartRecordError

from .batch_panel import BatchPanel
from .common import heading
from .jobs import AnalysisJob


def _drop_paths(event: QDragEnterEvent | QDropEvent) -> list[Path]:
    urls = event.mimeData().urls() if event.mimeData().hasUrls() else []
    return [Path(u.toLocalFile()) for u in urls if u.isLocalFile()]


def _pdf_paths(event: QDragEnterEvent | QDropEvent) -> list[Path]:
    urls = event.mimeData().urls() if event.mimeData().hasUrls() else []
    return [Path(u.toLocalFile()) for u in urls if u.isLocalFile() and u.toLocalFile().lower().endswith(".pdf")]


class NewAnalysisPage(QWidget):
    job_finished = Signal(object)  # JobOutcome
    show_history_requested = Signal()
    job_state_changed = Signal()  # started, stage changed, cancel requested or finished (header)
    batch_finished = Signal(object)  # 05F: list of QueueItem
    open_run_requested = Signal(str)

    def __init__(self, tr: Translator, service: AnalysisService) -> None:
        super().__init__()
        self._tr = tr
        self._service = service
        self._file: Path | None = None
        self._drawing: Path | None = None
        self._job: AnalysisJob | None = None
        self._stage: str | None = None
        self._outcome: JobOutcome | None = None
        self._message_key: str | None = None
        # 05D: started from a part card -> the new run is linked to that part after it is stored
        self._part_context: tuple[str, str | None, str, str] | None = None
        self._link_text: tuple[str, dict[str, str]] | None = None
        self.setAcceptDrops(True)

        self.heading = heading(QLabel())
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        self.drop_area = QLabel()
        self.drop_area.setFrameShape(QFrame.Shape.StyledPanel)
        self.drop_area.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.drop_area.setMinimumHeight(70)
        self.drop_area.setWordWrap(True)  # long TR text on wide Windows fonts must not widen the page
        self.select_pdf = QPushButton()
        self.select_pdf.clicked.connect(self._choose_file)
        self.file_label = QLabel()
        self.add_drawing = QPushButton()
        self.add_drawing.clicked.connect(self._choose_drawing)
        self.clear_drawing = QPushButton()
        self.clear_drawing.clicked.connect(lambda: self.set_drawing(None))
        self.drawing_label = QLabel()
        self.drawing_label.setWordWrap(True)
        drawing_row = QHBoxLayout()
        drawing_row.addWidget(self.add_drawing)
        drawing_row.addWidget(self.clear_drawing)
        drawing_row.addStretch(1)
        self.part_label = QLabel()
        self.part_label.setWordWrap(True)
        self.clear_part = QPushButton()
        self.clear_part.clicked.connect(lambda: self.set_part_context(None))
        part_row = QHBoxLayout()
        part_row.addWidget(self.part_label, 1)
        part_row.addWidget(self.clear_part)
        self.start = QPushButton()
        self.start.setObjectName("primary")
        self.start.clicked.connect(self._start_clicked)
        self.cancel = QPushButton()
        self.cancel.clicked.connect(self.cancel_job)
        self.stage_label = QLabel()
        self.result_label = QLabel()
        self.result_label.setWordWrap(True)
        self.open_history = QPushButton()
        self.open_history.clicked.connect(self.show_history_requested)
        buttons = QHBoxLayout()
        buttons.addWidget(self.start)
        buttons.addWidget(self.cancel)
        buttons.addStretch(1)
        # 05F: several files or folders go to the batch queue below (processed one after another)
        self.batch = BatchPanel(tr, service)
        self.external_busy = False  # 05G: the reference archive upload is running (one job at a time)
        self.batch.state_changed.connect(self._batch_state)
        self.batch.finished.connect(self.batch_finished)
        self.batch.open_run_requested.connect(self.open_run_requested)
        layout = QVBoxLayout(self)
        for w in (self.heading, self.notice):
            layout.addWidget(w)
        layout.addLayout(part_row)
        for w in (self.drop_area, self.select_pdf, self.file_label):
            layout.addWidget(w)
        layout.addLayout(drawing_row)
        layout.addWidget(self.drawing_label)
        layout.addLayout(buttons)
        for w in (self.stage_label, self.result_label, self.open_history):
            layout.addWidget(w)
        layout.addWidget(self.batch, 1)
        self._update_state()

    # -- file selection --------------------------------------------------------
    def _choose_file(self) -> None:
        start = self._file.parent if self._file else runtime.examples_dir()  # SYNTHETIC examples by default
        name, _ = QFileDialog.getOpenFileName(self, self._tr.t("new.select_pdf"), str(start or ""), "PDF (*.pdf)")
        if name:
            self.set_file(Path(name))

    def set_file(self, path: Path) -> None:
        self._file = path
        self._outcome = None
        self._message_key = None
        self.retranslate()

    def _choose_drawing(self) -> None:
        start = (self._drawing or self._file).parent if (self._drawing or self._file) else runtime.examples_dir()
        name, _ = QFileDialog.getOpenFileName(self, self._tr.t("new.add_drawing"), str(start or ""), "PDF (*.pdf)")
        if name:
            self.set_drawing(Path(name))

    def set_drawing(self, path: Path | None) -> None:
        """Optional drawing PDF evaluated with the report (kept as a separate requirement scope)."""
        self._drawing = path
        self._outcome = None
        self._message_key = None
        self.retranslate()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        paths = _drop_paths(event)
        if not self.running and (_pdf_paths(event) or any(p.is_dir() for p in paths)):
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        paths = _drop_paths(event)
        pdfs = [p for p in paths if p.suffix.lower() == ".pdf"]
        if len(pdfs) == 1 and len(paths) == 1 and not self.running:
            self.set_file(pdfs[0])
            event.acceptProposedAction()
        elif paths and (len(paths) > 1 or any(p.is_dir() for p in paths)):
            self.add_to_queue(paths)  # several files or a folder: batch queue (not started)
            event.acceptProposedAction()

    def add_to_queue(self, paths: list[Path]) -> int:
        added = self.batch.add_paths(paths)
        self._message_key = "new.added_to_queue"
        self.retranslate()
        return added

    def _batch_state(self) -> None:
        self._update_state()
        self.job_state_changed.emit()

    def set_part_context(self, context: tuple[str, str | None, str, str] | None) -> None:
        """(part id, revision id or None, author, label) from a part card; None: no part."""
        if self.running:
            return
        self._part_context = context
        self._link_text = None
        self.retranslate()

    @property
    def part_context(self) -> tuple[str, str | None, str, str] | None:
        return self._part_context

    def show_note(self, key: str) -> None:
        self._message_key = key
        self.retranslate()

    # -- job ---------------------------------------------------------------------
    @property
    def running(self) -> bool:
        return self._job is not None

    @property
    def stage(self) -> str | None:
        return self._stage

    @property
    def current_file(self) -> Path | None:
        return self._file

    def _start_clicked(self) -> None:
        if self._file is not None:
            self.start_analysis(self._file)

    def start_analysis(self, path: Path) -> None:
        if self.running or self.batch.running or self.external_busy:  # jobs run one after another
            return
        self._file = path
        self._outcome = None
        self._stage = None
        self._job = AnalysisJob(self._service, path, drawing=self._drawing)
        self._job.progressed.connect(self._on_progress)
        self._job.finished.connect(self._on_finished)
        self._job.start()
        self.retranslate()
        self.job_state_changed.emit()

    def cancel_job(self) -> None:
        if self._job is not None:
            self._job.cancel()
            self._stage = "CANCEL_REQUESTED"
            self.retranslate()
            self.job_state_changed.emit()

    def wait_for_job(self, ms: int = 30000) -> None:
        if self._job is not None:
            self._job.wait(ms)

    def _on_progress(self, stage: str) -> None:
        if self._stage != "CANCEL_REQUESTED":
            self._stage = stage
        self.retranslate()
        self.job_state_changed.emit()

    def _on_finished(self, outcome: JobOutcome) -> None:
        self._job = None
        self._stage = None
        self._outcome = outcome
        self._link_text = None
        if self._part_context is not None and outcome.status is JobStatus.DONE and outcome.run is not None:
            part_id, revision_id, author, label = self._part_context
            try:
                # A differing part number or revision in the report is never accepted silently.
                self._service.link_report(str(outcome.run.id), part_id, author=author, revision_id=revision_id)
                self._link_text = ("new.part_linked", {"part": label})
            except PartRecordError as exc:
                self._link_text = ("new.part_not_linked", {"part": label, "reason": self._tr.t(
                    "parts.error." + exc.code, detail=exc.detail)})
            self._part_context = None
        self.retranslate()
        self.job_state_changed.emit()
        self.job_finished.emit(outcome)

    # -- rendering ---------------------------------------------------------------
    def _update_state(self) -> None:
        self.part_label.setVisible(self._part_context is not None)
        self.clear_part.setVisible(self._part_context is not None)
        self.clear_part.setEnabled(not self.running)
        self.select_pdf.setEnabled(not self.running)
        self.add_drawing.setEnabled(not self.running)
        self.clear_drawing.setEnabled(self._drawing is not None and not self.running)
        self.start.setEnabled(self._file is not None and not self.running and not self.batch.running
                              and not self.external_busy)
        self.select_pdf.setEnabled(not self.running and not self.batch.running)
        self.batch.blocked = self.running or self.external_busy
        self.batch._update_state()
        self.cancel.setEnabled(self.running)
        self.open_history.setVisible(self._outcome is not None and self._outcome.status is JobStatus.DONE)

    def retranslate(self) -> None:
        t = self._tr.t
        self.heading.setText(t("new.heading"))
        self.notice.setText(t("new.notice"))
        self.drop_area.setText(t("new.drop_here"))
        self.select_pdf.setText(t("new.select_pdf"))
        self.file_label.setText(t("new.selected", name=self._file.name) if self._file else t("new.no_file"))
        self.add_drawing.setText(t("new.add_drawing"))
        self.add_drawing.setToolTip(t("new.drawing_tooltip"))
        self.clear_drawing.setText(t("new.clear_drawing"))
        self.drawing_label.setText(t("new.drawing_selected", name=self._drawing.name) if self._drawing
                                   else t("new.no_drawing"))
        if self._part_context is not None:
            self.part_label.setText(t("new.part_context", part=self._part_context[3]))
        self.clear_part.setText(t("new.part_clear"))
        self.start.setText(t("new.start"))
        self.cancel.setText(t("new.cancel"))
        self.open_history.setText(t("new.open_history"))
        self.stage_label.setText(t("new.stage", stage=t("stage." + self._stage)) if self._stage else "")
        self.result_label.setText(self._outcome_text())
        self.batch.retranslate()
        self._update_state()

    def _outcome_text(self) -> str:
        t = self._tr.t
        if self._message_key:
            return t(self._message_key)
        o = self._outcome
        if o is None:
            return ""
        if o.status is JobStatus.DONE and o.run is not None:
            text = t("new.done", verdict=t("verdict." + o.run.scoped_verdict.verdict.value),
                     rows=len(o.run.results))
            if o.run.drawing is not None:
                text += "\n" + t("new.done_drawing",
                                  drawing=t("verdict." + o.run.drawing.scoped_verdict.verdict.value),
                                  overall=t("verdict." + o.run.overall_verdict.value))
            if o.run.is_synthetic:
                text = f"[{t('history.synthetic')}] " + text
            if o.reused_document:
                text += " " + t("new.reused")
            if self._link_text is not None:
                text += "\n" + t(self._link_text[0], **self._link_text[1])
            return text
        if o.status is JobStatus.CANCELED:
            return t("new.canceled")
        return t("new.failed", reason=t("error." + (o.code or "INTERNAL_ERROR")))
