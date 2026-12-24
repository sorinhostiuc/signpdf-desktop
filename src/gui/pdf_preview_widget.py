"""
SignPDF -- PDF Preview Widget (Interactive Stamp Placement + Page Selection)

Displays a preview of the PDF page with the stamp overlay.
Features:
  - drag-and-drop stamp placement
  - page navigation (< >)
  - page selection checkboxes for stamp placement
  - quick buttons: All, None, First, Last
Dragged coordinates are propagated back to StampConfig.
Selected pages are propagated via page_selection_changed.
"""
from __future__ import annotations

import os
import logging
from typing import Optional, Tuple, List, Set, Dict

import fitz  # PyMuPDF
fitz.TOOLS.mupdf_display_errors(False)  # suppress noisy MuPDF warnings

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QSizePolicy, QCheckBox, QToolButton, QFrame, QScrollArea,
    QSpinBox, QAbstractSpinBox, QSlider, QMenu,
)
from PySide6.QtCore import Qt, Signal, QPoint, QSize
from PySide6.QtGui import (
    QPixmap, QImage, QPainter, QCursor, QPen, QColor, QMouseEvent, QFont, QIcon,
)
from .icons import main_icon, recolored_icon

from ..core.stamp.model import StampConfig
from ..core.stamp.renderer import StampRenderer
from ..core.i18n import tr
from ..core.pdf_features import inspect_pdf_features
from .pdf_open import open_without_locking
from ..core.signing_plan import resolve_stamp_plan
from ..core.stamp.variables import VariableResolver
from .design_tokens import (
    BTN_H_TOOLBAR, BTN_ICON_SIZE_TOOLBAR, BTN_FONT_TOOLBAR,
    BTN_NAV_FONT_TOOLBAR, BTN_PAD_TOOLBAR_TEXT, BTN_RADIUS_TOOLBAR,
    BTN_WEIGHT_TOOLBAR, BTN_MIN_W_TOOLBAR_TEXT,
    SPINNER_TOOLBAR_H, SPINNER_TOOLBAR_W, SPINNER_TOOLBAR_FONT,
    CHECKBOX_INDICATOR, CHECKBOX_FONT,
    get_colors, RADIUS, SPACING, TYPOGRAPHY, checkbox_qss,
)

log = logging.getLogger(__name__)


class PageRenderCache:
    """Cache rendered PDF pages (without stamps) to avoid re-rendering on stamp position changes.

    Uses an LRU eviction strategy with a configurable maximum number of cached pages.
    Cache keys are (pdf_path, page_num, zoom_level) tuples.
    """

    def __init__(self, max_pages: int = 20):
        self._cache: Dict[tuple, QPixmap] = {}  # (pdf_path, page_num, zoom_level) -> QPixmap
        self._max_pages = max_pages
        self._access_order: list = []  # LRU tracking

    def get(self, pdf_path: str, page_num: int, zoom: float) -> Optional[QPixmap]:
        """Retrieve a cached page pixmap, or None if not cached."""
        key = (pdf_path, page_num, round(zoom, 2))
        if key in self._cache:
            # Move to end (most recently used)
            if key in self._access_order:
                self._access_order.remove(key)
            self._access_order.append(key)
            return self._cache[key]
        return None

    def put(self, pdf_path: str, page_num: int, zoom: float, pixmap: QPixmap):
        """Store a rendered page pixmap in the cache."""
        key = (pdf_path, page_num, round(zoom, 2))
        if len(self._cache) >= self._max_pages and key not in self._cache:
            # Evict LRU entry
            if self._access_order:
                oldest = self._access_order.pop(0)
                self._cache.pop(oldest, None)
        self._cache[key] = pixmap
        if key in self._access_order:
            self._access_order.remove(key)
        self._access_order.append(key)

    def invalidate(self, pdf_path: str = None):
        """Clear cache for a specific PDF or all.

        Args:
            pdf_path: If provided, only entries for this PDF are removed.
                      If None, the entire cache is cleared.
        """
        if pdf_path:
            keys = [k for k in self._cache if k[0] == pdf_path]
            for k in keys:
                del self._cache[k]
                if k in self._access_order:
                    self._access_order.remove(k)
        else:
            self._cache.clear()
            self._access_order.clear()


class PDFPreviewWidget(QWidget):
    """
    Interactive PDF preview with draggable stamp and page selection.

    Signals:
        stamp_position_changed(x_pt, y_pt): emitted when user drags the stamp.
        page_selection_changed(selected_pages): emitted when selection changes.
            selected_pages is a list of int (1-based).
    """

    stamp_position_changed = Signal(float, float, int)  # x_pt, y_pt, page_1based
    page_selection_changed = Signal(list)  # List[int], 1-based
    stamp_scale_changed = Signal(float)  # new scale
    nnf_decision = Signal(str, float, float)  # action_str, x_pt, y_pt
    skip_file_requested = Signal()  # emitted when user clicks Skip on "no occurrences"
    placed_stamps_changed = Signal(int)  # emitted with len(_placed_stamps) on change

    def __init__(self, parent=None):
        super().__init__(parent)

        # -- State --
        self._pdf_path: Optional[str] = None
        self._pdf_doc: Optional[fitz.Document] = None
        self._page_num: int = 0          # 0-based
        self._total_pages: int = 0

        # Ștampila curentă
        self._stamp_config: Optional[StampConfig] = None
        self._manual_control: bool = False  # skip auto-positioning when True

        # Paginile selectate (1-based) — per ștampila activă
        self._selected_pages: Set[int] = set()

        # Coordonatele stampilei in puncte PDF
        self._stamp_x_pt: float = 0.0
        self._stamp_y_pt: float = 0.0
        self._stamp_w_pt: float = 0.0
        self._stamp_h_pt: float = 0.0

        # Dimensiunile paginii PDF in puncte
        self._page_w_pt: float = 595.0
        self._page_h_pt: float = 842.0

        # Zoom si offset pentru mapare coordonate
        self._zoom: float = 1.0
        self._render_offset_x: int = 0
        self._render_offset_y: int = 0
        self._rendered_w: int = 0
        self._rendered_h: int = 0

        # Placed-stamp drag state (new in manual-mode-simplification Task 3)
        # Index into _placed_stamps of the entry currently being dragged, or
        # None when no placed-stamp drag is in progress. Companion
        # _drag_placed_offset is (ox, oy) in page-space points — the distance
        # from the click point to the stamp's top-left corner at grab time.
        self._dragging_placed_idx: Optional[int] = None
        self._drag_placed_offset: Optional[Tuple[float, float]] = None
        self._resizing_placed_idx: Optional[int] = None
        self._resize_start_rect: Optional[Tuple[float, float, float, float]] = None
        self._resize_start_scale: float = 1.0

        # Active-ghost drag state for the NNF / manual-placement flow.
        # The active ghost is the blue dashed stamp rendered when _nnf_active
        # is True; the user repositions it by clicking (jump to click) or
        # click-and-drag (refine). _nnf_on_sign_here reads (_stamp_x_pt,
        # _stamp_y_pt) directly, so updates here are what get signed.
        self._dragging_active_ghost: bool = False
        self._resizing_active_ghost: bool = False

        # Zoom state (main window preview)
        self._user_zoom_factor: float = 1.0  # 0.5 .. 3.0

        # Page format constraint (0,0 = auto from PDF)
        self._format_w_pt: float = 0.0
        self._format_h_pt: float = 0.0

        # Placed-stamp list (click-to-place manual mode)
        # Each entry: {"x": float, "y": float, "w": float, "h": float,
        #              "page": int (1-based), "config": StampConfig}
        self._placed_stamps: List[dict] = []

        # Stamp preview opacity (0.0 fully transparent .. 1.0 fully opaque)
        self._stamp_preview_opacity: float = 0.85

        # Extra variables for stamp text resolution (profile tags, etc.)
        self._extra_variables: dict = {}

        # Shared signing plan used by preview validation/highlighting.
        self._signing_plan = None
        self._text_highlights: List[dict] = []

        # Pixmap-uri
        self._page_pixmap: Optional[QPixmap] = None
        self._composite_pixmap: Optional[QPixmap] = None

        # Page render cache — avoids re-rendering the PDF page when only
        # the stamp overlay changes (e.g. during drag or resize)
        self._page_cache = PageRenderCache()

        # -- Design tokens (Tier 3: Toolbar) --
        self._tk_h = BTN_H_TOOLBAR            # 26px
        self._tk_i = BTN_ICON_SIZE_TOOLBAR     # 14px
        self._tk_f = BTN_FONT_TOOLBAR          # 10px
        self._tk_nf = BTN_NAV_FONT_TOOLBAR     # 9px
        self._tk_r = RADIUS['sm']              # 6px — uniform radius
        self._tk_w = BTN_WEIGHT_TOOLBAR        # 500
        self._tk_mw = BTN_MIN_W_TOOLBAR_TEXT   # 36px
        self._tk_chk = CHECKBOX_INDICATOR      # 14px
        self._tk_chkf = CHECKBOX_FONT          # 10px

        # -- UI --
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        # Label principal pentru preview - wrapped in scroll area for zoom
        self._canvas = _PreviewCanvas(self)
        self._canvas.setMinimumSize(0, 0)
        self._canvas.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )

        self._scroll_area = QScrollArea()
        self._scroll_area.setWidget(self._canvas)
        self._scroll_area.setWidgetResizable(False)
        self._scroll_area.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._scroll_area.setObjectName("previewScrollArea")
        _init_c = get_colors(False)
        _scroll_bg = _init_c['surface-hover']
        self._scroll_area.setStyleSheet(
            f"QScrollArea#previewScrollArea {{ background-color: {_scroll_bg}; border: none; border-radius: 0; }}"
            f"QScrollArea#previewScrollArea > QWidget > QWidget {{ background-color: {_scroll_bg}; }}"
        )
        self._scroll_area.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        # Scrollbars appear only when zoomed in
        self._scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        # No wrapper — scroll area fills the entire preview panel
        layout.addWidget(self._scroll_area)

        # ════════════════════════════════════════════════════════════════
        # TOOLBAR — 3-row clean layout
        # ════════════════════════════════════════════════════════════════
        _th = self._tk_h   # 26
        _tr = self._tk_r   # 5
        _tw = self._tk_w   # 500
        _tc = get_colors(getattr(self, '_is_dark', False))
        _row_h = _th + 8   # 34px uniform row height

        # Ghost flat button style for toolbar QToolButtons
        _tb_btn_style = (
            f"QToolButton {{ background: none; color: {_tc['text-primary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; padding: 0; font-weight: {_tw}; "
            f"font-size: {self._tk_f}px; "
            f"min-width: {_th}px; min-height: {_th}px; max-width: {_th}px; max-height: {_th}px; }}"
            f"QToolButton:hover {{ background-color: {_tc['surface-hover']}; color: {_tc['text-primary']}; }}"
            f"QToolButton:pressed {{ background-color: {_tc['primary-50']}; color: {_tc['primary-500']}; }}"
        )

        # Nav button style (QPushButton with objectName)
        def _nav_btn_qss(obj_name):
            return (
                f"QPushButton#{obj_name} {{ background: none; color: {_tc['text-primary']}; "
                f"border: none; border-radius: {RADIUS['sm']}px; padding: 0; font-weight: {_tw}; font-size: {self._tk_f}px; "
                f"min-width: {_th}px; min-height: {_th}px; max-width: {_th}px; max-height: {_th}px; }}"
                f"QPushButton#{obj_name}:hover {{ background-color: {_tc['surface-hover']}; color: {_tc['text-primary']}; }}"
                f"QPushButton#{obj_name}:pressed {{ background-color: {_tc['primary-50']}; color: {_tc['primary-500']}; }}"
                f"QPushButton#{obj_name}:disabled {{ background: none; color: {_tc['text-tertiary']}; }}"
            )

        # Hidden backward-compat labels
        self._lbl_page_ctrl = QLabel("", self)
        self._lbl_page_ctrl.setVisible(False)
        self._lbl_sel_ctrl = QLabel("", self)
        self._lbl_sel_ctrl.setVisible(False)

        # ── ROW 1: Page navigation + Zoom ──
        row1_layout = QHBoxLayout()
        row1_layout.setContentsMargins(8, 3, 8, 3)
        row1_layout.setSpacing(4)

        # ⏮ First page
        self._btn_first_page = QPushButton("\u23ee")
        self._btn_first_page.setObjectName("navBtnFirst")
        self._btn_first_page.setFixedSize(_th, _th)
        self._btn_first_page.setToolTip(tr("btn_first"))
        self._btn_first_page.setStyleSheet(_nav_btn_qss("navBtnFirst"))
        self._btn_first_page.clicked.connect(lambda: self._go_to_page(0))
        row1_layout.addWidget(self._btn_first_page)

        # ◀ Previous page
        self._btn_prev = QPushButton("\u25c0")
        self._btn_prev.setObjectName("navBtnPrev")
        self._btn_prev.setFixedSize(_th, _th)
        self._btn_prev.setToolTip(tr("prev_page"))
        self._btn_prev.setStyleSheet(_nav_btn_qss("navBtnPrev"))
        self._btn_prev.clicked.connect(self._prev_page)
        row1_layout.addWidget(self._btn_prev)

        # [page_spin] / total — QLineEdit for pixel-perfect control (macOS
        # QSpinBox ignores QSS sizing even with Fusion style)
        from PySide6.QtWidgets import QLineEdit
        from PySide6.QtGui import QIntValidator
        self._page_spin = QLineEdit("1")
        self._page_spin.setObjectName("pageNavSpin")
        self._page_spin.setValidator(QIntValidator(1, 9999))
        self._page_spin.setFixedHeight(26)
        self._page_spin.setFixedWidth(32)
        self._page_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._page_spin.setStyleSheet(
            f"QLineEdit#pageNavSpin {{ border: 1px solid {_tc['border-default']}; border-radius: {RADIUS['sm']}px; "
            f"padding: 0; font-size: {self._tk_f}px; font-weight: 600; "
            f"background: {_tc['surface-primary']}; color: {_tc['text-primary']}; "
            f"min-height: 0px; max-height: 26px; }}"
            f"QLineEdit#pageNavSpin:focus {{ border-color: {_tc['border-focus']}; }}"
        )
        self._page_spin.editingFinished.connect(self._on_page_spin_changed)
        row1_layout.addWidget(self._page_spin)
        # Backward-compat shim: code calls .value(), .setValue(), .setRange(), .blockSignals()
        self._page_spin._range = (1, 1)
        self._page_spin.value = lambda: int(self._page_spin.text() or "1")
        self._page_spin.setValue = lambda v: self._page_spin.setText(str(v))
        self._page_spin.setRange = lambda lo, hi: setattr(self._page_spin, '_range', (lo, hi)) or self._page_spin.validator().setRange(lo, hi)
        self._page_spin.valueChanged = self._page_spin.editingFinished  # signal alias

        self._page_total_label = QLabel("/ 1")
        self._page_total_label.setFixedHeight(_th)
        self._page_total_label.setStyleSheet(
            f"font-size: {self._tk_f}px; font-weight: {_tw}; color: {_tc['text-primary']}; padding: 0 2px;"
        )
        row1_layout.addWidget(self._page_total_label)

        # Keep _page_label as alias for backward compatibility
        self._page_label = self._page_total_label

        # ▶ Next page
        self._btn_next = QPushButton("\u25b6")
        self._btn_next.setObjectName("navBtnNext")
        self._btn_next.setFixedSize(_th, _th)
        self._btn_next.setToolTip(tr("next_page"))
        self._btn_next.setStyleSheet(_nav_btn_qss("navBtnNext"))
        self._btn_next.clicked.connect(self._next_page)
        row1_layout.addWidget(self._btn_next)

        # ⏭ Last page
        self._btn_last_page = QPushButton("\u23ed")
        self._btn_last_page.setObjectName("navBtnLast")
        self._btn_last_page.setFixedSize(_th, _th)
        self._btn_last_page.setToolTip(tr("btn_last"))
        self._btn_last_page.setStyleSheet(_nav_btn_qss("navBtnLast"))
        self._btn_last_page.clicked.connect(lambda: self._go_to_page(self._total_pages - 1))
        row1_layout.addWidget(self._btn_last_page)

        # Separator: nav | zoom
        sep_nav_zoom = QFrame()
        sep_nav_zoom.setFixedWidth(1)
        sep_nav_zoom.setFixedHeight(_th - 6)
        sep_nav_zoom.setStyleSheet(f"background-color: {_tc['border-subtle']}; margin: 0 4px;")
        row1_layout.addWidget(sep_nav_zoom)

        # − Zoom out
        self._btn_zm = QToolButton()
        self._btn_zm.setText("\u2212")  # minus sign
        self._btn_zm.setFixedSize(_th, _th)
        self._btn_zm.setToolTip("Zoom out")
        self._btn_zm.setStyleSheet(_tb_btn_style)
        self._btn_zm.clicked.connect(lambda: self._on_zoom_changed(-120))
        row1_layout.addWidget(self._btn_zm)

        # 100% zoom label
        self._zoom_label = QLabel("100%")
        self._zoom_label.setMinimumWidth(38)
        self._zoom_label.setFixedHeight(_th)
        self._zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._zoom_label.setStyleSheet(
            f"font-size: {self._tk_f}px; font-weight: {_tw}; font-family: 'Courier New', 'Menlo', monospace; "
            f"color: {_tc['text-primary']}; background: transparent; padding: 0 4px;"
        )
        row1_layout.addWidget(self._zoom_label)

        # + Zoom in
        self._btn_zp = QToolButton()
        self._btn_zp.setText("+")
        self._btn_zp.setFixedSize(_th, _th)
        self._btn_zp.setToolTip("Zoom in")
        self._btn_zp.setStyleSheet(_tb_btn_style)
        self._btn_zp.clicked.connect(lambda: self._on_zoom_changed(120))
        row1_layout.addWidget(self._btn_zp)

        row1_layout.addStretch()

        # Hidden opacity controls — removed from toolbar, kept for backward compat
        self._opacity_slider = QSlider(Qt.Orientation.Horizontal, self)
        self._opacity_slider.setRange(20, 100)
        self._opacity_slider.setValue(85)
        self._opacity_slider.setVisible(False)
        self._opacity_slider.valueChanged.connect(self._on_opacity_changed)
        self._lbl_opacity = QLabel("", self)
        self._lbl_opacity.setVisible(False)
        self._opacity_value_label = QLabel("", self)
        self._opacity_value_label.setVisible(False)

        # Hidden pill-group widgets — kept for backward compat in apply_theme
        self._nav_group_widget = QWidget(self)
        self._nav_group_widget.setObjectName("navGroup")
        self._nav_group_widget.setVisible(False)
        self._zoom_group_widget = QWidget(self)
        self._zoom_group_widget.setObjectName("zoomGroup")
        self._zoom_group_widget.setVisible(False)
        self._opacity_group_widget = QWidget(self)
        self._opacity_group_widget.setObjectName("opacityGroup")
        self._opacity_group_widget.setVisible(False)
        self._sel_group_widget = QWidget(self)
        self._sel_group_widget.setObjectName("selGroup")
        self._sel_group_widget.setVisible(False)

        # ── ROW 2: Sign controls ──
        row2_layout = QHBoxLayout()
        row2_layout.setContentsMargins(8, 3, 8, 3)
        row2_layout.setSpacing(6)

        # Toolbar-compact checkbox style — checkmark via SVG in app data dir
        _chk_ind = 14
        from src.core.config import get_app_dir
        _check_svg_path = str(get_app_dir() / "checkmark.svg")
        if not os.path.exists(_check_svg_path):
            get_app_dir().mkdir(parents=True, exist_ok=True)
            with open(_check_svg_path, "w") as _svgf:
                _svgf.write(
                    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 14 14">'
                    '<path d="M3 7l3 3 5-5" stroke="white" stroke-width="2" '
                    'fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>'
                )
        _chk_style = (
            f"QCheckBox {{ font-size: {self._tk_f}px; color: {_tc['text-primary']}; spacing: 4px; }} "
            f"QCheckBox::indicator {{ width: {_chk_ind}px; height: {_chk_ind}px; "
            f"  border: 1.5px solid {_tc['border-default']}; border-radius: 3px; "
            f"  background-color: {_tc['surface-primary']}; }} "
            f"QCheckBox::indicator:checked {{ "
            f"  background-color: {_tc['primary-500']}; border-color: {_tc['primary-500']}; "
            f"  image: url({_check_svg_path}); }} "
            f"QCheckBox::indicator:hover {{ border-color: {_tc['primary-500']}; }}"
        )

        # Force Fusion style so macOS doesn't override QSS indicator styling
        from PySide6.QtWidgets import QStyleFactory
        _fusion = QStyleFactory.create('Fusion')

        self._page_check = QCheckBox(tr("stamp_on_page_short"))
        self._page_check.setStyle(_fusion)
        self._page_check.setFixedHeight(_th)
        self._page_check.setStyleSheet(_chk_style)
        self._page_check.setToolTip(tr("stamp_on_page"))
        self._page_check.toggled.connect(self._on_page_check_toggled)
        row2_layout.addWidget(self._page_check)

        row2_layout.addStretch()

        # ── ROW 3: Quick select — ghost button style per mockup v4 ──
        _sel_btn_style = (
            f"QToolButton {{ background: {_tc['surface-tertiary']}; color: {_tc['text-primary']}; "
            f"border: 1px solid {_tc['border-subtle']}; border-radius: {RADIUS['sm']}px; padding: 0 10px; "
            f"min-height: {_th}px; max-height: {_th}px; "
            f"font-size: {self._tk_f}px; font-weight: {_tw}; }}"
            f"QToolButton:hover {{ background-color: {_tc['surface-hover']}; color: {_tc['text-primary']}; }}"
            f"QToolButton:pressed {{ background-color: {_tc['primary-50']}; color: {_tc['primary-500']}; }}"
            f"QToolButton:disabled {{ background: {_tc['surface-tertiary']}; color: {_tc['text-tertiary']}; "
            f"border-color: {_tc['border-subtle']}; }}"
        )

        row3_layout = QHBoxLayout()
        row3_layout.setContentsMargins(8, 3, 8, 3)
        row3_layout.setSpacing(4)

        _sel_label = QLabel(
            tr("btn_select_all").split()[0] + ":" if tr("btn_select_all") != "btn_select_all" else "Select:",
            self,
        )
        _sel_label.setStyleSheet(f"font-size: 11px; font-weight: 500; color: {_tc['text-secondary']}; padding-right: 2px;")
        _sel_label.setFixedHeight(_th)
        row3_layout.addWidget(_sel_label)
        self._sel_row_label = _sel_label

        self._btn_sel_all = QToolButton(self)
        self._btn_sel_all.setText(tr("btn_all"))
        self._btn_sel_all.setToolTip(tr("btn_select_all"))
        self._btn_sel_all.setFixedHeight(_th)
        self._btn_sel_all.setStyleSheet(_sel_btn_style)
        self._btn_sel_all.clicked.connect(self._select_all_pages)
        row3_layout.addWidget(self._btn_sel_all)

        self._btn_sel_none = QToolButton(self)
        self._btn_sel_none.setText(tr("btn_none"))
        self._btn_sel_none.setToolTip(tr("btn_deselect_all"))
        self._btn_sel_none.setFixedHeight(_th)
        self._btn_sel_none.setMinimumWidth(45)
        self._btn_sel_none.setStyleSheet(_sel_btn_style)
        self._btn_sel_none.clicked.connect(self._select_no_pages)
        row3_layout.addWidget(self._btn_sel_none)

        # Hidden first/last selection buttons — kept for backward compat
        self._btn_sel_first = QToolButton(self)
        self._btn_sel_first.setText(tr("btn_first"))
        self._btn_sel_first.setVisible(False)
        self._btn_sel_first.clicked.connect(self._select_first_page)

        self._btn_sel_last = QToolButton(self)
        self._btn_sel_last.setText(tr("btn_last"))
        self._btn_sel_last.setVisible(False)
        self._btn_sel_last.clicked.connect(self._select_last_page)

        row3_layout.addStretch()

        # Selection info label
        self._sel_info = QLabel("", self)
        self._sel_info.setStyleSheet(f"font-size: {self._tk_f}px; color: {_tc['text-primary']}; padding: 0 8px;")
        self._sel_info.setVisible(False)
        row3_layout.addWidget(self._sel_info)

        # ── Controls container (toolbar inside the preview card) ──
        self.controls_container = QWidget(self)
        self.controls_container.setObjectName("previewToolbar")
        self.controls_container.setStyleSheet(
            f"QWidget#previewToolbar {{ "
            f"border-top: 1px solid {_tc['border-subtle']}; "
            f"background-color: {_tc['surface-secondary']}; "
            f"}}"
        )
        # Shadow removed — toolbar is now placed at window bottom by main_window.
        # Do NOT add controls_container to our own layout; main_window reparents it.

        # Single-row centered toolbar (col 4 wide layout)
        self.controls_container.setFixedHeight(38)

        _single_row = QHBoxLayout(self.controls_container)
        _single_row.setContentsMargins(8, 0, 8, 0)
        _single_row.setSpacing(4)

        # ── Centered content: stretch | Group1 | 20px | Group2 | 20px | Group3 | stretch ──
        _single_row.addStretch(1)

        # Group 1: page nav — ⏮ ◀ [spin] /N ▶ ⏭
        _single_row.addWidget(self._btn_first_page)
        _single_row.addWidget(self._btn_prev)
        _single_row.addWidget(self._page_spin)
        _single_row.addWidget(self._page_total_label)
        _single_row.addWidget(self._btn_next)
        _single_row.addWidget(self._btn_last_page)

        _single_row.addSpacing(20)

        # Group 2: zoom — − [label] +
        _single_row.addWidget(self._btn_zm)
        _single_row.addWidget(self._zoom_label)
        _single_row.addWidget(self._btn_zp)

        _single_row.addSpacing(20)

        # Page stamp toggle — marks current page for stamping
        _single_row.addWidget(self._page_check)

        # Group 3: occurrence widgets (added later via _single_row_layout reference)
        # They start hidden and appear when occurrences are found.
        # The 20px gap before group 3 is handled by _occ_sep_toolbar (toggled with occurrences).
        # NOTE: trailing addStretch(1) is added AFTER occurrence widgets are
        # appended to _single_row_layout (see below, after _occ_btn_skip_file).

        # Hide the "Select:" label — no longer needed
        self._sel_row_label.setVisible(False)

        # Save reference — occurrence widgets are added to this layout
        self._single_row_layout = _single_row

        # Dummy containers for backward compat (code references these)
        self._sig_controls_bar = QWidget(self)
        self._sig_controls_bar.setVisible(False)
        self._sig_controls_bar.setFixedHeight(0)
        self._sel_row_widget = QWidget(self)
        self._sel_row_widget.setObjectName("selRow")
        self._sel_row_widget.setVisible(False)
        self._sel_row_widget.setFixedHeight(0)

        # All controls visible from start — disabled ones are greyed out
        self._toolbar_nav_widgets = [self._btn_first_page, self._btn_prev,
                                      self._page_label, self._btn_next,
                                      self._btn_last_page]
        self._toolbar_sel_widgets = [self._btn_sel_all,
                                      self._btn_sel_none, self._sel_info]
        # Everything visible, nav+sign+select disabled until PDF loaded
        _all_disable = [self._btn_first_page, self._btn_prev, self._btn_next,
                        self._btn_last_page, self._btn_zm, self._btn_zp,
                        self._page_check,
                        self._btn_sel_all, self._btn_sel_none]
        for w in _all_disable:
            w.setEnabled(False)

        # Keep _nav_bar as an empty hidden widget for backward compatibility
        self._nav_bar = QWidget(self)
        self._nav_bar.setVisible(False)

        # Multi-sig active bar (Confirm / Undo buttons + status label) removed
        # in Task 5 of the manual-mode-simplification plan. Manual mode now
        # uses click-to-place + drag + right-click-remove instead.

        # ════════════════════════════════════════════════════════════════
        # ROW 3 — Hidden rotation controls (kept for backward compat,
        #         rotation will move to Templates in a future version)
        # ════════════════════════════════════════════════════════════════
        self._stamp_controls_bar = QWidget(self)
        self._stamp_controls_bar.setVisible(False)

        # Hidden label for backward compat (theme code references it)
        self._lbl_sig_ctrl = QLabel("", self)
        self._lbl_sig_ctrl.setVisible(False)

        # Hidden rotation widgets — parent to self to prevent stray top-level windows
        self._btn_rotate_left = QPushButton(self)
        self._btn_rotate_left.setVisible(False)
        self._btn_rotate_left.setFixedSize(0, 0)
        self._btn_rotate_left.clicked.connect(self._rotate_stamp_left)

        self._rotation_spin = QSpinBox(self)
        self._rotation_spin.setRange(0, 359)
        self._rotation_spin.setSingleStep(15)
        self._rotation_spin.setValue(0)
        self._rotation_spin.setVisible(False)
        self._rotation_spin.setFixedSize(0, 0)
        self._rotation_spin.valueChanged.connect(self._on_rotation_changed)

        self._btn_rotate_right = QPushButton(self)
        self._btn_rotate_right.setVisible(False)
        self._btn_rotate_right.setFixedSize(0, 0)
        self._btn_rotate_right.clicked.connect(self._rotate_stamp_right)

        self._rot_group_widget = QWidget(self)
        self._rot_group_widget.setVisible(False)

        # ── Name occurrence widgets — integrated into toolbar _single_row ──
        _occ_btn_style = (
            f"QPushButton {{ background: none; color: {_tc['text-secondary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; font-weight: {_tw}; padding: 0 8px; "
            f"min-width: {_th}px; min-height: {_th}px; max-height: {_th}px; font-size: {self._tk_f}px; }}"
            f"QPushButton:hover {{ background-color: {_tc['surface-hover']}; color: {_tc['text-primary']}; }}"
            f"QPushButton:pressed {{ background-color: {_tc['primary-50']}; color: {_tc['primary-500']}; }}"
            f"QPushButton:disabled {{ background: none; color: {_tc['text-tertiary']}; }}"
        )
        _occ_text_btn_style = (
            f"QPushButton {{ background: none; color: {_tc['text-secondary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; font-weight: {_tw}; "
            f"padding: 0 8px; min-height: {_th}px; max-height: {_th}px; min-width: {_th}px; font-size: {self._tk_f}px; }}"
            f"QPushButton:hover {{ background-color: {_tc['surface-hover']}; color: {_tc['text-primary']}; }}"
            f"QPushButton:pressed {{ background-color: {_tc['primary-50']}; color: {_tc['primary-500']}; }}"
        )

        # Spacer-separator before occ group (20px gap via margins + 1px line)
        self._occ_sep_toolbar = QFrame()
        self._occ_sep_toolbar.setFixedWidth(1)
        self._occ_sep_toolbar.setFixedHeight(_th - 6)
        self._occ_sep_toolbar.setContentsMargins(10, 0, 10, 0)
        self._occ_sep_toolbar.setStyleSheet(
            f"background-color: {_tc['border-subtle']}; margin-left: 10px; margin-right: 6px;"
        )
        self._occ_sep_toolbar.setVisible(False)
        self._single_row_layout.addWidget(self._occ_sep_toolbar)

        # Occurrence nav: ◀ 2/5 ▶
        self._occ_btn_prev = QPushButton("\u25c0")
        self._occ_btn_prev.setFixedSize(_th, _th)
        self._occ_btn_prev.setStyleSheet(_occ_btn_style)
        self._occ_btn_prev.clicked.connect(self._prev_occurrence)
        self._occ_btn_prev.setVisible(False)
        self._single_row_layout.addWidget(self._occ_btn_prev)

        self._occ_pos_label = QLabel("0 / 0")
        self._occ_pos_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._occ_pos_label.setFixedHeight(_th)
        self._occ_pos_label.setStyleSheet(
            f"font-weight: 600; font-size: {self._tk_f}px; color: {_tc['text-primary']}; min-width: 36px;"
        )
        self._occ_pos_label.setVisible(False)
        self._single_row_layout.addWidget(self._occ_pos_label)

        self._occ_btn_next = QPushButton("\u25b6")
        self._occ_btn_next.setFixedSize(_th, _th)
        self._occ_btn_next.setStyleSheet(_occ_btn_style)
        self._occ_btn_next.clicked.connect(self._next_occurrence)
        self._occ_btn_next.setVisible(False)
        self._single_row_layout.addWidget(self._occ_btn_next)

        # Occurrence count badge (small circle in nav bar)
        self._occ_badge = QLabel("")
        self._occ_badge.setFixedSize(20, 20)
        self._occ_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._occ_badge.setStyleSheet(
            f"font-size: 9px; font-weight: 700; color: white; "
            f"background: {_tc['primary-500']}; border-radius: 10px; border: none;"
        )
        self._occ_badge.setVisible(False)
        self._single_row_layout.addWidget(self._occ_badge)

        # Occurrence title — hidden stub (text shown via badge instead)
        self._occ_title = QLabel("", self)
        self._occ_title.setFixedSize(0, 0)
        self._occ_title.setVisible(False)

        self._occ_btn_skip_file = QPushButton("Skip", self)
        self._occ_btn_skip_file.setObjectName("occBtnSkipFile")
        self._occ_btn_skip_file.setFixedSize(0, 0)
        self._occ_btn_skip_file.setVisible(False)
        self._occ_btn_skip_file.clicked.connect(lambda: self.skip_file_requested.emit())

        # Trailing stretch — closes the centered layout
        self._single_row_layout.addStretch(1)

        # Keep _occ_info for compatibility but hide it
        self._occ_info = QLabel("", self)
        self._occ_info.setVisible(False)

        # Occ Select All / Deselect All — hidden stubs (main All/None already exist)
        # Parent to self to prevent stray top-level windows
        self._occ_btn_sel_all = QPushButton("", self)
        self._occ_btn_sel_all.setFixedSize(0, 0)
        self._occ_btn_sel_all.setVisible(False)
        self._occ_btn_sel_all.clicked.connect(self._select_all_pages)

        self._occ_btn_desel_all = QPushButton("", self)
        self._occ_btn_desel_all.setFixedSize(0, 0)
        self._occ_btn_desel_all.setVisible(False)
        self._occ_btn_desel_all.clicked.connect(self._select_no_pages)

        # Collect all occ toolbar widgets for batch show/hide
        self._occ_toolbar_widgets = [
            self._occ_sep_toolbar, self._occ_btn_prev, self._occ_pos_label,
            self._occ_btn_next, self._occ_badge,
        ]

        # Hidden dummy _occ_panel for backward compatibility
        self._occ_panel = QWidget(self)
        self._occ_panel.setVisible(False)
        self._occ_panel.setFixedSize(0, 0)

        # Occurrence state
        self._occurrences: list = []
        self._current_occ_idx: int = -1

        # ════════════════════════════════════════════════════════════════
        # NNF BAR — Name Not Found action bar (shown during batch signing)
        # ════════════════════════════════════════════════════════════════
        self._nnf_active = False
        self._nnf_is_confirm_mode = False  # False = NNF, True = confirm placement
        self._nnf_bar = QWidget(self)
        nnf_layout = QVBoxLayout(self._nnf_bar)
        nnf_layout.setContentsMargins(10, 8, 10, 8)
        nnf_layout.setSpacing(6)

        # Action button styling constants
        _nnf_r = _tr  # 6px (uniform radius)
        _nnf_f = 11   # 11px font for buttons
        _nnf_h = 28   # 28px button height

        # Row 1: Icon + info label (word wrap)
        _nnf_row1 = QHBoxLayout()
        _nnf_row1.setSpacing(6)
        self._nnf_icon = QLabel("")
        self._nnf_icon.setFixedWidth(20)
        self._nnf_icon.setStyleSheet(f"font-size: 14px; background: transparent; border: none;")
        _nnf_row1.addWidget(self._nnf_icon)

        self._nnf_info = QLabel("")
        self._nnf_info.setWordWrap(True)
        self._nnf_info.setStyleSheet(
            f"font-size: 11px; font-weight: 500; color: {_tc['text-primary']}; "
            f"background: transparent; border: none; padding: 0;"
        )
        _nnf_row1.addWidget(self._nnf_info, 1)
        nnf_layout.addLayout(_nnf_row1)

        # Row 2: [Sign here] [Stop signing] — equal width
        _nnf_row2 = QHBoxLayout()
        _nnf_row2.setSpacing(6)

        self._nnf_btn_sign_here = QPushButton(tr("nnf_btn_sign_here"))
        self._nnf_btn_sign_here.setObjectName("nnfBtnSignHere")
        self._nnf_btn_sign_here.setFixedHeight(_nnf_h)
        self._nnf_btn_sign_here.setStyleSheet(
            f"QPushButton#nnfBtnSignHere {{ background-color: {_tc['success-500']}; color: white; "
            f"border: none; border-radius: {_nnf_r}px; font-weight: 600; padding: 0 12px; "
            f"font-size: {_nnf_f}px; }}"
            f"QPushButton#nnfBtnSignHere:hover {{ background-color: {_tc['success-600']}; }}"
            f"QPushButton#nnfBtnSignHere:pressed {{ background-color: {_tc['success-700']}; }}"
        )
        self._nnf_btn_sign_here.clicked.connect(self._nnf_on_sign_here)
        _nnf_row2.addWidget(self._nnf_btn_sign_here, 1)

        self._nnf_btn_cancel = QPushButton(tr("nf_btn_cancel_all"))
        self._nnf_btn_cancel.setObjectName("nnfBtnCancel")
        self._nnf_btn_cancel.setFixedHeight(_nnf_h)
        self._nnf_btn_cancel.setStyleSheet(
            f"QPushButton#nnfBtnCancel {{ background-color: {_tc['error-500']}; color: {_tc['text-on-primary']}; "
            f"border: none; border-radius: {_nnf_r}px; font-weight: 600; "
            f"padding: 0 12px; font-size: {_nnf_f}px; }}"
            f"QPushButton#nnfBtnCancel:hover {{ background-color: {_tc['error-600']}; }}"
            f"QPushButton#nnfBtnCancel:pressed {{ background-color: {_tc['error-700']}; }}"
        )
        self._nnf_btn_cancel.clicked.connect(self._nnf_on_cancel)
        _nnf_row2.addWidget(self._nnf_btn_cancel, 1)

        nnf_layout.addLayout(_nnf_row2)

        # Row 3: [Skip page] [Skip file] — equal width
        _nnf_row3 = QHBoxLayout()
        _nnf_row3.setSpacing(6)

        _skip_btn_qss = (
            f"background-color: {_tc['text-tertiary']}; color: {_tc['text-on-primary']}; "
            f"border: none; border-radius: {_nnf_r}px; font-weight: 600; "
            f"padding: 0 12px; font-size: {_nnf_f}px;"
        )

        self._nnf_btn_skip_page = QPushButton(tr("nf_btn_skip_page"))
        self._nnf_btn_skip_page.setObjectName("nnfBtnSkipPage")
        self._nnf_btn_skip_page.setFixedHeight(_nnf_h)
        self._nnf_btn_skip_page.setStyleSheet(
            f"QPushButton#nnfBtnSkipPage {{ {_skip_btn_qss} }}"
            f"QPushButton#nnfBtnSkipPage:hover {{ background-color: {_tc['text-secondary']}; }}"
            f"QPushButton#nnfBtnSkipPage:pressed {{ background-color: {_tc['text-primary']}; }}"
        )
        self._nnf_btn_skip_page.clicked.connect(self._nnf_on_skip_page)
        _nnf_row3.addWidget(self._nnf_btn_skip_page, 1)

        self._nnf_btn_skip_file = QPushButton(tr("nf_btn_skip_file"))
        self._nnf_btn_skip_file.setObjectName("nnfBtnSkipFile")
        self._nnf_btn_skip_file.setFixedHeight(_nnf_h)
        self._nnf_btn_skip_file.setStyleSheet(
            f"QPushButton#nnfBtnSkipFile {{ {_skip_btn_qss} }}"
            f"QPushButton#nnfBtnSkipFile:hover {{ background-color: {_tc['text-secondary']}; }}"
            f"QPushButton#nnfBtnSkipFile:pressed {{ background-color: {_tc['text-primary']}; }}"
        )
        self._nnf_btn_skip_file.clicked.connect(self._nnf_on_skip_file)
        _nnf_row3.addWidget(self._nnf_btn_skip_file, 1)

        nnf_layout.addLayout(_nnf_row3)

        # Row 4: Apply to all files checkbox
        self._nnf_remember = QCheckBox(tr("nf_remember"))
        self._nnf_remember.setStyleSheet(checkbox_qss(dark=False))
        self._nnf_remember.setToolTip(tr("nnf_remember_tip"))
        nnf_layout.addWidget(self._nnf_remember)

        # Place Default button — hidden in NNF bar, shown programmatically
        self._nnf_btn_place_default = QPushButton(tr("nnf_btn_place_default"), self._nnf_bar)
        self._nnf_btn_place_default.setObjectName("nnfBtnDefault")
        self._nnf_btn_place_default.setFixedHeight(0)
        self._nnf_btn_place_default.setVisible(False)
        self._nnf_btn_place_default.clicked.connect(self._nnf_on_place_default)

        # NNF bar is NOT added to controls_container — main_window places it
        # as a standalone row below the splitter.
        self._nnf_bar.setVisible(False)

        # Info label
        self._info = QLabel(tr("select_pdf_hint"))
        self._info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._info.setMinimumWidth(0)
        self._info.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._info.setStyleSheet(f"color: {_tc['text-tertiary']}; font-size: 10px; padding: 2px;")
        layout.addWidget(self._info)

        # Forward mouse events de la canvas
        self._canvas.mouse_press.connect(self._on_mouse_press)
        self._canvas.mouse_move.connect(self._on_mouse_move)
        self._canvas.mouse_release.connect(self._on_mouse_release)
        self._canvas.context_menu_requested.connect(self._on_canvas_context_menu)
        self._canvas.zoom_changed.connect(self._on_zoom_changed)
        self._canvas.pan_requested.connect(self._on_pan)

    # == Theme Support ========================================================

    def apply_theme(self, is_dark: bool):
        """Update inline styles for dark/light theme."""
        self._is_dark = is_dark
        c = get_colors(is_dark)

        # -- Primary action buttons --
        btn_bg = c['primary-500']
        btn_hover = c['primary-600']
        btn_pressed = c['primary-700']

        # -- Disabled button states (derived from primary tints) --
        btn_dis_bg = c['primary-100']
        btn_dis_fg = c['primary-50']

        # -- Checkbox --
        chk_bg = c['surface-secondary']
        chk_border = c['primary-500']

        # -- Text colors --
        text_fg = c['text-primary']
        text_on_primary = c['text-on-primary']
        info_fg = c['text-tertiary']

        # -- Occurrence bar --
        occ_title_bg = c['primary-500']
        occ_title_border = c['primary-700']
        occ_info_bg = c['primary-600']
        occ_info_border = c['primary-500']

        # -- Surfaces / backgrounds --
        surface_bg = c['surface-primary']
        surface_secondary = c['surface-secondary']
        surface_tertiary = c['surface-tertiary']
        scroll_bg = c['surface-tertiary']

        # -- Spinner / form elements --
        spin_bg = c['surface-primary']
        spin_border = c['border-default']
        spin_focus = c['border-focus']

        # -- Error / NNF bar --
        error_bg = c['error-500']
        border_subtle = c['border-subtle']

        # ── Toolbar tokens for theme styles ──
        _th = self._tk_h    # 26
        _tr = self._tk_r    # 5
        _tw = self._tk_w    # 500
        _tf = self._tk_f    # 10
        _tnf = self._tk_nf  # 9
        _tmw = self._tk_mw  # 36
        _ci = self._tk_chk  # 14
        _cf = self._tk_chkf # 10
        _pad = BTN_PAD_TOOLBAR_TEXT  # "0 8px"

        # Nav button style helper
        def _nav_btn_qss_theme(obj_name):
            return (
                f"QPushButton#{obj_name} {{ background: none; color: {c['text-primary']}; "
                f"border: none; border-radius: {RADIUS['sm']}px; padding: 0; font-weight: {_tw}; font-size: {_tf}px; "
                f"min-width: {_th}px; min-height: {_th}px; max-width: {_th}px; max-height: {_th}px; }}"
                f"QPushButton#{obj_name}:hover {{ background-color: {c['surface-hover']}; color: {c['text-primary']}; }}"
                f"QPushButton#{obj_name}:pressed {{ background-color: {c['primary-50']}; color: {c['primary-500']}; }}"
                f"QPushButton#{obj_name}:disabled {{ background: none; color: {c['text-tertiary']}; }}"
            )

        _sel_style = (
            f"QToolButton {{ background: {c['surface-tertiary']}; color: {c['text-primary']}; "
            f"border: 1px solid {c['border-subtle']}; border-radius: {RADIUS['sm']}px; padding: 0 10px; "
            f"min-height: {_th}px; max-height: {_th}px; "
            f"font-size: {_tf}px; font-weight: {_tw}; }}"
            f"QToolButton:hover {{ background-color: {c['surface-hover']}; color: {c['text-primary']}; }}"
            f"QToolButton:pressed {{ background-color: {c['primary-50']}; color: {c['primary-500']}; }}"
            f"QToolButton:disabled {{ background: {c['surface-tertiary']}; color: {c['text-tertiary']}; "
            f"border-color: {c['border-subtle']}; }}"
        )
        _tb_style = (
            f"QToolButton {{ background: none; color: {c['text-primary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; padding: 0; font-weight: {_tw}; "
            f"font-size: {_tf}px; "
            f"min-width: {_th}px; min-height: {_th}px; max-width: {_th}px; max-height: {_th}px; }}"
            f"QToolButton:hover {{ background-color: {c['surface-hover']}; color: {c['text-primary']}; }}"
            f"QToolButton:pressed {{ background-color: {c['primary-50']}; color: {c['primary-500']}; }}"
        )
        _occ_btn_style = (
            f"QPushButton {{ background: none; color: {c['text-primary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; font-weight: {_tw}; "
            f"padding: 0 8px; min-height: {_th}px; max-height: {_th}px; min-width: {_th}px; font-size: {_tf}px; }}"
            f"QPushButton:hover {{ background-color: {c['surface-hover']}; color: {c['text-primary']}; }}"
            f"QPushButton:pressed {{ background-color: {c['primary-50']}; color: {c['primary-500']}; }}"
            f"QPushButton:disabled {{ background: none; color: {c['text-tertiary']}; }}"
        )
        # Nav buttons (first, prev, next, last)
        for _obj_name, _btn in [
            ("navBtnFirst", self._btn_first_page),
            ("navBtnPrev", self._btn_prev),
            ("navBtnNext", self._btn_next),
            ("navBtnLast", self._btn_last_page),
        ]:
            _btn.setStyleSheet(_nav_btn_qss_theme(_obj_name))
            _btn.setFixedSize(_th, _th)

        for btn in [self._btn_sel_all, self._btn_sel_none, self._btn_sel_first, self._btn_sel_last]:
            btn.setStyleSheet(_sel_style)
            btn.setFixedHeight(_th)
        for btn in [self._btn_zm, self._btn_zp]:
            btn.setStyleSheet(_tb_style)
            btn.setFixedSize(_th, _th)
        # Rotation buttons are hidden 0×0 stubs — skip resizing
        for btn in [self._occ_btn_prev, self._occ_btn_next, self._occ_btn_sel_all, self._occ_btn_desel_all]:
            btn.setStyleSheet(_occ_btn_style)
            btn.setFixedHeight(_th)
        self._occ_btn_skip_file.setStyleSheet(
            f"QPushButton {{ background: {c['warning-500']}; color: white; "
            f"border: none; border-radius: {RADIUS['sm']}px; font-weight: 600; "
            f"padding: 0 10px; font-size: {_tf}px; }}"
            f"QPushButton:hover {{ background: {c['warning-600']}; }}"
        )
        self._occ_btn_skip_file.setFixedHeight(_th)

        # NNF cancel button — solid error background
        self._nnf_btn_cancel.setStyleSheet(
            f"QPushButton#nnfBtnCancel {{ background-color: {error_bg}; color: {text_on_primary}; "
            f"border: none; border-radius: {_tr}px; font-weight: {_tw}; "
            f"padding: {_pad}; font-size: {_tf}px; "
            f"min-height: {_th}px; max-height: {_th}px; }}"
            f"QPushButton#nnfBtnCancel:hover {{ background-color: {c['error-600']}; }}"
            f"QPushButton#nnfBtnCancel:pressed {{ background-color: {c['error-700']}; }}"
        )

        # Toolbar-compact checkbox style (13px indicator)
        _chk_ind = 13
        _chk_tpl = (
            f"QCheckBox {{ font-size: {_tf}px; color: {c['text-primary']}; spacing: 4px; }} "
            f"QCheckBox::indicator {{ width: {_chk_ind}px; height: {_chk_ind}px; "
            f"  border: 1.5px solid {c['border-default']}; border-radius: 3px; "
            f"  background-color: {c['surface-primary']}; }} "
            f"QCheckBox::indicator:checked {{ "
            f"  background-color: {c['success-500']}; border-color: {c['success-500']}; }} "
            f"QCheckBox::indicator:hover {{ border-color: {c['success-500']}; }}"
        )
        self._page_check.setStyleSheet(_chk_tpl)

        # Row labels: toolbar section titles
        _row_label_style = f"font-size: 11px; font-weight: 500; color: {c['text-primary']}; padding-right: 4px;"
        for _rl in [self._lbl_page_ctrl, self._lbl_sel_ctrl, self._lbl_sig_ctrl]:
            _rl.setStyleSheet(_row_label_style)

        # Select row label
        if hasattr(self, '_sel_row_label'):
            self._sel_row_label.setStyleSheet(
                f"font-size: 11px; font-weight: 500; color: {c['text-secondary']}; padding-right: 2px;"
            )

        # Separators
        _sep_style = f"background-color: {c['border-subtle']}; margin: 0 4px;"
        for _sep in [getattr(self, '_occ_sep_toolbar', None)]:
            if _sep:
                _sep.setStyleSheet(_sep_style)

        # NNF bar theme -- compact single-row bar
        self._nnf_icon.setStyleSheet(f"font-size: 14px; background: transparent; border: none;")
        self._nnf_info.setStyleSheet(
            f"font-size: {_tf}px; font-weight: 500; color: {c['text-primary']}; "
            f"background: transparent; border: none; padding: 0;"
        )
        self._nnf_remember.setStyleSheet(checkbox_qss(dark=is_dark))

        self._info.setStyleSheet(f"color: {info_fg}; font-size: {_tf}px; padding: 2px;")
        self._sel_info.setStyleSheet(f"font-size: {_tf}px; color: {c['text-primary']}; padding: 0 8px;")
        self._page_total_label.setStyleSheet(f"font-size: {_tf}px; font-weight: {_tw}; color: {c['text-primary']}; padding: 0 2px;")
        self._page_spin.setStyleSheet(
            f"QLineEdit#pageNavSpin {{ border: 1px solid {c['border-default']}; border-radius: {RADIUS['sm']}px; "
            f"padding: 0; font-size: {_tf}px; font-weight: 600; "
            f"background: {c['surface-primary']}; color: {c['text-primary']}; "
            f"min-height: 0px; max-height: 26px; }}"
            f"QLineEdit#pageNavSpin:focus {{ border-color: {c['border-focus']}; }}"
        )
        self._zoom_label.setStyleSheet(
            f"font-size: {_tf}px; font-weight: {_tw}; font-family: 'Courier New', 'Menlo', monospace; "
            f"color: {c['text-primary']}; background: transparent; padding: 0 4px;"
        )
        self._zoom_label.setMinimumWidth(48)

        self._occ_title.setStyleSheet(
            f"font-weight: 600; font-size: {_tf}px; padding: 3px 6px; color: {text_on_primary}; "
            f"background-color: {occ_title_bg}; border: 1px solid {occ_title_border}; border-radius: {_tr}px;"
        )
        self._occ_info.setStyleSheet(
            f"font-size: {_tf}px; padding: 3px 6px; color: {text_on_primary}; "
            f"background-color: {occ_info_bg}; border: 1px solid {occ_info_border}; border-radius: {_tr}px;"
        )
        self._occ_pos_label.setStyleSheet(f"font-weight: 600; font-size: {_tf}px; color: {text_fg};")

        self._rotation_spin.setStyleSheet(
            f"QSpinBox {{ border: 1px solid {spin_border}; border-radius: {_tr}px; "
            f"padding: 0 24px 0 2px; font-size: {_tf}px; background: {spin_bg}; color: {text_fg}; }}"
            f"QSpinBox:focus {{ border-color: {spin_focus}; }}"
        )

        # Scroll area background = neutral grey (not white — avoids "white margins" look)
        # Canvas stays white (it's the PDF page paper)
        _sa_bg = c['surface-hover']
        self._scroll_area.setStyleSheet(
            f"QScrollArea#previewScrollArea {{ background-color: {_sa_bg}; border: none; border-radius: 0; }}"
            f"QScrollArea#previewScrollArea > QWidget > QWidget {{ background-color: {_sa_bg}; }}"
        )
        if self._canvas._has_pixmap:
            self._canvas.setStyleSheet(f"background-color: {surface_bg};")
        else:
            self._canvas.setStyleSheet("background-color: transparent;")

        # Controls container (preview toolbar) theme refresh — no shadow
        self.controls_container.setStyleSheet(
            f"QWidget#previewToolbar {{ "
            f"border-top: 1px solid {border_subtle}; "
            f"background-color: {surface_secondary}; "
            f"}}"
        )
        self.controls_container.setGraphicsEffect(None)

    # == Public API ==========================================================

    def _set_occ_toolbar_visible(self, visible: bool):
        """Show or hide occurrence widgets inline in the single-row toolbar."""
        for w in self._occ_toolbar_widgets:
            w.setVisible(visible)
        if not visible:
            self._occ_btn_skip_file.setVisible(False)

    @property
    def toolbar_widget(self):
        """Return the controls container so main_window can reparent it."""
        return self.controls_container

    def load_pdf(self, path: str, page_num: int = 0, preserve_zoom: bool = False):
        """Incarca un PDF pentru preview."""
        if not path or not os.path.isfile(path):
            self.clear()
            return

        try:
            if self._pdf_doc:
                self._pdf_doc.close()

            # Invalidate page render cache for the previous PDF
            self._page_cache.invalidate()

            self._pdf_path = path
            # Buffered open: fitz.open(path) would keep this file locked for
            # as long as it is previewed, and signing with "overwrite
            # original" then fails on our own handle.
            self._pdf_doc = open_without_locking(path)
            self._total_pages = len(self._pdf_doc)
            self._page_num = max(0, min(page_num, self._total_pages - 1))

            page = self._pdf_doc[self._page_num]
            self._page_w_pt = page.rect.width
            self._page_h_pt = page.rect.height

            # Enable all toolbar controls (they're always visible, just disabled when no PDF)
            _all_enable = [self._btn_first_page, self._btn_prev, self._btn_next,
                           self._btn_last_page, self._btn_zm, self._btn_zp,
                           self._page_check,
                           self._btn_sel_all, self._btn_sel_none]
            for w in _all_enable:
                w.setEnabled(True)
            self._sig_controls_bar.setVisible(True)
            self._stamp_controls_bar.setVisible(True)
            if not preserve_zoom:
                self._user_zoom_factor = 1.0
                self._zoom_label.setText("100%")
            self._placed_stamps.clear()
            self._signing_plan = None
            self._text_highlights.clear()
            self._init_selection_from_config()
            self._update_nav()
            self._sync_manual_toolbar_visibility()
            self._render_page()
            self._update_stamp_overlay()

            name = os.path.basename(path)
            features = inspect_pdf_features(path)
            if features.is_dynamic_xfa:
                self._info.setText(
                    f"{name} \u2022 {self._total_pages} pag. \u2022 "
                    f"{tr('pdf_xfa_preview_hint')}"
                )
            else:
                self._info.setText(
                    f"{name} \u2022 {self._total_pages} pag. \u2022 "
                    f"{tr('drag_stamp_hint')}"
                )
            self._info.setToolTip(path)
            self._update_plan_info()
        except Exception as e:
            log.warning(f"Could not load PDF: {e}")
            self.clear()

    def set_extra_variables(self, extra_vars: dict):
        """Set extra variables for stamp text resolution (profile tags, etc.)."""
        self._extra_variables = extra_vars or {}

    def set_stamp(self, config: StampConfig, prefer_page: int = -1, rescan: bool = True):
        """Seteaza stampila de afisat si calculeaza pozitia initiala.

        Args:
            prefer_page: 0-based page to prefer when selecting the initial
                occurrence.  When >= 0, the occurrence scanner starts from the
                first occurrence on this page instead of always starting at
                occurrence 0 (which may be on a different page).
            rescan: if False, skip the expensive name occurrence scan (use when
                only position/side changed, not name variants or stamp).
        """
        self._stamp_config = config
        self._signing_plan = None
        self._text_highlights.clear()
        if config and self._pdf_doc:
            self._init_selection_from_config()
            if (config.placement.page in ("text_pages", "custom_selection", "best_match")
                    and self._selected_pages
                    and (self._page_num + 1) not in self._selected_pages):
                self._page_num = min(self._selected_pages) - 1
                page = self._pdf_doc[self._page_num]
                self._page_w_pt = page.rect.width
                self._page_h_pt = page.rect.height
                self._update_nav()
                self._render_page()
            self._calculate_initial_position()
            self._update_stamp_overlay()
            if rescan and not self._manual_control:
                self._scan_name_occurrences(prefer_page=prefer_page)
            elif self._manual_control:
                self._set_occ_toolbar_visible(False)
            self._sync_manual_toolbar_visibility()
            self._update_plan_info()
        elif not config:
            self._update_stamp_overlay()
            self._set_occ_toolbar_visible(False)
            self._update_plan_info()

    def clear(self):
        """Curata preview-ul."""
        if self._pdf_doc:
            self._pdf_doc.close()
        self._pdf_doc = None
        self._pdf_path = None
        self._total_pages = 0
        self._page_num = 0
        self._stamp_config = None
        self._selected_pages.clear()
        self._placed_stamps.clear()
        self._signing_plan = None
        self._text_highlights.clear()
        self._page_pixmap = None
        self._composite_pixmap = None
        self._page_cache.invalidate()
        self._canvas.set_pixmap(None)
        # Disable all toolbar controls (keep visible but greyed out)
        _all_disable = [self._btn_first_page, self._btn_prev, self._btn_next,
                        self._btn_last_page, self._btn_zm, self._btn_zp,
                        self._page_check,
                        self._btn_sel_all, self._btn_sel_none]
        for w in _all_disable:
            w.setEnabled(False)
        self._sig_controls_bar.setVisible(False)
        self._stamp_controls_bar.setVisible(False)
        self._set_occ_toolbar_visible(False)
        self._occ_btn_skip_file.setVisible(False)
        self._sel_info.setVisible(False)
        self._sync_manual_toolbar_visibility()
        self._info.setText("Selecta\u021bi un fi\u0219ier PDF din list\u0103.")

    def set_page_format(self, w_pt: float, h_pt: float):
        """
        Setează formatul de pagină pentru constraingerea aspect ratio.
        w_pt=0, h_pt=0 => auto (din PDF).
        """
        self._format_w_pt = w_pt
        self._format_h_pt = h_pt
        if self._pdf_doc:
            self._render_page()
            if self._stamp_config:
                self._calculate_initial_position()
                self._update_stamp_overlay()

    def get_stamp_position_pt(self) -> Tuple[float, float]:
        """Returneaza pozitia curenta a stampilei (x, y) in puncte PDF."""
        return self._stamp_x_pt, self._stamp_y_pt

    def get_selected_pages(self) -> List[int]:
        """Returneaza paginile selectate (1-based), sortate."""
        return sorted(self._selected_pages)

    def set_selected_pages(self, pages: List[int]):
        """Seteaza explicit paginile selectate (1-based)."""
        self._selected_pages = set(pages)
        self._update_nav()
        self._update_stamp_overlay()

    def _set_page_selection(self, pages: Set[int]):
        """Set page selection to a specific set (for undo/redo)."""
        self._selected_pages = set(pages)
        self._update_nav()
        self._update_stamp_overlay()

    # == Selectie pagini =====================================================

    def _refresh_signing_plan(self):
        """Resolve the shared preview/signing plan for the current stamp."""
        self._signing_plan = None
        self._text_highlights.clear()
        if self._manual_control:
            return None
        if not self._stamp_config or not self._pdf_doc or not self._pdf_path:
            return None
        try:
            plan = resolve_stamp_plan(
                self._pdf_path,
                self._stamp_config,
                filename=os.path.basename(self._pdf_path),
                total_pages=self._total_pages,
                extra_vars=self._extra_variables,
            )
            self._signing_plan = plan
            self._text_highlights = [
                {
                    "page": match.page_index + 1,
                    "rect": fitz.Rect(match.x0, match.y0, match.x1, match.y1),
                    "variant": match.variant_found,
                }
                for match in plan.matches
            ]
            return plan
        except Exception as exc:
            log.warning("Preview signing-plan resolution failed: %s", exc)
            return None

    def _update_plan_info(self):
        """Show template validation status in the preview footer."""
        if not self._pdf_doc or not self._pdf_path:
            return

        name = os.path.basename(self._pdf_path)
        base = f"{name} \u2022 {self._total_pages} pag."
        if self._manual_control:
            self._info.setText(f"{base} \u2022 {tr('manual_place_hint')}")
            return
        plan = self._signing_plan
        cfg = self._stamp_config
        if cfg is None or plan is None:
            self._info.setText(f"{base} \u2022 {tr('drag_stamp_hint')}")
            return

        if plan.skipped:
            self._info.setText(
                f"{base} \u2022 {tr('preview_template_invalid', reason=plan.skip_reason or tr('skip_reason_name_not_found'))}"
            )
            return

        if cfg.placement.page == "text_pages" or cfg.placement.mode == "auto_detect":
            match_pages = sorted({m["page"] for m in self._text_highlights})
            if match_pages:
                pages = ", ".join(str(p) for p in match_pages[:5])
                if len(match_pages) > 5:
                    pages += "..."
                self._info.setText(
                    f"{base} \u2022 {tr('preview_template_valid', count=len(self._text_highlights), pages=pages)}"
                )
                return
            if plan.warnings:
                self._info.setText(
                    f"{base} \u2022 {tr('preview_template_warning', reason=plan.warnings[0])}"
                )
                return

        self._info.setText(f"{base} \u2022 {tr('drag_stamp_hint')}")

    def _init_selection_from_config(self):
        """Initializeaza selectia paginilor pe baza config-ului stampilei."""
        if not self._stamp_config or self._total_pages == 0:
            return

        if self._manual_control:
            self._selected_pages = set(range(1, self._total_pages + 1))
            self._update_nav()
            return

        cfg = self._stamp_config
        page_mode = cfg.placement.page
        plan = self._refresh_signing_plan()

        if plan and (plan.target_pages or plan.skipped):
            self._selected_pages = set(plan.selected_pages_1based)
            self._update_nav()
            return

        if page_mode == "first":
            self._selected_pages = {1}
        elif page_mode == "last":
            self._selected_pages = {self._total_pages}
        elif page_mode == "all":
            self._selected_pages = set(range(1, self._total_pages + 1))
        elif page_mode == "custom" and cfg.placement.page_number:
            pn = max(1, min(cfg.placement.page_number, self._total_pages))
            self._selected_pages = {pn}
        elif page_mode == "custom_selection" and cfg.placement.selected_pages:
            self._selected_pages = {
                p for p in cfg.placement.selected_pages
                if 1 <= p <= self._total_pages
            }
        elif page_mode == "text_pages":
            self._selected_pages = set()
        else:
            # Default: prima pagina
            self._selected_pages = {1}

        self._update_nav()

    def _on_page_check_toggled(self, checked: bool):
        """Cand utilizatorul bifeaza/debifeaza pagina curenta."""
        page_1based = self._page_num + 1
        if checked:
            self._selected_pages.add(page_1based)
        else:
            self._selected_pages.discard(page_1based)

        self._update_selection_info()
        self._update_nav_btn_colors()
        self._update_stamp_overlay()
        self._emit_selection_changed()

    def _select_all_pages(self):
        """Selecteaza toate paginile."""
        self._selected_pages = set(range(1, self._total_pages + 1))
        self._update_nav()
        self._update_stamp_overlay()
        self._emit_selection_changed()

    def _select_no_pages(self):
        """Deselecteaza toate paginile."""
        self._selected_pages.clear()
        self._update_nav()
        self._update_stamp_overlay()
        self._emit_selection_changed()

    def _select_first_page(self):
        """Selecteaza doar prima pagina."""
        self._selected_pages = {1}
        self._page_num = 0
        self._on_page_changed()
        self._emit_selection_changed()

    def _select_last_page(self):
        """Selecteaza doar ultima pagina."""
        self._selected_pages = {self._total_pages}
        self._page_num = self._total_pages - 1
        self._on_page_changed()
        self._emit_selection_changed()

    def _emit_selection_changed(self):
        """Emite semnalul cu paginile selectate."""
        pages = sorted(self._selected_pages)
        self.page_selection_changed.emit(pages)

    # ── Name occurrence scanning ─────────────────────────────────────────

    def _scan_name_occurrences(self, prefer_page: int = -1):
        """Scan PDF for name variants (auto-detect mode) and show results.

        Args:
            prefer_page: 0-based page to prefer.  When >= 0, the initial
                occurrence index is set to the first occurrence found on this
                page (so the preview stays on that page instead of jumping to
                the very first occurrence which may be on page 1).
        """
        self._occurrences.clear()
        self._current_occ_idx = -1

        if self._manual_control:
            self._set_occ_toolbar_visible(False)
            return

        if not self._pdf_doc or not self._stamp_config:
            self._set_occ_toolbar_visible(False)
            return

        if self._stamp_config.placement.mode != "auto_detect":
            self._set_occ_toolbar_visible(False)
            return

        variants = self._stamp_config.placement.auto_detect.name_variants
        if not variants:
            self._set_occ_toolbar_visible(False)
            return

        # Search all pages with case-insensitive matching
        for page_num in range(len(self._pdf_doc)):
            page = self._pdf_doc[page_num]
            for variant in variants:
                v = variant.strip()
                if not v:
                    continue
                # Build case variants
                search_terms = {v, v.upper(), v.title(), v.lower()}
                parts = v.split()
                if len(parts) >= 2:
                    search_terms.add(f"{parts[0].title()} {' '.join(p.upper() for p in parts[1:])}")
                    search_terms.add(f"{parts[0].upper()} {' '.join(p.title() for p in parts[1:])}")

                found = False
                for term in search_terms:
                    rects = page.search_for(term)
                    for rect in rects:
                        self._occurrences.append({
                            "page_num": page_num, "variant": term, "rect": rect,
                        })
                        found = True
                    if found:
                        break

                # Fallback: full-text case-insensitive
                if not found:
                    page_text = page.get_text("text")
                    if v.lower() in page_text.lower():
                        idx = page_text.lower().find(v.lower())
                        matched = page_text[idx:idx + len(v)]
                        rects = page.search_for(matched)
                        for rect in rects:
                            self._occurrences.append({
                                "page_num": page_num, "variant": matched, "rect": rect,
                            })

        # Score and sort occurrences by likelihood of being the signature spot
        if self._occurrences and len(self._occurrences) > 1:
            try:
                from ..core.name_finder import score_location_composite, NameLocation
                total_pages = len(self._pdf_doc)
                for occ in self._occurrences:
                    page = self._pdf_doc[occ["page_num"]]
                    rect = occ["rect"]
                    loc = NameLocation(
                        page_num=occ["page_num"],
                        x0=rect.x0, y0=rect.y0, x1=rect.x1, y1=rect.y1,
                        variant_found=occ["variant"],
                    )
                    occ["score"] = score_location_composite(page, loc, occ["page_num"], total_pages)
                self._occurrences.sort(key=lambda o: o.get("score", 0), reverse=True)
            except Exception:
                pass  # fallback: keep original order

        # Update UI — compact labels for single-row toolbar
        if self._occurrences:
            self._set_occ_toolbar_visible(True)
            self._current_occ_idx = 0
            n = len(self._occurrences)
            # Badge shows count
            _rtc = get_colors(getattr(self, '_is_dark', False))
            if hasattr(self, '_occ_badge'):
                self._occ_badge.setText(str(n))
                self._occ_badge.setStyleSheet(
                    f"font-size: 9px; font-weight: 700; color: white; "
                    f"background: {_rtc['primary-500']}; border-radius: 10px; border: none;")
            self._occ_title.setText(f"{n} found")
            self._update_occ_display()
        else:
            # No text-layer occurrences — hide toolbar (OCR may have placed
            # the stamp successfully, so a red "0" badge would be misleading)
            self._set_occ_toolbar_visible(False)

    def _update_occ_display(self):
        total = len(self._occurrences)
        if total == 0:
            return
        idx = self._current_occ_idx
        self._occ_btn_prev.setEnabled(idx > 0)
        self._occ_btn_next.setEnabled(idx < total - 1)
        self._occ_pos_label.setText(f"{idx + 1} / {total}")
        occ = self._occurrences[idx]
        self._occ_info.setText(
            tr("occ_page_variant", p=occ['page_num'] + 1, v=occ['variant'])
        )
        # Jump to the page with this occurrence
        self._page_num = occ["page_num"]
        self._on_page_changed()

    def _prev_occurrence(self):
        if self._current_occ_idx > 0:
            self._current_occ_idx -= 1
            self._update_occ_display()

    def _next_occurrence(self):
        if self._current_occ_idx < len(self._occurrences) - 1:
            self._current_occ_idx += 1
            self._update_occ_display()

    def _update_selection_info(self):
        """Actualizeaza label-ul cu informatii despre selectie."""
        n = len(self._selected_pages)
        t = self._total_pages
        if n == 0:
            self._sel_info.setText(tr("no_pages_selected"))
        elif n == t:
            self._sel_info.setText(tr("all_pages_selected", n=t))
        elif n <= 5:
            pages_str = ", ".join(str(p) for p in sorted(self._selected_pages))
            self._sel_info.setText(tr("sel_pages", p=pages_str, n=n, t=t))
        else:
            self._sel_info.setText(f"{n}/{t}")

    # == Navigare pagini =====================================================

    def _go_to_page(self, page_num: int):
        """Navigate to a specific 0-based page."""
        if not self._pdf_doc:
            return
        page_num = max(0, min(page_num, self._total_pages - 1))
        if page_num != self._page_num:
            self._page_num = page_num
            self._on_page_changed()

    def _prev_page(self):
        if self._pdf_doc and self._page_num > 0:
            self._page_num -= 1
            self._on_page_changed()

    def _next_page(self):
        if self._pdf_doc and self._page_num < self._total_pages - 1:
            self._page_num += 1
            self._on_page_changed()

    def _on_page_changed(self):
        page = self._pdf_doc[self._page_num]
        self._page_w_pt = page.rect.width
        self._page_h_pt = page.rect.height
        self._update_nav()
        self._render_page()
        if self._stamp_config:
            if not self._manual_control:
                self._calculate_initial_position()
            else:
                # In manual mode, recalculate position for the new page if the
                # user has not dragged the stamp to a custom position (no
                # per-page override and no global override).  This ensures that
                # side/placement changes made via the combo boxes are honoured
                # when navigating between pages.
                cfg = self._stamp_config
                page_1based = self._page_num + 1
                has_override = (
                    cfg.placement.get_position_for_page(page_1based) is not None
                    or (cfg.placement.override_x is not None
                        and cfg.placement.override_y is not None)
                )
                if not has_override:
                    self._calculate_initial_position()
            self._update_stamp_overlay()

    def _on_page_spin_changed(self, value: int = None):
        """Handle manual page number entry via spinbox/line-edit."""
        if not self._pdf_doc:
            return
        if value is None:
            value = self._page_spin.value()
        new_page = value - 1  # 0-based
        if 0 <= new_page < self._total_pages and new_page != self._page_num:
            self._page_num = new_page
            page = self._pdf_doc[self._page_num]
            self._page_w_pt = page.rect.width
            self._page_h_pt = page.rect.height
            self._update_nav_no_spin()
            self._render_page()
            if self._stamp_config:
                if not self._manual_control:
                    self._calculate_initial_position()
                self._update_stamp_overlay()

    def _update_nav_no_spin(self):
        """Update nav state without touching the spinbox (avoids recursion)."""
        p = self._page_num + 1
        t = self._total_pages
        self._page_total_label.setText(f"/ {t}")
        self._btn_prev.setEnabled(p > 1)
        self._btn_next.setEnabled(p < t)
        self._btn_first_page.setEnabled(p > 1)
        self._btn_last_page.setEnabled(p < t)
        self._page_check.blockSignals(True)
        self._page_check.setChecked(p in self._selected_pages)
        self._page_check.blockSignals(False)
        self._update_selection_info()
        self._sync_manual_toolbar_visibility()
        self._update_nav_btn_colors()

    def _update_nav(self):
        p = self._page_num + 1
        t = self._total_pages
        self._page_total_label.setText(f"/ {t}")
        self._page_spin.blockSignals(True)
        self._page_spin.setRange(1, t)
        self._page_spin.setValue(p)
        self._page_spin.blockSignals(False)
        self._btn_prev.setEnabled(p > 1)
        self._btn_next.setEnabled(p < t)
        self._btn_first_page.setEnabled(p > 1)
        self._btn_last_page.setEnabled(p < t)

        # Actualizeaza checkbox-ul
        self._page_check.blockSignals(True)
        self._page_check.setChecked(p in self._selected_pages)
        self._page_check.blockSignals(False)

        self._update_selection_info()
        self._sync_manual_toolbar_visibility()
        self._update_nav_btn_colors()

    def _sync_manual_toolbar_visibility(self):
        """Hide page-selection controls in pure Manual click-to-place mode."""
        manual_plain = self._manual_control and not getattr(self, "_nnf_active", False)
        hide_selection = manual_plain or not self._pdf_doc
        for widget in (
            getattr(self, "_page_check", None),
            getattr(self, "_btn_sel_all", None),
            getattr(self, "_btn_sel_none", None),
            getattr(self, "_sel_info", None),
        ):
            if widget is not None:
                widget.setVisible(not hide_selection)

    def _update_nav_btn_colors(self):
        """Update nav button colors: success tint if page selected, ghost flat otherwise."""
        _th = self._tk_h
        _tw = self._tk_w
        _tf = self._tk_f
        _nc = get_colors(getattr(self, '_is_dark', False))
        page_selected = (self._page_num + 1) in self._selected_pages
        if page_selected:
            bg = _nc['success-50']
            fg = _nc['success-500']
            hover_bg = _nc['success-500']
            hover_fg = "white"
        else:
            bg = "none"
            fg = _nc['text-primary']
            hover_bg = _nc['surface-hover']
            hover_fg = _nc['text-primary']
        for _obj_name, _btn in [
            ("navBtnFirst", self._btn_first_page),
            ("navBtnPrev", self._btn_prev),
            ("navBtnNext", self._btn_next),
            ("navBtnLast", self._btn_last_page),
        ]:
            _btn.setStyleSheet(
                f"QPushButton#{_obj_name} {{ background: {bg}; color: {fg}; "
                f"border: none; border-radius: {RADIUS['sm']}px; padding: 0; font-weight: {_tw}; font-size: {_tf}px; "
                f"min-width: {_th}px; min-height: {_th}px; max-width: {_th}px; max-height: {_th}px; }}"
                f"QPushButton#{_obj_name}:hover {{ background-color: {hover_bg}; color: {hover_fg}; }}"
                f"QPushButton#{_obj_name}:pressed {{ background-color: {_nc['primary-50']}; color: {_nc['primary-500']}; }}"
                f"QPushButton#{_obj_name}:disabled {{ background: none; color: {_nc['text-tertiary']}; }}"
            )
            _btn.setFixedSize(_th, _th)

    # == Randare pagina PDF (fara stampila) ===================================

    def _render_page(self):
        """Randează pagina PDF curentă ca pixmap.

        La zoom 100%, pagina se potrivește în toată zona disponibilă.
        La zoom > 100%, canvas-ul crește și apar scrollbar-uri.

        Uses PageRenderCache to avoid re-rendering when only the stamp
        overlay changes (drag, resize, etc.).  The cache is keyed on
        (pdf_path, page_num, effective_zoom).
        """
        if not self._pdf_doc:
            return

        try:
            page = self._pdf_doc[self._page_num]

            # Available space = scroll area viewport (the entire preview area)
            vp = self._scroll_area.viewport()
            if vp:
                avail_w = vp.width()
                avail_h = vp.height()
            else:
                avail_w = self._scroll_area.width()
                avail_h = self._scroll_area.height()
            if avail_w < 50 or avail_h < 50:
                return

            # Base zoom = fit page into available space at 100%
            fit_zoom_x = avail_w / page.rect.width
            fit_zoom_y = avail_h / page.rect.height
            base_zoom = min(fit_zoom_x, fit_zoom_y, 3.0)

            # Effective zoom includes user zoom factor
            self._zoom = base_zoom * self._user_zoom_factor

            # Check cache before rendering
            cached = self._page_cache.get(
                self._pdf_path or "", self._page_num, self._zoom
            )
            if cached is not None:
                self._page_pixmap = cached
                self._canvas.setFixedSize(cached.width(), cached.height())
                self._rendered_w = cached.width()
                self._rendered_h = cached.height()
                self._render_offset_x = 0
                self._render_offset_y = 0
                self._zoom_label.setText(f"{int(self._user_zoom_factor * 100)}%")
                return

            mat = fitz.Matrix(self._zoom, self._zoom)
            try:
                pix = page.get_pixmap(matrix=mat, alpha=False)
            except Exception as _pix_err:
                _pix_msg = str(_pix_err).lower()
                if "zlib" in _pix_msg or "incorrect header" in _pix_msg:
                    # Corrupt zlib stream — try repairing the document
                    log.warning(f"zlib error rendering page {self._page_num}, attempting repair")
                    import tempfile
                    _fd, _tmp = tempfile.mkstemp(suffix=".pdf")
                    os.close(_fd)
                    try:
                        self._pdf_doc.save(_tmp, garbage=4, deflate=True, clean=True)
                        self._pdf_doc.close()
                        self._pdf_doc = fitz.open(_tmp)
                        page = self._pdf_doc[self._page_num]
                        pix = page.get_pixmap(matrix=mat, alpha=False)
                    except Exception:
                        try:
                            os.unlink(_tmp)
                        except Exception:
                            pass
                        raise
                    finally:
                        try:
                            os.unlink(_tmp)
                        except Exception:
                            pass
                else:
                    raise

            img = QImage(
                pix.samples, pix.width, pix.height,
                pix.stride, QImage.Format.Format_RGB888,
            )
            self._page_pixmap = QPixmap.fromImage(img)

            # Store in cache for later reuse
            self._page_cache.put(
                self._pdf_path or "", self._page_num, self._zoom,
                self._page_pixmap,
            )

            # Canvas size matches rendered pixmap
            self._canvas.setFixedSize(pix.width, pix.height)

            # Offset for coordinate mapping (centered if smaller than viewport)
            self._rendered_w = pix.width
            self._rendered_h = pix.height
            self._render_offset_x = 0
            self._render_offset_y = 0

            # Update zoom label
            self._zoom_label.setText(f"{int(self._user_zoom_factor * 100)}%")

        except Exception as e:
            log.warning(tr("preview_render_error", error=str(e)))
            self._page_pixmap = None

    # == Calculul pozitiei initiale a stampilei ==============================

    def _calculate_initial_position(self):
        """Calculeaza pozitia initiala a stampilei pe baza configuratiei."""
        if not self._stamp_config or not self._pdf_doc:
            return

        # Obtine dimensiunile stampilei
        resolver = VariableResolver(
            filename=os.path.basename(self._pdf_path) if self._pdf_path else "doc.pdf",
            page_num=self._page_num + 1,
            total_pages=self._total_pages,
            extra_vars=self._extra_variables,
        )
        renderer = StampRenderer(self._stamp_config, resolver)
        self._stamp_w_pt, self._stamp_h_pt = renderer._calculate_stamp_bounds()

        cfg = self._stamp_config
        page_1based = self._page_num + 1

        manual_plain = self._manual_control and not getattr(self, "_nnf_active", False)
        plan = None if manual_plain else (self._signing_plan or self._refresh_signing_plan())
        if plan is not None:
            planned = plan.placement_for_page(self._page_num)
            if planned is not None:
                self._stamp_x_pt = planned.x
                self._stamp_y_pt = planned.y
                return

        # Verifică override per pagină sau global
        pos = cfg.placement.get_position_for_page(page_1based)
        if pos is not None:
            self._stamp_x_pt = pos[0]
            self._stamp_y_pt = pos[1]
            return

        # Calcul din configuratie
        pw = self._page_w_pt
        ph = self._page_h_pt
        sw = self._stamp_w_pt
        sh = self._stamp_h_pt

        if cfg.placement.mode == "auto_detect" and not manual_plain:
            # Use the probabilistic algorithm from name_finder
            best_loc = None
            variants = cfg.placement.auto_detect.name_variants
            if variants and self._pdf_doc and self._pdf_path:
                try:
                    from ..core.name_finder import (
                        find_best_name_location_on_page,
                        calculate_stamp_position,
                    )
                    best_loc, all_locs, _multiple = find_best_name_location_on_page(
                        self._pdf_path,
                        self._page_num,
                        variants,
                        total_pages=self._total_pages,
                    )
                except Exception as _e:
                    import logging
                    logging.getLogger(__name__).warning(
                        f"find_best_name_location_on_page failed: {_e}")
                    best_loc = None

            if best_loc:
                from ..core.name_finder import calculate_stamp_position
                _, sx, sy = calculate_stamp_position(
                    best_loc,
                    side=cfg.placement.auto_detect.side,
                    offset_x=cfg.placement.auto_detect.offset_x,
                    offset_y=cfg.placement.auto_detect.offset_y,
                    stamp_width=sw,
                    stamp_height=sh,
                )
                self._stamp_x_pt = sx
                self._stamp_y_pt = sy
            else:
                # Fallback: fixed bottom-right if name not found on this page
                self._stamp_x_pt = pw - sw - 40
                self._stamp_y_pt = ph - sh - 40
        else:
            # Fixed placement
            fp = cfg.placement.fixed
            anchor = fp.anchor
            mx = fp.margin_x
            my = fp.margin_y

            if "left" in anchor:
                self._stamp_x_pt = mx
            elif "right" in anchor:
                self._stamp_x_pt = pw - sw - mx
            else:
                self._stamp_x_pt = (pw - sw) / 2

            if "top" in anchor:
                self._stamp_y_pt = my
            elif "bottom" in anchor:
                self._stamp_y_pt = ph - sh - my
            else:
                self._stamp_y_pt = (ph - sh) / 2

    # == Compunerea stampilei peste pagina ===================================

    def _is_page_selected(self) -> bool:
        """Verifica daca pagina curenta e selectata pentru stampila."""
        return (self._page_num + 1) in self._selected_pages

    def _update_stamp_overlay(self):
        """Compune ștampila peste pagina randată și afișează.

        In multi-sig mode, previously confirmed stamps are rendered first
        (with a green border to indicate they are locked), then the current
        active stamp is rendered on top with the usual blue dashed border.
        """
        if not self._page_pixmap:
            return

        if not self._stamp_config or not self._pdf_doc:
            self._canvas.set_pixmap(self._page_pixmap)
            return

        if not self._is_page_selected():
            self._show_page_without_stamp()
            return

        try:
            resolver = VariableResolver(
                filename=os.path.basename(self._pdf_path) if self._pdf_path else "doc.pdf",
                page_num=self._page_num + 1,
                total_pages=self._total_pages,
                extra_vars=self._extra_variables,
            )

            # Helper: render a stamp to QPixmap via a blank temp page (no rotation issues)
            def _stamp_to_qpixmap(stamp_cfg, sx, sy, zoom):
                sr = StampRenderer(stamp_cfg, resolver)
                sw, sh = sr._calculate_stamp_bounds()
                # Account for stamp rotation bounding box
                _rot = getattr(stamp_cfg, 'rotation', 0) or 0
                if _rot and _rot % 360 != 0:
                    import math
                    _rad = math.radians(_rot)
                    _ca, _sa = abs(math.cos(_rad)), abs(math.sin(_rad))
                    _m = 10  # margin used by renderer
                    _tw, _th = sw + _m * 2, sh + _m * 2
                    bw = _tw * _ca + _th * _sa
                    bh = _tw * _sa + _th * _ca
                else:
                    bw, bh = sw, sh
                # Render stamp on a blank page (no /Rotate)
                tmp_doc = fitz.open()
                tmp_page = tmp_doc.new_page(width=bw, height=bh)
                ox = (bw - sw) / 2
                oy = (bh - sh) / 2
                sr.render_on_page(tmp_page, ox, oy)
                scale = 4  # high-res render
                pix = tmp_page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=True)
                tmp_doc.close()
                # Convert to QPixmap, scaled to match zoom
                qimg = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGBA8888)
                full_qpix = QPixmap.fromImage(qimg)
                target_w = int(bw * zoom)
                target_h = int(bh * zoom)
                if target_w < 1:
                    target_w = 1
                if target_h < 1:
                    target_h = 1
                scaled_qpix = full_qpix.scaled(target_w, target_h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
                draw_x = int(sx * zoom)
                draw_y = int(sy * zoom)
                return scaled_qpix, draw_x, draw_y

            # Render previously placed stamps (multi-sig mode)
            page_1based = self._page_num + 1
            stamp_layers = []  # list of (QPixmap, draw_x, draw_y)
            for ps in self._placed_stamps:
                if ps["page"] == page_1based:
                    qpix, dx, dy = _stamp_to_qpixmap(ps["config"], ps["x"], ps["y"], self._zoom)
                    stamp_layers.append((qpix, dx, dy))

            # Active-stamp "ghost" only appears during NNF / manual-placement flows,
            # which set _nnf_active = True. In normal click-to-place manual mode there
            # is no active stamp — every click becomes a placed entry immediately.
            if self._nnf_active:
                qpix, dx, dy = _stamp_to_qpixmap(self._stamp_config, self._stamp_x_pt, self._stamp_y_pt, self._zoom)
                stamp_layers.append((qpix, dx, dy))

            # Composite stamp layers onto clean page pixmap
            self._composite_pixmap = self._page_pixmap.copy()
            if stamp_layers:
                blend_painter = QPainter(self._composite_pixmap)
                blend_painter.setOpacity(self._stamp_preview_opacity if self._stamp_preview_opacity < 1.0 else 1.0)
                for s_qpix, s_dx, s_dy in stamp_layers:
                    blend_painter.drawPixmap(s_dx, s_dy, s_qpix)
                blend_painter.end()

            painter = QPainter(self._composite_pixmap)

            # Highlight the template/search string that drives placement.
            current_page = self._page_num + 1
            highlights = [h for h in self._text_highlights if h["page"] == current_page]
            if highlights:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                fill = QColor(245, 158, 11, 55)
                pen_h = QPen(QColor(217, 119, 6, 210))
                pen_h.setWidth(2)
                painter.setPen(pen_h)
                painter.setBrush(fill)
                for h in highlights:
                    rect = h["rect"]
                    painter.drawRoundedRect(
                        int(rect.x0 * self._zoom),
                        int(rect.y0 * self._zoom),
                        max(1, int(rect.width * self._zoom)),
                        max(1, int(rect.height * self._zoom)),
                        3,
                        3,
                    )

            # Draw green solid borders on placed stamps + delete (✕) badge
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            _del_size = self._delete_badge_size_px(self._zoom)
            _resize_size = self._resize_handle_size_px(self._zoom)
            for ps in self._placed_stamps:
                if ps["page"] == page_1based:
                    pen_g = QPen(QColor(34, 197, 94, 200))
                    pen_g.setWidth(2)
                    pen_g.setStyle(Qt.PenStyle.SolidLine)
                    painter.setPen(pen_g)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    gx = int(ps["x"] * self._zoom)
                    gy = int(ps["y"] * self._zoom)
                    gw = int(ps["w"] * self._zoom)
                    gh = int(ps["h"] * self._zoom)
                    painter.drawRect(gx, gy, gw, gh)
                    # Small index label
                    painter.setPen(QColor(34, 197, 94, 230))
                    painter.setFont(QFont("Sans", 8, QFont.Weight.Bold))
                    idx_label = f"#{ps.get('index', 0) + 1}"
                    painter.drawText(gx + 3, gy + 12, idx_label)
                    # Delete badge: red filled circle with white ✕ at the
                    # top-right corner. Hit-tested by _hit_test_delete_badge.
                    bx = gx + gw - _del_size // 2
                    by = gy - _del_size // 2
                    painter.setBrush(QColor(220, 38, 38, 230))  # red
                    painter.setPen(QPen(QColor(255, 255, 255, 230), 1))
                    painter.drawEllipse(bx, by, _del_size, _del_size)
                    # White ✕ glyph
                    painter.setPen(QPen(QColor(255, 255, 255), max(1, _del_size // 8)))
                    _pad = max(2, _del_size // 4)
                    painter.drawLine(bx + _pad, by + _pad,
                                     bx + _del_size - _pad, by + _del_size - _pad)
                    painter.drawLine(bx + _del_size - _pad, by + _pad,
                                     bx + _pad, by + _del_size - _pad)
                    # Resize handle: bottom-right square. Dragging it scales
                    # this placed stamp while keeping the top-left anchored.
                    hx = gx + gw - _resize_size // 2
                    hy = gy + gh - _resize_size // 2
                    painter.setBrush(QColor(255, 255, 255, 235))
                    painter.setPen(QPen(QColor(34, 197, 94, 230), 2))
                    painter.drawRect(hx, hy, _resize_size, _resize_size)

            # Draw blue dashed border on current active stamp
            if self._nnf_active:
                pen = QPen(QColor(22, 119, 255, 180))
                pen.setWidth(2)
                pen.setStyle(Qt.PenStyle.DashLine)
                painter.setPen(pen)

                sx = int(self._stamp_x_pt * self._zoom)
                sy = int(self._stamp_y_pt * self._zoom)
                sw = int(self._stamp_w_pt * self._zoom)
                sh = int(self._stamp_h_pt * self._zoom)
                painter.drawRect(sx, sy, sw, sh)
                handle = self._resize_handle_size_px(self._zoom)
                hx = sx + sw - handle // 2
                hy = sy + sh - handle // 2
                painter.setBrush(QColor(255, 255, 255, 235))
                painter.setPen(QPen(QColor(22, 119, 255, 220), 2))
                painter.drawRect(hx, hy, handle, handle)

            # Zoom indicator
            zoom_pct = int(self._user_zoom_factor * 100)
            if zoom_pct != 100:
                painter.setPen(QColor(80, 80, 80, 180))
                painter.setFont(QFont("Sans", 9, QFont.Weight.Bold))
                painter.drawText(4, self._composite_pixmap.height() - 6, f"{zoom_pct}%")

            painter.end()
            self._canvas.set_pixmap(self._composite_pixmap)

        except Exception as e:
            log.warning(f"Stamp compositing error: {e}")
            self._canvas.set_pixmap(self._page_pixmap)

    def _show_page_without_stamp(self):
        """Afiseaza pagina fara stampila, cu un indicator 'neselectata'."""
        if not self._page_pixmap:
            return

        # Copie pixmap-ul original
        overlay = QPixmap(self._page_pixmap)
        painter = QPainter(overlay)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Overlay semi-transparent subtil
        painter.fillRect(
            overlay.rect(),
            QColor(200, 200, 200, 40),
        )

        # Text indicator in coltul de sus
        font = QFont("Sans", 10)
        font.setItalic(True)
        painter.setFont(font)
        painter.setPen(QColor(150, 150, 150, 200))

        text = "Pagina neselectat\u0103 pentru \u0219tampil\u0103"
        painter.drawText(8, 18, text)

        painter.end()
        self._canvas.set_pixmap(overlay)

    # == Mapare coordonate mouse -> PDF =====================================

    def _pixel_to_pdf(self, px: int, py: int) -> Tuple[float, float]:
        """Converteste coordonate pixel din canvas in puncte PDF."""
        rel_x = px - self._render_offset_x
        rel_y = py - self._render_offset_y
        pdf_x = rel_x / self._zoom if self._zoom > 0 else 0
        pdf_y = rel_y / self._zoom if self._zoom > 0 else 0
        return pdf_x, pdf_y

    @staticmethod
    def _delete_badge_size_px(zoom: float) -> int:
        """Return the on-screen size (in canvas pixels) of the ✕ delete
        badge drawn on each placed stamp. Min-clamped so it stays clickable
        when the user zooms out, scaled with zoom otherwise.
        """
        return max(18, int(round(22 * (zoom if zoom > 0 else 1.0))))

    @staticmethod
    def _resize_handle_size_px(zoom: float) -> int:
        """Return the on-screen size of the bottom-right resize handle."""
        return max(12, int(round(14 * (zoom if zoom > 0 else 1.0))))

    def _hit_test_delete_badge(self, px_pt: float, py_pt: float) -> Optional[int]:
        """Return the index of the placed stamp whose ✕ delete badge
        contains the page-space point (px_pt, py_pt), or None on miss.

        The badge is centered on the stamp's top-right corner (half-overlap
        with the stamp). Iterates newest → oldest so newer (top-most)
        stamps are detected first when badges overlap.
        """
        if self._zoom <= 0:
            return None
        half_pt = self._delete_badge_size_px(self._zoom) / 2.0 / self._zoom
        current_page_1based = self._page_num + 1
        for idx in range(len(self._placed_stamps) - 1, -1, -1):
            entry = self._placed_stamps[idx]
            if entry.get("page") != current_page_1based:
                continue
            cx = entry["x"] + entry["w"]
            cy = entry["y"]
            if (cx - half_pt <= px_pt <= cx + half_pt
                    and cy - half_pt <= py_pt <= cy + half_pt):
                return idx
        return None

    def _hit_test_active_resize_handle(self, px_pt: float, py_pt: float) -> bool:
        """Return True if the point is on the active ghost resize handle."""
        if self._zoom <= 0 or not getattr(self, "_nnf_active", False):
            return False
        half_pt = self._resize_handle_size_px(self._zoom) / 2.0 / self._zoom
        cx = self._stamp_x_pt + self._stamp_w_pt
        cy = self._stamp_y_pt + self._stamp_h_pt
        return (
            cx - half_pt <= px_pt <= cx + half_pt
            and cy - half_pt <= py_pt <= cy + half_pt
        )

    def _hit_test_placed_resize_handle(self, px_pt: float, py_pt: float) -> Optional[int]:
        """Return the top-most placed stamp whose resize handle contains the point."""
        if self._zoom <= 0:
            return None
        half_pt = self._resize_handle_size_px(self._zoom) / 2.0 / self._zoom
        current_page_1based = self._page_num + 1
        for idx in range(len(self._placed_stamps) - 1, -1, -1):
            entry = self._placed_stamps[idx]
            if entry.get("page") != current_page_1based:
                continue
            cx = entry["x"] + entry["w"]
            cy = entry["y"] + entry["h"]
            if (cx - half_pt <= px_pt <= cx + half_pt
                    and cy - half_pt <= py_pt <= cy + half_pt):
                return idx
        return None

    def _hit_test_placed_stamps(self, px_pt: float, py_pt: float) -> Optional[int]:
        """Return the index in _placed_stamps of the top-most stamp on the
        current page whose rect contains (px_pt, py_pt), or None if the
        point misses every placed stamp.

        Inputs are in page-space points (not pixels). Iterates in reverse
        so that newer placements (drawn on top) win over older ones when
        stamps overlap — matches the visible draw order so the user drags
        whatever they see under the cursor.
        """
        current_page_1based = self._page_num + 1
        for idx in range(len(self._placed_stamps) - 1, -1, -1):
            entry = self._placed_stamps[idx]
            if entry.get("page") != current_page_1based:
                continue
            ex = entry["x"]
            ey = entry["y"]
            ew = entry["w"]
            eh = entry["h"]
            if ex <= px_pt <= ex + ew and ey <= py_pt <= ey + eh:
                return idx
        return None

    def _remove_placed_stamp(self, idx: int) -> None:
        """Delete the placed stamp at ``idx`` and renumber the rest densely.

        After removal, every remaining entry's ``index`` field is re-packed
        to 0..N-1 so the numbering stays gap-free (matches the invariant
        maintained by _place_stamp_centered_on_current_page, which always
        appends with index == len(_placed_stamps)).

        Out-of-range indices are a silent no-op — no overlay refresh, no
        signal emit — so the right-click hit-test miss path in
        _on_canvas_context_menu can call this safely without guarding.
        """
        if not (0 <= idx < len(self._placed_stamps)):
            return
        del self._placed_stamps[idx]
        for i, ps in enumerate(self._placed_stamps):
            ps["index"] = i
        self._update_stamp_overlay()
        self._emit_placed_stamps_changed()

    @staticmethod
    def _clamp_scale(value: float) -> float:
        return max(0.1, min(3.0, value))

    def _resize_factor_from_point(
        self,
        px_pt: float,
        py_pt: float,
        rect: Tuple[float, float, float, float],
    ) -> float:
        """Calculate proportional resize factor from a bottom-right drag."""
        x, y, w, h = rect
        if w <= 0 or h <= 0:
            return 1.0

        width_factor = (px_pt - x) / w
        height_factor = (py_pt - y) / h
        factor = (
            width_factor
            if abs(width_factor - 1.0) >= abs(height_factor - 1.0)
            else height_factor
        )

        min_factor = max(12.0 / w, 12.0 / h)
        max_factor = min(
            max(0.0, self._page_w_pt - x) / w,
            max(0.0, self._page_h_pt - y) / h,
        )
        if max_factor <= 0:
            return min_factor
        return max(min_factor, min(factor, max_factor))

    def _apply_resize_to_placed_stamp(self, idx: int, px_pt: float, py_pt: float) -> None:
        if not (0 <= idx < len(self._placed_stamps)):
            return
        if not self._resize_start_rect:
            return
        entry = self._placed_stamps[idx]
        start_x, start_y, start_w, start_h = self._resize_start_rect
        factor = self._resize_factor_from_point(px_pt, py_pt, self._resize_start_rect)
        start_scale = self._resize_start_scale or 1.0
        new_scale = self._clamp_scale(start_scale * factor)
        factor = new_scale / start_scale if start_scale else 1.0

        entry["x"] = start_x
        entry["y"] = start_y
        entry["w"] = start_w * factor
        entry["h"] = start_h * factor
        entry["config"].scale = new_scale
        entry["config"].placement.set_position_for_page(
            entry["page"], entry["x"], entry["y"]
        )

        if self._stamp_config:
            self._stamp_config.scale = new_scale
            self._stamp_w_pt = entry["w"]
            self._stamp_h_pt = entry["h"]
        self.stamp_scale_changed.emit(new_scale)
        self._update_stamp_overlay()

    def _apply_resize_to_active_ghost(self, px_pt: float, py_pt: float) -> None:
        if not self._stamp_config or not self._resize_start_rect:
            return
        start_x, start_y, start_w, start_h = self._resize_start_rect
        factor = self._resize_factor_from_point(px_pt, py_pt, self._resize_start_rect)
        start_scale = self._resize_start_scale or 1.0
        new_scale = self._clamp_scale(start_scale * factor)
        factor = new_scale / start_scale if start_scale else 1.0

        self._stamp_config.scale = new_scale
        self._stamp_x_pt = start_x
        self._stamp_y_pt = start_y
        self._stamp_w_pt = start_w * factor
        self._stamp_h_pt = start_h * factor
        self.stamp_scale_changed.emit(new_scale)
        self._update_stamp_overlay()

    def _on_canvas_context_menu(self, pos: QPoint) -> None:
        """Show a right-click menu for the placed stamp under the cursor.

        If the click lands on an existing placed stamp on the current page,
        a single-item QMenu ("Remove signature") is shown and — if chosen —
        the stamp is removed via _remove_placed_stamp. Clicks on empty page
        area or off-stamp areas are silently ignored (no menu, no default
        context menu either, since contextMenuEvent was swallowed by the
        canvas).
        """
        px_pt, py_pt = self._pixel_to_pdf(pos.x(), pos.y())
        hit_idx = self._hit_test_placed_stamps(px_pt, py_pt)
        if hit_idx is None:
            return
        menu = QMenu(self._canvas)
        remove_action = menu.addAction(tr("remove_signature"))
        chosen = menu.exec(self._canvas.mapToGlobal(pos))
        if chosen is remove_action:
            self._remove_placed_stamp(hit_idx)

    # == Mouse events =======================================================

    def _on_mouse_press(self, pos: QPoint):
        """Manual mode: click to place a stamp, or click on a placed stamp
        to start dragging it.

        Order of precedence:
        1. ✕ delete badge (top-right corner of any placed stamp) — removes
           the stamp on click.
        2. Bottom-right resize handle — scales the stamp proportionally.
        3. NNF / manual-placement mode — click repositions the active ghost.
        4. Click on a placed stamp body — start drag.
        5. Click on empty area — plant a new stamp centered on click.
        """
        px_pt, py_pt = self._pixel_to_pdf(pos.x(), pos.y())

        del_idx = self._hit_test_delete_badge(px_pt, py_pt)
        if del_idx is not None:
            self._remove_placed_stamp(del_idx)
            return

        if getattr(self, '_nnf_active', False) and self._stamp_config and self._pdf_doc:
            if self._hit_test_active_resize_handle(px_pt, py_pt):
                self._resizing_active_ghost = True
                self._resize_start_rect = (
                    self._stamp_x_pt, self._stamp_y_pt,
                    self._stamp_w_pt, self._stamp_h_pt,
                )
                self._resize_start_scale = self._stamp_config.scale
                self._canvas.setCursor(QCursor(Qt.CursorShape.SizeFDiagCursor))
                return
            sw = self._stamp_w_pt
            sh = self._stamp_h_pt
            new_x = px_pt - sw / 2.0
            new_y = py_pt - sh / 2.0
            new_x = max(0.0, min(new_x, max(0.0, self._page_w_pt - sw)))
            new_y = max(0.0, min(new_y, max(0.0, self._page_h_pt - sh)))
            self._stamp_x_pt = new_x
            self._stamp_y_pt = new_y
            self._dragging_active_ghost = True
            self._update_stamp_overlay()
            return

        resize_idx = self._hit_test_placed_resize_handle(px_pt, py_pt)
        if resize_idx is not None:
            self._resizing_placed_idx = resize_idx
            entry = self._placed_stamps[resize_idx]
            self._resize_start_rect = (
                entry["x"], entry["y"], entry["w"], entry["h"],
            )
            self._resize_start_scale = getattr(entry["config"], "scale", 1.0) or 1.0
            self._canvas.setCursor(QCursor(Qt.CursorShape.SizeFDiagCursor))
            return

        hit_idx = self._hit_test_placed_stamps(px_pt, py_pt)
        if hit_idx is not None:
            # Click hit a placed stamp — start dragging it. The click point
            # stays at the same offset within the stamp throughout the drag.
            self._dragging_placed_idx = hit_idx
            stamp = self._placed_stamps[hit_idx]
            self._drag_placed_offset = (px_pt - stamp["x"], py_pt - stamp["y"])
            self._click_press_pos = (px_pt, py_pt)
        else:
            # Empty area: plant a stamp centered on the click position
            # (clamped within page bounds in the helper).
            self._place_stamp_centered_on_current_page(px_pt, py_pt)

    def _on_mouse_move(self, pos: QPoint):
        """Drag a placed stamp (regular flow) or the active ghost
        (``_nnf_active``) under the cursor.

        Both branches keep the click point at the stamp's center for the
        ghost path, and at the original grab offset for the placed path.
        """
        if getattr(self, "_resizing_active_ghost", False):
            pdf_x, pdf_y = self._pixel_to_pdf(pos.x(), pos.y())
            self._apply_resize_to_active_ghost(pdf_x, pdf_y)
            return

        if getattr(self, "_resizing_placed_idx", None) is not None:
            pdf_x, pdf_y = self._pixel_to_pdf(pos.x(), pos.y())
            self._apply_resize_to_placed_stamp(self._resizing_placed_idx, pdf_x, pdf_y)
            return

        pdf_x, pdf_y = self._pixel_to_pdf(pos.x(), pos.y())
        if self._hit_test_active_resize_handle(pdf_x, pdf_y):
            self._canvas.setCursor(QCursor(Qt.CursorShape.SizeFDiagCursor))
        elif self._hit_test_placed_resize_handle(pdf_x, pdf_y) is not None:
            self._canvas.setCursor(QCursor(Qt.CursorShape.SizeFDiagCursor))
        elif self._hit_test_placed_stamps(pdf_x, pdf_y) is not None:
            self._canvas.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
        else:
            self._canvas.setCursor(QCursor(Qt.CursorShape.ArrowCursor))

        if getattr(self, '_dragging_active_ghost', False) and self._stamp_config:
            sw = self._stamp_w_pt
            sh = self._stamp_h_pt
            new_x = pdf_x - sw / 2.0
            new_y = pdf_y - sh / 2.0
            new_x = max(0.0, min(new_x, max(0.0, self._page_w_pt - sw)))
            new_y = max(0.0, min(new_y, max(0.0, self._page_h_pt - sh)))
            self._stamp_x_pt = new_x
            self._stamp_y_pt = new_y
            self._update_stamp_overlay()
            return

        if self._dragging_placed_idx is None:
            return
        if not self._placed_stamps:
            return
        ox, oy = self._drag_placed_offset or (0.0, 0.0)
        entry = self._placed_stamps[self._dragging_placed_idx]
        new_x = pdf_x - ox
        new_y = pdf_y - oy
        # Clamp within page bounds so the stamp stays fully on-page.
        new_x = max(0.0, min(new_x, self._page_w_pt - entry["w"]))
        new_y = max(0.0, min(new_y, self._page_h_pt - entry["h"]))
        entry["x"] = new_x
        entry["y"] = new_y
        # Mirror the new coords into the cloned config's page_positions
        # — SigningEngine reads this when rendering the stamp.
        entry["config"].placement.set_position_for_page(
            entry["page"], new_x, new_y
        )
        self._update_stamp_overlay()

    def _on_mouse_release(self, pos: QPoint):
        """End a placed-stamp or active-ghost drag started by
        ``_on_mouse_press``. Releases outside of a drag are a no-op."""
        if getattr(self, '_resizing_active_ghost', False):
            self._resizing_active_ghost = False
            self._resize_start_rect = None
            self._canvas.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
            return
        if getattr(self, "_resizing_placed_idx", None) is not None:
            self._resizing_placed_idx = None
            self._resize_start_rect = None
            self._canvas.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
            self._emit_placed_stamps_changed()
            return
        if getattr(self, '_dragging_active_ghost', False):
            self._dragging_active_ghost = False
            self._canvas.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
            return
        if self._dragging_placed_idx is None:
            return
        self._dragging_placed_idx = None
        self._drag_placed_offset = None
        self._canvas.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
        self._emit_placed_stamps_changed()

    # == Zoom (scroll wheel) ==================================================

    def _on_zoom_changed(self, delta: float):
        """Handle zoom from scroll wheel or buttons."""
        factor = 1.15 if delta > 0 else (1.0 / 1.15)
        self._user_zoom_factor = max(0.25, min(4.0, self._user_zoom_factor * factor))
        if self._pdf_doc:
            self._render_page()
            self._update_stamp_overlay()

    def _zoom_reset(self):
        """Reset zoom to fit."""
        self._user_zoom_factor = 1.0
        if self._pdf_doc:
            self._render_page()
            self._update_stamp_overlay()

    def _on_opacity_changed(self, value: int):
        """Handle stamp preview opacity slider change."""
        self._stamp_preview_opacity = value / 100.0
        self._opacity_value_label.setText(f"{value}%")
        self._update_stamp_overlay()

    def _on_pan(self, dx: int, dy: int):
        """Handle pan from middle-click drag or scroll."""
        h_bar = self._scroll_area.horizontalScrollBar()
        v_bar = self._scroll_area.verticalScrollBar()
        h_bar.setValue(h_bar.value() - dx)
        v_bar.setValue(v_bar.value() - dy)

    def _rotate_stamp_left(self):
        """Rotate stamp by -15 degrees (counter-clockwise)."""
        current = self._rotation_spin.value()
        new_val = (current - 15) % 360
        self._rotation_spin.setValue(new_val)

    def _rotate_stamp_right(self):
        """Rotate stamp by +15 degrees (clockwise)."""
        current = self._rotation_spin.value()
        new_val = (current + 15) % 360
        self._rotation_spin.setValue(new_val)

    def _on_rotation_changed(self, degrees: int):
        """Handle stamp rotation change."""
        if self._stamp_config:
            self._stamp_config.rotation = degrees
            self._update_stamp_overlay()

    # == Name Not Found — interactive preview ================================

    def show_name_not_found(
        self,
        pdf_path: str,
        page_num_1based: int,
        filename: str,
        stamp_name: str,
        variants_csv: str,
        stamp_config=None,
    ):
        """Load the failing PDF and show NNF action bar for interactive placement."""
        target_page_0 = page_num_1based - 1
        if (self._pdf_doc and self._pdf_path
                and os.path.normpath(self._pdf_path) == os.path.normpath(pdf_path)):
            # Always navigate to the target page and re-render
            self._page_num = max(0, min(target_page_0, self._total_pages - 1))
            self._on_page_changed()
        else:
            self.load_pdf(pdf_path, target_page_0, preserve_zoom=True)
        if stamp_config:
            self.set_stamp(stamp_config)
        # Ensure the target page is in _selected_pages so stamp overlay shows
        if page_num_1based not in self._selected_pages:
            self._selected_pages.add(page_num_1based)
        self._nnf_icon.setText("\u26a0\ufe0f")  # warning icon
        self._nnf_info.setText(
            tr("nnf_compact", page=page_num_1based, variants=variants_csv)
        )
        _rtc = get_colors(getattr(self, '_is_dark', False))
        self._nnf_info.setStyleSheet(
            f"font-size: 12px; font-weight: 500; color: {_rtc['warning-500']}; "
            f"background: transparent; border: none; padding: 0;"
        )
        self._nnf_btn_place_default.setVisible(True)
        self._nnf_remember.setChecked(False)
        self._nnf_bar.setVisible(True)
        self._nnf_active = True
        self._nnf_is_confirm_mode = False  # NNF mode (name NOT found)

    def show_manual_placement(
        self,
        pdf_path: str,
        filename: str,
        file_index: int,
        total_files: int,
        stamp_config=None,
    ):
        """Show NNF bar in 'manual placement' mode for per-file positioning.

        Loads the PDF, shows the stamp at its current position, and lets the
        user drag it before confirming with 'Sign Here'.
        """
        # Load the PDF (page 0)
        if (self._pdf_doc and self._pdf_path
                and os.path.normpath(self._pdf_path) == os.path.normpath(pdf_path)):
            self._page_num = 0
            self._on_page_changed()
        else:
            self.load_pdf(pdf_path, 0, preserve_zoom=True)
        if stamp_config:
            self.set_stamp(stamp_config)

        # Show NNF bar in "manual" mode (info color)
        self._nnf_icon.setText("\u270b")  # hand icon
        self._nnf_info.setText(
            tr("manual_placement_compact", file=filename, n=file_index, total=total_files)
        )
        _rtc_info = get_colors(getattr(self, '_is_dark', False))
        self._nnf_info.setStyleSheet(
            f"font-size: 12px; font-weight: 500; color: {_rtc_info['info-500']}; "
            f"background: transparent; border: none; padding: 0;"
        )
        self._nnf_btn_place_default.setVisible(False)
        self._nnf_remember.setChecked(False)
        self._nnf_bar.setVisible(True)
        self._nnf_active = True
        self._nnf_is_confirm_mode = True  # reuse confirm mode for decision routing

    def hide_name_not_found(self):
        """Hide the NNF action bar and reset state."""
        self._nnf_bar.setVisible(False)
        self._nnf_active = False
        self._nnf_is_confirm_mode = False
        self._nnf_btn_place_default.setVisible(True)
        self._dragging_active_ghost = False

    def _nnf_on_sign_here(self):
        """User chose to sign at the currently dragged stamp position."""
        self.nnf_decision.emit("place_custom", self._stamp_x_pt, self._stamp_y_pt)
        self.hide_name_not_found()

    def _nnf_on_place_default(self):
        self.nnf_decision.emit("place_default", 0.0, 0.0)
        self.hide_name_not_found()

    def _nnf_on_skip_page(self):
        self.nnf_decision.emit("skip_page", 0.0, 0.0)
        self.hide_name_not_found()

    def _nnf_on_skip_file(self):
        self.nnf_decision.emit("skip_file", 0.0, 0.0)
        self.hide_name_not_found()

    def _nnf_on_cancel(self):
        self.nnf_decision.emit("cancel_all", 0.0, 0.0)
        self.hide_name_not_found()

    # == Click-to-place manual-mode flow =====================================

    def get_placed_stamps(self) -> List[dict]:
        """Return the list of placed stamps (for signing flow)."""
        return list(self._placed_stamps)

    def set_placed_stamps(self, placed_stamps: List[dict]) -> None:
        """Restore click-to-place manual stamps for the currently loaded PDF."""
        self._placed_stamps = []
        for i, entry in enumerate(placed_stamps or []):
            restored = dict(entry)
            cfg = restored.get("config")
            if hasattr(cfg, "clone"):
                restored["config"] = cfg.clone()
            restored["index"] = i
            self._placed_stamps.append(restored)
        self._update_stamp_overlay()
        self._emit_placed_stamps_changed()

    def _place_stamp_centered_on_current_page(
        self,
        click_x: Optional[float] = None,
        click_y: Optional[float] = None,
    ):
        """Append a new stamp to _placed_stamps.

        If ``click_x`` / ``click_y`` (page-space points) are provided the
        stamp is centered on that click position; otherwise it is centered
        on the page (back-compat for any caller that wants the old
        page-center default).

        The appended dict shape is the contract that SigningEngine
        consumes — keep it stable. Position is also stored on the cloned
        config's ``placement.page_positions`` so the signing pipeline picks
        up the exact placement.

        No-op if no stamp config is currently selected.
        """
        if not self._stamp_config or not self._pdf_doc:
            return

        page_1based = self._page_num + 1
        sw = self._stamp_w_pt
        sh = self._stamp_h_pt
        if click_x is not None and click_y is not None:
            x = click_x - sw / 2.0
            y = click_y - sh / 2.0
        else:
            x = self._page_w_pt / 2.0 - sw / 2.0
            y = self._page_h_pt / 2.0 - sh / 2.0
        # Clamp inside page bounds so the stamp stays fully visible.
        x = max(0.0, min(x, max(0.0, self._page_w_pt - sw)))
        y = max(0.0, min(y, max(0.0, self._page_h_pt - sh)))

        placed = {
            "x": x,
            "y": y,
            "w": sw,
            "h": sh,
            "page": page_1based,
            "index": len(self._placed_stamps),
            "config": self._stamp_config.clone(),
        }
        # Save the position on the cloned config — the signing pipeline reads
        # page_positions when rendering.
        placed["config"].placement.set_position_for_page(page_1based, x, y)
        # Scope this entry to the single page the user clicked on. Without
        # this, a config with page="all" would cause the signer to iterate
        # every page (applying fallback positions on pages the user didn't
        # click). One click = one signature on exactly that page.
        placed["config"].placement.page = "custom_selection"
        placed["config"].placement.selected_pages = [page_1based]

        self._placed_stamps.append(placed)
        self._update_stamp_overlay()
        self._emit_placed_stamps_changed()

    def _emit_placed_stamps_changed(self):
        """Emit the placed_stamps_changed signal with the current count.

        MainWindow subscribes to this so it can update the sidebar chip that
        shows how many signatures the user has planted on the PDF.
        """
        self.placed_stamps_changed.emit(len(self._placed_stamps))

    # == Resize =============================================================

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._pdf_doc:
            self._render_page()
            self._update_stamp_overlay()


class _PreviewCanvas(QLabel):
    """
    Canvas intern care forwardeaza mouse events.
    Afiseaza pixmap-ul. Suporta zoom cu Ctrl+scroll/pinch, pan cu scroll/drag.
    """
    mouse_press = Signal(QPoint)
    mouse_move = Signal(QPoint)
    mouse_release = Signal(QPoint)
    context_menu_requested = Signal(object)  # QPoint in canvas-widget coords
    zoom_changed = Signal(float)  # delta
    pan_requested = Signal(int, int)  # dx, dy

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet("background-color: transparent;")
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.WheelFocus)
        self._panning = False
        self._pan_start = QPoint(0, 0)
        self._has_pixmap = False

    def set_pixmap(self, pm: Optional[QPixmap]):
        if pm:
            self.setPixmap(pm)
            if not self._has_pixmap:
                self._has_pixmap = True
                _pc = get_colors(getattr(self, '_is_dark', False))
                self.setStyleSheet(f"background-color: {_pc['surface-primary']};")
        else:
            self._has_pixmap = False
            self.setStyleSheet("background-color: transparent;")
            self.clear()

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.MiddleButton:
            self._panning = True
            self._pan_start = event.pos()
            self.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self.mouse_press.emit(event.pos())

    def mouseMoveEvent(self, event: QMouseEvent):
        if self._panning:
            delta = event.pos() - self._pan_start
            self._pan_start = event.pos()
            self.pan_requested.emit(delta.x(), delta.y())
            event.accept()
            return
        self.mouse_move.emit(event.pos())

    def mouseReleaseEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.MiddleButton:
            self._panning = False
            self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self.mouse_release.emit(event.pos())

    def contextMenuEvent(self, event):
        """Emit context_menu_requested instead of showing the default menu.

        Parent widget listens for this signal and shows a custom QMenu
        anchored at the click position (e.g. Remove signature on placed
        stamps).
        """
        self.context_menu_requested.emit(event.pos())
        event.accept()

    def wheelEvent(self, event):
        mods = event.modifiers()
        delta_y = event.angleDelta().y()
        delta_x = event.angleDelta().x()
        # Ctrl+scroll or pinch-to-zoom => zoom
        if mods & Qt.KeyboardModifier.ControlModifier:
            if delta_y:
                self.zoom_changed.emit(delta_y)
            event.accept()
            return
        # Pinch gesture (pixelDelta available on trackpad)
        pd = event.pixelDelta()
        if pd and not pd.isNull() and mods == Qt.KeyboardModifier.NoModifier:
            # Trackpad two-finger scroll = pan
            self.pan_requested.emit(pd.x(), pd.y())
            event.accept()
            return
        # Regular scroll: vertical = zoom, horizontal = pan
        if delta_x and not delta_y:
            self.pan_requested.emit(delta_x, 0)
        elif delta_y:
            self.pan_requested.emit(0, delta_y)
        event.accept()
