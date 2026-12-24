"""A stamp flagged sign_digitally=False must still be drawn when a
certificate is available.

Such a stamp gets no signature field, so pyHanko never renders it. It has to
be burned into the page before signing, otherwise it silently disappears from
every run where a certificate happens to be loaded.
"""
from types import SimpleNamespace

import fitz
import pytest

from src.core.cert_generator import CertificateInfo, generate_self_signed_p12
from src.core.pdf_features import list_signature_fields
from src.core.signer import SigningEngine
from src.core.stamp.model import (
    DocumentConfig,
    DocumentStampEntry,
    SigningConfig,
    StampConfig,
)


@pytest.fixture()
def p12_cert(tmp_path):
    cert = generate_self_signed_p12(
        CertificateInfo(common_name="Test Semnatar"),
        "test1234",
        output_path=str(tmp_path / "test.p12"),
    )
    assert cert.success, cert.error
    return cert.p12_path


@pytest.fixture()
def plain_pdf(tmp_path):
    path = str(tmp_path / "plain.pdf")
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 100), "Document de test", fontsize=14)
    doc.save(path)
    doc.close()
    return path


def _make_engine(p12_path):
    engine = SigningEngine(
        pkcs11=SimpleNamespace(is_connected=False, signer=None),
        tsa_url="",
        p12_path=p12_path,
        p12_passphrase="test1234",
    )
    # Offline tests: skip TSA attempts and sign without a timestamp
    engine._tsa_manager._build_ordered_urls = lambda: []
    return engine


def _stamp(name, anchor, sign_digitally):
    stamp = StampConfig(name=name)
    stamp.placement.mode = "fixed"
    stamp.placement.fixed.anchor = anchor
    stamp.placement.fixed.margin_x = 20
    stamp.placement.fixed.margin_y = 20
    stamp.sign_digitally = sign_digitally
    return stamp


def _doc_config(p12_path, stamps):
    return DocumentConfig(
        stamps=[
            DocumentStampEntry(order=idx, enabled=True, stamp_config=stamp)
            for idx, stamp in enumerate(stamps)
        ],
        signing=SigningConfig(mode="p12", p12_path=p12_path),
    )


def _page_image_count(pdf_path):
    """Images living in the page resources, i.e. drawn onto the page itself.

    Signature-field appearances keep their image inside the widget's
    appearance stream, so they are not counted here.
    """
    doc = fitz.open(pdf_path)
    try:
        return len(doc[0].get_images(full=True))
    finally:
        doc.close()


def test_visual_only_stamp_survives_digital_signing(tmp_path, plain_pdf, p12_cert):
    output = str(tmp_path / "signed.pdf")
    config = _doc_config(p12_cert, [
        _stamp("Digital", "bottom-right", sign_digitally=True),
        _stamp("Vizual", "bottom-left", sign_digitally=False),
    ])

    result = _make_engine(p12_cert).sign_pdf(plain_pdf, output, config)

    assert result.success is True, result.error
    assert result.stamps_applied == 2
    assert result.signer_source == "p12"
    # The certificate stamp became a real signature field...
    assert [(f.name, f.is_filled) for f in list_signature_fields(output)] == [
        (result.sig_name, True),
    ]
    # ...and the visual-only stamp was drawn on the page instead of dropped.
    assert _page_image_count(output) == 1


def test_all_digital_stamps_draw_nothing_on_the_page(tmp_path, plain_pdf, p12_cert):
    """Control case: with no visual-only stamp the page is left untouched."""
    output = str(tmp_path / "signed_all_digital.pdf")
    config = _doc_config(p12_cert, [
        _stamp("Digital 1", "bottom-right", sign_digitally=True),
        _stamp("Digital 2", "bottom-left", sign_digitally=True),
    ])

    result = _make_engine(p12_cert).sign_pdf(plain_pdf, output, config)

    assert result.success is True, result.error
    assert len(result.created_signature_fields) == 2
    assert _page_image_count(output) == 0


def test_visual_only_stamp_alone_still_works(tmp_path, plain_pdf, p12_cert):
    """No stamp wants a signature: the whole run stays visual-only."""
    output = str(tmp_path / "visual.pdf")
    config = _doc_config(p12_cert, [
        _stamp("Vizual", "bottom-left", sign_digitally=False),
    ])

    result = _make_engine(p12_cert).sign_pdf(plain_pdf, output, config)

    assert result.success is True, result.error
    assert result.signer_source == "visual_only"
    assert list_signature_fields(output) == []
    assert _page_image_count(output) == 1
