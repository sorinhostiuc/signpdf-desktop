"""
SignPDF — CA Chain Loader  (generic — works for ANY certificate authority)

Certificate chain resolution strategy (in priority order):
  1. Token-extracted certs  — PKCS11Signer pulls ALL certs from the USB
     token via other_certs_to_pull=None (handled in pkcs11_manager.py).
  2. Bundled assets/ca_certs/ directory (shipped with app).
  3. User's ~/.signpdf/ca_certs/ directory (user-added).
  4. AIA (Authority Information Access) — automatic download of issuer
     certificates by following the caIssuers URL embedded in the signing
     certificate.  Downloaded certs are cached in ~/.signpdf/ca_certs/
     for offline use.

These certificates are filtered against the actual signing certificate before
they are registered with PKCS11Signer/SimpleSigner. This keeps the CMS payload
limited to the relevant issuer chain instead of embedding every bundled CA.
"""
from __future__ import annotations

import os
import hashlib
import logging
from pathlib import Path
from typing import List, Optional

log = logging.getLogger(__name__)


def cert_fingerprint_sha256(cert) -> str:
    """Return the SHA-256 fingerprint for an asn1crypto certificate."""
    try:
        return hashlib.sha256(cert.dump()).hexdigest()
    except Exception:
        return ""


def dedupe_certificates(certs: list) -> list:
    """Deduplicate certificates while preserving the first occurrence order."""
    result = []
    seen = set()
    for cert in certs or []:
        fp = cert_fingerprint_sha256(cert)
        if not fp:
            try:
                fp = (
                    cert.subject.dump(),
                    cert.issuer.dump(),
                    cert.serial_number,
                )
            except Exception:
                fp = id(cert)
        if fp in seen:
            continue
        seen.add(fp)
        result.append(cert)
    return result


def is_self_signed_certificate(cert) -> bool:
    """Best-effort self-signed/self-issued check for an asn1crypto cert."""
    try:
        return cert.subject == cert.issuer or cert.subject.hashable == cert.issuer.hashable
    except Exception as e:
        # Don't fail silently: a misclassified root weakens trust-anchor setup.
        log.debug("self-signed check failed; treating as not self-signed: %s", e)
        return False


def _same_certificate(left, right) -> bool:
    lfp = cert_fingerprint_sha256(left)
    rfp = cert_fingerprint_sha256(right)
    if lfp and rfp:
        return lfp == rfp
    try:
        return left.issuer_serial == right.issuer_serial
    except Exception:
        return left is right


def _key_id(cert) -> Optional[bytes]:
    try:
        return cert.key_identifier
    except Exception:
        return None


def _authority_key_id(cert) -> Optional[bytes]:
    try:
        return cert.authority_key_identifier
    except Exception:
        return None


def _is_issuer_of(candidate_issuer, child) -> bool:
    try:
        if candidate_issuer.subject != child.issuer:
            return False
        issuer_key_id = _key_id(candidate_issuer)
        child_aki = _authority_key_id(child)
        if issuer_key_id and child_aki and issuer_key_id != child_aki:
            return False
        return True
    except Exception:
        return False


def build_relevant_chain(
    signing_cert,
    candidate_certs: list,
    *,
    include_self_signed_roots: bool = False,
    max_depth: int = 8,
) -> list:
    """
    Build the issuer chain for *signing_cert* from a larger certificate bag.

    Returns issuer certificates only, ordered from immediate issuer upwards.
    Unrelated CA certificates and duplicate signer certificates are ignored.
    Self-signed roots are omitted by default because trust roots belong in the
    validator's trust store, not necessarily in every CMS payload.
    """
    if signing_cert is None:
        return []

    candidates = [
        cert for cert in dedupe_certificates(candidate_certs or [])
        if not _same_certificate(cert, signing_cert)
    ]
    chain = []
    current = signing_cert
    seen = {cert_fingerprint_sha256(signing_cert)}

    for _ in range(max_depth):
        if is_self_signed_certificate(current):
            break
        issuer = next(
            (cert for cert in candidates if _is_issuer_of(cert, current)),
            None,
        )
        if issuer is None:
            break
        issuer_fp = cert_fingerprint_sha256(issuer)
        if issuer_fp and issuer_fp in seen:
            break
        if include_self_signed_roots or not is_self_signed_certificate(issuer):
            chain.append(issuer)
        if issuer_fp:
            seen.add(issuer_fp)
        if is_self_signed_certificate(issuer):
            break
        current = issuer

    return chain


def _load_certs_from_dir(cert_dir: str) -> list:
    """
    Load all X.509 certificates from a directory.

    Supports PEM (.crt, .pem) and DER (.der, .cer) files.
    Returns a list of asn1crypto.x509.Certificate objects.
    """
    from asn1crypto import pem, x509

    certs = []
    if not os.path.isdir(cert_dir):
        return certs

    for filename in sorted(os.listdir(cert_dir)):
        if not filename.lower().endswith(('.crt', '.pem', '.der', '.cer')):
            continue
        filepath = os.path.join(cert_dir, filename)
        try:
            with open(filepath, 'rb') as f:
                data = f.read()
            if pem.detect(data):
                _, _, der_bytes = pem.unarmor(data)
            else:
                der_bytes = data
            cert = x509.Certificate.load(der_bytes)
            certs.append(cert)
            log.info(f"CA cert loaded: {cert.subject.human_friendly} ({filename})")
        except Exception as e:
            log.warning(f"Failed to load CA cert {filepath}: {e}")

    return certs


def _get_user_ca_dir() -> Optional[str]:
    """Return the user's CA certs directory (~/.signpdf/ca_certs/), or None."""
    try:
        from .config import get_app_dir
        return os.path.join(str(get_app_dir()), "ca_certs")
    except Exception:
        return None


def ensure_ca_trust_store(assets_dir: str = "") -> dict:
    """Make sure the bundled qualified-CA roots are present in the user CA dir.

    Called at app startup: copies any bundled ``assets/ca_certs/*.crt`` (the
    Romanian qualified CA roots — DigiSign, certSIGN, certdigital, STS, ...)
    that is missing from ``~/.signpdf/ca_certs/``. This keeps the trust store
    self-healing and persistent across app updates, and guarantees the roots are
    reachable from a writable location even if the bundled-assets path can't be
    read. No network access. Returns a summary dict.
    """
    import shutil

    summary = {"copied": 0, "present": 0, "errors": 0, "user_dir": "", "source": ""}
    try:
        from .config import get_assets_dir
        src_dir = Path(assets_dir or get_assets_dir()) / "ca_certs"
        summary["source"] = str(src_dir)
        user_ca = _get_user_ca_dir()
        if not user_ca:
            return summary
        user_path = Path(user_ca)
        user_path.mkdir(parents=True, exist_ok=True)
        summary["user_dir"] = str(user_path)
        if not src_dir.is_dir():
            log.warning("Bundled CA cert dir not found: %s", src_dir)
            return summary
        for f in list(src_dir.glob("*.crt")) + list(src_dir.glob("*.pem")):
            dest = user_path / f.name
            if dest.exists():
                summary["present"] += 1
                continue
            try:
                shutil.copy2(str(f), str(dest))
                summary["copied"] += 1
            except Exception as exc:
                summary["errors"] += 1
                log.debug("Could not copy CA cert %s: %s", f.name, exc)
        if summary["copied"]:
            log.info(
                "CA trust store updated: copied %d bundled root(s) into %s",
                summary["copied"], user_path,
            )
        else:
            log.debug(
                "CA trust store up to date (%d roots present in %s)",
                summary["present"], user_path,
            )
    except Exception as exc:
        log.warning("ensure_ca_trust_store failed: %s", exc)
    return summary


def fetch_aia_issuers(cert_der_bytes: bytes, cache_dir: Optional[str] = None,
                      max_depth: int = 5) -> list:
    """
    Walk the AIA (Authority Information Access) caIssuers chain starting
    from the given certificate (DER bytes) and return all intermediate +
    root CA certificates discovered.

    Downloaded certificates are cached in *cache_dir* (defaults to
    ~/.signpdf/ca_certs/) so subsequent calls don't require network access.

    Works for ANY certificate authority that provides AIA caIssuers URLs.
    Returns a list of asn1crypto.x509.Certificate objects.
    """
    from asn1crypto import x509, pem

    certs: list = []
    seen_fingerprints: set = set()
    current_der = cert_der_bytes

    if cache_dir is None:
        cache_dir = _get_user_ca_dir()

    for depth in range(max_depth):
        try:
            cert = x509.Certificate.load(current_der)
        except Exception as e:
            log.debug(f"AIA: cannot parse cert at depth {depth}: {e}")
            break

        # Avoid loops
        fp = hashlib.sha256(cert.dump()).hexdigest()
        if fp in seen_fingerprints:
            break
        seen_fingerprints.add(fp)

        # Extract AIA caIssuers URLs
        aia_urls = _extract_aia_ca_issuers(cert)
        if not aia_urls:
            log.debug(f"AIA: no caIssuers URL at depth {depth}")
            break

        # Try each URL until one works
        issuer_der = None
        for url in aia_urls:
            issuer_der = _download_cert(url, cache_dir)
            if issuer_der is not None:
                break

        if issuer_der is None:
            log.debug(f"AIA: could not download issuer cert at depth {depth}")
            break

        try:
            issuer_cert = x509.Certificate.load(issuer_der)
            certs.append(issuer_cert)
            log.info(
                f"AIA: fetched issuer cert: "
                f"{issuer_cert.subject.human_friendly} (depth {depth})"
            )
        except Exception as e:
            log.warning(f"AIA: failed to parse downloaded cert at depth {depth}: {e}")
            break

        # Self-signed root → stop
        if issuer_cert.subject == issuer_cert.issuer:
            log.debug("AIA: reached self-signed root")
            break

        current_der = issuer_der

    return certs


def _extract_aia_ca_issuers(cert) -> List[str]:
    """Extract caIssuers URLs from the AIA extension of a certificate."""
    urls: List[str] = []
    try:
        aia_ext = cert.authority_information_access_value
        if aia_ext is None:
            return urls
        for access_desc in aia_ext:
            if access_desc["access_method"].dotted == "1.3.6.1.5.5.7.48.2":
                # id-ad-caIssuers
                location = access_desc["access_location"]
                if location.name == "uniform_resource_identifier":
                    url = location.chosen.native
                    if url:
                        urls.append(url)
    except Exception as e:
        log.debug(f"AIA: error extracting caIssuers: {e}")
    return urls


# Addresses that did not answer, with the moment of the failure. Certificates
# are loaded on the interface thread, so an unreachable server must not freeze
# it again at every signature.
_FAILED_DOWNLOADS: dict = {}
_FAILED_DOWNLOAD_PAUSE = 600.0


def _download_cert(url: str, cache_dir: Optional[str] = None) -> Optional[bytes]:
    """
    Download a certificate from a URL.  Returns DER bytes or None.
    If *cache_dir* is given, caches the result as <sha256>.der.
    """
    import urllib.request
    from asn1crypto import pem, x509

    # The URL comes from an untrusted certificate's AIA extension. Only fetch
    # over http/https — reject file://, ftp://, gopher://, etc. (SSRF / local
    # file disclosure).
    if not url.lower().startswith(("http://", "https://")):
        log.warning("AIA: refusing non-http(s) issuer URL: %s", url)
        return None

    MAX_AIA_BYTES = 2 * 1024 * 1024  # certs are a few KB; cap to avoid DoS

    # Check cache first
    url_hash = hashlib.sha256(url.encode()).hexdigest()[:16]
    if cache_dir:
        cached_path = os.path.join(cache_dir, f"aia_{url_hash}.der")
        if os.path.isfile(cached_path):
            try:
                with open(cached_path, "rb") as f:
                    data = f.read()
                if data:
                    log.debug(f"AIA: using cached cert for {url}")
                    return data
            except Exception:
                pass

    import time
    failed_at = _FAILED_DOWNLOADS.get(url)
    if failed_at is not None and time.monotonic() - failed_at < _FAILED_DOWNLOAD_PAUSE:
        return None

    # Download (bounded)
    try:
        log.info(f"AIA: downloading issuer cert from {url}")
        req = urllib.request.Request(url, headers={"User-Agent": "SignPDF/1.0"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = resp.read(MAX_AIA_BYTES + 1)
    except Exception as e:
        log.warning(f"AIA: download failed for {url}: {e}")
        _FAILED_DOWNLOADS[url] = time.monotonic()
        return None

    if not data:
        return None
    if len(data) > MAX_AIA_BYTES:
        log.warning("AIA: issuer cert from %s exceeds %d bytes; ignoring",
                    url, MAX_AIA_BYTES)
        return None

    # Convert PEM → DER if needed
    if pem.detect(data):
        try:
            _, _, der_bytes = pem.unarmor(data)
            data = der_bytes
        except Exception:
            pass

    # Only trust/cache bytes that actually parse as an X.509 certificate —
    # prevents caching error pages or garbage that would poison the chain cache.
    try:
        x509.Certificate.load(data)
    except Exception:
        log.warning("AIA: data from %s is not a valid certificate; ignoring", url)
        return None

    # Cache for offline use
    if cache_dir and data:
        try:
            os.makedirs(cache_dir, exist_ok=True)
            cached_path = os.path.join(cache_dir, f"aia_{url_hash}.der")
            with open(cached_path, "wb") as f:
                f.write(data)
            log.debug(f"AIA: cached cert to {cached_path}")
        except Exception as e:
            log.debug(f"AIA: could not cache cert: {e}")

    return data


def load_ca_chain(assets_dir: str = "") -> list:
    """
    Load all available CA certificates for chain building.

    Sources (in order):
      1. assets/ca_certs/ — bundled certificates (shipped with app)
      2. ~/.signpdf/ca_certs/ — user-added certificates + AIA cache

    Returns a list of asn1crypto.x509.Certificate objects.
    """
    all_certs = []

    # 1. Bundled certificates
    if assets_dir:
        bundled_dir = os.path.join(assets_dir, "ca_certs")
        bundled = _load_certs_from_dir(bundled_dir)
        all_certs.extend(bundled)
        if bundled:
            log.info(f"Loaded {len(bundled)} bundled CA cert(s) from {bundled_dir}")

    # 2. User certificates (includes AIA-cached certs)
    user_dir = _get_user_ca_dir()
    if user_dir:
        user_certs = _load_certs_from_dir(user_dir)
        all_certs.extend(user_certs)
        if user_certs:
            log.info(f"Loaded {len(user_certs)} user CA cert(s) from {user_dir}")

    log.info(f"Total CA chain certificates loaded: {len(all_certs)}")
    return all_certs


def get_ca_chain_file_paths(assets_dir: str = "") -> List[str]:
    """
    Get paths to all CA certificate files (for SimpleSigner.load_pkcs12
    which accepts ca_chain_files as file paths).
    """
    paths = []

    if assets_dir:
        bundled_dir = os.path.join(assets_dir, "ca_certs")
        if os.path.isdir(bundled_dir):
            for f in sorted(os.listdir(bundled_dir)):
                if f.lower().endswith(('.crt', '.pem', '.der', '.cer')):
                    paths.append(os.path.join(bundled_dir, f))

    try:
        from .config import get_app_dir
        user_dir = os.path.join(str(get_app_dir()), "ca_certs")
        if os.path.isdir(user_dir):
            for f in sorted(os.listdir(user_dir)):
                if f.lower().endswith(('.crt', '.pem', '.der', '.cer')):
                    paths.append(os.path.join(user_dir, f))
    except Exception:
        pass

    return paths
