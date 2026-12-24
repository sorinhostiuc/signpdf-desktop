import fitz

from src.core.pdf_features import inspect_pdf_features, list_signature_fields


def _append_sig_field(src, dst, name, page=0, box=(100, 600, 300, 660)):
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.sign.fields import SigFieldSpec, append_signature_field

    with open(src, "rb") as fh:
        writer = IncrementalPdfFileWriter(fh, strict=False)
        append_signature_field(writer, SigFieldSpec(
            sig_field_name=name, on_page=page, box=box,
        ))
        with open(dst, "wb") as out:
            writer.write(out)


def _save_pdf(path, *, xfa=False, needs_rendering=False, livecycle=False, fallback=False):
    doc = fitz.open()
    page = doc.new_page()
    if fallback:
        page.insert_text((72, 120), "Please wait...", fontsize=12)
        page.insert_text(
            (72, 140),
            "If this message is not eventually replaced by the proper contents of the document,",
            fontsize=10,
        )
        page.insert_text((72, 160), "open it in Adobe Reader.", fontsize=10)
    else:
        page.insert_text((72, 120), "Normal PDF content", fontsize=12)

    if livecycle:
        doc.set_metadata(
            {
                "creator": "Adobe LiveCycle Designer ES 10.0",
                "producer": "Adobe LiveCycle Designer ES 10.0",
            }
        )

    catalog_xref = doc.pdf_catalog()
    if xfa:
        acroform_xref = doc.get_new_xref()
        doc.update_object(acroform_xref, "<< /XFA [(template) 1 0 R] /Fields [] >>")
        doc.xref_set_key(catalog_xref, "AcroForm", f"{acroform_xref} 0 R")
    if needs_rendering:
        doc.xref_set_key(catalog_xref, "NeedsRendering", "true")

    doc.save(str(path))
    doc.close()


def test_normal_pdf_is_not_dynamic_xfa(tmp_path):
    pdf = tmp_path / "normal.pdf"
    _save_pdf(pdf)

    report = inspect_pdf_features(str(pdf))

    assert report.is_pdf is True
    assert report.is_dynamic_xfa is False
    assert report.has_xfa is False
    assert report.needs_rendering is False


def test_xfa_needs_rendering_pdf_is_dynamic(tmp_path):
    pdf = tmp_path / "xfa.pdf"
    _save_pdf(pdf, xfa=True, needs_rendering=True)

    report = inspect_pdf_features(str(pdf))

    assert report.has_xfa is True
    assert report.needs_rendering is True
    assert report.is_dynamic_xfa is True


def test_livecycle_fallback_page_is_dynamic(tmp_path):
    pdf = tmp_path / "livecycle.pdf"
    _save_pdf(pdf, livecycle=True, fallback=True)

    report = inspect_pdf_features(str(pdf))

    assert report.livecycle_designer is True
    assert report.fallback_page is True
    assert report.is_dynamic_xfa is True


def test_non_pdf_path_is_ignored(tmp_path):
    txt = tmp_path / "note.txt"
    txt.write_text("not a pdf")

    report = inspect_pdf_features(str(txt))

    assert report.is_pdf is False
    assert report.is_dynamic_xfa is False


def test_list_signature_fields_reports_empty_field(tmp_path):
    plain = tmp_path / "plain.pdf"
    with_field = tmp_path / "with_field.pdf"
    _save_pdf(plain, xfa=True, needs_rendering=True)
    _append_sig_field(plain, with_field, "ordonator_de_credite")

    assert list_signature_fields(str(plain)) == []

    fields = list_signature_fields(str(with_field))
    assert len(fields) == 1
    assert fields[0].name == "ordonator_de_credite"
    assert fields[0].is_filled is False
    assert fields[0].page == 0
    assert fields[0].rect == (100.0, 600.0, 300.0, 660.0)

    report = inspect_pdf_features(str(with_field))
    assert report.empty_sig_fields == ("ordonator_de_credite",)


def test_pdf_without_fields_has_empty_sig_fields_tuple(tmp_path):
    pdf = tmp_path / "normal.pdf"
    _save_pdf(pdf)

    report = inspect_pdf_features(str(pdf))
    assert report.empty_sig_fields == ()
