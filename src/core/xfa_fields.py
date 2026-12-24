"""Resolve XFA signature fields from an anchor text.

ForexeBug / LiveCycle forms place their signature fields next to fixed
approval texts (e.g. "Aprob cele prevazute in prezentul document" next to
the "ordonator de credite" signature). MuPDF cannot extract that text —
it lives in the XFA template XML — so this module parses the template
directly:

    anchor text -> enclosing subform -> signature field -> AcroForm name

The returned name uses AcroForm SOM syntax (``form1[0].Subform[0].Sig[0]``)
so it can be passed to pyHanko as ``field_name``.
"""
from __future__ import annotations

import logging
import re
import unicodedata
from typing import List, Optional, Tuple

import fitz  # PyMuPDF

log = logging.getLogger(__name__)

_XFA_TEMPLATE_NS_RE = re.compile(
    r"\{http://www\.xfa\.org/schema/xfa-template/[^}]+\}"
)


def _normalize(text: str) -> str:
    """Lowercase, strip diacritics and collapse whitespace for matching."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return " ".join(text.lower().split())


def extract_xfa_part(pdf_path: str, part_name: str = "template") -> Optional[bytes]:
    """Return the raw XML of one XFA packet (template, datasets, ...)."""
    doc = fitz.open(pdf_path)
    try:
        catalog_xref = doc.pdf_catalog()
        value_type, value = doc.xref_get_key(catalog_xref, "AcroForm")
        if value_type != "xref":
            return None
        acroform_xref = int(str(value).split()[0])
        xfa_type, xfa_value = doc.xref_get_key(acroform_xref, "XFA")
        if xfa_type == "null":
            return None
        # Array form: [(name) ref (name) ref ...]. Accept any generation
        # number (not just "0") — some producers emit non-zero generations.
        refs = re.findall(r"\((\S+?)\)\s*(\d+)\s+\d+\s+R", str(xfa_value))
        for name, xref in refs:
            if name == part_name:
                return doc.xref_stream(int(xref))
        # Single-stream form: the whole XDP in one stream
        if xfa_type == "xref":
            return doc.xref_stream(int(str(xfa_value).split()[0]))
        return None
    except Exception as exc:
        log.debug("Could not extract XFA %s from %s: %s",
                  part_name, pdf_path, exc)
        return None
    finally:
        doc.close()


def _template_root(pdf_path: str):
    data = extract_xfa_part(pdf_path, "template")
    if not data:
        return None
    from lxml import etree

    parser = etree.XMLParser(recover=True, huge_tree=True)
    try:
        return etree.fromstring(data, parser=parser)
    except Exception as exc:
        log.debug("Could not parse XFA template of %s: %s", pdf_path, exc)
        return None


def _is_template_tag(el, localname: str) -> bool:
    if not isinstance(getattr(el, "tag", None), str):
        return False
    return _XFA_TEMPLATE_NS_RE.sub("", el.tag) == localname


def _signature_fields_in(node) -> List:
    """All <field> descendants of node that contain a <ui>/<signature>."""
    result = []
    for field in node.iter():
        if not _is_template_tag(field, "field"):
            continue
        for child in field.iter():
            if _is_template_tag(child, "signature"):
                result.append(field)
                break
    return result


def _xfa_path(el) -> List[str]:
    """Named ancestor chain (subform/field names), outermost first."""
    chain = []
    cur = el
    while cur is not None:
        if (_is_template_tag(cur, "subform") or _is_template_tag(cur, "field")):
            name = cur.get("name")
            if name:
                chain.append(name)
        cur = cur.getparent()
    return list(reversed(chain))


def xfa_path_to_acroform_name(path: List[str]) -> str:
    """form1, SubformX, SigY -> form1[0].SubformX[0].SigY[0]."""
    return ".".join(f"{part}[0]" for part in path)


def list_template_signature_fields(pdf_path: str) -> List[str]:
    """AcroForm-style names of every signature field in the XFA template."""
    root = _template_root(pdf_path)
    if root is None:
        return []
    return [
        xfa_path_to_acroform_name(_xfa_path(field))
        for field in _signature_fields_in(root)
    ]


def find_sig_field_near_text(
    pdf_path: str, anchor_text: str,
) -> Optional[str]:
    """Find the XFA signature field next to a fixed anchor text.

    Walks up from the text node to the nearest enclosing subform that
    contains signature fields and returns the first one as an
    AcroForm-style name, or None when the text or field is not found.
    """
    needle = _normalize(anchor_text)
    if not needle:
        return None
    root = _template_root(pdf_path)
    if root is None:
        return None

    hit = None
    # Primary: an element whose own text contains the anchor (unchanged
    # behaviour — never alters a form that already resolves correctly).
    for el in root.iter():
        if not isinstance(getattr(el, "tag", None), str):
            continue
        if el.text and needle in _normalize(el.text):
            hit = el
            break
    # Fallback: XFA captions often split the run across child elements / tails,
    # so el.text alone misses them. Match against the deepest element whose full
    # subtree text contains the anchor (the tightest container of the text).
    if hit is None:
        best_depth = -1
        for el in root.iter():
            if not isinstance(getattr(el, "tag", None), str):
                continue
            try:
                subtree_text = "".join(el.itertext())
            except Exception:
                continue
            if needle not in _normalize(subtree_text):
                continue
            depth = 0
            cur = el
            while cur is not None:
                depth += 1
                cur = cur.getparent()
            if depth > best_depth:
                hit, best_depth = el, depth
    if hit is None:
        return None

    cur = hit.getparent()
    while cur is not None:
        if _is_template_tag(cur, "subform"):
            fields = _signature_fields_in(cur)
            if fields:
                name = xfa_path_to_acroform_name(_xfa_path(fields[0]))
                log.info(
                    "XFA anchor %r -> signature field %s", anchor_text, name,
                )
                return name
        cur = cur.getparent()
    return None


def match_anchor_to_acroform_field(
    pdf_path: str, anchor_text: str,
    acroform_fields: Optional[List[Tuple[str, bool]]] = None,
) -> Tuple[Optional[str], bool]:
    """Resolve anchor text to a signable field name.

    Returns (field_name, exists_in_acroform):
      - the exact AcroForm field name when a matching field already
        exists in the PDF (preferring its enumerated spelling), or
      - the template-derived name when the field is defined in the XFA
        template but not yet materialized in AcroForm (Adobe binds the
        signature to the XFA field by name), or
      - (None, False) when the anchor cannot be resolved.
    """
    template_name = find_sig_field_near_text(pdf_path, anchor_text)
    if not template_name:
        return None, False

    if acroform_fields is None:
        try:
            from .pdf_features import list_signature_fields

            acroform_fields = [
                (f.name, f.is_filled)
                for f in list_signature_fields(pdf_path)
            ]
        except Exception:
            acroform_fields = []

    norm_template = _normalize(template_name)
    for name, is_filled in acroform_fields:
        if _normalize(name) == norm_template:
            if is_filled:
                log.info(
                    "XFA anchor field %s already signed", name,
                )
                return None, False
            return name, True
    return template_name, False
