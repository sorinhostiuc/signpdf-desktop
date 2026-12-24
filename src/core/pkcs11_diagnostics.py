"""PKCS#11 diagnostics for setup and support workflows."""
from __future__ import annotations

import os
import platform
from dataclasses import dataclass, field
from typing import Iterable, List, Optional

from .pkcs11_catalog import (
    DiscoveredPKCS11Library,
    discover_pkcs11_libraries,
    provider_preferred_slots,
    provider_quirks,
    qualified_provider_by_id,
)
from .pkcs11_manager import PKCS11CertificateInfo, PKCS11Manager, PKCS11SlotInfo


@dataclass
class PKCS11DiagnosticIssue:
    severity: str
    message: str
    detail: str = ""


@dataclass
class PKCS11DiagnosticReport:
    configured_library: str = ""
    active_library: str = ""
    configured_slot: int = 0
    provider_id: str = "auto"
    provider_name: str = ""
    preferred_slots: List[int] = field(default_factory=list)
    provider_notes: List[str] = field(default_factory=list)
    os_name: str = ""
    arch: str = ""
    discovered_libraries: List[DiscoveredPKCS11Library] = field(default_factory=list)
    slots: List[PKCS11SlotInfo] = field(default_factory=list)
    certificates: List[PKCS11CertificateInfo] = field(default_factory=list)
    issues: List[PKCS11DiagnosticIssue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(issue.severity == "error" for issue in self.issues)

    @property
    def configured_slot_info(self) -> Optional[PKCS11SlotInfo]:
        for slot in self.slots:
            if slot.slot_index == self.configured_slot:
                return slot
        return None

    def add_issue(self, severity: str, message: str, detail: str = "") -> None:
        self.issues.append(PKCS11DiagnosticIssue(severity, message, detail))

    @property
    def recommended_slot(self) -> Optional[int]:
        """Return a better slot choice when the configured slot is empty."""
        current = self.configured_slot_info
        if current is not None and current.token_present:
            return None
        for preferred in self.preferred_slots:
            for slot in self.slots:
                if slot.slot_index == preferred and slot.token_present and slot.slot_index != self.configured_slot:
                    return slot.slot_index
        for slot in self.slots:
            if slot.token_present and slot.slot_index != self.configured_slot:
                return slot.slot_index
        return None

    def recommendations(self) -> List[str]:
        """Human-readable next actions derived from the diagnostic result."""
        recs: List[str] = []
        if not self.active_library:
            recs.append(
                "Install the token vendor middleware, then refresh libraries. "
                "If the driver is already installed, select the PKCS#11 library manually."
            )
        elif self.active_library and not self.slots:
            recs.append(
                "The library was detected but exposed no slots. Reinstall the driver, "
                "check OS architecture compatibility, or try the vendor-specific module."
            )
        if self.recommended_slot is not None:
            recs.append(
                f"Set Token slot to {self.recommended_slot}; the configured slot "
                f"{self.configured_slot} does not contain a token."
            )
        selected_slot = self.configured_slot_info
        if selected_slot is not None and selected_slot.token_present and not self.certificates:
            if any("certificates could not be listed" in issue.message.lower() for issue in self.issues):
                recs.append(
                    "The token is present, but certificate listing failed. Recheck the PIN, "
                    "close other apps using the token, and scan certificates again."
                )
            elif any("no certificate object" in issue.message.lower() for issue in self.issues):
                recs.append(
                    "The token is present but no certificate object was exposed. Try another slot "
                    "or select certificate/key labels manually if the driver hides objects."
                )
        if any("does not exist" in issue.message.lower() for issue in self.issues):
            recs.append("Select an existing PKCS#11 library path or reinstall the token middleware.")
        if any("could not load" in issue.message.lower() for issue in self.issues):
            recs.append(
                "The library exists but could not be loaded. Check whether the app and driver "
                "have matching architecture and whether macOS/Windows blocked the driver."
            )
        if self.provider_notes:
            recs.append(f"Provider hint: {self.provider_notes[0]}")
        return _dedupe_text(recs)

    def summary(self) -> str:
        if self.issues:
            first_error = next((i for i in self.issues if i.severity == "error"), None)
            first_warning = next((i for i in self.issues if i.severity == "warning"), None)
            issue = first_error or first_warning
            if issue:
                return issue.message
        if self.certificates:
            return f"{len(self.certificates)} certificate(s) found on selected slot"
        if self.configured_slot_info and self.configured_slot_info.token_present:
            return "Token detected on selected slot"
        if self.slots:
            return f"{len(self.slots)} PKCS#11 slot(s) detected"
        if self.active_library:
            return "PKCS#11 library detected"
        return "No PKCS#11 library detected"

    def format_text(self) -> str:
        lines = [
            "SignPDF PKCS#11 diagnostic report",
            f"OS: {self.os_name or '-'} ({self.arch or '-'})",
            f"Qualified provider: {self.provider_name or self.provider_id or '-'}",
            f"Configured library: {self.configured_library or '-'}",
            f"Active library: {self.active_library or '-'}",
            f"Configured slot: {self.configured_slot}",
            "",
            "Discovered libraries:",
        ]
        if self.discovered_libraries:
            for item in self.discovered_libraries:
                status = "found" if item.exists else "missing"
                name = f"{item.profile_name} " if item.profile_name else ""
                lines.append(f"  - [{status}] {name}{item.path} ({item.source})")
        else:
            lines.append("  - none")

        lines.append("")
        lines.append("Slots:")
        if self.slots:
            for slot in self.slots:
                token = "token present" if slot.token_present else "empty"
                label = slot.token_label or "-"
                serial = slot.token_serial or "-"
                model = slot.token_model or "-"
                lines.append(
                    f"  - index={slot.slot_index}, id={slot.slot_id}, {token}, "
                    f"label={label}, serial={serial}, model={model}"
                )
        else:
            lines.append("  - none")

        lines.append("")
        lines.append("Certificates:")
        if self.certificates:
            for cert in self.certificates:
                extras = []
                if getattr(cert, "has_qc_statements", False):
                    extras.append("QCStatements")
                if getattr(cert, "key_usage", ""):
                    extras.append(f"key_usage={cert.key_usage}")
                lines.append(
                    f"  - {cert.display_name} | issuer={cert.issuer_display} | "
                    f"label={cert.label or '-'} | id={cert.cert_id_hex or '-'} | "
                    f"valid_until={cert.valid_until or '-'}"
                    + (f" | {'; '.join(extras)}" if extras else "")
                )
        else:
            lines.append("  - none")

        lines.append("")
        lines.append("Issues:")
        if self.issues:
            for issue in self.issues:
                suffix = f" ({issue.detail})" if issue.detail else ""
                lines.append(f"  - {issue.severity.upper()}: {issue.message}{suffix}")
        else:
            lines.append("  - none")

        lines.append("")
        lines.append("Recommendations:")
        recs = self.recommendations()
        if recs:
            for rec in recs:
                lines.append(f"  - {rec}")
        else:
            lines.append("  - none")
        if self.preferred_slots:
            lines.append("")
            lines.append("Provider slot preference:")
            lines.append(f"  - {', '.join(str(slot) for slot in self.preferred_slots)}")
        if self.provider_notes:
            lines.append("")
            lines.append("Provider notes:")
            for note in self.provider_notes:
                lines.append(f"  - {note}")
        return "\n".join(lines)

    def format_summary_text(self) -> str:
        lines = [
            "PKCS#11 setup summary",
            f"Status: {self.summary()}",
            f"Provider: {self.provider_name or 'Auto-detect'}",
            f"Library: {self.active_library or self.configured_library or '-'}",
            f"Slot: {self.configured_slot}",
        ]
        if self.recommended_slot is not None:
            lines.append(f"Recommended slot: {self.recommended_slot}")
        if self.certificates:
            lines.append(f"Certificates: {len(self.certificates)} found")
        elif self.configured_slot_info and self.configured_slot_info.token_present:
            lines.append("Certificates: scan with PIN to list certificate objects")

        recs = self.recommendations()
        if recs:
            lines.extend(["", "Next actions:"])
            lines.extend(f"- {rec}" for rec in recs[:5])
        if self.provider_notes:
            lines.extend(["", "Provider notes:"])
            lines.extend(f"- {note}" for note in self.provider_notes[:4])
        return "\n".join(lines)


def run_pkcs11_diagnostics(
    *,
    lib_path: str = "",
    slot_no: int = 0,
    pin: str = "",
    include_certificates: bool = False,
    extra_paths: Optional[Iterable[str]] = None,
    provider_id: str = "auto",
) -> PKCS11DiagnosticReport:
    """Run a safe PKCS#11 diagnostic pass.

    The PIN is only passed to python-pkcs11 in-process for certificate
    enumeration. It is never included in the report.
    """
    configured = (lib_path or "").strip()
    provider = qualified_provider_by_id(provider_id) if provider_id and provider_id != "auto" else None
    report = PKCS11DiagnosticReport(
        configured_library=configured,
        configured_slot=max(0, int(slot_no or 0)),
        provider_id=provider.provider_id if provider is not None else "auto",
        provider_name=provider.name if provider is not None else "",
        preferred_slots=provider_preferred_slots(provider_id),
        provider_notes=provider_quirks(provider_id),
        os_name=f"{platform.system()} {platform.release()}",
        arch=platform.machine(),
    )

    paths = []
    if configured:
        paths.append(configured)
    paths.extend(extra_paths or [])
    report.discovered_libraries = discover_pkcs11_libraries(paths)

    active = _choose_active_library(configured, report.discovered_libraries)
    report.active_library = active
    if not active:
        report.add_issue(
            "error",
            "No PKCS#11 library found",
            "Install the token middleware or select the vendor PKCS#11 library manually.",
        )
        return report
    if not os.path.isfile(active):
        report.add_issue("error", "Configured PKCS#11 library does not exist", active)
        return report

    try:
        report.slots = PKCS11Manager.list_slots(active)
    except Exception as exc:
        report.add_issue("error", "Could not load or inspect PKCS#11 library", _safe_error(exc))
        return report

    if not report.slots:
        report.add_issue("error", "PKCS#11 library loaded but returned no slots")
        return report

    if report.configured_slot >= len(report.slots):
        available = ", ".join(str(slot.slot_index) for slot in report.slots)
        report.add_issue(
            "error",
            "Configured slot index is outside the detected slot range",
            f"configured={report.configured_slot}; available={available}",
        )
        return report

    selected_slot = report.configured_slot_info
    if selected_slot is None:
        report.add_issue("error", "Selected slot could not be read")
        return report
    if not selected_slot.token_present:
        token_slots = [str(slot.slot_index) for slot in report.slots if slot.token_present]
        detail = f"slots with token: {', '.join(token_slots)}" if token_slots else "no token-present slots"
        report.add_issue("warning", "No token detected in selected slot", detail)
        return report

    if include_certificates:
        try:
            report.certificates = PKCS11Manager.list_certificates(active, pin=pin, slot_no=report.configured_slot)
        except Exception as exc:
            report.add_issue(
                "warning",
                "Token detected, but certificates could not be listed",
                _safe_error(exc),
            )
            return report
        if not report.certificates:
            report.add_issue("warning", "Token detected, but no certificate object was found")

    return report


def _choose_active_library(configured: str, discovered: List[DiscoveredPKCS11Library]) -> str:
    if configured:
        return configured
    for item in discovered:
        if item.exists:
            return item.path
    return ""


def _safe_error(exc: Exception) -> str:
    text = str(exc).strip()
    return text or type(exc).__name__


def _dedupe_text(items: Iterable[str]) -> List[str]:
    out: List[str] = []
    seen = set()
    for item in items:
        key = item.strip()
        if key and key not in seen:
            out.append(key)
            seen.add(key)
    return out
