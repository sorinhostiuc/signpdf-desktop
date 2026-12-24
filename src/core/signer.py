"""
SignPDF — Signing Engine
Orchestrates the full signing pipeline:
  1. Apply visual stamps (logo + text)
  2. Apply cryptographic signature (pyHanko + PKCS#11 + TSA)
"""
from __future__ import annotations
import hashlib
import math
import os
import logging
import shutil
import io
import uuid
from enum import Enum
from datetime import datetime
from pathlib import Path
from dataclasses import dataclass, field, replace
from typing import Any, Dict, Optional, List, Callable, Tuple
import fitz  # PyMuPDF

from .stamp.model import StampConfig, DocumentConfig
from .stamp.renderer import StampRenderer
from .stamp.variables import VariableResolver
from .signing_plan import (
    _fixed_position,
    find_template_text_placement_locations_on_page,
    get_target_pages_for_stamp,
    resolve_document_plan,
)
from .name_finder import (
    find_name_in_pdf, find_name_on_page, calculate_stamp_position,
    find_best_name_location_on_page,
)
from .pkcs11_manager import PKCS11Manager
from .converter import conversion_dir_for, is_pdf, is_convertible, convert_to_pdf
from .i18n import tr
from .pdf_features import has_filled_signature, inspect_pdf_features, list_signature_fields
from .tsa import TSAManager, DEFAULT_TSA_URLS
from .p12_loader import (
    load_p12_signer as _load_p12_signer_fn,
    is_self_signed as _is_self_signed_fn,
    build_validation_context as _build_validation_context_fn,
    get_cert_fingerprint,
)

log = logging.getLogger(__name__)

# Signature appearances are displayed at their PDF point size. A 3x render
# provides 216 DPI; tsa.py then converts it to an indexed palette with alpha.
# This keeps text/logo edges sharp without embedding a full RGB image.
_SIGNATURE_APPEARANCE_RENDER_SCALE = 3


# ── Name-not-found decision ──────────────────────────────────────────────────

class NameNotFoundAction(Enum):
    """What to do when auto-detect cannot find the signer's name."""
    PLACE_DEFAULT = "place_default"   # Place stamp at fixed/default position
    PLACE_CUSTOM  = "place_custom"    # Place stamp at user-specified coordinates
    SKIP_PAGE     = "skip_page"       # Skip this page (original behavior)
    SKIP_FILE     = "skip_file"       # Skip the entire file
    CANCEL_ALL    = "cancel_all"      # Abort the batch


@dataclass
class NameNotFoundDecision:
    """Result of the name-not-found user decision, optionally with custom coordinates."""
    action: NameNotFoundAction
    custom_x: Optional[float] = None
    custom_y: Optional[float] = None


# Type: callback(filename, stamp_name, page_num, total_pages, searched_variants)
#       → NameNotFoundDecision
NameNotFoundCallback = Callable[[str, str, int, int, List[str]], NameNotFoundDecision]

# Type: callback(filename, stamp_name, page_num, total_pages, x, y, variant_found, all_count)
#       → NameNotFoundDecision  (reuse same decision type)
# Called when name IS found but multiple instances exist — user must confirm placement.
NameFoundConfirmCallback = Callable[
    [str, str, int, int, float, float, str, int],
    NameNotFoundDecision,
]


# ── Signature field naming ───────────────────────────────────────────────────

def _get_unique_sig_name(reader: Any) -> str:
    """Find a unique signature field name in the PDF."""
    existing = set()
    try:
        root = reader.root
        if "/AcroForm" in root and "/Fields" in root["/AcroForm"]:
            for f in root["/AcroForm"]["/Fields"]:
                obj = f.get_object()
                if "/T" in obj:
                    existing.add(str(obj["/T"]))
    except Exception:
        pass
    n = 1
    while True:
        name = f"Sig_{n}"
        if name not in existing:
            return name
        n += 1


def _signature_field_box_for_visual_rect(
    page: fitz.Page,
    x: float,
    y: float,
    width: float,
    height: float,
) -> Tuple[float, float, float, float]:
    """Map a preview/page.rect stamp rectangle to a rotating pyHanko box.

    Preview placement uses PyMuPDF's visual page coordinates: top-left origin
    in ``page.rect`` space after page rotation has been applied. pyHanko
    writes a widget annotation ``/Rect`` with lower-left origin coordinates.

    The visible signature widget is allowed to rotate with the page. On rotated
    pages, this means the widget box dimensions are swapped in unrotated page
    coordinates. The PNG appearance is pre-rotated by the page rotation before
    being placed in that box, so the final on-screen stamp remains upright and
    keeps the preview size.
    """
    x = float(x)
    y = float(y)
    width = float(width)
    height = float(height)
    visual_rect = fitz.Rect(x, y, x + width, y + height)

    # derotation_matrix undoes /Rotate, leaving top-left coordinates relative
    # to the CropBox. PDF user space needs the CropBox origin added back: with
    # the page height alone, the field landed away from the preview on every
    # cropped page and on pages whose MediaBox does not start at (0, 0).
    # (page.transformation_matrix drops that origin on rotated pages, so it
    # cannot be used here. page.cropbox has its y axis measured down from the
    # top of the MediaBox.)
    flat = visual_rect * page.derotation_matrix
    flat.normalize()
    left = float(page.cropbox.x0)
    top = float(page.mediabox.y1) - float(page.cropbox.y0)
    return (
        left + float(flat.x0),
        top - float(flat.y1),
        left + float(flat.x1),
        top - float(flat.y0),
    )


def _rotate_png_for_page_rotation(
    png_bytes: bytes,
    width_pt: float,
    height_pt: float,
    page_rotation: int,
) -> Tuple[bytes, float, float]:
    """Pre-rotate a PNG appearance to compensate for page widget rotation."""
    rotation = int(page_rotation or 0) % 360
    if rotation == 0:
        return png_bytes, width_pt, height_pt

    from PIL import Image

    with Image.open(io.BytesIO(png_bytes)) as image:
        rotated = image.convert("RGBA").rotate(rotation, expand=True)
        out = io.BytesIO()
        rotated.save(out, format="PNG")

    if rotation in (90, 270):
        return out.getvalue(), height_pt, width_pt
    return out.getvalue(), width_pt, height_pt


# ── Position calculator ──────────────────────────────────────────────────────

def _calculate_position(
    stamp: StampConfig,
    page: fitz.Page,
    pdf_path: str,
    stamp_w: float,
    stamp_h: float,
    page_num_1based: int = 0,
) -> tuple[int, float, float, bool]:
    """
    Calculate where to place the stamp on the page.
    Returns (page_num, x, y, auto_detect_fallback).

    auto_detect_fallback is True when auto-detect mode was active but the
    name was not found, so the position fell back to the fixed default.

    page_num_1based: pagina curentă (1-based) — folosit pentru a consulta
                     override-urile per pagină din PlacementConfig.
    """
    placement = stamp.placement

    # Override per pagină sau global (din preview drag-and-drop)
    pos = placement.get_position_for_page(page_num_1based)
    if pos is not None:
        return 0, pos[0], pos[1], False

    # The name was searched by the caller; this is the position for "not found"
    # and for stamps without automatic detection. Same rule as the preview.
    auto_detect_fallback = bool(
        placement.mode == "auto_detect" and placement.auto_detect.name_variants
    )
    if auto_detect_fallback:
        log.warning("Auto-detect: name not found, falling back to fixed position")
    x, y = _fixed_position(stamp, page, stamp_w, stamp_h)
    return 0, x, y, auto_detect_fallback


def _stamp_sizes(stamp: StampConfig, renderer: StampRenderer) -> tuple[float, float, float, float]:
    """Stamp width and height, then those of the box it takes when rotated."""
    w, h = renderer._calculate_stamp_bounds()
    rotation = getattr(stamp, 'rotation', 0) or 0
    if rotation % 360 == 0:
        return w, h, w, h
    angle = math.radians(rotation)
    cos_a, sin_a = abs(math.cos(angle)), abs(math.sin(angle))
    margin = 10  # must match renderer._render_rotated
    full_w, full_h = w + margin * 2, h + margin * 2
    return w, h, full_w * cos_a + full_h * sin_a, full_w * sin_a + full_h * cos_a


# ── Determine which pages to stamp ──────────────────────────────────────────

def _get_target_pages(stamp: StampConfig, total_pages: int,
                      pdf_path: str = "") -> List[int]:
    """Return list of 0-indexed page numbers to apply the stamp to."""
    pages, _reason = get_target_pages_for_stamp(stamp, total_pages, pdf_path)
    return pages


# ── Main Signing Pipeline ───────────────────────────────────────────────────

class SigningResult:
    def __init__(self, filename: str) -> None:
        self.filename: str = filename
        self.success: bool = False
        self.sig_name: Optional[str] = None
        self.stamps_applied: int = 0
        self.error: Optional[str] = None
        self.name_found: Optional[str] = None
        self.name_skipped: bool = False
        self.skip_reason: Optional[str] = None
        self.output_path: Optional[str] = None
        # F10: auto-verify post-signing
        self.verify_ok: Optional[bool] = None
        self.verify_error: Optional[str] = None
        self.verify_details: str = ""  # human-readable verification summary
        # Track when auto-detect silently fell back to fixed position
        self.auto_detect_fallback: bool = False
        # SHA-256 fingerprint of the signing certificate
        self.cert_fingerprint: Optional[str] = None
        # Signing policy/source diagnostics for logs and batch reports
        self.signing_mode: str = ""
        self.signer_source: str = ""
        self.signer_label: str = ""
        self.pades_profile: str = ""
        self.tsa_required: bool = False
        self.ltv_requested: bool = False
        self.ltv_applied: bool = False
        self.timestamped: bool = False
        self.signature_count: int = 0
        self.timestamp_count: int = 0
        self.created_signature_fields: List[str] = []
        self.new_signature_count: int = 0
        self.new_timestamp_count: int = 0
        self.tsa_url_used: str = ""
        self.subfilter: str = ""
        self.self_signed_cert: Optional[bool] = None
        self.policy_issues: List[str] = []
        # Set to a WriteAccess when the failure was the filesystem refusing the
        # write, so the UI can offer to open the permission editor instead of
        # only printing the error.
        self.access_problem = None
        # The user chose to stop the whole batch from a placement dialog.
        self.cancelled: bool = False

    def __repr__(self) -> str:
        if self.success:
            return f"✅ {self.filename} — {self.stamps_applied} stamp(s), sig={self.sig_name}"
        elif self.name_skipped:
            reason = self.skip_reason or tr("skip_reason_name_not_found")
            return f"⚠️  {self.filename} — SKIP: {reason}"
        else:
            return f"❌ {self.filename} — {self.error}"


@dataclass
class BatchSigningReport:
    """Summary report for a batch signing operation."""
    total_files: int = 0
    successful: int = 0
    failed: int = 0
    skipped: int = 0
    auto_detect_failures: int = 0  # times auto-detect fell back to fixed position
    results: List[SigningResult] = field(default_factory=list)
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None

    @property
    def duration_seconds(self) -> float:
        """Return elapsed time in seconds, or 0.0 if times are not set."""
        if self.start_time and self.end_time:
            return (self.end_time - self.start_time).total_seconds()
        return 0.0

    def summary_text(self) -> str:
        """Generate a human-readable summary (Romanian/English via i18n)."""
        lines = [
            tr("batch_report_title"),
            f"  {tr('batch_report_success', count=self.successful)}",
            f"  {tr('batch_report_failed', count=self.failed)}",
            f"  {tr('batch_report_skipped', count=self.skipped)}",
        ]
        if self.auto_detect_failures > 0:
            lines.append(
                f"  {tr('batch_report_auto_detect_fallback', count=self.auto_detect_failures)}"
            )
        lines.append(
            f"  {tr('batch_report_duration', seconds=f'{self.duration_seconds:.1f}')}"
        )
        # List individual failures
        failures = [r for r in self.results if not r.success and not r.name_skipped]
        if failures:
            lines.append("")
            lines.append(tr("batch_report_summary"))
            for r in failures:
                lines.append(f"  - {r.filename}: {r.error}")
        return "\n".join(lines)

    def summary_html(self) -> str:
        """Generate HTML summary for display in QTextEdit."""
        ok_color = "#2e7d32"    # green
        fail_color = "#c62828"  # red
        warn_color = "#ef6c00"  # orange
        neutral_color = "#555"

        html_parts = [
            f"<h3>{tr('batch_report_title')}</h3>",
            "<table style='border-collapse:collapse;'>",
            f"<tr><td style='padding:2px 8px;color:{ok_color};font-weight:bold;'>"
            f"&#9679;</td><td>{tr('batch_report_success', count=self.successful)}</td></tr>",
            f"<tr><td style='padding:2px 8px;color:{fail_color};font-weight:bold;'>"
            f"&#9679;</td><td>{tr('batch_report_failed', count=self.failed)}</td></tr>",
            f"<tr><td style='padding:2px 8px;color:{neutral_color};font-weight:bold;'>"
            f"&#9679;</td><td>{tr('batch_report_skipped', count=self.skipped)}</td></tr>",
        ]
        if self.auto_detect_failures > 0:
            html_parts.append(
                f"<tr><td style='padding:2px 8px;color:{warn_color};font-weight:bold;'>"
                f"&#9679;</td><td>{tr('batch_report_auto_detect_fallback', count=self.auto_detect_failures)}</td></tr>"
            )
        html_parts.append(
            f"<tr><td style='padding:2px 8px;color:{neutral_color};'>"
            f"&#9202;</td><td>{tr('batch_report_duration', seconds=f'{self.duration_seconds:.1f}')}</td></tr>"
        )
        html_parts.append("</table>")

        # List individual failures
        failures = [r for r in self.results if not r.success and not r.name_skipped]
        if failures:
            html_parts.append(f"<h4 style='color:{fail_color};'>{tr('batch_report_summary')}</h4>")
            html_parts.append("<ul>")
            for r in failures:
                html_parts.append(
                    f"<li><b>{r.filename}</b>: "
                    f"<span style='color:{fail_color};'>{r.error}</span></li>"
                )
            html_parts.append("</ul>")

        # List auto-detect fallbacks as warnings
        fallbacks = [r for r in self.results if r.auto_detect_fallback]
        if fallbacks:
            html_parts.append(
                f"<h4 style='color:{warn_color};'>"
                f"{tr('batch_report_auto_detect_fallback', count=len(fallbacks))}</h4>"
            )
            html_parts.append("<ul>")
            for r in fallbacks:
                html_parts.append(
                    f"<li><span style='color:{warn_color};'>{r.filename}</span></li>"
                )
            html_parts.append("</ul>")

        return "\n".join(html_parts)


class SigningEngine:
    """Main signing orchestrator."""

    # Kept for backward compatibility; canonical list lives in tsa.py
    DEFAULT_TSA_URLS = DEFAULT_TSA_URLS

    def __init__(
        self,
        pkcs11: PKCS11Manager,
        tsa_url: str = "http://timestamp.digicert.com",
        tsa_urls: Optional[List[str]] = None,
        assets_dir: str = "",
        p12_path: str = "",
        p12_passphrase: str = "",
    ):
        self.pkcs11 = pkcs11
        self.assets_dir = assets_dir
        self.p12_path = p12_path
        self._p12_passphrase: str = p12_passphrase
        self._p12_signer = None

        # Delegate TSA management to TSAManager
        self._tsa_manager = TSAManager(tsa_url=tsa_url, tsa_urls=tsa_urls)

        # Expose tsa_url / tsa_urls for backward compatibility
        self.tsa_url = self._tsa_manager.tsa_url
        self.tsa_urls = self._tsa_manager.tsa_urls

    # -- P12 passphrase management (consolidated) --------------------------------

    @property
    def p12_passphrase(self) -> str:
        """The current P12 certificate passphrase."""
        return self._p12_passphrase

    def set_p12_passphrase(self, passphrase: str) -> None:
        """Validate and store the P12 passphrase.

        Resets any cached P12 signer so the next signing operation
        will re-load the certificate with the new passphrase.

        Args:
            passphrase: The P12 certificate password (may be empty for
                        password-less certificates).
        """
        if not isinstance(passphrase, str):
            raise TypeError("P12 passphrase must be a string")
        self._p12_passphrase = passphrase
        # Invalidate cached signer so it gets re-loaded with new passphrase
        self._p12_signer = None
        log.debug("P12 passphrase updated (cached signer invalidated)")

    # -- Delegates to tsa.py / p12_loader.py ------------------------------------

    def _get_timestamper(self) -> Optional[Any]:
        """Get a timestamper, trying multiple TSA URLs with fallback."""
        return self._tsa_manager.get_timestamper()

    @staticmethod
    def _is_self_signed(signer_obj: Any) -> bool:
        """Check if the signing certificate is self-signed."""
        return _is_self_signed_fn(signer_obj)

    def _build_validation_context(self, signer_obj: Any) -> Optional[Any]:
        """Build a ValidationContext for LTV embedding."""
        return _build_validation_context_fn(signer_obj)

    def _render_stamp_to_image(
        self, stamp: StampConfig, renderer: StampRenderer,
        stamp_w: float, stamp_h: float,
    ) -> Tuple[bytes, float, float]:
        """Render a stamp to PNG bytes using fitz (in memory, no file modification).

        Accounts for rotation: the temp page is sized to fit the rotated
        bounding box so nothing gets clipped.

        Returns (png_bytes, width_pt, height_pt).
        """
        import math
        rotation = getattr(stamp, 'rotation', 0) or 0
        if rotation and rotation % 360 != 0:
            # Renderer uses margin=10 internally; match that for size calc
            margin = 10
            rad = math.radians(rotation)
            cos_a, sin_a = abs(math.cos(rad)), abs(math.sin(rad))
            tw, th = stamp_w + margin * 2, stamp_h + margin * 2
            rot_w = tw * cos_a + th * sin_a
            rot_h = tw * sin_a + th * cos_a
        else:
            rot_w, rot_h = stamp_w, stamp_h

        # Create temp page large enough for the rotated stamp
        tmp_doc = fitz.open()
        tmp_page = tmp_doc.new_page(width=rot_w, height=rot_h)
        # Offset so the rotated stamp centers on the page
        ox = (rot_w - stamp_w) / 2
        oy = (rot_h - stamp_h) / 2
        renderer.render_on_page(tmp_page, ox, oy)
        scale = _SIGNATURE_APPEARANCE_RENDER_SCALE
        pix = tmp_page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=True)
        png_data = pix.tobytes("png")
        tmp_doc.close()
        return png_data, rot_w, rot_h

    def _write_visually_stamped_pdf(
        self, src_path: str, placements: List[Tuple], out_path: str,
    ) -> None:
        """Draw stamp placements straight onto the pages and save to out_path.

        Used for stamps that carry no digital signature: either the whole run
        is visual-only, or the stamp has sign_digitally=False while other
        stamps in the same run do get signature fields.

        Placements are in PyMuPDF page.rect visual space, while insert_image
        works in unrotated page space: on a rotated page both the rectangle
        and the picture have to be turned back first. The rectangle goes
        through PDF user space and page.transformation_matrix because that is
        the matrix insert_image itself inverts, CropBox quirks included.
        """
        doc = fitz.open(src_path)
        try:
            for _stamp, _renderer, _pn, _x, _y, _w, _h, _pw, _ph in placements:
                page = doc[_pn]
                _renderer.resolver.page_num = _pn + 1
                png_bytes, _aw, _ah = self._render_stamp_to_image(
                    _stamp, _renderer, _w, _h
                )
                rect = fitz.Rect(_signature_field_box_for_visual_rect(
                    page, _x, _y, _aw, _ah,
                )) * page.transformation_matrix
                rect.normalize()
                png_bytes, _, _ = _rotate_png_for_page_rotation(
                    png_bytes, _aw, _ah, page.rotation,
                )
                page.insert_image(rect, stream=png_bytes, overlay=True)
            doc.save(out_path, garbage=3, deflate=True)
        finally:
            doc.close()

    def _sign_with_tsa_fallback(
        self, input_path: str, output_path: str,
        signing: 'SigningConfig', signer_obj: Any,
        stamp_appearance: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Delegate to TSAManager.sign_with_tsa_fallback."""
        return self._tsa_manager.sign_with_tsa_fallback(
            input_path, output_path, signing, signer_obj,
            is_self_signed_fn=self._is_self_signed,
            build_validation_ctx_fn=self._build_validation_context,
            stamp_appearance=stamp_appearance,
        )

    def sign_pdf(
        self,
        pdf_path: str,
        output_path: str,
        doc_config: DocumentConfig,
        progress_callback: Optional[Callable[[str], None]] = None,
        name_not_found_callback: Optional[NameNotFoundCallback] = None,
        name_found_confirm_callback: Optional[NameFoundConfirmCallback] = None,
        page_stamped_callback: Optional[Callable[[str, int, int, float, float], None]] = None,
    ) -> SigningResult:
        """
        Sign a single PDF with the given document configuration.

        name_not_found_callback: called when auto-detect cannot find the name.
            Receives (filename, stamp_name, page_num, total_pages, searched_variants).
            Returns a NameNotFoundAction. If None, defaults to SKIP_PAGE.

        name_found_confirm_callback: called when multiple instances of the name
            are found and the user should confirm placement. Receives
            (filename, stamp_name, page_num, total_pages, x, y, variant, count).
            Returns a NameNotFoundDecision. If None, auto-places at best location.

        page_stamped_callback: called after a stamp is placed on a page (non-blocking).
            Receives (filename, page_num_1based, total_pages, stamp_x, stamp_y).
            Used to update the preview as signing progresses.
        """
        filename = os.path.basename(pdf_path)
        result = SigningResult(filename)
        result.signing_mode = getattr(doc_config.signing, "mode", "")
        result.pades_profile = getattr(doc_config.signing, "pades_profile", "standard")
        result.tsa_required = bool(getattr(doc_config.signing, "require_tsa", False))
        result.ltv_requested = bool(getattr(doc_config.signing, "enable_ltv", False))
        tmp_path = None
        _converted_pdf = None

        def _log(msg: str):
            log.info(msg)
            if progress_callback:
                progress_callback(msg)

        doc = None
        _heights_doc = None
        _sig_intermediates: List[str] = []
        try:
            ts = datetime.now()
            timestamp_str = ts.strftime("%d.%m.%Y %H:%M")

            # Collect enabled stamps
            active_stamps = [
                entry for entry in doc_config.stamps
                if entry.enabled
            ]

            if not active_stamps:
                result.error = tr("signer_no_active_stamp")
                return result

            # ── Convert non-PDF files to PDF first ──
            _original_input_path = pdf_path  # preserve for re-conversion recovery
            if not is_pdf(pdf_path):
                if is_convertible(pdf_path):
                    _conv_dir = conversion_dir_for(pdf_path)
                    os.makedirs(_conv_dir, exist_ok=True)
                    _log(f"Converting {filename} to PDF...")
                    ok, _conv_path, _conv_err = convert_to_pdf(pdf_path, output_dir=_conv_dir)
                    if ok and _conv_err:
                        # Only unattended signing converts here; the user has
                        # not seen this PDF, so an incomplete one is refused.
                        result.error = (
                            f"{filename} was not signed: LibreOffice is needed "
                            f"to convert it completely."
                        )
                        return result
                    if ok and _conv_path:
                        _converted_pdf = _conv_path
                        pdf_path = _conv_path
                        log.info(f"Converted to PDF: {_conv_path}")
                    else:
                        result.error = f"Conversion failed: {_conv_err}"
                        return result
                else:
                    ext = Path(pdf_path).suffix.lower()
                    result.error = f"Unsupported file format: {ext}"
                    return result

            # ── Open PDF (read-only for analysis; page content is NOT modified) ──
            output_dir = os.path.dirname(output_path)
            tmp_path = None  # will be set later if needed

            if not os.path.isfile(pdf_path):
                # Converted temp file may have been cleaned up — try the original source
                _orig = _original_input_path
                if _orig and os.path.isfile(_orig) and is_convertible(_orig):
                    _rconv_dir = conversion_dir_for(_orig)
                    os.makedirs(_rconv_dir, exist_ok=True)
                    _log(f"Re-converting {os.path.basename(_orig)} (temp file lost)...")
                    _rok, _rpath, _rerr = convert_to_pdf(_orig, output_dir=_rconv_dir)
                    if _rok and _rpath:
                        pdf_path = _rpath
                        _converted_pdf = _rpath
                    else:
                        result.error = f"File not found and re-conversion failed: {pdf_path}"
                        return result
                else:
                    result.error = f"File not found: {pdf_path}"
                    return result
            doc = fitz.open(pdf_path)
            if doc.needs_pass:
                result.error = tr("signer_pdf_password_protected")
                return result
            total_pages = len(doc)

            mode = doc_config.signing.mode  # auto, pkcs11, p12, visual_only
            digital_stamps = [
                entry for entry in active_stamps
                if entry.stamp_config.sign_digitally
            ]
            wants_digital = len(digital_stamps) > 0

            def _has_candidate_digital_signer() -> bool:
                if mode == "pkcs11":
                    return bool(getattr(self.pkcs11, "is_connected", False))
                p12 = doc_config.signing.p12_path or self.p12_path
                has_p12 = bool(p12 and os.path.isfile(p12))
                if mode == "p12":
                    return has_p12
                if mode == "auto":
                    return bool(getattr(self.pkcs11, "is_connected", False) or has_p12)
                return False

            _pdf_features = inspect_pdf_features(pdf_path)
            if _pdf_features.is_dynamic_xfa and mode != "visual_only" and active_stamps:
                wants_digital = True
                if not digital_stamps:
                    digital_stamps = active_stamps[:1]
            _xfa_container_only = bool(
                _pdf_features.is_dynamic_xfa
                and wants_digital
                and mode != "visual_only"
                and _has_candidate_digital_signer()
            )
            if _pdf_features.is_dynamic_xfa and not _xfa_container_only:
                result.error = tr("signer_xfa_requires_digital_signature")
                return result
            if _xfa_container_only:
                _log(tr("signer_xfa_container_only"))

            stamps_applied = 0
            # Collect stamp placements: each entry is
            # (stamp, renderer, page_num_0based, x, y, stamp_w, stamp_h)
            _stamp_placements = []
            _skip_file_due_to_text_pages = False
            _skip_file_due_to_best_match = False

            for entry in ([] if _xfa_container_only else active_stamps):
                stamp = entry.stamp_config
                log.info(
                    f"[SIGNER] Processing stamp '{stamp.name}': "
                    f"mode={stamp.placement.mode}, page={stamp.placement.page}, "
                    f"side={stamp.placement.auto_detect.side}, "
                    f"offset_x={stamp.placement.auto_detect.offset_x}, "
                    f"variants={stamp.placement.auto_detect.name_variants[:3] if stamp.placement.auto_detect.name_variants else []}, "
                    f"scale={stamp.scale}"
                )

                # Create resolver for this stamp
                _extra = getattr(doc_config.signing, 'extra_variables', None) or {}
                resolver = VariableResolver(
                    filename=filename,
                    total_pages=total_pages,
                    timestamp=ts,
                    extra_vars=_extra,
                )

                # Render signature stamp
                renderer = StampRenderer(stamp, resolver, self.assets_dir)
                stamp_w, stamp_h, pos_w, pos_h = _stamp_sizes(stamp, renderer)

                target_pages, target_skip_reason = get_target_pages_for_stamp(
                    stamp, total_pages, pdf_path,
                )
                _skipped_pages = []
                if not target_pages and stamp.placement.page == "text_pages":
                    result.name_skipped = True
                    result.skip_reason = tr("skip_reason_template_string_not_found")
                    _skip_file_due_to_text_pages = True
                    _variants = stamp.placement.auto_detect.name_variants if stamp.placement.auto_detect else []
                    log.warning(
                        f"text_pages: skipping '{filename}' because none of the "
                        f"configured strings were found: {_variants}"
                    )
                    _log(tr("signer_text_not_found_file_skipped"))
                    continue
                if not target_pages and stamp.placement.page == "best_match":
                    result.name_skipped = True
                    result.skip_reason = target_skip_reason or tr("skip_reason_name_not_found")
                    _skip_file_due_to_best_match = True
                    log.warning(
                        f"best_match: skipping '{filename}' because none of the "
                        f"configured strings were found"
                    )
                    _log(tr("skip_reason_name_not_found"))
                    continue
                if not target_pages:
                    result.name_skipped = True
                    result.skip_reason = target_skip_reason or tr("skip_reason_name_not_found")
                    log.warning(f"Skipping stamp '{stamp.name}' in '{filename}': {result.skip_reason}")
                    _log(result.skip_reason)
                    continue

                # ── Auto-detect + "Best match" (single global pick) ──
                # When page == "best_match", the probabilistic scorer picks the
                # SINGLE best location across the whole PDF and we stamp only
                # there. When page == "custom_selection" with auto_detect, we
                # restrict to the selected pages and stamp once at the best
                # among them. Other page values ("all", "text_pages", "first",
                # "last", "custom") keep their literal semantics.
                _global_best_loc = None
                if (stamp.placement.mode == "auto_detect"
                        and stamp.placement.auto_detect.name_variants):
                    try:
                        from .name_finder import (
                            find_best_name_location_on_page,
                            score_location_composite,
                        )
                        if (stamp.placement.page == "custom_selection"
                              and target_pages and len(target_pages) > 1):
                            _best_score = -1.0
                            _best_pn = None
                            _best_loc_inner = None
                            _sel_doc = fitz.open(pdf_path)
                            try:
                                for _pn in target_pages:
                                    _bl, _all, _ = find_best_name_location_on_page(
                                        pdf_path, _pn,
                                        stamp.placement.auto_detect.name_variants,
                                        total_pages=total_pages,
                                    )
                                    if _bl is None:
                                        continue
                                    _s = score_location_composite(
                                        _sel_doc[_pn], _bl, _pn, total_pages,
                                    )
                                    if _s > _best_score:
                                        _best_score = _s
                                        _best_pn = _pn
                                        _best_loc_inner = _bl
                            finally:
                                _sel_doc.close()
                            if _best_loc_inner is not None:
                                _global_best_loc = _best_loc_inner
                                target_pages = [_best_pn]
                                log.info(
                                    f"custom_selection auto-detect: best page "
                                    f"{_best_pn+1} score={_best_score:.1f}"
                                )
                    except Exception as _e:
                        log.warning(f"auto-detect best-match lookup failed: {_e}")

                for pn in target_pages:
                    page = doc[pn]

                    # ── Pre-set position (from multi-sig or drag-and-drop) — skip auto-detect ──
                    pre_pos = stamp.placement.get_position_for_page(pn + 1)
                    if pre_pos is not None:
                        sx, sy = pre_pos
                        log.info(f"Using pre-set position for page {pn+1}: ({sx:.1f}, {sy:.1f})")
                        resolver.page_num = pn + 1
                        _stamp_placements.append((stamp, renderer, pn, sx, sy, stamp_w, stamp_h, pos_w, pos_h))
                        if page_stamped_callback is not None:
                            try:
                                page_stamped_callback(filename, pn + 1, total_pages, sx, sy)
                            except Exception as _pse:
                                log.warning(f"page_stamped_callback error: {_pse}")
                        continue

                    if stamp.placement.mode == "auto_detect":
                        # Validate name_variants before searching
                        if not stamp.placement.auto_detect.name_variants:
                            log.warning(
                                f"Auto-detect mode enabled for stamp '{stamp.name}' "
                                f"but no name_variants configured — falling back to fixed position"
                            )
                            _log(f"  {tr('signer_fixed_position', page=pn+1)}")
                            _log(f"  {tr('batch_report_auto_detect_fallback_notice', file=filename, page=pn+1)}")
                            _, sx, sy, _adf = _calculate_position(
                                stamp, page, pdf_path, pos_w, pos_h,
                                page_num_1based=pn + 1,
                            )
                            result.auto_detect_fallback = True
                            resolver.page_num = pn + 1
                            _stamp_placements.append((stamp, renderer, pn, sx, sy, stamp_w, stamp_h, pos_w, pos_h))
                            continue

                        # Reuse global best result if we already computed it
                        # above (auto_detect + all/text_pages); otherwise
                        # search this specific page.
                        placement_locs = []
                        if stamp.placement.page == "text_pages":
                            try:
                                placement_locs, all_locs = find_template_text_placement_locations_on_page(
                                    page,
                                    pn,
                                    stamp.placement.auto_detect.name_variants,
                                    total_pages,
                                    getattr(stamp.placement, "text_match_mode", "any_full"),
                                    getattr(stamp.placement, "text_occurrence_mode", "best"),
                                )
                                best_loc = placement_locs[0] if placement_locs else None
                                multiple = len(placement_locs) > 1 or len(all_locs) >= 2
                            except Exception as _e:
                                log.error(f"template text lookup failed on page {pn+1}: {_e}")
                                best_loc, all_locs, multiple = None, [], False
                        elif _global_best_loc is not None and pn == _global_best_loc.page_num:
                            best_loc = _global_best_loc
                            placement_locs = [_global_best_loc]
                            all_locs = [_global_best_loc]
                            multiple = False
                        else:
                            try:
                                best_loc, all_locs, multiple = find_best_name_location_on_page(
                                    pdf_path,
                                    pn,
                                    stamp.placement.auto_detect.name_variants,
                                    total_pages=total_pages,
                                )
                                placement_locs = [best_loc] if best_loc is not None else []
                            except Exception as _e:
                                log.error(f"find_best_name_location_on_page failed on page {pn+1}: {_e}")
                                best_loc, all_locs, multiple = None, [], False

                        if best_loc is None:
                            # If signing multiple pages (All Pages), silently skip
                            # pages where name isn't found — only prompt if name is
                            # not found on ANY page (checked after the loop).
                            if len(target_pages) > 1:
                                log.info(f"Name not found on page {pn+1} — auto-skipping (multi-page mode)")
                                _log(f"  {tr('signer_page_skipped', page=pn+1)}")
                                _skipped_pages.append(pn + 1)
                                continue

                            # ── Name not found (single page) — ask caller what to do ──
                            decision = NameNotFoundDecision(action=NameNotFoundAction.SKIP_PAGE)
                            if name_not_found_callback is not None:
                                decision = name_not_found_callback(
                                    filename,
                                    stamp.name,
                                    pn + 1,
                                    total_pages,
                                    stamp.placement.auto_detect.name_variants,
                                )
                            action = decision.action

                            if action == NameNotFoundAction.CANCEL_ALL:
                                _log(f"  {tr('signer_cancel_name_not_found', page=pn+1)}")
                                result.error = tr("signer_cancel_error", page=pn+1)
                                result.cancelled = True
                                doc.close()
                                return result

                            elif action == NameNotFoundAction.SKIP_FILE:
                                _log(f"  {tr('signer_file_skipped', page=pn+1)}")
                                result.name_skipped = True
                                result.skip_reason = tr("skip_reason_name_not_found")
                                doc.close()
                                return result

                            elif action == NameNotFoundAction.SKIP_PAGE:
                                _log(f"  {tr('signer_page_skipped', page=pn+1)}")
                                result.skip_reason = tr("skip_reason_name_not_found")
                                _skipped_pages.append(pn + 1)
                                continue

                            elif action == NameNotFoundAction.PLACE_DEFAULT:
                                _log(f"  {tr('signer_fixed_position', page=pn+1)}")
                                _log(f"  {tr('batch_report_auto_detect_fallback_notice', file=filename, page=pn+1)}")
                                _, sx, sy, _adf = _calculate_position(
                                    stamp, page, pdf_path, pos_w, pos_h,
                                    page_num_1based=pn + 1,
                                )
                                result.auto_detect_fallback = True
                                resolver.page_num = pn + 1
                                _stamp_placements.append((stamp, renderer, pn, sx, sy, stamp_w, stamp_h, pos_w, pos_h))
                                continue

                            elif action == NameNotFoundAction.PLACE_CUSTOM:
                                _log(f"  {tr('signer_custom_position', page=pn+1)}")
                                sx = decision.custom_x if decision.custom_x is not None else 0.0
                                sy = decision.custom_y if decision.custom_y is not None else 0.0
                                # The user may have resized the stamp meanwhile.
                                stamp_w, stamp_h, pos_w, pos_h = _stamp_sizes(stamp, renderer)
                                resolver.page_num = pn + 1
                                _stamp_placements.append((stamp, renderer, pn, sx, sy, stamp_w, stamp_h, pos_w, pos_h))
                                continue

                        if len(placement_locs) > 1:
                            _side = stamp.placement.auto_detect.side
                            _ox = stamp.placement.auto_detect.offset_x
                            _oy = stamp.placement.auto_detect.offset_y
                            _log(f"  {len(placement_locs)} valid text occurrences on page {pn+1}")
                            for loc in placement_locs:
                                log.info(
                                    f"Name found on page {pn+1}: '{loc.variant_found}' at "
                                    f"({loc.x0:.1f}, {loc.y0:.1f}) — applying occurrence"
                                )
                                _, sx, sy = calculate_stamp_position(
                                    loc,
                                    side=_side,
                                    offset_x=_ox,
                                    offset_y=_oy,
                                    stamp_width=pos_w,
                                    stamp_height=pos_h,
                                    page_width=page.rect.width,
                                    page_height=page.rect.height,
                                )
                                result.name_found = loc.variant_found
                                resolver.page_num = loc.page_num + 1
                                _stamp_placements.append((stamp, renderer, pn, sx, sy, stamp_w, stamp_h, pos_w, pos_h))
                                if page_stamped_callback is not None:
                                    try:
                                        page_stamped_callback(filename, pn + 1, total_pages, sx, sy)
                                    except Exception as _pse:
                                        log.warning(f"page_stamped_callback error: {_pse}")
                            continue

                        # Name found — calculate stamp position from best location
                        loc = best_loc
                        log.info(
                            f"Name found on page {pn+1}: '{loc.variant_found}' at "
                            f"({loc.x0:.1f}, {loc.y0:.1f}) — {len(all_locs)} total, multiple={multiple}"
                        )
                        _side = stamp.placement.auto_detect.side
                        _ox = stamp.placement.auto_detect.offset_x
                        _oy = stamp.placement.auto_detect.offset_y
                        log.info(
                            f"[SIGNER] calculate_stamp_position: side={_side}, "
                            f"offset_x={_ox}, offset_y={_oy}, "
                            f"stamp_size=({stamp_w:.1f}x{stamp_h:.1f})"
                        )
                        _, sx, sy = calculate_stamp_position(
                            loc,
                            side=_side,
                            offset_x=_ox,
                            offset_y=_oy,
                            stamp_width=pos_w,
                            stamp_height=pos_h,
                            page_width=page.rect.width,
                            page_height=page.rect.height,
                        )

                        # ── Always confirm placement when callback is provided ──
                        if name_found_confirm_callback is not None:
                            log.info(
                                f"Name found ({len(all_locs)} instance(s)) on page {pn+1} — "
                                f"requesting user confirmation at ({sx:.1f}, {sy:.1f})"
                            )
                            confirm_decision = name_found_confirm_callback(
                                filename,
                                stamp.name,
                                pn + 1,
                                total_pages,
                                sx, sy,
                                loc.variant_found,
                                len(all_locs),
                            )
                            c_action = confirm_decision.action

                            if c_action == NameNotFoundAction.CANCEL_ALL:
                                _log(f"  {tr('signer_cancel_name_not_found', page=pn+1)}")
                                result.error = tr("signer_cancel_error", page=pn+1)
                                result.cancelled = True
                                doc.close()
                                return result

                            elif c_action == NameNotFoundAction.SKIP_FILE:
                                _log(f"  {tr('signer_file_skipped', page=pn+1)}")
                                result.name_skipped = True
                                result.skip_reason = tr("skip_reason_name_not_found")
                                doc.close()
                                return result

                            elif c_action == NameNotFoundAction.SKIP_PAGE:
                                _log(f"  {tr('signer_page_skipped', page=pn+1)}")
                                result.name_skipped = True
                                result.skip_reason = tr("skip_reason_name_not_found")
                                continue

                            elif c_action == NameNotFoundAction.PLACE_CUSTOM:
                                # User moved the stamp — use their coordinates
                                sx = confirm_decision.custom_x if confirm_decision.custom_x is not None else sx
                                sy = confirm_decision.custom_y if confirm_decision.custom_y is not None else sy
                                stamp_w, stamp_h, pos_w, pos_h = _stamp_sizes(stamp, renderer)

                            elif c_action == NameNotFoundAction.PLACE_DEFAULT:
                                # Use the pre-calculated position (user confirmed)
                                pass

                        result.name_found = loc.variant_found
                        resolver.page_num = loc.page_num + 1
                    else:
                        _, sx, sy, _adf = _calculate_position(
                            stamp, page, pdf_path, pos_w, pos_h,
                            page_num_1based=pn + 1,
                        )
                        if _adf:
                            result.auto_detect_fallback = True
                            _log(f"  {tr('batch_report_auto_detect_fallback_notice', file=filename, page=pn+1)}")
                        resolver.page_num = pn + 1

                    _stamp_placements.append((stamp, renderer, pn, sx, sy, stamp_w, stamp_h, pos_w, pos_h))

                    # Notify GUI about the page that was just stamped
                    if page_stamped_callback is not None:
                        try:
                            page_stamped_callback(filename, pn + 1, total_pages, sx, sy)
                        except Exception as _pse:
                            log.warning(f"page_stamped_callback error: {_pse}")

                # If name not found on ALL target pages, handle accordingly.
                # Multi-page: individual pages were silently skipped — ask once for the whole file.
                # Single-page: user already chose SKIP_PAGE in the loop — just mark as skipped.
                if len(_skipped_pages) > 0 and len(_skipped_pages) == len(target_pages):
                    if len(target_pages) > 1:
                        log.warning(f"Name not found on any of {len(target_pages)} pages")
                        if name_not_found_callback is not None:
                            decision = name_not_found_callback(
                                filename, stamp.name, 1, total_pages,
                                stamp.placement.auto_detect.name_variants,
                            )
                            action = decision.action
                            if action == NameNotFoundAction.CANCEL_ALL:
                                result.error = tr("signer_cancel_error", page=1)
                                result.cancelled = True
                                doc.close()
                                return result
                            elif action == NameNotFoundAction.SKIP_FILE:
                                result.name_skipped = True
                                result.skip_reason = tr("skip_reason_name_not_found")
                                doc.close()
                                return result
                            elif action in (NameNotFoundAction.PLACE_DEFAULT, NameNotFoundAction.PLACE_CUSTOM):
                                page = doc[0]
                                if action == NameNotFoundAction.PLACE_CUSTOM:
                                    sx = decision.custom_x or 0.0
                                    sy = decision.custom_y or 0.0
                                    stamp_w, stamp_h, pos_w, pos_h = _stamp_sizes(stamp, renderer)
                                else:
                                    _, sx, sy, _ = _calculate_position(
                                        stamp, page, pdf_path, pos_w, pos_h, page_num_1based=1,
                                    )
                                resolver.page_num = 1
                                _stamp_placements.append((stamp, renderer, 0, sx, sy, stamp_w, stamp_h, pos_w, pos_h))
                            else:
                                result.name_skipped = True
                                result.skip_reason = tr("skip_reason_name_not_found")
                        else:
                            result.name_skipped = True
                            result.skip_reason = tr("skip_reason_name_not_found")
                    else:
                        # Single-page SKIP_PAGE — user already decided in the loop
                        result.name_skipped = True
                        result.skip_reason = result.skip_reason or tr("skip_reason_name_not_found")

                # Only count as applied if at least one placement was added for this stamp
                _placements_for_stamp = sum(1 for p in _stamp_placements if p[0] is stamp)
                if _placements_for_stamp > 0:
                    stamps_applied += 1
                    _log(f"  {tr('signer_stamp_applied', name=stamp.name)}")
                elif result.name_skipped:
                    _log(f"  Stamp '{stamp.name}' skipped (name not found)")

            doc.close()

            # Nothing left to stamp: the file is skipped, never saved as signed.
            if result.name_skipped:
                if not _stamp_placements:
                    return result
                # Some pages were skipped but the file does get signed.
                result.name_skipped = False

            # ── Prepare stamp appearances (render to PNG, NOT on page) ──
            # Each stamp placement becomes a signature field appearance.
            # The original PDF bytes are NEVER modified.
            #
            # Stamp positions (_sp_x, _sp_y) are in PyMuPDF page.rect visual
            # space (top-left origin, after /Rotate). Convert that visual rect
            # to pyHanko's lower-left widget box. On rotated pages, pre-rotate
            # the PNG appearance so the viewer's normal page/widget rotation
            # leaves the stamp upright.
            _stamp_appearances = []
            if _stamp_placements:
                _heights_doc = fitz.open(pdf_path)
                for _sp_stamp, _sp_renderer, _sp_pn, _sp_x, _sp_y, _sp_w, _sp_h, _sp_pw, _sp_ph in _stamp_placements:
                    # One resolver serves all pages of a stamp, so the page
                    # number has to be set right before each render.
                    _sp_renderer.resolver.page_num = _sp_pn + 1
                    png_bytes, _visual_w, _visual_h = self._render_stamp_to_image(
                        _sp_stamp, _sp_renderer, _sp_w, _sp_h
                    )
                    _hpage = _heights_doc[_sp_pn]
                    # Keep a rotated or enlarged stamp entirely on the page.
                    _sp_x = min(max(0.0, _sp_x), max(0.0, _hpage.rect.width - _visual_w))
                    _sp_y = min(max(0.0, _sp_y), max(0.0, _hpage.rect.height - _visual_h))
                    _llx, _lly, _urx, _ury = _signature_field_box_for_visual_rect(
                        _hpage, _sp_x, _sp_y, _visual_w, _visual_h
                    )
                    png_bytes, _field_img_w, _field_img_h = _rotate_png_for_page_rotation(
                        png_bytes, _visual_w, _visual_h,
                        int(getattr(_hpage, "rotation", 0) or 0),
                    )
                    _pdf_x = _llx
                    _pdf_y = _lly
                    _pdf_w = _urx - _llx
                    _pdf_h = _ury - _lly
                    _stamp_appearances.append({
                        'stamp': _sp_stamp,
                        'stamp_name': getattr(_sp_stamp, 'name', ''),
                        'sign_digitally': bool(getattr(_sp_stamp, 'sign_digitally', True)),
                        'png_bytes': png_bytes,
                        'page': _sp_pn,
                        'x': _pdf_x,
                        'y': _pdf_y,
                        'w': _pdf_w,
                        'h': _pdf_h,
                    })
                _heights_doc.close()

            result.stamps_applied = stamps_applied
            # Input for signing is the ORIGINAL file (no fitz modifications)
            tmp_path = pdf_path

            # Named-field signing (XFA/ForexeBug forms): fill the field
            # when it is empty, or create it under that exact name when it
            # only exists in the XFA template (Adobe binds the signature to
            # the XFA field by name). Fall back to the standard signature
            # only when the field is already signed.
            _existing_field = (
                getattr(doc_config.signing, 'existing_field_name', '') or ''
            ).strip()
            if _existing_field:
                _field_filled = False
                _field_state_known = True
                try:
                    _field_filled = any(
                        f.name == _existing_field and f.is_filled
                        for f in list_signature_fields(pdf_path)
                    )
                except Exception as _enum_err:
                    # Could not enumerate signature fields. Do NOT assume the
                    # field is empty: signing into an already-signed XFA field
                    # corrupts a ForexeBug form. Treat the state as unknown and
                    # fall back to the safe path (invisible container for XFA,
                    # standard signature otherwise) instead of forcing a fill.
                    log.warning(
                        "Could not enumerate signature fields for %s: %s",
                        pdf_path, _enum_err,
                    )
                    _field_state_known = False
                if not _field_state_known or _field_filled:
                    _log(tr("signer_existing_field_missing",
                            field=_existing_field))
                    _existing_field = ""
                else:
                    _log(tr("signer_existing_field_target",
                            field=_existing_field))

            _signing_for_file = doc_config.signing
            if _xfa_container_only:
                _signing_for_file = replace(
                    _signing_for_file,
                    invisible_signature=True,
                    existing_field_name=_existing_field,
                )
            elif _existing_field != (
                getattr(doc_config.signing, 'existing_field_name', '') or ''
            ).strip():
                _signing_for_file = replace(
                    _signing_for_file, existing_field_name=_existing_field,
                )

            # ── Decide cryptographic signing method ──
            mode = doc_config.signing.mode  # auto, pkcs11, p12, visual_only

            # Determine available signer
            signer_obj = None
            signer_label = ""
            signer_source = ""

            # Count how many stamps want digital signing
            digital_stamps = [
                entry for entry in active_stamps
                if entry.stamp_config.sign_digitally
            ]
            if _xfa_container_only and not digital_stamps:
                digital_stamps = active_stamps[:1]
            wants_digital = len(digital_stamps) > 0 or _xfa_container_only

            if wants_digital and mode != "visual_only":
                # Determine which signer to use
                if mode == "pkcs11" or (mode == "auto" and self.pkcs11.is_connected):
                    if self.pkcs11.is_connected:
                        signer_obj = self.pkcs11.signer
                        signer_label = "token PKCS#11"
                        signer_source = "pkcs11"
                    elif mode == "pkcs11":
                        raise RuntimeError("Token mode is selected, but the token is not connected.")

                if signer_obj is None and mode in ("p12", "auto"):
                    p12 = doc_config.signing.p12_path or self.p12_path
                    if p12 and os.path.isfile(p12):
                        try:
                            signer_obj = self._load_p12_signer(p12)
                            signer_label = f"P12 certificate ({Path(p12).name})"
                            signer_source = "p12"
                        except Exception as p12_err:
                            err_msg = str(p12_err).lower()
                            if any(kw in err_msg for kw in ("password", "mac verify", "decrypt", "invalid")):
                                raise RuntimeError(
                                    tr("signer_p12_bad_password",
                                       name=Path(p12).name, error=str(p12_err))
                                )
                            else:
                                raise RuntimeError(
                                    tr("signer_p12_load_error",
                                       name=Path(p12).name, error=str(p12_err))
                                )
                    elif mode == "p12":
                        raise RuntimeError(
                            tr("signer_p12_not_found", path=p12)
                        )

            if signer_obj is not None:
                result.signer_source = signer_source
                result.signer_label = signer_label
                _digital_appearances = [
                    appearance for appearance in _stamp_appearances
                    if appearance.get('sign_digitally', True)
                ]
                # Stamps flagged sign_digitally=False get no signature field,
                # so pyHanko never draws them. Burn them into a temp copy that
                # becomes the signing input, otherwise they would vanish
                # whenever a certificate happens to be available. They cannot
                # be drawn afterwards: any edit invalidates the signature.
                _visual_placements = [
                    placement for placement in _stamp_placements
                    if not bool(getattr(placement[0], 'sign_digitally', True))
                ]
                if _visual_placements:
                    if not _pdf_features.is_dynamic_xfa and has_filled_signature(pdf_path):
                        result.error = tr("signer_visual_would_break_signatures")
                        return result
                    if _xfa_container_only or _pdf_features.is_dynamic_xfa:
                        # Rewriting a dynamic XFA form with fitz destroys the
                        # XFA template, so the stamp is dropped on purpose here
                        # and the user is told about it.
                        _log(f"  {tr('signer_visual_stamp_xfa_skipped', count=len(_visual_placements))}")
                    else:
                        _prestamp_path = os.path.join(
                            output_dir,
                            f"_tmp_vis_{uuid.uuid4().hex}.pdf",
                        )
                        _sig_intermediates.append(_prestamp_path)
                        self._write_visually_stamped_pdf(
                            pdf_path, _visual_placements, _prestamp_path,
                        )
                        tmp_path = _prestamp_path
                        _log(f"  {tr('signer_visual_stamp_prerendered', count=len(_visual_placements))}")
                # A single template stamp can resolve to several signing blocks.
                # Each visible block needs its own signature field appearance.
                if len(_digital_appearances) > 1:
                    _count = len(_digital_appearances)
                    _log(f"  {tr('signer_multi_sign_start', count=_count, signer=signer_label)}")
                    current_input = tmp_path
                    for sig_idx, _appearance in enumerate(_digital_appearances):
                        is_last = (sig_idx == _count - 1)
                        sig_output = output_path if is_last else os.path.join(
                            output_dir,
                            f"_tmp_sig{sig_idx}_{uuid.uuid4().hex}.pdf",
                        )
                        if not is_last:
                            _sig_intermediates.append(sig_output)
                        sig_name, _fp = self._apply_digital_signature(
                            current_input, sig_output, _signing_for_file, signer_obj,
                            stamp_appearance=_appearance,
                        )
                        result.created_signature_fields.append(sig_name)
                        if _fp and result.cert_fingerprint is None:
                            result.cert_fingerprint = _fp
                        self._merge_last_signature_diagnostics(result)
                        _stamp_name = _appearance.get('stamp_name') or (
                            digital_stamps[0].stamp_config.name if digital_stamps else ""
                        )
                        _log(f"    {tr('signer_signature_n', idx=sig_idx + 1, total=_count, sig_name=sig_name, stamp_name=_stamp_name)}")
                        # Curăță fișierul intermediar anterior (nu pe tmp_path, doar pe sig intermediare)
                        if current_input != tmp_path and os.path.exists(current_input):
                            try:
                                os.remove(current_input)
                            except Exception:
                                pass
                        current_input = sig_output
                    result.sig_name = tr("signer_signatures_plural", count=_count)
                    _log(f"  {tr('signer_multi_sign_done', count=_count)}")
                else:
                    _first_appearance = _digital_appearances[0] if _digital_appearances else None
                    _log(f"  {tr('signer_single_sign_start', signer=signer_label)}")
                    sig_name, _fp = self._apply_digital_signature(
                        tmp_path, output_path, _signing_for_file, signer_obj,
                        stamp_appearance=_first_appearance,
                    )
                    result.created_signature_fields.append(sig_name)
                    result.sig_name = sig_name
                    result.cert_fingerprint = _fp
                    self._merge_last_signature_diagnostics(result)
                    _log(f"  {tr('signer_single_sign_done', name=sig_name)}")
            else:
                if _xfa_container_only or _pdf_features.is_dynamic_xfa:
                    result.error = tr("signer_xfa_requires_digital_signature")
                    return result
                # Drawing on the page rewrites the file and silently breaks the
                # signatures other people already put on it.
                if has_filled_signature(pdf_path):
                    result.error = tr("signer_visual_would_break_signatures")
                    return result
                result.signer_source = "visual_only"
                result.signer_label = "visual only"
                # Visual only: draw stamps directly on pages (no digital
                # signature, so no need to preserve the original bytes).
                _vis_out = os.path.join(
                    output_dir, f"_tmp_vis_{uuid.uuid4().hex}.pdf",
                )
                _sig_intermediates.append(_vis_out)
                self._write_visually_stamped_pdf(
                    pdf_path, _stamp_placements, _vis_out,
                )
                shutil.move(_vis_out, output_path)
                tmp_path = None
                if not wants_digital or mode == "visual_only":
                    _log(f"  {tr('signer_visual_only_applied')}")
                else:
                    _log(f"  {tr('signer_visual_no_cert')}")

            result.success = True
            result.output_path = output_path

        except Exception as e:
            result.error = str(e)
            log.exception(f"Error signing {filename}")
        finally:
            # Close any open PDF documents to prevent resource leaks
            for _open_doc in (doc, _heights_doc):
                if _open_doc is not None:
                    try:
                        if not _open_doc.is_closed:
                            _open_doc.close()
                    except Exception:
                        pass
            # Only clean up temp files, never the original pdf_path
            if tmp_path and tmp_path != pdf_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass
            # Clean up temporary converted PDF
            if _converted_pdf and os.path.exists(_converted_pdf):
                try:
                    os.remove(_converted_pdf)
                except Exception:
                    pass
            # Clean up multi-signature intermediates left behind when the
            # chain fails partway (success path already removes them)
            for _sig_tmp in _sig_intermediates:
                if _sig_tmp != output_path and os.path.exists(_sig_tmp):
                    try:
                        os.remove(_sig_tmp)
                    except Exception:
                        pass

        return result

    def _merge_last_signature_diagnostics(self, result: SigningResult) -> None:
        """Copy diagnostics recorded by TSAManager for the latest signature."""
        manager = self._tsa_manager
        if getattr(manager, "last_signing_timestamped", False):
            result.timestamped = True
        tsa_url = getattr(manager, "last_signing_tsa_url", "") or ""
        if tsa_url and not result.tsa_url_used:
            result.tsa_url_used = tsa_url
        if getattr(manager, "last_signing_ltv_enabled", False):
            result.ltv_applied = True
        subfilter = getattr(manager, "last_signing_subfilter", "") or ""
        if subfilter:
            result.subfilter = subfilter
        self_signed = getattr(manager, "last_signing_self_signed", None)
        if self_signed is not None:
            result.self_signed_cert = bool(self_signed)

    def _load_p12_signer(self, p12_path: str) -> Any:
        """Load a P12 signer using the consolidated passphrase.

        Always uses ``self._p12_passphrase`` (set via ``set_p12_passphrase``
        or the constructor) so that the passphrase is managed in one place.
        """
        return _load_p12_signer_fn(p12_path, self._p12_passphrase, self.assets_dir)

    def _apply_digital_signature(
        self, input_path: str, output_path: str,
        signing: 'SigningConfig', signer_obj: Any = None,
        stamp_appearance: Optional[Dict[str, Any]] = None,
    ) -> Tuple[str, Optional[str]]:
        """Apply cryptographic digital signature with pyHanko.

        signer_obj can be a PKCS#11 signer or a SimpleSigner (P12).
        If None, falls back to self.pkcs11.signer.
        Uses TSA fallback: tries multiple TSA URLs, then signs without timestamp.

        stamp_appearance: optional dict with keys:
            png_bytes, page, x, y, w, h
            If provided, the visual stamp is embedded as the signature
            field appearance (AP /N) instead of drawn on the page.

        Returns
        -------
        tuple[str, str | None]
            (sig_field_name, cert_fingerprint).  cert_fingerprint is the
            SHA-256 hex digest of the signing certificate (colon-separated),
            or None if it could not be extracted.
        """
        if signer_obj is None:
            if not self.pkcs11.is_connected:
                raise RuntimeError(
                    "No certificate is available for digital signing."
                )
            signer_obj = self.pkcs11.signer

        # Compute and log the certificate fingerprint before signing
        fingerprint = get_cert_fingerprint(signer_obj)
        if fingerprint:
            log.info(f"Signing certificate SHA-256 fingerprint: {fingerprint}")
        else:
            log.warning("Could not extract certificate fingerprint from signer")

        sig_name = self._sign_with_tsa_fallback(
            input_path, output_path, signing, signer_obj,
            stamp_appearance=stamp_appearance,
        )
        return sig_name, fingerprint

    @staticmethod
    def _extract_signer_name(stamp: StampConfig, extra_vars: Optional[Dict[str, str]] = None) -> str:
        """Extract signer name from text lines or profile extra_vars.

        Resolves variable tags from extra_vars (profile data).
        """
        raw = ""
        if len(stamp.text_lines) >= 2:
            raw = stamp.text_lines[1].content
        # Build full name from first_name / last_name
        if extra_vars:
            ln = extra_vars.get("last_name", "")
            fn = extra_vars.get("first_name", "")
            full = " ".join(p for p in [ln, fn] if p)
            if full:
                return full
        # If it's a variable tag, resolve from extra_vars
        if raw.startswith("{") and raw.endswith("}") and extra_vars:
            key = raw.strip("{}")
            return extra_vars.get(key, raw)
        return raw


# ── Batch processing ─────────────────────────────────────────────────────────

class BatchSigner:
    """Process multiple PDFs with progress tracking."""

    def __init__(self, engine: SigningEngine) -> None:
        self.engine = engine

    def sign_batch(
        self,
        pdf_paths: List[str],
        output_dir: str,
        doc_config: DocumentConfig,
        progress_callback: Optional[Callable[[int, int, str, SigningResult], None]] = None,
        name_not_found_callback: Optional[NameNotFoundCallback] = None,
        name_found_confirm_callback: Optional[NameFoundConfirmCallback] = None,
    ) -> BatchSigningReport:
        """
        Sign multiple PDFs and return a BatchSigningReport.

        The report contains the full list of SigningResult objects in
        report.results for backward compatibility, plus aggregated counts
        and timing information.

        Callback: progress_callback(current_index, total, filename, result)
        """
        report = BatchSigningReport()
        report.total_files = len(pdf_paths)
        report.start_time = datetime.now()

        total = len(pdf_paths)
        os.makedirs(output_dir, exist_ok=True)

        for i, pdf_path in enumerate(pdf_paths):
            filename = os.path.basename(pdf_path)
            output_path = os.path.join(output_dir, filename)
            # Avoid overwriting the original when output dir == source dir
            if os.path.normpath(output_path) == os.path.normpath(pdf_path):
                stem, ext = os.path.splitext(filename)
                output_path = os.path.join(output_dir, f"{stem}_signed{ext}")

            def _progress(msg):
                log.info(msg)

            result = self.engine.sign_pdf(
                pdf_path, output_path, doc_config, _progress,
                name_not_found_callback=name_not_found_callback,
                name_found_confirm_callback=name_found_confirm_callback,
            )

            # Check if batch was cancelled
            if result.error and result.cancelled:
                report.results.append(result)
                report.failed += 1
                break

            report.results.append(result)

            # Update counters
            if result.success:
                report.successful += 1
            elif result.name_skipped:
                report.skipped += 1
            else:
                report.failed += 1

            if result.auto_detect_fallback:
                report.auto_detect_failures += 1

            if progress_callback:
                progress_callback(i + 1, total, filename, result)

        report.end_time = datetime.now()
        log.info(report.summary_text())
        return report

    def dry_run_batch(
        self,
        pdf_paths: List[str],
        doc_config: DocumentConfig,
        progress_callback: Optional[Callable[[int, int, str, SigningResult], None]] = None,
    ) -> BatchSigningReport:
        """Validate a batch without writing output files or signing."""
        report = BatchSigningReport()
        report.total_files = len(pdf_paths)
        report.start_time = datetime.now()

        total = len(pdf_paths)
        for i, pdf_path in enumerate(pdf_paths):
            filename = os.path.basename(pdf_path)
            result = SigningResult(filename)
            plan = resolve_document_plan(
                pdf_path,
                doc_config,
                assets_dir=getattr(self.engine, "assets_dir", ""),
            )

            if plan.error:
                result.error = plan.error
                report.failed += 1
            elif plan.skipped:
                result.name_skipped = True
                result.skip_reason = plan.skip_reason or tr("skip_reason_name_not_found")
                report.skipped += 1
            else:
                result.success = True
                result.stamps_applied = len(plan.placements)
                pages = sorted({p.page_1based for p in plan.placements})
                result.verify_details = tr(
                    "dry_run_plan_details",
                    count=len(plan.placements),
                    pages=", ".join(str(p) for p in pages) or "-",
                )
                report.successful += 1

            if plan.auto_detect_fallback:
                result.auto_detect_fallback = True
                report.auto_detect_failures += 1

            report.results.append(result)
            if progress_callback:
                progress_callback(i + 1, total, filename, result)

        report.end_time = datetime.now()
        log.info("Dry-run: %s", report.summary_text())
        return report
