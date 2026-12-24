"""
SignPDF — Container Properties Panel
Edits border, background, padding, and shadow settings.

Layout: flat form rows with section headers (no QGroupBox).
"""
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFormLayout,
    QCheckBox, QDoubleSpinBox, QComboBox, QLabel,
    QSlider, QSizePolicy,
)
from PySide6.QtCore import Signal, Qt

from ....core.i18n import tr
from ....core.stamp.model import StampConfig
from ...design_tokens import checkbox_qss
from ..widgets import ColorButton
from ._section_header import make_section_header, _compact_form, _get_dark


class ContainerPanel(QWidget):
    """Panel for editing container properties."""
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 8, 16, 8)
        layout.setSpacing(2)

        # ── Border section ──
        layout.addWidget(make_section_header(tr("grp_border")))

        bl = _compact_form()

        _chk_css = checkbox_qss(dark=_get_dark())
        self.border_enabled = QCheckBox(tr("chk_border_enabled"))
        self.border_enabled.setStyleSheet(_chk_css)
        self.border_enabled.toggled.connect(self._emit_changed)
        bl.addRow("", self.border_enabled)

        self.border_color = ColorButton("#1A3380")
        self.border_color.color_changed.connect(self._emit_changed)
        bl.addRow(tr("lbl_border_color"), self.border_color)

        # Border width with slider
        bw_row = QHBoxLayout()
        bw_row.setSpacing(6)
        self.border_width = QDoubleSpinBox()
        self.border_width.setRange(0.1, 10.0)
        self.border_width.setSingleStep(0.5)
        self.border_width.setValue(1.5)
        self.border_width.valueChanged.connect(self._emit_changed)
        self._border_width_slider = QSlider(Qt.Orientation.Horizontal)
        self._border_width_slider.setRange(1, 100)
        self._border_width_slider.setValue(15)
        self._border_width_slider.valueChanged.connect(lambda v: self.border_width.setValue(v / 10.0))
        self.border_width.valueChanged.connect(lambda v: self._border_width_slider.setValue(int(v * 10)))
        bw_row.addWidget(self._border_width_slider, 1)
        bw_row.addWidget(self.border_width)
        bl.addRow(tr("lbl_border_width"), bw_row)

        self.border_style = QComboBox()
        self.border_style.addItems(["solid", "dashed", "dotted"])
        self.border_style.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.border_style.currentTextChanged.connect(self._emit_changed)
        bl.addRow(tr("lbl_border_style"), self.border_style)

        # Border radius with slider
        br_row = QHBoxLayout()
        br_row.setSpacing(6)
        self.border_radius = QDoubleSpinBox()
        self.border_radius.setRange(0, 20)
        self.border_radius.setValue(4.0)
        self.border_radius.valueChanged.connect(self._emit_changed)
        self._border_radius_slider = QSlider(Qt.Orientation.Horizontal)
        self._border_radius_slider.setRange(0, 200)
        self._border_radius_slider.setValue(40)
        self._border_radius_slider.valueChanged.connect(lambda v: self.border_radius.setValue(v / 10.0))
        self.border_radius.valueChanged.connect(lambda v: self._border_radius_slider.setValue(int(v * 10)))
        br_row.addWidget(self._border_radius_slider, 1)
        br_row.addWidget(self.border_radius)
        bl.addRow(tr("lbl_border_radius"), br_row)

        # Border opacity with slider
        bo_row = QHBoxLayout()
        bo_row.setSpacing(6)
        self.border_opacity = QDoubleSpinBox()
        self.border_opacity.setRange(0.0, 1.0)
        self.border_opacity.setSingleStep(0.1)
        self.border_opacity.setValue(1.0)
        self.border_opacity.valueChanged.connect(self._emit_changed)
        self._border_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self._border_opacity_slider.setRange(0, 100)
        self._border_opacity_slider.setValue(100)
        self._border_opacity_slider.valueChanged.connect(lambda v: self.border_opacity.setValue(v / 100.0))
        self.border_opacity.valueChanged.connect(lambda v: self._border_opacity_slider.setValue(int(v * 100)))
        bo_row.addWidget(self._border_opacity_slider, 1)
        bo_row.addWidget(self.border_opacity)
        bl.addRow(tr("lbl_border_opacity"), bo_row)

        layout.addLayout(bl)

        # ── Background section ──
        layout.addWidget(make_section_header(tr("grp_background")))

        bgl = _compact_form()

        self.bg_transparent = QCheckBox(tr("bg_transparent"))
        self.bg_transparent.setStyleSheet(_chk_css)
        self.bg_transparent.toggled.connect(self._on_bg_transparent_toggled)
        bgl.addRow("", self.bg_transparent)

        self.bg_color = ColorButton("#FFFFFF")
        self.bg_color.color_changed.connect(self._emit_changed)
        _bg_color_row = QHBoxLayout()
        _bg_color_row.setSpacing(6)
        _bg_color_row.addWidget(self.bg_color)
        _bg_color_row.addStretch()
        bgl.addRow(tr("lbl_bg_color"), _bg_color_row)

        bgo_row = QHBoxLayout()
        bgo_row.setSpacing(6)
        self.bg_opacity = QDoubleSpinBox()
        self.bg_opacity.setRange(0.0, 1.0)
        self.bg_opacity.setSingleStep(0.05)
        self.bg_opacity.setValue(0.0)
        self.bg_opacity.valueChanged.connect(self._emit_changed)
        self._bg_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self._bg_opacity_slider.setRange(0, 100)
        self._bg_opacity_slider.setValue(0)
        self._bg_opacity_slider.valueChanged.connect(lambda v: self.bg_opacity.setValue(v / 100.0))
        self.bg_opacity.valueChanged.connect(lambda v: self._bg_opacity_slider.setValue(int(v * 100)))
        bgo_row.addWidget(self._bg_opacity_slider, 1)
        bgo_row.addWidget(self.bg_opacity)
        bgl.addRow(tr("lbl_bg_opacity"), bgo_row)

        layout.addLayout(bgl)

        # ── Padding section ──
        layout.addWidget(make_section_header(tr("grp_padding")))

        pl = _compact_form()

        self.pad_top = self._make_spin(6.0)
        self.pad_right = self._make_spin(10.0)
        self.pad_bottom = self._make_spin(6.0)
        self.pad_left = self._make_spin(6.0)
        for label_key, spin in [(tr("lbl_pad_top"), self.pad_top), (tr("lbl_pad_right"), self.pad_right),
                                 (tr("lbl_pad_bottom"), self.pad_bottom), (tr("lbl_pad_left"), self.pad_left)]:
            row = QHBoxLayout()
            row.setSpacing(6)
            row.addWidget(spin._slider, 1)
            row.addWidget(spin)
            pl.addRow(label_key, row)

        layout.addLayout(pl)

        layout.addStretch()

    def _make_spin(self, default: float) -> QDoubleSpinBox:
        s = QDoubleSpinBox()
        s.setRange(0, 50)
        s.setSingleStep(1.0)
        s.setValue(default)
        s.valueChanged.connect(self._emit_changed)
        # Also create and attach a slider
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, 500)
        slider.setValue(int(default * 10))
        slider.valueChanged.connect(lambda v: s.setValue(v / 10.0))
        s.valueChanged.connect(lambda v: slider.setValue(int(v * 10)))
        s._slider = slider  # store reference
        return s

    def _emit_changed(self):
        self.changed.emit()

    def load_config(self, cfg: StampConfig):
        """Populate widgets from config (blocks signals to prevent cascade)."""
        children = [self.border_enabled, self.border_color, self.border_width,
                    self.border_style, self.border_radius, self.border_opacity,
                    self.bg_color, self.bg_opacity, self.bg_transparent,
                    self.pad_top, self.pad_right, self.pad_bottom, self.pad_left]
        for w in children:
            w.blockSignals(True)

        c = cfg.container
        self.border_enabled.setChecked(c.border.enabled)
        self.border_color.set_color(c.border.color)
        self.border_width.setValue(c.border.width)
        idx = self.border_style.findText(c.border.style)
        if idx >= 0:
            self.border_style.setCurrentIndex(idx)
        self.border_radius.setValue(c.border.radius)
        self.border_opacity.setValue(c.border.opacity)

        self.bg_color.set_color(c.background.color)
        self.bg_opacity.setValue(c.background.opacity)
        is_transparent = c.background.opacity == 0.0
        self.bg_transparent.setChecked(is_transparent)
        self.bg_color.setEnabled(not is_transparent)
        self.bg_opacity.setEnabled(not is_transparent)

        self.pad_top.setValue(c.padding.top)
        self.pad_right.setValue(c.padding.right)
        self.pad_bottom.setValue(c.padding.bottom)
        self.pad_left.setValue(c.padding.left)

        for w in children:
            w.blockSignals(False)

    def apply_to_config(self, cfg: StampConfig):
        """Write widget values back to config."""
        c = cfg.container
        c.border.enabled = self.border_enabled.isChecked()
        c.border.color = self.border_color.get_color()
        c.border.width = self.border_width.value()
        c.border.style = self.border_style.currentText()
        c.border.radius = self.border_radius.value()
        c.border.opacity = self.border_opacity.value()

        if self.bg_transparent.isChecked():
            c.background.opacity = 0.0
        else:
            c.background.color = self.bg_color.get_color()
            c.background.opacity = self.bg_opacity.value()

        c.padding.top = self.pad_top.value()
        c.padding.right = self.pad_right.value()
        c.padding.bottom = self.pad_bottom.value()
        c.padding.left = self.pad_left.value()

    def _on_bg_transparent_toggled(self, checked: bool):
        """Toggle transparent background."""
        self.bg_color.setEnabled(not checked)
        self.bg_opacity.setEnabled(not checked)
        if checked:
            self.bg_opacity.setValue(0.0)
        self._emit_changed()
