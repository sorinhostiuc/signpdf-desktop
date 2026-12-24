"""
SignPDF — Reusable Designer Widgets
"""
from PySide6.QtWidgets import (
    QPushButton, QColorDialog, QWidget, QHBoxLayout, QLabel, QSlider,
    QLayout, QSizePolicy,
)
from PySide6.QtCore import Signal, Qt, QRect, QSize, QPoint
from PySide6.QtGui import QColor

from ...core.i18n import tr
from ..design_tokens import get_colors, RADIUS


class ColorButton(QPushButton):
    """A button that shows a color and opens a color dialog when clicked."""
    color_changed = Signal(str)

    def __init__(self, color: str = "#000000", parent=None):
        super().__init__(parent)
        self.setFixedSize(36, 24)
        self._color = color
        self._dark = False
        self._update_style()
        self.clicked.connect(self._pick_color)

    def set_dark_mode(self, dark: bool):
        self._dark = dark
        self._update_style()

    def get_color(self) -> str:
        return self._color

    def set_color(self, color: str):
        self._color = color
        self._update_style()

    def _update_style(self):
        _c = get_colors(self._dark)
        self.setStyleSheet(
            f"QPushButton {{ background-color: {self._color}; border: 2px solid {_c['primary-100']}; "
            f"border-radius: {RADIUS['sm']}px; }}"
            f"QPushButton:hover {{ border-color: {_c['primary-500']}; }}"
        )
        self.setToolTip(self._color)

    def _pick_color(self):
        c = QColorDialog.getColor(QColor(self._color), self, tr("dlg_pick_color"))
        if c.isValid():
            self._color = c.name()
            self._update_style()
            self.color_changed.emit(self._color)


class LabeledSlider(QWidget):
    """A horizontal slider with a label and live value display."""
    valueChanged = Signal(int)

    def __init__(
        self,
        label: str = "",
        minimum: int = 0,
        maximum: int = 100,
        value: int = 50,
        suffix: str = "",
        parent=None,
    ):
        super().__init__(parent)
        self._suffix = suffix

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)

        self._label = QLabel(label)
        self._label.setMinimumWidth(80)
        layout.addWidget(self._label)

        self._slider = QSlider(Qt.Orientation.Horizontal)
        self._slider.setRange(minimum, maximum)
        self._slider.setValue(value)
        self._slider.valueChanged.connect(self._on_change)
        layout.addWidget(self._slider, 1)

        self._value_label = QLabel()
        self._value_label.setMinimumWidth(50)
        self._value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self._value_label)

        self._update_display(value)

    def value(self) -> int:
        return self._slider.value()

    def setValue(self, v: int):
        self._slider.setValue(v)

    def _on_change(self, v: int):
        self._update_display(v)
        self.valueChanged.emit(v)

    def _update_display(self, v: int):
        self._value_label.setText(f"{v}{self._suffix}")


class FlowLayout(QLayout):
    """A flow layout that arranges child widgets in wrapping rows."""

    def __init__(self, parent=None, h_spacing=4, v_spacing=4):
        super().__init__(parent)
        self._h_spacing = h_spacing
        self._v_spacing = v_spacing
        self._items = []

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index):
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        size += QSize(m.left() + m.right(), m.top() + m.bottom())
        return size

    def _do_layout(self, rect, test_only):
        m = self.contentsMargins()
        effective = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x = effective.x()
        y = effective.y()
        line_height = 0

        for item in self._items:
            w = item.sizeHint()
            next_x = x + w.width() + self._h_spacing
            if next_x - self._h_spacing > effective.right() and line_height > 0:
                x = effective.x()
                y = y + line_height + self._v_spacing
                next_x = x + w.width() + self._h_spacing
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), w))
            x = next_x
            line_height = max(line_height, w.height())

        return y + line_height - rect.y() + m.bottom()
