"""
SignPDF — WatchFolderConfigDialog (extracted from main_window.py).
Dialog for configuring a watched folder.
"""
from __future__ import annotations

import os

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox,
    QLineEdit, QFormLayout, QCheckBox, QFileDialog,
)

from ...core.i18n import tr


class WatchFolderConfigDialog(QDialog):
    """Dialog for configuring a watched folder."""

    def __init__(self, config, templates: dict, parent=None):
        super().__init__(parent)
        from ...core.config import WatchFolderConfig
        self._config = config
        self._templates = templates
        self.setWindowTitle(tr("watch_config_title"))
        self.setMinimumWidth(450)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(8)

        # Folder path (read-only, single line with tooltip for full path)
        self.folder_label = QLabel(config.folder_path)
        self.folder_label.setWordWrap(False)
        self.folder_label.setToolTip(config.folder_path)
        form.addRow(tr("watch_config_folder"), self.folder_label)

        # Template dropdown
        self.template_combo = QComboBox()
        self.template_combo.addItem(tr("watch_config_template_current"), "")
        for tid, t in sorted(templates.items()):
            self.template_combo.addItem(t.name, tid)
        if config.template_id:
            for i in range(self.template_combo.count()):
                if self.template_combo.itemData(i) == config.template_id:
                    self.template_combo.setCurrentIndex(i)
                    break
        form.addRow(tr("watch_config_template"), self.template_combo)

        # File type filter
        _filter_col = QVBoxLayout()
        _filter_col.setSpacing(4)
        self._filter_combo = QComboBox()
        _file_filters = [
            ("*.pdf", "PDF only (*.pdf)"),
            ("*.pdf;*.docx;*.doc", "PDF + Word (*.pdf, *.docx, *.doc)"),
            ("*.pdf;*.docx;*.doc;*.xlsx;*.xls;*.pptx", "PDF + Office (*.pdf, *.docx, *.xlsx, *.pptx)"),
            ("*.pdf;*.docx;*.doc;*.odt;*.txt", "PDF + Documents (*.pdf, *.docx, *.odt, *.txt)"),
            ("*", "All files (*)"),
            ("__custom__", "Custom pattern..."),
        ]
        _matched = False
        for val, label in _file_filters:
            self._filter_combo.addItem(label, val)
        self.glob_edit = QLineEdit(config.glob_pattern)
        self.glob_edit.setPlaceholderText("*.pdf;*.docx")
        self.glob_edit.setVisible(False)
        # Try to match existing pattern to a preset
        for i in range(self._filter_combo.count()):
            if self._filter_combo.itemData(i) == config.glob_pattern:
                self._filter_combo.setCurrentIndex(i)
                _matched = True
                break
        if not _matched and config.glob_pattern:
            for i in range(self._filter_combo.count()):
                if self._filter_combo.itemData(i) == "__custom__":
                    self._filter_combo.setCurrentIndex(i)
                    break
            self.glob_edit.setVisible(True)
        self._filter_combo.currentIndexChanged.connect(
            lambda _: self.glob_edit.setVisible(self._filter_combo.currentData() == "__custom__")
        )
        _filter_col.addWidget(self._filter_combo)
        _filter_col.addWidget(self.glob_edit)
        form.addRow(tr("watch_config_glob"), _filter_col)

        # Auto-sign checkbox
        self.auto_sign_check = QCheckBox(tr("watch_config_auto_sign"))
        self.auto_sign_check.setChecked(config.auto_sign)
        form.addRow("", self.auto_sign_check)

        # Recursive checkbox
        self.recursive_check = QCheckBox(
            tr("watch_config_recursive") if tr("watch_config_recursive") != "watch_config_recursive"
            else "Recursive (include subdirectories)"
        )
        self.recursive_check.setChecked(config.recursive)
        form.addRow("", self.recursive_check)

        # Output directory
        out_row = QHBoxLayout()
        self.output_edit = QLineEdit(config.output_dir)
        self.output_edit.setPlaceholderText(tr("watch_config_output_dir"))
        out_row.addWidget(self.output_edit)
        btn_browse = QPushButton("...")
        btn_browse.setFixedWidth(30)
        btn_browse.clicked.connect(self._browse_output)
        out_row.addWidget(btn_browse)
        form.addRow(tr("watch_config_output_dir"), out_row)

        layout.addLayout(form)

        # Buttons
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_ok = QPushButton("OK")
        btn_ok.clicked.connect(self.accept)
        btn_cancel = QPushButton(tr("btn_cancel"))
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_ok)
        btn_row.addWidget(btn_cancel)
        layout.addLayout(btn_row)

    def _browse_output(self):
        d = QFileDialog.getExistingDirectory(
            self,
            tr("settings_browse_output"),
            self._initial_folder_for_dialog(
                self.output_edit.text() if hasattr(self, "output_edit") else "",
                getattr(self._config, "output_dir", ""),
                getattr(self._config, "folder_path", ""),
            ),
        )
        if d:
            self.output_edit.setText(d)

    def _initial_folder_for_dialog(self, *candidates: str) -> str:
        for candidate in candidates:
            path = os.path.expanduser((candidate or "").strip())
            if path and os.path.isdir(path):
                return path
        downloads = os.path.join(os.path.expanduser("~"), "Downloads")
        return downloads if os.path.isdir(downloads) else os.path.expanduser("~")

    def get_config(self):
        from ...core.config import WatchFolderConfig
        return WatchFolderConfig(
            folder_path=self._config.folder_path,
            template_id=self.template_combo.currentData() or "",
            glob_pattern=(self.glob_edit.text().strip() or "*.pdf") if self._filter_combo.currentData() == "__custom__" else (self._filter_combo.currentData() or "*.pdf"),
            auto_sign=self.auto_sign_check.isChecked(),
            output_dir=self.output_edit.text().strip(),
            recursive=self.recursive_check.isChecked(),
        )
