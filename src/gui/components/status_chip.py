"""
SignPDF — StatusChip Component
===============================
Pill-shaped badge showing status (success, warning, error, neutral, info).

Usage
-----
    chip = StatusChip("Connected", variant="success")
    chip.set_text("Disconnected")
    chip.set_variant("error")
"""
from __future__ import annotations

from PySide6.QtWidgets import QLabel, QSizePolicy
from PySide6.QtCore import Qt

from ..design_tokens import get_colors, RADIUS, TYPOGRAPHY

# Default maximum width for status chips (prevents overflow in tight layouts)
_DEFAULT_MAX_WIDTH = 160


_VARIANT_TOKENS = {
    # variant → (bg_token, text_token, dot_token)
    "success": ("success-50", "success-500", "success-500"),
    "warning": ("warning-50", "warning-500", "warning-500"),
    "error":   ("error-50",   "error-500",   "error-500"),
    "info":    ("info-50",    "info-500",     "info-500"),
    "neutral": ("surface-tertiary", "text-secondary", "text-tertiary"),
}


class StatusChip(QLabel):
    """Pill-shaped status indicator with colored dot and label."""

    def __init__(
        self,
        text: str = "",
        variant: str = "neutral",
        parent=None,
        *,
        dark: bool = False,
        max_width: int = _DEFAULT_MAX_WIDTH,
    ):
        super().__init__(parent)
        self._variant = variant
        self._dark = dark
        self._text = text
        self.setObjectName("StatusChip")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedHeight(20)
        self.setMaximumWidth(max_width)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self._update()

    def set_text(self, text: str):
        self._text = text
        self._update()

    def set_variant(self, variant: str):
        self._variant = variant
        self._update()

    def apply_theme(self, dark: bool):
        self._dark = dark
        self._update()

    def _update(self):
        # Hide chip entirely when there's no text
        if not self._text:
            self.setVisible(False)
            return
        self.setVisible(True)

        c = get_colors(self._dark)
        bg_tok, text_tok, _dot_tok = _VARIANT_TOKENS.get(
            self._variant, _VARIANT_TOKENS["neutral"]
        )
        bg = c.get(bg_tok, "#F1F5F9")
        fg = c.get(text_tok, "#475569")

        self.setStyleSheet(f"""
            QLabel#StatusChip {{
                background-color: {bg};
                color: {fg};
                border: none;
                border-radius: {RADIUS['sm']}px;
                padding: 0 5px;
                font-size: 9px;
                font-weight: 500;
            }}
        """)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setText(self._text)
        self.setToolTip(self._text)
