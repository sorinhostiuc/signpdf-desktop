"""
SignPDF — Sidebar Navigation Component
========================================
Collapsible left sidebar with icon+label navigation items.

Usage
-----
    sidebar = Sidebar(parent=self)
    sidebar.add_item(SidebarItem("Sign", icon_svg, "sign"))
    sidebar.add_item(SidebarItem("Designer", icon_svg, "designer"))
    sidebar.add_separator()
    sidebar.add_item(SidebarItem("Settings", icon_svg, "settings"))
    sidebar.item_clicked.connect(on_nav_change)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QSizePolicy, QFrame, QGraphicsDropShadowEffect, QScrollArea,
)
from PySide6.QtCore import Signal, Qt, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import QIcon, QColor, QLinearGradient, QPainter, QBrush, QPixmap

from ..design_tokens import (
    get_colors, RADIUS, SPACING, TYPOGRAPHY, LAYOUT, apply_elevation,
)


@dataclass
class SidebarItem:
    """Data class for a sidebar navigation entry."""
    label: str
    icon: QIcon | None = None
    key: str = ""          # unique identifier for the page
    tooltip: str = ""


class _GradientLogoIcon(QWidget):
    """Logo icon — renders the selected app icon scaled to 36x36."""

    def __init__(self, text: str = "S", dark: bool = False, parent=None):
        super().__init__(parent)
        self._text = text
        self._dark = dark
        self.setFixedSize(36, 36)
        self._pixmap = QPixmap()
        self.reload_icon()

    def reload_icon(self):
        try:
            from ..app_icon import app_icon_path
            icon_path = app_icon_path()
        except Exception:
            icon_path = ""
        self._pixmap = QPixmap(icon_path)
        if not self._pixmap.isNull():
            self._pixmap = self._pixmap.scaled(
                36, 36,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        self.update()

    def set_dark(self, dark: bool):
        self._dark = dark
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self._pixmap.isNull():
            painter.drawPixmap(0, 0, self._pixmap)
        else:
            # Fallback: gradient with letter
            c = get_colors(self._dark)
            gradient = QLinearGradient(0, 0, self.width(), self.height())
            gradient.setColorAt(0.0, QColor(c["primary-500"]))
            gradient.setColorAt(1.0, QColor(c["primary-700"]))
            painter.setBrush(QBrush(gradient))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(self.rect(), 8, 8)
            font = painter.font()
            font.setPixelSize(18)
            font.setWeight(font.Weight.Bold)
            painter.setFont(font)
            painter.setPen(QColor(c["text-on-primary"]))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._text)
        painter.end()


class _NavButton(QPushButton):
    """Internal styled button for sidebar items."""

    def __init__(self, item: SidebarItem, parent=None):
        super().__init__(parent)
        self.item = item
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(item.tooltip or item.label)
        if item.icon:
            self.setIcon(item.icon)
            self.setIconSize(self.iconSize())
        self.setText(item.label)
        self.setObjectName(f"NavBtn_{item.key or item.label}")


class Sidebar(QWidget):
    """Collapsible sidebar with icon+label navigation items."""

    item_clicked = Signal(str)   # emits the item key
    collapsed_changed = Signal(bool)

    def __init__(
        self,
        parent=None,
        *,
        dark: bool = False,
        collapsed: bool = False,
    ):
        super().__init__(parent)
        self._dark = dark
        self._collapsed = collapsed
        self._items: list[_NavButton] = []
        self._current_key: str = ""
        self._version_text: str = "v1.1"
        self._show_brand = False

        self.setObjectName("Sidebar")
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)

        width = LAYOUT["sidebar_collapsed"] if collapsed else LAYOUT["sidebar_width"]
        self.setFixedWidth(width)

        self._main_layout = QVBoxLayout(self)
        self._main_layout.setContentsMargins(0, 0, 0, 0)
        self._main_layout.setSpacing(0)

        # ── Brand area ────────────────────────────────────────────
        self._brand_area = QWidget(self)
        self._brand_area.setObjectName("SidebarBrand")
        self._brand_area.setFixedHeight(64)
        brand_layout = QHBoxLayout(self._brand_area)
        brand_layout.setContentsMargins(
            SPACING["space-3"], 0, SPACING["space-3"], 0,
        )
        brand_layout.setSpacing(SPACING["space-3"])

        # Logo icon — gradient rounded square with "S"
        self._logo_icon = _GradientLogoIcon("S", dark=dark)
        brand_layout.addWidget(self._logo_icon)

        # Title + version on same line
        self._title_container = QWidget()
        title_h = QHBoxLayout(self._title_container)
        title_h.setContentsMargins(0, 0, 0, 0)
        title_h.setSpacing(SPACING["space-2"])

        self._logo_label = QLabel("SignPDF")
        self._logo_label.setObjectName("SidebarLogoText")
        title_h.addWidget(self._logo_label)

        self._version_label = QLabel(self._version_text)
        self._version_label.setObjectName("SidebarVersionLabel")
        title_h.addWidget(self._version_label)
        title_h.addStretch()

        brand_layout.addWidget(self._title_container, 1)

        self._brand_area.setVisible(self._show_brand)
        self._brand_area.setFixedHeight(64 if self._show_brand else 0)
        self._main_layout.addWidget(self._brand_area)

        # ── Navigation items container ─────────────────────────
        self._nav_container = QWidget()
        self._nav_layout = QVBoxLayout(self._nav_container)
        self._nav_layout.setContentsMargins(
            SPACING["space-2"], SPACING["space-2"],
            SPACING["space-2"], SPACING["space-2"],
        )
        self._nav_layout.setSpacing(2)  # 2px bottom margin between items

        self._nav_scroll = QScrollArea()
        self._nav_scroll.setObjectName("SidebarScroll")
        self._nav_scroll.setWidgetResizable(True)
        self._nav_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._nav_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._nav_scroll.setWidget(self._nav_container)
        self._main_layout.addWidget(self._nav_scroll, 1)

        # Collapse toggle hidden — kept for backward compat (toggle_collapse still works via Ctrl+B)
        self._toggle_btn = QPushButton(self)
        self._toggle_btn.setObjectName("SidebarToggle")
        self._toggle_btn.setVisible(False)
        self._toggle_btn.clicked.connect(self.toggle_collapse)

        self.apply_theme(dark)
        self._update_collapsed_state()

    # ── Public API ────────────────────────────────────────────────

    def set_version(self, version: str):
        """Set the version label text (e.g. 'v1.0.0')."""
        self._version_text = version
        self._version_label.setText(version)

    def reload_logo_icon(self):
        self._logo_icon.reload_icon()

    def add_item(self, item: SidebarItem):
        """Add a navigation item to the sidebar."""
        btn = _NavButton(item, self)
        btn.clicked.connect(lambda checked, k=item.key: self._on_item_clicked(k))
        self._items.append(btn)
        self._nav_layout.addWidget(btn)
        self._style_button(btn)

    def add_separator(self):
        """Add a visual separator between nav groups."""
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setObjectName("SidebarSep")
        self._nav_layout.addWidget(line)

    def add_group_label(self, text: str):
        """Add a small uppercase section label (e.g. 'PRINCIPAL', 'SISTEM')."""
        lbl = QLabel(text.upper())
        lbl.setObjectName("SidebarGroupLabel")
        self._style_group_label(lbl)
        self._nav_layout.addWidget(lbl)

    def add_action_button(self, text: str, object_name: str = "", secondary: bool = False) -> QPushButton:
        """Add a styled action button (not a nav item) to the sidebar."""
        btn = QPushButton(text)
        btn._secondary = secondary
        if object_name:
            btn.setObjectName(object_name)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._nav_layout.addWidget(btn)
        self._action_buttons = getattr(self, '_action_buttons', [])
        self._action_buttons.append(btn)
        self._style_action_button(btn)
        return btn

    def add_custom_widget(self, widget: QWidget):
        """Add a custom widget to the nav layout."""
        self._nav_layout.addWidget(widget)
        self._custom_widgets = getattr(self, '_custom_widgets', [])
        self._custom_widgets.append(widget)

    def add_stretch(self):
        """Push subsequent items to the bottom."""
        self._nav_layout.addStretch()

    def set_current(self, key: str):
        """Select an item by key."""
        self._current_key = key
        for btn in self._items:
            btn.setChecked(btn.item.key == key)

    # ── Collapse animation ────────────────────────────────────────

    def toggle_collapse(self):
        """Toggle between expanded and collapsed states."""
        self._collapsed = not self._collapsed
        self.collapsed_changed.emit(self._collapsed)

        target = LAYOUT["sidebar_collapsed"] if self._collapsed else LAYOUT["sidebar_width"]

        anim = QPropertyAnimation(self, b"maximumWidth")
        anim.setDuration(200)
        anim.setStartValue(self.width())
        anim.setEndValue(target)
        anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        anim.finished.connect(lambda: self.setFixedWidth(target))
        anim.start()
        # Keep reference so it doesn't get GC'd
        self._collapse_anim = anim

        self._update_collapsed_state()

    def _update_collapsed_state(self):
        """Show/hide labels based on collapsed state."""
        self._logo_label.setVisible(not self._collapsed)
        self._version_label.setVisible(not self._collapsed)
        self._title_container.setVisible(not self._collapsed)
        self._toggle_btn.setText("\u276f" if self._collapsed else "\u276e")  # ❯ or ❮
        for btn in self._items:
            if self._collapsed:
                btn.setText("")
            else:
                btn.setText(btn.item.label)
        # Hide group labels and action buttons when collapsed
        for i in range(self._nav_layout.count()):
            item = self._nav_layout.itemAt(i)
            if item and item.widget():
                w = item.widget()
                if w.objectName() == "SidebarGroupLabel":
                    w.setVisible(not self._collapsed)
        for btn in getattr(self, '_action_buttons', []):
            # Respect explicit hide (e.g. during signing) — only show if not force-hidden
            if not btn.property("force_hidden"):
                btn.setVisible(not self._collapsed)
        for widget in getattr(self, '_custom_widgets', []):
            if widget.property("hide_when_collapsed"):
                widget.setVisible(not self._collapsed)

    # ── Internal event handler ────────────────────────────────────

    def _on_item_clicked(self, key: str):
        self.set_current(key)
        self.item_clicked.emit(key)

    # ── Styling helpers ───────────────────────────────────────────

    def _style_button(self, btn: _NavButton):
        """Apply token-based styles to a nav button."""
        c = get_colors(self._dark)

        # Active left accent: 3px wide primary-500 with rounded right edges
        # QSS border-left doesn't support per-corner radius, so we use
        # border-left for the accent and border-radius for the button shape.
        btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {c['text-secondary']};
                border: none;
                border-radius: {RADIUS['sm']}px;
                padding: 9px 12px;
                text-align: left;
                font-size: 13.5px;
                font-weight: 500;
            }}
            QPushButton:checked {{
                background-color: {c['primary-50']};
                color: {c['primary-600']};
                font-weight: 600;
                border-left: 3px solid {c['primary-500']};
                border-top-right-radius: {RADIUS['sm']}px;
                border-bottom-right-radius: {RADIUS['sm']}px;
                border-top-left-radius: 0px;
                border-bottom-left-radius: 0px;
            }}
            QPushButton:hover:!checked {{
                background-color: {c['surface-tertiary']};
                color: {c['text-primary']};
            }}
        """)

    def _style_group_label(self, lbl: QLabel):
        """Apply token-based styles to a group label."""
        c = get_colors(self._dark)
        lbl.setStyleSheet(
            f"QLabel#SidebarGroupLabel {{ "
            f"color: {c['text-tertiary']}; "
            f"font-size: 11px; font-weight: 600; "
            f"letter-spacing: 0.8px; "
            f"padding: {SPACING['space-3']}px {SPACING['space-3']}px {SPACING['space-1']}px; "
            f"background: transparent; border: none; }}"
        )

    def _style_action_button(self, btn: QPushButton):
        """Apply action style to a sidebar button."""
        c = get_colors(self._dark)
        if getattr(btn, '_secondary', False):
            # Verify-style: ghost button, derived from appearance primary color.
            btn.setStyleSheet(
                f"QPushButton {{ "
                f"background-color: {c['ghost-button-bg']}; "
                f"color: {c['ghost-button-text']}; "
                f"border: 1px solid {c['ghost-button-border']}; "
                f"border-radius: {RADIUS['sm']}px; "
                f"padding: 10px 16px; font-size: 13px; font-weight: 600; "
                f"text-align: center; }} "
                f"QPushButton:hover {{ "
                f"background-color: {c['ghost-button-hover']}; "
                f"border-color: {c['primary-500']}; }} "
                f"QPushButton:pressed {{ "
                f"background-color: {c['primary-100']}; }}"
            )
            # Apply subtle elevation on hover via shadow effect
            apply_elevation(btn, level=1, dark=self._dark)
        else:
            # Sign-style: gradient background (primary-500 → primary-600), white text, shadow
            # QSS doesn't support gradients natively for QPushButton backgrounds,
            # so we use a solid color with hover that transitions to darker shade
            btn.setStyleSheet(
                f"QPushButton {{ "
                f"background-color: qlineargradient("
                f"x1:0, y1:0, x2:1, y2:1, "
                f"stop:0 {c['primary-500']}, stop:1 {c['primary-600']}); "
                f"color: {c['text-on-primary']}; "
                f"border: none; border-radius: {RADIUS['sm']}px; "
                f"padding: 10px 16px; font-size: 13px; font-weight: 600; "
                f"text-align: center; }} "
                f"QPushButton:hover {{ "
                f"background-color: qlineargradient("
                f"x1:0, y1:0, x2:1, y2:1, "
                f"stop:0 {c['primary-600']}, stop:1 {c['primary-700']}); }} "
                f"QPushButton:pressed {{ "
                f"background-color: {c['primary-700']}; }}"
            )
            # Apply drop shadow for depth
            apply_elevation(btn, level=2, dark=self._dark)

    # ── Theme application ─────────────────────────────────────────

    def apply_theme(self, dark: bool = False):
        """Re-apply all styles from tokens."""
        self._dark = dark
        c = get_colors(dark)

        self.setStyleSheet(f"""
            QWidget#Sidebar {{
                background-color: {c['surface-secondary']};
                border-right: 1px solid {c['border-subtle']};
            }}
            QScrollArea#SidebarScroll {{
                background: transparent;
                border: none;
            }}
            QScrollArea#SidebarScroll > QWidget > QWidget {{
                background: transparent;
            }}
            QScrollArea#SidebarScroll QScrollBar:vertical {{
                background: transparent;
                width: 8px;
                margin: 4px 1px 4px 0px;
            }}
            QScrollArea#SidebarScroll QScrollBar::handle:vertical {{
                background: {c['border-default']};
                border-radius: 4px;
                min-height: 28px;
            }}
            QScrollArea#SidebarScroll QScrollBar::handle:vertical:hover {{
                background: {c['text-tertiary']};
            }}
            QScrollArea#SidebarScroll QScrollBar::add-line:vertical,
            QScrollArea#SidebarScroll QScrollBar::sub-line:vertical {{
                height: 0px;
                background: transparent;
            }}
            QScrollArea#SidebarScroll QScrollBar::add-page:vertical,
            QScrollArea#SidebarScroll QScrollBar::sub-page:vertical {{
                background: transparent;
            }}
            QWidget#SidebarBrand {{
                border-bottom: 1px solid {c['border-subtle']};
                background: transparent;
            }}
        """)

        # Logo icon gradient is handled by paintEvent
        self._logo_icon.set_dark(dark)

        self._logo_label.setStyleSheet(f"""
            QLabel#SidebarLogoText {{
                color: {c['text-primary']};
                font-size: 17px;
                font-weight: 700;
                background: transparent;
                border: none;
            }}
        """)
        self._version_label.setStyleSheet(f"""
            QLabel#SidebarVersionLabel {{
                color: {c['text-tertiary']};
                font-size: 11px;
                font-weight: 400;
                background: transparent;
                border: none;
                padding: 0;
                margin: 0;
            }}
        """)
        self._toggle_btn.setStyleSheet(f"""
            QPushButton#SidebarToggle {{
                background-color: transparent;
                color: {c['text-tertiary']};
                border: none;
                border-top: 1px solid {c['border-subtle']};
                font-size: 14px;
            }}
            QPushButton#SidebarToggle:hover {{
                color: {c['text-primary']};
                background-color: {c['surface-hover']};
            }}
        """)
        # Re-style separator lines and group labels
        for i in range(self._nav_layout.count()):
            item = self._nav_layout.itemAt(i)
            if not item:
                continue
            w = item.widget()
            if not w:
                continue
            if isinstance(w, QFrame) and w.objectName() == "SidebarSep":
                w.setStyleSheet(f"color: {c['border-subtle']};")
            elif isinstance(w, QLabel) and w.objectName() == "SidebarGroupLabel":
                self._style_group_label(w)

        # Re-style all nav buttons
        for btn in self._items:
            self._style_button(btn)
        # Re-style action buttons
        for btn in getattr(self, '_action_buttons', []):
            self._style_action_button(btn)
