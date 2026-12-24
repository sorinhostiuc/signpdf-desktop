"""
Tests for src.core.config — Application settings, presets, and stamp I/O.
Covers: AppSettings roundtrip, builtin presets, user stamp save/load.
"""
import json
import os
import pytest
from pathlib import Path
from unittest.mock import patch

from src.core.config import (
    AppSettings, get_builtin_presets, load_user_stamps, save_user_stamp,
)
from src.core.stamp.model import StampConfig, TextLineConfig


# ── AppSettings ──────────────────────────────────────────────────────────────

class TestAppSettings:
    def test_default_creation(self):
        s = AppSettings()
        assert s.tsa_url == "http://timestamp.digicert.com"
        assert s.theme == "system"
        assert s.language == "en"
        assert s.signing_mode == "auto"
        assert s.auto_signing_preference == "token_first"
        assert s.pkcs11_cert_label == ""
        assert s.pkcs11_cert_id_hex == ""
        assert s.qualified_signing_enabled is False
        assert s.qualified_require_tsa is True
        assert s.pades_profile == "standard"
        assert s.manual_output_mode == "overwrite"
        assert s.app_icon_color == "blue"

    def test_to_dict(self):
        s = AppSettings()
        d = s.to_dict()
        assert isinstance(d, dict)
        assert "pkcs11_lib" in d
        assert "pkcs11_cert_label" in d
        assert "pkcs11_cert_id_hex" in d
        assert "name_variants" in d
        assert d["signing_mode"] == "auto"
        assert d["auto_signing_preference"] == "token_first"
        assert "ui_color_overrides" in d
        assert "ui_spacing_scale" in d
        assert d["pades_profile"] == "standard"
        assert d["qualified_signing_enabled"] is False
        assert d["qualified_require_tsa"] is True
        assert d["manual_output_mode"] == "overwrite"
        assert "manual_output_suffix" not in d
        assert d["app_icon_color"] == "blue"

    def test_from_dict(self):
        d = {
            "tsa_url": "http://custom.tsa",
            "theme": "dark",
            "signing_mode": "p12",
        }
        s = AppSettings.from_dict(d)
        assert s.tsa_url == "http://custom.tsa"
        assert s.theme == "dark"
        assert s.signing_mode == "p12"

    def test_from_dict_ignores_unknown_keys(self):
        d = {"unknown_key": "value", "theme": "light"}
        s = AppSettings.from_dict(d)
        assert s.theme == "light"
        assert not hasattr(s, "unknown_key")

    def test_roundtrip(self):
        s = AppSettings()
        s.theme = "dark"
        s.signing_mode = "pkcs11"
        s.auto_signing_preference = "p12_first"
        s.p12_path = "/some/cert.p12"
        s.pkcs11_cert_label = "Signing cert"
        s.pkcs11_key_label = "Signing key"
        s.pkcs11_cert_id_hex = "A1B2"
        s.ui_color_overrides = {"light": {}, "dark": {"surface-primary": "#111827"}}
        s.ui_font_family = "Arial"
        s.ui_font_size_delta = 1
        s.ui_spacing_scale = 1.15
        s.ui_radius_scale = 0.9
        s.pades_profile = "ltv_required"
        s.qualified_signing_enabled = True
        s.qualified_require_ltv = True
        s.manual_output_mode = "suffix"
        s.app_icon_color = "orange"
        d = s.to_dict()
        restored = AppSettings.from_dict(d)
        assert restored.theme == "dark"
        assert restored.signing_mode == "pkcs11"
        assert restored.auto_signing_preference == "p12_first"
        assert restored.p12_path == "/some/cert.p12"
        assert restored.pkcs11_cert_label == "Signing cert"
        assert restored.pkcs11_key_label == "Signing key"
        assert restored.pkcs11_cert_id_hex == "A1B2"
        assert restored.ui_color_overrides["dark"]["surface-primary"] == "#111827"
        assert restored.ui_font_family == "Arial"
        assert restored.ui_font_size_delta == 1
        assert restored.ui_spacing_scale == 1.15
        assert restored.ui_radius_scale == 0.9
        assert restored.pades_profile == "ltv_required"
        assert restored.qualified_signing_enabled is True
        assert restored.qualified_require_ltv is True
        assert restored.manual_output_mode == "suffix"
        assert not hasattr(restored, "manual_output_suffix")
        assert restored.app_icon_color == "orange"

    def test_save_and_load(self, tmp_dir):
        """Test file persistence with mocked config path."""
        config_path = tmp_dir / "config.json"

        with patch("src.core.config.get_config_path", return_value=config_path):
            s = AppSettings()
            s.theme = "dark"
            s.output_dir = "/tmp/output"
            s.manual_output_mode = "suffix"
            s.save()

            assert config_path.exists()

            loaded = AppSettings.load()
            assert loaded.theme == "dark"
            assert loaded.output_dir == "/tmp/output"
            assert loaded.manual_output_mode == "suffix"
            assert not hasattr(loaded, "manual_output_suffix")

    def test_load_missing_file(self, tmp_dir):
        config_path = tmp_dir / "nonexistent.json"
        with patch("src.core.config.get_config_path", return_value=config_path):
            s = AppSettings.load()
            # Should return defaults
            assert s.theme == "system"

    def test_load_corrupt_file(self, tmp_dir):
        config_path = tmp_dir / "config.json"
        config_path.write_text("{invalid json")
        with patch("src.core.config.get_config_path", return_value=config_path):
            s = AppSettings.load()
            assert s.theme == "system"  # fallback to defaults


# ── Built-in presets ─────────────────────────────────────────────────────────

class TestBuiltinPresets:
    def test_has_presets(self):
        presets = get_builtin_presets()
        assert len(presets) >= 4

    def test_preset_names(self):
        presets = get_builtin_presets()
        expected = ["Standard", "Transparent", "Official", "Compact", "Minimal"]
        for name in expected:
            assert name in presets, f"Missing preset: {name}"

    def test_oficial_has_text_lines(self):
        presets = get_builtin_presets()
        oficial = presets["Official"]
        assert len(oficial.text_lines) > 0

    def test_minimal_no_logo(self):
        presets = get_builtin_presets()
        minimal = presets["Minimal"]
        assert minimal.logo.enabled is False

    def test_transparent_auto_detect(self):
        presets = get_builtin_presets()
        transp = presets["Transparent"]
        assert transp.placement.mode == "auto_detect"

    def test_all_presets_have_text_lines(self):
        presets = get_builtin_presets()
        for name, stamp in presets.items():
            assert len(stamp.text_lines) > 0, f"Preset '{name}' has no text lines"

    def test_presets_are_valid(self):
        """All built-in presets should pass validation."""
        from src.core.validation import validate_stamp
        presets = get_builtin_presets()
        for name, stamp in presets.items():
            result = validate_stamp(stamp, check_files=False)
            assert result.is_valid, f"Preset '{name}' is invalid: {result}"


# ── User stamps I/O ──────────────────────────────────────────────────────────

class TestUserStamps:
    def test_save_and_load(self, tmp_dir):
        stamps_dir = tmp_dir / "stamps"
        stamps_dir.mkdir()

        with patch("src.core.config.get_stamps_dir", return_value=stamps_dir):
            stamp = StampConfig(name="My Custom Stamp")
            save_user_stamp(stamp)

            loaded = load_user_stamps()
            assert "My Custom Stamp" in loaded
            assert loaded["My Custom Stamp"].name == "My Custom Stamp"

    def test_save_sanitizes_filename(self, tmp_dir):
        stamps_dir = tmp_dir / "stamps"
        stamps_dir.mkdir()

        with patch("src.core.config.get_stamps_dir", return_value=stamps_dir):
            stamp = StampConfig(name="Stamp/With:Bad*Chars")
            save_user_stamp(stamp)

            files = list(stamps_dir.glob("*.json"))
            assert len(files) == 1
            # Filename should have bad chars replaced with _
            assert "/" not in files[0].name
            assert ":" not in files[0].name

    def test_load_empty_directory(self, tmp_dir):
        stamps_dir = tmp_dir / "stamps"
        stamps_dir.mkdir()

        with patch("src.core.config.get_stamps_dir", return_value=stamps_dir):
            loaded = load_user_stamps()
            assert loaded == {}

    def test_load_ignores_corrupt_files(self, tmp_dir):
        stamps_dir = tmp_dir / "stamps"
        stamps_dir.mkdir()
        # Write corrupt JSON
        (stamps_dir / "bad.json").write_text("{invalid")
        # Write valid JSON
        valid_stamp = StampConfig(name="Good Stamp")
        valid_stamp.save(stamps_dir / "good.json")

        with patch("src.core.config.get_stamps_dir", return_value=stamps_dir):
            loaded = load_user_stamps()
            assert "Good Stamp" in loaded
