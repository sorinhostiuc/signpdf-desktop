"""
SignPDF — Logo Properties Panel
Edits logo source, position, size, and opacity.
Supports primary logo + extra logos + logo suggestions from profiles/templates.

Layout: flat form rows with section headers (no QGroupBox).
"""
import os
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFormLayout,
    QCheckBox, QDoubleSpinBox, QComboBox,
    QLineEdit, QPushButton, QFileDialog, QSlider,
    QListWidget, QListWidgetItem, QLabel, QSizePolicy,
)
from PySide6.QtCore import Signal, Qt
from PySide6.QtGui import QPixmap, QIcon

from ....core.i18n import tr
from ....core.stamp.model import StampConfig, LogoConfig
from ...design_tokens import checkbox_qss
from ._section_header import make_section_header, _btn_style_primary, _btn_style_danger, _compact_form, _get_dark


class LogoPanel(QWidget):
    """Panel for editing logo properties."""
    changed = Signal()

    def __init__(self, parent=None, logo_suggestions: list | None = None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self._logo_suggestions = logo_suggestions or []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 8, 16, 8)
        layout.setSpacing(2)

        # ── Logo suggestions from profiles/templates ──────────────────
        self._suggest_container = None
        self._build_suggestions_ui(layout)

        # ── Primary Logo section ──────────────────────────────────────
        layout.addWidget(make_section_header(tr("grp_logo")))

        gl = _compact_form()

        self.enabled = QCheckBox(tr("chk_logo_enabled"))
        self.enabled.setStyleSheet(checkbox_qss(dark=_get_dark()))
        self.enabled.toggled.connect(self._emit_changed)
        gl.addRow("", self.enabled)

        # Source path + browse
        src_row = QHBoxLayout()
        src_row.setSpacing(6)
        self.source_edit = QLineEdit()
        self.source_edit.setPlaceholderText(tr("logo_placeholder"))
        self.source_edit.setFixedHeight(36)
        self.source_edit.textChanged.connect(self._emit_changed)
        src_row.addWidget(self.source_edit)
        btn_browse = QPushButton(tr("btn_select"))
        btn_browse.setFixedHeight(36)
        btn_browse.setStyleSheet(_btn_style_primary())
        btn_browse.setProperty("signpdf_button_role", "primary")
        btn_browse.clicked.connect(self._browse_logo)
        src_row.addWidget(btn_browse)
        gl.addRow(tr("lbl_source"), src_row)

        self.source_type = QComboBox()
        self.source_type.addItems(["png", "pdf", "svg", "jpg"])
        self.source_type.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.source_type.currentTextChanged.connect(self._emit_changed)
        gl.addRow(tr("lbl_style"), self.source_type)

        self.position = QComboBox()
        self.position.addItems(["left", "right", "top", "bottom"])
        self.position.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.position.currentTextChanged.connect(self._emit_changed)
        gl.addRow(tr("lbl_position"), self.position)

        sz_row = QHBoxLayout()
        sz_row.setSpacing(6)
        self.size = QDoubleSpinBox()
        self.size.setRange(10, 200)
        self.size.setSingleStep(5)
        self.size.setValue(45.0)
        self.size.setSuffix(" pt")
        self.size.valueChanged.connect(self._emit_changed)
        self._size_slider = QSlider(Qt.Orientation.Horizontal)
        self._size_slider.setRange(100, 2000)
        self._size_slider.setValue(450)
        self._size_slider.valueChanged.connect(lambda v: self.size.setValue(v / 10.0))
        self.size.valueChanged.connect(lambda v: self._size_slider.setValue(int(v * 10)))
        sz_row.addWidget(self._size_slider, 1)
        sz_row.addWidget(self.size)
        gl.addRow(tr("lbl_size"), sz_row)

        op_row = QHBoxLayout()
        op_row.setSpacing(6)
        self.opacity = QDoubleSpinBox()
        self.opacity.setRange(0.0, 1.0)
        self.opacity.setSingleStep(0.1)
        self.opacity.setValue(1.0)
        self.opacity.valueChanged.connect(self._emit_changed)
        self._opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self._opacity_slider.setRange(0, 100)
        self._opacity_slider.setValue(100)
        self._opacity_slider.valueChanged.connect(lambda v: self.opacity.setValue(v / 100.0))
        self.opacity.valueChanged.connect(lambda v: self._opacity_slider.setValue(int(v * 100)))
        op_row.addWidget(self._opacity_slider, 1)
        op_row.addWidget(self.opacity)
        gl.addRow(tr("lbl_opacity"), op_row)

        mg_row = QHBoxLayout()
        mg_row.setSpacing(6)
        self.margin = QDoubleSpinBox()
        self.margin.setRange(0, 50)
        self.margin.setSingleStep(1)
        self.margin.setValue(8.0)
        self.margin.setSuffix(" pt")
        self.margin.valueChanged.connect(self._emit_changed)
        self._margin_slider = QSlider(Qt.Orientation.Horizontal)
        self._margin_slider.setRange(0, 500)
        self._margin_slider.setValue(80)
        self._margin_slider.valueChanged.connect(lambda v: self.margin.setValue(v / 10.0))
        self.margin.valueChanged.connect(lambda v: self._margin_slider.setValue(int(v * 10)))
        mg_row.addWidget(self._margin_slider, 1)
        mg_row.addWidget(self.margin)
        gl.addRow(tr("lbl_margin_x"), mg_row)

        layout.addLayout(gl)

        # ── Extra Logos section ───────────────────────────────────────
        layout.addWidget(make_section_header(tr("grp_extra_logos")))

        # List of extra logos
        self._extra_list = QListWidget()
        self._extra_list.setMaximumHeight(90)
        self._extra_list.currentRowChanged.connect(self._on_extra_selected)
        layout.addWidget(self._extra_list)

        # +/- buttons row
        btn_row = QHBoxLayout()
        btn_row.setSpacing(4)
        self._btn_add_extra = QPushButton("+")
        self._btn_add_extra.setFixedWidth(36)
        self._btn_add_extra.setStyleSheet(_btn_style_primary())
        self._btn_add_extra.setProperty("signpdf_button_role", "primary")
        self._btn_add_extra.setToolTip(tr("btn_add_extra_logo_tip"))
        self._btn_add_extra.clicked.connect(self._add_extra_logo)
        btn_row.addWidget(self._btn_add_extra)

        self._btn_remove_extra = QPushButton("−")
        self._btn_remove_extra.setFixedWidth(36)
        self._btn_remove_extra.setStyleSheet(_btn_style_danger())
        self._btn_remove_extra.setProperty("signpdf_button_role", "danger")
        self._btn_remove_extra.setToolTip(tr("btn_remove_extra_logo_tip"))
        self._btn_remove_extra.clicked.connect(self._remove_extra_logo)
        btn_row.addWidget(self._btn_remove_extra)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        # Edit form for selected extra logo (initially hidden)
        self._extra_edit_widget = QWidget()
        ef = _compact_form()
        ef.setContentsMargins(0, 4, 0, 0)
        self._extra_edit_widget.setLayout(ef)

        # Source
        esrc_row = QHBoxLayout()
        esrc_row.setSpacing(6)
        self._extra_source = QLineEdit()
        self._extra_source.setPlaceholderText(tr("extra_logo_placeholder"))
        self._extra_source.setFixedHeight(36)
        self._extra_source.textChanged.connect(self._update_extra_from_form)
        esrc_row.addWidget(self._extra_source)
        ebtn = QPushButton(tr("btn_select"))
        ebtn.setFixedHeight(36)
        ebtn.setStyleSheet(_btn_style_primary())
        ebtn.setProperty("signpdf_button_role", "primary")
        ebtn.clicked.connect(self._browse_extra_logo)
        esrc_row.addWidget(ebtn)
        ef.addRow(tr("extra_logo_file"), esrc_row)

        # Position
        self._extra_position = QComboBox()
        self._extra_position.addItems(["left", "right", "top", "bottom"])
        self._extra_position.currentTextChanged.connect(self._update_extra_from_form)
        ef.addRow(tr("extra_logo_position"), self._extra_position)

        # Size
        self._extra_size = QDoubleSpinBox()
        self._extra_size.setRange(10, 200)
        self._extra_size.setSingleStep(5)
        self._extra_size.setValue(45.0)
        self._extra_size.setSuffix(" pt")
        self._extra_size.valueChanged.connect(self._update_extra_from_form)
        ef.addRow(tr("extra_logo_size"), self._extra_size)

        # Opacity
        self._extra_opacity = QDoubleSpinBox()
        self._extra_opacity.setRange(0.0, 1.0)
        self._extra_opacity.setSingleStep(0.1)
        self._extra_opacity.setValue(1.0)
        self._extra_opacity.valueChanged.connect(self._update_extra_from_form)
        ef.addRow(tr("extra_logo_opacity"), self._extra_opacity)

        # Margin
        self._extra_margin = QDoubleSpinBox()
        self._extra_margin.setRange(0, 50)
        self._extra_margin.setSingleStep(1)
        self._extra_margin.setValue(8.0)
        self._extra_margin.setSuffix(" pt")
        self._extra_margin.valueChanged.connect(self._update_extra_from_form)
        ef.addRow(tr("extra_logo_margin"), self._extra_margin)

        self._extra_edit_widget.setVisible(False)
        layout.addWidget(self._extra_edit_widget)

        layout.addStretch()

        # Internal storage for extra logo configs
        self._extra_logos: list[LogoConfig] = []
        self._updating_extra = False  # guard for programmatic updates

    # ── Drag & Drop (image files onto logo panel) ──────────────────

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
        """Handle dropped image files — set as primary logo source."""
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if any(path.lower().endswith(ext) for ext in ('.png', '.jpg', '.jpeg', '.svg', '.pdf')):
                self.source_edit.setText(path)
                self.enabled.setChecked(True)
                # Auto-detect type
                ext = os.path.splitext(path)[1].lower().lstrip(".")
                idx = self.source_type.findText(ext)
                if idx >= 0:
                    self.source_type.setCurrentIndex(idx)
                self.changed.emit()
                break
        event.acceptProposedAction()

    # ── Logo suggestion helper ─────────────────────────────────────

    def _build_suggestions_ui(self, parent_layout: QVBoxLayout):
        """Build (or rebuild) the logo suggestions area."""
        # Remove old suggestions container if it exists
        if self._suggest_container is not None:
            parent_layout.removeWidget(self._suggest_container)
            self._suggest_container.deleteLater()
            self._suggest_container = None

        if not self._logo_suggestions:
            return

        self._suggest_container = QWidget()
        suggest_lay = QVBoxLayout(self._suggest_container)
        suggest_lay.setContentsMargins(0, 0, 0, 4)
        suggest_lay.setSpacing(4)

        suggest_header = make_section_header(tr("logo_suggestions_group"))
        suggest_lay.addWidget(suggest_header)

        suggest_lbl = QLabel(tr("logo_suggestions_hint"))
        suggest_lbl.setWordWrap(True)
        suggest_lbl.setObjectName("PanelHint")
        suggest_lay.addWidget(suggest_lbl)

        for logo_path in self._logo_suggestions:
            card = QHBoxLayout()
            card.setSpacing(8)

            thumb = QLabel()
            thumb.setFixedSize(48, 48)
            thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pix = QPixmap(logo_path)
            if not pix.isNull():
                thumb.setPixmap(pix.scaled(40, 40, Qt.AspectRatioMode.KeepAspectRatio,
                                           Qt.TransformationMode.SmoothTransformation))
            card.addWidget(thumb)

            fname = os.path.basename(logo_path)
            name_lbl = QLabel(self._short_logo_name(fname))
            name_lbl.setObjectName("PanelHint")
            name_lbl.setToolTip(logo_path)
            name_lbl.setMinimumWidth(0)
            name_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            card.addWidget(name_lbl, 1)

            use_btn = QPushButton(tr("btn_use_logo"))
            use_btn.setStyleSheet(_btn_style_primary())
            use_btn.setProperty("signpdf_button_role", "primary")
            use_btn.clicked.connect(lambda checked, p=logo_path: self._apply_suggestion(p))
            card.addWidget(use_btn)

            suggest_lay.addLayout(card)

        # Insert at position 0 (before primary logo section)
        parent_layout.insertWidget(0, self._suggest_container)

    @staticmethod
    def _short_logo_name(name: str, max_chars: int = 30) -> str:
        """Keep long logo filenames from widening the designer panel."""
        if len(name) <= max_chars:
            return name
        stem, ext = os.path.splitext(name)
        room = max(8, max_chars - len(ext) - 3)
        return f"{stem[:room]}...{ext}"

    def update_suggestions(self, logo_suggestions: list):
        """Update the logo suggestions list and rebuild the UI."""
        self._logo_suggestions = logo_suggestions or []
        self._build_suggestions_ui(self.layout())

    def _apply_suggestion(self, logo_path: str):
        """Apply a suggested logo to the primary logo field."""
        self.source_edit.setText(logo_path)
        self.enabled.setChecked(True)
        # Auto-detect type
        ext = os.path.splitext(logo_path)[1].lower().lstrip(".")
        idx = self.source_type.findText(ext)
        if idx >= 0:
            self.source_type.setCurrentIndex(idx)

    # ── Primary logo helpers ────────────────────────────────────────

    def _browse_logo(self):
        path, _ = QFileDialog.getOpenFileName(
            self, tr("dialog_select_logo"),
            os.path.expanduser("~"),
            "Images (*.png *.jpg *.jpeg *.svg *.pdf);;All Files (*)",
        )
        if path:
            self.source_edit.setText(path)
            # Auto-detect type
            ext = os.path.splitext(path)[1].lower().lstrip(".")
            idx = self.source_type.findText(ext)
            if idx >= 0:
                self.source_type.setCurrentIndex(idx)

    def _emit_changed(self):
        self.changed.emit()

    # ── Extra logo helpers ──────────────────────────────────────────

    def _add_extra_logo(self):
        """Open file dialog and add a new extra logo."""
        path, _ = QFileDialog.getOpenFileName(
            self, tr("dialog_select_extra_logo"),
            os.path.expanduser("~"),
            "Images (*.png *.jpg *.jpeg *.svg *.pdf);;All Files (*)",
        )
        if not path:
            return

        ext = os.path.splitext(path)[1].lower().lstrip(".")
        src_type = ext if ext in ("png", "pdf", "svg", "jpg") else "png"

        logo = LogoConfig(
            enabled=True,
            source=path,
            source_type=src_type,
            position="right",
            size=45.0,
            opacity=1.0,
            margin=8.0,
        )
        self._extra_logos.append(logo)
        self._refresh_extra_list()
        self._extra_list.setCurrentRow(len(self._extra_logos) - 1)
        self._emit_changed()

    def _remove_extra_logo(self):
        """Remove the selected extra logo."""
        row = self._extra_list.currentRow()
        if 0 <= row < len(self._extra_logos):
            self._extra_logos.pop(row)
            self._refresh_extra_list()
            if self._extra_logos:
                self._extra_list.setCurrentRow(min(row, len(self._extra_logos) - 1))
            else:
                self._extra_edit_widget.setVisible(False)
            self._emit_changed()

    def _refresh_extra_list(self):
        """Refresh the list widget from internal data."""
        self._extra_list.clear()
        for i, logo in enumerate(self._extra_logos):
            name = os.path.basename(logo.source) if logo.source else f"Logo {i + 1}"
            item = QListWidgetItem(f"{i + 1}. {name}")
            self._extra_list.addItem(item)

    def _on_extra_selected(self, row: int):
        """Load the selected extra logo into the edit form."""
        if row < 0 or row >= len(self._extra_logos):
            self._extra_edit_widget.setVisible(False)
            return

        self._extra_edit_widget.setVisible(True)
        self._updating_extra = True

        logo = self._extra_logos[row]
        self._extra_source.setText(logo.source)

        idx = self._extra_position.findText(logo.position)
        if idx >= 0:
            self._extra_position.setCurrentIndex(idx)

        self._extra_size.setValue(logo.size)
        self._extra_opacity.setValue(logo.opacity)
        self._extra_margin.setValue(logo.margin)

        self._updating_extra = False

    def _update_extra_from_form(self):
        """Write form values back to the selected extra logo config."""
        if self._updating_extra:
            return
        row = self._extra_list.currentRow()
        if row < 0 or row >= len(self._extra_logos):
            return

        logo = self._extra_logos[row]
        logo.source = self._extra_source.text()
        logo.position = self._extra_position.currentText()
        logo.size = self._extra_size.value()
        logo.opacity = self._extra_opacity.value()
        logo.margin = self._extra_margin.value()

        # Auto-detect source type
        ext = os.path.splitext(logo.source)[1].lower().lstrip(".")
        if ext in ("png", "pdf", "svg", "jpg"):
            logo.source_type = ext

        # Refresh name in list
        name = os.path.basename(logo.source) if logo.source else f"Logo {row + 1}"
        item = self._extra_list.item(row)
        if item:
            item.setText(f"{row + 1}. {name}")

        self._emit_changed()

    def _browse_extra_logo(self):
        """Browse for a new file for the currently selected extra logo."""
        path, _ = QFileDialog.getOpenFileName(
            self, tr("dialog_select_extra_logo"),
            os.path.expanduser("~"),
            "Images (*.png *.jpg *.jpeg *.svg *.pdf);;All Files (*)",
        )
        if path:
            self._extra_source.setText(path)

    # ── Config load/save ────────────────────────────────────────────

    def load_config(self, cfg: StampConfig):
        children = [self.enabled, self.source_edit, self.source_type,
                    self.position, self.size, self.opacity, self.margin]
        for w in children:
            w.blockSignals(True)

        l = cfg.logo
        self.enabled.setChecked(l.enabled)
        self.source_edit.setText(l.source)
        idx = self.source_type.findText(l.source_type)
        if idx >= 0:
            self.source_type.setCurrentIndex(idx)
        idx = self.position.findText(l.position)
        if idx >= 0:
            self.position.setCurrentIndex(idx)
        self.size.setValue(l.size)
        self.opacity.setValue(l.opacity)
        self.margin.setValue(l.margin)

        for w in children:
            w.blockSignals(False)

        # Load extra logos
        self._extra_logos = [
            LogoConfig(
                enabled=el.enabled,
                source=el.source,
                source_type=el.source_type,
                position=el.position,
                size=el.size,
                opacity=el.opacity,
                margin=el.margin,
            )
            for el in cfg.extra_logos
        ]
        self._refresh_extra_list()
        if self._extra_logos:
            self._extra_list.setCurrentRow(0)
        else:
            self._extra_edit_widget.setVisible(False)

    def apply_to_config(self, cfg: StampConfig):
        l = cfg.logo
        l.enabled = self.enabled.isChecked()
        l.source = self.source_edit.text()
        l.source_type = self.source_type.currentText()
        l.position = self.position.currentText()
        l.size = self.size.value()
        l.opacity = self.opacity.value()
        l.margin = self.margin.value()

        # Apply extra logos
        cfg.extra_logos = [
            LogoConfig(
                enabled=el.enabled,
                source=el.source,
                source_type=el.source_type,
                position=el.position,
                size=el.size,
                opacity=el.opacity,
                margin=el.margin,
            )
            for el in self._extra_logos
        ]
