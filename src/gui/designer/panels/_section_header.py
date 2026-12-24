"""
SignPDF — Designer Panel Section Header
=========================================
Shared helper for creating flat section-header labels that replace QGroupBox
throughout the Designer property panels.

The result is a compact QLabel styled as a subtle section divider:
  - Uppercase text, body-xs typography
  - Top border as separator (except first section)
  - Matches the approved mockup's flat form-row design
"""
from __future__ import annotations

from PySide6.QtWidgets import QLabel, QFrame, QFormLayout
from PySide6.QtCore import Qt


_LABEL_WIDTH = 95   # Wide enough for "Corner radius:" etc.
_LABEL_FONT_SIZE = 12  # Mockup: .form-label { font-size: 12px; }


class _CompactFormLayout(QFormLayout):
    """QFormLayout that enforces fixed-width labels (72px, 12px font).

    Every ``addRow(label_text, field)`` call auto-creates a QLabel with
    ``fixedWidth=72``, ``font-size: 12px``, ``font-weight: 500``,
    ``color: text-secondary``, matching the mockup's ``.form-label`` CSS.
    """

    def addRow(self, *args):
        """Override: when first arg is a str, wrap it in a fixed-width QLabel."""
        if len(args) >= 2 and isinstance(args[0], str):
            text = args[0]
            field = args[1]
            if text.strip():
                lbl = QLabel(text)
                lbl.setFixedWidth(_LABEL_WIDTH)
                lbl.setAlignment(
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                )
                lbl.setObjectName("DesignerFormLabel")
                super().addRow(lbl, field)
            else:
                # Empty label (e.g. checkbox rows) — pass through
                super().addRow(text, field)
        else:
            super().addRow(*args)


def _compact_form() -> _CompactFormLayout:
    """Create a compact QFormLayout matching the mockup's form rows.

    - Zero margins (parent controls outer spacing)
    - 10px vertical spacing (≈ mockup gap 8px + 2px margin-bottom)
    - Right-aligned labels with fixed 72px width
    - Expanding fields grow to fill available width
    """
    fl = _CompactFormLayout()
    fl.setContentsMargins(0, 0, 0, 0)
    fl.setSpacing(10)
    fl.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    fl.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
    return fl


def make_section_header(title: str, first: bool = False) -> QLabel:
    """Return a styled QLabel acting as a flat section header.

    NO inline stylesheet — all styling via global QSS in theme.py
    (rules for QLabel#PanelSectionHeader / QLabel#PanelSectionHeaderFirst).
    """
    lbl = QLabel(title.upper())
    lbl.setObjectName("PanelSectionHeaderFirst" if first else "PanelSectionHeader")
    lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    return lbl


def _get_dark() -> bool:
    """Detect current theme from AppSettings."""
    try:
        from ....core.config import AppSettings
        return AppSettings.load().theme == "dark"
    except Exception:
        return False


def _btn_style_primary() -> str:
    """Token-based small primary button style for use inside panels."""
    from ...design_tokens import get_colors, RADIUS
    c = get_colors(_get_dark())
    r = RADIUS['sm']
    return (
        f"QPushButton {{ background-color: {c['primary-500']}; color: {c['text-on-primary']}; "
        f"border: none; border-radius: {r}px; padding: 0px 12px; "
        f"font-weight: 500; font-size: 12px; min-height: 26px; max-height: 26px; }}"
        f"QPushButton:hover {{ background-color: {c['primary-600']}; }}"
        f"QPushButton:pressed {{ background-color: {c['primary-700']}; }}"
    )


def _btn_style_danger() -> str:
    """Token-based small danger/remove button style for use inside panels."""
    from ...design_tokens import get_colors, RADIUS
    c = get_colors(_get_dark())
    r = RADIUS['sm']
    return (
        f"QPushButton {{ background-color: {c['error-500']}; color: {c['text-on-primary']}; "
        f"border: none; border-radius: {r}px; padding: 0px 12px; "
        f"font-weight: 500; font-size: 12px; min-height: 28px; max-height: 28px; }}"
        f"QPushButton:hover {{ background-color: {c['error-600']}; }}"
        f"QPushButton:pressed {{ background-color: {c['error-700']}; }}"
    )


def _btn_style_ghost() -> str:
    """Token-based small ghost button with border — visible in dark mode."""
    from ...design_tokens import get_colors, RADIUS
    dark = _get_dark()
    c = get_colors(dark)
    r = RADIUS['sm']
    bg = c['surface-secondary'] if dark else c['ghost-button-bg']
    hover = c['surface-tertiary'] if dark else c['ghost-button-hover']
    text = c['text-primary'] if dark else c['ghost-button-text']
    border = c['border-default'] if dark else c['ghost-button-border']
    return (
        f"QPushButton {{ background-color: {bg}; color: {text}; "
        f"border: 1px solid {border}; border-radius: {r}px; padding: 0px 12px; "
        f"font-weight: 500; font-size: 12px; min-height: 28px; max-height: 28px; }}"
        f"QPushButton:hover {{ background-color: {hover}; border-color: {c['primary-500']}; }}"
        f"QPushButton:pressed {{ background-color: {c['border-subtle']}; }}"
    )


def _tag_btn_style() -> str:
    """Token-based tag/variable button style for text panels."""
    from ...design_tokens import get_colors
    c = get_colors(_get_dark())
    return (
        f"QPushButton {{ background: {c['primary-50']}; color: {c['primary-500']}; "
        f"border: 1px solid {c['primary-100']}; "
        f"border-radius: 4px; padding: 2px 6px; font-size: 11px; font-weight: 500; }}"
        f"QPushButton:hover {{ background: {c['primary-100']}; border-color: {c['primary-500']}; }}"
        f"QPushButton:pressed {{ background: {c['surface-hover']}; }}"
    )
