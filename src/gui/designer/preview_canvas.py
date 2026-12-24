"""
SignPDF -- Designer Preview Canvas (Enhanced)
Features: zoom, snap-to-grid, resize handles, rulers, occurrence navigation.
"""
from __future__ import annotations
import logging, math, os
from typing import Optional, List, Tuple
import fitz
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QSizePolicy,
    QPushButton, QCheckBox, QFrame, QToolButton,
)
from PySide6.QtCore import Qt, Signal, QRectF, QPointF
from PySide6.QtGui import (
    QPixmap, QImage, QPainter, QPen, QColor, QFont, QCursor,
    QMouseEvent, QWheelEvent, QBrush,
)
from ...core.stamp.model import StampConfig
from ...core.stamp.renderer import StampRenderer
from ...core.i18n import tr
from ...core.name_finder import _build_search_terms, search_page_text
from ...core.stamp.variables import VariableResolver
from ..design_tokens import get_colors, RADIUS, checkbox_qss
from ..pdf_open import open_without_locking

log = logging.getLogger(__name__)
SNAP_GRID = 10.0; SNAP_MARGIN = 20.0; SNAP_THRESHOLD = 6.0
RULER_SIZE = 22; HANDLE_SIZE = 8

class _OccurrenceItem:
    def __init__(self, page_num, variant, rect, sign=True):
        self.page_num = page_num; self.variant = variant; self.rect = rect; self.sign = sign

class _H:
    NONE=0; TL=1; TR=2; BL=3; BR=4

class _RulerCanvas(QWidget):
    mouse_press = Signal(QPointF, int)
    mouse_move = Signal(QPointF)
    mouse_release = Signal(QPointF)
    zoom_requested = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True); self.setFocusPolicy(Qt.FocusPolicy.WheelFocus)
        self._pixmap = None; self._zoom = 1.0; self._stamp_rect = None
        self._page_w = 595.0; self._page_h = 842.0
        self._show_grid = False; self._snap_enabled = True; self._show_rulers = True
        self._hover_handle = _H.NONE
        self._is_dark = False
        self._bg_color = QColor(255, 255, 255)
        self._paper_color = QColor(255, 255, 255)

    def set_dark_mode(self, is_dark: bool):
        """Switch canvas colors for dark/light theme."""
        self._is_dark = is_dark
        # Canvas area background follows theme; paper area stays white
        from ..design_tokens import get_colors
        c = get_colors(is_dark)
        self._bg_color = QColor(c['surface-tertiary'])
        self._paper_color = QColor(255, 255, 255)
        self.update()

    def set_pixmap(self, pm): self._pixmap = pm; self.update()
    def set_stamp_rect(self, r): self._stamp_rect = r; self.update()
    def set_page_size(self, w, h): self._page_w = w; self._page_h = h
    def set_zoom(self, z): self._zoom = z; self.update()
    def set_show_grid(self, v): self._show_grid = v; self.update()
    def set_snap_enabled(self, v): self._snap_enabled = v
    def set_show_rulers(self, v): self._show_rulers = v; self.update()

    @property
    def ruler_offset(self): return RULER_SIZE if self._show_rulers else 0

    def _origin(self):
        ro = self.ruler_offset; aw, ah = self.width()-ro, self.height()-ro
        if self._pixmap:
            return ro+max(0,(aw-self._pixmap.width())//2), ro+max(0,(ah-self._pixmap.height())//2)
        return ro, ro

    def _pdf_to_px(self, x, y):
        ox, oy = self._origin(); return int(ox+x*self._zoom), int(oy+y*self._zoom)

    def _px_to_pdf(self, px, py):
        ox, oy = self._origin(); return (px-ox)/self._zoom, (py-oy)/self._zoom

    def _handle_at(self, px, py):
        if not self._stamp_rect: return _H.NONE
        r = self._stamp_rect; hs = HANDLE_SIZE+3
        for ht, cx, cy in [(_H.TL,r.x(),r.y()),(_H.TR,r.x()+r.width(),r.y()),
                            (_H.BL,r.x(),r.y()+r.height()),(_H.BR,r.x()+r.width(),r.y()+r.height())]:
            sx, sy = self._pdf_to_px(cx, cy)
            if abs(px-sx)<=hs and abs(py-sy)<=hs: return ht
        return _H.NONE

    def _on_stamp(self, px, py):
        if not self._stamp_rect: return False
        x, y = self._px_to_pdf(px, py); r = self._stamp_rect
        return r.x()<=x<=r.x()+r.width() and r.y()<=y<=r.y()+r.height()

    def paintEvent(self, event):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), self._bg_color)
        ox, oy = self._origin()
        if self._pixmap:
            # Draw white paper rectangle behind the pixmap
            p.fillRect(ox, oy, self._pixmap.width(), self._pixmap.height(), self._paper_color)
            p.drawPixmap(ox, oy, self._pixmap)
        if self._show_grid and self._pixmap: self._paint_grid(p, ox, oy)
        if self._snap_enabled and self._pixmap: self._paint_margins(p, ox, oy)
        if self._stamp_rect and self._pixmap: self._paint_handles(p)
        if self._show_rulers: self._paint_rulers(p, ox, oy)
        p.end()

    def _paint_grid(self, p, ox, oy):
        pen = QPen(QColor(147,197,253,80)); p.setPen(pen)
        step = SNAP_GRID*self._zoom
        if step < 4: return
        pw, ph = self._page_w*self._zoom, self._page_h*self._zoom
        x = 0.0
        while x <= pw: px=ox+int(x); p.drawLine(px,oy,px,oy+int(ph)); x += step
        y = 0.0
        while y <= ph: py=oy+int(y); p.drawLine(ox,py,ox+int(pw),py); y += step

    def _paint_margins(self, p, ox, oy):
        pen = QPen(QColor(255,100,100,40)); pen.setStyle(Qt.PenStyle.DotLine); p.setPen(pen)
        m = SNAP_MARGIN*self._zoom; pw, ph = self._page_w*self._zoom, self._page_h*self._zoom
        p.drawRect(int(ox+m),int(oy+m),int(pw-2*m),int(ph-2*m))

    def _paint_handles(self, p):
        r = self._stamp_rect
        for ht, cx, cy in [(_H.TL,r.x(),r.y()),(_H.TR,r.x()+r.width(),r.y()),
                            (_H.BL,r.x(),r.y()+r.height()),(_H.BR,r.x()+r.width(),r.y()+r.height())]:
            sx, sy = self._pdf_to_px(cx, cy)
            c = QColor(255,165,0,220) if ht==self._hover_handle else QColor(22,119,255,220)
            p.setBrush(QBrush(c)); p.setPen(Qt.PenStyle.NoPen)
            p.drawRect(sx-HANDLE_SIZE//2,sy-HANDLE_SIZE//2,HANDLE_SIZE,HANDLE_SIZE)

    def _paint_rulers(self, p, ox, oy):
        rs = RULER_SIZE; w, h = self.width(), self.height()
        if self._is_dark:
            ruler_bg, ruler_corner = QColor(40,40,40), QColor(35,35,35)
            ruler_line, tick_c, text_c = QColor(70,70,70), QColor(140,140,140), QColor(160,160,160)
        else:
            ruler_bg, ruler_corner = QColor(240,240,240), QColor(230,230,230)
            ruler_line, tick_c, text_c = QColor(180,180,180), QColor(100,100,100), QColor(80,80,80)
        p.fillRect(0,0,w,rs,ruler_bg); p.fillRect(0,0,rs,h,ruler_bg)
        p.fillRect(0,0,rs,rs,ruler_corner)
        pen = QPen(ruler_line); p.setPen(pen); p.drawLine(rs,0,rs,h); p.drawLine(0,rs,w,rs)
        p.setFont(QFont("Consolas",7))
        step = 50 if 50*self._zoom>=30 else (100 if 100*self._zoom>=30 else 200)
        pt = 0.0
        while pt <= self._page_w:
            px = ox+int(pt*self._zoom)
            if rs<=px<=w:
                p.setPen(tick_c); p.drawLine(px,rs-8,px,rs)
                p.setPen(text_c); p.drawText(px+2,rs-2,f"{int(pt)}")
            pt += step
        pt = 0.0
        while pt <= self._page_h:
            py = oy+int(pt*self._zoom)
            if rs<=py<=h:
                p.setPen(tick_c); p.drawLine(rs-8,py,rs,py)
                p.setPen(text_c); p.save(); p.translate(rs-3,py+2); p.rotate(-90)
                p.drawText(0,0,f"{int(pt)}"); p.restore()
            pt += step
        if self._stamp_rect:
            r = self._stamp_rect; hl = QColor(22,119,255,50)
            sx1,_ = self._pdf_to_px(r.x(),0); sx2,_ = self._pdf_to_px(r.x()+r.width(),0)
            p.fillRect(sx1,0,sx2-sx1,rs,hl)
            _,sy1 = self._pdf_to_px(0,r.y()); _,sy2 = self._pdf_to_px(0,r.y()+r.height())
            p.fillRect(0,sy1,rs,sy2-sy1,hl)

    def mousePressEvent(self, ev):
        if ev.button()==Qt.MouseButton.LeftButton:
            h = self._handle_at(ev.pos().x(),ev.pos().y())
            x,y = self._px_to_pdf(ev.pos().x(),ev.pos().y())
            self.mouse_press.emit(QPointF(x,y),h)
    def mouseMoveEvent(self, ev):
        px,py = ev.pos().x(),ev.pos().y(); h = self._handle_at(px,py)
        if h != self._hover_handle: self._hover_handle=h; self.update()
        if h: self.setCursor(QCursor(Qt.CursorShape.SizeFDiagCursor if h in(_H.TL,_H.BR) else Qt.CursorShape.SizeBDiagCursor))
        elif self._on_stamp(px,py): self.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
        else: self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
        x,y = self._px_to_pdf(px,py); self.mouse_move.emit(QPointF(x,y))
    def mouseReleaseEvent(self, ev):
        if ev.button()==Qt.MouseButton.LeftButton:
            x,y = self._px_to_pdf(ev.pos().x(),ev.pos().y()); self.mouse_release.emit(QPointF(x,y))
    def wheelEvent(self, ev):
        d = ev.angleDelta().y()
        if d: self.zoom_requested.emit(d)
        ev.accept()


class PreviewCanvas(QWidget):
    """Preview with zoom, snap, resize handles, rulers."""
    occurrences_changed = Signal(list)
    stamp_scale_changed = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._config: Optional[StampConfig] = None
        self._pdf_path = ""; self._pdf_doc = None; self._current_page = 0
        self._occurrences: List[_OccurrenceItem] = []; self._current_occ_idx = -1
        self._user_zoom = 1.0; self._base_zoom = 1.0
        self._dragging = False; self._resizing = _H.NONE
        self._drag_off = QPointF(0,0); self._resize_org = QPointF(0,0); self._orig_scale = 1.0
        self._stamp_x = 0.0; self._stamp_y = 0.0; self._stamp_w = 0.0; self._stamp_h = 0.0
        self._is_dark = False
        self._build_ui()

    def set_dark_mode(self, is_dark: bool):
        """Propagate dark/light mode to canvas and inline-styled labels."""
        self._is_dark = is_dark
        self._canvas.set_dark_mode(is_dark)
        self._apply_styles(is_dark)

    def _apply_styles(self, dark: bool):
        """Apply token-based styles to all inline-styled widgets."""
        _c = get_colors(dark)
        r = RADIUS['sm']
        # Toolbar buttons — ghost style with border (matches Sign tab toolbar)
        _tb_s = (
            f"QToolButton {{ background-color: {_c['ghost-button-bg']}; color: {_c['ghost-button-text']}; "
            f"border: 1px solid {_c['ghost-button-border']}; border-radius: {r}px; font-weight: 500; }}"
            f"QToolButton:hover {{ background-color: {_c['ghost-button-hover']}; border-color: {_c['primary-500']}; }}"
            f"QToolButton:pressed {{ background-color: {_c['border-subtle']}; }}"
            f"QToolButton:checked {{ background-color: {_c['primary-500']}; color: {_c['text-on-primary']}; border-color: {_c['primary-500']}; }}"
        )
        for btn in self._tb_buttons:
            btn.setStyleSheet(_tb_s)
        # Info labels
        self._pdf_label.setStyleSheet(f"font-size:12px;color:{_c['text-tertiary']};")
        self._zoom_label.setStyleSheet(
            f"font-size:12px;font-family:'Segoe UI','Helvetica Neue',sans-serif;color:{_c['text-primary']};")
        self._dims_label.setStyleSheet(f"font-size:12px;color:{_c['text-tertiary']};padding:2px;")
        # Occurrences frame
        self._occ_frame.setStyleSheet(
            f"QFrame{{background:{_c['primary-50']};border:2px solid {_c['primary-500']};"
            f"border-radius:{RADIUS['md']}px;padding:6px;}}"
        )
        self._occ_title.setStyleSheet(f"font-weight:600;font-size:13px;color:{_c['text-primary']};")
        # Occurrence nav buttons
        _occ_btn_s = (
            f"QPushButton{{background-color:{_c['primary-500']};color:{_c['text-on-primary']};"
            f"border:none;border-radius:{r}px;padding:4px 10px;font-weight:500;font-size:13px;}}"
            f"QPushButton:hover{{background-color:{_c['primary-600']};}}"
            f"QPushButton:pressed{{background-color:{_c['primary-700']};}}"
        )
        self._btn_prev.setStyleSheet(_occ_btn_s)
        self._btn_next.setStyleSheet(_occ_btn_s)
        self._occ_pos.setStyleSheet(f"font-size:13px;font-weight:600;color:{_c['text-primary']};")
        self._occ_info.setStyleSheet(f"font-size:12px;color:{_c['text-primary']};")
        # Checkbox
        self._sign_cb.setStyleSheet(checkbox_qss(dark=dark))
        # Select all / deselect all buttons
        _sba_s = (
            f"QPushButton{{background-color:{_c['primary-500']};color:{_c['text-on-primary']};"
            f"border:none;border-radius:{r}px;padding:3px 10px;font-size:12px;font-weight:500;}}"
            f"QPushButton:hover{{background-color:{_c['primary-600']};}}"
            f"QPushButton:pressed{{background-color:{_c['primary-700']};}}"
        )
        self._btn_sel_all.setStyleSheet(_sba_s)
        self._btn_desel_all.setStyleSheet(_sba_s)
        self._occ_sum.setStyleSheet(f"font-size:11px;color:{_c['text-tertiary']};")

    def _build_ui(self):
        layout = QVBoxLayout(self); layout.setContentsMargins(0,0,0,0); layout.setSpacing(2)

        # Toolbar
        tb = QHBoxLayout(); tb.setContentsMargins(4,2,4,0)
        self._pdf_label = QLabel("")
        tb.addWidget(self._pdf_label,1)

        b = QToolButton(); b.setText("\u2212"); b.setFixedSize(28,28)
        b.clicked.connect(lambda: self._adj_zoom(-120)); tb.addWidget(b)
        self._zoom_label = QLabel("100%"); self._zoom_label.setFixedWidth(48)
        self._zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tb.addWidget(self._zoom_label)
        b2 = QToolButton(); b2.setText("+"); b2.setFixedSize(28,28)
        b2.clicked.connect(lambda: self._adj_zoom(120)); tb.addWidget(b2)
        bf = QToolButton(); bf.setText("\u229e"); bf.setFixedSize(28,28); bf.setToolTip("Fit")
        bf.clicked.connect(self._zoom_fit); tb.addWidget(bf)

        sep = QFrame(); sep.setFrameShape(QFrame.Shape.VLine); tb.addWidget(sep)
        self._btn_grid = QToolButton(); self._btn_grid.setText("\u25a6"); self._btn_grid.setCheckable(True)
        self._btn_grid.setFixedSize(28,28); self._btn_grid.setToolTip("Grid")
        self._btn_grid.toggled.connect(lambda c: (self._canvas.set_show_grid(c),self._render())); tb.addWidget(self._btn_grid)
        self._btn_ruler = QToolButton(); self._btn_ruler.setText("\U0001f4cf"); self._btn_ruler.setCheckable(True)
        self._btn_ruler.setChecked(True); self._btn_ruler.setFixedSize(28,28); self._btn_ruler.setToolTip("Rulers")
        self._btn_ruler.toggled.connect(lambda c: (self._canvas.set_show_rulers(c),self._render())); tb.addWidget(self._btn_ruler)
        # Store toolbar buttons for restyling
        self._tb_buttons = [b, b2, bf, self._btn_grid, self._btn_ruler]
        layout.addLayout(tb)

        # Canvas
        self._canvas = _RulerCanvas(); self._canvas.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Expanding)
        self._canvas.setMinimumSize(300,200)
        self._canvas.mouse_press.connect(self._on_press); self._canvas.mouse_move.connect(self._on_move)
        self._canvas.mouse_release.connect(self._on_release); self._canvas.zoom_requested.connect(self._adj_zoom)
        # Snap still enabled internally but button removed
        self._canvas.set_snap_enabled(True)
        layout.addWidget(self._canvas,1)

        self._dims_label = QLabel(tr("dims_label")); self._dims_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._dims_label)

        # Occurrences panel
        self._occ_frame = QFrame()
        ol = QVBoxLayout(self._occ_frame); ol.setContentsMargins(6,4,6,4); ol.setSpacing(2)
        self._occ_title = QLabel(tr("occurrences_found",n=0))
        ol.addWidget(self._occ_title)
        nr = QHBoxLayout()
        self._btn_prev = QPushButton(tr("btn_prev_occ")); self._btn_prev.setFixedHeight(26); self._btn_prev.clicked.connect(self._prev_occ); nr.addWidget(self._btn_prev)
        self._occ_pos = QLabel("0/0"); self._occ_pos.setAlignment(Qt.AlignmentFlag.AlignCenter); nr.addWidget(self._occ_pos)
        self._btn_next = QPushButton(tr("btn_next_occ")); self._btn_next.setFixedHeight(26); self._btn_next.clicked.connect(self._next_occ); nr.addWidget(self._btn_next)
        ol.addLayout(nr)
        self._occ_info = QLabel(""); self._occ_info.setWordWrap(True); ol.addWidget(self._occ_info)
        self._sign_cb = QCheckBox(tr("occ_sign_here")); self._sign_cb.setChecked(True); self._sign_cb.toggled.connect(self._on_sign_tog)
        ol.addWidget(self._sign_cb)
        sr = QHBoxLayout()
        self._btn_sel_all = QPushButton(tr("btn_select_all")); self._btn_sel_all.setFixedHeight(22); self._btn_sel_all.clicked.connect(self._sel_all); sr.addWidget(self._btn_sel_all)
        self._btn_desel_all = QPushButton(tr("btn_deselect_all")); self._btn_desel_all.setFixedHeight(22); self._btn_desel_all.clicked.connect(self._desel_all); sr.addWidget(self._btn_desel_all); sr.addStretch()
        self._occ_sum = QLabel(""); sr.addWidget(self._occ_sum); ol.addLayout(sr)
        self._occ_frame.setVisible(False); layout.addWidget(self._occ_frame)

        # Apply initial token-based styles
        self._apply_styles(False)

    # ── Public API ──
    def set_extra_vars(self, extra: dict):
        """Set extra variables (from profile) for variable resolution in preview."""
        self._extra_vars = extra

    def update_preview(self, config):
        self._config = config
        if config.placement.mode == "auto_detect" and self._pdf_doc: self._scan_occ()
        elif config.placement.mode != "auto_detect": self._occurrences.clear(); self._occ_frame.setVisible(False)
        self._render()

    def set_pdf(self, path):
        if not path or not os.path.isfile(path): return
        try:
            if self._pdf_doc: self._pdf_doc.close()
            # Buffered open, so the sample PDF is not left locked: the user may
            # well pick the same file for signing afterwards, and Windows will
            # not let anything be renamed over an open file.
            self._pdf_doc = open_without_locking(path); self._pdf_path = path; self._current_page = 0
            self._pdf_label.setText(os.path.basename(path)); self._user_zoom = 1.0; self._zoom_label.setText("100%")
            if self._config:
                if self._config.placement.mode == "auto_detect": self._scan_occ()
                self._render()
        except Exception as e: log.warning(f"Could not open PDF: {e}")

    def resizeEvent(self, ev): super().resizeEvent(ev); self._render() if self._config else None

    @property
    def has_pdf(self): return self._pdf_doc is not None
    @property
    def current_page(self): return self._current_page + 1
    @property
    def total_pages(self): return len(self._pdf_doc) if self._pdf_doc else 1
    def get_selected_occurrences(self): return [(o.page_num,o.sign) for o in self._occurrences]
    def clear(self):
        if self._pdf_doc: self._pdf_doc.close()
        self._pdf_doc = None; self._pdf_path = ""; self._current_page = 0
        self._occurrences.clear(); self._occ_frame.setVisible(False); self._canvas.set_pixmap(None)
    def set_pdf_page(self, path, page_num=0): self.set_pdf(path); self._current_page = page_num
    def clear_pdf(self): self.clear()

    @property
    def _pw(self):
        if self._pdf_doc and 0<=self._current_page<len(self._pdf_doc): return self._pdf_doc[self._current_page].rect.width
        return 595.0
    @property
    def _ph(self):
        if self._pdf_doc and 0<=self._current_page<len(self._pdf_doc): return self._pdf_doc[self._current_page].rect.height
        return 842.0

    # ── Zoom ──
    def _adj_zoom(self, delta):
        f = 1.15 if delta>0 else 1/1.15; self._user_zoom = max(0.25,min(4.0,self._user_zoom*f))
        self._zoom_label.setText(f"{int(self._user_zoom*100)}%"); self._render()
    def _zoom_fit(self): self._user_zoom = 1.0; self._zoom_label.setText("100%"); self._render()

    # ── Snap ──
    def _snap(self, x, y):
        if not self._canvas._snap_enabled: return x, y
        def axis(v, sz, pg):
            targets = [0, SNAP_MARGIN, pg-SNAP_MARGIN-sz, pg-sz, (pg-sz)/2, round(v/SNAP_GRID)*SNAP_GRID]
            best, bd = v, SNAP_THRESHOLD
            for t in targets:
                d = abs(v-t)
                if d < bd: best,bd = t,d
            return best
        return axis(x,self._stamp_w,self._pw), axis(y,self._stamp_h,self._ph)

    # ── Mouse ──
    def _on_press(self, pos, handle):
        if not self._config: return
        if handle != _H.NONE:
            self._resizing = handle; self._resize_org = pos; self._orig_scale = self._config.scale
        elif self._stamp_x<=pos.x()<=self._stamp_x+self._stamp_w and self._stamp_y<=pos.y()<=self._stamp_y+self._stamp_h:
            self._dragging = True; self._drag_off = QPointF(pos.x()-self._stamp_x,pos.y()-self._stamp_y)
            self._canvas.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))

    def _on_move(self, pos):
        if not self._config: return
        if self._resizing != _H.NONE:
            dx,dy = pos.x()-self._resize_org.x(), pos.y()-self._resize_org.y()
            fmap = {_H.BR: max(dx,dy), _H.TL: -max(dx,dy), _H.TR: max(-dy,dx), _H.BL: max(dy,-dx)}
            f = fmap.get(self._resizing, 0)
            ns = max(0.3, min(3.0, self._orig_scale + f/max(self._stamp_w,50)))
            self._config.scale = ns; self._render(); self.stamp_scale_changed.emit(ns)
        elif self._dragging:
            nx,ny = self._snap(pos.x()-self._drag_off.x(), pos.y()-self._drag_off.y())
            self._stamp_x = max(0,min(nx,self._pw-self._stamp_w))
            self._stamp_y = max(0,min(ny,self._ph-self._stamp_h)); self._render()

    def _on_release(self, pos):
        self._dragging = False; self._resizing = _H.NONE
        self._canvas.setCursor(QCursor(Qt.CursorShape.ArrowCursor))

    # ── Occurrences ──
    def _scan_occ(self):
        self._occurrences.clear(); self._current_occ_idx = -1
        if not self._pdf_doc or not self._config or self._config.placement.mode != "auto_detect":
            self._occ_frame.setVisible(False); return
        vs = self._config.placement.auto_detect.name_variants
        if not vs: self._occ_frame.setVisible(False); return
        for pn in range(len(self._pdf_doc)):
            pg = self._pdf_doc[pn]
            for v in vs:
                v = v.strip()
                if not v: continue
                for t in _build_search_terms(v, True):
                    rects = search_page_text(pg, t)
                    if rects:
                        for r in rects: self._occurrences.append(_OccurrenceItem(pn,t,r))
                        break
        if self._occurrences: self._current_occ_idx = 0; self._occ_frame.setVisible(True)
        else: self._occ_frame.setVisible(False)
        self._upd_occ()

    def _next_occ(self):
        if not self._occurrences: return
        self._current_occ_idx = (self._current_occ_idx+1) % len(self._occurrences)
        o = self._occurrences[self._current_occ_idx]
        if o.page_num != self._current_page: self._current_page = o.page_num
        self._upd_occ(); self._render()
    def _prev_occ(self):
        if not self._occurrences: return
        self._current_occ_idx = (self._current_occ_idx-1) % len(self._occurrences)
        o = self._occurrences[self._current_occ_idx]
        if o.page_num != self._current_page: self._current_page = o.page_num
        self._upd_occ(); self._render()
    def _upd_occ(self):
        n = len(self._occurrences); self._occ_title.setText(tr("occurrences_found",n=n))
        if n>0 and 0<=self._current_occ_idx<n:
            self._occ_pos.setText(f"{self._current_occ_idx+1}/{n}")
            o = self._occurrences[self._current_occ_idx]
            self._occ_info.setText(tr("occ_page_info", page=o.page_num+1, variant=o.variant))
            self._sign_cb.blockSignals(True); self._sign_cb.setChecked(o.sign); self._sign_cb.blockSignals(False)
        else: self._occ_pos.setText("0/0"); self._occ_info.setText("")
        self._occ_sum.setText(f"{sum(1 for o in self._occurrences if o.sign)}/{n}")
    def _on_sign_tog(self, c):
        if 0<=self._current_occ_idx<len(self._occurrences):
            self._occurrences[self._current_occ_idx].sign = c; self._upd_occ()
            self.occurrences_changed.emit(self.get_selected_occurrences())
    def _sel_all(self):
        for o in self._occurrences: o.sign = True
        self._upd_occ(); self.occurrences_changed.emit(self.get_selected_occurrences())
    def _desel_all(self):
        for o in self._occurrences: o.sign = False
        self._upd_occ(); self.occurrences_changed.emit(self.get_selected_occurrences())

    # ── Rendering ──
    def _render(self):
        if not self._config: self._canvas.set_pixmap(None); self._dims_label.setText(tr("dims_label")); return
        try:
            _extra = getattr(self, '_extra_vars', {})
            resolver = VariableResolver(
                filename="document_exemplu.pdf", page_num=self._current_page+1, total_pages=self.total_pages,
                extra_vars=_extra)
            renderer = StampRenderer(self._config, resolver)
            sw, sh = renderer._calculate_stamp_bounds()
            # Account for rotation: the visible bounding box is larger.
            # Must match renderer._render_rotated() which uses margin=10
            # and gets the rotated size from the actual pixmap dimensions.
            rotation = getattr(self._config, 'rotation', 0) or 0
            if rotation and rotation % 360 != 0:
                rad = math.radians(rotation)
                cos_a, sin_a = abs(math.cos(rad)), abs(math.sin(rad))
                margin = 10  # must match renderer
                tw, th = sw + margin * 2, sh + margin * 2
                rsw = tw * cos_a + th * sin_a
                rsh = tw * sin_a + th * cos_a
            else:
                rsw, rsh = sw, sh
            self._stamp_w, self._stamp_h = rsw, rsh
            wm, hm = sw*25.4/72, sh*25.4/72
            self._dims_label.setText(tr("dims_format",w=f"{sw:.0f}",h=f"{sh:.0f}",wmm=f"{wm:.1f}",hmm=f"{hm:.1f}"))
            if self._pdf_doc and 0<=self._current_page<len(self._pdf_doc):
                self._render_pdf(renderer, sw, sh, rsw, rsh)
            else:
                self._render_alone(renderer, sw, sh, rsw, rsh)
        except Exception as e:
            import traceback; log.warning(f"Preview render failed: {e}\n{traceback.format_exc()}")
            self._canvas.set_pixmap(None)

    def _render_pdf(self, renderer, sw, sh, rsw, rsh):
        td = fitz.open(); td.insert_pdf(self._pdf_doc, from_page=self._current_page, to_page=self._current_page)
        tp = td[0]; pw, ph = tp.rect.width, tp.rect.height
        self._canvas.set_page_size(pw, ph)

        # Highlight occurrences
        for o in [oc for oc in self._occurrences if oc.page_num == self._current_page]:
            cur = 0<=self._current_occ_idx<len(self._occurrences) and self._occurrences[self._current_occ_idx] is o
            if o.sign:
                fl,br,op,wd = ((0,.85,0),(0,.6,0),.35,1.5) if cur else ((.7,1,.7),(.5,.8,.5),.25,.5)
            else:
                fl,br,op,wd = ((1,.6,0),(.8,.4,0),.35,1.5) if cur else ((.85,.85,.85),(.6,.6,.6),.15,.5)
            r = o.rect + fitz.Rect(-2,-2,2,2); tp.draw_rect(r, color=br, fill=fl, fill_opacity=op, width=wd)

        # Place stamp — use rotated bounds for positioning so the full
        # rotated stamp fits on page.  The renderer interprets (x,y) as the
        # top-left of the *unrotated* stamp and centers the rotation around
        # (x+sw/2, y+sh/2).  We need to offset so the rotated bbox starts
        # at (stamp_x, stamp_y): renderer_x = stamp_x + (rsw-sw)/2.
        dx, dy = (rsw - sw) / 2, (rsh - sh) / 2
        cfg = self._config; placed = False
        poc = [o for o in self._occurrences if o.page_num == self._current_page]
        if cfg.placement.mode == "auto_detect" and poc:
            tgt = None
            if 0<=self._current_occ_idx<len(self._occurrences) and self._occurrences[self._current_occ_idx].page_num == self._current_page:
                tgt = self._occurrences[self._current_occ_idx]
            else:
                for o in poc:
                    if o.sign: tgt = o; break
            if tgt:
                from ...core.name_finder import calculate_stamp_position, NameLocation
                loc = NameLocation(page_num=tgt.page_num, x0=tgt.rect.x0, y0=tgt.rect.y0, x1=tgt.rect.x1, y1=tgt.rect.y1, variant_found=tgt.variant)
                _, sx, sy = calculate_stamp_position(loc, side=cfg.placement.auto_detect.side,
                    offset_x=cfg.placement.auto_detect.offset_x, offset_y=cfg.placement.auto_detect.offset_y,
                    stamp_width=rsw, stamp_height=rsh)
                self._stamp_x, self._stamp_y = sx, sy; renderer.render_on_page(tp, sx + dx, sy + dy); placed = True

        if not placed:
            fp = cfg.placement.fixed
            x = fp.margin_x if "left" in fp.anchor else (pw-rsw-fp.margin_x if "right" in fp.anchor else (pw-rsw)/2)
            y = fp.margin_y if "top" in fp.anchor else (ph-rsh-fp.margin_y if "bottom" in fp.anchor else (ph-rsh)/2)
            self._stamp_x, self._stamp_y = x, y; renderer.render_on_page(tp, x + dx, y + dy)

        # Zoom and render
        ro = self._canvas.ruler_offset
        aw, ah = max(100,self._canvas.width()-ro-4), max(100,self._canvas.height()-ro-4)
        self._base_zoom = min(aw/pw, ah/ph, 3.0)
        ez = self._base_zoom * self._user_zoom
        pix = tp.get_pixmap(matrix=fitz.Matrix(ez,ez), alpha=False)
        img = QImage(pix.samples,pix.width,pix.height,pix.stride,QImage.Format.Format_RGB888)
        pixmap = QPixmap.fromImage(img)
        # Stamp border — use rotated bounds
        painter = QPainter(pixmap)
        pen = QPen(QColor(22,119,255,180)); pen.setWidth(2); pen.setStyle(Qt.PenStyle.DashLine); painter.setPen(pen)
        painter.drawRect(int(self._stamp_x*ez),int(self._stamp_y*ez),int(rsw*ez),int(rsh*ez)); painter.end()

        self._canvas.set_pixmap(pixmap); self._canvas.set_zoom(ez)
        self._canvas.set_stamp_rect(QRectF(self._stamp_x,self._stamp_y,rsw,rsh))
        td.close()

    def _render_alone(self, renderer, sw, sh, rsw, rsh):
        dm, pad = 35, 20; iw, ih = int(rsw+(pad+dm)*2), int(rsh+(pad+dm)*2)
        doc = fitz.open(); pg = doc.new_page(width=iw, height=ih)
        pg.draw_rect(fitz.Rect(0,0,iw,ih), color=None, fill=(.96,.96,.96))
        for x in range(0,iw,20): pg.draw_line(fitz.Point(x,0),fitz.Point(x,ih),color=(.91,.91,.91),width=.3)
        for y in range(0,ih,20): pg.draw_line(fitz.Point(0,y),fitz.Point(iw,y),color=(.91,.91,.91),width=.3)
        sx, sy = pad+dm, pad+dm; self._stamp_x, self._stamp_y = sx, sy
        dx, dy = (rsw - sw) / 2, (rsh - sh) / 2
        renderer.render_on_page(pg, sx + dx, sy + dy)
        # Dimension lines — show original (unrotated) stamp dimensions
        dc = (.6,.6,.6); yd = sy-12
        pg.draw_line(fitz.Point(sx,yd),fitz.Point(sx+rsw,yd),color=dc,width=.5)
        pg.draw_line(fitz.Point(sx,yd-4),fitz.Point(sx,yd+4),color=dc,width=.5)
        pg.draw_line(fitz.Point(sx+rsw,yd-4),fitz.Point(sx+rsw,yd+4),color=dc,width=.5)
        pg.insert_text(fitz.Point((2*sx+rsw)/2-12,yd-3),f"{sw:.0f} pt",fontsize=7,color=dc)
        xd = sx-12
        pg.draw_line(fitz.Point(xd,sy),fitz.Point(xd,sy+rsh),color=dc,width=.5)
        pg.draw_line(fitz.Point(xd-4,sy),fitz.Point(xd+4,sy),color=dc,width=.5)
        pg.draw_line(fitz.Point(xd-4,sy+rsh),fitz.Point(xd+4,sy+rsh),color=dc,width=.5)
        pg.insert_text(fitz.Point(xd-25,(2*sy+rsh)/2+3),f"{sh:.0f} pt",fontsize=7,color=dc)
        self._canvas.set_page_size(iw, ih)
        ro = self._canvas.ruler_offset; aw, ah = max(100,self._canvas.width()-ro-4), max(100,self._canvas.height()-ro-4)
        z = min(aw/iw, ah/ih, 3.0)*self._user_zoom
        pix = pg.get_pixmap(matrix=fitz.Matrix(z,z),alpha=False)
        iq = QImage(pix.samples,pix.width,pix.height,pix.stride,QImage.Format.Format_RGB888)
        self._canvas.set_pixmap(QPixmap.fromImage(iq)); self._canvas.set_zoom(z)
        self._canvas.set_stamp_rect(QRectF(sx,sy,rsw,rsh)); doc.close()
