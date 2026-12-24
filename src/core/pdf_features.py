"""PDF feature inspection helpers used before previewing/signing."""
from __future__ import annotations

from dataclasses import dataclass, field
import logging
import re
from pathlib import Path
from typing import List, Optional, Tuple

import fitz  # PyMuPDF

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SignatureFieldInfo:
    """One AcroForm signature field found in a PDF."""
    name: str
    is_filled: bool
    page: Optional[int] = None  # 0-based, None when undeterminable
    rect: Optional[Tuple[float, float, float, float]] = None


@dataclass(frozen=True)
class PdfFeatureReport:
    path: str
    is_pdf: bool
    has_xfa: bool = False
    needs_rendering: bool = False
    livecycle_designer: bool = False
    fallback_page: bool = False
    empty_sig_fields: Tuple[str, ...] = field(default=())
    error: str = ""

    @property
    def is_dynamic_xfa(self) -> bool:
        """True when the PDF needs an XFA-aware viewer to show real content."""
        return bool(
            self.has_xfa
            or self.needs_rendering
            or (self.livecycle_designer and self.fallback_page)
        )


def inspect_pdf_features(path: str) -> PdfFeatureReport:
    """Inspect a PDF for XFA/LiveCycle features that MuPDF cannot render."""
    pdf_path = str(path or "")
    if not pdf_path or Path(pdf_path).suffix.lower() != ".pdf":
        return PdfFeatureReport(path=pdf_path, is_pdf=False)

    try:
        doc = fitz.open(pdf_path)
    except Exception as exc:
        return PdfFeatureReport(path=pdf_path, is_pdf=True, error=str(exc))

    try:
        metadata = doc.metadata or {}
        meta_text = " ".join(
            str(metadata.get(key, "") or "")
            for key in ("format", "creator", "producer")
        ).lower()
        livecycle = "livecycle" in meta_text

        catalog_xref = doc.pdf_catalog()
        needs_rendering = _xref_bool(doc, catalog_xref, "NeedsRendering")
        has_xfa = _catalog_has_xfa(doc, catalog_xref)
        fallback_page = _first_page_is_adobe_fallback(doc)

        try:
            empty_fields = tuple(
                f.name for f in list_signature_fields(pdf_path)
                if not f.is_filled
            )
        except Exception as exc:
            log.debug("Could not enumerate signature fields for %s: %s",
                      pdf_path, exc)
            empty_fields = ()

        return PdfFeatureReport(
            path=pdf_path,
            is_pdf=True,
            has_xfa=has_xfa,
            needs_rendering=needs_rendering,
            livecycle_designer=livecycle,
            fallback_page=fallback_page,
            empty_sig_fields=empty_fields,
        )
    except Exception as exc:
        log.debug("Could not inspect PDF features for %s: %s", pdf_path, exc)
        return PdfFeatureReport(path=pdf_path, is_pdf=True, error=str(exc))
    finally:
        doc.close()


def _xref_bool(doc: fitz.Document, xref: int, key: str) -> bool:
    try:
        value_type, value = doc.xref_get_key(xref, key)
    except Exception:
        return False
    return value_type == "bool" and str(value).lower() == "true"


def _catalog_has_xfa(doc: fitz.Document, catalog_xref: int) -> bool:
    try:
        value_type, value = doc.xref_get_key(catalog_xref, "AcroForm")
    except Exception:
        return False

    if value_type == "xref":
        try:
            acroform_xref = int(str(value).split()[0])
        except (IndexError, TypeError, ValueError):
            return False
        try:
            xfa_type, _xfa_value = doc.xref_get_key(acroform_xref, "XFA")
        except Exception:
            return False
        return xfa_type != "null"

    # Inline AcroForm dict/array: look for an actual /XFA *key* (a PDF name is
    # terminated by whitespace or a delimiter) so a field literally named
    # /XFADate etc. does not false-positive into XFA handling.
    return value_type in {"dict", "array"} and bool(
        re.search(r"/XFA(?:[\s/\[<(]|$)", str(value))
    )


def list_signature_fields(path: str) -> List[SignatureFieldInfo]:
    """List AcroForm signature fields (filled and empty) in a PDF.

    Uses pyHanko for authoritative name/filled status (works on XFA
    forms whose pages MuPDF cannot render) and best-effort page/rect
    lookup via the field widget's /P and /Rect entries.
    """
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.sign.fields import enumerate_sig_fields

    results: List[SignatureFieldInfo] = []
    with open(path, "rb") as fh:
        reader = PdfFileReader(fh, strict=False)
        page_refs = {}
        try:
            for idx, page in enumerate(reader.root["/Pages"]["/Kids"]):
                page_refs[page.reference.idnum] = idx
        except Exception:
            page_refs = {}

        for name, value, field_ref in enumerate_sig_fields(reader):
            page_idx: Optional[int] = None
            rect: Optional[Tuple[float, float, float, float]] = None
            try:
                field_obj = field_ref.get_object()
                if "/Rect" in field_obj:
                    rect = tuple(float(v) for v in field_obj["/Rect"])
                page_ref = field_obj.get("/P")
                if page_ref is not None and hasattr(page_ref, "reference"):
                    page_idx = page_refs.get(page_ref.reference.idnum)
            except Exception:
                pass
            results.append(SignatureFieldInfo(
                name=str(name),
                is_filled=value is not None,
                page=page_idx,
                rect=rect,
            ))
    return results


def _first_page_is_adobe_fallback(doc: fitz.Document) -> bool:
    if len(doc) < 1:
        return False
    try:
        text = (doc[0].get_text("text") or "").lower()
    except Exception:
        return False
    return (
        "please wait" in text
        and "adobe reader" in text
        and "proper contents of the document" in text
    )
