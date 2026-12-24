"""
SignPDF — Placement Properties Panel
Edits stamp placement: fixed position vs auto-detect, page selection, scale.

Layout: flat form rows with section headers (no QGroupBox).
"""
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QFormLayout,
    QComboBox, QDoubleSpinBox,
    QStackedWidget, QTextEdit, QLabel,
)
from PySide6.QtCore import Signal, Qt

from ....core.i18n import tr
from ....core.stamp.model import StampConfig
from ....core.text_variants import format_text_variants, parse_text_variants
from ._section_header import make_section_header, _compact_form


# Label descriptions per side
def _get_side_labels():
    return {
        "bottom": (tr("pos_below"), tr("pos_below"), tr("pos_below")),
        "top":    (tr("pos_above"), tr("pos_above"), tr("pos_above")),
        "right":  (tr("pos_right"), tr("pos_right"), tr("pos_right")),
        "left":   (tr("pos_left"), tr("pos_left"), tr("pos_left")),
    }


class PlacementPanel(QWidget):
    """Panel for editing placement properties."""
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 8, 16, 8)
        layout.setSpacing(2)

        # ── Placement section ──
        layout.addWidget(make_section_header(tr("grp_placement")))

        mode_layout = _compact_form()

        self.mode = QComboBox()
        self.mode.addItems(["fixed", "auto_detect"])
        self.mode.currentTextChanged.connect(self._on_mode_changed)
        mode_layout.addRow(tr("lbl_mode"), self.mode)

        # Stacked widget for mode-specific options
        self.stack = QStackedWidget()

        # ── Fixed placement ──
        fixed_w = QWidget()
        fl = _compact_form()
        fixed_w.setLayout(fl)

        self.anchor = QComboBox()
        self.anchor.addItems([
            "top-left", "top-center", "top-right",
            "center-left", "center", "center-right",
            "bottom-left", "bottom-center", "bottom-right",
        ])
        self.anchor.currentTextChanged.connect(self._emit_changed)
        fl.addRow(tr("lbl_anchor"), self.anchor)

        self.margin_x = QDoubleSpinBox()
        self.margin_x.setRange(0, 300)
        self.margin_x.setSingleStep(5)
        self.margin_x.setValue(30)
        self.margin_x.setSuffix(" pt")
        self.margin_x.valueChanged.connect(self._emit_changed)
        fl.addRow(tr("lbl_margin_x"), self.margin_x)

        self.margin_y = QDoubleSpinBox()
        self.margin_y.setRange(0, 300)
        self.margin_y.setSingleStep(5)
        self.margin_y.setValue(12)
        self.margin_y.setSuffix(" pt")
        self.margin_y.valueChanged.connect(self._emit_changed)
        fl.addRow(tr("lbl_margin_y"), self.margin_y)

        self.stack.addWidget(fixed_w)

        # ── Auto-detect placement ──
        auto_w = QWidget()
        al = _compact_form()
        auto_w.setLayout(al)

        al.addRow(QLabel(tr("lbl_name_variants")))
        self.name_variants = QTextEdit()
        self.name_variants.setMaximumHeight(100)
        self.name_variants.setPlaceholderText(
            "Popescu Ion\nPopescu\nI. Popescu\n..."
        )
        self.name_variants.textChanged.connect(self._emit_changed)
        al.addRow(self.name_variants)

        self.side = QComboBox()
        for key, (label, _, _) in _get_side_labels().items():
            self.side.addItem(label, key)
        self.side.currentIndexChanged.connect(self._on_side_changed)
        al.addRow(tr("lbl_stamp_position"), self.side)

        self._offset_x_label = QLabel()
        self.offset_x = QDoubleSpinBox()
        self.offset_x.setRange(-200, 200)
        self.offset_x.setSingleStep(2)
        self.offset_x.setValue(10)
        self.offset_x.setSuffix(" pt")
        self.offset_x.valueChanged.connect(self._emit_changed)
        al.addRow(self._offset_x_label, self.offset_x)

        self._offset_y_label = QLabel()
        self.offset_y = QDoubleSpinBox()
        self.offset_y.setRange(-200, 200)
        self.offset_y.setSingleStep(2)
        self.offset_y.setValue(0)
        self.offset_y.setSuffix(" pt")
        self.offset_y.valueChanged.connect(self._emit_changed)
        al.addRow(self._offset_y_label, self.offset_y)

        self.stack.addWidget(auto_w)

        # Update labels for initial side
        self._update_offset_labels()

        mode_layout.addRow(self.stack)
        layout.addLayout(mode_layout)

        # ── Scale section ──
        layout.addWidget(make_section_header(tr("grp_scale")))

        sl = _compact_form()

        self.scale = QDoubleSpinBox()
        self.scale.setRange(0.3, 3.0)
        self.scale.setSingleStep(0.1)
        self.scale.setValue(1.0)
        self.scale.valueChanged.connect(self._emit_changed)
        sl.addRow(tr("lbl_scale_factor"), self.scale)

        layout.addLayout(sl)
        layout.addStretch()

    def _emit_changed(self):
        self.changed.emit()

    def _on_mode_changed(self, mode: str):
        self.stack.setCurrentIndex(0 if mode == "fixed" else 1)
        self._emit_changed()

    def _on_side_changed(self, _idx: int):
        self._update_offset_labels()
        self._emit_changed()

    def _update_offset_labels(self):
        side_key = self.side.currentData() or "bottom"
        _, xlabel, ylabel = _get_side_labels().get(side_key, _get_side_labels()["bottom"])
        self._offset_x_label.setText(xlabel + ":")
        self._offset_y_label.setText(ylabel + ":")

    def load_config(self, cfg: StampConfig):
        # Block signals on ALL child widgets to prevent cascading updates
        children = [self.mode, self.anchor, self.margin_x, self.margin_y,
                    self.name_variants, self.side, self.offset_x, self.offset_y, self.scale]
        for w in children:
            w.blockSignals(True)

        p = cfg.placement

        idx = self.mode.findText(p.mode)
        if idx >= 0:
            self.mode.setCurrentIndex(idx)
        self.stack.setCurrentIndex(0 if p.mode == "fixed" else 1)

        # Fixed
        idx = self.anchor.findText(p.fixed.anchor)
        if idx >= 0:
            self.anchor.setCurrentIndex(idx)
        self.margin_x.setValue(p.fixed.margin_x)
        self.margin_y.setValue(p.fixed.margin_y)

        # Auto-detect
        self.name_variants.setPlainText(format_text_variants(p.auto_detect.name_variants))

        # Find side combo index by data
        for i in range(self.side.count()):
            if self.side.itemData(i) == p.auto_detect.side:
                self.side.setCurrentIndex(i)
                break

        self.offset_x.setValue(p.auto_detect.offset_x)
        self.offset_y.setValue(p.auto_detect.offset_y)
        self._update_offset_labels()

        # Scale
        self.scale.setValue(cfg.scale)

        for w in children:
            w.blockSignals(False)

    def apply_to_config(self, cfg: StampConfig):
        p = cfg.placement
        p.mode = self.mode.currentText()

        p.fixed.anchor = self.anchor.currentText()
        p.fixed.margin_x = self.margin_x.value()
        p.fixed.margin_y = self.margin_y.value()

        p.auto_detect.side = self.side.currentData() or "bottom"
        p.auto_detect.offset_x = self.offset_x.value()
        p.auto_detect.offset_y = self.offset_y.value()
        variants_text = self.name_variants.toPlainText().strip()
        p.auto_detect.name_variants = parse_text_variants(variants_text)

        # Page settings are NOT managed here (managed from main window)

        cfg.scale = self.scale.value()

    def update_selected_pages(self, pages: list):
        """Compatibility: no-op (page selection moved to main window)."""
        pass
