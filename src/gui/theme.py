"""
SignPDF — Centralized Theme Engine
===================================
Generates QSS stylesheets from design tokens for light and dark themes.

This module replaces the inline ``_light_qss()`` / ``_dark_qss()`` static
methods formerly living in ``main_window.py``.  Every color, radius, spacing,
and font-size value is read from ``design_tokens.py`` so that the visual
system has a single source of truth.

Usage
-----
    from src.gui.theme import build_qss, apply_theme

    # In MainWindow._apply_theme():
    app.setStyleSheet(build_qss(dark=is_dark))
"""
from __future__ import annotations

from .design_tokens import (
    COLORS_LIGHT, COLORS_DARK,
    RADIUS, SPACING, TYPOGRAPHY, LAYOUT,
    checkbox_qss, get_colors, get_font_family, get_radius, get_spacing, get_typography,
)


MONO_FAMILY = "'JetBrains Mono', 'Consolas', 'Courier New', monospace"


def _c(name: str, palette: dict) -> str:
    """Look up a color token, returning magenta for missing tokens."""
    return palette.get(name, "#FF00FF")


def _triangle_icon_path(direction: str, color: str) -> str:
    """Create a tiny SVG triangle for Qt QSS arrow icons."""
    import hashlib
    import os
    import tempfile

    safe_direction = "up" if direction == "up" else "down"
    digest = hashlib.md5(f"{safe_direction}:{color}".encode()).hexdigest()[:10]
    path = os.path.join(tempfile.gettempdir(), f"signpdf_arrow_{safe_direction}_{digest}.svg")
    if not os.path.exists(path):
        points = "8,4 13,11 3,11" if safe_direction == "up" else "3,5 13,5 8,12"
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" '
            'viewBox="0 0 16 16">'
            f'<polygon points="{points}" fill="{color}"/>'
            '</svg>'
        )
        with open(path, "w") as f:
            f.write(svg)
    return path.replace("\\", "/")


def build_qss(dark: bool = False) -> str:
    """Build the full application QSS from design tokens.

    Parameters
    ----------
    dark : bool
        If *True*, generate the dark-mode stylesheet.

    Returns
    -------
    str
        Complete QSS string suitable for ``QApplication.setStyleSheet()``.

    IMPORTANT: The base rule uses ``QMainWindow`` and ``QDialog`` only — NOT
    bare ``QWidget`` — to avoid clobbering the backgrounds of every internal
    container, canvas, and panel widget.  Individual widget types (QPushButton,
    QLabel, etc.) get their own targeted rules.
    """
    c = get_colors(dark)
    r = get_radius()
    sp_tok = get_spacing()
    typography = get_typography()
    body = typography["body-default"]
    body_sm = typography["body-small"]
    body_xs = typography["body-xs"]
    mono = typography["mono-default"]
    heading_md = typography["heading-md"]
    btn_tok = typography["button-default"]
    font_family = get_font_family()

    # ── Shortcut references ──
    sp = _c("surface-primary", c)
    ss = _c("surface-secondary", c)
    st = _c("surface-tertiary", c)
    sh = _c("surface-hover", c)
    tp = _c("text-primary", c)
    ts = _c("text-secondary", c)
    tt = _c("text-tertiary", c)
    top = _c("text-on-primary", c)
    bs = _c("border-subtle", c)
    bd = _c("border-default", c)
    bf = _c("border-focus", c)
    p50 = _c("primary-50", c)
    p100 = _c("primary-100", c)
    p5 = _c("primary-500", c)
    p6 = _c("primary-600", c)
    p7 = _c("primary-700", c)
    s5 = _c("success-500", c)
    w5 = _c("warning-500", c)
    e5 = _c("error-500", c)
    cta = _c("accent-cta", c)
    cta_h = _c("accent-cta-hover", c)
    cta_p = _c("accent-cta-pressed", c)

    # ── Computed values from tokens ──
    input_height = 36                        # px — unified input height
    spin_button_w = 18                       # px — reserved in-field stepper area
    spin_button_h = (input_height // 2) - 1
    combo_button_w = 20
    up_arrow_icon = _triangle_icon_path("up", ts)
    down_arrow_icon = _triangle_icon_path("down", ts)
    scrollbar_w = sp_tok["space-1"] + 2      # 6px thin scrollbar
    scrollbar_r = scrollbar_w // 2           # 3px rounded thumb
    progressbar_h = 22                       # px
    groupbox_title_size = body_sm["size"]     # 13px section header
    list_item_v_pad = sp_tok["space-2"] + 2  # 10px
    list_item_h_pad = sp_tok["space-4"]      # 16px

    return f"""
    /* =============================================================
       BASE — only top-level containers, not bare QWidget
       ============================================================= */
    QMainWindow {{
        background-color: {sp};
        color: {tp};
        font-family: {font_family};
        font-size: {body['size']}px;
        line-height: {body['line_height']}px;
    }}
    QDialog {{
        background-color: {sp};
        color: {tp};
        font-family: {font_family};
        font-size: {body['size']}px;
        line-height: {body['line_height']}px;
    }}

    /* =============================================================
       MENU BAR
       ============================================================= */
    QMenuBar {{
        background-color: {sp};
        color: {tp};
        font-size: {body['size']}px;
        border-bottom: 1px solid {bs};
    }}
    QMenuBar::item {{
        padding: {sp_tok['space-1']}px {sp_tok['space-3']}px;
    }}
    QMenuBar::item:selected {{
        background-color: {sh};
        border-radius: {r['sm']}px;
    }}
    QMenu {{
        background-color: {sp};
        color: {tp};
        border: 1px solid {bs};
        padding: {sp_tok['space-1']}px;
    }}
    QMenu::item {{
        padding: {sp_tok['space-1'] + 2}px {sp_tok['space-6']}px {sp_tok['space-1'] + 2}px {sp_tok['space-3']}px;
        border-radius: {r['sm']}px;
    }}
    QMenu::item:selected {{
        background-color: {p5};
        color: {top};
    }}
    QMenu::separator {{
        height: 1px;
        background: {bs};
        margin: {sp_tok['space-1']}px {sp_tok['space-2']}px;
    }}

    /* =============================================================
       GROUP BOXES  (Settings, Template Manager, etc.)
       Flat style: no background fill, subtle top border only.
       Title as uppercase section header.
       ============================================================= */
    QGroupBox {{
        border: none;
        border-top: 1px solid {bs};
        border-radius: 0;
        margin-top: {sp_tok['space-4']}px;
        padding: {sp_tok['space-2']}px 0 {sp_tok['space-1']}px 0;
        background-color: transparent;
        font-size: {body['size']}px;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        subcontrol-position: top left;
        padding: 0 {sp_tok['space-1']}px;
        color: {ts};
        font-size: {groupbox_title_size}px;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.5px;
    }}

    /* =============================================================
       DESIGNER PANEL SECTION HEADERS & HINTS
       Flat section headers replacing QGroupBox in Designer panels.
       ============================================================= */
    QLabel#PanelSectionHeader {{
        color: {tp};
        font-size: {body_xs['size']}px;
        font-weight: 600;
        border: none;
        border-top: 1px solid {bd};
        padding: {sp_tok['space-2']}px 0 {sp_tok['space-1']}px {sp_tok['space-1']}px;
        margin-top: {sp_tok['space-1'] + 2}px;
        background: transparent;
    }}
    QLabel#PanelSectionHeaderFirst {{
        color: {tp};
        font-size: {body_xs['size']}px;
        font-weight: 600;
        border: none;
        padding: 2px 0 {sp_tok['space-1']}px {sp_tok['space-1']}px;
        background: transparent;
    }}
    QLabel#PanelHint {{
        color: {tt};
        font-size: {body_xs['size']}px;
        font-style: italic;
        border: none;
        padding: 2px 0;
        background: transparent;
    }}
    QCheckBox#PanelToggle {{
        font-weight: 600;
        font-size: {body['size']}px;
        spacing: {sp_tok['space-1'] + 2}px;
    }}

    {checkbox_qss(dark)}

    /* =============================================================
       BUTTONS  (ghost style — transparent bg, border-default outline)
       Overridden by inline styles for colored CTA / primary buttons.
       ============================================================= */
    QPushButton {{
        background-color: transparent;
        color: {tp};
        border: 1px solid {bd};
        border-radius: {r['md']}px;
        padding: {sp_tok['space-2']}px {sp_tok['space-4']}px;
        font-size: {btn_tok['size']}px;
        font-weight: {btn_tok['weight']};
    }}
    QPushButton:hover {{
        background-color: {sh};
        color: {tp};
    }}
    QPushButton:pressed {{
        background-color: {st};
    }}
    QPushButton:focus {{
        border: 2px solid {bf};
    }}
    QPushButton:disabled {{
        background-color: transparent;
        color: {tt};
        border-color: {bs};
    }}

    /* =============================================================
       TOOL BUTTONS  (ghost flat — no border, transparent bg)
       ============================================================= */
    QToolButton {{
        background-color: transparent;
        color: {tp};
        border: none;
        border-radius: {r['sm']}px;
        padding: {sp_tok['space-1']}px {sp_tok['space-2']}px;
        font-size: {btn_tok['size']}px;
        font-weight: {btn_tok['weight']};
    }}
    QToolButton:hover {{
        background-color: {sh};
        color: {tp};
    }}
    QToolButton:pressed {{
        background-color: {st};
    }}
    QToolButton:disabled {{
        background-color: transparent;
        color: {tt};
    }}

    /* =============================================================
       INPUTS  (QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox)
       Height: {input_height}px, radius md, focus ring with primary-500.
       ============================================================= */
    QLineEdit, QSpinBox, QDoubleSpinBox {{
        background-color: {sp};
        color: {tp};
        border: 1px solid {bd};
        border-radius: {r['md']}px;
        padding: 0 {sp_tok['space-3']}px;
        min-height: {input_height}px;
        font-size: {body['size']}px;
        selection-background-color: {p5};
        selection-color: {top};
    }}
    QSpinBox, QDoubleSpinBox {{
        padding: 0 {spin_button_w + sp_tok['space-2']}px 0 {sp_tok['space-3']}px;
    }}
    QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
        border: 1px solid {p5};
    }}
    QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
        background-color: {st};
        color: {tt};
    }}
    QSpinBox::up-button, QDoubleSpinBox::up-button {{
        subcontrol-origin: border;
        subcontrol-position: top right;
        width: {spin_button_w}px;
        height: {spin_button_h}px;
        border-left: 1px solid {bs};
        border-bottom: 1px solid {bs};
        border-top-right-radius: {r['md']}px;
        background-color: transparent;
    }}
    QSpinBox::down-button, QDoubleSpinBox::down-button {{
        subcontrol-origin: border;
        subcontrol-position: bottom right;
        width: {spin_button_w}px;
        height: {spin_button_h}px;
        border-left: 1px solid {bs};
        border-bottom-right-radius: {r['md']}px;
        background-color: transparent;
    }}
    QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
    QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{
        background-color: transparent;
    }}
    QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
        image: url({up_arrow_icon});
        width: 7px;
        height: 7px;
    }}
    QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
        image: url({down_arrow_icon});
        width: 7px;
        height: 7px;
    }}

    QComboBox {{
        background-color: {sp};
        color: {tp};
        border: 1px solid {bd};
        border-radius: {r['md']}px;
        padding: 0 {combo_button_w + sp_tok['space-3']}px 0 {sp_tok['space-3']}px;
        min-height: {input_height}px;
        font-size: {body['size']}px;
        selection-background-color: {p5};
        selection-color: {top};
        combobox-popup: 0;
    }}
    QComboBox:focus {{
        border: 1px solid {p5};
    }}
    QComboBox::drop-down {{
        subcontrol-origin: border;
        subcontrol-position: top right;
        width: {combo_button_w}px;
        border-left: 1px solid {bs};
        border-top-right-radius: {r['md']}px;
        border-bottom-right-radius: {r['md']}px;
        background-color: transparent;
    }}
    QComboBox::drop-down:hover {{
        background-color: transparent;
    }}
    QComboBox::down-arrow {{
        image: url({down_arrow_icon});
        width: 8px;
        height: 8px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {sp};
        color: {tp};
        border: 1px solid {bs};
        border-radius: {r['md']}px;
        selection-background-color: {p50};
        selection-color: {tp};
        padding: {sp_tok['space-1']}px;
    }}

    /* =============================================================
       LISTS
       ============================================================= */
    QListWidget {{
        background-color: {sp};
        alternate-background-color: {ss};
        color: {tp};
        border: 1px solid {bs};
        border-radius: {r['lg']}px;
        padding: {sp_tok['space-1']}px;
        font-size: {body['size']}px;
    }}
    QListWidget::item {{
        padding: {list_item_v_pad}px {list_item_h_pad}px;
        border: none;
        border-radius: {r['sm']}px;
    }}
    QListWidget::item:selected {{
        background-color: {p50};
        color: {tp};
        border: none;
    }}
    QListWidget::item:hover:!selected {{
        background-color: {sh};
    }}
    QListWidget#SignFileList {{
        background-color: transparent;
        alternate-background-color: {ss};
        border: none;
        border-radius: 0;
        padding: 0;
    }}

    /* =============================================================
       CHECKBOXES
       ============================================================= */
    QCheckBox {{
        spacing: {sp_tok['space-1'] + 2}px;
        color: {tp};
        font-size: {body['size']}px;
    }}
    QCheckBox::indicator {{
        width: {sp_tok['space-4']}px;
        height: {sp_tok['space-4']}px;
        border: 2px solid {bd};
        border-radius: {r['sm']}px;
        background-color: {sp};
    }}
    QCheckBox::indicator:checked {{
        background-color: {p5};
        border-color: {p5};
    }}
    QCheckBox::indicator:hover {{
        border-color: {p6};
    }}

    /* =============================================================
       TEXT EDITS  (general + log view)
       ============================================================= */
    QTextEdit {{
        background-color: {ss};
        color: {tp};
        font-family: {MONO_FAMILY};
        font-size: {mono['size']}px;
        border: 1px solid {bs};
        border-radius: {r['lg']}px;
        padding: {sp_tok['space-2']}px;
    }}
    QTextEdit:focus {{
        border: 1px solid {bf};
    }}
    QTextEdit#logView {{
        background-color: {ss};
        color: {tp};
        font-family: {MONO_FAMILY};
        font-size: {mono['size']}px;
        border: none;
        border-radius: {r['lg']}px;
        padding: {sp_tok['space-2']}px;
    }}

    /* =============================================================
       TEXT BROWSER  (Help tab, documentation dialogs)
       ============================================================= */
    QTextBrowser {{
        background-color: {sp};
        color: {tp};
        border: none;
        font-size: {body['size']}px;
        padding: {sp_tok['space-4']}px;
    }}

    /* =============================================================
       TABLES
       ============================================================= */
    QTableWidget {{
        background-color: {sp};
        alternate-background-color: {ss};
        color: {tp};
        border: 1px solid {bs};
        border-radius: {r['md']}px;
        gridline-color: {bs};
        selection-background-color: {p50};
        selection-color: {tp};
        font-size: {body['size']}px;
    }}
    QTableWidget::item {{
        padding: {sp_tok['space-1']}px {sp_tok['space-2']}px;
    }}
    QTableWidget::item:selected {{
        background-color: {p50};
        color: {tp};
    }}
    QHeaderView::section {{
        background-color: {ss};
        color: {ts};
        border: none;
        border-bottom: 1px solid {bs};
        border-right: 1px solid {bs};
        padding: {sp_tok['space-1'] + 2}px {sp_tok['space-2']}px;
        font-size: {body_sm['size']}px;
        font-weight: 600;
    }}

    /* =============================================================
       PROGRESS BARS
       Height: {progressbar_h}px, rounded, gradient chunk.
       ============================================================= */
    QProgressBar {{
        background-color: {st};
        border: 1px solid {bs};
        border-radius: {progressbar_h // 2}px;
        text-align: center;
        color: {tp};
        font-size: {body_sm['size']}px;
        font-weight: {body_sm['weight']};
        min-height: {progressbar_h}px;
        max-height: {progressbar_h}px;
    }}
    QProgressBar::chunk {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
            stop:0 {p5}, stop:1 {p6});
        border-radius: {progressbar_h // 2 - 1}px;
    }}

    /* =============================================================
       TAB WIDGET  (used inside Designer, Template Manager)
       ============================================================= */
    QTabWidget::pane {{
        border: none;
        border-top: 2px solid {p5};
        background-color: {sp};
    }}
    QTabBar::tab {{
        background-color: {ss};
        color: {ts};
        padding: {sp_tok['space-2']}px {sp_tok['space-5']}px;
        margin-right: 2px;
        border: 1px solid {bs};
        border-bottom: none;
        border-top-left-radius: {r['lg']}px;
        border-top-right-radius: {r['lg']}px;
        font-size: {body['size']}px;
        font-weight: {btn_tok['weight']};
    }}
    QTabBar::tab:selected {{
        background-color: {sp};
        color: {p5};
        font-weight: 600;
        border-bottom: 2px solid {p5};
    }}
    QTabBar::tab:hover:!selected {{
        background-color: {sh};
        color: {tp};
    }}

    /* =============================================================
       SPLITTERS
       ============================================================= */
    QSplitter::handle {{
        background-color: transparent;
    }}
    QSplitter::handle:horizontal {{
        width: {sp_tok['space-2']}px;
    }}
    QSplitter::handle:vertical {{
        height: {sp_tok['space-2']}px;
    }}

    /* =============================================================
       SCROLL BARS  (thin {scrollbar_w}px, rounded thumb, transparent track)
       ============================================================= */
    QScrollBar:vertical {{
        background-color: transparent;
        width: {scrollbar_w}px;
        margin: 0;
    }}
    QScrollBar::handle:vertical {{
        background-color: {bs};
        border-radius: {scrollbar_r}px;
        min-height: {sp_tok['space-6']}px;
    }}
    QScrollBar::handle:vertical:hover {{
        background-color: {bd};
    }}
    QScrollBar:horizontal {{
        background-color: transparent;
        height: {scrollbar_w}px;
        margin: 0;
    }}
    QScrollBar::handle:horizontal {{
        background-color: {bs};
        border-radius: {scrollbar_r}px;
        min-width: {sp_tok['space-6']}px;
    }}
    QScrollBar::handle:horizontal:hover {{
        background-color: {bd};
    }}
    QScrollBar::add-line, QScrollBar::sub-line {{
        height: 0; width: 0;
    }}
    QScrollBar::add-page, QScrollBar::sub-page {{
        background: transparent;
    }}

    /* =============================================================
       SLIDERS
       ============================================================= */
    QSlider::groove:horizontal {{
        height: {scrollbar_w}px;
        border-radius: {scrollbar_r}px;
        background-color: {st};
    }}
    QSlider::handle:horizontal {{
        width: {sp_tok['space-4']}px; height: {sp_tok['space-4']}px;
        margin: -5px 0;
        border-radius: {sp_tok['space-4'] // 2}px;
        background-color: {p5};
        border: 2px solid {sp};
    }}
    QSlider::handle:horizontal:hover {{
        background-color: {p6};
    }}
    QSlider::sub-page:horizontal {{
        background-color: {p5};
        border-radius: {scrollbar_r}px;
    }}
    QSlider::add-page:horizontal {{
        background-color: {st};
        border-radius: {scrollbar_r}px;
    }}

    /* =============================================================
       LABELS
       ============================================================= */
    QLabel {{
        color: {tp};
        background: transparent;
        border: none;
    }}
    QLabel#sectionTitle {{
        font-size: {heading_md['size']}px;
        font-weight: {heading_md['weight']};
        color: {tp};
    }}
    QLabel#hwTipsLabel {{
        color: {ts};
        font-size: {body_sm['size']}px;
        padding: {sp_tok['space-2']}px;
        background: {p50};
        border: 1px solid {bs};
        border-radius: {r['lg']}px;
    }}
    QLabel#profileDetailLabel {{
        font-size: {body_xs['size']}px;
        padding: {sp_tok['space-1'] + 2}px;
        background-color: {st};
        color: {tp};
        border: 1px solid {bs};
        border-radius: {r['md']}px;
    }}
    QFrame#hwThumbFrame {{
        background: {st};
        border: 2px solid {bs};
        border-radius: {r['lg']}px;
    }}
    QLabel#logoSuggestionThumb {{
        border: 2px solid {bs};
        border-radius: {r['lg']}px;
        background: {st};
        padding: {sp_tok['space-1']}px;
    }}

    /* =============================================================
       SETTINGS / PROFILE — hint labels & config path
       ============================================================= */
    QLabel#settingsHint {{
        font-size: {body_xs['size']}px;
        color: {ts};
        padding: 0;
        background: transparent;
    }}
    QLabel#configPathLabel {{
        font-size: {body_xs['size']}px;
        color: {ts};
        background-color: {ss};
        padding: {sp_tok['space-1']}px {sp_tok['space-2']}px;
        border-radius: {r['sm']}px;
    }}
    QLabel#templatePlaceholder {{
        font-size: {body['size']}px;
        color: {tt};
        padding: {sp_tok['space-8'] + sp_tok['space-2']}px;
        background: transparent;
    }}
    QStackedWidget#tmStack {{
        background-color: {sp};
    }}

    /* =============================================================
       SCROLL AREAS  (+ viewport & inner widget transparent)
       ============================================================= */
    QScrollArea {{
        background-color: {sp};
        border: none;
    }}
    /* Make scroll area viewport and content widget transparent so
       the scroll area's themed background shows through. */
    QScrollArea > .QWidget {{
        background-color: transparent;
    }}
    QScrollArea > .QWidget > .QWidget {{
        background-color: transparent;
    }}

    /* =============================================================
       TOOLTIPS
       ============================================================= */
    QToolTip {{
        background-color: {ss};
        color: {tp};
        border: 1px solid {bs};
        padding: {sp_tok['space-1'] + 2}px {sp_tok['space-2']}px;
        border-radius: {r['md']}px;
        font-size: {body_sm['size']}px;
    }}

    /* =============================================================
       FRAMES  (generic color + separator overrides)
       ============================================================= */
    QFrame {{
        color: {tp};
    }}
    QFrame[frameShape="4"],
    QFrame[frameShape="5"] {{
        color: {bs};
    }}

    /* =============================================================
       MESSAGE BOXES
       ============================================================= */
    QMessageBox {{
        background-color: {sp};
    }}
    QMessageBox QLabel {{
        color: {tp};
        font-size: {body['size']}px;
    }}

    /* =============================================================
       STATUS BAR
       ============================================================= */
    QStatusBar {{
        background-color: {sp};
        color: {ts};
        border-top: 1px solid {bs};
        font-size: {body_sm['size']}px;
    }}

    /* =============================================================
       SPECIFIC NAMED WIDGETS
       ============================================================= */
    QWidget#signingBar {{
        background-color: transparent;
    }}
    QWidget#actionsRow {{
        background-color: {sp};
    }}

    /* =============================================================
       DESIGNER TABS — pill style, separator below tab bar
       ============================================================= */
    QTabBar#DesignerTopTabs {{
        qproperty-drawBase: 0;
    }}
    QTabBar#DesignerTopTabs::tab {{
        background-color: transparent;
        color: {tp};
        padding: {sp_tok['space-2']}px {sp_tok['space-3']}px;
        margin: 0 2px 0 0;
        border: none;
        border-radius: {r['sm']}px;
        font-size: {body_sm['size']}px;
        font-weight: {btn_tok['weight']};
    }}
    QTabBar#DesignerTopTabs::tab:selected {{
        color: {tp};
        background-color: {p50};
        font-weight: 600;
    }}
    QTabBar#DesignerTopTabs::tab:hover:!selected {{
        color: {tp};
        background-color: {sh};
    }}
    QTabWidget#DesignerTabs::pane {{
        border: 1px solid {bs};
        border-radius: {r['lg']}px;
        background-color: {st};
        margin-top: 0;
        padding-top: 0;
    }}
    QTabWidget#DesignerTabs > QTabBar {{
        qproperty-drawBase: 0;
    }}
    QTabWidget#DesignerTabs > QTabBar::tab {{
        background-color: transparent;
        color: {tp};
        padding: {sp_tok['space-2']}px {sp_tok['space-3']}px;
        margin: 0 2px {sp_tok['space-1']}px 0;
        border: none;
        border-radius: {r['sm']}px;
        font-size: {body_sm['size']}px;
        font-weight: {btn_tok['weight']};
    }}
    QTabWidget#DesignerTabs > QTabBar::tab:selected {{
        color: {tp};
        background-color: {p50};
        font-weight: 600;
    }}
    QTabWidget#DesignerTabs > QTabBar::tab:hover:!selected {{
        color: {tp};
        background-color: {sh};
    }}

    /* ── DESIGNER — panel backgrounds (scroll area + all children) ── */
    QTabWidget#DesignerTabs QScrollArea {{
        background-color: {st};
        border: none;
    }}
    QTabWidget#DesignerTabs QScrollArea > QWidget {{
        background-color: {st};
    }}
    QWidget#DesignerPanel {{
        background-color: {st};
    }}
    QWidget#DesignerPanel QWidget {{
        background-color: {st};
    }}
    QWidget#DesignerPanel QFrame {{
        background-color: {st};
    }}

    /* ── DESIGNER — form labels (95px fixed, 12px, text-secondary) ── */
    QLabel#DesignerFormLabel {{
        font-size: {body_sm['size']}px;
        font-weight: {btn_tok['weight']};
        color: {tp};
        min-width: 95px;
        max-width: 95px;
        background: transparent;
        border: none;
        padding: 0;
        min-height: {input_height}px;
    }}

    /* ── DESIGNER — section headers ── */
    QTabWidget#DesignerTabs QLabel#PanelSectionHeader {{
        font-size: {body_xs['size']}px;
        font-weight: 600;
        color: {tp};
        border-top: 1px solid {bd};
        padding: {sp_tok['space-2']}px 0 {sp_tok['space-1']}px {sp_tok['space-1']}px;
        margin-top: {sp_tok['space-1'] + 2}px;
    }}
    QTabWidget#DesignerTabs QLabel#PanelSectionHeaderFirst {{
        font-size: {body_xs['size']}px;
        font-weight: 600;
        color: {tp};
        border: none;
        padding: 2px 0 {sp_tok['space-1']}px {sp_tok['space-1']}px;
    }}

    /* ── DESIGNER — all labels compact ── */
    QTabWidget#DesignerTabs QLabel {{
        font-size: {body_sm['size']}px;
        color: {tp};
    }}

    /* ── DESIGNER — inputs: height {input_height}px, font {body_sm['size']}px ── */
    QTabWidget#DesignerTabs QComboBox,
    QTabWidget#DesignerTabs QDoubleSpinBox,
    QTabWidget#DesignerTabs QSpinBox,
    QTabWidget#DesignerTabs QLineEdit {{
        font-size: {body_sm['size']}px;
        padding: 0 {sp_tok['space-3']}px;
        min-height: {input_height}px;
        background-color: {sp};
        border: 1px solid {bd};
        border-radius: {r['md']}px;
        color: {tp};
    }}
    QTabWidget#DesignerTabs QDoubleSpinBox,
    QTabWidget#DesignerTabs QSpinBox {{
        padding: 0 {spin_button_w + sp_tok['space-2']}px 0 {sp_tok['space-3']}px;
    }}
    QTabWidget#DesignerTabs QComboBox:focus,
    QTabWidget#DesignerTabs QDoubleSpinBox:focus,
    QTabWidget#DesignerTabs QSpinBox:focus,
    QTabWidget#DesignerTabs QLineEdit:focus {{
        border-color: {bf};
    }}
    QTabWidget#DesignerTabs QComboBox::drop-down {{
        width: {combo_button_w}px;
    }}
    QTabWidget#DesignerTabs QComboBox::down-arrow {{
        image: url({down_arrow_icon});
        width: 8px;
        height: 8px;
    }}

    /* ── DESIGNER — checkboxes ── */
    QTabWidget#DesignerTabs QCheckBox {{
        font-size: {body_sm['size']}px;
    }}

    /* ── DESIGNER — sliders ── */
    QTabWidget#DesignerTabs QSlider::groove:horizontal {{
        height: {sp_tok['space-1']}px;
        background: {bd};
        border-radius: 2px;
    }}
    QTabWidget#DesignerTabs QSlider::handle:horizontal {{
        width: {body['size']}px; height: {body['size']}px;
        margin: -5px 0;
        background: {p5};
        border-radius: {body['size'] // 2}px;
    }}
    QTabWidget#DesignerTabs QSlider::sub-page:horizontal {{
        background: {p5};
        border-radius: 2px;
    }}

    /* ── DESIGNER — buttons (btn-sm: 28px height, {body_xs['size']}px font) ── */
    QTabWidget#DesignerTabs QPushButton {{
        font-size: {body_xs['size']}px;
        font-weight: {btn_tok['weight']};
        padding: 0 {sp_tok['space-3']}px;
        min-height: 28px;
        border-radius: {r['md']}px;
    }}

    /* ── DESIGNER — QTextEdit (name variants etc.) ── */
    QTabWidget#DesignerTabs QTextEdit {{
        font-size: {body_sm['size']}px;
        background-color: {st};
        border: 1px solid {bd};
        border-radius: {r['md']}px;
        color: {tp};
        padding: {sp_tok['space-1']}px {sp_tok['space-2']}px;
    }}
    QTabWidget#DesignerTabs QTextEdit:focus {{
        border-color: {bf};
    }}

    /* ── DESIGNER — canvas card container ── */
    QFrame#DesignerCanvasCard {{
        background-color: {st};
        border: 1px solid {bs};
        border-radius: {r['lg']}px;
    }}

    /* ── DESIGNER — splitter handle (acts as {sp_tok['space-4']}px gap) ── */
    QSplitter#DesignerSplitter::handle {{
        background-color: transparent;
        width: {sp_tok['space-4']}px;
    }}
    """


def apply_theme(theme_key: str):
    """Apply a theme to the running QApplication.

    Parameters
    ----------
    theme_key : str
        ``"light"`` or ``"dark"``.
    """
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QPalette, QColor
    app = QApplication.instance()
    if not app:
        return
    dark = theme_key == "dark"
    app.setStyleSheet(build_qss(dark=dark))

    # Set placeholder text color via palette (QSS cannot control this)
    c = get_colors(dark)
    palette = app.palette()
    placeholder_color = QColor(c['text-primary'])
    placeholder_color.setAlpha(140)  # slightly dimmer than normal text
    palette.setColor(QPalette.ColorRole.PlaceholderText, placeholder_color)
    app.setPalette(palette)
