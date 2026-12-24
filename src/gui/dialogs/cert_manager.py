"""
SignPDF — CertificateManagerDialog (extracted from main_window.py).
Dialog for viewing and managing generated certificates.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QListWidget,
    QFileDialog,
)

from ...core.config import AppSettings
from ...core.cert_generator import (
    list_generated_certificates, delete_certificate, import_p12_certificate,
)
from ...core.cert_status import inspect_p12_certificate
from ...core.i18n import tr
from ..design_tokens import get_colors, RADIUS
from ..styled_dialogs import styled_question as _styled_question
from ..styled_dialogs import styled_warning as _styled_warning


class CertificateManagerDialog(QDialog):
    """Dialog for viewing and managing generated certificates."""

    def __init__(self, parent=None, current_p12: str = ""):
        super().__init__(parent)
        _dark = AppSettings.load().theme == "dark"
        _c = get_colors(_dark)
        self.setWindowTitle(tr("cert_list_title"))
        self.setMinimumWidth(550)
        self.setMinimumHeight(400)
        self._selected_path = ""
        self._current_p12 = current_p12

        layout = QVBoxLayout(self)

        # Certificate list
        self.cert_list = QListWidget()
        self.cert_list.setAlternatingRowColors(True)
        self.cert_list.currentRowChanged.connect(self._on_selection_changed)
        layout.addWidget(self.cert_list)

        # Details label
        self.detail_label = QLabel(tr("cert_list_select"))
        self.detail_label.setWordWrap(True)
        self.detail_label.setStyleSheet(
            f"font-size: 11px; padding: 6px; background-color: {_c['surface-secondary']}; "
            f"border: 1px solid {_c['primary-100']}; border-radius: {RADIUS['sm']}px;"
        )
        self.detail_label.setMinimumHeight(80)
        layout.addWidget(self.detail_label)

        # Buttons
        btn_layout = QHBoxLayout()

        self.btn_import = QPushButton(tr("cert_list_import"))
        self.btn_import.setStyleSheet(
            f"QPushButton {{ background-color: {_c['primary-500']}; color: {_c['text-on-primary']}; "
            f"font-weight: 500; padding: 6px 12px; border-radius: {RADIUS['sm']}px; }}"
            f"QPushButton:hover {{ background-color: {_c['primary-600']}; }}"
        )
        self.btn_import.clicked.connect(self._on_import)
        btn_layout.addWidget(self.btn_import)

        self.btn_use = QPushButton(tr("cert_list_use"))
        self.btn_use.setStyleSheet(
            f"QPushButton {{ background-color: {_c['success-500']}; color: {_c['text-on-primary']}; "
            f"font-weight: 500; padding: 6px 12px; border-radius: {RADIUS['sm']}px; }}"
            f"QPushButton:hover {{ background-color: {_c['success-600']}; }}"
            f"QPushButton:disabled {{ background-color: {_c['text-tertiary']}; }}"
        )
        self.btn_use.setEnabled(False)
        self.btn_use.clicked.connect(self._on_use)
        btn_layout.addWidget(self.btn_use)

        self.btn_delete = QPushButton(tr("cert_list_delete"))
        self.btn_delete.setStyleSheet(
            f"QPushButton {{ background-color: {_c['error-500']}; color: {_c['text-on-primary']}; "
            f"font-weight: 500; padding: 6px 12px; border-radius: {RADIUS['sm']}px; }}"
            f"QPushButton:hover {{ background-color: {_c['error-600']}; }}"
            f"QPushButton:disabled {{ background-color: {_c['text-tertiary']}; }}"
        )
        self.btn_delete.setEnabled(False)
        self.btn_delete.clicked.connect(self._on_delete)
        btn_layout.addWidget(self.btn_delete)

        btn_layout.addStretch()

        self.btn_close = QPushButton(tr("btn_close"))
        self.btn_close.setStyleSheet(
            f"QPushButton {{ background-color: {_c['primary-500']}; color: {_c['text-on-primary']}; "
            f"padding: 6px 12px; border-radius: {RADIUS['sm']}px; font-weight: 500; }}"
            f"QPushButton:hover {{ background-color: {_c['primary-600']}; }}"
        )
        self.btn_close.clicked.connect(self.reject)
        btn_layout.addWidget(self.btn_close)

        layout.addLayout(btn_layout)

        # Load certificates
        self._load_certificates()

    def _load_certificates(self):
        self.cert_list.clear()
        self._certs = list_generated_certificates()

        if not self._certs:
            self.cert_list.addItem(tr("cert_list_empty"))
            return

        for cert in self._certs:
            label = cert.cn or Path(cert.p12_path).stem
            if getattr(cert, "locked", False):
                label += f"  🔒 ({tr('cert_locked_tag')})"
            elif cert.valid_until:
                label += f"  ({tr('cert_valid_until')} {cert.valid_until})"
            if self._same_path(cert.p12_path, self._current_p12):
                label += f"  [{tr('profile_active_tag')}]"
            self.cert_list.addItem(label)

    def _on_selection_changed(self, row: int):
        if row < 0 or row >= len(self._certs):
            self.btn_use.setEnabled(False)
            self.btn_delete.setEnabled(False)
            self.detail_label.setText(tr("cert_list_select"))
            return

        cert = self._certs[row]
        self.btn_use.setEnabled(True)
        self.btn_delete.setEnabled(True)
        status = inspect_p12_certificate(cert.p12_path)

        details = (
            f"{tr('cert_detail_file')}: {cert.p12_path}\n"
            f"{tr('cert_detail_cn')}: {cert.cn}\n"
            f"{tr('cert_detail_issuer')}: {status.issuer_display}\n"
            f"{tr('cert_detail_org')}: {cert.organization or '-'}\n"
            f"{tr('cert_detail_valid')}: {cert.valid_from or '?'} - {cert.valid_until or '?'}\n"
            f"{tr('cert_detail_serial')}: {cert.serial_hex or '-'}\n"
            f"{tr('cert_detail_status')}: {status.classification_label()}"
        )
        fingerprint = status.fingerprint_sha256 or cert.fingerprint_sha256
        if fingerprint:
            details += f"\n{tr('cert_detail_fingerprint')}: {fingerprint[:50]}..."
        if status.warning:
            details += f"\n{tr('warning')}: {status.warning}"

        self.detail_label.setText(details)

    def _on_import(self):
        start_dir = str(Path.home())
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr("cert_list_import_title"),
            start_dir,
            tr("filter_certificates"),
        )
        if not path:
            return
        try:
            imported = import_p12_certificate(path)
        except Exception as exc:
            _styled_warning(self, tr("cert_list_import"), tr("cert_list_import_error", error=str(exc)))
            return
        self._current_p12 = imported
        self._selected_path = imported
        self._load_certificates()
        for row, cert in enumerate(self._certs):
            if self._same_path(cert.p12_path, imported):
                self.cert_list.setCurrentRow(row)
                break

    def _on_use(self):
        row = self.cert_list.currentRow()
        if row < 0 or row >= len(self._certs):
            return
        self._selected_path = self._certs[row].p12_path
        self.accept()

    def _on_delete(self):
        row = self.cert_list.currentRow()
        if row < 0 or row >= len(self._certs):
            return

        cert = self._certs[row]
        if _styled_question(self, "Confirmare stergere", f"Sigur doriti sa stergeti certificatul?\n\n{cert.cn}\n{cert.p12_path}"):
            delete_certificate(cert.p12_path)
            self._load_certificates()

    def selected_path(self) -> str:
        return self._selected_path

    @staticmethod
    def _same_path(left: str, right: str) -> bool:
        if not left or not right:
            return False
        try:
            return Path(left).resolve() == Path(right).resolve()
        except Exception:
            return left == right
