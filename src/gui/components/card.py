"""
SignPDF — Card Component
=========================
A styled container that replaces QGroupBox with a modern surface-based card.

Usage
-----
    card = Card("Signing Options", parent=self)
    card_layout = card.content_layout  # QVBoxLayout inside the card
    card_layout.addWidget(some_widget)
"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QFrame, QVBoxLayout, QLabel, QHBoxLayout, QWidget,
    QGraphicsDropShadowEffect,
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

from ..design_tokens import (
    get_colors, RADIUS, SPACING, TYPOGRAPHY, apply_elevation,
)


class Card(QFrame):
    """Surface-based container with optional title and elevation shadow."""

    def __init__(
        self,
        title: str = "",
        parent=None,
        *,
        padding: int = SPACING["space-5"],
        dark: bool = False,
        elevation: int = 0,
        compact: bool = False,
    ):
        super().__init__(parent)
        self._dark = dark
        self._padding = SPACING["space-2"] if compact else padding
        self._title_text = title
        self._compact = compact

        self.setObjectName("Card")

        # Main vertical layout — zero margins; header and body manage their own
        self._outer = QVBoxLayout(self)
        self._outer.setContentsMargins(0, 0, 0, 0)
        self._outer.setSpacing(0)

        # ── Header (optional) ───────────────────────────────
        self._header = None
        self._title_label = None
        self._header_right = None
        if title:
            self._header = QWidget()
            self._header.setObjectName("CardHeader")
            header_layout = QHBoxLayout(self._header)
            header_layout.setContentsMargins(
                SPACING["space-4"], SPACING["space-4"],
                SPACING["space-5"], SPACING["space-4"],
            )
            header_layout.setSpacing(SPACING["space-2"])

            self._title_label = QLabel(title)
            self._title_label.setObjectName("CardTitle")
            header_layout.addWidget(self._title_label)

            header_layout.addStretch()

            # Right-side slot for optional header actions
            self._header_right = QHBoxLayout()
            self._header_right.setSpacing(SPACING["space-2"])
            header_layout.addLayout(self._header_right)

            self._outer.addWidget(self._header)

        # ── Body ────────────────────────────────────────────
        self._body = QWidget()
        self._body.setObjectName("CardBody")
        body_pad = self._padding
        body_layout = QVBoxLayout(self._body)
        body_layout.setContentsMargins(body_pad, body_pad, body_pad, body_pad)
        body_layout.setSpacing(SPACING["space-2"])
        self._outer.addWidget(self._body)

        # Content layout — callers add their widgets here
        self._content = body_layout

        # Apply elevation (default: level 1 subtle shadow)
        self._apply_shadow(elevation if elevation > 0 else 1, dark)

        self.apply_theme(dark)

    @property
    def content_layout(self) -> QVBoxLayout:
        """The inner layout where child widgets should be added."""
        return self._content

    @property
    def header_right_layout(self) -> QHBoxLayout | None:
        """Layout on the right side of the header for action buttons."""
        return self._header_right

    def set_title(self, text: str):
        """Update the card title."""
        if self._title_label:
            self._title_label.setText(text)

    def _apply_shadow(self, level: int, dark: bool):
        """Apply the card's subtle drop shadow."""
        effect = QGraphicsDropShadowEffect(self)
        if dark:
            effect.setColor(QColor(0, 0, 0, 61))   # ~0.24 opacity
            effect.setBlurRadius(3)
            effect.setOffset(0, 1)
        else:
            # Level 1 subtle: 0 1px 3px rgba(0,0,0,0.04), 0 0 0 1px rgba(0,0,0,0.02)
            # Qt only supports a single shadow, so we combine them visually
            effect.setColor(QColor(0, 0, 0, 10))   # ~0.04 opacity
            effect.setBlurRadius(3)
            effect.setOffset(0, 1)
        self.setGraphicsEffect(effect)

    def apply_theme(self, dark: bool = False):
        """Re-apply colors from tokens."""
        self._dark = dark
        c = get_colors(dark)
        r = RADIUS

        self.setStyleSheet(f"""
            QFrame#Card {{
                background-color: {c['surface-primary']};
                border: 1px solid {c['border-subtle']};
                border-radius: {r['sm']}px;
            }}
        """)
        if self._header:
            self._header.setStyleSheet(f"""
                QWidget#CardHeader {{
                    background: transparent;
                    border: none;
                    border-bottom: 1px solid {c['border-subtle']};
                }}
            """)
        if self._title_label:
            self._title_label.setStyleSheet(f"""
                QLabel#CardTitle {{
                    color: {c['text-primary']};
                    font-size: 14px;
                    font-weight: 600;
                    background: transparent;
                    border: none;
                    padding: 0;
                    margin: 0;
                }}
            """)
        if self._body:
            self._body.setStyleSheet(f"""
                QWidget#CardBody {{
                    background: transparent;
                    border: none;
                }}
            """)

        # Refresh shadow for theme change
        self._apply_shadow(1, dark)
