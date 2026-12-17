"""Run a short service call off the UI thread (OCR status, AI health, explanations)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QCoreApplication, QDeadlineTimer, QObject, QThread, Signal

_log = logging.getLogger(__name__)


class _Thread(QThread):
    def __init__(self, fn: Callable[[], Any]) -> None:
        super().__init__()
        self._fn = fn
        self.result: Any = None
        self.error: BaseException | None = None

    def run(self) -> None:  # noqa: D401 - Qt override
        try:
            self.result = self._fn()
        except Exception as exc:  # reported to the UI, never raised in the thread
            _log.info("background task failed: %s", type(exc).__name__)
            self.error = exc


class BackgroundTask(QObject):
    """Calls ``fn`` in a thread; ``done(result, error)`` is emitted on the UI thread."""

    done = Signal(object, object)

    def __init__(self, fn: Callable[[], Any], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.cancelled = False
        self._thread = _Thread(fn)
        self._thread.finished.connect(self._finished)
        self._delivered = False

    def start(self) -> None:
        self._thread.start()

    def cancel(self) -> None:
        """Ask the call to stop; ``fn`` should poll ``lambda: task.cancelled``."""
        self.cancelled = True

    @property
    def running(self) -> bool:
        return self._thread.isRunning()

    def wait(self, ms: int = 30000) -> bool:
        deadline = QDeadlineTimer(ms)
        if not self._thread.wait(deadline):
            return False
        while not self._delivered and not deadline.hasExpired():
            QCoreApplication.processEvents()
        return self._delivered

    def _finished(self) -> None:
        self._delivered = True
        self.done.emit(self._thread.result, self._thread.error)
