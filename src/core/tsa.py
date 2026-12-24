"""
SignPDF -- TSA (Time Stamp Authority) Manager

Handles TSA URL management and timestamper creation with automatic
fallback across multiple TSA endpoints.
"""
from __future__ import annotations

import logging
from typing import Optional, List

log = logging.getLogger(__name__)


# ── Default TSA URLs in fallback order ───────────────────────────────────────

DEFAULT_TSA_URLS = [
    "http://timestamp.digicert.com",
    "http://timestamp.sectigo.com",
    "http://tsa.startssl.com/rfc3161",
    "http://time.certum.pl",
    "http://timestamp.globalsign.com/tsa/r6advanced1",
]


def _compact_signature_appearance_image(image):
    """Convert an RGBA stamp to indexed colour while preserving transparency."""
    from PIL import Image

    rgba = image.convert("RGBA")
    alpha = rgba.getchannel("A")
    palette_image = rgba.convert("RGB").quantize(
        colors=256,
        method=Image.Quantize.MEDIANCUT,
        dither=Image.Dither.NONE,
    )
    compact = palette_image.convert("PA")
    compact.putalpha(alpha)
    return compact


class TSAManager:
    """Manages TSA (Time Stamp Authority) URL selection and fallback.

    Tracks which TSA URL last succeeded and prioritises it for
    subsequent signing operations, falling back to the full list
    when the preferred URL becomes unavailable.
    """

    def __init__(
        self,
        tsa_url: str = "http://timestamp.digicert.com",
        tsa_urls: Optional[List[str]] = None,
    ):
        self.tsa_url = tsa_url
        self.tsa_urls = list(tsa_urls or DEFAULT_TSA_URLS)
        # Ensure primary URL is first in the list
        if self.tsa_url:
            if self.tsa_url in self.tsa_urls:
                self.tsa_urls.remove(self.tsa_url)
            self.tsa_urls.insert(0, self.tsa_url)
        self._last_working_tsa: Optional[str] = None
        self._timestamper = None
        self.last_signing_tsa_url: Optional[str] = None
        self.last_signing_timestamped: bool = False
        self.last_signing_ltv_enabled: bool = False
        self.last_signing_subfilter: str = ""
        self.last_signing_self_signed: Optional[bool] = None

    @property
    def last_working_tsa(self) -> Optional[str]:
        return self._last_working_tsa

    @last_working_tsa.setter
    def last_working_tsa(self, value: Optional[str]):
        self._last_working_tsa = value

    def _build_ordered_urls(self) -> List[str]:
        """Return TSA URLs with the last working one moved to front."""
        urls = list(self.tsa_urls)
        if self._last_working_tsa and self._last_working_tsa in urls:
            urls.remove(self._last_working_tsa)
            urls.insert(0, self._last_working_tsa)
        return urls

    def get_timestamper(self):
        """Get a timestamper, trying multiple TSA URLs with fallback.

        Returns a ``pyhanko.sign.timestamps.HTTPTimeStamper`` on success,
        or ``None`` if every URL fails to initialise.
        """
        from pyhanko.sign import timestamps

        urls_to_try = self._build_ordered_urls()
        last_error = None

        for url in urls_to_try:
            try:
                ts = timestamps.HTTPTimeStamper(url=url, timeout=15)
                log.info(f"TSA timestamper created: {url}")
                self._last_working_tsa = url
                self._timestamper = ts
                return ts
            except Exception as e:
                last_error = e
                log.warning(f"TSA {url} failed to initialize: {e}")
                continue

        log.warning(
            f"All TSA URLs failed, signing without timestamp. "
            f"Last error: {last_error}"
        )
        return None

    def sign_with_tsa_fallback(
        self,
        input_path: str,
        output_path: str,
        signing,
        signer_obj,
        is_self_signed_fn,
        build_validation_ctx_fn,
        stamp_appearance=None,
    ) -> str:
        """Sign a PDF with TSA timestamp, trying multiple TSA URLs on failure.

        Falls back to no timestamp if all TSAs fail.

        Signature format:
          - CA-issued certs (token / qualified):
              PAdES (ETSI.CAdES.detached) -- EU standard, compatible
              with qualified signature verification.
          - Self-signed certs:
              Classic PKCS#7 (adbe.pkcs7.detached) -- simpler, no LTV.

        Self-signed certificates:
          - LTV (embed_validation_info / use_pades_lta) is disabled
          - No validation_context is passed (avoids path-building errors)
          - TSA timestamping still works (independent of cert chain)

        Parameters
        ----------
        input_path : str
            Path to the PDF to sign.
        output_path : str
            Path for the signed output PDF.
        signing : SigningConfig
            Signing configuration (reason, location, enable_ltv, etc.).
        signer_obj :
            pyHanko signer (PKCS#11 or SimpleSigner).
        is_self_signed_fn : callable
            Function(signer_obj) -> bool, checks if cert is self-signed.
        build_validation_ctx_fn : callable
            Function(signer_obj) -> ValidationContext or None.
        stamp_appearance : dict, optional
            Visual stamp appearance dict with keys:
            png_bytes, page, x, y, w, h.

        Returns
        -------
        str
            The signature field name used.
        """
        import os
        from pyhanko.sign import signers, timestamps
        from pyhanko.sign.timestamps import TimestampRequestError
        from pyhanko.sign.fields import (
            SigSeedSubFilter,
            SigFieldSpec,
            VisibleSigSettings,
        )
        from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
        from pyhanko.pdf_utils.reader import PdfFileReader

        self.last_signing_tsa_url = None
        self.last_signing_timestamped = False
        self.last_signing_ltv_enabled = False
        self.last_signing_subfilter = ""
        self.last_signing_self_signed = None

        # -- Build stamp_style and new_field_spec from stamp_appearance --
        _stamp_style = None
        _new_field_spec = None
        if stamp_appearance:
            try:
                import io
                from PIL import Image
                from pyhanko.stamp import TextStampStyle
                from pyhanko.pdf_utils.images import PdfImage
                from pyhanko.pdf_utils import layout

                img = _compact_signature_appearance_image(
                    Image.open(io.BytesIO(stamp_appearance['png_bytes']))
                )
                pdf_img = PdfImage(img)
                _stamp_style = TextStampStyle(
                    stamp_text='',
                    background=pdf_img,
                    background_opacity=1.0,
                    border_width=0,
                    background_layout=layout.SimpleBoxLayoutRule(
                        x_align=layout.AxisAlignment.ALIGN_MID,
                        y_align=layout.AxisAlignment.ALIGN_MID,
                        margins=layout.Margins.uniform(0),
                        inner_content_scaling=layout.InnerScaling.STRETCH_TO_FIT,
                    ),
                )
                _sa = stamp_appearance
                _new_field_spec = SigFieldSpec(
                    sig_field_name='__placeholder__',
                    on_page=_sa['page'],
                    box=(
                        _sa['x'], _sa['y'],
                        _sa['x'] + _sa['w'], _sa['y'] + _sa['h'],
                    ),
                    visible_sig_settings=VisibleSigSettings(
                        rotate_with_page=True,
                    ),
                )
            except Exception as _ap_err:
                # Signing anyway would give an invisible signature that the
                # program reports as a visible one.
                raise RuntimeError(
                    f"The stamp could not be drawn: {_ap_err}") from _ap_err

        self_signed = is_self_signed_fn(signer_obj)
        self.last_signing_self_signed = bool(self_signed)
        if self_signed:
            log.info(
                "Self-signed P12 certificate -- LTV disabled, "
                "no validation context"
            )

        enable_ltv = getattr(signing, 'enable_ltv', False)
        # Force-disable LTV for self-signed certs (no CRL/OCSP available)
        if self_signed:
            enable_ltv = False

        if enable_ltv:
            log.info("LTV enabled -- will embed CRL/OCSP validation info")
        self.last_signing_ltv_enabled = bool(enable_ltv)

        # Use PAdES for CA-issued certs and qualified workflows.
        use_pades = not self_signed
        subfilter = (
            SigSeedSubFilter.PADES if use_pades
            else SigSeedSubFilter.ADOBE_PKCS7_DETACHED
        )
        log.info(f"SubFilter: {subfilter.value} (PAdES={use_pades})")
        self.last_signing_subfilter = subfilter.value

        # Build validation context only for CA-issued certs with LTV
        validation_ctx = None
        if enable_ltv:
            validation_ctx = build_validation_ctx_fn(signer_obj)
            if validation_ctx is None:
                # LTV was requested but no usable validation context could be
                # built (pyhanko_certvalidator missing, or the CA chain could
                # not be assembled). Embedding LTV info without a context makes
                # pyHanko fall back to its default trust store, which typically
                # cannot build a path for national QTSPs and FAILS the whole
                # signature. Downgrade to a plain signature instead of failing.
                log.warning(
                    "LTV requested but no validation context available; "
                    "signing without embedded validation info."
                )
                enable_ltv = False
                self.last_signing_ltv_enabled = False

        # Build ordered list of TSA URLs to try
        urls_to_try = self._build_ordered_urls()
        tsa_errors = []

        for url in urls_to_try:
            try:
                sig_name = self._attempt_sign(
                    input_path, output_path, url, signer_obj,
                    subfilter, signing, enable_ltv, validation_ctx,
                    _stamp_style, _new_field_spec,
                )
                self._last_working_tsa = url
                self.last_signing_tsa_url = url
                self.last_signing_timestamped = True
                log.info(f"Signed with TSA timestamp from {url}")
                # NOTE: never delete input_path here — the caller owns the
                # lifecycle of that file (it may be the user's original PDF
                # when saving to a different output folder). The signer has
                # its own cleanup that distinguishes source from temp files.
                return sig_name

            except Exception as e:
                tsa_errors.append((url, str(e) or type(e).__name__))
                log.warning(f"TSA {url} failed during signing: {e}")
                if enable_ltv and not isinstance(e, TimestampRequestError):
                    # The revocation data is what failed, not this server.
                    # Without this, a CRL/OCSP outage used to cost the
                    # signature its timestamp as well.
                    log.warning("Retrying with a timestamp but without LTV data")
                    enable_ltv = False
                    validation_ctx = None
                    self.last_signing_ltv_enabled = False
                    urls_to_try.append(url)
                continue

        # All TSAs failed -- sign without timestamp
        if getattr(signing, "require_tsa", False):
            from .i18n import tr
            details = "; ".join(f"{url}: {err}" for url, err in tsa_errors[:3])
            if len(tsa_errors) > 3:
                details += f"; +{len(tsa_errors) - 3} more"
            raise RuntimeError(
                tr(
                    "signer_tsa_required_failed",
                    count=len(urls_to_try),
                    details=details or "no TSA URLs configured",
                )
            )

        log.warning(
            f"All {len(urls_to_try)} TSA URLs failed, "
            f"signing without timestamp"
        )
        for url, err in tsa_errors:
            log.debug(f"  TSA {url}: {err}")

        try:
            sig_name = self._attempt_sign(
                input_path, output_path, None, signer_obj,
                subfilter, signing, False, None,
                _stamp_style, _new_field_spec,
            )
            self.last_signing_tsa_url = None
            self.last_signing_timestamped = False
            self.last_signing_ltv_enabled = False
            # See note above: do not delete input_path; the caller owns it.
            log.info("Signed without timestamp (all TSAs unavailable)")
            return sig_name

        except Exception as e:
            log.error(f"Signing without timestamp also failed: {e}")
            raise

    @staticmethod
    def _attempt_sign(
        input_path: str,
        output_path: str,
        tsa_url: Optional[str],
        signer_obj,
        subfilter,
        signing,
        enable_ltv: bool,
        validation_ctx,
        stamp_style,
        new_field_spec,
    ) -> str:
        """Perform a single signing attempt (with or without TSA).

        Returns the signature field name on success; raises on failure.
        """
        import os
        from pyhanko.sign import signers, timestamps
        from pyhanko.sign.fields import SigFieldSpec
        from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
        from pyhanko.pdf_utils.reader import PdfFileReader

        # Import the helper that lives in signer.py (circular-safe because
        # it is a module-level function, not a class)
        from .signer import _get_unique_sig_name

        def _shape_sig_field_like_acrobat(writer, qualified_name):
            """Make a freshly created sig field look Acrobat-made.

            Acrobat-materialized XFA signature widgets carry an /AP entry
            (even with a zero rect) and no /F annotation flags. pyHanko
            does the opposite; the mismatch trips Adobe's XFA bridge.
            """
            from pyhanko.pdf_utils import generic

            try:
                node_ref = None
                kids = writer.root['/AcroForm']['/Fields']
                parts = qualified_name.split('.')
                for depth, part in enumerate(parts):
                    found = None
                    for ref in kids:
                        obj = ref.get_object()
                        if str(obj.get('/T')) == part:
                            found = ref
                            break
                    if found is None:
                        return
                    node_ref = found
                    if depth < len(parts) - 1:
                        kids = found.get_object()['/Kids']
                leaf = node_ref.get_object()

                if '/F' in leaf:
                    del leaf['/F']
                if '/AP' not in leaf:
                    ap_stream = generic.StreamObject(
                        dict_data={
                            generic.pdf_name('/Type'):
                                generic.pdf_name('/XObject'),
                            generic.pdf_name('/Subtype'):
                                generic.pdf_name('/Form'),
                            generic.pdf_name('/BBox'): generic.ArrayObject(
                                [generic.NumberObject(0)] * 4
                            ),
                        },
                        stream_data=b'',
                    )
                    ap_ref = writer.add_object(ap_stream)
                    ap_dict = generic.DictionaryObject(
                        {generic.pdf_name('/N'): ap_ref}
                    )
                    leaf[generic.pdf_name('/AP')] = ap_dict
                writer.update_container(leaf)
            except Exception as shape_err:
                log.debug("Could not shape sig field %s like Acrobat: %s",
                          qualified_name, shape_err)

        existing_field = (
            getattr(signing, 'existing_field_name', '') or ''
        ).strip()

        with open(input_path, 'rb') as f:
            reader = PdfFileReader(f, strict=False)
            # Owner-password PDFs (editing restricted, no password to open)
            # carry encryption too; the update must reuse the same keys.
            _encrypted = bool(reader.encrypted)
            if _encrypted:
                from pyhanko.pdf_utils import generic as _generic
                if not isinstance(
                    reader.trailer.raw_get('/Encrypt'), _generic.IndirectObject
                ):
                    from .i18n import tr
                    raise RuntimeError(tr("signer_pdf_protection_unsupported"))
                reader.decrypt(b'')
            sig_name = existing_field or _get_unique_sig_name(reader)
            # Named-field signing (XFA/ForexeBug): fill the field when it
            # already exists in AcroForm; otherwise create it under that
            # exact (possibly dotted SOM) name so Adobe binds the signature
            # to the matching XFA template field.
            field_is_present = False
            if existing_field:
                try:
                    from pyhanko.sign.fields import enumerate_sig_fields
                    field_is_present = any(
                        True for _ in enumerate_sig_fields(
                            reader, with_name=existing_field,
                        )
                    )
                except Exception:
                    field_is_present = False
            w = IncrementalPdfFileWriter.from_reader(reader)
            if _encrypted:
                w.encrypt(b'')

            timestamper = (
                timestamps.HTTPTimeStamper(url=tsa_url, timeout=15)
                if tsa_url else None
            )

            meta_kwargs = dict(
                field_name=sig_name,
                md_algorithm='sha256',
                subfilter=subfilter,
                reason=signing.reason,
                location=signing.location,
            )
            if enable_ltv and validation_ctx is not None:
                # PAdES-B-LT: embed CRL/OCSP validation info inside the
                # signature so it remains validatable long-term, but do NOT
                # add a separate document timestamp (use_pades_lta=True would
                # produce a second signature revision signed by the TSA
                # cert, which is confusing for end users who interpret it
                # as a second signer.
                # Both conditions are required: embedding validation info
                # without a context makes pyHanko use its default trust store
                # and fail to build a path for national QTSPs.
                meta_kwargs['embed_validation_info'] = True
                meta_kwargs['validation_context'] = validation_ctx
            meta = signers.PdfSignatureMetadata(**meta_kwargs)

            signer_kwargs = dict(
                signer=signer_obj, timestamper=timestamper,
            )
            # When targeting a named field (XFA/ForexeBug forms), never
            # attach a stamp style: the incremental update must leave the
            # XFA structure untouched. Fill the existing widget when the
            # field is present; create an invisible field with the same
            # name when it only exists in the XFA template.
            if existing_field:
                if not field_is_present:
                    # Pre-create the field so its dictionary can be shaped
                    # exactly like the widgets Acrobat materializes on XFA
                    # forms (/AP present, no /F flags) — Adobe's XFA bridge
                    # is intolerant of foreign-looking widgets and breaks
                    # the form's getField scripts otherwise.
                    from pyhanko.sign.fields import append_signature_field
                    append_signature_field(w, SigFieldSpec(
                        sig_field_name=sig_name,
                    ))
                    _shape_sig_field_like_acrobat(w, sig_name)
                    field_is_present = True
            else:
                if stamp_style:
                    signer_kwargs['stamp_style'] = stamp_style
                if new_field_spec:
                    signer_kwargs['new_field_spec'] = SigFieldSpec(
                        sig_field_name=sig_name,
                        on_page=new_field_spec.on_page,
                        box=new_field_spec.box,
                        visible_sig_settings=new_field_spec.visible_sig_settings,
                    )
                elif getattr(signing, "invisible_signature", False):
                    signer_kwargs['new_field_spec'] = SigFieldSpec(
                        sig_field_name=sig_name,
                    )

            pdf_signer = signers.PdfSigner(meta, **signer_kwargs)
            out = pdf_signer.sign_pdf(
                w, existing_fields_only=bool(existing_field and field_is_present),
            )

            with open(output_path, 'wb') as outf:
                outf.write(out.getbuffer())

        return sig_name
