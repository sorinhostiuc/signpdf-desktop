"""
SignPDF — Stamp Designer Window
Visual editor with tabbed property panels (left) and live preview canvas (right).
"""
from __future__ import annotations
import json
import logging
import os
import sys
from pathlib import Path
from typing import Optional, Dict

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QSplitter, QTabWidget, QScrollArea,
    QComboBox, QLineEdit, QPushButton,
    QLabel, QMenuBar, QMenu, QFileDialog,
    QApplication, QDialog, QSizePolicy, QTabBar,
)
from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtGui import QUndoStack, QUndoCommand

from ...core.stamp.model import StampConfig
from ...core.i18n import tr
from ..design_tokens import get_colors, RADIUS, SPACING, TYPOGRAPHY, checkbox_qss
from ..styled_dialogs import (
    styled_question, styled_info,
    _center_on_parent,
)
from ...core.config import get_stamps_dir
from ...core.repositories import StampRepository
from .preview_canvas import PreviewCanvas
from .panels import ContainerPanel, LogoPanel, TextPanel, PlacementPanel, HandwrittenPanel

log = logging.getLogger(__name__)


class StampUndoCommand(QUndoCommand):
    """Snapshot-based undo command for stamp editing."""
    def __init__(self, designer: 'StampDesigner', description: str, old_json: str, new_json: str):
        super().__init__(description)
        self._designer = designer
        self._old = old_json
        self._new = new_json

    def redo(self):
        self._designer._restore_from_json(self._new)

    def undo(self):
        self._designer._restore_from_json(self._old)


class StampDesigner(QMainWindow):
    """Visual stamp designer with live preview."""

    stamp_saved = Signal(str)  # emits stamp name after save

    def __init__(self, parent=None, initial_stamp: Optional[str] = None,
                 logo_suggestions: Optional[list] = None,
                 embedded: bool = False):
        super().__init__(parent)
        self._embedded = embedded
        if not embedded:
            self.setWindowTitle(tr("designer_window_title"))
            self.setMinimumSize(1100, 700)
            self.resize(1200, 780)
        self._logo_suggestions = logo_suggestions or []
        self._stamps: Dict[str, StampConfig] = {}
        self._current_config: Optional[StampConfig] = None
        self._dirty = False
        self._loading = False

        # Undo/Redo
        self._undo_stack = QUndoStack(self)
        self._editing_name: str = ""  # saved stamp being edited; empty for a new one
        self._undo_stack.setUndoLimit(50)
        self._last_snapshot: str = ""  # JSON snapshot before change
        self._snapshot_timer = QTimer(self)
        self._snapshot_timer.setSingleShot(True)
        self._snapshot_timer.setInterval(800)  # coalesce rapid edits
        self._snapshot_timer.timeout.connect(self._commit_undo_snapshot)

        # Debounce timer for preview updates
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(300)
        self._preview_timer.timeout.connect(self._do_update_preview)

        try:
            from src.core.config import AppSettings
            self._is_dark = AppSettings.load().theme == "dark"
        except Exception:
            self._is_dark = False

        # Block dirty tracking for the entire init phase — panel construction
        # and initial stamp loading emit signals that would falsely set _dirty.
        self._loading = True
        try:
            self._load_all_stamps()
            # Subscribe to repository changes so external saves/deletes refresh us
            self._repo.stamps_changed.connect(self._on_stamps_changed_external)
            self._build_ui()
            if not embedded:
                self._build_menu()
                self._apply_title_bar_theme()

            # Load initial stamp
            if initial_stamp and initial_stamp in self._stamps:
                self._stamp_combo.setCurrentText(initial_stamp)
            elif self._stamps:
                self._stamp_combo.setCurrentIndex(0)
            self._on_stamp_selected(self._stamp_combo.currentText())
        finally:
            self._loading = False
            self._dirty = False
            # Stop any pending timers triggered during init
            self._preview_timer.stop()
            self._snapshot_timer.stop()

    # ── UI Construction ──────────────────────────────────────────────────

    def _build_ui(self):
        if self._embedded:
            # Build as a plain QWidget (no menuBar, no statusBar)
            self._embedded_widget = QWidget()
            self._embedded_widget.setObjectName("DesignerEmbedded")
            main_layout = QVBoxLayout(self._embedded_widget)
            main_layout.setContentsMargins(0, 0, 0, 0)
            main_layout.setSpacing(12)
            top_bar = self._build_top_bar(include_undo_redo=True)
            splitter = self._build_content_splitter()
            main_layout.addWidget(self._build_designer_top_row(top_bar))
            main_layout.addWidget(splitter, stretch=1)
            # Inline notification bar (bottom of the embedded widget)
            self._notif_label = QLabel()
            self._notif_label.setVisible(False)
            self._notif_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._notif_label.setContentsMargins(12, 6, 12, 6)
            main_layout.addWidget(self._notif_label)
            self._notif_timer = QTimer(self)
            self._notif_timer.setSingleShot(True)
            self._notif_timer.timeout.connect(self._hide_notification)
            self.setCentralWidget(self._embedded_widget)
            self._build_embedded_shortcuts()
            self._refresh_stamp_combo()
        else:
            central = QWidget()
            self.setCentralWidget(central)
            main_layout = QVBoxLayout(central)
            main_layout.setContentsMargins(16, 8, 16, 16)
            main_layout.setSpacing(8)
            top_bar = self._build_top_bar(include_undo_redo=False)
            splitter = self._build_content_splitter()
            main_layout.addWidget(self._build_designer_top_row(top_bar))
            main_layout.addWidget(splitter, stretch=1)
            # Status bar
            self._status = self.statusBar()
            self._show_status(tr("ready"))
            self._refresh_stamp_combo()

    def _build_top_bar(self, include_undo_redo: bool = False) -> QHBoxLayout:
        """Build the top bar with stamp combo, name edit, and action buttons."""
        top_bar = QHBoxLayout()

        top_bar.addWidget(QLabel(tr("lbl_stamp")))
        self._stamp_combo = QComboBox()
        self._stamp_combo.setMinimumWidth(280)
        self._stamp_combo.setFixedHeight(34)
        self._stamp_combo.setEditable(True)
        self._stamp_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self._stamp_combo.setCompleter(None)  # disable auto-completer popup
        # Single click opens dropdown (default), double-click enables name editing
        self._stamp_combo.lineEdit().setReadOnly(True)
        self._stamp_combo.currentTextChanged.connect(self._on_stamp_selected)
        # Install event filter on lineEdit (not combo) to catch double-click
        if self._stamp_combo.lineEdit():
            self._stamp_combo.lineEdit().installEventFilter(self)
        top_bar.addWidget(self._stamp_combo)

        # Hidden name edit — kept for backward compat (_collect_config reads from it)
        self._name_edit = QLineEdit(self)
        self._name_edit.setVisible(False)
        self._name_edit.textChanged.connect(self._mark_dirty)

        top_bar.addSpacing(SPACING["space-3"])

        is_dark = self._is_dark if hasattr(self, '_is_dark') else False
        c = get_colors(is_dark)
        r = RADIUS['sm']
        ghost_bg = c['surface-secondary'] if is_dark else c['ghost-button-bg']
        ghost_hover = c['surface-tertiary'] if is_dark else c['ghost-button-hover']
        ghost_text = c['text-primary'] if is_dark else c['ghost-button-text']
        ghost_border = c['border-default'] if is_dark else c['ghost-button-border']

        # Ghost button style — visible border + text for dark mode
        _ghost_btn_style = (
            f"QPushButton {{ background-color: {ghost_bg}; color: {ghost_text}; "
            f"border: 1px solid {ghost_border}; border-radius: {r}px; padding: 0px 12px; "
            f"font-weight: 500; font-size: 12px; min-height: 34px; }}"
            f"QPushButton:hover {{ background-color: {ghost_hover}; border-color: {c['primary-500']}; }}"
            f"QPushButton:pressed {{ background-color: {c['border-subtle']}; }}"
            f"QPushButton:disabled {{ color: {c['text-tertiary']}; }}"
        )

        # Primary button style (btn-sm-primary): filled primary
        _primary_btn_style = (
            f"QPushButton {{ background-color: {c['primary-500']}; color: {c['text-on-primary']}; "
            f"border: none; border-radius: {r}px; padding: 0px 12px; "
            f"font-weight: 500; font-size: 12px; min-height: 34px; }}"
            f"QPushButton:hover {{ background-color: {c['primary-600']}; }}"
            f"QPushButton:pressed {{ background-color: {c['primary-700']}; }}"
            f"QPushButton:disabled {{ background-color: {c['surface-tertiary']}; color: {c['text-tertiary']}; }}"
        )

        # Undo/Redo buttons for embedded mode — ghost style
        if include_undo_redo:
            self._btn_undo = QPushButton("\u21a9 Undo")
            self._btn_undo.setFixedHeight(34)
            self._btn_undo.setStyleSheet(_primary_btn_style)
            self._btn_undo.setProperty("signpdf_button_role", "primary")
            self._btn_undo.setEnabled(False)
            self._btn_undo.clicked.connect(self._undo_stack.undo)
            top_bar.addWidget(self._btn_undo)

            self._btn_redo = QPushButton("\u21aa Redo")
            self._btn_redo.setFixedHeight(34)
            self._btn_redo.setStyleSheet(_primary_btn_style)
            self._btn_redo.setProperty("signpdf_button_role", "primary")
            self._btn_redo.setEnabled(False)
            self._btn_redo.clicked.connect(self._undo_stack.redo)
            top_bar.addWidget(self._btn_redo)

            self._undo_stack.canUndoChanged.connect(self._btn_undo.setEnabled)
            self._undo_stack.canRedoChanged.connect(self._btn_redo.setEnabled)

        # Save — primary style (main action)
        btn_save = QPushButton(tr('btn_save_stamp'))
        btn_save.setFixedHeight(34)
        btn_save.setStyleSheet(_primary_btn_style)
        btn_save.setProperty("signpdf_button_role", "primary")
        btn_save.clicked.connect(self._save_stamp)
        top_bar.addWidget(btn_save)

        # New — ghost style (secondary action)
        btn_new = QPushButton(tr('btn_new_stamp'))
        btn_new.setFixedHeight(34)
        btn_new.setStyleSheet(_primary_btn_style)
        btn_new.setProperty("signpdf_button_role", "primary")
        btn_new.clicked.connect(self._new_stamp)
        top_bar.addWidget(btn_new)

        # Delete — error style
        _delete_btn_style = (
            f"QPushButton {{ background-color: {c['error-500']}; color: {c['text-on-primary']}; "
            f"border: none; border-radius: {r}px; padding: 0px 12px; "
            f"font-weight: 500; font-size: 12px; min-height: 34px; }}"
            f"QPushButton:hover {{ background-color: {c['error-600']}; }}"
            f"QPushButton:pressed {{ background-color: {c['error-700']}; }}"
        )
        btn_delete = QPushButton(tr('btn_delete_stamp'))
        btn_delete.setFixedHeight(34)
        btn_delete.setStyleSheet(_delete_btn_style)
        btn_delete.setProperty("signpdf_button_role", "danger")
        btn_delete.setToolTip(tr("btn_delete_stamp_tip"))
        btn_delete.clicked.connect(self._delete_stamp)
        top_bar.addWidget(btn_delete)

        # Debug buttons (doar în development)
        if os.getenv("DEBUG", "").lower() in ("1", "true", "yes"):
            btn_debug = QPushButton(tr('btn_debug'))
            btn_debug.setFixedHeight(34)
            btn_debug.setToolTip(tr("btn_debug_tip"))
            btn_debug.setStyleSheet(_ghost_btn_style)
            btn_debug.clicked.connect(self._show_debug_info)
            top_bar.addWidget(btn_debug)

            btn_force = QPushButton(tr('btn_refresh'))
            btn_force.setFixedHeight(34)
            btn_force.setToolTip(tr("btn_refresh_tip"))
            btn_force.setStyleSheet(_ghost_btn_style)
            btn_force.clicked.connect(self._force_refresh_preview)
            top_bar.addWidget(btn_force)

        top_bar.addStretch(1)

        return top_bar

    def _build_designer_top_row(self, top_bar: QHBoxLayout) -> QWidget:
        """Single designer toolbar row: stamp actions left, property tabs right."""
        row_w = QWidget()
        row_w.setObjectName("DesignerTopRow")
        row = QHBoxLayout(row_w)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACING["space-3"])

        toolbar_w = QWidget()
        toolbar_w.setObjectName("DesignerToolbar")
        top_bar.setContentsMargins(0, 0, 0, 0)
        top_bar.setSpacing(SPACING["space-2"])
        toolbar_w.setLayout(top_bar)
        toolbar_w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        row.addWidget(toolbar_w, 1)

        self._top_tab_bar = QTabBar()
        self._top_tab_bar.setObjectName("DesignerTopTabs")
        self._top_tab_bar.setDrawBase(False)
        self._top_tab_bar.setExpanding(False)
        self._top_tab_bar.setElideMode(Qt.TextElideMode.ElideNone)
        for idx in range(self._tabs.count()):
            self._top_tab_bar.addTab(self._tabs.tabText(idx))
        self._top_tab_bar.currentChanged.connect(self._tabs.setCurrentIndex)
        self._tabs.currentChanged.connect(self._top_tab_bar.setCurrentIndex)
        self._top_tab_bar.setCurrentIndex(self._tabs.currentIndex())

        tabs_holder = QWidget()
        tabs_holder.setObjectName("DesignerTopTabsHolder")
        tabs_holder.setMinimumWidth(320)
        tabs_holder.setMaximumWidth(420)
        tabs_holder.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        tabs_lay = QHBoxLayout(tabs_holder)
        tabs_lay.setContentsMargins(0, 0, 0, 0)
        tabs_lay.setSpacing(0)
        tabs_lay.addWidget(self._top_tab_bar, 0, Qt.AlignmentFlag.AlignLeft)
        row.addWidget(tabs_holder)

        return row_w

    def _build_content_splitter(self) -> QSplitter:
        """Build the main splitter: preview (left, flex 1) + panels (right, 360px).

        Layout matches the mockup: preview canvas takes remaining space,
        property panels are fixed-width on the right.
        """
        from PySide6.QtWidgets import QFrame
        c = get_colors(self._is_dark if hasattr(self, '_is_dark') else False)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setObjectName("DesignerSplitter")

        # ── LEFT: preview canvas wrapped in a card-style container ──
        canvas_card = QFrame()
        canvas_card.setObjectName("DesignerCanvasCard")
        canvas_layout = QVBoxLayout(canvas_card)
        canvas_layout.setContentsMargins(0, 0, 0, 0)
        canvas_layout.setSpacing(0)

        self._preview = PreviewCanvas()
        from src.core.config import AppSettings
        self._preview.set_dark_mode(AppSettings.load().theme == "dark")
        canvas_layout.addWidget(self._preview, 1)

        splitter.addWidget(canvas_card)

        # ── RIGHT: tabbed property panels (360px) ──
        self._tabs = QTabWidget()
        self._tabs.setObjectName("DesignerTabs")

        self._container_panel = ContainerPanel()
        self._container_panel.setObjectName("DesignerPanel")
        self._container_panel.changed.connect(self._schedule_preview)
        self._tabs.addTab(self._wrap_scroll(self._container_panel), tr("tab_container"))

        self._logo_panel = LogoPanel(logo_suggestions=self._logo_suggestions)
        self._logo_panel.setObjectName("DesignerPanel")
        self._logo_panel.changed.connect(self._schedule_preview)
        self._tabs.addTab(self._wrap_scroll(self._logo_panel), tr("tab_logo"))

        self._text_panel = TextPanel()
        self._text_panel.setObjectName("DesignerPanel")
        self._text_panel.changed.connect(self._schedule_preview)
        self._tabs.addTab(self._wrap_scroll(self._text_panel), tr("tab_text"))

        # PlacementPanel is NOT shown in the designer (only in templates).
        # We still create it so load_config/apply_to_config preserve placement data.
        self._placement_panel = PlacementPanel(self)

        self._handwritten_panel = HandwrittenPanel()
        self._handwritten_panel.setObjectName("DesignerPanel")
        self._handwritten_panel.changed.connect(self._schedule_preview)
        self._tabs.addTab(self._wrap_scroll(self._handwritten_panel), tr("tab_handwritten"))

        self._tabs.tabBar().setExpanding(False)
        self._tabs.tabBar().setElideMode(Qt.TextElideMode.ElideNone)
        self._tabs.tabBar().hide()
        self._tabs.setMinimumWidth(320)
        self._tabs.setMaximumWidth(420)
        self._tabs.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        splitter.addWidget(self._tabs)

        # Stretch: preview gets flex space, panels fixed ~360px
        splitter.setStretchFactor(0, 1)       # Left: preview — flex
        splitter.setStretchFactor(1, 0)       # Right: panels — fixed
        splitter.setSizes([700, 360])
        splitter.setHandleWidth(12)

        return splitter

    def _build_embedded_shortcuts(self):
        """Keyboard shortcuts for embedded mode (no menu bar)."""
        from PySide6.QtGui import QShortcut, QKeySequence
        target = self._embedded_widget
        # Undo, redo, save and save as are dispatched by the main window, which
        # owns the same key combinations.
        QShortcut(QKeySequence("Ctrl+N"), target, self._new_stamp)

    def widget(self) -> QWidget:
        """Return the widget for embedding in a tab (embedded mode)
        or the central widget (standalone mode)."""
        if self._embedded:
            return self._embedded_widget
        return self.centralWidget()

    def _build_menu(self):
        from PySide6.QtGui import QAction, QKeySequence

        menubar = self.menuBar()

        file_menu = menubar.addMenu(tr("menu_designer_file"))

        act_new = file_menu.addAction(tr("menu_new_stamp"))
        act_new.setShortcut(QKeySequence("Ctrl+N"))
        act_new.triggered.connect(self._new_stamp)

        act_dup = file_menu.addAction(tr("menu_duplicate_stamp"))
        act_dup.triggered.connect(self._duplicate_stamp)

        file_menu.addSeparator()

        act_save = file_menu.addAction(tr("menu_save_stamp"))
        act_save.setShortcut(QKeySequence("Ctrl+S"))
        act_save.triggered.connect(self._save_stamp)

        act_save_as = file_menu.addAction(tr("menu_save_stamp_as"))
        act_save_as.setShortcut(QKeySequence("Ctrl+Shift+S"))
        act_save_as.triggered.connect(self._save_stamp_as)

        file_menu.addSeparator()

        act_import = file_menu.addAction(tr("menu_import_json"))
        act_import.triggered.connect(self._import_json)

        act_export = file_menu.addAction(tr("menu_export_json"))
        act_export.triggered.connect(self._export_json)

        file_menu.addSeparator()

        act_close = file_menu.addAction(tr("menu_close"))
        act_close.setShortcut(QKeySequence("Ctrl+W"))
        act_close.triggered.connect(self.close)

        # ── Edit menu (Undo/Redo) ──
        edit_menu = menubar.addMenu("Edit")
        self._act_undo = edit_menu.addAction("↩ Undo")
        self._act_undo.setShortcut(QKeySequence("Ctrl+Z"))
        self._act_undo.triggered.connect(self._undo_stack.undo)
        self._act_undo.setEnabled(False)

        self._act_redo = edit_menu.addAction("↪ Redo")
        self._act_redo.setShortcut(QKeySequence("Ctrl+Y"))
        self._act_redo.triggered.connect(self._undo_stack.redo)
        self._act_redo.setEnabled(False)

        self._undo_stack.canUndoChanged.connect(self._act_undo.setEnabled)
        self._undo_stack.canRedoChanged.connect(self._act_redo.setEnabled)

    def _wrap_scroll(self, widget: QWidget) -> QScrollArea:
        """Wrap a panel in a scroll area."""
        from PySide6.QtWidgets import QSizePolicy
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # Prevent panel's natural minimum width from propagating to tab widget
        widget.setMinimumWidth(0)
        scroll.setWidget(widget)
        # Prevent individual panels from dictating the QTabWidget width
        scroll.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        return scroll

    # ── Stamp Loading ────────────────────────────────────────────────────

    def _load_all_stamps(self):
        """Read canonical stamp list from the shared StampRepository."""
        self._repo = StampRepository.instance()
        self._stamps = self._repo.all()

    def _refresh_stamp_combo(self):
        current = self._stamp_combo.currentText()
        self._stamp_combo.blockSignals(True)
        self._stamp_combo.clear()
        for name in sorted(self._stamps.keys()):
            self._stamp_combo.addItem(name)
        if current and current in self._stamps:
            self._stamp_combo.setCurrentText(current)
        elif current:
            # A new stamp that is not saved yet: keep its name, or Save would
            # overwrite whichever stamp the list shows instead.
            self._stamp_combo.setEditText(current)
        self._stamp_combo.blockSignals(False)

    def _on_stamps_changed_external(self, _name: str):
        """Called when StampRepository emits stamps_changed (from any screen).
        Re-read the canonical list and refresh the combo without losing
        the current editing state."""
        self._stamps = self._repo.all()
        self._refresh_stamp_combo()

    def eventFilter(self, obj, event):
        """Double-click on stamp combo's lineEdit enables inline name editing."""
        from PySide6.QtCore import QEvent
        le = self._stamp_combo.lineEdit() if hasattr(self, '_stamp_combo') else None
        if obj is le and event.type() == QEvent.Type.MouseButtonDblClick:
            if le and le.isReadOnly():
                le.setReadOnly(False)
                le.selectAll()
                le.setFocus()
                self._mark_dirty()
                return True
        return super().eventFilter(obj, event)

    def _set_shown_name(self, name: str):
        """Show *name* as the edited stamp without selecting a saved one."""
        self._stamp_combo.blockSignals(True)
        self._stamp_combo.setEditText(name)
        self._stamp_combo.blockSignals(False)
        self._name_edit.setText(name)

    def _free_stamp_name(self, base: str) -> str:
        taken = {n.lower() for n in self._repo.all_unfiltered()}
        name, number = base, 2
        while name.lower() in taken:
            name = f"{base} ({number})"
            number += 1
        return name

    def _may_replace(self, name: str) -> bool:
        """Ask before a stamp other than the edited one is overwritten."""
        if name == self._editing_name or name not in self._repo.all():
            return True
        return styled_question(
            self, tr("save_as_title"),
            f"A stamp named “{name}” already exists. Replace it?")

    def _on_stamp_selected(self, name: str):
        # When user finishes editing name, sync to hidden _name_edit
        if hasattr(self, '_stamp_combo') and self._stamp_combo.lineEdit():
            self._name_edit.setText(self._stamp_combo.currentText().strip())
        if not name or name not in self._stamps:
            return
        # Lock combo back to read-only on selection change
        if self._stamp_combo.lineEdit():
            self._stamp_combo.lineEdit().setReadOnly(True)
        self._current_config = self._stamps[name].clone()
        self._editing_name = name
        self._load_config_to_panels()
        self._dirty = False
        self._update_title()

    def _load_config_to_panels(self):
        """Load current config into all panels."""
        if not self._current_config:
            return

        cfg = self._current_config

        # Block dirty tracking while loading — panel signals would set _dirty
        self._loading = True
        try:
            self._name_edit.blockSignals(True)
            self._name_edit.setText(cfg.name)
            self._name_edit.blockSignals(False)

            self._container_panel.load_config(cfg)
            self._logo_panel.load_config(cfg)
            self._text_panel.load_config(cfg)
            self._placement_panel.load_config(cfg)
            self._handwritten_panel.load_config(cfg)
        finally:
            self._loading = False

        # Initialize undo snapshot
        self._last_snapshot = json.dumps(cfg.to_dict(), ensure_ascii=False)
        self._undo_stack.clear()

        # Stop any pending timers triggered by panel signals during load
        self._preview_timer.stop()
        self._snapshot_timer.stop()

        # MODIFICARE: Forțează actualizare preview IMEDIAT (nu așteaptă timer)
        self._do_update_preview()

    def _collect_config_from_panels(self) -> StampConfig:
        """Read all panel values into current config."""
        if not self._current_config:
            self._current_config = StampConfig()

        cfg = self._current_config
        cfg.name = self._name_edit.text().strip() or "Unnamed"

        self._container_panel.apply_to_config(cfg)
        self._logo_panel.apply_to_config(cfg)
        self._text_panel.apply_to_config(cfg)
        self._placement_panel.apply_to_config(cfg)
        self._handwritten_panel.apply_to_config(cfg)

        return cfg

    # ── Logo suggestions refresh ─────────────────────────────────────────

    def set_logo_suggestions(self, suggestions: list):
        """Update logo suggestions (e.g. after profile save)."""
        self._logo_suggestions = suggestions or []
        if hasattr(self, '_logo_panel') and self._logo_panel:
            self._logo_panel.update_suggestions(self._logo_suggestions)

    # ── Preview Update ───────────────────────────────────────────────────

    def _schedule_preview(self):
        """Schedule a debounced preview update."""
        self._mark_dirty()
        self._preview_timer.start()
        # Also schedule undo snapshot
        self._snapshot_timer.start()

    def _do_update_preview(self):
        """Actually render the preview."""
        cfg = self._collect_config_from_panels()
        # Load profile data for variable resolution in preview
        try:
            from ...core.profiles import load_profile, build_profile_variables
            profile = load_profile()
            if profile and profile.display_name:
                self._preview.set_extra_vars(build_profile_variables(profile))
            else:
                self._preview.set_extra_vars({})
        except Exception:
            self._preview.set_extra_vars({})
        self._preview.update_preview(cfg)

    def _take_snapshot(self) -> str:
        """Return a JSON string snapshot of the current config."""
        cfg = self._collect_config_from_panels()
        return json.dumps(cfg.to_dict(), ensure_ascii=False)

    def _commit_undo_snapshot(self):
        """Commit an undo snapshot if state has changed."""
        new_snap = self._take_snapshot()
        if new_snap != self._last_snapshot and self._last_snapshot:
            cmd = StampUndoCommand(self, "Edit stamp", self._last_snapshot, new_snap)
            # Guard: QUndoStack.push() calls redo() immediately — skip the
            # panel reload for that initial redo because the panels already
            # contain the new state (the user just edited them).
            self._skip_undo_restore = True
            self._undo_stack.push(cmd)
            self._skip_undo_restore = False
        self._last_snapshot = new_snap

    def _restore_from_json(self, json_str: str):
        """Restore config from JSON snapshot (used by undo/redo).

        IMPORTANT: Must NOT call _load_config_to_panels() because that
        method clears the undo stack — clearing the stack while a command
        is executing causes a segfault (C++ object deleted mid-call).
        Instead, directly load panels and update preview without touching
        the undo stack.
        """
        if getattr(self, '_skip_undo_restore', False):
            return
        try:
            data = json.loads(json_str)
            self._current_config = StampConfig.from_dict(data)
            cfg = self._current_config

            # Block timers and dirty tracking during restore
            self._snapshot_timer.stop()
            self._preview_timer.stop()
            self._loading = True
            try:
                self._name_edit.blockSignals(True)
                self._name_edit.setText(cfg.name)
                self._name_edit.blockSignals(False)

                self._container_panel.load_config(cfg)
                self._logo_panel.load_config(cfg)
                self._text_panel.load_config(cfg)
                self._placement_panel.load_config(cfg)
                self._handwritten_panel.load_config(cfg)
            finally:
                self._loading = False

            # Update snapshot (but do NOT clear the undo stack!)
            self._last_snapshot = json_str

            # Refresh preview immediately
            self._do_update_preview()
        except Exception as e:
            log.warning(f"Undo restore failed: {e}")

    def _show_status(self, msg: str, timeout: int = 0):
        """Show status message (statusBar in standalone, inline notification in embedded)."""
        if self._embedded:
            self._show_notification(msg, timeout or 4000)
        else:
            self._status.showMessage(msg, timeout)

    # ── Inline notification bar (replaces pop-up dialogs) ────────────────

    def _find_main_window(self):
        """Walk the parent chain to find the visible QMainWindow (MainWindow)."""
        w = self.parent()
        while w is not None:
            if w.isVisible() and hasattr(w, 'statusBar'):
                return w
            w = w.parent()
        return None

    def _show_notification(self, msg: str, timeout: int = 4000,
                           kind: str = "success"):
        """Show an inline notification at the bottom of the designer.

        In embedded mode, also shows in the MainWindow statusBar for
        consistent UX with template/profile notifications.
        *kind* is one of 'success', 'info', 'warning'.
        """
        # Always push to MainWindow statusBar if available (consistent style)
        mw = self._find_main_window()
        if mw is not None:
            mw.statusBar().showMessage(msg, timeout)

        if not hasattr(self, '_notif_label'):
            if mw is None:
                log.info(f"[Designer] {msg}")
            return
        from src.core.config import AppSettings
        is_dark = AppSettings.load().theme == "dark"
        _c = get_colors(is_dark)
        colours = {
            "success": (_c['success-50'], _c['success-500'], _c['success-700']),
            "info":    (_c['info-50'],    _c['info-500'],    _c['primary-100']),
            "warning": (_c['warning-50'], _c['warning-500'], _c['warning-700']),
        }
        bg, accent, fg = colours.get(kind, colours["info"])
        self._notif_label.setText(msg)
        self._notif_label.setStyleSheet(
            f"QLabel {{ background-color: {bg}; color: {fg}; "
            f"border-left: 4px solid {accent}; border-radius: 4px; "
            f"font-size: 13px; padding: 7px 14px; }}"
        )
        self._notif_label.setVisible(True)
        self._notif_timer.start(timeout)

    def _hide_notification(self):
        """Hide the inline notification bar."""
        if hasattr(self, '_notif_label'):
            self._notif_label.setVisible(False)

    def _mark_dirty(self):
        if getattr(self, '_loading', False):
            return
        self._dirty = True
        self._update_title()

    def _update_title(self):
        name = self._name_edit.text() or tr("unnamed_stamp")
        mod = " \u25cf" if self._dirty else ""
        if not self._embedded:
            self.setWindowTitle(tr("designer_window_title_named", name=name, mod=mod))

    def _force_refresh_preview(self):
        """Force immediate preview refresh without debounce timer."""
        cfg = self._collect_config_from_panels()
        self._preview.update_preview(cfg)

    def _show_debug_info(self):
        """Show detailed debug information."""
        cfg = self._collect_config_from_panels()
        stamps_dir = get_stamps_dir()
        
        # Listează fișierele salvate
        saved_files = list(stamps_dir.glob("*.json"))
        files_list = "\n".join(f"  • {f.name}" for f in saved_files[:10])
        if len(saved_files) > 10:
            files_list += f"\n  ... and {len(saved_files) - 10} more"
        
        info = f"""╔═══════════════════════════════════════╗
║         DEBUG INFORMATION             ║
╚═══════════════════════════════════════╝

▸ Current config:
  • Nume: {cfg.name}
  • Scale: {cfg.scale}

▸ Logo:
  • Enabled: {cfg.logo.enabled}
  • Source: {cfg.logo.source}
  • Position: {cfg.logo.position}
  • Size: {cfg.logo.size}pt

▸ Text:
  • Lines: {len(cfg.text_lines)}
  • First line: {cfg.text_lines[0].content if cfg.text_lines else 'N/A'}

▸ Placement:
  • Mode: {cfg.placement.mode}
  • Page: {cfg.placement.page}

▸ Handwritten:
  • Enabled: {cfg.handwritten.enabled}
  • Image: {cfg.handwritten.image_path}

▸ Storage:
  • Stamps dir: {stamps_dir}
  • Dir exists: {stamps_dir.exists()}
  • Writable: {os.access(stamps_dir, os.W_OK)}
  • Loaded stamps: {len(self._stamps)}
  • Saved files: {len(saved_files)}

▸ Saved files:
{files_list}

▸ State:
  • Dirty: {self._dirty}
  • Has PDF preview: {self._preview.has_pdf}
"""
        
        styled_info(self, tr("debug_info_title"), info)

    # ── Save / Export ────────────────────────────────────────────────────

    def _save_stamp(self):
        """Save current stamp via the shared StampRepository."""
        # Sync name from combo (may have been edited inline)
        combo_text = self._stamp_combo.currentText().strip()
        if combo_text:
            self._name_edit.setText(combo_text)
        # Lock combo back to read-only
        if self._stamp_combo.lineEdit():
            self._stamp_combo.lineEdit().setReadOnly(True)
        cfg = self._collect_config_from_panels()
        if not cfg.name or cfg.name == "Unnamed":
            self._show_notification(f"⚠️ {tr('save_need_name')}", 4000, "warning")
            return
        if not self._may_replace(cfg.name):
            return

        try:
            # Repository persists to disk, updates cache, and emits
            # stamps_changed — all other screens will refresh automatically.
            self._repo.save(cfg)

            self._editing_name = cfg.name
            self._dirty = False
            self._update_title()
            self._refresh_stamp_combo()
            self._stamp_combo.setCurrentText(cfg.name)

            self._show_notification(
                f"✅ {tr('stamp_saved_short', name=cfg.name)}",
                4000, "success",
            )

        except Exception as e:
            self._show_notification(
                f"⚠️ {tr('save_error_title')}: {e}", 6000, "warning",
            )
            log.error(f"Failed to save stamp '{cfg.name}': {e}", exc_info=True)

    def _save_stamp_as(self):
        """Save with a new name."""
        from PySide6.QtWidgets import QDialogButtonBox
        from src.core.config import AppSettings as _AS2
        _dk = _AS2.load().theme == "dark"
        _c = get_colors(_dk)
        _dbg = _c['surface-primary']
        _dfg = _c['text-primary']
        _dfld_bg = _c['surface-primary']
        _dfld_bdr = _c['border-subtle']
        dlg = QDialog(self)
        dlg.setWindowTitle(tr("save_as_title"))
        dlg.setMinimumWidth(320)
        dlg.setStyleSheet(
            f"QDialog {{ background-color: {_dbg}; }}"
            f"QLabel {{ color: {_dfg}; font-size: 13px; }}"
            f"QLineEdit {{ background-color: {_dfld_bg}; color: {_dfg}; "
            f"border: 1px solid {_dfld_bdr}; border-radius: {RADIUS['sm']}px; padding: 6px 12px; font-size: 13px; }}"
        )
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel(tr("save_as_prompt")))
        _name_input = QLineEdit(self._name_edit.text() + tr("stamp_copy_suffix"))
        _name_input.selectAll()
        lay.addWidget(_name_input)
        _btn_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        _btn_box.setStyleSheet(
            f"QPushButton {{ background-color: {_c['primary-500']}; color: {_c['text-on-primary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; padding: 6px 18px; "
            f"font-weight: 500; font-size: 13px; min-width: 70px; }}"
            f"QPushButton:hover {{ background-color: {_c['primary-600']}; }}"
            f"QPushButton:pressed {{ background-color: {_c['primary-700']}; }}"
        )
        _btn_box.accepted.connect(dlg.accept)
        _btn_box.rejected.connect(dlg.reject)
        lay.addWidget(_btn_box)
        _center_on_parent(dlg)
        if dlg.exec() == QDialog.DialogCode.Accepted and _name_input.text().strip():
            self._set_shown_name(_name_input.text().strip())
            self._save_stamp()

    def _new_stamp(self):
        """Create a new empty stamp."""
        self._current_config = StampConfig(
            name=self._free_stamp_name(tr("menu_new_stamp")))
        self._editing_name = ""
        self._load_config_to_panels()
        self._set_shown_name(self._current_config.name)
        self._dirty = True
        self._update_title()

    def _delete_stamp(self):
        """Delete the current stamp via the shared StampRepository.

        Builtin stamps are soft-deleted (hidden), user stamps are hard-deleted.
        """
        name = self._name_edit.text().strip()
        if not name:
            return

        if not styled_question(self, tr("delete_confirm_title"), tr("delete_confirm_msg", name=name)):
            return

        is_builtin = self._repo.is_builtin(name)

        # Repository handles soft vs hard delete internally
        ok = self._repo.delete(name)

        self._refresh_stamp_combo()

        if self._stamp_combo.count() > 0:
            self._stamp_combo.setCurrentIndex(0)
            self._on_stamp_selected(self._stamp_combo.currentText())
        else:
            self._current_config = StampConfig(name=tr("menu_new_stamp"))
            self._load_config_to_panels()

        self._dirty = False
        self._update_title()

        if is_builtin:
            msg = tr("stamp_hidden_info", name=name)
        else:
            msg = tr("stamp_deleted_msg", name=name)
            if ok:
                stamps_dir = get_stamps_dir()
                safe_name = "".join(c if c.isalnum() or c in " -_" else "_" for c in name)
                msg += "\n" + tr("stamp_deleted_file", path=str(stamps_dir / f"{safe_name}.json"))
        self._show_notification(f"🗑️ {msg}", 4000, "info")

    def _duplicate_stamp(self):
        """Duplicate current stamp with a new name."""
        if self._current_config:
            cfg = self._collect_config_from_panels()
            self._current_config = cfg.clone()
            self._current_config.name = self._free_stamp_name(
                cfg.name + tr("stamp_copy_suffix"))
            self._editing_name = ""
            self._load_config_to_panels()
            self._set_shown_name(self._current_config.name)
            self._dirty = True

    def _import_json(self):
        path, _ = QFileDialog.getOpenFileName(
            self, tr("import_stamp_title"), "",
            "JSON Files (*.json);;All Files (*)",
        )
        if path:
            try:
                cfg = StampConfig.from_file(path)
                self._editing_name = ""
                if not self._may_replace(cfg.name):
                    cfg.name = self._free_stamp_name(cfg.name)
                self._current_config = cfg
                # Persist via repository so all screens see it
                self._repo.save(cfg)
                self._refresh_stamp_combo()
                self._stamp_combo.setCurrentText(cfg.name)
                self._editing_name = cfg.name
                self._load_config_to_panels()
                self._dirty = False
                self._show_status(tr("imported_msg", name=cfg.name), 3000)
            except Exception as e:
                self._show_notification(
                    f"⚠️ {tr('import_error_title')}: {e}", 5000, "warning",
                )

    def _export_json(self):
        cfg = self._collect_config_from_panels()
        safe_name = "".join(c if c.isalnum() or c in " -_" else "_" for c in cfg.name)
        path, _ = QFileDialog.getSaveFileName(
            self, tr("export_stamp_title"),
            f"{safe_name}.json",
            "JSON Files (*.json);;All Files (*)",
        )
        if path:
            try:
                cfg.save(path)
                self._show_notification(
                    f"✅ {tr('exported_msg', path=path)}", 4000, "success",
                )
            except Exception as e:
                self._show_notification(
                    f"⚠️ {tr('export_error_title')}: {e}", 5000, "warning",
                )

    # ── Close ────────────────────────────────────────────────────────────

    def apply_embedded_theme(self, dark: bool):
        """Update theme for embedded mode (called by main window on theme change)."""
        self._is_dark = dark
        c = get_colors(dark)
        r = RADIUS['sm']
        ghost_bg = c['surface-secondary'] if dark else c['ghost-button-bg']
        ghost_hover = c['surface-tertiary'] if dark else c['ghost-button-hover']
        ghost_text = c['text-primary'] if dark else c['ghost-button-text']
        ghost_border = c['border-default'] if dark else c['ghost-button-border']

        # Background is now handled by global QSS in theme.py
        # (QWidget#DesignerPanel and DesignerTabs rules)

        # Unified button styles — same tier as the rest of the app toolbar.
        _primary = (
            f"QPushButton {{ background-color: {c['primary-500']}; color: {c['text-on-primary']}; "
            f"border: none; border-radius: {r}px; padding: 0px 12px; "
            f"font-weight: 500; font-size: 12px; min-height: 34px; }}"
            f"QPushButton:hover {{ background-color: {c['primary-600']}; }}"
            f"QPushButton:pressed {{ background-color: {c['primary-700']}; }}"
            f"QPushButton:disabled {{ background-color: {c['surface-tertiary']}; color: {c['text-tertiary']}; }}"
        )
        _danger = (
            f"QPushButton {{ background-color: {c['error-500']}; color: {c['text-on-primary']}; "
            f"border: none; border-radius: {r}px; padding: 0px 12px; "
            f"font-weight: 500; font-size: 12px; min-height: 34px; }}"
            f"QPushButton:hover {{ background-color: {c['error-600']}; }}"
            f"QPushButton:pressed {{ background-color: {c['error-700']}; }}"
        )
        _ghost = (
            f"QPushButton {{ background-color: {ghost_bg}; color: {ghost_text}; "
            f"border: 1px solid {ghost_border}; border-radius: {r}px; padding: 0px 12px; "
            f"font-weight: 500; font-size: 12px; min-height: 34px; }}"
            f"QPushButton:hover {{ background-color: {ghost_hover}; border-color: {c['primary-500']}; }}"
            f"QPushButton:pressed {{ background-color: {c['border-subtle']}; }}"
            f"QPushButton:disabled {{ color: {c['text-tertiary']}; }}"
        )
        _tag = (
            f"QPushButton {{ background: {c['primary-50']}; color: {c['primary-500']}; "
            f"border: 1px solid {c['primary-100']}; "
            f"border-radius: 4px; padding: 2px 6px; font-size: 11px; font-weight: 500; }}"
            f"QPushButton:hover {{ background: {c['primary-100']}; border-color: {c['primary-500']}; }}"
            f"QPushButton:pressed {{ background: {c['surface-hover']}; }}"
        )

        # Re-style all buttons based on objectName or stylesheet content
        # Collect known hex values from BOTH palettes for detection
        from ..design_tokens import COLORS_LIGHT, COLORS_DARK
        _err_vals = {COLORS_LIGHT['error-500'], COLORS_DARK['error-500'],
                     COLORS_LIGHT.get('error-600',''), COLORS_DARK.get('error-600','')}
        _pri_vals = {COLORS_LIGHT['primary-500'], COLORS_DARK['primary-500'],
                     COLORS_LIGHT.get('primary-600',''), COLORS_DARK.get('primary-600','')}
        _ghost_vals = {'transparent', COLORS_LIGHT['surface-hover'], COLORS_DARK['surface-hover'],
                       COLORS_LIGHT['surface-tertiary'], COLORS_DARK['surface-tertiary']}

        for btn in self.findChildren(QPushButton):
            ss = btn.styleSheet()
            if not ss:
                continue
            name = btn.objectName()
            if type(btn).__name__ == "ColorButton":
                continue
            role = btn.property("signpdf_button_role")
            text = btn.text().strip().lower()
            ss_lower = ss.lower()
            ss_upper = ss.upper()
            if role == "primary":
                btn.setStyleSheet(_primary)
            elif role == "danger":
                btn.setStyleSheet(_danger)
            elif role == "ghost":
                btn.setStyleSheet(_ghost)
            elif name == "TagButton":
                btn.setStyleSheet(_tag)
            elif any(word in text for word in ("delete", "remove")):
                btn.setStyleSheet(_danger)
            elif any(word in text for word in ("undo", "redo", "new")):
                btn.setStyleSheet(_primary)
            elif "refresh" in text:
                btn.setStyleSheet(_ghost)
            elif "background-color" in ss_lower and "border: none" in ss_lower:
                btn.setStyleSheet(_primary)
            elif "background-color" in ss_lower and "border: 1px solid" in ss_lower:
                btn.setStyleSheet(_ghost)
            elif any(v.upper() in ss_upper for v in _err_vals if v):
                btn.setStyleSheet(_danger)
            elif any(v.upper() in ss_upper for v in _ghost_vals if v):
                btn.setStyleSheet(_ghost)
            elif any(v.upper() in ss_upper for v in _pri_vals if v):
                btn.setStyleSheet(_primary)

        # Tab widget styling is now handled by global QSS in theme.py
        # (QTabWidget#DesignerTabs rules). No inline stylesheet needed.

        # Section headers and form labels: NO inline styles.
        # All styling via global QSS in theme.py (PanelSectionHeader,
        # PanelSectionHeaderFirst, DesignerFormLabel rules).
        # Clear any leftover inline stylesheets so global QSS takes effect.
        for lbl in self.findChildren(QLabel):
            name = lbl.objectName()
            if name in ("PanelSectionHeader", "PanelSectionHeaderFirst",
                        "DesignerFormLabel", "PanelHint"):
                lbl.setStyleSheet("")

        # Form inputs, sliders, and panel backgrounds are all handled
        # by global QSS in theme.py (QTabWidget#DesignerTabs rules).
        from PySide6.QtWidgets import QCheckBox

        # Unified checkbox styling across all designer panels
        _chk_qss = checkbox_qss(dark=dark)
        for chk in self.findChildren(QCheckBox):
            chk.setStyleSheet(_chk_qss)

        # Update ColorButtons
        from .widgets import ColorButton
        for cb in self.findChildren(ColorButton):
            cb.set_dark_mode(dark)

        # Update preview canvas
        if hasattr(self, '_preview'):
            self._preview.set_dark_mode(dark)

    def _apply_title_bar_theme(self):
        """Set title bar color to match the current theme."""
        from src.core.config import AppSettings
        from PySide6.QtGui import QPalette, QColor
        is_dark = AppSettings.load().theme == "dark"
        _c = get_colors(is_dark)
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(_c['surface-primary']))
        palette.setColor(QPalette.ColorRole.WindowText, QColor(_c['text-primary']))
        self.setPalette(palette)

        import platform
        if platform.system() == "Darwin":
            try:
                from AppKit import NSApp, NSAppearance  # type: ignore
                appearance_name = "NSAppearanceNameDarkAqua" if is_dark else "NSAppearanceNameAqua"
                appearance = NSAppearance.appearanceNamed_(appearance_name)
                for window in NSApp.windows():
                    window.setAppearance_(appearance)
            except Exception:
                pass  # PyObjC not available

    def closeEvent(self, event):
        event.accept()
