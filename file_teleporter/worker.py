"""Runs file operations on a background thread so the window stays responsive."""

from __future__ import annotations

import threading
from typing import List, Sequence

from PySide6.QtCore import QObject, Signal, Slot

from . import core


class OperationWorker(QObject):
    """Executes a plan. Create it, move it to a QThread, and connect ``run``."""

    progress = Signal(int, int, object)  # done, total, core.Result
    done = Signal(object)  # list[core.Result]

    def __init__(
        self,
        items: Sequence[core.PlanItem],
        mode: core.Mode,
        backup_dir: str,
    ) -> None:
        super().__init__()
        self._items = list(items)
        self._mode = mode
        self._backup_dir = backup_dir
        self._cancel = threading.Event()

    def cancel(self) -> None:
        """Request cancellation.

        Items already in progress finish; later ones are marked cancelled.
        """
        self._cancel.set()

    @Slot()
    def run(self) -> None:
        results: List[core.Result] = core.execute(
            self._items,
            self._mode,
            self._backup_dir,
            progress=lambda done, total, res: self.progress.emit(done, total, res),
            should_cancel=self._cancel.is_set,
        )
        self.done.emit(results)
