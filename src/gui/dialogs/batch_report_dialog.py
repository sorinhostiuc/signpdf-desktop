"""Batch signing report dialog."""
from __future__ import annotations

import csv
import os
from datetime import datetime
from typing import List

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView, QFileDialog,
)
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices

from ...core.signer import SigningResult
from ...core.i18n import tr
from ..design_tokens import get_colors, RADIUS


from ..styled_dialogs import styled_warning


class BatchReportDialog(QDialog):
    """Show batch signing results with verification details."""

    def __init__(self, results: List[SigningResult], dark: bool = False, parent=None):
        super().__init__(parent)
        self._results = results
        self._dark = dark
        _c = get_colors(dark)

        self.setWindowTitle(tr("batch_report_dialog_title"))
        self.setMinimumSize(700, 450)
        self.setStyleSheet(f"QDialog {{ background: {_c['surface-primary']}; }}")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(12)

        # Summary
        success = sum(1 for r in results if r.success)
        failed = sum(1 for r in results if not r.success and not r.name_skipped)
        skipped = sum(1 for r in results if r.name_skipped)
        verified_ok = sum(1 for r in results if r.verify_ok is True)

        summary = QLabel(
            f"<b>{tr('batch_report_dialog_summary', total=len(results), ok=success, fail=failed, skip=skipped, verified=verified_ok)}</b>"
        )
        summary.setStyleSheet(f"color: {_c['text-primary']}; font-size: 14px;")
        summary.setWordWrap(True)
        lay.addWidget(summary)

        # Table
        table = QTableWidget(len(results), 6)
        table.setHorizontalHeaderLabels([
            tr("col_filename"), tr("col_status"), tr("col_verify"),
            tr("col_policy"), tr("col_details"), tr("col_output")
        ])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table.setAlternatingRowColors(True)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setStyleSheet(
            f"QTableWidget {{ background: {_c['surface-secondary']}; "
            f"color: {_c['text-primary']}; gridline-color: {_c['border-subtle']}; "
            f"font-size: 12px; }}"
            f"QHeaderView::section {{ background: {_c['surface-tertiary']}; "
            f"color: {_c['text-secondary']}; font-weight: 600; padding: 4px; "
            f"border: none; border-bottom: 1px solid {_c['border-default']}; }}"
        )

        for i, r in enumerate(results):
            table.setItem(i, 0, QTableWidgetItem(r.filename or ""))

            status = "OK" if r.success else ("Skipped" if r.name_skipped else "FAILED")
            item = QTableWidgetItem(status)
            if r.success:
                item.setForeground(Qt.GlobalColor.darkGreen)
            elif not r.name_skipped:
                item.setForeground(Qt.GlobalColor.red)
            table.setItem(i, 1, item)

            verify_text = ""
            if r.verify_ok is True:
                verify_text = "Valid"
            elif r.verify_ok is False:
                verify_text = "INVALID"
            table.setItem(i, 2, QTableWidgetItem(verify_text))

            table.setItem(i, 3, QTableWidgetItem(self._policy_text(r)))
            table.setItem(i, 4, QTableWidgetItem(
                r.verify_details or r.error or getattr(r, 'skip_reason', None) or ""
            ))
            table.setItem(i, 5, QTableWidgetItem(r.output_path or ""))

        table.setToolTip(tr("batch_report_doubleclick_hint"))
        table.itemDoubleClicked.connect(self._on_row_double_clicked)
        self._table = table
        lay.addWidget(table, 1)

        # Buttons
        btn_row = QHBoxLayout()
        btn_row.addStretch()

        btn_export = QPushButton(tr("batch_report_export_csv"))
        btn_export.setStyleSheet(
            f"QPushButton {{ background: {_c['primary-500']}; color: {_c['text-on-primary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; padding: 6px 16px; "
            f"font-size: 12px; font-weight: 500; }}"
            f"QPushButton:hover {{ background: {_c['primary-600']}; }}"
        )
        btn_export.clicked.connect(self._export_csv)
        btn_row.addWidget(btn_export)

        btn_close = QPushButton(tr("btn_close"))
        btn_close.setStyleSheet(
            f"QPushButton {{ background: {_c['surface-tertiary']}; color: {_c['text-primary']}; "
            f"border: 1px solid {_c['border-default']}; border-radius: {RADIUS['sm']}px; "
            f"padding: 6px 16px; font-size: 12px; }}"
            f"QPushButton:hover {{ background: {_c['surface-hover']}; }}"
        )
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_close)

        lay.addLayout(btn_row)

    def _on_row_double_clicked(self, item):
        """Open the signed PDF for the double-clicked row in the OS default viewer."""
        row = item.row()
        if row < 0 or row >= len(self._results):
            return
        result = self._results[row]
        path = result.output_path or ""
        if not path or not os.path.isfile(path):
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    @staticmethod
    def _policy_text(result: SigningResult) -> str:
        source = result.signer_label or result.signer_source or "-"
        bits = [source]
        profile = getattr(result, "pades_profile", "") or ""
        if profile:
            bits.append(f"profile={profile}")
        if getattr(result, "tsa_required", False):
            bits.append("TSA required")
        if getattr(result, "timestamped", False):
            tsa = getattr(result, "tsa_url_used", "") or "yes"
            bits.append(f"timestamp={tsa}")
        elif getattr(result, "timestamp_count", 0) or getattr(result, "signature_count", 0):
            bits.append(
                f"timestamp={getattr(result, 'timestamp_count', 0)}/"
                f"{getattr(result, 'signature_count', 0)}"
            )
        elif getattr(result, "signer_source", "") != "visual_only":
            bits.append("timestamp=no")
        if getattr(result, "ltv_requested", False):
            bits.append("LTV applied" if getattr(result, "ltv_applied", False) else "LTV requested")
        if getattr(result, "self_signed_cert", None) is True:
            bits.append("self-signed")
        issues = getattr(result, "policy_issues", []) or []
        if issues:
            bits.append(f"issues={'; '.join(issues)}")
        return " | ".join(bits)

    def _export_csv(self):
        """Export results to CSV file."""
        path, _ = QFileDialog.getSaveFileName(
            self, tr("batch_report_export_title"),
            f"signing_report_{datetime.now():%Y%m%d_%H%M%S}.csv",
            "CSV (*.csv)"
        )
        if not path:
            return
        # The signature at the start lets Excel read accented letters.
        try:
            with open(path, 'w', newline='', encoding='utf-8-sig') as f:
                w = csv.writer(f)
                w.writerow(["Filename", "Status", "Verified", "Policy", "Details", "Output Path"])
                for r in self._results:
                    status = "OK" if r.success else ("Skipped" if r.name_skipped else "FAILED")
                    verify = "Valid" if r.verify_ok is True else ("Invalid" if r.verify_ok is False else "")
                    w.writerow([
                        r.filename, status, verify, self._policy_text(r),
                        r.verify_details or r.error or getattr(r, 'skip_reason', None) or "",
                        r.output_path or "",
                    ])
        except OSError as e:
            # Typical cause: the old report is still open in Excel.
            styled_warning(self, tr("error"), str(e))
