"""
SignPDF — P12PasswordDialog and passphrase helpers (extracted from main_window.py).
Dialog for entering P12 certificate password, with keyring persistence.
"""
from __future__ import annotations

import os
import logging
from typing import Optional

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QLabel, QLineEdit, QCheckBox, QDialogButtonBox,
)

from ...core.i18n import tr
from ..design_tokens import get_colors, RADIUS

log = logging.getLogger(__name__)


class P12PasswordDialog(QDialog):
    """Dialog for entering P12 certificate password, with 'Remember' checkbox."""

    def __init__(self, p12_filename: str = "", saved_pwd: str = "", parent=None,
                 error: str = ""):
        super().__init__(parent)
        self.setWindowTitle(
            tr("p12_pwd_title") if tr("p12_pwd_title") != "p12_pwd_title"
            else "P12 Certificate Password"
        )
        self.setMinimumWidth(360)
        layout = QVBoxLayout(self)

        _prompt = (
            tr("p12_pwd_prompt") if tr("p12_pwd_prompt") != "p12_pwd_prompt"
            else "Enter the password for the digital certificate:"
        )
        layout.addWidget(QLabel(_prompt))

        if p12_filename:
            _file_label = QLabel(f"\U0001f4c4 {p12_filename}")
            _file_label.setStyleSheet("font-weight: 600; color: palette(highlight); margin: 4px 0;")
            layout.addWidget(_file_label)

        self.pwd_edit = QLineEdit()
        self.pwd_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.pwd_edit.setPlaceholderText("\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022")
        if saved_pwd:
            self.pwd_edit.setText(saved_pwd)
        layout.addWidget(self.pwd_edit)
        if error:
            _error_label = QLabel(error)
            _error_label.setWordWrap(True)
            _error_label.setStyleSheet("color: #dc2626;")
            layout.addWidget(_error_label)

        self.save_check = QCheckBox(
            tr("p12_pwd_remember") if tr("p12_pwd_remember") != "p12_pwd_remember"
            else "Remember password"
        )
        self.save_check.setChecked(bool(saved_pwd))
        layout.addWidget(self.save_check)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        _c = get_colors(False)
        buttons.setStyleSheet(
            f"QPushButton {{ background-color: {_c['primary-500']}; color: {_c['text-on-primary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; padding: 6px 18px; font-weight: 500; }}"
            f"QPushButton:hover {{ background-color: {_c['primary-600']}; }}"
            f"QPushButton:pressed {{ background-color: {_c['primary-700']}; }}"
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_password(self) -> str:
        return self.pwd_edit.text()

    def should_save(self) -> bool:
        return self.save_check.isChecked()


def _save_p12_passphrase(passphrase: str, p12_path: str = ""):
    """Save P12 passphrase securely in OS keyring."""
    try:
        import keyring
        # Use p12 filename as username to support multiple certificates
        username = f"p12_{os.path.basename(p12_path)}" if p12_path else "p12_default"
        keyring.set_password("SignPDF", username, passphrase)
        log.info(f"P12 passphrase saved to OS keyring ({username})")
    except ImportError:
        log.warning("keyring module not available; P12 passphrase not saved")
    except Exception as e:
        log.warning(f"Failed to save P12 passphrase: {e}")


def _load_p12_passphrase(p12_path: str = "") -> Optional[str]:
    """Load P12 passphrase from OS keyring."""
    try:
        import keyring
        username = f"p12_{os.path.basename(p12_path)}" if p12_path else "p12_default"
        pwd = keyring.get_password("SignPDF", username)
        if pwd:
            log.info(f"P12 passphrase loaded from OS keyring ({username})")
        return pwd
    except ImportError:
        log.warning("keyring module not available")
        return None
    except Exception as e:
        log.warning(f"Failed to load P12 passphrase: {e}")
        return None


def _delete_p12_passphrase(p12_path: str = ""):
    """Delete P12 passphrase from OS keyring."""
    try:
        import keyring
        username = f"p12_{os.path.basename(p12_path)}" if p12_path else "p12_default"
        keyring.delete_password("SignPDF", username)
        log.info(f"P12 passphrase deleted from OS keyring ({username})")
    except Exception:
        pass
