"""Documents opened with SignPDF from Finder, Explorer or the command line."""
from __future__ import annotations

import os
from typing import Callable, List, Optional

from PySide6.QtCore import QEvent, QObject


class OpenedFiles(QObject):
    """Collect opened documents until the window can take them."""

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._waiting: List[str] = []
        self._receiver: Optional[Callable[[List[str]], None]] = None

    def deliver_to(self, receiver: Callable[[List[str]], None], arguments: List[str]):
        self._receiver = receiver
        self._take([os.path.abspath(a) for a in arguments if os.path.exists(a)])

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.FileOpen:
            path = event.file()
            if path and os.path.exists(path):
                self._take([path])
                return True
        return super().eventFilter(watched, event)

    def _take(self, paths: List[str]):
        self._waiting += [p for p in paths if p not in self._waiting]
        if self._receiver and self._waiting:
            waiting, self._waiting = self._waiting, []
            self._receiver(waiting)
