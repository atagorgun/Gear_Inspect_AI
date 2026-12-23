"""Background analysis job (one at a time) so the UI thread only renders."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QDeadlineTimer, QObject, Qt, QThread, Signal, Slot

from gearinspect.app.pipeline import CancelToken, JobOutcome, JobStatus
from gearinspect.app.services import AnalysisService

_log = logging.getLogger(__name__)


class _Worker(QObject):
    progressed = Signal(str)
    finished = Signal(object)

    def __init__(self, service: AnalysisService, path: Path, token: CancelToken, drawing: Path | None,
                 attach_to: str | None, brand: str | None = None) -> None:
        super().__init__()
        self._service, self._path, self._token = service, path, token
        self._drawing, self._attach_to, self._brand = drawing, attach_to, brand

    @Slot()
    def run(self) -> None:
        def progress(stage):  # type: ignore[no-untyped-def]
            self.progressed.emit(stage.value)

        try:
            if self._attach_to is not None:  # path is the drawing, evaluated against an existing run
                outcome = self._service.attach_drawing(self._attach_to, self._path, cancel=self._token,
                                                       progress=progress)
            else:
                outcome = self._service.analyze_pdf(self._path, cancel=self._token, progress=progress,
                                                    drawing=self._drawing, brand=self._brand)
        except Exception:  # never let a worker die silently
            _log.exception("analysis job failed")
            outcome = JobOutcome(JobStatus.FAILED, "INTERNAL_ERROR")
        self.finished.emit(outcome)


class AnalysisJob(QObject):
    """Runs one analysis in a QThread. Emits stage codes and the final outcome."""

    progressed = Signal(str)
    finished = Signal(object)

    def __init__(self, service: AnalysisService, path: Path, *, drawing: Path | None = None,
                 attach_to: str | None = None, brand: str | None = None) -> None:
        super().__init__()
        self.token = CancelToken()
        self._thread = QThread()
        self._worker = _Worker(service, path, self.token, drawing, attach_to, brand)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progressed.connect(self.progressed)
        # Quit from the worker thread itself (direct connection) so that a
        # blocking wait() in the UI thread can never deadlock.
        self._worker.finished.connect(self._thread.quit, Qt.ConnectionType.DirectConnection)
        self._worker.finished.connect(self._done)
        self._finished = False

    def start(self) -> None:
        self._thread.start()

    def cancel(self) -> None:
        self.token.cancel()

    def wait(self, ms: int = 30000) -> bool:
        """Block until the job has finished and its result was delivered."""
        deadline = QDeadlineTimer(ms)
        if not self._thread.wait(deadline):
            return False
        while not self._finished and not deadline.hasExpired():
            QCoreApplication.processEvents()
        return self._finished

    @property
    def running(self) -> bool:
        return self._thread.isRunning()

    def _done(self, outcome: JobOutcome) -> None:
        self._thread.wait()
        self._finished = True
        self.finished.emit(outcome)


class _BatchWorker(QObject):
    updated = Signal(int, object)  # index, QueueItem
    finished = Signal(object)  # final list of QueueItem

    def __init__(self, service: AnalysisService, items: list, mode: object, control: object,
                 after: object = None, brand: str | None = None) -> None:
        super().__init__()
        self._service, self._items, self._mode, self._control = service, items, mode, control
        self._after, self._brand = after, brand

    @Slot()
    def run(self) -> None:
        from gearinspect.app.batch import run_queue

        try:
            result = run_queue(self._items, self._mode, self._service, self._control,  # type: ignore[arg-type]
                               lambda i, item: self.updated.emit(i, item), after=self._after,
                               brand=self._brand)  # type: ignore[arg-type]
        except Exception:  # never let a worker die silently
            _log.exception("batch job failed")
            result = self._items
        self.finished.emit(result)


class BatchJob(QObject):
    """05F: processes a queue of files one after another in one QThread."""

    updated = Signal(int, object)
    finished = Signal(object)

    def __init__(self, service: AnalysisService, items: list, mode: object, after: object = None,
                 brand: str | None = None) -> None:
        super().__init__()
        from gearinspect.app.batch import BatchControl

        self.control = BatchControl()
        self._thread = QThread()
        self._worker = _BatchWorker(service, items, mode, self.control, after, brand)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.updated.connect(self.updated)
        self._worker.finished.connect(self._thread.quit, Qt.ConnectionType.DirectConnection)
        self._worker.finished.connect(self._done)
        self._finished = False

    def start(self) -> None:
        self._thread.start()

    def cancel(self) -> None:
        self.control.cancel()

    def wait(self, ms: int = 60000) -> bool:
        deadline = QDeadlineTimer(ms)
        if not self._thread.wait(deadline):
            return False
        while not self._finished and not deadline.hasExpired():
            QCoreApplication.processEvents()
        return self._finished

    def _done(self, items: list) -> None:
        self._thread.wait()
        self._finished = True
        self.finished.emit(items)
