"""
SignPDF — Designer: Handwritten Signature Panel
Configure scanned/handwritten signature image overlay on stamps.

Layout: flat form rows with section headers (no QGroupBox).
"""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QComboBox, QCheckBox, QFileDialog, QLineEdit,
    QFrame,
)
from PySide6.QtCore import Signal, Qt
from PySide6.QtGui import QPixmap

from ....core.i18n import tr
from ....core.stamp.model import StampConfig, HandwrittenConfig
from ...design_tokens import checkbox_qss
from ..widgets import LabeledSlider
from ._section_header import make_section_header, _btn_style_primary, _compact_form, _get_dark


class HandwrittenPanel(QWidget):
    """Panel for configuring a scanned handwritten signature overlay."""
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self._building = False
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 8, 16, 8)
        layout.setSpacing(2)

        # ── Enable ──
        self.enabled_check = QCheckBox(tr("chk_handwritten"))
        self.enabled_check.setObjectName("PanelToggle")
        self.enabled_check.setMinimumHeight(26)
        self.enabled_check.setStyleSheet(checkbox_qss(dark=_get_dark()))
        self.enabled_check.toggled.connect(self._on_toggle)
        layout.addWidget(self.enabled_check)

        info = QLabel(tr("hw_info"))
        info.setObjectName("PanelHint")
        info.setWordWrap(True)
        layout.addWidget(info)

        # ── Content widget (collapsible) ──
        self.content = QWidget()
        cl = QVBoxLayout(self.content)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(2)

        # ── Image section ──
        cl.addWidget(make_section_header(tr("grp_handwritten")))

        path_row = QHBoxLayout()
        path_row.setSpacing(6)
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText(tr("hw_placeholder"))
        self.path_edit.setReadOnly(True)
        self.path_edit.setFixedHeight(36)
        path_row.addWidget(self.path_edit, 1)

        btn_browse = QPushButton(tr("hw_browse"))
        btn_browse.setFixedHeight(36)
        btn_browse.setStyleSheet(
            _btn_style_primary()
            + " QPushButton { min-height: 36px; max-height: 36px; }"
        )
        btn_browse.setProperty("signpdf_button_role", "primary")
        btn_browse.clicked.connect(self._browse_image)
        path_row.addWidget(btn_browse)
        cl.addLayout(path_row)

        # Preview hint
        self.path_status = QLabel("")
        self.path_status.setObjectName("PanelHint")
        cl.addWidget(self.path_status)

        # ── Thumbnail preview ──
        self.thumb_frame = QFrame()
        self.thumb_frame.setObjectName("hwThumbFrame")
        self.thumb_frame.setFrameStyle(QFrame.Shape.NoFrame)
        thumb_layout = QVBoxLayout(self.thumb_frame)
        thumb_layout.setContentsMargins(4, 4, 4, 4)

        self.thumb_label = QLabel(tr("hw_no_image"))
        self.thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb_label.setMinimumHeight(80)
        self.thumb_label.setMaximumHeight(140)
        self.thumb_label.setObjectName("PanelHint")
        thumb_layout.addWidget(self.thumb_label)

        self.thumb_size_label = QLabel("")
        self.thumb_size_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb_size_label.setObjectName("PanelHint")
        thumb_layout.addWidget(self.thumb_size_label)

        cl.addWidget(self.thumb_frame)

        # ── Position & Size section ──
        cl.addWidget(make_section_header(tr("hw_grp_position")))

        # Position selector
        pos_row = QHBoxLayout()
        pos_row.setSpacing(6)
        pos_row.addWidget(QLabel(tr("hw_lbl_position")))
        self.position_combo = QComboBox()
        self.position_combo.addItem(tr("hw_above"), "above_text")
        self.position_combo.addItem(tr("hw_below"), "below_text")
        self.position_combo.addItem(tr("hw_left"), "left")
        self.position_combo.addItem(tr("hw_right"), "right")
        self.position_combo.addItem(tr("hw_overlay"), "overlay_center")
        self.position_combo.currentIndexChanged.connect(self._emit_changed)
        pos_row.addWidget(self.position_combo, 1)
        cl.addLayout(pos_row)

        # Width
        self.width_slider = LabeledSlider(
            tr("hw_width_label"), 20, 300, 80, suffix=" pt"
        )
        self.width_slider.valueChanged.connect(self._emit_changed)
        cl.addWidget(self.width_slider)

        # Opacity
        self.opacity_slider = LabeledSlider(
            tr("hw_opacity_label"), 10, 100, 85, suffix="%"
        )
        self.opacity_slider.valueChanged.connect(self._emit_changed)
        cl.addWidget(self.opacity_slider)

        # Offset X
        self.offset_x_slider = LabeledSlider("Offset X:", -50, 50, 0, suffix=" pt")
        self.offset_x_slider.valueChanged.connect(self._emit_changed)
        cl.addWidget(self.offset_x_slider)

        # Offset Y
        self.offset_y_slider = LabeledSlider("Offset Y:", -50, 50, 0, suffix=" pt")
        self.offset_y_slider.valueChanged.connect(self._emit_changed)
        cl.addWidget(self.offset_y_slider)

        # ── Tips ──
        tips = QLabel(tr("hw_tips"))
        tips.setObjectName("PanelHint")
        tips.setWordWrap(True)
        cl.addWidget(tips)

        cl.addStretch()

        layout.addWidget(self.content)
        layout.addStretch()

    # ── Drag & Drop (image files onto handwritten panel) ──

    def dragEnterEvent(self, event):
        """Accept drag of image files."""
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                path = url.toLocalFile().lower()
                if path.endswith(('.png', '.jpg', '.jpeg', '.svg', '.pdf')):
                    event.acceptProposedAction()
                    return
        super().dragEnterEvent(event)

    def dropEvent(self, event):
        """Handle dropped image files — set as handwritten signature image."""
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if any(path.lower().endswith(ext) for ext in ('.png', '.jpg', '.jpeg', '.svg', '.pdf')):
                self.path_edit.setText(path)
                self.enabled_check.setChecked(True)
                if os.path.isfile(path):
                    fname = os.path.basename(path)
                    size_kb = os.path.getsize(path) / 1024
                    self.path_status.setText(f"\u2705 {fname} ({size_kb:.0f} KB)")
                    self._update_thumbnail(path)
                self._emit_changed()
                break
        event.acceptProposedAction()

    # ── UI events ──

    def _on_toggle(self, checked: bool):
        self.content.setVisible(checked)
        self._emit_changed()

    def _browse_image(self):
        start_dir = ""
        current = self.path_edit.text()
        if current and os.path.isdir(os.path.dirname(current)):
            start_dir = os.path.dirname(current)
        else:
            start_dir = str(Path.home() / "Pictures")

        path, _ = QFileDialog.getOpenFileName(
            self, tr("hw_dlg_title"), start_dir,
            tr("hw_dlg_filter"),
        )
        if path:
            self.path_edit.setText(path)
            fname = os.path.basename(path)
            size_kb = os.path.getsize(path) / 1024
            self.path_status.setText(f"\u2705 {fname} ({size_kb:.0f} KB)")
            self._update_thumbnail(path)
            self._emit_changed()

    def _update_thumbnail(self, path: str):
        """Update the thumbnail preview with the given image path."""
        if not path or not os.path.isfile(path):
            self.thumb_label.setPixmap(QPixmap())
            self.thumb_label.setText(tr("hw_no_image"))
            self.thumb_size_label.setText("")
            return

        try:
            pixmap = QPixmap(path)
            if pixmap.isNull():
                self.thumb_label.setText(tr("hw_invalid_image"))
                self.thumb_size_label.setText("")
                return

            orig_w, orig_h = pixmap.width(), pixmap.height()

            # Scale to fit within thumb_label, preserving aspect ratio
            max_w = self.thumb_label.width() - 16 if self.thumb_label.width() > 32 else 200
            max_h = self.thumb_label.maximumHeight() - 8
            scaled = pixmap.scaled(
                max_w, max_h,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.thumb_label.setPixmap(scaled)
            self.thumb_size_label.setText(f"{orig_w} \u00d7 {orig_h} px")
        except Exception:
            self.thumb_label.setText(tr("hw_load_error"))
            self.thumb_size_label.setText("")

    def _emit_changed(self, *_):
        if not self._building:
            self.changed.emit()

    # ── Config load/apply ──

    def load_config(self, cfg: StampConfig):
        self._building = True
        hw = cfg.handwritten

        self.enabled_check.setChecked(hw.enabled)
        self.content.setVisible(hw.enabled)

        if hw.image_path:
            self.path_edit.setText(hw.image_path)
            if os.path.isfile(hw.image_path):
                fname = os.path.basename(hw.image_path)
                size_kb = os.path.getsize(hw.image_path) / 1024
                self.path_status.setText(f"\u2705 {fname} ({size_kb:.0f} KB)")
                self._update_thumbnail(hw.image_path)
            else:
                self.path_status.setText(tr("hw_file_not_found"))
                self._update_thumbnail("")
        else:
            self.path_edit.clear()
            self.path_status.clear()
            self._update_thumbnail("")

        # Position
        for i in range(self.position_combo.count()):
            if self.position_combo.itemData(i) == hw.position:
                self.position_combo.setCurrentIndex(i)
                break

        self.width_slider.setValue(int(hw.width))
        self.opacity_slider.setValue(int(hw.opacity * 100))
        self.offset_x_slider.setValue(int(hw.offset_x))
        self.offset_y_slider.setValue(int(hw.offset_y))

        self._building = False

    def apply_to_config(self, cfg: StampConfig):
        hw = cfg.handwritten
        hw.enabled = self.enabled_check.isChecked()
        hw.image_path = self.path_edit.text()
        hw.position = self.position_combo.currentData() or "above_text"
        hw.width = float(self.width_slider.value())
        hw.opacity = self.opacity_slider.value() / 100.0
        hw.offset_x = float(self.offset_x_slider.value())
        hw.offset_y = float(self.offset_y_slider.value())
