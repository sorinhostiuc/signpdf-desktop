"""
SignPDF — SignatureVerifyDialog (extracted from main_window.py).
Dialog that shows existing digital signatures in a PDF.
"""
from __future__ import annotations

from html import escape
import os
from pathlib import Path
from typing import List, Optional

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QTextEdit, QFileDialog, QApplication,
)
from PySide6.QtCore import Qt

from ...core.config import AppSettings
from ...core.sig_verifier import verify_pdf_signatures
from ...core.i18n import tr
from ..design_tokens import get_colors, RADIUS


def _format_cert_name(common_name: str = "", org: str = "") -> str:
    """Format a certificate subject without dangling empty parentheses."""
    common_name = (common_name or "").strip()
    org = (org or "").strip()
    if common_name and org and common_name != org:
        return f"{escape(common_name)} ({escape(org)})"
    if common_name:
        return escape(common_name)
    if org:
        return escape(org)
    return "?"


def _chain_icon(entry: dict) -> str:
    role = entry.get("role")
    if role == "signer":
        return "&#x1F464;"
    if entry.get("is_self_signed") or role == "root":
        return "&#x1F3E2;"
    return "&#x1F517;"


class SignatureVerifyDialog(QDialog):
    """Dialog that shows existing digital signatures in a PDF."""

    def __init__(self, parent=None, pdf_path: str = "", trust_store_paths: Optional[List[str]] = None):
        super().__init__(parent)
        _dark = AppSettings.load().theme == "dark"
        _c = get_colors(_dark)
        self._colors = _c  # store for use in _verify()
        self.setWindowTitle(tr("verify_title"))
        self.setMinimumWidth(600)
        self.setMinimumHeight(500)
        self._pdf_path = pdf_path
        self._trust_store_paths = trust_store_paths or []

        layout = QVBoxLayout(self)

        # File selector row
        file_row = QHBoxLayout()
        self.file_edit = QLineEdit(pdf_path)
        self.file_edit.setReadOnly(True)
        self.file_edit.setPlaceholderText(tr("verify_select_pdf"))
        file_row.addWidget(self.file_edit, 1)
        _blue = (
            f"QPushButton {{ background-color: {_c['primary-500']}; color: {_c['text-on-primary']}; "
            f"font-weight: 500; padding: 6px 12px; border-radius: {RADIUS['sm']}px; }}"
            f"QPushButton:hover {{ background-color: {_c['primary-600']}; }}"
            f"QPushButton:pressed {{ background-color: {_c['primary-700']}; }}"
        )
        _green = (
            f"QPushButton {{ background-color: {_c['success-500']}; color: {_c['text-on-primary']}; "
            f"font-weight: 500; padding: 6px 12px; border-radius: {RADIUS['sm']}px; }}"
            f"QPushButton:hover {{ background-color: {_c['success-600']}; }}"
            f"QPushButton:pressed {{ background-color: {_c['success-700']}; }}"
        )
        btn_browse = QPushButton(tr("btn_select_pdf"))
        btn_browse.setStyleSheet(_blue)
        btn_browse.clicked.connect(self._browse_pdf)
        file_row.addWidget(btn_browse)
        btn_verify = QPushButton(tr("btn_verify"))
        btn_verify.setStyleSheet(_green)
        btn_verify.clicked.connect(self._verify)
        file_row.addWidget(btn_verify)
        layout.addLayout(file_row)

        # Results area
        self.results_text = QTextEdit()
        self.results_text.setReadOnly(True)
        self.results_text.setStyleSheet("font-family: monospace; font-size: 12px;")
        layout.addWidget(self.results_text)

        # Close button
        btn_close = QPushButton(tr("btn_close"))
        btn_close.setStyleSheet(_blue)
        btn_close.clicked.connect(self.reject)
        layout.addWidget(btn_close, alignment=Qt.AlignmentFlag.AlignRight)

        # Auto-verify if path provided
        if pdf_path and os.path.isfile(pdf_path):
            self._verify()

    def _browse_pdf(self):
        path, _ = QFileDialog.getOpenFileName(
            self, tr("verify_select_pdf"), str(Path.home()),
            "PDF (*.pdf);;All files (*)",
        )
        if path:
            self.file_edit.setText(path)
            self._pdf_path = path
            self._verify()

    def _verify(self):
        pdf_path = self.file_edit.text().strip()
        if not pdf_path or not os.path.isfile(pdf_path):
            self.results_text.setPlainText(tr("verify_select_pdf"))
            return

        self.results_text.setPlainText(tr("verify_checking"))
        QApplication.processEvents()

        _c = self._colors

        result = verify_pdf_signatures(pdf_path, trust_store_paths=self._trust_store_paths)

        if result.error:
            self.results_text.setHtml(
                f"<h3 style='color:{_c['error-500']};'>{tr('verify_error')}</h3><p>{escape(result.error)}</p>"
            )
            return

        if result.total_signatures == 0:
            self.results_text.setHtml(
                f"<h3>{tr('verify_no_sigs')}</h3>"
                f"<p style='color:{_c['text-secondary']};'>{escape(Path(pdf_path).name)}</p>"
            )
            return

        # Build HTML report
        html = (
            f"<h3>{result.total_signatures} {tr('verify_found')}</h3>"
            f"<p style='color:{_c['text-secondary']};'>{escape(Path(pdf_path).name)}</p><hr>"
        )

        for i, sig in enumerate(result.signatures, 1):
            if sig.error:
                html += f"<h4 style='color:{_c['warning-500']};'>{tr('verify_sig_label')} #{i}: {escape(sig.error)}</h4>"
                continue

            # Status color — the green "VALID" badge must imply TRUST, not just
            # intact bytes. A signature that is cryptographically valid but whose
            # certificate chain is not trusted (untrusted issuer or self-signed)
            # is shown in amber as "valid, but untrusted" so it is not mistaken
            # for a fully trusted signature.
            if sig.revoked:
                status_color = _c['error-500']
                icon = "&#x274C;"
                status_text = tr("verify_revoked")
            elif sig.integrity_ok and sig.signature_valid and sig.changed_after_signing:
                status_color = _c['error-500']
                icon = "&#x274C;"
                status_text = tr("verify_changed_after")
            elif sig.is_document_timestamp and sig.integrity_ok and sig.signature_valid:
                status_color = _c['success-500'] if sig.trusted else _c['warning-500']
                icon = "&#x1F552;"
                status_text = tr("verify_doc_timestamp")
            elif sig.integrity_ok and sig.signature_valid and sig.trusted:
                status_color = _c['success-500']
                icon = "&#x2705;"
                status_text = tr("verify_valid")
            elif sig.integrity_ok and sig.signature_valid:
                status_color = _c['warning-500']
                icon = "&#x26A0;&#xFE0F;"
                status_text = tr("verify_valid_untrusted")
            elif sig.integrity_ok is False or sig.signature_valid is False:
                status_color = _c['error-500']
                icon = "&#x274C;"
                status_text = tr("verify_invalid")
            else:
                status_color = _c['warning-500']
                icon = "&#x2753;"
                status_text = tr("verify_unknown")

            html += f"<h4>{icon} {tr('verify_sig_label')} #{i}: <span style='color:{status_color};'>{status_text}</span></h4>"
            html += "<table style='margin-left:16px; font-size:12px;'>"

            rows = [
                (tr("verify_sig_name"), escape(sig.field_name)),
                (tr("verify_signer"), escape(sig.signer_name)),
                (tr("verify_date"), escape(sig.signing_date) or "-"),
                (tr("verify_reason"), escape(sig.reason) or "-"),
                (tr("verify_location"), escape(sig.location) or "-"),
            ]

            # Integrity
            if sig.integrity_ok is True and sig.changed_after_signing:
                rows.append((tr("verify_integrity"), f"<span style='color:{_c['error-500']};'><b>{tr('verify_changed_after_detail')}</b></span>"))
            elif sig.integrity_ok is True:
                rows.append((tr("verify_integrity"), f"<span style='color:{_c['success-500']};'>{tr('verify_intact')}</span>"))
            elif sig.integrity_ok is False:
                rows.append((tr("verify_integrity"), f"<span style='color:{_c['error-500']};'><b>{tr('verify_modified')}</b></span>"))

            # Certificate details
            cert = sig.cert
            if cert.subject_cn:
                rows.append((tr("verify_signer"), _format_cert_name(cert.subject_cn, cert.subject_org)))
            if cert.issuer_cn:
                rows.append((tr("verify_issuer"), _format_cert_name(cert.issuer_cn, cert.issuer_org)))
            if cert.is_self_signed:
                rows.append((tr("verify_cert_type"), f"<span style='color:{_c['warning-500']};'>{tr('verify_self_signed')}</span>"))
            elif sig.trusted:
                rows.append((tr("verify_cert_type"), f"<span style='color:{_c['success-500']};'>{tr('verify_chain_valid')}</span>"))
            else:
                rows.append((tr("verify_cert_type"), f"<span style='color:{_c['text-tertiary']};'>{tr('verify_chain_invalid')}</span>"))
            if cert.valid_from:
                rows.append((tr("verify_valid_from"), cert.valid_from))
            if cert.valid_until:
                rows.append((tr("verify_valid_until"), cert.valid_until))
            if sig.expired:
                _exp = tr("verify_expired_valid_then") if sig.valid_at_signing else tr("verify_expired")
                _exp_color = _c['text-secondary'] if sig.valid_at_signing else _c['warning-500']
                rows.append(("", f"<span style='color:{_exp_color};'>{_exp}</span>"))
            if sig.revoked:
                _rev = f"<span style='color:{_c['error-500']};'><b>{tr('verify_revoked')}</b></span>"
            elif sig.revocation_checked:
                _rev = tr("verify_revocation_ok")
            else:
                _rev = f"<span style='color:{_c['text-tertiary']};'>{tr('verify_revocation_unknown')}</span>"
            if not cert.is_self_signed and not sig.is_document_timestamp:
                rows.append((tr("verify_revocation"), _rev))
            if cert.serial_hex:
                rows.append((tr("verify_serial"), escape(cert.serial_hex)))

            # Certificate chain info
            if sig.root_ca:
                rows.append(("Root CA", f"<b>{escape(sig.root_ca)}</b>"))
            if sig.chain_depth > 0:
                chain_lines = []
                for cc in sig.chain_certs:
                    chain_lines.append(
                        f"{_chain_icon(cc)} {_format_cert_name(cc.get('cn', ''), cc.get('org', ''))}"
                    )
                rows.append((
                    tr("verify_chain_depth").replace("{n}", str(sig.chain_depth)),
                    "<br>".join(chain_lines),
                ))

            # Timestamp info
            if sig.has_timestamp and not sig.timestamp_trusted:
                rows.append(("Timestamp", f"<span style='color:{_c['warning-500']};'>{tr('verify_timestamp_unverified', date=sig.timestamp_date or '?')}</span>"))
            elif sig.has_timestamp:
                ts_text = f"<span style='color:{_c['success-500']};'>&#x2705; {tr('verify_timestamp_ok').replace('{tsa}', sig.timestamp_date or '?')}</span>"
                rows.append(("Timestamp", ts_text))
            else:
                rows.append(("Timestamp", f"<span style='color:{_c['text-tertiary']};'>{tr('verify_no_timestamp')}</span>"))

            for label, value in rows:
                html += f"<tr><td style='padding:2px 8px;'><b>{label}</b></td><td>{value}</td></tr>"

            html += "</table><br>"

        self.results_text.setHtml(html)
