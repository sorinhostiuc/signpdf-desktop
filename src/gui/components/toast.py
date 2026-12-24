"""
SignPDF — Toast Notification Component
=======================================
Non-blocking notification toasts that appear at the top-right of the parent.

Usage
-----
    # Via the singleton manager (preferred):
    ToastManager.instance().show_toast("Signed successfully!", variant="success")

    # Or directly:
    toast = Toast("Error signing PDF", variant="error", parent=window)
    toast.show_toast()
"""
from __future__ import annotations

import logging
from typing import Optional

from PySide6.QtWidgets import QWidget, QLabel, QHBoxLayout, QPushButton
from PySide6.QtCore import (
    Qt, QTimer, QPropertyAnimation, QEasingCurve, QPoint,
)

from ..design_tokens import get_colors, RADIUS, SPACING, TYPOGRAPHY

log = logging.getLogger(__name__)


_VARIANT_COLORS = {
    # variant → (bar_token, bg_token, text_token)
    "success": ("success-500", "surface-secondary", "text-primary"),
    "warning": ("warning-500", "surface-secondary", "text-primary"),
    "error":   ("error-500",   "surface-secondary", "text-primary"),
    "info":    ("info-500",    "surface-secondary", "text-primary"),
}


class Toast(QWidget):
    """A single toast notification widget."""

    def __init__(
        self,
        message: str,
        variant: str = "info",
        parent: QWidget | None = None,
        *,
        duration_ms: int = 4000,
        dark: bool = False,
    ):
        super().__init__(parent)
        self._message = message
        self._variant = variant
        self._duration_ms = duration_ms
        self._dark = dark

        self.setObjectName("Toast")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(360)

        self._build_ui()
        self._apply_style()

    def _build_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Colored bar on the left
        self._bar = QWidget()
        self._bar.setFixedWidth(4)
        self._bar.setObjectName("ToastBar")
        layout.addWidget(self._bar)

        # Message label
        self._label = QLabel(self._message)
        self._label.setObjectName("ToastLabel")
        self._label.setWordWrap(True)
        self._label.setContentsMargins(
            SPACING["space-3"], SPACING["space-2"],
            SPACING["space-2"], SPACING["space-2"],
        )
        layout.addWidget(self._label, 1)

        # Close button
        self._close_btn = QPushButton("\u00d7")  # ×
        self._close_btn.setObjectName("ToastClose")
        self._close_btn.setFixedSize(24, 24)
        self._close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close_btn.clicked.connect(self._dismiss)
        layout.addWidget(self._close_btn, 0, Qt.AlignmentFlag.AlignTop)

    def _apply_style(self):
        c = get_colors(self._dark)
        bar_tok, bg_tok, text_tok = _VARIANT_COLORS.get(
            self._variant, _VARIANT_COLORS["info"]
        )
        bar_color = c.get(bar_tok, c["info-500"])
        bg = c.get(bg_tok, c["surface-secondary"])
        fg = c.get(text_tok, c["text-primary"])
        t = TYPOGRAPHY["body-default"]

        self._bar.setStyleSheet(f"""
            QWidget#ToastBar {{
                background-color: {bar_color};
                border-top-left-radius: {RADIUS['sm']}px;
                border-bottom-left-radius: {RADIUS['sm']}px;
            }}
        """)
        self._label.setStyleSheet(f"""
            QLabel#ToastLabel {{
                background-color: {bg};
                color: {fg};
                font-size: {t['size']}px;
                border: none;
            }}
        """)
        self._close_btn.setStyleSheet(f"""
            QPushButton#ToastClose {{
                background: transparent;
                color: {c['text-tertiary']};
                border: none;
                font-size: 16px;
                font-weight: 600;
            }}
            QPushButton#ToastClose:hover {{
                color: {c['text-primary']};
            }}
        """)
        self.setStyleSheet(f"""
            QWidget#Toast {{
                background-color: {bg};
                border: 1px solid {c['border-subtle']};
                border-radius: {RADIUS['sm']}px;
            }}
        """)

    def show_toast(self):
        """Animate the toast into view and schedule auto-dismiss."""
        parent = self.parentWidget()
        if parent:
            # Position at top-right of parent
            x = parent.width() - self.width() - SPACING["space-4"]
            y = SPACING["space-4"]
            self.move(x, y)

        self.show()
        self.raise_()

        # Auto-dismiss timer
        QTimer.singleShot(self._duration_ms, self._dismiss)

    def _dismiss(self):
        """Fade out and remove."""
        self.hide()
        self.deleteLater()

    def apply_theme(self, dark: bool):
        self._dark = dark
        self._apply_style()


class ToastManager:
    """Singleton manager for showing toast notifications."""

    _instance: Optional[ToastManager] = None
    _parent: Optional[QWidget] = None

    @classmethod
    def instance(cls) -> ToastManager:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def set_parent(self, parent: QWidget):
        """Set the parent widget for positioning toasts."""
        self._parent = parent

    def show_toast(
        self,
        message: str,
        variant: str = "info",
        duration_ms: int = 4000,
        dark: bool = False,
    ):
        """Show a toast notification."""
        if not self._parent:
            log.warning("ToastManager: no parent set, cannot show toast")
            return
        toast = Toast(
            message,
            variant=variant,
            parent=self._parent,
            duration_ms=duration_ms,
            dark=dark,
        )
        toast.show_toast()
