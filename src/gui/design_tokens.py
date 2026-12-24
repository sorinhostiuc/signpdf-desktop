"""
SignPDF -- Unified Design Tokens
================================
Centralized design system for the SignPDF application.

This module contains:
  - Button tier constants (T1-T4) for backward compatibility
  - Color palettes (light and dark themes)
  - Spacing, radius, typography, elevation tokens
  - Layout constants
  - Helper functions for applying tokens in QSS / PySide6

Tier system (legacy constants, kept for backward compatibility):
  T1  PCA       (52px) -- Sign, Verify: largest, most prominent
  T2  Secondary (34px) -- Connect, Add files, Remove, Clear, Select...
  T2.5 Toggle   (38px) -- Signing Options toggle
  T3  Toolbar   (26px) -- Zoom, Nav, All/None/First/Last, Rotate, Confirm, Undo
  T4  Mini      (28px) -- edit, close (icon-only auxiliary)
"""

# ============================================================================
#  SECTION 1: LEGACY BUTTON TIER CONSTANTS
# ============================================================================
# These constants are used by main_window.py and pdf_preview_widget.py.
# They remain here unchanged for backward compatibility. New code should
# prefer the TYPOGRAPHY / SPACING / RADIUS tokens below.

# -- T1: PCA (Primary Call-to-Action) --
# Largest buttons: Sign PDF, Verify. Maps to TYPOGRAPHY["button-lg"].
BTN_H_PCA = 52
BTN_FONT_PCA = 15          # ~= TYPOGRAPHY["button-lg"]["size"]
BTN_RADIUS_PCA = 10
BTN_WEIGHT_PCA = 700

# -- T2: Secondary Actions --
# Mid-size buttons: Connect, Add files, Remove, Clear, Select.
# Maps to TYPOGRAPHY["button-default"].
BTN_H_SECONDARY = 34
BTN_FONT_SECONDARY = 13
BTN_PAD_SECONDARY = "5px 14px"
BTN_RADIUS_SECONDARY = 6   # Note: RADIUS["md"] is now 8
BTN_WEIGHT_SECONDARY = 600

# -- T2.5: Toggle --
# Slightly taller than T2; used for collapsible-section toggles.
BTN_H_TOGGLE = 38
BTN_PAD_TOGGLE = "5px 18px"
BTN_RADIUS_TOGGLE = 8      # Note: RADIUS["lg"] is now 12

# -- T3: Toolbar Compact --
# Small inline buttons inside toolbars. Maps to TYPOGRAPHY["button-sm"].
BTN_H_TOOLBAR = 28
BTN_ICON_SIZE_TOOLBAR = 14
BTN_FONT_TOOLBAR = 12
BTN_NAV_FONT_TOOLBAR = 12
BTN_PAD_TOOLBAR_TEXT = "0 8px"
BTN_RADIUS_TOOLBAR = 4
BTN_WEIGHT_TOOLBAR = 500
BTN_MIN_W_TOOLBAR_TEXT = 28

# -- T4: Mini (icon-only auxiliary) --
# Tiny icon buttons: edit pencil, close X.
BTN_H_MINI = 28
BTN_FONT_MINI = 14
BTN_RADIUS_MINI = 6        # Note: RADIUS["md"] is now 8

# -- Form Elements --
COMBO_H = 34
SPINNER_TOOLBAR_H = 28
SPINNER_TOOLBAR_W = 46
SPINNER_TOOLBAR_FONT = 12
CHECKBOX_INDICATOR = 20
CHECKBOX_FONT = 12


# ============================================================================
#  SECTION 2: COLOR TOKENS
# ============================================================================

COLORS_LIGHT = {
    # Primary brand blues
    "primary-50":  "#EFF6FF",
    "primary-100": "#DBEAFE",
    "primary-500": "#2563EB",
    "primary-600": "#1D4ED8",
    "primary-700": "#1E40AF",

    # Surface backgrounds
    "surface-primary":   "#FFFFFF",
    "surface-secondary": "#F8FAFC",
    "surface-tertiary":  "#F1F5F9",
    "surface-hover":     "#E2E8F0",

    # Borders
    "border-subtle":  "#E2E8F0",
    "border-default": "#CBD5E1",
    "border-focus":   "#2563EB",

    # Text
    "text-primary":    "#0F172A",
    "text-secondary":  "#475569",
    "text-tertiary":   "#94A3B8",
    "text-on-primary": "#FFFFFF",

    # Semantic -- success
    "success-50":  "#F0FDF4",
    "success-500": "#16A34A",
    "success-600": "#15803D",
    "success-700": "#166534",

    # Semantic -- warning
    "warning-50":  "#FFFBEB",
    "warning-500": "#D97706",
    "warning-600": "#B45309",
    "warning-700": "#92400E",

    # Semantic -- error
    "error-50":  "#FEF2F2",
    "error-500": "#DC2626",
    "error-600": "#B91C1C",
    "error-700": "#991B1B",

    # Ghost / transparent buttons
    "ghost-button-bg":     "#FFFFFF",
    "ghost-button-hover":  "#F1F5F9",
    "ghost-button-text":   "#0F172A",
    "ghost-button-border": "#CBD5E1",

    # Semantic -- info
    "info-50":  "#EFF6FF",
    "info-500": "#0284C7",

    # Accent CTA (Sign button orange)
    "accent-cta":         "#EA580C",
    "accent-cta-hover":   "#C2410C",
    "accent-cta-pressed": "#9A3412",
}

COLORS_DARK = {
    # Primary brand blues (inverted luminance)
    "primary-50":  "#172554",
    "primary-100": "#1E3A5F",
    "primary-500": "#3B82F6",
    "primary-600": "#2563EB",
    "primary-700": "#1D4ED8",

    # Surface backgrounds (dark base)
    "surface-primary":   "#0F172A",
    "surface-secondary": "#1E293B",
    "surface-tertiary":  "#334155",
    "surface-hover":     "#475569",

    # Borders
    "border-subtle":  "#334155",
    "border-default": "#475569",
    "border-focus":   "#3B82F6",

    # Text
    "text-primary":    "#F1F5F9",
    "text-secondary":  "#94A3B8",
    "text-tertiary":   "#64748B",
    "text-on-primary": "#FFFFFF",

    # Semantic -- success
    "success-50":  "#052E16",
    "success-500": "#22C55E",
    "success-600": "#4ADE80",
    "success-700": "#86EFAC",

    # Semantic -- warning
    "warning-50":  "#451A03",
    "warning-500": "#F59E0B",
    "warning-600": "#FBBF24",
    "warning-700": "#FCD34D",

    # Semantic -- error
    "error-50":  "#450A0A",
    "error-500": "#EF4444",
    "error-600": "#F87171",
    "error-700": "#FCA5A5",

    # Ghost / transparent buttons
    "ghost-button-bg":     "#0F172A",
    "ghost-button-hover":  "#1E293B",
    "ghost-button-text":   "#F1F5F9",
    "ghost-button-border": "#475569",

    # Semantic -- info
    "info-50":  "#172554",
    "info-500": "#38BDF8",

    # Accent CTA (Sign button orange, brighter in dark mode)
    "accent-cta":         "#F97316",
    "accent-cta-hover":   "#EA580C",
    "accent-cta-pressed": "#C2410C",
}


# ============================================================================
#  SECTION 3: SPACING TOKENS
# ============================================================================
# 4px base grid. Keys use the Tailwind-style numbering convention.

SPACING = {
    "space-0": 0,
    "space-1": 4,
    "space-2": 8,
    "space-3": 12,
    "space-4": 16,
    "space-5": 20,
    "space-6": 24,
    "space-8": 32,
    "space-10": 40,
}


# ============================================================================
#  SECTION 4: RADIUS TOKENS
# ============================================================================

RADIUS = {
    "sm":   6,
    "md":   8,
    "lg":   12,
    "xl":   16,
    "full": 9999,   # pill / circle (kept for backward compatibility)
    "pill": 9999,   # alias for "full"
}


# ============================================================================
#  SECTION 5: TYPOGRAPHY TOKENS
# ============================================================================
# All sizes are +1px compared to the baseline plan (user requested
# "texts to be a bit larger").

TYPOGRAPHY = {
    # Headings
    "heading-xl": {"size": 21, "weight": 700, "line_height": 30},
    "heading-lg": {"size": 17, "weight": 600, "line_height": 26},
    "heading-md": {"size": 15, "weight": 600, "line_height": 22},

    # Body text
    "body-default": {"size": 14, "weight": 400, "line_height": 22},
    "body-medium":  {"size": 14, "weight": 500, "line_height": 22},
    "body-small":   {"size": 13, "weight": 400, "line_height": 18},
    "body-xs":      {"size": 12, "weight": 400, "line_height": 16},

    # Monospace (paths, hashes, code)
    "mono-default": {"size": 13, "weight": 400, "line_height": 20},

    # Button labels
    "button-lg":      {"size": 15, "weight": 600, "line_height": 22},
    "button-default": {"size": 14, "weight": 500, "line_height": 20},
    "button-sm":      {"size": 13, "weight": 500, "line_height": 18},
}


# ============================================================================
#  SECTION 6: ELEVATION TOKENS
# ============================================================================
# Three levels of drop shadow. Each entry stores blur radius, vertical
# offset, and RGBA color strings for light and dark themes.

ELEVATION = {
    1: {
        # 0 1px 3px rgba(0,0,0,0.06), 0 1px 2px rgba(0,0,0,0.04)
        "blur": 3,
        "offset_y": 1,
        "color_light": "rgba(0,0,0,0.06)",
        "color_dark":  "rgba(0,0,0,0.24)",
        "css_light": "0 1px 3px rgba(0,0,0,0.06), 0 1px 2px rgba(0,0,0,0.04)",
        "css_dark":  "0 1px 3px rgba(0,0,0,0.24), 0 1px 2px rgba(0,0,0,0.16)",
    },
    2: {
        # 0 4px 12px rgba(0,0,0,0.08)
        "blur": 12,
        "offset_y": 4,
        "color_light": "rgba(0,0,0,0.08)",
        "color_dark":  "rgba(0,0,0,0.32)",
        "css_light": "0 4px 12px rgba(0,0,0,0.08)",
        "css_dark":  "0 4px 12px rgba(0,0,0,0.32)",
    },
    3: {
        # 0 8px 24px rgba(0,0,0,0.12)
        "blur": 24,
        "offset_y": 8,
        "color_light": "rgba(0,0,0,0.12)",
        "color_dark":  "rgba(0,0,0,0.48)",
        "css_light": "0 8px 24px rgba(0,0,0,0.12)",
        "css_dark":  "0 8px 24px rgba(0,0,0,0.48)",
    },
}


# ============================================================================
#  SECTION 7: LAYOUT CONSTANTS
# ============================================================================

LAYOUT = {
    "sidebar_width":        240,
    "sidebar_collapsed":    52,
    "header_height":        48,
    "min_content_width":    800,
    "max_settings_width":   680,
    "splitter_preview_ratio": 58,   # percent allocated to preview pane
    "splitter_files_ratio":   42,   # percent allocated to file list pane
}


# ============================================================================
#  SECTION 8: HELPER FUNCTIONS
# ============================================================================

DEFAULT_FONT_FAMILY = "'Inter', -apple-system, 'Segoe UI', system-ui, sans-serif"


def _safe_hex_color(value) -> str:
    if not isinstance(value, str):
        return ""
    v = value.strip()
    if len(v) == 7 and v.startswith("#"):
        try:
            int(v[1:], 16)
            return v.upper()
        except ValueError:
            return ""
    return ""


def _blend_hex(foreground: str, background: str, ratio: float) -> str:
    fg = _safe_hex_color(foreground)
    bg = _safe_hex_color(background)
    if not fg or not bg:
        return fg or bg or "#000000"
    ratio = max(0.0, min(1.0, ratio))
    fr, fg_c, fb = int(fg[1:3], 16), int(fg[3:5], 16), int(fg[5:7], 16)
    br, bg_c, bb = int(bg[1:3], 16), int(bg[3:5], 16), int(bg[5:7], 16)
    rr = round(fr * ratio + br * (1.0 - ratio))
    rg = round(fg_c * ratio + bg_c * (1.0 - ratio))
    rb = round(fb * ratio + bb * (1.0 - ratio))
    return f"#{rr:02X}{rg:02X}{rb:02X}"


def _appearance_settings():
    try:
        from ..core.config import AppSettings
        return AppSettings.load()
    except Exception:
        return None


def get_base_colors(dark: bool = False) -> dict:
    """Return the built-in palette without user overrides."""
    return dict(COLORS_DARK if dark else COLORS_LIGHT)


def get_colors(dark: bool = False) -> dict:
    """Return the color palette for the current theme.

    Parameters
    ----------
    dark : bool
        If *True*, return the dark-mode palette; otherwise light-mode.
    """
    palette = get_base_colors(dark)
    settings = _appearance_settings()
    overrides = getattr(settings, "ui_color_overrides", {}) if settings else {}
    if isinstance(overrides, dict):
        theme_key = "dark" if dark else "light"
        theme_overrides = overrides.get(theme_key, {})
        if isinstance(theme_overrides, dict):
            derived_ghost_tokens = {
                "ghost-button-bg",
                "ghost-button-hover",
                "ghost-button-text",
                "ghost-button-border",
            }
            for token, raw_value in theme_overrides.items():
                if token in derived_ghost_tokens:
                    continue
                value = _safe_hex_color(raw_value)
                if token in palette and value:
                    palette[token] = value
            if _safe_hex_color(theme_overrides.get("primary-500", "")):
                primary = palette["primary-500"]
                if not _safe_hex_color(theme_overrides.get("primary-50", "")):
                    palette["primary-50"] = _blend_hex(
                        primary,
                        palette["surface-primary"] if dark else "#FFFFFF",
                        0.18 if dark else 0.10,
                    )
                if not _safe_hex_color(theme_overrides.get("primary-100", "")):
                    palette["primary-100"] = _blend_hex(
                        primary,
                        palette["surface-primary"] if dark else "#FFFFFF",
                        0.28 if dark else 0.18,
                    )
                palette["primary-600"] = _safe_hex_color(
                    theme_overrides.get("primary-600", "")
                ) or palette["primary-500"]
                palette["primary-700"] = _safe_hex_color(
                    theme_overrides.get("primary-700", "")
                ) or palette["primary-500"]
                palette["border-focus"] = _safe_hex_color(
                    theme_overrides.get("border-focus", "")
                ) or palette["primary-500"]
                palette["ghost-button-bg"] = palette["primary-50"]
                palette["ghost-button-hover"] = palette["primary-100"]
                palette["ghost-button-text"] = palette["primary-600"]
                palette["ghost-button-border"] = palette["primary-500"]
            if _safe_hex_color(theme_overrides.get("accent-cta", "")):
                palette["accent-cta-hover"] = _safe_hex_color(
                    theme_overrides.get("accent-cta-hover", "")
                ) or palette["accent-cta"]
                palette["accent-cta-pressed"] = _safe_hex_color(
                    theme_overrides.get("accent-cta-pressed", "")
                ) or palette["accent-cta"]
            if _safe_hex_color(theme_overrides.get("error-500", "")):
                error = palette["error-500"]
                if not _safe_hex_color(theme_overrides.get("error-50", "")):
                    palette["error-50"] = _blend_hex(
                        error,
                        palette["surface-primary"] if dark else "#FFFFFF",
                        0.18 if dark else 0.10,
                    )
                palette["error-600"] = _safe_hex_color(
                    theme_overrides.get("error-600", "")
                ) or palette["error-500"]
                palette["error-700"] = _safe_hex_color(
                    theme_overrides.get("error-700", "")
                ) or palette["error-500"]
            if _safe_hex_color(theme_overrides.get("success-500", "")):
                success = palette["success-500"]
                if not _safe_hex_color(theme_overrides.get("success-50", "")):
                    palette["success-50"] = _blend_hex(
                        success,
                        palette["surface-primary"] if dark else "#FFFFFF",
                        0.18 if dark else 0.10,
                    )
                palette["success-600"] = _safe_hex_color(
                    theme_overrides.get("success-600", "")
                ) or palette["success-500"]
                palette["success-700"] = _safe_hex_color(
                    theme_overrides.get("success-700", "")
                ) or palette["success-500"]
            if _safe_hex_color(theme_overrides.get("warning-500", "")):
                warning = palette["warning-500"]
                if not _safe_hex_color(theme_overrides.get("warning-50", "")):
                    palette["warning-50"] = _blend_hex(
                        warning,
                        palette["surface-primary"] if dark else "#FFFFFF",
                        0.18 if dark else 0.10,
                    )
                palette["warning-600"] = _safe_hex_color(
                    theme_overrides.get("warning-600", "")
                ) or palette["warning-500"]
                palette["warning-700"] = _safe_hex_color(
                    theme_overrides.get("warning-700", "")
                ) or palette["warning-500"]
    return palette


def _clamp_float(value, default: float, minimum: float, maximum: float) -> float:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        numeric = default
    return max(minimum, min(maximum, numeric))


def _clamp_int(value, default: int, minimum: int, maximum: int) -> int:
    try:
        numeric = int(value)
    except (TypeError, ValueError):
        numeric = default
    return max(minimum, min(maximum, numeric))


def get_spacing() -> dict:
    """Return spacing tokens with the user's UI scale applied."""
    settings = _appearance_settings()
    scale = _clamp_float(getattr(settings, "ui_spacing_scale", 1.0), 1.0, 0.75, 1.5)
    return {key: int(round(value * scale)) for key, value in SPACING.items()}


def get_radius() -> dict:
    """Return radius tokens with the user's UI scale applied."""
    settings = _appearance_settings()
    scale = _clamp_float(getattr(settings, "ui_radius_scale", 1.0), 1.0, 0.5, 1.8)
    out = {}
    for key, value in RADIUS.items():
        out[key] = value if value >= 9999 else max(0, int(round(value * scale)))
    return out


def get_typography() -> dict:
    """Return typography tokens with the user's UI font-size delta applied."""
    settings = _appearance_settings()
    delta = _clamp_int(getattr(settings, "ui_font_size_delta", 0), 0, -3, 4)
    out = {}
    for key, token in TYPOGRAPHY.items():
        size = max(8, int(token["size"]) + delta)
        line_height = max(size + 3, int(token.get("line_height", size + 6)) + delta)
        out[key] = {**token, "size": size, "line_height": line_height}
    return out


def get_font_family() -> str:
    """Return a QSS font-family stack, honoring the user's optional UI font."""
    settings = _appearance_settings()
    family = (getattr(settings, "ui_font_family", "") or "").strip() if settings else ""
    family = family.replace("'", "").replace('"', "")
    if not family:
        return DEFAULT_FONT_FAMILY
    return f"'{family}', -apple-system, 'Segoe UI', system-ui, sans-serif"


def apply_elevation(widget, level: int = 1, dark: bool = False):
    """Apply a drop-shadow elevation effect to a QWidget.

    Parameters
    ----------
    widget : QWidget
        The widget that will receive the graphics effect.
    level : int
        Elevation level (1, 2, or 3). Higher means more shadow.
    dark : bool
        If *True*, use the darker shadow color suitable for dark themes.
    """
    from PySide6.QtWidgets import QGraphicsDropShadowEffect
    from PySide6.QtGui import QColor
    from PySide6.QtCore import QPointF

    elev = ELEVATION[level]
    effect = QGraphicsDropShadowEffect(widget)

    color_str = elev["color_dark"] if dark else elev["color_light"]
    # Parse "rgba(r,g,b,a)" into components
    parts = color_str.replace("rgba(", "").replace(")", "").split(",")
    r, g, b = int(parts[0]), int(parts[1]), int(parts[2])
    a = int(float(parts[3].strip()) * 255)

    effect.setColor(QColor(r, g, b, a))
    effect.setBlurRadius(elev["blur"])
    effect.setOffset(QPointF(0, elev["offset_y"]))
    widget.setGraphicsEffect(effect)


def font_css(token_name: str) -> str:
    """Generate QSS font properties from a typography token.

    Parameters
    ----------
    token_name : str
        Key into the TYPOGRAPHY dict, e.g. ``"heading-lg"`` or ``"button-default"``.

    Returns
    -------
    str
        A fragment of QSS such as ``"font-size: 17px; font-weight: 600;"``.
    """
    t = get_typography()[token_name]
    return f"font-size: {t['size']}px; font-weight: {t['weight']};"


def color(name: str, dark: bool = False) -> str:
    """Get a color value by token name.

    Parameters
    ----------
    name : str
        Token key, e.g. ``"primary-500"`` or ``"surface-hover"``.
    dark : bool
        If *True*, look up in the dark palette.

    Returns
    -------
    str
        Hex color string, or ``"#FF00FF"`` (magenta) if the token is missing.
    """
    palette = get_colors(dark)
    return palette.get(name, "#FF00FF")  # magenta fallback for missing tokens


def _get_checkmark_path(color: str) -> str:
    """Write a checkmark SVG to a temp file and return its path.

    Qt QSS cannot use inline data URIs for image:, so we write to disk.
    The file is cached per color to avoid repeated I/O.
    """
    import hashlib, os, tempfile
    _hash = hashlib.md5(color.encode()).hexdigest()[:8]
    _path = os.path.join(tempfile.gettempdir(), f"signpdf_check_{_hash}.svg")
    if not os.path.exists(_path):
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">'
            f'<path d="M3 8.5l3.5 3.5 6.5-7" stroke="{color}" stroke-width="2.5" '
            'fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
            '</svg>'
        )
        with open(_path, 'w') as f:
            f.write(svg)
    return _path.replace('\\', '/')


def checkbox_qss(dark: bool = False, font_size: int = CHECKBOX_FONT) -> str:
    """Return unified QCheckBox QSS with a proper checkmark SVG.

    All checkboxes in the app should use this for consistent size and look.
    """
    c = get_colors(dark)
    ind = CHECKBOX_INDICATOR
    _green = c['success-500']
    _svg_path = _get_checkmark_path(_green)
    return (
        f"QCheckBox {{ font-size: {font_size}px; color: {c['text-primary']}; spacing: 6px; }} "
        f"QCheckBox::indicator {{ width: {ind}px; height: {ind}px; "
        f"  border: 1.5px solid {c['border-default']}; border-radius: 4px; "
        f"  background-color: {c['surface-primary']}; }} "
        f"QCheckBox::indicator:checked {{ "
        f"  background-color: {c['surface-primary']}; border-color: {_green}; "
        f"  image: url({_svg_path}); }} "
        f"QCheckBox::indicator:hover {{ border-color: {_green}; }}"
    )
