import base64
import hashlib
from datetime import datetime, timedelta, timezone

from asn1crypto import x509 as asn1_x509
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID
from lxml import etree
import pytest

from src.core.trusted_lists import (
    SERVICE_STATUS_GRANTED,
    SERVICE_TYPE_CA_QC,
    TrustedListClient,
    parse_lotl_pointers,
    validate_certificate_against_tsl_xml,
    verify_xml_signature,
)


QC_STATEMENTS_OID = x509.ObjectIdentifier("1.3.6.1.5.5.7.1.3")
DS_NS = "http://www.w3.org/2000/09/xmldsig#"


def _certs(*, signer_qc=True, service_status=SERVICE_STATUS_GRANTED):
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    signer_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(timezone.utc)
    ca_name = x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "RO"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Test Trust S.A."),
            x509.NameAttribute(NameOID.COMMON_NAME, "Test Qualified CA"),
        ]
    )
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(ca_name)
        .issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )

    signer_builder = (
        x509.CertificateBuilder()
        .subject_name(
            x509.Name(
                [
                    x509.NameAttribute(NameOID.COUNTRY_NAME, "RO"),
                    x509.NameAttribute(NameOID.COMMON_NAME, "Signer One"),
                ]
            )
        )
        .issuer_name(ca_cert.subject)
        .public_key(signer_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=90))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()),
            critical=False,
        )
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=True,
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
    )
    if signer_qc:
        signer_builder = signer_builder.add_extension(
            x509.UnrecognizedExtension(QC_STATEMENTS_OID, b"\x30\x00"),
            critical=False,
        )
    signer_cert = signer_builder.sign(ca_key, hashes.SHA256())
    return (
        asn1_x509.Certificate.load(
            signer_cert.public_bytes(serialization.Encoding.DER)
        ),
        ca_cert.public_bytes(serialization.Encoding.DER),
        service_status,
    )


def _tsl_xml(ca_der: bytes, *, service_status: str = SERVICE_STATUS_GRANTED, qualifiers: str = "") -> bytes:
    ca_b64 = base64.b64encode(ca_der).decode("ascii")
    qualifiers_xml = qualifiers or (
        "<ServiceInformationExtensions>"
        "<Extension><AdditionalServiceInformation>"
        "<URI>http://uri.etsi.org/TrstSvc/TrustedList/SvcInfoExt/ForeSignatures</URI>"
        "</AdditionalServiceInformation></Extension>"
        "</ServiceInformationExtensions>"
    )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<TrustServiceStatusList xmlns="http://uri.etsi.org/02231/v2#">
  <SchemeInformation>
    <SchemeTerritory>RO</SchemeTerritory>
  </SchemeInformation>
  <TrustServiceProviderList>
    <TrustServiceProvider>
      <TSPInformation>
        <TSPName><Name xml:lang="en">Test Trust</Name></TSPName>
      </TSPInformation>
      <TSPServices>
        <TSPService>
          <ServiceInformation>
            <ServiceTypeIdentifier>{SERVICE_TYPE_CA_QC}</ServiceTypeIdentifier>
            <ServiceName><Name xml:lang="en">Test Qualified CA</Name></ServiceName>
            <ServiceDigitalIdentity>
              <DigitalId><X509Certificate>{ca_b64}</X509Certificate></DigitalId>
            </ServiceDigitalIdentity>
            <ServiceStatus>{service_status}</ServiceStatus>
            <StatusStartingTime>2025-01-01T00:00:00Z</StatusStartingTime>
            {qualifiers_xml}
          </ServiceInformation>
        </TSPService>
      </TSPServices>
    </TrustServiceProvider>
  </TrustServiceProviderList>
</TrustServiceStatusList>
""".encode("utf-8")


def _signed_xml() -> bytes:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "XML Signer")]))
        .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "XML Signer")]))
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=365))
        .sign(key, hashes.SHA256())
    )
    root = etree.Element("TrustServiceStatusList")
    etree.SubElement(root, "Payload").text = "original"
    sig = etree.SubElement(root, f"{{{DS_NS}}}Signature", nsmap={"ds": DS_NS})
    signed_info = etree.SubElement(sig, f"{{{DS_NS}}}SignedInfo")
    etree.SubElement(
        signed_info,
        f"{{{DS_NS}}}CanonicalizationMethod",
        Algorithm="http://www.w3.org/2001/10/xml-exc-c14n#",
    )
    etree.SubElement(
        signed_info,
        f"{{{DS_NS}}}SignatureMethod",
        Algorithm="http://www.w3.org/2001/04/xmldsig-more#rsa-sha256",
    )
    ref = etree.SubElement(signed_info, f"{{{DS_NS}}}Reference", URI="")
    transforms = etree.SubElement(ref, f"{{{DS_NS}}}Transforms")
    etree.SubElement(
        transforms,
        f"{{{DS_NS}}}Transform",
        Algorithm="http://www.w3.org/2000/09/xmldsig#enveloped-signature",
    )
    etree.SubElement(
        transforms,
        f"{{{DS_NS}}}Transform",
        Algorithm="http://www.w3.org/2001/10/xml-exc-c14n#",
    )
    etree.SubElement(
        ref,
        f"{{{DS_NS}}}DigestMethod",
        Algorithm="http://www.w3.org/2001/04/xmlenc#sha256",
    )
    digest_value = etree.SubElement(ref, f"{{{DS_NS}}}DigestValue")
    signature_value = etree.SubElement(sig, f"{{{DS_NS}}}SignatureValue")
    key_info = etree.SubElement(sig, f"{{{DS_NS}}}KeyInfo")
    x509_data = etree.SubElement(key_info, f"{{{DS_NS}}}X509Data")
    etree.SubElement(x509_data, f"{{{DS_NS}}}X509Certificate").text = base64.b64encode(
        cert.public_bytes(serialization.Encoding.DER)
    ).decode("ascii")

    digest_doc = etree.fromstring(etree.tostring(root))
    for sig_el in digest_doc.xpath(".//ds:Signature", namespaces={"ds": DS_NS}):
        sig_el.getparent().remove(sig_el)
    digest_payload = etree.tostring(digest_doc, method="c14n", exclusive=True)
    digest_value.text = base64.b64encode(hashlib.sha256(digest_payload).digest()).decode("ascii")

    signed_info_payload = etree.tostring(signed_info, method="c14n", exclusive=True)
    signature = key.sign(
        signed_info_payload,
        padding.PKCS1v15(),
        hashes.SHA256(),
    )
    signature_value.text = base64.b64encode(signature).decode("ascii")
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def test_parse_lotl_pointers_ignores_pdf_and_eu_self_pointer():
    xml = b"""<TrustServiceStatusList xmlns="http://uri.etsi.org/02231/v2#">
      <SchemeInformation><PointersToOtherTSL>
        <OtherTSLPointer><TSLLocation>https://ec.europa.eu/tools/lotl/eu-lotl.xml</TSLLocation><SchemeTerritory>EU</SchemeTerritory><MimeType>application/vnd.etsi.tsl+xml</MimeType></OtherTSLPointer>
        <OtherTSLPointer><TSLLocation>https://example.test/ro.xml</TSLLocation><SchemeTerritory>RO</SchemeTerritory><MimeType>application/vnd.etsi.tsl+xml</MimeType></OtherTSLPointer>
        <OtherTSLPointer><TSLLocation>https://example.test/bg.pdf</TSLLocation><SchemeTerritory>BG</SchemeTerritory><MimeType>application/pdf</MimeType></OtherTSLPointer>
      </PointersToOtherTSL></SchemeInformation>
    </TrustServiceStatusList>"""

    pointers = parse_lotl_pointers(xml)

    assert [(p.country, p.url) for p in pointers] == [("RO", "https://example.test/ro.xml")]


def test_verify_xml_signature_accepts_valid_enveloped_signature():
    result = verify_xml_signature(_signed_xml())

    assert result.status == "valid"
    assert result.signature_method == "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"
    assert "XML Signer" in result.signer_subject


def test_verify_xml_signature_rejects_tampered_payload():
    xml = _signed_xml().replace(b"original", b"tampered")

    result = verify_xml_signature(xml)

    assert result.status == "invalid"
    assert "digest mismatch" in result.message


def test_trusted_list_client_falls_back_to_tls_cache_on_xmlsig_failure(monkeypatch, tmp_path):
    xml = _signed_xml().replace(b"original", b"tampered")
    monkeypatch.setattr("src.core.trusted_lists._download", lambda url, *, timeout: xml)
    client = TrustedListClient(cache_dir=tmp_path)

    data = client.get_xml("https://example.test/tsl.xml")

    assert data == xml
    signature = client.signature_result("https://example.test/tsl.xml")
    assert signature.status == "fallback"
    assert signature.fallback_used is True
    assert signature.source == "tls"


def test_trusted_list_client_can_require_valid_xml_signature(monkeypatch, tmp_path):
    xml = _signed_xml().replace(b"original", b"tampered")
    monkeypatch.setattr("src.core.trusted_lists._download", lambda url, *, timeout: xml)
    client = TrustedListClient(cache_dir=tmp_path, allow_tls_cache_fallback=False)

    with pytest.raises(ValueError):
        client.get_xml("https://example.test/tsl.xml")


def test_validate_certificate_against_tsl_confirms_granted_ca_qc_service():
    signer_cert, ca_der, _ = _certs()

    result = validate_certificate_against_tsl_xml(
        signer_cert,
        _tsl_xml(ca_der),
        country="RO",
        tsl_url="https://example.test/ro.xml",
    )

    assert result.status == "qualified"
    assert result.country == "RO"
    assert result.provider_name == "Test Trust"
    assert result.service_name == "Test Qualified CA"
    assert result.matched_by == "issuer+ski"


def test_validate_certificate_against_tsl_rejects_missing_qc_statements():
    signer_cert, ca_der, _ = _certs(signer_qc=False)

    result = validate_certificate_against_tsl_xml(signer_cert, _tsl_xml(ca_der), country="RO")

    assert result.status == "not_qualified"
    assert "QCStatements" in result.message


def test_validate_certificate_against_tsl_rejects_non_granted_service():
    signer_cert, ca_der, _ = _certs()

    result = validate_certificate_against_tsl_xml(
        signer_cert,
        _tsl_xml(
            ca_der,
            service_status="http://uri.etsi.org/TrstSvc/TrustedList/Svcstatus/withdrawn",
        ),
        country="RO",
    )

    assert result.status == "not_qualified"
    assert "withdrawn" in result.message


def test_validate_certificate_against_tsl_rejects_seal_only_service():
    signer_cert, ca_der, _ = _certs()
    seal_only = (
        "<ServiceInformationExtensions>"
        "<Extension><AdditionalServiceInformation>"
        "<URI>http://uri.etsi.org/TrstSvc/TrustedList/SvcInfoExt/ForeSeals</URI>"
        "</AdditionalServiceInformation></Extension>"
        "</ServiceInformationExtensions>"
    )

    result = validate_certificate_against_tsl_xml(
        signer_cert,
        _tsl_xml(ca_der, qualifiers=seal_only),
        country="RO",
    )

    assert result.status == "not_qualified"
    assert "electronic signatures" in result.message
