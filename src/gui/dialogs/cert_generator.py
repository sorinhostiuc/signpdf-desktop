"""
SignPDF — CertificateGeneratorDialog (extracted from main_window.py).
Dialog for generating self-signed X.509 certificates (.p12).
"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox,
    QLineEdit, QFormLayout, QGroupBox, QSpinBox, QApplication,
)

from ...core.config import AppSettings
from ...core.cert_generator import (
    CertificateInfo, generate_self_signed_p12,
)
from ...core.i18n import tr
from ..design_tokens import get_colors, RADIUS
from ..styled_dialogs import (
    styled_question as _styled_question,
    styled_warning as _styled_warning,
)


class CertificateGeneratorDialog(QDialog):
    """Dialog for generating self-signed X.509 certificates (.p12)."""

    def __init__(self, parent=None, settings: AppSettings = None):
        super().__init__(parent)
        _dark = (settings.theme == "dark") if settings else (AppSettings.load().theme == "dark")
        _c = get_colors(_dark)
        self._colors = _c  # store for use in _on_generate()
        self.setWindowTitle(tr("cert_gen_title"))
        self.setMinimumWidth(500)
        self.setMinimumHeight(520)
        self._settings = settings
        self._generated_path = ""

        layout = QVBoxLayout(self)

        # Header
        header = QLabel(tr("cert_gen_header"))
        header.setWordWrap(True)
        header.setStyleSheet(f"font-size: 12px; padding: 4px; color: {_c['text-secondary']};")
        layout.addWidget(header)

        # Warning
        warn = QLabel(tr("cert_gen_warning"))
        warn.setWordWrap(True)
        warn.setStyleSheet(
            f"font-size: 11px; padding: 6px; background-color: {_c['warning-50']}; "
            f"border: 1px solid {_c['warning-500']}; border-radius: {RADIUS['sm']}px; color: {_c['warning-700']};"
        )
        layout.addWidget(warn)

        # Form
        form = QFormLayout()
        form.setSpacing(8)

        self.cn_edit = QLineEdit()
        self.cn_edit.setPlaceholderText(tr("profile_name_ph"))
        if settings:
            # Try to extract name from reason
            reason = settings.reason or ""
            # Try common prefixes: "Semnat de " / "Signed by "
            for prefix in ("Semnat de ", "Signed by "):
                if prefix in reason:
                    self.cn_edit.setText(reason.replace(prefix, ""))
                    break
        form.addRow(tr("cert_gen_cn"), self.cn_edit)

        self.org_edit = QLineEdit()
        self.org_edit.setPlaceholderText(tr("profile_org_ph"))
        self.org_edit.setText("")
        form.addRow(tr("cert_gen_org"), self.org_edit)

        self.ou_edit = QLineEdit()
        self.ou_edit.setPlaceholderText(tr("cert_gen_ou_ph"))
        form.addRow(tr("cert_gen_ou"), self.ou_edit)

        self.locality_edit = QLineEdit("")
        form.addRow(tr("cert_gen_locality"), self.locality_edit)

        self.state_edit = QLineEdit("")
        form.addRow(tr("cert_gen_state"), self.state_edit)

        self.country_edit = QLineEdit("RO")
        self.country_edit.setMaxLength(2)
        self.country_edit.setFixedWidth(60)
        form.addRow(tr("cert_gen_country"), self.country_edit)

        self.email_edit = QLineEdit()
        self.email_edit.setPlaceholderText(tr("cert_gen_email_ph"))
        form.addRow(tr("cert_gen_email"), self.email_edit)

        # Validity
        self.validity_spin = QSpinBox()
        self.validity_spin.setRange(1, 10)
        self.validity_spin.setValue(3)
        self.validity_spin.setSuffix(tr("suffix_years"))
        form.addRow(tr("cert_gen_validity"), self.validity_spin)

        # Key size
        self.key_combo = QComboBox()
        self.key_combo.addItem("2048 biti (standard)", 2048)
        self.key_combo.addItem("4096 biti (mai sigur, mai lent)", 4096)
        form.addRow(tr("cert_gen_key"), self.key_combo)

        layout.addLayout(form)

        # Password section
        pwd_group = QGroupBox(tr("cert_gen_pwd_group"))
        pwd_layout = QFormLayout(pwd_group)
        self.pwd_edit = QLineEdit()
        self.pwd_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.pwd_edit.setPlaceholderText(tr("cert_gen_pwd_min"))
        pwd_layout.addRow(tr("cert_gen_pwd"), self.pwd_edit)
        self.pwd_confirm = QLineEdit()
        self.pwd_confirm.setEchoMode(QLineEdit.EchoMode.Password)
        self.pwd_confirm.setPlaceholderText(tr("cert_gen_pwd_confirm_ph"))
        pwd_layout.addRow(tr("cert_gen_pwd_confirm"), self.pwd_confirm)
        layout.addWidget(pwd_group)

        # Buttons
        btn_layout = QHBoxLayout()

        self.btn_generate = QPushButton(tr("cert_gen_btn"))
        self.btn_generate.setStyleSheet(
            f"QPushButton {{ background-color: {_c['primary-500']}; color: {_c['text-on-primary']}; "
            f"font-size: 13px; font-weight: 500; padding: 8px 16px; border-radius: {RADIUS['sm']}px; }}"
            f"QPushButton:hover {{ background-color: {_c['primary-600']}; }}"
        )
        self.btn_generate.clicked.connect(self._on_generate)
        btn_layout.addWidget(self.btn_generate)

        self.btn_close = QPushButton(tr("btn_close"))
        self.btn_close.setStyleSheet(
            f"QPushButton {{ background-color: {_c['primary-500']}; color: {_c['text-on-primary']}; "
            f"padding: 8px 16px; border-radius: {RADIUS['sm']}px; font-weight: 500; }}"
            f"QPushButton:hover {{ background-color: {_c['primary-600']}; }}"
        )
        self.btn_close.clicked.connect(self.reject)
        btn_layout.addWidget(self.btn_close)

        layout.addLayout(btn_layout)

        # Result label
        self.result_label = QLabel("")
        self.result_label.setWordWrap(True)
        self.result_label.setStyleSheet("font-size: 11px; padding: 4px;")
        layout.addWidget(self.result_label)

    def _on_generate(self):
        """Validate and generate certificate."""
        cn = self.cn_edit.text().strip()
        pwd = self.pwd_edit.text()
        pwd_confirm = self.pwd_confirm.text()

        if not cn:
            _styled_warning(self, tr("cert_gen_missing_cn_title"), tr("cert_gen_missing_cn_msg"))
            self.cn_edit.setFocus()
            return

        if len(pwd) < 4:
            _styled_warning(self, tr("cert_gen_pwd_short_title"), tr("cert_gen_pwd_short_msg"))
            self.pwd_edit.setFocus()
            return

        if pwd != pwd_confirm:
            _styled_warning(self, tr("cert_gen_pwd_mismatch_title"), tr("cert_gen_pwd_mismatch_msg"))
            self.pwd_confirm.setFocus()
            return

        # Build info
        info = CertificateInfo(
            common_name=cn,
            organization=self.org_edit.text().strip(),
            organizational_unit=self.ou_edit.text().strip(),
            locality=self.locality_edit.text().strip(),
            state=self.state_edit.text().strip(),
            country=self.country_edit.text().strip() or "RO",
            email=self.email_edit.text().strip(),
            validity_years=self.validity_spin.value(),
            key_size=self.key_combo.currentData(),
        )

        # Disable button during generation
        self.btn_generate.setEnabled(False)
        self.btn_generate.setText(tr("cert_gen_generating"))
        self.result_label.setText(tr("cert_gen_in_progress"))
        _c = self._colors
        self.result_label.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['primary-500']};")
        QApplication.processEvents()

        # Generate
        result = generate_self_signed_p12(info, pwd)

        self.btn_generate.setEnabled(True)
        self.btn_generate.setText(tr("cert_gen_btn"))

        if result.success:
            self._generated_path = result.p12_path
            self.result_label.setText(
                tr("cert_gen_result_success",
                   path=result.p12_path, cn=result.cn,
                   org=result.organization,
                   valid_from=result.valid_from,
                   valid_until=result.valid_until,
                   fingerprint=result.fingerprint_sha256[:30])
            )
            self.result_label.setStyleSheet(
                f"font-size: 11px; padding: 6px; background-color: {_c['success-50']}; "
                f"border: 1px solid {_c['success-500']}; border-radius: {RADIUS['sm']}px; color: {_c['success-700']};"
            )

            # Ask if user wants to use it immediately
            if _styled_question(self, tr("cert_gen_dialog_title"), tr("cert_gen_dialog_msg", path=result.p12_path)):
                self.accept()  # Close with Accepted, parent will read _generated_path
        else:
            self.result_label.setText(f"Eroare: {result.error}")
            self.result_label.setStyleSheet(
                f"font-size: 11px; padding: 6px; background-color: {_c['error-50']}; "
                f"border: 1px solid {_c['error-500']}; border-radius: {RADIUS['sm']}px; color: {_c['error-700']};"
            )

    def generated_path(self) -> str:
        """Return the path of the generated certificate (empty if none)."""
        return self._generated_path
