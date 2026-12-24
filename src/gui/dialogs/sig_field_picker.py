"""
SignPDF — SigFieldPickerDialog.
Pick the existing AcroForm signature field to sign in an XFA/ForexeBug
form (e.g. "ordonator de credite"). The chosen field is signed in place
via an incremental update that keeps the XFA structure valid.
"""
from __future__ import annotations

from typing import List, Optional

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QCheckBox, QDialogButtonBox,
)

from ...core.config import AppSettings
from ...core.i18n import tr
from ...core.pdf_features import SignatureFieldInfo
from ..design_tokens import get_colors, RADIUS


class SigFieldPickerDialog(QDialog):
    """List the empty signature fields of a form and let the user pick one.

    The last list entry is always "no field" (invisible container
    signature) so the user can opt out without cancelling the batch.
    """

    def __init__(
        self,
        parent=None,
        filename: str = "",
        fields: Optional[List[SignatureFieldInfo]] = None,
        preselect: str = "",
    ):
        super().__init__(parent)
        _dark = AppSettings.load().theme == "dark"
        _c = get_colors(_dark)
        self.setWindowTitle(tr("sig_field_picker_title"))
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)

        msg = QLabel(tr("sig_field_picker_message", file=filename))
        msg.setWordWrap(True)
        layout.addWidget(msg)

        self.field_list = QListWidget()
        self.field_list.setStyleSheet(
            f"QListWidget {{ border: 1px solid {_c['border-default']}; "
            f"border-radius: {RADIUS['sm']}px; }}"
        )
        for info in (fields or []):
            label = info.name
            if info.page is not None:
                label += f"  ({tr('sig_field_picker_page', page=info.page + 1)})"
            item = QListWidgetItem(label)
            item.setData(0x0100, info.name)  # Qt.UserRole
            self.field_list.addItem(item)
        none_item = QListWidgetItem(tr("sig_field_picker_invisible"))
        none_item.setData(0x0100, "")
        self.field_list.addItem(none_item)

        sel_row = 0
        if preselect:
            for row in range(self.field_list.count()):
                if self.field_list.item(row).data(0x0100) == preselect:
                    sel_row = row
                    break
        self.field_list.setCurrentRow(sel_row)
        self.field_list.itemDoubleClicked.connect(lambda _i: self.accept())
        layout.addWidget(self.field_list)

        self.remember_check = QCheckBox(tr("sig_field_picker_remember"))
        self.remember_check.setChecked(True)
        layout.addWidget(self.remember_check)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        btn_ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        btn_ok.setText("✓ OK")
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

    def selected_field(self) -> str:
        item = self.field_list.currentItem()
        return item.data(0x0100) if item else ""

    def should_remember(self) -> bool:
        return self.remember_check.isChecked()
