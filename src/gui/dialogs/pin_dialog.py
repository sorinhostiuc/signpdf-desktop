"""
SignPDF — PinDialog (extracted from main_window.py).
Dialog for entering PKCS#11 token PIN.
"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QLabel, QLineEdit, QCheckBox, QDialogButtonBox,
)

from ...core.config import AppSettings
from ...core.i18n import tr
from ..design_tokens import get_colors, RADIUS


class PinDialog(QDialog):
    def __init__(self, parent=None, saved_pin: str = ""):
        super().__init__(parent)
        _dark = AppSettings.load().theme == "dark"
        _c = get_colors(_dark)
        self.setWindowTitle("PIN Token PKCS#11")
        self.setMinimumWidth(320)
        layout = QVBoxLayout(self)

        layout.addWidget(QLabel(tr("pin_prompt")))
        self.pin_edit = QLineEdit()
        self.pin_edit.setEchoMode(QLineEdit.EchoMode.Password)
        if saved_pin:
            self.pin_edit.setText(saved_pin)
        layout.addWidget(self.pin_edit)

        self.save_check = QCheckBox(tr("pin_save_keyring"))
        self.save_check.setChecked(bool(saved_pin))
        layout.addWidget(self.save_check)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        btn_ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        btn_ok.setText(f"\u2713 OK")
        btn_ok.setStyleSheet(
            f"QPushButton {{ background-color: {_c['success-500']}; color: {_c['text-on-primary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; padding: 6px 18px; font-weight: 600; }}"
            f"QPushButton:hover {{ background-color: {_c['success-600']}; }}"
            f"QPushButton:pressed {{ background-color: {_c['success-700']}; }}"
        )
        btn_cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        btn_cancel.setStyleSheet(
            f"QPushButton {{ background-color: {_c['surface-tertiary']}; color: {_c['text-primary']}; "
            f"border: 1px solid {_c['border-default']}; border-radius: {RADIUS['sm']}px; "
            f"padding: 6px 18px; font-weight: 500; }}"
            f"QPushButton:hover {{ background-color: {_c['surface-hover']}; }}"
            f"QPushButton:pressed {{ background-color: {_c['border-subtle']}; }}"
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_pin(self) -> str:
        return self.pin_edit.text()

    def should_save(self) -> bool:
        return self.save_check.isChecked()
