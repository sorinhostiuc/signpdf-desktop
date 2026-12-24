"""
SignPDF — NameNotFoundDialog (extracted from main_window.py).
Dialog shown when auto-detect cannot find the signer's name.
"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QLabel, QPushButton, QCheckBox,
)
from PySide6.QtCore import Qt

from ...core.config import AppSettings
from ...core.i18n import tr
from ..design_tokens import get_colors, RADIUS


class NameNotFoundDialog(QDialog):
    """
    Dialog shown when auto-detect cannot find the signer's name.
    Lets the user choose: place at default position, skip page/file, or cancel all.
    """
    def __init__(
        self,
        filename: str,
        stamp_name: str,
        page_num: int,
        total_pages: int,
        variants_csv: str,
        parent=None,
    ):
        super().__init__(parent)
        _dark = AppSettings.load().theme == "dark"
        _c = get_colors(_dark)
        self.setWindowTitle(tr("name_not_found_title"))
        self.setMinimumWidth(520)
        self._action = "skip_page"  # default

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        # ── Warning icon + message ──
        msg = QLabel(
            f"{tr('nf_title_html')}"
            f"{tr('nf_file_label')} {filename}<br>"
            f"{tr('nf_stamp_label')} {stamp_name}<br>"
            f"{tr('nf_page_label')} {page_num} / {total_pages}<br><br>"
            f"{tr('nf_variants_label')}"
            f"<i>{variants_csv}</i>"
        )
        msg.setWordWrap(True)
        msg.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(msg)

        # ── Separator ──
        line = QLabel()
        line.setFrameStyle(QLabel.Shape.HLine | QLabel.Shadow.Sunken)
        layout.addWidget(line)

        # ── Action label ──
        action_label = QLabel(tr("nf_what_to_do"))
        layout.addWidget(action_label)

        # ── Buttons ──
        btn_place = QPushButton(tr("nf_btn_place_default"))
        btn_place.setToolTip(tr("nf_tip_place_default"))
        btn_place.setStyleSheet("text-align: left; padding: 8px 14px;")
        btn_place.clicked.connect(lambda: self._choose("place_default"))
        layout.addWidget(btn_place)

        btn_skip_page = QPushButton(tr("nf_btn_skip_page"))
        btn_skip_page.setToolTip(tr("nf_tip_skip_page"))
        btn_skip_page.setStyleSheet("text-align: left; padding: 8px 14px;")
        btn_skip_page.clicked.connect(lambda: self._choose("skip_page"))
        layout.addWidget(btn_skip_page)

        btn_skip_file = QPushButton(tr("nf_btn_skip_file"))
        btn_skip_file.setToolTip(tr("nf_tip_skip_file"))
        btn_skip_file.setStyleSheet("text-align: left; padding: 8px 14px;")
        btn_skip_file.clicked.connect(lambda: self._choose("skip_file"))
        layout.addWidget(btn_skip_file)

        btn_cancel = QPushButton(tr("nf_btn_cancel_all"))
        btn_cancel.setToolTip(tr("batch_cancel_tip"))
        btn_cancel.setStyleSheet(
            f"text-align: left; padding: 8px 14px; color: {_c['error-500']};"
        )
        btn_cancel.clicked.connect(lambda: self._choose("cancel_all"))
        layout.addWidget(btn_cancel)

        # ── Remember checkbox ──
        self.chk_remember = QCheckBox(tr("nf_remember"))
        layout.addWidget(self.chk_remember)

    def _choose(self, action: str):
        self._action = action
        self.accept()

    @property
    def action(self) -> str:
        return self._action

    @property
    def remember(self) -> bool:
        return self.chk_remember.isChecked()
