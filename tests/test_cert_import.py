from pathlib import Path
from unittest.mock import patch

import pytest

from src.core.cert_generator import (
    CertificateInfo,
    generate_self_signed_p12,
    import_p12_certificate,
    list_generated_certificates,
)


def test_import_p12_certificate_copies_to_managed_dir(tmp_path):
    source = tmp_path / "external.p12"
    result = generate_self_signed_p12(
        CertificateInfo(common_name="External Signer"),
        "pass1234",
        output_path=str(source),
    )
    assert result.success

    cert_dir = tmp_path / "managed"
    with patch("src.core.cert_generator.get_cert_dir", return_value=cert_dir):
        imported = import_p12_certificate(str(source))
        certs = list_generated_certificates()

    assert Path(imported).parent == cert_dir
    assert Path(imported).is_file()
    assert imported != str(source)
    assert len(certs) == 1
    assert certs[0].p12_path == imported


def test_import_p12_certificate_rejects_non_p12(tmp_path):
    source = tmp_path / "not-a-cert.txt"
    source.write_text("not a certificate")

    with pytest.raises(ValueError):
        import_p12_certificate(str(source))


def test_import_p12_certificate_uses_unique_destination(tmp_path):
    source = tmp_path / "external.p12"
    result = generate_self_signed_p12(
        CertificateInfo(common_name="External Signer"),
        "pass1234",
        output_path=str(source),
    )
    assert result.success

    cert_dir = tmp_path / "managed"
    cert_dir.mkdir()
    (cert_dir / "external.p12").write_bytes(b"placeholder")

    with patch("src.core.cert_generator.get_cert_dir", return_value=cert_dir):
        imported = import_p12_certificate(str(source))

    assert Path(imported).name == "external_2.p12"
    assert Path(imported).is_file()
