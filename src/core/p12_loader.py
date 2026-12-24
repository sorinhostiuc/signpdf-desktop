"""
SignPDF -- P12 Certificate Loader

Handles loading PKCS#12 (.p12/.pfx) certificate files, self-signed
certificate detection, validation context construction for LTV,
and certificate fingerprint extraction.
"""
from __future__ import annotations

import hashlib
import logging
from typing import Any, List, Optional

log = logging.getLogger(__name__)


def check_p12_password(p12_path: str, passphrase: str = "") -> bool:
    """Tell whether *passphrase* opens the file and it holds a private key.

    A password must be known to work before it is cached or stored: a mistyped
    one that gets saved fails every later run without ever asking again.
    Raises OSError when the file itself cannot be read.
    """
    from cryptography.hazmat.primitives.serialization import pkcs12

    with open(p12_path, "rb") as f:
        data = f.read()
    attempts = [passphrase.encode("utf-8")] if passphrase else [None, b""]
    for attempt in attempts:
        try:
            key, cert, _others = pkcs12.load_key_and_certificates(data, attempt)
        except ValueError:
            continue
        except Exception as exc:
            log.warning(f"P12 file could not be opened: {exc}")
            continue
        if key is not None and cert is not None:
            return True
    return False


def load_p12_signer(p12_path: str, passphrase: str = "", assets_dir: str = "") -> Any:
    """Load a software signer from a .p12/.pfx certificate file.

    Generic chain building strategy:
      1. Load the P12 first to identify the signing certificate.
      2. Register only matching issuer certificates from bundled/user CA dirs.
      3. Attempt AIA chain building to fetch missing intermediates.

    Parameters
    ----------
    p12_path : str
        Path to the .p12 / .pfx file.
    passphrase : str
        Password for the certificate (may be empty).
    assets_dir : str
        Path to the bundled assets directory (for CA chain files).

    Returns
    -------
    SimpleSigner
        A pyHanko SimpleSigner loaded from the PKCS#12 file.
    """
    from .i18n import tr

    # pyhanko >= 0.25 moved SimpleSigner; try multiple import paths
    SimpleSigner = None
    try:
        from pyhanko.sign.signers import SimpleSigner
    except ImportError:
        try:
            from pyhanko.sign.signers.pdf_signer import SimpleSigner
        except ImportError:
            from pyhanko.sign import signers as _s
            SimpleSigner = getattr(_s, "SimpleSigner", None)

    if SimpleSigner is None:
        raise ImportError(tr("signer_pyhanko_missing"))

    passphrase_bytes = passphrase.encode("utf-8") if passphrase else None
    signer = SimpleSigner.load_pkcs12(
        pfx_file=p12_path,
        ca_chain_files=None,
        passphrase=passphrase_bytes,
    )
    if signer is None:
        raise ValueError("Could not load key material from PKCS#12 file")
    signer.embed_roots = False
    log.info(f"P12 signer loaded: {p12_path}")

    # Register only issuer certificates that are relevant to this signer.
    # Passing the whole bundled CA directory to pyHanko embeds every Romanian
    # CA in the CMS, which makes validators show a noisy, misleading chain.
    try:
        from .ca_chain import build_relevant_chain, load_ca_chain
        local_certs = load_ca_chain(assets_dir)
        relevant_chain = build_relevant_chain(
            signer.signing_cert,
            local_certs,
            include_self_signed_roots=False,
        )
        if relevant_chain:
            signer.cert_registry.register_multiple(relevant_chain)
        log.info(
            "P12 signer: registered %d relevant CA cert(s) from %d available",
            len(relevant_chain),
            len(local_certs),
        )
    except Exception as e:
        # Surface at warning: signing still succeeds, but validators will show
        # an incomplete chain (missing intermediates) when this fails silently.
        log.warning(f"Could not register filtered CA chain: {e}")

    # Try AIA chain building -- fetch missing intermediate certs from the
    # signing certificate's AIA extension and cache locally.
    try:
        signing_cert = signer.signing_cert
        if signing_cert is not None:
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
                    signer.cert_registry.register_multiple(relevant_aia)
                log.info(
                    "P12 AIA: fetched %d issuer cert(s), registered %d, "
                    "cached for future use",
                    len(aia_certs),
                    len(relevant_aia),
                )
    except Exception as e:
        log.debug(f"P12 AIA chain building skipped: {e}")

    return signer


def is_self_signed(signer_obj: Any) -> bool:
    """Check if the signing certificate is self-signed.

    Uses asn1crypto's ``.self_signed`` property which checks
    whether issuer == subject (returns 'yes', 'maybe', or 'no').
    """
    try:
        cert = getattr(signer_obj, 'signing_cert', None)
        if cert is not None:
            ss = getattr(cert, 'self_signed', 'no')
            return ss in ('yes', 'maybe')
    except Exception:
        pass
    return False


def build_validation_context(signer_obj: Any) -> Optional[Any]:
    """Build a ``ValidationContext`` for LTV embedding.

    Returns ``None`` for self-signed certs (they have no CRL/OCSP
    and pyhanko_certvalidator cannot build a trust path for them).

    Bundled and user CA certificates are split into trust anchors
    (self-signed roots → ``extra_trust_roots``) and intermediates
    (``other_certs``) so pyhanko's path builder can resolve issuers
    for QTSPs that aren't in the system default trust store
    (e.g. Romanian DigiSign / certSIGN / CertDigital / STS).

    Parameters
    ----------
    signer_obj :
        A pyHanko signer whose ``signing_cert`` is inspected.

    Returns
    -------
    ValidationContext or None
    """
    # Self-signed certs cannot use LTV -- skip entirely
    if is_self_signed(signer_obj):
        log.info("Self-signed certificate -- skipping ValidationContext (no LTV)")
        return None
    try:
        from pyhanko_certvalidator import ValidationContext
    except ImportError:
        log.warning("pyhanko_certvalidator not available for LTV")
        return None

    extra_trust_roots: List[Any] = []
    other_certs: List[Any] = []
    try:
        from .ca_chain import load_ca_chain, is_self_signed_certificate
        from .config import get_assets_dir
        all_ca = load_ca_chain(get_assets_dir())
        for cert in all_ca:
            if is_self_signed_certificate(cert):
                extra_trust_roots.append(cert)
            else:
                other_certs.append(cert)
        if extra_trust_roots or other_certs:
            log.info(
                f"ValidationContext: {len(extra_trust_roots)} extra trust root(s), "
                f"{len(other_certs)} intermediate(s) loaded from CA chain"
            )
    except Exception as exc:
        log.warning(f"Could not load bundled CA chain for ValidationContext: {exc}")

    vc_kwargs: dict = {
        "allow_fetching": True,
        "revocation_mode": "soft-fail",
    }
    if extra_trust_roots:
        vc_kwargs["extra_trust_roots"] = extra_trust_roots
    if other_certs:
        vc_kwargs["other_certs"] = other_certs
    return ValidationContext(**vc_kwargs)


def get_cert_fingerprint(signer_obj: Any) -> Optional[str]:
    """Extract the SHA-256 fingerprint from the signing certificate.

    Parameters
    ----------
    signer_obj :
        A pyHanko signer (PKCS#11 or SimpleSigner) whose
        ``signing_cert`` attribute holds an asn1crypto x509.Certificate.

    Returns
    -------
    str or None
        Colon-separated hex SHA-256 fingerprint of the DER-encoded
        certificate (e.g. ``"AB:CD:EF:..."``), or ``None`` if the
        certificate is unavailable.
    """
    try:
        cert = getattr(signer_obj, 'signing_cert', None)
        if cert is None:
            log.debug("get_cert_fingerprint: no signing_cert on signer")
            return None
        cert_der: bytes = cert.dump()
        digest: bytes = hashlib.sha256(cert_der).digest()
        fingerprint: str = ":".join(f"{b:02X}" for b in digest)
        return fingerprint
    except Exception as exc:
        log.warning(f"get_cert_fingerprint failed: {exc}")
        return None
