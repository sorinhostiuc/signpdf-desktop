from types import SimpleNamespace

import fitz

from src.core.signer import SigningEngine
from src.core.stamp.model import (
    DocumentConfig,
    DocumentStampEntry,
    SigningConfig,
    StampConfig,
)


def _save_dynamic_xfa_pdf(path):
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
    doc.save(str(path))
    doc.close()


def test_dynamic_xfa_uses_invisible_container_signature(monkeypatch, tmp_path):
    pdf = tmp_path / "dynamic-xfa.pdf"
    output = tmp_path / "signed.pdf"
    _save_dynamic_xfa_pdf(pdf)

    pkcs11 = SimpleNamespace(is_connected=True, signer=object())
    engine = SigningEngine(pkcs11=pkcs11, tsa_url="")
    stamp = StampConfig(name="Container signature")
    stamp.sign_digitally = True
    doc_config = DocumentConfig(
        stamps=[DocumentStampEntry(order=0, enabled=True, stamp_config=stamp)],
        signing=SigningConfig(mode="pkcs11"),
    )

    captured = {}

    def fake_apply(input_path, output_path, signing, signer_obj, stamp_appearance=None):
        captured["stamp_appearance"] = stamp_appearance
        captured["invisible_signature"] = signing.invisible_signature
        output.write_bytes(pdf.read_bytes())
        return "Sig_1", "AA:BB"

    monkeypatch.setattr(engine, "_apply_digital_signature", fake_apply)

    result = engine.sign_pdf(str(pdf), str(output), doc_config)

    assert result.success is True
    assert result.stamps_applied == 0
    assert captured["stamp_appearance"] is None
    assert captured["invisible_signature"] is True


def test_dynamic_xfa_blocks_visual_only(tmp_path):
    pdf = tmp_path / "dynamic-xfa.pdf"
    output = tmp_path / "signed.pdf"
    _save_dynamic_xfa_pdf(pdf)

    engine = SigningEngine(pkcs11=SimpleNamespace(is_connected=False, signer=None), tsa_url="")
    stamp = StampConfig(name="Visual stamp")
    doc_config = DocumentConfig(
        stamps=[DocumentStampEntry(order=0, enabled=True, stamp_config=stamp)],
        signing=SigningConfig(mode="visual_only"),
    )

    result = engine.sign_pdf(str(pdf), str(output), doc_config)

    assert result.success is False
    assert "XFA" in result.error
    assert not output.exists()
