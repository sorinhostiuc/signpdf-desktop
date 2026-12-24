"""Tests for anchor-text -> XFA signature field resolution (ForexeBug).

The synthetic template mirrors the real ForexeBug structure: the fixed
approval text ("Aprob cele prevazute in prezentul document") lives in a
<draw> inside the same subform as the ordonator's signature field.
"""
import fitz

from src.core.xfa_fields import (
    find_sig_field_near_text,
    list_template_signature_fields,
    match_anchor_to_acroform_field,
    xfa_path_to_acroform_name,
)

TEMPLATE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<template xmlns="http://www.xfa.org/schema/xfa-template/3.0/">
  <subform name="form1">
    <subform name="SubformSemnaturaA">
      <draw name="Text1"><value><text>Avizat compartiment financiar</text></value></draw>
      <field name="SignatureField1"><ui><signature/></ui></field>
    </subform>
    <subform name="SubformSemnaturaOrdonator">
      <draw name="Text7"><value><text>Aprob cele prevazute in prezentul document Ordonator de credite</text></value></draw>
      <field name="SignatureField3"><ui><signature/></ui></field>
    </subform>
  </subform>
</template>
"""

ANCHOR = "Aprob cele prevazute in prezentul document"
ORDONATOR = "form1[0].SubformSemnaturaOrdonator[0].SignatureField3[0]"


def _save_xfa_pdf_with_template(path):
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 120), "Please wait...", fontsize=12)
    catalog_xref = doc.pdf_catalog()

    template_xref = doc.get_new_xref()
    doc.update_object(template_xref, "<< >>")
    doc.update_stream(template_xref, TEMPLATE_XML.encode("utf-8"))

    acroform_xref = doc.get_new_xref()
    doc.update_object(
        acroform_xref,
        f"<< /XFA [(template) {template_xref} 0 R] /Fields [] >>",
    )
    doc.xref_set_key(catalog_xref, "AcroForm", f"{acroform_xref} 0 R")
    doc.xref_set_key(catalog_xref, "NeedsRendering", "true")
    doc.save(str(path))
    doc.close()


def test_template_fields_are_listed(tmp_path):
    pdf = tmp_path / "form.pdf"
    _save_xfa_pdf_with_template(pdf)

    fields = list_template_signature_fields(str(pdf))
    assert "form1[0].SubformSemnaturaA[0].SignatureField1[0]" in fields
    assert ORDONATOR in fields


def test_anchor_resolves_to_adjacent_field(tmp_path):
    pdf = tmp_path / "form.pdf"
    _save_xfa_pdf_with_template(pdf)

    assert find_sig_field_near_text(str(pdf), ANCHOR) == ORDONATOR


def test_anchor_matching_ignores_diacritics_and_case(tmp_path):
    pdf = tmp_path / "form.pdf"
    _save_xfa_pdf_with_template(pdf)

    assert find_sig_field_near_text(
        str(pdf), "APROB CELE PREVĂZUTE ÎN PREZENTUL DOCUMENT",
    ) == ORDONATOR


def test_unknown_anchor_returns_none(tmp_path):
    pdf = tmp_path / "form.pdf"
    _save_xfa_pdf_with_template(pdf)

    assert find_sig_field_near_text(str(pdf), "text inexistent") is None


def test_match_reports_field_missing_from_acroform(tmp_path):
    pdf = tmp_path / "form.pdf"
    _save_xfa_pdf_with_template(pdf)

    name, exists = match_anchor_to_acroform_field(str(pdf), ANCHOR)
    assert name == ORDONATOR
    assert exists is False  # defined in the template only


def test_match_skips_already_signed_field(tmp_path):
    pdf = tmp_path / "form.pdf"
    _save_xfa_pdf_with_template(pdf)

    name, exists = match_anchor_to_acroform_field(
        str(pdf), ANCHOR, acroform_fields=[(ORDONATOR, True)],
    )
    assert name is None and exists is False


def test_match_prefers_acroform_spelling_when_present(tmp_path):
    pdf = tmp_path / "form.pdf"
    _save_xfa_pdf_with_template(pdf)

    name, exists = match_anchor_to_acroform_field(
        str(pdf), ANCHOR, acroform_fields=[(ORDONATOR, False)],
    )
    assert name == ORDONATOR
    assert exists is True


def test_non_xfa_pdf_returns_none(tmp_path):
    pdf = tmp_path / "plain.pdf"
    doc = fitz.open()
    doc.new_page()
    doc.save(str(pdf))
    doc.close()

    assert find_sig_field_near_text(str(pdf), ANCHOR) is None
    assert list_template_signature_fields(str(pdf)) == []


def test_acroform_name_building():
    assert xfa_path_to_acroform_name(
        ["form1", "SubformSemnaturaOrdonator", "SignatureField3"],
    ) == ORDONATOR
