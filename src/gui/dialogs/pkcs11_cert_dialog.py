"""Dialog for selecting a certificate exposed by a PKCS#11 token."""
from __future__ import annotations

from typing import List, Optional

from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QLabel, QListWidget, QVBoxLayout,
)

from ...core.config import AppSettings
from ...core.i18n import tr
from ...core.pkcs11_manager import PKCS11CertificateInfo
from ..design_tokens import RADIUS, get_colors


class PKCS11CertificateSelectDialog(QDialog):
    def __init__(self, certificates: List[PKCS11CertificateInfo], parent=None):
        super().__init__(parent)
        self._certificates = certificates
        self._selected: Optional[PKCS11CertificateInfo] = None
        _dark = AppSettings.load().theme == "dark"
        _c = get_colors(_dark)

        self.setWindowTitle(tr("pkcs11_cert_select_title"))
        self.setMinimumWidth(680)
        self.setMinimumHeight(420)

        layout = QVBoxLayout(self)
        hint = QLabel(tr("pkcs11_cert_select_hint"))
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.cert_list = QListWidget()
        self.cert_list.currentRowChanged.connect(self._on_selection_changed)
        for cert in certificates:
            label = cert.display_name
            if cert.issuer_display != "-":
                label += f"  |  {cert.issuer_display}"
            if cert.valid_until:
                label += f"  |  {tr('cert_valid_until')} {cert.valid_until}"
            self.cert_list.addItem(label)
        layout.addWidget(self.cert_list, 1)

        self.detail_label = QLabel(tr("cert_list_select"))
        self.detail_label.setWordWrap(True)
        self.detail_label.setTextInteractionFlags(self.detail_label.textInteractionFlags())
        self.detail_label.setStyleSheet(
            f"font-size: 11px; padding: 7px; background-color: {_c['surface-secondary']}; "
            f"border: 1px solid {_c['primary-100']}; border-radius: {RADIUS['sm']}px;"
        )
        layout.addWidget(self.detail_label)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self._ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._ok_btn.setText(tr("pkcs11_cert_use"))
        self._ok_btn.setEnabled(False)
        buttons.accepted.connect(self._accept_selected)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        if certificates:
            self.cert_list.setCurrentRow(0)

    def _on_selection_changed(self, row: int):
        if row < 0 or row >= len(self._certificates):
            self._ok_btn.setEnabled(False)
            self.detail_label.setText(tr("cert_list_select"))
            return
        cert = self._certificates[row]
        self._ok_btn.setEnabled(True)
        details = [
            f"{tr('pkcs11_cert_token')}: {cert.token_label or '-'}",
            f"{tr('cert_detail_cn')}: {cert.display_name}",
            f"{tr('cert_detail_issuer')}: {cert.issuer_display}",
            f"{tr('cert_detail_valid')}: {cert.valid_from or '?'} - {cert.valid_until or '?'}",
            f"{tr('cert_detail_serial')}: {cert.serial_hex or '-'}",
            f"{tr('pkcs11_cert_label')}: {cert.label or '-'}",
            f"{tr('pkcs11_cert_id')}: {cert.cert_id_hex or '-'}",
        ]
        if cert.fingerprint_sha256:
            details.append(f"{tr('cert_detail_fingerprint')}: {cert.fingerprint_sha256[:50]}...")
        self.detail_label.setText("\n".join(details))

    def _accept_selected(self):
        row = self.cert_list.currentRow()
        if 0 <= row < len(self._certificates):
            self._selected = self._certificates[row]
            self.accept()

    def selected_certificate(self) -> Optional[PKCS11CertificateInfo]:
        return self._selected
