import fitz
from PIL import Image
import io
from types import SimpleNamespace

from src.core.signer import (
    SigningEngine,
    _rotate_png_for_page_rotation,
    _signature_field_box_for_visual_rect,
)
from src.core.stamp.model import StampConfig
from src.core.stamp.renderer import StampRenderer
from src.core.stamp.variables import VariableResolver
from src.core.tsa import _compact_signature_appearance_image


def _rotated_page(rotation: int) -> fitz.Page:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.set_rotation(rotation)
    return page


def test_signature_field_box_matches_rotating_widget_dimensions():
    x, y, w, h = 100.0, 100.0, 150.0, 50.0

    expected_sizes = {
        0: (w, h),
        90: (h, w),
        180: (w, h),
        270: (h, w),
    }

    for rotation, expected in expected_sizes.items():
        page = _rotated_page(rotation)
        llx, lly, urx, ury = _signature_field_box_for_visual_rect(
            page, x, y, w, h
        )

        assert (urx - llx, ury - lly) == expected


def test_signature_field_box_matches_page_rotation_widget_anchors():
    x, y, w, h = 100.0, 100.0, 150.0, 50.0

    expected = {
        0: (100.0, 692.0, 250.0, 742.0),
        90: (100.0, 100.0, 150.0, 250.0),
        180: (345.0, 100.0, 495.0, 150.0),
        270: (445.0, 592.0, 495.0, 742.0),
    }

    for rotation, box in expected.items():
        page = _rotated_page(rotation)
        assert _signature_field_box_for_visual_rect(page, x, y, w, h) == box


def test_rotated_png_reports_swapped_point_dimensions_for_quarter_turns():
    png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
        b"\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4"
        b"\x89\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05"
        b"\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
    )

    assert _rotate_png_for_page_rotation(png, 150.0, 50.0, 0)[1:] == (
        150.0,
        50.0,
    )
    assert _rotate_png_for_page_rotation(png, 150.0, 50.0, 90)[1:] == (
        50.0,
        150.0,
    )
    assert _rotate_png_for_page_rotation(png, 150.0, 50.0, 180)[1:] == (
        150.0,
        50.0,
    )
    assert _rotate_png_for_page_rotation(png, 150.0, 50.0, 270)[1:] == (
        50.0,
        150.0,
    )


def test_signature_appearance_uses_compact_216_dpi_render():
    stamp = StampConfig()
    renderer = StampRenderer(stamp, VariableResolver(filename="sample.pdf"), "")
    width, height = renderer._calculate_stamp_bounds()
    engine = SigningEngine(SimpleNamespace(is_connected=False, signer=None))

    png, visual_width, visual_height = engine._render_stamp_to_image(
        stamp, renderer, width, height,
    )

    with Image.open(io.BytesIO(png)) as image:
        assert image.width <= round(visual_width * 3) + 1
        assert image.height <= round(visual_height * 3) + 1


def test_signature_appearance_palette_preserves_alpha():
    source = Image.new("RGBA", (16, 8), (20, 40, 80, 0))
    for x in range(4, 12):
        for y in range(2, 6):
            source.putpixel((x, y), (220, 160, 30, 255))

    compact = _compact_signature_appearance_image(source)

    assert compact.mode == "PA"
    assert compact.getchannel("A").tobytes() == source.getchannel("A").tobytes()
