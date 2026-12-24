"""
SignPDF — Input Validation
Validates StampConfig, DocumentConfig, and related data structures.
Returns structured error/warning lists for UI display.
"""
from __future__ import annotations
import os
import re
import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from pathlib import Path

from .stamp.model import (
    StampConfig, DocumentConfig, DocumentStampEntry,
    ContainerConfig, LogoConfig, TextLineConfig, TextBlockConfig,
    PlacementConfig, HandwrittenConfig, SigningConfig,
    VALID_TEXT_MATCH_MODES, VALID_TEXT_OCCURRENCE_MODES,
)

from .i18n import tr

log = logging.getLogger(__name__)


# ── Validation result ────────────────────────────────────────────────────────

@dataclass
class ValidationIssue:
    """A single validation error or warning."""
    level: str          # "error" or "warning"
    field: str          # dotted path, e.g. "logo.source" or "text_lines[2].font_size"
    message: str        # human-readable localized message
    code: str = ""      # machine-readable code, e.g. "INVALID_COLOR"

    def __str__(self) -> str:
        icon = "❌" if self.level == "error" else "⚠️"
        return f"{icon} [{self.field}] {self.message}"


@dataclass
class ValidationResult:
    """Collection of validation issues."""
    issues: List[ValidationIssue] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        """True if there are no errors (warnings are OK)."""
        return not any(i.level == "error" for i in self.issues)

    @property
    def errors(self) -> List[ValidationIssue]:
        return [i for i in self.issues if i.level == "error"]

    @property
    def warnings(self) -> List[ValidationIssue]:
        return [i for i in self.issues if i.level == "warning"]

    def add_error(self, field: str, message: str, code: str = "") -> None:
        self.issues.append(ValidationIssue("error", field, message, code))

    def add_warning(self, field: str, message: str, code: str = "") -> None:
        self.issues.append(ValidationIssue("warning", field, message, code))

    def merge(self, other: "ValidationResult") -> None:
        self.issues.extend(other.issues)

    def __str__(self) -> str:
        if not self.issues:
            return "✅ Configuration valid"
        return "\n".join(str(i) for i in self.issues)


# ── Color validation ─────────────────────────────────────────────────────────

_HEX_COLOR_RE = re.compile(r'^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$')

def _is_valid_hex_color(color: str) -> bool:
    """Check if string is a valid hex color (#RGB, #RRGGBB, or #RRGGBBAA)."""
    return bool(_HEX_COLOR_RE.match(color))


# ── Range validation helper ──────────────────────────────────────────────────

def _check_range(
    result: ValidationResult,
    field: str,
    value: float,
    min_val: float,
    max_val: float,
    label: str = "",
) -> None:
    """Add error if value is outside [min_val, max_val]."""
    if value < min_val or value > max_val:
        name = label or field
        result.add_error(
            field, tr("val_out_of_range", name=name, value=value, min_val=min_val, max_val=max_val),
            code="OUT_OF_RANGE",
        )


# ── Validators ───────────────────────────────────────────────────────────────

def validate_stamp(stamp: StampConfig, check_files: bool = True) -> ValidationResult:
    """
    Validate a complete StampConfig.

    Args:
        stamp: The stamp configuration to validate.
        check_files: If True, also check that referenced files (logo, handwritten) exist.
    """
    result = ValidationResult()

    # Name
    if not stamp.name or not stamp.name.strip():
        result.add_error("name", tr("val_empty_name"), "EMPTY_NAME")

    # Scale
    _check_range(result, "scale", stamp.scale, 0.1, 5.0, tr("val_scale"))

    # Container
    _validate_container(result, stamp.container)

    # Logo
    _validate_logo(result, stamp.logo, check_files)

    # Handwritten
    _validate_handwritten(result, stamp.handwritten, check_files)

    # Text lines
    _validate_text_lines(result, stamp.text_lines)

    # Text block
    _validate_text_block(result, stamp.text_block)

    # Placement
    _validate_placement(result, stamp.placement)

    return result


def _validate_container(result: ValidationResult, c: ContainerConfig) -> None:
    """Validate container configuration."""
    prefix = "container"

    # Padding
    for side in ("top", "right", "bottom", "left"):
        val = getattr(c.padding, side)
        _check_range(result, f"{prefix}.padding.{side}", val, 0, 100, tr("val_padding", side=side))

    # Background
    if not _is_valid_hex_color(c.background.color):
        result.add_error(
            f"{prefix}.background.color",
            tr("val_bg_color_invalid", color=c.background.color),
            "INVALID_COLOR",
        )
    _check_range(result, f"{prefix}.background.opacity", c.background.opacity, 0.0, 1.0, tr("val_bg_opacity"))

    # Border
    if c.border.enabled:
        if not _is_valid_hex_color(c.border.color):
            result.add_error(
                f"{prefix}.border.color",
                tr("val_border_color_invalid", color=c.border.color),
                "INVALID_COLOR",
            )
        _check_range(result, f"{prefix}.border.width", c.border.width, 0.1, 20.0, tr("val_border_width"))
        _check_range(result, f"{prefix}.border.radius", c.border.radius, 0, 50.0, tr("val_border_radius"))
        _check_range(result, f"{prefix}.border.opacity", c.border.opacity, 0.0, 1.0, tr("val_border_opacity"))

        valid_styles = ("solid", "dashed", "dotted", "double")
        if c.border.style not in valid_styles:
            result.add_warning(
                f"{prefix}.border.style",
                tr("val_border_style_unknown", style=c.border.style, valid=', '.join(valid_styles)),
                "UNKNOWN_STYLE",
            )


def _validate_logo(result: ValidationResult, logo: LogoConfig, check_files: bool) -> None:
    """Validate logo configuration."""
    if not logo.enabled:
        return

    prefix = "logo"
    _check_range(result, f"{prefix}.size", logo.size, 5, 300, tr("val_logo_size"))
    _check_range(result, f"{prefix}.opacity", logo.opacity, 0.0, 1.0, tr("val_logo_opacity"))
    _check_range(result, f"{prefix}.margin", logo.margin, 0, 100, tr("val_logo_margin"))

    valid_positions = ("left", "right", "top", "bottom")
    if logo.position not in valid_positions:
        result.add_error(
            f"{prefix}.position",
            tr("val_logo_position_invalid", position=logo.position, valid=', '.join(valid_positions)),
            "INVALID_POSITION",
        )

    if not logo.source:
        result.add_warning(f"{prefix}.source", tr("val_logo_no_source"), "EMPTY_LOGO_SOURCE")
    elif check_files:
        if os.path.isabs(logo.source) and not os.path.isfile(logo.source):
            result.add_warning(
                f"{prefix}.source",
                tr("val_logo_file_missing", path=logo.source),
                "FILE_NOT_FOUND",
            )


def _validate_handwritten(result: ValidationResult, hw: HandwrittenConfig, check_files: bool) -> None:
    """Validate handwritten signature configuration."""
    if not hw.enabled:
        return

    prefix = "handwritten"
    _check_range(result, f"{prefix}.width", hw.width, 10, 500, tr("val_hw_width"))
    _check_range(result, f"{prefix}.opacity", hw.opacity, 0.0, 1.0, tr("val_hw_opacity"))

    valid_positions = ("above_text", "below_text", "left", "right", "overlay_center")
    if hw.position not in valid_positions:
        result.add_error(
            f"{prefix}.position",
            tr("val_hw_position_invalid", position=hw.position),
            "INVALID_POSITION",
        )

    if not hw.image_path:
        result.add_error(f"{prefix}.image_path", tr("val_hw_no_image"), "EMPTY_PATH")
    elif check_files and not os.path.isfile(hw.image_path):
        result.add_error(
            f"{prefix}.image_path",
            tr("val_hw_file_missing", path=hw.image_path),
            "FILE_NOT_FOUND",
        )


def _validate_text_lines(result: ValidationResult, lines: List[TextLineConfig]) -> None:
    """Validate text lines configuration."""
    if not lines:
        result.add_warning("text_lines", tr("val_no_text_lines"), "EMPTY_TEXT")
        return

    for i, tl in enumerate(lines):
        prefix = f"text_lines[{i}]"

        _check_range(result, f"{prefix}.font_size", tl.font_size, 3, 72, tr("val_font_size_line", n=i+1))
        _check_range(result, f"{prefix}.opacity", tl.opacity, 0.0, 1.0, tr("val_opacity_line", n=i+1))

        if not _is_valid_hex_color(tl.color):
            result.add_error(
                f"{prefix}.color",
                tr("val_color_invalid_line", n=i+1, color=tl.color),
                "INVALID_COLOR",
            )

        valid_weights = ("normal", "bold", "italic", "bolditalic")
        if tl.font_weight not in valid_weights:
            result.add_warning(
                f"{prefix}.font_weight",
                tr("val_font_weight_unknown_line", n=i+1, weight=tl.font_weight),
                "UNKNOWN_WEIGHT",
            )


def _validate_text_block(result: ValidationResult, tb: TextBlockConfig) -> None:
    """Validate text block configuration."""
    _check_range(result, "text_block.line_spacing", tb.line_spacing, 0.5, 5.0, tr("val_line_spacing"))

    valid_alignments = ("left", "center", "right")
    if tb.alignment not in valid_alignments:
        result.add_warning(
            "text_block.alignment",
            tr("val_alignment_unknown", alignment=tb.alignment),
            "UNKNOWN_ALIGNMENT",
        )


def _validate_placement(result: ValidationResult, p: PlacementConfig) -> None:
    """Validate placement configuration."""
    prefix = "placement"

    valid_modes = ("fixed", "auto_detect")
    if p.mode not in valid_modes:
        result.add_error(
            f"{prefix}.mode",
            tr("val_placement_mode_invalid", mode=p.mode),
            "INVALID_MODE",
        )

    valid_pages = ("first", "last", "all", "custom", "custom_selection",
                   "text_pages", "best_match")
    if p.page not in valid_pages:
        result.add_error(
            f"{prefix}.page",
            tr("val_page_selection_invalid", page=p.page),
            "INVALID_PAGE",
        )

    if getattr(p, "text_match_mode", "any_full") not in VALID_TEXT_MATCH_MODES:
        result.add_error(
            f"{prefix}.text_match_mode",
            tr("val_text_match_mode_invalid", mode=p.text_match_mode),
            "INVALID_TEXT_MATCH_MODE",
        )

    if getattr(p, "text_occurrence_mode", "best") not in VALID_TEXT_OCCURRENCE_MODES:
        result.add_error(
            f"{prefix}.text_occurrence_mode",
            tr("val_text_occurrence_mode_invalid", mode=p.text_occurrence_mode),
            "INVALID_TEXT_OCCURRENCE_MODE",
        )

    if p.mode == "fixed":
        valid_anchors = (
            "top-left", "top-center", "top-right",
            "center-left", "center", "center-right",
            "bottom-left", "bottom-center", "bottom-right",
        )
        if p.fixed.anchor not in valid_anchors:
            result.add_error(
                f"{prefix}.fixed.anchor",
                tr("val_anchor_unknown", anchor=p.fixed.anchor),
                "INVALID_ANCHOR",
            )
        _check_range(result, f"{prefix}.fixed.margin_x", p.fixed.margin_x, 0, 500, tr("val_margin_x"))
        _check_range(result, f"{prefix}.fixed.margin_y", p.fixed.margin_y, 0, 500, tr("val_margin_y"))

    elif p.mode == "auto_detect":
        if not p.auto_detect.name_variants:
            result.add_warning(
                f"{prefix}.auto_detect.name_variants",
                tr("val_no_name_variants"),
                "EMPTY_VARIANTS",
            )
        valid_sides = ("right", "left", "top", "bottom")
        if p.auto_detect.side not in valid_sides:
            result.add_error(
                f"{prefix}.auto_detect.side",
                tr("val_side_invalid", side=p.auto_detect.side),
                "INVALID_SIDE",
            )

    if p.page == "custom" and p.page_number is None:
        result.add_error(
            f"{prefix}.page_number",
            tr("val_custom_no_page_number"),
            "MISSING_PAGE_NUMBER",
        )

    if p.page == "custom" and p.page_number is not None and p.page_number < 1:
        result.add_error(
            f"{prefix}.page_number",
            tr("val_page_number_invalid", number=p.page_number),
            "INVALID_PAGE_NUMBER",
        )

    if p.page == "custom_selection" and not p.selected_pages:
        result.add_warning(
            f"{prefix}.selected_pages",
            tr("val_custom_selection_empty"),
            "EMPTY_SELECTION",
        )


# ── Document-level validation ────────────────────────────────────────────────

def validate_document_config(doc: DocumentConfig, check_files: bool = True) -> ValidationResult:
    """Validate a complete DocumentConfig including all stamps."""
    result = ValidationResult()

    if not doc.stamps:
        result.add_error("stamps", tr("val_no_stamps"), "NO_STAMPS")
        return result

    active_stamps = [e for e in doc.stamps if e.enabled]
    if not active_stamps:
        result.add_warning("stamps", tr("val_no_active_stamps"), "NO_ACTIVE_STAMPS")

    digital_stamps = [e for e in active_stamps if e.stamp_config.sign_digitally]
    if len(digital_stamps) > 1:
        result.add_warning(
            "stamps",
            tr("val_multiple_digital", count=len(digital_stamps)),
            "MULTIPLE_DIGITAL",
        )

    for i, entry in enumerate(doc.stamps):
        stamp_result = validate_stamp(entry.stamp_config, check_files)
        for issue in stamp_result.issues:
            issue.field = f"stamps[{i}].{issue.field}"
        result.merge(stamp_result)

    # Signing config
    _validate_signing(result, doc.signing, check_files)

    return result


def _validate_signing(result: ValidationResult, s: SigningConfig, check_files: bool) -> None:
    """Validate signing configuration."""
    prefix = "signing"

    valid_modes = ("auto", "pkcs11", "p12", "visual_only")
    if s.mode not in valid_modes:
        result.add_error(f"{prefix}.mode", tr("val_signing_mode_unknown", mode=s.mode), "INVALID_MODE")

    if s.mode == "p12":
        if not s.p12_path:
            result.add_error(
                f"{prefix}.p12_path",
                tr("val_p12_no_cert"),
                "EMPTY_P12",
            )
        elif check_files and not os.path.isfile(s.p12_path):
            result.add_error(
                f"{prefix}.p12_path",
                tr("val_p12_file_missing", path=s.p12_path),
                "FILE_NOT_FOUND",
            )


# ── Safe deserialization ─────────────────────────────────────────────────────

def safe_stamp_from_dict(data: dict) -> Tuple[Optional[StampConfig], ValidationResult]:
    """
    Attempt to create a StampConfig from a dict, catching construction errors.
    Returns (stamp_or_none, validation_result).
    """
    result = ValidationResult()

    if not isinstance(data, dict):
        result.add_error("", tr("val_not_a_dict"), "NOT_A_DICT")
        return None, result

    try:
        stamp = StampConfig.from_dict(data)
    except TypeError as e:
        result.add_error("", tr("val_type_error", error=str(e)), "TYPE_ERROR")
        return None, result
    except (KeyError, ValueError) as e:
        result.add_error("", tr("val_parse_error", error=str(e)), "PARSE_ERROR")
        return None, result
    except Exception as e:
        result.add_error("", tr("val_unexpected_error", error=str(e)), "UNEXPECTED_ERROR")
        return None, result

    validation = validate_stamp(stamp, check_files=False)
    result.merge(validation)

    return stamp, result


def safe_stamp_from_json(json_str: str) -> Tuple[Optional[StampConfig], ValidationResult]:
    """
    Attempt to create a StampConfig from JSON string, catching all errors.
    """
    import json
    result = ValidationResult()

    try:
        data = json.loads(json_str)
    except json.JSONDecodeError as e:
        result.add_error("", tr("val_json_invalid", error=str(e)), "JSON_ERROR")
        return None, result

    return safe_stamp_from_dict(data)


def safe_stamp_from_file(path: str) -> Tuple[Optional[StampConfig], ValidationResult]:
    """
    Attempt to load a StampConfig from a JSON file, catching all errors.
    """
    result = ValidationResult()

    if not os.path.isfile(path):
        result.add_error("", tr("val_file_not_found", path=path), "FILE_NOT_FOUND")
        return None, result

    try:
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()
    except (IOError, OSError) as e:
        result.add_error("", tr("val_io_error", error=str(e)), "IO_ERROR")
        return None, result

    return safe_stamp_from_json(content)
