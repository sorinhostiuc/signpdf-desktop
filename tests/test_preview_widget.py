"""
Tests for PDF Preview Widget (interactive stamp placement).
Tests cover:
  - PDFPreviewWidget creation and lifecycle
  - PDF loading and page navigation
  - Stamp position calculation (fixed + auto_detect)
  - Override coordinates propagation to signer
  - PlacementConfig override serialization
  - Coordinate conversion pixel ↔ PDF
"""
import os
import json
import pytest
import fitz  # PyMuPDF

from src.core.stamp.model import (
    StampConfig, PlacementConfig, FixedPlacement, AutoDetectPlacement,
    DocumentConfig, DocumentStampEntry, SigningConfig,
)
from src.core.stamp.renderer import StampRenderer
from src.core.stamp.variables import VariableResolver


# ── Fixtures ─────────────────────────────────────────────────────────────────

@pytest.fixture
def sample_pdf(tmp_path):
    """Creează un PDF simplu cu 3 pagini pentru teste."""
    path = tmp_path / "test_doc.pdf"
    doc = fitz.open()
    for i in range(3):
        page = doc.new_page(width=595, height=842)
        tw = fitz.TextWriter(page.rect)
        font = fitz.Font("helv")
        tw.append((50, 100), f"Pagina {i + 1}", fontsize=12, font=font)
        tw.append((50, 750), "Prof.Univ.Dr. Popescu Andrei-Mihai", fontsize=10, font=font)
        page.write_text(writers=tw)
    doc.save(str(path))
    doc.close()
    return str(path)


@pytest.fixture
def basic_stamp():
    """StampConfig de bază cu plasament fix."""
    return StampConfig(
        name="Test Stamp",
        placement=PlacementConfig(
            mode="fixed",
            fixed=FixedPlacement(anchor="bottom-right", margin_x=30, margin_y=12),
        ),
    )


@pytest.fixture
def autodetect_stamp():
    """StampConfig cu auto_detect placement."""
    return StampConfig(
        name="Auto Stamp",
        placement=PlacementConfig(
            mode="auto_detect",
            auto_detect=AutoDetectPlacement(
                name_variants=["Popescu Andrei-Mihai"],
                side="right",
                offset_x=10,
                offset_y=0,
            ),
        ),
    )


# ── Test PlacementConfig override ─────────────────────────────────────────────

class TestPlacementOverride:
    """Teste pentru câmpurile override_x/override_y din PlacementConfig."""

    def test_override_defaults_to_none(self):
        """Override-urile sunt None implicit."""
        pc = PlacementConfig()
        assert pc.override_x is None
        assert pc.override_y is None

    def test_override_set_values(self):
        """Override-urile pot fi setate."""
        pc = PlacementConfig()
        pc.override_x = 100.5
        pc.override_y = 200.3
        assert pc.override_x == 100.5
        assert pc.override_y == 200.3

    def test_override_reset_to_none(self):
        """Override-urile pot fi resetate la None."""
        pc = PlacementConfig()
        pc.override_x = 100.0
        pc.override_y = 200.0
        pc.override_x = None
        pc.override_y = None
        assert pc.override_x is None
        assert pc.override_y is None

    def test_stamp_config_serialization_with_override(self):
        """StampConfig cu override se serializează/deserializează corect."""
        stamp = StampConfig(name="Override Test")
        stamp.placement.override_x = 150.0
        stamp.placement.override_y = 300.0

        json_str = stamp.to_json()
        data = json.loads(json_str)

        assert data["placement"]["override_x"] == 150.0
        assert data["placement"]["override_y"] == 300.0

        # Deserializare
        restored = StampConfig.from_json(json_str)
        assert restored.placement.override_x == 150.0
        assert restored.placement.override_y == 300.0

    def test_stamp_config_serialization_without_override(self):
        """StampConfig fără override se serializează cu None."""
        stamp = StampConfig(name="No Override")
        json_str = stamp.to_json()
        data = json.loads(json_str)

        assert data["placement"]["override_x"] is None
        assert data["placement"]["override_y"] is None

        restored = StampConfig.from_json(json_str)
        assert restored.placement.override_x is None
        assert restored.placement.override_y is None

    def test_clone_preserves_override(self):
        """Clone-ul StampConfig păstrează override-urile."""
        stamp = StampConfig(name="Clone Test")
        stamp.placement.override_x = 42.0
        stamp.placement.override_y = 84.0

        cloned = stamp.clone()
        assert cloned.placement.override_x == 42.0
        assert cloned.placement.override_y == 84.0

        # Modificarea clonei nu afectează originalul
        cloned.placement.override_x = 999.0
        assert stamp.placement.override_x == 42.0

    def test_backward_compat_missing_override(self):
        """JSON vechi (fără override) se deserializează cu None."""
        old_json = {
            "name": "Old Stamp",
            "placement": {
                "mode": "fixed",
                "fixed": {"anchor": "bottom-right", "margin_x": 30, "margin_y": 12},
                "auto_detect": {},
                "page": "first",
                "page_number": None,
            },
        }
        stamp = StampConfig.from_dict(old_json)
        assert stamp.placement.override_x is None
        assert stamp.placement.override_y is None


# ── Test Signer Override ──────────────────────────────────────────────────────

class TestSignerOverride:
    """Teste pentru respectarea override-ului de către signer."""

    def test_calculate_position_uses_override(self, basic_stamp, sample_pdf):
        """_calculate_position returnează override când este setat."""
        from src.core.signer import _calculate_position

        basic_stamp.placement.override_x = 123.4
        basic_stamp.placement.override_y = 567.8

        doc = fitz.open(sample_pdf)
        page = doc[0]
        renderer = StampRenderer(
            basic_stamp,
            VariableResolver(extra_vars={"name": "Test"}, filename="test.pdf"),
        )
        sw, sh = renderer._calculate_stamp_bounds()

        _, x, y, _fallback = _calculate_position(basic_stamp, page, sample_pdf, sw, sh)
        doc.close()

        assert x == 123.4
        assert y == 567.8

    def test_calculate_position_ignores_none_override(self, basic_stamp, sample_pdf):
        """Când override e None, se folosește calculul normal."""
        from src.core.signer import _calculate_position

        assert basic_stamp.placement.override_x is None

        doc = fitz.open(sample_pdf)
        page = doc[0]
        renderer = StampRenderer(
            basic_stamp,
            VariableResolver(extra_vars={"name": "Test"}, filename="test.pdf"),
        )
        sw, sh = renderer._calculate_stamp_bounds()

        _, x, y, _fallback = _calculate_position(basic_stamp, page, sample_pdf, sw, sh)
        doc.close()

        # bottom-right cu margin_x=30, margin_y=12
        expected_x = 595 - sw - 30
        expected_y = 842 - sh - 12
        assert abs(x - expected_x) < 0.1
        assert abs(y - expected_y) < 0.1

    def test_override_partial_not_used(self, basic_stamp, sample_pdf):
        """Doar dacă ambele override sunt setate se folosesc."""
        from src.core.signer import _calculate_position

        basic_stamp.placement.override_x = 100.0
        # override_y rămâne None

        doc = fitz.open(sample_pdf)
        page = doc[0]
        renderer = StampRenderer(
            basic_stamp,
            VariableResolver(extra_vars={"name": "Test"}, filename="test.pdf"),
        )
        sw, sh = renderer._calculate_stamp_bounds()

        _, x, y, _fallback = _calculate_position(basic_stamp, page, sample_pdf, sw, sh)
        doc.close()

        # Nu trebuie să fie 100.0 — override parțial e ignorat
        expected_x = 595 - sw - 30
        assert abs(x - expected_x) < 0.1


# ── Test Stamp Position Calculation ───────────────────────────────────────────

class TestStampPositionCalculation:
    """Teste pentru calculul pozițiilor din diverse configurații."""

    def test_fixed_top_left(self, sample_pdf):
        """Plasament fix top-left."""
        from src.core.signer import _calculate_position

        stamp = StampConfig(
            name="TL",
            placement=PlacementConfig(
                mode="fixed",
                fixed=FixedPlacement(anchor="top-left", margin_x=20, margin_y=15),
            ),
        )
        doc = fitz.open(sample_pdf)
        renderer = StampRenderer(
            stamp, VariableResolver(extra_vars={"name": "Test"}, filename="t.pdf"),
        )
        sw, sh = renderer._calculate_stamp_bounds()
        _, x, y, _fallback = _calculate_position(stamp, doc[0], sample_pdf, sw, sh)
        doc.close()

        assert abs(x - 20) < 0.1
        assert abs(y - 15) < 0.1

    def test_fixed_center(self, sample_pdf):
        """Plasament fix center."""
        from src.core.signer import _calculate_position

        stamp = StampConfig(
            name="C",
            placement=PlacementConfig(
                mode="fixed",
                fixed=FixedPlacement(anchor="center", margin_x=0, margin_y=0),
            ),
        )
        doc = fitz.open(sample_pdf)
        renderer = StampRenderer(
            stamp, VariableResolver(extra_vars={"name": "Test"}, filename="t.pdf"),
        )
        sw, sh = renderer._calculate_stamp_bounds()
        _, x, y, _fallback = _calculate_position(stamp, doc[0], sample_pdf, sw, sh)
        doc.close()

        expected_x = (595 - sw) / 2
        expected_y = (842 - sh) / 2
        assert abs(x - expected_x) < 0.1
        assert abs(y - expected_y) < 0.1

    def test_get_target_pages_first(self):
        """Pagina 'first' returnează [0]."""
        from src.core.signer import _get_target_pages
        stamp = StampConfig(
            placement=PlacementConfig(page="first"),
        )
        assert _get_target_pages(stamp, 5) == [0]

    def test_get_target_pages_last(self):
        """Pagina 'last' returnează [total-1]."""
        from src.core.signer import _get_target_pages
        stamp = StampConfig(
            placement=PlacementConfig(page="last"),
        )
        assert _get_target_pages(stamp, 5) == [4]

    def test_get_target_pages_all(self):
        """Pagina 'all' returnează toate."""
        from src.core.signer import _get_target_pages
        stamp = StampConfig(
            placement=PlacementConfig(page="all"),
        )
        assert _get_target_pages(stamp, 3) == [0, 1, 2]

    def test_get_target_pages_custom(self):
        """Pagina 'custom' cu page_number=2 returnează [1]."""
        from src.core.signer import _get_target_pages
        stamp = StampConfig(
            placement=PlacementConfig(page="custom", page_number=2),
        )
        assert _get_target_pages(stamp, 5) == [1]


# ── Test PDFPreviewWidget (unit, fără GUI) ────────────────────────────────────

class TestPreviewCoordinates:
    """Teste pentru logica de conversie coordonate din PDFPreviewWidget."""

    def test_pixel_to_pdf_identity_at_zoom_1(self):
        """La zoom=1 și offset=0, pixel == PDF point."""
        from src.gui.pdf_preview_widget import PDFPreviewWidget
        w = PDFPreviewWidget.__new__(PDFPreviewWidget)
        w._zoom = 1.0
        w._render_offset_x = 0
        w._render_offset_y = 0
        pdf_x, pdf_y = w._pixel_to_pdf(100, 200)
        assert abs(pdf_x - 100.0) < 0.01
        assert abs(pdf_y - 200.0) < 0.01

    def test_pixel_to_pdf_with_zoom(self):
        """La zoom=2, pixelul 200 = PDF 100."""
        from src.gui.pdf_preview_widget import PDFPreviewWidget
        w = PDFPreviewWidget.__new__(PDFPreviewWidget)
        w._zoom = 2.0
        w._render_offset_x = 0
        w._render_offset_y = 0
        pdf_x, pdf_y = w._pixel_to_pdf(200, 400)
        assert abs(pdf_x - 100.0) < 0.01
        assert abs(pdf_y - 200.0) < 0.01

    def test_pixel_to_pdf_with_offset(self):
        """Offset-ul de centrare se scade corect."""
        from src.gui.pdf_preview_widget import PDFPreviewWidget
        w = PDFPreviewWidget.__new__(PDFPreviewWidget)
        w._zoom = 1.0
        w._render_offset_x = 50
        w._render_offset_y = 30
        pdf_x, pdf_y = w._pixel_to_pdf(150, 130)
        assert abs(pdf_x - 100.0) < 0.01
        assert abs(pdf_y - 100.0) < 0.01

    # _is_on_stamp tests removed in Task 5 (manual-mode-simplification) —
    # the active-stamp hit-test helper was deleted along with the ghost
    # drag/resize flow. The remaining placed-stamp hit test
    # (_hit_test_placed_stamps) is covered by TestClickToPlace below.


# ── Test DocumentConfig Integration ───────────────────────────────────────────

class TestDocConfigWithOverride:
    """Teste că override funcționează end-to-end cu DocumentConfig."""

    def test_doc_config_stamps_with_override(self):
        """DocumentConfig cu stamps care au override."""
        stamp = StampConfig(name="S1")
        stamp.placement.override_x = 200.0
        stamp.placement.override_y = 400.0

        entry = DocumentStampEntry(order=0, enabled=True, stamp_config=stamp)
        doc = DocumentConfig(stamps=[entry])

        # Verifică că override-ul e acolo
        assert doc.stamps[0].stamp_config.placement.override_x == 200.0
        assert doc.stamps[0].stamp_config.placement.override_y == 400.0


# ── Test Page Selection Logic ─────────────────────────────────────────────────

class TestPageSelection:
    """Teste pentru selecția de pagini (custom_selection)."""

    def test_selected_pages_in_config(self):
        """selected_pages se serializează/deserializează corect."""
        stamp = StampConfig(name="S1")
        stamp.placement.page = "custom_selection"
        stamp.placement.selected_pages = [1, 3, 5]

        d = stamp.to_dict()
        assert d["placement"]["selected_pages"] == [1, 3, 5]

        restored = StampConfig.from_dict(d)
        assert restored.placement.page == "custom_selection"
        assert restored.placement.selected_pages == [1, 3, 5]

    def test_selected_pages_default_empty(self):
        """selected_pages e [] implicit."""
        stamp = StampConfig()
        assert stamp.placement.selected_pages == []

    def test_selected_pages_json_roundtrip(self):
        """JSON roundtrip cu selected_pages."""
        stamp = StampConfig(name="Sel")
        stamp.placement.page = "custom_selection"
        stamp.placement.selected_pages = [2, 4, 6]

        json_str = stamp.to_json()
        restored = StampConfig.from_json(json_str)
        assert restored.placement.selected_pages == [2, 4, 6]

    def test_target_pages_custom_selection(self):
        """_get_target_pages cu custom_selection."""
        from src.core.signer import _get_target_pages

        stamp = StampConfig()
        stamp.placement.page = "custom_selection"
        stamp.placement.selected_pages = [1, 3, 5]

        result = _get_target_pages(stamp, 10)
        assert result == [0, 2, 4]  # 0-indexed

    def test_target_pages_custom_selection_clamps(self):
        """_get_target_pages cu custom_selection elimină pagini invalide."""
        from src.core.signer import _get_target_pages

        stamp = StampConfig()
        stamp.placement.page = "custom_selection"
        stamp.placement.selected_pages = [1, 5, 100]  # 100 e prea mare

        result = _get_target_pages(stamp, 5)
        assert result == [0, 4]  # 0-indexed, 100 excluded

    def test_target_pages_custom_selection_empty(self):
        """_get_target_pages cu custom_selection fără pagini → default [0]."""
        from src.core.signer import _get_target_pages

        stamp = StampConfig()
        stamp.placement.page = "custom_selection"
        stamp.placement.selected_pages = []

        result = _get_target_pages(stamp, 5)
        assert result == [0]  # default

    def test_validation_custom_selection_empty_warns(self):
        """Validarea avertizează dacă custom_selection e fără pagini."""
        from src.core.validation import validate_stamp

        stamp = StampConfig()
        stamp.placement.page = "custom_selection"
        stamp.placement.selected_pages = []

        result = validate_stamp(stamp, check_files=False)
        codes = [w.code for w in result.warnings]
        assert "EMPTY_SELECTION" in codes

    def test_validation_custom_selection_with_pages_ok(self):
        """Validarea nu avertizează dacă custom_selection are pagini."""
        from src.core.validation import validate_stamp

        stamp = StampConfig()
        stamp.placement.page = "custom_selection"
        stamp.placement.selected_pages = [1, 2]

        result = validate_stamp(stamp, check_files=False)
        codes = [w.code for w in result.warnings]
        assert "EMPTY_SELECTION" not in codes

    def test_is_page_selected_logic(self):
        """_is_page_selected funcționează corect cu set."""
        from src.gui.pdf_preview_widget import PDFPreviewWidget
        w = PDFPreviewWidget.__new__(PDFPreviewWidget)
        w._page_num = 2  # pagina 3 (1-based)
        w._selected_pages = {1, 3}

        assert w._is_page_selected() is True

        w._page_num = 1  # pagina 2 (1-based)
        assert w._is_page_selected() is False


# ── Test _place_stamp_centered_on_current_page ────────────────────────────────

class TestPlaceStampCenteredOnCurrentPage:
    """Tests for the manual-mode click-to-place helper.

    The helper centers the currently-selected stamp on the current page and
    appends it to _placed_stamps using the dict shape the signing pipeline
    expects: {x, y, w, h, page, index, config}.
    """

    def _make_widget(self, stamp_config=None, page_num=0,
                     page_w_pt=595.0, page_h_pt=842.0,
                     stamp_w_pt=200.0, stamp_h_pt=80.0,
                     pdf_doc=object()):
        """Create a minimally-initialized PDFPreviewWidget without Qt init."""
        from src.gui.pdf_preview_widget import PDFPreviewWidget
        w = PDFPreviewWidget.__new__(PDFPreviewWidget)
        w._page_num = page_num
        w._page_w_pt = page_w_pt
        w._page_h_pt = page_h_pt
        w._stamp_w_pt = stamp_w_pt
        w._stamp_h_pt = stamp_h_pt
        w._placed_stamps = []
        w._stamp_config = stamp_config
        # Truthy sentinel by default so the _pdf_doc guard passes; tests that
        # need the no-pdf no-op path pass pdf_doc=None explicitly.
        w._pdf_doc = pdf_doc
        # Stub the repaint trigger and the placed-stamps signal emitter so no
        # Qt work runs on the __new__'d (never-__init__'d) widget.
        w._update_stamp_overlay = lambda: None
        w._emit_placed_stamps_changed = lambda: None
        return w

    def test_place_stamp_centered_appends_entry(self):
        """Centered placement appends one entry with expected shape."""
        stamp = StampConfig(name="Centered")
        w = self._make_widget(
            stamp_config=stamp,
            page_num=0,
            page_w_pt=595.0,
            page_h_pt=842.0,
            stamp_w_pt=200.0,
            stamp_h_pt=80.0,
        )

        w._place_stamp_centered_on_current_page()

        assert len(w._placed_stamps) == 1
        entry = w._placed_stamps[0]

        # Dict shape must match what the signing pipeline expects.
        assert set(entry.keys()) == {"x", "y", "w", "h", "page", "index", "config"}

        expected_x = 595.0 / 2 - 200.0 / 2
        expected_y = 842.0 / 2 - 80.0 / 2
        assert entry["x"] == pytest.approx(expected_x)
        assert entry["y"] == pytest.approx(expected_y)
        assert entry["w"] == 200.0
        assert entry["h"] == 80.0
        assert entry["page"] == 1  # 1-based (_page_num was 0)
        assert entry["index"] == 0  # first entry, 0-based
        assert entry["config"] is not None

        # The cloned config should carry the centered position in page_positions
        # — SigningEngine relies on this being populated.
        pos = entry["config"].placement.get_position_for_page(1)
        assert pos == pytest.approx((expected_x, expected_y))

        # The cloned config must be scoped to the single page the user clicked
        # on — otherwise SigningEngine iterates every page and stamps each one
        # (1 click would yield N signatures on an N-page PDF).
        assert entry["config"].placement.page == "custom_selection"
        assert entry["config"].placement.selected_pages == [1]

        # Must be a clone, not the original (modifying clone must not leak).
        assert entry["config"] is not stamp

    def test_place_stamp_centered_twice_increments_index(self):
        """Two consecutive calls give index 0 then index 1."""
        stamp = StampConfig(name="Twice")
        w = self._make_widget(
            stamp_config=stamp,
            page_num=1,
            page_w_pt=595.0,
            page_h_pt=842.0,
            stamp_w_pt=100.0,
            stamp_h_pt=50.0,
        )

        w._place_stamp_centered_on_current_page()
        w._place_stamp_centered_on_current_page()

        assert len(w._placed_stamps) == 2
        assert w._placed_stamps[0]["index"] == 0
        assert w._placed_stamps[1]["index"] == 1
        # Both entries belong to the current page (page_num=1 → page 2, 1-based).
        assert w._placed_stamps[0]["page"] == 2
        assert w._placed_stamps[1]["page"] == 2

    def test_place_stamp_centered_noop_without_stamp_config(self):
        """If _stamp_config is None, the method is a no-op."""
        w = self._make_widget(stamp_config=None)

        w._place_stamp_centered_on_current_page()

        assert w._placed_stamps == []

    def test_place_stamp_centered_noop_without_pdf_doc(self):
        """If _pdf_doc is None, the method is a no-op (even with a stamp)."""
        stamp = StampConfig(name="No PDF")
        w = self._make_widget(stamp_config=stamp, pdf_doc=None)

        w._place_stamp_centered_on_current_page()

        assert w._placed_stamps == []

    def test_set_placed_stamps_restores_clones_and_renumbers(self):
        """Restored per-file manual placements must not share config objects."""
        placed_cfg = StampConfig(name="Placed")
        w = self._make_widget(stamp_config=StampConfig(name="Current"))

        w.set_placed_stamps([{
            "x": 12.0, "y": 34.0, "w": 100.0, "h": 40.0,
            "page": 2, "index": 99, "config": placed_cfg,
        }])

        assert len(w._placed_stamps) == 1
        entry = w._placed_stamps[0]
        assert entry["index"] == 0
        assert entry["page"] == 2
        assert entry["config"] is not placed_cfg
        assert entry["config"].name == "Placed"


# ── Test click-to-place and placed-stamp drag (Task 3) ──────────────────────

class TestClickToPlace:
    """Tests for Task 3: clicking empty area plants a stamp, clicking on a
    placed stamp initiates drag of that placed stamp.
    """

    def _make_widget(self, page_num=0, page_w_pt=595.0, page_h_pt=842.0,
                     stamp_w_pt=200.0, stamp_h_pt=80.0,
                     stamp_config=None, pdf_doc=object(),
                     placed_stamps=None, selected_pages=None):
        """Create a minimally-initialized PDFPreviewWidget without Qt init.

        Uses _pixel_to_pdf identity mapping (zoom=1, offset=0) so tests can
        reason about page-space coords directly from QPoint values.
        """
        from src.gui.pdf_preview_widget import PDFPreviewWidget
        w = PDFPreviewWidget.__new__(PDFPreviewWidget)
        w._page_num = page_num
        w._page_w_pt = page_w_pt
        w._page_h_pt = page_h_pt
        w._stamp_w_pt = stamp_w_pt
        w._stamp_h_pt = stamp_h_pt
        # Keep _stamp_x_pt / _stamp_y_pt as vestigial fields (still read by
        # NNF flow + rendering) — initialize to 0 so no code trips on them.
        w._stamp_x_pt = 0.0
        w._stamp_y_pt = 0.0
        w._placed_stamps = placed_stamps if placed_stamps is not None else []
        w._stamp_config = stamp_config
        w._pdf_doc = pdf_doc
        # Identity pixel→point mapping.
        w._zoom = 1.0
        w._render_offset_x = 0
        w._render_offset_y = 0
        # Placed-stamp drag state (Task 3) — inactive.
        w._dragging_placed_idx = None
        w._drag_placed_offset = None
        w._resizing_placed_idx = None
        w._resize_start_rect = None
        w._resize_start_scale = 1.0
        w._resizing_active_ghost = False
        w._nnf_active = False
        # Page selection — current page is selected by default so
        # page-scoped code paths (e.g. _hit_test_placed_stamps' page filter)
        # see this page as active.
        if selected_pages is None:
            selected_pages = {page_num + 1}
        w._selected_pages = selected_pages
        # Stub overlay refresh and placed-stamps signal emitter.
        w._update_stamp_overlay = lambda: None
        w._emit_placed_stamps_changed = lambda: None

        # Stub the canvas so setCursor calls do not crash the headless tests.
        class _FakeCanvas:
            def setCursor(self, *_args, **_kwargs):
                pass

        w._canvas = _FakeCanvas()
        class _FakeSignal:
            def emit(self, *_args, **_kwargs):
                pass

        w.stamp_scale_changed = _FakeSignal()
        return w

    # ── _hit_test_placed_stamps helper ──────────────────────────────────

    def test_hit_test_placed_stamps_hits_inside(self):
        """Point inside a placed stamp rect returns that stamp's index."""
        w = self._make_widget(page_num=0)
        w._placed_stamps = [{
            "x": 100.0, "y": 100.0, "w": 200.0, "h": 80.0,
            "page": 1, "index": 0, "config": StampConfig(name="S"),
        }]
        assert w._hit_test_placed_stamps(150.0, 130.0) == 0

    def test_hit_test_placed_stamps_misses_outside(self):
        """Point outside the rect returns None."""
        w = self._make_widget(page_num=0)
        w._placed_stamps = [{
            "x": 100.0, "y": 100.0, "w": 200.0, "h": 80.0,
            "page": 1, "index": 0, "config": StampConfig(name="S"),
        }]
        assert w._hit_test_placed_stamps(50.0, 50.0) is None

    def test_hit_test_placed_stamps_skips_other_pages(self):
        """Stamp on page 2 does not hit when current page is 1."""
        w = self._make_widget(page_num=0)  # current page 1 (1-based)
        w._placed_stamps = [{
            "x": 100.0, "y": 100.0, "w": 200.0, "h": 80.0,
            "page": 2, "index": 0, "config": StampConfig(name="S"),
        }]
        # Point-in-rect but wrong page.
        assert w._hit_test_placed_stamps(150.0, 130.0) is None

    def test_hit_test_placed_stamps_topmost_wins(self):
        """Overlapping stamps on the same page: the most recently appended
        one (top-most in draw order) is returned so drag picks what the
        user sees under the cursor."""
        w = self._make_widget(page_num=0)
        w._placed_stamps = [
            {"x": 100.0, "y": 100.0, "w": 200.0, "h": 80.0,
             "page": 1, "index": 0, "config": StampConfig(name="bottom")},
            {"x": 120.0, "y": 110.0, "w": 200.0, "h": 80.0,
             "page": 1, "index": 1, "config": StampConfig(name="top")},
        ]
        # Point inside both rects.
        assert w._hit_test_placed_stamps(150.0, 130.0) == 1

    # ── _on_mouse_press empty-area → place centered ─────────────────────

    def test_on_mouse_press_empty_area_places_stamp(self, qapp):
        """Clicking empty page area with a stamp config plants a stamp
        centered on the click point (NOT page center) and does NOT start a
        placed-stamp drag."""
        from PySide6.QtCore import QPoint
        stamp = StampConfig(name="Manual")
        w = self._make_widget(stamp_config=stamp)

        # Pixel (300, 400) → point (300, 400) with identity mapping: outside
        # any placed stamp, so this is the empty-area branch. Stamp is
        # 200x80, so the top-left lands at (300 - 100, 400 - 40) = (200, 360).
        w._on_mouse_press(QPoint(300, 400))

        assert len(w._placed_stamps) == 1
        assert w._dragging_placed_idx is None
        entry = w._placed_stamps[0]
        assert entry["page"] == 1
        assert entry["x"] == pytest.approx(300 - 200.0 / 2)
        assert entry["y"] == pytest.approx(400 - 80.0 / 2)

    # ── _on_mouse_press on placed stamp → start drag, no new placement ──

    def test_on_mouse_press_on_placed_stamp_starts_drag_not_place(self, qapp):
        """Clicking on an existing placed stamp starts a drag; no new
        stamp is appended to _placed_stamps."""
        from PySide6.QtCore import QPoint
        stamp = StampConfig(name="Manual")
        w = self._make_widget(stamp_config=stamp)
        # Seed _placed_stamps with one entry on current page.
        w._placed_stamps = [{
            "x": 100.0, "y": 100.0, "w": 200.0, "h": 80.0,
            "page": 1, "index": 0, "config": StampConfig(name="Placed"),
        }]

        # Pixel (150, 130) → point (150, 130): inside the placed rect.
        w._on_mouse_press(QPoint(150, 130))

        # No new placement.
        assert len(w._placed_stamps) == 1
        # Drag started on placed stamp 0.
        assert w._dragging_placed_idx == 0
        # Offset records how far inside the rect the grab point was.
        assert w._drag_placed_offset == pytest.approx((50.0, 30.0))

    def test_hit_test_placed_resize_handle_hits_bottom_right(self):
        """Bottom-right resize handle has priority over body drag."""
        w = self._make_widget(page_num=0)
        w._placed_stamps = [{
            "x": 100.0, "y": 100.0, "w": 200.0, "h": 80.0,
            "page": 1, "index": 0, "config": StampConfig(name="S"),
        }]

        assert w._hit_test_placed_resize_handle(300.0, 180.0) == 0
        assert w._hit_test_placed_resize_handle(150.0, 130.0) is None

    def test_on_mouse_press_on_resize_handle_starts_resize_not_drag(self, qapp):
        from PySide6.QtCore import QPoint
        stamp = StampConfig(name="Manual")
        w = self._make_widget(stamp_config=stamp)
        w._placed_stamps = [{
            "x": 100.0, "y": 100.0, "w": 200.0, "h": 80.0,
            "page": 1, "index": 0, "config": StampConfig(name="Placed"),
        }]

        w._on_mouse_press(QPoint(300, 180))

        assert len(w._placed_stamps) == 1
        assert w._resizing_placed_idx == 0
        assert w._dragging_placed_idx is None
        assert w._resize_start_rect == pytest.approx((100.0, 100.0, 200.0, 80.0))

    def test_on_mouse_move_resizes_placed_stamp_and_config(self, qapp):
        from PySide6.QtCore import QPoint
        stamp = StampConfig(name="Manual")
        placed_cfg = StampConfig(name="Placed")
        placed_cfg.scale = 1.0
        w = self._make_widget(stamp_config=stamp)
        w._placed_stamps = [{
            "x": 100.0, "y": 100.0, "w": 200.0, "h": 80.0,
            "page": 1, "index": 0, "config": placed_cfg,
        }]
        w._resizing_placed_idx = 0
        w._resize_start_rect = (100.0, 100.0, 200.0, 80.0)
        w._resize_start_scale = 1.0

        w._on_mouse_move(QPoint(400, 220))

        entry = w._placed_stamps[0]
        assert entry["x"] == pytest.approx(100.0)
        assert entry["y"] == pytest.approx(100.0)
        assert entry["w"] == pytest.approx(300.0)
        assert entry["h"] == pytest.approx(120.0)
        assert entry["config"].scale == pytest.approx(1.5)
        assert stamp.scale == pytest.approx(1.5)
        pos = entry["config"].placement.get_position_for_page(1)
        assert pos == pytest.approx((100.0, 100.0))

    # ── _on_mouse_move drags placed stamp and syncs config ──────────────

    def test_on_mouse_move_drags_placed_stamp(self, qapp):
        """Moving the mouse while _dragging_placed_idx is set updates the
        stamp's x,y respecting the grab offset, and mirrors the new coords
        into the cloned config's page_positions."""
        from PySide6.QtCore import QPoint
        stamp = StampConfig(name="Manual")
        placed_cfg = StampConfig(name="Placed")
        w = self._make_widget(stamp_config=stamp)
        w._placed_stamps = [{
            "x": 100.0, "y": 100.0, "w": 200.0, "h": 80.0,
            "page": 1, "index": 0, "config": placed_cfg,
        }]
        w._dragging_placed_idx = 0
        w._drag_placed_offset = (20.0, 10.0)

        # Pixel (180, 150) → point (180, 150) with identity mapping.
        w._on_mouse_move(QPoint(180, 150))

        entry = w._placed_stamps[0]
        # x,y respect the grab offset: point - offset.
        assert entry["x"] == pytest.approx(160.0)
        assert entry["y"] == pytest.approx(140.0)
        # Config must see the same coords (SigningEngine reads page_positions).
        pos = entry["config"].placement.get_position_for_page(1)
        assert pos == pytest.approx((160.0, 140.0))

    # ── _on_mouse_release ends placed-stamp drag ────────────────────────

    def test_on_mouse_release_ends_placed_drag(self, qapp):
        """Releasing while a placed-stamp drag is active clears the drag
        state."""
        from PySide6.QtCore import QPoint
        stamp = StampConfig(name="Manual")
        w = self._make_widget(stamp_config=stamp)
        w._placed_stamps = [{
            "x": 100.0, "y": 100.0, "w": 200.0, "h": 80.0,
            "page": 1, "index": 0, "config": StampConfig(name="Placed"),
        }]
        w._dragging_placed_idx = 0
        w._drag_placed_offset = (20.0, 10.0)

        w._on_mouse_release(QPoint(200, 200))

        assert w._dragging_placed_idx is None
        assert w._drag_placed_offset is None


# ── Test _remove_placed_stamp (Task 4) ──────────────────────────────────────

class TestRemovePlacedStamp:
    """Tests for Task 4: right-click → Remove signature. The canvas emits a
    context_menu_requested signal and PDFPreviewWidget._remove_placed_stamp
    deletes the entry at the given index and renumbers the remaining entries
    so the ``index`` field stays dense (0, 1, 2, ...).
    """

    def _make_widget(self, placed_stamps=None):
        """Create a minimally-initialized PDFPreviewWidget without Qt init.

        Only the fields touched by _remove_placed_stamp are populated; the
        overlay refresh and placed-stamps signal emitter are stubbed so no
        Qt machinery runs.
        """
        from src.gui.pdf_preview_widget import PDFPreviewWidget
        w = PDFPreviewWidget.__new__(PDFPreviewWidget)
        w._placed_stamps = placed_stamps if placed_stamps is not None else []
        # Counter-backed stubs so tests can assert the methods were called.
        w._overlay_calls = 0
        w._emit_calls = 0

        def _stub_overlay():
            w._overlay_calls += 1

        def _stub_emit():
            w._emit_calls += 1

        w._update_stamp_overlay = _stub_overlay
        w._emit_placed_stamps_changed = _stub_emit
        return w

    def test_remove_placed_stamp_drops_entry(self):
        """Removing one of two placed stamps leaves one behind."""
        w = self._make_widget(placed_stamps=[
            {"x": 10.0, "y": 10.0, "w": 50.0, "h": 20.0,
             "page": 1, "index": 0, "config": StampConfig(name="A")},
            {"x": 40.0, "y": 40.0, "w": 50.0, "h": 20.0,
             "page": 1, "index": 1, "config": StampConfig(name="B")},
        ])

        w._remove_placed_stamp(0)

        assert len(w._placed_stamps) == 1
        # The surviving entry is the one that was at index 1 before removal.
        assert w._placed_stamps[0]["config"].name == "B"

    def test_remove_placed_stamp_renumbers_index(self):
        """After removing the middle entry of three, remaining indices are
        densely re-packed to 0, 1 (not 0, 2)."""
        w = self._make_widget(placed_stamps=[
            {"x": 10.0, "y": 10.0, "w": 50.0, "h": 20.0,
             "page": 1, "index": 0, "config": StampConfig(name="A")},
            {"x": 40.0, "y": 40.0, "w": 50.0, "h": 20.0,
             "page": 1, "index": 1, "config": StampConfig(name="B")},
            {"x": 70.0, "y": 70.0, "w": 50.0, "h": 20.0,
             "page": 1, "index": 2, "config": StampConfig(name="C")},
        ])

        w._remove_placed_stamp(1)

        assert len(w._placed_stamps) == 2
        # First surviving = the old index-0 (A), renumbered to 0.
        assert w._placed_stamps[0]["config"].name == "A"
        assert w._placed_stamps[0]["index"] == 0
        # Second surviving = the old index-2 (C), renumbered to 1.
        assert w._placed_stamps[1]["config"].name == "C"
        assert w._placed_stamps[1]["index"] == 1

    def test_remove_placed_stamp_calls_overlay_update(self):
        """Removing an entry triggers an overlay refresh and a
        placed-stamps-changed emit."""
        w = self._make_widget(placed_stamps=[
            {"x": 10.0, "y": 10.0, "w": 50.0, "h": 20.0,
             "page": 1, "index": 0, "config": StampConfig(name="A")},
        ])

        w._remove_placed_stamp(0)

        assert w._overlay_calls == 1
        assert w._emit_calls == 1

    def test_remove_placed_stamp_out_of_range_is_noop(self):
        """Out-of-range index leaves the list unchanged and does NOT raise."""
        w = self._make_widget(placed_stamps=[
            {"x": 10.0, "y": 10.0, "w": 50.0, "h": 20.0,
             "page": 1, "index": 0, "config": StampConfig(name="A")},
        ])

        # Must not raise IndexError / TypeError.
        w._remove_placed_stamp(5)

        assert len(w._placed_stamps) == 1
        # No overlay refresh or signal emit when nothing changed.
        assert w._overlay_calls == 0
        assert w._emit_calls == 0


# ── Test placed_stamps_changed signal (Task 7) ──────────────────────────────

class TestPlacedStampsChangedSignal:
    """Tests for Task 7: _emit_placed_stamps_changed must emit a Qt signal
    carrying the current count of placed stamps. MainWindow subscribes to
    this signal to update the sidebar chip.
    """

    def test_emit_placed_stamps_changed_signals_count(self, qapp):
        """Calling _emit_placed_stamps_changed fires placed_stamps_changed
        with len(_placed_stamps) as the argument."""
        from PySide6.QtTest import QSignalSpy
        from src.gui.pdf_preview_widget import PDFPreviewWidget

        w = PDFPreviewWidget()
        w._placed_stamps = [
            {"x": 0.0, "y": 0.0, "w": 10.0, "h": 10.0,
             "page": 1, "index": 0, "config": None},
            {"x": 20.0, "y": 20.0, "w": 10.0, "h": 10.0,
             "page": 1, "index": 1, "config": None},
        ]

        spy = QSignalSpy(w.placed_stamps_changed)
        w._emit_placed_stamps_changed()

        # QSignalSpy exposes .count() across PySide6 versions (some builds
        # omit __len__), so prefer .count() for portability.
        assert spy.count() == 1
        # arg0 is the count
        assert spy.at(0)[0] == 2

    def test_emit_placed_stamps_changed_zero_count(self, qapp):
        """Empty _placed_stamps → emits 0."""
        from PySide6.QtTest import QSignalSpy
        from src.gui.pdf_preview_widget import PDFPreviewWidget

        w = PDFPreviewWidget()
        w._placed_stamps = []

        spy = QSignalSpy(w.placed_stamps_changed)
        w._emit_placed_stamps_changed()

        assert spy.count() == 1
        assert spy.at(0)[0] == 0
