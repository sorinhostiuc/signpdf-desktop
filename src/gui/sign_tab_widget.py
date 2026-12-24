"""
SignPDF — SignTabWidget (extracted from main_window.py).
QWidget subclass that emits a signal on resize.
"""
from __future__ import annotations

from PySide6.QtWidgets import QWidget
from PySide6.QtCore import Signal


class SignTabWidget(QWidget):
    """QWidget subclass that emits a signal on resize."""
    resized = Signal()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resized.emit()
