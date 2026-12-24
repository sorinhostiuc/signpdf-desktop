"""
SignPDF — Stamp Renderer (PyMuPDF)
Renders a StampConfig onto a PDF page using PyMuPDF (fitz).
Uses system TrueType fonts for full Unicode / Romanian diacritic support.
"""
from __future__ import annotations
import functools
import logging
import os
import platform
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import fitz  # PyMuPDF

from .model import StampConfig, LogoConfig, TextLineConfig
from .variables import VariableResolver

log = logging.getLogger(__name__)


# ── System font discovery ────────────────────────────────────────────────────

def _find_system_fonts() -> Dict[str, str]:
    """
    Return a dict mapping style keys to TrueType font file paths.
    Keys: 'normal', 'bold', 'italic', 'bolditalic'
    Only includes fonts that actually exist on this system.
    """
    system = platform.system()
    result: Dict[str, str] = {}

    if system == "Darwin":
        candidates = [
            {
                "normal": "/System/Library/Fonts/Supplemental/Arial.ttf",
                "bold": "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                "italic": "/System/Library/Fonts/Supplemental/Arial Italic.ttf",
                "bolditalic": "/System/Library/Fonts/Supplemental/Arial Bold Italic.ttf",
            },
            {
                "normal": "/System/Library/Fonts/HelveticaNeue.ttc",
                "bold": "/System/Library/Fonts/HelveticaNeue.ttc",
                "italic": "/System/Library/Fonts/HelveticaNeue.ttc",
                "bolditalic": "/System/Library/Fonts/HelveticaNeue.ttc",
            },
        ]
    elif system == "Windows":
        wf = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
        candidates = [
            {
                "normal": os.path.join(wf, "arial.ttf"),
                "bold": os.path.join(wf, "arialbd.ttf"),
                "italic": os.path.join(wf, "ariali.ttf"),
                "bolditalic": os.path.join(wf, "arialbi.ttf"),
            },
            {
                "normal": os.path.join(wf, "calibri.ttf"),
                "bold": os.path.join(wf, "calibrib.ttf"),
                "italic": os.path.join(wf, "calibrii.ttf"),
                "bolditalic": os.path.join(wf, "calibriz.ttf"),
            },
        ]
    else:
        candidates = [
            {
                "normal": "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                "bold": "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                "italic": "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf",
                "bolditalic": "/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf",
            },
            {
                "normal": "/usr/share/fonts/TTF/DejaVuSans.ttf",
                "bold": "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
                "italic": "/usr/share/fonts/TTF/DejaVuSans-Oblique.ttf",
                "bolditalic": "/usr/share/fonts/TTF/DejaVuSans-BoldOblique.ttf",
            },
            {
                "normal": "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
                "bold": "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
                "italic": "/usr/share/fonts/truetype/liberation/LiberationSans-Italic.ttf",
                "bolditalic": "/usr/share/fonts/truetype/liberation/LiberationSans-BoldItalic.ttf",
            },
        ]

    for family in candidates:
        if os.path.exists(family.get("normal", "")):
            for style, path in family.items():
                if os.path.exists(path):
                    result[style] = path
                else:
                    result[style] = family["normal"]
            break

    return result


# Module-level font cache
_SYSTEM_FONTS: Dict[str, str] = {}
_FONT_CACHE: Dict[str, fitz.Font] = {}


@functools.lru_cache(maxsize=1)
def _font_candidates() -> Tuple[Path, ...]:
    """Collect every system font file once (the set is static for the process).

    Walking the whole font tree on every (family, weight) lookup is expensive
    I/O; caching the candidate list keeps batch text rendering from re-scanning
    the system font directories per text line.
    """
    system = platform.system()
    if system == "Darwin":
        search_dirs = [
            Path("/System/Library/Fonts/Supplemental"),
            Path("/System/Library/Fonts"),
            Path(os.path.expanduser("~/Library/Fonts")),
            Path("/Library/Fonts"),
        ]
    elif system == "Windows":
        search_dirs = [Path(os.environ.get("WINDIR", "C:\\Windows"), "Fonts")]
    else:
        search_dirs = [
            Path("/usr/share/fonts"),
            Path("/usr/local/share/fonts"),
            Path(os.path.expanduser("~/.local/share/fonts")),
        ]
    candidates = []
    for d in search_dirs:
        if not d.exists():
            continue
        for f in d.rglob("*"):
            if f.suffix.lower() in (".ttf", ".otf", ".ttc"):
                candidates.append(f)
    return tuple(candidates)


# family -> file names for normal, bold, italic, bold italic
_WINDOWS_FONT_FILES: Dict[str, Tuple[str, str, str, str]] = {
    "timesnewroman": ("times", "timesbd", "timesi", "timesbi"),
    "times": ("times", "timesbd", "timesi", "timesbi"),
    "couriernew": ("cour", "courbd", "couri", "courbi"),
    "courier": ("cour", "courbd", "couri", "courbi"),
    "consolas": ("consola", "consolab", "consolai", "consolaz"),
    "trebuchetms": ("trebuc", "trebucbd", "trebucit", "trebucbi"),
    "comicsansms": ("comic", "comicbd", "comici", "comicz"),
    "palatinolinotype": ("pala", "palab", "palai", "palabi"),
    "palatino": ("pala", "palab", "palai", "palabi"),
    "garamond": ("gara", "garabd", "garait", "garabd"),
    "segoescript": ("segoesc", "segoescb", "segoesc", "segoescb"),
    "brushscriptmt": ("brushsci",) * 4,
    "lucidahandwriting": ("lhandw",) * 4,
}


def _find_font_file(family: str, weight: str = "normal") -> Optional[str]:
    """Try to find a .ttf/.otf file for the given family name and weight on the system.

    Uses multi-pass matching: exact stem match first, then prefix match,
    then substring match as last resort.

    For bold/italic/bolditalic weights, tries weight-specific files first
    (e.g., "Arial Bold.ttf"), then falls back to the base family file.
    """
    family_lower = family.lower().replace(" ", "").replace("-", "")
    candidates = _font_candidates()

    # Windows keeps several common fonts under abbreviated file names.
    short_names = _WINDOWS_FONT_FILES.get(family_lower)
    if short_names:
        index = {"bold": 1, "italic": 2, "bolditalic": 3}.get(weight.lower(), 0)
        by_stem = {f.stem.lower(): f for f in candidates}
        for stem in (short_names[index], short_names[0]):
            if stem in by_stem:
                return str(by_stem[stem])

    # Build weight suffixes to search for weight-specific font files
    w = weight.lower()
    weight_suffixes = []
    if w == "bold":
        weight_suffixes = ["bold", "bd", "b"]
    elif w == "italic":
        weight_suffixes = ["italic", "it", "i", "oblique"]
    elif w == "bolditalic":
        weight_suffixes = ["bolditalic", "boldit", "boldoblique", "bi", "z"]

    # If we have a non-normal weight, try to find weight-specific file first
    if weight_suffixes:
        for suffix in weight_suffixes:
            target = family_lower + suffix
            # Pass 1: exact stem match for weight variant
            for f in candidates:
                stem = f.stem.lower().replace(" ", "").replace("-", "")
                if stem == target:
                    return str(f)
            # Pass 2: stem starts with family+weight
            for f in candidates:
                stem = f.stem.lower().replace(" ", "").replace("-", "")
                if stem.startswith(target):
                    return str(f)

        # Also try with separators: "Arial Bold" style naming
        for suffix in weight_suffixes:
            for f in candidates:
                stem = f.stem.lower()
                stem_clean = stem.replace(" ", "").replace("-", "")
                # Check "arialbold" or the stem contains family AND suffix parts
                if family_lower in stem_clean and suffix in stem_clean:
                    # Make sure the suffix comes after the family name
                    fam_idx = stem_clean.index(family_lower)
                    suf_idx = stem_clean.index(suffix)
                    if suf_idx >= fam_idx + len(family_lower):
                        return str(f)

    # Fall back to base family file (for normal weight, or if variant not found)
    # Pass 1: exact stem match (e.g., "Arial" → "Arial.ttf")
    for f in candidates:
        stem = f.stem.lower().replace(" ", "").replace("-", "")
        if stem == family_lower:
            return str(f)

    # Pass 2: stem starts with family (e.g., "Arial" → "ArialMT.ttf")
    for f in candidates:
        stem = f.stem.lower().replace(" ", "").replace("-", "")
        if stem.startswith(family_lower):
            return str(f)

    # Pass 3: family in stem (substring, last resort)
    for f in candidates:
        stem = f.stem.lower().replace(" ", "").replace("-", "")
        if family_lower in stem:
            return str(f)

    return None


def _get_font(weight: str, family: str = "") -> fitz.Font:
    """
    Get a fitz.Font for the given weight and family, with caching.
    Falls back to system default if family not found, then built-in 'helv'.
    """
    global _SYSTEM_FONTS

    if not _SYSTEM_FONTS:
        _SYSTEM_FONTS = _find_system_fonts()
        if _SYSTEM_FONTS:
            log.info(f"Using system font: {_SYSTEM_FONTS.get('normal', '?')}")
        else:
            log.warning("No system TrueType font found — diacritics may not render")

    w = weight.lower()
    if w not in ("normal", "bold", "italic", "bolditalic"):
        w = "normal"

    cache_key = f"{family}:{w}" if family else w

    if cache_key in _FONT_CACHE:
        return _FONT_CACHE[cache_key]

    # Try to load the specific family first
    if family:
        font_file = _find_font_file(family, w)
        if font_file and os.path.exists(font_file):
            # For .ttc files: PyMuPDF can't select bold/italic sub-faces.
            # If we requested a weight variant but _find_font_file returned the
            # base .ttc (same file as normal), fall through to built-in fallback.
            is_ttc = font_file.lower().endswith(".ttc")
            if is_ttc and w != "normal":
                # Check if _find_font_file returned the same file as the normal variant
                normal_file = _find_font_file(family, "normal")
                if normal_file and os.path.normpath(font_file) == os.path.normpath(normal_file):
                    # .ttc doesn't have separate weight files → use built-in bold/italic
                    log.debug(f"Font '{family}' ({w}): .ttc has no separate weight file, using built-in fallback")
                    font_file = None  # skip loading, fall through to built-in
            if font_file:
                try:
                    is_bold = "bold" in w
                    is_italic = "italic" in w
                    font = fitz.Font(fontfile=font_file,
                                     is_bold=is_bold,
                                     is_italic=is_italic)
                    _FONT_CACHE[cache_key] = font
                    log.debug(f"Font '{family}' ({w}) → {font_file}")
                    return font
                except Exception as e:
                    log.warning(f"Cannot load font family '{family}' from {font_file}: {e}")
        else:
            log.debug(f"Font file not found for family '{family}', using system default")

    # Fallback to system defaults
    font_path = _SYSTEM_FONTS.get(w)
    if font_path and os.path.exists(font_path):
        try:
            if font_path.lower().endswith(".ttc"):
                is_bold = "bold" in w
                is_italic = "italic" in w
                font = fitz.Font(fontfile=font_path,
                                 is_bold=is_bold,
                                 is_italic=is_italic)
            else:
                font = fitz.Font(fontfile=font_path)
            _FONT_CACHE[cache_key] = font
            return font
        except Exception as e:
            log.warning(f"Cannot load font {font_path}: {e}")

    builtin_map = {
        "normal": "helv",
        "bold": "hebo",
        "italic": "heit",
        "bolditalic": "hebi",
    }
    fname = builtin_map.get(w, "helv")
    font = fitz.Font(fname)
    _FONT_CACHE[cache_key] = font
    return font


def _hex_to_rgb(hex_color: str) -> Tuple[float, float, float]:
    """Convert hex color string to RGB tuple (0.0-1.0)."""
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return (r / 255.0, g / 255.0, b / 255.0)


class StampRenderer:
    """Renders a stamp configuration onto a PDF page."""

    def __init__(self, stamp: StampConfig, resolver: VariableResolver,
                 assets_dir: Optional[str] = None) -> None:
        self.stamp = stamp
        self.resolver = resolver
        self.assets_dir = assets_dir or ""

    def _resolve_logo_path(self) -> Optional[str]:
        """Resolve primary logo source to absolute path."""
        return self._resolve_any_logo_path(self.stamp.logo)

    def _resolve_any_logo_path(self, logo: LogoConfig) -> Optional[str]:
        """Resolve any logo source to absolute path."""
        if not logo.enabled or not logo.source:
            return None
        src = logo.source
        if os.path.isabs(src) and os.path.exists(src):
            return src
        candidate = os.path.join(self.assets_dir, src)
        if os.path.exists(candidate):
            return candidate
        return None

    def _measure_text_width(self, text: str, font: fitz.Font, fontsize: float) -> float:
        """Measure actual text width using font metrics."""
        try:
            return font.text_length(text, fontsize=fontsize)
        except Exception:
            return len(text) * fontsize * 0.45

    def _calculate_text_dimensions(self) -> Tuple[float, float]:
        """Calculate the total width and height of the text block."""
        scale = self.stamp.scale
        max_width = 0.0
        total_height = 0.0
        spacing = self.stamp.text_block.line_spacing

        for i, tl in enumerate(self.stamp.text_lines):
            text = self.resolver.resolve(tl.content)
            fs = tl.font_size * scale
            font = _get_font(tl.font_weight, tl.font_family)
            w = self._measure_text_width(text, font, fs)
            max_width = max(max_width, w)
            total_height += fs
            if i < len(self.stamp.text_lines) - 1:
                total_height += fs * (spacing - 1.0)

        return max_width, total_height

    def _calculate_stamp_bounds(self) -> Tuple[float, float]:
        """Calculate total stamp width and height."""
        scale = self.stamp.scale
        logo = self.stamp.logo
        hw = self.stamp.handwritten
        pad = self.stamp.container.padding

        text_w, text_h = self._calculate_text_dimensions()
        logo_size = logo.size * scale if logo.enabled else 0
        logo_margin = logo.margin * scale if logo.enabled else 0

        if logo.position in ("left", "right") and logo.enabled:
            content_w = logo_size + logo_margin + text_w
            content_h = max(logo_size, text_h)
        elif logo.position in ("top", "bottom") and logo.enabled:
            content_w = max(logo_size, text_w)
            content_h = logo_size + logo_margin + text_h
        else:
            content_w = text_w
            content_h = text_h

        # Account for extra logos
        for el in self.stamp.extra_logos:
            if not el.enabled:
                continue
            el_path = self._resolve_any_logo_path(el)
            if not el_path:
                continue
            el_size = el.size * scale
            el_margin = el.margin * scale
            if el.position in ("left", "right"):
                content_w += el_size + el_margin
                content_h = max(content_h, el_size)
            elif el.position in ("top", "bottom"):
                content_w = max(content_w, el_size)
                content_h += el_size + el_margin

        # Account for handwritten signature image
        if hw.enabled and hw.image_path and os.path.isfile(hw.image_path):
            hw_w = hw.width * scale
            hw_h = self._get_handwritten_height(hw_w)
            if hw.position in ("above_text", "below_text"):
                content_w = max(content_w, hw_w)
                content_h += hw_h + 4 * scale  # small gap
            elif hw.position in ("left", "right"):
                content_w += hw_w + 4 * scale
                content_h = max(content_h, hw_h)
            # overlay_center doesn't change bounds

        total_w = content_w + (pad.left + pad.right) * scale
        total_h = content_h + (pad.top + pad.bottom) * scale

        return total_w, total_h

    def _get_handwritten_height(self, target_width: float) -> float:
        """Calculate handwritten image height preserving aspect ratio."""
        hw = self.stamp.handwritten
        img = None
        try:
            img = fitz.Pixmap(hw.image_path)
            ratio = img.height / img.width if img.width > 0 else 0.5
            return target_width * ratio
        except Exception:
            return target_width * 0.4  # reasonable default
        finally:
            # Free the C-level pixmap buffer promptly — this is called many
            # times per stamp, so relying on GC would accumulate memory.
            img = None

    def render_on_page(self, page: fitz.Page, x: float, y: float) -> None:
        """Render the stamp at position (x, y) on the given page.

        If self.stamp.rotation != 0, renders to a temp page first,
        then inserts rotated via show_pdf_page.
        """
        rotation = getattr(self.stamp, 'rotation', 0)
        if rotation and rotation % 360 != 0:
            self._render_rotated(page, x, y, rotation)
            return

        self._render_stamp_content(page, x, y)

    def _render_rotated(self, page: fitz.Page, x: float, y: float, rotation: int) -> None:
        """Render stamp to temp page, then place rotated on target page.

        All angles go through the pixmap path for consistency:
        render stamp at high res → rotate via matrix → insert as image.
        """
        import math
        stamp_w, stamp_h = self._calculate_stamp_bounds()

        # Create temporary document with generous margin so nothing clips
        margin = 10
        tmp_doc = fitz.open()
        tmp_rect = fitz.Rect(0, 0, stamp_w + margin * 2, stamp_h + margin * 2)
        tmp_page = tmp_doc.new_page(width=tmp_rect.width, height=tmp_rect.height)

        # Render stamp content at (margin, margin) on the temp page
        self._render_stamp_content(tmp_page, margin, margin)

        # Render temp page to a high-res pixmap WITH rotation applied
        scale_factor = 4  # 4x for crisp output
        mat = fitz.Matrix(scale_factor, scale_factor).prerotate(rotation)
        pix = tmp_page.get_pixmap(matrix=mat, alpha=True)

        # The pixmap dimensions already account for the rotation perfectly.
        # Convert back to PDF points.
        rot_w = pix.width / scale_factor
        rot_h = pix.height / scale_factor

        # Place centered on the original stamp's center
        cx = x + stamp_w / 2
        cy = y + stamp_h / 2
        target_rect = fitz.Rect(
            cx - rot_w / 2, cy - rot_h / 2,
            cx + rot_w / 2, cy + rot_h / 2,
        )

        page.insert_image(target_rect, pixmap=pix, overlay=True)
        pix = None  # free the high-res pixmap buffer before closing temp doc
        tmp_doc.close()

    def _render_stamp_content(self, page: fitz.Page, x: float, y: float) -> None:
        """Render the stamp content (no rotation) at position (x, y) on the given page."""
        scale = self.stamp.scale
        cfg = self.stamp
        logo = cfg.logo
        pad = cfg.container.padding

        stamp_w, stamp_h = self._calculate_stamp_bounds()

        # Compute rounded corner radius as fraction for PyMuPDF (0..0.5)
        _raw_radius = cfg.container.border.radius * scale
        _short_side = min(stamp_w, stamp_h)
        _radius_frac = min(_raw_radius / _short_side, 0.5) if _short_side > 0 and _raw_radius > 0 else None

        # ── Background ──
        if cfg.container.background.opacity > 0:
            bg_rect = fitz.Rect(x, y, x + stamp_w, y + stamp_h)
            bg_color = _hex_to_rgb(cfg.container.background.color)
            shape = page.new_shape()
            shape.draw_rect(bg_rect, radius=_radius_frac)
            shape.finish(
                color=None,
                fill=bg_color,
                fill_opacity=cfg.container.background.opacity,
            )
            shape.commit()

        # ── Border ──
        if cfg.container.border.enabled:
            border = cfg.container.border
            b_rect = fitz.Rect(x, y, x + stamp_w, y + stamp_h)
            shape = page.new_shape()
            shape.draw_rect(b_rect, radius=_radius_frac)
            b_color = _hex_to_rgb(border.color)

            dash_str = ""
            if border.style == "dashed":
                dash_str = "[3 3] 0"
            elif border.style == "dotted":
                dash_str = "[1 2] 0"

            shape.finish(
                color=b_color,
                width=border.width * scale,
                fill=None,
                stroke_opacity=border.opacity,
                dashes=dash_str if dash_str else None,
            )
            shape.commit()

        # ── Content area origin ──
        cx = x + pad.left * scale
        cy = y + pad.top * scale

        _shift_x, _shift_y = self._extra_logo_shift()
        cx += _shift_x
        cy += _shift_y

        # ── Logo ──
        logo_size = logo.size * scale
        logo_margin = logo.margin * scale

        logo_path = self._resolve_logo_path()
        text_x = cx
        text_y = cy

        if logo.enabled and logo_path:
            if logo.position == "left":
                self._render_logo(page, logo_path, cx, cy, logo_size, logo.opacity, logo.source_type)
                text_x = cx + logo_size + logo_margin
                text_y = cy
            elif logo.position == "right":
                text_w, text_h = self._calculate_text_dimensions()
                text_x = cx
                text_y = cy
                logo_x = cx + text_w + logo_margin
                self._render_logo(page, logo_path, logo_x, cy, logo_size, logo.opacity, logo.source_type)
            elif logo.position == "top":
                self._render_logo(page, logo_path, cx, cy, logo_size, logo.opacity, logo.source_type)
                text_x = cx
                text_y = cy + logo_size + logo_margin
            elif logo.position == "bottom":
                text_x = cx
                text_y = cy
                logo_y = cy + self._calculate_text_dimensions()[1] + logo_margin
                self._render_logo(page, logo_path, cx, logo_y, logo_size, logo.opacity, logo.source_type)
        else:
            text_x = cx
            text_y = cy

        # ── Text lines ──
        self._render_text(page, text_x, text_y)

        # ── Extra logos ──
        self._render_extra_logos(page, cx, cy, text_x, text_y)

        # ── Handwritten signature image ──
        hw = cfg.handwritten
        if hw.enabled and hw.image_path and os.path.isfile(hw.image_path):
            self._render_handwritten(page, hw, x, y, stamp_w, stamp_h, text_x, text_y)

    def _extra_logo_shift(self) -> Tuple[float, float]:
        """Room taken by extra logos on the left of and above the content."""
        scale = self.stamp.scale
        dx = dy = 0.0
        for el in self.stamp.extra_logos:
            if not el.enabled or not self._resolve_any_logo_path(el):
                continue
            if el.position == "left":
                dx += (el.size + el.margin) * scale
            elif el.position == "top":
                dy += (el.size + el.margin) * scale
        return dx, dy

    def _render_extra_logos(self, page: fitz.Page,
                            cx: float, cy: float,
                            text_x: float, text_y: float) -> None:
        """Render extra logos around the stamp content area."""
        scale = self.stamp.scale
        logo = self.stamp.logo
        text_w, text_h = self._calculate_text_dimensions()

        # Calculate the current right edge and bottom edge of content
        logo_size = logo.size * scale if logo.enabled else 0
        logo_margin = logo.margin * scale if logo.enabled else 0

        # Determine the right-edge after primary logo + text
        if logo.enabled and logo.position == "left":
            right_edge = cx + logo_size + logo_margin + text_w
        elif logo.enabled and logo.position == "right":
            right_edge = cx + text_w + logo_margin + logo_size
        else:
            right_edge = cx + text_w

        # Determine the bottom-edge
        if logo.enabled and logo.position == "top":
            bottom_edge = cy + logo_size + logo_margin + text_h
        elif logo.enabled and logo.position == "bottom":
            bottom_edge = cy + text_h + logo_margin + logo_size
        else:
            bottom_edge = cy + text_h

        # Left and top logos sit before the main content, whose origin was
        # already moved by _extra_logo_shift().
        left_edge, top_edge = cx, cy

        for el in self.stamp.extra_logos:
            if not el.enabled:
                continue
            el_path = self._resolve_any_logo_path(el)
            if not el_path:
                continue

            el_size = el.size * scale
            el_margin = el.margin * scale

            if el.position == "right":
                ex = right_edge + el_margin
                ey = cy
                right_edge = ex + el_size
            elif el.position == "left":
                # Shift left from content origin
                ex = left_edge - el_size - el_margin
                ey = cy
                left_edge = ex
            elif el.position == "bottom":
                ex = cx
                ey = bottom_edge + el_margin
                bottom_edge = ey + el_size
            elif el.position == "top":
                ex = cx
                ey = top_edge - el_size - el_margin
                top_edge = ey
            else:
                ex = right_edge + el_margin
                ey = cy
                right_edge = ex + el_size

            self._render_logo(page, el_path, ex, ey, el_size,
                              el.opacity, el.source_type)

    def _render_handwritten(
        self, page: fitz.Page, hw: 'HandwrittenConfig', stamp_x: float, stamp_y: float,
        stamp_w: float, stamp_h: float, text_x: float, text_y: float
    ) -> None:
        """Render handwritten signature image overlay."""
        scale = self.stamp.scale
        pad = self.stamp.container.padding
        hw_w = hw.width * scale
        hw_h = self._get_handwritten_height(hw_w)
        _, text_h = self._calculate_text_dimensions()

        # Calculate position based on mode
        if hw.position == "above_text":
            ix = text_x + hw.offset_x * scale
            iy = stamp_y + pad.top * scale + hw.offset_y * scale
        elif hw.position == "below_text":
            ix = text_x + hw.offset_x * scale
            iy = text_y + text_h + 4 * scale + hw.offset_y * scale
        elif hw.position == "left":
            ix = stamp_x + pad.left * scale + hw.offset_x * scale
            iy = text_y + hw.offset_y * scale
        elif hw.position == "right":
            ix = stamp_x + stamp_w - pad.right * scale - hw_w + hw.offset_x * scale
            iy = text_y + hw.offset_y * scale
        elif hw.position == "overlay_center":
            ix = stamp_x + (stamp_w - hw_w) / 2 + hw.offset_x * scale
            iy = stamp_y + (stamp_h - hw_h) / 2 + hw.offset_y * scale
        else:
            ix = text_x + hw.offset_x * scale
            iy = text_y + hw.offset_y * scale

        hw_rect = fitz.Rect(ix, iy, ix + hw_w, iy + hw_h)
        pix = None
        try:
            if hw.opacity < 1.0:
                # Load image as Pixmap and scale alpha channel for opacity
                pix = fitz.Pixmap(hw.image_path)
                if not pix.alpha:
                    pix = fitz.Pixmap(pix, 1)  # add alpha channel
                # Extract alpha, scale by opacity, and apply back
                n = pix.n
                alphas = bytearray(pix.samples[n - 1::n])
                factor = hw.opacity
                scaled = bytes(int(a * factor) for a in alphas)
                pix.set_alpha(scaled)
                page.insert_image(hw_rect, pixmap=pix, overlay=True)
            else:
                page.insert_image(
                    hw_rect,
                    filename=hw.image_path,
                    overlay=True,
                )
        except Exception as e:
            log.warning(f"Failed to render handwritten signature: {e}")
        finally:
            # Free the C-level pixmap buffer (default handwritten opacity is
            # 0.85, so this branch is the common path).
            pix = None

    def _render_logo(self, page: fitz.Page, path: str,
                     x: float, y: float, size: float,
                     opacity: float, source_type: str) -> None:
        """Insert logo image or PDF page onto the page."""
        logo_rect = fitz.Rect(x, y, x + size, y + size)
        suffix = os.path.splitext(path)[1].lower()
        opacity = max(0.0, min(1.0, float(opacity)))
        if opacity <= 0:
            return
        if suffix in (".pdf", ".svg"):
            logo_doc = fitz.open(path)
            try:
                if suffix == ".svg":
                    svg_doc, logo_doc = logo_doc, None
                    try:
                        logo_doc = fitz.open("pdf", svg_doc.convert_to_pdf())
                    finally:
                        svg_doc.close()
                if opacity >= 1.0:
                    page.show_pdf_page(logo_rect, logo_doc, 0)
                    return
                bounds = logo_doc[0].rect
                zoom = max(1.0, 4 * size / max(bounds.width, bounds.height, 1))
                pix = logo_doc[0].get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=True)
            finally:
                if logo_doc is not None:
                    logo_doc.close()
        elif suffix == ".webp":
            # MuPDF has no WebP decoder; Pillow does.
            import io
            from PIL import Image
            with Image.open(path) as im:
                buffer = io.BytesIO()
                im.convert("RGBA").save(buffer, "PNG")
            pix = fitz.Pixmap(buffer.getvalue())
        elif opacity >= 1.0:
            page.insert_image(logo_rect, filename=path, overlay=True)
            return
        else:
            pix = fitz.Pixmap(path)
        if opacity < 1.0:
            if not pix.alpha:
                pix = fitz.Pixmap(pix, 1)
            alphas = pix.samples[pix.n - 1::pix.n]
            pix.set_alpha(bytes(int(a * opacity) for a in alphas))
        page.insert_image(logo_rect, pixmap=pix, overlay=True)

    def _render_text(self, page: fitz.Page, x: float, y: float) -> None:
        """Render all text lines using Unicode-capable fonts via TextWriter."""
        scale = self.stamp.scale
        spacing = self.stamp.text_block.line_spacing
        current_y = y
        alignment = self.stamp.text_block.alignment
        block_w = self._calculate_text_dimensions()[0] if alignment != "left" else 0.0

        for tl in self.stamp.text_lines:
            text = self.resolver.resolve(tl.content)
            fs = tl.font_size * scale
            color = _hex_to_rgb(tl.color)
            font = _get_font(tl.font_weight, tl.font_family)

            baseline_y = current_y + fs * 0.8

            line_x = x
            if alignment in ("center", "right"):
                spare = block_w - self._measure_text_width(text, font, fs)
                line_x += spare if alignment == "right" else spare / 2

            tw = fitz.TextWriter(page.rect, color=color, opacity=tl.opacity)
            try:
                tw.append((line_x, baseline_y), text, fontsize=fs, font=font)
                page.write_text(writers=tw, opacity=tl.opacity)
            except Exception as e:
                log.warning(f"TextWriter failed for '{text}': {e}, using fallback")
                page.insert_text(
                    (line_x, baseline_y),
                    text,
                    fontsize=fs,
                    color=color,
                    fontname="helv",
                )

            current_y += fs * spacing
