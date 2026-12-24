"""
SignPDF — HeaderBar Component
==============================
A slim bar above the content area showing breadcrumb + utility controls.

Usage
-----
    header = HeaderBar(parent=self)
    header.set_page("Sign")
    header.theme_toggled.connect(on_theme_toggle)
"""
from __future__ import annotations

from PySide6.QtWidgets import QWidget, QHBoxLayout, QLabel
from PySide6.QtCore import Signal, Qt

from ..design_tokens import get_colors, LAYOUT, SPACING, TYPOGRAPHY


class HeaderBar(QWidget):
    """Slim header bar with breadcrumb and utility controls."""

    theme_toggled = Signal()  # emitted when the theme toggle is clicked

    def __init__(self, parent=None, *, dark: bool = False):
        super().__init__(parent)
        self._dark = dark
        self._page_name = ""

        self.setObjectName("HeaderBar")
        self.setFixedHeight(LAYOUT["header_height"])

        layout = QHBoxLayout(self)
        layout.setContentsMargins(
            SPACING["space-4"], 0, SPACING["space-4"], 0,
        )
        layout.setSpacing(0)

        # ── Breadcrumb ──────────────────────────────────
        self._breadcrumb = QLabel("SignPDF")
        self._breadcrumb.setObjectName("Breadcrumb")
        layout.addWidget(self._breadcrumb)

        self._separator = QLabel("\u203a")  # › character
        self._separator.setObjectName("BreadcrumbSep")
        self._separator.setContentsMargins(
            SPACING["space-2"], 0, SPACING["space-2"], 0,
        )
        self._separator.setVisible(False)
        layout.addWidget(self._separator)

        self._page_label = QLabel("")
        self._page_label.setObjectName("BreadcrumbPage")
        layout.addWidget(self._page_label)

        layout.addStretch()

        self.apply_theme(dark)

    def set_page(self, name: str):
        """Update the breadcrumb with the current page name."""
        self._page_name = name
        if name:
            self._separator.setVisible(True)
            self._page_label.setText(name)
        else:
            self._separator.setVisible(False)
            self._page_label.setText("")

    def apply_theme(self, dark: bool = False):
        self._dark = dark
        c = get_colors(dark)
        t_path = TYPOGRAPHY["body-small"]   # 13px for breadcrumb path

        self.setStyleSheet(f"""
            QWidget#HeaderBar {{
                background-color: {c['surface-primary']};
                border-bottom: 1px solid {c['border-subtle']};
            }}
        """)
        self._breadcrumb.setStyleSheet(f"""
            QLabel#Breadcrumb {{
                color: {c['text-tertiary']};
                font-size: {t_path['size']}px;
                font-weight: {t_path['weight']};
                background: transparent;
                border: none;
            }}
        """)
        self._separator.setStyleSheet(f"""
            QLabel#BreadcrumbSep {{
                color: {c['border-default']};
                font-size: {t_path['size']}px;
                font-weight: {t_path['weight']};
                background: transparent;
                border: none;
            }}
        """)
        self._page_label.setStyleSheet(f"""
            QLabel#BreadcrumbPage {{
                color: {c['text-primary']};
                font-size: {t_path['size']}px;
                font-weight: 600;
                background: transparent;
                border: none;
            }}
        """)
