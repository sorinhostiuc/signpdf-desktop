"""
Tests for src.core.stamp.model — StampConfig data model.
Covers: creation, serialization, deserialization, cloning, edge cases.
"""
import json
import copy
import pytest
from pathlib import Path

from src.core.stamp.model import (
    StampConfig, ContainerConfig, BorderConfig, BackgroundConfig, Padding,
    LogoConfig, TextLineConfig, TextBlockConfig,
    PlacementConfig, FixedPlacement, AutoDetectPlacement,
    HandwrittenConfig,
    DocumentConfig, DocumentStampEntry, SigningConfig,
)


# ── Creation ─────────────────────────────────────────────────────────────────

class TestStampConfigCreation:
    def test_default_creation(self):
        stamp = StampConfig()
        assert stamp.name == "Unnamed Stamp"
        assert stamp.version == 4
        assert stamp.scale == 1.0
        assert stamp.sign_digitally is True
        assert len(stamp.text_lines) == 3

    def test_default_text_lines(self):
        stamp = StampConfig()
        assert stamp.text_lines[0].content == "Digitally signed by"
        assert stamp.text_lines[1].font_weight == "bold"
        assert "{date}" in stamp.text_lines[2].content

    def test_custom_creation(self):
        stamp = StampConfig(
            name="Test Stamp",
            scale=1.5,
            sign_digitally=False,
            text_lines=[TextLineConfig(content="Hello", font_size=12)],
        )
        assert stamp.name == "Test Stamp"
        assert stamp.scale == 1.5
        assert stamp.sign_digitally is False
        assert len(stamp.text_lines) == 1

    def test_nested_config_defaults(self):
        stamp = StampConfig()
        assert stamp.container.padding.top == 6.0
        assert stamp.container.border.enabled is False
        assert stamp.logo.enabled is True
        assert stamp.handwritten.enabled is False
        assert stamp.placement.mode == "fixed"


# ── Serialization ────────────────────────────────────────────────────────────

class TestSerialization:
    def test_to_dict(self, default_stamp):
        d = default_stamp.to_dict()
        assert isinstance(d, dict)
        assert d["name"] == "Unnamed Stamp"
        assert "container" in d
        assert "text_lines" in d
        assert isinstance(d["text_lines"], list)

    def test_to_json(self, default_stamp):
        j = default_stamp.to_json()
        data = json.loads(j)
        assert data["name"] == "Unnamed Stamp"
        assert data["version"] == 4

    def test_to_json_unicode(self):
        """Ensure Romanian diacritics are preserved."""
        stamp = StampConfig(name="Ștampilă țânțar")
        j = stamp.to_json()
        assert "Ștampilă" in j
        assert "\\u" not in j  # ensure_ascii=False

    def test_roundtrip_dict(self, default_stamp):
        d = default_stamp.to_dict()
        restored = StampConfig.from_dict(d)
        assert restored.name == default_stamp.name
        assert restored.scale == default_stamp.scale
        assert len(restored.text_lines) == len(default_stamp.text_lines)
        assert restored.text_lines[0].content == default_stamp.text_lines[0].content

    def test_roundtrip_json(self, default_stamp):
        j = default_stamp.to_json()
        restored = StampConfig.from_json(j)
        assert restored.to_json() == default_stamp.to_json()

    def test_roundtrip_preserves_nested(self):
        stamp = StampConfig(
            container=ContainerConfig(
                border=BorderConfig(enabled=True, color="#FF0000", width=3.0),
                background=BackgroundConfig(color="#00FF00", opacity=0.5),
            ),
            placement=PlacementConfig(
                mode="auto_detect",
                text_match_mode="all_partial",
                text_occurrence_mode="all_valid",
                auto_detect=AutoDetectPlacement(
                    name_variants=["Popescu", "Mihai"],
                    side="left",
                    offset_x=15.0,
                ),
            ),
        )
        restored = StampConfig.from_json(stamp.to_json())
        assert restored.container.border.color == "#FF0000"
        assert restored.container.border.width == 3.0
        assert restored.container.background.opacity == 0.5
        assert restored.placement.mode == "auto_detect"
        assert restored.placement.text_match_mode == "all_partial"
        assert restored.placement.text_occurrence_mode == "all_valid"
        assert restored.placement.auto_detect.name_variants == ["Popescu", "Mihai"]
        assert restored.placement.auto_detect.side == "left"


# ── File I/O ─────────────────────────────────────────────────────────────────

class TestFileIO:
    def test_save_and_load(self, default_stamp, tmp_dir):
        path = tmp_dir / "test_stamp.json"
        default_stamp.save(path)
        assert path.exists()

        loaded = StampConfig.from_file(path)
        assert loaded.name == default_stamp.name

    def test_save_creates_directories(self, default_stamp, tmp_dir):
        path = tmp_dir / "sub" / "dir" / "stamp.json"
        default_stamp.save(path)
        assert path.exists()

    def test_from_file_invalid_path(self):
        with pytest.raises(FileNotFoundError):
            StampConfig.from_file("/nonexistent/stamp.json")

    def test_from_json_invalid(self):
        with pytest.raises(json.JSONDecodeError):
            StampConfig.from_json("not valid json{{{")


# ── Cloning ──────────────────────────────────────────────────────────────────

class TestCloning:
    def test_clone_creates_independent_copy(self, default_stamp):
        clone = default_stamp.clone()
        assert clone.name == default_stamp.name
        clone.name = "Modified"
        assert default_stamp.name != "Modified"

    def test_clone_deep_copies_nested(self, default_stamp):
        clone = default_stamp.clone()
        clone.container.border.color = "#AABBCC"
        assert default_stamp.container.border.color != "#AABBCC"

    def test_clone_deep_copies_lists(self, default_stamp):
        clone = default_stamp.clone()
        clone.text_lines.append(TextLineConfig(content="Extra"))
        assert len(clone.text_lines) == len(default_stamp.text_lines) + 1


# ── from_dict resilience ─────────────────────────────────────────────────────

class TestFromDictResilience:
    def test_extra_keys_ignored(self):
        data = StampConfig().to_dict()
        data["unknown_future_field"] = "some_value"
        data["another_extra"] = 42
        stamp = StampConfig.from_dict(data)
        assert stamp.name == "Unnamed Stamp"

    def test_missing_optional_fields(self):
        """Minimal dict should still work."""
        data = {"name": "Minimal"}
        stamp = StampConfig.from_dict(data)
        assert stamp.name == "Minimal"
        assert stamp.version == 4  # default

    def test_empty_text_lines(self):
        data = StampConfig().to_dict()
        data["text_lines"] = []
        stamp = StampConfig.from_dict(data)
        assert stamp.text_lines == []

    def test_preserves_all_container_fields(self):
        data = StampConfig().to_dict()
        data["container"]["padding"]["top"] = 20.0
        data["container"]["border"]["enabled"] = True
        data["container"]["shadow"]["blur"] = 8.0
        stamp = StampConfig.from_dict(data)
        assert stamp.container.padding.top == 20.0
        assert stamp.container.border.enabled is True
        assert stamp.container.shadow.blur == 8.0


# ── DocumentConfig ───────────────────────────────────────────────────────────

class TestDocumentConfig:
    def test_creation(self, doc_config):
        assert len(doc_config.stamps) == 1
        assert doc_config.stamps[0].enabled is True
        assert doc_config.signing.mode == "visual_only"

    def test_get_primary_stamp_index(self, doc_config):
        idx = doc_config.get_primary_stamp_index()
        assert idx == 0  # first enabled stamp with sign_digitally=True

    def test_get_primary_stamp_none(self):
        doc = DocumentConfig(
            stamps=[
                DocumentStampEntry(
                    stamp_config=StampConfig(sign_digitally=False),
                    enabled=True,
                )
            ]
        )
        assert doc.get_primary_stamp_index() is None

    def test_multiple_stamps(self):
        doc = DocumentConfig(
            stamps=[
                DocumentStampEntry(order=0, enabled=True,
                                   stamp_config=StampConfig(name="A", sign_digitally=False)),
                DocumentStampEntry(order=1, enabled=True,
                                   stamp_config=StampConfig(name="B", sign_digitally=True)),
                DocumentStampEntry(order=2, enabled=False,
                                   stamp_config=StampConfig(name="C", sign_digitally=True)),
            ]
        )
        assert doc.get_primary_stamp_index() == 1  # first enabled + digital

    def test_empty_stamps(self):
        doc = DocumentConfig(stamps=[])
        assert doc.get_primary_stamp_index() is None


# ── SigningConfig ────────────────────────────────────────────────────────────

class TestSigningConfig:
    def test_defaults(self):
        s = SigningConfig()
        assert s.mode == "auto"
        assert s.reason == ""
        assert s.location == ""
        assert s.require_tsa is False
        assert s.pades_profile == "standard"

    def test_modes(self):
        for mode in ("auto", "pkcs11", "p12", "visual_only"):
            s = SigningConfig(mode=mode)
            assert s.mode == mode


# ── HandwrittenConfig ────────────────────────────────────────────────────────

class TestHandwrittenConfig:
    def test_defaults(self):
        hw = HandwrittenConfig()
        assert hw.enabled is False
        assert hw.width == 80.0
        assert hw.position == "above_text"

    def test_positions(self):
        for pos in ("above_text", "below_text", "left", "right", "overlay_center"):
            hw = HandwrittenConfig(position=pos)
            assert hw.position == pos
