"""EU Trusted List (LOTL/TSL) lookup helpers for qualified certificates."""
from __future__ import annotations

import base64
import hashlib
import logging
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Optional
from urllib.parse import urlparse

import certifi
import requests
from asn1crypto import x509
from cryptography import x509 as crypto_x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from .config import get_app_dir

log = logging.getLogger(__name__)

LOTL_URL = "https://ec.europa.eu/tools/lotl/eu-lotl.xml"

DS_NS = "http://www.w3.org/2000/09/xmldsig#"
TSL_NS = "http://uri.etsi.org/02231/v2#"
SERVICE_TYPE_CA_QC = "http://uri.etsi.org/TrstSvc/Svctype/CA/QC"
SERVICE_STATUS_GRANTED = "http://uri.etsi.org/TrstSvc/TrustedList/Svcstatus/granted"
QC_STATEMENTS_OID = "1.3.6.1.5.5.7.1.3"

SIGNATURE_QUALIFIERS = {
    "http://uri.etsi.org/TrstSvc/TrustedList/SvcInfoExt/ForeSignatures",
    "http://uri.etsi.org/TrstSvc/TrustedList/SvcInfoExt/QCForESig",
}
SEAL_ONLY_QUALIFIERS = {
    "http://uri.etsi.org/TrstSvc/TrustedList/SvcInfoExt/ForeSeals",
    "http://uri.etsi.org/TrstSvc/TrustedList/SvcInfoExt/QCForESeal",
}
NOT_QUALIFIED_QUALIFIER = "http://uri.etsi.org/TrstSvc/TrustedList/SvcInfoExt/NotQualified"
QSCD_QUALIFIERS = {
    "http://uri.etsi.org/TrstSvc/TrustedList/SvcInfoExt/QCWithQSCD",
    "http://uri.etsi.org/TrstSvc/TrustedList/SvcInfoExt/QCSSCD",
    "http://uri.etsi.org/TrstSvc/TrustedList/SvcInfoExt/QCQSCDStatusAsInCert",
    "http://uri.etsi.org/TrstSvc/TrustedList/SvcInfoExt/QCSSCDStatusAsInCert",
}

ENVELOPED_SIGNATURE_TRANSFORM = "http://www.w3.org/2000/09/xmldsig#enveloped-signature"
EXC_C14N = "http://www.w3.org/2001/10/xml-exc-c14n#"
EXC_C14N_COMMENTS = "http://www.w3.org/2001/10/xml-exc-c14n#WithComments"
INC_C14N = "http://www.w3.org/TR/2001/REC-xml-c14n-20010315"
INC_C14N_COMMENTS = "http://www.w3.org/TR/2001/REC-xml-c14n-20010315#WithComments"
C14N11 = "http://www.w3.org/2006/12/xml-c14n11"
C14N11_COMMENTS = "http://www.w3.org/2006/12/xml-c14n11#WithComments"

_C14N_ALGORITHMS = {
    EXC_C14N,
    EXC_C14N_COMMENTS,
    INC_C14N,
    INC_C14N_COMMENTS,
    C14N11,
    C14N11_COMMENTS,
}
_DIGEST_HASHLIB = {
    "http://www.w3.org/2000/09/xmldsig#sha1": "sha1",
    "http://www.w3.org/2001/04/xmlenc#sha256": "sha256",
    "http://www.w3.org/2001/04/xmldsig-more#sha384": "sha384",
    "http://www.w3.org/2001/04/xmlenc#sha512": "sha512",
}
_SIGNATURE_HASHES = {
    "http://www.w3.org/2000/09/xmldsig#rsa-sha1": hashes.SHA1,
    "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256": hashes.SHA256,
    "http://www.w3.org/2001/04/xmldsig-more#rsa-sha384": hashes.SHA384,
    "http://www.w3.org/2001/04/xmldsig-more#rsa-sha512": hashes.SHA512,
    "http://www.w3.org/2001/04/xmldsig-more#ecdsa-sha256": hashes.SHA256,
    "http://www.w3.org/2001/04/xmldsig-more#ecdsa-sha384": hashes.SHA384,
    "http://www.w3.org/2001/04/xmldsig-more#ecdsa-sha512": hashes.SHA512,
}


@dataclass
class XmlSignatureCheckResult:
    status: str = "unknown"  # valid, invalid, unsigned, fallback, skipped
    message: str = ""
    source: str = ""
    signature_method: str = ""
    digest_methods: list[str] = field(default_factory=list)
    signer_subject: str = ""
    signer_sha256: str = ""
    # The document was altered or signed by somebody else. Unlike an
    # unsupported algorithm, this must never be papered over by the fallback.
    rejected: bool = False
    fallback_used: bool = False

    @property
    def is_valid(self) -> bool:
        return self.status == "valid"


@dataclass
class TrustedListPointer:
    country: str
    url: str
    mime_type: str = ""
    tsl_type: str = ""
    operator_name: str = ""
    # Certificates the LOTL announces as allowed to sign this national list.
    signer_sha256: set[str] = field(default_factory=set)


@dataclass
class TrustedListService:
    country: str = ""
    tsl_url: str = ""
    provider_name: str = ""
    service_name: str = ""
    service_type: str = ""
    service_status: str = ""
    status_starting_time: str = ""
    qualifiers: list[str] = field(default_factory=list)
    # (qualifier URIs, CriteriaList element): valid only for certificates that
    # meet the criteria.
    qualifications: list[tuple[list[str], Any]] = field(default_factory=list)
    x509_subject_names: list[str] = field(default_factory=list)
    x509_ski_values: list[bytes] = field(default_factory=list)
    x509_certs: list[x509.Certificate] = field(default_factory=list)

    @property
    def status_tail(self) -> str:
        return self.service_status.rsplit("/", 1)[-1] if self.service_status else ""

    @property
    def service_type_tail(self) -> str:
        return self.service_type.rsplit("/", 1)[-1] if self.service_type else ""

    @property
    def qscd_status(self) -> str:
        if any(q in QSCD_QUALIFIERS for q in self.qualifiers):
            return "qscd"
        return "not_checked"


@dataclass
class TrustedListValidationResult:
    status: str = "unknown"  # qualified, not_qualified, unknown, error
    message: str = ""
    country: str = ""
    tsl_url: str = ""
    provider_name: str = ""
    service_name: str = ""
    service_type: str = ""
    service_status: str = ""
    status_starting_time: str = ""
    qscd_status: str = "not_checked"
    matched_by: str = ""
    checked_at: str = ""
    warnings: list[str] = field(default_factory=list)
    lotl_signature_status: str = ""
    tsl_signature_status: str = ""
    source_security: str = ""
    xml_signature_fallback_used: bool = False

    @property
    def is_qualified(self) -> bool:
        return self.status == "qualified"

    @classmethod
    def unknown(cls, message: str, *, country: str = "", warnings: Optional[list[str]] = None) -> "TrustedListValidationResult":
        return cls(
            status="unknown",
            message=message,
            country=country,
            warnings=warnings or [],
            checked_at=_now_iso(),
        )

    @classmethod
    def error(cls, message: str, *, country: str = "", warnings: Optional[list[str]] = None) -> "TrustedListValidationResult":
        return cls(
            status="error",
            message=message,
            country=country,
            warnings=warnings or [],
            checked_at=_now_iso(),
        )

    @classmethod
    def from_service(
        cls,
        status: str,
        message: str,
        service: TrustedListService,
        *,
        matched_by: str = "",
        warnings: Optional[list[str]] = None,
    ) -> "TrustedListValidationResult":
        return cls(
            status=status,
            message=message,
            country=service.country,
            tsl_url=service.tsl_url,
            provider_name=service.provider_name,
            service_name=service.service_name,
            service_type=service.service_type,
            service_status=service.service_status,
            status_starting_time=service.status_starting_time,
            qscd_status=service.qscd_status,
            matched_by=matched_by,
            checked_at=_now_iso(),
            warnings=warnings or [],
        )


class TrustedListClient:
    """Download and cache the EU LOTL and national trusted lists."""

    def __init__(
        self,
        *,
        cache_dir: Optional[Path] = None,
        lotl_url: str = LOTL_URL,
        timeout: float = 20.0,
        max_cache_age: timedelta = timedelta(hours=24),
        verify_xml_signature: bool = True,
        allow_tls_cache_fallback: bool = True,
    ) -> None:
        self.cache_dir = Path(cache_dir) if cache_dir else get_app_dir() / "trusted_lists"
        self.lotl_url = lotl_url
        self.timeout = timeout
        self.max_cache_age = max_cache_age
        self.verify_xml_signature = verify_xml_signature
        self.allow_tls_cache_fallback = allow_tls_cache_fallback
        self._signature_results: dict[str, XmlSignatureCheckResult] = {}

    def get_lotl(self, *, refresh: bool = False) -> bytes:
        return self.get_xml(self.lotl_url, refresh=refresh)

    def get_xml(
        self, url: str, *, refresh: bool = False, allowed_signers: Optional[set[str]] = None
    ) -> bytes:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        cache_path = self._cache_path(url)
        if not refresh and _is_fresh(cache_path, self.max_cache_age):
            try:
                data = cache_path.read_bytes()
                self._verify_or_record_xml(
                    url, data, source="cache", allowed_signers=allowed_signers)
                return data
            except Exception as exc:
                log.warning("Discarding unusable trusted-list cache for %s: %s", url, exc)
        try:
            data = _download(url, timeout=self.timeout)
            self._verify_or_record_xml(url, data, source="tls", allowed_signers=allowed_signers)
            partial = cache_path.with_name(cache_path.name + ".part")
            partial.write_bytes(data)
            partial.replace(cache_path)
            return data
        except Exception:
            if cache_path.exists():
                log.info("Using stale trusted-list cache for %s", url)
                data = cache_path.read_bytes()
                self._verify_or_record_xml(
                    url, data, source="stale-cache", allowed_signers=allowed_signers)
                return data
            raise

    def get_member_tsl(self, pointer: TrustedListPointer, *, refresh: bool = False) -> bytes:
        return self.get_xml(
            pointer.url, refresh=refresh, allowed_signers=pointer.signer_sha256)

    def pointers(self, *, refresh: bool = False) -> list[TrustedListPointer]:
        return parse_lotl_pointers(self.get_lotl(refresh=refresh))

    def pointer_for_country(self, country: str, *, refresh: bool = False) -> Optional[TrustedListPointer]:
        country = (country or "").upper()
        if not country:
            return None
        for pointer in self.pointers(refresh=refresh):
            if pointer.country.upper() == country:
                return pointer
        return None

    def signature_result(self, url: str) -> XmlSignatureCheckResult:
        return self._signature_results.get(url, XmlSignatureCheckResult(status="unknown"))

    def _verify_or_record_xml(
        self, url: str, data: bytes, *, source: str, allowed_signers: Optional[set[str]] = None
    ) -> None:
        # A captive portal or a proxy answers 200 with a web page. Caching that
        # would block every check for a day.
        _require_trusted_list(data)
        if not self.verify_xml_signature:
            self._signature_results[url] = XmlSignatureCheckResult(
                status="skipped",
                message="XML signature verification disabled.",
                source=source,
            )
            return
        result = verify_xml_signature(data)
        result.source = source
        if (
            result.status == "valid"
            and allowed_signers
            and result.signer_sha256 not in allowed_signers
        ):
            result.status = "invalid"
            result.rejected = True
            result.message = "The list is not signed by a certificate announced in the EU LOTL."
        if result.rejected:
            raise ValueError(f"Trusted list rejected for {url}: {result.message}")
        if result.status != "valid":
            if not self.allow_tls_cache_fallback:
                raise ValueError(f"Trusted-list XML signature verification failed for {url}: {result.message}")
            result = XmlSignatureCheckResult(
                status="fallback",
                message=f"{result.message}; using {source} TLS/cache fallback.",
                source=source,
                signature_method=result.signature_method,
                digest_methods=result.digest_methods,
                signer_subject=result.signer_subject,
                fallback_used=True,
            )
        self._signature_results[url] = result

    def _cache_path(self, url: str) -> Path:
        parsed = urlparse(url)
        suffix = Path(parsed.path).suffix or ".xml"
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:20]
        country_hint = Path(parsed.path).stem[:24] or "trusted-list"
        safe_hint = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in country_hint)
        return self.cache_dir / f"{safe_hint}-{digest}{suffix}"


def _require_trusted_list(data: bytes) -> None:
    import xml.etree.ElementTree as ET

    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ValueError(f"The answer is not a trusted list: {exc}") from exc
    if _local_name(root.tag) != "TrustServiceStatusList":
        raise ValueError("The answer is not a trusted list.")


def parse_lotl_pointers(xml_bytes: bytes) -> list[TrustedListPointer]:
    import xml.etree.ElementTree as ET

    root = ET.fromstring(xml_bytes)
    pointers: list[TrustedListPointer] = []
    for pointer_el in _iter_local(root, "OtherTSLPointer"):
        url = _first_text(pointer_el, "TSLLocation")
        country = _first_text(pointer_el, "SchemeTerritory").upper()
        mime_type = _first_text(pointer_el, "MimeType")
        tsl_type = _first_text(pointer_el, "TSLType")
        if not url or country == "EU" or "xml" not in mime_type.lower():
            continue
        pointers.append(
            TrustedListPointer(
                country=country,
                url=url,
                mime_type=mime_type,
                tsl_type=tsl_type,
                operator_name=_first_text(pointer_el, "Name"),
                signer_sha256={
                    hashlib.sha256(der).hexdigest()
                    for der in map(_decode_b64, _texts(pointer_el, "X509Certificate"))
                    if der
                },
            )
        )
    return pointers


def verify_xml_signature(xml_bytes: bytes) -> XmlSignatureCheckResult:
    """Verify the enveloped XMLDSig signature on a LOTL/TSL document.

    This intentionally supports the algorithm subset used by EU trusted lists
    (exclusive/inclusive C14N, enveloped-signature transform, RSA SHA-2).
    Unsupported algorithms return ``invalid`` so callers can apply an explicit
    TLS/cache fallback policy.
    """
    try:
        from lxml import etree

        parser = etree.XMLParser(resolve_entities=False, no_network=True, remove_blank_text=False, huge_tree=True)
        root = etree.fromstring(xml_bytes, parser=parser)
        sigs = root.xpath(".//ds:Signature", namespaces={"ds": DS_NS})
        if not sigs:
            return XmlSignatureCheckResult(status="unsigned", message="No XMLDSig Signature element found.")
        sig = sigs[0]
        signed_info = _required_ds_child(sig, "SignedInfo")
        signature_value_el = _required_ds_child(sig, "SignatureValue")
        signature_value = _decode_b64(signature_value_el.text or "")
        if not signature_value:
            return XmlSignatureCheckResult(status="invalid", message="SignatureValue is empty.")

        digest_methods: list[str] = []
        covers_document = False
        for ref in signed_info.xpath("./ds:Reference", namespaces={"ds": DS_NS}):
            digest_method = _required_ds_child(ref, "DigestMethod").get("Algorithm", "")
            digest_methods.append(digest_method)
            ref_uri = ref.get("URI", "")
            if not ref_uri or _find_xml_id(root, ref_uri.lstrip("#")) is root:
                covers_document = True
            expected = _decode_b64(_required_ds_child(ref, "DigestValue").text or "")
            actual = _hash_bytes(_canonicalize_reference(root, ref), digest_method)
            if not expected or actual != expected:
                uri = ref.get("URI", "")
                return XmlSignatureCheckResult(
                    status="invalid",
                    message=f"XMLDSig reference digest mismatch for URI '{uri}'.",
                    digest_methods=digest_methods,
                    rejected=True,
                )
        if not covers_document:
            return XmlSignatureCheckResult(
                status="invalid",
                message="The XML signature does not cover the whole document.",
                digest_methods=digest_methods,
                rejected=True,
            )

        canonicalization_method = _required_ds_child(signed_info, "CanonicalizationMethod").get("Algorithm", "")
        signature_method = _required_ds_child(signed_info, "SignatureMethod").get("Algorithm", "")
        signed_info_bytes = _canonicalize_node(signed_info, canonicalization_method)
        signer_cert = _signature_certificate(sig)
        _verify_signature_value(
            signer_cert,
            signature_value,
            signed_info_bytes,
            signature_method,
        )
        return XmlSignatureCheckResult(
            status="valid",
            message="XML signature verified.",
            signature_method=signature_method,
            digest_methods=digest_methods,
            signer_subject=signer_cert.subject.rfc4514_string(),
            signer_sha256=signer_cert.fingerprint(hashes.SHA256()).hex(),
        )
    except InvalidSignature:
        return XmlSignatureCheckResult(status="invalid", message="XML signature cryptographic verification failed.",
                                       rejected=True)
    except Exception as exc:
        return XmlSignatureCheckResult(status="invalid", message=str(exc))


def _canonicalize_reference(root: Any, ref: Any) -> bytes:
    from lxml import etree

    uri = ref.get("URI", "")
    target = root if not uri else _find_xml_id(root, uri[1:] if uri.startswith("#") else uri)
    if target is None:
        raise ValueError(f"XMLDSig reference target not found: {uri}")
    work = etree.fromstring(etree.tostring(target), parser=etree.XMLParser(resolve_entities=False, no_network=True, remove_blank_text=False, huge_tree=True))
    canonicalized: Optional[bytes] = None
    transforms_el = _first_ds_child(ref, "Transforms")
    transforms = transforms_el.xpath("./ds:Transform", namespaces={"ds": DS_NS}) if transforms_el is not None else []
    for transform in transforms:
        algorithm = transform.get("Algorithm", "")
        if algorithm == ENVELOPED_SIGNATURE_TRANSFORM:
            _remove_signature_elements(work)
        elif algorithm in _C14N_ALGORITHMS:
            canonicalized = _canonicalize_node(work, algorithm)
        else:
            raise ValueError(f"Unsupported XMLDSig transform: {algorithm}")
    if canonicalized is None:
        canonicalized = _canonicalize_node(work, EXC_C14N)
    return canonicalized


def _canonicalize_node(node: Any, algorithm: str) -> bytes:
    from lxml import etree

    if algorithm in (EXC_C14N, EXC_C14N_COMMENTS):
        return etree.tostring(
            node,
            method="c14n",
            exclusive=True,
            with_comments=algorithm.endswith("WithComments"),
        )
    if algorithm in (INC_C14N, INC_C14N_COMMENTS, C14N11, C14N11_COMMENTS, ""):
        return etree.tostring(
            node,
            method="c14n",
            exclusive=False,
            with_comments=algorithm.endswith("WithComments"),
        )
    raise ValueError(f"Unsupported XML canonicalization method: {algorithm}")


def _remove_signature_elements(root: Any) -> None:
    signatures = []
    if _local_name(root.tag) == "Signature" and root.nsmap.get(root.prefix) == DS_NS:
        signatures.append(root)
    signatures.extend(root.xpath(".//ds:Signature", namespaces={"ds": DS_NS}))
    for sig in signatures:
        parent = sig.getparent()
        if parent is not None:
            parent.remove(sig)


def _find_xml_id(root: Any, xml_id: str) -> Any:
    for el in root.iter():
        if (
            el.get("Id") == xml_id
            or el.get("ID") == xml_id
            or el.get("id") == xml_id
            or el.get("{http://www.w3.org/XML/1998/namespace}id") == xml_id
        ):
            return el
    return None


def _signature_certificate(sig: Any) -> crypto_x509.Certificate:
    cert_el = sig.find(f".//{{{DS_NS}}}X509Certificate")
    if cert_el is None or not (cert_el.text or "").strip():
        raise ValueError("XMLDSig KeyInfo does not contain an X509Certificate.")
    return crypto_x509.load_der_x509_certificate(_decode_b64(cert_el.text or ""))


def _verify_signature_value(
    cert: crypto_x509.Certificate,
    signature_value: bytes,
    signed_info_bytes: bytes,
    signature_method: str,
) -> None:
    hash_factory = _SIGNATURE_HASHES.get(signature_method)
    if hash_factory is None:
        raise ValueError(f"Unsupported XMLDSig signature method: {signature_method}")
    public_key = cert.public_key()
    if isinstance(public_key, rsa.RSAPublicKey):
        public_key.verify(
            signature_value,
            signed_info_bytes,
            padding.PKCS1v15(),
            hash_factory(),
        )
        return
    if isinstance(public_key, ec.EllipticCurvePublicKey):
        # XMLDSig stores ECDSA as r || s, the library expects a DER sequence.
        size = (public_key.curve.key_size + 7) // 8
        if len(signature_value) == 2 * size:
            signature_value = encode_dss_signature(
                int.from_bytes(signature_value[:size], "big"),
                int.from_bytes(signature_value[size:], "big"),
            )
        public_key.verify(signature_value, signed_info_bytes, ec.ECDSA(hash_factory()))
        return
    raise ValueError(f"Unsupported XMLDSig public key type: {type(public_key).__name__}")


def _hash_bytes(data: bytes, digest_method: str) -> bytes:
    digest_name = _DIGEST_HASHLIB.get(digest_method)
    if digest_name is None:
        raise ValueError(f"Unsupported XMLDSig digest method: {digest_method}")
    hasher = hashlib.new(digest_name)
    hasher.update(data)
    return hasher.digest()


def _required_ds_child(parent: Any, local: str) -> Any:
    child = _first_ds_child(parent, local)
    if child is None:
        raise ValueError(f"Missing XMLDSig element: {local}")
    return child


def _first_ds_child(parent: Any, local: str) -> Any:
    return parent.find(f"{{{DS_NS}}}{local}")


def parse_tsl_services(xml_bytes: bytes, *, country: str = "", tsl_url: str = "") -> list[TrustedListService]:
    import xml.etree.ElementTree as ET

    root = ET.fromstring(xml_bytes)
    country = (country or _first_text(root, "SchemeTerritory")).upper()
    services: list[TrustedListService] = []

    for tsp_el in _iter_local(root, "TrustServiceProvider"):
        provider_name = _provider_name(tsp_el)
        for service_el in _iter_local(tsp_el, "TSPService"):
            info_el = _first_child(service_el, "ServiceInformation")
            if info_el is None:
                continue
            service = TrustedListService(
                country=country,
                tsl_url=tsl_url,
                provider_name=provider_name,
                service_name=_service_name(info_el),
                service_type=_first_text(info_el, "ServiceTypeIdentifier"),
                service_status=_first_text(info_el, "ServiceStatus"),
                status_starting_time=_first_text(info_el, "StatusStartingTime"),
                qualifiers=_texts(info_el, "URI"),
                qualifications=_qualifications(info_el),
                x509_subject_names=_texts(info_el, "X509SubjectName"),
                x509_ski_values=[_decode_b64(text) for text in _texts(info_el, "X509SKI") if _decode_b64(text)],
            )
            for cert_text in _texts(info_el, "X509Certificate"):
                try:
                    service.x509_certs.append(x509.Certificate.load(_decode_b64(cert_text)))
                except Exception as exc:
                    log.debug("Could not parse trusted-list service cert: %s", exc)
            services.append(service)
    return services


def validate_certificate_against_tsl_xml(
    cert: x509.Certificate,
    xml_bytes: bytes,
    *,
    country: str = "",
    tsl_url: str = "",
) -> TrustedListValidationResult:
    services = parse_tsl_services(xml_bytes, country=country, tsl_url=tsl_url)
    matched_non_qualified: Optional[TrustedListValidationResult] = None
    for service in services:
        matched_by = _match_service_to_signer(service, cert)
        if not matched_by:
            continue
        service = replace(
            service,
            qualifiers=service.qualifiers + _qualifiers_for_certificate(service, cert),
        )
        result = _validate_matched_service(cert, service, matched_by=matched_by)
        if result.status == "qualified":
            return result
        matched_non_qualified = matched_non_qualified or result
    if matched_non_qualified:
        return matched_non_qualified
    return TrustedListValidationResult(
        status="not_qualified",
        country=(country or _name_attr(cert.issuer, "country_name")).upper(),
        tsl_url=tsl_url,
        message="No matching CA/QC trust service was found in the trusted list.",
        checked_at=_now_iso(),
    )


def validate_certificate_against_eutl(
    cert: x509.Certificate,
    *,
    client: Optional[TrustedListClient] = None,
    refresh: bool = False,
) -> TrustedListValidationResult:
    client = client or TrustedListClient()
    country = _name_attr(cert.issuer, "country_name").upper()
    if not country:
        return TrustedListValidationResult.unknown(
            "Cannot determine issuer country for EU Trusted List lookup."
        )
    try:
        pointer = client.pointer_for_country(country, refresh=refresh)
        lotl_signature = client.signature_result(client.lotl_url)
        if pointer is None:
            result = TrustedListValidationResult.unknown(
                f"No EU Trusted List pointer found for issuer country {country}.",
                country=country,
            )
            _apply_source_security(result, lotl_signature, None)
            return result
        tsl_xml = client.get_member_tsl(pointer, refresh=refresh)
        result = validate_certificate_against_tsl_xml(
            cert,
            tsl_xml,
            country=pointer.country,
            tsl_url=pointer.url,
        )
        _apply_source_security(result, lotl_signature, client.signature_result(pointer.url))
        return result
    except Exception as exc:
        log.info("EU trusted-list validation failed: %s", exc)
        return TrustedListValidationResult.error(
            f"EU Trusted List validation failed: {exc}",
            country=country,
        )


def _apply_source_security(
    result: TrustedListValidationResult,
    lotl_signature: Optional[XmlSignatureCheckResult],
    tsl_signature: Optional[XmlSignatureCheckResult],
) -> None:
    result.lotl_signature_status = lotl_signature.status if lotl_signature else ""
    result.tsl_signature_status = tsl_signature.status if tsl_signature else ""
    signatures = [sig for sig in (lotl_signature, tsl_signature) if sig is not None]
    result.xml_signature_fallback_used = any(sig.fallback_used or sig.status == "fallback" for sig in signatures)
    if signatures and all(sig.status == "valid" for sig in signatures):
        result.source_security = "xml_signature_verified"
        return
    result.source_security = "tls_cache_fallback"
    for label, sig in (("LOTL", lotl_signature), ("TSL", tsl_signature)):
        if sig is not None and sig.status != "valid":
            result.warnings.append(f"{label} XML signature status: {sig.status} ({sig.message})")


def _validate_matched_service(
    cert: x509.Certificate,
    service: TrustedListService,
    *,
    matched_by: str,
) -> TrustedListValidationResult:
    if service.service_type != SERVICE_TYPE_CA_QC:
        return TrustedListValidationResult.from_service(
            "not_qualified",
            "Matched service is not a CA/QC qualified certificate issuing service.",
            service,
            matched_by=matched_by,
        )
    if NOT_QUALIFIED_QUALIFIER in service.qualifiers:
        return TrustedListValidationResult.from_service(
            "not_qualified",
            "Trusted list marks this certificate set as not qualified.",
            service,
            matched_by=matched_by,
        )
    if not _service_allows_signatures(service):
        return TrustedListValidationResult.from_service(
            "not_qualified",
            "Matched CA/QC service is not marked for electronic signatures.",
            service,
            matched_by=matched_by,
        )
    if service.service_status != SERVICE_STATUS_GRANTED:
        return TrustedListValidationResult.from_service(
            "not_qualified",
            f"Matched CA/QC service status is {service.status_tail or service.service_status}.",
            service,
            matched_by=matched_by,
        )
    if not _cert_has_qc_statements(cert):
        return TrustedListValidationResult.from_service(
            "not_qualified",
            "Signer certificate does not contain QCStatements.",
            service,
            matched_by=matched_by,
        )
    return TrustedListValidationResult.from_service(
        "qualified",
        "Signer issuer is listed as a granted CA/QC service in the EU Trusted Lists.",
        service,
        matched_by=matched_by,
    )


def _qualifications(info_el: Any) -> list[tuple[list[str], Any]]:
    out = []
    for element in _iter_local(info_el, "QualificationElement"):
        uris = [q.get("uri", "") for q in _iter_local(element, "Qualifier") if q.get("uri")]
        if uris:
            out.append((uris, _first_child(element, "CriteriaList")))
    return out


def _qualifiers_for_certificate(service: TrustedListService, cert: x509.Certificate) -> list[str]:
    out: list[str] = []
    for uris, criteria in service.qualifications:
        if _criteria_match(criteria, cert):
            out.extend(uris)
    return out


def _criteria_match(criteria: Any, cert: x509.Certificate) -> bool:
    """Evaluate an ETSI TS 119 612 CriteriaList for one certificate."""
    if criteria is None:
        return False
    usage: set[str] = set()
    policies: set[str] = set()
    try:
        usage = {str(bit) for bit in (cert.key_usage_value.native if cert.key_usage_value else set())}
        if cert.certificate_policies_value:
            policies = {p["policy_identifier"].dotted for p in cert.certificate_policies_value}
    except Exception as exc:
        log.debug("Could not read certificate criteria: %s", exc)

    checks: list[bool] = []
    for child in list(criteria):
        kind = _local_name(child.tag)
        if kind == "KeyUsage":
            for bit in _iter_local(child, "KeyUsageBit"):
                name = _KEY_USAGE_NAMES.get(bit.get("name", ""), "")
                wanted = (bit.text or "").strip().lower() in ("true", "1")
                checks.append((name in usage) == wanted)
        elif kind == "PolicySet":
            wanted_oids = [t.rsplit(":", 1)[-1] for t in _texts(child, "Identifier")]
            checks.append(bool(wanted_oids) and all(oid in policies for oid in wanted_oids))
        elif kind == "CriteriaList":
            checks.append(_criteria_match(child, cert))
        elif kind == "otherCriteriaList":
            checks.append(False)
    mode = criteria.get("assert", "all")
    if not checks:
        return False
    if mode == "atLeastOne":
        return any(checks)
    if mode == "none":
        return not any(checks)
    return all(checks)


_KEY_USAGE_NAMES = {
    "digitalSignature": "digital_signature",
    "nonRepudiation": "non_repudiation",
    "keyEncipherment": "key_encipherment",
    "dataEncipherment": "data_encipherment",
    "keyAgreement": "key_agreement",
    "keyCertSign": "key_cert_sign",
    "crlSign": "crl_sign",
    "encipherOnly": "encipher_only",
    "decipherOnly": "decipher_only",
}


def _service_allows_signatures(service: TrustedListService) -> bool:
    qualifiers = set(service.qualifiers)
    if qualifiers & SIGNATURE_QUALIFIERS:
        return True
    if qualifiers & SEAL_ONLY_QUALIFIERS:
        return False
    return True


def _match_service_to_signer(service: TrustedListService, cert: x509.Certificate) -> str:
    signer_aki = _authority_key_identifier(cert)
    for ca_cert in service.x509_certs:
        if not _same_name(ca_cert.subject, cert.issuer):
            continue
        ca_ski = _subject_key_identifier(ca_cert)
        if signer_aki and ca_ski and signer_aki != ca_ski:
            continue
        return "issuer+ski" if signer_aki and ca_ski else "issuer"
    signer_issuer = _normalise_dn(cert.issuer.human_friendly)
    for subject_text in service.x509_subject_names:
        if _normalise_dn(subject_text) != signer_issuer:
            continue
        if signer_aki and service.x509_ski_values and signer_aki not in service.x509_ski_values:
            continue
        return "issuer-subject+ski" if signer_aki and service.x509_ski_values else "issuer-subject"
    return ""


def _cert_has_qc_statements(cert: x509.Certificate) -> bool:
    try:
        for ext in cert["tbs_certificate"]["extensions"]:
            oid = ext["extn_id"]
            if getattr(oid, "dotted", "") == QC_STATEMENTS_OID or oid.native == "qc_statements":
                return True
    except Exception:
        return False
    return False


def _authority_key_identifier(cert: x509.Certificate) -> bytes:
    return _key_identifier(cert, "authority_key_identifier", "key_identifier")


def _subject_key_identifier(cert: x509.Certificate) -> bytes:
    return _key_identifier(cert, "key_identifier", "")


def _key_identifier(cert: x509.Certificate, ext_name: str, nested_key: str) -> bytes:
    try:
        for ext in cert["tbs_certificate"]["extensions"]:
            if ext["extn_id"].native != ext_name:
                continue
            native = ext["extn_value"].native
            if isinstance(native, dict):
                native = native.get(nested_key) or b""
            if isinstance(native, bytes):
                return native
            if isinstance(native, str):
                return _decode_b64(native) or bytes.fromhex(native.replace(":", ""))
    except Exception:
        return b""
    return b""


def _same_name(left: Any, right: Any) -> bool:
    try:
        return left == right or left.hashable == right.hashable or left.dump() == right.dump()
    except Exception:
        return False


def _name_attr(name: Any, key: str) -> str:
    try:
        native = name.native or {}
        value = native.get(key, "")
        if isinstance(value, (list, tuple)):
            return str(value[0] if value else "")
        return str(value or "")
    except Exception:
        return ""


def _provider_name(tsp_el: Any) -> str:
    info_el = _first_child(tsp_el, "TSPInformation")
    if info_el is None:
        return _first_text(tsp_el, "Name")
    name_el = _first_child(info_el, "TSPName")
    return _first_text(name_el, "Name") if name_el is not None else _first_text(info_el, "Name")


def _service_name(info_el: Any) -> str:
    service_name_el = _first_child(info_el, "ServiceName")
    return _first_text(service_name_el, "Name") if service_name_el is not None else _first_text(info_el, "Name")


def _iter_local(root: Any, local: str) -> Iterable[Any]:
    for el in root.iter():
        if _local_name(el.tag) == local:
            yield el


def _first_child(root: Any, local: str) -> Any:
    if root is None:
        return None
    for el in list(root):
        if _local_name(el.tag) == local:
            return el
    return None


def _first_text(root: Any, local: str) -> str:
    if root is None:
        return ""
    for el in _iter_local(root, local):
        text = (el.text or "").strip()
        if text:
            return text
    return ""


def _texts(root: Any, local: str) -> list[str]:
    if root is None:
        return []
    return [(el.text or "").strip() for el in _iter_local(root, local) if (el.text or "").strip()]


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _decode_b64(text: str) -> bytes:
    try:
        return base64.b64decode("".join((text or "").split()), validate=False)
    except Exception:
        return b""


def _normalise_dn(value: str) -> str:
    return "".join((value or "").lower().replace(" ", "").split())


def _download(url: str, *, timeout: float) -> bytes:
    response = requests.get(
        url,
        timeout=timeout,
        verify=certifi.where(),
        headers={"User-Agent": "SignPDF/TrustedListValidator"},
    )
    response.raise_for_status()
    return response.content


def _is_fresh(path: Path, max_age: timedelta) -> bool:
    if not path.exists():
        return False
    modified = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
    return datetime.now(timezone.utc) - modified <= max_age


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
