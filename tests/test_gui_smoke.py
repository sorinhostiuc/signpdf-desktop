"""GUI smoke tests: app startup, language switching and stylesheet sanity.

These run offscreen (QT_QPA_PLATFORM=offscreen is set by conftest's qapp
usage in CI; locally PySide6 falls back automatically when no display).
They exist because main_window.py is untested otherwise — a regression
here (e.g. the language-switch AttributeError fixed in v10) would only
surface in front of the user.
"""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture()
def main_window(qapp, tmp_path, monkeypatch):
    # Redirect ~/.signpdf to a sandbox so tests never touch real settings
    monkeypatch.setenv("HOME", str(tmp_path))
    from src.gui.main_window import MainWindow

    window = MainWindow()
    yield window
    window.close()


def test_main_window_starts(main_window):
    assert main_window.windowTitle()
    assert main_window.pdf_preview is not None


def test_language_switch_round_trip(main_window):
    """Regression: switching RO<->EN must retranslate without raising."""
    from src.core.i18n import get_language

    start = get_language()
    other = "en" if start == "ro" else "ro"
    main_window._set_language(other)
    assert get_language() == other
    main_window._set_language(start)
    assert get_language() == start


def test_no_uninterpolated_design_tokens_in_stylesheets(main_window):
    """A '{RADIUS' literal in a stylesheet means a token replacement
    landed in a plain (non-f) string."""
    from PySide6.QtWidgets import QWidget

    leaks = [
        (child.objectName() or type(child).__name__)
        for child in main_window.findChildren(QWidget)
        if "{RADIUS" in (child.styleSheet() or "")
    ]
    assert leaks == []


def test_profile_sections_have_no_emoji_icons_and_add_borders_are_solid(main_window):
    section_texts = [label.text() for label in main_window._sp_section_labels]
    assert section_texts == [
        "Identity",
        "Title/Position:",
        "Organization:",
        "Email:",
        "Signing reason:",
        "Logo",
        "Custom fields",
    ]

    add_buttons = main_window.findChildren(
        type(main_window._sp_add_custom_field_btn),
        "ProfileTagAddButton",
    )
    assert add_buttons
    assert "dashed" not in main_window._profile_tag_add_qss()
    assert "solid" in main_window._profile_tag_add_qss()
    assert "dashed" not in main_window._sp_add_custom_field_btn.styleSheet()


def test_profile_logo_thumbnail_matches_adjacent_tag_height(
    main_window, tmp_path,
):
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QLabel
    from src.gui.design_tokens import BTN_H_SECONDARY

    image_path = tmp_path / "valid-logo.png"
    image = QImage(16, 16, QImage.Format.Format_ARGB32)
    image.fill(QColor("#1A3380"))
    assert image.save(str(image_path), "PNG")

    main_window._sp_logos_list.clear()
    main_window._sp_logos_list.addItem(str(image_path))
    main_window._sp_rebuild__sp_logos_list()
    main_window.repaint()
    main_window.windowHandle()

    thumb = main_window.findChild(QLabel, "ProfileLogoThumbnail")
    tag = main_window.findChild(QLabel, "ProfileTagLabel")

    assert thumb is not None
    assert tag is not None
    assert thumb.height() == BTN_H_SECONDARY
    assert f"min-height: {BTN_H_SECONDARY}px" in tag.styleSheet()


def test_digital_signing_controls_share_font_and_zero_padding(main_window):
    controls = [
        main_window._st_pkcs11_cert_id_edit,
        main_window._st_pkcs11_key_id_edit,
        main_window._st_pkcs11_token_label_edit,
        main_window._st_tsa_edit,
        main_window._st_tsa_urls_edit,
        main_window._st_auto_signing_preference_combo,
        main_window._st_pades_profile_combo,
        main_window._st_slot_spin,
    ]

    for control in controls:
        style = control.styleSheet()
        assert "padding: 0;" in style
        assert "font-family:" in style
        assert "font-size:" in style
        assert "Courier" not in style
        assert "monospace" not in style


def test_sig_field_picker_selection(qapp):
    from src.core.pdf_features import SignatureFieldInfo
    from src.gui.dialogs import SigFieldPickerDialog

    dlg = SigFieldPickerDialog(
        None,
        filename="F1102.pdf",
        fields=[
            SignatureFieldInfo(name="ordonator_de_credite", is_filled=False, page=0),
            SignatureFieldInfo(name="contabil_sef", is_filled=False, page=0),
        ],
        preselect="ordonator_de_credite",
    )
    assert dlg.field_list.count() == 3  # 2 fields + invisible fallback entry
    assert dlg.selected_field() == "ordonator_de_credite"
    dlg.field_list.setCurrentRow(2)
    assert dlg.selected_field() == ""  # invisible container signature
    dlg.deleteLater()
