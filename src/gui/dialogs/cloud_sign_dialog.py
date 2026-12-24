"""Cloud signing authentication and certificate selection dialog."""
from __future__ import annotations

import logging
from typing import Optional

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel,
    QPushButton, QLineEdit, QComboBox, QListWidget, QListWidgetItem,
    QWidget,
)
from PySide6.QtCore import Qt, Signal

from ...core.cloud_signing.base import CloudSigningAdapter, CloudCertificate
from ...core.cloud_signing.generic_csc_adapter import GenericCSCAdapter, KNOWN_PROVIDERS, CSCProviderConfig
from ...core.i18n import tr
from ..design_tokens import get_colors, RADIUS

log = logging.getLogger(__name__)


class CloudSignDialog(QDialog):
    """Dialog for cloud signing: authenticate, select certificate, provide PIN."""

    certificate_selected = Signal(object, object, str)  # adapter, cert, pin

    def __init__(self, dark: bool = False, parent=None):
        super().__init__(parent)
        self._dark = dark
        self._adapter: Optional[CloudSigningAdapter] = None
        self._selected_cert: Optional[CloudCertificate] = None
        _c = get_colors(dark)

        self.setWindowTitle(tr("cloud_sign_title"))
        self.setMinimumSize(500, 400)
        self.setStyleSheet(f"QDialog {{ background: {_c['surface-primary']}; }}")

        main_lay = QVBoxLayout(self)
        main_lay.setContentsMargins(20, 16, 20, 16)
        main_lay.setSpacing(12)

        # Title
        title = QLabel(tr("cloud_sign_header"))
        title.setStyleSheet(f"color: {_c['text-primary']}; font-size: 16px; font-weight: 600;")
        main_lay.addWidget(title)

        # Service selector
        svc_row = QHBoxLayout()
        svc_row.addWidget(QLabel(tr("cloud_sign_service")))
        self._svc_combo = QComboBox()
        for key, cfg in KNOWN_PROVIDERS.items():
            if key == "custom":
                continue  # Add custom at the end
            self._svc_combo.addItem(cfg.name, key)
        self._svc_combo.addItem("\u2500\u2500 Custom CSC Provider \u2500\u2500", "custom")
        self._svc_combo.currentIndexChanged.connect(self._on_service_changed)
        svc_row.addWidget(self._svc_combo, 1)
        main_lay.addLayout(svc_row)

        # Custom URL (shown only when "Custom CSC Provider" selected)
        self._custom_url_row = QWidget()
        curl_lay = QHBoxLayout(self._custom_url_row)
        curl_lay.setContentsMargins(0, 0, 0, 0)
        curl_lay.addWidget(QLabel("URL:"))
        self._custom_url_edit = QLineEdit()
        self._custom_url_edit.setPlaceholderText("https://provider.example.com/csc/v2")
        curl_lay.addWidget(self._custom_url_edit, 1)
        self._custom_url_row.setVisible(False)
        main_lay.addWidget(self._custom_url_row)

        # Login form
        form = QFormLayout()
        form.setSpacing(8)
        self._user_edit = QLineEdit()
        self._user_edit.setPlaceholderText(tr("cloud_sign_username_hint"))
        form.addRow(tr("cloud_sign_username"), self._user_edit)

        self._pass_edit = QLineEdit()
        self._pass_edit.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow(tr("cloud_sign_password"), self._pass_edit)

        self._otp_edit = QLineEdit()
        self._otp_edit.setPlaceholderText(tr("cloud_sign_otp_hint"))
        form.addRow(tr("cloud_sign_otp"), self._otp_edit)
        main_lay.addLayout(form)

        # Login button
        self._btn_login = QPushButton(tr("cloud_sign_login"))
        self._btn_login.setStyleSheet(
            f"QPushButton {{ background: {_c['primary-500']}; color: {_c['text-on-primary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; padding: 8px 20px; "
            f"font-size: 13px; font-weight: 600; }}"
            f"QPushButton:hover {{ background: {_c['primary-600']}; }}"
        )
        self._btn_login.clicked.connect(self._do_login)
        main_lay.addWidget(self._btn_login)

        # Status
        self._status = QLabel("")
        self._status.setStyleSheet(f"color: {_c['text-tertiary']}; font-size: 12px;")
        self._status.setWordWrap(True)
        main_lay.addWidget(self._status)

        # Certificate list (hidden until login)
        self._cert_label = QLabel(tr("cloud_sign_select_cert"))
        self._cert_label.setStyleSheet(f"color: {_c['text-primary']}; font-size: 13px; font-weight: 600;")
        self._cert_label.setVisible(False)
        main_lay.addWidget(self._cert_label)

        self._cert_list = QListWidget()
        self._cert_list.setStyleSheet(
            f"QListWidget {{ background: {_c['surface-secondary']}; color: {_c['text-primary']}; "
            f"border: 1px solid {_c['border-default']}; border-radius: {RADIUS['sm']}px; "
            f"font-size: 12px; }}"
            f"QListWidget::item:selected {{ background: {_c['primary-500']}; "
            f"color: {_c['text-on-primary']}; }}"
        )
        self._cert_list.setVisible(False)
        main_lay.addWidget(self._cert_list, 1)

        # PIN for signing
        self._pin_row = QWidget()
        pin_lay = QHBoxLayout(self._pin_row)
        pin_lay.setContentsMargins(0, 0, 0, 0)
        pin_lay.addWidget(QLabel(tr("cloud_sign_pin")))
        self._pin_edit = QLineEdit()
        self._pin_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._pin_edit.setPlaceholderText(tr("cloud_sign_pin_hint"))
        pin_lay.addWidget(self._pin_edit, 1)
        self._pin_row.setVisible(False)
        main_lay.addWidget(self._pin_row)

        # Bottom buttons
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self._btn_use = QPushButton(tr("cloud_sign_use_cert"))
        self._btn_use.setStyleSheet(
            f"QPushButton {{ background: {_c['success-500']}; color: {_c['text-on-primary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; padding: 8px 20px; "
            f"font-size: 13px; font-weight: 600; }}"
            f"QPushButton:hover {{ background: {_c['success-600']}; }}"
        )
        self._btn_use.setVisible(False)
        self._btn_use.clicked.connect(self._use_certificate)
        btn_row.addWidget(self._btn_use)

        btn_cancel = QPushButton(tr("btn_cancel"))
        btn_cancel.setStyleSheet(
            f"QPushButton {{ background: {_c['surface-tertiary']}; color: {_c['text-primary']}; "
            f"border: 1px solid {_c['border-default']}; border-radius: {RADIUS['sm']}px; "
            f"padding: 8px 20px; font-size: 13px; }}"
            f"QPushButton:hover {{ background: {_c['surface-hover']}; }}"
        )
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)
        main_lay.addLayout(btn_row)

        self._certs = []

    def _on_service_changed(self, index):
        key = self._svc_combo.currentData()
        self._custom_url_row.setVisible(key == "custom")

    def _do_login(self):
        svc_key = self._svc_combo.currentData()

        if svc_key == "custom":
            url = self._custom_url_edit.text().strip()
            if not url:
                self._status.setText(tr("cloud_sign_enter_url"))
                return
            provider = CSCProviderConfig(name="Custom", base_url=url)
        else:
            provider = KNOWN_PROVIDERS.get(svc_key)
            if not provider:
                self._status.setText(tr("cloud_sign_unknown_service"))
                return

        self._adapter = GenericCSCAdapter(provider)
        self._status.setText(tr("cloud_sign_connecting"))
        self._btn_login.setEnabled(False)

        # Try auth
        try:
            ok = self._adapter.authenticate(
                self._user_edit.text(),
                self._pass_edit.text(),
                self._otp_edit.text(),
            )
        except Exception as e:
            self._status.setText(f"{tr('cloud_sign_error')}: {e}")
            self._btn_login.setEnabled(True)
            return

        if not ok:
            self._status.setText(tr("cloud_sign_auth_failed"))
            self._btn_login.setEnabled(True)
            return

        self._status.setText(tr("cloud_sign_auth_ok"))

        # Fetch certificates
        try:
            self._certs = self._adapter.list_certificates()
        except Exception as e:
            self._status.setText(f"{tr('cloud_sign_error')}: {e}")
            self._btn_login.setEnabled(True)
            return

        if not self._certs:
            self._status.setText(tr("cloud_sign_no_certs"))
            self._btn_login.setEnabled(True)
            return

        # Show certificate list
        self._cert_list.clear()
        for cert in self._certs:
            item = QListWidgetItem(f"{cert.name}\n  {cert.issuer} | {cert.valid_from} - {cert.valid_to}")
            item.setData(Qt.ItemDataRole.UserRole, cert.credential_id)
            self._cert_list.addItem(item)

        self._cert_label.setVisible(True)
        self._cert_list.setVisible(True)
        self._pin_row.setVisible(True)
        self._btn_use.setVisible(True)

    def _use_certificate(self):
        sel = self._cert_list.currentItem()
        if not sel:
            self._status.setText(tr("cloud_sign_select_cert_first"))
            return
        cred_id = sel.data(Qt.ItemDataRole.UserRole)
        cert = next((c for c in self._certs if c.credential_id == cred_id), None)
        if cert and self._adapter:
            self._selected_cert = cert
            self.certificate_selected.emit(self._adapter, cert, self._pin_edit.text())
            self.accept()

    def get_result(self):
        """Return (adapter, certificate, pin) or (None, None, '') if cancelled."""
        if self._adapter and self._selected_cert:
            return self._adapter, self._selected_cert, self._pin_edit.text()
        return None, None, ""
