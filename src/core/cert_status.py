"""Certificate status helpers for signing-source UI and preflight checks."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, List, Optional

from cryptography import x509 as crypto_x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import ExtendedKeyUsageOID, ExtensionOID, NameOID

from .ca_chain import cert_fingerprint_sha256, is_self_signed_certificate

log = logging.getLogger(__name__)

QC_STATEMENTS_OID = "1.3.6.1.5.5.7.1.3"


@dataclass
class CertificateStatus:
    source: str = ""
    available: bool = False
    label: str = ""
    subject_cn: str = ""
    subject_org: str = ""
    issuer_cn: str = ""
    issuer_org: str = ""
    issuer_country: str = ""
    serial_hex: str = ""
    valid_from: str = ""
    valid_until: str = ""
    fingerprint_sha256: str = ""
    self_signed: Optional[bool] = None
    has_qc_statements: bool = False
    is_expired: bool = False
    not_yet_valid: bool = False
    validity_unknown: bool = False
    has_digital_signature_usage: Optional[bool] = None
    has_content_commitment_usage: Optional[bool] = None
    key_usage: str = ""
    extended_key_usage: str = ""
    qualified_findings: List[str] = field(default_factory=list)
    classification: str = "unknown"
    qes_status: str = "not_checked"
    trusted_list_status: str = "not_checked"
    trusted_list_country: str = ""
    trusted_list_provider: str = ""
    trusted_list_service: str = ""
    trusted_list_service_type: str = ""
    trusted_list_service_status: str = ""
    trusted_list_checked_at: str = ""
    trusted_list_message: str = ""
    trusted_list_source_security: str = ""
    trusted_list_lotl_signature_status: str = ""
    trusted_list_tsl_signature_status: str = ""
    trusted_list_xml_signature_fallback_used: bool = False
    warning: str = ""
    error: str = ""

    @property
    def display_name(self) -> str:
        return self.subject_cn or self.subject_org or self.label or "Unknown certificate"

    @property
    def issuer_display(self) -> str:
        if self.issuer_cn and self.issuer_org:
            return f"{self.issuer_cn} ({self.issuer_org})"
        return self.issuer_cn or self.issuer_org or "-"

    def compact_summary(self) -> str:
        if not self.available:
            return self.warning or self.error or "No certificate active"
        parts = [self.source_label(), self.display_name]
        if self.issuer_display != "-":
            parts.append(f"Issuer: {self.issuer_display}")
        if self.valid_until:
            parts.append(f"valid until {self.valid_until}")
        parts.append(self.classification_label())
        return " | ".join(part for part in parts if part)

    def detail_summary(self) -> str:
        if not self.available:
            return self.warning or self.error or "No certificate active"
        parts = [
            f"Source: {self.source_label()}",
            f"Subject: {self.display_name}",
            f"Issuer: {self.issuer_display}",
        ]
        if self.serial_hex:
            parts.append(f"Serial: {self.serial_hex}")
        if self.valid_from or self.valid_until:
            parts.append(f"Validity: {self.valid_from or '-'} - {self.valid_until or '-'}")
        if self.fingerprint_sha256:
            parts.append(f"SHA-256: {self.fingerprint_sha256}")
        parts.append(f"Status: {self.classification_label()}")
        if self.has_qc_statements:
            parts.append("QCStatements: present")
        if self.key_usage:
            parts.append(f"Key usage: {self.key_usage}")
        if self.extended_key_usage:
            parts.append(f"Extended key usage: {self.extended_key_usage}")
        if self.trusted_list_status != "not_checked":
            parts.append(f"EU Trusted List: {self.trusted_list_label()}")
            if self.trusted_list_source_security:
                parts.append(f"Trusted-list source security: {self.trusted_list_source_security}")
        if self.qualified_findings:
            parts.append("Qualified-signing checks:")
            parts.extend(f"- {finding}" for finding in self.qualified_findings)
        if self.qes_status == "not_checked":
            parts.append("QES: not verified against EU Trusted Lists")
        else:
            parts.append(f"QES: {self.qes_status}")
        if self.warning:
            parts.append(f"Warning: {self.warning}")
        return "\n".join(parts)

    def source_label(self) -> str:
        return {
            "pkcs11": "Token",
            "p12": "Digital",
            "cloud": "Cloud certificate",
            "visual_only": "Visual only",
        }.get(self.source, self.source or "Certificate")

    def classification_label(self) -> str:
        return {
            "qualified_candidate": "qualified candidate; EUTL not checked",
            "qualified_eutl": "qualified certificate issuer verified in EU Trusted Lists",
            "ca_issued": "CA-issued; qualified status unknown",
            "self_signed": "self-signed",
            "invalid_time": "certificate not currently valid",
            "wrong_key_usage": "certificate key usage is not suitable for PDF signing",
            "locked": "certificate locked; enter password to inspect",
            "cloud_unimplemented": "cloud signing not implemented",
            "visual_only": "no cryptographic certificate",
            "unknown": "certificate status unknown",
        }.get(self.classification, self.classification)

    def qualified_blockers(self, *, strict_qes: bool = False) -> List[str]:
        """Return reasons that block a strict/qualified signing workflow."""
        blockers: List[str] = []
        if self.classification == "locked":
            blockers.append("The active certificate cannot be inspected.")
            return blockers
        if not self.available:
            blockers.append(self.warning or self.error or "No certificate is available.")
            return blockers
        if self.source == "visual_only":
            blockers.append("Visual-only signing has no cryptographic certificate.")
        if self.classification == "cloud_unimplemented":
            blockers.append("Cloud/CSC signing is not connected to the PDF signing engine.")
        if self.self_signed:
            blockers.append(f"The active certificate is self-signed: {self.display_name}.")
        if self.is_expired:
            blockers.append(f"The active certificate expired on {self.valid_until or 'an unknown date'}.")
        if self.not_yet_valid:
            blockers.append(f"The active certificate is not valid before {self.valid_from or 'an unknown date'}.")
        if self.classification == "wrong_key_usage":
            blockers.append("The certificate key usage does not allow document signing.")
        if strict_qes:
            if self.source != "pkcs11":
                blockers.append("Qualified-strict mode requires a local token/PKCS#11 certificate.")
            if self.qes_status == "qualified":
                pass
            elif self.trusted_list_status in {"not_qualified", "error"}:
                blockers.append(
                    self.trusted_list_message
                    or "EU Trusted List validation did not confirm qualified certificate status."
                )
            elif self.classification != "qualified_candidate":
                blockers.append(
                    "Qualified status cannot be confirmed: QCStatements are missing "
                    "or EU Trusted List validation is not implemented."
                )
            else:
                blockers.append("EU Trusted List validation has not confirmed qualified certificate status.")
        return _dedupe_text(blockers)

    def trusted_list_label(self) -> str:
        if self.trusted_list_status == "qualified":
            service = self.trusted_list_service or "matched CA/QC service"
            provider = self.trusted_list_provider or "trusted provider"
            country = f" ({self.trusted_list_country})" if self.trusted_list_country else ""
            return f"qualified issuer verified: {provider} / {service}{country}"
        if self.trusted_list_status == "not_qualified":
            return self.trusted_list_message or "not listed as a qualified issuer"
        if self.trusted_list_status == "error":
            return self.trusted_list_message or "validation error"
        return self.trusted_list_message or "not checked"

    def apply_trusted_list_result(self, result: Any) -> None:
        self.trusted_list_status = getattr(result, "status", "unknown") or "unknown"
        self.trusted_list_country = getattr(result, "country", "") or ""
        self.trusted_list_provider = getattr(result, "provider_name", "") or ""
        self.trusted_list_service = getattr(result, "service_name", "") or ""
        self.trusted_list_service_type = getattr(result, "service_type", "") or ""
        self.trusted_list_service_status = getattr(result, "service_status", "") or ""
        self.trusted_list_checked_at = getattr(result, "checked_at", "") or ""
        self.trusted_list_message = getattr(result, "message", "") or ""
        self.trusted_list_source_security = getattr(result, "source_security", "") or ""
        self.trusted_list_lotl_signature_status = getattr(result, "lotl_signature_status", "") or ""
        self.trusted_list_tsl_signature_status = getattr(result, "tsl_signature_status", "") or ""
        self.trusted_list_xml_signature_fallback_used = bool(
            getattr(result, "xml_signature_fallback_used", False)
        )
        for warning in getattr(result, "warnings", []) or []:
            if warning:
                self.qualified_findings.append(warning)
        if self.trusted_list_status == "qualified":
            self.qes_status = "qualified"
            self.classification = "qualified_eutl"
            self.warning = ""
            finding = self.trusted_list_label()
            if finding:
                self.qualified_findings.append(finding)
        elif self.trusted_list_status == "not_qualified":
            self.qes_status = "not_qualified"
            if self.trusted_list_message:
                self.qualified_findings.append(self.trusted_list_message)
        elif self.trusted_list_status == "error":
            self.qes_status = "unknown"
            if self.trusted_list_message:
                self.qualified_findings.append(self.trusted_list_message)


def inspect_signer_certificate(source: str, signer_obj: Any) -> CertificateStatus:
    """Inspect a pyHanko signer certificate (PKCS#11 or P12 signer)."""
    status = CertificateStatus(source=source, available=False)
    cert = getattr(signer_obj, "signing_cert", None)
    if cert is None:
        status.error = "No signing certificate exposed by signer."
        return status
    try:
        status.available = True
        _fill_from_asn1_cert(status, cert)
        _classify_status(status)
        return status
    except Exception as exc:
        log.debug("Could not inspect signer certificate: %s", exc)
        status.error = str(exc)
        return status


def inspect_p12_certificate(p12_path: str, passphrase: str = "") -> CertificateStatus:
    """Inspect a P12/PFX file without exposing private key material."""
    status = CertificateStatus(source="p12", label=Path(p12_path).name if p12_path else "")
    if not p12_path:
        status.warning = "No digital certificate selected."
        return status
    if not Path(p12_path).is_file():
        status.error = f"Digital certificate file not found: {p12_path}"
        return status
    try:
        p12_data = Path(p12_path).read_bytes()
        pwd = passphrase.encode("utf-8") if passphrase else None
        _key, cert, _chain = pkcs12.load_key_and_certificates(p12_data, pwd)
    except Exception as exc:
        status.classification = "locked"
        status.warning = "Certificate metadata is locked until the digital certificate password is available."
        status.error = str(exc)
        return status
    if cert is None:
        status.error = "Digital certificate file does not contain a signing certificate."
        return status

    status.available = True
    _fill_from_crypto_cert(status, cert)
    _classify_status(status)
    return status


def inspect_cloud_certificate(cloud_cert: Any, implemented: bool = False) -> CertificateStatus:
    """Inspect metadata returned by a remote/cloud signing provider."""
    status = CertificateStatus(source="cloud", available=cloud_cert is not None)
    if cloud_cert is None:
        status.warning = "No cloud certificate selected."
        return status
    status.label = getattr(cloud_cert, "name", "") or ""
    status.subject_cn = status.label
    status.issuer_cn = getattr(cloud_cert, "issuer", "") or ""
    status.serial_hex = getattr(cloud_cert, "serial", "") or ""
    status.valid_from = getattr(cloud_cert, "valid_from", "") or ""
    status.valid_until = getattr(cloud_cert, "valid_to", "") or ""
    status.classification = "unknown" if implemented else "cloud_unimplemented"
    status.warning = "" if implemented else "Cloud/CSC certificate is selected, but PDF signing is not implemented."
    return status


def _fill_from_crypto_cert(status: CertificateStatus, cert: crypto_x509.Certificate) -> None:
    status.subject_cn = _crypto_name_attr(cert.subject, NameOID.COMMON_NAME)
    status.subject_org = _crypto_name_attr(cert.subject, NameOID.ORGANIZATION_NAME)
    status.issuer_cn = _crypto_name_attr(cert.issuer, NameOID.COMMON_NAME)
    status.issuer_org = _crypto_name_attr(cert.issuer, NameOID.ORGANIZATION_NAME)
    status.issuer_country = _crypto_name_attr(cert.issuer, NameOID.COUNTRY_NAME)
    status.serial_hex = format(cert.serial_number, "X")
    status.valid_from = _format_dt(cert.not_valid_before_utc)
    status.valid_until = _format_dt(cert.not_valid_after_utc)
    _fill_validity_flags(status, cert.not_valid_before_utc, cert.not_valid_after_utc)
    status.fingerprint_sha256 = cert.fingerprint(hashes.SHA256()).hex(":").upper()
    status.self_signed = cert.subject == cert.issuer
    status.has_qc_statements = any(
        ext.oid.dotted_string == QC_STATEMENTS_OID for ext in cert.extensions
    )
    _fill_crypto_usages(status, cert)


def _fill_from_asn1_cert(status: CertificateStatus, cert: Any) -> None:
    status.subject_cn = _asn1_name_attr(cert.subject, "common_name")
    status.subject_org = _asn1_name_attr(cert.subject, "organization_name")
    status.issuer_cn = _asn1_name_attr(cert.issuer, "common_name")
    status.issuer_org = _asn1_name_attr(cert.issuer, "organization_name")
    status.issuer_country = _asn1_name_attr(cert.issuer, "country_name")
    status.serial_hex = format(int(cert.serial_number), "X")
    status.fingerprint_sha256 = cert_fingerprint_sha256(cert)
    status.self_signed = is_self_signed_certificate(cert)
    try:
        validity = cert["tbs_certificate"]["validity"]
        not_before = validity["not_before"].native
        not_after = validity["not_after"].native
        status.valid_from = _format_dt(not_before)
        status.valid_until = _format_dt(not_after)
        _fill_validity_flags(status, not_before, not_after)
    except Exception:
        pass
    status.has_qc_statements = _asn1_has_qc_statements(cert)
    _fill_asn1_usages(status, cert)


def _classify_status(status: CertificateStatus) -> None:
    status.qualified_findings = _qualified_findings(status)
    if status.is_expired or status.not_yet_valid:
        status.classification = "invalid_time"
        status.warning = "Certificate is not currently valid."
        return
    if status.validity_unknown:
        status.classification = "invalid_time"
        status.warning = "Certificate validity period could not be determined."
        return
    if _has_explicit_bad_signing_usage(status):
        status.classification = "wrong_key_usage"
        status.warning = "Certificate key usage does not allow PDF/document signing."
        return
    if status.self_signed:
        status.classification = "self_signed"
        status.warning = "Self-signed certificate. This is not suitable for a qualified-signing workflow."
        return
    if status.has_qc_statements and status.source in ("pkcs11", "cloud"):
        status.classification = "qualified_candidate"
        status.warning = "QCStatements are present, but EU Trusted List status is not checked."
        return
    if status.source == "pkcs11":
        status.classification = "ca_issued"
        status.warning = "Token certificate is CA-issued, but qualified status is not checked."
        return
    if status.source == "p12":
        status.classification = "ca_issued"
        status.warning = "Digital certificate is CA-issued; qualified status is unknown."
        return
    status.classification = "unknown"


def _fill_validity_flags(status: CertificateStatus, not_before: Any, not_after: Any) -> None:
    now = datetime.now(timezone.utc)
    try:
        nb = _ensure_aware_datetime(not_before)
        na = _ensure_aware_datetime(not_after)
    except Exception as exc:
        # Could not parse the validity dates — don't leave is_expired=False,
        # which would silently present an unparseable cert as "currently valid".
        log.debug("Could not parse certificate validity dates: %s", exc)
        status.validity_unknown = True
        return
    status.not_yet_valid = nb is not None and now < nb
    status.is_expired = na is not None and now > na
    if nb is None and na is None:
        status.validity_unknown = True


def _fill_crypto_usages(status: CertificateStatus, cert: crypto_x509.Certificate) -> None:
    try:
        key_usage = cert.extensions.get_extension_for_oid(ExtensionOID.KEY_USAGE).value
        status.has_digital_signature_usage = bool(key_usage.digital_signature)
        status.has_content_commitment_usage = bool(key_usage.content_commitment)
        names = []
        if key_usage.digital_signature:
            names.append("digitalSignature")
        if key_usage.content_commitment:
            names.append("contentCommitment/nonRepudiation")
        if key_usage.key_encipherment:
            names.append("keyEncipherment")
        status.key_usage = ", ".join(names) or "present, no signing usage"
    except crypto_x509.ExtensionNotFound:
        pass
    except Exception as exc:
        log.debug("Could not inspect key usage: %s", exc)

    try:
        eku = cert.extensions.get_extension_for_oid(ExtensionOID.EXTENDED_KEY_USAGE).value
        labels = []
        for oid in eku:
            if oid == ExtendedKeyUsageOID.EMAIL_PROTECTION:
                labels.append("emailProtection")
            else:
                labels.append(oid.dotted_string)
        status.extended_key_usage = ", ".join(labels)
    except crypto_x509.ExtensionNotFound:
        pass
    except Exception as exc:
        log.debug("Could not inspect extended key usage: %s", exc)


def _fill_asn1_usages(status: CertificateStatus, cert: Any) -> None:
    key_usage = _asn1_extension_native(cert, "key_usage")
    if key_usage is not None:
        values = _normalise_usage_values(key_usage)
        status.has_digital_signature_usage = "digital_signature" in values
        status.has_content_commitment_usage = bool(
            {"non_repudiation", "content_commitment"} & values
        )
        status.key_usage = ", ".join(sorted(values)) or "present, no signing usage"

    eku = _asn1_extension_native(cert, "extended_key_usage")
    if eku is not None:
        values = _normalise_usage_values(eku)
        status.extended_key_usage = ", ".join(sorted(values))


def _asn1_extension_native(cert: Any, native_name: str) -> Any:
    try:
        for ext in cert["tbs_certificate"]["extensions"]:
            oid = ext["extn_id"]
            if oid.native == native_name or getattr(oid, "dotted", "") == native_name:
                return ext["extn_value"].native
    except Exception:
        return None
    return None


def _normalise_usage_values(value: Any) -> set[str]:
    if isinstance(value, dict):
        raw_values = [key for key, enabled in value.items() if enabled]
    elif isinstance(value, (set, list, tuple)):
        raw_values = list(value)
    else:
        raw_values = [value]
    out = set()
    for item in raw_values:
        text = str(item or "").strip().lower().replace("-", "_").replace(" ", "_")
        if text:
            out.add(text)
    return out


def _has_explicit_bad_signing_usage(status: CertificateStatus) -> bool:
    if status.has_digital_signature_usage is False and status.has_content_commitment_usage is False:
        return True
    return False


def _qualified_findings(status: CertificateStatus) -> List[str]:
    findings: List[str] = []
    if status.has_qc_statements:
        findings.append("QCStatements extension present.")
    else:
        findings.append("QCStatements extension not detected.")
    if status.source == "pkcs11":
        findings.append("Certificate source is a local token/PKCS#11 signer.")
    elif status.source == "p12":
        findings.append("Certificate source is P12/PFX; this is not treated as a local QSCD token.")
    if status.has_digital_signature_usage is True or status.has_content_commitment_usage is True:
        findings.append("Key usage allows digital signature/content commitment.")
    elif status.has_digital_signature_usage is False and status.has_content_commitment_usage is False:
        findings.append("Key usage does not allow digital signature/content commitment.")
    if status.is_expired:
        findings.append("Certificate is expired.")
    if status.not_yet_valid:
        findings.append("Certificate is not yet valid.")
    return _dedupe_text(findings)


def _ensure_aware_datetime(value: Any) -> Optional[datetime]:
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _crypto_name_attr(name: crypto_x509.Name, oid: crypto_x509.ObjectIdentifier) -> str:
    try:
        attrs = name.get_attributes_for_oid(oid)
        return attrs[0].value if attrs else ""
    except Exception:
        return ""


def _asn1_name_attr(name: Any, key: str) -> str:
    try:
        native = name.native or {}
        value = native.get(key, "")
        if isinstance(value, (list, tuple)):
            return ", ".join(str(v) for v in value if v)
        return str(value or "")
    except Exception:
        return ""


def _asn1_has_qc_statements(cert: Any) -> bool:
    try:
        for ext in cert["tbs_certificate"]["extensions"]:
            oid = ext["extn_id"]
            if getattr(oid, "dotted", "") == QC_STATEMENTS_OID or oid.native == "qc_statements":
                return True
    except Exception:
        return False
    return False


def _format_dt(value: Any) -> str:
    if isinstance(value, datetime):
        return value.strftime("%d.%m.%Y")
    return str(value or "")


def _dedupe_text(items: List[str]) -> List[str]:
    out: List[str] = []
    seen = set()
    for item in items:
        text = str(item or "").strip()
        if not text or text in seen:
            continue
        out.append(text)
        seen.add(text)
    return out
