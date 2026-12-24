"""End-to-end tests for signing a pre-existing AcroForm signature field
(XFA/ForexeBug workflow): the signature must land in the named field via
an incremental update that keeps the XFA structure intact.
"""
from types import SimpleNamespace

import fitz
import pytest

from src.core.cert_generator import CertificateInfo, generate_self_signed_p12
from src.core.pdf_features import inspect_pdf_features, list_signature_fields
from src.core.signer import SigningEngine
from src.core.stamp.model import (
    DocumentConfig,
    DocumentStampEntry,
    SigningConfig,
    StampConfig,
)

FIELD = "ordonator_de_credite"


def _save_dynamic_xfa_pdf_with_field(path, field_name=FIELD):
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 120), "Please wait...", fontsize=12)
    doc.set_metadata(
        {
            "creator": "Adobe LiveCycle Designer ES 10.0",
            "producer": "Adobe LiveCycle Designer ES 10.0",
        }
    )
    catalog_xref = doc.pdf_catalog()
    acroform_xref = doc.get_new_xref()
    doc.update_object(acroform_xref, "<< /XFA [(template) 1 0 R] /Fields [] >>")
    doc.xref_set_key(catalog_xref, "AcroForm", f"{acroform_xref} 0 R")
    doc.xref_set_key(catalog_xref, "NeedsRendering", "true")
    tmp = str(path) + ".nofield.pdf"
    doc.save(tmp)
    doc.close()

    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.sign.fields import SigFieldSpec, append_signature_field

    with open(tmp, "rb") as fh:
        writer = IncrementalPdfFileWriter(fh, strict=False)
        append_signature_field(writer, SigFieldSpec(
            sig_field_name=field_name, on_page=0, box=(100, 600, 300, 660),
        ))
        with open(str(path), "wb") as out:
            writer.write(out)


@pytest.fixture()
def p12_cert(tmp_path):
    cert = generate_self_signed_p12(
        CertificateInfo(common_name="Test Ordonator"),
        "test1234",
        output_path=str(tmp_path / "test.p12"),
    )
    assert cert.success, cert.error
    return cert.p12_path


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


def _make_doc_config(p12_path, existing_field_name):
    stamp = StampConfig(name="Digital")
    stamp.sign_digitally = True
    return DocumentConfig(
        stamps=[DocumentStampEntry(order=0, enabled=True, stamp_config=stamp)],
        signing=SigningConfig(
            mode="p12",
            p12_path=p12_path,
            existing_field_name=existing_field_name,
        ),
    )


def test_signature_lands_in_existing_field(tmp_path, p12_cert):
    pdf = tmp_path / "forexebug.pdf"
    output = tmp_path / "signed.pdf"
    _save_dynamic_xfa_pdf_with_field(pdf)

    report = inspect_pdf_features(str(pdf))
    assert report.is_dynamic_xfa is True
    assert report.empty_sig_fields == (FIELD,)

    engine = _make_engine(p12_cert)
    result = engine.sign_pdf(
        str(pdf), str(output), _make_doc_config(p12_cert, FIELD),
    )

    assert result.success is True, result.error
    assert result.sig_name == FIELD
    assert result.stamps_applied == 0  # no visual stamp on XFA

    fields = list_signature_fields(str(output))
    assert [(f.name, f.is_filled) for f in fields] == [(FIELD, True)]

    signed_report = inspect_pdf_features(str(output))
    assert signed_report.has_xfa is True
    assert signed_report.needs_rendering is True
    assert signed_report.empty_sig_fields == ()

    # Incremental update: the original revision must remain byte-identical
    original = pdf.read_bytes()
    signed = output.read_bytes()
    assert signed[: len(original)] == original

    from pyhanko.pdf_utils.reader import PdfFileReader

    with open(output, "rb") as fh:
        reader = PdfFileReader(fh, strict=False)
        embedded = list(reader.embedded_signatures)
        assert len(embedded) == 1
        assert embedded[0].field_name == FIELD


def test_missing_field_is_created_under_that_name(tmp_path, p12_cert):
    """A named field absent from AcroForm is created with that exact name
    (Adobe binds the signature to the matching XFA template field)."""
    pdf = tmp_path / "forexebug.pdf"
    output = tmp_path / "signed.pdf"
    _save_dynamic_xfa_pdf_with_field(pdf)

    target = "form1[0].SubformSemnaturaOrdonator[0].SignatureField3[0]"
    engine = _make_engine(p12_cert)
    result = engine.sign_pdf(
        str(pdf), str(output), _make_doc_config(p12_cert, target),
    )

    assert result.success is True, result.error
    assert result.sig_name == target

    fields = {f.name: f.is_filled for f in list_signature_fields(str(output))}
    assert fields[FIELD] is False     # pre-existing field untouched
    assert fields[target] is True     # created and signed under the XFA name
    assert inspect_pdf_features(str(output)).has_xfa is True

    original = pdf.read_bytes()
    signed = output.read_bytes()
    assert signed[: len(original)] == original


def test_already_signed_field_falls_back_to_invisible(tmp_path, p12_cert):
    """When the named field is already signed, fall back to a fresh
    invisible signature instead of failing."""
    pdf = tmp_path / "forexebug.pdf"
    first = tmp_path / "first.pdf"
    second = tmp_path / "second.pdf"
    _save_dynamic_xfa_pdf_with_field(pdf)

    engine = _make_engine(p12_cert)
    result1 = engine.sign_pdf(
        str(pdf), str(first), _make_doc_config(p12_cert, FIELD),
    )
    assert result1.success is True, result1.error

    result2 = engine.sign_pdf(
        str(first), str(second), _make_doc_config(p12_cert, FIELD),
    )
    assert result2.success is True, result2.error
    assert result2.sig_name != FIELD  # fell back to a new invisible field

    fields = {f.name: f.is_filled for f in list_signature_fields(str(second))}
    assert fields[FIELD] is True
    assert sum(fields.values()) == 2


def test_filled_field_is_not_offered_again(tmp_path, p12_cert):
    pdf = tmp_path / "forexebug.pdf"
    output = tmp_path / "signed.pdf"
    _save_dynamic_xfa_pdf_with_field(pdf)

    engine = _make_engine(p12_cert)
    result = engine.sign_pdf(
        str(pdf), str(output), _make_doc_config(p12_cert, FIELD),
    )
    assert result.success is True, result.error

    report = inspect_pdf_features(str(output))
    assert report.empty_sig_fields == ()
