"""
SignPDF -- Certificate Generator
Generates self-signed X.509 certificates (.p12/.pfx) for PDF signing.

These certificates are not trusted by PDF readers by default,
but are valid for internal institutional use.
"""
from __future__ import annotations

import logging
import os
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional, Tuple

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12, BestAvailableEncryption
from cryptography.x509.oid import NameOID

log = logging.getLogger(__name__)

# Default certificate directory
CERT_DIR_NAME = "certificates"


@dataclass
class CertificateInfo:
    """Information for generating a self-signed certificate."""
    common_name: str = ""           # CN: signer's full name
    organization: str = ""          # O:  organization name
    organizational_unit: str = ""   # OU: department
    locality: str = ""              # L
    state: str = ""                 # ST
    country: str = "RO"             # C
    email: str = ""                 # emailAddress
    validity_years: int = 3         # Valabilitate in ani
    key_size: int = 2048            # RSA key size


@dataclass
class GeneratedCertificate:
    """Result of certificate generation."""
    p12_path: str = ""
    cn: str = ""
    organization: str = ""
    valid_from: str = ""
    valid_until: str = ""
    serial_hex: str = ""
    fingerprint_sha256: str = ""
    success: bool = False
    error: str = ""
    # True when the .p12 exists but its details could not be read because it is
    # password-protected. The file is still listed, but callers must not treat
    # its blank validity/serial as "valid".
    locked: bool = False


def get_cert_dir() -> Path:
    """Return the certificate storage directory (~/.signpdf/certificates/)."""
    cert_dir = Path.home() / ".signpdf" / CERT_DIR_NAME
    cert_dir.mkdir(parents=True, exist_ok=True)
    return cert_dir


def generate_self_signed_p12(
    info: CertificateInfo,
    passphrase: str,
    output_path: Optional[str] = None,
) -> GeneratedCertificate:
    """
    Generate a self-signed X.509 certificate and export as .p12 (PKCS#12).

    Parameters:
        info: Certificate subject information
        passphrase: Password for the .p12 file (required, min 4 chars)
        output_path: Where to save the .p12 file (default: ~/.signpdf/certificates/<cn>.p12)

    Returns:
        GeneratedCertificate with path and metadata
    """
    result = GeneratedCertificate()

    try:
        # Validate inputs
        if not info.common_name.strip():
            result.error = "Numele (Common Name) este obligatoriu."
            return result
        if len(passphrase) < 4:
            result.error = "The password must have at least 4 characters."
            return result

        # Generate RSA private key
        log.info(f"Generating RSA-{info.key_size} key pair...")
        private_key = rsa.generate_private_key(
            public_exponent=65537,
            key_size=info.key_size,
        )

        # Build X.509 subject/issuer (same for self-signed)
        name_attrs = [
            x509.NameAttribute(NameOID.COMMON_NAME, info.common_name.strip()),
            x509.NameAttribute(NameOID.COUNTRY_NAME, info.country.strip() or "RO"),
        ]
        if info.organization.strip():
            name_attrs.append(
                x509.NameAttribute(NameOID.ORGANIZATION_NAME, info.organization.strip())
            )
        if info.organizational_unit.strip():
            name_attrs.append(
                x509.NameAttribute(NameOID.ORGANIZATIONAL_UNIT_NAME, info.organizational_unit.strip())
            )
        if info.locality.strip():
            name_attrs.append(
                x509.NameAttribute(NameOID.LOCALITY_NAME, info.locality.strip())
            )
        if info.state.strip():
            name_attrs.append(
                x509.NameAttribute(NameOID.STATE_OR_PROVINCE_NAME, info.state.strip())
            )
        if info.email.strip():
            name_attrs.append(
                x509.NameAttribute(NameOID.EMAIL_ADDRESS, info.email.strip())
            )

        subject = issuer = x509.Name(name_attrs)

        # Certificate validity period — advance by calendar years rather than
        # 365-day chunks, which drift by a day per leap year.
        now = datetime.now(timezone.utc)
        not_before = now
        try:
            not_after = now.replace(year=now.year + info.validity_years)
        except ValueError:
            # Source date is Feb 29 and the target year is not a leap year.
            not_after = now.replace(year=now.year + info.validity_years, day=28)

        # Build certificate
        log.info(f"Building X.509 certificate: CN={info.common_name}, validity={info.validity_years}y")
        cert_builder = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(issuer)
            .public_key(private_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(not_before)
            .not_valid_after(not_after)
        )

        # Add extensions
        # Basic Constraints: CA=False (end-entity cert)
        cert_builder = cert_builder.add_extension(
            x509.BasicConstraints(ca=False, path_length=None),
            critical=True,
        )

        # Key Usage: digitalSignature, nonRepudiation
        cert_builder = cert_builder.add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=True,  # nonRepudiation
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )

        # Subject Key Identifier
        cert_builder = cert_builder.add_extension(
            x509.SubjectKeyIdentifier.from_public_key(private_key.public_key()),
            critical=False,
        )

        # Sign the certificate with SHA-256
        certificate = cert_builder.sign(private_key, hashes.SHA256())

        # Determine output path
        if not output_path:
            safe_name = _sanitize_filename(info.common_name)
            output_path = str(get_cert_dir() / f"{safe_name}.p12")

        # Ensure parent directory exists
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)

        # Handle existing file - add suffix
        output_path = _unique_path(output_path)

        # Export as PKCS#12
        p12_data = pkcs12.serialize_key_and_certificates(
            name=info.common_name.encode("utf-8"),
            key=private_key,
            cert=certificate,
            cas=None,
            encryption_algorithm=BestAvailableEncryption(passphrase.encode("utf-8")),
        )

        with open(output_path, "wb") as f:
            f.write(p12_data)

        log.info(f"Certificate saved: {output_path}")

        # Build result
        fingerprint = certificate.fingerprint(hashes.SHA256()).hex(":")
        result.p12_path = output_path
        result.cn = info.common_name
        result.organization = info.organization
        result.valid_from = not_before.strftime("%d.%m.%Y")
        result.valid_until = not_after.strftime("%d.%m.%Y")
        result.serial_hex = format(certificate.serial_number, "X")
        result.fingerprint_sha256 = fingerprint
        result.success = True

        return result

    except Exception as e:
        log.error(f"Certificate generation failed: {e}", exc_info=True)
        result.error = str(e)
        return result


def list_generated_certificates() -> list[GeneratedCertificate]:
    """List all managed .p12/.pfx certificates in the certificates directory."""
    cert_dir = get_cert_dir()
    certs = []

    cert_files = sorted(
        p for p in cert_dir.iterdir()
        if p.is_file() and p.suffix.lower() in (".p12", ".pfx")
    )
    for p12_file in cert_files:
        info = read_p12_info(str(p12_file))
        if info:
            certs.append(info)

    return certs


def import_p12_certificate(source_path: str) -> str:
    """Copy an external .p12/.pfx certificate into the managed cert directory."""
    source = Path(source_path).expanduser()
    if not source.is_file():
        raise FileNotFoundError(source_path)
    if source.suffix.lower() not in (".p12", ".pfx"):
        raise ValueError("Only .p12/.pfx certificate files can be imported")

    cert_dir = get_cert_dir()
    cert_dir.mkdir(parents=True, exist_ok=True)
    try:
        if source.resolve().parent == cert_dir.resolve():
            return str(source.resolve())
    except Exception:
        pass

    dest = Path(_unique_path(str(cert_dir / source.name)))
    shutil.copy2(source, dest)
    log.info("Certificate imported: %s -> %s", source, dest)
    return str(dest)


def read_p12_info(p12_path: str, passphrase: str = "") -> Optional[GeneratedCertificate]:
    """
    Read certificate info from a .p12 file without the private key.
    If passphrase is empty, tries to read just the public certificate.
    """
    try:
        with open(p12_path, "rb") as f:
            p12_data = f.read()

        # Try to load with passphrase (or None for unencrypted)
        pwd_bytes = passphrase.encode("utf-8") if passphrase else None

        try:
            _key, cert, _cas = pkcs12.load_key_and_certificates(p12_data, pwd_bytes)
        except Exception:
            # Can't read without password - return basic info from filename and
            # flag it as locked so callers don't treat the blank validity/serial
            # as a successfully-read (valid) certificate.
            result = GeneratedCertificate()
            result.p12_path = p12_path
            result.cn = Path(p12_path).stem
            result.locked = True
            result.success = True
            return result

        if cert is None:
            return None

        result = GeneratedCertificate()
        result.p12_path = p12_path
        result.success = True

        # Extract CN
        try:
            cn_attrs = cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
            result.cn = cn_attrs[0].value if cn_attrs else Path(p12_path).stem
        except Exception:
            result.cn = Path(p12_path).stem

        # Extract Organization
        try:
            org_attrs = cert.subject.get_attributes_for_oid(NameOID.ORGANIZATION_NAME)
            result.organization = org_attrs[0].value if org_attrs else ""
        except Exception:
            pass

        # Validity
        result.valid_from = cert.not_valid_before_utc.strftime("%d.%m.%Y")
        result.valid_until = cert.not_valid_after_utc.strftime("%d.%m.%Y")
        result.serial_hex = format(cert.serial_number, "X")
        result.fingerprint_sha256 = cert.fingerprint(hashes.SHA256()).hex(":")

        return result

    except Exception as e:
        log.warning(f"Could not read P12 info from {p12_path}: {e}")
        return None


def delete_certificate(p12_path: str) -> bool:
    """Delete a certificate file."""
    try:
        os.remove(p12_path)
        log.info(f"Certificate deleted: {p12_path}")
        return True
    except Exception as e:
        log.error(f"Failed to delete certificate {p12_path}: {e}")
        return False


# ── Helpers ──────────────────────────────────────────────────────────────────

def _sanitize_filename(name: str) -> str:
    """Convert a name to a safe filename."""
    # Replace common problematic chars
    safe = name.strip()
    for ch in r'<>:"/\|?*':
        safe = safe.replace(ch, "_")
    safe = safe.replace(" ", "_")
    # Remove consecutive underscores
    while "__" in safe:
        safe = safe.replace("__", "_")
    return safe.strip("_") or "certificate"


def _unique_path(path: str) -> str:
    """If path exists, add _2, _3, etc. suffix."""
    p = Path(path)
    if not p.exists():
        return path

    stem = p.stem
    suffix = p.suffix
    parent = p.parent
    counter = 2
    while True:
        new_path = parent / f"{stem}_{counter}{suffix}"
        if not new_path.exists():
            return str(new_path)
        counter += 1
