"""
Tests for src.core.validation — Input validation.
Covers: color validation, range checking, stamp validation, document validation,
safe deserialization, error messages.
"""
import pytest
import json
import os

from src.core.validation import (
    ValidationResult, ValidationIssue,
    validate_stamp, validate_document_config,
    safe_stamp_from_dict, safe_stamp_from_json, safe_stamp_from_file,
    _is_valid_hex_color,
)
from src.core.stamp.model import (
    StampConfig, ContainerConfig, BorderConfig, BackgroundConfig, Padding,
    LogoConfig, TextLineConfig, TextBlockConfig,
    PlacementConfig, FixedPlacement, AutoDetectPlacement,
    HandwrittenConfig,
    DocumentConfig, DocumentStampEntry, SigningConfig,
)


# ── Color validation ─────────────────────────────────────────────────────────

class TestColorValidation:
    def test_valid_6_digit(self):
        assert _is_valid_hex_color("#FF0000") is True
        assert _is_valid_hex_color("#1A3380") is True
        assert _is_valid_hex_color("#ffffff") is True

    def test_valid_3_digit(self):
        assert _is_valid_hex_color("#F00") is True
        assert _is_valid_hex_color("#abc") is True

    def test_valid_8_digit_alpha(self):
        assert _is_valid_hex_color("#FF000080") is True
        assert _is_valid_hex_color("#00000033") is True

    def test_invalid_no_hash(self):
        assert _is_valid_hex_color("FF0000") is False

    def test_invalid_wrong_length(self):
        assert _is_valid_hex_color("#FF00") is False
        assert _is_valid_hex_color("#FF0000FF0") is False

    def test_invalid_non_hex(self):
        assert _is_valid_hex_color("#GGHHII") is False
        assert _is_valid_hex_color("#xyz") is False

    def test_empty_string(self):
        assert _is_valid_hex_color("") is False

    def test_color_names(self):
        assert _is_valid_hex_color("red") is False
        assert _is_valid_hex_color("blue") is False


# ── ValidationResult ─────────────────────────────────────────────────────────

class TestValidationResult:
    def test_empty_is_valid(self):
        r = ValidationResult()
        assert r.is_valid is True
        assert len(r.errors) == 0
        assert len(r.warnings) == 0

    def test_warnings_still_valid(self):
        r = ValidationResult()
        r.add_warning("field", "something")
        assert r.is_valid is True
        assert len(r.warnings) == 1

    def test_errors_make_invalid(self):
        r = ValidationResult()
        r.add_error("field", "something bad")
        assert r.is_valid is False
        assert len(r.errors) == 1

    def test_merge(self):
        r1 = ValidationResult()
        r1.add_error("a", "err1")
        r2 = ValidationResult()
        r2.add_warning("b", "warn1")
        r1.merge(r2)
        assert len(r1.issues) == 2

    def test_str_representation(self):
        r = ValidationResult()
        assert "valid" in str(r).lower()
        r.add_error("x", "bad")
        assert "❌" in str(r)


# ── Stamp validation — valid configs ─────────────────────────────────────────

class TestValidStampConfig:
    def test_default_stamp_is_valid(self):
        result = validate_stamp(StampConfig(), check_files=False)
        assert result.is_valid

    def test_full_stamp_is_valid(self, full_stamp):
        result = validate_stamp(full_stamp, check_files=False)
        assert result.is_valid

    def test_minimal_stamp(self):
        stamp = StampConfig(
            name="Min",
            text_lines=[TextLineConfig(content="Test", font_size=8)],
        )
        result = validate_stamp(stamp, check_files=False)
        assert result.is_valid


# ── Stamp validation — invalid configs ───────────────────────────────────────

class TestInvalidStampConfig:
    def test_empty_name(self):
        stamp = StampConfig(name="")
        result = validate_stamp(stamp, check_files=False)
        assert not result.is_valid
        assert any(i.code == "EMPTY_NAME" for i in result.errors)

    def test_whitespace_name(self):
        stamp = StampConfig(name="   ")
        result = validate_stamp(stamp, check_files=False)
        assert not result.is_valid

    def test_scale_too_small(self):
        stamp = StampConfig(scale=0.01)
        result = validate_stamp(stamp, check_files=False)
        assert not result.is_valid
        assert any(i.code == "OUT_OF_RANGE" for i in result.errors)

    def test_scale_too_large(self):
        stamp = StampConfig(scale=10.0)
        result = validate_stamp(stamp, check_files=False)
        assert not result.is_valid

    def test_invalid_border_color(self):
        stamp = StampConfig(
            container=ContainerConfig(
                border=BorderConfig(enabled=True, color="not-a-color"),
            ),
        )
        result = validate_stamp(stamp, check_files=False)
        assert not result.is_valid
        assert any(i.code == "INVALID_COLOR" for i in result.errors)

    def test_invalid_background_color(self):
        stamp = StampConfig(
            container=ContainerConfig(
                background=BackgroundConfig(color="rgb(255,0,0)"),
            ),
        )
        result = validate_stamp(stamp, check_files=False)
        assert not result.is_valid

    def test_negative_padding(self):
        stamp = StampConfig(
            container=ContainerConfig(
                padding=Padding(top=-5),
            ),
        )
        result = validate_stamp(stamp, check_files=False)
        assert not result.is_valid

    def test_border_width_out_of_range(self):
        stamp = StampConfig(
            container=ContainerConfig(
                border=BorderConfig(enabled=True, width=50.0),
            ),
        )
        result = validate_stamp(stamp, check_files=False)
        assert not result.is_valid

    def test_invalid_text_line_color(self):
        stamp = StampConfig(
            text_lines=[TextLineConfig(content="Test", color="invalid")],
        )
        result = validate_stamp(stamp, check_files=False)
        assert not result.is_valid

    def test_font_size_too_small(self):
        stamp = StampConfig(
            text_lines=[TextLineConfig(content="Tiny", font_size=1.0)],
        )
        result = validate_stamp(stamp, check_files=False)
        assert not result.is_valid

    def test_font_size_too_large(self):
        stamp = StampConfig(
            text_lines=[TextLineConfig(content="Huge", font_size=100)],
        )
        result = validate_stamp(stamp, check_files=False)
        assert not result.is_valid

    def test_invalid_opacity(self):
        stamp = StampConfig(
            container=ContainerConfig(
                background=BackgroundConfig(opacity=2.0),
            ),
        )
        result = validate_stamp(stamp, check_files=False)
        assert not result.is_valid


# ── Placement validation ─────────────────────────────────────────────────────

class TestPlacementValidation:
    def test_invalid_anchor(self):
        stamp = StampConfig(
            placement=PlacementConfig(
                mode="fixed",
                fixed=FixedPlacement(anchor="middle-somewhere"),
            ),
        )
        result = validate_stamp(stamp, check_files=False)
        assert not result.is_valid
        assert any(i.code == "INVALID_ANCHOR" for i in result.errors)

    def test_invalid_mode(self):
        stamp = StampConfig(
            placement=PlacementConfig(mode="magic"),
        )
        result = validate_stamp(stamp, check_files=False)
        assert not result.is_valid

    def test_invalid_text_match_mode(self):
        stamp = StampConfig(
            placement=PlacementConfig(text_match_mode="loose_magic"),
        )
        result = validate_stamp(stamp, check_files=False)
        assert not result.is_valid
        assert any(i.code == "INVALID_TEXT_MATCH_MODE" for i in result.errors)

    def test_invalid_text_occurrence_mode(self):
        stamp = StampConfig(
            placement=PlacementConfig(text_occurrence_mode="loose_magic"),
        )
        result = validate_stamp(stamp, check_files=False)
        assert not result.is_valid
        assert any(i.code == "INVALID_TEXT_OCCURRENCE_MODE" for i in result.errors)

    def test_best_match_page_selection_is_valid(self):
        stamp = StampConfig(
            placement=PlacementConfig(page="best_match"),
        )
        result = validate_stamp(stamp, check_files=False)
        assert result.is_valid

    def test_auto_detect_no_variants(self):
        stamp = StampConfig(
            placement=PlacementConfig(
                mode="auto_detect",
                auto_detect=AutoDetectPlacement(name_variants=[]),
            ),
        )
        result = validate_stamp(stamp, check_files=False)
        # This is a warning, not error
        assert any(i.code == "EMPTY_VARIANTS" for i in result.warnings)

    def test_custom_page_no_number(self):
        stamp = StampConfig(
            placement=PlacementConfig(page="custom", page_number=None),
        )
        result = validate_stamp(stamp, check_files=False)
        assert not result.is_valid
        assert any(i.code == "MISSING_PAGE_NUMBER" for i in result.errors)

    def test_custom_page_invalid_number(self):
        stamp = StampConfig(
            placement=PlacementConfig(page="custom", page_number=0),
        )
        result = validate_stamp(stamp, check_files=False)
        assert not result.is_valid

    def test_valid_fixed_placement(self):
        for anchor in ("top-left", "top-center", "top-right",
                       "center-left", "center", "center-right",
                       "bottom-left", "bottom-center", "bottom-right"):
            stamp = StampConfig(
                placement=PlacementConfig(
                    mode="fixed",
                    fixed=FixedPlacement(anchor=anchor),
                ),
            )
            result = validate_stamp(stamp, check_files=False)
            assert result.is_valid, f"Anchor '{anchor}' should be valid"


# ── Handwritten validation ───────────────────────────────────────────────────

class TestHandwrittenValidation:
    def test_enabled_without_path(self):
        stamp = StampConfig(
            handwritten=HandwrittenConfig(enabled=True, image_path=""),
        )
        result = validate_stamp(stamp, check_files=False)
        assert not result.is_valid
        assert any(i.code == "EMPTY_PATH" for i in result.errors)

    def test_enabled_with_nonexistent_file(self):
        stamp = StampConfig(
            handwritten=HandwrittenConfig(
                enabled=True, image_path="/nonexistent/sig.png",
            ),
        )
        result = validate_stamp(stamp, check_files=True)
        assert not result.is_valid
        assert any(i.code == "FILE_NOT_FOUND" for i in result.errors)

    def test_enabled_with_valid_file(self, sample_png):
        stamp = StampConfig(
            handwritten=HandwrittenConfig(
                enabled=True, image_path=sample_png,
            ),
        )
        result = validate_stamp(stamp, check_files=True)
        assert result.is_valid

    def test_disabled_not_validated(self):
        stamp = StampConfig(
            handwritten=HandwrittenConfig(enabled=False, image_path=""),
        )
        result = validate_stamp(stamp, check_files=False)
        assert not any("handwritten" in i.field for i in result.errors)


# ── Logo validation ──────────────────────────────────────────────────────────

class TestLogoValidation:
    def test_enabled_no_source_warning(self):
        stamp = StampConfig(
            logo=LogoConfig(enabled=True, source=""),
        )
        result = validate_stamp(stamp, check_files=False)
        assert any(i.code == "EMPTY_LOGO_SOURCE" for i in result.warnings)

    def test_invalid_position(self):
        stamp = StampConfig(
            logo=LogoConfig(enabled=True, source="x.png", position="diagonal"),
        )
        result = validate_stamp(stamp, check_files=False)
        assert not result.is_valid

    def test_logo_size_out_of_range(self):
        stamp = StampConfig(
            logo=LogoConfig(enabled=True, source="x.png", size=1.0),
        )
        result = validate_stamp(stamp, check_files=False)
        assert not result.is_valid


# ── DocumentConfig validation ────────────────────────────────────────────────

class TestDocumentConfigValidation:
    def test_valid_document(self, doc_config):
        result = validate_document_config(doc_config, check_files=False)
        assert result.is_valid

    def test_no_stamps(self):
        doc = DocumentConfig(stamps=[])
        result = validate_document_config(doc, check_files=False)
        assert not result.is_valid
        assert any(i.code == "NO_STAMPS" for i in result.errors)

    def test_no_active_stamps(self):
        doc = DocumentConfig(
            stamps=[DocumentStampEntry(enabled=False, stamp_config=StampConfig())],
        )
        result = validate_document_config(doc, check_files=False)
        assert any(i.code == "NO_ACTIVE_STAMPS" for i in result.warnings)

    def test_multiple_digital_stamps_warning(self):
        doc = DocumentConfig(
            stamps=[
                DocumentStampEntry(enabled=True, stamp_config=StampConfig(name="A", sign_digitally=True)),
                DocumentStampEntry(enabled=True, stamp_config=StampConfig(name="B", sign_digitally=True)),
            ],
        )
        result = validate_document_config(doc, check_files=False)
        assert any(i.code == "MULTIPLE_DIGITAL" for i in result.warnings)

    def test_p12_mode_no_cert(self):
        doc = DocumentConfig(
            stamps=[DocumentStampEntry(enabled=True, stamp_config=StampConfig())],
            signing=SigningConfig(mode="p12", p12_path=""),
        )
        result = validate_document_config(doc, check_files=False)
        assert not result.is_valid
        assert any(i.code == "EMPTY_P12" for i in result.errors)

    def test_stamp_errors_prefixed(self):
        """Stamp errors should have stamps[N].* prefix."""
        doc = DocumentConfig(
            stamps=[
                DocumentStampEntry(enabled=True, stamp_config=StampConfig(name="")),
            ],
        )
        result = validate_document_config(doc, check_files=False)
        assert any(i.field.startswith("stamps[0].") for i in result.errors)


# ── Safe deserialization ─────────────────────────────────────────────────────

class TestSafeDeserialization:
    def test_safe_from_dict_valid(self, default_stamp):
        stamp, result = safe_stamp_from_dict(default_stamp.to_dict())
        assert stamp is not None
        assert result.is_valid

    def test_safe_from_dict_not_a_dict(self):
        stamp, result = safe_stamp_from_dict("not a dict")
        assert stamp is None
        assert not result.is_valid

    def test_safe_from_json_valid(self, stamp_json):
        stamp, result = safe_stamp_from_json(stamp_json)
        assert stamp is not None

    def test_safe_from_json_invalid(self):
        stamp, result = safe_stamp_from_json("{invalid json")
        assert stamp is None
        assert any(i.code == "JSON_ERROR" for i in result.errors)

    def test_safe_from_file_valid(self, default_stamp, tmp_dir):
        path = str(tmp_dir / "ok.json")
        default_stamp.save(path)
        stamp, result = safe_stamp_from_file(path)
        assert stamp is not None

    def test_safe_from_file_missing(self):
        stamp, result = safe_stamp_from_file("/nonexistent.json")
        assert stamp is None
        assert any(i.code == "FILE_NOT_FOUND" for i in result.errors)

    def test_safe_from_dict_with_bad_values(self):
        data = StampConfig().to_dict()
        data["scale"] = -5.0  # invalid but parseable
        stamp, result = safe_stamp_from_dict(data)
        assert stamp is not None  # creation succeeds
        assert not result.is_valid  # but validation catches it
