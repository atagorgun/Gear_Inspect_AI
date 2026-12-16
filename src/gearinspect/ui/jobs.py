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

    def __init__(self, service: AnalysisService, path: Path, token: CancelToken) -> None:
        super().__init__()
        self._service, self._path, self._token = service, path, token

    @Slot()
    def run(self) -> None:
        try:
            outcome = self._service.analyze_pdf(
                self._path, cancel=self._token, progress=lambda stage: self.progressed.emit(stage.value)
            )
        except Exception:  # never let a worker die silently
            _log.exception("analysis job failed")
            outcome = JobOutcome(JobStatus.FAILED, "INTERNAL_ERROR")
        self.finished.emit(outcome)


class AnalysisJob(QObject):
    """Runs one analysis in a QThread. Emits stage codes and the final outcome."""

    progressed = Signal(str)
    finished = Signal(object)

    def __init__(self, service: AnalysisService, path: Path) -> None:
        super().__init__()
        self.token = CancelToken()
        self._thread = QThread()
        self._worker = _Worker(service, path, self.token)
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
