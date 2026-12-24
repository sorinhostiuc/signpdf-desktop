"""
SignPDF — SegmentedControl Component
=====================================
A horizontal toggle group (like iOS segmented control) that replaces
QComboBox for mode selection.

Usage
-----
    seg = SegmentedControl(["Auto", "Token", "Digital", "Visual"])
    seg.current_changed.connect(on_mode_change)
    seg.set_current(0)
"""
from __future__ import annotations

from PySide6.QtWidgets import QWidget, QHBoxLayout, QPushButton, QButtonGroup, QGraphicsDropShadowEffect
from PySide6.QtCore import Signal, Qt, QPointF
from PySide6.QtGui import QColor

from ..design_tokens import get_colors, RADIUS, SPACING, TYPOGRAPHY


class SegmentedControl(QWidget):
    """Horizontal exclusive toggle group with pill-style segments."""

    current_changed = Signal(int)  # emits the new index

    def __init__(
        self,
        labels: list[str],
        parent=None,
        *,
        dark: bool = False,
        icons: list | None = None,
    ):
        super().__init__(parent)
        self._dark = dark
        self._labels = labels
        self._icons = icons or []
        self._buttons: list[QPushButton] = []

        self.setObjectName("SegmentedControl")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(36)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(2)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)

        for i, label in enumerate(labels):
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setObjectName(f"SegBtn_{i}")
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setAttribute(Qt.WidgetAttribute.WA_MacShowFocusRect, False)
            if i < len(self._icons) and self._icons[i]:
                btn.setIcon(self._icons[i])
            self._buttons.append(btn)
            self._group.addButton(btn, i)
            layout.addWidget(btn)

        # Default: first selected
        if self._buttons:
            self._buttons[0].setChecked(True)

        self._group.idClicked.connect(self._on_clicked)
        self.apply_theme(dark)
        self._update_shadows()

    def _on_clicked(self, idx: int):
        self._update_shadows()
        self.current_changed.emit(idx)

    def _update_shadows(self):
        """Apply drop-shadow to the checked segment, remove from others."""
        for btn in self._buttons:
            if btn.isChecked():
                shadow = QGraphicsDropShadowEffect(btn)
                shadow.setBlurRadius(8)
                shadow.setOffset(QPointF(0, 2))
                shadow.setColor(QColor(0, 0, 0, 40))  # rgba(0,0,0,0.16)
                btn.setGraphicsEffect(shadow)
            else:
                btn.setGraphicsEffect(None)

    def set_labels(self, labels: list[str]):
        """Update button labels without rebuilding the control."""
        for i, label in enumerate(labels):
            if i < len(self._buttons):
                self._buttons[i].setText(label)
        self._labels = labels

    def set_current(self, index: int):
        """Programmatically select a segment."""
        if 0 <= index < len(self._buttons):
            self._buttons[index].setChecked(True)
            self._update_shadows()

    def current_index(self) -> int:
        """Return the currently selected index."""
        return self._group.checkedId()

    def setFixedHeight(self, h: int):
        """Override to re-apply button styles when height changes externally."""
        super().setFixedHeight(h)
        if self._buttons:
            self.apply_theme(self._dark)
            self._update_shadows()

    def apply_theme(self, dark: bool = False):
        self._dark = dark
        c = get_colors(dark)
        r = RADIUS
        t = TYPOGRAPHY["button-sm"]

        # Compute button height from actual container height minus margins (3+3)
        _btn_h = max(self.minimumHeight() - 6, 22)

        # Container background with subtle border for differentiation
        self.setStyleSheet(f"""
            QWidget#SegmentedControl {{
                background-color: {c['surface-tertiary']};
                border-radius: {r['sm']}px;
                border: 1px solid {c['border-subtle']};
            }}
        """)

        # Button styles (checked vs unchecked)
        for btn in self._buttons:
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: transparent;
                    color: {c['text-secondary']};
                    border: none;
                    border-radius: {r['sm']}px;
                    padding: 0 6px;
                    height: {_btn_h}px;
                    font-size: 12px;
                    font-weight: 500;
                    min-width: 56px;
                }}
                QPushButton:checked {{
                    background-color: {c['surface-primary']};
                    color: {c['text-primary']};
                    font-weight: 600;
                }}
                QPushButton:hover:!checked {{
                    color: {c['text-primary']};
                }}
            """)
