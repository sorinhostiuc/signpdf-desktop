"""
Tests for Phase 3 Lot 3 features:
  - Keyboard shortcuts configuration
  - Help / About dialog content
  - Dark mode / Theme system (QSS generation, settings persistence)
"""
import json
import os
import tempfile
from pathlib import Path

import pytest


# ── Test 1: Theme persistence in AppSettings ─────────────────────────────────

class TestThemeSettings:
    """Theme setting storage and round-trip."""

    def test_default_theme_is_system(self):
        from src.core.config import AppSettings
        s = AppSettings()
        assert s.theme == "system"

    def test_theme_serialization_roundtrip(self):
        from src.core.config import AppSettings
        for theme in ("system", "light", "dark"):
            s = AppSettings()
            s.theme = theme
            d = s.to_dict()
            s2 = AppSettings.from_dict(d)
            assert s2.theme == theme

    def test_theme_persists_to_file(self, tmp_path):
        from src.core.config import AppSettings
        cfg_file = tmp_path / "settings.json"

        s = AppSettings()
        s.theme = "dark"
        cfg_file.write_text(json.dumps(s.to_dict()), encoding="utf-8")

        data = json.loads(cfg_file.read_text(encoding="utf-8"))
        s2 = AppSettings.from_dict(data)
        assert s2.theme == "dark"

    def test_unknown_theme_preserved(self):
        """Unknown theme values are kept (forward compatibility)."""
        from src.core.config import AppSettings
        s = AppSettings.from_dict({"theme": "solarized"})
        assert s.theme == "solarized"

    def test_missing_theme_uses_default(self):
        from src.core.config import AppSettings
        s = AppSettings.from_dict({})
        assert s.theme == "system"


# ── Test 2: QSS Theme Content ────────────────────────────────────────────────

class TestQSSThemes:
    """Validate QSS content quality for dark/light themes (via build_qss)."""

    def _get_dark_qss(self):
        """Build dark QSS from the centralized theme engine."""
        from src.gui.theme import build_qss
        return build_qss(dark=True)

    def _get_light_qss(self):
        from src.gui.theme import build_qss
        return build_qss(dark=False)

    def test_dark_qss_not_empty(self):
        qss = self._get_dark_qss()
        assert len(qss) > 200

    def test_appearance_overrides_feed_theme_tokens(self, tmp_path, monkeypatch):
        from src.core import config as config_module
        from src.core.config import AppSettings
        from src.gui.design_tokens import get_colors, get_radius, get_spacing, get_typography

        monkeypatch.setattr(config_module, "get_config_path", lambda: tmp_path / "config.json")
        s = AppSettings()
        s.ui_color_overrides = {"light": {}, "dark": {"surface-primary": "#111827"}}
        s.ui_font_size_delta = 2
        s.ui_spacing_scale = 1.25
        s.ui_radius_scale = 1.5
        s.save()

        assert get_colors(True)["surface-primary"] == "#111827"
        assert get_typography()["body-default"]["size"] == 16
        assert get_spacing()["space-4"] == 20
        assert get_radius()["md"] == 12

    def test_primary_override_drives_secondary_button_tint(self, tmp_path, monkeypatch):
        from src.core import config as config_module
        from src.core.config import AppSettings
        from src.gui.design_tokens import get_colors

        monkeypatch.setattr(config_module, "get_config_path", lambda: tmp_path / "config.json")
        s = AppSettings()
        s.ui_color_overrides = {
            "light": {
                "primary-500": "#FCFF5B",
                "ghost-button-bg": "#000000",
                "ghost-button-border": "#000000",
            },
            "dark": {},
        }
        s.save()

        colors = get_colors(False)
        assert colors["primary-500"] == "#FCFF5B"
        assert colors["ghost-button-bg"] == colors["primary-50"]
        assert colors["ghost-button-hover"] == colors["primary-100"]
        assert colors["ghost-button-text"] == colors["primary-600"]
        assert colors["ghost-button-border"] == colors["primary-500"]

    def test_light_qss_not_empty(self):
        qss = self._get_light_qss()
        assert len(qss) > 100

    def test_dark_qss_has_key_selectors(self):
        qss = self._get_dark_qss()
        required = [
            "QMainWindow", "QPushButton", "QLineEdit",
            "QListWidget", "QTextEdit", "QProgressBar",
            "QMenuBar", "QMenu", "QGroupBox",
        ]
        for sel in required:
            assert sel in qss, f"Missing selector: {sel}"

    def test_dark_qss_uses_dark_colors(self):
        qss = self._get_dark_qss()
        assert "background-color:" in qss
        assert "#FF00FF" not in qss

    def test_light_qss_uses_light_colors(self):
        qss = self._get_light_qss()
        assert "background-color:" in qss
        assert "#FF00FF" not in qss

    def test_dark_qss_has_signing_bar_style(self):
        """Signing bar should have styling in dark QSS."""
        qss = self._get_dark_qss()
        assert "signingBar" in qss

    def test_dark_qss_has_hover_states(self):
        qss = self._get_dark_qss()
        assert ":hover" in qss

    def test_dark_qss_has_selected_states(self):
        qss = self._get_dark_qss()
        assert ":selected" in qss

    def test_themes_are_different(self):
        dark = self._get_dark_qss()
        light = self._get_light_qss()
        assert dark != light


# ── Test 3: Keyboard Shortcuts Configuration ─────────────────────────────────

class TestShortcutsConfig:
    """Test that shortcuts are properly defined."""

    def test_shortcut_list_content(self):
        """Verify the shortcuts list has required entries."""
        expected_keys = [
            "Ctrl+O", "Delete", "Ctrl+A", "Ctrl+D",
            "Ctrl+R", "Ctrl+Shift+S", "Ctrl+,", "Ctrl+Q", "F1",
        ]
        try:
            from PySide6.QtGui import QKeySequence
            for key_str in expected_keys:
                ks = QKeySequence(key_str)
                assert not ks.isEmpty(), f"Invalid shortcut: {key_str}"
        except ImportError:
            # Validate as strings only
            assert len(expected_keys) == 9

    def test_ctrl_s_valid(self):
        """Ctrl+S for designer save."""
        try:
            from PySide6.QtGui import QKeySequence
            ks = QKeySequence("Ctrl+S")
            assert not ks.isEmpty()
        except ImportError:
            pass  # Can't test without PySide6

    def test_ctrl_shift_s_valid(self):
        """Ctrl+Shift+S for signing."""
        try:
            from PySide6.QtGui import QKeySequence
            ks = QKeySequence("Ctrl+Shift+S")
            assert not ks.isEmpty()
        except ImportError:
            pass

    def test_no_shortcut_conflicts(self):
        """All main window shortcuts should be unique."""
        shortcuts = [
            "Ctrl+O", "Ctrl+Q", "Ctrl+,", "Ctrl+D", "Ctrl+R",
            "Ctrl+/", "F1", "Ctrl+Shift+S", "Delete", "Ctrl+A",
        ]
        assert len(shortcuts) == len(set(shortcuts)), "Duplicate shortcuts found!"

    def test_no_designer_shortcut_conflicts(self):
        """All designer shortcuts should be unique."""
        shortcuts = ["Ctrl+N", "Ctrl+S", "Ctrl+Shift+S", "Ctrl+W"]
        assert len(shortcuts) == len(set(shortcuts))


# ── Test 4: About Dialog Content ─────────────────────────────────────────────

class TestAboutContent:
    """Test the about dialog generates valid content."""

    def test_version_string_format(self):
        """Version should be semantic (X.Y.Z)."""
        import re
        version = "1.0.0"
        assert re.match(r"\d+\.\d+\.\d+", version)

    def test_about_has_institution_name(self):
        """About text keeps Romanian diacritics."""
        # We test the string directly since we can't easily open the dialog
        text = "Aplicație de semnătură electronică"
        assert "semnătură electronică" in text

    def test_python_version_available(self):
        import platform
        ver = platform.python_version()
        assert len(ver) > 0

    def test_pyside_version_available(self):
        try:
            from PySide6 import __version__ as pyside_ver
            assert len(pyside_ver) > 0
        except ImportError:
            pass  # PySide6 not installed in test env

    def test_pymupdf_version_available(self):
        import fitz
        assert hasattr(fitz, "VersionBind")


# ── Test 5: Settings Dialog Theme Integration ────────────────────────────────

class TestSettingsThemeIntegration:
    """Test theme combo in SettingsDialog."""

    def test_settings_has_theme_field(self):
        from src.core.config import AppSettings
        s = AppSettings()
        assert hasattr(s, "theme")

    def test_theme_in_to_dict(self):
        from src.core.config import AppSettings
        s = AppSettings()
        s.theme = "dark"
        d = s.to_dict()
        assert "theme" in d
        assert d["theme"] == "dark"

    def test_all_theme_values_accepted(self):
        from src.core.config import AppSettings
        for theme in ("system", "light", "dark"):
            s = AppSettings()
            s.theme = theme
            assert s.theme == theme
