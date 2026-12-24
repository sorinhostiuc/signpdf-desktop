"""
SignPDF -- Signature Verifier
Read and display existing digital signatures from PDF files.
Uses pyHanko for PAdES/CMS signature analysis.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, List, Optional, TypeVar

from .ca_chain import (
    build_relevant_chain,
    cert_fingerprint_sha256,
    dedupe_certificates,
    is_self_signed_certificate,
)
from .i18n import tr

from .pdf_features import unlock_reader

log = logging.getLogger(__name__)

T = TypeVar("T")


def _friendly_sig_error(exc: Exception) -> str:
    """Turn a low-level parse failure into an actionable message.

    A corrupt/truncated signature blob (a malformed CMS in ``/Contents``) makes
    asn1crypto raise e.g. "Insufficient data - <huge> bytes requested but only N
    available". Surfacing that verbatim is meaningless to a user, so map the
    known parse failures to a clear cause instead.
    """
    msg = str(exc)
    low = msg.lower()
    parse_markers = (
        "insufficient data",
        "bytes requested",
        "premature end",
        "truncated",
        "not enough data",
        "invalid length",
        "trailing data",
    )
    if any(m in low for m in parse_markers):
        return tr("verify_sig_corrupt")
    return msg


def _retry_with_backoff(
    func: Callable[[], T],
    max_retries: int = 3,
    base_delay: float = 0.5,
    description: str = "operation",
) -> T:
    """Execute *func* with exponential backoff on failure.

    Delays between retries grow as base_delay * 2^attempt:
        attempt 0 -> base_delay      (0.5 s by default)
        attempt 1 -> base_delay * 2  (1.0 s)
        attempt 2 -> base_delay * 4  (2.0 s)

    Raises the last exception if all retries are exhausted.
    """
    last_exc: Optional[Exception] = None
    for attempt in range(max_retries):
        try:
            return func()
        except Exception as e:
            last_exc = e
            if attempt == max_retries - 1:
                raise
            delay = base_delay * (2 ** attempt)
            log.debug(
                "Retry %d/%d for %s after %.1fs: %s",
                attempt + 1, max_retries, description, delay, e,
            )
            time.sleep(delay)
    # Should never reach here, but keeps type checkers happy
    raise last_exc  # type: ignore[misc]


# Module-level cache for system trust roots (loaded once per session)
_cached_system_trust_roots: Optional[list] = None


@dataclass
class CertInfo:
    """Certificate details from a signature."""
    subject_cn: str = ""
    subject_org: str = ""
    subject_email: str = ""
    issuer_cn: str = ""
    issuer_org: str = ""
    serial_hex: str = ""
    valid_from: str = ""
    valid_until: str = ""
    is_self_signed: bool = False
    fingerprint_sha256: str = ""


@dataclass
class SignatureInfo:
    """Information about a single digital signature in a PDF."""
    field_name: str = ""
    signer_name: str = ""
    signing_date: str = ""
    reason: str = ""
    location: str = ""
    # Validation
    integrity_ok: Optional[bool] = None    # Document not modified after signing
    signature_valid: Optional[bool] = None # Cryptographic signature valid
    trusted: Optional[bool] = None         # Certificate trusted by a CA
    # Coverage
    covers_whole_document: bool = False
    is_latest_revision: bool = False
    # The signed bytes are intact, but the file received later changes that are
    # not ordinary form filling or further signatures. None = could not tell.
    changed_after_signing: Optional[bool] = None
    # Certificate
    cert: CertInfo = field(default_factory=CertInfo)
    # Certificate chain
    chain_depth: int = 0               # number of certs in chain
    chain_certs: List[dict] = field(default_factory=list)  # chain details
    root_ca: str = ""                  # root CA CN if present
    # Timestamp
    has_timestamp: bool = False
    timestamp_date: str = ""
    timestamp_trusted: bool = False    # token valid AND issued by a trusted TSA
    is_document_timestamp: bool = False
    # Validity period / revocation
    expired: bool = False              # certificate no longer valid today
    valid_at_signing: bool = False     # proven by a trusted timestamp
    revoked: bool = False
    revocation_checked: bool = False   # embedded CRL/OCSP evidence was available
    # Errors
    error: str = ""
    # Raw status for debugging
    status_summary: str = ""


@dataclass
class VerificationResult:
    """Result of verifying all signatures in a PDF."""
    pdf_path: str = ""
    total_signatures: int = 0
    signatures: List[SignatureInfo] = field(default_factory=list)
    error: str = ""


def _cert_to_der(c):
    """Convert an asn1crypto certificate object to DER bytes."""
    try:
        return c.dump()
    except Exception:
        return None


def _cert_chain_entry(cert, role: str = "issuer") -> dict:
    cn = _get_name_attr(cert.subject, "common_name")
    org = _get_name_attr(cert.subject, "organization_name")
    issuer_cn = _get_name_attr(cert.issuer, "common_name")
    return {
        "cn": cn,
        "org": org,
        "issuer_cn": issuer_cn,
        "is_self_signed": is_self_signed_certificate(cert),
        "fingerprint_sha256": cert_fingerprint_sha256(cert),
        "role": role,
    }


def _set_chain_info_from_certs(
    sig_info: SignatureInfo,
    signing_cert,
    issuer_certs: list,
) -> None:
    """Store a clean signer -> issuer chain on SignatureInfo."""
    if signing_cert is None:
        sig_info.chain_depth = 0
        sig_info.chain_certs = []
        sig_info.root_ca = ""
        return

    entries = [_cert_chain_entry(signing_cert, "signer")]
    for cert in issuer_certs or []:
        role = "root" if is_self_signed_certificate(cert) else "issuer"
        entries.append(_cert_chain_entry(cert, role))

    sig_info.chain_certs = entries
    sig_info.chain_depth = len(entries)
    root = next((entry for entry in entries if entry.get("is_self_signed")), None)
    sig_info.root_ca = (root.get("cn") or root.get("org") or "") if root else ""


def _apply_validation_path_to_sig_info(status, sig_info: SignatureInfo) -> None:
    """
    Replace the raw CMS certificate bag with pyHanko's validated path.

    pyHanko exposes the actual path from trust anchor to signer. The UI is
    clearer if we display it as signer -> issuer(s), excluding self-signed
    roots by default.
    """
    try:
        validation_path = getattr(status, "validation_path", None)
        signing_cert = getattr(status, "signing_cert", None)
        if validation_path is None or signing_cert is None:
            return
        try:
            path_certs = list(validation_path.iter_certs(include_root=True))
        except Exception:
            path_certs = list(validation_path)
        issuer_certs = build_relevant_chain(
            signing_cert,
            path_certs,
            include_self_signed_roots=False,
        )
        _set_chain_info_from_certs(sig_info, signing_cert, issuer_certs)
    except Exception as e:
        log.debug(f"Could not apply validation path to signature info: {e}")


def _basic_integrity_status(embedded_sig):
    """Compute (intact, valid) cryptographic flags without any trust chain.

    pyHanko's ``EmbeddedPdfSignature`` does not expose ``.intact``/``.valid``
    (those live on the validation *status* object, not the signature). When the
    full chain validation cannot complete (missing intermediate/root CA), run a
    no-trust, no-fetch, soft-fail validation and read the cryptographic flags
    from the returned status. This reports tamper/integrity correctly even for
    untrusted or self-signed certificates. Returns ``(None, None)`` if even this
    minimal check fails, so callers leave the flags as "unknown".
    """
    try:
        from pyhanko.sign.validation import validate_pdf_signature
        from pyhanko_certvalidator import ValidationContext

        vc = ValidationContext(
            trust_roots=[],
            allow_fetching=False,
            revocation_mode="soft-fail",
        )
        status = validate_pdf_signature(
            embedded_sig, signer_validation_context=vc,
        )
        return bool(status.intact), bool(status.valid), _changed_after_signing(status)
    except Exception as e:
        log.debug(f"Basic integrity check failed: {e}")
        return None, None, None


def _changed_after_signing(status) -> Optional[bool]:
    """Whether the file was altered after this signature in a suspicious way.

    ``status.intact`` only covers the bytes that were signed. A PDF can be
    extended afterwards, so text can be painted over a signed page while the
    signed bytes stay untouched. pyHanko compares the revisions: later
    signatures and form filling are fine, anything else is reported as OTHER.
    """
    try:
        from pyhanko.sign.diff_analysis import ModificationLevel
        from pyhanko.sign.validation.status import SignatureCoverageLevel

        coverage = getattr(status, "coverage", None)
        if coverage is not None and coverage < SignatureCoverageLevel.ENTIRE_REVISION:
            return True
        if getattr(status, "docmdp_ok", None) is False:
            return True
        level = getattr(status, "modification_level", None)
        if level is None:
            return None
        return level == ModificationLevel.OTHER
    except Exception as e:
        log.debug(f"Could not evaluate later changes: {e}")
        return None


def _format_local_time(moment) -> str:
    """Timestamps are in UTC; the signing date shown next to them is local."""
    if moment.tzinfo is not None:
        moment = moment.astimezone()
    return moment.strftime("%d.%m.%Y %H:%M:%S")


def _timestamp_is_trusted(ts_status) -> bool:
    return bool(
        ts_status is not None
        and getattr(ts_status, "intact", False)
        and getattr(ts_status, "valid", False)
        and getattr(ts_status, "trusted", False)
    )


def _read_embedded_revocation(reader) -> dict:
    """Certificates, CRLs and OCSP responses stored in the PDF (LTV data)."""
    try:
        from pyhanko.sign.validation.dss import DocumentSecurityStore

        dss = DocumentSecurityStore.read_dss(reader)
        vc = dss.as_validation_context({"allow_fetching": False})
        return {
            "crls": list(vc.crls),
            "ocsps": list(vc.ocsps),
            "other_certs": list(dss.load_certs()),
        }
    except Exception as e:
        # NoDSSFoundError is the ordinary case: signature without LTV data.
        log.debug(f"No embedded revocation data: {e}")
        return {}


def _verify_document_timestamp(embedded_sig, sig_info, extra_trust_roots, embedded) -> None:
    """PAdES-LTA archive timestamps are not signatures of a person."""
    from pyhanko.sign.validation import validate_pdf_timestamp
    from pyhanko_certvalidator import ValidationContext

    kwargs = {
        "allow_fetching": False,
        "revocation_mode": "soft-fail",
        "extra_trust_roots": list(extra_trust_roots),
    }
    kwargs.update({k: v for k, v in embedded.items() if v})
    status = validate_pdf_timestamp(embedded_sig, ValidationContext(**kwargs))
    sig_info.is_document_timestamp = True
    sig_info.integrity_ok = bool(status.intact)
    sig_info.signature_valid = bool(status.valid)
    sig_info.trusted = bool(status.trusted)
    sig_info.changed_after_signing = _changed_after_signing(status)
    sig_info.has_timestamp = True
    sig_info.timestamp_trusted = _timestamp_is_trusted(status)
    sig_info.timestamp_date = _format_local_time(status.timestamp)
    sig_info.status_summary = "document timestamp"


def _apply_validation_status_to_sig_info(status, sig_info: SignatureInfo) -> None:
    """Copy pyHanko validation flags, keeping self-signed distinct from CA-trusted."""
    sig_info.integrity_ok = status.intact
    sig_info.signature_valid = status.valid
    # pyHanko may report a self-signed cert as trusted if we temporarily pass
    # it as a trust root to finish cryptographic validation. In the UI,
    # "trusted" means trusted by an external CA chain, so keep self-signed out.
    sig_info.trusted = bool(status.trusted) and not sig_info.cert.is_self_signed
    sig_info.revoked = bool(getattr(status, "revoked", False))
    if sig_info.revoked:
        sig_info.trusted = False
    sig_info.changed_after_signing = _changed_after_signing(status)


def verify_pdf_signatures(
    pdf_path: str,
    trust_store_paths: Optional[List[str]] = None,
    quick_mode: bool = False,
) -> VerificationResult:
    """
    Read and verify all digital signatures in a PDF file.

    quick_mode: if True, skip network fetching retries and use single-attempt
                validation only.  Used for post-signing auto-verify where
                speed matters more than full chain resolution.

    trust_store_paths: optional list of .pem/.crt files with additional
    trusted CA certificates for chain-of-trust validation.

    Returns a VerificationResult with details about each signature.
    """
    result = VerificationResult(pdf_path=pdf_path)

    try:
        from pyhanko.pdf_utils.reader import PdfFileReader
        from pyhanko.sign.validation import validate_pdf_signature
        from pyhanko.sign.validation.pdf_embedded import EmbeddedPdfSignature
        from pyhanko.sign.fields import enumerate_sig_fields
        from pyhanko_certvalidator import ValidationContext

        # Build trust store: system CAs + app CA certs + user-provided paths
        extra_trust_roots = _load_system_trust_roots()
        if trust_store_paths:
            user_roots = _load_trust_roots(trust_store_paths)
            if user_roots:
                extra_trust_roots.extend(user_roots)
        if extra_trust_roots:
            log.info(f"Loaded {len(extra_trust_roots)} trust root(s) total")

        with open(pdf_path, "rb") as f:
            reader = PdfFileReader(f, strict=False)
            unlock_reader(reader)

            sig_fields = list(enumerate_sig_fields(reader, filled_status=True))

            if not sig_fields:
                result.total_signatures = 0
                return result

            result.total_signatures = len(sig_fields)
            embedded_evidence = _read_embedded_revocation(reader)

            for item in sig_fields:
                # enumerate_sig_fields yields (fq_name, field_value=/V, field_ref)
                # field_ref.get_object() = the field dictionary containing /V
                # EmbeddedPdfSignature needs the field dictionary, NOT /V
                field_name = item[0]
                field_ref = item[2]  # IndirectObject pointing to field dict
                sig_info = SignatureInfo(field_name=field_name)

                try:
                    # Get the actual field dictionary object
                    field_dict = field_ref.get_object()

                    # Create EmbeddedPdfSignature from the field dictionary
                    embedded_sig = EmbeddedPdfSignature(reader, field_dict, field_name)

                    # ── Extract metadata from the CMS content ──
                    # Also collect raw certs from CMS for validation context
                    certs_in_cms = _extract_metadata_from_embedded(embedded_sig, sig_info)

                    if embedded_sig.sig_object.get("/Type") == "/DocTimeStamp":
                        _verify_document_timestamp(
                            embedded_sig, sig_info, extra_trust_roots,
                            embedded_evidence,
                        )
                        result.signatures.append(sig_info)
                        continue

                    # ── Validate the signature ──
                    try:
                        vc_kwargs = _build_vc_kwargs(
                            extra_trust_roots, certs_in_cms, sig_info,
                            embedded_evidence,
                        )

                        status = None
                        ts_warning = ""

                        # Attempt 1: normal validation (no network fetching)
                        try:
                            vc = ValidationContext(**vc_kwargs)
                            status = validate_pdf_signature(
                                embedded_sig,
                                signer_validation_context=vc,
                            )
                        except Exception as e1:
                            err_msg = str(e1).lower()
                            is_path_error = (
                                "path" in err_msg
                                or "build" in err_msg
                                or "validat" in err_msg
                            )
                            if is_path_error:
                                if quick_mode:
                                    # In quick mode, skip retries — fall back
                                    # to basic integrity check immediately
                                    log.debug(
                                        f"Quick mode: skipping retries for "
                                        f"{field_name} ({e1})"
                                    )
                                    (sig_info.integrity_ok,
                                     sig_info.signature_valid,
                                     sig_info.changed_after_signing) = (
                                        _basic_integrity_status(embedded_sig))
                                    sig_info.trusted = False
                                else:
                                    # Attempt 2: retry with allow_fetching=True
                                    # (lets pyhanko download missing intermediates)
                                    # Uses exponential backoff between attempts
                                    log.info(
                                        f"Retrying validation for {field_name} "
                                        f"with allow_fetching=True ({e1})"
                                    )
                                    try:
                                        def _attempt2():
                                            vc_kwargs2 = dict(vc_kwargs)
                                            vc_kwargs2["allow_fetching"] = True
                                            vc2 = ValidationContext(**vc_kwargs2)
                                            return validate_pdf_signature(
                                                embedded_sig,
                                                signer_validation_context=vc2,
                                            )

                                        status = _retry_with_backoff(
                                            _attempt2,
                                            max_retries=2,
                                            base_delay=0.5,
                                            description=f"allow_fetching for {field_name}",
                                        )
                                    except Exception as e2:
                                        # Attempt 2 (with network fetching) also
                                        # failed. The previous "attempt 3" just
                                        # re-ran attempt 1's exact context (it
                                        # never actually skipped the timestamp),
                                        # so it only added blocking retries with
                                        # no new outcome. Go straight to the basic
                                        # integrity/validity fallback instead.
                                        log.info(
                                            f"Validation with fetching failed for "
                                            f"{field_name}; using basic integrity "
                                            f"check ({e2})"
                                        )
                                        if status is None:
                                            ts_warning = "timestamp not validated (CA missing)"
                                            (sig_info.integrity_ok,
                                             sig_info.signature_valid,
                                             sig_info.changed_after_signing) = (
                                                _basic_integrity_status(
                                                    embedded_sig))
                                            sig_info.trusted = False
                                            # Try to detect timestamp presence from CMS
                                            _detect_timestamp_from_cms(
                                                embedded_sig, sig_info,
                                            )
                                            if sig_info.has_timestamp and not sig_info.timestamp_date:
                                                ts_warning = "timestamp present, not validated (CA missing)"
                            else:
                                raise  # Re-raise non-path errors

                        # pyHanko reports a missing issuer as "not trusted"
                        # instead of raising, so the retry above never ran for
                        # the usual case of an intermediate that is not
                        # embedded. Fetch it once, only on explicit verification.
                        if (
                            status is not None
                            and not quick_mode
                            and not status.trusted
                            and not getattr(status, "revoked", False)
                            and not sig_info.cert.is_self_signed
                            and getattr(status, "validation_path", None) is None
                        ):
                            try:
                                fetched = validate_pdf_signature(
                                    embedded_sig,
                                    signer_validation_context=ValidationContext(
                                        **{**vc_kwargs, "allow_fetching": True}
                                    ),
                                )
                                if fetched.trusted or getattr(fetched, "revoked", False):
                                    status = fetched
                            except Exception as fetch_err:
                                log.info(f"Issuer download failed for {field_name}: {fetch_err}")

                        # A trusted timestamp proves when the signature existed,
                        # so an expired certificate is judged at that moment.
                        ts_status = getattr(status, "timestamp_validity", None)
                        if (
                            status is not None
                            and sig_info.expired
                            and not status.trusted
                            and not getattr(status, "revoked", False)
                            and _timestamp_is_trusted(ts_status)
                        ):
                            try:
                                at_signing = validate_pdf_signature(
                                    embedded_sig,
                                    signer_validation_context=ValidationContext(
                                        **{**vc_kwargs, "moment": ts_status.timestamp}
                                    ),
                                    ts_validation_context=ValidationContext(**vc_kwargs),
                                )
                                if at_signing.trusted:
                                    status = at_signing
                                    sig_info.valid_at_signing = True
                            except Exception as moment_err:
                                log.debug(f"Validation at signing time failed: {moment_err}")

                        # ── Process validated status ──
                        if status is not None:
                            _apply_validation_status_to_sig_info(status, sig_info)
                            _apply_validation_path_to_sig_info(status, sig_info)
                            if hasattr(status, "coverage"):
                                sig_info.covers_whole_document = (
                                    status.coverage.name == "ENTIRE_FILE"
                                )

                            # Timestamp
                            if (
                                hasattr(status, "timestamp_validity")
                                and status.timestamp_validity is not None
                            ):
                                sig_info.has_timestamp = True
                                try:
                                    ts_info = status.timestamp_validity
                                    sig_info.timestamp_trusted = (
                                        _timestamp_is_trusted(ts_info)
                                    )
                                    if hasattr(ts_info, "timestamp"):
                                        sig_info.timestamp_date = (
                                            _format_local_time(ts_info.timestamp)
                                        )
                                except Exception:
                                    pass
                            else:
                                # Even if pyhanko didn't validate timestamp,
                                # check if one exists in the CMS
                                _detect_timestamp_from_cms(
                                    embedded_sig, sig_info,
                                )

                        # Build summary
                        parts = []
                        parts.append(
                            "integrity OK"
                            if sig_info.integrity_ok
                            else "integrity BROKEN"
                        )
                        if sig_info.changed_after_signing:
                            parts.append("document changed after signing")
                        if sig_info.revoked:
                            parts.append("certificate REVOKED")
                        parts.append(
                            "signature valid"
                            if sig_info.signature_valid
                            else "signature invalid"
                        )
                        if sig_info.cert.is_self_signed:
                            parts.append("self-signed certificate")
                        elif status is not None and sig_info.trusted:
                            parts.append("trusted certificate (CA)")
                        else:
                            parts.append("certificate not validated")

                        if ts_warning:
                            parts.append(ts_warning)
                        elif sig_info.has_timestamp:
                            parts.append("timestamp OK" if sig_info.timestamp_trusted
                                         else "timestamp present, not verified")
                        else:
                            parts.append("no timestamp")
                        sig_info.status_summary = " | ".join(parts)

                    except Exception as val_err:
                        # If validation fails completely, still try basic
                        # integrity check
                        log.warning(
                            f"Validation error for {field_name}: {val_err}"
                        )
                        try:
                            (sig_info.integrity_ok,
                             sig_info.signature_valid,
                             sig_info.changed_after_signing) = (
                                _basic_integrity_status(embedded_sig))
                            sig_info.trusted = False
                            _detect_timestamp_from_cms(
                                embedded_sig, sig_info,
                            )
                            parts = []
                            parts.append(
                                "integrity OK"
                                if sig_info.integrity_ok
                                else "integrity BROKEN"
                            )
                            parts.append(
                                "signature valid"
                                if sig_info.signature_valid
                                else "signature invalid"
                            )
                            if sig_info.cert.is_self_signed:
                                parts.append("self-signed certificate")
                            else:
                                parts.append("certificate not validated")
                            sig_info.status_summary = " | ".join(parts)
                        except Exception:
                            sig_info.status_summary = (
                                f"Validation error: {val_err}"
                            )

                except Exception as e:
                    sig_info.error = _friendly_sig_error(e)
                    # Keep the raw exception in the log for diagnostics.
                    log.warning(f"Error processing signature {field_name}: {e}")

                result.signatures.append(sig_info)

    except ImportError as ie:
        result.error = f"Required library missing: {ie}"
        log.error(f"Import error for signature verification: {ie}")

    except Exception as e:
        result.error = str(e)
        log.error(f"Error verifying signatures in {pdf_path}: {e}", exc_info=True)

    return result


def _build_vc_kwargs(
    extra_trust_roots: list,
    certs_in_cms: list,
    sig_info: SignatureInfo,
    embedded: Optional[dict] = None,
) -> dict:
    """Build keyword arguments for ValidationContext.

    Configures trust roots, other certs, and revocation mode based on
    whether the signer certificate is self-signed or CA-issued.
    """
    vc_kwargs: dict = {
        "allow_fetching": False,
        "revocation_mode": "soft-fail",
    }
    if extra_trust_roots:
        vc_kwargs["extra_trust_roots"] = list(extra_trust_roots)

    # For self-signed certs, add the cert itself as a trust root so pyhanko
    # can validate integrity/signature without failing on path-building.
    if sig_info.cert.is_self_signed and certs_in_cms:
        vc_kwargs["trust_roots"] = [certs_in_cms[0]]
    elif certs_in_cms and len(certs_in_cms) > 1:
        # For CA-signed certs, pass intermediate/root certs from the CMS
        # They only help building the path. A root shipped inside the PDF is
        # never trusted because of that: anyone can put one there.
        vc_kwargs["other_certs"] = list(certs_in_cms[1:])

    embedded = embedded or {}
    if embedded.get("other_certs"):
        vc_kwargs.setdefault("other_certs", []).extend(embedded["other_certs"])
    for key in ("crls", "ocsps"):
        if embedded.get(key):
            vc_kwargs[key] = list(embedded[key])
            sig_info.revocation_checked = True

    return vc_kwargs


def _detect_timestamp_from_cms(embedded_sig, sig_info: SignatureInfo):
    """Detect timestamp presence from CMS unsigned attributes.

    Checks for a timestamp token in the signer's unsigned attributes,
    even if full timestamp validation was not possible.
    Sets sig_info.has_timestamp and sig_info.timestamp_date if found.
    """
    try:
        signed_data = embedded_sig.signed_data
        if signed_data is None:
            return
        si = signed_data["signer_infos"][0]
        unsigned_attrs = si["unsigned_attrs"]
        if unsigned_attrs is None:
            return
        for attr in unsigned_attrs:
            oid = attr["type"].dotted
            # 1.2.840.113549.1.9.16.2.14 = id-smime-aa-timeStampToken
            if oid == "1.2.840.113549.1.9.16.2.14":
                sig_info.has_timestamp = True
                # Try to extract the timestamp date from the token
                try:
                    from asn1crypto import cms as asn1_cms
                    ts_token_data = attr["values"][0].parsed
                    if ts_token_data is None:
                        ts_token_data = attr["values"][0]
                    # The value is a ContentInfo wrapping SignedData
                    if hasattr(ts_token_data, "native"):
                        pass  # Try to decode
                    # Try to get the signing time from encap_content_info
                    ts_content = ts_token_data["content"]
                    if hasattr(ts_content, "parsed"):
                        ts_content = ts_content.parsed
                    ts_si = ts_content["signer_infos"][0]
                    if ts_si["signed_attrs"]:
                        for sa in ts_si["signed_attrs"]:
                            sa_oid = sa["type"].dotted
                            if sa_oid == "1.2.840.113549.1.9.5":
                                ts_time = sa["values"][0].parsed
                                if isinstance(ts_time, datetime):
                                    sig_info.timestamp_date = _format_local_time(ts_time)
                                break
                except Exception as te:
                    log.debug(f"Could not parse timestamp token date: {te}")
                break
    except Exception as e:
        log.debug(f"Could not detect timestamp from CMS: {e}")


def _extract_metadata_from_embedded(embedded_sig, sig_info: SignatureInfo) -> list:
    """Extract signer name, date, reason, location, certificate info from EmbeddedPdfSignature.

    Returns the list of raw asn1crypto certificate objects found in the CMS,
    so the caller can feed them into the ValidationContext for chain building.
    """
    try:
        # ── PDF-level metadata (Reason, Location, Name, M) ──
        try:
            sig_dict = embedded_sig.sig_object
            if sig_dict is not None:
                reason = sig_dict.get("/Reason")
                if reason:
                    sig_info.reason = str(reason)
                location = sig_dict.get("/Location")
                if location:
                    sig_info.location = str(location)
                name = sig_dict.get("/Name")
                if name:
                    sig_info.signer_name = str(name)
                m_date = sig_dict.get("/M")
                m_date = getattr(m_date, "decrypted", m_date)
                if m_date:
                    sig_info.signing_date = _parse_pdf_date(str(m_date))
        except Exception as e:
            log.debug(f"Could not read sig dict metadata: {e}")

        # ── CMS-level data ──
        try:
            signed_data = embedded_sig.signed_data
        except Exception:
            signed_data = None

        if signed_data is None:
            return []

        # ── Extract signer certificate ──
        certs_in_cms = []
        try:
            if signed_data["certificates"]:
                for cert_choice in signed_data["certificates"]:
                    cert = cert_choice.chosen
                    # Only keep real asn1crypto Certificate objects
                    if isinstance(cert, bytes):
                        continue
                    if hasattr(cert, "subject") and hasattr(cert, "issuer"):
                        try:
                            _ = cert.subject.hashable
                            certs_in_cms.append(cert)
                        except Exception:
                            pass
        except Exception:
            pass
        certs_in_cms = dedupe_certificates(certs_in_cms)

        if certs_in_cms:
            # First cert is usually the signer
            signer_cert = certs_in_cms[0]

            # Try to find the actual signer cert from signer_infos
            try:
                si = signed_data["signer_infos"][0]
                sid = si["sid"]
                if sid.name == "issuer_and_serial_number":
                    target_serial = sid.chosen["serial_number"].native
                    for c in certs_in_cms:
                        if c.serial_number == target_serial:
                            signer_cert = c
                            break
            except Exception:
                pass

            ci = sig_info.cert
            ci.subject_cn = _get_name_attr(signer_cert.subject, "common_name")
            ci.subject_org = _get_name_attr(signer_cert.subject, "organization_name")
            ci.subject_email = _get_name_attr(signer_cert.subject, "email_address")

            if not sig_info.signer_name:
                sig_info.signer_name = ci.subject_cn or ci.subject_org or "Unknown"

            ci.issuer_cn = _get_name_attr(signer_cert.issuer, "common_name")
            ci.issuer_org = _get_name_attr(signer_cert.issuer, "organization_name")

            ci.is_self_signed = is_self_signed_certificate(signer_cert)

            try:
                not_before = signer_cert["tbs_certificate"]["validity"]["not_before"].native
                not_after = signer_cert["tbs_certificate"]["validity"]["not_after"].native
                ci.valid_from = not_before.strftime("%d.%m.%Y") if not_before else ""
                ci.valid_until = not_after.strftime("%d.%m.%Y") if not_after else ""
                if not_after:
                    sig_info.expired = not_after < datetime.now(timezone.utc)
            except Exception:
                pass

            try:
                ci.serial_hex = format(signer_cert.serial_number, "X")
            except Exception:
                pass
            ci.fingerprint_sha256 = cert_fingerprint_sha256(signer_cert)

            # ── Chain info ──
            issuer_certs = build_relevant_chain(
                signer_cert,
                certs_in_cms,
                include_self_signed_roots=False,
            )
            _set_chain_info_from_certs(sig_info, signer_cert, issuer_certs)
            certs_in_cms = [signer_cert] + issuer_certs

        # ── Signing time from CMS signed attributes ──
        if not sig_info.signing_date:
            try:
                si = signed_data["signer_infos"][0]
                if si["signed_attrs"]:
                    for attr in si["signed_attrs"]:
                        oid = attr["type"].dotted
                        if oid == "1.2.840.113549.1.9.5":  # signingTime
                            signing_time = attr["values"][0].parsed
                            if isinstance(signing_time, datetime):
                                sig_info.signing_date = signing_time.strftime("%d.%m.%Y %H:%M:%S")
                            break
            except Exception:
                pass

        return certs_in_cms

    except Exception as e:
        log.debug(f"Could not extract metadata: {e}")
        return []


def _load_system_trust_roots() -> list:
    """Load trust roots from system CA bundle (certifi) and app's ca_certs/ directory.

    This ensures that well-known CAs (DigiCert, Let's Encrypt, etc.) are available
    for validating timestamp responder certificates and other chain-of-trust paths.
    Results are cached at module level so they're loaded only once per session.
    """
    global _cached_system_trust_roots
    if _cached_system_trust_roots is not None:
        return list(_cached_system_trust_roots)  # return a copy

    roots = []

    # 1. Load from certifi (Mozilla's curated CA bundle)
    try:
        import certifi
        certifi_path = certifi.where()
        certifi_roots = _load_trust_roots([certifi_path])
        if certifi_roots:
            roots.extend(certifi_roots)
            log.debug(f"Loaded {len(certifi_roots)} system CA(s) from certifi")
    except ImportError:
        log.debug("certifi not available, trying ssl fallback")
        # Fallback: try system SSL cert file
        try:
            import ssl
            default_paths = ssl.get_default_verify_paths()
            candidates = [
                default_paths.cafile,
                default_paths.openssl_cafile,
            ]
            for ca_path in candidates:
                if ca_path and Path(ca_path).exists():
                    ssl_roots = _load_trust_roots([ca_path])
                    if ssl_roots:
                        roots.extend(ssl_roots)
                        log.debug(f"Loaded {len(ssl_roots)} system CA(s) from {ca_path}")
                        break
        except Exception as e:
            log.debug(f"Could not load system CAs via ssl: {e}")

    # 2. Load the bundled Romanian qualified CA roots AND the user's CA dir.
    #    Use get_assets_dir() so this resolves inside a PyInstaller bundle
    #    (sys._MEIPASS/assets). The old __file__-relative path pointed at a
    #    non-existent src/assets/ca_certs in the packaged app, so NO Romanian
    #    roots loaded there — which is exactly why qualified RO signatures
    #    (DigiSign/certSIGN/...) showed as "untrusted" only in the built app.
    ca_dirs = []
    try:
        from .config import get_assets_dir
        ca_dirs.append(Path(get_assets_dir()) / "ca_certs")
    except Exception:
        pass
    # Fallback for the source-tree layout.
    ca_dirs.append(Path(__file__).resolve().parent.parent / "assets" / "ca_certs")
    # User-added / auto-synced roots (~/.signpdf/ca_certs/).
    try:
        from .ca_chain import _get_user_ca_dir
        user_ca = _get_user_ca_dir()
        if user_ca:
            ca_dirs.append(Path(user_ca))
    except Exception:
        pass

    _seen_dirs = set()
    for ca_dir in ca_dirs:
        try:
            key = str(ca_dir.resolve())
        except Exception:
            key = str(ca_dir)
        if key in _seen_dirs:
            continue
        _seen_dirs.add(key)
        try:
            if ca_dir.is_dir():
                cert_files = list(ca_dir.glob("*.crt")) + list(ca_dir.glob("*.pem"))
                if cert_files:
                    app_roots = _load_trust_roots([str(f) for f in cert_files])
                    if app_roots:
                        roots.extend(app_roots)
                        log.debug(f"Loaded {len(app_roots)} app CA(s) from {ca_dir}")
        except Exception as e:
            log.debug(f"Could not load app CAs from {ca_dir}: {e}")

    if not roots:
        # A failed/partial load (e.g. unreadable certifi bundle) must not be
        # cached as "no trust" for the whole session — log it and retry next
        # call, otherwise every signature would wrongly read as untrusted.
        log.error("No system trust roots could be loaded; will retry on next call")
        return []

    # The same root can come from several sources (bundled assets + the user
    # CA dir); collapse duplicates so the trust set stays clean.
    roots = dedupe_certificates(roots)
    _cached_system_trust_roots = roots
    return list(roots)  # return a copy


def _load_trust_roots(paths: List[str]) -> list:
    """Load PEM/CRT certificate files as asn1crypto Certificate objects for pyhanko_certvalidator.

    ValidationContext expects asn1crypto.x509.Certificate objects (not DER bytes)
    for trust_roots and extra_trust_roots parameters.
    """
    from asn1crypto import x509 as asn1_x509

    roots = []
    for path in paths:
        try:
            p = Path(path)
            if not p.exists():
                log.warning(f"Trust store file not found: {path}")
                continue
            raw = p.read_bytes()
            # Try PEM first
            try:
                certs = []
                begin_marker = b"-----BEGIN CERTIFICATE-----"
                end_marker = b"-----END CERTIFICATE-----"
                # Extract each PEM block individually
                remaining = raw
                while begin_marker in remaining:
                    start = remaining.find(begin_marker)
                    end = remaining.find(end_marker, start)
                    if end < 0:
                        break
                    pem_block = remaining[start:end + len(end_marker)]
                    try:
                        import base64
                        # Strip PEM headers and decode to DER
                        pem_lines = pem_block.decode("ascii").strip().splitlines()
                        b64_data = "".join(
                            line for line in pem_lines
                            if not line.startswith("-----")
                        )
                        der_data = base64.b64decode(b64_data)
                        cert_obj = asn1_x509.Certificate.load(der_data)
                        certs.append(cert_obj)
                    except Exception as ce:
                        log.debug(f"Failed to parse PEM block in {path}: {ce}")
                    remaining = remaining[end + len(end_marker):]
                if certs:
                    roots.extend(certs)
                    log.debug(f"Loaded {len(certs)} CA cert(s) from {path}")
                else:
                    raise ValueError("No PEM certificates found")
            except Exception:
                # Try DER
                try:
                    cert_obj = asn1_x509.Certificate.load(p.read_bytes())
                    roots.append(cert_obj)
                    log.debug(f"Loaded DER CA cert from {path}")
                except Exception as e2:
                    log.warning(f"Could not load cert from {path}: {e2}")
        except Exception as e:
            log.warning(f"Error reading trust store {path}: {e}")
    return roots


def _get_name_attr(name, attr_name: str) -> str:
    """Extract a named attribute from an X.509 Name (asn1crypto)."""
    try:
        # Iterate through RDN sequences to find the attribute
        for rdn in name.chosen:
            for attr in rdn:
                if attr["type"].native == attr_name:
                    val = attr["value"].native
                    return str(val) if val else ""
    except Exception:
        pass
    return ""


def _parse_pdf_date(raw: str) -> str:
    """Parse a PDF date string like D:20240215120000+02'00' into a human-readable format."""
    try:
        raw = raw.replace("D:", "").replace("'", "")
        # Take first 14 chars: YYYYMMDDHHmmSS
        dt_str = raw[:14]
        dt = datetime.strptime(dt_str, "%Y%m%d%H%M%S")
        return dt.strftime("%d.%m.%Y %H:%M:%S")
    except Exception:
        return raw


def get_signature_count(pdf_path: str) -> int:
    """Quick check: how many signatures does a PDF have? Returns 0 on error."""
    try:
        from pyhanko.pdf_utils.reader import PdfFileReader
        from pyhanko.sign.fields import enumerate_sig_fields

        with open(pdf_path, "rb") as f:
            reader = PdfFileReader(f, strict=False)
            unlock_reader(reader)
            return len(list(enumerate_sig_fields(reader)))
    except Exception:
        return 0


def get_signer_names(pdf_path: str) -> List[str]:
    """Quick extraction of signer names from a PDF's digital signatures.

    Returns a list of signer names (from /Name field and certificate CN).
    Lightweight — does NOT perform full cryptographic verification.
    Returns empty list on error or if no signatures.
    """
    names = []
    try:
        from pyhanko.pdf_utils.reader import PdfFileReader
        from pyhanko.sign.fields import enumerate_sig_fields
        from pyhanko.sign.validation.pdf_embedded import EmbeddedPdfSignature

        with open(pdf_path, "rb") as f:
            reader = PdfFileReader(f, strict=False)
            unlock_reader(reader)
            sig_fields = list(enumerate_sig_fields(reader, filled_status=True))

            for item in sig_fields:
                field_ref = item[2]
                try:
                    field_dict = field_ref.get_object()
                    embedded_sig = EmbeddedPdfSignature(reader, field_dict)

                    # 1. Try /Name from sig dictionary
                    try:
                        sig_dict = field_dict.get("/V")
                        if sig_dict:
                            sig_obj = sig_dict.get_object() if hasattr(sig_dict, 'get_object') else sig_dict
                            name = sig_obj.get("/Name")
                            if name:
                                names.append(str(name).strip())
                    except Exception:
                        pass

                    # 2. Try CN from certificate
                    try:
                        signed_data = embedded_sig.signed_data
                        if signed_data and signed_data["certificates"]:
                            for cert_choice in signed_data["certificates"]:
                                cert = cert_choice.chosen
                                if isinstance(cert, bytes):
                                    continue
                                if hasattr(cert, "subject"):
                                    try:
                                        cn = _get_name_attr(cert.subject, "common_name")
                                        if cn and cn not in names:
                                            names.append(cn)
                                    except Exception:
                                        pass
                                    break  # first cert is usually the signer
                    except Exception:
                        pass

                except Exception:
                    continue

    except Exception:
        pass
    return names


def is_signed_by_user(pdf_path: str, user_identifiers: List[str]) -> bool:
    """Check if a PDF was already signed by the current user.

    Compares signer names from the PDF against the user's identifiers
    (display_name, name_variants, certificate CN, etc.).
    Uses case-insensitive substring matching.

    Args:
        pdf_path: Path to the PDF file.
        user_identifiers: List of strings that identify the user
            (e.g. ["Ion Popescu", "Popescu Ion", "POPESCU ION"]).

    Returns:
        True if any signer name matches any user identifier.
    """
    if not user_identifiers:
        return False

    signer_names = get_signer_names(pdf_path)
    if not signer_names:
        return False

    # Normalize for comparison
    user_lower = [uid.strip().lower() for uid in user_identifiers if uid.strip()]
    if not user_lower:
        return False

    for signer in signer_names:
        signer_lower = signer.strip().lower()
        if not signer_lower:
            continue
        for uid in user_lower:
            # Match if either contains the other (handles "Ion Popescu" vs "Popescu Ion")
            if uid in signer_lower or signer_lower in uid:
                return True
    return False
