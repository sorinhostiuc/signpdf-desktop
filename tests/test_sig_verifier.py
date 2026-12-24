from __future__ import annotations

from datetime import datetime, timedelta, timezone

from asn1crypto import x509 as asn1_x509
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from src.core.ca_chain import build_relevant_chain
from src.core.sig_verifier import (
    SignatureInfo,
    _apply_validation_status_to_sig_info,
    _set_chain_info_from_certs,
)
from src.gui.dialogs.sig_verify import _format_cert_name


def _key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _name(cn: str, org: str = "Test Org") -> x509.Name:
    attrs = [x509.NameAttribute(NameOID.COMMON_NAME, cn)]
    if org:
        attrs.append(x509.NameAttribute(NameOID.ORGANIZATION_NAME, org))
    return x509.Name(attrs)


def _make_cert(
    subject_cn: str,
    subject_key,
    *,
    issuer_cert=None,
    issuer_key=None,
    org: str = "Test Org",
    is_ca: bool = False,
):
    subject = _name(subject_cn, org)
    issuer = issuer_cert.subject if issuer_cert is not None else subject
    issuer_key = issuer_key or subject_key
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(subject_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.now(timezone.utc) - timedelta(days=1))
        .not_valid_after(datetime.now(timezone.utc) + timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=is_ca, path_length=None), critical=True)
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(subject_key.public_key()),
            critical=False,
        )
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()),
            critical=False,
        )
        .sign(issuer_key, hashes.SHA256())
    )
    der = cert.public_bytes(serialization.Encoding.DER)
    return cert, asn1_x509.Certificate.load(der)


def _cert_cn(cert) -> str:
    for rdn in cert.subject.chosen:
        for attr in rdn:
            if attr["type"].native == "common_name":
                return str(attr["value"].native)
    return ""


def test_relevant_chain_ignores_unrelated_ca_bag_and_duplicates():
    root_key = _key()
    root_py, root = _make_cert("Root A", root_key, is_ca=True)
    inter_key = _key()
    inter_py, inter = _make_cert(
        "Intermediate A",
        inter_key,
        issuer_cert=root_py,
        issuer_key=root_key,
        is_ca=True,
    )
    leaf_key = _key()
    _leaf_py, leaf = _make_cert(
        "POPESCU ANDREI-MIHAI",
        leaf_key,
        issuer_cert=inter_py,
        issuer_key=inter_key,
        org="",
    )

    other_root_key = _key()
    other_root_py, other_root = _make_cert("Unrelated Root", other_root_key, is_ca=True)
    other_inter_key = _key()
    _other_inter_py, other_inter = _make_cert(
        "Unrelated Intermediate",
        other_inter_key,
        issuer_cert=other_root_py,
        issuer_key=other_root_key,
        is_ca=True,
    )

    ca_bag = [other_root, leaf, inter, other_inter, root, leaf, inter]

    chain = build_relevant_chain(leaf, ca_bag, include_self_signed_roots=False)
    assert [_cert_cn(cert) for cert in chain] == ["Intermediate A"]

    chain_with_root = build_relevant_chain(leaf, ca_bag, include_self_signed_roots=True)
    assert [_cert_cn(cert) for cert in chain_with_root] == ["Intermediate A", "Root A"]


def test_signature_info_chain_is_clean_and_ordered_from_signer_to_issuer():
    root_key = _key()
    root_py, _root = _make_cert("Root A", root_key, is_ca=True)
    inter_key = _key()
    inter_py, inter = _make_cert(
        "Intermediate A",
        inter_key,
        issuer_cert=root_py,
        issuer_key=root_key,
        is_ca=True,
    )
    leaf_key = _key()
    _leaf_py, leaf = _make_cert(
        "POPESCU ANDREI-MIHAI",
        leaf_key,
        issuer_cert=inter_py,
        issuer_key=inter_key,
        org="",
    )

    sig = SignatureInfo()
    _set_chain_info_from_certs(sig, leaf, [inter])

    assert sig.chain_depth == 2
    assert [entry["role"] for entry in sig.chain_certs] == ["signer", "issuer"]
    assert [entry["cn"] for entry in sig.chain_certs] == [
        "POPESCU ANDREI-MIHAI",
        "Intermediate A",
    ]


def test_certificate_display_name_omits_empty_parentheses():
    assert _format_cert_name("POPESCU ANDREI-MIHAI", "") == "POPESCU ANDREI-MIHAI"
    assert _format_cert_name("DigiSign", "DigiSign S.A.") == "DigiSign (DigiSign S.A.)"
    assert _format_cert_name("", "STS") == "STS"


def test_self_signed_validation_status_is_not_reported_as_ca_trusted():
    class Status:
        intact = True
        valid = True
        trusted = True

    sig = SignatureInfo()
    sig.cert.is_self_signed = True

    _apply_validation_status_to_sig_info(Status(), sig)

    assert sig.integrity_ok is True
    assert sig.signature_valid is True
    assert sig.trusted is False
