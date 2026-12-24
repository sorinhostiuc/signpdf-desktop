"""
SignPDF — SettingsDialog (extracted from main_window.py).
Application settings dialog with tabs for General, Signing, Conversion, Management, Advanced.
"""
from __future__ import annotations

import os
import logging

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox,
    QLineEdit, QFormLayout, QDialogButtonBox, QCheckBox, QSpinBox,
    QApplication, QScrollArea, QGroupBox, QWidget, QFileDialog, QTabWidget,
)
from PySide6.QtCore import Qt, QDir

from ...core.config import AppSettings, get_stamps_dir
from ...core.i18n import tr
from ..styled_dialogs import (
    styled_question as _styled_question,
    styled_info as _styled_info,
)
from ..design_tokens import get_colors, RADIUS

log = logging.getLogger(__name__)


def _settings_btn(c: dict, variant: str = "primary") -> str:
    """Uniform small button style for Settings dialogs. 28px height, 12px font."""
    r = RADIUS['sm']
    colors = {
        "primary": (c['primary-500'], c['primary-600'], c['primary-700']),
        "danger":  (c['error-500'],   c['error-600'],   c['error-700']),
        "success": (c['success-500'], c['success-600'], c['success-700']),
    }
    bg, hover, pressed = colors.get(variant, colors["primary"])
    return (
        f"QPushButton {{ background-color: {bg}; color: {c['text-on-primary']}; "
        f"border: none; border-radius: {r}px; padding: 0px 12px; "
        f"font-weight: 500; font-size: 12px; min-height: 28px; max-height: 28px; }}"
        f"QPushButton:hover {{ background-color: {hover}; }}"
        f"QPushButton:pressed {{ background-color: {pressed}; }}"
    )


class SettingsDialog(QDialog):
    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("settings_title"))
        self.setMinimumWidth(560)
        self.setMinimumHeight(480)
        self.settings = settings

        layout = QVBoxLayout(self)

        self._tabs = QTabWidget()
        layout.addWidget(self._tabs)

        # ── Tab 1: General ──
        self._build_tab_general()

        # ── Tab 2: Semnare digitală ──
        self._build_tab_signing()

        # ── Tab 3: Conversie documente ──
        self._build_tab_conversion()

        # ── Tab 4: Management (Profiles, Templates, Stamps, Watch Folders) ──
        self._build_tab_management()

        # ── Tab 5: Avansat ──
        self._build_tab_advanced()

        # Buttons
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        _c = get_colors(self.settings.theme == "dark")
        buttons.setStyleSheet(_settings_btn(_c))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    # ── Tab: General ──────────────────────────────────────────────────────

    def _build_tab_general(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        tab = QWidget()
        form = QFormLayout(tab)
        form.setSpacing(8)

        self.reason_edit = QLineEdit(self.settings.reason)
        form.addRow(tr("settings_reason"), self.reason_edit)

        self.location_edit = QLineEdit(self.settings.location)
        form.addRow(tr("settings_location"), self.location_edit)

        self.output_edit = QLineEdit(self.settings.output_dir)
        browse_out = QPushButton(tr("btn_select"))
        _c = get_colors(self.settings.theme == "dark")
        browse_out.setStyleSheet(_settings_btn(_c))
        browse_out.clicked.connect(self._browse_output)
        out_col = QVBoxLayout()
        out_col.addWidget(self.output_edit)
        out_col.addWidget(browse_out)
        form.addRow(tr("settings_output_default"), out_col)

        # Theme selector
        self.theme_combo = QComboBox()
        self.theme_combo.addItem(tr("settings_theme_light"), "light")
        self.theme_combo.addItem(tr("settings_theme_dark"), "dark")
        for i in range(self.theme_combo.count()):
            if self.theme_combo.itemData(i) == self.settings.theme:
                self.theme_combo.setCurrentIndex(i)
                break
        form.addRow(tr("settings_theme"), self.theme_combo)

        # Language
        self.lang_combo = QComboBox()
        self.lang_combo.addItem("Rom\u00e2n\u0103", "ro")
        self.lang_combo.addItem("English", "en")
        for i in range(self.lang_combo.count()):
            if self.lang_combo.itemData(i) == self.settings.language:
                self.lang_combo.setCurrentIndex(i)
                break
        form.addRow(tr("settings_lang_label"), self.lang_combo)

        # Preview page format
        self.page_format_combo = QComboBox()
        self.page_format_combo.addItem(tr("page_format_a4_portrait"), "a4_portrait")
        self.page_format_combo.addItem(tr("page_format_a4_landscape"), "a4_landscape")
        self.page_format_combo.addItem(tr("page_format_letter_portrait"), "letter_portrait")
        self.page_format_combo.addItem(tr("page_format_letter_landscape"), "letter_landscape")
        self.page_format_combo.addItem(tr("page_format_auto"), "auto")
        for i in range(self.page_format_combo.count()):
            if self.page_format_combo.itemData(i) == self.settings.preview_page_format:
                self.page_format_combo.setCurrentIndex(i)
                break
        form.addRow(tr("settings_page_format"), self.page_format_combo)

        # Close button behaviour
        self.close_to_tray_check = QCheckBox(tr("settings_close_to_tray"))
        self.close_to_tray_check.setChecked(
            getattr(self.settings, "close_to_tray", False)
        )
        self.close_to_tray_check.setToolTip(tr("settings_close_to_tray_hint"))
        form.addRow("", self.close_to_tray_check)

        scroll.setWidget(tab)
        self._tabs.addTab(scroll, tr("settings_tab_general"))

    # ── Tab: Semnare digitală ─────────────────────────────────────────────

    def _build_tab_signing(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        tab = QWidget()
        form = QFormLayout(tab)
        form.setSpacing(8)

        # PKCS#11
        self.pkcs11_lib_edit = QLineEdit(self.settings.pkcs11_lib)
        browse_lib = QPushButton(tr("btn_select"))
        _c = get_colors(self.settings.theme == "dark")
        browse_lib.setStyleSheet(_settings_btn(_c))
        browse_lib.clicked.connect(self._browse_pkcs11)
        lib_row = QHBoxLayout()
        lib_row.addWidget(self.pkcs11_lib_edit)
        lib_row.addWidget(browse_lib)
        form.addRow(tr("settings_pkcs11_lib_label"), lib_row)

        # PKCS#11 default paths hint
        pkcs11_hint = QLabel(tr("pkcs11_paths_hint"))
        pkcs11_hint.setWordWrap(True)
        pkcs11_hint.setStyleSheet(
            f"font-size: 10px; color: {_c['text-secondary']}; padding: 2px 0 4px 0;"
        )
        form.addRow("", pkcs11_hint)

        self.slot_spin = QSpinBox()
        self.slot_spin.setRange(0, 10)
        self.slot_spin.setValue(self.settings.pkcs11_slot)
        form.addRow(tr("settings_slot"), self.slot_spin)

        # TSA
        self.tsa_edit = QLineEdit(self.settings.tsa_url)
        form.addRow(tr("settings_tsa"), self.tsa_edit)

        from PySide6.QtWidgets import QTextEdit as _QTextEdit
        self.tsa_urls_edit = _QTextEdit()
        self.tsa_urls_edit.setMaximumHeight(80)
        self.tsa_urls_edit.setPlainText("\n".join(self.settings.tsa_urls))
        self.tsa_urls_edit.setToolTip(tr("settings_tsa_urls_tip"))
        form.addRow(tr("settings_tsa_urls"), self.tsa_urls_edit)

        # Trust store
        self.trust_store_edit = _QTextEdit()
        self.trust_store_edit.setMaximumHeight(60)
        self.trust_store_edit.setPlainText("\n".join(self.settings.trust_store_paths))
        self.trust_store_edit.setToolTip(tr("settings_trust_store_tip"))
        form.addRow(tr("settings_trust_store"), self.trust_store_edit)

        _trust_desc = QLabel(tr("settings_trust_store_desc"))
        _trust_desc.setWordWrap(True)
        _trust_desc.setStyleSheet("color: gray; font-size: 11px; margin-bottom: 6px;")
        form.addRow("", _trust_desc)

        # XFA/ForexeBug anchor text — the signature lands in the field
        # next to this fixed approval text from the form template
        self.xfa_anchor_edit = QLineEdit(
            getattr(self.settings, "xfa_anchor_text", "")
        )
        form.addRow(tr("settings_xfa_anchor_label"), self.xfa_anchor_edit)
        _xfa_anchor_hint = QLabel(tr("settings_xfa_anchor_hint"))
        _xfa_anchor_hint.setWordWrap(True)
        _xfa_anchor_hint.setStyleSheet(
            "color: gray; font-size: 11px; margin-bottom: 6px;"
        )
        form.addRow("", _xfa_anchor_hint)

        self.auto_signing_preference_combo = QComboBox()
        self.auto_signing_preference_combo.setToolTip(tr("settings_auto_signing_preference_tip"))
        for label_key, value in [
            ("auto_pref_token_first", "token_first"),
            ("auto_pref_p12_first", "p12_first"),
        ]:
            self.auto_signing_preference_combo.addItem(tr(label_key), value)
        _auto_pref_idx = self.auto_signing_preference_combo.findData(
            getattr(self.settings, "auto_signing_preference", "token_first")
        )
        self.auto_signing_preference_combo.setCurrentIndex(
            _auto_pref_idx if _auto_pref_idx >= 0 else 0
        )
        form.addRow(tr("settings_auto_signing_preference"), self.auto_signing_preference_combo)

        _auto_pref_desc = QLabel(tr("settings_auto_signing_preference_hint"))
        _auto_pref_desc.setWordWrap(True)
        _auto_pref_desc.setStyleSheet("color: gray; font-size: 11px; margin-bottom: 6px;")
        form.addRow("", _auto_pref_desc)

        self.pades_profile_combo = QComboBox()
        self.pades_profile_combo.setToolTip(tr("settings_pades_profile_tip"))
        for label_key, value in [
            ("pades_profile_standard", "standard"),
            ("pades_profile_timestamp_required", "timestamp_required"),
            ("pades_profile_ltv_required", "ltv_required"),
            ("pades_profile_qualified_strict", "qualified_strict"),
        ]:
            self.pades_profile_combo.addItem(tr(label_key), value)
        _pades_idx = self.pades_profile_combo.findData(
            getattr(self.settings, "pades_profile", "standard")
        )
        self.pades_profile_combo.setCurrentIndex(_pades_idx if _pades_idx >= 0 else 0)
        form.addRow(tr("settings_pades_profile"), self.pades_profile_combo)

        _pades_desc = QLabel(tr("settings_pades_profile_hint"))
        _pades_desc.setWordWrap(True)
        _pades_desc.setStyleSheet("color: gray; font-size: 11px; margin-bottom: 6px;")
        form.addRow("", _pades_desc)

        # LTV (Long Term Validation)
        self.ltv_check = QCheckBox(tr("settings_ltv_label"))
        self.ltv_check.setChecked(self.settings.enable_ltv)
        self.ltv_check.setToolTip(tr("settings_ltv_tip"))
        form.addRow("", self.ltv_check)

        _ltv_desc = QLabel(tr("settings_ltv_desc"))
        _ltv_desc.setWordWrap(True)
        _ltv_desc.setStyleSheet("color: gray; font-size: 11px; margin-bottom: 6px;")
        form.addRow("", _ltv_desc)

        self.qualified_signing_check = QCheckBox(tr("settings_qualified_guard_label"))
        self.qualified_signing_check.setChecked(
            bool(getattr(self.settings, "qualified_signing_enabled", False))
        )
        self.qualified_signing_check.setToolTip(tr("settings_qualified_guard_tip"))
        form.addRow(tr("settings_qualified_guard_title"), self.qualified_signing_check)

        self.qualified_tsa_check = QCheckBox(tr("settings_qualified_tsa_label"))
        self.qualified_tsa_check.setChecked(
            bool(getattr(self.settings, "qualified_require_tsa", True))
        )
        self.qualified_tsa_check.setToolTip(tr("settings_qualified_tsa_tip"))
        form.addRow("", self.qualified_tsa_check)

        self.qualified_ltv_check = QCheckBox(tr("settings_qualified_ltv_label"))
        self.qualified_ltv_check.setChecked(
            bool(getattr(self.settings, "qualified_require_ltv", False))
        )
        self.qualified_ltv_check.setToolTip(tr("settings_qualified_ltv_tip"))
        form.addRow("", self.qualified_ltv_check)

        scroll.setWidget(tab)
        self._tabs.addTab(scroll, tr("settings_tab_signing"))

    # ── Tab: Conversie documente ──────────────────────────────────────────

    def _build_tab_conversion(self):
        # Wrap content in scroll area to handle overflow
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(8)

        # LibreOffice section
        lo_group = QGroupBox(tr("settings_lo_group"))
        lo_layout = QVBoxLayout(lo_group)

        # Status
        self._lo_status = QLabel("")
        self._lo_status.setWordWrap(True)
        self._lo_status.setStyleSheet(
            f"padding: 8px; border-radius: {RADIUS['sm']}px; font-size: 12px;"
        )
        lo_layout.addWidget(self._lo_status)

        # Path
        path_row = QHBoxLayout()
        path_label = QLabel(tr("settings_lo_path"))
        path_label.setFixedWidth(85)
        path_row.addWidget(path_label)

        self.soffice_edit = QLineEdit(self.settings.soffice_path)
        self.soffice_edit.setPlaceholderText(tr("settings_lo_path_placeholder"))
        path_row.addWidget(self.soffice_edit)
        lo_layout.addLayout(path_row)

        _c = get_colors(self.settings.theme == "dark")
        btn_browse_lo = QPushButton(tr("btn_select"))
        btn_browse_lo.setStyleSheet(_settings_btn(_c))
        btn_browse_lo.clicked.connect(self._browse_soffice)
        lo_layout.addWidget(btn_browse_lo)

        # Buttons row
        btn_row = QHBoxLayout()

        btn_autodetect = QPushButton(tr("settings_lo_autodetect"))
        btn_autodetect.setStyleSheet(_settings_btn(_c))
        btn_autodetect.clicked.connect(self._autodetect_soffice)
        btn_row.addWidget(btn_autodetect)

        btn_test = QPushButton(tr("settings_lo_test"))
        btn_test.setStyleSheet(_settings_btn(_c, "success"))
        btn_test.clicked.connect(self._test_soffice)
        btn_row.addWidget(btn_test)

        btn_row.addStretch()
        lo_layout.addLayout(btn_row)

        # Test result
        self._lo_test_result = QLabel("")
        self._lo_test_result.setWordWrap(True)
        self._lo_test_result.setStyleSheet("font-size: 11px; padding: 4px;")
        lo_layout.addWidget(self._lo_test_result)

        layout.addWidget(lo_group)

        # Info section
        info_group = QGroupBox(tr("settings_lo_info_group"))
        info_layout = QVBoxLayout(info_group)

        info_text = QLabel(tr("settings_lo_info_text"))
        info_text.setWordWrap(True)
        info_text.setOpenExternalLinks(True)
        info_text.setStyleSheet("font-size: 11px; padding: 4px;")
        info_layout.addWidget(info_text)

        # Install buttons for each OS
        import platform as _plat
        _install_row = QHBoxLayout()
        _os_name = _plat.system()

        _success_btn_style = _settings_btn(_c, "success")
        if _os_name == "Darwin":
            btn_install_lo = QPushButton(tr("settings_lo_install_mac"))
            btn_install_lo.setStyleSheet(_success_btn_style)
            btn_install_lo.clicked.connect(self._install_lo_mac)
            _install_row.addWidget(btn_install_lo)
        elif _os_name == "Windows":
            btn_install_lo = QPushButton(tr("settings_lo_install_win"))
            btn_install_lo.setStyleSheet(_success_btn_style)
            btn_install_lo.clicked.connect(self._install_lo_win)
            _install_row.addWidget(btn_install_lo)
        else:
            btn_install_lo = QPushButton(tr("settings_lo_install_linux"))
            btn_install_lo.setStyleSheet(_success_btn_style)
            btn_install_lo.clicked.connect(self._install_lo_linux)
            _install_row.addWidget(btn_install_lo)

        _install_row.addStretch()
        info_layout.addLayout(_install_row)

        layout.addWidget(info_group)

        # ── Tesseract OCR section ──
        ocr_group = QGroupBox(tr("settings_ocr_group"))
        ocr_layout = QVBoxLayout(ocr_group)

        ocr_info = QLabel(tr("settings_ocr_info"))
        ocr_info.setWordWrap(True)
        ocr_info.setStyleSheet("font-size: 11px; padding: 4px;")
        ocr_layout.addWidget(ocr_info)

        # Status
        self._ocr_status = QLabel("")
        self._ocr_status.setWordWrap(True)
        self._ocr_status.setStyleSheet("font-size: 11px; padding: 4px;")
        ocr_layout.addWidget(self._ocr_status)

        # Install hint for all platforms
        tess_hint = QLabel(tr("settings_ocr_install_hint"))
        tess_hint.setWordWrap(True)
        tess_hint.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        tess_hint.setStyleSheet(f"font-size: 10px; color: {_c['text-secondary']}; padding: 2px 0;")
        ocr_layout.addWidget(tess_hint)

        # Install button (macOS only — uses brew)
        import platform
        if platform.system() == "Darwin":
            btn_install_tess = QPushButton(tr("settings_ocr_install"))
            btn_install_tess.setStyleSheet(_settings_btn(_c, "success"))
            btn_install_tess.clicked.connect(self._install_tesseract)
            ocr_layout.addWidget(btn_install_tess)

        layout.addWidget(ocr_group)

        layout.addStretch()
        scroll.setWidget(tab)
        self._tabs.addTab(scroll, tr("settings_tab_conversion"))

        # Refresh status on show
        self._refresh_lo_status()
        self._refresh_ocr_status()

    def _refresh_lo_status(self):
        """Update LibreOffice status indicator."""
        from ...core.converter import find_libreoffice
        _c = get_colors(self.settings.theme == "dark")
        custom = self.soffice_edit.text().strip()
        found = find_libreoffice(custom)
        if found:
            self._lo_status.setText(tr("settings_lo_found", path=found))
            self._lo_status.setStyleSheet(
                f"padding: 8px; border-radius: {RADIUS['sm']}px; font-size: 12px; "
                f"background-color: {_c['success-50']}; border: 1px solid {_c['success-500']}; color: {_c['success-700']};"
            )
        else:
            self._lo_status.setText(tr("settings_lo_not_found"))
            self._lo_status.setStyleSheet(
                f"padding: 8px; border-radius: {RADIUS['sm']}px; font-size: 12px; "
                f"background-color: {_c['warning-50']}; border: 1px solid {_c['warning-500']}; color: {_c['warning-600']};"
            )

    def _browse_soffice(self):
        """Browse for soffice binary."""
        import platform
        system = platform.system()
        if system == "Darwin":
            start_dir = "/Applications"
            filters = "All Files (*)"
        elif system == "Windows":
            start_dir = os.environ.get("ProgramFiles", "C:\\")
            filters = "Executabile (*.exe);;All Files (*)"
        else:
            start_dir = "/usr/bin"
            filters = "All Files (*)"

        current = self.soffice_edit.text().strip()
        if current and os.path.isdir(os.path.dirname(current)):
            start_dir = os.path.dirname(current)

        path, _ = QFileDialog.getOpenFileName(
            self, tr("settings_browse_soffice"), start_dir, filters
        )
        if path:
            self.soffice_edit.setText(path)
            self._refresh_lo_status()

    def _autodetect_soffice(self):
        """Try auto-detection and fill the path."""
        from ...core.converter import find_libreoffice
        _c = get_colors(self.settings.theme == "dark")
        found = find_libreoffice()  # no override
        if found:
            self.soffice_edit.setText(found)
            self._lo_test_result.setText(tr("settings_lo_autodetect_found", path=found))
            self._lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['success-700']};")
        else:
            self._lo_test_result.setText(tr("settings_lo_autodetect_not_found"))
            self._lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['warning-600']};")
        self._refresh_lo_status()

    def _test_soffice(self):
        """Test LibreOffice by running --version."""
        import subprocess
        _c = get_colors(self.settings.theme == "dark")
        path = self.soffice_edit.text().strip()
        if not path:
            from ...core.converter import find_libreoffice
            path = find_libreoffice()

        if not path:
            self._lo_test_result.setText(tr("settings_lo_no_path"))
            self._lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['error-600']};")
            return

        if not os.path.isfile(path):
            self._lo_test_result.setText(tr("settings_lo_file_not_found", path=path))
            self._lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['error-600']};")
            return

        try:
            result = subprocess.run(
                [path, "--version"], capture_output=True, text=True, timeout=15
            )
            version = result.stdout.strip() or result.stderr.strip()
            if version:
                self._lo_test_result.setText(f"\u2705 {version}")
                self._lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['success-700']};")
            else:
                self._lo_test_result.setText(tr("settings_lo_responded", code=result.returncode))
                self._lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['success-700']};")
        except subprocess.TimeoutExpired:
            self._lo_test_result.setText(tr("settings_lo_timeout"))
            self._lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['warning-600']};")
        except Exception as e:
            self._lo_test_result.setText(tr("settings_lo_error", error=e))
            self._lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['error-600']};")

    def _install_lo_mac(self):
        """Install LibreOffice via Homebrew on macOS."""
        import subprocess
        _c = get_colors(self.settings.theme == "dark")
        try:
            subprocess.Popen([
                "osascript", "-e",
                'tell application "Terminal" to do script "brew install --cask libreoffice && echo \'\\n\u2705 LibreOffice installed successfully!\'"',
            ])
            self._lo_test_result.setText(tr("settings_lo_installing"))
            self._lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['primary-500']};")
        except Exception as e:
            self._lo_test_result.setText(f"\u274c {e}")
            self._lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['error-500']};")

    def _install_lo_win(self):
        """Open LibreOffice download page on Windows."""
        import webbrowser
        webbrowser.open("https://www.libreoffice.org/download/download-libreoffice/")

    def _install_lo_linux(self):
        """Install LibreOffice via apt on Linux."""
        import subprocess
        _c = get_colors(self.settings.theme == "dark")
        try:
            subprocess.Popen([
                "x-terminal-emulator", "-e",
                "bash", "-c",
                "sudo apt install -y libreoffice && echo '\\n\u2705 LibreOffice installed!' && read -p 'Press Enter to close...'",
            ])
            self._lo_test_result.setText(tr("settings_lo_installing"))
            self._lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['primary-500']};")
        except Exception:
            # Fallback: try gnome-terminal
            try:
                subprocess.Popen([
                    "gnome-terminal", "--",
                    "bash", "-c",
                    "sudo apt install -y libreoffice && echo '\\n\u2705 LibreOffice installed!' && read -p 'Press Enter to close...'",
                ])
                self._lo_test_result.setText(tr("settings_lo_installing"))
                self._lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['primary-500']};")
            except Exception as e:
                self._lo_test_result.setText(f"\u274c {e}")
                self._lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['error-500']};")

    def _install_tesseract(self):
        """Launch Terminal to install Tesseract via Homebrew."""
        import subprocess
        _c = get_colors(self.settings.theme == "dark")
        try:
            subprocess.Popen([
                "osascript", "-e",
                'tell application "Terminal" to do script "brew install tesseract && echo \'\\n\u2705 Tesseract installed successfully!\'"',
            ])
            self._ocr_status.setText(tr("settings_ocr_installing"))
            self._ocr_status.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['primary-500']};")
        except Exception as e:
            self._ocr_status.setText(f"\u274c {e}")
            self._ocr_status.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['error-500']};")

    def _refresh_ocr_status(self):
        """Check if Tesseract is available on the system."""
        import shutil
        _colors = get_colors(self.settings.theme == "dark")
        tess = shutil.which("tesseract")
        # PyInstaller strips PATH — check common locations if not found
        if not tess:
            import platform as _p
            _candidates = []
            if _p.system() == "Darwin":
                _candidates = [
                    "/opt/homebrew/bin/tesseract",
                    "/usr/local/bin/tesseract",
                ]
            elif _p.system() == "Windows":
                _candidates = [
                    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
                ]
            else:
                _candidates = [
                    "/usr/bin/tesseract",
                    "/usr/local/bin/tesseract",
                ]
            for _cand in _candidates:
                if os.path.isfile(_cand):
                    tess = _cand
                    break
        _found_style = (
            f"padding: 8px; border-radius: {RADIUS['sm']}px; font-size: 12px; "
            f"background-color: {_colors['success-50']}; border: 1px solid {_colors['success-500']}; color: {_colors['success-700']};"
        )
        _missing_style = (
            f"padding: 8px; border-radius: {RADIUS['sm']}px; font-size: 12px; "
            f"background-color: {_colors['warning-50']}; border: 1px solid {_colors['warning-500']}; color: {_colors['warning-600']};"
        )
        if tess:
            import subprocess
            try:
                ver = subprocess.check_output([tess, "--version"], stderr=subprocess.STDOUT, timeout=5).decode().split("\n")[0]
                self._ocr_status.setText(f"\u2705 Tesseract found: {ver}")
                self._ocr_status.setStyleSheet(_found_style)
            except Exception:
                self._ocr_status.setText(f"\u2705 Tesseract: {tess}")
                self._ocr_status.setStyleSheet(_found_style)
        else:
            self._ocr_status.setText(tr("settings_ocr_not_found"))
            self._ocr_status.setStyleSheet(_missing_style)

    # ── Tab: Management ──────────────────────────────────────────────────

    def _build_tab_management(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(12)

        _c = get_colors(self.settings.theme == "dark")
        _mgmt_btn_style = _settings_btn(_c)
        _mgmt_danger_style = _settings_btn(_c, "danger")

        # ── Defaults visibility group ──
        defaults_group = QGroupBox(tr("mgmt_defaults_group"))
        defaults_lay = QVBoxLayout(defaults_group)
        defaults_lay.setSpacing(8)

        # Show default stamps toggle (applies immediately on toggle)
        self._chk_show_default_stamps = QCheckBox(tr("mgmt_show_default_stamps"))
        self._chk_show_default_stamps.setChecked(self.settings.show_default_stamps)
        self._chk_show_default_stamps.toggled.connect(self._mgmt_toggle_show_stamps)
        defaults_lay.addWidget(self._chk_show_default_stamps)

        # Show default templates toggle (applies immediately on toggle)
        self._chk_show_default_templates = QCheckBox(tr("mgmt_show_default_templates"))
        self._chk_show_default_templates.setChecked(self.settings.show_default_templates)
        self._chk_show_default_templates.toggled.connect(self._mgmt_toggle_show_templates)
        defaults_lay.addWidget(self._chk_show_default_templates)

        # Restore default stamps button
        restore_stamps_row = QHBoxLayout()
        btn_restore_stamps = QPushButton(tr("mgmt_restore_stamps"))
        btn_restore_stamps.setStyleSheet(_mgmt_btn_style)
        btn_restore_stamps.setFixedWidth(260)
        btn_restore_stamps.clicked.connect(self._mgmt_restore_stamps)
        restore_stamps_row.addWidget(btn_restore_stamps)
        self._lbl_hidden_stamps = QLabel("")
        self._lbl_hidden_stamps.setStyleSheet(f"color: {_c['text-tertiary']}; font-size: 12px;")
        restore_stamps_row.addWidget(self._lbl_hidden_stamps)
        restore_stamps_row.addStretch()
        defaults_lay.addLayout(restore_stamps_row)

        # Restore default templates button
        restore_tpl_row = QHBoxLayout()
        btn_restore_templates = QPushButton(tr("mgmt_restore_templates"))
        btn_restore_templates.setStyleSheet(_mgmt_btn_style)
        btn_restore_templates.setFixedWidth(260)
        btn_restore_templates.clicked.connect(self._mgmt_restore_templates)
        restore_tpl_row.addWidget(btn_restore_templates)
        self._lbl_hidden_templates = QLabel("")
        self._lbl_hidden_templates.setStyleSheet(f"color: {_c['text-tertiary']}; font-size: 12px;")
        restore_tpl_row.addWidget(self._lbl_hidden_templates)
        restore_tpl_row.addStretch()
        defaults_lay.addLayout(restore_tpl_row)

        layout.addWidget(defaults_group)

        # ── Full reset group ──
        reset_group = QGroupBox(tr("mgmt_reset_group"))
        reset_lay = QVBoxLayout(reset_group)
        reset_lay.setSpacing(8)

        reset_desc = QLabel(tr("mgmt_reset_all_desc"))
        reset_desc.setWordWrap(True)
        reset_desc.setStyleSheet(f"color: {_c['text-tertiary']}; font-size: 12px;")
        reset_lay.addWidget(reset_desc)

        btn_reset_all = QPushButton(tr("mgmt_reset_all"))
        btn_reset_all.setStyleSheet(_mgmt_danger_style)
        btn_reset_all.setFixedWidth(260)
        btn_reset_all.clicked.connect(self._mgmt_reset_all)
        reset_lay.addWidget(btn_reset_all)

        layout.addWidget(reset_group)

        layout.addStretch()

        # Update hidden-count labels
        self._mgmt_update_hidden_counts()

        scroll.setWidget(tab)
        self._tabs.addTab(scroll, tr("settings_tab_management"))

    def _mgmt_update_hidden_counts(self):
        """Update the 'N default stamps hidden' labels."""
        self.settings = AppSettings.load()  # refresh from disk
        n_stamps = len(self.settings.hidden_default_stamps)
        n_templates = len(self.settings.hidden_default_templates)
        self._lbl_hidden_stamps.setText(
            tr("mgmt_hidden_count", n=n_stamps) if n_stamps else ""
        )
        self._lbl_hidden_templates.setText(
            tr("mgmt_hidden_templates_count", n=n_templates) if n_templates else ""
        )

    def _mgmt_restore_stamps(self):
        if _styled_question(self, tr("confirm_title"), tr("mgmt_restore_stamps_confirm")):
            from ...core.repositories import StampRepository
            StampRepository.instance().restore_defaults()
            self.settings = AppSettings.load()  # refresh local copy
            self._mgmt_update_hidden_counts()
            _styled_info(self, tr("confirm_title"), tr("mgmt_restore_done"))

    def _mgmt_restore_templates(self):
        if _styled_question(self, tr("confirm_title"), tr("mgmt_restore_templates_confirm")):
            from ...core.repositories import TemplateRepository
            TemplateRepository.instance().restore_defaults()
            self.settings = AppSettings.load()
            self._mgmt_update_hidden_counts()
            _styled_info(self, tr("confirm_title"), tr("mgmt_restore_done"))

    def _mgmt_reset_all(self):
        if _styled_question(self, tr("confirm_title"), tr("mgmt_reset_all_confirm")):
            from ...core.config import reset_all_user_data
            from ...core.repositories import StampRepository, TemplateRepository
            reset_all_user_data()
            # Reload repositories with clean state
            StampRepository.instance().reload()
            TemplateRepository.instance().reload()
            # Reset settings to defaults
            default = AppSettings()
            self.settings.__dict__.update(default.__dict__)
            # Emit signals so all screens refresh
            StampRepository.instance().stamps_changed.emit("")
            TemplateRepository.instance().templates_changed.emit("")
            _styled_info(self, tr("confirm_title"), tr("mgmt_reset_all_done"))
            self.reject()  # Close dialog

    def _mgmt_toggle_show_stamps(self, checked: bool):
        """Immediately apply show/hide default stamps toggle."""
        from ...core.repositories import StampRepository
        StampRepository.instance().set_show_defaults(checked)
        self._mgmt_update_hidden_counts()

    def _mgmt_toggle_show_templates(self, checked: bool):
        """Immediately apply show/hide default templates toggle."""
        from ...core.repositories import TemplateRepository
        TemplateRepository.instance().set_show_defaults(checked)
        self._mgmt_update_hidden_counts()

    def _mgmt_apply_toggles(self):
        """No-op — toggles are now applied immediately on checkbox change."""
        pass


    # ── Tab: Avansat ──────────────────────────────────────────────────────

    def _build_tab_advanced(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        tab = QWidget()
        form = QFormLayout(tab)
        form.setSpacing(8)

        # Config file location
        from ...core.config import get_config_path
        config_path = str(get_config_path())
        config_lbl = QLabel(f"<code>{config_path}</code>")
        config_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        config_lbl.setWordWrap(True)
        form.addRow(tr("settings_config_file"), config_lbl)

        # Open config folder button
        _c = get_colors(self.settings.theme == "dark")
        btn_open_config = QPushButton(tr("settings_btn_open_folder"))
        btn_open_config.setFixedWidth(180)
        btn_open_config.setStyleSheet(_settings_btn(_c))
        btn_open_config.clicked.connect(lambda: self._open_folder(os.path.dirname(config_path)))
        form.addRow("", btn_open_config)

        # Stamps directory
        stamps_dir = str(get_stamps_dir())
        stamps_lbl = QLabel(f"<code>{stamps_dir}</code>")
        stamps_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        stamps_lbl.setWordWrap(True)
        form.addRow(tr("settings_stamps_dir"), stamps_lbl)

        btn_open_stamps = QPushButton(tr("settings_btn_open_folder"))
        btn_open_stamps.setFixedWidth(180)
        btn_open_stamps.setStyleSheet(_settings_btn(_c))
        btn_open_stamps.clicked.connect(lambda: self._open_folder(stamps_dir))
        form.addRow("", btn_open_stamps)

        # Reset all settings
        btn_reset = QPushButton(tr("settings_btn_reset"))
        btn_reset.setStyleSheet(_settings_btn(_c, "danger"))
        btn_reset.setFixedWidth(180)
        btn_reset.clicked.connect(self._reset_settings)
        form.addRow("", btn_reset)

        scroll.setWidget(tab)
        self._tabs.addTab(scroll, tr("settings_tab_advanced"))

    def _open_folder(self, path: str):
        """Open a folder in the system file manager."""
        import subprocess, platform
        try:
            # Ensure the directory exists so the OS opens it, not the parent
            os.makedirs(path, exist_ok=True)
            if platform.system() == "Darwin":
                subprocess.Popen(["open", path])
            elif platform.system() == "Windows":
                subprocess.Popen(["explorer", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception:
            pass

    def _open_stamps_folder(self):
        """Open the stamps directory in the system file manager."""
        import subprocess, platform
        stamps_dir = str(get_stamps_dir())
        try:
            if platform.system() == "Darwin":
                subprocess.Popen(["open", stamps_dir])
            elif platform.system() == "Windows":
                subprocess.Popen(["explorer", stamps_dir])
            else:
                subprocess.Popen(["xdg-open", stamps_dir])
        except Exception:
            pass

    def _reset_settings(self):
        if _styled_question(self, tr("confirm_title"), tr("settings_reset_confirm")):
            default = AppSettings()
            self.settings.__dict__.update(default.__dict__)
            self.reject()  # Close and let parent reload

    # ── Common helpers ────────────────────────────────────────────────────

    def _browse_pkcs11(self):
        start_dir = ""
        current = self.pkcs11_lib_edit.text().strip()
        if current and os.path.isdir(os.path.dirname(current)):
            start_dir = os.path.dirname(current)
        elif os.path.isdir("/usr/local/lib"):
            start_dir = "/usr/local/lib"

        dlg = QFileDialog(self, tr("settings_browse_pkcs11"), start_dir,
                          "Libraries (*.so *.dylib *.dll);;All Files (*)")
        dlg.setOption(QFileDialog.Option.DontUseNativeDialog, True)
        dlg.setFilter(dlg.filter() | QDir.Filter.Hidden)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            files = dlg.selectedFiles()
            if files:
                self.pkcs11_lib_edit.setText(files[0])

    def _browse_output(self):
        d = QFileDialog.getExistingDirectory(
            self,
            tr("settings_browse_output"),
            self._initial_folder_for_dialog(
                self.output_edit.text() if hasattr(self, "output_edit") else "",
                getattr(self.settings, "output_dir", ""),
            ),
        )
        if d:
            self.output_edit.setText(d)

    def _initial_folder_for_dialog(self, *candidates: str) -> str:
        for candidate in candidates:
            path = os.path.expanduser((candidate or "").strip())
            if path and os.path.isdir(path):
                return path
        downloads = os.path.join(os.path.expanduser("~"), "Downloads")
        return downloads if os.path.isdir(downloads) else os.path.expanduser("~")

    def apply_to_settings(self) -> AppSettings:
        self.settings.pkcs11_lib = self.pkcs11_lib_edit.text()
        self.settings.pkcs11_slot = self.slot_spin.value()
        self.settings.tsa_url = self.tsa_edit.text()
        self.settings.tsa_urls = [
            u.strip() for u in self.tsa_urls_edit.toPlainText().split("\n")
            if u.strip()
        ]
        self.settings.trust_store_paths = [
            p.strip() for p in self.trust_store_edit.toPlainText().split("\n")
            if p.strip()
        ]
        self.settings.reason = self.reason_edit.text()
        self.settings.location = self.location_edit.text()
        self.settings.output_dir = self.output_edit.text()
        self.settings.theme = self.theme_combo.currentData()
        self.settings.language = self.lang_combo.currentData()
        self.settings.soffice_path = self.soffice_edit.text().strip()
        self.settings.preview_page_format = self.page_format_combo.currentData()
        self.settings.close_to_tray = self.close_to_tray_check.isChecked()
        self.settings.enable_ltv = self.ltv_check.isChecked()
        self.settings.auto_signing_preference = (
            self.auto_signing_preference_combo.currentData() or "token_first"
        )
        self.settings.pades_profile = self.pades_profile_combo.currentData() or "standard"
        self.settings.qualified_signing_enabled = self.qualified_signing_check.isChecked()
        self.settings.qualified_require_tsa = self.qualified_tsa_check.isChecked()
        self.settings.qualified_require_ltv = self.qualified_ltv_check.isChecked()
        self.settings.xfa_anchor_text = self.xfa_anchor_edit.text().strip()
        return self.settings
