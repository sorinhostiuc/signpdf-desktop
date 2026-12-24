"""
SignPDF — PKCS#11 Token Manager
Handles USB token detection, session management, and secure PIN storage.
"""
from __future__ import annotations
import sys
import os
import logging
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from dataclasses import dataclass
from datetime import datetime

log = logging.getLogger(__name__)

QC_STATEMENTS_OID = "1.3.6.1.5.5.7.1.3"


def _clean_pkcs11_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        try:
            value = value.decode("utf-8", "ignore")
        except Exception:
            return ""
    return str(value).strip()


def _bytes_to_hex(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        value = value.encode("utf-8")
    if isinstance(value, int):
        return f"{value:X}"
    try:
        return bytes(value).hex().upper()
    except Exception:
        return ""


def _hex_to_bytes(value: str) -> Optional[bytes]:
    cleaned = "".join(ch for ch in (value or "") if ch.isalnum())
    if not cleaned:
        return None
    if len(cleaned) % 2:
        cleaned = "0" + cleaned
    try:
        return bytes.fromhex(cleaned)
    except ValueError:
        return None


def _asn1_name_attr(name: Any, key: str) -> str:
    try:
        native = name.native or {}
        value = native.get(key, "")
        if isinstance(value, (list, tuple)):
            return ", ".join(str(v) for v in value if v)
        return str(value or "")
    except Exception:
        return ""


def _format_dt(value: Any) -> str:
    if isinstance(value, datetime):
        return value.strftime("%d.%m.%Y")
    return str(value or "")


def _pkcs11_retry(operation, *, attempts: int = 2, delay: float = 0.35):
    from .pkcs11_errors import is_retryable_pkcs11_error

    last_exc = None
    for attempt in range(max(1, attempts)):
        try:
            return operation()
        except Exception as exc:
            last_exc = exc
            if attempt >= attempts - 1 or not is_retryable_pkcs11_error(exc):
                raise
            log.info("Retrying PKCS#11 operation after transient error: %s", exc)
            time.sleep(delay)
    if last_exc is not None:
        raise last_exc


def _asn1_has_qc_statements(cert: Any) -> bool:
    try:
        for ext in cert["tbs_certificate"]["extensions"]:
            oid = ext["extn_id"]
            if getattr(oid, "dotted", "") == QC_STATEMENTS_OID or oid.native == "qc_statements":
                return True
    except Exception:
        return False
    return False


def _asn1_extension_native(cert: Any, native_name: str) -> Any:
    try:
        for ext in cert["tbs_certificate"]["extensions"]:
            oid = ext["extn_id"]
            if oid.native == native_name:
                return ext["extn_value"].native
    except Exception:
        return None
    return None


def _usage_summary(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, dict):
        values = [key for key, enabled in value.items() if enabled]
    elif isinstance(value, (set, list, tuple)):
        values = list(value)
    else:
        values = [value]
    return ", ".join(str(item) for item in values if item)

# Default PKCS#11 library paths per OS — comprehensive list
DEFAULT_LIB_PATHS = {
    "darwin": [
        # SafeNet / Thales eToken
        "/usr/local/lib/libeTPkcs11.dylib",
        "/Library/Frameworks/eToken.framework/Versions/Current/libeTPkcs11.dylib",
        "/usr/local/lib/libIDPrimePKCS11.dylib",
        # OpenSC (open-source, supports many cards)
        "/usr/local/lib/opensc-pkcs11.so",
        "/opt/homebrew/lib/opensc-pkcs11.so",
        "/Library/OpenSC/lib/opensc-pkcs11.so",
        # YubiKey (Yubico)
        "/usr/local/lib/libykcs11.dylib",
        "/opt/homebrew/lib/libykcs11.dylib",
        # SoftHSM (testing/dev)
        "/usr/local/lib/softhsm/libsofthsm2.so",
        "/opt/homebrew/lib/softhsm/libsofthsm2.so",
        # Gemalto / Thales IDPrime
        "/usr/local/lib/libIDPrimePKCS11.dylib",
        # Bit4id (Italy, used for CNS/CIE)
        "/usr/local/lib/libbit4xpki.dylib",
        # Oberthur / IDEMIA
        "/usr/local/lib/libOcsCryptoki.dylib",
    ],
    "linux": [
        # SafeNet / Thales eToken
        "/usr/lib/libeTPkcs11.so",
        "/usr/lib/x86_64-linux-gnu/libeTPkcs11.so",
        "/usr/lib/libIDPrimePKCS11.so",
        "/usr/lib/x86_64-linux-gnu/libIDPrimePKCS11.so",
        # OpenSC (supports MANY cards: eToken, IDPrime, YubiKey, etc.)
        "/usr/lib/opensc-pkcs11.so",
        "/usr/lib/x86_64-linux-gnu/opensc-pkcs11.so",
        "/usr/lib64/opensc-pkcs11.so",
        "/usr/lib/arm-linux-gnueabihf/opensc-pkcs11.so",
        "/usr/lib/aarch64-linux-gnu/opensc-pkcs11.so",
        # YubiKey (Yubico)
        "/usr/lib/libykcs11.so",
        "/usr/lib/x86_64-linux-gnu/libykcs11.so",
        "/usr/lib64/libykcs11.so",
        # SoftHSM (testing/dev)
        "/usr/lib/softhsm/libsofthsm2.so",
        "/usr/lib/x86_64-linux-gnu/softhsm/libsofthsm2.so",
        # Gemalto / Thales IDPrime
        "/usr/lib/libgclib.so",
        # Bit4id (Italy — CNS/CIE cards)
        "/usr/lib/libbit4xpki.so",
        "/usr/lib/x86_64-linux-gnu/libbit4xpki.so",
        # Oberthur / IDEMIA
        "/usr/lib/libOcsCryptoki.so",
        # Athena IDProtect
        "/usr/lib/libASEP11.so",
        # Atos CardOS
        "/usr/lib/libcardos11.so",
        # EST.ID / Estonian ID card
        "/usr/lib/onepin-opensc-pkcs11.so",
        # Belgian eID
        "/usr/lib/libbeidpkcs11.so",
        "/usr/lib/x86_64-linux-gnu/libbeidpkcs11.so",
        # Portuguese Citizen Card
        "/usr/lib/libpteidpkcs11.so",
        # Croatian eID
        "/usr/lib/libAKIS2PKCS11.so",
    ],
    "win32": [
        # SafeNet / Thales eToken
        r"C:\Windows\System32\eTPkcs11.dll",
        r"C:\Windows\SysWOW64\eTPkcs11.dll",
        r"C:\Windows\System32\IDPrimePKCS11.dll",
        # OpenSC
        r"C:\Program Files\OpenSC Project\OpenSC\pkcs11\opensc-pkcs11.dll",
        r"C:\Program Files (x86)\OpenSC Project\OpenSC\pkcs11\opensc-pkcs11.dll",
        # YubiKey
        r"C:\Program Files\Yubico\Yubico PIV Tool\bin\libykcs11.dll",
        # SoftHSM
        r"C:\SoftHSM2\lib\softhsm2.dll",
        # Gemalto / Thales IDPrime
        r"C:\Windows\System32\gclib.dll",
        # Bit4id
        r"C:\Windows\System32\bit4xpki.dll",
        # Oberthur / IDEMIA
        r"C:\Windows\System32\OcsCryptoki.dll",
        # Athena IDProtect
        r"C:\Windows\System32\asepkcs.dll",
        # Belgian eID
        r"C:\Windows\System32\beidpkcs11.dll",
        # Portuguese Citizen Card
        r"C:\Windows\System32\pteidpkcs11.dll",
    ],
}


@dataclass
class TokenInfo:
    """Information about connected PKCS#11 token."""
    library_path: str
    slot_no: int = 0
    label: str = ""
    connected: bool = False


@dataclass
class PKCS11SlotInfo:
    """Information about a PKCS#11 slot/token."""
    slot_index: int
    slot_id: int = 0
    description: str = ""
    token_present: bool = False
    token_label: str = ""
    token_serial: str = ""
    token_model: str = ""
    manufacturer: str = ""


@dataclass
class PKCS11CertificateInfo:
    """Public certificate metadata discovered on a PKCS#11 token."""
    slot_index: int
    token_label: str = ""
    token_serial: str = ""
    label: str = ""
    cert_id_hex: str = ""
    subject_cn: str = ""
    subject_org: str = ""
    issuer_cn: str = ""
    issuer_org: str = ""
    serial_hex: str = ""
    valid_from: str = ""
    valid_until: str = ""
    fingerprint_sha256: str = ""
    self_signed: bool = False
    has_qc_statements: bool = False
    key_usage: str = ""
    extended_key_usage: str = ""

    @property
    def display_name(self) -> str:
        return self.subject_cn or self.subject_org or self.label or "Unnamed certificate"

    @property
    def issuer_display(self) -> str:
        if self.issuer_cn and self.issuer_org:
            return f"{self.issuer_cn} ({self.issuer_org})"
        return self.issuer_cn or self.issuer_org or "-"


class PKCS11Manager:
    """Manages PKCS#11 session lifecycle."""

    def __init__(self) -> None:
        self._session: Optional[Any] = None
        self._signer: Optional[Any] = None
        self._lib_path: Optional[str] = None
        self._slot_no: int = 0
        # Serialises open/close so the GUI thread can't tear down the session
        # while the signing worker thread is opening/using it. Re-entrant so
        # open_session()'s internal close_session() call doesn't self-deadlock.
        self._lock = threading.RLock()

    @staticmethod
    def detect_library() -> Optional[str]:
        """Auto-detect PKCS#11 library for current OS."""
        try:
            from .pkcs11_catalog import discover_pkcs11_libraries

            for library in discover_pkcs11_libraries():
                if library.exists:
                    log.info(f"PKCS#11 library found: {library.path}")
                    return library.path
        except Exception as exc:
            log.debug("Catalog-based PKCS#11 discovery failed: %s", exc)

        platform = sys.platform
        paths = DEFAULT_LIB_PATHS.get(platform, [])
        for path in paths:
            if os.path.exists(path):
                log.info(f"PKCS#11 library found: {path}")
                return path
        log.warning("No PKCS#11 library auto-detected")
        return None

    def open_session(self, lib_path: str, pin: str, slot_no: int = 0,
                     ca_chain: Optional[List[Any]] = None,
                     cert_label: str = "", key_label: str = "",
                     cert_id_hex: str = "", key_id_hex: str = "",
                     token_label: str = "") -> None:
        """Open a PKCS#11 session with the token.

        Generic certificate chain strategy (works for ANY CA):
          1. other_certs_to_pull=None → pull ALL certs from the USB token
             (typically includes intermediate CAs stored alongside the
             signing certificate on the token itself).
          2. ca_chain → additional certs from bundled assets and user
             directory (~/.signpdf/ca_certs/) as fallback / supplement.

        ca_chain: optional list of asn1crypto.x509.Certificate objects
                  for intermediate/root CAs to embed in the signature.
        """
        from pyhanko.config.pkcs11 import TokenCriteria
        from pyhanko.sign import pkcs11 as pkcs11_signer

        with self._lock:
            self.close_session()
            self._lib_path = lib_path
            self._slot_no = slot_no

            log.info(f"Opening PKCS#11 session: lib={lib_path}, slot={slot_no}")
            token_criteria = TokenCriteria(label=token_label) if token_label else None
            self._session = _pkcs11_retry(
                lambda: pkcs11_signer.open_pkcs11_session(
                    lib_location=lib_path,
                    user_pin=pin,
                    slot_no=slot_no,
                    token_criteria=token_criteria,
                ),
                attempts=2,
            )

            # The session is now open and logged in. If building the signer
            # (or anything after) fails, close it before propagating: otherwise
            # a logged-in handle leaks, counts against the token's session
            # limit, and is never released on token removal.
            try:
                # Build signer with token certificate extraction enabled. Local
                # CA files are filtered after the signing certificate is known;
                # otherwise every bundled Romanian CA gets embedded in the CMS
                # certificate bag.
                signer_kwargs = {
                    "other_certs_to_pull": None,  # None = pull ALL certs from token
                    "bulk_fetch": True,
                    "embed_roots": False,
                }
                cert_id = _hex_to_bytes(cert_id_hex)
                key_id = _hex_to_bytes(key_id_hex)
                if cert_label:
                    signer_kwargs["cert_label"] = cert_label
                if cert_id:
                    signer_kwargs["cert_id"] = cert_id
                if key_label and not (key_id and key_label == cert_label):
                    signer_kwargs["key_label"] = key_label
                if key_id:
                    signer_kwargs["key_id"] = key_id
                log.info("PKCS11Signer: pulling token certificates")

                self._signer = pkcs11_signer.PKCS11Signer(
                    self._session, **signer_kwargs,
                )
                # The signer reads the token lazily. Read it now, so a missing
                # or ambiguous certificate is reported while connecting rather
                # than in the middle of a batch.
                _ = self._signer.signing_cert
                if ca_chain:
                    try:
                        from .ca_chain import build_relevant_chain
                        relevant_chain = build_relevant_chain(
                            self._signer.signing_cert,
                            ca_chain,
                            include_self_signed_roots=False,
                        )
                        if relevant_chain:
                            self._signer.cert_registry.register_multiple(relevant_chain)
                        log.info(
                            "PKCS11Signer: registered %d relevant CA cert(s) from %d available",
                            len(relevant_chain),
                            len(ca_chain),
                        )
                    except Exception as e:
                        log.debug(f"PKCS11Signer: could not register filtered CA chain: {e}")
                log.info("PKCS#11 session opened successfully")

                # Attempt AIA chain building in background — fetch any missing
                # intermediate certs from the signing certificate's AIA extension
                # and cache them locally for future use.
                self._try_aia_chain_building()
            except Exception:
                self.close_session()
                raise

    @staticmethod
    def list_slots(lib_path: str) -> List[PKCS11SlotInfo]:
        """List PKCS#11 slots and token metadata without logging in."""
        import pkcs11

        lib = _pkcs11_retry(lambda: pkcs11.lib(lib_path), attempts=2)
        slots = []
        for idx, slot in enumerate(_pkcs11_retry(lambda: list(lib.get_slots()), attempts=2)):
            info = PKCS11SlotInfo(
                slot_index=idx,
                slot_id=int(getattr(slot, "slot_id", idx) or idx),
                description=_clean_pkcs11_text(getattr(slot, "slot_description", "")),
                manufacturer=_clean_pkcs11_text(getattr(slot, "manufacturer_id", "")),
            )
            try:
                token = slot.get_token()
                info.token_present = True
                info.token_label = _clean_pkcs11_text(getattr(token, "label", ""))
                info.token_serial = _clean_pkcs11_text(getattr(token, "serial", ""))
                info.token_model = _clean_pkcs11_text(getattr(token, "model", ""))
            except Exception:
                info.token_present = False
            slots.append(info)
        return slots

    @staticmethod
    def list_certificates(lib_path: str, pin: str = "", slot_no: int = 0) -> List[PKCS11CertificateInfo]:
        """List public certificates on a token slot.

        Some tokens expose certificates without a PIN; others require login.
        Passing a PIN here is therefore supported but not mandatory.
        """
        import hashlib
        import pkcs11
        from asn1crypto import x509
        from pkcs11 import Attribute, ObjectClass

        lib = _pkcs11_retry(lambda: pkcs11.lib(lib_path), attempts=2)
        slots = _pkcs11_retry(lambda: list(lib.get_slots()), attempts=2)
        if slot_no >= len(slots):
            raise ValueError(f"Slot index {slot_no} too large; found {len(slots)} slot(s)")
        token = slots[slot_no].get_token()
        kwargs = {"user_pin": pin} if pin else {}
        session = _pkcs11_retry(lambda: token.open(**kwargs), attempts=2)
        try:
            token_label = _clean_pkcs11_text(getattr(token, "label", ""))
            token_serial = _clean_pkcs11_text(getattr(token, "serial", ""))
            certs: List[PKCS11CertificateInfo] = []
            objects = _pkcs11_retry(
                lambda: list(session.get_objects({Attribute.CLASS: ObjectClass.CERTIFICATE})),
                attempts=2,
            )
            for obj in objects:
                attrs = obj.get_attributes([Attribute.LABEL, Attribute.ID, Attribute.VALUE])
                der = attrs.get(Attribute.VALUE)
                if not der:
                    continue
                cert = x509.Certificate.load(bytes(der))
                label = _clean_pkcs11_text(attrs.get(Attribute.LABEL, ""))
                cert_id_hex = _bytes_to_hex(attrs.get(Attribute.ID))
                info = PKCS11CertificateInfo(
                    slot_index=slot_no,
                    token_label=token_label,
                    token_serial=token_serial,
                    label=label,
                    cert_id_hex=cert_id_hex,
                    subject_cn=_asn1_name_attr(cert.subject, "common_name"),
                    subject_org=_asn1_name_attr(cert.subject, "organization_name"),
                    issuer_cn=_asn1_name_attr(cert.issuer, "common_name"),
                    issuer_org=_asn1_name_attr(cert.issuer, "organization_name"),
                    serial_hex=format(int(cert.serial_number), "X"),
                    fingerprint_sha256=hashlib.sha256(cert.dump()).hexdigest().upper(),
                    self_signed=cert.subject == cert.issuer,
                    has_qc_statements=_asn1_has_qc_statements(cert),
                    key_usage=_usage_summary(_asn1_extension_native(cert, "key_usage")),
                    extended_key_usage=_usage_summary(_asn1_extension_native(cert, "extended_key_usage")),
                )
                try:
                    validity = cert["tbs_certificate"]["validity"]
                    info.valid_from = _format_dt(validity["not_before"].native)
                    info.valid_until = _format_dt(validity["not_after"].native)
                except Exception:
                    pass
                certs.append(info)
            return certs
        finally:
            try:
                session.close()
            except Exception:
                pass

    def _try_aia_chain_building(self) -> None:
        """
        Try to fetch missing intermediate certs via AIA (Authority
        Information Access) extension of the signing certificate.

        This is a best-effort operation — failures are logged but do
        not prevent signing.  Downloaded certs are cached in
        ~/.signpdf/ca_certs/ for offline reuse.
        """
        if self._signer is None:
            return
        try:
            # Get the signing certificate from the signer
            signing_cert = self._signer.signing_cert
            if signing_cert is None:
                log.debug("AIA: no signing cert available yet, skipping")
                return

            from .ca_chain import build_relevant_chain, fetch_aia_issuers
            cert_der = signing_cert.dump()
            aia_certs = fetch_aia_issuers(cert_der)
            if aia_certs:
                relevant_aia = build_relevant_chain(
                    signing_cert,
                    aia_certs,
                    include_self_signed_roots=False,
                )
                if relevant_aia:
                    self._signer.cert_registry.register_multiple(relevant_aia)
                log.info(
                    "AIA: fetched %d issuer cert(s), registered %d, "
                    "cached for future chain building",
                    len(aia_certs),
                    len(relevant_aia),
                )
        except Exception as e:
            log.debug(f"AIA chain building skipped: {e}")

    def close_session(self) -> None:
        """Close the current PKCS#11 session."""
        with self._lock:
            if self._session is not None:
                try:
                    self._session.close()
                except Exception as e:
                    # Token may have been physically removed; the native handle
                    # may not be released cleanly. Log it (without the PIN) so
                    # orphaned-session situations are visible in diagnostics.
                    log.warning("Error closing PKCS#11 session: %s", e)
                self._session = None
                self._signer = None
                log.info("PKCS#11 session closed")

    @property
    def is_connected(self) -> bool:
        return self._session is not None and self._signer is not None

    @property
    def signer(self) -> Optional[Any]:
        return self._signer

    def get_info(self) -> TokenInfo:
        """Get current token info."""
        return TokenInfo(
            library_path=self._lib_path or "",
            slot_no=self._slot_no,
            connected=self.is_connected,
        )

    # ── PIN Storage via OS keyring ──

    @staticmethod
    def save_pin(pin: str, service: str = "SignPDF", username: str = "token_pin") -> bool:
        """Save PIN securely in OS keyring. Returns False when it was not saved."""
        try:
            import keyring
            keyring.set_password(service, username, pin)
            log.info("PIN saved to OS keyring")
            return True
        except ImportError:
            log.warning("keyring module not available; PIN not saved")
        except Exception as exc:
            # A locked or missing credential store must not break signing.
            log.warning("PIN not saved, credential store unavailable: %s", type(exc).__name__)
        return False

    @staticmethod
    def load_pin(service: str = "SignPDF", username: str = "token_pin") -> Optional[str]:
        """Load PIN from OS keyring."""
        try:
            import keyring
            pin = keyring.get_password(service, username)
            if pin:
                log.info("PIN loaded from OS keyring")
            return pin
        except ImportError:
            log.warning("keyring module not available")
        except Exception as exc:
            log.warning("Saved PIN could not be read: %s", type(exc).__name__)
        return None

    @staticmethod
    def delete_pin(service: str = "SignPDF", username: str = "token_pin") -> None:
        """Delete PIN from OS keyring."""
        try:
            import keyring
            keyring.delete_password(service, username)
        except Exception:
            pass
