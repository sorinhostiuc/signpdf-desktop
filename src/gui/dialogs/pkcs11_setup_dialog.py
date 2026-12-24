"""PKCS#11 setup and diagnostics dialog."""
from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QPlainTextEdit,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ...core.config import AppSettings
from ...core.pkcs11_catalog import (
    ScoredPKCS11Library,
    catalog_library_candidates,
    discover_pkcs11_libraries,
    iter_qualified_provider_profiles,
    qualified_provider_by_id,
    score_pkcs11_libraries,
)
from ...core.pkcs11_diagnostics import PKCS11DiagnosticReport, run_pkcs11_diagnostics
from ...core.pkcs11_support_bundle import create_pkcs11_support_bundle
from ...core.pkcs11_manager import PKCS11CertificateInfo, PKCS11SlotInfo
from ..design_tokens import BTN_H_SECONDARY, RADIUS, get_colors
from .pin_dialog import PinDialog


class PKCS11SetupDialog(QDialog):
    """Guided PKCS#11 library, slot and certificate selection."""

    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._selection: Dict[str, str | int] = {}
        self._last_report: Optional[PKCS11DiagnosticReport] = None
        self._scored_libraries: List[ScoredPKCS11Library] = []
        self._dark = settings.theme == "dark"
        self._colors = get_colors(self._dark)

        self.setWindowTitle("Token setup / PKCS#11 diagnostics")
        self.setMinimumSize(920, 640)

        layout = QVBoxLayout(self)
        intro = QLabel(
            "Detect installed PKCS#11 middleware, inspect token slots, and choose "
            "the signing certificate/key IDs used by SignPDF."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet(f"color: {self._colors['text-secondary']};")
        layout.addWidget(intro)

        provider_row = QHBoxLayout()
        provider_label = QLabel("Qualified provider:")
        provider_label.setStyleSheet(f"font-weight: 700; color: {self._colors['text-primary']};")
        self.provider_combo = QComboBox()
        self.provider_combo.setStyleSheet(self._combo_qss())
        self.provider_combo.addItem("Auto-detect provider", "auto")
        for provider in iter_qualified_provider_profiles():
            self.provider_combo.addItem(f"{provider.name} ({provider.country})", provider.provider_id)
        provider_index = self.provider_combo.findData(getattr(settings, "pkcs11_provider_id", "auto"))
        self.provider_combo.setCurrentIndex(provider_index if provider_index >= 0 else 0)
        provider_row.addWidget(provider_label)
        provider_row.addWidget(self.provider_combo, 1)
        layout.addLayout(provider_row)

        toolbar = QHBoxLayout()
        self.btn_refresh = QPushButton("Refresh libraries")
        self.btn_scan_slots = QPushButton("Scan slots")
        self.btn_scan_certs = QPushButton("Scan certificates")
        self.btn_apply_setup = QPushButton("Apply recommended setup")
        self.btn_provider_setup = QPushButton("Provider setup")
        self.btn_support_bundle = QPushButton("Export support bundle...")
        self.btn_apply_slot = QPushButton("Use recommended slot")
        self.btn_apply_slot.setEnabled(False)
        for btn in (
            self.btn_refresh,
            self.btn_scan_slots,
            self.btn_scan_certs,
            self.btn_apply_setup,
            self.btn_provider_setup,
            self.btn_support_bundle,
            self.btn_apply_slot,
        ):
            btn.setFixedHeight(BTN_H_SECONDARY)
            btn.setStyleSheet(self._button_qss("primary" if btn is self.btn_apply_setup else "ghost"))
            toolbar.addWidget(btn)
        toolbar.addStretch(1)
        layout.addLayout(toolbar)

        splitter = QSplitter(Qt.Orientation.Vertical)
        top = QWidget()
        grid = QGridLayout(top)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)

        self.lib_list = QListWidget()
        self.slot_list = QListWidget()
        self.cert_list = QListWidget()
        for widget in (self.lib_list, self.slot_list, self.cert_list):
            widget.setStyleSheet(self._list_qss())

        grid.addWidget(self._section("PKCS#11 libraries", self.lib_list), 0, 0)
        grid.addWidget(self._section("Slots", self.slot_list), 0, 1)
        grid.addWidget(self._section("Certificates", self.cert_list), 0, 2)
        grid.setColumnStretch(0, 2)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 2)
        splitter.addWidget(top)

        self.report_tabs = QTabWidget()
        self.report_tabs.setStyleSheet(self._tabs_qss())
        self.summary_text = QPlainTextEdit()
        self.summary_text.setReadOnly(True)
        self.summary_text.setPlaceholderText("Setup summary will appear here.")
        self.summary_text.setStyleSheet(self._report_qss())
        self.report_text = QPlainTextEdit()
        self.report_text.setReadOnly(True)
        self.report_text.setPlaceholderText("Technical diagnostic report will appear here.")
        self.report_text.setStyleSheet(self._report_qss())
        self.report_tabs.addTab(self.summary_text, "Summary")
        self.report_tabs.addTab(self.report_text, "Technical")
        splitter.addWidget(self._section("Diagnostic report", self.report_tabs))
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        layout.addWidget(splitter, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.btn_copy = QPushButton("Copy report")
        self.btn_save = QPushButton("Save report...")
        self.btn_use = QPushButton("Use selected token settings")
        for btn in (self.btn_copy, self.btn_save, self.btn_use):
            btn.setFixedHeight(BTN_H_SECONDARY)
        self.btn_copy.setStyleSheet(self._button_qss("ghost"))
        self.btn_save.setStyleSheet(self._button_qss("ghost"))
        self.btn_use.setStyleSheet(self._button_qss("primary"))
        self.btn_use.setEnabled(False)
        buttons.addButton(self.btn_copy, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.addButton(self.btn_save, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.addButton(self.btn_use, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.status_label = QLabel("")
        self.status_label.setStyleSheet(f"color: {self._colors['text-secondary']};")
        layout.addWidget(self.status_label)

        self.btn_refresh.clicked.connect(self.refresh_libraries)
        self.btn_scan_slots.clicked.connect(self.scan_slots)
        self.btn_scan_certs.clicked.connect(self.scan_certificates)
        self.btn_apply_setup.clicked.connect(self.apply_recommended_setup)
        self.btn_provider_setup.clicked.connect(self.show_provider_setup_assistant)
        self.btn_support_bundle.clicked.connect(self.export_support_bundle)
        self.btn_apply_slot.clicked.connect(self.apply_recommended_slot)
        self.btn_copy.clicked.connect(self.copy_report)
        self.btn_save.clicked.connect(self.save_report)
        self.btn_use.clicked.connect(self._accept_selection)
        self.provider_combo.currentIndexChanged.connect(self.refresh_libraries)
        self.report_tabs.currentChanged.connect(self._update_report_actions)
        self.lib_list.currentRowChanged.connect(self._on_library_changed)
        self.slot_list.currentRowChanged.connect(self._on_slot_changed)
        self.cert_list.currentRowChanged.connect(self._update_use_enabled)

        self.refresh_libraries()

    def selected_configuration(self) -> Dict[str, str | int]:
        return dict(self._selection)

    def refresh_libraries(self) -> None:
        self._last_report = None
        self._scored_libraries = []
        self.lib_list.clear()
        self.slot_list.clear()
        self.cert_list.clear()
        configured = getattr(self.settings, "pkcs11_lib", "")
        provider_id = self._selected_provider_id()
        libraries = discover_pkcs11_libraries(
            [configured] if configured else [],
            include_missing_catalog=True,
        )
        if not libraries:
            # Show known candidates as missing so the user has names/paths to inspect.
            libraries = catalog_library_candidates()
        self._scored_libraries = score_pkcs11_libraries(
            libraries,
            provider_id=provider_id,
            configured_path=configured,
        )

        for index, scored in enumerate(self._scored_libraries):
            lib = scored.library
            status = "found" if lib.exists else "install"
            badge = "recommended" if index == 0 and lib.exists else f"score {scored.score}"
            item = QListWidgetItem(f"{status} | {badge}: {lib.display_name}")
            item.setData(Qt.ItemDataRole.UserRole, lib.path)
            item.setData(Qt.ItemDataRole.UserRole + 1, lib.exists)
            item.setData(Qt.ItemDataRole.UserRole + 2, scored.score)
            item.setData(Qt.ItemDataRole.UserRole + 3, "; ".join(scored.reasons))
            self.lib_list.addItem(item)

        if self.lib_list.count():
            selected = -1
            for row in range(self.lib_list.count()):
                item = self.lib_list.item(row)
                if item and item.data(Qt.ItemDataRole.UserRole) == configured:
                    selected = row
                    break
            if selected < 0:
                for row in range(self.lib_list.count()):
                    item = self.lib_list.item(row)
                    if item and bool(item.data(Qt.ItemDataRole.UserRole + 1)):
                        selected = row
                        break
            if selected < 0:
                selected = 0
            self.lib_list.setCurrentRow(selected)

        self._set_report_from_text(self._library_summary(self._scored_libraries))
        self._update_use_enabled()

    def copy_report(self) -> None:
        text = self._current_report_text().strip()
        if not text:
            return
        QApplication.clipboard().setText(text)
        self._set_status("Diagnostic report copied.")

    def save_report(self) -> None:
        text = self._current_report_text().strip()
        if not text:
            return
        path, _selected_filter = QFileDialog.getSaveFileName(
            self,
            "Save PKCS#11 diagnostic report",
            "signpdf-pkcs11-diagnostic.txt",
            "Text files (*.txt);;All files (*)",
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
                fh.write("\n")
        except OSError as exc:
            self._set_status(f"Could not save report: {exc}")
            return
        self._set_status(f"Diagnostic report saved: {path}")

    def apply_recommended_slot(self) -> None:
        if self._last_report is None or self._last_report.recommended_slot is None:
            return
        target = self._last_report.recommended_slot
        for row in range(self.slot_list.count()):
            item = self.slot_list.item(row)
            if item and item.data(Qt.ItemDataRole.UserRole) == target:
                self.slot_list.setCurrentRow(row)
                self._set_status(f"Token slot set to {target}. Scan certificates next.")
                break
        self._update_report_actions()
        self._update_use_enabled()

    def apply_recommended_setup(self) -> None:
        if not self._select_recommended_library():
            self._set_status("No installed PKCS#11 library candidate is available.")
            return
        self.scan_slots()
        if self._last_report is None:
            return
        if self._last_report.recommended_slot is not None:
            self.apply_recommended_slot()
        selected_slot = self._current_slot()
        if selected_slot is not None and selected_slot.token_present:
            self.scan_certificates()
        else:
            self._set_status("Library selected. Insert token or choose a token-present slot, then scan certificates.")

    def show_provider_setup_assistant(self) -> None:
        guide = self._provider_setup_guide()
        self._set_report_from_text(guide)
        self.report_tabs.setCurrentWidget(self.summary_text)
        self._set_status("Provider setup guide generated.")

    def export_support_bundle(self) -> None:
        default_name = "signpdf-pkcs11-support.zip"
        path, _selected_filter = QFileDialog.getSaveFileName(
            self,
            "Export PKCS#11 support bundle",
            default_name,
            "ZIP files (*.zip);;All files (*)",
        )
        if not path:
            return
        try:
            bundle_path = create_pkcs11_support_bundle(
                path,
                self.settings,
                provider_id=self._selected_provider_id(),
                report=self._last_report,
                scored_libraries=self._scored_libraries,
            )
        except Exception as exc:
            self._set_status(f"Could not export support bundle: {exc}")
            return
        self._set_status(f"Support bundle exported: {bundle_path}")

    def scan_slots(self) -> None:
        path = self._current_library_path()
        if not path:
            return
        report = run_pkcs11_diagnostics(
            lib_path=path,
            slot_no=self._current_slot_index(default=getattr(self.settings, "pkcs11_slot", 0)),
            include_certificates=False,
            provider_id=self._selected_provider_id(),
        )
        self._last_report = report
        self._populate_slots(report)
        self._set_report(report)
        self._update_use_enabled()

    def scan_certificates(self) -> None:
        path = self._current_library_path()
        if not path:
            return
        saved_pin = ""
        try:
            saved_pin = self.parent().pkcs11.load_pin() if self.parent() is not None else ""
        except Exception:
            saved_pin = ""
        pin_dlg = PinDialog(self, saved_pin=saved_pin or "")
        if pin_dlg.exec() != QDialog.DialogCode.Accepted:
            return
        pin = pin_dlg.get_pin()
        slot_no = self._current_slot_index(default=getattr(self.settings, "pkcs11_slot", 0))
        report = run_pkcs11_diagnostics(
            lib_path=path,
            slot_no=slot_no,
            pin=pin,
            include_certificates=True,
            provider_id=self._selected_provider_id(),
        )
        self._remember_pin_after_scan(report, pin, saved_pin or "", pin_dlg.should_save())
        self._last_report = report
        self._populate_slots(report)
        self._populate_certificates(report)
        self._set_report(report)
        self._update_use_enabled()

    def _remember_pin_after_scan(
        self, report: PKCS11DiagnosticReport, pin: str, saved_pin: str, wanted: bool
    ) -> None:
        """Store the PIN only once the token accepted it.

        A wrong PIN kept in the keyring is offered again at every connection
        and uses up the attempts after which the token locks itself.
        """
        manager = getattr(self.parent(), "pkcs11", None)
        if manager is None:
            return
        from ...core.pkcs11_errors import classify_pkcs11_error

        rejected = any(
            classify_pkcs11_error(issue.detail or issue.message).category
            in ("pin_incorrect", "pin_locked")
            for issue in report.issues
        )
        try:
            if rejected or (saved_pin and not wanted):
                manager.delete_pin()
                self.settings.pin_saved = False
                self.settings.save()
            elif wanted and pin and report.certificates:
                self.settings.pin_saved = bool(manager.save_pin(pin))
                self.settings.save()
        except Exception:
            pass

    def _populate_slots(self, report: PKCS11DiagnosticReport) -> None:
        self.slot_list.clear()
        for slot in report.slots:
            self.slot_list.addItem(self._slot_item(slot))
        if self.slot_list.count():
            target = report.recommended_slot if report.recommended_slot is not None else report.configured_slot
            for row in range(self.slot_list.count()):
                item = self.slot_list.item(row)
                if item and item.data(Qt.ItemDataRole.UserRole) == target:
                    self.slot_list.setCurrentRow(row)
                    return
            self.slot_list.setCurrentRow(0)

    def _populate_certificates(self, report: PKCS11DiagnosticReport) -> None:
        self.cert_list.clear()
        for cert in report.certificates:
            label = cert.display_name
            if cert.issuer_display != "-":
                label += f" | {cert.issuer_display}"
            if cert.valid_until:
                label += f" | valid until {cert.valid_until}"
            if getattr(cert, "has_qc_statements", False):
                label += " | QCStatements"
            if getattr(cert, "key_usage", ""):
                label += f" | KU: {cert.key_usage}"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, cert)
            self.cert_list.addItem(item)
        if self.cert_list.count():
            self.cert_list.setCurrentRow(0)

    def _slot_item(self, slot: PKCS11SlotInfo) -> QListWidgetItem:
        if slot.token_present:
            label = slot.token_label or "token"
            text = f"slot {slot.slot_index}: {label}"
            if slot.token_serial:
                text += f" | serial {slot.token_serial}"
            if slot.token_model:
                text += f" | {slot.token_model}"
        else:
            text = f"slot {slot.slot_index}: empty"
        item = QListWidgetItem(text)
        item.setData(Qt.ItemDataRole.UserRole, slot.slot_index)
        item.setData(Qt.ItemDataRole.UserRole + 1, slot)
        return item

    def _on_library_changed(self, _row: int) -> None:
        self._last_report = None
        self.slot_list.clear()
        self.cert_list.clear()
        self._update_report_actions()
        self._update_use_enabled()

    def _on_slot_changed(self, _row: int) -> None:
        self.cert_list.clear()
        self._update_use_enabled()

    def _accept_selection(self) -> None:
        path = self._current_library_path()
        if not path:
            return
        slot_no = self._current_slot_index(default=getattr(self.settings, "pkcs11_slot", 0))
        self._selection = {
            "pkcs11_lib": path,
            "pkcs11_provider_id": self._selected_provider_id(),
            "pkcs11_slot": slot_no,
        }
        cert = self._current_certificate()
        if cert is not None:
            self._selection.update(
                {
                    "pkcs11_token_label": cert.token_label,
                    "pkcs11_cert_label": cert.label,
                    "pkcs11_key_label": "",
                    "pkcs11_cert_id_hex": cert.cert_id_hex,
                    "pkcs11_key_id_hex": cert.cert_id_hex,
                }
            )
        self.accept()

    def _update_use_enabled(self) -> None:
        self.btn_use.setEnabled(bool(self._current_library_path()))

    def _current_library_path(self) -> str:
        item = self.lib_list.currentItem()
        if not item:
            return ""
        return str(item.data(Qt.ItemDataRole.UserRole) or "")

    def _current_slot_index(self, *, default: int = 0) -> int:
        item = self.slot_list.currentItem()
        if item is None:
            return int(default or 0)
        value = item.data(Qt.ItemDataRole.UserRole)
        try:
            return int(value)
        except Exception:
            return int(default or 0)

    def _current_slot(self) -> Optional[PKCS11SlotInfo]:
        item = self.slot_list.currentItem()
        if item is None:
            return None
        slot = item.data(Qt.ItemDataRole.UserRole + 1)
        return slot if isinstance(slot, PKCS11SlotInfo) else None

    def _current_certificate(self) -> Optional[PKCS11CertificateInfo]:
        item = self.cert_list.currentItem()
        if item is None:
            return None
        cert = item.data(Qt.ItemDataRole.UserRole)
        return cert if isinstance(cert, PKCS11CertificateInfo) else None

    def _selected_provider_id(self) -> str:
        value = self.provider_combo.currentData()
        return str(value or "auto")

    def _select_recommended_library(self) -> bool:
        for scored in self._scored_libraries:
            if not scored.library.exists:
                continue
            for row in range(self.lib_list.count()):
                item = self.lib_list.item(row)
                if item and item.data(Qt.ItemDataRole.UserRole) == scored.library.path:
                    self.lib_list.setCurrentRow(row)
                    return True
        return bool(self._current_library_path())

    def _set_report(self, report: PKCS11DiagnosticReport) -> None:
        self.summary_text.setPlainText(report.format_summary_text())
        self.report_text.setPlainText(report.format_text())
        self._update_report_actions()

    def _set_report_from_text(self, text: str) -> None:
        self.summary_text.setPlainText(text)
        self.report_text.setPlainText(text)
        self._update_report_actions()

    def _update_report_actions(self) -> None:
        has_text = bool(self.summary_text.toPlainText().strip() or self.report_text.toPlainText().strip())
        self.btn_copy.setEnabled(has_text)
        self.btn_save.setEnabled(has_text)
        current_slot = self._current_slot_index(default=getattr(self.settings, "pkcs11_slot", 0))
        recommended = self._last_report.recommended_slot if self._last_report is not None else None
        self.btn_apply_slot.setEnabled(recommended is not None and recommended != current_slot)

    def _current_report_text(self) -> str:
        widget = self.report_tabs.currentWidget()
        if widget is self.summary_text:
            return self.summary_text.toPlainText()
        return self.report_text.toPlainText()

    def _set_status(self, text: str) -> None:
        self.status_label.setText(text)

    def _library_summary(self, libraries: List[ScoredPKCS11Library]) -> str:
        provider_id = self._selected_provider_id()
        provider = qualified_provider_by_id(provider_id)
        lines = [
            "PKCS#11 middleware discovery",
            f"Provider: {provider.name if provider is not None else 'Auto-detect'}",
            "",
        ]
        if not libraries:
            lines.append("No PKCS#11 libraries found.")
        else:
            for scored in libraries[:12]:
                lib = scored.library
                status = "FOUND" if lib.exists else "MISSING"
                reasons = ", ".join(scored.reasons[:3])
                lines.append(f"- {status} | score {scored.score}: {lib.display_name} ({lib.source})")
                if reasons:
                    lines.append(f"  why: {reasons}")
        lines.extend(
            [
                "",
                "Qualified provider support profiles:",
            ]
        )
        provider_rows = [provider] if provider is not None else list(iter_qualified_provider_profiles())[:8]
        for profile in provider_rows:
            if profile is None:
                continue
            middleware = ", ".join(profile.middleware_profile_ids) or "-"
            products = ", ".join(profile.token_products) or "-"
            slots = ", ".join(str(slot) for slot in profile.preferred_slots) or "auto"
            lines.append(f"- {profile.name}: tokens={products}; middleware={middleware}; slots={slots}")
            for url in profile.support_urls[:2]:
                lines.append(f"  support: {url}")
            notes = [*profile.quirks, *profile.notes]
            if notes:
                lines.append(f"  note: {notes[0]}")
        for scored in libraries:
            if scored.library.exists:
                break
        else:
            lines.extend(
                [
                    "",
                    "No library was found on disk. Install the vendor middleware above, then refresh.",
                ]
            )
        lines.extend(
            [
                "",
                "Next step: choose a found library and scan slots.",
                "If nothing is found, install the token vendor middleware and refresh.",
            ]
        )
        return "\n".join(lines)

    def _provider_setup_guide(self) -> str:
        provider_id = self._selected_provider_id()
        provider = qualified_provider_by_id(provider_id)
        lines = ["Provider setup assistant", ""]
        if provider is None:
            lines.extend(
                [
                    "Provider: Auto-detect",
                    "Select the qualified provider first to get provider-specific middleware hints.",
                ]
            )
        else:
            lines.extend(
                [
                    f"Provider: {provider.name} ({provider.country})",
                    f"Token products: {', '.join(provider.token_products) or '-'}",
                    f"Middleware profiles: {', '.join(provider.middleware_profile_ids) or '-'}",
                    f"Preferred slots: {', '.join(str(slot) for slot in provider.preferred_slots) or 'auto'}",
                ]
            )
            notes = [*provider.quirks, *provider.notes]
            if notes:
                lines.extend(["", "Provider notes:"])
                lines.extend(f"- {note}" for note in notes)
            if provider.support_urls:
                lines.extend(["", "Support links:"])
                lines.extend(f"- {url}" for url in provider.support_urls)

        found = [scored for scored in self._scored_libraries if scored.library.exists]
        lines.extend(["", "Installed middleware candidates:"])
        if found:
            for scored in found[:8]:
                lines.append(f"- score {scored.score}: {scored.library.display_name}")
                if scored.reasons:
                    lines.append(f"  why: {', '.join(scored.reasons[:4])}")
        else:
            lines.append("- none found on disk")
        lines.extend(
            [
                "",
                "Recommended flow:",
                "1. Install the provider/vendor middleware if no candidate is found.",
                "2. Refresh libraries after installation.",
                "3. Scan slots; if slot 0 is empty, use the recommended token-present slot.",
                "4. Scan certificates with the PIN and save the selected certificate/key ID.",
                "5. Export a support bundle if the token still cannot be detected.",
            ]
        )
        return "\n".join(lines)

    def _section(self, title: str, child: QWidget) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        label = QLabel(title)
        label.setStyleSheet(
            f"font-weight: 700; color: {self._colors['text-primary']}; padding-bottom: 4px;"
        )
        lay.addWidget(label)
        lay.addWidget(child, 1)
        return box

    def _button_qss(self, role: str) -> str:
        c = self._colors
        r = RADIUS["sm"]
        if role == "primary":
            return (
                f"QPushButton {{ background: {c['primary-500']}; color: {c['text-on-primary']}; "
                f"border: none; border-radius: {r}px; padding: 0 14px; font-weight: 700; }}"
                f"QPushButton:hover {{ background: {c['primary-600']}; }}"
                f"QPushButton:pressed {{ background: {c['primary-700']}; }}"
                f"QPushButton:disabled {{ background: {c['surface-tertiary']}; color: {c['text-tertiary']}; }}"
            )
        return (
            f"QPushButton {{ background: {c['ghost-button-bg']}; color: {c['ghost-button-text']}; "
            f"border: 1px solid {c['ghost-button-border']}; border-radius: {r}px; "
            f"padding: 0 12px; font-weight: 650; }}"
            f"QPushButton:hover {{ background: {c['ghost-button-hover']}; }}"
        )

    def _list_qss(self) -> str:
        c = self._colors
        r = RADIUS["sm"]
        return (
            f"QListWidget {{ background: {c['surface-primary']}; color: {c['text-primary']}; "
            f"border: 1px solid {c['border-default']}; border-radius: {r}px; padding: 6px; }}"
            f"QListWidget::item {{ padding: 7px 8px; border-radius: {r}px; }}"
            f"QListWidget::item:selected {{ background: {c['primary-500']}; color: {c['text-on-primary']}; }}"
        )

    def _combo_qss(self) -> str:
        c = self._colors
        r = RADIUS["sm"]
        return (
            f"QComboBox {{ background: {c['surface-primary']}; color: {c['text-primary']}; "
            f"border: 1px solid {c['border-default']}; border-radius: {r}px; "
            f"padding: 0 10px; min-height: {BTN_H_SECONDARY}px; }}"
            f"QComboBox::drop-down {{ border-left: 1px solid {c['border-default']}; width: 24px; }}"
            f"QComboBox QAbstractItemView {{ background: {c['surface-primary']}; "
            f"color: {c['text-primary']}; selection-background-color: {c['primary-500']}; }}"
        )

    def _tabs_qss(self) -> str:
        c = self._colors
        r = RADIUS["sm"]
        return (
            f"QTabWidget::pane {{ border: 1px solid {c['border-default']}; border-radius: {r}px; }}"
            f"QTabBar::tab {{ background: {c['surface-tertiary']}; color: {c['text-secondary']}; "
            f"padding: 7px 12px; border-top-left-radius: {r}px; border-top-right-radius: {r}px; }}"
            f"QTabBar::tab:selected {{ background: {c['primary-500']}; color: {c['text-on-primary']}; }}"
        )

    def _report_qss(self) -> str:
        c = self._colors
        r = RADIUS["sm"]
        return (
            f"QPlainTextEdit {{ background: {c['surface-secondary']}; color: {c['text-primary']}; "
            f"border: 1px solid {c['border-default']}; border-radius: {r}px; "
            f"padding: 8px; font-family: Menlo, Consolas, monospace; font-size: 12px; }}"
        )
