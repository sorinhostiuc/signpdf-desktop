from src.core.cert_generator import CertificateInfo, generate_self_signed_p12
from src.core.cert_status import inspect_cloud_certificate, inspect_p12_certificate
from src.core.cloud_signing.base import CloudCertificate


def _write_p12(
    tmp_path,
    *,
    digital_signature=True,
    content_commitment=True,
    days_valid=30,
    extended_key_usages=None,
):
    from datetime import datetime, timedelta, timezone

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs12
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(timezone.utc)
    builder = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Usage Test")]))
        .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Usage Test")]))
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=2))
        .not_valid_after(now + timedelta(days=days_valid))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=digital_signature,
                content_commitment=content_commitment,
                key_encipherment=not digital_signature,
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
    if extended_key_usages:
        eku_map = {
            "email": ExtendedKeyUsageOID.EMAIL_PROTECTION,
            "client": ExtendedKeyUsageOID.CLIENT_AUTH,
        }
        builder = builder.add_extension(
            x509.ExtendedKeyUsage([eku_map[item] for item in extended_key_usages]),
            critical=False,
        )
    cert = builder.sign(key, hashes.SHA256())
    p12_path = tmp_path / "usage.p12"
    p12_path.write_bytes(
        pkcs12.serialize_key_and_certificates(
            name=b"usage",
            key=key,
            cert=cert,
            cas=None,
            encryption_algorithm=serialization.BestAvailableEncryption(b"pass1234"),
        )
    )
    return p12_path


def test_inspect_p12_self_signed_with_password(tmp_path):
    p12_path = tmp_path / "selfsigned.p12"
    result = generate_self_signed_p12(
        CertificateInfo(common_name="Test Signer", organization="Test Org"),
        "pass1234",
        output_path=str(p12_path),
    )
    assert result.success

    status = inspect_p12_certificate(str(p12_path), "pass1234")

    assert status.available is True
    assert status.subject_cn == "Test Signer"
    assert status.issuer_cn == "Test Signer"
    assert status.self_signed is True
    assert status.classification == "self_signed"
    assert status.fingerprint_sha256


def test_inspect_p12_without_password_reports_locked(tmp_path):
    p12_path = tmp_path / "locked.p12"
    result = generate_self_signed_p12(
        CertificateInfo(common_name="Locked Signer"),
        "pass1234",
        output_path=str(p12_path),
    )
    assert result.success

    status = inspect_p12_certificate(str(p12_path), "")

    assert status.available is False
    assert status.classification == "locked"
    assert "password" in status.warning.lower()


def test_inspect_cloud_certificate_marks_unimplemented():
    cert = CloudCertificate(
        name="Remote Signer",
        serial="ABC123",
        issuer="Remote CA",
        valid_from="2026-01-01",
        valid_to="2028-01-01",
        credential_id="cred-1",
    )

    status = inspect_cloud_certificate(cert, implemented=False)

    assert status.available is True
    assert status.source == "cloud"
    assert status.classification == "cloud_unimplemented"
    assert "not implemented" in status.warning


def test_inspect_p12_reports_wrong_key_usage(tmp_path):
    p12_path = _write_p12(
        tmp_path,
        digital_signature=False,
        content_commitment=False,
        days_valid=30,
    )

    status = inspect_p12_certificate(str(p12_path), "pass1234")

    assert status.classification == "wrong_key_usage"
    assert "does not allow" in status.warning
    assert any("does not allow" in reason for reason in status.qualified_blockers())


def test_inspect_p12_does_not_block_signing_usage_when_eku_is_present(tmp_path):
    p12_path = _write_p12(
        tmp_path,
        digital_signature=True,
        content_commitment=True,
        extended_key_usages=["email"],
    )

    status = inspect_p12_certificate(str(p12_path), "pass1234")

    assert status.classification != "wrong_key_usage"
    assert not any("key usage" in reason.lower() for reason in status.qualified_blockers())
    assert "Extended key usage: emailProtection" in status.detail_summary()


def test_inspect_p12_reports_expired_certificate(tmp_path):
    p12_path = _write_p12(tmp_path, days_valid=-1)

    status = inspect_p12_certificate(str(p12_path), "pass1234")

    assert status.classification == "invalid_time"
    assert status.is_expired is True
    assert any("expired" in reason.lower() for reason in status.qualified_blockers())
