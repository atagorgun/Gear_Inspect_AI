"""05F: batch import queue on the New analysis page (several files or folders, one after another)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QVBoxLayout,
)

from gearinspect.app import runtime
from gearinspect.app.batch import BatchMode, ItemStatus, Queue, QueueItem, counts, retry
from gearinspect.app.services import AnalysisService
from gearinspect.localization import Translator

from .common import item
from .brand_select import BrandSelector
from .jobs import BatchJob

COLUMNS = ("batch.col.file", "batch.col.kind", "batch.col.status", "batch.col.result")


class BatchPanel(QGroupBox):
    state_changed = Signal()  # started, item changed, finished (header)
    finished = Signal(object)  # list of QueueItem
    open_run_requested = Signal(str)

    def __init__(self, tr: Translator, service: AnalysisService) -> None:
        super().__init__()
        self._tr = tr
        self._service = service
        self.queue = Queue()
        self._job: BatchJob | None = None
        self._note: tuple[str, dict[str, object]] | None = None
        self.blocked = False  # True while a single analysis runs (jobs are sequential)
        # 05G: returns the step run after each stored file (None: do not start; the page says why)
        self.after_factory: Callable[[], Callable[[QueueItem], QueueItem] | None] | None = None
        self.title_key = "batch.title"

        self.add_files = QPushButton()
        self.add_files.clicked.connect(self._choose_files)
        self.add_folder = QPushButton()
        self.add_folder.clicked.connect(self._choose_folder)
        self.mode = QComboBox()
        self.mode.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        for m in BatchMode:
            self.mode.addItem("", m.value)
        self.mode.setCurrentIndex(self.mode.findData(BatchMode.STORE_AND_READ.value))
        self.mode.currentIndexChanged.connect(lambda _i: self.retranslate())
        # 04D-1: reports are read only by the readers of the chosen brand (archive upload: label only)
        self.brand = BrandSelector(tr)
        self.brand.changed.connect(self._update_state)
        self.start_button = QPushButton()
        self.start_button.setObjectName("primary")
        self.start_button.clicked.connect(self.start)
        self.cancel_button = QPushButton()
        self.cancel_button.clicked.connect(self.cancel)
        self.retry_button = QPushButton()
        self.retry_button.clicked.connect(self.retry_failed)
        self.clear_button = QPushButton()
        self.clear_button.clicked.connect(self.clear_finished)
        self.mode_note = QLabel()
        self.mode_note.setObjectName("muted")
        self.mode_note.setWordWrap(True)
        self.count_label = QLabel()
        self.count_label.setWordWrap(True)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.setMinimumHeight(120)
        self.table.cellDoubleClicked.connect(self._open_row)

        row1 = QHBoxLayout()
        for w in (self.add_files, self.add_folder, self.mode):
            row1.addWidget(w)
        row1.addStretch(1)
        # Two short rows so the panel fits 1366-pixel screens with Windows font metrics.
        row2, row3 = QHBoxLayout(), QHBoxLayout()
        for row, buttons in ((row2, (self.start_button, self.cancel_button)),
                             (row3, (self.retry_button, self.clear_button))):
            for w in buttons:
                row.addWidget(w)
            row.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addLayout(row1)
        layout.addWidget(self.mode_note)
        layout.addWidget(self.brand)
        layout.addLayout(row2)
        layout.addLayout(row3)
        layout.addWidget(self.count_label)
        layout.addWidget(self.table, 1)
        self.retranslate()

    # -- queue -----------------------------------------------------------------------------------
    @property
    def running(self) -> bool:
        return self._job is not None

    @property
    def items(self) -> list[QueueItem]:
        return list(self.queue.items)

    def current(self) -> tuple[int, int, QueueItem | None]:
        """(position of the running file from 1, number of files in this run, running item)."""
        for n, it in enumerate(self.queue.items, start=1):
            if it.status is ItemStatus.RUNNING:
                return n, len(self.queue.items), it
        return 0, len(self.queue.items), None

    def set_mode(self, mode: BatchMode) -> None:
        self.mode.setCurrentIndex(self.mode.findData(mode.value))

    def add_paths(self, paths: list[Path]) -> int:
        if self.running:
            self._note = ("batch.busy", {})
            self.retranslate()
            return 0
        added, skipped = self.queue.add(paths)
        self._note = ("batch.added", {"added": added, "skipped": len(skipped)})
        self.retranslate()
        return added

    def _choose_files(self) -> None:
        names, _ = QFileDialog.getOpenFileNames(self, self._tr.t("batch.add_files"), str(runtime.examples_dir() or ""),
                                                "PDF (*.pdf)")
        if names:
            self.add_paths([Path(n) for n in names])

    def _choose_folder(self) -> None:
        name = QFileDialog.getExistingDirectory(self, self._tr.t("batch.add_folder"))
        if name:
            self.add_paths([Path(name)])

    def start(self) -> BatchJob | None:
        if self.running or self.blocked or not self.queue.pending():
            return None
        after = None
        if self.after_factory is not None:
            after = self.after_factory()
            if after is None:
                return None
        mode = BatchMode(self.mode.currentData())
        brand = self.brand.brand()
        if mode is BatchMode.STORE_AND_READ and not self.brand.can_read():
            return None  # reports are never read without a chosen brand with a reader
        self._note = None
        self._job = BatchJob(self._service, list(self.queue.items), mode, after,
                             brand.value if brand is not None and mode is BatchMode.STORE_AND_READ else None)
        self._job.updated.connect(self._on_update)
        self._job.finished.connect(self._on_finished)
        self._job.start()
        self.retranslate()
        self.state_changed.emit()
        return self._job

    def cancel(self) -> None:
        if self._job is not None:
            self._job.cancel()
            self._note = ("batch.cancel_requested", {})
            self.retranslate()
            self.state_changed.emit()

    def wait(self, ms: int = 60000) -> None:
        if self._job is not None:
            self._job.wait(ms)

    def retry_failed(self) -> None:
        if not self.running:
            self.queue.items = retry(self.queue.items)
            self._note = None
            self.retranslate()

    def clear_finished(self) -> None:
        if not self.running:
            self.queue.clear_finished()
            self._note = None
            self.retranslate()

    def _on_update(self, index: int, it: QueueItem) -> None:
        if 0 <= index < len(self.queue.items):
            self.queue.items[index] = it
            self._render_row(index)
            self._render_counts()
            self.state_changed.emit()

    def _on_finished(self, items: list[QueueItem]) -> None:
        self._job = None
        self.queue.items = list(items)
        stopped = any(i.code == "NOT_STARTED" for i in items)
        self._note = ("batch.finished_canceled" if stopped else "batch.finished", {})
        self.retranslate()
        self.state_changed.emit()
        self.finished.emit(list(items))

    def _open_row(self, row: int, _column: int) -> None:
        if 0 <= row < len(self.queue.items) and self.queue.items[row].run_id:
            self.open_run_requested.emit(self.queue.items[row].run_id)

    # -- rendering ---------------------------------------------------------------------------------
    def _result_text(self, it: QueueItem) -> str:
        t = self._tr.t
        if it.status is ItemStatus.RUNNING:
            return t("stage." + it.stage) if it.stage else t("status.job.starting")
        if it.note:
            return t("batch.note." + it.note)
        if it.status is ItemStatus.STORED:
            return t("batch.result.stored_reused" if it.reused_document else "batch.result.stored")
        if it.status is ItemStatus.DONE:
            if it.run_id:
                text = t("batch.result.analysis", verdict=t("verdict." + (it.program_verdict or "INSUFFICIENT_DATA")))
            else:
                text = t("batch.result.drawing")
            return text + (" " + t("batch.result.reused") if it.reused_document else "")
        if it.status is ItemStatus.CANCELED:
            return t("batch.result.not_started" if it.code == "NOT_STARTED" else "batch.result.canceled")
        if it.status is ItemStatus.FAILED:
            return t("new.failed", reason=t("error." + (it.code or "INTERNAL_ERROR")))
        return ""

    def _kind_text(self, it: QueueItem) -> str:
        t = self._tr.t
        if it.kind is None:
            return "—"
        text = t("batch.kind." + it.kind.value)
        detail = " · ".join(x for x in (it.vendor, it.layout) if x)
        return f"{text} ({detail})" if detail else text

    def _render_row(self, i: int) -> None:
        it = self.queue.items[i]
        values = (it.path.name, self._kind_text(it), self._tr.t("batch.status." + it.status.value),
                  self._result_text(it))
        for j, v in enumerate(values):
            cell = item(v, str(it.path) if j == 0 else None)
            if j == 0:
                cell.setToolTip(str(it.path))
            self.table.setItem(i, j, cell)

    def _render_counts(self) -> None:
        t = self._tr.t
        c = counts(self.queue.items)
        text = t("batch.counts", total=len(self.queue.items), queued=c["QUEUED"], done=c["DONE"] + c["STORED"],
                 failed=c["FAILED"], canceled=c["CANCELED"])
        if self._note is not None:
            text += " · " + t(self._note[0], **self._note[1])  # type: ignore[arg-type]
        self.count_label.setText(text)

    def _update_state(self) -> None:
        idle = not self.running
        self.add_files.setEnabled(idle)
        self.add_folder.setEnabled(idle)
        self.mode.setEnabled(idle)
        reads = self.mode.currentData() == BatchMode.STORE_AND_READ.value
        self.brand.setEnabled(idle)
        self.start_button.setEnabled(idle and not self.blocked and self.queue.pending() > 0
                                     and (self.brand.can_read() or not reads))
        self.cancel_button.setEnabled(self.running)
        self.retry_button.setEnabled(idle and any(i.status in (ItemStatus.FAILED, ItemStatus.CANCELED)
                                                  for i in self.queue.items))
        self.clear_button.setEnabled(idle and any(i.status not in (ItemStatus.QUEUED, ItemStatus.RUNNING)
                                                  for i in self.queue.items))

    def retranslate(self) -> None:
        t = self._tr.t
        self.setTitle(t(self.title_key) if self.title_key else "")
        self.add_files.setText(t("batch.add_files"))
        self.add_folder.setText(t("batch.add_folder"))
        for i in range(self.mode.count()):
            self.mode.setItemText(i, t("batch.mode." + self.mode.itemData(i)))
        self.mode_note.setText(t("batch.mode_note." + self.mode.currentData()))
        reads = self.mode.currentData() == BatchMode.STORE_AND_READ.value
        self.brand.set_optional(not reads, "brand.caption" if reads else "brand.caption_label")
        self.start_button.setText(t("batch.start"))
        self.cancel_button.setText(t("batch.cancel"))
        self.retry_button.setText(t("batch.retry"))
        self.clear_button.setText(t("batch.clear"))
        self.table.setHorizontalHeaderLabels([t(k) for k in COLUMNS])
        self.table.setRowCount(len(self.queue.items))
        for i in range(len(self.queue.items)):
            self._render_row(i)
        self.table.resizeColumnsToContents()
        self._render_counts()
        self._update_state()
