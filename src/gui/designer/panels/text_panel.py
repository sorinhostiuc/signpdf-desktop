"""
SignPDF — Text Lines Properties Panel
Edit text lines: add/remove/reorder, with inline editor for font, size, color, weight.

Layout: flat form rows with section headers (no QGroupBox).
"""
from __future__ import annotations
from typing import List

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFormLayout,
    QListWidget, QListWidgetItem,
    QPushButton, QLineEdit, QDoubleSpinBox, QComboBox,
    QLabel, QSlider, QSizePolicy,
)
from PySide6.QtCore import Signal, Qt

from ....core.stamp.model import StampConfig, TextLineConfig, TextBlockConfig
from ....core.i18n import tr
from ..widgets import ColorButton, FlowLayout
from ._section_header import (
    make_section_header, _btn_style_primary, _btn_style_danger, _btn_style_ghost,
    _tag_btn_style, _compact_form,
)


class TextLineEditor(QWidget):
    """Inline editor for a single text line's properties."""
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(0)
        layout = _compact_form()
        layout.setContentsMargins(0, 4, 0, 4)
        self.setLayout(layout)

        self.content = QLineEdit()
        self.content.setPlaceholderText(tr("txt_placeholder"))
        self.content.setMinimumWidth(0)
        self.content.textChanged.connect(self._emit)
        layout.addRow(tr("lbl_text"), self.content)

        # Font family picker with preview
        self.font_family = QComboBox()
        self.font_family.setEditable(False)
        self.font_family.setMaxVisibleItems(15)
        self.font_family.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._populate_fonts()
        self.font_family.currentTextChanged.connect(self._on_font_changed)
        layout.addRow(tr("lbl_font_family") if tr("lbl_font_family") != "lbl_font_family" else "Font:", self.font_family)

        self.font_weight = QComboBox()
        self.font_weight.addItems(["normal", "bold", "italic", "bolditalic"])
        self.font_weight.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.font_weight.currentTextChanged.connect(self._emit)
        layout.addRow(tr("lbl_style"), self.font_weight)

        fs_row = QHBoxLayout()
        fs_row.setSpacing(6)
        self.font_size = QDoubleSpinBox()
        self.font_size.setRange(4, 36)
        self.font_size.setSingleStep(0.5)
        self.font_size.setValue(8.0)
        self.font_size.setSuffix(" pt")
        self.font_size.valueChanged.connect(self._emit)
        self._fs_slider = QSlider(Qt.Orientation.Horizontal)
        self._fs_slider.setRange(40, 360)
        self._fs_slider.setValue(80)
        self._fs_slider.valueChanged.connect(lambda v: self.font_size.setValue(v / 10.0))
        self.font_size.valueChanged.connect(lambda v: self._fs_slider.setValue(int(v * 10)))
        fs_row.addWidget(self._fs_slider, 1)
        fs_row.addWidget(self.font_size)
        layout.addRow(tr("lbl_size"), fs_row)

        self.color = ColorButton("#1A3380")
        self.color.color_changed.connect(self._emit)
        layout.addRow(tr("lbl_color"), self.color)

        op_row = QHBoxLayout()
        op_row.setSpacing(6)
        self.opacity = QDoubleSpinBox()
        self.opacity.setRange(0.0, 1.0)
        self.opacity.setSingleStep(0.1)
        self.opacity.setValue(1.0)
        self.opacity.valueChanged.connect(self._emit)
        self._op_slider = QSlider(Qt.Orientation.Horizontal)
        self._op_slider.setRange(0, 100)
        self._op_slider.setValue(100)
        self._op_slider.valueChanged.connect(lambda v: self.opacity.setValue(v / 100.0))
        self.opacity.valueChanged.connect(lambda v: self._op_slider.setValue(int(v * 100)))
        op_row.addWidget(self._op_slider, 1)
        op_row.addWidget(self.opacity)
        layout.addRow(tr("lbl_opacity"), op_row)

        # Variables hint label
        hint = QLabel(tr("txt_variables_hint"))
        hint.setObjectName("PanelHint")
        hint.setWordWrap(True)
        layout.addRow(hint)

        # Clickable variable tag buttons — flow layout (wraps automatically)
        from ....core.stamp.variables import BUILTIN_TAGS, EXTRA_TAGS
        tag_style = _tag_btn_style()

        tags_widget = QWidget()
        tags_flow = FlowLayout(tags_widget, h_spacing=4, v_spacing=4)
        tags_flow.setContentsMargins(0, 0, 0, 0)
        for tag in BUILTIN_TAGS + EXTRA_TAGS:
            btn = QPushButton(tag)
            btn.setObjectName("TagButton")
            btn.setFixedHeight(22)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(tag_style)
            btn.setToolTip(f"Insert {tag} at cursor")
            btn.clicked.connect(lambda checked, t=tag: self._insert_tag_at_cursor(t))
            tags_flow.addWidget(btn)
        layout.addRow(tags_widget)

    def _populate_fonts(self):
        """Populate font combo with system fonts + built-in fallbacks."""
        from PySide6.QtGui import QFontDatabase
        families = sorted(set(QFontDatabase.families()))

        # Preferred fonts first
        preferred = ["Arial", "Helvetica", "DejaVu Sans", "Liberation Sans",
                     "Times New Roman", "Courier New", "Calibri", "Verdana",
                     "Georgia", "Tahoma", "Segoe UI"]
        added = set()
        for pf in preferred:
            for f in families:
                if f.lower() == pf.lower():
                    self.font_family.addItem(f)
                    added.add(f)
                    break

        if added:
            self.font_family.insertSeparator(len(added))

        for f in families:
            if f not in added and not f.startswith("."):
                self.font_family.addItem(f)

        # Fallback
        if self.font_family.count() == 0:
            self.font_family.addItems(["Helvetica", "Arial", "DejaVu Sans"])

    def _on_font_changed(self, name: str):
        """Update font preview when selection changes."""
        from PySide6.QtGui import QFont as QF
        # Store the font name from the signal (always correct)
        self._last_font_name = name
        font = QF(name, 10)
        self.font_family.setFont(font)
        self._emit()

    def _insert_tag_at_cursor(self, tag: str):
        """Insert a variable tag at the current cursor position in the text field."""
        self.content.insert(tag)
        self.content.setFocus()
        self._emit()

    def _emit(self):
        self.changed.emit()

    def load_line(self, tl: TextLineConfig):
        """Populate from a TextLineConfig."""
        children = [self.content, self.font_family, self.font_weight,
                    self.font_size, self.color, self.opacity]
        for w in children:
            w.blockSignals(True)

        self.content.setText(tl.content)
        # Font family
        idx = self.font_family.findText(tl.font_family)
        if idx >= 0:
            self.font_family.setCurrentIndex(idx)
        else:
            # Try case-insensitive match
            for i in range(self.font_family.count()):
                if self.font_family.itemText(i).lower() == tl.font_family.lower():
                    self.font_family.setCurrentIndex(i)
                    break
        # Keep _last_font_name in sync
        self._last_font_name = self.font_family.currentText()
        idx = self.font_weight.findText(tl.font_weight)
        if idx >= 0:
            self.font_weight.setCurrentIndex(idx)
        self.font_size.setValue(tl.font_size)
        self.color.set_color(tl.color)
        self.opacity.setValue(tl.opacity)

        for w in children:
            w.blockSignals(False)

    def save_to_line(self, tl: TextLineConfig):
        """Write editor values back to TextLineConfig."""
        tl.content = self.content.text()
        # Use _last_font_name if available (from signal, always reliable)
        tl.font_family = getattr(self, '_last_font_name', None) or self.font_family.currentText()
        tl.font_weight = self.font_weight.currentText()
        tl.font_size = self.font_size.value()
        tl.color = self.color.get_color()
        tl.opacity = self.opacity.value()


class TextPanel(QWidget):
    """Panel for editing text lines and text block settings."""
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._lines: List[TextLineConfig] = []
        self._current_idx: int = -1
        # Match other panels: don't force tab widget wider
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(0)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 8, 16, 8)
        layout.setSpacing(2)

        # ── Text Block Settings section ──
        layout.addWidget(make_section_header(tr("grp_text_block")))

        block_layout = _compact_form()

        self.alignment = QComboBox()
        self.alignment.addItems(["left", "center", "right"])
        self.alignment.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.alignment.currentTextChanged.connect(self._emit_changed)
        block_layout.addRow(tr("lbl_align"), self.alignment)

        ls_row = QHBoxLayout()
        ls_row.setSpacing(6)
        self.line_spacing = QDoubleSpinBox()
        self.line_spacing.setRange(0.8, 3.0)
        self.line_spacing.setSingleStep(0.1)
        self.line_spacing.setValue(1.4)
        self.line_spacing.valueChanged.connect(self._emit_changed)
        self._ls_slider = QSlider(Qt.Orientation.Horizontal)
        self._ls_slider.setRange(8, 30)
        self._ls_slider.setValue(14)
        self._ls_slider.valueChanged.connect(lambda v: self.line_spacing.setValue(v / 10.0))
        self.line_spacing.valueChanged.connect(lambda v: self._ls_slider.setValue(int(v * 10)))
        ls_row.addWidget(self._ls_slider, 1)
        ls_row.addWidget(self.line_spacing)
        block_layout.addRow(tr("lbl_line_spacing"), ls_row)

        layout.addLayout(block_layout)

        # ── Lines List section ──
        layout.addWidget(make_section_header(tr("grp_lines")))

        self.list_widget = QListWidget()
        self.list_widget.setMaximumHeight(100)
        self.list_widget.setMinimumWidth(0)
        self.list_widget.setStyleSheet(
            "QListWidget { font-size: 11px; padding: 0; }"
            "QListWidget::item { padding: 1px 4px; }"
        )
        self.list_widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.list_widget.currentRowChanged.connect(self._on_line_selected)
        layout.addWidget(self.list_widget)

        # Buttons — two rows, all ghost style (no colored backgrounds)
        _ghost = _btn_style_ghost()
        btns_row1 = QHBoxLayout()
        btns_row1.setSpacing(4)
        btn_add = QPushButton(tr("btn_add_line_tip"))
        btn_add.setStyleSheet(_ghost)
        btn_add.clicked.connect(self._add_line)
        btn_remove = QPushButton(tr("btn_remove_line_tip"))
        btn_remove.setStyleSheet(_ghost)
        btn_remove.clicked.connect(self._remove_line)
        btn_dup = QPushButton(tr("btn_duplicate_tip"))
        btn_dup.setStyleSheet(_ghost)
        btn_dup.clicked.connect(self._duplicate_line)
        btns_row1.addWidget(btn_add)
        btns_row1.addWidget(btn_remove)
        btns_row1.addWidget(btn_dup)
        btns_row1.addStretch()
        layout.addLayout(btns_row1)

        btns_row2 = QHBoxLayout()
        btns_row2.setSpacing(4)
        btn_up = QPushButton(tr("btn_move_up_tip"))
        btn_up.setStyleSheet(_ghost)
        btn_up.clicked.connect(self._move_up)
        btn_down = QPushButton(tr("btn_move_down_tip"))
        btn_down.setStyleSheet(_ghost)
        btn_down.clicked.connect(self._move_down)
        btns_row2.addWidget(btn_up)
        btns_row2.addWidget(btn_down)
        btns_row2.addStretch()
        layout.addLayout(btns_row2)

        # ── Inline Editor section ──
        layout.addWidget(make_section_header(tr("grp_editor")))
        self.editor = TextLineEditor()
        self.editor.setMinimumWidth(0)
        self.editor.setContentsMargins(0, 0, 0, 0)
        self.editor.changed.connect(self._on_editor_changed)
        layout.addWidget(self.editor)

        layout.addStretch()

    def _emit_changed(self):
        self.changed.emit()

    def _refresh_list(self):
        """Refresh the list widget from internal lines."""
        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        for i, tl in enumerate(self._lines):
            preview = tl.content if tl.content else tr("text_line_empty")
            style = f"[{tl.font_weight}, {tl.font_size}pt]"
            item = QListWidgetItem(f"{i+1}. {preview}  {style}")
            self.list_widget.addItem(item)
        self.list_widget.blockSignals(False)

    def _on_line_selected(self, row: int):
        # Save current editor state
        if 0 <= self._current_idx < len(self._lines):
            self.editor.save_to_line(self._lines[self._current_idx])

        self._current_idx = row
        if 0 <= row < len(self._lines):
            self.editor.setEnabled(True)
            self.editor.load_line(self._lines[row])
        else:
            self.editor.setEnabled(False)

    def _on_editor_changed(self):
        if 0 <= self._current_idx < len(self._lines):
            self.editor.save_to_line(self._lines[self._current_idx])
            # Update list preview text without triggering line selection signals
            self._refresh_list()
            self.list_widget.blockSignals(True)
            self.list_widget.setCurrentRow(self._current_idx)
            self.list_widget.blockSignals(False)
        self._emit_changed()

    def _add_line(self):
        tl = TextLineConfig(content=tr("new_line"), font_size=8.0, color="#333333")
        self._lines.append(tl)
        self._refresh_list()
        self.list_widget.setCurrentRow(len(self._lines) - 1)
        self._emit_changed()

    def _remove_line(self):
        row = self.list_widget.currentRow()
        if 0 <= row < len(self._lines):
            self._current_idx = -1
            self._lines.pop(row)
            self._refresh_list()
            if self._lines:
                new_row = min(row, len(self._lines) - 1)
                self.list_widget.setCurrentRow(new_row)
            self._emit_changed()

    def _move_up(self):
        row = self.list_widget.currentRow()
        if row > 0:
            self._save_current()
            self._lines[row], self._lines[row-1] = self._lines[row-1], self._lines[row]
            self._current_idx = -1  # prevent _on_line_selected from saving stale data
            self._refresh_list()
            self.list_widget.setCurrentRow(row - 1)
            self._emit_changed()

    def _move_down(self):
        row = self.list_widget.currentRow()
        if 0 <= row < len(self._lines) - 1:
            self._save_current()
            self._lines[row], self._lines[row+1] = self._lines[row+1], self._lines[row]
            self._current_idx = -1  # prevent _on_line_selected from saving stale data
            self._refresh_list()
            self.list_widget.setCurrentRow(row + 1)
            self._emit_changed()

    def _duplicate_line(self):
        row = self.list_widget.currentRow()
        if 0 <= row < len(self._lines):
            self._save_current()
            import copy
            dup = copy.deepcopy(self._lines[row])
            self._lines.insert(row + 1, dup)
            self._current_idx = -1  # prevent _on_line_selected from saving stale data
            self._refresh_list()
            self.list_widget.setCurrentRow(row + 1)
            self._emit_changed()

    def _save_current(self):
        """Save editor state to current line."""
        if 0 <= self._current_idx < len(self._lines):
            self.editor.save_to_line(self._lines[self._current_idx])

    def load_config(self, cfg: StampConfig):
        # Block all direct children to prevent cascade
        for w in [self.alignment, self.line_spacing, self.list_widget]:
            w.blockSignals(True)
        self._current_idx = -1

        # Text block
        idx = self.alignment.findText(cfg.text_block.alignment)
        if idx >= 0:
            self.alignment.setCurrentIndex(idx)
        self.line_spacing.setValue(cfg.text_block.line_spacing)

        # Lines - deep copy
        import copy
        self._lines = [copy.deepcopy(tl) for tl in cfg.text_lines]
        self._refresh_list()
        if self._lines:
            self.list_widget.setCurrentRow(0)
            self._current_idx = 0
            self.editor.setEnabled(True)
            self.editor.load_line(self._lines[0])
        else:
            self.editor.setEnabled(False)

        for w in [self.alignment, self.line_spacing, self.list_widget]:
            w.blockSignals(False)

    def apply_to_config(self, cfg: StampConfig):
        self._save_current()
        cfg.text_block.alignment = self.alignment.currentText()
        cfg.text_block.line_spacing = self.line_spacing.value()

        import copy
        cfg.text_lines = [copy.deepcopy(tl) for tl in self._lines]
