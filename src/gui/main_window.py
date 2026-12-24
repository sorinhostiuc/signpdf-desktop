"""
SignPDF — Main Window (Phase 1)
Functional signing interface: file list, stamp selector, token status, sign button, progress log.
"""
from __future__ import annotations

import os
import sys
import time
import logging
from pathlib import Path
from typing import List, Optional, Dict

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QSplitter,
    QGroupBox, QLabel, QPushButton, QComboBox, QLineEdit,
    QTextEdit, QFileDialog, QListWidget, QListWidgetItem,
    QProgressBar, QStatusBar, QMenuBar, QMenu, QDialog,
    QFormLayout, QDialogButtonBox, QInputDialog, QGridLayout,
    QAbstractItemView, QCheckBox, QSpinBox, QDoubleSpinBox, QApplication,
    QScrollArea, QSystemTrayIcon, QFrame, QTableWidget, QTableWidgetItem,
    QTabWidget, QSlider, QGraphicsDropShadowEffect, QStackedWidget, QSizePolicy,
    QColorDialog, QFontComboBox,
)
from PySide6.QtCore import Qt, Signal, QThread, QMimeData, QUrl, QDir, QMutex, QWaitCondition, QFileSystemWatcher
from PySide6.QtGui import QAction, QFont, QDragEnterEvent, QDropEvent, QIcon, QKeySequence, QPixmap, QImage, QColor, QUndoStack

from ..version import __version__
from ..core.config import (
    AppSettings, get_assets_dir, get_stamps_dir,
)
from ..core.repositories import StampRepository, TemplateRepository
from ..core.stamp.model import (
    StampConfig, DocumentConfig, DocumentStampEntry, SigningConfig,
)
from ..core.signer import SigningEngine, BatchSigner, SigningResult, NameNotFoundAction
from ..core.pkcs11_manager import PKCS11Manager
from ..core.cert_generator import (
    CertificateInfo, GeneratedCertificate,
    generate_self_signed_p12, list_generated_certificates,
    read_p12_info, delete_certificate, get_cert_dir,
)
from ..core.cert_status import (
    CertificateStatus,
    inspect_cloud_certificate,
    inspect_p12_certificate,
    inspect_signer_certificate,
)
from ..core.trusted_lists import validate_certificate_against_eutl
from ..core.pkcs11_errors import classify_pkcs11_error, scrub_pin
from ..core.profiles import load_profile, save_profile, build_profile_variables
from ..core.i18n import tr, set_language, get_language, get_available_languages
from ..core.pdf_features import inspect_pdf_features
from ..core.sig_verifier import verify_pdf_signatures
from ..core.converter import (
    find_supported_files,
    is_conversion_temp_path,
    is_convertible,
    is_pdf,
    convert_to_pdf,
    find_libreoffice,
    CONVERTIBLE_EXTENSIONS,
)
from ..core.template import SigningTemplate
from ..core.text_variants import (
    format_text_variants,
    parse_text_variants,
    preview_text_variant,
)
from .designer.stamp_designer import StampDesigner
from .pdf_preview_widget import PDFPreviewWidget
from .icons import main_icon, file_type_icon
from .app_icon import (
    ICON_COLOR_CHOICES,
    app_icon_path,
    apply_application_icon,
    normalize_app_icon_color,
)
from .components.sidebar import Sidebar, SidebarItem
from .components.header_bar import HeaderBar
from .components.card import Card
from .components.status_chip import StatusChip
from .components.segmented_control import SegmentedControl
from .design_tokens import (
    BTN_H_PCA, BTN_FONT_PCA, BTN_H_SECONDARY, BTN_FONT_SECONDARY,
    BTN_H_TOGGLE, BTN_H_MINI,
    get_base_colors, get_colors, get_font_family, get_typography,
    RADIUS, SPACING, TYPOGRAPHY, LAYOUT, apply_elevation, checkbox_qss,
)

log = logging.getLogger(__name__)


# ── Styled dialog helpers (imported from shared module) ──
from .styled_dialogs import (
    styled_question as _styled_question,
    styled_info as _styled_info,
    styled_warning as _styled_warning,
)


# ── Extracted classes (Phase 0 decomposition) ────────────────────────────────
# These classes were extracted to separate modules for maintainability.
# They are re-imported here for backward compatibility.
from .theme import build_qss, _triangle_icon_path
from ..core.p12_loader import check_p12_password
from ..core.watch_folders import (
    NewFileTracker, config_for_path, normalise_folder, scan_folder,
)
from .workers import SigningWorker, resolve_signing_output_target
from .permissions_ui import prompt_for_access
from ..core.fs_access import check_file_writable, check_write_access
from .file_list import PDFFileList
from .sign_tab_widget import SignTabWidget
from .dialogs import (
    NameNotFoundDialog,
    PinDialog,
    P12PasswordDialog, _save_p12_passphrase, _load_p12_passphrase, _delete_p12_passphrase,
    SettingsDialog,
    CertificateGeneratorDialog,
    CertificateManagerDialog,
    SignatureVerifyDialog,
    TemplateEditorDialog,
    WatchFolderConfigDialog,
    PKCS11CertificateSelectDialog,
    PKCS11SetupDialog,
)


class ElidedLabel(QLabel):
    """Single-line label that keeps long text inside its available width."""

    def __init__(self, text: str = "", parent=None, mode: Qt.TextElideMode = Qt.TextElideMode.ElideMiddle):
        super().__init__("", parent)
        self._full_text = ""
        self._elide_mode = mode
        self.setWordWrap(False)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setText(text)

    def setText(self, text: str):  # type: ignore[override]
        self._full_text = text or ""
        super().setText(self._elided_text())

    def fullText(self) -> str:
        return self._full_text

    def resizeEvent(self, event):
        super().setText(self._elided_text())
        super().resizeEvent(event)

    def _elided_text(self) -> str:
        if not self._full_text:
            return ""
        width = max(0, self.width() - 2)
        if width <= 0:
            return self._full_text
        return self.fontMetrics().elidedText(self._full_text, self._elide_mode, width)


# ── Main Window ──────────────────────────────────────────────────────────────

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SignPDF")
        self.setMinimumSize(1200, 600)
        self.resize(1600, 800)
        self.setAcceptDrops(True)

        # State
        self.settings = AppSettings.load()
        self.stamps: Dict[str, StampConfig] = {}
        self.pkcs11 = PKCS11Manager()
        self.worker: Optional[SigningWorker] = None
        self._designer: Optional[StampDesigner] = None
        self._p12_passphrase_cache: str = ""  # cached per session, cleared on p12 change

        # Cloud signing state
        self._cloud_adapter = None   # CloudSigningAdapter instance
        self._cloud_cert = None      # CloudCertificate instance
        self._cloud_pin: str = ""    # PIN/SAD for cloud signing

        # Watch folder state
        self._watcher: Optional[QFileSystemWatcher] = None
        self._watch_folders: List[str] = []  # folder paths (for QFileSystemWatcher)
        self._watch_folder_configs: Dict[str, 'WatchFolderConfig'] = {}  # path → config
        self._watch_tracker = NewFileTracker()
        self._auto_sign_waiting_for: Dict[tuple, tuple] = {}  # paused groups
        self._auto_sign_queue: List[tuple] = []  # [(filepath, config, template id), ...]
        self._auto_sign_active: bool = False
        self._signing_in_progress: bool = False
        self._interactive_scale: Optional[float] = None  # user preview resize
        self._manual_placements_by_pdf: Dict[str, List[dict]] = {}
        self._dynamic_xfa_warning_seen: set[str] = set()
        # Existing signature field chosen for the current XFA signing batch
        # (e.g. "ordonator_de_credite" on ForexeBug forms); "" = invisible.
        self._xfa_field_choice: str = ""

        # NNF / Confirm remembered decisions (reset before each signing batch)
        self._nnf_remembered_action = None
        self._nnf_remembered_x = None
        self._nnf_remembered_y = None
        self._confirm_remembered_action = None
        self._confirm_remembered_x = None
        self._confirm_remembered_y = None

        # F7: Undo/Redo stack for Sign tab
        self._sign_undo_stack = QUndoStack(self)
        self._sign_undo_stack.setUndoLimit(30)

        # F6: Signing history DB
        self._history_db = None
        self._init_history_db()

        # Force English — no other language supported
        self.settings.language = "en"
        set_language("en")

        self._force_quit = False  # True when user clicks Quit from tray

        self._load_stamps()
        self._build_ui()

        # ── Global sync: subscribe to repository change signals ──
        self._stamp_repo.stamps_changed.connect(self._on_stamps_repo_changed)
        self._template_repo.templates_changed.connect(self._on_templates_repo_changed)

        self._build_menu()
        self._build_tray()
        self._update_token_status()
        self._apply_theme()
        self._apply_preview_page_format()
        self._restore_watch_folders()
        self._refresh_history_list()

    # ── System Tray ──────────────────────────────────────────────────────

    def _build_tray(self):
        """Create system tray icon with context menu."""
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self._tray = None
            return

        from src.core.config import get_assets_dir
        from PySide6.QtGui import QPixmap

        # Use monochrome icon for tray — macOS handles dark/light via template
        tray_icon_path = os.path.join(get_assets_dir(), "icons", "tray_icon.png")
        if os.path.isfile(tray_icon_path):
            pixmap = QPixmap(tray_icon_path)
            # Mark as template image so macOS adapts color for dark/light mode
            import platform
            if platform.system() == "Darwin":
                pixmap.setDevicePixelRatio(2.0)  # @2x for Retina
            icon = QIcon(pixmap)
            icon.setIsMask(True)  # Qt equivalent of NSImage.isTemplate
        else:
            icon = self.windowIcon()

        self._tray = QSystemTrayIcon(icon, self)
        self._tray.setToolTip("SignPDF")

        # Tray menu
        tray_menu = QMenu(self)

        act_show = tray_menu.addAction(tr("tray_show"))
        act_show.triggered.connect(self._tray_show_window)

        tray_menu.addSeparator()

        act_settings = tray_menu.addAction(tr("tray_settings"))
        act_settings.triggered.connect(self._open_settings)

        act_designer = tray_menu.addAction(tr("tray_designer"))
        act_designer.triggered.connect(self._open_designer)

        tray_menu.addSeparator()

        act_quit = tray_menu.addAction(tr("tray_quit"))
        act_quit.triggered.connect(self._tray_quit)

        self._tray.setContextMenu(tray_menu)
        self._tray.activated.connect(self._on_tray_activated)
        self._tray.show()

    def _on_tray_activated(self, reason):
        """Handle tray icon activation (double-click to show)."""
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self._tray_show_window()

    def _tray_show_window(self):
        """Show and raise the main window."""
        self.showNormal()
        self.activateWindow()
        self.raise_()

    def _tray_quit(self):
        """Fully quit the application from system tray."""
        self._force_quit = True
        self.close()

    # ── UI Construction ──────────────────────────────────────────────────

    _NAV_KEYS = ["sign", "designer", "templates", "settings", "profile", "log", "history", "help"]
    _SIGN_MODE_SEGMENT_MODES = ("auto", "pkcs11", "p12", "visual_only")
    _SIGN_TOP_CARD_HEIGHT = 224

    def _build_ui(self):
        central = QWidget()
        central.setObjectName("AppRoot")
        self.setCentralWidget(central)
        main_layout = QHBoxLayout(central)  # horizontal: sidebar | content
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # ── Sidebar navigation ──
        self._sidebar = Sidebar(dark=(self.settings.theme == "dark"))
        # Action buttons at top
        self._sb_info_card = self._build_sidebar_info_card()
        self._sidebar.add_custom_widget(self._sb_info_card)
        self._sb_sign_btn = self._sidebar.add_action_button("Sign PDF", "SidebarSignBtn")
        self._sb_sign_btn.clicked.connect(self._start_signing)
        self._sb_sign_btn.setToolTip("Sign PDF (Ctrl+Shift+S)")
        # Placed-stamps chip (Task 7) — hidden until the user plants at least
        # one stamp; then shows "N semnături plasate" / "N signatures placed".
        self._sb_placements_chip = StatusChip(
            "", variant="info", dark=(self.settings.theme == "dark"),
        )
        self._sb_placements_chip.setVisible(False)
        self._sidebar.add_custom_widget(self._sb_placements_chip)
        self._sb_verify_btn = self._sidebar.add_action_button("Verify Signatures", "SidebarVerifyBtn", secondary=True)
        self._sb_verify_btn.clicked.connect(self._open_verify_signatures)
        self._sb_verify_btn.setToolTip("Verify Signatures (Ctrl+Shift+V)")
        self._sidebar.add_separator()
        self._sidebar.add_group_label("Main")
        self._sidebar.add_item(SidebarItem("Sign", key="sign"))
        self._sidebar.add_item(SidebarItem("Designer", key="designer"))
        self._sidebar.add_item(SidebarItem("Templates", key="templates"))
        self._sidebar.add_group_label("System")
        self._sidebar.add_item(SidebarItem("Settings", key="settings"))
        self._sidebar.add_item(SidebarItem("Profile", key="profile"))
        self._sidebar.add_item(SidebarItem("Log", key="log"))
        self._sidebar.add_item(SidebarItem("History", key="history"))
        self._sidebar.add_item(SidebarItem("Help", key="help"))
        self._sidebar.add_stretch()
        # Recent files section at the bottom of sidebar
        self._recent_files_widget = self._build_recent_files_widget()
        self._sidebar.add_custom_widget(self._recent_files_widget)
        self._refresh_recent_files()
        self._sidebar.set_current("sign")
        self._sidebar.item_clicked.connect(self._on_nav_changed)
        main_layout.addWidget(self._sidebar)

        # ── Header bar (hidden — tab context is obvious from sidebar) ──
        self._header = HeaderBar(parent=self, dark=(self.settings.theme == "dark"))
        self._header.setVisible(False)

        # ── Design tokens for button harmony (from shared design_tokens.py) ──
        self._btn_h_secondary = BTN_H_SECONDARY      # 34
        self._btn_h_toggle = BTN_H_TOGGLE             # 38
        self._btn_h_pca = BTN_H_PCA                   # 52
        self._btn_h_mini = BTN_H_MINI                 # 28
        self._btn_font_secondary = BTN_FONT_SECONDARY # 13
        self._btn_font_pca = BTN_FONT_PCA             # 15

        # Build initial button styles from tokens (rebuilt on theme change)
        self._rebuild_btn_styles()

        # ── Create PDF preview widget early — sign tab and other code
        #    references it during construction ──
        _dark = self.settings.theme == "dark"
        self.pdf_preview = PDFPreviewWidget(self)
        self.pdf_preview.stamp_position_changed.connect(self._on_stamp_position_changed)
        self.pdf_preview.stamp_scale_changed.connect(self._on_stamp_scale_changed)
        self.pdf_preview.page_selection_changed.connect(self._on_page_selection_changed)
        self.pdf_preview.skip_file_requested.connect(self._on_skip_file_from_preview)
        self.pdf_preview.placed_stamps_changed.connect(self._on_placed_stamps_count_changed)

        # Preview Card — wraps preview widget for col 4
        self.lbl_preview = Card(
            title="",
            dark=_dark,
            padding=SPACING["space-3"],
            elevation=1,
        )
        self._preview_header = QWidget()
        self._preview_header.setObjectName("PreviewHeader")
        preview_header_lay = QHBoxLayout(self._preview_header)
        preview_header_lay.setContentsMargins(0, 0, 0, SPACING["space-2"])
        preview_header_lay.setSpacing(SPACING["space-2"])
        self._preview_file_label = ElidedLabel("Preview")
        self._preview_file_label.setStyleSheet(self._section_title_qss(13))
        self._preview_file_label.setMinimumWidth(0)
        preview_header_lay.addWidget(self._preview_file_label, 1)
        self._preview_mode_badge = QLabel("Click to place")
        self._preview_mode_badge.setStyleSheet(self._badge_qss("primary"))
        self._preview_mode_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._preview_mode_badge.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        preview_header_lay.addWidget(self._preview_mode_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        self.lbl_preview.content_layout.addWidget(self._preview_header)
        self.lbl_preview.content_layout.addWidget(self.pdf_preview, 1)

        # ────────────────────────────────────────────────────────────────────
        # 4-COLUMN LAYOUT:  [Col1: Nav] [Col2: Files] [Col3: Config] [Col4: Preview]
        # When on Sign tab: cols 2+3+4 visible, nav_stack hidden.
        # When on other tabs: cols 2+3+4 hidden, nav_stack visible.
        # ────────────────────────────────────────────────────────────────────

        _border_color = get_colors(_dark)['border-subtle']

        # ── Build nav_stack (holds all tabs including Sign placeholder) ──
        self._nav_stack = QStackedWidget()
        self._nav_stack.setMinimumHeight(500)
        self._nav_stack.addWidget(self._build_sign_tab())                # 0  (placeholder)
        self._nav_stack.addWidget(self._build_designer_tab())            # 1
        self._nav_stack.addWidget(self._build_template_manager_tab())    # 2
        self._nav_stack.addWidget(self._build_settings_tab())            # 3
        self._nav_stack.addWidget(self._build_profile_tab())             # 4
        self._nav_stack.addWidget(self._build_log_tab())                 # 5
        self._nav_stack.addWidget(self._build_history_tab())             # 6
        self._nav_stack.addWidget(self._build_help_tab())                # 7

        # Container for nav_stack — spans cols 2-4 area on non-Sign tabs
        self._nav_stack_container = QWidget()
        _nsc_layout = QVBoxLayout(self._nav_stack_container)
        _nsc_layout.setContentsMargins(0, 0, 0, 0)
        _nsc_layout.setSpacing(0)
        _nsc_layout.addWidget(self._nav_stack, 1)
        self._nav_stack_container.setVisible(False)  # hidden initially (Sign tab active)

        # ── Col 2: File Management ──
        self._col2_files = QWidget()
        self._col2_files.setMinimumWidth(300)
        self._col2_files.setObjectName("col2Files")
        self._col2_files.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._col2_files.setStyleSheet(self._soft_panel_qss("col2Files"))
        col2_layout = QVBoxLayout(self._col2_files)
        col2_layout.setContentsMargins(0, 0, 0, 0)
        col2_layout.setSpacing(SPACING["space-2"])

        # Progress bar (hidden by default, shown during signing)
        progress_row = QHBoxLayout()
        progress_row.setContentsMargins(0, 0, 0, 0)
        progress_row.setSpacing(SPACING["space-3"])
        progress_row.addWidget(self._signing_progress, 1)
        progress_row.addWidget(self._signing_eta)
        col2_layout.addLayout(progress_row)

        # File list card (stretches to fill)
        col2_layout.addWidget(self._file_list_card, 1)

        # ── Col 3: Configuration (NNF bar fixed at top + scrollable content) ──
        self._col3_container = QWidget()
        self._col3_container.setObjectName("col3Container")
        self._col3_container.setMinimumWidth(360)
        _col3_container_layout = QVBoxLayout(self._col3_container)
        _col3_container_layout.setContentsMargins(0, 0, 0, 0)
        _col3_container_layout.setSpacing(SPACING["space-2"])

        self._col3_container.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._col3_container.setStyleSheet(self._soft_panel_qss("col3Container"))

        self._col3_scroll = QScrollArea()
        self._col3_scroll.setWidgetResizable(True)
        self._col3_scroll.setMinimumWidth(340)
        self._col3_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._col3_scroll.setStyleSheet(
            f"QScrollArea {{ background: transparent; border: none; }}"
            f"QScrollBar:vertical {{ background: transparent; width: 6px; }}"
            f"QScrollBar::handle:vertical {{ background: {_border_color}; border-radius: 3px; }}"
            f"QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}")
        col3_inner = QWidget()
        col3_inner.setMinimumWidth(340)
        col3_inner.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        col3_layout = QVBoxLayout(col3_inner)
        col3_layout.setContentsMargins(0, 0, 0, 0)
        col3_layout.setSpacing(SPACING["space-2"])

        # Card 1: Workflow strip (signing mode + certificate actions)
        col3_layout.addWidget(self._workflow_strip)

        # Card 2: Signing options (stamp, placement, page, directory)
        col3_layout.addWidget(self._signing_options_card, 1)
        self._col3_scroll.setWidget(col3_inner)
        _col3_container_layout.addWidget(self._col3_scroll, 1)

        # NNF bar BELOW scroll
        _col3_container_layout.addWidget(self._nnf_bar_ref)

        # ── Col 4: Preview ──
        self._col4_preview = QWidget()
        self._col4_preview.setMinimumWidth(520)
        col4_layout = QVBoxLayout(self._col4_preview)
        col4_layout.setContentsMargins(0, 0, 0, 0)
        col4_layout.setSpacing(SPACING["space-2"])

        # Preview card (stretches to fill)
        col4_layout.addWidget(self.lbl_preview, 1)

        # Preview toolbar (page nav, zoom, occurrence) — below preview
        self._sign_toolbar = self.pdf_preview.toolbar_widget
        col4_layout.addWidget(self._sign_toolbar)

        # ── Add cols 2+3+4 and nav_stack_container to main_layout ──
        # They occupy the same area; visibility toggles between them.
        # Use a stacked approach: a container widget for cols 2-4 + nav_stack_container
        self._content_area = QWidget()
        self._content_area.setObjectName("ContentArea")
        self._content_area.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._content_area.setStyleSheet(
            f"QWidget#ContentArea {{ background: {get_colors(_dark)['surface-secondary']}; }}"
        )
        _content_layout = QHBoxLayout(self._content_area)
        _content_layout.setContentsMargins(0, 0, 0, 0)
        _content_layout.setSpacing(0)

        # Sign-tab columns (visible when Sign tab active)
        self._sign_columns = QWidget()
        self._sign_columns.setObjectName("SignColumns")
        _sign_cols_layout = QHBoxLayout(self._sign_columns)
        _sign_cols_layout.setContentsMargins(
            SPACING["space-3"], SPACING["space-2"],
            SPACING["space-3"], SPACING["space-3"],
        )
        _sign_cols_layout.setSpacing(SPACING["space-3"])
        _sign_cols_layout.addWidget(self._col2_files, 26)
        _sign_cols_layout.addWidget(self._col3_container, 24)
        _sign_cols_layout.addWidget(self._col4_preview, 50)

        # Stack sign-columns and nav_stack_container in a QStackedWidget-like setup
        # Using visibility toggling for simplicity (both are in the same HBox)
        _content_layout.addWidget(self._sign_columns, 1)
        _content_layout.addWidget(self._nav_stack_container, 1)

        main_layout.addWidget(self._content_area, 1)

        # Backward compatibility stubs
        self.main_tabs = self._nav_stack
        self._main_splitter = None  # removed — backward compat stub
        self._left_col = self._col2_files  # approx backward compat
        self._preview_column = self._col4_preview  # approx backward compat

        # ── Tab switching: toggle 4-col vs nav_stack ──
        def _on_tab_changed(tab_idx):
            is_sign = (tab_idx == 0)
            self._sign_columns.setVisible(is_sign)
            self._nav_stack_container.setVisible(not is_sign)
        self._nav_stack.currentChanged.connect(_on_tab_changed)
        # Initial state: Sign tab active
        self._sign_columns.setVisible(True)
        self._nav_stack_container.setVisible(False)

        # Sync sidebar selection when stack index changes programmatically
        self._nav_stack.currentChanged.connect(self._sync_sidebar_to_stack)

        # Status bar
        self.statusBar().showMessage(tr("ready"))

        # Initialize signing mode panel visibility (after all widgets exist)
        self._on_signing_mode_changed()

        # Refresh stamp combo before applying any saved template workflow.
        self._refresh_stamp_combo()

        # Initialize approach mode visibility from the last saved workflow.
        self._restore_sign_approach()



    def _style_active_template_combo(self):
        """Apply subtle primary tint to the template combo when a template is active."""
        _tc = get_colors(self.settings.theme == "dark")
        _arrow = _triangle_icon_path("down", _tc["text-secondary"])
        self.template_combo.setStyleSheet(
            f"QComboBox {{ font-size: 13px; font-weight: 500; "
            f"color: {_tc['primary-500']}; "
            f"border: 1px solid {_tc['primary-500']}; "
            f"border-radius: {RADIUS['sm']}px; padding: 0 32px 0 12px; "
            f"background: {_tc['surface-primary']}; }}"
            f"QComboBox:focus {{ border-color: {_tc['border-focus']}; }}"
            f"QComboBox::drop-down {{ width: 20px; border-left: 1px solid {_tc['border-subtle']}; "
            f"background: transparent; }}"
            f"QComboBox::down-arrow {{ image: url({_arrow}); width: 8px; height: 8px; }}"
            f"QComboBox QAbstractItemView {{ font-weight: 400; color: {_tc['text-primary']}; }}"
        )

    def _rebuild_btn_styles(self):
        """Build reusable button styles from design tokens."""
        c = get_colors(self.settings.theme == "dark")
        r = RADIUS['sm']
        self._blue_btn_style = (
            f"QPushButton {{ background-color: {c['primary-500']}; color: {c['text-on-primary']}; "
            f"border: none; border-radius: {r}px; padding: 0 14px; "
            f"font-weight: 500; font-size: 12px; min-height: {BTN_H_SECONDARY}px; }}"
            f"QPushButton:hover {{ background-color: {c['primary-600']}; }}"
            f"QPushButton:pressed {{ background-color: {c['primary-700']}; }}"
        )
        self._red_btn_style = (
            f"QPushButton {{ background-color: {c['error-500']}; color: {c['text-on-primary']}; "
            f"border: none; border-radius: {r}px; padding: 0 14px; "
            f"font-weight: 500; font-size: 12px; min-height: {BTN_H_SECONDARY}px; }}"
            f"QPushButton:hover {{ background-color: {c['error-600']}; }}"
            f"QPushButton:pressed {{ background-color: {c['error-700']}; }}"
        )
        self._green_btn_style = (
            f"QPushButton {{ background-color: {c['success-500']}; color: {c['text-on-primary']}; "
            f"border: none; border-radius: {r}px; padding: 0 14px; "
            f"font-weight: 500; font-size: 12px; min-height: {BTN_H_SECONDARY}px; }}"
            f"QPushButton:hover {{ background-color: {c['success-600']}; }}"
            f"QPushButton:pressed {{ background-color: {c['success-700']}; }}"
        )

    def _mark_button_role(self, button: QPushButton, role: str) -> None:
        button.setProperty("signpdf_button_role", role)
        self._apply_button_role_style(button)

    def _apply_button_role_style(self, button: QPushButton) -> None:
        role = button.property("signpdf_button_role")
        if role == "primary":
            button.setStyleSheet(self._blue_btn_style)
        elif role == "danger":
            button.setStyleSheet(self._red_btn_style)
        elif role == "success":
            button.setStyleSheet(self._green_btn_style)
        elif role == "ghost":
            button.setStyleSheet(self._ghost_button_qss())

    def _refresh_button_role_styles(self) -> None:
        for button in self.findChildren(QPushButton):
            if button.property("signpdf_button_role"):
                self._apply_button_role_style(button)

    def _soft_panel_qss(self, object_name: str) -> str:
        """QSS for the SignPDF soft-panel redesign."""
        c = get_colors(self.settings.theme == "dark")
        return (
            f"QWidget#{object_name} {{ "
            f"background: transparent; border: none; }}"
        )

    def _section_title_qss(self, size: int = 13) -> str:
        c = get_colors(self.settings.theme == "dark")
        return (
            f"font-size: {size}px; font-weight: 700; color: {c['text-primary']}; "
            f"background: transparent; border: none; padding: 0;"
        )

    def _kicker_qss(self) -> str:
        c = get_colors(self.settings.theme == "dark")
        return (
            f"font-size: 10px; font-weight: 700; letter-spacing: 0.8px; "
            f"color: {c['text-tertiary']}; background: transparent; "
            f"border: none; padding: 0;"
        )

    def _badge_qss(self, variant: str = "neutral") -> str:
        c = get_colors(self.settings.theme == "dark")
        if variant == "primary":
            bg, fg, bd = c["primary-50"], c["primary-600"], c["primary-500"]
        elif variant == "success":
            bg, fg, bd = c["success-50"], c["success-600"], c["success-500"]
        elif variant == "warning":
            bg, fg, bd = c["warning-50"], c["warning-600"], c["warning-500"]
        else:
            bg, fg, bd = c["surface-tertiary"], c["text-secondary"], c["border-subtle"]
        return (
            f"QLabel {{ background: {bg}; color: {fg}; "
            f"border: 1px solid {bd}; border-radius: {RADIUS['sm']}px; "
            f"padding: 0 12px; font-size: 12px; font-weight: 700; "
            f"min-height: {BTN_H_SECONDARY - 2}px; max-height: {BTN_H_SECONDARY - 2}px; }}"
        )

    def _hint_panel_qss(self, variant: str = "info") -> str:
        c = get_colors(self.settings.theme == "dark")
        if variant == "warning":
            bg, fg, bd = c["warning-50"], c["warning-600"], c["warning-500"]
        else:
            bg, fg, bd = c["primary-50"], c["primary-600"], c["primary-500"]
        return (
            f"QLabel {{ background: {bg}; color: {fg}; "
            f"border: 1px solid {bd}; border-radius: {RADIUS['md']}px; "
            f"padding: 8px 10px; font-size: 12px; line-height: 1.35; }}"
        )

    def _ghost_button_qss(self) -> str:
        c = get_colors(self.settings.theme == "dark")
        return (
            f"QPushButton {{ background: {c['ghost-button-bg']}; color: {c['ghost-button-text']}; "
            f"border: 1px solid {c['ghost-button-border']}; border-radius: {RADIUS['sm']}px; "
            f"padding: 0 12px; font-size: 12px; font-weight: 500; "
            f"min-height: {BTN_H_SECONDARY}px; }}"
            f"QPushButton:hover {{ background: {c['ghost-button-hover']}; color: {c['ghost-button-text']}; }}"
            f"QPushButton:disabled {{ background: {c['surface-tertiary']}; color: {c['text-tertiary']}; "
            f"border-color: {c['border-subtle']}; }}"
        )

    def _danger_outline_button_qss(self) -> str:
        c = get_colors(self.settings.theme == "dark")
        return (
            f"QPushButton {{ background: transparent; color: {c['error-500']}; "
            f"border: 1px solid {c['error-500']}; border-radius: {RADIUS['sm']}px; "
            f"padding: 0 8px; font-size: 12px; font-weight: 500; "
            f"min-height: {BTN_H_SECONDARY}px; }}"
            f"QPushButton:hover {{ background: {c['error-50']}; }}"
            f"QPushButton:disabled {{ color: {c['text-tertiary']}; border-color: {c['border-subtle']}; }}"
        )

    def _secondary_tab_background_qss(self, object_name: str) -> str:
        c = get_colors(self.settings.theme == "dark")
        return f"QWidget#{object_name} {{ background: {c['surface-secondary']}; }}"

    def _style_tab_header(self, header: QFrame, meta: dict):
        c = get_colors(self.settings.theme == "dark")
        header.setStyleSheet(
            f"QFrame#SecondaryTabHeader {{ "
            f"background: {c['surface-primary']}; "
            f"border: 1px solid {c['border-subtle']}; "
            f"border-radius: {RADIUS['sm']}px; }}"
        )
        meta["kicker"].setStyleSheet(self._kicker_qss())
        meta["title"].setStyleSheet(self._section_title_qss(20))
        meta["subtitle"].setStyleSheet(
            f"QLabel {{ color: {c['text-secondary']}; font-size: 12.5px; "
            f"font-weight: 500; background: transparent; border: none; }}"
        )
        if meta.get("badge"):
            meta["badge"].setStyleSheet(self._badge_qss(meta.get("badge_variant", "neutral")))

    def _build_tab_header(
        self,
        kicker: str,
        title: str,
        subtitle: str,
        badge: str = "",
        badge_variant: str = "neutral",
        actions: Optional[List[QWidget]] = None,
    ) -> QFrame:
        header = QFrame()
        header.setObjectName("SecondaryTabHeader")
        header.setFrameShape(QFrame.Shape.NoFrame)
        lay = QHBoxLayout(header)
        lay.setContentsMargins(
            SPACING["space-5"], SPACING["space-4"],
            SPACING["space-5"], SPACING["space-4"],
        )
        lay.setSpacing(SPACING["space-3"])

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(3)
        kicker_lbl = QLabel(kicker)
        title_lbl = QLabel(title)
        subtitle_lbl = QLabel(subtitle)
        subtitle_lbl.setWordWrap(True)
        title_col.addWidget(kicker_lbl)
        title_col.addWidget(title_lbl)
        title_col.addWidget(subtitle_lbl)
        lay.addLayout(title_col, 1)

        badge_lbl = None
        if badge:
            badge_lbl = QLabel(badge)
            badge_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge_lbl.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            lay.addWidget(badge_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        for action in actions or []:
            lay.addWidget(action, 0, Qt.AlignmentFlag.AlignVCenter)

        meta = {
            "header": header,
            "kicker": kicker_lbl,
            "title": title_lbl,
            "subtitle": subtitle_lbl,
            "badge": badge_lbl,
            "badge_variant": badge_variant,
        }
        if not hasattr(self, "_secondary_tab_headers"):
            self._secondary_tab_headers = []
        self._secondary_tab_headers.append(meta)
        self._style_tab_header(header, meta)
        return header

    def _profile_input_qss(self) -> str:
        c = get_colors(self.settings.theme == "dark")
        return (
            f"QLineEdit, QTextEdit {{ background: {c['surface-primary']}; "
            f"color: {c['text-primary']}; border: 1px solid {c['border-default']}; "
            f"border-radius: {RADIUS['sm']}px; font-size: 13px; "
            f"selection-background-color: {c['primary-500']}; "
            f"selection-color: {c['text-on-primary']}; }}"
            f"QLineEdit {{ min-height: 34px; padding: 0 12px; }}"
            f"QTextEdit {{ padding: 7px 10px; min-height: 60px; }}"
            f"QLineEdit:focus, QTextEdit:focus {{ border-color: {c['primary-500']}; }}"
            f"QLineEdit:disabled, QTextEdit:disabled {{ background: {c['surface-tertiary']}; "
            f"color: {c['text-tertiary']}; }}"
        )

    def _profile_form_label_qss(self) -> str:
        c = get_colors(self.settings.theme == "dark")
        return (
            f"font-size: 13px; font-weight: 500; color: {c['text-secondary']}; "
            f"background: transparent; border: none;"
        )

    def _profile_section_title_qss(self) -> str:
        c = get_colors(self.settings.theme == "dark")
        return (
            f"font-size: 13px; font-weight: 700; color: {c['text-primary']}; "
            f"background: transparent; border: none; "
            f"padding: {SPACING['space-3']}px 0 {SPACING['space-2']}px 0;"
        )

    def _profile_tag_qss(self) -> str:
        c = get_colors(self.settings.theme == "dark")
        return (
            f"QLabel {{ background: {c['surface-secondary']}; "
            f"border: 1px solid {c['border-subtle']}; border-radius: {RADIUS['sm']}px; "
            f"padding: 0 12px; font-size: 13px; color: {c['text-primary']}; "
            f"min-height: {BTN_H_SECONDARY}px; max-height: {BTN_H_SECONDARY}px; }}"
        )

    def _profile_tag_remove_qss(self) -> str:
        c = get_colors(self.settings.theme == "dark")
        return (
            f"QPushButton {{ background: {c['surface-tertiary']}; "
            f"border: none; border-radius: {RADIUS['md']}px; min-width: 16px; max-width: 16px; "
            f"min-height: 16px; max-height: 16px; font-size: 10px; "
            f"color: {c['text-tertiary']}; padding: 0; }}"
            f"QPushButton:hover {{ background: {c['error-50']}; color: {c['error-500']}; }}"
        )

    def _profile_tag_add_qss(self) -> str:
        c = get_colors(self.settings.theme == "dark")
        return (
            f"QPushButton {{ background: {c['ghost-button-bg']}; "
            f"border: 1px solid {c['ghost-button-border']}; border-radius: {RADIUS['sm']}px; "
            f"padding: 0 12px; font-size: 13px; font-weight: 500; color: {c['ghost-button-text']}; "
            f"min-height: {BTN_H_SECONDARY}px; max-height: {BTN_H_SECONDARY}px; }}"
            f"QPushButton:hover {{ border-color: {c['primary-500']}; color: {c['primary-600']}; "
            f"background: {c['ghost-button-hover']}; }}"
        )

    def _profile_thumb_qss(self) -> str:
        c = get_colors(self.settings.theme == "dark")
        return (
            f"border: 1px solid {c['border-subtle']}; "
            f"border-radius: {RADIUS['sm']}px; padding: 2px; "
            f"background: {c['surface-secondary']};"
        )

    def _style_settings_signing_controls(self):
        """Keep all Digital signing fields typographically and spatially uniform."""
        c = get_colors(self.settings.theme == "dark")
        font_family = get_font_family()
        font_size = get_typography()["body-small"]["size"]
        radius = RADIUS["sm"]
        arrow = _triangle_icon_path("down", c["text-secondary"])

        line_edit_qss = (
            f"QLineEdit {{ background: {c['surface-primary']}; color: {c['text-primary']}; "
            f"border: 1px solid {c['border-default']}; border-radius: {radius}px; "
            f"padding: 0; min-height: 36px; font-family: {font_family}; "
            f"font-size: {font_size}px; }}"
            f"QLineEdit:focus {{ border-color: {c['primary-500']}; }}"
        )
        text_edit_qss = (
            f"QTextEdit {{ background: {c['surface-primary']}; color: {c['text-primary']}; "
            f"border: 1px solid {c['border-default']}; border-radius: {radius}px; "
            f"padding: 0; font-family: {font_family}; font-size: {font_size}px; }}"
            f"QTextEdit:focus {{ border-color: {c['primary-500']}; }}"
        )
        combo_qss = (
            f"QComboBox {{ background: {c['surface-primary']}; color: {c['text-primary']}; "
            f"border: 1px solid {c['border-default']}; border-radius: {radius}px; "
            f"padding: 0; min-height: 36px; font-family: {font_family}; "
            f"font-size: {font_size}px; }}"
            f"QComboBox::drop-down {{ subcontrol-origin: border; "
            f"subcontrol-position: top right; width: 20px; "
            f"border-left: 1px solid {c['border-subtle']}; background: transparent; }}"
            f"QComboBox::down-arrow {{ image: url({arrow}); width: 8px; height: 8px; }}"
            f"QComboBox QAbstractItemView {{ font-family: {font_family}; "
            f"font-size: {font_size}px; }}"
        )
        spin_qss = (
            f"QSpinBox {{ background: {c['surface-primary']}; color: {c['text-primary']}; "
            f"border: 1px solid {c['border-default']}; border-radius: {radius}px; "
            f"padding: 0; min-height: 36px; font-family: {font_family}; "
            f"font-size: {font_size}px; }}"
        )

        line_edit_attrs = (
            "_st_pkcs11_lib_edit",
            "_st_pkcs11_cert_label_edit",
            "_st_pkcs11_key_label_edit",
            "_st_pkcs11_cert_id_edit",
            "_st_pkcs11_key_id_edit",
            "_st_pkcs11_token_label_edit",
            "_st_tsa_edit",
        )
        for attr in line_edit_attrs:
            widget = getattr(self, attr, None)
            if widget is not None:
                widget.setTextMargins(0, 0, 0, 0)
                widget.setStyleSheet(line_edit_qss)
                if not widget.hasFocus():
                    widget.setCursorPosition(0)

        for attr in ("_st_tsa_urls_edit", "_st_trust_store_edit"):
            widget = getattr(self, attr, None)
            if widget is not None:
                widget.document().setDocumentMargin(0)
                widget.setViewportMargins(0, 0, 0, 0)
                widget.setStyleSheet(text_edit_qss)

        for attr in (
            "_st_auto_signing_preference_combo",
            "_st_pades_profile_combo",
        ):
            widget = getattr(self, attr, None)
            if widget is not None:
                widget.setStyleSheet(combo_qss)

        if hasattr(self, "_st_slot_spin"):
            self._st_slot_spin.setStyleSheet(spin_qss)

    def _style_profile_tab_widgets(self):
        if not hasattr(self, "_sp_card"):
            return
        c = get_colors(self.settings.theme == "dark")
        input_qss = self._profile_input_qss()
        for attr in ("_sp_last_name_edit", "_sp_first_name_edit", "_sp_variants_edit"):
            widget = getattr(self, attr, None)
            if widget is not None:
                widget.setStyleSheet(input_qss)
        for name_edit, value_edit in getattr(self, "_sp_custom_field_rows", []):
            name_edit.setStyleSheet(input_qss)
            value_edit.setStyleSheet(input_qss)
        for lbl in getattr(self, "_sp_form_labels", []):
            lbl.setStyleSheet(self._profile_form_label_qss())
        for lbl in getattr(self, "_sp_section_labels", []):
            lbl.setStyleSheet(self._profile_section_title_qss())
        if hasattr(self, "_sp_custom_fields_hint"):
            self._sp_custom_fields_hint.setStyleSheet(
                f"font-size: 12px; color: {c['text-tertiary']}; "
                f"background: transparent; border: none; padding-bottom: 4px;"
            )
        if hasattr(self, "_sp_add_custom_field_btn"):
            self._sp_add_custom_field_btn.setStyleSheet(self._profile_tag_add_qss())
        if hasattr(self, "_sp_remove_custom_field_btn"):
            self._sp_remove_custom_field_btn.setStyleSheet(self._ghost_button_qss())
        if hasattr(self, "_sp_tag_rebuilders"):
            for rebuilder in self._sp_tag_rebuilders:
                rebuilder()

    def _build_sidebar_info_card(self) -> QFrame:
        """Build the compact sidebar status card above the main Sign action."""
        card = QFrame()
        card.setObjectName("SidebarInfoCard")
        card.setProperty("hide_when_collapsed", True)
        card.setFrameShape(QFrame.Shape.NoFrame)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        card.setMinimumHeight(162)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(
            SPACING["space-3"], SPACING["space-3"],
            SPACING["space-3"], SPACING["space-3"],
        )
        lay.setSpacing(SPACING["space-2"])

        state_row = QHBoxLayout()
        state_row.setContentsMargins(0, 0, 0, 0)
        state_row.setSpacing(SPACING["space-2"])
        self._sb_info_dot = QLabel()
        self._sb_info_dot.setFixedSize(8, 8)
        state_row.addWidget(self._sb_info_dot)
        self._sb_info_kicker = QLabel("SETUP")
        state_row.addWidget(self._sb_info_kicker, 1)
        lay.addLayout(state_row)

        self._sb_info_title = QLabel("No files queued")
        self._sb_info_title.setWordWrap(True)
        lay.addWidget(self._sb_info_title)

        self._sb_info_detail = QLabel("Add PDFs or DOCX files to start.")
        self._sb_info_detail.setWordWrap(False)
        lay.addWidget(self._sb_info_detail)

        sep = QFrame()
        sep.setObjectName("SidebarInfoSep")
        sep.setFrameShape(QFrame.Shape.HLine)
        lay.addWidget(sep)
        self._sb_info_sep = sep

        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 0, 0)
        footer.setSpacing(SPACING["space-2"])
        self._sb_info_meta = QLabel("0 queued")
        footer.addWidget(self._sb_info_meta, 1)
        self._sb_info_state = QLabel("waiting")
        footer.addWidget(self._sb_info_state)
        lay.addLayout(footer)

        self._style_sidebar_info_card("primary")
        return card

    def _style_sidebar_info_card(self, variant: str = "neutral"):
        """Refresh inline QSS for the sidebar status card."""
        if not hasattr(self, "_sb_info_card"):
            return
        c = get_colors(self.settings.theme == "dark")
        is_dark = self.settings.theme == "dark"
        # Certificate-source colors are intentionally fixed semantic colors.
        # They must not follow Settings > Appearance overrides, otherwise the
        # source indicator can lose its meaning after UI customization.
        source_colors_light = {
            "token": ("#7C3AED", "#6D28D9", "#F3E8FF"),
            "p12": ("#EA580C", "#C2410C", "#FFF7ED"),
            "cloud": ("#7C3AED", "#6D28D9", "#F3E8FF"),
            "visual": ("#DC2626", "#B91C1C", "#FEF2F2"),
        }
        source_colors_dark = {
            "token": ("#A78BFA", "#DDD6FE", "#2E1065"),
            "p12": ("#FB923C", "#FED7AA", "#431407"),
            "cloud": ("#A78BFA", "#DDD6FE", "#2E1065"),
            "visual": ("#F87171", "#FECACA", "#450A0A"),
        }
        source_colors = source_colors_dark if is_dark else source_colors_light
        colors = {
            "success": (c["success-500"], c["success-600"], c["success-50"]),
            "warning": (c["warning-500"], c["warning-600"], c["warning-50"]),
            "primary": (c["primary-500"], c["primary-600"], c["primary-50"]),
            **source_colors,
            "neutral": (c["border-default"], c["text-tertiary"], c["surface-tertiary"]),
        }
        dot, accent, soft = colors.get(variant, colors["neutral"])
        ready_variants = {"success", "token", "p12", "cloud", "visual"}
        card_bg = soft if variant in ready_variants else c["surface-primary"]
        border_color = dot if variant in ready_variants else c["border-subtle"]
        border_width = 2 if variant in ready_variants else 1
        self._sb_info_card.setStyleSheet(
            f"QFrame#SidebarInfoCard {{ "
            f"background: {card_bg}; "
            f"border: {border_width}px solid {border_color}; "
            f"border-radius: {RADIUS['sm']}px; }}"
        )
        self._sb_info_dot.setStyleSheet(
            f"QLabel {{ background: {dot}; border-radius: 4px; }}"
        )
        self._sb_info_kicker.setStyleSheet(
            f"QLabel {{ color: {accent}; font-size: 10px; font-weight: 700; "
            f"letter-spacing: 0.8px; background: transparent; border: none; }}"
        )
        self._sb_info_title.setStyleSheet(
            f"QLabel {{ color: {c['text-primary']}; font-size: 13px; "
            f"font-weight: 700; background: transparent; border: none; }}"
        )
        self._sb_info_detail.setStyleSheet(
            f"QLabel {{ color: {c['text-secondary']}; font-size: 11.5px; "
            f"line-height: 1.35; background: transparent; border: none; }}"
        )
        self._sb_info_sep.setStyleSheet(
            f"QFrame#SidebarInfoSep {{ color: {c['border-subtle']}; "
            f"background: {c['border-subtle']}; border: none; max-height: 1px; }}"
        )
        self._sb_info_meta.setStyleSheet(
            f"QLabel {{ color: {c['text-tertiary']}; font-size: 10.5px; "
            f"font-weight: 600; background: transparent; border: none; }}"
        )
        self._sb_info_state.setStyleSheet(
            f"QLabel {{ color: {accent}; background: {soft}; "
            f"border: 1px solid {dot}; border-radius: {RADIUS['md']}px; "
            f"padding: 2px 7px; font-size: 10.5px; font-weight: 700; }}"
        )

    @staticmethod
    def _sidebar_compact_text(text: str, max_chars: int = 42) -> str:
        text = " ".join((text or "").split())
        if len(text) <= max_chars:
            return text
        return text[:max_chars - 3].rstrip() + "..."

    def _active_certificate_status(
        self,
        mode: Optional[str] = None,
        p12_path: Optional[str] = None,
        p12_passphrase: str = "",
    ) -> CertificateStatus:
        """Return metadata for the signing source that would be used now."""
        if mode is None:
            mode = self._get_current_signing_mode() if hasattr(self, "sign_mode_combo") else self.settings.signing_mode
        if p12_path is None:
            p12_path = self.p12_edit.text().strip() if hasattr(self, "p12_edit") else self.settings.p12_path

        has_p12 = bool(p12_path) and os.path.isfile(p12_path)
        if mode == "auto":
            auto_source = self._auto_select_signing_source(
                has_token=bool(getattr(self.pkcs11, "is_connected", False)),
                has_p12=has_p12,
            )
            if auto_source == "pkcs11":
                return self._inspect_pkcs11_status()
            if auto_source == "p12":
                return self._inspect_p12_status(p12_path, p12_passphrase)
            return CertificateStatus(
                source="visual_only",
                classification="visual_only",
                warning="No certificate active; signing will be visual-only.",
            )
        if mode == "pkcs11":
            if bool(getattr(self.pkcs11, "is_connected", False)):
                return self._inspect_pkcs11_status()
            return CertificateStatus(
                source="pkcs11",
                warning="Token is not connected.",
            )
        if mode == "p12":
            if has_p12:
                return self._inspect_p12_status(p12_path, p12_passphrase)
            return CertificateStatus(
                source="p12",
                warning="No digital certificate selected.",
            )
        if mode == "cloud":
            return inspect_cloud_certificate(getattr(self, "_cloud_cert", None), implemented=False)
        return CertificateStatus(
            source="visual_only",
            classification="visual_only",
            warning="Visual-only signing selected.",
        )

    def _inspect_pkcs11_status(self) -> CertificateStatus:
        signer = getattr(self.pkcs11, "signer", None)
        status = inspect_signer_certificate("pkcs11", signer)
        if status.available:
            return status

        # Some PKCS#11 drivers allow signing but do not expose certificate
        # metadata reliably through pyHanko until the actual signing operation.
        # Do not downgrade an already-open token session to visual fallback only
        # because the UI status probe could not read that metadata.
        if bool(getattr(self.pkcs11, "is_connected", False)) and signer is not None:
            status.available = True
            status.classification = "unknown"
            status.label = (
                getattr(self.settings, "pkcs11_cert_label", "")
                or getattr(self.settings, "pkcs11_token_label", "")
                or "Token certificate"
            )
            status.warning = "Token signer active; certificate metadata unavailable."
            status.error = ""
        return status

    def _inspect_p12_status(self, p12_path: str, p12_passphrase: str = "") -> CertificateStatus:
        password = p12_passphrase or getattr(self, "_p12_passphrase_cache", "") or ""
        if not password:
            try:
                password = _load_p12_passphrase(p12_path) or ""
            except Exception:
                password = ""
        return inspect_p12_certificate(p12_path, password)

    def _certificate_status_variant(self, status: CertificateStatus) -> str:
        if status.classification in ("self_signed", "locked", "cloud_unimplemented", "invalid_time", "wrong_key_usage"):
            return "warning"
        if status.source == "pkcs11" and status.available:
            return "token"
        if status.source == "p12" and status.available:
            return "p12"
        if status.source == "cloud":
            return "warning"
        if status.source == "visual_only":
            return "neutral"
        return "neutral"

    def _certificate_status_qss(self, variant: str) -> str:
        c = get_colors(self.settings.theme == "dark")
        is_dark = self.settings.theme == "dark"
        source_colors_light = {
            "token": ("#2563EB", "#1D4ED8", "#DBEAFE"),
            "p12": ("#EA580C", "#C2410C", "#FFF7ED"),
            "warning": ("#D97706", "#B45309", "#FFFBEB"),
            "neutral": (c["border-default"], c["text-tertiary"], c["surface-tertiary"]),
        }
        source_colors_dark = {
            "token": ("#60A5FA", "#BFDBFE", "#172554"),
            "p12": ("#FB923C", "#FED7AA", "#431407"),
            "warning": ("#FBBF24", "#FDE68A", "#451A03"),
            "neutral": (c["border-default"], c["text-tertiary"], c["surface-tertiary"]),
        }
        dot, accent, soft = (source_colors_dark if is_dark else source_colors_light).get(
            variant, source_colors_dark["neutral"] if is_dark else source_colors_light["neutral"]
        )
        return (
            f"QLabel {{ background: {soft}; color: {c['text-primary']}; "
            f"border: 1px solid {dot}; border-radius: {RADIUS['md']}px; "
            f"padding: 7px 9px; font-size: 11.5px; font-weight: 600; }}"
        )

    def _update_certificate_status_display(self) -> None:
        if not hasattr(self, "_cert_status_line"):
            return
        status = self._active_certificate_status()
        variant = self._certificate_status_variant(status)
        prefix = "Certificate status"
        self._cert_status_line.setText(f"{prefix}: {status.compact_summary()}")
        self._cert_status_line.setToolTip(status.detail_summary())
        self._cert_status_line.setStyleSheet(self._certificate_status_qss(variant))

    def _log_certificate_status(
        self,
        mode: str,
        p12_path: str,
        p12_passphrase: str = "",
    ) -> None:
        status = self._active_certificate_status(mode, p12_path, p12_passphrase)
        self._log(f"  Certificate: {status.compact_summary()}")
        if status.fingerprint_sha256:
            self._log(f"  Certificate SHA-256: {status.fingerprint_sha256}")

    def _sidebar_signing_source_label(self, compact: bool = False) -> str:
        mode = self._get_current_signing_mode() if hasattr(self, "sign_mode_combo") else self.settings.signing_mode
        has_token = bool(getattr(self.pkcs11, "is_connected", False))
        p12_path = self.p12_edit.text().strip() if hasattr(self, "p12_edit") else self.settings.p12_path
        has_p12 = bool(p12_path) and os.path.isfile(p12_path)
        has_cloud = self._cloud_adapter is not None and self._cloud_cert is not None

        if mode == "visual_only":
            return "Visual only"
        if mode == "pkcs11":
            return "Token" if has_token else "Visual fallback"
        if mode == "p12":
            if has_p12:
                return "Digital" if compact else f"Digital: {Path(p12_path).name}"
            return "Visual fallback"
        if mode == "cloud":
            return "Cloud unavailable" if has_cloud else "Visual fallback"
        auto_source = self._auto_select_signing_source(has_token=has_token, has_p12=has_p12)
        if auto_source == "pkcs11":
            return "Token"
        if auto_source == "p12":
            return "Digital" if compact else f"Digital: {Path(p12_path).name}"
        return "Visual fallback"

    def _sidebar_signing_source_variant(self) -> str:
        """Return the sidebar info-card color variant for the active signing source."""
        mode = self._get_current_signing_mode() if hasattr(self, "sign_mode_combo") else self.settings.signing_mode
        has_token = bool(getattr(self.pkcs11, "is_connected", False))
        p12_path = self.p12_edit.text().strip() if hasattr(self, "p12_edit") else self.settings.p12_path
        has_p12 = bool(p12_path) and os.path.isfile(p12_path)
        has_cloud = self._cloud_adapter is not None and self._cloud_cert is not None

        if mode == "pkcs11" and has_token:
            return "token"
        if mode == "p12" and has_p12:
            return "p12"
        if mode == "cloud" and has_cloud:
            return "visual"
        if mode == "auto":
            auto_source = self._auto_select_signing_source(has_token=has_token, has_p12=has_p12)
            if auto_source == "pkcs11":
                return "token"
            if auto_source == "p12":
                return "p12"
        return "visual"

    def _workflow_signing_title(self) -> str:
        source = self._sidebar_signing_source_label(compact=True)
        if source == "Visual only":
            return "Visual stamp only"
        if source in ("Visual fallback", "Cloud unavailable"):
            return "No certificate active"
        return f"Certificate: {source}"

    def _update_sidebar_info_card(self):
        """Synchronize the sidebar status card with the current signing workflow."""
        if not hasattr(self, "_sb_info_card"):
            return
        count = self.file_list.count() if hasattr(self, "file_list") else 0
        queued = "1 queued" if count == 1 else f"{count} queued"
        is_manual = self._is_manual_control() if hasattr(self, "_approach_seg") else True
        placement = "Manual placement" if is_manual else "Template placement"
        placed_count = 0
        if hasattr(self, "pdf_preview") and hasattr(self.pdf_preview, "get_placed_stamps"):
            placed_count = len(self.pdf_preview.get_placed_stamps())
        placed_text = "1 placed" if placed_count == 1 else f"{placed_count} placed"

        title = "No files queued"
        detail = "Add files to start."
        detail_tooltip = detail
        kicker = "SETUP"
        state = "waiting"
        variant = "primary"

        has_stamp = False
        try:
            has_stamp = self._get_current_stamp() is not None
        except Exception:
            has_stamp = False

        tid = self.template_combo.currentData() if hasattr(self, "template_combo") else None
        has_template = bool(tid) and hasattr(self, "_templates") and tid in self._templates

        if getattr(self, "_signing_in_progress", False):
            kicker = "SIGNING"
            title = "Signing in progress"
            detail = f"{queued} in current batch."
            detail_tooltip = detail
            state = "working"
            variant = "primary"
        elif count == 0:
            pass
        elif not is_manual and not has_template:
            kicker = "SETUP"
            title = "Select a template"
            detail = "Template signing needs an active template before batch signing."
            detail_tooltip = detail
            state = "needs setup"
            variant = "warning"
        elif not has_stamp:
            kicker = "SETUP"
            title = "Select a stamp"
            detail = "Choose the visual stamp used for signing."
            detail_tooltip = detail
            state = "needs setup"
            variant = "warning"
        elif is_manual and placed_count == 0:
            kicker = "PLACEMENT"
            title = "Place the stamp"
            detail = "Click preview to place this file."
            detail_tooltip = "Click the preview to set this file's signature position."
            state = "place stamp"
            variant = "warning"
        else:
            kicker = "READY"
            source_short = self._sidebar_signing_source_label(compact=True)
            source_full = self._sidebar_signing_source_label()
            uses_certificate = source_short not in ("Visual only", "Visual fallback", "Cloud unavailable")
            title = "Certificate signing ready" if uses_certificate else "Visual signing ready"
            placement_short = "Manual" if is_manual else "Template"
            detail = self._sidebar_compact_text(f"{placement_short} | {source_short}", 42)
            detail_tooltip = f"{placement} | {source_full}"
            if self._qualified_guard_enabled():
                detail_tooltip += " | Qualified guard ON"
            state = "ready"
            variant = self._sidebar_signing_source_variant() if uses_certificate else "visual"

        self._sb_info_kicker.setText(kicker)
        self._sb_info_title.setText(title)
        self._sb_info_detail.setText(self._sidebar_compact_text(detail, 42))
        self._sb_info_detail.setToolTip(detail_tooltip)
        self._sb_info_meta.setText(f"{queued} | {placed_text}" if is_manual else queued)
        self._sb_info_state.setText(state)
        self._style_sidebar_info_card(variant)

    # ── Sidebar navigation handler ────────────────────────────────────────

    def _on_nav_changed(self, key: str):
        """Handle sidebar item selection — switch stacked page."""
        idx = self._NAV_KEYS.index(key) if key in self._NAV_KEYS else 0
        # Push to navigation history for mouse back/forward
        cur = self._nav_stack.currentIndex()
        if not hasattr(self, '_nav_history'):
            self._nav_history = [cur]
            self._nav_history_pos = 0
        if idx != cur:
            # Trim forward history when navigating to a new page
            self._nav_history = self._nav_history[:self._nav_history_pos + 1]
            self._nav_history.append(idx)
            self._nav_history_pos = len(self._nav_history) - 1
        self._nav_stack.setCurrentIndex(idx)
        self._header.set_page(key.capitalize())

    def _sync_sidebar_to_stack(self, idx: int):
        """Keep sidebar and header in sync when stack index changes programmatically."""
        if 0 <= idx < len(self._NAV_KEYS):
            key = self._NAV_KEYS[idx]
            self._sidebar.set_current(key)
            self._header.set_page(key.capitalize())

    def mousePressEvent(self, event):
        """Handle mouse back/forward buttons for tab navigation."""
        from PySide6.QtCore import Qt as _Qt
        if event.button() == _Qt.MouseButton.BackButton:
            self._nav_go_back()
            event.accept()
            return
        elif event.button() == _Qt.MouseButton.ForwardButton:
            self._nav_go_forward()
            event.accept()
            return
        super().mousePressEvent(event)

    def _nav_go_back(self):
        """Navigate to previous tab in history."""
        if not hasattr(self, '_nav_history') or self._nav_history_pos <= 0:
            return
        self._nav_history_pos -= 1
        idx = self._nav_history[self._nav_history_pos]
        self._nav_stack.setCurrentIndex(idx)
        if 0 <= idx < len(self._NAV_KEYS):
            self._sidebar.set_current(self._NAV_KEYS[idx])

    def _nav_go_forward(self):
        """Navigate to next tab in history."""
        if not hasattr(self, '_nav_history') or self._nav_history_pos >= len(self._nav_history) - 1:
            return
        self._nav_history_pos += 1
        idx = self._nav_history[self._nav_history_pos]
        self._nav_stack.setCurrentIndex(idx)
        if 0 <= idx < len(self._NAV_KEYS):
            self._sidebar.set_current(self._NAV_KEYS[idx])

    def _signing_mode_segment_index(self, mode: str) -> int:
        """Return the visible segmented-control index for a signing mode."""
        try:
            return self._SIGN_MODE_SEGMENT_MODES.index(mode)
        except ValueError:
            return 0

    def _set_signing_mode_combo_data(self, mode: str) -> str:
        """Select signing mode by item data, independent of combo item order."""
        target = mode if mode in {"auto", "pkcs11", "p12", "visual_only"} else "auto"
        found = False
        for i in range(self.sign_mode_combo.count()):
            if self.sign_mode_combo.itemData(i) == target:
                self.sign_mode_combo.setCurrentIndex(i)
                found = True
                break
        if not found:
            target = "auto"
            self.sign_mode_combo.setCurrentIndex(0)
        if hasattr(self, "sign_mode_seg"):
            self.sign_mode_seg.set_current(self._signing_mode_segment_index(target))
        return target

    def _on_seg_mode_changed(self, idx: int):
        """Handle SegmentedControl mode change -- sync to hidden combo."""
        try:
            mode = self._SIGN_MODE_SEGMENT_MODES[idx]
        except IndexError:
            mode = "auto"
        self._set_signing_mode_combo_data(mode)
        self._on_signing_mode_changed()

    # ── TAB 1: SIGN ─────────────────────────────────────────────────────────

    def _build_sign_tab(self):
        """Build the Sign tab placeholder and create all sign-tab widgets.

        In the 4-column layout, sign-tab widgets are placed directly into
        col 2 (files) and col 3 (config), NOT inside the nav_stack.
        This method creates widgets via helper methods and stores them as
        instance attributes.  The returned widget is an empty placeholder
        kept at nav_stack index 0 so tab indexing stays consistent.
        """
        # Create all sub-widgets (stored on self.*)
        self._workflow_strip = self._build_workflow_strip()

        # Signing progress bar with ETA (hidden by default)
        self._signing_progress = QProgressBar()
        self._signing_progress.setVisible(False)
        self._signing_progress.setTextVisible(True)
        self._signing_progress.setFixedHeight(22)
        self._signing_progress.setObjectName("SigningProgress")

        self._signing_eta = QLabel("")
        self._signing_eta.setVisible(False)
        self._signing_eta.setObjectName("SigningETA")

        _c_prog = get_colors(self.settings.theme == "dark")
        self._signing_progress.setStyleSheet(
            f"QProgressBar {{ border: 1px solid {_c_prog['border-subtle']}; "
            f"border-radius: {RADIUS['sm']}px; "
            f"background: {_c_prog['surface-tertiary']}; text-align: center; font-size: 11px; "
            f"color: {_c_prog['text-secondary']}; height: 22px; }}"
            f"QProgressBar::chunk {{ "
            f"background: qlineargradient(x1:0, y1:0, x2:1, y2:0, "
            f"stop:0 {_c_prog['primary-500']}, stop:1 {_c_prog['primary-600']}); "
            f"border-radius: {RADIUS['sm']}px; }}"
        )
        self._signing_eta.setStyleSheet(
            f"font-size: 11px; color: {_c_prog['text-tertiary']}; padding: 0;")

        self._file_list_card = self._build_file_list_card()
        self._signing_options_card = self._build_signing_options_group()

        # NNF bar styling — bar is placed in col 3 by _build_ui
        _c_bottom = get_colors(self.settings.theme == "dark")
        nnf = self.pdf_preview._nnf_bar
        nnf.setObjectName("nnfBar")
        nnf.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        nnf.setStyleSheet(
            f"QWidget#nnfBar {{ border: 1px solid {_c_bottom['border-subtle']}; "
            f"border-radius: {RADIUS['sm']}px; "
            f"background-color: {_c_bottom['surface-secondary']}; }}"
        )
        self._nnf_bar_ref = nnf  # stored for placement in col 3

        # Return an empty placeholder for nav_stack index 0
        tab = SignTabWidget()
        tab_layout = QVBoxLayout(tab)
        tab_layout.setContentsMargins(0, 0, 0, 0)
        # The placeholder is hidden when Sign tab is active (4-col visible instead)
        self._sign_tab_widget = tab
        return tab

    # ── Sign Tab: Workflow Strip ──────────────────────────────────────────

    def _build_workflow_strip(self):
        """Build the workflow strip: rows stacked vertically in a Card.
        Row 1: SegCtrl (full width)
        Row 2: Action buttons (Connect/Select/etc.)
        Row 3: Status chips
        """
        _c = get_colors(self.settings.theme == "dark")
        _sm_btn_h = BTN_H_SECONDARY
        _btn_sm_primary = (
            f"QPushButton {{ background-color: {_c['primary-500']}; color: {_c['text-on-primary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; padding: 0 8px; "
            f"font-size: 13px; font-weight: 500; "
            f"min-height: {_sm_btn_h}px; max-height: {_sm_btn_h}px; }}"
            f"QPushButton:hover {{ background-color: {_c['primary-600']}; }}"
            f"QPushButton:disabled {{ background-color: {_c['surface-tertiary']}; color: {_c['text-tertiary']}; }}"
        )
        _btn_sm_ghost = (
            f"QPushButton {{ background-color: {_c['primary-500']}; color: {_c['text-on-primary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; padding: 0 8px; "
            f"font-size: 13px; font-weight: 500; "
            f"min-height: {_sm_btn_h}px; max-height: {_sm_btn_h}px; }}"
            f"QPushButton:hover {{ background-color: {_c['primary-600']}; }}"
            f"QPushButton:pressed {{ background-color: {_c['primary-700']}; }}"
            f"QPushButton:disabled {{ background-color: {_c['surface-tertiary']}; color: {_c['text-tertiary']}; }}"
        )
        _btn_sm_danger = (
            f"QPushButton {{ background: transparent; color: {_c['error-500']}; "
            f"border: 1px solid {_c['error-500']}; border-radius: {RADIUS['sm']}px; padding: 0 8px; "
            f"font-size: 13px; font-weight: 500; "
            f"min-height: {_sm_btn_h}px; max-height: {_sm_btn_h}px; }}"
            f"QPushButton:hover {{ background-color: {_c['error-50']}; }}"
            f"QPushButton:disabled {{ color: {_c['text-tertiary']}; border-color: {_c['border-subtle']}; }}"
        )

        strip = QWidget()
        strip.setObjectName("signingBar")
        strip.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        strip.setStyleSheet(
            f"QWidget#signingBar {{ "
            f"background-color: {_c['surface-primary']}; "
            f"border: 1px solid {_c['border-subtle']}; "
            f"border-radius: {RADIUS['sm']}px; }}"
        )
        strip.setFixedHeight(self._SIGN_TOP_CARD_HEIGHT)
        apply_elevation(strip, level=1, dark=(self.settings.theme == "dark"))
        outer = QVBoxLayout(strip)
        outer.setContentsMargins(SPACING["space-4"], SPACING["space-4"], SPACING["space-4"], SPACING["space-4"])
        outer.setSpacing(SPACING["space-3"])

        wf_title_row = QHBoxLayout()
        wf_title_row.setContentsMargins(0, 0, 0, 0)
        wf_title_col = QVBoxLayout()
        wf_title_col.setContentsMargins(0, 0, 0, 0)
        wf_title_col.setSpacing(2)
        self._workflow_kicker = QLabel("CERTIFICATE")
        self._workflow_kicker.setStyleSheet(self._kicker_qss())
        wf_title_col.addWidget(self._workflow_kicker)
        self._workflow_title = QLabel("Digital signing")
        self._workflow_title.setStyleSheet(self._section_title_qss(16))
        wf_title_col.addWidget(self._workflow_title)
        wf_title_row.addLayout(wf_title_col, 1)
        self._workflow_status_badge = QLabel("Auto")
        self._workflow_status_badge.setStyleSheet(self._badge_qss("primary"))
        wf_title_row.addWidget(self._workflow_status_badge)
        outer.addLayout(wf_title_row)

        # ── Row 1: SegCtrl (full width) ──
        self.sign_mode_seg = SegmentedControl(
            ["Auto", "Token", "Digital", "Visual"],
            dark=(self.settings.theme == "dark"),
        )
        self.sign_mode_seg.setFixedHeight(36)
        self.sign_mode_seg.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        self.sign_mode_combo = QComboBox(strip)
        self.sign_mode_combo.setVisible(False)
        self.sign_mode_combo.addItem("", "auto")
        self.sign_mode_combo.addItem("", "pkcs11")
        self.sign_mode_combo.addItem("", "p12")
        self.sign_mode_combo.addItem("", "visual_only")
        _init_mode = self.settings.signing_mode or "auto"
        self.sign_mode_seg.set_current(self._signing_mode_segment_index(_init_mode))
        self._set_signing_mode_combo_data(_init_mode)
        self.sign_mode_seg.current_changed.connect(self._on_seg_mode_changed)
        outer.addWidget(self.sign_mode_seg)

        # ── Row 2: Action buttons (Connect/Select etc.) ──
        row1b = QHBoxLayout()
        row1b.setSpacing(SPACING["space-2"])

        # Token sub-panel
        self.token_panel = QWidget(strip)
        self.token_panel.setStyleSheet("QWidget { background: transparent; border: none; }")
        tp_layout = QHBoxLayout(self.token_panel)
        tp_layout.setContentsMargins(0, 0, 0, 0)
        tp_layout.setSpacing(SPACING["space-2"])
        self.btn_connect = QPushButton(tr('btn_connect'))
        self.btn_connect.setFixedHeight(_sm_btn_h)
        self.btn_connect.setMinimumWidth(78)
        self.btn_connect.setStyleSheet(_btn_sm_primary)
        self.btn_connect.setProperty("signpdf_button_role", "primary")
        self.btn_connect.clicked.connect(self._connect_token)
        tp_layout.addWidget(self.btn_connect, 1)
        self.btn_disconnect = QPushButton(tr('btn_disconnect'))
        self.btn_disconnect.setFixedHeight(_sm_btn_h)
        self.btn_disconnect.setStyleSheet(_btn_sm_danger)
        self.btn_disconnect.clicked.connect(self._disconnect_token)
        self.btn_disconnect.setEnabled(False)
        tp_layout.addWidget(self.btn_disconnect, 1)
        self.btn_select_token_cert = QPushButton(tr("pkcs11_cert_select_btn"))
        self.btn_select_token_cert.setFixedHeight(_sm_btn_h)
        self.btn_select_token_cert.setMinimumWidth(112)
        self.btn_select_token_cert.setStyleSheet(_btn_sm_ghost)
        self.btn_select_token_cert.setProperty("signpdf_button_role", "primary")
        self.btn_select_token_cert.clicked.connect(self._select_pkcs11_certificate)
        tp_layout.addWidget(self.btn_select_token_cert, 1)
        row1b.addWidget(self.token_panel, 1)

        # P12 certificate sub-panel
        self.p12_panel = QWidget(strip)
        self.p12_panel.setStyleSheet("QWidget { background: transparent; border: none; }")
        p12_bar_layout = QHBoxLayout(self.p12_panel)
        p12_bar_layout.setContentsMargins(0, 0, 0, 0)
        p12_bar_layout.setSpacing(SPACING["space-2"])
        self.p12_edit = QLineEdit(self.settings.p12_path, self.p12_panel)
        self.p12_edit.setReadOnly(True)
        self.p12_edit.setVisible(False)
        self.btn_select_digital_cert = QPushButton(tr("digital_cert_select_btn"))
        self.btn_select_digital_cert.setFixedHeight(_sm_btn_h)
        self.btn_select_digital_cert.setMinimumWidth(116)
        self.btn_select_digital_cert.setStyleSheet(_btn_sm_ghost)
        self.btn_select_digital_cert.setProperty("signpdf_button_role", "primary")
        self.btn_select_digital_cert.clicked.connect(self._browse_p12)
        p12_bar_layout.addWidget(self.btn_select_digital_cert, 1)
        self.btn_gen_cert = QPushButton(tr('btn_gen_cert'))
        self.btn_gen_cert.setFixedHeight(_sm_btn_h)
        self.btn_gen_cert.setStyleSheet(_btn_sm_ghost)
        self.btn_gen_cert.setProperty("signpdf_button_role", "primary")
        self.btn_gen_cert.clicked.connect(self._generate_certificate)
        p12_bar_layout.addWidget(self.btn_gen_cert, 1)
        self.btn_manage_certs = QPushButton(tr('btn_manage_certs'))
        self.btn_manage_certs.setFixedHeight(_sm_btn_h)
        self.btn_manage_certs.setStyleSheet(_btn_sm_ghost)
        self.btn_manage_certs.setProperty("signpdf_button_role", "primary")
        self.btn_manage_certs.clicked.connect(self._manage_certificates)
        p12_bar_layout.addWidget(self.btn_manage_certs, 1)
        row1b.addWidget(self.p12_panel, 1)

        # Cloud signing sub-panel
        self.cloud_panel = QWidget(strip)
        self.cloud_panel.setStyleSheet("QWidget { background: transparent; border: none; }")
        cloud_bar_layout = QHBoxLayout(self.cloud_panel)
        cloud_bar_layout.setContentsMargins(0, 0, 0, 0)
        cloud_bar_layout.setSpacing(4)
        self.btn_cloud_login = QPushButton(tr("cloud_sign_login"))
        self.btn_cloud_login.setFixedHeight(_sm_btn_h)
        self.btn_cloud_login.setStyleSheet(_btn_sm_primary)
        self.btn_cloud_login.setProperty("signpdf_button_role", "primary")
        self.btn_cloud_login.clicked.connect(self._show_cloud_sign_dialog)
        cloud_bar_layout.addWidget(self.btn_cloud_login)
        self.cloud_label = StatusChip(
            tr("status_cloud_not_configured"), variant="neutral",
            dark=(self.settings.theme == "dark"),
        )
        cloud_bar_layout.addWidget(self.cloud_label)
        self.cloud_panel.setVisible(False)
        row1b.addWidget(self.cloud_panel, 1)

        # Sign button lives in the sidebar; alias for state tracking
        self.btn_sign = self._sb_sign_btn

        # Cancel / Skip — hidden stubs for backward compat
        self.btn_cancel = QPushButton(strip)
        self.btn_cancel.setVisible(False)
        self.btn_cancel.setFixedSize(0, 0)
        self.btn_cancel.clicked.connect(self._cancel_signing)
        self.btn_skip_file = QPushButton(strip)
        self.btn_skip_file.setVisible(False)
        self.btn_skip_file.setFixedSize(0, 0)
        self.btn_skip_file.clicked.connect(self._skip_current_file)

        outer.addLayout(row1b)

        self._cert_status_line = QLabel("")
        self._cert_status_line.setWordWrap(True)
        self._cert_status_line.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred,
        )
        self._cert_status_line.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        outer.addWidget(self._cert_status_line)

        # ── Status chips (hidden stubs — status shown in status bar instead) ──
        self.token_label = StatusChip(
            tr('token_disconnected'), variant="neutral",
            dark=(self.settings.theme == "dark"),
        )
        self.token_label.setParent(strip)
        self.token_label.setFixedSize(0, 0)
        self.token_label.setVisible(False)
        self.p12_label = StatusChip(
            "", variant="neutral",
            dark=(self.settings.theme == "dark"),
        )
        self.p12_label.setParent(strip)
        self.p12_label.setFixedSize(0, 0)
        self.p12_label.setVisible(False)
        self.sign_mode_status = StatusChip(
            "", variant="info",
            dark=(self.settings.theme == "dark"),
        )
        self.sign_mode_status.setParent(strip)
        self.sign_mode_status.setFixedSize(0, 0)
        self.sign_mode_status.setVisible(False)

        return strip

    # ── Sign Tab: File List Card ────────────────────────────────────────

    def _build_file_list_card(self):
        """Build the PDF file list card with action buttons header."""
        _c = get_colors(self.settings.theme == "dark")
        _dark = self.settings.theme == "dark"

        # ── Blue button style for file actions ──
        _ghost_btn_qss = (
            f"QPushButton {{ background-color: {_c['primary-500']}; color: {_c['text-on-primary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; "
            f"padding: 0 12px; font-size: 12px; font-weight: 500; "
            f"min-height: {BTN_H_SECONDARY}px; max-height: {BTN_H_SECONDARY}px; }}"
            f"QPushButton:hover {{ background-color: {_c['primary-600']}; }}"
            f"QPushButton:pressed {{ background-color: {_c['primary-700']}; }}"
        )

        file_column = QWidget()
        file_column.setObjectName("FileColumnStack")
        file_column.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        file_column_layout = QVBoxLayout(file_column)
        file_column_layout.setContentsMargins(0, 0, 0, 0)
        file_column_layout.setSpacing(SPACING["space-2"])

        # Create file list first (buttons reference it)
        self.file_list = PDFFileList()
        self.file_list.setObjectName("SignFileList")
        self.file_list.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.file_list.apply_theme(self.settings.theme == "dark")
        self.file_list.set_soffice_path(self.settings.soffice_path)
        self.file_list.set_output_dir(self.settings.output_dir)
        self.file_list.files_changed.connect(self._on_files_changed)
        self.file_list.conversion_message.connect(
            lambda text, failed: self._log(f"{'❌' if failed else 'ℹ️'} {text}"))
        self.file_list.currentRowChanged.connect(self._on_file_selected)

        self.file_group_box = Card(
            title="",  # We build a custom header with actions
            dark=_dark,
            elevation=1,
        )
        self.file_group_box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.file_group_box.setFixedHeight(self._SIGN_TOP_CARD_HEIGHT)
        file_group_layout = self.file_group_box.content_layout
        file_group_layout.setContentsMargins(0, 0, 0, 0)

        # File action buttons: 2 rows of 2, equal width
        _sm_h = BTN_H_SECONDARY
        self.btn_add_files = QPushButton(tr('btn_add_files'))
        self.btn_add_files.setFixedHeight(_sm_h)
        self.btn_add_files.setStyleSheet(_ghost_btn_qss)
        self.btn_add_files.setProperty("signpdf_button_role", "primary")
        self.btn_add_files.clicked.connect(self._add_files)
        self.btn_add_folder = QPushButton(tr('btn_add_folder') if tr('btn_add_folder') != 'btn_add_folder' else '+ Folder')
        self.btn_add_folder.setFixedHeight(_sm_h)
        self.btn_add_folder.setStyleSheet(_ghost_btn_qss)
        self.btn_add_folder.setProperty("signpdf_button_role", "primary")
        self.btn_add_folder.clicked.connect(self._add_folder)
        self.btn_remove_files = QPushButton(tr('btn_remove'))
        self.btn_remove_files.setFixedHeight(_sm_h)
        self.btn_remove_files.setStyleSheet(_ghost_btn_qss)
        self.btn_remove_files.setProperty("signpdf_button_role", "primary")
        self.btn_remove_files.clicked.connect(self._remove_selected_files)
        self.btn_clear_files = QPushButton(tr('btn_clear_files'))
        self.btn_clear_files.setFixedHeight(_sm_h)
        self.btn_clear_files.setStyleSheet(_ghost_btn_qss)
        self.btn_clear_files.setProperty("signpdf_button_role", "primary")
        self.btn_clear_files.clicked.connect(self._clear_all_files)
        self.btn_dry_run = QPushButton(tr("btn_dry_run"))
        self.btn_dry_run.setFixedHeight(_sm_h)
        self.btn_dry_run.setStyleSheet(_ghost_btn_qss)
        self.btn_dry_run.setProperty("signpdf_button_role", "primary")
        self.btn_dry_run.clicked.connect(self._dry_run_batch)

        header = QVBoxLayout()
        header.setContentsMargins(
            SPACING["space-4"], SPACING["space-4"],
            SPACING["space-4"], SPACING["space-3"],
        )
        header.setSpacing(SPACING["space-3"])

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(SPACING["space-2"])
        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(2)
        self._file_list_kicker = QLabel("QUEUE")
        self._file_list_kicker.setStyleSheet(self._kicker_qss())
        title_col.addWidget(self._file_list_kicker)
        self._file_list_title = QLabel("Files")
        self._file_list_title.setStyleSheet(self._section_title_qss(18))
        title_col.addWidget(self._file_list_title)
        title_row.addLayout(title_col, 1)
        self._file_count_badge = QLabel("0 queued")
        self._file_count_badge.setStyleSheet(self._badge_qss("primary"))
        title_row.addWidget(self._file_count_badge)
        header.addLayout(title_row)

        _btn_row1 = QHBoxLayout(); _btn_row1.setSpacing(4)
        _btn_row1.addWidget(self.btn_add_files, 1)
        _btn_row1.addWidget(self.btn_add_folder, 1)
        header.addLayout(_btn_row1)
        _btn_row2 = QHBoxLayout(); _btn_row2.setSpacing(4)
        _btn_row2.addWidget(self.btn_remove_files, 1)
        _btn_row2.addWidget(self.btn_clear_files, 1)
        header.addLayout(_btn_row2)
        _btn_row3 = QHBoxLayout(); _btn_row3.setSpacing(4)
        _btn_row3.addWidget(self.btn_dry_run, 1)
        header.addLayout(_btn_row3)
        file_group_layout.addLayout(header)
        file_column_layout.addWidget(self.file_group_box, 0)

        self.file_drop_box = Card(
            title="",
            dark=_dark,
            elevation=1,
        )
        self.file_drop_box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        file_drop_layout = self.file_drop_box.content_layout
        file_drop_layout.setContentsMargins(0, 0, 0, 0)
        file_drop_layout.setSpacing(0)

        # Add file list to layout (after header)
        file_drop_layout.addWidget(self.file_list, 1)

        self._col2_status = QLabel("0 files")
        self._col2_status.setContentsMargins(
            SPACING["space-4"], SPACING["space-1"],
            SPACING["space-4"], SPACING["space-3"],
        )
        self._col2_status.setStyleSheet(
            f"font-size: 12px; font-weight: 600; color: {_c['text-tertiary']}; "
            f"background: transparent; border: none;"
        )
        file_drop_layout.addWidget(self._col2_status)
        file_column_layout.addWidget(self.file_drop_box, 1)

        return file_column

    # ── Signing Options (inline in Sign tab, below file list) ───────────

    def _build_signing_options_group(self):
        """Build the Signing Options card with labels ABOVE inputs (VBox layout).

        Field order: STAMP → PLACEMENT → (Anchor | NAME) → POSITION → PAGE → DIRECTORY
        Manual / Template segmented control at the top.
        Template mode: only TEMPLATE combo + DIRECTORY.
        """
        _c = get_colors(self.settings.theme == "dark")
        _dark = self.settings.theme == "dark"

        self.sign_group = Card(
            title="",
            dark=_dark,
            elevation=1,
            compact=True,
        )
        self.sign_group.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.sign_group.content_layout.setContentsMargins(0, 0, 0, 0)
        vbox = QVBoxLayout()
        vbox.setContentsMargins(
            SPACING["space-4"], SPACING["space-4"],
            SPACING["space-4"], SPACING["space-4"],
        )
        vbox.setSpacing(SPACING["space-3"])
        self.sign_group.content_layout.addLayout(vbox)

        _edit_btn_qss = (
            f"QPushButton {{ background: transparent; color: {_c['text-primary']}; "
            f"border: 1px solid {_c['border-subtle']}; border-radius: {RADIUS['sm']}px; "
            f"font-size: 13px; }}"
            f"QPushButton:hover {{ background: {_c['surface-tertiary']}; color: {_c['text-primary']}; "
            f"border-color: {_c['border-default']}; }}"
        )
        _form_label_qss = (
            f"font-size: 10px; font-weight: 600; color: {_c['text-tertiary']}; "
            f"background: transparent; border: none; padding: 6px 0 2px 0;"
        )

        _form_input_h = 28
        _manual_input_h = 36
        _manual_hint_h = 68

        self._manual_widgets = []
        self._template_widgets = []

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(2)
        self._sign_options_kicker = QLabel("PLACEMENT")
        self._sign_options_kicker.setStyleSheet(self._kicker_qss())
        title_col.addWidget(self._sign_options_kicker)
        self._sign_options_title = QLabel("Workflow")
        self._sign_options_title.setStyleSheet(self._section_title_qss(16))
        title_col.addWidget(self._sign_options_title)
        vbox.addLayout(title_col)

        # ── Manual / Template segmented control ──
        self._approach_seg = SegmentedControl(
            [tr("approach_manual"), tr("approach_template")],
            dark=_dark,
        )
        self._approach_seg.setFixedHeight(36)
        self._approach_seg.set_current(self._saved_sign_approach_index())
        self._approach_seg.current_changed.connect(self._on_approach_mode_changed)
        vbox.addWidget(self._approach_seg)

        # ── Manual mode widgets ──

        # STAMP
        self._sign_stamp_label = QLabel("STAMP")
        self._sign_stamp_label.setStyleSheet(_form_label_qss)
        vbox.addWidget(self._sign_stamp_label)
        self._manual_widgets.append(self._sign_stamp_label)

        self.stamp_combo = QComboBox()
        self.stamp_combo.setFixedHeight(_manual_input_h)
        self.stamp_combo.setMinimumWidth(0)
        self.stamp_combo.currentTextChanged.connect(self._on_stamp_changed)
        vbox.addWidget(self.stamp_combo)
        self._manual_widgets.append(self.stamp_combo)

        self._btn_edit_stamp_manual = QPushButton("\u270e", self.sign_group)
        self._btn_edit_stamp_manual.setFixedSize(28, 28)
        self._btn_edit_stamp_manual.setStyleSheet(_edit_btn_qss)
        self._btn_edit_stamp_manual.clicked.connect(self._edit_selected_stamp)
        self._btn_edit_stamp_manual.setVisible(False)

        # PLACEMENT — kept as state holder for signing but hidden from
        # the Manual UI: in pure click-to-place flow each placed stamp
        # carries its own per-page position (set in
        # _place_stamp_centered_on_current_page), so there is nothing
        # for the user to choose here.
        self._sign_placement_label = QLabel("PLACEMENT", self.sign_group)
        self._sign_placement_label.setStyleSheet(_form_label_qss)
        self._sign_placement_label.setVisible(False)

        self._placement_mode_combo = QComboBox(self.sign_group)
        self._placement_mode_combo.setFixedHeight(_form_input_h)
        self._placement_mode_combo.addItem(tr("placement_fixed"), "fixed")
        self._placement_mode_combo.addItem(tr("placement_auto_detect"), "auto_detect")
        self._placement_mode_combo.currentIndexChanged.connect(self._on_placement_mode_changed)
        self._placement_mode_combo.setVisible(False)

        # Anchor combo (visible when Fixed placement)
        self._sign_anchor_label = QLabel("", self.sign_group)
        self._sign_anchor_label.setFixedHeight(0)
        self._sign_anchor_label.setVisible(False)

        self._anchor_combo = QComboBox(self.sign_group)
        self._anchor_combo.setFixedHeight(_form_input_h)
        for display_key, data_val in [
            ("anchor_top_left", "top-left"),
            ("anchor_top_center", "top-center"),
            ("anchor_top_right", "top-right"),
            ("anchor_center_left", "center-left"),
            ("anchor_center", "center"),
            ("anchor_center_right", "center-right"),
            ("anchor_bottom_left", "bottom-left"),
            ("anchor_bottom_center", "bottom-center"),
            ("anchor_bottom_right", "bottom-right"),
        ]:
            self._anchor_combo.addItem(tr(display_key), data_val)
        self._anchor_combo.currentIndexChanged.connect(self._on_anchor_changed)
        self._anchor_combo.setVisible(False)

        # NAME / POSITION — auto-detect-only widgets, hidden from Manual.
        # Templates still feed these via _apply_template; the user edits them
        # in the Template Editor dialog instead of here.
        self._sign_autodetect_label = QLabel("NAME", self.sign_group)
        self._sign_autodetect_label.setStyleSheet(_form_label_qss)
        self._sign_autodetect_label.setVisible(False)

        self._name_edit = QLineEdit(self.sign_group)
        self._name_edit.setFixedHeight(_form_input_h)
        self._name_edit.setPlaceholderText(tr("lbl_name_variants"))
        self._name_edit.editingFinished.connect(self._on_name_edit_changed)
        self._name_edit.setVisible(False)

        self._sign_position_label = QLabel("POSITION", self.sign_group)
        self._sign_position_label.setStyleSheet(_form_label_qss)
        self._sign_position_label.setVisible(False)

        self._side_combo = QComboBox(self.sign_group)
        self._side_combo.setFixedHeight(_form_input_h)
        self._side_combo.addItem(tr("template_side_below") if tr("template_side_below") != "template_side_below" else "Below", "bottom")
        self._side_combo.addItem(tr("template_side_above") if tr("template_side_above") != "template_side_above" else "Above", "top")
        self._side_combo.addItem(tr("template_side_left"), "left")
        self._side_combo.addItem(tr("template_side_right"), "right")
        self._side_combo.currentIndexChanged.connect(self._on_side_combo_changed)
        self._side_combo.setVisible(False)

        # PAGE — Manual mode plants stamps page-by-page through clicks, so
        # the page combo is irrelevant. Templates that target specific pages
        # (first/last/all/custom) drive these via _apply_template.
        self._sign_page_label = QLabel("PAGE", self.sign_group)
        self._sign_page_label.setStyleSheet(_form_label_qss)
        self._sign_page_label.setVisible(False)

        self._page_combo = QComboBox(self.sign_group)
        self._page_combo.setFixedHeight(_form_input_h)
        self._page_combo.addItem(tr("page_all"), "all")
        self._page_combo.addItem(tr("page_first"), "first")
        self._page_combo.addItem(tr("page_last"), "last")
        self._page_combo.addItem(tr("page_custom"), "custom")
        self._page_combo.currentIndexChanged.connect(self._on_page_combo_changed)
        self._page_combo.setVisible(False)

        self._page_spin = QSpinBox(self.sign_group)
        self._page_spin.setFixedHeight(_form_input_h)
        self._page_spin.setRange(1, 9999)
        self._page_spin.setValue(1)
        self._page_spin.setVisible(False)
        self._page_spin.valueChanged.connect(self._on_page_spin_changed)
        # Vestigial: previous UI swapped these on placement-mode change.
        self._page_row_widgets = [self._page_combo, self._page_spin]

        # ── Template mode widgets ──

        self._sign_tmpl_label = QLabel("TEMPLATE")
        self._sign_tmpl_label.setStyleSheet(_form_label_qss)
        vbox.addWidget(self._sign_tmpl_label)
        self._template_widgets.append(self._sign_tmpl_label)

        self.template_combo = QComboBox()
        self.template_combo.setFixedHeight(_manual_input_h)
        self.template_combo.setMinimumWidth(0)
        self._load_template_combo()
        self.template_combo.currentIndexChanged.connect(self._on_template_selected)
        vbox.addWidget(self.template_combo)
        self._template_widgets.append(self.template_combo)

        self._btn_edit_template = QPushButton("\u270e", self.sign_group)
        self._btn_edit_template.setFixedSize(0, 0)
        self._btn_edit_template.setVisible(False)
        self._btn_edit_template.clicked.connect(self._edit_selected_template)

        self._manual_overwrite_check = QCheckBox(tr("manual_overwrite_original"))
        self._manual_overwrite_check.setToolTip(tr("manual_overwrite_original_tip"))
        self._manual_overwrite_check.setChecked(
            getattr(self.settings, "manual_output_mode", "overwrite") == "overwrite"
        )
        self._manual_overwrite_check.setStyleSheet(checkbox_qss(dark=_dark))
        self._manual_overwrite_check.toggled.connect(
            self._on_manual_overwrite_original_changed
        )
        vbox.addWidget(self._manual_overwrite_check)
        self._manual_widgets.append(self._manual_overwrite_check)

        # ── Always visible ──

        # DIRECTORY
        self._sign_out_label = QLabel("DIRECTORY")
        self._sign_out_label.setStyleSheet(_form_label_qss)
        vbox.addWidget(self._sign_out_label)

        out_row = QHBoxLayout()
        out_row.setSpacing(4)
        out_row.setContentsMargins(0, 0, 0, 0)
        self.output_edit = QLineEdit(self.settings.output_dir)
        self.output_edit.setFixedHeight(_manual_input_h)
        self.output_edit.setPlaceholderText(tr("output_placeholder"))
        out_row.addWidget(self.output_edit, 1)
        self._btn_browse_out = QPushButton(tr("btn_browse"))
        self._btn_browse_out.setFixedHeight(_manual_input_h)
        self._btn_browse_out.setMinimumWidth(96)
        self._mark_button_role(self._btn_browse_out, "primary")
        self._btn_browse_out.setToolTip(tr("btn_select"))
        self._btn_browse_out.clicked.connect(self._browse_output)
        out_row.addWidget(self._btn_browse_out)
        vbox.addLayout(out_row)
        self._manual_place_hint = QLabel(tr("manual_place_hint"))
        self._manual_place_hint.setWordWrap(True)
        self._manual_place_hint.setMinimumHeight(_manual_hint_h)
        self._manual_place_hint.setStyleSheet(self._hint_panel_qss("info"))
        vbox.addWidget(self._manual_place_hint)

        self._template_place_hint = QLabel(tr("template_place_hint"))
        self._template_place_hint.setWordWrap(True)
        self._template_place_hint.setMinimumHeight(_manual_hint_h)
        self._template_place_hint.setStyleSheet(self._hint_panel_qss("info"))
        self._template_widgets.append(self._template_place_hint)
        vbox.addWidget(self._template_place_hint)

        # ── Hidden stub widgets (backward compat) ──

        # Hidden rule_combo — kept for Watched Folders compatibility
        self.rule_combo = QComboBox(self.sign_group)
        self.rule_combo.setVisible(False)
        self.rule_combo.currentIndexChanged.connect(self._on_rule_changed)
        self._refresh_rule_combo()

        # Hidden stamp_info — kept so _update_stamp_info() calls don't crash
        self.stamp_info = QLabel("", self.sign_group)
        self.stamp_info.setVisible(False)

        # Stub checkboxes (hidden) — kept so existing handler references don't crash
        self._chk_default_template = QCheckBox(self.sign_group)
        self._chk_default_template.setVisible(False)
        self._chk_default_stamp = QCheckBox(self.sign_group)
        self._chk_default_stamp.setVisible(False)
        self._btn_edit_stamp = QPushButton(self.sign_group)
        self._btn_edit_stamp.setVisible(False)

        # Hidden stamp preview label (referenced elsewhere)
        self.stamp_preview_label = QLabel("", self.sign_group)
        self.stamp_preview_label.setVisible(False)

        # Set initial visibility: Manual mode shown, Template mode hidden
        for w in self._template_widgets:
            w.setVisible(False)
        self._update_manual_output_controls()

        return self.sign_group

    # ── TAB: Template Manager (inline direct editing) ───────────────────

    def _build_template_manager_tab(self):
        """Build the Template Manager tab with horizontal list + editor layout."""
        _dark = self.settings.theme == "dark"
        _c = get_colors(_dark)
        from PySide6.QtWidgets import QScrollArea as _QScrollArea

        # ── Style helpers ──
        _ghost_btn_qss = (
            f"QPushButton {{ background: {_c['ghost-button-bg']}; color: {_c['ghost-button-text']}; "
            f"border: 1px solid {_c['ghost-button-border']}; border-radius: {RADIUS['sm']}px; "
            f"padding: 0 12px; font-size: 12px; font-weight: 500; "
            f"min-height: {BTN_H_SECONDARY - 2}px; max-height: {BTN_H_SECONDARY - 2}px; }}"
            f"QPushButton:hover {{ background: {_c['ghost-button-hover']}; color: {_c['ghost-button-text']}; }}"
        )
        _primary_btn_qss = (
            f"QPushButton {{ background: {_c['primary-500']}; color: {_c['text-on-primary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; "
            f"padding: 0 12px; font-size: 12px; font-weight: 500; "
            f"min-height: 34px; max-height: 34px; }}"
            f"QPushButton:hover {{ background: {_c['primary-600']}; }}"
        )
        _danger_btn_qss = (
            f"QPushButton {{ background: {_c['error-500']}; color: {_c['text-on-primary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; "
            f"padding: 0 12px; font-size: 12px; font-weight: 500; "
            f"min-height: 34px; max-height: 34px; }}"
            f"QPushButton:hover {{ background: {_c['error-600']}; }}"
        )
        _form_label_qss = (
            f"font-size: 13px; font-weight: 500; color: {_c['text-secondary']}; "
            f"background: transparent; border: none; padding: 0;"
        )
        _form_input_h = 36
        _label_min_w = 120

        # ── Main horizontal layout: list (left 280px) + editor (right flex 1) ──
        tab = QWidget()
        self._tm_tab = tab
        tab.setObjectName("TemplateManagerTab")
        tab.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        tab.setStyleSheet(
            f"QWidget#TemplateManagerTab {{ background: {_c['surface-secondary']}; }}"
        )
        tab_layout = QHBoxLayout(tab)
        tab_layout.setContentsMargins(
            SPACING["space-3"], SPACING["space-3"],
            SPACING["space-3"], SPACING["space-3"],
        )
        tab_layout.setSpacing(SPACING["space-3"])

        # ═══ LEFT: Template list card (280px) ═══
        list_card = self._tm_list_card = Card(title="", dark=_dark, elevation=1)
        list_card.setFixedWidth(280)
        list_card_lay = list_card.content_layout
        list_card_lay.setContentsMargins(0, 0, 0, 0)
        list_card_lay.setSpacing(0)

        # List card header
        list_header = QVBoxLayout()
        list_header.setContentsMargins(
            SPACING["space-4"], SPACING["space-4"],
            SPACING["space-4"], SPACING["space-3"],
        )
        list_header.setSpacing(SPACING["space-3"])
        tm_title_row = QHBoxLayout()
        tm_title_row.setContentsMargins(0, 0, 0, 0)
        tm_title_col = QVBoxLayout()
        tm_title_col.setContentsMargins(0, 0, 0, 0)
        tm_title_col.setSpacing(2)
        self._tm_list_kicker = QLabel("LIBRARY")
        self._tm_list_kicker.setStyleSheet(self._kicker_qss())
        tm_title_col.addWidget(self._tm_list_kicker)
        self._tm_list_title = QLabel(tr("menu_templates"))
        self._tm_list_title.setStyleSheet(self._section_title_qss(18))
        tm_title_col.addWidget(self._tm_list_title)
        tm_title_row.addLayout(tm_title_col, 1)
        self._tm_count_badge = QLabel("0 templates")
        self._tm_count_badge.setStyleSheet(self._badge_qss("primary"))
        tm_title_row.addWidget(self._tm_count_badge)
        list_header.addLayout(tm_title_row)
        btn_tm_new = QPushButton("+ New")
        btn_tm_new.setFixedHeight(BTN_H_SECONDARY)
        btn_tm_new.setStyleSheet(_primary_btn_qss)
        btn_tm_new.setProperty("signpdf_button_role", "primary")
        btn_tm_new.clicked.connect(self._tm_new_template)
        list_header.addWidget(btn_tm_new)
        list_card_lay.addLayout(list_header)

        # Header separator
        _list_sep = QFrame()
        _list_sep.setFrameShape(QFrame.Shape.HLine)
        _list_sep.setStyleSheet(
            f"background: {_c['border-subtle']}; border: none; max-height: 1px; min-height: 1px;")
        list_card_lay.addWidget(_list_sep)

        # Template list widget (re-use QComboBox data via a QListWidget for visual list)
        self._tm_selector = QComboBox(tab)
        self._tm_selector.setMinimumWidth(220)
        self._tm_selector.setVisible(False)  # hidden — we use the list widget
        self._tm_selector.currentIndexChanged.connect(self._tm_on_template_selected)

        # Visual list widget
        self._tm_list_widget = QListWidget()
        self._tm_list_widget.setObjectName("tmTemplateList")
        self._tm_list_widget.setStyleSheet(
            f"QListWidget#tmTemplateList {{ "
            f"  border: none; background: transparent; outline: none; "
            f"  font-size: 13px; }}"
            f"QListWidget#tmTemplateList::item {{ "
            f"  padding: {SPACING['space-3']}px {SPACING['space-4']}px; "
            f"  border-bottom: 1px solid {_c['border-subtle']}; "
            f"  color: {_c['text-primary']}; }}"
            f"QListWidget#tmTemplateList::item:hover {{ "
            f"  background: {_c['primary-50']}; }}"
            f"QListWidget#tmTemplateList::item:selected {{ "
            f"  background: {_c['primary-50']}; "
            f"  border-left: 3px solid {_c['primary-500']}; }}"
        )
        self._tm_list_widget.currentRowChanged.connect(self._tm_on_list_row_changed)
        list_card_lay.addWidget(self._tm_list_widget, 1)

        tab_layout.addWidget(list_card)

        # ═══ RIGHT: Template editor card (flex 1) ═══
        editor_card = self._tm_editor_card = Card(title="", dark=_dark, elevation=1)
        editor_card_lay = editor_card.content_layout
        editor_card_lay.setContentsMargins(0, 0, 0, 0)
        editor_card_lay.setSpacing(0)

        # ── Stacked: placeholder vs editor ──
        self._tm_stack = QStackedWidget()
        self._tm_stack.setObjectName("tmStack")

        # Page 0: placeholder when no template selected
        placeholder = QLabel(tr("template_select_hint") if tr("template_select_hint") != "template_select_hint"
                             else "Select a template or create a new one.")
        placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        placeholder.setStyleSheet(
            f"font-size: 15px; font-weight: 600; color: {_c['text-tertiary']}; "
            f"background: transparent; border: none; padding: {SPACING['space-10']}px;"
        )
        self._tm_stack.addWidget(placeholder)

        # Page 1: inline editor
        editor_w = QWidget()
        editor_layout = QVBoxLayout(editor_w)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        editor_layout.setSpacing(0)

        # ── Editor header: template name + Duplicate/Delete buttons ──
        editor_header = QHBoxLayout()
        editor_header.setContentsMargins(
            SPACING["space-5"], SPACING["space-4"],
            SPACING["space-5"], SPACING["space-3"],
        )
        editor_header.setSpacing(SPACING["space-2"])
        self._tm_editor_title = QLabel("")
        self._tm_editor_title.setStyleSheet(
            f"font-size: 20px; font-weight: 700; color: {_c['text-primary']}; "
            f"background: transparent; border: none; padding: 0;"
        )
        editor_header.addWidget(self._tm_editor_title)
        self._tm_editor_badge = QLabel("No template")
        self._tm_editor_badge.setStyleSheet(self._badge_qss("neutral"))
        self._tm_editor_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._tm_editor_badge.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        editor_header.addWidget(self._tm_editor_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        editor_header.addStretch()

        btn_tm_dup = QPushButton("Duplicate")
        btn_tm_dup.setFixedHeight(34)
        self._mark_button_role(btn_tm_dup, "ghost")
        btn_tm_dup.clicked.connect(self._tm_duplicate_template)
        editor_header.addWidget(btn_tm_dup, 0, Qt.AlignmentFlag.AlignVCenter)

        btn_tm_del = QPushButton("Delete")
        btn_tm_del.setFixedHeight(34)
        self._mark_button_role(btn_tm_del, "danger")
        btn_tm_del.clicked.connect(self._tm_delete_template)
        editor_header.addWidget(btn_tm_del, 0, Qt.AlignmentFlag.AlignVCenter)

        editor_layout.addLayout(editor_header)

        # ── Underline-style sub-tabs (not QTabWidget) ──
        # We keep the QTabWidget internally but style it with underline tabs
        self._tm_tabs = QTabWidget()
        self._tm_tabs.setObjectName("tmSubTabs")
        self._tm_tabs.setStyleSheet(
            f"QTabWidget#tmSubTabs {{ border: none; background: transparent; }}"
            f"QTabWidget#tmSubTabs::pane {{ "
            f"  border: none; border-top: 1px solid {_c['border-subtle']}; "
            f"  background: transparent; }}"
            f"QTabBar::tab {{ "
            f"  padding: {SPACING['space-2']}px {SPACING['space-3']}px; "
            f"  font-size: 13px; font-weight: 500; "
            f"  color: {_c['text-tertiary']}; "
            f"  border: none; border-radius: {RADIUS['sm']}px; "
            f"  background: transparent; margin: 0 2px {SPACING['space-2']}px 0; }}"
            f"QTabBar::tab:hover {{ color: {_c['text-primary']}; background: {_c['surface-hover']}; }}"
            f"QTabBar::tab:selected {{ "
            f"  color: {_c['primary-600']}; "
            f"  background: {_c['primary-50']}; }}"
        )

        # ═══ SUB-TAB 1: General ═══
        tab1 = QWidget()
        tab1_scroll = _QScrollArea()
        tab1_scroll.setWidgetResizable(True)
        tab1_scroll.setFrameShape(_QScrollArea.Shape.NoFrame)

        tab1_outer = QVBoxLayout(tab1)
        tab1_outer.setContentsMargins(
            SPACING["space-5"], SPACING["space-5"],
            SPACING["space-5"], SPACING["space-5"],
        )
        tab1_outer.setSpacing(SPACING["space-4"])

        # Warning label about required fields (full-width, above the 2-column form)
        self._tm_warning_label = QLabel(
            "Select a stamp to enable placement and signing options."
        )
        self._tm_warning_label.setWordWrap(True)
        self._tm_warning_label.setFixedHeight(32)
        self._tm_warning_label.setStyleSheet(
            f"QLabel {{ color: {_c['warning-500']}; background-color: {_c['warning-50']}; "
            f"border: 1px solid {_c['warning-500']}; border-radius: {RADIUS['sm']}px; "
            f"padding: 4px 10px; font-size: 11px; }}"
        )
        tab1_outer.addWidget(self._tm_warning_label)

        # Single-column form (per mockup: label 120px min-width, 14px row spacing)
        tab1_form = QGridLayout()
        tab1_form.setHorizontalSpacing(SPACING["space-3"])
        tab1_form.setVerticalSpacing(SPACING["space-4"])
        _label_align = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter

        _frow = 0

        # Name
        _lbl = QLabel(tr("template_name"))
        _lbl.setMinimumWidth(_label_min_w)
        _lbl.setStyleSheet(_form_label_qss)
        tab1_form.addWidget(_lbl, _frow, 0, _label_align)
        self._tm_name_edit = QLineEdit()
        self._tm_name_edit.setFixedHeight(_form_input_h)
        self._tm_name_edit.setPlaceholderText(tr("template_name_placeholder"))
        self._tm_name_edit.textChanged.connect(lambda: self._tm_update_field_states() if not getattr(self, '_tm_loading', True) else None)
        self._tm_name_edit.editingFinished.connect(lambda: self._tm_save_template() if not getattr(self, '_tm_loading', False) else None)
        tab1_form.addWidget(self._tm_name_edit, _frow, 1)
        _frow += 1

        # Description
        _lbl = QLabel(tr("template_description"))
        _lbl.setMinimumWidth(_label_min_w)
        _lbl.setStyleSheet(_form_label_qss)
        tab1_form.addWidget(_lbl, _frow, 0, _label_align)
        self._tm_desc_edit = QLineEdit()
        self._tm_desc_edit.setFixedHeight(_form_input_h)
        self._tm_desc_edit.setPlaceholderText(tr("template_desc_placeholder"))
        self._tm_desc_edit.editingFinished.connect(lambda: self._tm_save_template() if not getattr(self, '_tm_loading', False) else None)
        tab1_form.addWidget(self._tm_desc_edit, _frow, 1)
        _frow += 1

        # Stamp
        _lbl = QLabel(tr("template_stamp_label"))
        _lbl.setMinimumWidth(_label_min_w)
        _lbl.setStyleSheet(_form_label_qss)
        tab1_form.addWidget(_lbl, _frow, 0, _label_align)
        _stamp_row = QHBoxLayout()
        _stamp_row.setSpacing(SPACING["space-2"])
        self._tm_stamp_combo = QComboBox()
        self._tm_stamp_combo.setFixedHeight(_form_input_h)
        self._tm_stamp_combo.addItem("\u2014")
        self._tm_stamp_combo.currentIndexChanged.connect(self._tm_on_stamp_changed)
        _stamp_row.addWidget(self._tm_stamp_combo, 1)
        _btn_edit_stamp_tmpl = QPushButton("\u270e")
        _btn_edit_stamp_tmpl.setFixedSize(36, 36)
        _btn_edit_stamp_tmpl.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {_c['text-secondary']}; "
            f"border: 1px solid {_c['border-subtle']}; border-radius: {RADIUS['sm']}px; }}"
            f"QPushButton:hover {{ background: {_c['surface-tertiary']}; }}"
        )
        _btn_edit_stamp_tmpl.setToolTip("Edit in Designer")
        _btn_edit_stamp_tmpl.clicked.connect(lambda: self._tm_on_stamp_changed(self._tm_stamp_combo.currentIndex()))
        _stamp_row.addWidget(_btn_edit_stamp_tmpl)
        tab1_form.addLayout(_stamp_row, _frow, 1)
        _frow += 1

        # Signing Mode
        _lbl = QLabel(tr("sign_method"))
        _lbl.setMinimumWidth(_label_min_w)
        _lbl.setStyleSheet(_form_label_qss)
        tab1_form.addWidget(_lbl, _frow, 0, _label_align)
        self._tm_mode_combo = QComboBox()
        self._tm_mode_combo.setFixedHeight(_form_input_h)
        self._tm_mode_combo.addItem(main_icon("method-auto"), tr('mode_auto'), "auto")
        self._tm_mode_combo.addItem(main_icon("method-token-physical"), tr('mode_pkcs11'), "pkcs11")
        self._tm_mode_combo.addItem(main_icon("method-software-cert"), tr('mode_p12'), "p12")
        self._tm_mode_combo.addItem(main_icon("method-visual-stamp"), tr('mode_visual'), "visual_only")
        self._tm_mode_combo.currentIndexChanged.connect(lambda: self._tm_save_template() if not getattr(self, '_tm_loading', False) else None)
        tab1_form.addWidget(self._tm_mode_combo, _frow, 1)
        _frow += 1

        # Placement
        _lbl = QLabel(tr("lbl_placement"))
        _lbl.setMinimumWidth(_label_min_w)
        _lbl.setStyleSheet(_form_label_qss)
        tab1_form.addWidget(_lbl, _frow, 0, _label_align)
        # (placement is handled via the Placement sub-tab, but we show a summary here)
        # Re-use the auto-detect checkbox as a combo for cleaner UI
        self._tm_auto_detect_check = QCheckBox(tr("template_auto_detect_tip"))
        self._tm_auto_detect_check.setStyleSheet(checkbox_qss(dark=_dark))
        self._tm_auto_detect_check.toggled.connect(self._tm_on_placement_toggle)
        tab1_form.addWidget(self._tm_auto_detect_check, _frow, 1)
        _frow += 1

        # ── Anchor + Pages widgets moved to the Placement sub-tab (tab 2) ──
        # Construct them here so the widget references exist; they are added
        # to the layout further down inside the tab-2 setup.

        self._tm_anchor_combo = QComboBox()
        self._tm_anchor_combo.setFixedHeight(_form_input_h)
        self._tm_anchor_combo.setMinimumWidth(140)
        for val, label in [("top-left", tr("template_anchor_tl")),
                           ("top-center", tr("template_anchor_tc")),
                           ("top-right", tr("template_anchor_tr")),
                           ("center-left", tr("template_anchor_cl")),
                           ("center", tr("template_anchor_center")),
                           ("center-right", tr("template_anchor_cr")),
                           ("bottom-left", tr("template_anchor_bl")),
                           ("bottom-center", tr("template_anchor_bc")),
                           ("bottom-right", tr("template_anchor_br"))]:
            self._tm_anchor_combo.addItem(label, val)

        self._tm_page_combo = QComboBox()
        self._tm_page_combo.setFixedHeight(_form_input_h)
        for val, label in [("all", tr("template_all_pages")),
                           ("first", tr("template_first_page")),
                           ("last", tr("template_last_page")),
                           ("manual", tr("template_manual_page")),
                           ("custom", tr("template_custom_page")),
                           ("text_pages", tr("template_text_pages") if tr("template_text_pages") != "template_text_pages" else "Pages with relevant text"),
                           ("best_match", tr("template_best_match"))]:
            self._tm_page_combo.addItem(label, val)
        self._tm_page_spin_label = QLabel(tr("template_custom_page_label"))
        self._tm_page_spin_label.setVisible(False)
        self._tm_page_spin = QSpinBox()
        self._tm_page_spin.setFixedHeight(_form_input_h)
        self._tm_page_spin.setRange(1, 999)
        self._tm_page_spin.setValue(2)
        self._tm_page_spin.setVisible(False)
        self._tm_page_combo.currentIndexChanged.connect(lambda: (
            self._tm_page_spin.setVisible(self._tm_page_combo.currentData() == "custom"),
            self._tm_page_spin_label.setVisible(self._tm_page_combo.currentData() == "custom"),
            self._tm_save_template() if not getattr(self, '_tm_loading', False) else None,
        ))
        self._tm_page_spin.valueChanged.connect(
            lambda: self._tm_save_template() if not getattr(self, '_tm_loading', False) else None)

        # Pages label is contextual (Pages to stamp / Pages to search) and
        # will be added next to the combo inside tab 2.
        self._tm_pages_label = QLabel(tr("template_pages_label_stamp"))
        self._tm_pages_label.setMinimumWidth(_label_min_w)
        self._tm_pages_label.setStyleSheet(_form_label_qss)
        self._tm_anchor_label = QLabel(
            tr("template_anchor_label")
            if tr("template_anchor_label") != "template_anchor_label"
            else "Anchor")
        self._tm_anchor_label.setMinimumWidth(_label_min_w)
        self._tm_anchor_label.setStyleSheet(_form_label_qss)

        # Scale + Rotation, kept on one row.
        scale_rotation_grid = QGridLayout()
        scale_rotation_grid.setContentsMargins(0, 0, 0, 0)
        scale_rotation_grid.setHorizontalSpacing(SPACING["space-4"])
        scale_rotation_grid.setVerticalSpacing(0)
        _lbl = QLabel(tr("tmpl_scale_label"))
        _lbl.setMinimumWidth(_label_min_w)
        _lbl.setStyleSheet(_form_label_qss)
        scale_rotation_grid.addWidget(_lbl, 0, 0, _label_align)
        scale_row = QHBoxLayout()
        scale_row.setContentsMargins(0, 0, 0, 0)
        scale_row.setSpacing(SPACING["space-2"])
        self._tm_scale_slider = QSlider(Qt.Orientation.Horizontal)
        self._tm_scale_slider.setRange(10, 300)
        self._tm_scale_slider.setValue(100)
        self._tm_scale_slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self._tm_scale_slider.setTickInterval(50)
        self._tm_scale_label = QLabel("100%")
        self._tm_scale_label.setMinimumWidth(40)
        self._tm_scale_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._tm_scale_slider.valueChanged.connect(
            lambda v: (self._tm_scale_label.setText(f"{v}%"),
                       self._tm_apply_scale_live(v),
                       self._tm_save_template() if not getattr(self, '_tm_loading', False) else None)
        )
        scale_row.addWidget(self._tm_scale_slider, 1)
        scale_row.addWidget(self._tm_scale_label)
        scale_rotation_grid.addLayout(scale_row, 0, 1)

        _lbl = QLabel(tr("preview_rotation_tip"))
        _lbl.setMinimumWidth(_label_min_w)
        _lbl.setStyleSheet(_form_label_qss)
        scale_rotation_grid.addWidget(_lbl, 0, 2, _label_align)
        rotation_row = QHBoxLayout()
        rotation_row.setContentsMargins(0, 0, 0, 0)
        rotation_row.setSpacing(SPACING["space-2"])
        self._tm_rotation_spin = QSpinBox()
        self._tm_rotation_spin.setFixedHeight(_form_input_h)
        self._tm_rotation_spin.setRange(0, 359)
        self._tm_rotation_spin.setSingleStep(15)
        self._tm_rotation_spin.setSuffix(" deg")
        self._tm_rotation_spin.valueChanged.connect(
            lambda v: (self._tm_apply_rotation_live(v),
                       self._tm_save_template() if not getattr(self, '_tm_loading', False) else None)
        )
        self._tm_rotate_left_btn = QPushButton("-15")
        self._tm_rotate_left_btn.setFixedHeight(_form_input_h)
        self._tm_rotate_left_btn.setToolTip(tr("rotate_left_tip"))
        self._tm_rotate_left_btn.clicked.connect(
            lambda: self._tm_rotation_spin.setValue((self._tm_rotation_spin.value() - 15) % 360)
        )
        self._tm_rotate_right_btn = QPushButton("+15")
        self._tm_rotate_right_btn.setFixedHeight(_form_input_h)
        self._tm_rotate_right_btn.setToolTip(tr("rotate_right_tip"))
        self._tm_rotate_right_btn.clicked.connect(
            lambda: self._tm_rotation_spin.setValue((self._tm_rotation_spin.value() + 15) % 360)
        )
        self._tm_rotation_reset_btn = QPushButton("0")
        self._tm_rotation_reset_btn.setFixedHeight(_form_input_h)
        self._tm_rotation_reset_btn.setToolTip("Reset rotation")
        self._tm_rotation_reset_btn.clicked.connect(lambda: self._tm_rotation_spin.setValue(0))
        rotation_row.addWidget(self._tm_rotation_spin)
        rotation_row.addWidget(self._tm_rotate_left_btn)
        rotation_row.addWidget(self._tm_rotate_right_btn)
        rotation_row.addWidget(self._tm_rotation_reset_btn)
        scale_rotation_grid.addLayout(rotation_row, 0, 3)
        scale_rotation_grid.setColumnStretch(1, 1)
        scale_rotation_grid.setColumnStretch(3, 0)
        tab1_form.addLayout(scale_rotation_grid, _frow, 0, 1, 2)
        _frow += 1

        # Output directory
        output_grid = QGridLayout()
        output_grid.setContentsMargins(0, 0, 0, 0)
        output_grid.setHorizontalSpacing(SPACING["space-4"])
        output_grid.setVerticalSpacing(0)
        _lbl = QLabel(tr("template_output_label"))
        _lbl.setMinimumWidth(_label_min_w)
        _lbl.setStyleSheet(_form_label_qss)
        output_grid.addWidget(_lbl, 0, 0, _label_align)
        out_row = QHBoxLayout()
        out_row.setContentsMargins(0, 0, 0, 0)
        out_row.setSpacing(SPACING["space-2"])
        self._tm_output_edit = QLineEdit()
        self._tm_output_edit.setFixedHeight(_form_input_h)
        self._tm_output_edit.setPlaceholderText(tr("template_output_placeholder"))
        self._tm_output_edit.editingFinished.connect(lambda: self._tm_save_template() if not getattr(self, '_tm_loading', False) else None)
        out_row.addWidget(self._tm_output_edit, 1)
        self._tm_output_btn = QPushButton(tr("btn_browse"))
        self._tm_output_btn.setFixedHeight(_form_input_h)
        self._tm_output_btn.setMinimumWidth(96)
        self._mark_button_role(self._tm_output_btn, "primary")
        self._tm_output_btn.clicked.connect(self._tm_browse_output)
        out_row.addWidget(self._tm_output_btn)
        output_grid.addLayout(out_row, 0, 1)
        output_grid.setColumnStretch(1, 1)
        tab1_form.addLayout(output_grid, _frow, 0, 1, 2)
        _frow += 1

        # Profile / Preview check
        _lbl = QLabel("")
        tab1_form.addWidget(_lbl, _frow, 0)
        self._tm_preview_check = QCheckBox(tr("template_preview_check"))
        self._tm_preview_check.setStyleSheet(checkbox_qss(dark=_dark))
        tab1_form.addWidget(self._tm_preview_check, _frow, 1)
        _frow += 1

        # Hidden compat widgets
        self._tm_logo_path = QLineEdit(tab1)
        self._tm_logo_path.setVisible(False)

        tab1_form.setColumnStretch(1, 1)
        tab1_outer.addLayout(tab1_form)
        tab1_outer.addStretch()
        self._tm_tabs.addTab(tab1, tr("tmpl_tab_general"))

        # ═══ SUB-TAB 2: Signing Rules (Placement + patterns) ═══
        tab2 = QWidget()
        tab2_layout = QVBoxLayout(tab2)
        tab2_layout.setSpacing(SPACING["space-3"])
        tab2_layout.setContentsMargins(
            SPACING["space-5"], SPACING["space-5"],
            SPACING["space-5"], SPACING["space-5"],
        )

        # Paper format
        paper_row = QHBoxLayout()
        paper_row.setSpacing(SPACING["space-2"])
        _paper_lbl = QLabel(tr("tmpl_paper_format"))
        _paper_lbl.setStyleSheet(_form_label_qss)
        paper_row.addWidget(_paper_lbl)
        self._tm_paper_combo = QComboBox()
        self._tm_paper_combo.setFixedHeight(_form_input_h)
        for name, w, h in [("A4", 21.0, 29.7), ("A3", 29.7, 42.0), ("A5", 14.8, 21.0),
                            ("Letter", 21.59, 27.94), ("Legal", 21.59, 35.56)]:
            self._tm_paper_combo.addItem(f"{name}  ({w} \u00d7 {h} cm)", name)
        paper_row.addWidget(self._tm_paper_combo)
        paper_row.addStretch()
        tab2_layout.addLayout(paper_row)

        offset_tip = QLabel(tr("tmpl_offset_tip"))
        offset_tip.setStyleSheet(
            f"font-size: 12px; color: {_c['text-tertiary']}; background: transparent; border: none;")
        offset_tip.setWordWrap(True)
        tab2_layout.addWidget(offset_tip)

        # Pages selector (shared by both placement modes; label is contextual)
        _pages_row = QHBoxLayout()
        _pages_row.setSpacing(SPACING["space-2"])
        _pages_row.addWidget(self._tm_pages_label)
        _pages_row.addWidget(self._tm_page_combo, 1)
        _pages_row.addWidget(self._tm_page_spin_label)
        _pages_row.addWidget(self._tm_page_spin)
        tab2_layout.addLayout(_pages_row)
        self._tm_pages_tip = QLabel(tr("template_pages_search_tip"))
        self._tm_pages_tip.setObjectName("settingsHint")
        self._tm_pages_tip.setWordWrap(True)
        tab2_layout.addWidget(self._tm_pages_tip)

        # Auto-detect group
        self._tm_auto_group = QWidget()
        ad_layout = QVBoxLayout(self._tm_auto_group)
        ad_layout.setContentsMargins(0, SPACING["space-2"], 0, 0)
        ad_layout.setSpacing(SPACING["space-3"])

        pos_row = QHBoxLayout()
        pos_row.setSpacing(SPACING["space-2"])
        _pos_lbl = QLabel(tr("template_position_label"))
        _pos_lbl.setStyleSheet(_form_label_qss)
        pos_row.addWidget(_pos_lbl)
        self._tm_side_combo = QComboBox()
        self._tm_side_combo.setFixedHeight(_form_input_h)
        self._tm_side_combo.setMinimumWidth(100)
        for val, label in [("right", tr("template_side_right")),
                           ("left", tr("template_side_left")),
                           ("top", tr("template_side_top")),
                           ("bottom", tr("template_side_bottom"))]:
            self._tm_side_combo.addItem(label, val)
        pos_row.addWidget(self._tm_side_combo)
        pos_row.addSpacing(SPACING["space-3"])
        pos_row.addWidget(QLabel("X:"))
        self._tm_ad_offset_x = QDoubleSpinBox()
        self._tm_ad_offset_x.setFixedHeight(_form_input_h)
        self._tm_ad_offset_x.setRange(-7.0, 7.0)
        self._tm_ad_offset_x.setDecimals(2)
        self._tm_ad_offset_x.setSingleStep(0.1)
        self._tm_ad_offset_x.setSuffix(" cm")
        self._tm_ad_offset_x.setToolTip("+ \u2192 right, \u2013 \u2192 left")
        pos_row.addWidget(self._tm_ad_offset_x)
        pos_row.addWidget(QLabel("Y:"))
        self._tm_ad_offset_y = QDoubleSpinBox()
        self._tm_ad_offset_y.setFixedHeight(_form_input_h)
        self._tm_ad_offset_y.setRange(-7.0, 7.0)
        self._tm_ad_offset_y.setDecimals(2)
        self._tm_ad_offset_y.setSingleStep(0.1)
        self._tm_ad_offset_y.setSuffix(" cm")
        self._tm_ad_offset_y.setToolTip("+ \u2192 down, \u2013 \u2192 up")
        pos_row.addWidget(self._tm_ad_offset_y)
        pos_row.addStretch()
        ad_layout.addLayout(pos_row)

        nv_label = QLabel(tr("tmpl_name_variants_label"))
        nv_label.setStyleSheet(
            f"font-weight: 600; font-size: 12px; color: {_c['text-primary']}; "
            f"background: transparent; border: none;")
        ad_layout.addWidget(nv_label)
        nv_tip = QLabel(tr("tmpl_name_variants_tip"))
        nv_tip.setStyleSheet(
            f"font-size: 12px; color: {_c['text-tertiary']}; background: transparent; border: none;")
        nv_tip.setWordWrap(True)
        ad_layout.addWidget(nv_tip)
        self._tm_name_variants_edit = QTextEdit()
        self._tm_name_variants_edit.setMaximumHeight(80)
        self._tm_name_variants_edit.setPlaceholderText(
            'Popescu Ion\n"Director General\nProf. Popescu Ion"'
        )
        ad_layout.addWidget(self._tm_name_variants_edit)

        match_row = QHBoxLayout()
        match_row.setSpacing(SPACING["space-2"])
        match_row.addWidget(QLabel(tr("template_text_match_mode_label")))
        self._tm_text_match_mode_combo = QComboBox()
        self._tm_text_match_mode_combo.setFixedHeight(_form_input_h)
        for label_key, value in [
            ("template_match_any_full", "any_full"),
            ("template_match_all_full", "all_full"),
            ("template_match_any_partial", "any_partial"),
            ("template_match_all_partial", "all_partial"),
        ]:
            self._tm_text_match_mode_combo.addItem(tr(label_key), value)
        match_row.addWidget(self._tm_text_match_mode_combo, 1)
        ad_layout.addLayout(match_row)
        match_tip = QLabel(tr("template_text_match_mode_tip"))
        match_tip.setObjectName("settingsHint")
        match_tip.setWordWrap(True)
        ad_layout.addWidget(match_tip)

        occurrence_row = QHBoxLayout()
        occurrence_row.setSpacing(SPACING["space-2"])
        occurrence_row.addWidget(QLabel(tr("template_text_occurrence_mode_label")))
        self._tm_text_occurrence_combo = QComboBox()
        self._tm_text_occurrence_combo.setFixedHeight(_form_input_h)
        self._tm_text_occurrence_combo.addItem(tr("template_occurrence_best"), "best")
        self._tm_text_occurrence_combo.addItem(tr("template_occurrence_all_valid"), "all_valid")
        occurrence_row.addWidget(self._tm_text_occurrence_combo, 1)
        ad_layout.addLayout(occurrence_row)
        occurrence_tip = QLabel(tr("template_text_occurrence_mode_tip"))
        occurrence_tip.setObjectName("settingsHint")
        occurrence_tip.setWordWrap(True)
        ad_layout.addWidget(occurrence_tip)

        tab2_layout.addWidget(self._tm_auto_group)

        # Fixed group
        self._tm_fixed_group = QWidget()
        fx_layout = QVBoxLayout(self._tm_fixed_group)
        fx_layout.setContentsMargins(0, SPACING["space-2"], 0, 0)
        fx_layout.setSpacing(SPACING["space-3"])

        # Anchor (only meaningful in fixed-placement mode — lives inside the
        # fixed group so it auto-hides when auto-detect is selected).
        _anchor_row = QHBoxLayout()
        _anchor_row.setSpacing(SPACING["space-2"])
        _anchor_row.addWidget(self._tm_anchor_label)
        _anchor_row.addWidget(self._tm_anchor_combo)
        _anchor_row.addStretch()
        fx_layout.addLayout(_anchor_row)

        margin_row = QHBoxLayout()
        margin_row.setContentsMargins(0, 0, 0, 2)
        margin_row.setSpacing(SPACING["space-2"])
        _margins_lbl = QLabel(tr("template_margins_label"))
        _margins_lbl.setStyleSheet(_form_label_qss)
        margin_row.addWidget(_margins_lbl)
        margin_row.addWidget(QLabel("X:"))
        self._tm_margin_x = QDoubleSpinBox()
        self._tm_margin_x.setFixedHeight(_form_input_h + 2)
        self._tm_margin_x.setRange(0, 15.0)
        self._tm_margin_x.setDecimals(2)
        self._tm_margin_x.setSingleStep(0.1)
        self._tm_margin_x.setSuffix(" cm")
        margin_row.addWidget(self._tm_margin_x)
        margin_row.addSpacing(SPACING["space-2"])
        margin_row.addWidget(QLabel("Y:"))
        self._tm_margin_y = QDoubleSpinBox()
        self._tm_margin_y.setFixedHeight(_form_input_h + 2)
        self._tm_margin_y.setRange(0, 15.0)
        self._tm_margin_y.setDecimals(2)
        self._tm_margin_y.setSingleStep(0.1)
        self._tm_margin_y.setSuffix(" cm")
        margin_row.addWidget(self._tm_margin_y)
        margin_row.addStretch()
        fx_layout.addLayout(margin_row)

        tab2_layout.addWidget(self._tm_fixed_group)
        self._tm_on_placement_toggle(False)
        tab2_layout.addStretch()
        self._tm_tabs.addTab(tab2, tr("tmpl_tab_placement"))

        # (Rules sub-tab removed — filename patterns merged into Conditions)
        self._tm_rules_data = []  # kept for compat

        # ═══ SUB-TAB 3: Conditions ═══
        tab4 = QWidget()
        tab4_layout = QVBoxLayout(tab4)
        tab4_layout.setSpacing(SPACING["space-3"])
        tab4_layout.setContentsMargins(
            SPACING["space-5"], SPACING["space-5"],
            SPACING["space-5"], SPACING["space-5"],
        )

        cond_tip = QLabel(tr("tmpl_cond_rules_tip"))
        cond_tip.setStyleSheet(
            f"font-size: 12px; color: {_c['text-tertiary']}; background: transparent; border: none;")
        cond_tip.setWordWrap(True)
        tab4_layout.addWidget(cond_tip)

        self._tm_cond_rules_data = []
        self._tm_cond_current_row = -1
        self._tm_cond_loading = False
        self._tm_cond_populating = False

        cond_body = QHBoxLayout()
        cond_body.setSpacing(SPACING["space-4"])

        cond_left = QWidget()
        cond_left.setFixedWidth(300)
        cond_left_lay = QVBoxLayout(cond_left)
        cond_left_lay.setContentsMargins(0, 0, 0, 0)
        cond_left_lay.setSpacing(SPACING["space-2"])

        cond_list_label = QLabel(tr("cond_rules_list_title"))
        if cond_list_label.text() == "cond_rules_list_title":
            cond_list_label.setText("Conditions")
        cond_list_label.setStyleSheet(_form_label_qss)
        cond_left_lay.addWidget(cond_list_label)

        self._tm_cond_list = QListWidget()
        self._tm_cond_list.setObjectName("tmConditionList")
        self._tm_cond_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._tm_cond_list.setUniformItemSizes(False)
        self._tm_cond_list.currentRowChanged.connect(self._tm_on_cond_selected)
        cond_left_lay.addWidget(self._tm_cond_list, 1)

        cond_btn_row = QHBoxLayout()
        cond_btn_row.setSpacing(SPACING["space-2"])
        btn_c_add = QPushButton(f"+ {tr('rule_add')}")
        btn_c_add.setFixedHeight(BTN_H_SECONDARY)
        btn_c_add.setStyleSheet(_primary_btn_qss)
        btn_c_add.setProperty("signpdf_button_role", "primary")
        btn_c_add.clicked.connect(self._tm_add_cond_rule)
        cond_btn_row.addWidget(btn_c_add)
        btn_c_dup = QPushButton(tr("cond_duplicate"))
        if btn_c_dup.text() == "cond_duplicate":
            btn_c_dup.setText("Duplicate")
        btn_c_dup.setFixedHeight(BTN_H_SECONDARY)
        self._mark_button_role(btn_c_dup, "ghost")
        btn_c_dup.clicked.connect(self._tm_duplicate_cond_rule)
        cond_btn_row.addWidget(btn_c_dup)
        btn_c_del = QPushButton(tr("rule_remove"))
        btn_c_del.setFixedHeight(BTN_H_SECONDARY)
        btn_c_del.setStyleSheet(_danger_btn_qss)
        btn_c_del.setProperty("signpdf_button_role", "danger")
        btn_c_del.clicked.connect(self._tm_remove_cond_rule)
        cond_btn_row.addWidget(btn_c_del)
        cond_left_lay.addLayout(cond_btn_row)

        cond_right = QWidget()
        cond_right_lay = QVBoxLayout(cond_right)
        cond_right_lay.setContentsMargins(0, 0, 0, 0)
        cond_right_lay.setSpacing(SPACING["space-3"])

        self._tm_cond_empty = QLabel(tr("cond_no_rule_selected"))
        if self._tm_cond_empty.text() == "cond_no_rule_selected":
            self._tm_cond_empty.setText("Add or select a condition to edit matching and signing behavior.")
        self._tm_cond_empty.setWordWrap(True)
        self._tm_cond_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._tm_cond_empty.setStyleSheet(
            f"color: {_c['text-tertiary']}; border: 1px dashed {_c['border-subtle']};"
            f" border-radius: {RADIUS['md']}px; padding: 24px; background: {_c['surface-secondary']};"
        )
        cond_right_lay.addWidget(self._tm_cond_empty)

        self._tm_cond_detail = QWidget()
        detail_layout = QVBoxLayout(self._tm_cond_detail)
        detail_layout.setContentsMargins(0, 0, 0, 0)
        detail_layout.setSpacing(SPACING["space-4"])

        def _cond_section(title_key: str, fallback: str) -> tuple[QWidget, QGridLayout]:
            box = QWidget()
            box.setObjectName("tmConditionSection")
            box.setStyleSheet(
                f"QWidget#tmConditionSection {{ border: 1px solid {_c['border-subtle']};"
                f" border-radius: {RADIUS['md']}px; background: {_c['surface-primary']}; }}"
            )
            lay = QVBoxLayout(box)
            lay.setContentsMargins(SPACING["space-4"], SPACING["space-3"],
                                   SPACING["space-4"], SPACING["space-4"])
            lay.setSpacing(SPACING["space-3"])
            title = QLabel(tr(title_key))
            if title.text() == title_key:
                title.setText(fallback)
            title.setStyleSheet(f"font-weight: 700; color: {_c['text-primary']};")
            lay.addWidget(title)
            grid = QGridLayout()
            grid.setHorizontalSpacing(SPACING["space-3"])
            grid.setVerticalSpacing(SPACING["space-2"])
            grid.setColumnStretch(0, 0)
            grid.setColumnStretch(1, 1)
            grid.setColumnStretch(2, 1)
            lay.addLayout(grid)
            return box, grid

        def _cond_label(text_key: str, fallback: str) -> QLabel:
            lbl = QLabel(tr(text_key))
            if lbl.text() == text_key:
                lbl.setText(fallback)
            lbl.setStyleSheet(_form_label_qss)
            return lbl

        def _cond_hint(text_key: str, fallback: str) -> QLabel:
            hint = QLabel(tr(text_key))
            if hint.text() == text_key:
                hint.setText(fallback)
            hint.setObjectName("settingsHint")
            hint.setWordWrap(True)
            return hint

        when_box, when_grid = _cond_section("cond_section_when", "When")
        _row = 0

        self._tm_cond_enabled_check = QCheckBox(tr("rule_col_active"))
        self._tm_cond_enabled_check.setChecked(True)
        when_grid.addWidget(self._tm_cond_enabled_check, _row, 1)

        self._tm_cond_priority_spin = QSpinBox()
        self._tm_cond_priority_spin.setRange(-9999, 9999)
        self._tm_cond_priority_spin.setFixedWidth(96)
        self._tm_cond_priority_spin.setToolTip(tr("cond_hint_priority"))
        prio_wrap = QWidget()
        prio_lay = QHBoxLayout(prio_wrap)
        prio_lay.setContentsMargins(0, 0, 0, 0)
        prio_lay.addWidget(self._tm_cond_priority_spin)
        prio_lay.addStretch()
        when_grid.addWidget(_cond_label("rule_col_priority_short", "Priority"), _row, 0)
        when_grid.addWidget(prio_wrap, _row, 1)
        when_grid.addWidget(_cond_hint(
            "cond_hint_priority",
            "Higher number wins when multiple conditions match the same file. 20 beats 10; equal values keep the first matching condition."
        ), _row, 2)
        _row += 1

        self._tm_cond_pattern_edit = QLineEdit()
        self._tm_cond_pattern_edit.setPlaceholderText("e.g. Final notice, Unsigned contract")
        when_grid.addWidget(_cond_label("cond_label_name", "Condition name:"), _row, 0)
        when_grid.addWidget(self._tm_cond_pattern_edit, _row, 1)
        when_grid.addWidget(_cond_hint("cond_hint_name", "For identification only; matching uses the fields below."), _row, 2)
        _row += 1

        self._tm_cond_negate = QComboBox()
        self._tm_cond_negate.addItem(tr("cond_match_contains"), False)
        self._tm_cond_negate.addItem(tr("cond_match_not_contains"), True)
        when_grid.addWidget(_cond_label("cond_label_match_mode", "Match mode:"), _row, 0)
        when_grid.addWidget(self._tm_cond_negate, _row, 1)
        when_grid.addWidget(_cond_hint("cond_hint_match_mode", "Normal triggers when the variants are found. Inverted triggers when they are not found."), _row, 2)
        _row += 1

        self._tm_cond_name_variants = QTextEdit()
        self._tm_cond_name_variants.setMinimumHeight(74)
        self._tm_cond_name_variants.setMaximumHeight(110)
        self._tm_cond_name_variants.setPlaceholderText("ex: aviz\ncontract")
        when_grid.addWidget(_cond_label("cond_label_filename_variants", "Filename variants:"), _row, 0, Qt.AlignmentFlag.AlignTop)
        when_grid.addWidget(self._tm_cond_name_variants, _row, 1)
        when_grid.addWidget(_cond_hint("cond_hint_filename_variants", "Substrings searched in the filename, one per line. Any line can match."), _row, 2, Qt.AlignmentFlag.AlignTop)
        _row += 1

        self._tm_cond_string_variants = QTextEdit()
        self._tm_cond_string_variants.setMinimumHeight(74)
        self._tm_cond_string_variants.setMaximumHeight(120)
        self._tm_cond_string_variants.setPlaceholderText(
            'e.g. sign here\n"Document header\ncommittee signature"'
        )
        when_grid.addWidget(_cond_label("cond_label_string_variants", "PDF text variants:"), _row, 0, Qt.AlignmentFlag.AlignTop)
        when_grid.addWidget(self._tm_cond_string_variants, _row, 1)
        when_grid.addWidget(_cond_hint("cond_hint_string_variants", "Text searched inside the PDF, one per line. Also becomes the target for relative placement."), _row, 2, Qt.AlignmentFlag.AlignTop)
        _row += 1

        match_logic = QLabel(tr("cond_match_logic_hint"))
        if match_logic.text() == "cond_match_logic_hint":
            match_logic.setText(
                "If both filename and PDF text are filled, both must match. "
                "Leave one field empty to ignore it."
            )
        match_logic.setObjectName("settingsHint")
        match_logic.setWordWrap(True)
        when_grid.addWidget(match_logic, _row, 1, 1, 2)
        _row += 1

        self._tm_cond_validation_label = QLabel(tr("cond_validation_missing_match"))
        if self._tm_cond_validation_label.text() == "cond_validation_missing_match":
            self._tm_cond_validation_label.setText(
                "Add at least one filename or PDF text variant. The condition name is only a label."
            )
        self._tm_cond_validation_label.setWordWrap(True)
        self._tm_cond_validation_label.setStyleSheet(
            f"color: {_c['warning-600']}; background: {_c['warning-50']}; "
            f"border: 1px solid {_c['warning-500']}; border-radius: {RADIUS['sm']}px; "
            f"padding: 6px 8px; font-size: 12px;"
        )
        self._tm_cond_validation_label.setVisible(False)
        when_grid.addWidget(self._tm_cond_validation_label, _row, 1, 1, 2)
        self._tm_cond_name_variants.textChanged.connect(self._tm_update_cond_validation)
        self._tm_cond_string_variants.textChanged.connect(self._tm_update_cond_validation)
        detail_layout.addWidget(when_box)

        then_box, then_grid = _cond_section("cond_section_then", "Then")
        _row = 0

        self._tm_cond_action = QComboBox()
        self._tm_cond_action.addItem(tr("cond_action_sign"), "sign")
        self._tm_cond_action.addItem(tr("cond_action_skip"), "skip")
        self._tm_cond_action.currentIndexChanged.connect(self._tm_on_cond_action_changed)
        then_grid.addWidget(_cond_label("cond_detail_action", "Action:"), _row, 0)
        then_grid.addWidget(self._tm_cond_action, _row, 1)
        then_grid.addWidget(_cond_hint("cond_hint_action", "Sign applies this override. Skip leaves matching files unsigned."), _row, 2)
        _row += 1

        self._tm_cond_stamp = QComboBox()
        self._tm_cond_stamp.addItem(tr("cond_inherit"), "")
        then_grid.addWidget(_cond_label("cond_label_stamp", "Stamp:"), _row, 0)
        then_grid.addWidget(self._tm_cond_stamp, _row, 1)
        then_grid.addWidget(_cond_hint("cond_hint_stamp", "Inherit uses the base template stamp."), _row, 2)
        _row += 1

        self._tm_cond_placement = QComboBox()
        self._tm_cond_placement.addItem(tr("cond_inherit"), "inherit")
        self._tm_cond_placement.addItem(tr("template_auto_detect_tip"), "auto_detect")
        self._tm_cond_placement.addItem(tr("tmpl_fixed_placement"), "fixed")
        self._tm_cond_placement.currentIndexChanged.connect(self._tm_on_cond_placement_changed)
        then_grid.addWidget(_cond_label("cond_label_placement", "Placement mode:"), _row, 0)
        then_grid.addWidget(self._tm_cond_placement, _row, 1)
        then_grid.addWidget(_cond_hint("cond_hint_placement", "Choose whether this condition inherits, searches relative to PDF text, or uses fixed placement."), _row, 2)
        _row += 1

        self._tm_cond_scale = QDoubleSpinBox()
        self._tm_cond_scale.setRange(0.0, 3.0)
        self._tm_cond_scale.setDecimals(2)
        self._tm_cond_scale.setSingleStep(0.1)
        self._tm_cond_scale.setSpecialValueText(tr("cond_inherit"))
        then_grid.addWidget(_cond_label("cond_label_scale", "Scale:"), _row, 0)
        then_grid.addWidget(self._tm_cond_scale, _row, 1)
        then_grid.addWidget(_cond_hint("cond_hint_scale", "0.00 inherits the base template scale."), _row, 2)
        _row += 1

        self._tm_cond_page = QComboBox()
        self._tm_cond_page.addItem(tr("cond_inherit"), "")
        for val, label in [
            ("all", tr("template_all_pages")),
            ("first", tr("template_first_page")),
            ("last", tr("template_last_page")),
            ("text_pages", tr("template_text_pages")),
            ("best_match", tr("template_best_match") if tr("template_best_match") != "template_best_match" else "Best matching page"),
        ]:
            self._tm_cond_page.addItem(label, val)
        then_grid.addWidget(_cond_label("cond_label_pages", "Pages:"), _row, 0)
        then_grid.addWidget(self._tm_cond_page, _row, 1)
        then_grid.addWidget(_cond_hint("cond_hint_pages", "Use pages with relevant text or best matching page for noisy scanned documents."), _row, 2)
        detail_layout.addWidget(then_box)

        self._tm_cond_auto_box, auto_grid = _cond_section("cond_section_auto", "Relative to PDF text")
        _row = 0
        self._tm_cond_side = QComboBox()
        self._tm_cond_side.addItem(tr("cond_inherit"), "")
        for val, label in [
            ("right", tr("template_side_right")),
            ("left", tr("template_side_left")),
            ("top", tr("template_side_top")),
            ("bottom", tr("template_side_bottom")),
        ]:
            self._tm_cond_side.addItem(label, val)
        auto_grid.addWidget(_cond_label("cond_label_side", "Side:"), _row, 0)
        auto_grid.addWidget(self._tm_cond_side, _row, 1)
        auto_grid.addWidget(_cond_hint("cond_hint_side", "Where the stamp is placed relative to found text."), _row, 2)
        _row += 1

        offset_cond_w = QWidget()
        offset_cond_row = QHBoxLayout(offset_cond_w)
        offset_cond_row.setContentsMargins(0, 0, 0, 0)
        offset_cond_row.setSpacing(SPACING["space-2"])
        offset_cond_row.addWidget(QLabel("X:"))
        self._tm_cond_offset_x = QDoubleSpinBox()
        self._tm_cond_offset_x.setRange(-7.0, 7.0)
        self._tm_cond_offset_x.setDecimals(2)
        self._tm_cond_offset_x.setSingleStep(0.1)
        self._tm_cond_offset_x.setSuffix(" cm")
        offset_cond_row.addWidget(self._tm_cond_offset_x)
        offset_cond_row.addWidget(QLabel("Y:"))
        self._tm_cond_offset_y = QDoubleSpinBox()
        self._tm_cond_offset_y.setRange(-7.0, 7.0)
        self._tm_cond_offset_y.setDecimals(2)
        self._tm_cond_offset_y.setSingleStep(0.1)
        self._tm_cond_offset_y.setSuffix(" cm")
        offset_cond_row.addWidget(self._tm_cond_offset_y)
        offset_cond_row.addStretch()
        auto_grid.addWidget(_cond_label("cond_label_offset", "Offset:"), _row, 0)
        auto_grid.addWidget(offset_cond_w, _row, 1)
        auto_grid.addWidget(_cond_hint("cond_hint_offset", "Additional offset from the detected text position."), _row, 2)
        detail_layout.addWidget(self._tm_cond_auto_box)

        self._tm_cond_fixed_box, fixed_grid = _cond_section("cond_section_fixed", "Fixed position")
        _row = 0
        self._tm_cond_anchor = QComboBox()
        self._tm_cond_anchor.addItem(tr("cond_inherit"), "")
        for val, label in [
            ("top-left", tr("template_anchor_tl")),
            ("top-center", tr("template_anchor_tc")),
            ("top-right", tr("template_anchor_tr")),
            ("center-left", tr("template_anchor_cl")),
            ("center", tr("template_anchor_center")),
            ("center-right", tr("template_anchor_cr")),
            ("bottom-left", tr("template_anchor_bl")),
            ("bottom-center", tr("template_anchor_bc")),
            ("bottom-right", tr("template_anchor_br")),
        ]:
            self._tm_cond_anchor.addItem(label, val)
        fixed_grid.addWidget(_cond_label("cond_label_anchor", "Anchor:"), _row, 0)
        fixed_grid.addWidget(self._tm_cond_anchor, _row, 1)
        fixed_grid.addWidget(_cond_hint("cond_hint_anchor", "Reference point on the page for fixed placement."), _row, 2)
        _row += 1

        margins_cond_w = QWidget()
        margins_cond_row = QHBoxLayout(margins_cond_w)
        margins_cond_row.setContentsMargins(0, 0, 0, 0)
        margins_cond_row.setSpacing(SPACING["space-2"])
        margins_cond_row.addWidget(QLabel("X:"))
        self._tm_cond_margin_x = QDoubleSpinBox()
        self._tm_cond_margin_x.setRange(0, 15.0)
        self._tm_cond_margin_x.setDecimals(2)
        self._tm_cond_margin_x.setSingleStep(0.1)
        self._tm_cond_margin_x.setSuffix(" cm")
        margins_cond_row.addWidget(self._tm_cond_margin_x)
        margins_cond_row.addWidget(QLabel("Y:"))
        self._tm_cond_margin_y = QDoubleSpinBox()
        self._tm_cond_margin_y.setRange(0, 15.0)
        self._tm_cond_margin_y.setDecimals(2)
        self._tm_cond_margin_y.setSingleStep(0.1)
        self._tm_cond_margin_y.setSuffix(" cm")
        margins_cond_row.addWidget(self._tm_cond_margin_y)
        margins_cond_row.addStretch()
        fixed_grid.addWidget(_cond_label("cond_label_margins", "Margins:"), _row, 0)
        fixed_grid.addWidget(margins_cond_w, _row, 1)
        fixed_grid.addWidget(_cond_hint("cond_hint_margins", "Distance from the selected anchor."), _row, 2)
        detail_layout.addWidget(self._tm_cond_fixed_box)

        detail_layout.addStretch()
        self._tm_cond_detail.setVisible(False)
        self._tm_cond_detail_scroll = _QScrollArea()
        self._tm_cond_detail_scroll.setWidgetResizable(True)
        self._tm_cond_detail_scroll.setFrameShape(_QScrollArea.Shape.NoFrame)
        self._tm_cond_detail_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._tm_cond_detail_scroll.setWidget(self._tm_cond_detail)
        self._tm_cond_detail_scroll.setVisible(False)
        cond_right_lay.addWidget(self._tm_cond_detail_scroll, 1)

        cond_body.addWidget(cond_left)
        cond_body.addWidget(cond_right, 1)
        tab4_layout.addLayout(cond_body, 1)

        self._tm_cond_tab = tab4
        self._tm_tabs.addTab(tab4, tr("tmpl_tab_conditional"))

        # ── Save button inside editor header (add to the editor_header row) ──
        self._tm_save_btn = QPushButton(tr("btn_save") if tr("btn_save") != "btn_save" else "Save")
        self._tm_save_btn.setFixedHeight(34)
        self._tm_save_btn.setStyleSheet(_primary_btn_qss)
        self._tm_save_btn.setProperty("signpdf_button_role", "primary")
        self._tm_save_btn.clicked.connect(self._tm_save_template)
        # Insert save button before Duplicate in the header
        editor_header.insertWidget(2, self._tm_save_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        editor_layout.addWidget(self._tm_tabs, 1)

        self._tm_stack.addWidget(editor_w)

        editor_card_lay.addWidget(self._tm_stack, 1)

        tab_layout.addWidget(editor_card, 1)

        # Internal state
        self._tm_current_tid = ""  # template id being edited
        self._tm_loading = False   # prevent save during load

        return tab

    # ── TAB 2: SETTINGS ─────────────────────────────────────────────────────

    def _build_settings_tab(self):
        """Build redesigned settings tab with Card layout and SegmentedControls."""
        from PySide6.QtWidgets import QScrollArea as _QScrollArea
        _dark = self.settings.theme == "dark"
        c = get_colors(_dark)
        sp = SPACING
        r = RADIUS

        scroll = _QScrollArea()
        scroll.setObjectName("SettingsScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(_QScrollArea.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea#SettingsScroll { background: transparent; border: none; }")

        # Outer wrapper to center content
        outer = QWidget()
        outer.setObjectName("SettingsTab")
        outer.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        outer.setStyleSheet(self._secondary_tab_background_qss("SettingsTab"))
        outer_lay = QHBoxLayout(outer)
        outer_lay.setContentsMargins(sp["space-3"], sp["space-3"], sp["space-3"], sp["space-3"])
        outer_lay.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        container = QWidget()
        container.setMaximumWidth(max(LAYOUT["max_settings_width"], 980))
        container.setMinimumWidth(400)

        card = self._st_card = Card("", parent=container, dark=_dark)
        card_lay = card.content_layout
        card_lay.setSpacing(0)
        card_lay.setContentsMargins(sp["space-5"], sp["space-5"], sp["space-5"], sp["space-5"])

        # ── Style helpers ────────────────────────────────────────
        _section_title_qss = (
            f"font-size: 13px; font-weight: 600; color: {c['text-primary']}; "
            f"padding-bottom: {sp['space-2']}px; "
        )
        _label_qss = f"font-size: 13px; font-weight: 500; color: {c['text-primary']};"
        _hint_qss = f"font-size: 12px; font-weight: 400; color: {c['text-tertiary']};"
        _input_qss = (
            f"QLineEdit {{ height: 36px; padding: 0 12px; "
            f"border: 1px solid {c['border-default']}; border-radius: {r['sm']}px; "
            f"font-size: 13px; background: {c['surface-primary']}; color: {c['text-primary']}; }}"
            f"QLineEdit:focus {{ border-color: {c['primary-500']}; }}"
        )
        _ghost_btn_qss = (
            f"QPushButton {{ background: {c['ghost-button-bg']}; color: {c['ghost-button-text']}; "
            f"border: 1px solid {c['ghost-button-border']}; border-radius: {r['sm']}px; "
            f"padding: 0 12px; font-size: 12px; font-weight: 500; "
            f"min-height: {BTN_H_SECONDARY - 2}px; max-height: {BTN_H_SECONDARY - 2}px; }}"
            f"QPushButton:hover {{ background: {c['ghost-button-hover']}; color: {c['ghost-button-text']}; }}"
        )
        _compact_ghost_btn_qss = (
            f"QPushButton {{ background: {c['ghost-button-bg']}; color: {c['ghost-button-text']}; "
            f"border: 1px solid {c['ghost-button-border']}; border-radius: {r['sm']}px; "
            f"padding: 0 12px; font-size: 12px; font-weight: 500; "
            f"min-height: {BTN_H_SECONDARY - 2}px; max-height: {BTN_H_SECONDARY - 2}px; }}"
            f"QPushButton:hover {{ background: {c['ghost-button-hover']}; color: {c['ghost-button-text']}; }}"
        )
        _divider_qss = f"background: {c['border-subtle']}; border: none; max-height: 1px; min-height: 1px;"

        _toggle_qss = checkbox_qss(dark=_dark)

        def _section_title(icon_text, title_text):
            """Create a section title with icon + text + bottom border."""
            container_w = QWidget()
            lay = QVBoxLayout(container_w)
            lay.setContentsMargins(0, sp["space-4"], 0, 0)
            lay.setSpacing(0)
            lbl = QLabel(f"{icon_text}  {title_text}" if icon_text else title_text)
            lbl.setStyleSheet(_section_title_qss)
            lay.addWidget(lbl)
            sep = QFrame()
            sep.setFrameShape(QFrame.Shape.HLine)
            sep.setStyleSheet(_divider_qss)
            lay.addWidget(sep)
            lay.addSpacing(sp["space-4"])
            return container_w

        def _settings_row(label_text, hint_text=None, control_widget=None, control_layout=None):
            """Create a settings row: label (160px) + control."""
            row = QHBoxLayout()
            row.setSpacing(sp["space-4"])
            row.setContentsMargins(0, 0, 0, sp["space-4"])
            # Label column
            label_col = QVBoxLayout()
            label_col.setSpacing(2)
            lbl = QLabel(label_text)
            lbl.setStyleSheet(_label_qss)
            lbl.setMinimumWidth(160)
            lbl.setMaximumWidth(160)
            label_col.addWidget(lbl)
            if hint_text:
                hlbl = QLabel(hint_text)
                hlbl.setStyleSheet(_hint_qss)
                hlbl.setWordWrap(True)
                label_col.addWidget(hlbl)
            label_col.addStretch()
            label_w = QWidget()
            label_w.setLayout(label_col)
            label_w.setFixedWidth(168)
            row.addWidget(label_w, 0, Qt.AlignmentFlag.AlignTop)
            # Control column
            if control_widget:
                row.addWidget(control_widget, 1)
            elif control_layout:
                row.addLayout(control_layout, 1)
            else:
                row.addStretch(1)
            return row

        def _divider():
            sep = QFrame()
            sep.setFrameShape(QFrame.Shape.HLine)
            sep.setStyleSheet(_divider_qss)
            return sep

        # ── General ──────────────────────────────────────────────
        card_lay.addWidget(_section_title("\u2699", tr("settings_tab_general")))

        # Theme: SegmentedControl
        self._st_theme_seg = SegmentedControl(
            [tr("settings_theme_light"), tr("settings_theme_dark")],
            dark=_dark,
        )
        _theme_idx = 1 if self.settings.theme == "dark" else 0
        self._st_theme_seg.set_current(_theme_idx)
        self._st_theme_seg.current_changed.connect(self._on_settings_theme_seg_changed)
        # Keep legacy combo reference for _save_settings_from_tab compatibility
        self._st_theme_combo = QComboBox(container)
        self._st_theme_combo.addItem(tr("settings_theme_light"), "light")
        self._st_theme_combo.addItem(tr("settings_theme_dark"), "dark")
        self._st_theme_combo.setCurrentIndex(_theme_idx)
        self._st_theme_combo.setVisible(False)

        # Appearance customization
        card_lay.addWidget(_section_title("\U0001f3a8", "Appearance customization"))

        appearance_note = QLabel(
            "These controls change the SignPDF interface only. They do not change the stamp content placed on PDFs."
        )
        appearance_note.setWordWrap(True)
        appearance_note.setStyleSheet(_hint_qss)
        card_lay.addWidget(appearance_note)
        card_lay.addSpacing(sp["space-3"])

        self._st_appearance_theme_combo = QComboBox()
        self._st_appearance_theme_combo.addItem(tr("settings_theme_light"), "light")
        self._st_appearance_theme_combo.addItem(tr("settings_theme_dark"), "dark")
        self._st_appearance_theme_combo.setCurrentIndex(_theme_idx)
        self._st_appearance_theme_key = self._st_appearance_theme_combo.currentData() or "light"
        self._st_appearance_theme_combo.currentIndexChanged.connect(self._st_on_appearance_theme_changed)

        def _appearance_inline_control(title_text, hint_text, widget):
            box = QWidget()
            lay = QVBoxLayout(box)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(2)
            title = QLabel(title_text)
            title.setStyleSheet(_label_qss)
            title.setFixedHeight(22)
            hint_lbl = QLabel(hint_text)
            hint_lbl.setWordWrap(True)
            hint_lbl.setStyleSheet(_hint_qss)
            hint_lbl.setFixedHeight(42)
            lay.addWidget(title)
            lay.addWidget(widget)
            lay.addWidget(hint_lbl)
            return box

        appearance_mode_row = QHBoxLayout()
        appearance_mode_row.setSpacing(sp["space-4"])
        self._st_theme_seg.setFixedHeight(38)
        self._st_appearance_theme_combo.setFixedHeight(38)
        appearance_mode_row.addWidget(_appearance_inline_control(
            "Theme",
            "Application appearance.",
            self._st_theme_seg,
        ), 1)
        appearance_mode_row.addWidget(_appearance_inline_control(
            "Color set",
            "Choose whether color changes apply to Light mode or Dark mode.",
            self._st_appearance_theme_combo,
        ), 1)
        card_lay.addLayout(_settings_row(
            "Appearance mode",
            None,
            control_layout=appearance_mode_row,
        ))

        self._st_app_icon_preview = QLabel()
        self._st_app_icon_preview.setFixedSize(38, 38)
        self._st_app_icon_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._st_app_icon_preview.setStyleSheet("background: transparent; border: none;")
        self._st_app_icon_color_combo = QComboBox()
        for color_key, label_text, _hex_color in ICON_COLOR_CHOICES:
            self._st_app_icon_color_combo.addItem(
                QIcon(app_icon_path(color=color_key)), label_text, color_key
            )
        _icon_color = normalize_app_icon_color(getattr(self.settings, "app_icon_color", "blue"))
        _icon_idx = self._st_app_icon_color_combo.findData(_icon_color)
        self._st_app_icon_color_combo.setCurrentIndex(_icon_idx if _icon_idx >= 0 else 0)
        self._st_app_icon_color_combo.setFixedHeight(38)
        self._st_app_icon_color_combo.setMaximumWidth(260)
        self._st_app_icon_color_combo.currentIndexChanged.connect(self._st_update_app_icon_preview)
        icon_color_row = QHBoxLayout()
        icon_color_row.setSpacing(sp["space-2"])
        icon_color_row.addWidget(self._st_app_icon_preview)
        icon_color_row.addWidget(self._st_app_icon_color_combo)
        icon_color_row.addStretch(1)

        self._st_ui_color_edits = {}
        self._st_ui_color_buttons = {}
        color_grid = QGridLayout()
        color_grid.setHorizontalSpacing(sp["space-4"])
        color_grid.setVerticalSpacing(sp["space-3"])
        appearance_tokens = [
            ("surface-primary", "Window background", "Main window, dialogs, and page background."),
            ("surface-secondary", "Panel background", "Cards, side panels, and grouped sections."),
            ("surface-tertiary", "Raised area", "Toolbars, selected rows, and nested panels."),
            ("text-primary", "Main text", "Headings, labels, and document-facing content."),
            ("text-secondary", "Muted text", "Hints, descriptions, and secondary labels."),
            ("border-default", "Borders", "Input outlines, boxes, separators, and frames."),
            ("primary-500", "Active controls", "Main buttons, selected tabs, focus rings, status badges, and secondary-button tint."),
            ("accent-cta", "Sign action", "The prominent Sign PDF action button."),
            ("success-500", "Success status", "Connected, ready, verified, and completed states."),
            ("warning-500", "Warning status", "Needs setup, fallback, and caution states."),
            ("error-500", "Delete controls", "Delete, remove, clear, and error actions."),
        ]
        for idx, (token, label_text, help_text) in enumerate(appearance_tokens):
            row = idx // 2
            col = (idx % 2) * 3
            label_box = QWidget()
            label_lay = QVBoxLayout(label_box)
            label_lay.setContentsMargins(0, 0, 0, 0)
            label_lay.setSpacing(1)
            lbl = QLabel(label_text)
            lbl.setStyleSheet(_label_qss)
            hint = QLabel(help_text)
            hint.setWordWrap(True)
            hint.setStyleSheet(_hint_qss)
            label_lay.addWidget(lbl)
            label_lay.addWidget(hint)
            edit = QLineEdit()
            edit.setMaxLength(7)
            edit.setFixedWidth(90)
            edit.setStyleSheet(_input_qss)
            edit.setToolTip(f"{label_text}: {help_text}")
            swatch = QPushButton("")
            swatch.setFixedSize(32, 28)
            swatch.setToolTip(f"Pick color for {label_text.lower()}")
            swatch.clicked.connect(lambda checked=False, t=token: self._st_pick_ui_color(t))
            edit.textChanged.connect(lambda text, t=token: self._st_update_appearance_color_swatch(t))
            self._st_ui_color_edits[token] = edit
            self._st_ui_color_buttons[token] = swatch
            color_grid.addWidget(label_box, row, col)
            color_grid.addWidget(edit, row, col + 1)
            color_grid.addWidget(swatch, row, col + 2)
        app_icon_label_box = QWidget()
        app_icon_label_lay = QVBoxLayout(app_icon_label_box)
        app_icon_label_lay.setContentsMargins(0, 0, 0, 0)
        app_icon_label_lay.setSpacing(1)
        app_icon_lbl = QLabel("App icon")
        app_icon_lbl.setStyleSheet(_label_qss)
        app_icon_hint = QLabel("Changes the SignPDF window and Dock icon color.")
        app_icon_hint.setWordWrap(True)
        app_icon_hint.setStyleSheet(_hint_qss)
        app_icon_label_lay.addWidget(app_icon_lbl)
        app_icon_label_lay.addWidget(app_icon_hint)
        app_icon_control_w = QWidget()
        app_icon_control_w.setLayout(icon_color_row)
        color_grid.addWidget(app_icon_label_box, 5, 3)
        color_grid.addWidget(app_icon_control_w, 5, 4, 1, 2)
        card_lay.addLayout(_settings_row(
            "Colors", "Use #RRGGBB values. The square opens a color picker.",
            control_layout=color_grid))
        self._st_update_app_icon_preview()

        font_row = QHBoxLayout()
        font_row.setSpacing(sp["space-2"])
        self._st_ui_default_font_check = QCheckBox("Default")
        self._st_ui_default_font_check.setChecked(not bool(getattr(self.settings, "ui_font_family", "")))
        self._st_ui_default_font_check.setStyleSheet(_toggle_qss)
        self._st_ui_font_combo = QFontComboBox()
        chosen_font = getattr(self.settings, "ui_font_family", "") or QApplication.font().family()
        self._st_ui_font_combo.setCurrentFont(QFont(chosen_font))
        self._st_ui_font_combo.setEnabled(not self._st_ui_default_font_check.isChecked())
        self._st_ui_default_font_check.toggled.connect(
            lambda checked: self._st_ui_font_combo.setEnabled(not checked)
        )
        self._st_ui_default_font_check.setToolTip("Use the built-in SignPDF font stack.")
        self._st_ui_font_combo.setToolTip("Choose the font used by the application interface.")
        self._st_ui_default_font_check.setMinimumWidth(150)
        self._st_ui_default_font_check.setSizePolicy(
            QSizePolicy.Policy.Fixed,
            QSizePolicy.Policy.Fixed,
        )
        self._st_ui_font_combo.setMinimumWidth(280)
        font_row.addWidget(self._st_ui_default_font_check)
        font_row.addWidget(self._st_ui_font_combo, 1)
        card_lay.addLayout(_settings_row(
            "UI font", "Changes text in menus, labels, buttons, fields, and tables.",
            control_layout=font_row))

        size_row = QHBoxLayout()
        size_row.setSpacing(sp["space-4"])

        def _appearance_control(title_text, hint_text, widget):
            box = QWidget()
            box.setFixedWidth(170)
            lay = QVBoxLayout(box)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(2)
            title = QLabel(title_text)
            title.setStyleSheet(_label_qss)
            hint_lbl = QLabel(hint_text)
            hint_lbl.setWordWrap(True)
            hint_lbl.setStyleSheet(_hint_qss)
            lay.addWidget(title)
            lay.addWidget(widget)
            lay.addWidget(hint_lbl)
            return box

        self._st_ui_font_size_delta_spin = QSpinBox()
        self._st_ui_font_size_delta_spin.setRange(-3, 4)
        self._st_ui_font_size_delta_spin.setSuffix(" px")
        self._st_ui_font_size_delta_spin.setValue(int(getattr(self.settings, "ui_font_size_delta", 0)))
        self._st_ui_font_size_delta_spin.setToolTip("Adds or subtracts pixels from the base UI font sizes.")
        self._st_ui_font_size_delta_spin.setFixedWidth(170)
        self._st_ui_spacing_scale_spin = QDoubleSpinBox()
        self._st_ui_spacing_scale_spin.setRange(0.75, 1.50)
        self._st_ui_spacing_scale_spin.setSingleStep(0.05)
        self._st_ui_spacing_scale_spin.setDecimals(2)
        self._st_ui_spacing_scale_spin.setSuffix(" x")
        self._st_ui_spacing_scale_spin.setValue(float(getattr(self.settings, "ui_spacing_scale", 1.0)))
        self._st_ui_spacing_scale_spin.setToolTip("Scales gaps, margins, and padding generated from design tokens.")
        self._st_ui_spacing_scale_spin.setFixedWidth(170)
        self._st_ui_radius_scale_spin = QDoubleSpinBox()
        self._st_ui_radius_scale_spin.setRange(0.50, 1.80)
        self._st_ui_radius_scale_spin.setSingleStep(0.05)
        self._st_ui_radius_scale_spin.setDecimals(2)
        self._st_ui_radius_scale_spin.setSuffix(" x")
        self._st_ui_radius_scale_spin.setValue(float(getattr(self.settings, "ui_radius_scale", 1.0)))
        self._st_ui_radius_scale_spin.setToolTip("Scales rounded corners on buttons, fields, cards, and panels.")
        self._st_ui_radius_scale_spin.setFixedWidth(170)
        size_row.addWidget(_appearance_control(
            "Font size offset", "Negative = smaller text, positive = larger text.",
            self._st_ui_font_size_delta_spin,
        ))
        size_row.addWidget(_appearance_control(
            "Spacing scale", "Controls density: 0.75 compact, 1.50 more airy.",
            self._st_ui_spacing_scale_spin,
        ))
        size_row.addWidget(_appearance_control(
            "Corner radius scale", "Controls how square or rounded the interface feels.",
            self._st_ui_radius_scale_spin,
        ))
        size_row.addStretch(1)
        card_lay.addLayout(_settings_row(
            "Layout scale", "Adjusts interface density and rounded corners.",
            control_layout=size_row,
        ))

        appearance_btns = QHBoxLayout()
        appearance_btns.setSpacing(sp["space-2"])
        btn_apply_appearance = QPushButton("Apply appearance")
        self._mark_button_role(btn_apply_appearance, "ghost")
        btn_apply_appearance.clicked.connect(self._st_apply_appearance_from_tab)
        btn_reset_appearance = QPushButton("Reset appearance")
        self._mark_button_role(btn_reset_appearance, "ghost")
        btn_reset_appearance.clicked.connect(self._st_reset_appearance_from_tab)
        appearance_btns.addWidget(btn_apply_appearance)
        appearance_btns.addWidget(btn_reset_appearance)
        appearance_btns.addStretch(1)
        card_lay.addLayout(_settings_row("", "Spacing changes are fully applied after restart.",
                                         control_layout=appearance_btns))
        self._st_load_appearance_color_values()

        # Language: removed — English only
        self._st_lang_combo = QComboBox(container)
        self._st_lang_combo.addItem("English", "en")
        self._st_lang_combo.setVisible(False)

        card_lay.addWidget(_divider())

        # ── Digital Signing ──────────────────────────────────────
        card_lay.addWidget(_section_title("\U0001f511", tr("settings_tab_signing")))

        digital_grid = QGridLayout()
        digital_grid.setContentsMargins(0, 0, 0, 0)
        digital_grid.setHorizontalSpacing(sp["space-5"])
        digital_grid.setVerticalSpacing(0)
        digital_grid.setColumnStretch(0, 1)
        digital_grid.setColumnStretch(1, 1)

        def _add_digital_setting(row_idx, col_idx, settings_layout):
            row_w = QWidget()
            row_w.setLayout(settings_layout)
            row_w.setSizePolicy(
                QSizePolicy.Policy.Expanding,
                QSizePolicy.Policy.Maximum,
            )
            digital_grid.addWidget(row_w, row_idx, col_idx)

        # PKCS#11 Library
        self._st_pkcs11_lib_edit = QLineEdit(self.settings.pkcs11_lib)
        self._st_pkcs11_lib_edit.setPlaceholderText("/usr/lib/libeToken.so")
        self._st_pkcs11_lib_edit.setStyleSheet(_input_qss)
        pkcs_row = QHBoxLayout()
        pkcs_row.setSpacing(sp["space-2"])
        pkcs_row.addWidget(self._st_pkcs11_lib_edit, 1)
        btn_browse_lib = QPushButton(tr("btn_select"))
        self._mark_button_role(btn_browse_lib, "ghost")
        btn_browse_lib.clicked.connect(self._settings_browse_pkcs11)
        pkcs_row.addWidget(btn_browse_lib)
        btn_setup_token = QPushButton("Token setup")
        self._mark_button_role(btn_setup_token, "ghost")
        btn_setup_token.clicked.connect(self._settings_open_pkcs11_setup)
        pkcs_row.addWidget(btn_setup_token)
        _add_digital_setting(0, 0, _settings_row(
            tr("settings_pkcs11_lib_label"), None, control_layout=pkcs_row))

        # Slot Number
        self._st_slot_spin = QSpinBox()
        self._st_slot_spin.setRange(0, 10)
        self._st_slot_spin.setValue(self.settings.pkcs11_slot)
        self._st_slot_spin.setFixedWidth(70)
        self._st_slot_spin.setFixedHeight(36)
        _add_digital_setting(0, 1, _settings_row(tr("settings_slot"), None, self._st_slot_spin))

        pkcs_cert_row = QHBoxLayout()
        pkcs_cert_row.setSpacing(sp["space-2"])
        self._st_pkcs11_cert_label_edit = QLineEdit(getattr(self.settings, "pkcs11_cert_label", ""))
        self._st_pkcs11_cert_label_edit.setPlaceholderText(tr("pkcs11_cert_label_placeholder"))
        self._st_pkcs11_cert_label_edit.setStyleSheet(_input_qss)
        pkcs_cert_row.addWidget(self._st_pkcs11_cert_label_edit, 1)
        self._st_pkcs11_key_label_edit = QLineEdit(getattr(self.settings, "pkcs11_key_label", ""))
        self._st_pkcs11_key_label_edit.setPlaceholderText(tr("pkcs11_key_label_placeholder"))
        self._st_pkcs11_key_label_edit.setStyleSheet(_input_qss)
        pkcs_cert_row.addWidget(self._st_pkcs11_key_label_edit, 1)
        btn_select_pkcs_cert = QPushButton(tr("pkcs11_cert_select_btn"))
        self._mark_button_role(btn_select_pkcs_cert, "ghost")
        btn_select_pkcs_cert.clicked.connect(self._select_pkcs11_certificate)
        pkcs_cert_row.addWidget(btn_select_pkcs_cert)
        _add_digital_setting(1, 0, _settings_row(
            tr("pkcs11_cert_selection_label"),
            tr("pkcs11_cert_selection_hint"),
            control_layout=pkcs_cert_row,
        ))

        pkcs_id_row = QHBoxLayout()
        pkcs_id_row.setSpacing(sp["space-2"])
        self._st_pkcs11_cert_id_edit = QLineEdit(getattr(self.settings, "pkcs11_cert_id_hex", ""))
        self._st_pkcs11_cert_id_edit.setPlaceholderText(tr("pkcs11_cert_id_placeholder"))
        self._st_pkcs11_cert_id_edit.setStyleSheet(_input_qss)
        pkcs_id_row.addWidget(self._st_pkcs11_cert_id_edit, 1)
        self._st_pkcs11_key_id_edit = QLineEdit(getattr(self.settings, "pkcs11_key_id_hex", ""))
        self._st_pkcs11_key_id_edit.setPlaceholderText(tr("pkcs11_key_id_placeholder"))
        self._st_pkcs11_key_id_edit.setStyleSheet(_input_qss)
        pkcs_id_row.addWidget(self._st_pkcs11_key_id_edit, 1)
        self._st_pkcs11_token_label_edit = QLineEdit(getattr(self.settings, "pkcs11_token_label", ""))
        self._st_pkcs11_token_label_edit.setPlaceholderText(tr("pkcs11_token_label_placeholder"))
        self._st_pkcs11_token_label_edit.setStyleSheet(_input_qss)
        pkcs_id_row.addWidget(self._st_pkcs11_token_label_edit, 1)
        _add_digital_setting(1, 1, _settings_row(
            tr("pkcs11_cert_ids_label"),
            tr("pkcs11_cert_ids_hint"),
            control_layout=pkcs_id_row,
        ))

        # TSA URL
        self._st_tsa_edit = QLineEdit(self.settings.tsa_url)
        self._st_tsa_edit.setPlaceholderText("http://timestamp.digicert.com")
        self._st_tsa_edit.setStyleSheet(_input_qss)
        _add_digital_setting(2, 0, _settings_row(
            tr("settings_tsa"), tr("settings_tsa_hint"), self._st_tsa_edit))

        # TSA URLs list
        tsa_urls_row = QHBoxLayout()
        tsa_urls_row.setSpacing(sp["space-2"])
        self._st_tsa_urls_edit = QTextEdit()
        self._st_tsa_urls_edit.setMaximumHeight(56)
        self._st_tsa_urls_edit.setPlainText("\n".join(self.settings.tsa_urls))
        self._st_tsa_urls_edit.setPlaceholderText("http://timestamp.digicert.com")
        self._st_tsa_urls_edit.setToolTip(tr("settings_tsa_urls_tip"))
        self._st_tsa_urls_edit.setStyleSheet(
            f"QTextEdit {{ border: 1px solid {c['border-default']}; "
            f"border-radius: {r['sm']}px; font-size: 13px; padding: 4px 8px; "
            f"background: {c['surface-primary']}; color: {c['text-primary']}; }}"
        )
        tsa_urls_row.addWidget(self._st_tsa_urls_edit, 1)
        btn_add_tsa_url = QPushButton(tr("settings_tsa_add_url"))
        btn_add_tsa_url.setFixedHeight(36)
        self._mark_button_role(btn_add_tsa_url, "ghost")
        btn_add_tsa_url.clicked.connect(self._settings_add_tsa_url)
        tsa_urls_row.addWidget(btn_add_tsa_url, 0, Qt.AlignmentFlag.AlignTop)
        _add_digital_setting(2, 1, _settings_row(
            tr("settings_tsa_urls"),
            tr("settings_tsa_urls_hint"),
            control_layout=tsa_urls_row,
        ))

        # Trust store
        trust_store_row = QHBoxLayout()
        trust_store_row.setSpacing(sp["space-2"])
        self._st_trust_store_edit = QTextEdit()
        self._st_trust_store_edit.setMaximumHeight(68)
        self._st_trust_store_edit.setPlainText("\n".join(self.settings.trust_store_paths))
        self._st_trust_store_edit.setPlaceholderText("/path/to/root-ca.pem")
        self._st_trust_store_edit.setToolTip(tr("settings_trust_store_tip"))
        self._st_trust_store_edit.setStyleSheet(
            f"QTextEdit {{ border: 1px solid {c['border-default']}; "
            f"border-radius: {r['sm']}px; font-size: 13px; padding: 4px 8px; "
            f"background: {c['surface-primary']}; color: {c['text-primary']}; }}"
        )
        trust_store_row.addWidget(self._st_trust_store_edit, 1)
        btn_add_trusted_ca = QPushButton(tr("settings_trust_store_add"))
        btn_add_trusted_ca.setFixedHeight(36)
        self._mark_button_role(btn_add_trusted_ca, "ghost")
        btn_add_trusted_ca.clicked.connect(self._settings_add_trust_store_paths)
        trust_store_row.addWidget(btn_add_trusted_ca, 0, Qt.AlignmentFlag.AlignTop)
        _add_digital_setting(3, 0, _settings_row(
            tr("settings_trust_store"),
            tr("settings_trust_store_hint"),
            control_layout=trust_store_row,
        ))

        # Auto mode source priority
        self._st_auto_signing_preference_combo = QComboBox()
        self._st_auto_signing_preference_combo.setToolTip(tr("settings_auto_signing_preference_tip"))
        for label_key, value in [
            ("auto_pref_token_first", "token_first"),
            ("auto_pref_p12_first", "p12_first"),
        ]:
            self._st_auto_signing_preference_combo.addItem(tr(label_key), value)
        _auto_pref_idx = self._st_auto_signing_preference_combo.findData(
            getattr(self.settings, "auto_signing_preference", "token_first")
        )
        self._st_auto_signing_preference_combo.setCurrentIndex(
            _auto_pref_idx if _auto_pref_idx >= 0 else 0
        )
        _add_digital_setting(3, 1, _settings_row(
            tr("settings_auto_signing_preference"),
            tr("settings_auto_signing_preference_hint"),
            self._st_auto_signing_preference_combo,
        ))

        # PAdES evidence profile
        self._st_pades_profile_combo = QComboBox()
        self._st_pades_profile_combo.setToolTip(tr("settings_pades_profile_tip"))
        for label_key, value in [
            ("pades_profile_standard", "standard"),
            ("pades_profile_timestamp_required", "timestamp_required"),
            ("pades_profile_ltv_required", "ltv_required"),
            ("pades_profile_qualified_strict", "qualified_strict"),
        ]:
            self._st_pades_profile_combo.addItem(tr(label_key), value)
        _pades_idx = self._st_pades_profile_combo.findData(
            getattr(self.settings, "pades_profile", "standard")
        )
        self._st_pades_profile_combo.setCurrentIndex(_pades_idx if _pades_idx >= 0 else 0)
        _add_digital_setting(4, 0, _settings_row(
            tr("settings_pades_profile"),
            tr("settings_pades_profile_hint"),
            self._st_pades_profile_combo,
        ))

        # LTV toggle
        self._st_ltv_check = QCheckBox("Enabled")
        self._st_ltv_check.setChecked(self.settings.enable_ltv)
        self._st_ltv_check.setToolTip(tr("settings_ltv_tip"))
        self._st_ltv_check.setStyleSheet(_toggle_qss)
        _add_digital_setting(4, 1, _settings_row(
            "LTV", "Long-Term Validation", self._st_ltv_check))

        # Qualified signing guard rails
        self._st_qualified_signing_check = QCheckBox(tr("settings_qualified_guard_label"))
        self._st_qualified_signing_check.setChecked(
            bool(getattr(self.settings, "qualified_signing_enabled", False))
        )
        self._st_qualified_signing_check.setToolTip(tr("settings_qualified_guard_tip"))
        self._st_qualified_signing_check.setStyleSheet(_toggle_qss)
        _add_digital_setting(5, 0, _settings_row(
            tr("settings_qualified_guard_title"),
            tr("settings_qualified_guard_hint"),
            self._st_qualified_signing_check,
        ))

        qualified_options = QHBoxLayout()
        qualified_options.setSpacing(sp["space-3"])
        self._st_qualified_tsa_check = QCheckBox(tr("settings_qualified_tsa_label"))
        self._st_qualified_tsa_check.setChecked(
            bool(getattr(self.settings, "qualified_require_tsa", True))
        )
        self._st_qualified_tsa_check.setToolTip(tr("settings_qualified_tsa_tip"))
        self._st_qualified_tsa_check.setStyleSheet(_toggle_qss)
        qualified_options.addWidget(self._st_qualified_tsa_check)
        self._st_qualified_ltv_check = QCheckBox(tr("settings_qualified_ltv_label"))
        self._st_qualified_ltv_check.setChecked(
            bool(getattr(self.settings, "qualified_require_ltv", False))
        )
        self._st_qualified_ltv_check.setToolTip(tr("settings_qualified_ltv_tip"))
        self._st_qualified_ltv_check.setStyleSheet(_toggle_qss)
        qualified_options.addWidget(self._st_qualified_ltv_check)
        qualified_options.addStretch(1)
        _add_digital_setting(5, 1, _settings_row(
            tr("settings_qualified_policy_title"),
            tr("settings_qualified_policy_hint"),
            control_layout=qualified_options,
        ))

        card_lay.addLayout(digital_grid)

        # ── Document Conversion ──────────────────────────────────
        card_lay.addWidget(_section_title("", tr("settings_tab_conversion")))

        self._st_soffice_edit = QLineEdit(self.settings.soffice_path)
        self._st_soffice_edit.setPlaceholderText(tr("settings_lo_path_placeholder"))
        self._st_soffice_edit.setStyleSheet(_input_qss)
        lo_row = QHBoxLayout()
        lo_row.setSpacing(sp["space-2"])
        lo_row.addWidget(self._st_soffice_edit, 1)
        btn_detect = QPushButton(tr("settings_lo_autodetect"))
        self._mark_button_role(btn_detect, "ghost")
        btn_detect.clicked.connect(self._settings_autodetect_soffice)
        lo_row.addWidget(btn_detect)
        btn_browse_lo = QPushButton(tr("btn_select"))
        self._mark_button_role(btn_browse_lo, "ghost")
        btn_browse_lo.clicked.connect(self._settings_browse_soffice)
        lo_row.addWidget(btn_browse_lo)
        card_lay.addLayout(_settings_row(
            tr("settings_lo_path"), "For DOCX/XLSX/PPTX conversion", control_layout=lo_row))

        self._st_lo_status = QLabel("")
        self._st_lo_status.setWordWrap(False)
        self._st_lo_status.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self._st_lo_status.setStyleSheet(_hint_qss)
        self._st_lo_status.setFixedHeight(36)
        self._st_lo_status.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred,
        )

        self._st_lo_test_result = QLabel("")
        self._st_lo_test_result.setWordWrap(True)
        self._st_lo_test_result.setObjectName("settingsHint")
        self._st_lo_test_result.setStyleSheet(_hint_qss)

        # LO test & install buttons
        _tool_test_w = 78
        _tool_install_w = 238
        lo_extra = QHBoxLayout()
        lo_extra.setContentsMargins(0, 0, 0, 0)
        lo_extra.setSpacing(sp["space-2"])
        btn_test = QPushButton(tr("settings_lo_test"))
        btn_test.setFixedHeight(36)
        btn_test.setFixedWidth(_tool_test_w)
        self._mark_button_role(btn_test, "ghost")
        btn_test.clicked.connect(self._settings_test_soffice)
        lo_extra.addWidget(btn_test)
        import platform as _plat
        _os_name = _plat.system()
        if _os_name == "Darwin":
            btn_install_lo = QPushButton(tr("settings_lo_install_mac"))
            btn_install_lo.clicked.connect(self._st_install_lo_mac)
        elif _os_name == "Windows":
            btn_install_lo = QPushButton(tr("settings_lo_install_win"))
            btn_install_lo.clicked.connect(self._st_install_lo_win)
        else:
            btn_install_lo = QPushButton(tr("settings_lo_install_linux"))
            btn_install_lo.clicked.connect(self._st_install_lo_linux)
        btn_install_lo.setFixedHeight(36)
        btn_install_lo.setFixedWidth(_tool_install_w)
        self._mark_button_role(btn_install_lo, "ghost")
        lo_extra.addWidget(btn_install_lo)
        lo_status_row = QHBoxLayout()
        lo_status_row.setContentsMargins(0, 0, 0, 0)
        lo_status_row.setSpacing(sp["space-3"])
        lo_status_row.addWidget(self._st_lo_status, 1, Qt.AlignmentFlag.AlignVCenter)
        lo_status_row.addLayout(lo_extra)
        lo_status_row.setAlignment(lo_extra, Qt.AlignmentFlag.AlignVCenter)
        card_lay.addLayout(lo_status_row)
        card_lay.addWidget(self._st_lo_test_result)

        # ── OCR ──────────────────────────────────────────────────
        self._st_ocr_status = QLabel("")
        self._st_ocr_status.setWordWrap(False)
        self._st_ocr_status.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self._st_ocr_status.setStyleSheet(_hint_qss)
        self._st_ocr_status.setFixedHeight(36)
        self._st_ocr_status.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred,
        )

        tess_extra = QHBoxLayout()
        tess_extra.setContentsMargins(0, 0, 0, 0)
        tess_extra.setSpacing(sp["space-2"])
        btn_test_tess = QPushButton("Test")
        btn_test_tess.setFixedHeight(36)
        btn_test_tess.setFixedWidth(_tool_test_w)
        self._mark_button_role(btn_test_tess, "ghost")
        btn_test_tess.clicked.connect(self._st_test_tesseract)
        tess_extra.addWidget(btn_test_tess)
        if _os_name == "Darwin":
            btn_install_tess = QPushButton(tr("settings_ocr_install"))
            btn_install_tess.setFixedHeight(36)
            btn_install_tess.setFixedWidth(_tool_install_w)
            self._mark_button_role(btn_install_tess, "ghost")
            btn_install_tess.clicked.connect(self._st_install_tesseract)
            tess_extra.addWidget(btn_install_tess)
        tess_status_row = QHBoxLayout()
        tess_status_row.setContentsMargins(0, 0, 0, 0)
        tess_status_row.setSpacing(sp["space-3"])
        tess_status_row.addWidget(self._st_ocr_status, 1, Qt.AlignmentFlag.AlignVCenter)
        tess_status_row.addLayout(tess_extra)
        tess_status_row.setAlignment(tess_extra, Qt.AlignmentFlag.AlignVCenter)
        card_lay.addLayout(tess_status_row)

        card_lay.addWidget(_divider())

        # ── Management ───────────────────────────────────────────
        card_lay.addWidget(_section_title("\U0001f4e6", tr("mgmt_defaults_group")))

        # Action buttons row
        mgmt_btns = QHBoxLayout()
        mgmt_btns.setSpacing(sp["space-2"])
        for txt, cb in [
            ("\U0001f4cb " + tr("mgmt_restore_stamps"), self._st_restore_default_stamps),
            ("\U0001f510 " + tr("mgmt_restore_templates"), self._st_restore_default_templates),
            ("\U0001f4e4 " + tr("mgmt_export_config"), self._export_config),
            ("\U0001f4e5 " + tr("mgmt_import_config"), self._import_config),
        ]:
            b = QPushButton(txt)
            self._mark_button_role(b, "ghost")
            b.clicked.connect(cb)
            mgmt_btns.addWidget(b)
        mgmt_btns.addStretch()
        mgmt_w = QWidget()
        mgmt_w.setLayout(mgmt_btns)
        card_lay.addWidget(mgmt_w)
        card_lay.addSpacing(sp["space-3"])

        # Toggle switches for defaults
        self._st_chk_show_default_stamps = QCheckBox(tr("mgmt_show_default_stamps"))
        self._st_chk_show_default_stamps.setChecked(self.settings.show_default_stamps)
        self._st_chk_show_default_stamps.toggled.connect(self._st_toggle_show_default_stamps)
        self._st_chk_show_default_stamps.setStyleSheet(_toggle_qss)

        self._st_chk_show_default_templates = QCheckBox(tr("mgmt_show_default_templates"))
        self._st_chk_show_default_templates.setChecked(self.settings.show_default_templates)
        self._st_chk_show_default_templates.toggled.connect(self._st_toggle_show_default_templates)
        self._st_chk_show_default_templates.setStyleSheet(_toggle_qss)

        defaults_toggle_row = QHBoxLayout()
        defaults_toggle_row.setSpacing(sp["space-5"])
        defaults_toggle_row.addWidget(self._st_chk_show_default_stamps)
        defaults_toggle_row.addWidget(self._st_chk_show_default_templates)
        defaults_toggle_row.addStretch(1)
        card_lay.addLayout(defaults_toggle_row)

        self._st_lbl_hidden_info = QLabel("")
        self._st_lbl_hidden_info.setWordWrap(True)
        self._st_lbl_hidden_info.setObjectName("settingsHint")
        self._st_lbl_hidden_info.setStyleSheet(_hint_qss)
        card_lay.addWidget(self._st_lbl_hidden_info)

        card_lay.addWidget(_divider())

        # ── Advanced ─────────────────────────────────────────────
        card_lay.addWidget(_section_title("\u2699", tr("settings_tab_advanced")))

        from ..core.config import get_config_path
        config_path = str(get_config_path())
        config_lbl = QLabel(config_path)
        config_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        config_lbl.setWordWrap(True)
        config_lbl.setObjectName("configPathLabel")
        card_lay.addLayout(_settings_row(tr("settings_config_file"), None, config_lbl))

        stamps_dir = str(get_stamps_dir())
        advanced_actions = QHBoxLayout()
        advanced_actions.setContentsMargins(0, 0, 0, 0)
        advanced_actions.setSpacing(sp["space-2"])
        advanced_widths = [150, 220, 170, 130]

        def _advanced_button(txt, cb, width, primary=False):
            b = QPushButton(txt)
            b.setMinimumWidth(width)
            if primary:
                self._mark_button_role(b, "primary")
            else:
                self._mark_button_role(b, "ghost")
            b.clicked.connect(cb)
            return b

        advanced_actions.addStretch(1)
        advanced_actions.addWidget(_advanced_button(
            tr("settings_btn_open_folder"),
            lambda: self._open_folder_path(os.path.dirname(config_path)),
            advanced_widths[0],
        ))
        advanced_actions.addWidget(_advanced_button(
            tr("settings_open_stamps_dir"),
            lambda: self._open_folder_path(stamps_dir),
            advanced_widths[1],
        ))
        advanced_actions.addWidget(
            _advanced_button(tr("settings_btn_reset"), self._reset_all_settings,
                             advanced_widths[2], primary=True)
        )
        advanced_actions.addWidget(
            _advanced_button(tr("mgmt_reset_all"), self._st_reset_all_user_data,
                             advanced_widths[3], primary=True)
        )
        advanced_actions.addStretch(1)
        card_lay.addLayout(advanced_actions)

        advanced_save_row = QHBoxLayout()
        advanced_save_row.setContentsMargins(0, sp["space-3"], 0, 0)
        advanced_save_row.addStretch(1)
        btn_save = QPushButton(tr("btn_save") if tr("btn_save") != "btn_save" else "Save")
        btn_save.setMinimumWidth(150)
        self._mark_button_role(btn_save, "primary")
        btn_save.clicked.connect(self._save_settings_from_tab)
        advanced_save_row.addWidget(btn_save)
        advanced_save_row.addStretch(1)
        card_lay.addLayout(advanced_save_row)

        card_lay.addStretch()

        # Place card inside container
        cont_lay = QVBoxLayout(container)
        cont_lay.setContentsMargins(0, 0, 0, 0)
        cont_lay.setSpacing(sp["space-3"])
        cont_lay.addWidget(self._build_tab_header(
            "SETTINGS",
            "Settings",
            "Application preferences, signing providers, conversion tools, and local data management.",
            "Configuration",
            "primary",
        ))
        cont_lay.addWidget(card)
        outer_lay.addWidget(container)
        scroll.setWidget(outer)

        # Refresh status indicators
        self._refresh_settings_lo_status()
        self._refresh_settings_ocr_status()
        self._st_refresh_templates_list()
        self._st_refresh_rules_table()
        self._st_update_hidden_info()
        self._style_settings_signing_controls()

        return scroll

    # ── TAB: PROFILE (signer identity) ─────────────────────────────────────

    def _build_profile_tab(self):
        """Build redesigned profile tab with Card, avatar header, and pill tags."""
        from PySide6.QtWidgets import QScrollArea as _QScrollArea
        _dark = self.settings.theme == "dark"
        c = get_colors(_dark)
        sp = SPACING
        r = RADIUS

        scroll = _QScrollArea()
        scroll.setObjectName("ProfileScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(_QScrollArea.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea#ProfileScroll { background: transparent; border: none; }")

        # Outer wrapper to center content
        outer = QWidget()
        outer.setObjectName("ProfileTab")
        outer.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        outer.setStyleSheet(self._secondary_tab_background_qss("ProfileTab"))
        outer_lay = QHBoxLayout(outer)
        outer_lay.setContentsMargins(sp["space-3"], sp["space-3"], sp["space-3"], sp["space-3"])
        outer_lay.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        container = QWidget()
        container.setMaximumWidth(max(LAYOUT["max_settings_width"], 980))
        container.setMinimumWidth(400)

        card = self._sp_card = Card(parent=container, dark=_dark)
        card_lay = card.content_layout
        card_lay.setSpacing(0)
        card_lay.setContentsMargins(sp["space-5"], sp["space-5"], sp["space-5"], sp["space-5"])
        self._sp_form_labels = []
        self._sp_section_labels = []

        # Style helpers
        _input_qss = self._profile_input_qss()
        _label_qss = self._profile_form_label_qss()
        _section_title_qss = self._profile_section_title_qss()
        _divider_qss = f"background: {c['border-subtle']}; border: none; max-height: 1px; min-height: 1px;"
        _ghost_btn_qss = (
            f"QPushButton {{ background: {c['ghost-button-bg']}; color: {c['ghost-button-text']}; "
            f"border: 1px solid {c['ghost-button-border']}; border-radius: {r['sm']}px; "
            f"padding: 0 12px; font-size: 12px; font-weight: 500; "
            f"min-height: {BTN_H_SECONDARY - 2}px; max-height: {BTN_H_SECONDARY - 2}px; }}"
            f"QPushButton:hover {{ background: {c['ghost-button-hover']}; color: {c['ghost-button-text']}; }}"
        )
        # Tag / pill styles
        _tag_qss = self._profile_tag_qss()
        _tag_remove_qss = self._profile_tag_remove_qss()
        _tag_add_qss = self._profile_tag_add_qss()

        def _divider():
            sep = QFrame()
            sep.setFrameShape(QFrame.Shape.HLine)
            sep.setStyleSheet(_divider_qss)
            return sep

        def _form_row(label_text, widget):
            """Simple form row: label + widget."""
            row = QHBoxLayout()
            row.setSpacing(sp["space-3"])
            row.setContentsMargins(0, 0, 0, sp["space-3"])
            lbl = QLabel(label_text)
            lbl.setStyleSheet(_label_qss)
            lbl.setFixedWidth(100)
            self._sp_form_labels.append(lbl)
            row.addWidget(lbl, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(widget, 1)
            return row

        # ── Profile Header (avatar + name + role) ────────────────
        header_w = QWidget()
        header_lay = QHBoxLayout(header_w)
        header_lay.setContentsMargins(0, 0, 0, sp["space-4"])
        header_lay.setSpacing(sp["space-5"])

        # Avatar circle with initials
        self._sp_avatar = QLabel("?")
        self._sp_avatar.setFixedSize(64, 64)
        self._sp_avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._sp_avatar.setStyleSheet(
            f"QLabel {{ "
            f"  background: qlineargradient(x1:0, y1:0, x2:1, y2:1, "
            f"    stop:0 {c['primary-100']}, stop:1 {c.get('primary-100', c['primary-50'])}); "
            f"  border-radius: 32px; font-size: 24px; font-weight: 700; "
            f"  color: {c['primary-600']}; "
            f"}}"
        )
        header_lay.addWidget(self._sp_avatar)

        # Name and role labels
        info_col = QVBoxLayout()
        info_col.setSpacing(2)
        self._sp_display_name_lbl = QLabel("")
        self._sp_display_name_lbl.setStyleSheet(
            f"font-size: 20px; font-weight: 700; color: {c['text-primary']};"
        )
        info_col.addWidget(self._sp_display_name_lbl)
        self._sp_role_lbl = QLabel("")
        self._sp_role_lbl.setStyleSheet(
            f"font-size: 13px; color: {c['text-secondary']};"
        )
        info_col.addWidget(self._sp_role_lbl)
        info_col.addStretch()
        header_lay.addLayout(info_col, 1)

        card_lay.addWidget(header_w)
        card_lay.addWidget(_divider())

        # ── Identity ─────────────────────────────────────────────
        id_title = QLabel("Identity")
        id_title.setStyleSheet(_section_title_qss)
        self._sp_section_labels.append(id_title)
        card_lay.addWidget(id_title)

        self._sp_last_name_edit = QLineEdit()
        self._sp_last_name_edit.setPlaceholderText("Last name")
        self._sp_last_name_edit.setStyleSheet(_input_qss)
        self._sp_last_name_edit.textChanged.connect(self._sp_update_profile_header)
        card_lay.addLayout(_form_row(tr("profile_last_name"), self._sp_last_name_edit))

        self._sp_first_name_edit = QLineEdit()
        self._sp_first_name_edit.setPlaceholderText("First name")
        self._sp_first_name_edit.setStyleSheet(_input_qss)
        self._sp_first_name_edit.textChanged.connect(self._sp_update_profile_header)
        card_lay.addLayout(_form_row(tr("profile_first_name"), self._sp_first_name_edit))

        self._sp_variants_edit = QTextEdit()
        self._sp_variants_edit.setMaximumHeight(60)
        self._sp_variants_edit.setPlaceholderText("One name variant per line")
        self._sp_variants_edit.setStyleSheet(
            f"QTextEdit {{ border: 1px solid {c['border-default']}; "
            f"border-radius: {r['sm']}px; font-size: 13px; padding: 6px 10px; "
            f"background: {c['surface-primary']}; color: {c['text-primary']}; min-height: 60px; }}"
        )
        _var_row = QHBoxLayout()
        _var_row.setSpacing(sp["space-3"])
        _var_row.setContentsMargins(0, 0, 0, sp["space-3"])
        _var_lbl = QLabel(tr("profile_variants"))
        _var_lbl.setStyleSheet(_label_qss)
        _var_lbl.setFixedWidth(100)
        self._sp_form_labels.append(_var_lbl)
        _var_row.addWidget(_var_lbl, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        _var_row.addWidget(self._sp_variants_edit, 1)
        card_lay.addLayout(_var_row)

        card_lay.addWidget(_divider())

        # ── Multi-value tag sections ─────────────────────────────
        def _tag_section(title_text, list_attr, add_label, add_cb, rm_cb):
            """Create a tag-based section with pill tags and + Add button."""
            title = QLabel(title_text)
            title.setStyleSheet(_section_title_qss)
            self._sp_section_labels.append(title)
            card_lay.addWidget(title)

            # Flow layout container for tags
            tag_container = QWidget()
            tag_flow = QHBoxLayout(tag_container)  # We use a wrapped layout
            tag_flow.setContentsMargins(0, 0, 0, sp["space-3"])
            tag_flow.setSpacing(sp["space-2"])

            # We need a QListWidget underneath for data storage (keep same attr name)
            lw = QListWidget()
            lw.setVisible(False)
            lw.setMaximumHeight(0)
            lw.setEditTriggers(QListWidget.EditTrigger.DoubleClicked)
            setattr(self, list_attr, lw)

            # The flow widget shows pills; we rebuild it on change
            flow_w = QWidget()
            flow_w.setObjectName(f"tagFlow_{list_attr}")
            flow_lay = QVBoxLayout(flow_w)  # Will hold the actual flow row
            flow_lay.setContentsMargins(0, 0, 0, 0)
            flow_lay.setSpacing(0)

            # Build tag display function
            def _rebuild_tags():
                # Clear existing
                while flow_lay.count():
                    child = flow_lay.takeAt(0)
                    if child.widget():
                        child.widget().deleteLater()
                    elif child.layout():
                        while child.layout().count():
                            sub = child.layout().takeAt(0)
                            if sub.widget():
                                sub.widget().deleteLater()

                row = QHBoxLayout()
                row.setSpacing(sp["space-2"])
                row.setContentsMargins(0, 0, 0, 0)

                for i in range(lw.count()):
                    text = lw.item(i).text()
                    tag_w = QWidget()
                    tag_lay_inner = QHBoxLayout(tag_w)
                    tag_lay_inner.setContentsMargins(0, 0, 0, 0)
                    tag_lay_inner.setSpacing(6)
                    # Show thumbnail if this is an image path (logos)
                    if os.path.isfile(text) and text.lower().endswith(
                        ('.png', '.jpg', '.jpeg', '.svg', '.bmp', '.gif')
                    ):
                        from PySide6.QtGui import QPixmap
                        pix = QPixmap(text)
                        if not pix.isNull():
                            thumb = QLabel()
                            thumb.setObjectName("ProfileLogoThumbnail")
                            thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
                            thumb.setPixmap(pix.scaled(
                                28, 28,
                                Qt.AspectRatioMode.KeepAspectRatio,
                                Qt.TransformationMode.SmoothTransformation,
                            ))
                            thumb.setFixedSize(BTN_H_SECONDARY, BTN_H_SECONDARY)
                            thumb.setStyleSheet(self._profile_thumb_qss())
                            tag_lay_inner.addWidget(thumb)
                    tag_lbl = QLabel(os.path.basename(text) if os.path.sep in text else text)
                    tag_lbl.setObjectName("ProfileTagLabel")
                    tag_lbl.setStyleSheet(self._profile_tag_qss())
                    tag_lay_inner.addWidget(tag_lbl)
                    rm_btn = QPushButton("\u00d7")
                    rm_btn.setStyleSheet(self._profile_tag_remove_qss())
                    _idx = i
                    rm_btn.clicked.connect(lambda checked=False, idx=_idx: (
                        lw.takeItem(idx), _rebuild_tags()
                    ))
                    tag_lay_inner.addWidget(rm_btn)
                    row.addWidget(tag_w)

                # + Add button
                add_btn = QPushButton(f"+ Add {add_label.lower()}")
                add_btn.setObjectName("ProfileTagAddButton")
                add_btn.setStyleSheet(self._profile_tag_add_qss())
                add_btn.clicked.connect(lambda: (add_cb(), _rebuild_tags()))
                row.addWidget(add_btn)
                row.addStretch()

                row_w = QWidget()
                row_w.setLayout(row)
                flow_lay.addWidget(row_w)

            # Store rebuild function for refresh
            setattr(self, f"_sp_rebuild_{list_attr}", _rebuild_tags)

            card_lay.addWidget(flow_w)
            card_lay.addWidget(lw)  # hidden storage

            return _rebuild_tags

        _rebuild_titles = _tag_section(
            tr("profile_title_field"), "_sp_titles_list", "Title",
            lambda: self._sp_add_list_item(self._sp_titles_list, "Title"),
            lambda: self._sp_remove_list_item(self._sp_titles_list),
        )
        _rebuild_orgs = _tag_section(
            tr("profile_org"), "_sp_orgs_list", "Organization",
            lambda: self._sp_add_list_item(self._sp_orgs_list, "Organization"),
            lambda: self._sp_remove_list_item(self._sp_orgs_list),
        )
        _rebuild_emails = _tag_section(
            tr("profile_email"), "_sp_emails_list", "Email",
            lambda: self._sp_add_list_item(self._sp_emails_list, "Email"),
            lambda: self._sp_remove_list_item(self._sp_emails_list),
        )
        _rebuild_reasons = _tag_section(
            tr("profile_reason"), "_sp_reasons_list", "Reason",
            lambda: self._sp_add_list_item(self._sp_reasons_list, "Reason"),
            lambda: self._sp_remove_list_item(self._sp_reasons_list),
        )
        _rebuild_logos = _tag_section(
            tr("profile_logo"), "_sp_logos_list", "Logo",
            self._sp_browse_and_add_logo,
            lambda: self._sp_remove_list_item(self._sp_logos_list),
        )

        # Store rebuild functions for use after loading profile data
        self._sp_tag_rebuilders = [
            _rebuild_titles, _rebuild_orgs, _rebuild_emails,
            _rebuild_reasons, _rebuild_logos,
        ]

        card_lay.addWidget(_divider())

        # ── Custom Fields ────────────────────────────────────────
        cf_title = QLabel("Custom fields")
        cf_title.setStyleSheet(_section_title_qss)
        self._sp_section_labels.append(cf_title)
        card_lay.addWidget(cf_title)

        self._sp_custom_fields_hint = QLabel("Field name becomes a {tag} in Stamp Designer")
        self._sp_custom_fields_hint.setStyleSheet(
            f"font-size: 12px; color: {c['text-tertiary']}; padding-bottom: 4px;"
        )
        card_lay.addWidget(self._sp_custom_fields_hint)

        self._sp_custom_fields_container = QVBoxLayout()
        self._sp_custom_fields_container.setSpacing(4)
        self._sp_custom_fields_container.setContentsMargins(0, 0, 0, 0)
        self._sp_custom_field_rows = []

        _cf_widget = QWidget()
        _cf_widget.setLayout(self._sp_custom_fields_container)
        card_lay.addWidget(_cf_widget)

        cf_btns = QHBoxLayout()
        cf_btns.setSpacing(sp["space-2"])
        self._sp_add_custom_field_btn = QPushButton("+ Add field")
        self._sp_add_custom_field_btn.setStyleSheet(_tag_add_qss)
        self._sp_add_custom_field_btn.clicked.connect(lambda: self._sp_add_custom_field())
        cf_btns.addWidget(self._sp_add_custom_field_btn)
        self._sp_remove_custom_field_btn = QPushButton("Remove last")
        self._mark_button_role(self._sp_remove_custom_field_btn, "ghost")
        self._sp_remove_custom_field_btn.clicked.connect(self._sp_remove_custom_field)
        cf_btns.addWidget(self._sp_remove_custom_field_btn)
        cf_btns.addStretch()
        card_lay.addLayout(cf_btns)

        # ── Save ─────────────────────────────────────────────────
        card_lay.addSpacing(sp["space-4"])
        save_row = QHBoxLayout()
        btn_save = QPushButton(tr("btn_save") if tr("btn_save") != "btn_save" else "Save Profile")
        btn_save.setMinimumWidth(150)
        self._mark_button_role(btn_save, "primary")
        btn_save.clicked.connect(self._sp_save_profile)
        save_row.addStretch(1)
        save_row.addWidget(btn_save)
        save_row.addStretch(1)
        card_lay.addLayout(save_row)

        card_lay.addStretch()

        # Place card inside container
        cont_lay = QVBoxLayout(container)
        cont_lay.setContentsMargins(0, 0, 0, 0)
        cont_lay.setSpacing(sp["space-3"])
        cont_lay.addWidget(self._build_tab_header(
            "PROFILE",
            "Signer Profile",
            "Reusable identity fields for stamp variables, organizations, reasons, and logo suggestions.",
            "Variables",
            "success",
        ))
        cont_lay.addWidget(card)
        outer_lay.addWidget(container)
        scroll.setWidget(outer)

        self._sp_load_profile_fields()
        self._style_profile_tab_widgets()

        return scroll

    # ── TAB 3: DESIGNER (embedded) ─────────────────────────────────────────

    def _build_designer_tab(self):
        """Embed the StampDesigner in embedded mode with consistent padding.

        The StampDesigner builds its own internal layout (top bar + splitter
        with panels + preview canvas). We wrap it in a container with the
        standard tab padding (24px) to align with other tabs.
        """
        _dark = self.settings.theme == "dark"
        _c = get_colors(_dark)

        tab = QWidget()
        tab.setObjectName("DesignerTabContainer")
        tab.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        tab.setStyleSheet(self._secondary_tab_background_qss("DesignerTabContainer"))
        tab_layout = QVBoxLayout(tab)
        tab_layout.setContentsMargins(
            SPACING["space-3"], SPACING["space-3"],
            SPACING["space-3"], SPACING["space-3"],
        )
        tab_layout.setSpacing(SPACING["space-3"])

        self._designer = StampDesigner(
            parent=tab,
            initial_stamp=self.stamp_combo.currentText() or None,
            logo_suggestions=self._collect_logo_suggestions(),
            embedded=True,
        )
        self._designer.stamp_saved.connect(self._on_designer_saved)

        # Use the embedded widget (plain QWidget) — not the QMainWindow itself
        designer_widget = self._designer.widget()

        # Style the embedded designer's background to match the tab surface
        designer_widget.setStyleSheet(
            f"QWidget#DesignerEmbedded {{ background: transparent; }}"
        )

        tab_layout.addWidget(self._build_tab_header(
            "DESIGNER",
            "Stamp Designer",
            "Edit the visual stamp layout, variables, logo, and preview before signing.",
            "Editor",
            "primary",
        ))
        tab_layout.addWidget(designer_widget, 1)

        self._designer_tab_container = tab
        return tab

    # ── TAB 4: LOG ───────────────────────────────────────────────────────────

    def _build_log_tab(self):
        """Build redesigned log tab with Card, header buttons, and monospace output."""
        _dark = self.settings.theme == "dark"
        c = get_colors(_dark)
        sp = SPACING
        r = RADIUS

        tab = QWidget()
        tab.setObjectName("LogTab")
        tab.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        tab.setStyleSheet(self._secondary_tab_background_qss("LogTab"))
        tab_layout = QVBoxLayout(tab)
        tab_layout.setContentsMargins(sp["space-3"], sp["space-3"], sp["space-3"], sp["space-3"])
        tab_layout.setSpacing(sp["space-3"])

        self._log_copy_btn = QPushButton(tr("log_copy"))
        self._log_copy_btn.setStyleSheet(self._ghost_button_qss())
        self._log_copy_btn.clicked.connect(self._copy_log_to_clipboard)
        self._log_clear_btn = QPushButton(tr("log_clear"))
        self._log_clear_btn.setStyleSheet(self._danger_outline_button_qss())
        self._log_clear_btn.clicked.connect(lambda: self.log_view.clear())
        tab_layout.addWidget(self._build_tab_header(
            "LOG",
            "Activity Log",
            "Batch output, skip reasons, validation messages, and debug details.",
            "Runtime",
            "primary",
            actions=[self._log_copy_btn, self._log_clear_btn],
        ))

        # Card wrapper
        card = self._log_card = Card("", parent=tab, dark=_dark)

        # Log output view
        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setObjectName("logView")
        self.log_view.setStyleSheet(
            f"QTextEdit#logView {{ "
            f"  font-family: 'JetBrains Mono', 'Consolas', 'Courier New', monospace; "
            f"  font-size: 12.5px; line-height: 1.7; "
            f"  color: {c['text-secondary']}; "
            f"  background-color: {c['surface-secondary']}; "
            f"  border: none; padding: {sp['space-4']}px {sp['space-5']}px; "
            f"  border-radius: 0 0 {r['sm']}px {r['sm']}px; "
            f"}}"
        )
        card.content_layout.setContentsMargins(0, 0, 0, 0)
        card.content_layout.setSpacing(0)
        card.content_layout.addWidget(self.log_view, 1)

        # Progress bar (hidden by default)
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        card.content_layout.addWidget(self.progress_bar)

        tab_layout.addWidget(card, 1)

        return tab

    # ── TAB 5: HISTORY ───────────────────────────────────────────────────────

    def _build_history_tab(self):
        """Build redesigned history tab with Card, stat cards, filters, and table."""
        _dark = self.settings.theme == "dark"
        c = get_colors(_dark)
        sp = SPACING
        r = RADIUS

        tab = QWidget()
        tab.setObjectName("HistoryTab")
        tab.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        tab.setStyleSheet(self._secondary_tab_background_qss("HistoryTab"))
        tab_layout = QVBoxLayout(tab)
        tab_layout.setContentsMargins(sp["space-3"], sp["space-3"], sp["space-3"], sp["space-3"])
        tab_layout.setSpacing(sp["space-3"])

        self._hist_export_btn = QPushButton(tr("history_export_csv"))
        self._hist_export_btn.setStyleSheet(self._ghost_button_qss())
        self._hist_export_btn.clicked.connect(self._export_history_csv)
        tab_layout.addWidget(self._build_tab_header(
            "HISTORY",
            "Signing History",
            "Search previous batches, inspect outcomes, and export an audit CSV.",
            "Audit",
            "success",
            actions=[self._hist_export_btn],
        ))

        # Card wrapper
        card = self._hist_card = Card("", parent=tab, dark=_dark)

        body = card.content_layout
        body.setSpacing(sp["space-4"])

        # ── Filters row: SegmentedControl + search ───────────────
        filter_row = QHBoxLayout()
        filter_row.setSpacing(sp["space-3"])

        self._hist_filter_seg = SegmentedControl(
            [tr("history_filter_today"), tr("history_filter_week"),
             tr("history_filter_month") if tr("history_filter_month") != "history_filter_month" else "This Month",
             tr("history_filter_all")],
            dark=_dark,
        )
        self._hist_filter_seg.set_current(1)  # default: This Week
        self._hist_filter_seg.current_changed.connect(self._on_history_filter_seg_changed)
        filter_row.addWidget(self._hist_filter_seg)

        # Keep hidden combo for compatibility with _refresh_history_list
        self.history_filter = QComboBox(tab)
        self.history_filter.addItem(tr("history_filter_today"))
        self.history_filter.addItem(tr("history_filter_week"))
        self.history_filter.addItem(tr("history_filter_all"))
        self.history_filter.setCurrentIndex(1)
        self.history_filter.setVisible(False)
        self.history_filter.currentIndexChanged.connect(self._refresh_history_list)

        self.history_search = QLineEdit()
        self.history_search.setPlaceholderText("Search files...")
        self.history_search.setMaximumWidth(260)
        self.history_search.setStyleSheet(
            f"QLineEdit {{ height: 36px; padding: 0 12px; "
            f"border: 1px solid {c['border-default']}; border-radius: {r['sm']}px; "
            f"font-size: 13px; background: {c['surface-primary']}; color: {c['text-primary']}; }}"
            f"QLineEdit:focus {{ border-color: {c['primary-500']}; }}"
            f"QLineEdit::placeholder {{ color: {c['text-tertiary']}; }}"
        )
        self.history_search.textChanged.connect(self._refresh_history_list)
        filter_row.addWidget(self.history_search)
        filter_row.addStretch()
        body.addLayout(filter_row)

        # History summary cards were removed; the table carries the useful data.
        self._hist_stat_frames = []

        # ── History table ────────────────────────────────────────
        self.history_table = QTableWidget()
        self.history_table.setColumnCount(6)
        self.history_table.setHorizontalHeaderLabels(["FILE", "STATUS", "TEMPLATE", "SIGNATURES", "DATE", ""])
        self.history_table.horizontalHeader().setStretchLastSection(False)
        self.history_table.verticalHeader().setVisible(False)
        self.history_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.history_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.history_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.history_table.setShowGrid(False)
        self.history_table.setAlternatingRowColors(False)
        self.history_table.setWordWrap(False)

        # Column widths
        header = self.history_table.horizontalHeader()
        from PySide6.QtWidgets import QHeaderView
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.history_table.setColumnWidth(5, 40)

        # Table styling
        self.history_table.setStyleSheet(
            f"QTableWidget {{ "
            f"  border: none; font-size: 13px; color: {c['text-primary']}; "
            f"  background: {c['surface-primary']}; "
            f"  gridline-color: transparent; "
            f"}}"
            f"QTableWidget::item {{ "
            f"  padding: 10px 16px; "
            f"  border-bottom: 1px solid {c['border-subtle']}; "
            f"}}"
            f"QTableWidget::item:selected {{ "
            f"  background: {c['primary-50']}; "
            f"}}"
            f"QHeaderView::section {{ "
            f"  text-align: left; padding: 10px 16px; "
            f"  font-weight: 600; color: {c['text-secondary']}; "
            f"  font-size: 12px; text-transform: uppercase; "
            f"  background: {c['surface-secondary']}; "
            f"  border: none; border-bottom: 1px solid {c['border-subtle']}; "
            f"}}"
        )

        self.history_table.cellDoubleClicked.connect(self._on_history_table_double_click)
        body.addWidget(self.history_table, 1)

        # Keep legacy history_list as hidden for backward compatibility
        self.history_list = QListWidget(tab)
        self.history_list.setVisible(False)

        tab_layout.addWidget(card, 1)

        return tab

    # ── Help tab ─────────────────────────────────────────────────────────────

    def _build_help_tab(self):
        """Build the Help tab with a scrollable rich-text browser."""
        from PySide6.QtWidgets import QTextBrowser

        tab = QWidget()
        tab.setObjectName("HelpTab")
        tab.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        tab.setStyleSheet(self._secondary_tab_background_qss("HelpTab"))
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(
            SPACING["space-3"], SPACING["space-3"],
            SPACING["space-3"], SPACING["space-3"],
        )
        layout.setSpacing(SPACING["space-3"])

        layout.addWidget(self._build_tab_header(
            "HELP",
            "Help",
            "Operational reference for signing, templates, manual placement, and troubleshooting.",
            "Guide",
            "primary",
        ))

        card = self._help_card = Card("", parent=tab, dark=(self.settings.theme == "dark"))
        card.content_layout.setContentsMargins(0, 0, 0, 0)
        card.content_layout.setSpacing(0)

        self._help_browser = QTextBrowser()
        self._help_browser.setOpenExternalLinks(True)
        self._help_browser.setHtml(self._get_help_html())
        self._help_browser.setStyleSheet("QTextBrowser { border: none; background: transparent; }")

        card.content_layout.addWidget(self._help_browser, 1)
        layout.addWidget(card, 1)
        return tab

    def _get_help_html(self) -> str:
        """Return the full help documentation as an HTML string themed to the current palette."""
        _c = get_colors(self.settings.theme == "dark")

        return f"""<!DOCTYPE html>
<html>
<head>
<style>
body {{
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    font-size: 14px;
    line-height: 1.7;
    color: {_c['text-primary']};
    background: {_c['surface-primary']};
    padding: 32px;
    max-width: 800px;
    margin: 0 auto;
}}
h1 {{
    font-size: 28px;
    font-weight: 700;
    margin-top: 40px;
    border-bottom: 2px solid {_c['primary-500']};
    padding-bottom: 8px;
    color: {_c['text-primary']};
}}
h2 {{
    font-size: 20px;
    font-weight: 600;
    margin-top: 32px;
    color: {_c['text-primary']};
}}
h3 {{
    font-size: 16px;
    font-weight: 600;
    margin-top: 24px;
    color: {_c['text-secondary']};
}}
p {{
    margin: 8px 0;
}}
ul, ol {{
    margin: 8px 0 8px 24px;
}}
li {{
    margin: 4px 0;
}}
table {{
    border-collapse: collapse;
    width: 100%;
    margin: 16px 0;
}}
th {{
    background: {_c['surface-secondary']};
    text-align: left;
    padding: 10px 16px;
    font-weight: 600;
    font-size: 12px;
    text-transform: uppercase;
    border-bottom: 2px solid {_c['border-default']};
    color: {_c['text-secondary']};
}}
td {{
    padding: 8px 16px;
    border-bottom: 1px solid {_c['border-subtle']};
    color: {_c['text-primary']};
}}
tr:hover td {{
    background: {_c['surface-secondary']};
}}
code {{
    background: {_c['surface-tertiary']};
    padding: 2px 6px;
    border-radius: 6px;
    font-family: 'JetBrains Mono', 'SF Mono', 'Consolas', monospace;
    font-size: 13px;
}}
pre {{
    background: {_c['surface-secondary']};
    padding: 16px;
    border-radius: 6px;
    overflow-x: auto;
    font-family: 'JetBrains Mono', 'SF Mono', 'Consolas', monospace;
    font-size: 13px;
    border: 1px solid {_c['border-subtle']};
}}
blockquote {{
    border-left: 3px solid {_c['primary-500']};
    padding-left: 16px;
    color: {_c['text-secondary']};
    margin: 16px 0;
}}
a {{
    color: {_c['primary-500']};
}}
.tip {{
    background: {_c['success-50']};
    border-left: 3px solid {_c['success-500']};
    padding: 12px 16px;
    border-radius: 0 6px 6px 0;
    margin: 12px 0;
}}
.warning {{
    background: {_c['warning-50']};
    border-left: 3px solid {_c['warning-500']};
    padding: 12px 16px;
    border-radius: 0 6px 6px 0;
    margin: 12px 0;
}}
.danger {{
    background: {_c['error-50']};
    border-left: 3px solid {_c['error-500']};
    padding: 12px 16px;
    border-radius: 0 6px 6px 0;
    margin: 12px 0;
}}
.info {{
    background: {_c['info-50']};
    border-left: 3px solid {_c['info-500']};
    padding: 12px 16px;
    border-radius: 0 6px 6px 0;
    margin: 12px 0;
}}
.anchor-grid {{
    display: inline-block;
    border: 1px solid {_c['border-default']};
    border-radius: 6px;
    padding: 8px;
    font-family: monospace;
    font-size: 13px;
    line-height: 1.4;
    background: {_c['surface-secondary']};
    white-space: pre;
}}
</style>
</head>
<body>

<!-- ═══════════════════════════════════════════════════════════════════ -->
<!-- SECTION 1: GETTING STARTED                                        -->
<!-- ═══════════════════════════════════════════════════════════════════ -->

<h1>1. Getting Started</h1>

<h2>What is SignPDF?</h2>
<p>
SignPDF is a cross-platform desktop application for digitally signing PDF documents with visual
stamps. It combines cryptographic digital signatures (PAdES standard) with customizable visual
stamps that can include your name, title, organization, logo, date, and even a handwritten
signature image.
</p>
	<p>
	SignPDF supports multiple certificate sources: digital certificate files, hardware
	tokens and smart cards, and self-signed certificates for testing. Cloud signing
	services (CSC) are not supported yet. SignPDF can process single files or entire batches, with automatic text
	detection to place stamps near the correct signature area in the document.
	</p>

<h2>System Requirements</h2>
<ul>
<li><b>Operating System:</b> macOS 11+, Windows 10+, or Linux (Ubuntu 20.04+, Fedora 36+, Arch)</li>
<li><b>Python:</b> 3.11 or newer (if running from source)</li>
<li><b>RAM:</b> 4 GB minimum, 8 GB recommended for large batch operations</li>
<li><b>Disk:</b> ~200 MB for application, plus space for signed output files</li>
<li><b>Optional:</b> LibreOffice (for DOCX/XLSX/image conversion to PDF)</li>
<li><b>Optional:</b> Tesseract OCR (for scanned PDF name detection)</li>
</ul>

<h2>First Launch Checklist</h2>
<ol>
<li>Open SignPDF. The application starts on the <b>Sign</b> tab.</li>
<li>Go to <b>Settings</b> and configure theme, certificate policy, and conversion tools if needed.</li>
<li>Set up your certificate:
    <ul>
    <li><b>Digital:</b> Click "Select digital" in the signing panel and select your certificate file.</li>
    <li><b>Token:</b> Set the token library path in Settings, then click "Connect" in the signing panel.</li>
    <li><b>Self-signed (testing):</b> Click "Generate Certificate" to create a test certificate.</li>
    </ul>
</li>
<li>Go to the <b>Profile</b> tab and fill in your name, title, and organization. These values populate stamp variables.</li>
<li>Optionally, visit the <b>Designer</b> tab to customize your stamp appearance.</li>
<li>Return to the <b>Sign</b> tab, add a PDF, and sign it.</li>
</ol>

<h2>Signing Modes</h2>
<table>
<tr><th>Mode</th><th>Description</th><th>Certificate Source</th></tr>
<tr><td><b>Auto</b></td><td>Automatically uses the best available signing source: token first or digital certificate first, based on the configured priority, otherwise visual-only.</td><td>Auto-detected</td></tr>
<tr><td><b>Token</b></td><td>Signs using a hardware token or smart card. Requires the token driver library and PIN.</td><td>Hardware token / smart card</td></tr>
<tr><td><b>Digital</b></td><td>Signs using a digital certificate file (.p12 or .pfx). Requires the file path and password.</td><td>Digital certificate file</td></tr>
<tr><td><b>Visual Only</b></td><td>Applies only the visual stamp without a cryptographic digital signature. Useful for previewing stamp placement or when a certificate is not available.</td><td>None</td></tr>
</table>


<!-- ═══════════════════════════════════════════════════════════════════ -->
<!-- SECTION 2: SIGNING A DOCUMENT                                     -->
<!-- ═══════════════════════════════════════════════════════════════════ -->

<h1>2. Signing a Document &mdash; Step by Step</h1>

<h2>Adding Files</h2>
<p>There are several ways to add files to the signing queue:</p>
<ul>
<li><b>Drag and drop</b> &mdash; Drag PDF files (or convertible files) directly onto the file list area.</li>
<li><b>+Add button</b> &mdash; Click to open a file browser. Select one or more files. Supported formats: PDF, DOCX, XLSX, PNG, JPG, JPEG, BMP, TIFF, TXT.</li>
<li><b>+Folder button</b> &mdash; Select a folder; all supported files inside it are added recursively.</li>
</ul>
<p>Non-PDF files are automatically converted to PDF before signing (requires LibreOffice for DOCX/XLSX, or built-in Python fallback converters).</p>

<h2>Manual vs Template Mode</h2>
	<p>The Sign tab has two modes, controlled by the segmented control at the top:</p>
	<ul>
	<li><b>Manual mode:</b> You choose the stamp and place it directly in the preview. Click where the stamp should appear; each planted stamp can be moved, resized, or removed. Every queued PDF must have at least one placed stamp before signing. Best for one-off signing or documents that need individual placement.</li>
	<li><b>Template mode:</b> You select a pre-configured signing template. The template defines the stamp, placement, page-search strategy, output naming, and conditions. Best for repetitive batch signing with consistent or rule-driven settings.</li>
	</ul>

<h2>Manual Output Naming</h2>
<p>
In Manual mode, the <b>Overwrite original</b> checkbox above <b>Directory</b> controls the output file:
</p>
<ul>
<li><b>Checked:</b> the source PDF is replaced only after signing succeeds into a temporary PDF in the same folder.</li>
<li><b>Unchecked:</b> SignPDF writes the signed PDF with the original filename in the selected <b>Directory</b>. If no separate directory is selected, the source PDF is safely replaced after signing succeeds.</li>
</ul>
<p>
The <b>Directory</b> field is disabled while overwrite is active. Converted DOCX/XLSX/etc. sources are never overwritten as non-PDF originals; the signed PDF copy is saved next to the source document.
</p>

<h2>Stamp Placement</h2>

<h3>Fixed Placement (9 Anchor Positions)</h3>
<p>
When using fixed placement, you choose one of 9 anchor positions on the page. Think of the page
as a 3&times;3 grid:
</p>
<div class="anchor-grid">
TL  &mdash;  TC  &mdash;  TR
|           |           |
ML  &mdash;  MC  &mdash;  MR
|           |           |
BL  &mdash;  BC  &mdash;  BR
</div>
<p>Where:</p>
<table>
<tr><th>Code</th><th>Position</th></tr>
<tr><td>TL</td><td>Top-Left</td></tr>
<tr><td>TC</td><td>Top-Center</td></tr>
<tr><td>TR</td><td>Top-Right</td></tr>
<tr><td>ML</td><td>Middle-Left</td></tr>
<tr><td>MC</td><td>Middle-Center</td></tr>
<tr><td>MR</td><td>Middle-Right</td></tr>
<tr><td>BL</td><td>Bottom-Left</td></tr>
<tr><td>BC</td><td>Bottom-Center</td></tr>
<tr><td>BR</td><td>Bottom-Right</td></tr>
</table>
	<p>In Manual mode, click or drag the stamp on the preview canvas to set custom per-page positions.</p>

<h3>Auto-Detect Name Placement</h3>
<p>
Auto-detect mode searches the PDF text for the signer's name and places the stamp near it.
This is especially useful for batch signing where documents have different layouts but each
contains the signer's name.
</p>
<p><b>Name variants:</b> The system searches for multiple variants of the signer's name. These are
derived from the Profile settings. For example, if your name is "Ion Popescu", the system will
search for "Ion Popescu", "I. Popescu", "Popescu Ion", "POPESCU", and other combinations.</p>
	<p><b>Side selection:</b> When a text match is found, the stamp can be placed to the <b>right</b>,
	<b>left</b>, <b>above</b>, or <b>below</b> the found text, controlled by the placement settings.</p>
	<p><b>Smart scoring algorithm:</b> When multiple name matches are found in a document, the system
	uses a scoring algorithm with 4 factors to pick the best location:</p>
	<ol>
	<li><b>Keyword proximity</b> &mdash; Nearby text like "Signature", "Signed by", "Semnatura", or signature lines boosts the score.</li>
	<li><b>Vertical position</b> &mdash; Matches lower on the page score higher because signature areas are usually near the bottom.</li>
	<li><b>Structural context</b> &mdash; Short isolated lines, nearby dates, and horizontal/underscore lines increase confidence.</li>
	<li><b>Page number</b> &mdash; Later pages score higher because signatures often appear near the end of a document.</li>
	</ol>
	<h3>Template Page Search Modes</h3>
	<table>
	<tr><th>Mode</th><th>Behavior</th><th>Use When</th></tr>
	<tr><td><b>All / First / Last / Specific page</b></td><td>Uses the selected pages directly.</td><td>The document layout is predictable.</td></tr>
	<tr><td><b>Manual (from preview)</b></td><td>Uses the page currently selected in the preview when the template is applied manually.</td><td>You want a template as a base, but still choose the page yourself.</td></tr>
	<tr><td><b>Pages with relevant text</b></td><td>Signs every page that contains the configured PDF text strings. The <b>Valid occurrences</b> option decides whether to sign the best valid block on that page or every coherent block.</td><td>You need to sign every page/section where a known label, name, or template string appears.</td></tr>
	<tr><td><b>Best match</b></td><td>Searches the whole PDF, scores all occurrences, and signs only the single best page/occurrence.</td><td>You want one signature placed at the most likely signature area, even if the name/text appears in multiple places.</td></tr>
	</table>
	<div class="info">
	<b>Important:</b> <b>Best match</b> is intentionally singular. If you need every page containing
	the configured text, use <b>Pages with relevant text</b> instead.
	</div>

<h2>Preview Controls</h2>
<ul>
<li><b>Page navigation:</b> Use the arrow buttons or page number spinner to browse document pages.</li>
<li><b>Zoom:</b> Use the zoom slider or +/- buttons to adjust the preview size.</li>
<li><b>Stamp opacity:</b> Adjust how transparent the stamp preview appears on the page.</li>
	<li><b>Manual placement:</b> In Manual mode, click on the PDF page to plant a stamp. Drag or resize placed stamps in the preview; right-click a placed stamp to remove it.</li>
	<li><b>Template page selection:</b> Templates can use All, First, Last, Manual, Specific page, Pages with relevant text, or Best match depending on whether pages are fixed or discovered from PDF text.</li>
<li><b>Multiple signatures:</b> In Manual mode you can plant more than one stamp on a page or across pages. In Template mode, repeated occurrences can be controlled with <b>Valid occurrences</b>.</li>
</ul>

<h2>The Signing Process</h2>
<p>Once your files, stamp, placement, and certificate are configured:</p>
<ol>
<li>Click the <b>Sign PDF</b> button (the large orange button).</li>
<li>If using Digital, you may be prompted for your certificate password.</li>
<li>If using Token, you may be prompted for your PIN.</li>
<li>The progress bar shows batch progress. Each file is processed sequentially.</li>
<li>If auto-detect mode is active and a name is <b>not found</b> in a document, the <b>Name Not Found (NNF) bar</b> appears with options:</li>
</ol>
<table>
<tr><th>NNF Button</th><th>Action</th></tr>
<tr><td><b>Skip</b></td><td>Skip this file entirely (do not sign it).</td></tr>
<tr><td><b>Use Fixed</b></td><td>Fall back to the configured fixed anchor position for this file.</td></tr>
<tr><td><b>Skip All</b></td><td>Skip this file and all subsequent files where the name is not found.</td></tr>
<tr><td><b>Fixed All</b></td><td>Use fixed placement for this file and all subsequent files where the name is not found.</td></tr>
</table>
<ol start="6">
<li>When signing completes, a batch report dialog shows the results (success, failure, skipped) for each file.</li>
<li>Signed files are saved according to the active mode: Manual overwrite/copy settings, or Template output folder and suffix.</li>
</ol>

<h2>Verifying Signatures</h2>
<p>
To verify an existing signed PDF, use the <b>Verify</b> button (shield icon). Select a PDF file
and SignPDF will analyze all digital signatures in the document, showing:
</p>
<ul>
<li>Signature validity (intact / modified after signing)</li>
<li>Certificate details (subject, issuer, validity period)</li>
<li>Timestamp information (if a TSA timestamp is present)</li>
<li>Trust chain status</li>
</ul>


<!-- ═══════════════════════════════════════════════════════════════════ -->
<!-- SECTION 3: STAMPS & DESIGNER                                      -->
<!-- ═══════════════════════════════════════════════════════════════════ -->

<h1>3. Stamps &amp; Designer</h1>

<h2>What is a Stamp?</h2>
<p>
A stamp is the visual element overlaid on the PDF page when signing. It typically contains
the signer's name, title, date, and optionally a logo or handwritten signature image. Stamps are
defined by a <b>StampConfig</b> that specifies every visual aspect: container style, text content,
logo, and handwritten signature.
</p>

<h2>Built-in Presets</h2>
<table>
<tr><th>Preset</th><th>Description</th></tr>
<tr><td><b>Standard</b></td><td>White background, subtle border, logo on the left, two text lines (name and date). The default, professional look.</td></tr>
<tr><td><b>Transparent</b></td><td>No background or border. Text and logo float directly on the page. Minimal footprint.</td></tr>
<tr><td><b>Oficial</b></td><td>Formal style with a darker border and structured layout. Suitable for official government or legal documents.</td></tr>
<tr><td><b>Compact</b></td><td>Smaller stamp with reduced padding and font sizes. For documents where space is limited.</td></tr>
<tr><td><b>Minimal</b></td><td>Just the signer's name and date in small text. No logo, no border. Maximum simplicity.</td></tr>
</table>

<h2>Designer Panels</h2>
<p>
The Stamp Designer controls the visual stamp appearance. It does not control where the stamp is
placed on a PDF; placement is configured in <b>Templates &gt; Placement</b> or done directly in the
preview in <b>Manual</b> mode. The Designer has four configuration panels:
</p>

<h3>Container Panel</h3>
<p>Controls the stamp's outer appearance:</p>
<ul>
<li><b>Background color:</b> The fill color behind the stamp content. Set to transparent for no background.</li>
<li><b>Background opacity:</b> 0 (fully transparent) to 100 (fully opaque).</li>
<li><b>Border color:</b> The outline color around the stamp.</li>
<li><b>Border width:</b> Thickness in pixels (0 for no border).</li>
<li><b>Border radius:</b> Corner rounding in pixels.</li>
<li><b>Padding:</b> Internal spacing between the border and content (top, right, bottom, left).</li>
</ul>

<h3>Text Panel</h3>
<p>Configure the text lines displayed in the stamp. Each line can have independent font size, weight, color, and alignment. Text supports <b>template variables</b> that are resolved at signing time:</p>
<table>
<tr><th>Variable</th><th>Resolves To</th></tr>
<tr><td><code>{{profile}}</code></td><td>Full display name from Profile</td></tr>
<tr><td><code>{{first_name}}</code>, <code>{{last_name}}</code></td><td>First and last name from Profile</td></tr>
<tr><td><code>{{title}}</code>, <code>{{title2}}</code></td><td>Profile titles</td></tr>
<tr><td><code>{{organization}}</code>, <code>{{org}}</code></td><td>Profile organization names</td></tr>
<tr><td><code>{{email}}</code></td><td>Profile email</td></tr>
<tr><td><code>{{reason}}</code></td><td>Signing reason from profile/settings</td></tr>
<tr><td><code>{{date}}</code>, <code>{{time}}</code>, <code>{{datetime}}</code></td><td>Current date and time</td></tr>
<tr><td><code>{{filename}}</code></td><td>Current file name</td></tr>
<tr><td><code>{{page}}</code>, <code>{{pages}}</code></td><td>Current page and total pages</td></tr>
<tr><td><code>{{field_name}}</code></td><td>Custom profile fields use their field name as the tag.</td></tr>
</table>

<h3>Logo Panel</h3>
<p>Add an image (PNG, JPG, SVG) to the stamp:</p>
<ul>
<li><b>Image path:</b> Browse to select the logo file.</li>
<li><b>Size:</b> Width and height in pixels.</li>
<li><b>Position:</b> Left, right, top, or bottom relative to the text block.</li>
<li><b>Opacity:</b> Transparency of the logo (0&ndash;100).</li>
<li><b>Extra logos:</b> Add additional logo images with independent positioning.</li>
</ul>

<h3>Handwritten Signature Panel</h3>
<p>Overlay a handwritten signature image on the stamp:</p>
<ul>
<li><b>Image path:</b> Browse to select a signature image (ideally a transparent PNG).</li>
<li><b>Position:</b> Where the handwritten image is placed relative to the stamp body (above, below, overlay).</li>
<li><b>Size:</b> Width and height scaling.</li>
</ul>

<h2>Saving Stamps</h2>
<ul>
<li><b>Save:</b> Click the Save button to store the current stamp configuration. It appears in the stamp list on the Sign tab.</li>
<li><b>Rename:</b> Double-click a stamp name in the list to rename it.</li>
<li><b>New:</b> Click New to start a fresh stamp from defaults.</li>
<li><b>Delete:</b> Select a stamp and click Delete to remove it. Built-in presets cannot be deleted.</li>
</ul>


<!-- ═══════════════════════════════════════════════════════════════════ -->
<!-- SECTION 4: TEMPLATES                                              -->
<!-- ═══════════════════════════════════════════════════════════════════ -->

<h1>4. Templates</h1>

<h2>What is a Template?</h2>
<p>
A <b>signing template</b> is a reusable configuration that bundles together a stamp, placement
settings, page selection, output naming, and conditions. When you switch to Template mode on
the Sign tab, you select a template and all its settings are applied automatically.
</p>

<h2>Template Editor Fields</h2>
<table>
<tr><th>Field</th><th>Description</th></tr>
<tr><td><b>Name</b></td><td>A descriptive name for the template.</td></tr>
<tr><td><b>Stamp</b></td><td>Which stamp configuration to use.</td></tr>
<tr><td><b>Placement mode</b></td><td>Fixed (anchor position) or Auto-detect (search for name).</td></tr>
<tr><td><b>Anchor</b></td><td>If fixed, which of the 9 anchor positions to use.</td></tr>
<tr><td><b>Side</b></td><td>If auto-detect, place stamp to the left or right of the found name.</td></tr>
	<tr><td><b>Pages / Pages to search</b></td><td>Which pages to stamp or search: All, First, Last, Manual from preview, Specific page, Pages with relevant text, or Best match.</td></tr>
	<tr><td><b>Text match</b></td><td>For text-driven templates, choose whether any configured string is enough or all strings must be present, and whether partial/OCR-friendly matching is allowed.</td></tr>
	<tr><td><b>Valid occurrences</b></td><td>For Pages with relevant text, choose one best valid block per page or every coherent local block on that page.</td></tr>
<tr><td><b>Scale</b></td><td>Stamp size multiplier (e.g. 1.0 = normal, 0.5 = half size, 2.0 = double).</td></tr>
<tr><td><b>Output folder</b></td><td>Optional folder for signed output files. If blank, output goes to the same folder as the input.</td></tr>
<tr><td><b>Conditions</b></td><td>Per-file matching and overrides based on filename and/or PDF text. Conditions replace the older separate signing-rules workflow.</td></tr>
</table>

<h2>Template Activation by Conditions</h2>
<p>
	Conditions can act like simple filename rules, but can also inspect PDF content and override
	placement. In watched-folder auto-signing, template selection checks both legacy rules and
	conditions for backward compatibility. In normal Template mode, the selected template is used
	and its conditions decide how each file in the batch is handled.
</p>
<p><b>Examples:</b></p>
<table>
<tr><th>Field</th><th>Example</th><th>Meaning</th></tr>
<tr><td><b>Condition name</b></td><td><code>Contract final</code></td><td>Label only; not used for matching.</td></tr>
<tr><td><b>Filename variants</b></td><td><code>contract</code><br><code>aviz</code></td><td>Substrings searched in the file name; any line can match.</td></tr>
<tr><td><b>PDF text variants</b></td><td><code>place for signature</code></td><td>Text searched inside the PDF; any line can match and can also become the auto-detect placement target.</td></tr>
</table>

<h2>Conditional Rules</h2>
<p>
Conditions provide per-file overrides. When a file matches a condition, the condition's settings
override the template defaults for that specific file. This is useful when most files in a batch
need the same settings, but some need a different target text, stamp, scale, page mode, or skip
behavior.
</p>
	<h3>How condition matching works</h3>
	<ol>
	<li><b>Condition name</b> is just a label in the list. It does not match files.</li>
	<li><b>Filename variants</b> are substrings searched in the filename. Any variant is enough.</li>
	<li><b>PDF text variants</b> are searched inside the PDF. Any variant is enough.</li>
	<li>If both filename variants and PDF text variants are filled, both sides must match. Leave one field empty to ignore it.</li>
	<li><b>Does NOT contain</b> inverts the result: the condition triggers when the configured variants are not found.</li>
	<li>If multiple conditions match, the highest numeric <b>Priority</b> wins. For example, 20 beats 10. Equal values keep the first matching condition; negative values are useful as fallback rules.</li>
	</ol>
	<h3>Multi-line PDF text variants</h3>
	<p>
	Each line in <b>PDF text variants</b> is normally one independent variant. To search for a block
	that spans multiple PDF lines, wrap it in quotes:
	</p>
<pre>"Header document
signature committee"</pre>
	<p>
	Quoted multi-line variants work with relevant-text page search and condition matching. They are
	also the preferred way to target a specific signature area when a short label appears elsewhere
	in the document.
	</p>
	<p>Conditions can override:</p>
	<ul>
	<li><b>Action:</b> Sign or skip. Skipped files remain unsigned and appear in the batch report.</li>
	<li><b>Placement:</b> Override the placement mode, side, offsets, anchor, or margins.</li>
	<li><b>Stamp:</b> Use a different stamp for matched files.</li>
	<li><b>Scale:</b> Override the stamp size.</li>
	<li><b>Page selection:</b> Override pages, including Pages with relevant text or Best match.</li>
	<li><b>PDF text variants:</b> Override which text is searched for placement. Filename variants select the condition; PDF text variants place the stamp.</li>
	</ul>


<!-- ═══════════════════════════════════════════════════════════════════ -->
<!-- SECTION 5: CERTIFICATES                                           -->
<!-- ═══════════════════════════════════════════════════════════════════ -->

<h1>5. Certificates</h1>

<h2>P12/PFX Setup</h2>
<p>A P12 (or PFX) file is a software certificate container that holds your private key and certificate chain. To configure:</p>
<ol>
<li><b>Browse</b> &mdash; In the signing panel, click "Browse" and select your .p12 or .pfx file.</li>
<li><b>Password</b> &mdash; When prompted, enter the certificate password. You can optionally save it to the system keyring for future sessions.</li>
<li><b>Verify</b> &mdash; The status indicator shows green if the certificate was loaded successfully, including the subject name and expiry date.</li>
</ol>
<div class="tip">
<b>Tip:</b> If you save the password to the keyring, you won't be prompted again unless you change the certificate file or clear the keyring entry.
</div>

<h2>PKCS#11 Setup (Hardware Tokens &amp; Smart Cards)</h2>
<p>PKCS#11 is the standard for hardware cryptographic tokens and smart cards. Setup requires 5 steps:</p>
<ol>
<li><b>Install the driver</b> &mdash; Install the PKCS#11 driver software provided by your token vendor.</li>
<li><b>Set the library path</b> &mdash; In Settings &gt; Signing, set the PKCS#11 library path to the driver's .so (Linux/macOS) or .dll (Windows) file.</li>
<li><b>Set the slot</b> &mdash; If your token has multiple slots, set the slot number (usually 0).</li>
<li><b>Connect</b> &mdash; On the Sign tab, click "Connect". The system will detect available tokens.</li>
<li><b>Enter PIN</b> &mdash; When prompted, enter your token PIN. The PIN can be saved to the keyring.</li>
</ol>

<p><b>Common PKCS#11 Drivers:</b></p>
<table>
<tr><th>Token / Card</th><th>macOS Library</th><th>Windows Library</th></tr>
<tr><td>SafeNet eToken</td><td><code>/usr/local/lib/libeToken.dylib</code></td><td><code>C:\\Windows\\System32\\eToken.dll</code></td></tr>
<tr><td>YubiKey</td><td><code>/usr/local/lib/libykcs11.dylib</code></td><td><code>C:\\Program Files\\Yubico\\ykcs11.dll</code></td></tr>
<tr><td>OpenSC</td><td><code>/usr/local/lib/opensc-pkcs11.so</code></td><td><code>C:\\Program Files\\OpenSC\\opensc-pkcs11.dll</code></td></tr>
<tr><td>SoftHSM</td><td><code>/usr/local/lib/softhsm/libsofthsm2.so</code></td><td><code>C:\\SoftHSM2\\lib\\softhsm2.dll</code></td></tr>
</table>

<h2>Self-Signed Certificates (Testing Only)</h2>
<p>
SignPDF can generate self-signed certificates for testing purposes. Click <b>Generate Certificate</b>
in the signing panel to create one. You specify the subject name, organization, and validity
period.
</p>
<div class="warning">
<b>Warning:</b> Self-signed certificates are <b>not trusted</b> by PDF readers by default.
They should only be used for testing stamp placement and signing workflow. For production use,
obtain a certificate from a trusted Certificate Authority (CA).
</div>

<h2>Timestamping (TSA)</h2>
<p>
A Time Stamp Authority (TSA) adds a trusted timestamp to your signature, proving when the
document was signed. This is important for legal validity, as it ensures the signature was
made while the certificate was still valid.
</p>
<p>Configure TSA in Settings &gt; Signing &gt; TSA URL. Some common free TSA services:</p>
<ul>
<li><code>http://timestamp.digicert.com</code></li>
<li><code>http://timestamp.sectigo.com</code></li>
<li><code>http://tsa.starfieldtech.com</code></li>
<li><code>http://timestamp.globalsign.com/tsa/r6advanced1</code></li>
</ul>

<h2>LTV (Long-Term Validation)</h2>
<p>
LTV embeds all the data needed to validate the signature in the future, even after the certificate
expires or the CA's OCSP/CRL services are no longer available. When enabled, SignPDF embeds:
</p>
<ul>
<li>The full certificate chain (including intermediate CAs)</li>
<li>OCSP responses or CRL data for revocation checking</li>
<li>TSA certificates and responses</li>
</ul>
<p>Enable LTV in Settings &gt; Signing. Note that LTV increases the signed file size.</p>


<!-- ═══════════════════════════════════════════════════════════════════ -->
<!-- SECTION 6: PROFILE                                                -->
<!-- ═══════════════════════════════════════════════════════════════════ -->

<h1>6. Profile</h1>

<h2>Identity</h2>
<p>
The Profile tab stores your signing identity. These values are used by stamp template variables
and by the auto-detect name search. Fill in:
</p>
<ul>
<li><b>Last name:</b> Your family/surname (e.g. "Popescu").</li>
<li><b>First name:</b> Your given name (e.g. "Ion").</li>
<li><b>Title:</b> Your professional title (e.g. "Director", "Inginer").</li>
<li><b>Organization:</b> Your company or institution name.</li>
</ul>

<h2>Multi-Value Fields</h2>
<p>
The <b>Name variants</b> field accepts one value per line. These are additional name forms that
the auto-detect system will search for. Example:
</p>
<pre>Ion Popescu
I. Popescu
Popescu I.
POPESCU ION</pre>

<h2>Custom Fields</h2>
<p>
You can define custom key-value pairs in the Profile. These become available as stamp variables
using the syntax <code>{{fieldname}}</code>. For example, if you add a custom field
"department" with value "IT", you can use <code>{{department}}</code> in stamp text lines.
</p>


<!-- ═══════════════════════════════════════════════════════════════════ -->
<!-- SECTION 7: SETTINGS REFERENCE                                     -->
<!-- ═══════════════════════════════════════════════════════════════════ -->

<h1>7. Settings Reference</h1>

<h2>General</h2>
<table>
<tr><th>Setting</th><th>Description</th></tr>
<tr><td><b>Language</b></td><td>The redesigned inline UI is currently English-first; legacy Romanian translations are still present for many dialogs and messages.</td></tr>
<tr><td><b>Theme</b></td><td>Light or Dark mode. Affects all UI elements and the help page.</td></tr>
<tr><td><b>Color set</b></td><td>Choose whether color overrides apply to Light mode or Dark mode.</td></tr>
<tr><td><b>Colors</b></td><td>Use <code>#RRGGBB</code> values for backgrounds, text, primary actions, red/error actions, and transparent secondary buttons. Changes are stored separately for Light and Dark color sets.</td></tr>
<tr><td><b>App icon</b></td><td>Changes the SignPDF window and Dock icon color. The selected color is stored as one setting and is also written to the app bundle icon when running as a macOS app.</td></tr>
<tr><td><b>Show default stamps</b></td><td>Whether built-in stamp presets appear in the stamp selector.</td></tr>
<tr><td><b>Show default templates</b></td><td>Whether built-in templates appear in the template selector.</td></tr>
</table>

<h2>Signing</h2>
<table>
	<tr><th>Setting</th><th>Description</th></tr>
	<tr><td><b>PKCS#11 library path</b></td><td>Path to the PKCS#11 driver shared library (.so, .dylib, or .dll).</td></tr>
	<tr><td><b>PKCS#11 slot</b></td><td>Token slot number (usually 0).</td></tr>
	<tr><td><b>TSA URL</b></td><td>Time Stamp Authority URL for RFC 3161 timestamps. You can type the primary URL directly.</td></tr>
	<tr><td><b>Additional TSA URLs</b></td><td>Fallback TSA URLs if the primary fails. Enter one URL per line or use Add URL.</td></tr>
	<tr><td><b>Auto priority</b></td><td>Choose whether automatic signing prefers a connected token first or a configured digital certificate first.</td></tr>
	<tr><td><b>PAdES profile</b></td><td>Select the evidence policy: standard, timestamp required, LTV required, or qualified-strict guard rails.</td></tr>
	<tr><td><b>Enable LTV</b></td><td>Embed Long-Term Validation data in signatures.</td></tr>
	<tr><td><b>Qualified signing guard rails</b></td><td>Block unsafe fallbacks when a stricter certificate/TSA/LTV policy is required.</td></tr>
	<tr><td><b>Trusted CA certificates</b></td><td>Optional root/intermediate CA certificate files (<code>.pem</code>, <code>.crt</code>, <code>.cer</code>), one path per line, used when the certificate chain is not recognized automatically.</td></tr>
	</table>

<h2>Conversion</h2>
<table>
<tr><th>Setting</th><th>Description</th></tr>
<tr><td><b>LibreOffice path</b></td><td>Path to the <code>soffice</code> executable for DOCX/XLSX conversion.</td></tr>
</table>


<!-- ═══════════════════════════════════════════════════════════════════ -->
<!-- SECTION 8: TESSERACT OCR                                          -->
<!-- ═══════════════════════════════════════════════════════════════════ -->

<h1>8. Tesseract OCR &mdash; Installation &amp; Troubleshooting</h1>

<h2>What is Tesseract?</h2>
<p>
Tesseract is an open-source OCR (Optical Character Recognition) engine. SignPDF uses it when
auto-detect name placement encounters a scanned PDF (where the text is embedded in images rather
than as selectable text). Tesseract extracts text from the scanned pages so the name search
can work.
</p>
<div class="info">
<b>When is Tesseract needed?</b> Only when you use auto-detect name placement with scanned/image-based
PDFs. If your PDFs have selectable text, or if you use fixed placement, Tesseract is not required.
</div>

<h2>macOS Installation</h2>
<h3>Via Homebrew (recommended)</h3>
<pre>brew install tesseract
brew install tesseract-lang   # for additional language packs</pre>
<h3>Via MacPorts</h3>
<pre>sudo port install tesseract
sudo port install tesseract-&lt;lang&gt;   # e.g. tesseract-ron for Romanian</pre>
<h3>Verify Installation</h3>
<pre>tesseract --version
tesseract --list-langs</pre>

<h2>Windows Installation</h2>
<h3>Official Installer (recommended)</h3>
<ol>
<li>Download from <a href="https://github.com/UB-Mannheim/tesseract/wiki">UB-Mannheim Tesseract page</a>.</li>
<li>Run the installer. Select additional languages during setup if needed.</li>
<li>Add the install path (e.g. <code>C:\\Program Files\\Tesseract-OCR</code>) to your system PATH.</li>
</ol>
<h3>Via Chocolatey</h3>
<pre>choco install tesseract</pre>
<h3>Via Scoop</h3>
<pre>scoop install tesseract</pre>
<h3>Verify Installation</h3>
<pre>tesseract --version
tesseract --list-langs</pre>

<h2>Linux Installation</h2>
<h3>Ubuntu / Debian</h3>
<pre>sudo apt update
sudo apt install tesseract-ocr
sudo apt install tesseract-ocr-ron   # Romanian
sudo apt install tesseract-ocr-all   # all languages</pre>
<h3>Fedora</h3>
<pre>sudo dnf install tesseract
sudo dnf install tesseract-langpack-ron</pre>
<h3>Arch Linux</h3>
<pre>sudo pacman -S tesseract
sudo pacman -S tesseract-data-ron</pre>
<h3>openSUSE</h3>
<pre>sudo zypper install tesseract-ocr
sudo zypper install tesseract-ocr-traineddata-romanian</pre>
<h3>Verify Installation</h3>
<pre>tesseract --version
tesseract --list-langs</pre>

<h2>Common Problems</h2>
<table>
<tr><th>Problem</th><th>Cause</th><th>Solution</th></tr>
<tr><td>Tesseract not found</td><td>Not installed or not in PATH</td><td>Install Tesseract and ensure it is in your system PATH. On macOS, Homebrew adds it automatically. On Windows, add the install directory to PATH.</td></tr>
<tr><td>Garbage text / wrong characters</td><td>Missing language pack</td><td>Install the correct language pack for your document's language. See the language pack table below.</td></tr>
<tr><td>Very slow OCR</td><td>High-resolution images or many pages</td><td>Reduce image DPI (150&ndash;300 is usually sufficient). Process fewer pages at a time.</td></tr>
<tr><td>OCR failed with error</td><td>Corrupted PDF or unsupported image format</td><td>Try converting the PDF to images first, then reconverting. Ensure the PDF is not password-protected.</td></tr>
<tr><td>Name found in wrong position</td><td>OCR coordinate mapping inaccuracy</td><td>OCR-derived positions are approximate. Consider using fixed placement or manually adjusting the stamp position after auto-detect.</td></tr>
<tr><td>macOS: "tesseract: command not found"</td><td>Homebrew path not in shell PATH</td><td>Run <code>eval "$(/opt/homebrew/bin/brew shellenv)"</code> or add it to your shell profile (~/.zshrc).</td></tr>
<tr><td>Need additional language packs</td><td>Only default English installed</td><td>Install additional language packs using your package manager. See table below.</td></tr>
</table>

<h2>Language Pack Reference</h2>
<table>
<tr><th>Language</th><th>Code</th><th>Package (apt)</th></tr>
<tr><td>English</td><td>eng</td><td>tesseract-ocr-eng</td></tr>
<tr><td>Romanian</td><td>ron</td><td>tesseract-ocr-ron</td></tr>
<tr><td>German</td><td>deu</td><td>tesseract-ocr-deu</td></tr>
<tr><td>French</td><td>fra</td><td>tesseract-ocr-fra</td></tr>
<tr><td>Spanish</td><td>spa</td><td>tesseract-ocr-spa</td></tr>
<tr><td>Italian</td><td>ita</td><td>tesseract-ocr-ita</td></tr>
<tr><td>Portuguese</td><td>por</td><td>tesseract-ocr-por</td></tr>
<tr><td>Dutch</td><td>nld</td><td>tesseract-ocr-nld</td></tr>
<tr><td>Polish</td><td>pol</td><td>tesseract-ocr-pol</td></tr>
<tr><td>Hungarian</td><td>hun</td><td>tesseract-ocr-hun</td></tr>
<tr><td>Czech</td><td>ces</td><td>tesseract-ocr-ces</td></tr>
<tr><td>Bulgarian</td><td>bul</td><td>tesseract-ocr-bul</td></tr>
<tr><td>Russian</td><td>rus</td><td>tesseract-ocr-rus</td></tr>
<tr><td>Chinese (Simplified)</td><td>chi_sim</td><td>tesseract-ocr-chi-sim</td></tr>
</table>


<!-- ═══════════════════════════════════════════════════════════════════ -->
<!-- SECTION 9: LIBREOFFICE                                            -->
<!-- ═══════════════════════════════════════════════════════════════════ -->

<h1>9. LibreOffice &mdash; Installation &amp; Troubleshooting</h1>

<h2>What is LibreOffice?</h2>
<p>
LibreOffice is a free, open-source office suite. SignPDF uses its headless mode to convert
non-PDF files (DOCX, XLSX, images, etc.) to PDF before signing. This is the highest-fidelity
conversion method, preserving formatting, fonts, and layout.
</p>
<div class="info">
<b>When is LibreOffice needed?</b> Only when you add non-PDF files to the signing queue. If you only
sign PDF files, LibreOffice is not required. SignPDF also has built-in Python fallback converters
for basic DOCX, XLSX, and image conversion, but LibreOffice produces better results.
</div>

<h2>macOS Installation</h2>
<h3>Via Homebrew (recommended)</h3>
<pre>brew install --cask libreoffice</pre>
<h3>Direct Download</h3>
<ol>
<li>Download from <a href="https://www.libreoffice.org/download/download/">libreoffice.org</a>.</li>
<li>Open the .dmg file and drag LibreOffice to your Applications folder.</li>
</ol>
<h3>Verify Installation</h3>
<pre>/Applications/LibreOffice.app/Contents/MacOS/soffice --version</pre>

<h2>Windows Installation</h2>
<h3>Direct Download (recommended)</h3>
<ol>
<li>Download from <a href="https://www.libreoffice.org/download/download/">libreoffice.org</a>.</li>
<li>Run the .msi installer.</li>
<li>The default install path is <code>C:\\Program Files\\LibreOffice\\program\\soffice.exe</code>.</li>
</ol>
<h3>Via Chocolatey</h3>
<pre>choco install libreoffice-fresh</pre>
<h3>Via Winget</h3>
<pre>winget install TheDocumentFoundation.LibreOffice</pre>

<h2>Linux Installation</h2>
<h3>Ubuntu / Debian</h3>
<pre>sudo apt update
sudo apt install libreoffice</pre>
<h3>Fedora</h3>
<pre>sudo dnf install libreoffice</pre>
<h3>Arch Linux</h3>
<pre>sudo pacman -S libreoffice-fresh</pre>
<h3>openSUSE</h3>
<pre>sudo zypper install libreoffice</pre>
<h3>Flatpak (any distro)</h3>
<pre>flatpak install flathub org.libreoffice.LibreOffice</pre>

<h2>Headless Conversion</h2>
<p>
SignPDF uses LibreOffice in headless mode (no GUI). The conversion command is approximately:
</p>
<pre>soffice --headless --convert-to pdf --outdir /tmp input_file.docx</pre>
<p>
This runs silently in the background. The SignPDF Settings page lets you specify the path to
<code>soffice</code> if it is not in your system PATH.
</p>

<h2>Common Problems</h2>
<table>
<tr><th>Problem</th><th>Cause</th><th>Solution</th></tr>
<tr><td>LibreOffice not found</td><td>Not installed or path not set</td><td>Install LibreOffice and set the path in Settings &gt; Conversion if needed.</td></tr>
<tr><td>Conversion hangs</td><td>Another LibreOffice instance is running</td><td>Close all LibreOffice windows, then retry. Only one instance can use the user profile at a time.</td></tr>
<tr><td>Fonts missing in output</td><td>Fonts not installed on the system</td><td>Install the fonts used in the document on your system.</td></tr>
<tr><td>Layout differs from original</td><td>Complex formatting not fully supported</td><td>Simplify the document layout, or convert to PDF from the original application first.</td></tr>
<tr><td>Permission denied</td><td>Output directory not writable</td><td>Check file permissions on the output directory. Run SignPDF with appropriate permissions.</td></tr>
<tr><td>Conversion produces empty PDF</td><td>Corrupted or password-protected source file</td><td>Open the file in LibreOffice manually to verify it is readable. Remove password protection if present.</td></tr>
<tr><td>macOS: soffice not found at default path</td><td>LibreOffice installed in non-standard location</td><td>Set the full path in Settings, e.g. <code>/Applications/LibreOffice.app/Contents/MacOS/soffice</code>.</td></tr>
<tr><td>Linux: headless mode fails</td><td>Missing headless package</td><td>Install <code>libreoffice-headless</code> package (some distros require it separately).</td></tr>
<tr><td>Flatpak: cannot access files</td><td>Sandbox file access restrictions</td><td>Grant file access: <code>flatpak override --user --filesystem=home org.libreoffice.LibreOffice</code></td></tr>
<tr><td>Slow conversion</td><td>Large or complex documents</td><td>LibreOffice conversion can be slow for very large files. Consider splitting the document.</td></tr>
</table>

<h2>Supported Conversion Formats</h2>
<table>
<tr><th>Format</th><th>Extension</th><th>Converter</th></tr>
<tr><td>Word Document</td><td>.docx</td><td>LibreOffice (primary), python-docx + reportlab (fallback)</td></tr>
<tr><td>Excel Spreadsheet</td><td>.xlsx</td><td>LibreOffice (primary), openpyxl + reportlab (fallback)</td></tr>
<tr><td>Legacy Word</td><td>.doc</td><td>LibreOffice only</td></tr>
<tr><td>Legacy Excel</td><td>.xls</td><td>LibreOffice only</td></tr>
<tr><td>PowerPoint</td><td>.pptx, .ppt</td><td>LibreOffice only</td></tr>
<tr><td>OpenDocument Text</td><td>.odt</td><td>LibreOffice only</td></tr>
<tr><td>PNG Image</td><td>.png</td><td>Pillow + reportlab</td></tr>
<tr><td>JPEG Image</td><td>.jpg, .jpeg</td><td>Pillow + reportlab</td></tr>
<tr><td>BMP Image</td><td>.bmp</td><td>Pillow + reportlab</td></tr>
<tr><td>TIFF Image</td><td>.tiff, .tif</td><td>Pillow + reportlab</td></tr>
<tr><td>WebP and GIF Image</td><td>.webp, .gif</td><td>Pillow + reportlab</td></tr>
<tr><td>Plain Text</td><td>.txt</td><td>reportlab</td></tr>
<tr><td>Rich Text Format</td><td>.rtf</td><td>LibreOffice only</td></tr>
</table>


<!-- ═══════════════════════════════════════════════════════════════════ -->
<!-- SECTION 10: BATCH SIGNING TIPS                                    -->
<!-- ═══════════════════════════════════════════════════════════════════ -->

<h1>10. Batch Signing Tips</h1>

<h2>Organizing Files</h2>
<ul>
<li>Group files that need the same signing configuration into folders.</li>
<li>Use consistent naming conventions so conditions can match filename variants reliably.</li>
<li>Place all input files in one root folder and use "+Folder" to add them all at once.</li>
<li>Use templates with conditions to skip special files or apply different placement, stamp, scale, and page rules per file.</li>
</ul>

<h2>Speed Optimization</h2>
<ul>
<li><b>Reduce stamp complexity:</b> Simpler stamps (fewer text lines, smaller logos) render faster.</li>
<li><b>Disable LTV if not needed:</b> LTV adds overhead for each signature (OCSP/CRL lookups).</li>
<li><b>Use a fast TSA:</b> Some TSA servers respond faster than others. Try multiple TSA URLs to find the fastest one.</li>
<li><b>Avoid unnecessary conversion:</b> Pre-convert files to PDF to skip the conversion step.</li>
<li><b>Use fixed placement:</b> Auto-detect name search adds time per file. If all documents have the same layout, fixed placement is faster.</li>
</ul>

	<h2>Name Auto-Detect Best Practices</h2>
	<ul>
	<li>Ensure your Profile name exactly matches how it appears in documents.</li>
	<li>Add common name variants to the Profile "Name variants" field.</li>
	<li>Test auto-detect with a few files before running a large batch.</li>
	<li>Use the preview to verify stamp placement before signing.</li>
	<li>For scanned PDFs, install Tesseract OCR with the appropriate language pack.</li>
	<li>If names are consistently not found, check that the PDF has selectable text (not just images).</li>
	<li>Use <b>Best match</b> for one signature at the highest-scored location. Use <b>Pages with relevant text</b> when every matching page or repeated local block must be signed.</li>
	</ul>


<!-- ═══════════════════════════════════════════════════════════════════ -->
<!-- SECTION 11: KEYBOARD SHORTCUTS                                    -->
<!-- ═══════════════════════════════════════════════════════════════════ -->

<h1>11. Keyboard Shortcuts</h1>

	<table>
	<tr><th>Shortcut</th><th>Action</th></tr>
	<tr><td><code>Ctrl+Z</code></td><td>Undo last action (file list / page selection)</td></tr>
	<tr><td><code>Ctrl+Shift+Z</code></td><td>Redo last undone action</td></tr>
	<tr><td><code>Ctrl+O</code></td><td>Open / add files to the signing queue</td></tr>
	<tr><td><code>Ctrl+S</code></td><td>Save settings</td></tr>
	<tr><td><code>Ctrl+Shift+S</code></td><td>Sign all files in the queue</td></tr>
	<tr><td><code>Ctrl+A</code></td><td>Select all files in the file list</td></tr>
	<tr><td><code>Ctrl+B</code></td><td>Toggle the sidebar</td></tr>
	<tr><td><code>Ctrl+D</code></td><td>Open the Stamp Designer</td></tr>
	<tr><td><code>Ctrl+R</code></td><td>Reload stamps</td></tr>
	<tr><td><code>Ctrl+Shift+V</code></td><td>Verify a signed PDF file</td></tr>
	<tr><td><code>Delete</code></td><td>Remove selected files from the queue</td></tr>
	<tr><td><code>Ctrl+,</code></td><td>Open Settings</td></tr>
	<tr><td><code>Ctrl+H</code></td><td>Open README documentation</td></tr>
	<tr><td><code>F1</code></td><td>About SignPDF</td></tr>
	<tr><td><code>Ctrl+/</code></td><td>Show the keyboard shortcuts list</td></tr>
	<tr><td><code>Ctrl+Q</code></td><td>Quit the application</td></tr>
	</table>


<!-- ═══════════════════════════════════════════════════════════════════ -->
<!-- SECTION 12: TROUBLESHOOTING                                       -->
<!-- ═══════════════════════════════════════════════════════════════════ -->

<h1>12. Troubleshooting</h1>

<table>
<tr><th>Problem</th><th>Cause</th><th>Solution</th></tr>
<tr>
<td>App does not start</td>
<td>Missing Python dependency or incompatible version</td>
<td>Ensure Python 3.11+ is installed. Run <code>pip install -r requirements.txt</code> to install all dependencies. Check the log file at <code>~/.signpdf/logs/</code> for error details.</td>
</tr>
<tr>
<td>Signature is invalid in the PDF reader</td>
<td>Certificate not trusted by the verification app</td>
<td>Import your CA's root certificate into the verification app's trust store. Self-signed certificates are never trusted by default.</td>
</tr>
<tr>
<td>Stamp not visible on signed PDF</td>
<td>Stamp placed outside visible area or on wrong page</td>
<td>Check placement settings. Use the preview to verify stamp position before signing. Ensure the correct pages are selected.</td>
</tr>
<tr>
<td>P12 password rejected</td>
<td>Wrong password or corrupted P12 file</td>
<td>Double-check the password. Try opening the P12 in another tool (e.g. <code>openssl pkcs12 -info -in cert.p12</code>) to verify it. Clear the keyring entry if using a saved password.</td>
</tr>
<tr>
<td>PKCS#11 token not detected</td>
<td>Driver not installed or wrong library path</td>
<td>Verify the driver is installed. Check the library path in Settings. Ensure the token/card is inserted. Try different slot numbers.</td>
</tr>
<tr>
<td>Batch signing stops midway</td>
<td>One file caused an error</td>
<td>Check the batch report for the specific error. Common causes: corrupted PDF, file locked by another process, insufficient disk space. Fix the issue and re-sign the failed files.</td>
</tr>
	<tr>
	<td>Auto-detect places stamp in wrong location</td>
	<td>Multiple name matches or ambiguous text</td>
	<td>Add more specific name variants or template strings. Use Best match for one scored placement, Pages with relevant text for every matching page, or fixed/manual placement for problematic documents.</td>
	</tr>
	<tr>
	<td>Best match signs only one page</td>
	<td>Expected behavior</td>
	<td>Best match is singular by design. To sign all pages containing relevant text, switch the template page mode to Pages with relevant text.</td>
	</tr>
	<tr>
	<td>Pages with relevant text skips a file</td>
	<td>The configured PDF text was not found</td>
	<td>Check the template's text variants and match mode. Use full strings for strict matching, or partial/OCR mode only when the distinctive words are present in the PDF.</td>
	</tr>
	<tr>
	<td>A condition does not trigger</td>
	<td>The condition name was filled, but no filename/PDF text variant matched</td>
	<td>Condition name is only a label. Add at least one Filename variant or PDF text variant. If both are filled, both must match; clear one field if it should be ignored.</td>
	</tr>
	<tr>
	<td>A condition places the stamp next to the wrong text</td>
	<td>Filename variants were used to select the rule, but the PDF placement target is too broad or missing</td>
	<td>Put the actual PDF target text in PDF text variants. Use quoted multi-line text for a unique signature block.</td>
	</tr>
	<tr>
	<td>Manual signing overwrites the PDF</td>
	<td>Overwrite original is checked</td>
	<td>Select a separate Directory for the signed output before signing.</td>
	</tr>
<tr>
<td>Signed file is much larger than original</td>
<td>LTV data or high-resolution stamp</td>
<td>LTV embeds certificate chains and revocation data, which can add 50&ndash;200 KB per signature. Reduce stamp image resolution. Disable LTV if not needed.</td></tr>
<tr>
<td>Application is slow or freezes</td>
<td>Very large PDFs or too many files in queue</td>
<td>Process files in smaller batches. Close the preview when signing large batches. Reduce stamp complexity. Check available disk space and RAM.</td>
</tr>
</table>


<!-- ═══════════════════════════════════════════════════════════════════ -->
<!-- SECTION 13: FILE LOCATIONS                                        -->
<!-- ═══════════════════════════════════════════════════════════════════ -->

<h1>13. File Locations</h1>

<p>SignPDF stores its data in the <code>~/.signpdf/</code> directory:</p>
<table>
<tr><th>Path</th><th>Contents</th></tr>
<tr><td><code>~/.signpdf/config.json</code></td><td>Application settings (theme, language, TSA URLs, certificate paths, etc.)</td></tr>
<tr><td><code>~/.signpdf/stamps/</code></td><td>User-created stamp configurations (JSON files)</td></tr>
<tr><td><code>~/.signpdf/templates/</code></td><td>User-created signing templates (JSON files)</td></tr>
<tr><td><code>~/.signpdf/certificates/</code></td><td>Self-signed test certificates (P12 files)</td></tr>
<tr><td><code>~/.signpdf/profiles/</code></td><td>Signing profiles (identity, name variants)</td></tr>
<tr><td><code>~/.signpdf/logs/</code></td><td>Rotating log files (5 MB max, 3 backups)</td></tr>
<tr><td><code>signing_history.csv</code></td><td>Signing operation history log</td></tr>
</table>


<!-- ═══════════════════════════════════════════════════════════════════ -->
<!-- SECTION 14: ABOUT                                                 -->
<!-- ═══════════════════════════════════════════════════════════════════ -->

<h1>14. About</h1>

<p><b>SignPDF</b> &mdash; Digital PDF Signing Application</p>
<ul>
<li><b>Version:</b> 1.1.3</li>
<li><b>License:</b> GNU AGPL v3</li>
</ul>

<h2>Technology Stack</h2>
<table>
<tr><th>Component</th><th>Library</th></tr>
<tr><td>GUI Framework</td><td>PySide6 (Qt6)</td></tr>
<tr><td>PDF Engine</td><td>PyMuPDF (fitz)</td></tr>
<tr><td>Cryptographic Signing</td><td>pyHanko (PAdES)</td></tr>
<tr><td>Hardware Tokens</td><td>python-pkcs11</td></tr>
<tr><td>Certificate Operations</td><td>cryptography</td></tr>
<tr><td>Image Processing</td><td>Pillow (PIL)</td></tr>
<tr><td>PDF Generation</td><td>reportlab</td></tr>
<tr><td>OCR (optional)</td><td>Tesseract</td></tr>
<tr><td>Document Conversion (optional)</td><td>LibreOffice</td></tr>
</table>

<br><br>
<p style="text-align: center; color: {_c['text-tertiary']}; font-size: 12px;">
End of help documentation. For additional support, check the log files at <code>~/.signpdf/logs/</code>.
</p>

</body>
</html>"""

    # ── Settings tab helper methods ──────────────────────────────────────────

    def _copy_log_to_clipboard(self):
        """Copy log content to clipboard."""
        QApplication.clipboard().setText(self.log_view.toPlainText())
        self._log("Log copied to clipboard.")

    def _st_hex_color(self, value: str) -> str:
        value = (value or "").strip()
        if len(value) == 7 and value.startswith("#"):
            try:
                int(value[1:], 16)
                return value.upper()
            except ValueError:
                return ""
        return ""

    def _st_current_appearance_theme(self) -> str:
        if hasattr(self, "_st_appearance_theme_combo"):
            return self._st_appearance_theme_combo.currentData() or "light"
        return "dark" if self.settings.theme == "dark" else "light"

    def _st_selected_app_icon_color(self) -> str:
        if hasattr(self, "_st_app_icon_color_combo"):
            return normalize_app_icon_color(self._st_app_icon_color_combo.currentData())
        return normalize_app_icon_color(getattr(self.settings, "app_icon_color", "blue"))

    def _st_update_app_icon_preview(self):
        if not hasattr(self, "_st_app_icon_preview"):
            return
        pixmap = QPixmap(app_icon_path(color=self._st_selected_app_icon_color()))
        if pixmap.isNull():
            self._st_app_icon_preview.clear()
            return
        self._st_app_icon_preview.setPixmap(
            pixmap.scaled(
                38, 38,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def _st_update_appearance_color_swatch(self, token: str):
        if not hasattr(self, "_st_ui_color_edits") or token not in self._st_ui_color_edits:
            return
        value = self._st_hex_color(self._st_ui_color_edits[token].text())
        theme_key = self._st_current_appearance_theme()
        c = get_colors(theme_key == "dark")
        btn = self._st_ui_color_buttons.get(token)
        if not btn:
            return
        if value:
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {value}; "
                f"border: 1px solid {c['border-default']}; border-radius: {RADIUS['sm']}px; }}"
            )
        else:
            btn.setStyleSheet(
                f"QPushButton {{ background-color: transparent; "
                f"border: 1px dashed {c['error-500']}; border-radius: {RADIUS['sm']}px; }}"
            )

    def _st_load_appearance_color_values(self):
        if not hasattr(self, "_st_ui_color_edits"):
            return
        theme_key = self._st_current_appearance_theme()
        self._st_appearance_theme_key = theme_key
        dark = theme_key == "dark"
        base = get_base_colors(dark)
        overrides = getattr(self.settings, "ui_color_overrides", {}) or {}
        theme_overrides = overrides.get(theme_key, {}) if isinstance(overrides, dict) else {}
        if not isinstance(theme_overrides, dict):
            theme_overrides = {}
        for token, edit in self._st_ui_color_edits.items():
            value = self._st_hex_color(theme_overrides.get(token, "")) or base.get(token, "#000000")
            edit.blockSignals(True)
            edit.setText(value.upper())
            edit.blockSignals(False)
            self._st_update_appearance_color_swatch(token)

    def _st_store_appearance_colors_for_theme(self, theme_key: str):
        if not hasattr(self, "_st_ui_color_edits"):
            return
        theme_key = theme_key if theme_key in ("light", "dark") else "light"
        overrides = getattr(self.settings, "ui_color_overrides", {}) or {}
        if not isinstance(overrides, dict):
            overrides = {}
        clean_overrides = {
            "light": dict(overrides.get("light", {}) or {}),
            "dark": dict(overrides.get("dark", {}) or {}),
        }
        base = get_base_colors(theme_key == "dark")
        theme_overrides = dict(clean_overrides.get(theme_key, {}))
        for derived_token in (
            "ghost-button-bg",
            "ghost-button-hover",
            "ghost-button-text",
            "ghost-button-border",
        ):
            theme_overrides.pop(derived_token, None)
        for token, edit in self._st_ui_color_edits.items():
            value = self._st_hex_color(edit.text())
            if value and value != base.get(token, "").upper():
                theme_overrides[token] = value
            else:
                theme_overrides.pop(token, None)
        clean_overrides[theme_key] = theme_overrides
        self.settings.ui_color_overrides = clean_overrides

    def _st_on_appearance_theme_changed(self, index: int):
        previous = getattr(self, "_st_appearance_theme_key", None)
        if previous:
            self._st_store_appearance_colors_for_theme(previous)
        self._st_appearance_theme_key = self._st_current_appearance_theme()
        self._st_load_appearance_color_values()

    def _st_pick_ui_color(self, token: str):
        if not hasattr(self, "_st_ui_color_edits") or token not in self._st_ui_color_edits:
            return
        edit = self._st_ui_color_edits[token]
        current = self._st_hex_color(edit.text())
        if not current:
            current = get_base_colors(self._st_current_appearance_theme() == "dark").get(token, "#000000")
        chosen = QColorDialog.getColor(QColor(current), self, "Choose color")
        if chosen.isValid():
            edit.setText(chosen.name().upper())

    def _st_collect_appearance_settings(self):
        self._st_store_appearance_colors_for_theme(self._st_current_appearance_theme())

        if hasattr(self, "_st_ui_default_font_check"):
            if self._st_ui_default_font_check.isChecked():
                self.settings.ui_font_family = ""
            else:
                self.settings.ui_font_family = self._st_ui_font_combo.currentFont().family()
        if hasattr(self, "_st_ui_font_size_delta_spin"):
            self.settings.ui_font_size_delta = self._st_ui_font_size_delta_spin.value()
            self.settings.ui_spacing_scale = round(self._st_ui_spacing_scale_spin.value(), 2)
            self.settings.ui_radius_scale = round(self._st_ui_radius_scale_spin.value(), 2)
        if hasattr(self, "_st_app_icon_color_combo"):
            self.settings.app_icon_color = self._st_selected_app_icon_color()

    def _st_apply_appearance_from_tab(self):
        self._st_collect_appearance_settings()
        self.settings.save()
        self._apply_theme()
        apply_application_icon(QApplication.instance(), settings=self.settings)
        if hasattr(self, "_sidebar"):
            self._sidebar.reload_logo_icon()
        self._st_load_appearance_color_values()
        self._log("Appearance settings applied.")

    def _st_reset_appearance_from_tab(self):
        self.settings.ui_color_overrides = {"light": {}, "dark": {}}
        self.settings.ui_font_family = ""
        self.settings.ui_font_size_delta = 0
        self.settings.ui_spacing_scale = 1.0
        self.settings.ui_radius_scale = 1.0
        self.settings.app_icon_color = "blue"
        if hasattr(self, "_st_ui_default_font_check"):
            self._st_ui_default_font_check.setChecked(True)
        if hasattr(self, "_st_ui_font_size_delta_spin"):
            self._st_ui_font_size_delta_spin.setValue(0)
            self._st_ui_spacing_scale_spin.setValue(1.0)
            self._st_ui_radius_scale_spin.setValue(1.0)
        if hasattr(self, "_st_app_icon_color_combo"):
            index = self._st_app_icon_color_combo.findData("blue")
            self._st_app_icon_color_combo.setCurrentIndex(index if index >= 0 else 0)
            self._st_update_app_icon_preview()
        self.settings.save()
        self._st_load_appearance_color_values()
        self._apply_theme()
        apply_application_icon(QApplication.instance(), settings=self.settings)
        if hasattr(self, "_sidebar"):
            self._sidebar.reload_logo_icon()
        self._log("Appearance settings reset.")

    def _save_settings_from_tab(self):
        """Apply settings from the inline settings tab."""
        new_lang = self._st_lang_combo.currentData()
        self.settings.theme = self._st_theme_combo.currentData()
        self.settings.language = new_lang
        self.settings.pkcs11_lib = self._st_pkcs11_lib_edit.text()
        self.settings.pkcs11_slot = self._st_slot_spin.value()
        if hasattr(self, "_st_pkcs11_cert_label_edit"):
            self.settings.pkcs11_cert_label = self._st_pkcs11_cert_label_edit.text().strip()
            self.settings.pkcs11_key_label = self._st_pkcs11_key_label_edit.text().strip()
            self.settings.pkcs11_cert_id_hex = self._st_pkcs11_cert_id_edit.text().strip().upper()
            self.settings.pkcs11_key_id_hex = self._st_pkcs11_key_id_edit.text().strip().upper()
            self.settings.pkcs11_token_label = self._st_pkcs11_token_label_edit.text().strip()
        self.settings.tsa_url = self._st_tsa_edit.text()
        self.settings.tsa_urls = [
            u.strip() for u in self._st_tsa_urls_edit.toPlainText().split("\n")
            if u.strip()
        ]
        self.settings.trust_store_paths = [
            p.strip() for p in self._st_trust_store_edit.toPlainText().split("\n")
            if p.strip()
        ]
        self.settings.soffice_path = self._st_soffice_edit.text().strip()
        self.settings.enable_ltv = self._st_ltv_check.isChecked()
        if hasattr(self, "_st_auto_signing_preference_combo"):
            self.settings.auto_signing_preference = (
                self._st_auto_signing_preference_combo.currentData() or "token_first"
            )
        if hasattr(self, "_st_pades_profile_combo"):
            self.settings.pades_profile = self._st_pades_profile_combo.currentData() or "standard"
        if hasattr(self, "_st_qualified_signing_check"):
            self.settings.qualified_signing_enabled = self._st_qualified_signing_check.isChecked()
            self.settings.qualified_require_tsa = self._st_qualified_tsa_check.isChecked()
            self.settings.qualified_require_ltv = self._st_qualified_ltv_check.isChecked()
        # Sync show-default fields into self.settings before save
        # (they are already applied live via _st_toggle_show_default_*, but
        #  self.settings must reflect the current state for a clean save)
        if hasattr(self, '_st_chk_show_default_stamps'):
            self.settings.show_default_stamps = self._st_chk_show_default_stamps.isChecked()
            self.settings.show_default_templates = self._st_chk_show_default_templates.isChecked()
        self._st_collect_appearance_settings()
        self.settings.save()
        self._apply_theme()
        apply_application_icon(QApplication.instance(), settings=self.settings)
        if hasattr(self, "_sidebar"):
            self._sidebar.reload_logo_icon()
        self._set_language(new_lang)
        self.file_list.set_soffice_path(self.settings.soffice_path)
        self.file_list.set_output_dir(self.settings.output_dir)
        for k, act in self._theme_actions.items():
            act.setChecked(k == self.settings.theme)
        self._log(tr("log_settings_saved"))

    def _on_settings_theme_changed(self, index):
        """Instant-apply theme when combo changes in Settings tab."""
        theme_key = self._st_theme_combo.currentData()
        if theme_key and theme_key != self.settings.theme:
            self.settings.theme = theme_key
            self.settings.save()
            self._apply_theme()
            for k, act in self._theme_actions.items():
                act.setChecked(k == theme_key)
            if hasattr(self, '_settings_theme_actions'):
                for k, act in self._settings_theme_actions.items():
                    act.setChecked(k == theme_key)

    def _on_settings_lang_changed(self, index):
        """Instant-apply language when combo changes in Settings tab."""
        lang_code = self._st_lang_combo.currentData()
        if lang_code:
            self._set_language(lang_code)

    def _on_settings_theme_seg_changed(self, index):
        """Instant-apply theme from SegmentedControl (0=light, 1=dark)."""
        theme_key = "dark" if index == 1 else "light"
        # Sync hidden combo for save compatibility
        if hasattr(self, '_st_theme_combo'):
            self._st_theme_combo.setCurrentIndex(index)
        if hasattr(self, '_st_appearance_theme_combo'):
            self._st_appearance_theme_combo.setCurrentIndex(index)
        if theme_key != self.settings.theme:
            self.settings.theme = theme_key
            self.settings.save()
            self._apply_theme()
            for k, act in self._theme_actions.items():
                act.setChecked(k == theme_key)

    def _st_update_hidden_info(self):
        """Update the hidden-count info label in inline settings tab."""
        if not hasattr(self, '_st_lbl_hidden_info'):
            return
        settings = AppSettings.load()
        parts = []
        n_s = len(settings.hidden_default_stamps)
        n_t = len(settings.hidden_default_templates)
        if n_s:
            parts.append(tr("mgmt_hidden_count", n=n_s))
        if n_t:
            parts.append(tr("mgmt_hidden_templates_count", n=n_t))
        self._st_lbl_hidden_info.setText("  |  ".join(parts) if parts else "")

    def _st_toggle_show_default_stamps(self, checked: bool):
        """Immediately apply show/hide default stamps toggle."""
        self._stamp_repo.set_show_defaults(checked)
        self.settings.show_default_stamps = checked
        self._st_update_hidden_info()
        log.info(f"Show default stamps toggled: {checked}")

    def _st_toggle_show_default_templates(self, checked: bool):
        """Immediately apply show/hide default templates toggle."""
        self._template_repo.set_show_defaults(checked)
        self.settings.show_default_templates = checked
        self._st_update_hidden_info()
        log.info(f"Show default templates toggled: {checked}")

    def _st_restore_default_stamps(self):
        """Restore all hidden default stamps from inline settings tab."""
        if self._styled_confirm(tr("confirm_title"), tr("mgmt_restore_stamps_confirm")):
            self._stamp_repo.restore_defaults()
            self._st_update_hidden_info()

    def _st_restore_default_templates(self):
        """Restore all hidden default templates from inline settings tab."""
        if self._styled_confirm(tr("confirm_title"), tr("mgmt_restore_templates_confirm")):
            self._template_repo.restore_defaults()
            self._st_update_hidden_info()

    def _st_reset_all_user_data(self):
        """Full reset: delete all user data from inline settings tab."""
        if self._styled_confirm(tr("confirm_title"), tr("mgmt_reset_all_confirm")):
            from ..core.config import reset_all_user_data
            reset_all_user_data()
            self._stamp_repo.reload()
            self._template_repo.reload()
            self.settings = AppSettings()
            self.settings.save()
            self._stamp_repo.stamps_changed.emit("")
            self._template_repo.templates_changed.emit("")
            self._st_update_hidden_info()
            self._log(tr("mgmt_reset_all_done"))

    def _export_config(self):
        """Export all configuration to ZIP file."""
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(
            self, tr("mgmt_export_title"), "signpdf_config.zip", "ZIP (*.zip)")
        if path:
            try:
                from ..core.config_export import export_config
                export_config(path)
                _styled_info(self, tr("mgmt_export_done_title"),
                             tr("mgmt_export_done", path=path))
            except Exception as e:
                _styled_info(self, tr("error"), str(e))

    def _import_config(self):
        """Import configuration from ZIP file."""
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(
            self, tr("mgmt_import_title"), "", "ZIP (*.zip)")
        if path:
            try:
                from ..core.config_export import import_config
                summary = import_config(path, merge=True)
                msg = tr("mgmt_import_done",
                         settings="\u2713" if summary["settings"] else "\u2014",
                         stamps=summary["stamps"],
                         templates=summary["templates"])
                _styled_info(self, tr("mgmt_import_done_title"), msg)
                # Reload settings
                self.settings = AppSettings.load()
                self._stamp_repo.reload()
                self._template_repo.reload()
                self._stamp_repo.stamps_changed.emit("")
                self._template_repo.templates_changed.emit("")
                self._apply_theme()
            except Exception as e:
                _styled_info(self, tr("error"), str(e))

    def _settings_browse_pkcs11(self):
        """Browse for PKCS#11 library from settings tab."""
        start_dir = ""
        current = self._st_pkcs11_lib_edit.text().strip()
        if current and os.path.isdir(os.path.dirname(current)):
            start_dir = os.path.dirname(current)
        elif os.path.isdir("/usr/local/lib"):
            start_dir = "/usr/local/lib"
        dlg = QFileDialog(self, tr("settings_browse_pkcs11"), start_dir,
                          "Libraries (*.so *.dylib *.dll);;All Files (*)")
        dlg.setOption(QFileDialog.Option.DontUseNativeDialog, True)
        dlg.setFilter(dlg.filter() | QDir.Filter.Hidden)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            files = dlg.selectedFiles()
            if files:
                self._st_pkcs11_lib_edit.setText(files[0])

    def _settings_open_pkcs11_setup(self):
        """Open the guided PKCS#11 setup/diagnostic dialog."""
        if hasattr(self, "_st_pkcs11_lib_edit"):
            self.settings.pkcs11_lib = self._st_pkcs11_lib_edit.text().strip()
        if hasattr(self, "_st_slot_spin"):
            self.settings.pkcs11_slot = self._st_slot_spin.value()
        dlg = PKCS11SetupDialog(self.settings, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        selection = dlg.selected_configuration()
        if not selection:
            return

        was_connected = bool(getattr(self.pkcs11, "is_connected", False))
        old_signature = (
            getattr(self.settings, "pkcs11_lib", ""),
            getattr(self.settings, "pkcs11_slot", 0),
            getattr(self.settings, "pkcs11_cert_id_hex", ""),
        )
        self.settings.pkcs11_lib = str(selection.get("pkcs11_lib", self.settings.pkcs11_lib)).strip()
        if "pkcs11_provider_id" in selection:
            self.settings.pkcs11_provider_id = str(selection.get("pkcs11_provider_id", "auto") or "auto")
        self.settings.pkcs11_slot = int(selection.get("pkcs11_slot", self.settings.pkcs11_slot) or 0)
        for key in (
            "pkcs11_token_label",
            "pkcs11_cert_label",
            "pkcs11_key_label",
            "pkcs11_cert_id_hex",
            "pkcs11_key_id_hex",
        ):
            if key in selection:
                setattr(self.settings, key, str(selection.get(key, "") or ""))
        self.settings.save()
        self._sync_pkcs11_selection_fields()
        new_signature = (
            getattr(self.settings, "pkcs11_lib", ""),
            getattr(self.settings, "pkcs11_slot", 0),
            getattr(self.settings, "pkcs11_cert_id_hex", ""),
        )
        if was_connected and old_signature != new_signature:
            self.pkcs11.close_session()
            self._update_token_status()
        self._log(
            "PKCS#11 setup applied: "
            f"{self.settings.pkcs11_lib} | slot {self.settings.pkcs11_slot}"
        )
        if selection.get("pkcs11_cert_id_hex"):
            self._log(
                "PKCS#11 certificate selected: "
                f"{selection.get('pkcs11_cert_label') or selection.get('pkcs11_cert_id_hex')}"
            )
        _styled_info(self, "Token setup", "PKCS#11 token settings were applied.")

    def _append_unique_lines(self, edit: QTextEdit, values: List[str]) -> None:
        """Append non-empty unique values to a newline-delimited settings field."""
        existing = [
            line.strip()
            for line in edit.toPlainText().splitlines()
            if line.strip()
        ]
        seen = set(existing)
        for value in values:
            value = value.strip()
            if value and value not in seen:
                existing.append(value)
                seen.add(value)
        edit.setPlainText("\n".join(existing))

    def _settings_add_tsa_url(self):
        """Add a TSA URL manually to the fallback list."""
        current = self._st_tsa_edit.text().strip() if hasattr(self, "_st_tsa_edit") else ""
        text, ok = QInputDialog.getText(
            self,
            tr("settings_tsa_add_url_title"),
            tr("settings_tsa_add_url_label"),
            QLineEdit.EchoMode.Normal,
            current or "http://",
        )
        if not ok:
            return
        url = text.strip()
        if not url:
            return
        if hasattr(self, "_st_tsa_edit") and not self._st_tsa_edit.text().strip():
            self._st_tsa_edit.setText(url)
        self._append_unique_lines(self._st_tsa_urls_edit, [url])

    def _settings_add_trust_store_paths(self):
        """Add CA certificate files to the trusted CA list."""
        start_dir = os.path.expanduser("~")
        existing_paths = [
            line.strip()
            for line in self._st_trust_store_edit.toPlainText().splitlines()
            if line.strip()
        ]
        for path in existing_paths:
            folder = os.path.dirname(path)
            if folder and os.path.isdir(folder):
                start_dir = folder
                break
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            tr("settings_trust_store_browse"),
            start_dir,
            tr("filter_ca_certificates"),
        )
        if paths:
            self._append_unique_lines(self._st_trust_store_edit, paths)

    def _settings_browse_soffice(self):
        """Browse for soffice binary from settings tab."""
        import platform
        system = platform.system()
        if system == "Darwin":
            start_dir = "/Applications"
            filters = "All Files (*)"
        elif system == "Windows":
            start_dir = os.environ.get("ProgramFiles", "C:\\")
            filters = "Executabile (*.exe);;All Files (*)"
        else:
            start_dir = "/usr/bin"
            filters = "All Files (*)"
        current = self._st_soffice_edit.text().strip()
        if current and os.path.isdir(os.path.dirname(current)):
            start_dir = os.path.dirname(current)
        path, _ = QFileDialog.getOpenFileName(self, tr("settings_browse_soffice"), start_dir, filters)
        if path:
            self._st_soffice_edit.setText(path)
            self._refresh_settings_lo_status()

    def _settings_autodetect_soffice(self):
        """Auto-detect LibreOffice from settings tab."""
        _c = get_colors(self.settings.theme == "dark")
        from ..core.converter import find_libreoffice
        found = find_libreoffice()
        if found:
            self._st_soffice_edit.setText(found)
            self._st_lo_test_result.setText(tr("settings_lo_autodetect_found", path=found))
            self._st_lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['success-500']};")
        else:
            self._st_lo_test_result.setText(tr("settings_lo_autodetect_not_found"))
            self._st_lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['warning-500']};")
        self._refresh_settings_lo_status()

    def _settings_test_soffice(self):
        """Test LibreOffice installation from settings tab."""
        import subprocess
        _c = get_colors(self.settings.theme == "dark")
        path = self._st_soffice_edit.text().strip()
        if not path:
            from ..core.converter import find_libreoffice
            path = find_libreoffice()
        if not path:
            self._st_lo_test_result.setText(tr("settings_lo_no_path"))
            self._st_lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['error-500']};")
            return
        if not os.path.isfile(path):
            self._st_lo_test_result.setText(tr("settings_lo_file_not_found", path=path))
            self._st_lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['error-500']};")
            return
        try:
            result = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=15)
            version = result.stdout.strip() or result.stderr.strip()
            if version:
                self._st_lo_test_result.setText(f"\u2705 {version}")
                self._st_lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['success-500']};")
            else:
                self._st_lo_test_result.setText(tr("settings_lo_responded", code=result.returncode))
                self._st_lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['success-500']};")
        except subprocess.TimeoutExpired:
            self._st_lo_test_result.setText(tr("settings_lo_timeout"))
            self._st_lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['warning-500']};")
        except Exception as e:
            self._st_lo_test_result.setText(tr("settings_lo_error", error=e))
            self._st_lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['error-500']};")

    def _refresh_settings_lo_status(self):
        """Update LibreOffice status on settings tab."""
        from ..core.converter import find_libreoffice
        _c = get_colors(self.settings.theme == "dark")
        custom = self._st_soffice_edit.text().strip()
        found = find_libreoffice(custom)
        if found:
            self._st_lo_status.setText(tr("settings_lo_found", path=found))
            self._st_lo_status.setStyleSheet(
                f"padding: 0 12px; border-radius: {RADIUS['sm']}px; font-size: 12px; min-height: 34px; max-height: 34px; "
                f"background-color: {_c['success-50']}; border: 1px solid {_c['success-500']}; color: {_c['success-500']};")
        else:
            self._st_lo_status.setText(tr("settings_lo_not_found"))
            self._st_lo_status.setStyleSheet(
                f"padding: 0 12px; border-radius: {RADIUS['sm']}px; font-size: 12px; min-height: 34px; max-height: 34px; "
                f"background-color: {_c['warning-50']}; border: 1px solid {_c['warning-500']}; color: {_c['warning-500']};")

    def _refresh_settings_ocr_status(self):
        """Check Tesseract availability on settings tab."""
        import shutil
        tess = shutil.which("tesseract")
        if not tess:
            import platform as _p
            _candidates = []
            if _p.system() == "Darwin":
                _candidates = ["/opt/homebrew/bin/tesseract", "/usr/local/bin/tesseract"]
            elif _p.system() == "Windows":
                _candidates = [r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                               r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"]
            else:
                _candidates = ["/usr/bin/tesseract", "/usr/local/bin/tesseract"]
            for _cand in _candidates:
                if os.path.isfile(_cand):
                    tess = _cand
                    break
        _c = get_colors(self.settings.theme == "dark")
        _found_style = (
            f"padding: 0 12px; border-radius: {RADIUS['sm']}px; font-size: 12px; min-height: 34px; max-height: 34px; "
            f"background-color: {_c['success-50']}; border: 1px solid {_c['success-500']}; color: {_c['success-500']};")
        _missing_style = (
            f"padding: 0 12px; border-radius: {RADIUS['sm']}px; font-size: 12px; min-height: 34px; max-height: 34px; "
            f"background-color: {_c['warning-50']}; border: 1px solid {_c['warning-500']}; color: {_c['warning-500']};")
        if tess:
            import subprocess
            try:
                ver = subprocess.check_output([tess, "--version"], stderr=subprocess.STDOUT, timeout=5).decode().split("\n")[0]
                self._st_ocr_status.setText(f"\u2705 Tesseract found: {ver}")
                self._st_ocr_status.setStyleSheet(_found_style)
            except Exception:
                self._st_ocr_status.setText(f"\u2705 Tesseract: {tess}")
                self._st_ocr_status.setStyleSheet(_found_style)
        else:
            self._st_ocr_status.setText(tr("settings_ocr_not_found"))
            self._st_ocr_status.setStyleSheet(_missing_style)

    def _st_test_tesseract(self):
        """Test Tesseract OCR availability and show result."""
        self._refresh_settings_ocr_status()

    # ── Install helpers (LibreOffice / Tesseract) ─────────────────────────

    def _st_install_lo_mac(self):
        """Install LibreOffice via Homebrew on macOS."""
        import subprocess
        _c = get_colors(self.settings.theme == "dark")
        try:
            subprocess.Popen([
                "osascript", "-e",
                'tell application "Terminal" to do script '
                '"brew install --cask libreoffice && echo \'\\n\u2705 LibreOffice installed successfully!\'"',
            ])
            self._st_lo_test_result.setText(tr("settings_lo_installing"))
            self._st_lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['primary-500']};")
        except Exception as e:
            self._st_lo_test_result.setText(f"\u274c {e}")
            self._st_lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['error-500']};")

    def _st_install_lo_win(self):
        """Open LibreOffice download page on Windows."""
        import webbrowser
        webbrowser.open("https://www.libreoffice.org/download/download-libreoffice/")

    def _st_install_lo_linux(self):
        """Install LibreOffice via apt on Linux."""
        import subprocess
        _c = get_colors(self.settings.theme == "dark")
        try:
            subprocess.Popen([
                "x-terminal-emulator", "-e",
                "bash", "-c",
                "sudo apt install -y libreoffice && echo '\\n\u2705 LibreOffice installed!' && read -p 'Press Enter to close...'",
            ])
            self._st_lo_test_result.setText(tr("settings_lo_installing"))
            self._st_lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['primary-500']};")
        except Exception:
            try:
                subprocess.Popen([
                    "gnome-terminal", "--",
                    "bash", "-c",
                    "sudo apt install -y libreoffice && echo '\\n\u2705 LibreOffice installed!' && read -p 'Press Enter to close...'",
                ])
                self._st_lo_test_result.setText(tr("settings_lo_installing"))
                self._st_lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['primary-500']};")
            except Exception as e:
                self._st_lo_test_result.setText(f"\u274c {e}")
                self._st_lo_test_result.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['error-500']};")

    def _st_install_tesseract(self):
        """Install Tesseract via Homebrew on macOS."""
        import subprocess
        _c = get_colors(self.settings.theme == "dark")
        try:
            subprocess.Popen([
                "osascript", "-e",
                'tell application "Terminal" to do script '
                '"brew install tesseract && echo \'\\n\u2705 Tesseract installed successfully!\'"',
            ])
            self._st_ocr_status.setText(tr("settings_ocr_installing"))
            self._st_ocr_status.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['primary-500']};")
        except Exception as e:
            self._st_ocr_status.setText(f"\u274c {e}")
            self._st_ocr_status.setStyleSheet(f"font-size: 11px; padding: 4px; color: {_c['error-500']};")

    def _open_folder_path(self, path: str):
        """Open a folder in the system file manager."""
        import subprocess, platform
        try:
            os.makedirs(path, exist_ok=True)
            if platform.system() == "Darwin":
                subprocess.Popen(["open", path])
            elif platform.system() == "Windows":
                subprocess.Popen(["explorer", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception:
            pass

    def _reset_all_settings(self):
        """Reset all settings to defaults."""
        if _styled_question(self, tr("confirm_title"), tr("settings_reset_confirm")):
            default = AppSettings()
            self.settings.__dict__.update(default.__dict__)
            self.settings.save()
            self._apply_theme()
            self._log("Settings reset to defaults.")

    # ── Settings Tab: Management helpers ─────────────────────────────────

    def _propagate_name_variants(self, profile):
        """Propagate name_variants from profile to settings, ALL stamps, ALL templates."""
        if not hasattr(profile, 'name_variants') or not profile.name_variants:
            return
        variants = list(profile.name_variants)

        # ── 1. Save to settings (so _apply_template can use as fallback) ──
        self.settings.name_variants = list(variants)
        self.settings.save()

        # ── 2. Apply to ALL stamps in memory ──
        for sname, cfg in self.stamps.items():
            if hasattr(cfg, 'placement') and hasattr(cfg.placement, 'auto_detect'):
                cfg.placement.auto_detect.name_variants = list(variants)
        log.info(f"Propagated name_variants to {len(self.stamps)} stamps: {variants}")

        # ── 3. Apply to ALL templates in memory and save user templates ──
        if hasattr(self, '_template_repo'):
            for tid, t in self._template_repo.all().items():
                t.name_variants = list(variants)
                if not t.builtin:
                    try:
                        self._template_repo.save(t)
                    except Exception as e:
                        log.warning(f"Could not save template '{t.name}': {e}")
            log.info(f"Propagated name_variants to templates: {variants}")

        # ── 4. Reload template combo (preserving selection) ──
        # NOTE: this reloads from disk — builtin templates lose variants in _templates dict.
        # That's OK because _apply_template uses settings.name_variants as fallback.
        self._load_template_combo()

    def _st_refresh_templates_list(self):
        """Refresh the template selector combo in the Template Manager tab."""
        self._tm_refresh_selector()

    def _sp_update_profile_header(self):
        """Update profile avatar and display name labels from current field values."""
        if not hasattr(self, '_sp_avatar'):
            return
        last = self._sp_last_name_edit.text().strip() if hasattr(self, '_sp_last_name_edit') else ""
        first = self._sp_first_name_edit.text().strip() if hasattr(self, '_sp_first_name_edit') else ""
        full_name = f"{last} {first}".strip() or "?"
        # Compute initials (up to 2 chars)
        parts = full_name.split()
        initials = "".join(p[0].upper() for p in parts[:2]) if parts and parts[0] != "?" else "?"
        self._sp_avatar.setText(initials)
        self._sp_display_name_lbl.setText(full_name if full_name != "?" else "New Profile")
        # Build role subtitle from titles + organizations
        role_parts = []
        if hasattr(self, '_sp_titles_list') and self._sp_titles_list.count():
            role_parts.append(self._sp_titles_list.item(0).text())
        if hasattr(self, '_sp_orgs_list') and self._sp_orgs_list.count():
            role_parts.append(self._sp_orgs_list.item(0).text())
        self._sp_role_lbl.setText(" \u00b7 ".join(role_parts) if role_parts else "Signer Profile")

    def _sp_load_profile_fields(self):
        """Load single profile data into the settings tab form."""
        p = load_profile()
        self._sp_last_name_edit.setText(p.last_name or "")
        self._sp_first_name_edit.setText(p.first_name or "")
        self._sp_titles_list.clear()
        for t in p.titles:
            self._sp_titles_list.addItem(t)
        self._sp_orgs_list.clear()
        for o in p.organizations:
            self._sp_orgs_list.addItem(o)
        self._sp_emails_list.clear()
        for e in p.emails:
            self._sp_emails_list.addItem(e)
        self._sp_reasons_list.clear()
        for r in p.reasons:
            self._sp_reasons_list.addItem(r)
        self._sp_logos_list.clear()
        for lg in p.logos:
            self._sp_logos_list.addItem(lg)
        self._sp_variants_edit.setPlainText(
            "\n".join(p.name_variants) if p.name_variants else ""
        )
        # Load custom fields
        self._sp_clear_custom_fields()
        for cf in p.custom_fields:
            self._sp_add_custom_field(cf.get("name", ""), cf.get("value", ""))
        # Rebuild tag displays and header
        if hasattr(self, '_sp_tag_rebuilders'):
            for rebuilder in self._sp_tag_rebuilders:
                rebuilder()
        self._sp_update_profile_header()

    def _sp_save_profile(self):
        """Save single profile from the settings tab form."""
        p = load_profile()
        p.last_name = self._sp_last_name_edit.text().strip()
        p.first_name = self._sp_first_name_edit.text().strip()
        p.titles = [self._sp_titles_list.item(i).text()
                    for i in range(self._sp_titles_list.count())]
        p.organizations = [self._sp_orgs_list.item(i).text()
                           for i in range(self._sp_orgs_list.count())]
        p.emails = [self._sp_emails_list.item(i).text()
                    for i in range(self._sp_emails_list.count())]
        p.reasons = [self._sp_reasons_list.item(i).text()
                     for i in range(self._sp_reasons_list.count())]
        p.logos = [self._sp_logos_list.item(i).text()
                  for i in range(self._sp_logos_list.count())]
        p.name_variants = [
            v.strip() for v in self._sp_variants_edit.toPlainText().strip().split("\n")
            if v.strip()
        ]
        # Collect custom fields
        p.custom_fields = []
        for name_edit, value_edit in self._sp_custom_field_rows:
            fname = name_edit.text().strip()
            fval = value_edit.text().strip()
            if fname:
                p.custom_fields.append({"name": fname, "value": fval})
        save_profile(p)
        self.statusBar().showMessage("\u2705 Profile saved", 3000)
        # Refresh stamp designer logo suggestions
        if hasattr(self, '_designer') and self._designer:
            self._designer.set_logo_suggestions(self._collect_logo_suggestions())

    def _sp_add_list_item(self, list_widget, label="Item"):
        """Add an editable item to a QListWidget via input dialog."""
        text, ok = QInputDialog.getText(self, f"Add {label}", f"{label}:")
        if ok and text.strip():
            from PySide6.QtWidgets import QListWidgetItem
            item = QListWidgetItem(text.strip())
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
            list_widget.addItem(item)

    def _sp_remove_list_item(self, list_widget):
        """Remove the selected item from a QListWidget."""
        row = list_widget.currentRow()
        if row >= 0:
            list_widget.takeItem(row)

    def _sp_edit_list_item(self, list_widget):
        """Edit the selected item in a QListWidget via input dialog."""
        row = list_widget.currentRow()
        if row < 0:
            return
        item = list_widget.item(row)
        text, ok = QInputDialog.getText(
            self, "Edit", "Value:", text=item.text()
        )
        if ok and text.strip():
            item.setText(text.strip())

    def _sp_browse_and_add_logo(self):
        """Browse for a logo file and add it to the logos list."""
        path, _ = QFileDialog.getOpenFileName(
            self, tr("profile_logo_browse"),
            str(Path.home()),
            "Images (*.png *.jpg *.jpeg *.svg *.bmp);;All files (*)",
        )
        if path:
            self._sp_logos_list.addItem(path)
            # Trigger tag rebuild which includes preview
            rebuild_fn = getattr(self, '_sp_rebuild__sp_logos_list', None)
            if rebuild_fn:
                rebuild_fn()

    def _sp_update_logo_previews(self):
        """Update logo preview thumbnails in the Profile tab."""
        # Called after tag rebuild — no-op, previews are in tags now
        pass

    def _sp_add_custom_field(self, name="", value=""):
        """Add a custom field row (Field Name + Value) to the profile form."""
        row_layout = QHBoxLayout()
        row_layout.setSpacing(4)
        row_layout.setContentsMargins(0, 0, 0, 0)
        name_edit = QLineEdit()
        name_edit.setPlaceholderText("Field name (= tag)")
        name_edit.setFixedWidth(130)
        name_edit.setText(name)
        name_edit.setStyleSheet(self._profile_input_qss())
        row_layout.addWidget(name_edit)
        value_edit = QLineEdit()
        value_edit.setPlaceholderText("Value")
        value_edit.setText(value)
        value_edit.setStyleSheet(self._profile_input_qss())
        row_layout.addWidget(value_edit, 1)
        row_w = QWidget()
        row_w.setLayout(row_layout)
        self._sp_custom_fields_container.addWidget(row_w)
        self._sp_custom_field_rows.append((name_edit, value_edit))

    def _sp_remove_custom_field(self):
        """Remove the last custom field row."""
        if self._sp_custom_field_rows:
            self._sp_custom_field_rows.pop()
            item = self._sp_custom_fields_container.takeAt(
                self._sp_custom_fields_container.count() - 1
            )
            if item and item.widget():
                item.widget().deleteLater()

    def _sp_clear_custom_fields(self):
        """Remove all custom field rows."""
        while self._sp_custom_field_rows:
            self._sp_remove_custom_field()


    def _st_new_template(self):
        """Redirect to inline template manager new."""
        self._tm_new_template()

    def _st_edit_template(self):
        """Redirect: editing is now inline in the Template Manager tab."""
        pass

    def _st_remove_template(self):
        """Redirect to inline template manager delete."""
        self._tm_delete_template()

    # ── Template Manager inline editing helpers ──────────────────────────

    def _tm_refresh_selector(self, filter_pid: str = ""):
        """Refresh the template selector combo in the Template Manager tab.
        Shows ALL templates (no profile filtering).
        """
        if not hasattr(self, '_tm_selector'):
            return
        prev_tid = self._tm_selector.currentData() or ""
        self._tm_selector.blockSignals(True)
        self._tm_selector.clear()
        self._tm_selector.addItem("\u2014 " + (tr("template_select_hint") if tr("template_select_hint") != "template_select_hint"
                                               else "Select template..."), "")
        templates = self._template_repo.all()
        if hasattr(self, '_tm_count_badge'):
            count = len(templates)
            self._tm_count_badge.setText("1 template" if count == 1 else f"{count} templates")
            self._tm_count_badge.setStyleSheet(self._badge_qss("primary"))
        restore_idx = 0
        for tid, tmpl in templates.items():
            prefix = "\u25aa" if tmpl.builtin else "\u25b8"
            stamp_info = f" \u2192 {tmpl.stamp_name}" if tmpl.stamp_name else ""
            label = f"{prefix} {tmpl.name}{stamp_info}"
            self._tm_selector.addItem(label, tid)
            if tid == prev_tid:
                restore_idx = self._tm_selector.count() - 1
        if restore_idx > 0:
            self._tm_selector.setCurrentIndex(restore_idx)
        self._tm_selector.blockSignals(False)

        # Sync list widget
        if hasattr(self, '_tm_list_widget'):
            self._tm_list_widget.blockSignals(True)
            self._tm_list_widget.clear()
            for tid, tmpl in templates.items():
                mode_info = getattr(tmpl, 'signing_mode', 'auto') or 'auto'
                meta = f"{mode_info}"
                if tmpl.stamp_name:
                    meta += f" \u00b7 {tmpl.stamp_name}"
                display = f"{tmpl.name}\n{meta}"
                item = QListWidgetItem(tmpl.name)
                item.setData(Qt.ItemDataRole.UserRole, tid)
                item.setToolTip(meta)
                self._tm_list_widget.addItem(item)
            # Restore selection in list
            _list_restore = -1
            for i in range(self._tm_list_widget.count()):
                if self._tm_list_widget.item(i).data(Qt.ItemDataRole.UserRole) == prev_tid:
                    _list_restore = i
                    break
            if _list_restore >= 0:
                self._tm_list_widget.setCurrentRow(_list_restore)
            self._tm_list_widget.blockSignals(False)

        # If previous template no longer visible, reset editor
        if restore_idx <= 0:
            self._tm_current_tid = ""
            self._tm_stack.setCurrentIndex(0)
            if hasattr(self, '_tm_editor_title'):
                self._tm_editor_title.setText("")
        else:
            # Signals were blocked during setCurrentIndex — manually
            # trigger the handler so the editor gets populated.
            self._tm_on_template_selected(restore_idx)

    def _tm_on_list_row_changed(self, row: int):
        """Sync list widget selection to the hidden combo selector."""
        if row < 0 or not hasattr(self, '_tm_list_widget'):
            return
        item = self._tm_list_widget.item(row)
        if item is None:
            return
        tid = item.data(Qt.ItemDataRole.UserRole)
        # Find matching index in combo
        for i in range(self._tm_selector.count()):
            if self._tm_selector.itemData(i) == tid:
                self._tm_selector.setCurrentIndex(i)
                return

    def _tm_on_template_selected(self, index: int):
        """Load the selected template into the inline editor."""
        tid = self._tm_selector.itemData(index) if index >= 0 else ""
        if not tid:
            self._tm_stack.setCurrentIndex(0)  # show placeholder
            self._tm_current_tid = ""
            if hasattr(self, '_tm_editor_title'):
                self._tm_editor_title.setText("")
            if hasattr(self, '_tm_editor_badge'):
                self._tm_editor_badge.setText("No template")
                self._tm_editor_badge.setStyleSheet(self._badge_qss("neutral"))
            return
        tmpl = self._template_repo.get(tid)
        if tmpl is None:
            self._tm_stack.setCurrentIndex(0)
            self._tm_current_tid = ""
            if hasattr(self, '_tm_editor_title'):
                self._tm_editor_title.setText("")
            if hasattr(self, '_tm_editor_badge'):
                self._tm_editor_badge.setText("No template")
                self._tm_editor_badge.setStyleSheet(self._badge_qss("neutral"))
            return
        self._tm_load_template(tmpl, tid)
        self._tm_stack.setCurrentIndex(1)  # show editor
        if hasattr(self, '_tm_editor_title'):
            self._tm_editor_title.setText(tmpl.name)
        if hasattr(self, '_tm_editor_badge'):
            self._tm_editor_badge.setText("Auto-placement" if tmpl.use_auto_detect else "Fixed placement")
            self._tm_editor_badge.setStyleSheet(self._badge_qss("primary"))

    def _tm_load_template(self, tmpl: SigningTemplate, tid: str):
        """Populate all editor fields from a SigningTemplate."""
        self._tm_loading = True
        self._tm_current_tid = tid

        # Is this builtin? Disable editing if so.
        is_builtin = tmpl.builtin
        self._tm_save_btn.setEnabled(not is_builtin)
        self._tm_save_btn.setToolTip(
            "Built-in templates are read-only" if is_builtin else ""
        )

        # General
        self._tm_name_edit.setText(tmpl.name)
        self._tm_name_edit.setReadOnly(is_builtin)
        self._tm_desc_edit.setText(tmpl.description)
        self._tm_desc_edit.setReadOnly(is_builtin)


        self._tm_stamp_combo.clear()
        self._tm_stamp_combo.addItem("\u2014")
        for s in sorted(self._stamp_repo.all().keys()):
            self._tm_stamp_combo.addItem(s)
        if tmpl.stamp_name:
            idx = self._tm_stamp_combo.findText(tmpl.stamp_name)
            if idx >= 0:
                self._tm_stamp_combo.setCurrentIndex(idx)

        # Mode
        for i in range(self._tm_mode_combo.count()):
            if self._tm_mode_combo.itemData(i) == tmpl.signing_mode:
                self._tm_mode_combo.setCurrentIndex(i)
                break

        # Pages
        for i in range(self._tm_page_combo.count()):
            if self._tm_page_combo.itemData(i) == tmpl.page_selection:
                self._tm_page_combo.setCurrentIndex(i)
                break
        _is_custom = tmpl.page_selection == "custom"
        self._tm_page_spin.setVisible(_is_custom)
        self._tm_page_spin_label.setVisible(_is_custom)
        if _is_custom and getattr(tmpl, 'page_number', 0) > 0:
            self._tm_page_spin.setValue(tmpl.page_number)

        # Logo
        self._tm_logo_path.setText(tmpl.logo_path)
        self._tm_update_logo_preview()

        # Output
        self._tm_output_edit.setText(tmpl.output_dir)

        # Scale
        scale_pct = max(10, min(300, int(tmpl.scale * 100)))
        self._tm_scale_slider.setValue(scale_pct)
        self._tm_scale_label.setText(f"{scale_pct}%")

        # Rotation
        rotation = getattr(tmpl, "rotation", None)
        try:
            rotation_deg = int(rotation) % 360 if rotation is not None else 0
        except (TypeError, ValueError):
            rotation_deg = 0
        self._tm_rotation_spin.setValue(rotation_deg)

        # Preview
        self._tm_preview_check.setChecked(tmpl.show_preview)

        # Placement
        self._tm_auto_detect_check.setChecked(tmpl.use_auto_detect)
        self._tm_on_placement_toggle(tmpl.use_auto_detect)

        # Side
        for i in range(self._tm_side_combo.count()):
            if self._tm_side_combo.itemData(i) == tmpl.auto_detect_side:
                self._tm_side_combo.setCurrentIndex(i)
                break

        # Offsets (pt → cm)
        self._tm_ad_offset_x.setValue(round(tmpl.auto_detect_offset_x / 28.35, 2))
        self._tm_ad_offset_y.setValue(round(tmpl.auto_detect_offset_y / 28.35, 2))

        # Name variants
        self._tm_name_variants_edit.setPlainText(
            format_text_variants(tmpl.name_variants)
        )
        _match_mode = getattr(tmpl, "text_match_mode", "any_full") or "any_full"
        for i in range(self._tm_text_match_mode_combo.count()):
            if self._tm_text_match_mode_combo.itemData(i) == _match_mode:
                self._tm_text_match_mode_combo.setCurrentIndex(i)
                break
        _occurrence_mode = getattr(tmpl, "text_occurrence_mode", "best") or "best"
        for i in range(self._tm_text_occurrence_combo.count()):
            if self._tm_text_occurrence_combo.itemData(i) == _occurrence_mode:
                self._tm_text_occurrence_combo.setCurrentIndex(i)
                break

        # Fixed anchor
        for i in range(self._tm_anchor_combo.count()):
            if self._tm_anchor_combo.itemData(i) == tmpl.fixed_anchor:
                self._tm_anchor_combo.setCurrentIndex(i)
                break

        # Fixed margins (pt → cm)
        self._tm_margin_x.setValue(round(tmpl.fixed_margin_x / 28.35, 2))
        self._tm_margin_y.setValue(round(tmpl.fixed_margin_y / 28.35, 2))

        # Rules — merge legacy rules into conditional_rules for display
        self._tm_rules_data = []
        merged_cond = []
        for cond_dict in (tmpl.conditional_rules or []):
            if not isinstance(cond_dict, dict):
                continue
            item = dict(cond_dict)
            pattern = (item.get("pattern") or "").strip()
            if pattern and not item.get("name_variants") and not item.get("string_variants"):
                item["name_variants"] = [pattern]
            merged_cond.append(item)
        for rule_dict in (tmpl.rules or []):
            if isinstance(rule_dict, dict) and rule_dict.get("pattern", "").strip():
                merged_cond.append({
                    "id": rule_dict.get("id", ""),
                    "pattern": rule_dict["pattern"],
                    "priority": rule_dict.get("priority", 0),
                    "enabled": rule_dict.get("enabled", True),
                    "action": "sign",
                    "name_variants": [rule_dict["pattern"]],
                })

        # Conditional rules (now includes merged legacy rules)
        self._tm_cond_rules_data = merged_cond
        self._tm_populate_cond_table()
        if hasattr(self, "_tm_cond_list"):
            self._tm_cond_list.blockSignals(True)
            self._tm_cond_list.setCurrentRow(-1)
            self._tm_cond_list.blockSignals(False)
        self._tm_cond_current_row = -1
        self._tm_cond_detail.setVisible(False)
        if hasattr(self, "_tm_cond_detail_scroll"):
            self._tm_cond_detail_scroll.setVisible(False)
        if hasattr(self, "_tm_cond_empty"):
            self._tm_cond_empty.setVisible(True)

        # Also refresh cond stamps combo
        self._tm_cond_stamp.clear()
        self._tm_cond_stamp.addItem(tr("cond_inherit"), "")
        for s in sorted(self.stamps.keys()):
            self._tm_cond_stamp.addItem(s, s)

        self._tm_loading = False
        self._tm_update_field_states()

    def _tm_refresh_stamps_for_profile(self):
        """Alias — kept for backward compat; delegates to _tm_refresh_stamp_combo."""
        self._tm_refresh_stamp_combo()

    def _tm_refresh_stamp_combo(self):
        """Reload the stamp combo in Template Editor from StampRepository."""
        if not hasattr(self, '_tm_stamp_combo'):
            return
        prev_stamp = (self._tm_stamp_combo.currentText()
                      if self._tm_stamp_combo.currentIndex() > 0 else "")
        self._tm_stamp_combo.blockSignals(True)
        self._tm_stamp_combo.clear()
        self._tm_stamp_combo.addItem("\u2014")
        for s in sorted(self._stamp_repo.all().keys()):
            self._tm_stamp_combo.addItem(s)
        if prev_stamp:
            idx = self._tm_stamp_combo.findText(prev_stamp)
            if idx >= 0:
                self._tm_stamp_combo.setCurrentIndex(idx)
        self._tm_stamp_combo.blockSignals(False)

    def _tm_on_stamp_changed(self):
        """When stamp changes, update field enable states."""
        if self._tm_loading:
            return
        self._tm_update_field_states()

    def _tm_update_field_states(self):
        """Progressive enable: stamp -> rest of fields/tabs."""
        has_name = bool(self._tm_name_edit.text().strip())
        has_stamp = self._tm_stamp_combo.currentIndex() > 0
        tmpl = self._template_repo.get(self._tm_current_tid) if self._tm_current_tid else None
        is_builtin = bool(tmpl and tmpl.builtin)

        # Show/hide warning label
        if is_builtin:
            self._tm_warning_label.setText(
                "\u26a0 " + tr("template_builtin_readonly_edit_copy")
            )
            self._tm_warning_label.setVisible(True)
        elif not has_name:
            self._tm_warning_label.setText(
                "\u26a0 " + (tr("tm_warning_name_profile")
                         if tr("tm_warning_name_profile") != "tm_warning_name_profile"
                         else "Template name is required."))
            self._tm_warning_label.setVisible(True)
        elif not has_stamp:
            self._tm_warning_label.setText(
                "\u26a0 " + (tr("tm_warning_stamp")
                         if tr("tm_warning_stamp") != "tm_warning_stamp"
                         else "Select a stamp to enable placement and signing options."))
            self._tm_warning_label.setVisible(True)
        else:
            self._tm_warning_label.setVisible(False)

        self._tm_name_edit.setReadOnly(is_builtin)
        self._tm_desc_edit.setReadOnly(is_builtin)
        self._tm_stamp_combo.setEnabled(not is_builtin)

        # Rest of General fields require an editable template with a stamp.
        rest_enabled = has_stamp and not is_builtin
        for w in (self._tm_desc_edit, self._tm_mode_combo, self._tm_page_combo,
                  self._tm_output_edit,
                  self._tm_scale_slider, self._tm_rotation_spin,
                  self._tm_rotate_left_btn, self._tm_rotate_right_btn,
                  self._tm_rotation_reset_btn, self._tm_preview_check,
                  self._tm_auto_detect_check, self._tm_page_spin,
                  getattr(self, "_tm_output_btn", None)):
            if w is None:
                continue
            w.setEnabled(rest_enabled)

        # Sub-tabs beyond General require an editable template with a stamp.
        for tab_idx in range(1, self._tm_tabs.count()):
            self._tm_tabs.setTabEnabled(tab_idx, rest_enabled)

        self._tm_save_btn.setEnabled(has_name and not is_builtin)
        self._tm_save_btn.setToolTip(
            tr("template_builtin_readonly_edit_copy") if is_builtin else ""
        )

    def _tm_collect_template(self) -> Optional[SigningTemplate]:
        """Build a SigningTemplate from the current inline editor fields."""
        name = self._tm_name_edit.text().strip()
        if not name:
            _styled_warning(self, tr("info"), tr("template_name_required"))
            return None

        t = SigningTemplate()
        t.id = self._tm_current_tid
        t.name = name
        t.description = self._tm_desc_edit.text().strip()
        t.stamp_name = self._tm_stamp_combo.currentText() if self._tm_stamp_combo.currentIndex() > 0 else ""
        t.signing_mode = self._tm_mode_combo.currentData() or "auto"
        t.page_selection = self._tm_page_combo.currentData() or "all"
        if t.page_selection == "custom":
            t.page_number = self._tm_page_spin.value()
        t.logo_path = self._tm_logo_path.text().strip()
        t.output_dir = self._tm_output_edit.text().strip()
        t.scale = self._tm_scale_slider.value() / 100.0
        t.rotation = self._tm_rotation_spin.value() % 360
        t.show_preview = self._tm_preview_check.isChecked()

        # Placement
        t.use_auto_detect = self._tm_auto_detect_check.isChecked()
        t.auto_detect_side = self._tm_side_combo.currentData() or "right"
        t.auto_detect_offset_x = round(self._tm_ad_offset_x.value() * 28.35, 1)
        t.auto_detect_offset_y = round(self._tm_ad_offset_y.value() * 28.35, 1)
        t.fixed_anchor = self._tm_anchor_combo.currentData() or "bottom-right"
        t.fixed_margin_x = round(self._tm_margin_x.value() * 28.35, 1)
        t.fixed_margin_y = round(self._tm_margin_y.value() * 28.35, 1)

        # Name variants
        nv_text = self._tm_name_variants_edit.toPlainText().strip()
        t.name_variants = parse_text_variants(nv_text)
        t.text_match_mode = self._tm_text_match_mode_combo.currentData() or "any_full"
        t.text_occurrence_mode = self._tm_text_occurrence_combo.currentData() or "best"

        # Rules (merged into conditional_rules — legacy field kept empty)
        t.rules = []

        # Conditional rules — commit any pending table edits first
        # Move focus away from table to force any open cell editor to commit
        self._tm_save_btn.setFocus()
        self._tm_save_cond_detail()
        t.conditional_rules = self._tm_get_cond_rules()

        t.builtin = False
        if not t.id:
            from ..core.template.templates import unique_template_id
            t.id = unique_template_id(t.name)
        return t

    def _tm_apply_scale_live(self, slider_val: int):
        """Apply template scale slider change to the current stamp live."""
        if getattr(self, '_tm_loading', False):
            return
        new_scale = slider_val / 100.0
        stamp = self._get_current_stamp()
        if stamp:
            stamp.scale = new_scale
            self._interactive_scale = new_scale
            self._update_stamp_info()
            if hasattr(self, 'pdf_preview') and self.pdf_preview._stamp_config:
                self.pdf_preview._stamp_config.scale = new_scale
                self.pdf_preview._update_stamp_overlay()

    def _tm_apply_rotation_live(self, degrees: int):
        """Apply template rotation change to the current stamp live."""
        if getattr(self, '_tm_loading', False):
            return
        try:
            new_rotation = int(degrees) % 360
        except (TypeError, ValueError):
            new_rotation = 0
        stamp = self._get_current_stamp()
        if stamp:
            stamp.rotation = new_rotation
            self._update_stamp_info()
            if hasattr(self, 'pdf_preview') and self.pdf_preview._stamp_config:
                self.pdf_preview._stamp_config.rotation = new_rotation
                if hasattr(self.pdf_preview, "_rotation_spin"):
                    self.pdf_preview._rotation_spin.blockSignals(True)
                    self.pdf_preview._rotation_spin.setValue(new_rotation)
                    self.pdf_preview._rotation_spin.blockSignals(False)
                self.pdf_preview._update_stamp_overlay()

    def _tm_save_template(self):
        """Save the currently edited template via TemplateRepository."""
        if self._tm_loading:
            return
        if not self._tm_current_tid:
            return
        tmpl = self._tm_collect_template()
        if not tmpl:
            return
        # Repository persists, updates cache, and emits templates_changed
        self._template_repo.save(tmpl)
        log.info(f"[SIGNING-MODE] Template '{tmpl.name}' saved with signing_mode='{tmpl.signing_mode}'")
        self.statusBar().showMessage(f"\u2705 Template '{tmpl.name}' saved", 3000)
        self._log(f"Template saved: {tmpl.name}")

    def _tm_new_template(self):
        """Create a new blank template and select it for editing."""
        name, ok = QInputDialog.getText(
            self, tr("template_new_title") if tr("template_new_title") != "template_new_title" else "New Template",
            tr("template_name") + ":")
        if not ok or not name.strip():
            return
        from ..core.template.templates import unique_template_id
        tmpl = SigningTemplate(
            id=unique_template_id(name.strip()),
            name=name.strip(),
        )
        # Repository persists and emits templates_changed
        self._template_repo.save(tmpl)
        # Select the new template in selector (refresh happens via signal)
        for i in range(self._tm_selector.count()):
            if self._tm_selector.itemData(i) == tmpl.id:
                self._tm_selector.setCurrentIndex(i)
                break
        self._log(f"Template created: {tmpl.name}")

    def _tm_duplicate_template(self):
        """Duplicate the currently selected template."""
        tid = self._tm_selector.currentData()
        if not tid:
            return
        original = self._template_repo.get(tid)
        if original is None:
            return
        clone = original.clone()
        clone.name = f"{original.name} (copy)"
        clone.builtin = False
        from ..core.template.templates import unique_template_id
        clone.id = unique_template_id(clone.name)
        # Repository persists and emits templates_changed
        self._template_repo.save(clone)
        # Select the clone (refresh happens via signal)
        for i in range(self._tm_selector.count()):
            if self._tm_selector.itemData(i) == clone.id:
                self._tm_selector.setCurrentIndex(i)
                break
        self.statusBar().showMessage(f"\u2705 Duplicated as '{clone.name}'", 3000)

    def _tm_delete_template(self):
        """Delete the currently selected template via TemplateRepository.

        Builtin templates are soft-deleted (hidden), user templates are hard-deleted.
        """
        tid = self._tm_selector.currentData()
        if not tid:
            return
        tmpl = self._template_repo.get(tid)
        if tmpl is None:
            return
        if self._styled_confirm(tr("confirm_title"), f"Delete template '{tmpl.name}'?"):
            is_builtin = tmpl.builtin
            # Repository handles soft vs hard delete internally
            self._template_repo.delete(tid)
            self._tm_current_tid = ""
            self._st_refresh_rules_table()
            self._tm_stack.setCurrentIndex(0)
            if is_builtin:
                _styled_info(self, tr("confirm_title"),
                            tr("template_hidden_info", name=tmpl.name))

    def _tm_on_placement_toggle(self, checked: bool):
        """Show/hide auto-detect vs fixed placement groups.

        Also relabels the Pages selector so it reads "Pages to search" in
        auto-detect mode (the name is searched on those pages) and "Pages to
        stamp" in fixed-placement mode.
        """
        if hasattr(self, '_tm_auto_group'):
            self._tm_auto_group.setVisible(checked)
        if hasattr(self, '_tm_fixed_group'):
            self._tm_fixed_group.setVisible(not checked)
        if hasattr(self, '_tm_pages_label'):
            self._tm_pages_label.setText(
                tr("template_pages_label_search") if checked
                else tr("template_pages_label_stamp")
            )
        if hasattr(self, '_tm_pages_tip'):
            self._tm_pages_tip.setVisible(checked)

    def _tm_browse_logo(self):
        path, _ = QFileDialog.getOpenFileName(
            self, tr("profile_logo_browse"),
            str(Path.home()),
            "Images (*.png *.jpg *.jpeg *.svg *.bmp);;All files (*)",
        )
        if path:
            self._tm_logo_path.setText(path)
            self._tm_update_logo_preview()

    def _tm_clear_logo(self):
        self._tm_logo_path.setText("")
        self._tm_update_logo_preview()

    def _tm_update_logo_preview(self):
        """Logo preview removed — method kept as no-op for compat."""
        pass

    def _tm_browse_output(self):
        d = QFileDialog.getExistingDirectory(
            self,
            tr("template_browse_output"),
            self._initial_folder_for_dialog(
                self._tm_output_edit.text() if hasattr(self, "_tm_output_edit") else "",
                getattr(self.settings, "output_dir", ""),
            ),
        )
        if d:
            self._tm_output_edit.setText(d)

    # ── Rules table helpers (inline template manager) ──

    def _tm_populate_rules_table(self):
        self._tm_rules_table.setRowCount(len(self._tm_rules_data))
        for i, rd in enumerate(self._tm_rules_data):
            rd = rd if isinstance(rd, dict) else {}
            self._tm_rules_table.setItem(i, 0, QTableWidgetItem(rd.get("pattern", "")))
            prio_item = QTableWidgetItem(str(rd.get("priority", 0)))
            prio_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._tm_rules_table.setItem(i, 1, prio_item)
            active_item = QTableWidgetItem()
            active_item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            active_item.setCheckState(
                Qt.CheckState.Checked if rd.get("enabled", True) else Qt.CheckState.Unchecked
            )
            self._tm_rules_table.setItem(i, 2, active_item)

    def _tm_add_rule(self):
        self._tm_rules_data.append({"pattern": "", "priority": 0, "enabled": True})
        self._tm_populate_rules_table()
        new_row = len(self._tm_rules_data) - 1
        self._tm_rules_table.setCurrentCell(new_row, 0)
        self._tm_rules_table.scrollToItem(self._tm_rules_table.item(new_row, 0))

    def _tm_remove_rule(self):
        row = self._tm_rules_table.currentRow()
        if 0 <= row < len(self._tm_rules_data):
            del self._tm_rules_data[row]
            self._tm_populate_rules_table()

    def _tm_get_rules_from_table(self) -> list:
        rules = []
        for i in range(self._tm_rules_table.rowCount()):
            pattern_item = self._tm_rules_table.item(i, 0)
            pattern = pattern_item.text().strip() if pattern_item else ""
            prio_item = self._tm_rules_table.item(i, 1)
            try:
                priority = int(prio_item.text()) if prio_item else 0
            except ValueError:
                priority = 0
            active_item = self._tm_rules_table.item(i, 2)
            enabled = active_item.checkState() == Qt.CheckState.Checked if active_item else True
            if pattern:
                import uuid
                old_id = ""
                if i < len(self._tm_rules_data) and isinstance(self._tm_rules_data[i], dict):
                    old_id = self._tm_rules_data[i].get("id", "")
                rules.append({
                    "id": old_id or str(uuid.uuid4())[:8],
                    "pattern": pattern,
                    "priority": priority,
                    "enabled": enabled,
                })
        return rules

    # ── Conditional rules helpers (inline template manager) ──

    def _tm_cond_variant_lines(self, widget: QTextEdit) -> list[str]:
        text = widget.toPlainText().strip()
        return parse_text_variants(text)

    def _tm_cond_summary_text(self, rd: dict) -> str:
        name_variants = rd.get("name_variants") or []
        string_variants = rd.get("string_variants") or []
        bits = []
        if name_variants:
            bits.append("file: " + ", ".join(preview_text_variant(v) for v in name_variants[:2]))
        if string_variants:
            bits.append("pdf: " + ", ".join(preview_text_variant(v) for v in string_variants[:2]))
        if not bits:
            return "No match condition yet"
        text = " + ".join(bits)
        return f"not ({text})" if rd.get("negate_match") else text

    def _tm_cond_item_text(self, rd: dict) -> str:
        title = (rd.get("pattern") or "").strip()
        if not title:
            title = "Untitled condition"
        action = "Skip" if rd.get("action") == "skip" else "Sign"
        state = "On" if rd.get("enabled", True) else "Off"
        priority = rd.get("priority", 0)
        return f"{title}\n{state} | {action} | priority {priority}\n{self._tm_cond_summary_text(rd)}"

    def _tm_update_cond_list_item(self, row: int):
        if not hasattr(self, "_tm_cond_list"):
            return
        if row < 0 or row >= len(self._tm_cond_rules_data):
            return
        item = self._tm_cond_list.item(row)
        if item is None:
            return
        rd = self._tm_cond_rules_data[row] if isinstance(self._tm_cond_rules_data[row], dict) else {}
        item.setText(self._tm_cond_item_text(rd))
        item.setToolTip(
            f"{self._tm_cond_summary_text(rd)}\n"
            f"{TemplateEditorDialog._cond_placement_summary(rd)}"
        )
        item.setData(Qt.ItemDataRole.UserRole, rd.get("id", ""))

    def _tm_update_cond_validation(self):
        if not hasattr(self, "_tm_cond_validation_label"):
            return
        has_match = bool(
            self._tm_cond_variant_lines(self._tm_cond_name_variants)
            or self._tm_cond_variant_lines(self._tm_cond_string_variants)
        )
        self._tm_cond_validation_label.setVisible(not has_match)

    def _tm_populate_cond_table(self):
        if not hasattr(self, "_tm_cond_list"):
            return
        current_item = self._tm_cond_list.currentItem()
        current_id = current_item.data(Qt.ItemDataRole.UserRole) if current_item else ""
        current_row = self._tm_cond_list.currentRow()
        restore_row = -1
        self._tm_cond_populating = True
        self._tm_cond_list.blockSignals(True)
        self._tm_cond_list.clear()
        for i, rd in enumerate(self._tm_cond_rules_data):
            if not isinstance(rd, dict):
                rd = {}
                self._tm_cond_rules_data[i] = rd
            item = QListWidgetItem()
            self._tm_cond_list.addItem(item)
            self._tm_update_cond_list_item(i)
            if current_id and rd.get("id") == current_id:
                restore_row = i
        if restore_row < 0 and 0 <= current_row < len(self._tm_cond_rules_data):
            restore_row = current_row
        self._tm_cond_list.setCurrentRow(restore_row)
        self._tm_cond_list.blockSignals(False)
        self._tm_cond_populating = False
        self._tm_cond_current_row = -1
        if restore_row >= 0:
            self._tm_on_cond_selected(restore_row)
        else:
            if hasattr(self, "_tm_cond_detail"):
                self._tm_cond_detail.setVisible(False)
            if hasattr(self, "_tm_cond_detail_scroll"):
                self._tm_cond_detail_scroll.setVisible(False)
            if hasattr(self, "_tm_cond_empty"):
                self._tm_cond_empty.setVisible(True)

    def _tm_add_cond_rule(self):
        import uuid
        self._tm_save_cond_detail()
        existing = [rd.get("priority", 0) for rd in self._tm_cond_rules_data if isinstance(rd, dict)]
        next_priority = (max(existing) + 10) if existing else 10
        self._tm_cond_rules_data.append({
            "id": str(uuid.uuid4())[:8],
            "pattern": "New condition",
            "priority": next_priority,
            "enabled": True,
            "action": "sign",
            "name_variants": [],
            "string_variants": [],
        })
        self._tm_populate_cond_table()
        new_row = len(self._tm_cond_rules_data) - 1
        self._tm_cond_list.setCurrentRow(new_row)

    def _tm_duplicate_cond_rule(self):
        import uuid
        row = self._tm_cond_list.currentRow() if hasattr(self, "_tm_cond_list") else -1
        if row < 0 or row >= len(self._tm_cond_rules_data):
            return
        self._tm_save_cond_detail(row)
        source = self._tm_cond_rules_data[row]
        if not isinstance(source, dict):
            return
        clone = {
            k: (list(v) if isinstance(v, list) else v)
            for k, v in source.items()
        }
        clone["id"] = str(uuid.uuid4())[:8]
        base_name = (clone.get("pattern") or "Condition").strip()
        clone["pattern"] = f"{base_name} copy"
        clone["priority"] = int(clone.get("priority", 0) or 0) + 1
        self._tm_cond_rules_data.insert(row + 1, clone)
        self._tm_populate_cond_table()
        self._tm_cond_list.setCurrentRow(row + 1)

    def _tm_remove_cond_rule(self):
        row = self._tm_cond_list.currentRow() if hasattr(self, "_tm_cond_list") else -1
        if 0 <= row < len(self._tm_cond_rules_data):
            del self._tm_cond_rules_data[row]
            self._tm_cond_current_row = -1
            self._tm_populate_cond_table()
            if self._tm_cond_rules_data:
                self._tm_cond_list.setCurrentRow(min(row, len(self._tm_cond_rules_data) - 1))
            else:
                self._tm_cond_detail.setVisible(False)
                if hasattr(self, "_tm_cond_detail_scroll"):
                    self._tm_cond_detail_scroll.setVisible(False)
                self._tm_cond_empty.setVisible(True)

    def _tm_on_cond_selected(self, current_row: int, *args):
        """Load detail panel for selected conditional rule."""
        if getattr(self, "_tm_cond_populating", False):
            return
        prev_row = getattr(self, "_tm_cond_current_row", -1)
        if prev_row != current_row and 0 <= prev_row < len(self._tm_cond_rules_data):
            self._tm_save_cond_detail(prev_row)
        self._tm_cond_current_row = current_row
        if 0 <= current_row < len(self._tm_cond_rules_data):
            self._tm_load_cond_detail(current_row)
            self._tm_cond_detail.setVisible(True)
            if hasattr(self, "_tm_cond_detail_scroll"):
                self._tm_cond_detail_scroll.setVisible(True)
            self._tm_cond_empty.setVisible(False)
        else:
            self._tm_cond_detail.setVisible(False)
            if hasattr(self, "_tm_cond_detail_scroll"):
                self._tm_cond_detail_scroll.setVisible(False)
            self._tm_cond_empty.setVisible(True)

    def _tm_load_cond_detail(self, row: int):
        def _set_combo_data(combo: QComboBox, value):
            idx = combo.findData(value)
            combo.setCurrentIndex(idx if idx >= 0 else 0)

        rd = self._tm_cond_rules_data[row] if isinstance(self._tm_cond_rules_data[row], dict) else {}
        self._tm_cond_loading = True
        action = rd.get("action", "sign")
        self._tm_cond_enabled_check.setChecked(bool(rd.get("enabled", True)))
        try:
            self._tm_cond_priority_spin.setValue(int(rd.get("priority", 0) or 0))
        except (TypeError, ValueError):
            self._tm_cond_priority_spin.setValue(0)
        self._tm_cond_pattern_edit.setText(rd.get("pattern", ""))
        self._tm_cond_negate.setCurrentIndex(1 if rd.get("negate_match") else 0)
        _set_combo_data(self._tm_cond_action, action)
        sn = rd.get("stamp_name", "") or ""
        _set_combo_data(self._tm_cond_stamp, sn)
        if rd.get("use_auto_detect") is True:
            _set_combo_data(self._tm_cond_placement, "auto_detect")
        elif rd.get("use_auto_detect") is False:
            _set_combo_data(self._tm_cond_placement, "fixed")
        else:
            _set_combo_data(self._tm_cond_placement, "inherit")
        side = rd.get("auto_detect_side", "") or ""
        _set_combo_data(self._tm_cond_side, side)
        ox = rd.get("auto_detect_offset_x")
        self._tm_cond_offset_x.setValue(round(ox / 28.35, 2) if ox is not None else 0.0)
        oy = rd.get("auto_detect_offset_y")
        self._tm_cond_offset_y.setValue(round(oy / 28.35, 2) if oy is not None else 0.0)
        anchor = rd.get("fixed_anchor", "") or ""
        _set_combo_data(self._tm_cond_anchor, anchor)
        mx = rd.get("fixed_margin_x")
        self._tm_cond_margin_x.setValue(round(mx / 28.35, 2) if mx is not None else 0.0)
        my = rd.get("fixed_margin_y")
        self._tm_cond_margin_y.setValue(round(my / 28.35, 2) if my is not None else 0.0)
        self._tm_cond_scale.setValue(rd.get("scale") or 0.0)
        ps = rd.get("page_selection", "") or ""
        _set_combo_data(self._tm_cond_page, ps)
        nv = rd.get("name_variants")
        self._tm_cond_name_variants.setPlainText(format_text_variants(nv or []))
        sv = rd.get("string_variants")
        self._tm_cond_string_variants.setPlainText(format_text_variants(sv or []))
        self._tm_cond_loading = False
        self._tm_on_cond_action_changed()
        self._tm_on_cond_placement_changed()
        self._tm_update_cond_validation()

    def _tm_save_cond_detail(self, row: int = -1):
        if getattr(self, "_tm_cond_loading", False):
            return
        if row < 0:
            row = self._tm_cond_list.currentRow() if hasattr(self, "_tm_cond_list") else -1
        if row < 0 or row >= len(self._tm_cond_rules_data):
            return
        rd = self._tm_cond_rules_data[row]
        if not isinstance(rd, dict):
            return
        rd["pattern"] = self._tm_cond_pattern_edit.text().strip()
        rd["priority"] = int(self._tm_cond_priority_spin.value())
        rd["enabled"] = bool(self._tm_cond_enabled_check.isChecked())
        rd["action"] = self._tm_cond_action.currentData() or "sign"
        sn = self._tm_cond_stamp.currentData()
        rd["stamp_name"] = sn if sn else None
        pm = self._tm_cond_placement.currentData()
        if pm == "auto_detect":
            rd["use_auto_detect"] = True
        elif pm == "fixed":
            rd["use_auto_detect"] = False
        else:
            rd.pop("use_auto_detect", None)
        side = self._tm_cond_side.currentData()
        rd["auto_detect_side"] = side if side else None
        ox = self._tm_cond_offset_x.value()
        rd["auto_detect_offset_x"] = round(ox * 28.35, 1) if ox != 0.0 else None
        oy = self._tm_cond_offset_y.value()
        rd["auto_detect_offset_y"] = round(oy * 28.35, 1) if oy != 0.0 else None
        anchor = self._tm_cond_anchor.currentData()
        rd["fixed_anchor"] = anchor if anchor else None
        mx = self._tm_cond_margin_x.value()
        rd["fixed_margin_x"] = round(mx * 28.35, 1) if mx != 0.0 else None
        my = self._tm_cond_margin_y.value()
        rd["fixed_margin_y"] = round(my * 28.35, 1) if my != 0.0 else None
        scale = self._tm_cond_scale.value()
        rd["scale"] = scale if scale > 0.0 else None
        ps = self._tm_cond_page.currentData()
        rd["page_selection"] = ps if ps else None
        name_variants = self._tm_cond_variant_lines(self._tm_cond_name_variants)
        string_variants = self._tm_cond_variant_lines(self._tm_cond_string_variants)
        rd["name_variants"] = name_variants if name_variants else None
        rd["string_variants"] = string_variants if string_variants else None
        rd["negate_match"] = bool(self._tm_cond_negate.currentIndex() == 1)
        self._tm_update_cond_validation()
        self._tm_update_cond_list_item(row)

    def _tm_get_cond_rules(self) -> list:
        self._tm_save_cond_detail()
        result = []
        for rd in self._tm_cond_rules_data:
            if not isinstance(rd, dict):
                continue
            has_string_variants = bool(rd.get("string_variants"))
            has_filename_variants = bool(rd.get("name_variants"))
            if not has_string_variants and not has_filename_variants:
                continue
            clean = {k: v for k, v in rd.items() if v is not None}
            if "id" not in clean:
                import uuid
                clean["id"] = str(uuid.uuid4())[:8]
            result.append(clean)
        return result

    def _tm_on_cond_action_changed(self):
        is_skip = (self._tm_cond_action.currentData() == "skip")
        for w in (self._tm_cond_stamp, self._tm_cond_placement,
                  self._tm_cond_scale, self._tm_cond_page):
            w.setEnabled(not is_skip)
        self._tm_on_cond_placement_changed()

    def _tm_on_cond_placement_changed(self):
        pm = self._tm_cond_placement.currentData()
        is_skip = (self._tm_cond_action.currentData() == "skip")
        is_auto = (pm == "auto_detect")
        is_fixed = (pm == "fixed")
        auto_enabled = (not is_skip) and is_auto
        fixed_enabled = (not is_skip) and is_fixed
        for w in (self._tm_cond_side, self._tm_cond_offset_x, self._tm_cond_offset_y):
            w.setEnabled(auto_enabled)
        for w in (self._tm_cond_anchor, self._tm_cond_margin_x, self._tm_cond_margin_y):
            w.setEnabled(fixed_enabled)
        self._tm_cond_auto_box.setVisible(auto_enabled)
        self._tm_cond_fixed_box.setVisible(fixed_enabled)

    def _st_refresh_rules_table(self):
        """No-op — bottom overview table was removed."""
        pass

    def _st_add_rule(self):
        """Add a new signing rule — opens template selection + pattern input."""
        templates = TemplateRepository.instance().all()
        user_tmpls = {tid: t for tid, t in templates.items() if not t.builtin}
        if not user_tmpls:
            _styled_info(self, tr("confirm_title"),
                        "Create a template first before adding rules.")
            return
        names = [t.name for t in user_tmpls.values()]
        tids = list(user_tmpls.keys())
        name, ok = QInputDialog.getItem(self, "Select Template", "Template:", names, 0, False)
        if not ok:
            return
        idx = names.index(name)
        tid = tids[idx]
        pattern, ok2 = QInputDialog.getText(self, "Filename Pattern",
                                            "Pattern (e.g. 'factura', 'contract_*'):")
        if not ok2 or not pattern.strip():
            return
        from ..core.signing_rules import SigningRule
        new_rule = SigningRule(pattern=pattern.strip(), enabled=True)
        tmpl = user_tmpls[tid]
        if not hasattr(tmpl, 'rules') or tmpl.rules is None:
            tmpl.rules = []
        tmpl.rules.append(new_rule)
        self._template_repo.save(tmpl)
        self._st_refresh_rules_table()

    def _st_remove_rule(self):
        """Remove selected signing rule."""
        row = self._st_rules_table.currentRow()
        if row < 0:
            return
        item = self._st_rules_table.item(row, 0)
        if not item:
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        tid, rule_id = data
        templates = TemplateRepository.instance().all()
        if tid not in templates:
            return
        tmpl = templates[tid]
        if hasattr(tmpl, 'rules') and tmpl.rules:
            tmpl.rules = [r for r in tmpl.rules
                          if (r.get('id', '') if isinstance(r, dict) else r.id) != rule_id]
            self._template_repo.save(tmpl)
        self._st_refresh_rules_table()

    def _st_edit_rule_template(self):
        """Edit the template associated with the selected rule (change stamp, settings, etc.)."""
        row = self._st_rules_table.currentRow()
        if row < 0:
            self.statusBar().showMessage("Select a rule first", 2000)
            return
        item = self._st_rules_table.item(row, 0)
        if not item:
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        tid, _rule_id = data
        templates = TemplateRepository.instance().all()
        if tid not in templates:
            return
        tmpl = templates[tid]
        if tmpl.builtin:
            _styled_info(self, tr("confirm_title"),
                        "Built-in templates are read-only. Clone it first.")
            return
        dlg = TemplateEditorDialog(self, template=tmpl, available_stamps=list(self.stamps.keys()))
        if dlg.exec() == QDialog.DialogCode.Accepted:
            updated = dlg.get_template()
            if updated:
                updated.id = tid
                self._template_repo.save(updated)
                self._st_refresh_rules_table()
                self._st_refresh_templates_list()
                self.statusBar().showMessage(
                    f"✅ Template '{updated.name}' updated (stamp: {updated.stamp_name or 'none'})", 4000)

    def _on_rule_stamp_changed(self, tid: str, new_stamp: str):
        """Handle stamp change from the inline combo in the rules table."""
        templates = TemplateRepository.instance().all()
        if tid not in templates:
            return
        tmpl = templates[tid]
        if tmpl.builtin:
            self.statusBar().showMessage("⚠️ Built-in templates are read-only", 2000)
            return
        if tmpl.stamp_name == new_stamp:
            return  # no change
        tmpl.stamp_name = new_stamp
        self._template_repo.save(tmpl)
        # Refresh other views that show stamp info
        self._st_refresh_templates_list()
        self.statusBar().showMessage(
            f"✅ Stamp for '{tmpl.name}' → {new_stamp or '(none)'}", 3000)

    def _build_menu(self):
        menubar = self.menuBar()

        # File menu
        file_menu = menubar.addMenu(f"&{tr('menu_file')}")
        act_add = file_menu.addAction(tr("btn_add_files") + "...")
        act_add.setShortcut(QKeySequence("Ctrl+O"))
        act_add.triggered.connect(self._add_files)
        file_menu.addSeparator()
        act_verify = file_menu.addAction(tr("menu_verify_sigs"))
        act_verify.setShortcut(QKeySequence("Ctrl+Shift+V"))
        act_verify.triggered.connect(self._open_verify_signatures)
        file_menu.addSeparator()
        act_quit = file_menu.addAction(tr("menu_quit"))
        act_quit.setShortcut(QKeySequence("Ctrl+Q"))
        act_quit.setMenuRole(QAction.MenuRole.NoRole)
        act_quit.triggered.connect(self.close)

        # Settings menu — single centralized place for ALL configuration
        settings_menu = menubar.addMenu(f"&{tr('menu_settings')}")

        # General settings (opens full dialog)
        act_settings = settings_menu.addAction(f"⚙️ {tr('menu_configure')}")
        act_settings.setShortcut(QKeySequence("Ctrl+,"))
        act_settings.setMenuRole(QAction.MenuRole.NoRole)
        act_settings.triggered.connect(self._open_settings)
        settings_menu.addSeparator()

        # ── Signing & Certificates section ──
        signing_sub = settings_menu.addMenu(f"🔐 {tr('settings_tab_signing')}")
        act_settings_token = signing_sub.addAction(tr("menu_check_token"))
        act_settings_token.setMenuRole(QAction.MenuRole.NoRole)
        act_settings_token.triggered.connect(self._connect_token)
        act_gen_cert = signing_sub.addAction(tr("btn_gen_cert"))
        act_gen_cert.triggered.connect(self._generate_certificate)
        act_manage_certs = signing_sub.addAction(tr("btn_manage_certs"))
        act_manage_certs.triggered.connect(self._manage_certificates)

        settings_menu.addSeparator()

        # ── Stamps & Templates section ──
        act_edit_stamp = settings_menu.addAction(f"🖊️ {tr('btn_edit_stamp')}...")
        act_edit_stamp.triggered.connect(self._open_designer)

        act_templates = settings_menu.addAction(f"📋 {tr('menu_templates')}")
        act_templates.triggered.connect(self._manage_templates)

        settings_menu.addSeparator()

        # ── Watch Folders ──
        act_watch = settings_menu.addAction(f"\U0001f4c1 {tr('menu_watched_folders')}")
        act_watch.triggered.connect(self._add_watch_folder)
        act_watch_stop = settings_menu.addAction(f"\u23f9\ufe0f {tr('menu_stop_watching')}")
        act_watch_stop.triggered.connect(self._stop_watching)

        settings_menu.addSeparator()

        # ── Theme sub-menu in settings ──
        theme_sub = settings_menu.addMenu(f"🎨 {tr('settings_theme')}")
        self._settings_theme_actions = {}
        for theme_key, label_key in [("light", "theme_light"), ("dark", "theme_dark")]:
            label = tr(label_key)
            act = theme_sub.addAction(label)
            act.setCheckable(True)
            act.setChecked(theme_key == self.settings.theme)
            act.triggered.connect(lambda checked, k=theme_key: self._set_theme(k))
            self._settings_theme_actions[theme_key] = act

        # ── Preview settings ──
        preview_sub = settings_menu.addMenu(f"🖥️ {tr('settings_page_format')}")
        self._preview_format_actions = {}
        _formats = [
            ("a4_portrait", "page_format_a4_portrait"),
            ("a4_landscape", "page_format_a4_landscape"),
            ("letter_portrait", "page_format_letter_portrait"),
            ("letter_landscape", "page_format_letter_landscape"),
            ("auto", "page_format_auto"),
        ]
        for fmt_key, fmt_label_key in _formats:
            act = preview_sub.addAction(tr(fmt_label_key))
            act.setCheckable(True)
            act.setChecked(fmt_key == self.settings.preview_page_format)
            act.triggered.connect(lambda checked, k=fmt_key: self._set_preview_format(k))
            self._preview_format_actions[fmt_key] = act

        # Stamps menu
        stamp_menu = menubar.addMenu(f"&{tr('menu_stamp')}")
        act_designer = stamp_menu.addAction(f"{tr('btn_edit_stamp')}...")
        act_designer.setShortcut(QKeySequence("Ctrl+D"))
        act_designer.triggered.connect(self._open_designer)
        stamp_menu.addSeparator()
        act_reload = stamp_menu.addAction(tr("menu_reload_stamps"))
        act_reload.setShortcut(QKeySequence("Ctrl+R"))
        act_reload.triggered.connect(self._reload_stamps)

        stamp_menu.addSeparator()
        act_open_folder = stamp_menu.addAction(tr("menu_open_stamps_folder"))
        act_open_folder.triggered.connect(self._open_stamps_folder)

        # View menu
        view_menu = menubar.addMenu(f"&{tr('menu_view')}")

        # Templates menu
        templates_menu = menubar.addMenu(f"&{tr('menu_templates')}")
        self._build_templates_menu(templates_menu)

        # Tools menu
        self._tools_menu = menubar.addMenu(f"&{tr('menu_tools')}")
        act_watch_add = self._tools_menu.addAction(tr("menu_add_watch_folder"))
        act_watch_add.triggered.connect(self._add_watch_folder)
        act_watch_stop = self._tools_menu.addAction(tr("menu_stop_watching"))
        act_watch_stop.triggered.connect(self._stop_watching)
        self._tools_menu.addSeparator()
        self._watched_folders_menu = self._tools_menu.addMenu(tr("menu_watched_folders"))
        self._watched_folders_menu.addAction(tr("menu_no_folders"))

        self.theme_menu = view_menu.addMenu(tr("settings_theme"))
        self._theme_actions = {}
        for theme_key, label_key in [("light", "theme_light"), ("dark", "theme_dark")]:
            label = tr(label_key)
            act = self.theme_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(theme_key == self.settings.theme)
            act.triggered.connect(lambda checked, k=theme_key: self._set_theme(k))
            self._theme_actions[theme_key] = act

        # Help menu
        help_menu = menubar.addMenu(f"&{tr('menu_help')}")
        act_docs = help_menu.addAction(f"📖 {tr('menu_documentation')}")
        act_docs.setShortcut(QKeySequence("Ctrl+H"))
        act_docs.triggered.connect(self._show_help)
        act_shortcuts = help_menu.addAction(tr("menu_shortcuts"))
        act_shortcuts.setShortcut(QKeySequence("Ctrl+/"))
        act_shortcuts.triggered.connect(self._show_shortcuts)
        help_menu.addSeparator()
        act_about = help_menu.addAction(tr("menu_about"))
        act_about.setShortcut(QKeySequence("F1"))
        act_about.setMenuRole(QAction.MenuRole.NoRole)
        act_about.triggered.connect(self._show_about)

        # Additional shortcuts (not in menus)
        self._setup_shortcuts()

    # ── Keyboard Shortcuts ────────────────────────────────────────────────

    def _setup_shortcuts(self):
        """Set up keyboard shortcuts not attached to menu items."""
        from PySide6.QtGui import QShortcut

        # Sign: Ctrl+Shift+S
        sc_sign = QShortcut(QKeySequence("Ctrl+Shift+S"), self)
        sc_sign.activated.connect(self._shortcut_sign_or_save_as)

        # Delete selected files: Delete
        sc_del = QShortcut(QKeySequence("Delete"), self)
        sc_del.activated.connect(
            lambda: self._remove_selected_files() if self.file_list.isVisible() else None)

        # Select all files: Ctrl+A
        sc_sel_all = QShortcut(QKeySequence("Ctrl+A"), self)
        sc_sel_all.activated.connect(
            lambda: self.file_list.selectAll() if self.file_list.isVisible() else None)

        # Toggle sidebar: Ctrl+B
        sc_sidebar = QShortcut(QKeySequence("Ctrl+B"), self)
        sc_sidebar.activated.connect(self._sidebar.toggle_collapse)

        # Quick save settings: Ctrl+S
        sc_save = QShortcut(QKeySequence("Ctrl+S"), self)
        sc_save.activated.connect(self._shortcut_save)

        # Undo: Ctrl+Z
        sc_undo = QShortcut(QKeySequence("Ctrl+Z"), self)
        sc_undo.activated.connect(self._sign_tab_undo)

        # Redo: Ctrl+Shift+Z
        sc_redo = QShortcut(QKeySequence("Ctrl+Shift+Z"), self)
        sc_redo.activated.connect(self._sign_tab_redo)

    def _visible_designer(self):
        """The stamp designer when its page is shown.

        It shares several shortcuts with the main window; Qt runs neither
        action when two of them claim the same keys.
        """
        designer = getattr(self, "_designer", None)
        try:
            if designer is not None and designer.widget().isVisible():
                return designer
        except (AttributeError, RuntimeError):
            pass
        return None

    def _shortcut_sign_or_save_as(self):
        designer = self._visible_designer()
        if designer:
            designer._save_stamp_as()
        else:
            self._start_signing()

    def _shortcut_save(self):
        designer = self._visible_designer()
        if designer:
            designer._save_stamp()
        else:
            self.settings.save()

    def _show_shortcuts(self):
        """Display keyboard shortcuts dialog."""
        _c = get_colors(self.settings.theme == "dark")
        shortcuts = [
            ("Ctrl+Z", tr("shortcut_undo")),
            ("Ctrl+Shift+Z", tr("shortcut_redo")),
            ("Ctrl+O", tr("shortcut_add_files")),
            ("Ctrl+S", tr("shortcut_save_settings")),
            ("Delete", tr("shortcut_delete_files")),
            ("Ctrl+A", tr("shortcut_select_all")),
            ("Ctrl+B", tr("shortcut_toggle_sidebar")),
            ("Ctrl+D", tr("shortcut_open_designer")),
            ("Ctrl+R", tr("shortcut_reload_stamps")),
            ("Ctrl+Shift+S", tr("shortcut_sign_docs")),
            ("Ctrl+Shift+V", tr("shortcut_verify")),
            ("Ctrl+,", tr("shortcut_settings")),
            ("Ctrl+Q", tr("shortcut_exit")),
            ("Ctrl+H", tr("menu_documentation")),
            ("F1", tr("shortcut_about")),
            ("Ctrl+/", tr("shortcut_help")),
        ]
        text = "<table cellspacing='8'>"
        for key, desc in shortcuts:
            text += f"<tr><td><b><code>{key}</code></b></td><td>{desc}</td></tr>"
        text += "</table>"

        dlg = QDialog(self)
        dlg.setWindowTitle(tr("shortcuts_title"))
        dlg.setMinimumWidth(480)
        dlg.setStyleSheet(f"QDialog {{ background: {_c['surface-primary']}; }}")
        _lay = QVBoxLayout(dlg)
        _lay.setContentsMargins(24, 20, 24, 20)
        _lay.setSpacing(12)
        _html = QLabel(tr("shortcuts_header") + text)
        _html.setTextFormat(Qt.TextFormat.RichText)
        _html.setWordWrap(True)
        _lay.addWidget(_html)
        _row = QHBoxLayout(); _row.addStretch()
        _ok = QPushButton("OK")
        _ok.setStyleSheet(
            f"QPushButton {{ background-color: {_c['primary-500']}; color: {_c['text-on-primary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; padding: 8px 24px; "
            f"font-weight: 600; font-size: 13px; min-width: 90px; }}"
            f"QPushButton:hover {{ background-color: {_c['primary-600']}; }}"
        )
        _ok.clicked.connect(dlg.accept)
        _row.addWidget(_ok)
        _lay.addLayout(_row)
        dlg.exec()

    def _sign_tab_undo(self):
        """Undo last operation of the visible page."""
        designer = self._visible_designer()
        if designer:
            designer._undo_stack.undo()
            return
        if self._sign_undo_stack.canUndo():
            self._sign_undo_stack.undo()

    def _sign_tab_redo(self):
        """Redo last undone operation of the visible page."""
        designer = self._visible_designer()
        if designer:
            designer._undo_stack.redo()
            return
        if self._sign_undo_stack.canRedo():
            self._sign_undo_stack.redo()

    # ── Theme / Dark Mode ────────────────────────────────────────────────

    def _set_theme(self, theme_key: str):
        """Switch theme and persist."""
        self.settings.theme = theme_key
        self.settings.save()
        for k, act in self._theme_actions.items():
            act.setChecked(k == theme_key)
        # Also sync settings menu theme checkmarks
        if hasattr(self, '_settings_theme_actions'):
            for k, act in self._settings_theme_actions.items():
                act.setChecked(k == theme_key)
        self._apply_theme()
        log.info(f"Theme changed to: {theme_key}")

    def _apply_theme(self):
        """Apply current theme QSS to the application."""
        app = QApplication.instance()
        if not app:
            return
        theme = self.settings.theme
        if theme not in ("light", "dark"):
            theme = "light"
        app.setStyleSheet(build_qss(dark=(theme == "dark")))
        # Notify components that need theme-specific inline styles
        self._apply_component_theme(theme)

    def _apply_component_theme(self, theme: str):
        """Propagate theme to sub-components with inline styles."""
        is_dark = theme == "dark"
        _c = get_colors(is_dark)
        # Update pdf preview widget if present
        if hasattr(self, 'pdf_preview') and hasattr(self.pdf_preview, 'apply_theme'):
            self.pdf_preview.apply_theme(is_dark)

        # ── Title bar color matching ──
        # Set the window palette so macOS title bar matches the theme background
        from PySide6.QtGui import QPalette, QColor
        palette = self.palette()
        bg_color = QColor(_c['surface-primary'])
        fg_color = QColor(_c['text-primary'])
        palette.setColor(QPalette.ColorRole.Window, bg_color)
        palette.setColor(QPalette.ColorRole.WindowText, fg_color)
        self.setPalette(palette)

        # On macOS, also set the appearance to match
        import platform
        if platform.system() == "Darwin":
            try:
                from AppKit import NSApp, NSAppearance  # type: ignore
                appearance_name = (
                    "NSAppearanceNameDarkAqua" if is_dark
                    else "NSAppearanceNameAqua"
                )
                appearance = NSAppearance.appearanceNamed_(appearance_name)
                # Set app-wide appearance so ALL windows (including title bars) match
                NSApp.setAppearance_(appearance)
                # Also set per-window for any already-visible windows
                for window in NSApp.windows():
                    window.setAppearance_(appearance)
            except Exception:
                pass  # PyObjC not available — palette alone will partially work

        # Propagate theme to sidebar and header bar
        if hasattr(self, '_sidebar'):
            self._sidebar.apply_theme(is_dark)
        if hasattr(self, '_header'):
            self._header.apply_theme(is_dark)

        # Propagate theme to Sign page components
        if hasattr(self, 'sign_mode_seg'):
            self.sign_mode_seg.apply_theme(is_dark)
        if hasattr(self, '_approach_seg'):
            self._approach_seg.apply_theme(is_dark)
        if hasattr(self, 'token_label') and hasattr(self.token_label, 'apply_theme'):
            self.token_label.apply_theme(is_dark)
        if hasattr(self, 'p12_label') and hasattr(self.p12_label, 'apply_theme'):
            self.p12_label.apply_theme(is_dark)
        if hasattr(self, 'sign_mode_status') and hasattr(self.sign_mode_status, 'apply_theme'):
            self.sign_mode_status.apply_theme(is_dark)
        if hasattr(self, 'file_list') and hasattr(self.file_list, 'apply_theme'):
            self.file_list.apply_theme(is_dark)
        if hasattr(self, 'lbl_preview') and hasattr(self.lbl_preview, 'apply_theme'):
            self.lbl_preview.apply_theme(is_dark)
        if hasattr(self, 'file_group_box') and hasattr(self.file_group_box, 'apply_theme'):
            self.file_group_box.apply_theme(is_dark)
        if hasattr(self, 'file_drop_box') and hasattr(self.file_drop_box, 'apply_theme'):
            self.file_drop_box.apply_theme(is_dark)
        if hasattr(self, 'sign_group') and hasattr(self.sign_group, 'apply_theme'):
            self.sign_group.apply_theme(is_dark)

        # Refresh NNF bar styling
        if hasattr(self, 'pdf_preview') and hasattr(self.pdf_preview, '_nnf_bar'):
            nnf = self.pdf_preview._nnf_bar
            nnf.setStyleSheet(
                f"QWidget#nnfBar {{ border: 1px solid {_c['border-subtle']}; "
                f"border-radius: {RADIUS['sm']}px; "
                f"background-color: {_c['surface-secondary']}; }}"
            )

        # Refresh 4-column border styling
        _bc = _c['border-subtle']
        if hasattr(self, '_content_area'):
            self._content_area.setStyleSheet(
                f"QWidget#ContentArea {{ background: {_c['surface-secondary']}; }}"
            )
        if hasattr(self, '_col2_files'):
            self._col2_files.setStyleSheet(self._soft_panel_qss("col2Files"))
        if hasattr(self, '_col3_container'):
            self._col3_container.setStyleSheet(self._soft_panel_qss("col3Container"))
        if hasattr(self, '_col3_scroll'):
            self._col3_scroll.setStyleSheet(
                f"QScrollArea {{ background: transparent; border: none; }}"
                f"QScrollBar:vertical {{ background: transparent; width: 6px; }}"
                f"QScrollBar::handle:vertical {{ background: {_bc}; border-radius: 3px; }}"
                f"QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}")
        if hasattr(self, '_col2_status'):
            self._col2_status.setStyleSheet(
                f"font-size: 12px; font-weight: 600; color: {_c['text-tertiary']}; "
                f"background: transparent; border: none;")

        # Refresh workflow strip styling
        strip = self.findChild(QWidget, "signingBar")
        if strip:
            strip.setStyleSheet(
                f"QWidget#signingBar {{ "
                f"background-color: {_c['surface-primary']}; "
                f"border: 1px solid {_c['border-subtle']}; "
                f"border-radius: {RADIUS['sm']}px; }}"
            )
            apply_elevation(strip, level=1, dark=is_dark)
        for lbl_name in (
            '_workflow_kicker', '_sign_options_kicker', '_file_list_kicker',
        ):
            lbl = getattr(self, lbl_name, None)
            if lbl:
                lbl.setStyleSheet(self._kicker_qss())
        for lbl_name, size in (
            ('_workflow_title', 16),
            ('_sign_options_title', 16),
            ('_file_list_title', 18),
            ('_preview_file_label', 13),
        ):
            lbl = getattr(self, lbl_name, None)
            if lbl:
                lbl.setStyleSheet(self._section_title_qss(size))
        if hasattr(self, '_file_count_badge'):
            count = self.file_list.count() if hasattr(self, 'file_list') else 0
            self._file_count_badge.setStyleSheet(self._badge_qss("primary"))
        if hasattr(self, '_workflow_status_badge'):
            mode = self.sign_mode_combo.currentData() if hasattr(self, 'sign_mode_combo') else "auto"
            badge_variant = "warning" if mode == "cloud" else "primary"
            self._workflow_status_badge.setStyleSheet(
                self._badge_qss(badge_variant)
            )
        if hasattr(self, "_workflow_title"):
            self._workflow_title.setText(self._workflow_signing_title())
        if hasattr(self, "_cert_status_line"):
            self._update_certificate_status_display()
        if hasattr(self, '_preview_mode_badge'):
            self._preview_mode_badge.setStyleSheet(
                self._badge_qss("primary")
            )
        if hasattr(self, '_sb_info_card'):
            self._update_sidebar_info_card()
        if hasattr(self, '_manual_place_hint'):
            self._manual_place_hint.setStyleSheet(self._hint_panel_qss("info"))
        if hasattr(self, '_template_place_hint'):
            self._template_place_hint.setStyleSheet(self._hint_panel_qss("info"))

        # Propagate to Designer page
        if hasattr(self, '_designer_tab_container'):
            _dtc = self._designer_tab_container
            _dtc.setStyleSheet(
                f"QWidget#DesignerTabContainer {{ background-color: {_c['surface-secondary']}; }}"
            )
        if hasattr(self, '_designer') and hasattr(self._designer, 'apply_embedded_theme'):
            self._designer.apply_embedded_theme(is_dark)

        # Unified checkbox styling across the app.  Apply to every checkbox,
        # including widgets that were built before a light/dark switch.
        _chk_qss = checkbox_qss(dark=is_dark)
        for _chk_w in self.findChildren(QCheckBox):
            _chk_w.setStyleSheet(_chk_qss)

        # Rebuild inline button styles with new token colors
        self._rebuild_btn_styles()
        self._refresh_button_role_styles()
        for attr in ('_log_copy_btn', '_hist_export_btn'):
            btn = getattr(self, attr, None)
            if btn:
                btn.setStyleSheet(self._ghost_button_qss())
        if hasattr(self, '_log_clear_btn'):
            self._log_clear_btn.setStyleSheet(self._danger_outline_button_qss())
        for meta in getattr(self, '_secondary_tab_headers', []):
            header = meta.get("header")
            if header:
                self._style_tab_header(header, meta)
        for object_name in (
            "SettingsTab", "ProfileTab", "LogTab", "HistoryTab", "HelpTab",
        ):
            tab_widget = self.findChild(QWidget, object_name)
            if tab_widget:
                tab_widget.setStyleSheet(self._secondary_tab_background_qss(object_name))

        # Re-style workflow strip buttons with current theme
        _r = RADIUS['sm']
        _wf_btn_h = BTN_H_SECONDARY
        _ghost_wf = (
            f"QPushButton {{ background-color: {_c['primary-500']}; color: {_c['text-on-primary']}; "
            f"border: none; border-radius: {_r}px; padding: 0 8px; "
            f"font-size: 12px; font-weight: 500; "
            f"min-height: {_wf_btn_h}px; max-height: {_wf_btn_h}px; }}"
            f"QPushButton:hover {{ background-color: {_c['primary-600']}; }}"
            f"QPushButton:pressed {{ background-color: {_c['primary-700']}; }}"
            f"QPushButton:disabled {{ background-color: {_c['surface-tertiary']}; color: {_c['text-tertiary']}; }}"
        )
        for btn_name in ['btn_gen_cert', 'btn_manage_certs']:
            btn = getattr(self, btn_name, None)
            if btn:
                btn.setFixedHeight(_wf_btn_h)
                btn.setStyleSheet(_ghost_wf)
        if hasattr(self, 'token_panel'):
            for btn in self.token_panel.findChildren(QPushButton):
                btn.setFixedHeight(_wf_btn_h)
                if btn is not getattr(self, 'btn_disconnect', None):
                    btn.setStyleSheet(_ghost_wf)
        if hasattr(self, 'cloud_panel'):
            for btn in self.cloud_panel.findChildren(QPushButton):
                btn.setFixedHeight(_wf_btn_h)
                btn.setStyleSheet(_ghost_wf)
        # Re-style P12/digital certificate action buttons.
        if hasattr(self, 'p12_panel'):
            for btn in self.p12_panel.findChildren(QPushButton):
                btn.setFixedHeight(_wf_btn_h)
                if btn not in [getattr(self, 'btn_gen_cert', None),
                               getattr(self, 'btn_manage_certs', None)]:
                    btn.setStyleSheet(_ghost_wf)
        # Refresh token connect/disconnect buttons
        if hasattr(self, 'pkcs11'):
            self._update_token_status()

        # Re-style file action buttons with blue background
        _file_btn_qss = (
            f"QPushButton {{ background-color: {_c['primary-500']}; color: {_c['text-on-primary']}; "
            f"border: none; border-radius: {_r}px; "
            f"padding: 0 12px; font-size: 12px; font-weight: 500; "
            f"min-height: {BTN_H_SECONDARY}px; max-height: {BTN_H_SECONDARY}px; }}"
            f"QPushButton:hover {{ background-color: {_c['primary-600']}; }}"
            f"QPushButton:pressed {{ background-color: {_c['primary-700']}; }}"
        )
        for btn_name in ['btn_add_files', 'btn_add_folder', 'btn_remove_files', 'btn_clear_files', 'btn_dry_run']:
            btn = getattr(self, btn_name, None)
            if btn:
                btn.setFixedHeight(BTN_H_SECONDARY)
                btn.setStyleSheet(_file_btn_qss)

        # Refresh template combo styling if a template is selected
        if hasattr(self, 'template_combo'):
            tid = self.template_combo.currentData()
            if tid and tid in getattr(self, '_templates', {}):
                self._style_active_template_combo()
            else:
                self.template_combo.setStyleSheet("")  # use global QSS

        # ── Apply theme to all Card instances in secondary tabs ──
        for card_attr in (
            '_st_card', '_sp_card', '_log_card', '_hist_card',
            '_tm_list_card', '_tm_editor_card', '_help_card',
        ):
            card_obj = getattr(self, card_attr, None)
            if card_obj is not None and hasattr(card_obj, 'apply_theme'):
                card_obj.apply_theme(is_dark)

        # ── Segmented controls in secondary tabs ──
        if hasattr(self, '_st_theme_seg') and hasattr(self._st_theme_seg, 'apply_theme'):
            self._st_theme_seg.apply_theme(is_dark)
        if hasattr(self, '_hist_filter_seg') and hasattr(self._hist_filter_seg, 'apply_theme'):
            self._hist_filter_seg.apply_theme(is_dark)

        # ── Log view — refresh inline styles so they match current theme ──
        if hasattr(self, 'log_view'):
            _r = RADIUS
            _sp = SPACING
            self.log_view.setStyleSheet(
                f"QTextEdit#logView {{ "
                f"  font-family: 'JetBrains Mono', 'Consolas', 'Courier New', monospace; "
                f"  font-size: 12.5px; line-height: 1.7; "
                f"  color: {_c['text-secondary']}; "
                f"  background-color: {_c['surface-secondary']}; "
                f"  border: none; padding: {_sp['space-4']}px {_sp['space-5']}px; "
                f"  border-radius: 0 0 {_r['sm']}px {_r['sm']}px; "
                f"}}"
            )

        # ── Template list widget — refresh inline styles for theme ──
        if hasattr(self, '_tm_tab'):
            self._tm_tab.setStyleSheet(
                f"QWidget#TemplateManagerTab {{ background: {_c['surface-secondary']}; }}"
            )
        if hasattr(self, '_tm_list_widget'):
            self._tm_list_widget.setStyleSheet(
                f"QListWidget#tmTemplateList {{ "
                f"  border: none; background: transparent; outline: none; "
                f"  font-size: 13px; }}"
                f"QListWidget#tmTemplateList::item {{ "
                f"  padding: {SPACING['space-3']}px {SPACING['space-4']}px; "
                f"  border-bottom: 1px solid {_c['border-subtle']}; "
                f"  color: {_c['text-primary']}; }}"
                f"QListWidget#tmTemplateList::item:hover {{ "
                f"  background: {_c['primary-50']}; }}"
                f"QListWidget#tmTemplateList::item:selected {{ "
                f"  background: {_c['primary-50']}; "
                f"  border-left: 3px solid {_c['primary-500']}; }}"
            )
        if hasattr(self, '_tm_list_title'):
            self._tm_list_title.setStyleSheet(self._section_title_qss(18))
        if hasattr(self, '_tm_list_kicker'):
            self._tm_list_kicker.setStyleSheet(self._kicker_qss())
        if hasattr(self, '_tm_count_badge'):
            count = self._tm_list_widget.count() if hasattr(self, '_tm_list_widget') else 0
            self._tm_count_badge.setStyleSheet(self._badge_qss("primary"))
        if hasattr(self, '_tm_editor_title'):
            self._tm_editor_title.setStyleSheet(self._section_title_qss(20))
        if hasattr(self, '_tm_editor_badge'):
            current_text = self._tm_editor_badge.text()
            variant = "primary" if current_text != "No template" else "neutral"
            self._tm_editor_badge.setStyleSheet(self._badge_qss(variant))
        if hasattr(self, '_tm_tabs'):
            self._tm_tabs.setStyleSheet(
                f"QTabWidget#tmSubTabs {{ border: none; background: transparent; }}"
                f"QTabWidget#tmSubTabs::pane {{ "
                f"  border: none; border-top: 1px solid {_c['border-subtle']}; "
                f"  background: transparent; }}"
                f"QTabBar::tab {{ "
                f"  padding: {SPACING['space-2']}px {SPACING['space-3']}px; "
                f"  font-size: 13px; font-weight: 500; "
                f"  color: {_c['text-tertiary']}; "
                f"  border: none; border-radius: {RADIUS['sm']}px; "
                f"  background: transparent; margin: 0 2px {SPACING['space-2']}px 0; }}"
                f"QTabBar::tab:hover {{ color: {_c['text-primary']}; background: {_c['surface-hover']}; }}"
                f"QTabBar::tab:selected {{ "
                f"  color: {_c['primary-600']}; "
                f"  background: {_c['primary-50']}; }}"
            )
        if hasattr(self, '_tm_cond_empty'):
            self._tm_cond_empty.setStyleSheet(
                f"color: {_c['text-tertiary']}; border: 1px dashed {_c['border-subtle']};"
                f" border-radius: {RADIUS['md']}px; padding: 24px; background: {_c['surface-secondary']};"
            )
        for section in self.findChildren(QWidget, "tmConditionSection"):
            section.setStyleSheet(
                f"QWidget#tmConditionSection {{ border: 1px solid {_c['border-subtle']};"
                f" border-radius: {RADIUS['md']}px; background: {_c['surface-primary']}; }}"
            )

        # ── Help tab — refresh HTML with current theme colors ──
        if hasattr(self, '_help_browser'):
            self._help_browser.setHtml(self._get_help_html())
            self._help_browser.setStyleSheet("QTextBrowser { border: none; background: transparent; }")

        # ── History stat frames (custom layout — needs inline style) ──
        _stat_card_qss = (
            f"QFrame {{ background: {_c['surface-secondary']}; "
            f"border: 1px solid {_c['border-subtle']}; border-radius: {RADIUS['sm']}px; "
            f"padding: {SPACING['space-4']}px; }}"
        )
        for frame in getattr(self, '_hist_stat_frames', []):
            frame.setStyleSheet(_stat_card_qss)
            for lbl in frame.findChildren(QLabel):
                ss = lbl.styleSheet()
                if 'font-size: 12px' in ss:
                    lbl.setStyleSheet(
                        f"font-size: 12px; font-weight: 500; "
                        f"color: {_c['text-tertiary']}; "
                        f"border: none; background: none; padding: 0;"
                    )

        # ── Profile avatar + name + role (custom inline — needs theme refresh) ──
        if hasattr(self, '_sp_avatar'):
            self._sp_avatar.setStyleSheet(
                f"QLabel {{ "
                f"  background: qlineargradient(x1:0, y1:0, x2:1, y2:1, "
                f"    stop:0 {_c['primary-100']}, stop:1 {_c.get('primary-100', _c['primary-50'])}); "
                f"  border-radius: 32px; font-size: 24px; font-weight: 700; "
                f"  color: {_c['primary-600']}; "
                f"}}"
            )
        if hasattr(self, '_sp_display_name_lbl'):
            self._sp_display_name_lbl.setStyleSheet(
                f"font-size: 20px; font-weight: 700; color: {_c['text-primary']};"
            )
        if hasattr(self, '_sp_role_lbl'):
            self._sp_role_lbl.setStyleSheet(
                f"font-size: 13px; color: {_c['text-secondary']};"
            )
        self._style_profile_tab_widgets()

        # ── Settings status labels (LO / Tesseract — inline styles with theme colors) ──
        if hasattr(self, '_st_lo_status'):
            self._refresh_settings_lo_status()
        if hasattr(self, '_st_ocr_status'):
            self._refresh_settings_ocr_status()

        # ── Clear inline styles on widgets that should use global QSS ──
        # (These were previously overridden by _restyle_all_tabs; clearing
        #  them lets the global QSS from build_qss() take effect.)
        for attr in (
            '_st_soffice_edit',
            'history_search', 'history_table', '_tm_cond_list',
        ):
            w = getattr(self, attr, None)
            if w is not None:
                w.setStyleSheet("")
        for edit in getattr(self, '_st_ui_color_edits', {}).values():
            edit.setStyleSheet("")
        self._style_settings_signing_controls()

    # Page format dimensions in points (1 pt = 1/72 inch)
    _PAGE_FORMATS = {
        "a4_portrait":       (595.28, 841.89),
        "a4_landscape":      (841.89, 595.28),
        "letter_portrait":   (612.0, 792.0),
        "letter_landscape":  (792.0, 612.0),
        "auto":              (0, 0),
    }

    def _apply_preview_page_format(self):
        """Apply saved preview page format to the preview widget."""
        fmt = getattr(self.settings, 'preview_page_format', 'a4_portrait')
        w, h = self._PAGE_FORMATS.get(fmt, (595.28, 841.89))
        if hasattr(self, 'pdf_preview'):
            self.pdf_preview.set_page_format(w, h)

    def _set_preview_format(self, fmt_key: str):
        """Change preview page format from Settings menu."""
        self.settings.preview_page_format = fmt_key
        self.settings.save()
        self._apply_preview_page_format()
        # Update checkmarks
        if hasattr(self, '_preview_format_actions'):
            for k, act in self._preview_format_actions.items():
                act.setChecked(k == fmt_key)
        self._log(f"Preview format: {fmt_key}")

    # (_light_qss and _dark_qss removed — theme QSS is now in theme.py / build_qss)
    # ── Stamp Management ─────────────────────────────────────────────────

    def _load_stamps(self):
        self._stamp_repo = StampRepository.instance()
        self.stamps = self._stamp_repo.all()
        log.info(f"Loaded {len(self.stamps)} stamps")

    def _collect_logo_suggestions(self) -> list:
        """Collect logo paths from profile and templates for designer suggestions."""
        logos = []
        # From profile
        p = load_profile()
        if p and hasattr(p, 'logos'):
            for lp in p.logos:
                if lp and os.path.isfile(lp) and lp not in logos:
                    logos.append(lp)
        # From templates
        for tid, tmpl in self._templates.items():
            if hasattr(tmpl, 'logo_path') and tmpl.logo_path and os.path.isfile(tmpl.logo_path):
                if tmpl.logo_path not in logos:
                    logos.append(tmpl.logo_path)
        return logos

    def _reload_stamps(self):
        self.stamps = self._stamp_repo.all()
        self._refresh_stamp_combo()
        self._log(tr("stamps_reloaded"))

    def _refresh_stamp_combo(self):
        current = self.stamp_combo.currentText()
        self.stamp_combo.blockSignals(True)
        self.stamp_combo.clear()
        for name in sorted(self.stamps.keys()):
            self.stamp_combo.addItem(name)
        # Restore selection
        if current and current in self.stamps:
            self.stamp_combo.setCurrentText(current)
        elif self.settings.last_stamp and self.settings.last_stamp in self.stamps:
            self.stamp_combo.setCurrentText(self.settings.last_stamp)
        self.stamp_combo.blockSignals(False)
        self._on_stamp_changed(self.stamp_combo.currentText())

    def _on_stamp_changed(self, name: str):
        """Când se schimbă ștampila din combo, actualizează preview-ul și info."""
        self._update_stamp_info()
        # Sync form fields (anchor, side, name, mode) from new stamp config
        self._sync_manual_widgets_from_stamp()
        self._update_preview_stamp(rescan=True)
        self._update_sign_button()
        # Clear any placed stamps — the previous stamp's placements no longer apply.
        if hasattr(self.pdf_preview, "set_placed_stamps"):
            self.pdf_preview.set_placed_stamps([])
        else:
            self.pdf_preview._placed_stamps.clear()
            self.pdf_preview._update_stamp_overlay()
        # Persist stamp selection
        if name:
            self.settings.last_stamp = name
            self.settings.save()

    # ── Stamp Info (single stamp model) ─────────────────────────────────

    def _update_stamp_info(self):
        """Actualizează preview-ul și info label-ul cu detalii despre ștampila curentă."""
        stamp = self._get_current_stamp()
        if not stamp:
            self.stamp_info.setText("")
            self.stamp_preview_label.setPixmap(QPixmap())
            self.stamp_preview_label.setText(tr("no_stamp_selected") if hasattr(self, '_retranslate_ui') else "")
            return

        # Render stamp thumbnail
        self._render_stamp_thumbnail(stamp)

        lines_count = len(stamp.text_lines) if stamp.text_lines else 0
        mode = stamp.placement.mode if stamp.placement else "fixed"
        logo = tr("stamp_info_with_logo") if stamp.logo and stamp.logo.enabled else tr("stamp_info_no_logo")

        pos_info = ""
        if stamp.placement.has_per_page_positions():
            n_pages = len(stamp.placement.page_positions)
            pos_info = f" | {n_pages} {tr('stamp_info_positions')}"
        elif (stamp.placement.override_x is not None and
                stamp.placement.override_y is not None):
            pos_info = (f" | ({stamp.placement.override_x:.0f}, "
                        f"{stamp.placement.override_y:.0f})")

        self.stamp_info.setText(
            f"{mode} | {lines_count} {tr('stamp_info_lines')} | {logo}{pos_info}"
        )

    def _render_stamp_thumbnail(self, stamp):
        """Render a small stamp thumbnail and display in stamp_preview_label."""
        if stamp is None:
            self.stamp_preview_label.setPixmap(QPixmap())
            self.stamp_preview_label.setText("No stamp")
            return
        try:
            from ..core.stamp.renderer import StampRenderer
            from ..core.stamp.variables import VariableResolver
            import fitz
            resolver = VariableResolver(filename="document.pdf", total_pages=1, extra_vars=self._build_extra_variables())
            renderer = StampRenderer(stamp, resolver)
            sw, sh = renderer._calculate_stamp_bounds()
            if sw < 1 or sh < 1:
                self.stamp_preview_label.setText("Empty stamp")
                return
            # Create a small temporary PDF page, render stamp, convert to pixmap
            pad = 10
            tmp_doc = fitz.open()
            page = tmp_doc.new_page(width=sw + pad * 2, height=sh + pad * 2)
            renderer.render_on_page(page, pad, pad)
            # Render page to pixmap at reasonable DPI for thumbnail
            page_w = sw + pad * 2
            page_h = sh + pad * 2
            zoom = min(220 / page_w, 160 / page_h, 2.5)
            mat = fitz.Matrix(zoom, zoom)
            pix = page.get_pixmap(matrix=mat, alpha=True)
            qimg = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGBA8888)
            qpix = QPixmap.fromImage(qimg)
            tmp_doc.close()
            self.stamp_preview_label.setText("")
            self.stamp_preview_label.setPixmap(qpix)
        except Exception as e:
            log.warning(f"Stamp thumbnail render failed: {e}")
            self.stamp_preview_label.setText("Preview N/A")

    def _get_current_stamp(self) -> Optional[StampConfig]:
        """Returnează ștampila curentă din combo (referință directă, NU clonă).

        ATENȚIE: Modificările pe obiectul returnat se reflectă în self.stamps[name].
        Folosește .clone() dacă ai nevoie de o copie izolată.
        """
        name = self.stamp_combo.currentText()
        if name and name in self.stamps:
            return self.stamps[name]
        return None

    # ── Recent Files ────────────────────────────────────────────────────

    def _build_recent_files_widget(self) -> QWidget:
        """Build a compact recent files list for the sidebar bottom."""
        _c = get_colors(self.settings.theme == "dark")
        w = QWidget()
        w.setObjectName("RecentFilesSection")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(1)

        self._recent_header_lbl = QLabel(tr("recent_files_header"))
        self._recent_header_lbl.setObjectName("SidebarGroupLabel")
        self._recent_header_lbl.setStyleSheet(
            f"color: {_c['text-tertiary']}; font-size: 10px; font-weight: 600; "
            f"padding: 4px 4px 2px 4px; background: transparent; border: none;"
        )
        lay.addWidget(self._recent_header_lbl)

        self._recent_btns: list[QPushButton] = []
        for i in range(5):  # show last 5
            btn = QPushButton("")
            btn.setFlat(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(
                f"QPushButton {{ text-align: left; color: {_c['text-secondary']}; "
                f"font-size: 11px; padding: 2px 10px; border: none; border-radius: {RADIUS['sm']}px; }}"
                f"QPushButton:hover {{ background: {_c['surface-hover']}; color: {_c['text-primary']}; }}"
            )
            btn.setVisible(False)
            btn.clicked.connect(lambda checked, idx=i: self._open_recent_file(idx))
            btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            btn.customContextMenuRequested.connect(lambda pos, idx=i: self._recent_context_menu(idx, pos))
            lay.addWidget(btn)
            self._recent_btns.append(btn)

        return w

    def _refresh_recent_files(self):
        """Update the recent files sidebar section."""
        if not hasattr(self, '_recent_btns'):
            return
        recent = self.settings.recent_files[:5]
        max_display = 28  # max chars for filename display
        for i, btn in enumerate(self._recent_btns):
            if i < len(recent):
                name = os.path.basename(recent[i])
                if len(name) > max_display:
                    # Middle-ellipsis: keep start + end of filename
                    half = (max_display - 3) // 2
                    name = name[:half] + "\u2026" + name[-half:]
                btn.setText(name)
                btn.setToolTip(recent[i])
                btn.setVisible(True)
            else:
                btn.setText("")
                btn.setToolTip("")
                btn.setVisible(False)

    def _add_to_recent(self, path: str):
        """Add file to recent files list (max N, no duplicates)."""
        if not path or not os.path.isfile(path):
            return
        rf = self.settings.recent_files
        if path in rf:
            rf.remove(path)
        rf.insert(0, path)
        self.settings.recent_files = rf[:self.settings.max_recent_files]
        self.settings.save()
        self._refresh_recent_files()

    def _open_recent_file(self, idx: int):
        """Open a recent file with the OS default application."""
        recent = self.settings.recent_files
        if idx < len(recent) and os.path.isfile(recent[idx]):
            import subprocess, sys
            path = recent[idx]
            if sys.platform == "darwin":
                subprocess.Popen(["open", path])
            elif sys.platform == "win32":
                os.startfile(path)
            else:
                subprocess.Popen(["xdg-open", path])
        elif idx < len(recent):
            self.settings.recent_files.pop(idx)
            self.settings.save()
            self._refresh_recent_files()

    def _recent_context_menu(self, idx: int, pos):
        """Show context menu for a recent file: Open, Open with..., Verify Signatures."""
        recent = self.settings.recent_files
        if idx >= len(recent):
            return
        path = recent[idx]
        if not os.path.isfile(path):
            self.settings.recent_files.pop(idx)
            self.settings.save()
            self._refresh_recent_files()
            return

        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)

        act_open = menu.addAction("Open")
        act_open.triggered.connect(lambda: self._open_recent_file(idx))

        import sys
        if sys.platform == "darwin":
            act_open_with = menu.addAction("Open with...")
            act_open_with.triggered.connect(
                lambda: __import__("subprocess").Popen(["open", "-a", "choose", path])
                if False else  # macOS: use open -a to let Finder show app chooser
                __import__("subprocess").Popen(["open", "--ask", path])
                if False else
                self._open_with_chooser(path)
            )

        menu.addSeparator()

        act_verify = menu.addAction("Verify Signatures")
        act_verify.triggered.connect(lambda: self._verify_recent_file(path))

        menu.addSeparator()

        act_add = menu.addAction("Add to signing queue")
        act_add.triggered.connect(lambda: self._add_recent_to_queue(path))

        # Show at button position
        btn = self._recent_btns[idx]
        menu.exec(btn.mapToGlobal(pos))

    def _open_with_chooser(self, path: str):
        """Open file with OS 'Open with' dialog."""
        import subprocess, sys
        if sys.platform == "darwin":
            # AppleScript to show the "Open with" dialog
            # The path is an argument: a quotation mark in a file name must
            # not become part of the script.
            subprocess.Popen([
                "osascript", "-e", "on run argv",
                "-e", 'tell application "Finder" to open '
                      '(POSIX file (item 1 of argv)) using (choose application)',
                "-e", "end run", path])
        elif sys.platform == "win32":
            subprocess.Popen(["rundll32", "shell32.dll,OpenAs_RunDLL", path])
        else:
            subprocess.Popen(["xdg-open", "--ask", path])

    def _verify_recent_file(self, path: str):
        """Verify signatures of a recent file."""
        self._sidebar.set_current("sign")
        self._on_nav_changed("sign")
        # Add to file list and trigger verify
        self.file_list._add_any_file(path)
        self.file_list.files_changed.emit()
        # Open verify dialog
        self._open_verify_signatures()

    def _add_recent_to_queue(self, path: str):
        """Add a recent file to the signing queue."""
        self._sidebar.set_current("sign")
        self._on_nav_changed("sign")
        self.file_list._add_any_file(path)
        self.file_list.files_changed.emit()

    # ── Drag & Drop (PDF / DOCX onto main window) ─────────────────────

    def dragEnterEvent(self, event):
        """Accept drag of PDF/DOCX files or folders."""
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                path = url.toLocalFile()
                if os.path.isdir(path) or path.lower().endswith(
                        ('.pdf', '.docx', '.doc', '.odt')):
                    event.acceptProposedAction()
                    return
        super().dragEnterEvent(event)

    def dragLeaveEvent(self, event):
        """Hide drop overlay."""
        if hasattr(self, '_drop_overlay') and self._drop_overlay:
            self._drop_overlay.setVisible(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        """Handle dropped PDF/DOCX files or folders (scanned recursively)."""
        if hasattr(self, '_drop_overlay') and self._drop_overlay:
            self._drop_overlay.setVisible(False)
        if event.mimeData().hasUrls():
            # Switch to Sign tab
            self._sidebar.set_current("sign")
            self._on_nav_changed("sign")
            for url in event.mimeData().urls():
                path = url.toLocalFile()
                if os.path.isdir(path) or path.lower().endswith(
                        ('.pdf', '.docx', '.doc', '.odt',
                         '.jpg', '.jpeg', '.png', '.bmp', '.tiff', '.tif',
                         '.webp', '.gif', '.rtf', '.txt', '.xlsx', '.xls',
                         '.pptx', '.ppt')):
                    self.file_list._add_any_file(path)
            self.file_list.files_changed.emit()
            event.acceptProposedAction()

    # ── File Operations ──────────────────────────────────────────────────

    def open_files(self, paths: List[str]):
        """Add documents opened from Finder, Explorer or the command line."""
        self._sidebar.set_current("sign")
        self._on_nav_changed("sign")
        count = self.file_list.count()
        self._add_paths(paths)
        if self.file_list.count() > count:
            self.file_list.setCurrentRow(count)  # show it in the preview
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def _add_files(self):
        start_dir = self.settings.input_dir or str(Path.home())
        ext_list = " ".join(f"*{e}" for e in CONVERTIBLE_EXTENSIONS)
        paths, _ = QFileDialog.getOpenFileNames(
            self, tr("dialog_select_files"), start_dir,
            tr("filter_pdf_and_docs", exts=ext_list)
        )
        if paths:
            self._add_paths(paths)

    def _add_paths(self, paths: List[str]):
        """Add documents to the list, as one step that can be undone."""
        # Snapshot before
        old_paths = self.file_list.get_all_paths()

        # Show progress for conversions
        convertible = [p for p in paths if is_convertible(p)]
        if convertible:
            self._log(tr("converting_files", n=len(convertible)))
            QApplication.processEvents()

        self.file_list.add_files(paths)

        if convertible:
            self._log(tr("conversion_done"))

        # Snapshot after and push undo command
        new_paths = self.file_list.get_all_paths()
        if old_paths != new_paths:
            from .undo_commands import FileListChangeCommand
            cmd = FileListChangeCommand(self.file_list, old_paths, new_paths, "Add files")
            self._sign_undo_stack.push(cmd)

        # Track recently opened files
        for p in paths:
            self._add_to_recent(p)

        # Remember the directory
        self.settings.input_dir = str(Path(paths[0]).parent)

        # Auto-suggest template based on filename patterns
        self._suggest_template_for_files()

    def _add_folder(self):
        """Add all PDF/document files from a selected folder."""
        start_dir = self.settings.input_dir or str(Path.home())
        folder = QFileDialog.getExistingDirectory(
            self, tr("dialog_select_folder") if tr("dialog_select_folder") != "dialog_select_folder" else "Select Folder",
            start_dir,
        )
        if not folder:
            return
        paths = find_supported_files(folder)
        if not paths:
            self._log(f"No supported files found in {folder}")
            return

        old_paths = self.file_list.get_all_paths()
        convertible = [p for p in paths if is_convertible(p)]
        if convertible:
            self._log(tr("converting_files", n=len(convertible)))
            QApplication.processEvents()
        self.file_list.add_files(paths)
        if convertible:
            self._log(tr("conversion_done"))
        new_paths = self.file_list.get_all_paths()
        if old_paths != new_paths:
            from .undo_commands import FileListChangeCommand
            cmd = FileListChangeCommand(self.file_list, old_paths, new_paths, "Add folder")
            self._sign_undo_stack.push(cmd)
        self.settings.input_dir = folder
        self._log(f"Added {len(paths)} files from {folder}")
        self._suggest_template_for_files()

    def _remove_selected_files(self):
        """Remove selected files with undo support."""
        old_paths = self.file_list.get_all_paths()
        self.file_list.remove_selected()
        new_paths = self.file_list.get_all_paths()
        if old_paths != new_paths:
            from .undo_commands import FileListChangeCommand
            cmd = FileListChangeCommand(self.file_list, old_paths, new_paths, "Remove files")
            self._sign_undo_stack.push(cmd)

    def _clear_all_files(self):
        """Clear all files with undo support."""
        old_paths = self.file_list.get_all_paths()
        if not old_paths:
            return
        self.file_list.clear_all()
        new_paths = self.file_list.get_all_paths()
        from .undo_commands import FileListChangeCommand
        cmd = FileListChangeCommand(self.file_list, old_paths, new_paths, "Clear files")
        self._sign_undo_stack.push(cmd)

    def _on_files_changed(self):
        count = self.file_list.count()
        self.statusBar().showMessage(tr("files_in_list", n=count))
        self._update_sign_button()
        # Update col 2 status label
        if hasattr(self, '_col2_status'):
            self._col2_status.setText(f"{count} file{'s' if count != 1 else ''}")
        if hasattr(self, '_file_count_badge'):
            self._file_count_badge.setText("1 queued" if count == 1 else f"{count} queued")
            self._file_count_badge.setStyleSheet(self._badge_qss("primary"))
        self._update_sidebar_info_card()
        # Dacă lista s-a golit, curăță preview-ul
        if count == 0:
            self.pdf_preview.clear()
            if hasattr(self, '_preview_file_label'):
                self._preview_file_label.setText("Preview")
            if hasattr(self, '_preview_mode_badge'):
                self._preview_mode_badge.setText("No file")
                self._preview_mode_badge.setStyleSheet(self._badge_qss("neutral"))

    def _manual_pdf_key(self, pdf_path: str) -> str:
        return os.path.normpath(pdf_path or "")

    def _sanitize_output_dir_for_signing(self, output_dir: str, update_ui: bool = False) -> str:
        """Do not let the DOCX conversion temp folder become a real output target."""
        if not is_conversion_temp_path(output_dir):
            return output_dir
        log.warning("Ignoring conversion temp directory as signing output: %s", output_dir)
        if update_ui and hasattr(self, "output_edit"):
            self.output_edit.setText("")
            if hasattr(self, "settings") and getattr(self.settings, "output_dir", "") == output_dir:
                self.settings.output_dir = ""
                self.settings.save()
        return ""

    def _clone_manual_placements(self, placements: List[dict]) -> List[dict]:
        cloned: List[dict] = []
        for i, entry in enumerate(placements or []):
            item = dict(entry)
            cfg = item.get("config")
            if hasattr(cfg, "clone"):
                item["config"] = cfg.clone()
            item["index"] = i
            cloned.append(item)
        return cloned

    def _remember_current_manual_placements(self):
        if not self._is_manual_control() or not hasattr(self, "pdf_preview"):
            return
        pdf_path = getattr(self.pdf_preview, "_pdf_path", "") or ""
        key = self._manual_pdf_key(pdf_path)
        if not key:
            return
        if not hasattr(self, "_manual_placements_by_pdf"):
            self._manual_placements_by_pdf = {}
        placed = self.pdf_preview.get_placed_stamps()
        if placed:
            self._manual_placements_by_pdf[key] = self._clone_manual_placements(placed)
        else:
            self._manual_placements_by_pdf.pop(key, None)

    def _restore_manual_placements_for_pdf(self, pdf_path: str):
        if not self._is_manual_control() or not hasattr(self, "pdf_preview"):
            return
        key = self._manual_pdf_key(pdf_path)
        if not hasattr(self, "_manual_placements_by_pdf"):
            self._manual_placements_by_pdf = {}
        placed = self._manual_placements_by_pdf.get(key, [])
        self.pdf_preview.set_placed_stamps(self._clone_manual_placements(placed))

    def _dynamic_xfa_reports(self, pdf_paths: List[str]):
        reports = []
        for pdf_path in pdf_paths:
            report = inspect_pdf_features(pdf_path)
            if report.is_dynamic_xfa:
                reports.append(report)
        return reports

    def _dynamic_xfa_file_list(self, reports) -> str:
        names = [Path(report.path).name for report in reports]
        shown = "\n".join(f"- {name}" for name in names[:8])
        if len(names) > 8:
            shown += f"\n... +{len(names) - 8}"
        return shown

    def _warn_if_dynamic_xfa_selected(self, pdf_path: str):
        reports = self._dynamic_xfa_reports([pdf_path])
        if not reports:
            return
        key = str(Path(pdf_path).resolve())
        if not hasattr(self, "_dynamic_xfa_warning_seen"):
            self._dynamic_xfa_warning_seen = set()
        if key in self._dynamic_xfa_warning_seen:
            return
        self._dynamic_xfa_warning_seen.add(key)
        filename = Path(pdf_path).name
        self._log(tr("pdf_xfa_log", file=filename))
        _styled_warning(
            self,
            tr("pdf_xfa_title"),
            tr("pdf_xfa_selected_message", files=f"- {filename}"),
        )

    def _confirm_no_dynamic_xfa_pdfs(self, pdf_paths: List[str]) -> bool:
        return self._confirm_dynamic_xfa_pdfs_for_mode(pdf_paths, "visual_only")

    def _confirm_dynamic_xfa_pdfs_for_mode(self, pdf_paths: List[str], effective_mode: str) -> bool:
        self._xfa_field_choice = ""
        reports = self._dynamic_xfa_reports(pdf_paths)
        if not reports:
            return True
        files = self._dynamic_xfa_file_list(reports)
        if effective_mode in ("pkcs11", "p12"):
            choice = self._resolve_xfa_field_choice(reports)
            if choice is None:
                return False  # user cancelled the field picker
            self._xfa_field_choice = choice
            if choice:
                self._log(tr("signer_existing_field_target", field=choice))
            else:
                self._log(tr("pdf_xfa_container_log", files=files.replace("\n", "; ")))
            return True
        self._log(tr("pdf_xfa_block_log", files=files.replace("\n", "; ")))
        _styled_warning(
            self,
            tr("pdf_xfa_title"),
            tr("pdf_xfa_signing_blocked", files=files),
        )
        return False

    def _xfa_field_for_paths_auto(self, pdf_paths: List[str]) -> str:
        """Non-interactive XFA field pick for watch-folder/auto signing.

        Priority: anchor text from the XFA template, then the saved
        pattern, then the single empty field when there is exactly one;
        otherwise falls back to the invisible signature.
        """
        try:
            reports = self._dynamic_xfa_reports(pdf_paths)
        except Exception:
            return ""
        if not reports:
            return ""
        matched = self._xfa_anchor_match(reports)
        if not matched:
            fields = self._xfa_empty_fields_for_reports(reports)
            if not fields:
                return ""
            matched = self._xfa_pattern_match(fields)
            if not matched and len(fields) == 1:
                matched = fields[0]
        if matched:
            self._log(tr("signer_existing_field_target", field=matched))
        return matched

    def _xfa_anchor_match(self, reports) -> str:
        """Signature field next to the configured approval text, or "".

        Resolves the anchor text (e.g. "Aprob cele prevazute in prezentul
        document") against the XFA template of each report; works even
        when the field is not yet materialized in AcroForm.
        """
        anchor = (
            getattr(getattr(self, "settings", None), "xfa_anchor_text", "")
            or ""
        ).strip()
        if not anchor:
            return ""
        from ..core.xfa_fields import match_anchor_to_acroform_field
        for report in reports:
            try:
                name, _exists = match_anchor_to_acroform_field(
                    report.path, anchor,
                )
            except Exception as exc:
                log.debug("XFA anchor match failed for %s: %s",
                          report.path, exc)
                continue
            if name:
                self._log(tr("xfa_anchor_matched", text=anchor, field=name))
                return name
        return ""

    def _xfa_empty_fields_for_reports(self, reports) -> list:
        """Ordered, de-duplicated union of empty sig fields across reports."""
        seen = []
        for report in reports:
            for name in getattr(report, "empty_sig_fields", ()):
                if name not in seen:
                    seen.append(name)
        return seen

    def _xfa_pattern_match(self, fields: list) -> str:
        """Return the field matched by the saved pattern, or "" if ambiguous."""
        pattern = (
            getattr(self.settings, "xfa_preferred_field_pattern", "") or ""
        ).strip().lower()
        if not pattern:
            return ""
        matches = [f for f in fields if pattern in f.lower()]
        return matches[0] if len(matches) == 1 else ""

    def _resolve_xfa_field_choice(self, reports) -> Optional[str]:
        """Pick the signature field for an XFA signing batch.

        Priority: anchor text from the XFA template, then the saved
        pattern, then the field picker dialog. Returns the field name,
        "" for an invisible container signature, or None when the user
        cancels the dialog.
        """
        matched = self._xfa_anchor_match(reports)
        if matched:
            return matched
        fields = self._xfa_empty_fields_for_reports(reports)
        if not fields:
            return ""
        matched = self._xfa_pattern_match(fields)
        if matched:
            return matched

        from ..core.pdf_features import list_signature_fields
        from .dialogs import SigFieldPickerDialog

        # Page/rect details from the first report that has empty fields
        infos = []
        for report in reports:
            if report.empty_sig_fields:
                try:
                    infos = [
                        f for f in list_signature_fields(report.path)
                        if not f.is_filled
                    ]
                except Exception:
                    infos = []
                break
        known = {f.name for f in infos}
        from ..core.pdf_features import SignatureFieldInfo
        for name in fields:
            if name not in known:
                infos.append(SignatureFieldInfo(name=name, is_filled=False))

        preselect = fields[0] if len(fields) == 1 else ""
        dlg = SigFieldPickerDialog(
            self,
            filename=Path(reports[0].path).name,
            fields=infos,
            preselect=preselect,
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        choice = dlg.selected_field()
        if choice and dlg.should_remember():
            self.settings.xfa_preferred_field_pattern = choice
            self.settings.save()
        return choice

    def _on_file_selected(self, row: int):
        """Când se selectează un fișier din listă, încarcă preview-ul."""
        # Don't change preview while name-not-found is active
        if hasattr(self, 'pdf_preview') and getattr(self.pdf_preview, '_nnf_active', False):
            return
        self._remember_current_manual_placements()
        if row < 0 or row >= self.file_list.count():
            self.pdf_preview.clear()
            if hasattr(self, '_preview_file_label'):
                self._preview_file_label.setText("Preview")
            return

        item = self.file_list.item(row)
        if not item:
            return
        pdf_path = item.data(Qt.ItemDataRole.UserRole)
        if not pdf_path:
            return

        # Determinăm pagina de afișat pe baza ștampilei curente
        page_num = 0
        stamp = self._get_current_stamp()
        if stamp:
            page_sel = stamp.placement.page
            if page_sel == "last":
                try:
                    import fitz
                    doc = fitz.open(pdf_path)
                    page_num = len(doc) - 1
                    doc.close()
                except Exception:
                    page_num = 0
            elif page_sel == "custom" and stamp.placement.page_number:
                page_num = stamp.placement.page_number - 1

        self.pdf_preview.load_pdf(pdf_path, page_num)
        self._warn_if_dynamic_xfa_selected(pdf_path)

        # Afișează calea (cu middle-ellipsis dacă e prea lungă) în status bar
        if len(pdf_path) > 60:
            display_path = pdf_path[:20] + "\u2026" + pdf_path[-40:]
        else:
            display_path = pdf_path
        self.statusBar().showMessage(display_path)
        self.statusBar().setToolTip("")
        if hasattr(self, '_preview_file_label'):
            self._preview_file_label.setText(Path(pdf_path).name)
            self._preview_file_label.setToolTip(pdf_path)
        if hasattr(self, '_preview_mode_badge'):
            if self._is_manual_control():
                self._preview_mode_badge.setText("Manual placement")
                self._preview_mode_badge.setStyleSheet(self._badge_qss("primary"))
            else:
                self._preview_mode_badge.setText("Template preview")
                self._preview_mode_badge.setStyleSheet(self._badge_qss("primary"))

        # Încarcă ștampila activă în preview (rescan needed for new file)
        self._update_preview_stamp(rescan=True)
        self._restore_manual_placements_for_pdf(pdf_path)

    def _update_preview_stamp(self, rescan: bool = False):
        """Actualizează ștampila afișată în preview pe baza combo-ului curent.

        Args:
            rescan: if True, re-scan PDF for name occurrences (expensive).
                    Only needed when stamp or name variants change.
        """
        # Ensure preview has current profile variables for stamp text resolution
        self.pdf_preview.set_extra_variables(self._build_extra_variables())
        stamp = self._get_current_stamp()
        manual = self._is_manual_control()
        if stamp:
            # Sync UI → stamp (conditional rules / _apply_template may have overwritten)
            _ui_mode = None
            if manual and hasattr(self, '_placement_mode_combo'):
                _ui_mode = self._placement_mode_combo.currentData()
                if _ui_mode:
                    stamp.placement.mode = _ui_mode
            # Auto-populate name_variants from settings if stamp has none
            if (stamp.placement.mode == "auto_detect"
                    and not stamp.placement.auto_detect.name_variants
                    and self.settings.name_variants):
                stamp.placement.auto_detect.name_variants = list(self.settings.name_variants)
                self._name_edit.blockSignals(True)
                self._name_edit.setText(", ".join(stamp.placement.auto_detect.name_variants))
                self._name_edit.blockSignals(False)
            # Sync NAME field → stamp variants (use combo state, not stamp mode)
            if (_ui_mode == "auto_detect"
                    and hasattr(self, '_name_edit') and self._name_edit.isVisible()):
                _cur = self._name_edit.text().strip()
                if _cur:
                    stamp.placement.auto_detect.name_variants = [
                        v.strip() for v in _cur.split(",") if v.strip()
                    ]
            self.pdf_preview.set_stamp(stamp, rescan=(rescan and not manual))
        else:
            self.pdf_preview.set_stamp(None)
        self._update_stamp_info()

    def _on_stamp_position_changed(self, x_pt: float, y_pt: float, page_num: int = 0):
        """Save stamp position when user drags it in preview."""
        stamp = self._get_current_stamp()
        if not stamp:
            return

        if page_num > 0:
            stamp.placement.set_position_for_page(page_num, x_pt, y_pt)
            self._log(tr("log_stamp_repositioned_page",
                         name=stamp.name, page=page_num,
                         x=f"{x_pt:.1f}", y=f"{y_pt:.1f}"))
        else:
            stamp.placement.override_x = x_pt
            stamp.placement.override_y = y_pt
            self._log(tr("log_stamp_repositioned",
                         name=stamp.name,
                         x=f"{x_pt:.1f}", y=f"{y_pt:.1f}"))
        self._update_stamp_info()

    def _on_stamp_scale_changed(self, new_scale: float):
        """Propagate stamp scale from preview resize to the global stamp config."""
        stamp = self._get_current_stamp()
        if stamp:
            stamp.scale = new_scale
            self._update_stamp_info()
            # Track that user interactively changed scale so _apply_template
            # won't overwrite it with the template's default scale.
            self._interactive_scale = new_scale

    def _on_page_selection_changed(self, selected_pages: list):
        """Handle page selection changes from preview."""
        stamp = self._get_current_stamp()
        if not stamp:
            return

        stamp.placement.page = "custom_selection"
        stamp.placement.selected_pages = selected_pages

        if not selected_pages:
            pages_str = tr("pages_none")
        elif len(selected_pages) <= 5:
            pages_str = ", ".join(str(p) for p in selected_pages)
        else:
            pages_str = tr("pages_count", count=len(selected_pages))

        self._log(tr("log_pages_selected", name=stamp.name, pages=pages_str))
        self._update_stamp_info()

    def _on_skip_file_from_preview(self):
        """Skip (remove) the currently previewed file when no occurrences found."""
        current_row = self.file_list.currentRow()
        if current_row < 0:
            return
        old_paths = self.file_list.get_all_paths()
        self.file_list.takeItem(current_row)
        new_paths = self.file_list.get_all_paths()
        if old_paths != new_paths:
            from .undo_commands import FileListChangeCommand
            cmd = FileListChangeCommand(self.file_list, old_paths, new_paths, "Skip file")
            self._sign_undo_stack.push(cmd)
        # Select next file (or previous if last was removed)
        if self.file_list.count() > 0:
            new_row = min(current_row, self.file_list.count() - 1)
            self.file_list.setCurrentRow(new_row)

    def _on_placed_stamps_count_changed(self, count: int) -> None:
        """Update the sidebar placements chip when the preview's placed-stamps
        count changes. Shows 'N semnături plasate' when N > 0, hides at 0."""
        self._remember_current_manual_placements()
        chip = getattr(self, "_sb_placements_chip", None)
        if chip is None:
            return
        if count <= 0:
            chip.set_text("")  # StatusChip hides itself when text is empty
            chip.setVisible(False)
        else:
            chip.set_text(tr("n_signatures_placed", count=count))
            chip.setVisible(True)
        self._update_sidebar_info_card()

    def _browse_output(self):
        d = QFileDialog.getExistingDirectory(
            self,
            tr("dialog_output_dir"),
            self._initial_folder_for_dialog(
                self.output_edit.text() if hasattr(self, "output_edit") else "",
                getattr(self.settings, "output_dir", ""),
            ),
        )
        if d:
            self.output_edit.setText(d)
            # Persist output directory
            self.settings.output_dir = d
            self.settings.save()

    def _initial_folder_for_dialog(self, *candidates: str) -> str:
        for candidate in candidates:
            path = os.path.expanduser((candidate or "").strip())
            if path and os.path.isdir(path):
                return path
        downloads = os.path.join(os.path.expanduser("~"), "Downloads")
        return downloads if os.path.isdir(downloads) else os.path.expanduser("~")

    # ── Signing Mode ─────────────────────────────────────────────────────

    def _on_signing_mode_changed(self, _index=None):
        """Update panel visibility based on selected signing mode."""
        # Guard: may be called before all widgets exist
        if not hasattr(self, 'sign_mode_combo') or not hasattr(self, 'token_panel'):
            return
        mode = self.sign_mode_combo.currentData()
        self.token_panel.setVisible(mode in ("auto", "pkcs11"))
        self.p12_panel.setVisible(mode in ("auto", "p12"))
        self.cloud_panel.setVisible(mode == "cloud")
        if hasattr(self, "_workflow_status_badge"):
            mode_labels = {
                "auto": "Auto",
                "pkcs11": "Token",
                "p12": "Digital",
                "visual_only": "Visual only",
                "cloud": "Cloud",
            }
            self._workflow_status_badge.setText(mode_labels.get(mode, mode or "Auto"))
            badge_variant = "warning" if mode == "cloud" else "primary"
            self._workflow_status_badge.setStyleSheet(
                self._badge_qss(badge_variant)
            )
        if hasattr(self, "_workflow_title"):
            self._workflow_title.setText(self._workflow_signing_title())

        # Show Generate/Delete/Manage cert only for P12 mode (not Auto)
        show_cert_btns = (mode == "p12")
        self.btn_gen_cert.setVisible(show_cert_btns)
        self.btn_manage_certs.setVisible(show_cert_btns)
        # Chips are hidden stubs — keep their data updated for backward compat
        self.p12_label.setVisible(False)

        # Update P12 label (StatusChip — hidden, data only)
        if self.p12_edit.text() and os.path.isfile(self.p12_edit.text()):
            self.p12_label.set_text(f"{tr('cert_active')} {Path(self.p12_edit.text()).name}")
            self.p12_label.set_variant("success")
        else:
            self.p12_label.set_text(tr("cert_none"))
            self.p12_label.set_variant("warning")

        # Save preference
        self.settings.signing_mode = mode
        self.settings.save()
        log.info(f"[SIGNING-MODE] Main page signing mode changed to '{mode}', saved to AppSettings")

        # Update status bar with consolidated signing status
        self._update_signing_status_bar()

        # Dynamic status is handled by _update_sign_button
        self._update_sign_button()
        self._update_sidebar_info_card()
        if hasattr(self, "_workflow_title"):
            self._workflow_title.setText(self._workflow_signing_title())

    def _update_signing_status_bar(self):
        """Show a single consolidated signing status line in the status bar."""
        if not hasattr(self, 'sign_mode_combo'):
            return
        mode = self.sign_mode_combo.currentData()
        mode_labels = {
            "auto": "Auto",
            "pkcs11": "Token",
            "p12": "Digital",
            "visual_only": "Visual",
            "cloud": "Cloud",
        }
        parts = [f"Mode: {mode_labels.get(mode, mode)}"]

        # Certificate info
        if mode in ("auto", "p12"):
            p12_path = self.p12_edit.text().strip() if hasattr(self, 'p12_edit') else ""
            if p12_path and os.path.isfile(p12_path):
                parts.append(f"Certificate: {Path(p12_path).name}")
            else:
                parts.append("Certificate: none")

        # Token info
        if mode in ("auto", "pkcs11"):
            token_text = self.token_label.text() if hasattr(self, 'token_label') else ""
            if token_text:
                parts.append(f"Token: {token_text}")

        try:
            cert_status = self._active_certificate_status()
            parts.append(f"Cert: {cert_status.compact_summary()}")
        except Exception as e:
            log.debug(f"Certificate status bar update failed: {e}")

        policy = f"PAdES: {self._pades_profile_label()}"
        policy_flags = []
        if self._require_tsa_for_signing():
            policy_flags.append("TSA required")
        if self._effective_ltv_enabled():
            policy_flags.append("LTV enabled")
        if self._qualified_guard_enabled():
            policy_flags.append("qualified guard")
        if policy_flags:
            policy += f" ({', '.join(policy_flags)})"
        parts.append(policy)

        # Stamp info
        stamp = self._get_current_stamp()
        if stamp:
            parts.append(f"Stamp: {self.stamp_combo.currentText()}")

        self.statusBar().showMessage(" | ".join(parts))

    def _show_cloud_sign_dialog(self):
        """Show cloud signing authentication dialog."""
        from .dialogs.cloud_sign_dialog import CloudSignDialog
        dlg = CloudSignDialog(dark=(self.settings.theme == "dark"), parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            adapter, cert, pin = dlg.get_result()
            if adapter and cert:
                self._cloud_adapter = adapter
                self._cloud_cert = cert
                self._cloud_pin = pin
                self.cloud_label.set_text(tr("status_cloud_ready"))
                self.cloud_label.set_variant("success")
                self._log(tr("cloud_sign_ready", name=cert.name))
                self._update_sign_button()

    def _browse_p12(self):
        """Browse for a .p12/.pfx certificate file."""
        # Start in cert dir if exists, otherwise home
        start_dir = str(get_cert_dir()) if get_cert_dir().exists() else str(Path.home())
        path, _ = QFileDialog.getOpenFileName(
            self, tr("dialog_select_cert"),
            start_dir,
            tr("filter_certificates"),
        )
        if path:
            self._set_p12_path(path)

    def _generate_certificate(self):
        """Open dialog to generate a new self-signed certificate."""
        dlg = CertificateGeneratorDialog(self, settings=self.settings)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            generated = dlg.generated_path()
            if generated and os.path.isfile(generated):
                self._set_p12_path(generated)
                self._log(tr("log_cert_generated_set", name=Path(generated).name))

    def _manage_certificates(self):
        """Open dialog to view/select/delete generated certificates."""
        dlg = CertificateManagerDialog(self, current_p12=self.p12_edit.text())
        if dlg.exec() == QDialog.DialogCode.Accepted:
            selected = dlg.selected_path()
            if selected and os.path.isfile(selected):
                self._set_p12_path(selected)
                self._log(tr("log_cert_selected", name=Path(selected).name))

    def _set_p12_path(self, path: str):
        """Set the P12 certificate path and update UI."""
        self.p12_edit.setText(path)
        self.settings.p12_path = path
        self.settings.save()
        self._p12_passphrase_cache = ""  # reset cache on cert change
        self.p12_label.set_text(f"{tr('cert_active')} {Path(path).name}")
        self.p12_label.set_variant("success")
        self._update_sign_button()

    # ── Profile Management ────────────────────────────────────────────────

    def _set_language(self, lang_code: str):
        """Change the UI language and rebuild the interface."""
        old_lang = get_language()
        if lang_code == old_lang:
            return

        set_language(lang_code)
        self.settings.language = lang_code
        self.settings.save()

        # Rebuild menu completely (uses tr() at build time)
        self.menuBar().clear()
        self._build_menu()

        # Retranslate all visible widget texts
        self._retranslate_ui()

        self._log(f"{'Limba schimbata' if lang_code == 'ro' else 'Language changed'}: {lang_code.upper()}")

    def _retranslate_ui(self):
        """Update all visible text in the UI to the current language."""
        # Window title
        self.setWindowTitle(tr("app_title"))

        # File panel
        # file_group_box has no title — buttons serve as header
        self.btn_add_files.setText(tr('btn_add_files'))
        self.btn_add_folder.setText(tr('btn_add_folder'))
        self.btn_remove_files.setText(tr('btn_remove'))
        self.btn_clear_files.setText(tr('btn_clear_files'))
        if hasattr(self, 'btn_dry_run'):
            self.btn_dry_run.setText(tr("btn_dry_run"))

        # Sign group
        self.sign_group.set_title(tr("sign_group"))
        self.output_edit.setPlaceholderText(tr("output_placeholder"))

        # Update sidebar labels (no tab text anymore — sidebar labels are static English as per redesign)
        if hasattr(self, '_sidebar'):
            pass  # Sidebar labels are static English as per redesign


        # Signing mode (bar — no group title needed)
        # Rebuild sign mode combo preserving selection
        self.sign_mode_combo.blockSignals(True)
        current_mode = self.sign_mode_combo.currentData()
        self.sign_mode_combo.clear()
        self.sign_mode_combo.addItem(main_icon("method-auto"), tr('mode_auto'), "auto")
        self.sign_mode_combo.addItem(main_icon("method-token-physical"), tr('mode_pkcs11'), "pkcs11")
        self.sign_mode_combo.addItem(main_icon("method-software-cert"), tr('mode_p12'), "p12")
        self.sign_mode_combo.addItem(main_icon("method-visual-stamp"), tr('mode_visual'), "visual_only")
        self._set_signing_mode_combo_data(current_mode or self.settings.signing_mode or "auto")
        self.sign_mode_combo.blockSignals(False)
        if hasattr(self, 'sign_mode_seg'):
            self.sign_mode_seg.set_labels(["Auto", "Token", "Digital", "Visual"])
            self.sign_mode_seg.set_current(
                self._signing_mode_segment_index(current_mode or self.settings.signing_mode or "auto")
            )

        # Token
        self.btn_connect.setText(f"\U0001f50c {tr('btn_connect')}")
        self.btn_disconnect.setText(f"\u23cf {tr('btn_disconnect')}")
        if hasattr(self, "btn_select_token_cert"):
            self.btn_select_token_cert.setText(tr("pkcs11_cert_select_btn"))

        # P12
        self.p12_edit.setPlaceholderText(tr("p12_placeholder"))
        if hasattr(self, "btn_select_digital_cert"):
            self.btn_select_digital_cert.setText(tr("digital_cert_select_btn"))
        self.btn_gen_cert.setText(tr('btn_gen_cert'))
        self.btn_manage_certs.setText(tr('btn_manage_certs'))

        # Cloud
        self.btn_cloud_login.setText(tr('cloud_sign_login'))

        # Sign / Cancel buttons
        self.btn_cancel.setText(tr('btn_cancel'))

        # Preview widget
        self.lbl_preview.set_title(tr("lbl_preview"))
        self.pdf_preview._btn_sel_all.setText(tr("btn_all"))
        self.pdf_preview._btn_sel_none.setText(tr("btn_none"))
        self.pdf_preview._btn_sel_first.setText(tr("btn_first"))
        self.pdf_preview._btn_sel_last.setText(tr("btn_last"))
        self.pdf_preview._page_check.setText(tr("stamp_on_page_short"))
        self.pdf_preview._occ_btn_prev.setText(tr("btn_prev_occ"))
        self.pdf_preview._occ_btn_next.setText(tr("btn_next_occ"))
        self.pdf_preview._occ_btn_sel_all.setText(tr("btn_select_all"))
        self.pdf_preview._occ_btn_desel_all.setText(tr("btn_deselect_all"))
        if not self.pdf_preview._pdf_doc:
            self.pdf_preview._info.setText(tr("select_pdf_hint"))

        # Update sign button and status (calls _on_signing_mode_changed internally)
        self._on_signing_mode_changed()

        # Approach segmented control
        if hasattr(self, '_approach_seg'):
            self._approach_seg.set_labels([tr("approach_manual"), tr("approach_template")])

        # Refresh manual-mode combo labels on language change
        if hasattr(self, '_placement_mode_combo'):
            _pm_idx = self._placement_mode_combo.currentIndex()
            self._placement_mode_combo.blockSignals(True)
            self._placement_mode_combo.clear()
            self._placement_mode_combo.addItem(tr("placement_fixed"), "fixed")
            self._placement_mode_combo.addItem(tr("placement_auto_detect"), "auto_detect")
            self._placement_mode_combo.setCurrentIndex(_pm_idx)
            self._placement_mode_combo.blockSignals(False)

        if hasattr(self, '_anchor_combo'):
            _ac_idx = self._anchor_combo.currentIndex()
            self._anchor_combo.blockSignals(True)
            self._anchor_combo.clear()
            for display_key, data_val in [
                ("anchor_top_left", "top-left"),
                ("anchor_top_center", "top-center"),
                ("anchor_top_right", "top-right"),
                ("anchor_center_left", "center-left"),
                ("anchor_center", "center"),
                ("anchor_center_right", "center-right"),
                ("anchor_bottom_left", "bottom-left"),
                ("anchor_bottom_center", "bottom-center"),
                ("anchor_bottom_right", "bottom-right"),
            ]:
                self._anchor_combo.addItem(tr(display_key), data_val)
            self._anchor_combo.setCurrentIndex(_ac_idx)
            self._anchor_combo.blockSignals(False)

        if hasattr(self, '_page_combo'):
            _pc_idx = self._page_combo.currentIndex()
            self._page_combo.blockSignals(True)
            self._page_combo.clear()
            self._page_combo.addItem(tr("page_all"), "all")
            self._page_combo.addItem(tr("page_first"), "first")
            self._page_combo.addItem(tr("page_last"), "last")
            self._page_combo.addItem(tr("page_custom"), "custom")
            self._page_combo.setCurrentIndex(_pc_idx)
            self._page_combo.blockSignals(False)

        if hasattr(self, '_sign_stamp_label'):
            self._sign_stamp_label.setText("STAMP")
        if hasattr(self, '_sign_placement_label'):
            self._sign_placement_label.setText("PLACEMENT")
        if hasattr(self, '_sign_page_label'):
            self._sign_page_label.setText("PAGE")
        if hasattr(self, '_sign_autodetect_label'):
            self._sign_autodetect_label.setText("NAME")
        if hasattr(self, '_sign_position_label'):
            self._sign_position_label.setText("POSITION")
        if hasattr(self, '_sign_out_label'):
            self._sign_out_label.setText("DIRECTORY")
        if hasattr(self, '_manual_place_hint'):
            self._manual_place_hint.setText(tr("manual_place_hint"))
        if hasattr(self, '_manual_overwrite_check'):
            self._manual_overwrite_check.setText(tr("manual_overwrite_original"))
            self._manual_overwrite_check.setToolTip(tr("manual_overwrite_original_tip"))
        if hasattr(self, '_template_place_hint'):
            self._template_place_hint.setText(tr("template_place_hint"))
        if hasattr(self, '_sign_tmpl_label'):
            self._sign_tmpl_label.setText("TEMPLATE")
        if hasattr(self, '_side_combo'):
            _sc_idx = self._side_combo.currentIndex()
            self._side_combo.blockSignals(True)
            self._side_combo.clear()
            self._side_combo.addItem(tr("template_side_below") if tr("template_side_below") != "template_side_below" else "Below", "bottom")
            self._side_combo.addItem(tr("template_side_above") if tr("template_side_above") != "template_side_above" else "Above", "top")
            self._side_combo.addItem(tr("template_side_left"), "left")
            self._side_combo.addItem(tr("template_side_right"), "right")
            self._side_combo.setCurrentIndex(_sc_idx)
            self._side_combo.blockSignals(False)

    # ── Signature Verification ────────────────────────────────────────────

    def _open_verify_signatures(self):
        """Open signature verification dialog, pre-loaded with selected PDF if any."""
        pdf_path = ""
        # Try to get first selected file from the file list
        if self.file_list.count() > 0:
            items = self.file_list.selectedItems()
            if items:
                pdf_path = items[0].data(Qt.ItemDataRole.UserRole)
            else:
                # First file in list
                item = self.file_list.item(0)
                if item:
                    pdf_path = item.data(Qt.ItemDataRole.UserRole)
        dlg = SignatureVerifyDialog(
            self, pdf_path=pdf_path,
            trust_store_paths=self.settings.trust_store_paths,
        )
        dlg.exec()

    def _get_current_signing_mode(self) -> str:
        """Return current signing mode from combo."""
        return self.sign_mode_combo.currentData() or "auto"

    def _open_pkcs11_session_from_settings(
        self,
        pin: str,
        *,
        lib_path: Optional[str] = None,
        slot_no: Optional[int] = None,
        token_label: Optional[str] = None,
        cert_label: Optional[str] = None,
        key_label: Optional[str] = None,
        cert_id_hex: Optional[str] = None,
        key_id_hex: Optional[str] = None,
    ) -> None:
        from ..core.ca_chain import load_ca_chain

        ca_chain = load_ca_chain(get_assets_dir())
        self.pkcs11.open_session(
            lib_path=lib_path if lib_path is not None else self.settings.pkcs11_lib,
            pin=pin,
            slot_no=slot_no if slot_no is not None else self.settings.pkcs11_slot,
            ca_chain=ca_chain if ca_chain else None,
            cert_label=cert_label if cert_label is not None else getattr(self.settings, "pkcs11_cert_label", ""),
            key_label=key_label if key_label is not None else getattr(self.settings, "pkcs11_key_label", ""),
            cert_id_hex=cert_id_hex if cert_id_hex is not None else getattr(self.settings, "pkcs11_cert_id_hex", ""),
            key_id_hex=key_id_hex if key_id_hex is not None else getattr(self.settings, "pkcs11_key_id_hex", ""),
            token_label=token_label if token_label is not None else getattr(self.settings, "pkcs11_token_label", ""),
        )

    # ── Token Management ─────────────────────────────────────────────────

    def _update_token_status(self):
        _c = get_colors(self.settings.theme == "dark")
        _r = RADIUS['sm']
        if self.pkcs11.signer is not None:
            self.token_label.set_text(tr('token_connected'))
            self.token_label.set_variant("success")
            # Hide Connect, show Disconnect when connected
            self.btn_connect.setVisible(False)
            self.btn_disconnect.setEnabled(True)
            self.btn_disconnect.setVisible(True)
            self.btn_disconnect.setStyleSheet(self._danger_outline_button_qss())
        else:
            self.token_label.set_text(tr('token_disconnected'))
            self.token_label.set_variant("neutral")
            # Show Connect, hide Disconnect when disconnected
            self.btn_connect.setVisible(True)
            self.btn_connect.setEnabled(True)
            self.btn_connect.setStyleSheet(
                f"QPushButton {{ background-color: {_c['primary-500']}; color: {_c['text-on-primary']}; "
                f"border: none; border-radius: {_r}px; padding: 0 8px; "
                f"font-size: 12px; font-weight: 500; "
                f"min-height: {BTN_H_SECONDARY}px; max-height: {BTN_H_SECONDARY}px; }}"
                f"QPushButton:hover {{ background-color: {_c['primary-600']}; }}"
                f"QPushButton:pressed {{ background-color: {_c['primary-700']}; }}"
            )
            self.btn_disconnect.setVisible(False)
        self._update_sign_button()
        # Refresh certificate status text + sidebar so they reflect the new
        # token state (otherwise a stale P12 snapshot lingers after connect).
        if hasattr(self, "_cert_status_line"):
            self._update_certificate_status_display()
        if hasattr(self, "_sb_info_card"):
            self._update_sidebar_info_card()

    def _purge_saved_pin_on_bad_pin(self, error) -> bool:
        """Drop any saved PIN when *error* is a wrong/locked PIN.

        Re-submitting a stale saved PIN on every connect / certificate scan /
        session reopen can burn through the token's retry counter and lock the
        card. When the token reports an incorrect or locked PIN, forget the
        saved PIN immediately so it is never auto-replayed or pre-filled again.
        Returns True if the error was PIN-related.
        """
        try:
            category = classify_pkcs11_error(error).category
        except Exception:
            return False
        if category not in ("pin_incorrect", "pin_locked"):
            return False
        try:
            self.pkcs11.delete_pin()
        except Exception:
            pass
        if getattr(self.settings, "pin_saved", False):
            self.settings.pin_saved = False
            try:
                self.settings.save()
            except Exception:
                pass
        self._log(tr("pkcs11_saved_pin_cleared"))
        return True

    def _known_p12_passphrase(self, p12_path: str) -> Optional[str]:
        """The password if it is already known and right; "" when none is needed."""
        for candidate in dict.fromkeys([self._p12_passphrase_cache, ""]):
            if check_p12_password(p12_path, candidate):
                return candidate
        saved = _load_p12_passphrase(p12_path) or ""
        if saved and check_p12_password(p12_path, saved):
            self._p12_passphrase_cache = saved
            return saved
        return None

    def _obtain_p12_passphrase(self, p12_path: str) -> Optional[str]:
        """Known or typed password, always verified; None when the user gives up."""
        try:
            password = self._known_p12_passphrase(p12_path)
            error = ""
            while password is None:
                dlg = P12PasswordDialog(
                    p12_filename=Path(p12_path).name, parent=self, error=error)
                if dlg.exec() != QDialog.DialogCode.Accepted:
                    return None
                typed = dlg.get_password()
                if typed and check_p12_password(p12_path, typed):
                    password = self._p12_passphrase_cache = typed
                    if dlg.should_save():
                        _save_p12_passphrase(typed, p12_path)
                else:
                    error = "Wrong password, or not a valid certificate file."
            return password
        except OSError as e:
            _styled_warning(self, tr("error"), f"The certificate file cannot be read: {e}")
            return None

    def _remember_pin_choice(self, pin: str, save: bool):
        """Store the PIN that just worked, or forget the stored one."""
        if save and pin:
            self.settings.pin_saved = bool(self.pkcs11.save_pin(pin))
            if not self.settings.pin_saved:
                self._log("\u26a0\ufe0f The PIN could not be saved in the system keychain.")
        else:
            self.pkcs11.delete_pin()
            self.settings.pin_saved = False
        self.settings.save()

    def _connect_token(self):
        # Don't reopen the session while a signing worker is using it.
        if self.worker is not None and self.worker.isRunning():
            _styled_info(self, tr("signing_in_progress_title"), tr("signing_in_progress_msg"))
            return
        # ── Check library path ──
        lib_path = self.settings.pkcs11_lib
        if not lib_path:
            _styled_warning(self, tr("pkcs11_lib_missing_title"), tr("pkcs11_lib_missing_msg"))
            return

        if not os.path.exists(lib_path):
            _styled_warning(self, tr("pkcs11_lib_not_found_title"), tr("pkcs11_lib_not_found_msg", path=lib_path))
            return

        # ── Ask for PIN ──
        saved_pin = self.pkcs11.load_pin()
        dlg = PinDialog(self, saved_pin=saved_pin)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return

        pin = dlg.get_pin()
        if not pin:
            _styled_info(self, tr("pin_required_title"), tr("pin_required_msg"))
            return

        # ── Try to connect ──
        self._log(tr("token_connecting"))
        try:
            self._open_pkcs11_session_from_settings(pin, lib_path=lib_path)
            self._remember_pin_choice(pin, dlg.should_save())
            self._log(f"✅ {tr('token_connected_ok')}")
        except Exception as e:
            # Scrub the PIN from the error text before it ever reaches the log
            # file or a dialog — some middleware echoes login args verbatim.
            raw_error = scrub_pin(str(e).strip() or type(e).__name__, pin)
            self._log(f"❌ {tr('token_connect_error')}: {raw_error}")
            info = classify_pkcs11_error(
                raw_error,
                lib_path=lib_path,
                slot_no=getattr(self.settings, "pkcs11_slot", 0),
                pin=pin,
            )
            # Wrong/locked PIN: forget the saved PIN so it is not auto-replayed
            # on the next attempt (prevents burning the token's retry counter).
            self._purge_saved_pin_on_bad_pin(raw_error)
            title = info.title
            msg = info.message
            if info.retryable:
                msg += "\n\nSignPDF already retried once for transient token/middleware errors."

            _styled_warning(self, title, msg)
        self._update_token_status()

    def _select_pkcs11_certificate(self):
        """Scan the configured PKCS#11 slot and persist a certificate choice."""
        # Scanning closes/reopens the token session — never do that while a
        # signing worker is mid-operation on another thread.
        if self.worker is not None and self.worker.isRunning():
            _styled_info(self, tr("signing_in_progress_title"), tr("signing_in_progress_msg"))
            return
        lib_path = self._st_pkcs11_lib_edit.text().strip() if hasattr(self, "_st_pkcs11_lib_edit") else self.settings.pkcs11_lib
        if not lib_path:
            _styled_warning(self, tr("pkcs11_lib_missing_title"), tr("pkcs11_lib_missing_msg"))
            return
        if not os.path.exists(lib_path):
            _styled_warning(self, tr("pkcs11_lib_not_found_title"), tr("pkcs11_lib_not_found_msg", path=lib_path))
            return

        slot_no = self._st_slot_spin.value() if hasattr(self, "_st_slot_spin") else self.settings.pkcs11_slot
        saved_pin = self.pkcs11.load_pin()
        dlg = PinDialog(self, saved_pin=saved_pin)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        pin = dlg.get_pin()

        previous_session = {
            "lib_path": getattr(self.settings, "pkcs11_lib", ""),
            "slot_no": getattr(self.settings, "pkcs11_slot", 0),
            "token_label": getattr(self.settings, "pkcs11_token_label", ""),
            "cert_label": getattr(self.settings, "pkcs11_cert_label", ""),
            "key_label": getattr(self.settings, "pkcs11_key_label", ""),
            "cert_id_hex": getattr(self.settings, "pkcs11_cert_id_hex", ""),
            "key_id_hex": getattr(self.settings, "pkcs11_key_id_hex", ""),
        }

        # IDPrime and some other PKCS#11 libraries reject a second concurrent
        # session on the same token. Close any active session so list_certificates
        # can open its own clean session for enumeration.
        had_active_session = self.pkcs11.is_connected
        if had_active_session:
            log.info("Closing active PKCS#11 session before certificate enumeration")
            self.pkcs11.close_session()
        selection_committed = False
        pin_failed = False

        def restore_previous_session() -> None:
            # Never replay a PIN that the token just rejected — a second/third
            # submission of a wrong saved PIN can lock the card.
            if not had_active_session or selection_committed or pin_failed:
                return
            try:
                self._open_pkcs11_session_from_settings(pin, **previous_session)
                self._log(f"✅ {tr('token_connected_ok')}")
            except Exception as restore_exc:
                log.warning("Could not restore previous PKCS#11 session: %s", restore_exc)
            self._update_token_status()

        try:
            try:
                certs = PKCS11Manager.list_certificates(lib_path, pin=pin, slot_no=slot_no)
            except Exception as exc:
                # log.exception would dump a traceback whose frame locals can
                # include the PIN; log a scrubbed one-line message instead.
                log.error(
                    "list_certificates failed (lib=%s slot=%d): %s",
                    lib_path, slot_no, scrub_pin(str(exc), pin),
                )
                info = classify_pkcs11_error(exc, lib_path=lib_path, slot_no=slot_no, pin=pin)
                if self._purge_saved_pin_on_bad_pin(exc):
                    pin_failed = True
                _styled_warning(
                    self,
                    tr("pkcs11_cert_select_title"),
                    tr("pkcs11_cert_scan_error", error=f"{info.title}: {info.message}"),
                )
                return
            if not certs:
                _styled_info(self, tr("pkcs11_cert_select_title"), tr("pkcs11_cert_none_found"))
                return

            select_dlg = PKCS11CertificateSelectDialog(certs, self)
            if select_dlg.exec() != QDialog.DialogCode.Accepted:
                return
            cert = select_dlg.selected_certificate()
            if cert is None:
                return

            self.settings.pkcs11_lib = lib_path
            self.settings.pkcs11_slot = cert.slot_index
            self.settings.pkcs11_token_label = cert.token_label
            self.settings.pkcs11_cert_label = cert.label
            self.settings.pkcs11_key_label = ""
            self.settings.pkcs11_cert_id_hex = cert.cert_id_hex
            self.settings.pkcs11_key_id_hex = cert.cert_id_hex
            self.settings.save()
            self._sync_pkcs11_selection_fields()
            self._remember_pin_choice(pin, dlg.should_save())
            self._log(tr("pkcs11_cert_selected_log", name=cert.display_name, issuer=cert.issuer_display))
            selection_committed = True
            try:
                self._open_pkcs11_session_from_settings(pin)
                self._log(f"✅ {tr('token_connected_ok')}")
            except Exception as exc:
                err_text = scrub_pin(str(exc).strip() or type(exc).__name__, pin)
                if self._purge_saved_pin_on_bad_pin(exc):
                    pin_failed = True
                self._log(f"{tr('pkcs11_reconnect_required')} ({err_text})")
            self._update_token_status()
        finally:
            restore_previous_session()

    def _sync_pkcs11_selection_fields(self):
        if hasattr(self, "_st_slot_spin"):
            self._st_slot_spin.setValue(int(getattr(self.settings, "pkcs11_slot", 0)))
        if hasattr(self, "_st_pkcs11_lib_edit"):
            self._st_pkcs11_lib_edit.setText(getattr(self.settings, "pkcs11_lib", ""))
        field_map = {
            "_st_pkcs11_cert_label_edit": "pkcs11_cert_label",
            "_st_pkcs11_key_label_edit": "pkcs11_key_label",
            "_st_pkcs11_cert_id_edit": "pkcs11_cert_id_hex",
            "_st_pkcs11_key_id_edit": "pkcs11_key_id_hex",
            "_st_pkcs11_token_label_edit": "pkcs11_token_label",
        }
        for attr, setting_name in field_map.items():
            widget = getattr(self, attr, None)
            if widget is not None:
                widget.setText(getattr(self.settings, setting_name, ""))

    def _disconnect_token(self):
        # Never tear down the token session while a signing worker is using it
        # on another thread — closing C_Sign mid-operation can crash the native
        # PKCS#11 driver.
        if self.worker is not None and self.worker.isRunning():
            _styled_info(self, tr("signing_in_progress_title"), tr("signing_in_progress_msg"))
            return
        self.pkcs11.close_session()
        self._log(tr("log_token_disconnected"))
        self._update_token_status()

    # ── Signing ──────────────────────────────────────────────────────────

    def _set_sign_button_style(self, variant: str = "digital"):
        """Sign button now lives in sidebar — re-style it via the sidebar's method."""
        self._sidebar._style_action_button(self.btn_sign)

    def _update_sign_button(self):
        # Guard: during init, widgets may not be ready yet
        if not hasattr(self, 'file_list') or not hasattr(self, 'btn_sign'):
            return
        # Guard: during signing, don't touch button state
        if getattr(self, '_signing_in_progress', False):
            self._update_sidebar_info_card()
            return
        try:
            has_files = self.file_list.count() > 0
        except RuntimeError:
            return  # C++ object deleted, skip
        is_manual = self._is_manual_control()
        _tid = self.template_combo.currentData() if hasattr(self, 'template_combo') else None
        has_template = bool(_tid) and hasattr(self, '_templates') and _tid in self._templates

        if is_manual:
            has_stamp = self._get_current_stamp() is not None
        else:
            # Template signing: a template must be selected, and it must resolve
            # to a valid stamp.
            has_stamp = False
            if has_template:
                _tmpl = self._templates[_tid]
                _sname = _tmpl.stamp_name or self.stamp_combo.currentText()
                has_stamp = bool(_sname) and _sname in self.stamps

        mode = self._get_current_signing_mode()
        has_token = self.pkcs11.is_connected
        has_p12 = bool(self.p12_edit.text()) and os.path.isfile(self.p12_edit.text())

        can_sign = has_files and has_stamp if is_manual else has_files and has_template and has_stamp
        self.btn_sign.setEnabled(can_sign)
        if hasattr(self, 'btn_dry_run'):
            self.btn_dry_run.setEnabled(can_sign)

        if not can_sign:
            self.btn_sign.setText(tr('btn_sign'))
            self._update_sidebar_info_card()
            return

        will_crypto = False
        crypto_variant = ""

        if mode == "visual_only":
            pass
        elif mode == "cloud":
            # Cloud adapters can authenticate and list certificates, but the
            # PDF signing engine does not yet bridge CSC signatures into
            # pyHanko. Treat it as unavailable until that path is implemented.
            pass
        elif mode == "pkcs11":
            if has_token:
                will_crypto = True
                crypto_variant = "token"
        elif mode == "p12":
            if has_p12:
                will_crypto = True
                crypto_variant = "p12"
        elif mode == "auto":
            auto_source = self._auto_select_signing_source(has_token=has_token, has_p12=has_p12)
            if auto_source == "pkcs11":
                will_crypto = True
                crypto_variant = "token"
            elif auto_source == "p12":
                will_crypto = True
                crypto_variant = "p12"

        # In Auto mode, clarify which source is active vs standby
        if mode == "auto" and will_crypto:
            if has_token and has_p12 and self._auto_select_signing_source(has_token, has_p12) == "pkcs11":
                # Token wins — dim the p12 indicator
                self.p12_label.set_variant("neutral")
            elif has_p12:
                # P12 active — token already shows disconnected
                pass

        if will_crypto:
            self.btn_sign.setText(tr('btn_sign_digital'))
            if crypto_variant == "token":
                self._set_sign_button_style("token")
            else:
                self._set_sign_button_style("p12")
            self.sign_mode_status.set_text(
                tr('status_crypto_token') if crypto_variant == "token" else tr('status_crypto_p12')
            )
            self.sign_mode_status.set_variant("success")
        else:
            self.btn_sign.setText(tr('btn_sign_visual'))
            self._set_sign_button_style("visual")
            if mode == "visual_only":
                self.sign_mode_status.set_text(tr('status_visual_only'))
                self.sign_mode_status.set_variant("neutral")
            elif mode == "cloud":
                if self._cloud_adapter is not None and self._cloud_cert is not None:
                    self.sign_mode_status.set_text(tr('status_cloud_not_implemented'))
                else:
                    self.sign_mode_status.set_text(tr('status_cloud_not_configured'))
                self.sign_mode_status.set_variant("warning")
            elif mode == "pkcs11":
                self.sign_mode_status.set_text(tr('status_token_missing'))
                self.sign_mode_status.set_variant("warning")
            elif mode == "p12":
                self.sign_mode_status.set_text(tr('status_p12_missing'))
                self.sign_mode_status.set_variant("warning")
            else:  # auto, nothing available
                self.sign_mode_status.set_text(tr('status_no_cert'))
                self.sign_mode_status.set_variant("warning")
        self._update_certificate_status_display()
        self._update_sidebar_info_card()

    def _build_extra_variables(self) -> dict:
        """Build extra variable dict from profile for tag resolution."""
        return build_profile_variables(load_profile())

    def _signing_mode_labels(self, p12_path: str = "") -> dict:
        return {
            "auto": tr("mode_label_auto"),
            "pkcs11": tr("mode_label_pkcs11"),
            "p12": tr("mode_label_p12", name=Path(p12_path).name) if p12_path else "Digital",
            "cloud": tr("mode_label_cloud"),
            "visual_only": tr("mode_label_visual_only"),
        }

    def _pades_profile(self) -> str:
        profile = getattr(getattr(self, "settings", None), "pades_profile", "standard") or "standard"
        valid = {"standard", "timestamp_required", "ltv_required", "qualified_strict"}
        return profile if profile in valid else "standard"

    def _pades_profile_label(self) -> str:
        return {
            "standard": tr("pades_profile_standard"),
            "timestamp_required": tr("pades_profile_timestamp_required"),
            "ltv_required": tr("pades_profile_ltv_required"),
            "qualified_strict": tr("pades_profile_qualified_strict"),
        }[self._pades_profile()]

    def _pades_profile_requires_tsa(self) -> bool:
        return self._pades_profile() in {"timestamp_required", "ltv_required", "qualified_strict"}

    def _pades_profile_requires_ltv(self) -> bool:
        return self._pades_profile() in {"ltv_required", "qualified_strict"}

    def _pades_profile_enforces_certificate_guard(self) -> bool:
        return self._pades_profile() == "qualified_strict"

    def _qualified_guard_enabled(self) -> bool:
        return bool(
            self._pades_profile_enforces_certificate_guard()
            or getattr(getattr(self, "settings", None), "qualified_signing_enabled", False)
        )

    def _qualified_require_tsa(self) -> bool:
        return bool(self._pades_profile_enforces_certificate_guard()) or (
            self._qualified_guard_enabled() and bool(
                getattr(getattr(self, "settings", None), "qualified_require_tsa", True)
            )
        )

    def _qualified_require_ltv(self) -> bool:
        return bool(self._pades_profile_requires_ltv()) or (
            self._qualified_guard_enabled() and bool(
                getattr(getattr(self, "settings", None), "qualified_require_ltv", False)
            )
        )

    def _effective_ltv_enabled(self) -> bool:
        settings = getattr(self, "settings", None)
        return bool(
            getattr(settings, "enable_ltv", False)
            or self._pades_profile_requires_ltv()
            or self._qualified_require_ltv()
        )

    def _require_tsa_for_signing(self) -> bool:
        return bool(self._pades_profile_requires_tsa() or self._qualified_require_tsa())

    def _mode_uses_certificate(self, effective_mode: str) -> bool:
        return effective_mode in ("pkcs11", "p12")

    def _effective_ltv_enabled_for_mode(self, effective_mode: str) -> bool:
        return self._effective_ltv_enabled() if self._mode_uses_certificate(effective_mode) else False

    def _require_tsa_for_mode(self, effective_mode: str) -> bool:
        return self._require_tsa_for_signing() if self._mode_uses_certificate(effective_mode) else False

    def _auto_signing_preference(self) -> str:
        preference = (
            getattr(getattr(self, "settings", None), "auto_signing_preference", "token_first")
            or "token_first"
        )
        return preference if preference in {"token_first", "p12_first"} else "token_first"

    def _auto_select_signing_source(self, has_token: bool, has_p12: bool) -> str:
        """Return pkcs11/p12/empty for Auto mode based on availability and preference."""
        if not has_token and not has_p12:
            return ""
        preference = self._auto_signing_preference()
        if preference == "p12_first":
            if has_p12:
                return "p12"
            return "pkcs11" if has_token else ""
        if has_token:
            return "pkcs11"
        return "p12" if has_p12 else ""

    def _resolve_effective_signing_mode(self, mode: str, p12_path: str) -> str:
        has_p12 = bool(p12_path) and os.path.isfile(p12_path)

        if mode == "cloud":
            self._log(f"ℹ️ {tr('status_cloud_not_implemented')}")
            return "visual_only"

        if mode == "pkcs11":
            if not self.pkcs11.is_connected:
                self._log(f"ℹ️ {tr('status_token_missing')}")
                return "visual_only"
            return mode

        if mode == "p12":
            if not has_p12:
                self._log(f"ℹ️ {tr('status_p12_missing')}")
                return "visual_only"
            return mode

        if mode == "auto":
            auto_source = self._auto_select_signing_source(
                has_token=bool(getattr(self.pkcs11, "is_connected", False)),
                has_p12=has_p12,
            )
            if not auto_source:
                self._log(f"ℹ️ {tr('status_no_cert')}")
                return "visual_only"
            return auto_source

        return mode

    def _confirm_visual_fallback(self, requested_mode: str, effective_mode: str,
                                 mode_labels: dict) -> bool:
        if requested_mode == "visual_only" or effective_mode != "visual_only":
            return True
        original = mode_labels.get(requested_mode, requested_mode)
        return _styled_question(
            self,
            tr("signing_title"),
            tr("visual_fallback_confirm", original=original),
        )

    def _confirm_qualified_signing_preflight(
        self,
        requested_mode: str,
        effective_mode: str,
        p12_path: str,
    ) -> bool:
        """Block modes that cannot satisfy the selected signing policy."""
        if requested_mode == "visual_only" and effective_mode == "visual_only":
            return True

        guard_enabled = self._qualified_guard_enabled()
        evidence_required = (
            self._pades_profile_requires_tsa()
            or self._pades_profile_requires_ltv()
            or guard_enabled
        )
        if not evidence_required:
            return True

        reasons = []
        if requested_mode == "visual_only" or effective_mode == "visual_only":
            reasons.append(
                tr("qualified_block_visual_fallback")
                if guard_enabled else tr("pades_block_visual_fallback")
            )
        if requested_mode == "cloud" or effective_mode == "cloud":
            reasons.append(
                tr("qualified_block_cloud_unimplemented")
                if guard_enabled else tr("pades_block_visual_fallback")
            )
        if (
            guard_enabled
            and
            self._will_use_p12_for_signing(effective_mode, p12_path)
            and self._is_generated_self_signed_p12_path(p12_path)
        ):
            reasons.append(tr("qualified_block_self_signed_p12", path=p12_path))
        if self._require_tsa_for_signing() and not (
            getattr(self.settings, "tsa_url", "").strip()
            or getattr(self.settings, "tsa_urls", [])
        ):
            reasons.append(tr("qualified_block_no_tsa"))

        if not reasons:
            return True

        reason_text = "\n".join(f"- {reason}" for reason in reasons)
        message_key = "qualified_preflight_blocked" if guard_enabled else "signing_policy_preflight_blocked"
        log_key = "qualified_preflight_log" if guard_enabled else "signing_policy_preflight_log"
        message = tr(message_key, reasons=reason_text)
        _styled_warning(self, tr("signing_title"), message)
        self._log(tr(log_key, reasons="; ".join(reasons)))
        return False

    def _confirm_qualified_certificate_status(
        self,
        effective_mode: str,
        p12_path: str,
        p12_passphrase: str = "",
    ) -> bool:
        if not self._qualified_guard_enabled():
            return True
        # Visual-only signing carries no certificate, so the qualified guard has
        # nothing to inspect. Blocking here would cancel the whole run and the
        # user would end up with no stamp at all, while the guard only governs
        # cryptographic signatures. A visual *fallback* from a certificate mode
        # is already stopped earlier by _confirm_qualified_signing_preflight.
        if effective_mode == "visual_only":
            return True
        status = self._active_certificate_status(effective_mode, p12_path, p12_passphrase)
        self._apply_trusted_list_status(status)
        reasons = status.qualified_blockers(
            strict_qes=self._pades_profile_enforces_certificate_guard()
        )
        if not reasons:
            return True
        reason_text = "\n".join(f"- {reason}" for reason in reasons)
        _styled_warning(self, tr("signing_title"), tr("qualified_preflight_blocked", reasons=reason_text))
        self._log(tr("qualified_preflight_log", reasons="; ".join(reasons)))
        return False

    def _apply_trusted_list_status(self, status: CertificateStatus) -> CertificateStatus:
        if status.source != "pkcs11" or not status.available:
            return status
        signer = getattr(getattr(self, "pkcs11", None), "signer", None)
        cert = getattr(signer, "signing_cert", None)
        if cert is None:
            return status
        result = validate_certificate_against_eutl(cert)
        status.apply_trusted_list_result(result)
        if result.status == "qualified":
            self._log(
                "  EU Trusted List: qualified issuer verified "
                f"({result.country}, {result.provider_name} / {result.service_name})"
            )
        elif result.message:
            self._log(f"  EU Trusted List: {result.status} - {result.message}")
        if getattr(result, "source_security", ""):
            self._log(f"  EU Trusted List source security: {result.source_security}")
        for warning in getattr(result, "warnings", []) or []:
            self._log(f"  EU Trusted List warning: {warning}")
        return status

    def _will_use_p12_for_signing(self, effective_mode: str, p12_path: str) -> bool:
        if not p12_path or not os.path.isfile(p12_path):
            return False
        if effective_mode == "p12":
            return True
        if effective_mode == "auto":
            return self._auto_select_signing_source(
                has_token=bool(getattr(self.pkcs11, "is_connected", False)),
                has_p12=True,
            ) == "p12"
        return False

    def _is_generated_self_signed_p12_path(self, p12_path: str) -> bool:
        """Return True for P12 files created by SignPDF's test cert generator."""
        if not p12_path:
            return False
        try:
            p = Path(p12_path).resolve()
            cert_dir = get_cert_dir().resolve()
            return p.suffix.lower() in (".p12", ".pfx") and (
                p == cert_dir or cert_dir in p.parents
            )
        except Exception:
            return False

    def _confirm_self_signed_p12_use(self, effective_mode: str, p12_path: str) -> bool:
        if not self._will_use_p12_for_signing(effective_mode, p12_path):
            return True
        if not self._is_generated_self_signed_p12_path(p12_path):
            return True
        return _styled_question(
            self,
            tr("signing_title"),
            tr("self_signed_p12_confirm", path=p12_path),
        )

    def _confirm_signing_already_signed_by_user(self, pdf_paths: list[str]) -> bool:
        """Warn before adding another signature to PDFs already signed by this user."""
        user_ids = self._get_user_identifiers()
        if not user_ids:
            return True
        already_signed = []
        try:
            from ..core.sig_verifier import is_signed_by_user
            for pdf_path in pdf_paths:
                if Path(pdf_path).suffix.lower() != ".pdf":
                    continue
                if is_signed_by_user(pdf_path, user_ids):
                    already_signed.append(os.path.basename(pdf_path))
        except Exception as e:
            log.debug(f"Already-signed preflight failed: {e}")
            return True
        if not already_signed:
            return True
        shown = "\n".join(f"- {name}" for name in already_signed[:8])
        if len(already_signed) > 8:
            shown += f"\n... +{len(already_signed) - 8}"
        return _styled_question(
            self,
            tr("signing_title"),
            tr("already_signed_by_user_confirm", files=shown),
        )

    def _build_template_stamp(self, template: SigningTemplate, filename: str = "",
                              pdf_path: str = "", auto_sign: bool = False,
                              forced_cond_rule=None) -> Optional[StampConfig]:
        """Build a temporary stamp config from a template without mutating UI state."""
        target_name = template.stamp_name if template.stamp_name else self.stamp_combo.currentText()

        cond_rule = None
        if forced_cond_rule is not None:
            cond_rule = forced_cond_rule
        elif filename and getattr(template, 'conditional_rules', None):
            from ..core.signing_rules import find_matching_conditional_rule
            cond_rule = find_matching_conditional_rule(
                filename, template.conditional_rules, pdf_path=pdf_path)
            if cond_rule and cond_rule.action == "skip":
                self._log(f"  ⏭ Skip '{filename}' (conditional rule '{cond_rule.pattern}')")
                return None

        if cond_rule and cond_rule.stamp_name:
            target_name = cond_rule.stamp_name

        if not target_name:
            return None

        fresh_stamps = {}
        if hasattr(self, '_stamp_repo'):
            try:
                fresh_stamps = self._stamp_repo.fresh()
            except Exception as e:
                log.debug(f"Template stamp reload failed: {e}")

        if target_name in fresh_stamps:
            cfg = fresh_stamps[target_name].clone()
        elif target_name in self.stamps:
            cfg = self.stamps[target_name].clone()
        else:
            return None

        # Template output must be deterministic: saved interactive positions
        # on a stamp should not leak into template-driven signing.
        cfg.placement.override_x = None
        cfg.placement.override_y = None
        cfg.placement.page_positions = {}

        use_auto = template.use_auto_detect
        ad_side = template.auto_detect_side
        ad_ox = template.auto_detect_offset_x
        ad_oy = template.auto_detect_offset_y
        fx_anchor = template.fixed_anchor
        fx_mx = template.fixed_margin_x
        fx_my = template.fixed_margin_y
        scale = template.scale if hasattr(template, 'scale') and template.scale > 0 else None
        rotation = getattr(template, 'rotation', None)
        page_sel = template.page_selection if hasattr(template, 'page_selection') else None
        selected_pages = template.selected_pages if hasattr(template, 'selected_pages') else []
        text_match_mode = getattr(template, "text_match_mode", "any_full") or "any_full"
        text_occurrence_mode = getattr(template, "text_occurrence_mode", "best") or "best"

        variants = []
        if hasattr(template, 'name_variants') and template.name_variants:
            variants = list(template.name_variants)
        elif self.settings.name_variants:
            variants = list(self.settings.name_variants)

        if cond_rule:
            if cond_rule.use_auto_detect is not None:
                use_auto = cond_rule.use_auto_detect
            if cond_rule.auto_detect_side is not None:
                ad_side = cond_rule.auto_detect_side
            if cond_rule.auto_detect_offset_x is not None:
                ad_ox = cond_rule.auto_detect_offset_x
            if cond_rule.auto_detect_offset_y is not None:
                ad_oy = cond_rule.auto_detect_offset_y
            if cond_rule.fixed_anchor is not None:
                fx_anchor = cond_rule.fixed_anchor
            if cond_rule.fixed_margin_x is not None:
                fx_mx = cond_rule.fixed_margin_x
            if cond_rule.fixed_margin_y is not None:
                fx_my = cond_rule.fixed_margin_y
            if cond_rule.scale is not None:
                scale = cond_rule.scale
            if cond_rule.page_selection is not None:
                page_sel = cond_rule.page_selection
            if cond_rule.string_variants:
                variants = list(cond_rule.string_variants)

        if use_auto:
            cfg.placement.mode = "auto_detect"
            cfg.placement.auto_detect.side = ad_side
            cfg.placement.auto_detect.offset_x = ad_ox
            cfg.placement.auto_detect.offset_y = ad_oy
            if variants:
                cfg.placement.auto_detect.name_variants = variants
        else:
            cfg.placement.mode = "fixed"
            cfg.placement.fixed.anchor = fx_anchor
            cfg.placement.fixed.margin_x = fx_mx
            cfg.placement.fixed.margin_y = fx_my

        if scale and scale > 0:
            cfg.scale = scale
        if rotation is not None:
            try:
                cfg.rotation = int(rotation) % 360
            except (TypeError, ValueError):
                cfg.rotation = 0
        cfg.placement.text_match_mode = text_match_mode
        cfg.placement.text_occurrence_mode = text_occurrence_mode

        if page_sel:
            if page_sel == "manual":
                chosen = [] if auto_sign else self._chosen_preview_pages()
                if chosen:
                    cfg.placement.page = "custom_selection"
                    cfg.placement.selected_pages = chosen
                else:
                    cfg.placement.page = "all"
            else:
                cfg.placement.page = page_sel
                if page_sel == "custom_selection" and selected_pages:
                    cfg.placement.selected_pages = list(selected_pages)
                elif page_sel == "custom":
                    page_number = getattr(template, 'page_number', 0)
                    if page_number and page_number > 0:
                        cfg.placement.page_number = page_number
                if page_sel == "text_pages" and variants:
                    cfg.placement.auto_detect.name_variants = variants

        return cfg

    def _chosen_preview_pages(self) -> List[int]:
        """Pages ticked in the preview, or the shown page when none is ticked.

        During a run the preview shows other files, so the choice made when
        Sign was pressed is kept.
        """
        if getattr(self, "_signing_in_progress", False):
            return list(getattr(self, "_pages_at_sign", []))
        pages: List[int] = []
        if hasattr(self, 'pdf_preview') and self.pdf_preview._pdf_doc:
            pages = (self.pdf_preview.get_selected_pages()
                     or [self.pdf_preview._page_num + 1])
        self._pages_at_sign = pages
        return list(pages)

    def _get_active_signing_stamp(self) -> Optional[StampConfig]:
        stamp = getattr(self, '_active_signing_stamp', None)
        return stamp.clone() if stamp else None

    def _conditional_skip_reason(self, cond_rule) -> str:
        label = ""
        if cond_rule is not None:
            label = (getattr(cond_rule, "pattern", "") or getattr(cond_rule, "id", "") or "").strip()
        return tr("skip_reason_conditional_rule", rule=label or tr("rule_none"))

    def _conditional_skip_result(self, pdf_path: str, cond_rule) -> SigningResult:
        result = SigningResult(os.path.basename(pdf_path))
        result.name_skipped = True
        result.skip_reason = self._conditional_skip_reason(cond_rule)
        return result

    def _dry_run_batch(self):
        """Validate the current batch without writing signed PDFs."""
        pdf_paths = self.file_list.get_all_paths()
        if not pdf_paths:
            return
        if not self._confirm_no_dynamic_xfa_pdfs(pdf_paths):
            return

        is_manual = self._is_manual_control()
        _tid = self.template_combo.currentData() if hasattr(self, 'template_combo') else None
        template = self._templates.get(_tid) if _tid else None

        if not is_manual and not template:
            _styled_warning(
                self,
                tr("signing_title"),
                tr("no_template_warning") if tr("no_template_warning") != "no_template_warning"
                else "Please select a signing template before validation.",
            )
            return
        if is_manual and not self.pdf_preview.get_placed_stamps():
            _styled_warning(self, tr("signing_title"), tr("manual_no_placements_warning"))
            return

        def _doc_config_for_stamp(stamp_cfg: StampConfig) -> DocumentConfig:
            return DocumentConfig(
                stamps=[DocumentStampEntry(
                    order=0,
                    enabled=True,
                    stamp_config=stamp_cfg.clone(),
                )],
                signing=SigningConfig(
                    reason=self.settings.reason,
                    location=self.settings.location,
                    mode="visual_only",
                    pades_profile=self._pades_profile(),
                    extra_variables=self._build_extra_variables(),
                ),
            )

        engine = SigningEngine(
            pkcs11=self.pkcs11,
            tsa_url=self.settings.tsa_url,
            tsa_urls=self.settings.tsa_urls,
            assets_dir=get_assets_dir(),
        )
        batch = BatchSigner(engine)
        all_results: List[SigningResult] = []

        self._log(f"\n{'='*60}")
        self._log(tr("dry_run_start", count=len(pdf_paths)))

        if is_manual:
            placed = self.pdf_preview.get_placed_stamps()
            stamp_entries = []
            for i, ps in enumerate(placed):
                stamp_entries.append(DocumentStampEntry(
                    order=i,
                    enabled=True,
                    stamp_config=ps["config"].clone(),
                ))
            doc_config = DocumentConfig(
                stamps=stamp_entries,
                signing=SigningConfig(
                    reason=self.settings.reason,
                    location=self.settings.location,
                    mode="visual_only",
                    multi_sign=len(stamp_entries) > 1,
                    pades_profile=self._pades_profile(),
                    extra_variables=self._build_extra_variables(),
                ),
            )
            report = batch.dry_run_batch(pdf_paths, doc_config)
            all_results.extend(report.results)
        else:
            from ..core.signing_rules import find_matching_conditional_rule
            for pdf_path in pdf_paths:
                filename = os.path.basename(pdf_path)
                cond_rule = None
                if getattr(template, "conditional_rules", None):
                    cond_rule = find_matching_conditional_rule(
                        filename, template.conditional_rules, pdf_path=pdf_path)
                    if cond_rule and cond_rule.action == "skip":
                        all_results.append(self._conditional_skip_result(pdf_path, cond_rule))
                        continue
                stamp = self._build_template_stamp(
                    template,
                    filename=filename,
                    pdf_path=pdf_path,
                    auto_sign=True,
                    forced_cond_rule=cond_rule,
                )
                if not stamp:
                    result = SigningResult(filename)
                    result.error = tr("signer_no_active_stamp")
                    all_results.append(result)
                    continue
                report = batch.dry_run_batch([pdf_path], _doc_config_for_stamp(stamp))
                all_results.extend(report.results)

        success = sum(1 for r in all_results if r.success)
        skipped = sum(1 for r in all_results if r.name_skipped)
        failed = sum(1 for r in all_results if not r.success and not r.name_skipped)

        for result in all_results:
            if result.success:
                detail = result.verify_details or tr(
                    "dry_run_plan_details",
                    count=result.stamps_applied,
                    pages="-",
                )
                self._log(f"  OK {result.filename}: {detail}")
            elif result.name_skipped:
                reason = result.skip_reason or tr("skip_reason_name_not_found")
                self._log(f"  SKIP {result.filename}: {reason}")
            else:
                self._log(f"  FAIL {result.filename}: {result.error or 'unknown'}")

        self._log(tr("dry_run_summary", ok=success, skipped=skipped, failed=failed))
        self._log(f"{'='*60}")
        self.statusBar().showMessage(
            tr("dry_run_statusbar", ok=success, skipped=skipped, failed=failed)
        )

    def _start_signing(self):
        # Guard against multiple clicks / re-entrancy
        if not self.btn_sign.isEnabled():
            return
        # Don't overwrite a still-running worker (e.g. a watch-folder auto-sign
        # batch in progress): replacing self.worker would orphan the running
        # QThread and risk a "QThread: Destroyed while thread is still running"
        # crash. Ask the user to wait instead.
        if self.worker is not None and self.worker.isRunning():
            _styled_info(
                self,
                tr("signing_in_progress_title"),
                tr("signing_in_progress_msg"),
            )
            return
        self.btn_sign.setEnabled(False)

        pdf_paths = self.file_list.get_all_paths()
        if not pdf_paths:
            self.btn_sign.setEnabled(True)
            return
        if not self._confirm_signing_already_signed_by_user(pdf_paths):
            self._update_sign_button()
            return

        # Preserve the visible output directory for conditional template flows.
        # Non-conditional signing now uses the field as shown, without
        # re-applying the template at click time.
        _user_output_dir = self._sanitize_output_dir_for_signing(
            self.output_edit.text().strip(),
            update_ui=True,
        )

        is_manual = self._is_manual_control()

        # ── Retrieve active template only for Template approach ──
        _tid = self.template_combo.currentData() if hasattr(self, 'template_combo') else None
        _active_tmpl = self._templates.get(_tid) if _tid else None

        if not is_manual and not _active_tmpl:
            _styled_warning(self, tr("signing_title"),
                            tr("no_template_warning") if tr("no_template_warning") != "no_template_warning"
                            else "Please select a signing template before signing.")
            self._update_sign_button()
            return

        # Check if template has conditional rules that vary placement per file
        _has_cond = (
            not is_manual
            and _active_tmpl is not None
            and getattr(_active_tmpl, 'conditional_rules', None)
            and len(_active_tmpl.conditional_rules) > 0
        )

        if _has_cond and len(pdf_paths) >= 1:
            # Delegate to conditional signing flow (groups files by rule
            # for per-file placement differences).  In manual mode we
            # never skip files — all go through.
            self._start_signing_conditional(
                pdf_paths, _active_tmpl,
                user_output_dir=_user_output_dir,
            )
            return

        if is_manual:
            stamp = self._get_current_stamp()
        else:
            stamp = self._build_template_stamp(_active_tmpl)
        if not stamp:
            _styled_warning(self, tr("signing_title"), tr("no_stamp_warning"))
            self._update_sign_button()
            return

        # ── Sync Manual UI state → stamp config ──
        # Only sync from hidden state widgets when the user has NOT
        # interactively positioned the stamp in preview.
        # When override positions exist (from preview drag), the preview
        # state wins — page, position, and placement mode are all taken
        # from the preview, not from the manual placement combos.
        if is_manual:
            _has_preview_pos = (
                stamp.placement.override_x is not None
                or stamp.placement.override_y is not None
                or bool(stamp.placement.page_positions)
            )
            if not _has_preview_pos:
                # No interactive drag — sync placement settings from combos
                _ui_mode = None
                if hasattr(self, '_placement_mode_combo'):
                    _ui_mode = self._placement_mode_combo.currentData()
                    if _ui_mode:
                        stamp.placement.mode = _ui_mode
                if _ui_mode == "fixed" and hasattr(self, '_anchor_combo'):
                    _anchor = self._anchor_combo.currentData()
                    if _anchor:
                        stamp.placement.fixed.anchor = _anchor
                if _ui_mode == "auto_detect":
                    if hasattr(self, '_name_edit'):
                        _name_text = self._name_edit.text().strip()
                        if _name_text:
                            stamp.placement.auto_detect.name_variants = [
                                v.strip() for v in _name_text.split(",") if v.strip()
                            ]
                    if hasattr(self, '_side_combo'):
                        _side = self._side_combo.currentData()
                        if _side:
                            stamp.placement.auto_detect.side = _side
            # Always use the current preview page in manual mode —
            # the user sees the stamp on this page and expects Sign
            # to place it there, regardless of the page combo.
            if hasattr(self, 'pdf_preview') and self.pdf_preview._pdf_doc:
                _preview_pg = self.pdf_preview._page_num + 1  # 1-based
                stamp.placement.page = "custom_selection"
                stamp.placement.selected_pages = [_preview_pg]

        mode = self._get_current_signing_mode()
        p12_path = self.p12_edit.text().strip()
        p12_passphrase = ""

        # ── Resolve signing method (graceful fallback) ──
        effective_mode = self._resolve_effective_signing_mode(mode, p12_path)
        mode_labels = self._signing_mode_labels(p12_path)
        if not self._confirm_qualified_signing_preflight(mode, effective_mode, p12_path):
            self._update_sign_button()
            return
        if not self._confirm_visual_fallback(mode, effective_mode, mode_labels):
            self._update_sign_button()
            return
        if not self._confirm_dynamic_xfa_pdfs_for_mode(pdf_paths, effective_mode):
            self._update_sign_button()
            return

        # Ask for P12 password if needed (cached per session or saved in keyring)
        if effective_mode in ("p12", "auto") and p12_path and os.path.isfile(p12_path):
            needs_p12 = (effective_mode == "p12") or (effective_mode == "auto" and not self.pkcs11.is_connected)
            if needs_p12:
                p12_passphrase = self._obtain_p12_passphrase(p12_path)
                if p12_passphrase is None:
                    self._update_sign_button()
                    return

        if not self._confirm_qualified_certificate_status(effective_mode, p12_path, p12_passphrase):
            self._update_sign_button()
            return

        if not self._confirm_self_signed_p12_use(effective_mode, p12_path):
            self._update_sign_button()
            return

        # Determine output directory — default to same folder as source files.
        # Empty string is a valid sentinel: the worker resolves output dir
        # per file from each source path, so batches spanning multiple
        # subfolders write back into their own subfolders instead of
        # collapsing into the first file's parent.
        output_dir = self._sanitize_output_dir_for_signing(
            self.output_edit.text().strip(),
            update_ui=True,
        )
        original_map = self.file_list.get_original_paths_map()

        # Build document config. Manual signing requires explicit preview
        # placements; Template signing can still use the template-derived
        # single stamp when no interactive placements exist.
        self._remember_current_manual_placements()
        stamp_entries = []
        manual_doc_configs = {}

        def _make_signing_config(multi_sign: bool) -> SigningConfig:
            return SigningConfig(
                reason=self.settings.reason,
                location=self.settings.location,
                mode=effective_mode,
                p12_path=p12_path,
                multi_sign=multi_sign,
                enable_ltv=self._effective_ltv_enabled_for_mode(effective_mode),
                require_tsa=self._require_tsa_for_mode(effective_mode),
                pades_profile=self._pades_profile(),
                existing_field_name=self._xfa_field_choice,
                extra_variables=self._build_extra_variables(),
            )

        if is_manual:
            missing = []
            for pdf_path in pdf_paths:
                if (
                    effective_mode in ("pkcs11", "p12")
                    and self._dynamic_xfa_reports([pdf_path])
                ):
                    xfa_stamp = stamp.clone()
                    xfa_stamp.sign_digitally = True
                    manual_doc_configs[pdf_path] = DocumentConfig(
                        stamps=[DocumentStampEntry(
                            order=0,
                            enabled=True,
                            stamp_config=xfa_stamp,
                        )],
                        signing=_make_signing_config(multi_sign=False),
                    )
                    continue
                placed = self._manual_placements_by_pdf.get(self._manual_pdf_key(pdf_path), [])
                if not placed:
                    missing.append(os.path.basename(pdf_path))
                    continue
                entries = []
                for i, ps in enumerate(placed):
                    cloned = ps["config"].clone()
                    page_1based = int(ps.get("page") or 1)
                    x_pt = float(ps.get("x") or 0.0)
                    y_pt = float(ps.get("y") or 0.0)
                    cloned.placement.clear_all_positions()
                    cloned.placement.set_position_for_page(page_1based, x_pt, y_pt)
                    cloned.placement.page = "custom_selection"
                    cloned.placement.selected_pages = [page_1based]
                    entries.append(DocumentStampEntry(
                        order=i,
                        enabled=True,
                        stamp_config=cloned,
                    ))
                manual_doc_configs[pdf_path] = DocumentConfig(
                    stamps=entries,
                    signing=_make_signing_config(multi_sign=len(entries) > 1),
                )
            if missing:
                files = ", ".join(missing[:5])
                if len(missing) > 5:
                    files += "..."
                _styled_warning(
                    self,
                    tr("signing_title"),
                    tr("manual_missing_placements_warning", files=files),
                )
                self._update_sign_button()
                return
            doc_config = manual_doc_configs[pdf_paths[0]]
            stamp_entries = doc_config.stamps
        else:
            stamp_entries = [DocumentStampEntry(
                order=0,
                enabled=True,
                stamp_config=stamp.clone(),
            )]
            doc_config = DocumentConfig(
                stamps=stamp_entries,
                signing=_make_signing_config(multi_sign=len(stamp_entries) > 1),
            )
        self._active_signing_stamp = stamp_entries[0].stamp_config.clone() if stamp_entries else None

        # Create engine
        engine = SigningEngine(
            pkcs11=self.pkcs11,
            tsa_url=self.settings.tsa_url,
            tsa_urls=self.settings.tsa_urls,
            assets_dir=get_assets_dir(),
            p12_path=p12_path,
            p12_passphrase=p12_passphrase,
        )
        self._log_certificate_status(effective_mode, p12_path, p12_passphrase)

        # Save last stamp name
        self.settings.last_stamp = stamp.name
        self.settings.save()

        # A non-empty output directory ALWAYS wins: "overwrite original" only
        # applies when no directory is set. Otherwise a saved/typed directory
        # would be silently ignored and the source overwritten in place.
        _manual_overwrite_original = (
            is_manual
            and self._manual_overwrite_original_enabled()
            and not output_dir
        )

        # Ask the filesystem before signing anything. A folder that refuses
        # writes fails every file in the batch, and learning that only after
        # the last signature has been applied is the worst possible moment:
        # the user has already answered every placement prompt.
        if not self._ensure_write_access(
            pdf_paths, output_dir, original_map, _manual_overwrite_original
        ):
            self._update_sign_button()
            return

        # Setup UI for signing
        self._signing_in_progress = True
        self._update_sidebar_info_card()
        self.btn_sign.setEnabled(False)
        self._sb_sign_btn.setProperty("force_hidden", True)
        self._sb_sign_btn.hide()
        self._sb_verify_btn.setProperty("force_hidden", True)
        self._sb_verify_btn.hide()
        self.btn_cancel.setVisible(True)
        self.btn_skip_file.setVisible(True)
        self.progress_bar.setVisible(True)
        self.progress_bar.setMaximum(len(pdf_paths))
        self.progress_bar.setValue(0)
        self._signing_progress.setVisible(True)
        self._signing_progress.setValue(0)
        self._signing_progress.setMaximum(len(pdf_paths))
        self._signing_eta.setVisible(True)
        self._signing_eta.setText("")

        self._log(f"\n{'='*60}")
        self._log(tr("log_signing_start", count=len(pdf_paths)))
        self._log(tr("log_stamp_name", name=stamp.name))
        self._log(tr("log_signing_mode", mode=mode_labels.get(effective_mode, effective_mode)))
        if effective_mode != mode:
            self._log(tr("log_mode_fallback", original=mode_labels.get(mode, mode)))
        if _manual_overwrite_original:
            self._log(tr("log_output_overwrite_original"))
        else:
            self._log(tr("log_output_dir", dir=output_dir or tr("output_dir_per_file")))
        self._log(f"{'='*60}")

        # Launch worker thread — diagnostic log for stamp config
        for _se in stamp_entries:
            _sc = _se.stamp_config
            self._log(f"  [DEBUG] stamp='{_sc.name}', mode={_sc.placement.mode}, "
                      f"page={_sc.placement.page}, "
                      f"variants={_sc.placement.auto_detect.name_variants[:3] if _sc.placement.auto_detect.name_variants else '[]'}, "
                      f"side={_sc.placement.auto_detect.side}, "
                      f"override_x={_sc.placement.override_x}, override_y={_sc.placement.override_y}, "
                      f"page_positions={bool(_sc.placement.page_positions)}")
        self._nnf_remembered_action = None  # reset remembered decision
        self._nnf_remembered_x = None
        self._nnf_remembered_y = None
        self._confirm_remembered_action = None  # reset remembered confirm decision
        self._confirm_remembered_x = None
        self._confirm_remembered_y = None
        self.worker = SigningWorker(
            engine, pdf_paths, output_dir, doc_config,
            original_paths_map=original_map,
            manual_control=is_manual,
            doc_configs_by_path=manual_doc_configs if is_manual else None,
            overwrite_original=_manual_overwrite_original,
        )
        self.worker.progress.connect(self._on_worker_progress)
        self.worker.progress_detail.connect(self._on_progress_detail)
        self.worker.file_done.connect(self._on_worker_file_done)
        self.worker.finished_all.connect(self._on_worker_finished)
        self.worker.error.connect(self._on_worker_error)
        self.worker.name_not_found.connect(self._on_name_not_found)
        self.worker.name_found_confirm.connect(self._on_name_found_confirm)
        self.worker.page_stamped.connect(self._on_page_stamped)
        self.worker.manual_placement_request.connect(self._on_manual_placement_request)
        # Disconnect first to prevent double-dispatch if previous signing didn't clean up
        try:
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                self.pdf_preview.nnf_decision.disconnect(self._on_nnf_decision)
        except (RuntimeError, TypeError):
            pass
        self.pdf_preview.nnf_decision.connect(self._on_nnf_decision)
        self.worker.start()

    def _write_access_verdict(self, pdf_paths, output_dir, original_map,
                              overwrite_original):
        """Return the first destination that cannot be written, or None.

        Each folder is probed once even in a large batch: a permission is set
        on the folder, so every file under it gives the same answer, and the
        probe creates a real file each time.
        """
        seen_folders = set()
        for pdf_path in pdf_paths:
            try:
                _src, target, _overwrite_source, folder = (
                    resolve_signing_output_target(
                        pdf_path, output_dir, original_map, overwrite_original
                    )
                )
            except Exception:
                continue
            key = os.path.normcase(os.path.abspath(folder))
            if key not in seen_folders:
                seen_folders.add(key)
                verdict = check_write_access(target)
            else:
                # The folder has already answered; only this file can still
                # object, by being locked or read-only on its own.
                verdict = check_file_writable(target)
            if not verdict.ok:
                return verdict, os.path.basename(pdf_path)
        return None, ""

    def _ensure_write_access(self, pdf_paths, output_dir, original_map,
                             overwrite_original) -> bool:
        """Block signing until the destination accepts writes, or the user gives up.

        Returns True when signing may go ahead. The dialog stays up across the
        trip to the system permission editor, so a granted right can be tested
        with one press instead of a whole new signing run.
        """
        attempts = 0
        while True:
            verdict, filename = self._write_access_verdict(
                pdf_paths, output_dir, original_map, overwrite_original
            )
            if verdict is None:
                return True
            self._log(tr("perm_title") + ": " + verdict.detail)
            intro = tr("perm_still_denied") if attempts else ""
            attempts += 1
            if not prompt_for_access(
                self, verdict, files=[filename] if filename else (), intro=intro
            ):
                self._log(tr("signing_cancelled"))
                return False

    def _start_signing_conditional(self, pdf_paths: list, template,
                                    user_output_dir: str = "",
                                    auto_sign: bool = False):
        """Signing with per-file conditional rules.

        Groups files by matching conditional rule so each group can get
        different stamp / placement settings.  Skip rules always leave
        matching files unsigned and are included in the final report.
        """
        from ..core.signing_rules import find_matching_conditional_rule

        mode = self._get_current_signing_mode()
        p12_path = self.p12_edit.text().strip()
        p12_passphrase = ""

        # ── Resolve signing method (graceful fallback) ──
        effective_mode = self._resolve_effective_signing_mode(mode, p12_path)
        mode_labels = self._signing_mode_labels(p12_path)
        if not self._confirm_qualified_signing_preflight(mode, effective_mode, p12_path):
            self._update_sign_button()
            return
        if not self._confirm_visual_fallback(mode, effective_mode, mode_labels):
            self._update_sign_button()
            return
        if not self._confirm_dynamic_xfa_pdfs_for_mode(pdf_paths, effective_mode):
            self._update_sign_button()
            return

        # Ask for P12 password if needed (cached per session or saved in keyring)
        if effective_mode in ("p12", "auto") and p12_path and os.path.isfile(p12_path):
            needs_p12 = (effective_mode == "p12") or (effective_mode == "auto" and not self.pkcs11.is_connected)
            if needs_p12:
                p12_passphrase = self._obtain_p12_passphrase(p12_path)
                if p12_passphrase is None:
                    self._update_sign_button()
                    return

        if not self._confirm_qualified_certificate_status(effective_mode, p12_path, p12_passphrase):
            self._update_sign_button()
            return

        if not self._confirm_self_signed_p12_use(effective_mode, p12_path):
            self._update_sign_button()
            return

        # Output directory — template's output_dir wins if set,
        # otherwise use whatever the user had in the output_edit field,
        # otherwise leave empty so the worker resolves per file (each
        # file lands in its own source subfolder).
        output_dir = self._sanitize_output_dir_for_signing(
            template.output_dir or user_output_dir or ""
        )
        original_map = self.file_list.get_original_paths_map()
        self._log_certificate_status(effective_mode, p12_path, p12_passphrase)

        # ── Group files by conditional rule ──
        groups: dict = {}  # rule_id → {"rule": ConditionalRule|None, "paths": [str]}
        skipped_results = []
        for fp in pdf_paths:
            filename = os.path.basename(fp)
            cond = find_matching_conditional_rule(
                filename, template.conditional_rules, pdf_path=fp)
            if cond:
                log.info(f"[COND-GROUP] '{filename}' → rule: "
                         f"'{cond.pattern}' (id={cond.id}, action={cond.action}, "
                         f"side={getattr(cond, 'auto_detect_side', '?')}, "
                         f"page_sel={getattr(cond, 'page_selection', '?')}, "
                         f"scale={getattr(cond, 'scale', '?')})")
            else:
                log.info(f"[COND-GROUP] '{filename}' → no rule matched")
            if cond and cond.action == "skip":
                skipped_results.append(self._conditional_skip_result(fp, cond))
                continue
            key = cond.id if cond else "__default__"
            if key not in groups:
                groups[key] = {"rule": cond, "paths": []}
            groups[key]["paths"].append(fp)

        self._log(f"\n{'='*60}")
        self._log(tr("log_signing_start", count=len(pdf_paths)))
        self._log(f"📋 Template: '{template.name}' ({len(template.conditional_rules)} conditional rule(s))")
        self._log(f"📂 Output dir: {output_dir or tr('output_dir_per_file')}")
        if skipped_results:
            self._log(f"  ⏭ Skipped {len(skipped_results)} file(s) by conditional rules:")
            for result in skipped_results[:5]:
                self._log(f"     - {result.filename}: {result.skip_reason}")
            if len(skipped_results) > 5:
                self._log("     ...")
        for gkey, gval in groups.items():
            rule = gval["rule"]
            fnames = [os.path.basename(p) for p in gval["paths"]]
            if rule:
                self._log(f"  📋 Group '{rule.pattern}' (side={getattr(rule, 'auto_detect_side', '?')}, "
                          f"offset_x={getattr(rule, 'auto_detect_offset_x', '?')}): "
                          f"{', '.join(fnames[:3])}" + ("..." if len(fnames) > 3 else ""))
            else:
                self._log(f"  📋 Group [default]: {', '.join(fnames[:3])}"
                          + ("..." if len(fnames) > 3 else ""))
        self._log(f"{'='*60}")

        if not groups:
            self._log("  ℹ All files skipped by conditional rules.")
            self._on_worker_finished(skipped_results)
            return

        # Same preflight as plain manual signing, run once for the whole batch
        # rather than per group: the groups differ by stamp rules, not by
        # destination, so asking again for every group would only repeat itself.
        _all_paths = [p for g in groups.values() for p in g["paths"]]
        if not self._ensure_write_access(
            _all_paths, output_dir, original_map, False
        ):
            self._update_sign_button()
            return

        # ── Setup UI ──
        total_files = sum(len(g["paths"]) for g in groups.values())
        self._signing_in_progress = True
        self._update_sidebar_info_card()
        self.btn_sign.setEnabled(False)
        self._sb_sign_btn.setProperty("force_hidden", True)
        self._sb_sign_btn.hide()
        self._sb_verify_btn.setProperty("force_hidden", True)
        self._sb_verify_btn.hide()
        self.btn_cancel.setVisible(True)
        self.btn_skip_file.setVisible(True)
        self.progress_bar.setVisible(True)
        self.progress_bar.setMaximum(total_files)
        self.progress_bar.setValue(0)
        self._signing_progress.setVisible(True)
        self._signing_progress.setValue(0)
        self._signing_progress.setMaximum(total_files)
        self._signing_eta.setVisible(True)
        self._signing_eta.setText("")
        self._nnf_remembered_action = None
        self._nnf_remembered_x = None
        self._nnf_remembered_y = None
        self._confirm_remembered_action = None
        self._confirm_remembered_x = None
        self._confirm_remembered_y = None

        # ── Queue groups for sequential processing ──
        self._manual_cond_queue = list(groups.values())
        self._manual_cond_template = template
        self._manual_cond_results = list(skipped_results)
        self._manual_cond_effective_mode = effective_mode
        self._manual_cond_p12_path = p12_path
        self._manual_cond_p12_passphrase = p12_passphrase
        self._manual_cond_output_dir = output_dir
        self._manual_cond_original_map = original_map
        self._manual_cond_progress_offset = 0
        self._process_next_manual_cond_group()

    def _process_next_manual_cond_group(self):
        """Process the next conditional rule group from manual signing queue."""
        if not self._manual_cond_queue:
            # All groups done
            self._on_worker_finished(self._manual_cond_results)
            return

        group = self._manual_cond_queue.pop(0)
        cond_rule = group["rule"]
        group_paths = group["paths"]
        template = self._manual_cond_template

        # Build template + conditional rule overrides as a temporary stamp,
        # without mutating the global stamp repository or current combo.
        stamp = self._build_template_stamp(template, forced_cond_rule=cond_rule)
        if not stamp:
            self._log(f"  ⚠ No stamp for group (rule: {cond_rule.pattern if cond_rule else 'default'})")
            self._process_next_manual_cond_group()
            return

        if cond_rule:
            self._log(f"  📋 Signing {len(group_paths)} file(s) with rule '{cond_rule.pattern}'")
            self._log(f"     ↳ mode={stamp.placement.mode}, side={stamp.placement.auto_detect.side}, "
                      f"offset_x={stamp.placement.auto_detect.offset_x}, "
                      f"page={stamp.placement.page}, scale={stamp.scale}, "
                      f"variants={stamp.placement.auto_detect.name_variants[:2] if stamp.placement.auto_detect.name_variants else []}")
        else:
            self._log(f"  📋 Signing {len(group_paths)} file(s) with base template settings")
            self._log(f"     ↳ mode={stamp.placement.mode}, side={stamp.placement.auto_detect.side}, "
                      f"offset_x={stamp.placement.auto_detect.offset_x}, "
                      f"page={stamp.placement.page}, scale={stamp.scale}")

        stamp_entries = [DocumentStampEntry(order=0, enabled=True, stamp_config=stamp.clone())]
        self._active_signing_stamp = stamp_entries[0].stamp_config.clone()
        doc_config = DocumentConfig(
            stamps=stamp_entries,
            signing=SigningConfig(
                reason=self.settings.reason,
                location=self.settings.location,
                mode=self._manual_cond_effective_mode,
                p12_path=self._manual_cond_p12_path,
                enable_ltv=self._effective_ltv_enabled_for_mode(self._manual_cond_effective_mode),
                require_tsa=self._require_tsa_for_mode(self._manual_cond_effective_mode),
                pades_profile=self._pades_profile(),
                existing_field_name=self._xfa_field_choice,
                extra_variables=self._build_extra_variables(),
            ),
        )

        engine = SigningEngine(
            pkcs11=self.pkcs11,
            tsa_url=self.settings.tsa_url,
            tsa_urls=self.settings.tsa_urls,
            assets_dir=get_assets_dir(),
            p12_path=self._manual_cond_p12_path,
            p12_passphrase=self._manual_cond_p12_passphrase,
        )

        self._log(f"     📂 Output → {self._manual_cond_output_dir or tr('output_dir_per_file')}")
        self.worker = SigningWorker(
            engine, group_paths, self._manual_cond_output_dir, doc_config,
            original_paths_map=self._manual_cond_original_map,
        )
        self.worker.progress.connect(self._on_worker_progress)
        self.worker.progress_detail.connect(self._on_progress_detail)
        self.worker.file_done.connect(self._on_worker_file_done)
        self.worker.finished_all.connect(self._on_manual_cond_group_finished)
        self.worker.error.connect(self._on_worker_error)
        self.worker.name_not_found.connect(self._on_name_not_found)
        self.worker.name_found_confirm.connect(self._on_name_found_confirm)
        self.worker.page_stamped.connect(self._on_page_stamped)
        try:
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                self.pdf_preview.nnf_decision.disconnect(self._on_nnf_decision)
        except (RuntimeError, TypeError):
            pass
        self.pdf_preview.nnf_decision.connect(self._on_nnf_decision)
        self.worker.start()

    def _on_manual_cond_group_finished(self, results: list):
        """One manual conditional group done — collect results, process next."""
        self._manual_cond_results.extend(results)
        self._manual_cond_progress_offset += len(results)
        if self.worker:
            self.worker.wait()
            self.worker.deleteLater()
            self.worker = None
        # Reset remembered decisions between conditional groups.
        # "Apply for all files" should only apply within the SAME condition,
        # not carry over to files matching a different conditional rule.
        self._nnf_remembered_action = None
        self._nnf_remembered_x = None
        self._nnf_remembered_y = None
        self._confirm_remembered_action = None
        self._confirm_remembered_x = None
        self._confirm_remembered_y = None
        from PySide6.QtCore import QTimer
        QTimer.singleShot(200, self._process_next_manual_cond_group)

    def _cancel_signing(self):
        # Clear any pending conditional signing queues
        if hasattr(self, '_manual_cond_queue'):
            self._manual_cond_queue.clear()
        if hasattr(self, '_cond_sign_queue'):
            self._cond_sign_queue.clear()
        if self.worker:
            self.worker.cancel()
            self._log(tr("signing_cancelled_log"))
            self.statusBar().showMessage(tr("signing_stopping"))
            self.pdf_preview.hide_name_not_found()


    def _skip_current_file(self):
        """Skip the current file during signing (sends skip_file decision to worker)."""
        if self.worker:
            self._log("  ⏭ Skip file (user request)")
            self.pdf_preview.hide_name_not_found()

            self.worker.provide_decision("skip_file")

    def _on_worker_progress(self, current: int, total: int, message: str):
        self.progress_bar.setValue(current)
        self.statusBar().showMessage(f"[{current}/{total}] {message}")
        self._log(f"  {message}")

    def _on_progress_detail(self, current: int, total: int, elapsed: float, eta: float):
        """Update progress bar with ETA."""
        self._signing_progress.setMaximum(total)
        self._signing_progress.setValue(current)
        self._signing_progress.setFormat(f"{current}/{total}")

        if eta > 60:
            eta_text = f"~{int(eta // 60)}m {int(eta % 60)}s"
        elif eta > 0:
            eta_text = f"~{int(eta)}s"
        else:
            eta_text = ""
        self._signing_eta.setText(eta_text)

    def _on_page_stamped(
        self,
        pdf_path: str,
        filename: str,
        page_num: int,
        total_pages: int,
        stamp_x: float,
        stamp_y: float,
    ):
        """Non-blocking: update preview to show the page where a stamp was just placed."""
        self._log(f"  👁 Preview: p.{page_num}/{total_pages} — stamp at ({stamp_x:.1f}, {stamp_y:.1f})")
        try:
            target_page_0 = page_num - 1
            # Always navigate to the target page and re-render
            pw = self.pdf_preview
            active_stamp = self._get_active_signing_stamp()
            if (pw._pdf_doc and pw._pdf_path
                    and os.path.normpath(pw._pdf_path) == os.path.normpath(pdf_path)):
                pw._page_num = max(0, min(target_page_0, pw._total_pages - 1))
                pw._on_page_changed()
            else:
                pw.load_pdf(pdf_path, target_page_0, preserve_zoom=True)
            stamp_config = active_stamp or self._get_current_stamp()
            if stamp_config:
                pw.set_stamp(stamp_config.clone(), prefer_page=target_page_0)
            # Ensure this page is in _selected_pages so stamp shows
            if page_num not in pw._selected_pages:
                pw._selected_pages.add(page_num)
            # Navigate back to target page if set_stamp navigated away
            if pw._page_num != target_page_0:
                pw._page_num = max(0, min(target_page_0, pw._total_pages - 1))
                pw._on_page_changed()
            # Position the stamp overlay at the placed location
            pw._stamp_x_pt = stamp_x
            pw._stamp_y_pt = stamp_y
            pw._update_stamp_overlay()
        except Exception as e:
            log.warning(f"_on_page_stamped error: {e}")

    def _on_worker_file_done(self, current: int, total: int, filename: str, status: str, output_path: str):
        self._log(f"  {status}")
        if output_path and os.path.isfile(output_path):
            # Our own result in a watched folder is not a new document.
            self._watch_tracker.mark_done(output_path)
            self._log(f"  {tr('log_saved', path=output_path)}")
            # Show the signed PDF in preview (safe: file is fully written)
            # Don't load preview during auto-sign — it blocks the worker thread
            if total > 1 and not self._auto_sign_active:
                try:
                    self.pdf_preview.load_pdf(output_path, page_num=0, preserve_zoom=True)
                except Exception:
                    pass
            # Track signed output in recent files
            self._add_to_recent(output_path)

    @staticmethod
    def _signing_result_policy_summary(result) -> str:
        source = getattr(result, "signer_label", "") or getattr(result, "signer_source", "") or "-"
        parts = [f"source={source}"]
        profile = getattr(result, "pades_profile", "") or ""
        if profile:
            parts.append(f"profile={profile}")
        if getattr(result, "tsa_required", False):
            parts.append("TSA required")
        if getattr(result, "timestamped", False):
            tsa = getattr(result, "tsa_url_used", "") or "yes"
            parts.append(f"timestamp={tsa}")
        elif getattr(result, "timestamp_count", 0) or getattr(result, "signature_count", 0):
            parts.append(
                f"timestamp={getattr(result, 'timestamp_count', 0)}/"
                f"{getattr(result, 'signature_count', 0)}"
            )
        elif getattr(result, "signer_source", "") not in ("", "visual_only"):
            parts.append("timestamp=no")
        if getattr(result, "ltv_requested", False):
            parts.append("LTV applied" if getattr(result, "ltv_applied", False) else "LTV requested")
        if getattr(result, "subfilter", ""):
            parts.append(f"subfilter={getattr(result, 'subfilter')}")
        if getattr(result, "self_signed_cert", None) is True:
            parts.append("certificate=self-signed")
        fingerprint = getattr(result, "cert_fingerprint", "") or ""
        if fingerprint:
            parts.append(f"cert_sha256={fingerprint}")
        issues = getattr(result, "policy_issues", []) or []
        if issues:
            parts.append(f"policy_issues={'; '.join(issues)}")
        return " | ".join(parts)

    def _on_worker_finished(self, results: list):
        success = sum(1 for r in results if r.success)
        skipped = sum(1 for r in results if r.name_skipped)
        failed = sum(1 for r in results if not r.success and not r.name_skipped)

        self._log(f"\n{'='*60}")
        self._log(tr("log_result_summary", success=success, skipped=skipped, failed=failed))
        skipped_results = [r for r in results if r.name_skipped]
        if skipped_results:
            self._log(tr("log_skipped_files_header"))
            for r in skipped_results:
                reason = getattr(r, 'skip_reason', None) or r.error or tr("skip_reason_name_not_found")
                self._log(f"  - {r.filename}: {reason}")
        signed_results = [r for r in results if r.success]
        if signed_results:
            self._log("Signing evidence:")
            for r in signed_results:
                self._log(f"  - {r.filename}: {self._signing_result_policy_summary(r)}")
        self._log(f"{'='*60}")

        # F10: Log auto-verify results
        verified = [r for r in results if r.verify_ok is not None]
        if verified:
            for r in results:
                if r.success and r.verify_ok is True:
                    self._log(tr("log_verify_ok",
                                 filename=r.filename,
                                 integrity="OK", valid="OK",
                                 ts="OK" if r.sig_name else "-"))
                elif r.success and r.verify_ok is False:
                    self._log(tr("log_verify_fail",
                                 error=r.verify_error or "unknown"))
                elif r.success and r.verify_error:
                    self._log(tr("log_verify_fail", error=r.verify_error))

        self.statusBar().showMessage(
            tr("log_result_statusbar", success=success, skipped=skipped, failed=failed)
        )

        # Show trust-list tip once per session.
        if success > 0 and not getattr(self, '_eutl_tip_shown', False):
            self._eutl_tip_shown = True
            self._log(f"\n{tr('tip_eutl_update')}")

        # F6: Save to history
        self._save_to_history(results)

        # Desktop notification
        try:
            from ..core.notifications import notify
            done = tr("notify_signing_done", ok=success, total=len(results))
            if sys.platform == "win32" and getattr(self, "_tray", None):
                # Windows shows notifications only for registered programs;
                # the tray icon is one.
                self._tray.showMessage("SignPDF", done)
            else:
                notify("SignPDF", done)
        except Exception:
            pass

        # Show batch report dialog for multiple files
        if len(results) > 1:
            try:
                from .dialogs.batch_report_dialog import BatchReportDialog
                dlg = BatchReportDialog(
                    results,
                    dark=(self.settings.theme == "dark"),
                    parent=self,
                )
                dlg.exec()
            except Exception as e:
                log.warning(f"Batch report dialog error: {e}")

        self._report_access_problems(results)

        self._signing_cleanup()

    def _report_access_problems(self, results: list):
        """Offer to fix the permissions when the write is what failed.

        The preflight catches this before signing in the ordinary case, so
        reaching here means the rights changed mid-run or the destination was
        writable but the file itself was not. Signing is not repeated on its
        own: the signed bytes were kept under a "_signed" name, so a silent
        retry would leave two signed copies behind.
        """
        blocked = [
            r for r in results
            if getattr(r, "access_problem", None) is not None
            and not r.access_problem.ok
        ]
        if not blocked:
            return

        verdict = blocked[0].access_problem
        files = [r.filename for r in blocked]
        attempts = 0
        while True:
            intro = tr("perm_still_denied") if attempts else tr("perm_after_sign_intro")
            attempts += 1
            if not prompt_for_access(self, verdict, files=files, intro=intro):
                return
            recheck = check_write_access(verdict.path or verdict.folder)
            if recheck.ok:
                self._log(tr("perm_now_writable"))
                return
            verdict = recheck

    def _on_name_not_found(
        self,
        pdf_path: str,
        filename: str,
        stamp_name: str,
        page_num: int,
        total_pages: int,
        variants_csv: str,
    ):
        """
        Called from worker thread (via signal) when name is not found.
        Shows the failing PDF in the preview widget with NNF action bar.
        Decision arrives asynchronously via nnf_decision signal.
        """
        # If user already chose "remember", reply immediately
        if self._nnf_remembered_action is not None:
            self._log(f"  {tr('log_remembered_decision', action=self._nnf_remembered_action, filename=filename, page=page_num)}")
            if self._nnf_remembered_action == "place_custom" and self._nnf_remembered_x is not None:
                self.worker.provide_decision("place_custom",
                                             custom_x=self._nnf_remembered_x,
                                             custom_y=self._nnf_remembered_y)
            else:
                self.worker.provide_decision(self._nnf_remembered_action)
            return

        # Show the failing PDF in preview with NNF action bar
        self._log(f"  ⚠️ [NNF] Showing name-not-found bar for {filename} p.{page_num}")
        stamp_config = self._get_active_signing_stamp() or self._get_current_stamp()
        self.pdf_preview.show_name_not_found(
            pdf_path, page_num, filename, stamp_name, variants_csv,
            stamp_config=stamp_config.clone() if stamp_config else None,
        )


    def _on_name_found_confirm(
        self,
        pdf_path: str,
        filename: str,
        stamp_name: str,
        page_num: int,
        total_pages: int,
        x: float,
        y: float,
        variant: str,
        count: int,
    ):
        """
        Called when multiple instances of the name were found on a page.
        Shows confirmation bar with stamp pre-positioned at best location.
        Uses _confirm_remembered_action (separate from NNF remembered action).
        """
        # If user already chose "remember" for confirm-placement, reply immediately
        if self._confirm_remembered_action is not None:
            self._log(
                f"  {tr('log_remembered_decision', action=self._confirm_remembered_action, filename=filename, page=page_num)}"
            )
            if self._confirm_remembered_action == "place_default":
                # For confirm mode, "place_default" means "accept the pre-calculated position"
                self.worker.provide_decision("place_custom", custom_x=x, custom_y=y)
            else:
                self.worker.provide_decision(self._confirm_remembered_action)
            return

        self._log(
            f"  📍 {count} occurrences of '{variant}' on p.{page_num} — auto-accept placement at ({x:.1f}, {y:.1f})"
        )
        # The interactive confirmation bar was removed in Task 5 of the
        # manual-mode-simplification plan (its drag-the-ghost workflow no
        # longer exists). Auto-accept the pre-calculated best location so
        # the signing pipeline keeps running.
        self.worker.provide_decision("place_custom", custom_x=x, custom_y=y)


    def _on_manual_placement_request(
        self,
        pdf_path: str,
        filename: str,
        file_index: int,
        total_files: int,
    ):
        """Called by worker before each file in manual control mode.

        Shows the PDF in preview and waits for the user to position the stamp
        and click 'Sign Here' (or skip/cancel).
        """
        # If user already chose "remember", reply immediately with stored decision
        if self._confirm_remembered_action is not None:
            self._log(f"  {tr('log_remembered_decision', action=self._confirm_remembered_action, filename=filename, page=0)}")
            if self._confirm_remembered_action == "place_default" and self._confirm_remembered_x is not None:
                # "place_default" from manual placement = reuse the stored position
                self.worker.provide_decision("place_custom",
                                             custom_x=self._confirm_remembered_x,
                                             custom_y=self._confirm_remembered_y)
            else:
                self.worker.provide_decision(self._confirm_remembered_action)
            return

        self._log(
            f"  🖐 {tr('manual_placement_log', file=filename, n=file_index, total=total_files)}"
        )
        stamp_config = self._get_current_stamp()
        self.pdf_preview.show_manual_placement(
            pdf_path, filename, file_index, total_files,
            stamp_config=stamp_config.clone() if stamp_config else None,
        )


    def _on_nnf_decision(self, action: str, x: float, y: float):
        """Handle user's decision from the NNF action bar in preview."""
        if not self.worker:
            return

        # Check remember checkbox — store in the correct variable based on mode
        is_confirm = getattr(self.pdf_preview, '_nnf_is_confirm_mode', False)
        remember = getattr(self.pdf_preview, '_nnf_remember', None)
        if remember and remember.isChecked():
            if is_confirm and action == "place_custom":
                # In confirm/manual-placement mode, "Sign Here" (place_custom)
                # means accept the current position.  Store as "place_default"
                # so the confirm replay re-uses each file's own best-match
                # coordinates.  Also store actual coords for manual placement
                # replay (where there's no per-file pre-calculated position).
                self._confirm_remembered_action = "place_default"
                self._confirm_remembered_x = x
                self._confirm_remembered_y = y
                self._log(f"  💾 Decision remembered (placement confirm) for remaining files: place_default (via Sign Here) at ({x:.1f}, {y:.1f})")
            elif is_confirm:
                self._confirm_remembered_action = action
                self._log(f"  💾 Decision remembered (placement confirm) for remaining files: {action}")
            elif action == "place_custom":
                # NNF mode, place_custom — store with coordinates so
                # the same position is reused for all remaining files.
                self._nnf_remembered_action = action
                self._nnf_remembered_x = x
                self._nnf_remembered_y = y
                self._log(f"  💾 Decision remembered (name not found) for remaining files: {action} at ({x:.1f}, {y:.1f})")
            else:
                self._nnf_remembered_action = action
                self._log(f"  💾 Decision remembered (name not found) for remaining files: {action}")

        _current_path = self.worker._get_current_pdf_path()
        filename = os.path.basename(_current_path) if _current_path else "?"
        self._log(f"  {tr('log_user_decision', action=action, filename=filename, page=0)}")

        if action == "place_custom":
            preview_stamp = getattr(self.pdf_preview, "_stamp_config", None)
            if preview_stamp is not None and hasattr(self.worker, "doc_config"):
                for entry in getattr(self.worker.doc_config, "stamps", []) or []:
                    entry.stamp_config.scale = preview_stamp.scale
                if getattr(self, "_active_signing_stamp", None) is not None:
                    self._active_signing_stamp.scale = preview_stamp.scale
            self.worker.provide_decision(action, custom_x=x, custom_y=y)
        else:
            self.worker.provide_decision(action)

    def _on_worker_error(self, msg: str):
        self._log(tr("log_fatal_error", msg=msg))
        # If it looks like a password error, clear cache + saved keyring password
        msg_lower = msg.lower()
        if any(kw in msg_lower for kw in ("password", "parola", "passphrase", "decrypt", "mac verify")):
            self._p12_passphrase_cache = ""
            # Also clear saved keyring password (it was wrong)
            p12_path = self.p12_edit.text().strip() if hasattr(self, 'p12_edit') else ""
            if p12_path:
                _delete_p12_passphrase(p12_path)
        _styled_warning(self, tr("error"), msg)
        self._signing_cleanup()

    def _signing_cleanup(self):
        self._signing_in_progress = False
        # Each block in try/except so a failure in one doesn't prevent the rest
        try:
            self._update_sign_button()
        except Exception as e:
            log.warning(f"_signing_cleanup: _update_sign_button error: {e}")
        try:
            self._sb_sign_btn.setProperty("force_hidden", False)
            self._sb_sign_btn.show()
            self._sb_verify_btn.setProperty("force_hidden", False)
            self._sb_verify_btn.show()
        except Exception as e:
            log.warning(f"_signing_cleanup: sidebar buttons error: {e}")
        try:
            self.btn_cancel.setVisible(False)
            self.btn_skip_file.setVisible(False)
        except Exception as e:
            log.warning(f"_signing_cleanup: cancel/skip buttons error: {e}")
        try:
            self.progress_bar.setVisible(False)
            self._signing_progress.setVisible(False)
            self._signing_eta.setVisible(False)
        except Exception as e:
            log.warning(f"_signing_cleanup: progress bars error: {e}")
        try:
            self.pdf_preview.hide_name_not_found()
        except Exception as e:
            log.warning(f"_signing_cleanup: hide_name_not_found error: {e}")
        self._active_signing_stamp = None
        # Disconnect NNF decision signal
        try:
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                self.pdf_preview.nnf_decision.disconnect(self._on_nnf_decision)
        except (RuntimeError, TypeError):
            pass  # already disconnected
        try:
            if self.worker is not None:
                self.worker.wait()          # block until thread actually finishes
                self.worker.deleteLater()   # schedule safe Qt deletion
                self.worker = None
        except Exception as e:
            log.warning(f"_signing_cleanup: worker cleanup error: {e}")
            self.worker = None
        try:
            self._update_sign_button()
        except Exception as e:
            log.warning(f"_signing_cleanup: final _update_sign_button error: {e}")
        # F3: Resume auto-sign queue if pending
        if self._auto_sign_queue and not self._auto_sign_active:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(500, self._process_auto_sign_queue)

    # ── Designer ─────────────────────────────────────────────────────────

    def _open_designer(self):
        """Switch to the Stamp Designer tab (index 1)."""
        self.main_tabs.setCurrentIndex(1)

    def _open_templates_tab(self):
        """Switch to the Templates tab (index 2)."""
        self.main_tabs.setCurrentIndex(2)

    def _edit_selected_template(self):
        """Open Templates tab and select the currently active template."""
        self.main_tabs.setCurrentIndex(2)
        # Select the same template that is active in the Sign tab combo
        tid = self.template_combo.currentData() or ""
        if not tid or not hasattr(self, '_tm_selector'):
            return
        # Find and select the template
        for i in range(self._tm_selector.count()):
            if self._tm_selector.itemData(i) == tid:
                self._tm_selector.setCurrentIndex(i)
                break

    def _edit_selected_stamp(self):
        """Open Stamp Designer tab and select the currently active stamp."""
        self.main_tabs.setCurrentIndex(1)
        stamp_name = self.stamp_combo.currentText()
        if stamp_name and hasattr(self, '_designer') and self._designer:
            combo = self._designer._stamp_combo
            idx = combo.findText(stamp_name)
            if idx >= 0 and combo.currentIndex() != idx:
                combo.setCurrentIndex(idx)

    def _on_default_template_toggled(self, checked):
        """Handle default-template checkbox toggle (mutually exclusive with stamp)."""
        if checked:
            self._chk_default_stamp.blockSignals(True)
            self._chk_default_stamp.setChecked(False)
            self._chk_default_stamp.blockSignals(False)
            self.settings.default_sign_approach = "template"
            self.settings.save()

    def _on_designer_saved(self, name: str):
        """Legacy handler — kept for backward compat with stamp_saved signal.
        The actual refresh now happens via _on_stamps_repo_changed."""
        pass

    def _sync_hidden_defaults(self):
        """Take over what the repositories wrote to the settings file.

        Otherwise the next ``self.settings.save()`` brings deleted built-in
        stamps and templates back.
        """
        saved = AppSettings.load()
        for name in ("hidden_default_stamps", "hidden_default_templates",
                     "show_default_stamps", "show_default_templates"):
            setattr(self.settings, name, getattr(saved, name))

    def _on_stamps_repo_changed(self, name: str):
        """Called when StampRepository.stamps_changed fires (from any screen).
        Refreshes the main-page stamp combo and the template-manager stamp combo."""
        self._sync_hidden_defaults()
        self.stamps = self._stamp_repo.all()
        self._refresh_stamp_combo()
        if name:
            self.stamp_combo.setCurrentText(name)
        self._update_preview_stamp()
        # Also refresh the template-manager stamp combo
        self._tm_refresh_stamp_combo()
        self._st_update_hidden_info()

    def _on_templates_repo_changed(self, tid: str):
        """Called when TemplateRepository.templates_changed fires (from any screen).
        Refreshes the main-page template combo and the template-manager selector.

        If the changed template is the one currently active on the main page,
        re-apply its signing_mode to the main page sign_mode_combo so both
        views stay in sync.
        """
        self._sync_hidden_defaults()
        previous_tid = self.template_combo.currentData()
        self._templates = self._template_repo.all()
        self._load_template_combo()
        self._tm_refresh_selector()
        if hasattr(self, '_st_refresh_rules_table'):
            self._st_refresh_rules_table()
        self._st_update_hidden_info()

        # ── Sync active template's settings to the main page ──
        # If the template that just changed is the one currently selected on
        # the main page, re-apply it so stamp, signing mode, etc. stay in sync.
        active_tid = self.template_combo.currentData()
        if active_tid and active_tid != previous_tid:
            # The active template was deleted and another one took its place.
            self._on_template_selected(self.template_combo.currentIndex())
        elif tid and active_tid and tid == active_tid:
            tmpl = self._templates.get(tid)
            if tmpl:
                # Re-apply the template to sync stamp, signing mode, placement
                self._apply_template(tmpl)
                log.info(f"[SIGNING-MODE] Re-applied active template '{tmpl.name}' "
                         f"after repo change")

    def _on_designer_closed(self):
        """No-op — designer is embedded in tab, not a separate window."""
        pass

    def _open_stamps_folder(self):
        """Open the stamps directory in the system file manager."""
        from ..core.config import get_stamps_dir
        import subprocess, platform
        stamps_dir = str(get_stamps_dir())
        try:
            if platform.system() == "Darwin":
                subprocess.Popen(["open", stamps_dir])
            elif platform.system() == "Windows":
                subprocess.Popen(["explorer", stamps_dir])
            else:
                subprocess.Popen(["xdg-open", stamps_dir])
        except Exception:
            pass

    # ── Settings ─────────────────────────────────────────────────────────

    def _open_settings(self):
        """Switch to the Settings tab."""
        self.main_tabs.setCurrentIndex(3)

    def _show_help(self):
        """Display README documentation in a dialog with QTextBrowser."""
        from PySide6.QtWidgets import QTextBrowser

        # Locate README.md -- try bundled first, then source tree
        readme_path = None
        candidates = []
        # PyInstaller bundled location
        if getattr(sys, "frozen", False):
            candidates.append(Path(sys._MEIPASS) / "README.md")
        # Source tree locations
        candidates.append(Path(__file__).resolve().parent.parent.parent / "README.md")
        candidates.append(Path.cwd() / "README.md")

        for p in candidates:
            if p.is_file():
                readme_path = p
                break

        if readme_path is None:
            _styled_warning(self, tr("help_window_title"), "README.md not found.")
            return

        md_text = readme_path.read_text(encoding="utf-8")

        # Convert Markdown to HTML (simple conversion)
        html = self._markdown_to_html(md_text)

        dlg = QDialog(self)
        dlg.setWindowTitle(tr("help_window_title"))
        dlg.resize(820, 700)

        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(0, 0, 0, 0)

        browser = QTextBrowser(dlg)
        browser.setOpenExternalLinks(True)
        browser.setHtml(html)
        browser.setStyleSheet(
            "QTextBrowser { padding: 20px; font-size: 14px; }"
        )
        layout.addWidget(browser)

        # Close button
        btn_layout = QHBoxLayout()
        btn_layout.setContentsMargins(10, 6, 10, 10)
        btn_close = QPushButton(tr("btn_close"))
        btn_close.setFixedWidth(100)
        btn_close.clicked.connect(dlg.close)
        btn_layout.addStretch()
        btn_layout.addWidget(btn_close)
        layout.addLayout(btn_layout)

        dlg.exec()

    def _markdown_to_html(self, md: str) -> str:
        """Minimal Markdown-to-HTML converter for README display."""
        import re
        _c = get_colors(self.settings.theme == "dark")
        _code_bg = _c['surface-tertiary']

        lines = md.split("\n")
        html_lines = []
        in_code_block = False
        in_table = False
        in_list = False
        table_rows: list = []

        def _flush_table():
            if not table_rows:
                return ""
            hdr = table_rows[0]
            body = [r for i, r in enumerate(table_rows) if i >= 2]  # skip separator
            h = '<table border="1" cellpadding="6" cellspacing="0" style="border-collapse:collapse; margin:8px 0;">'
            h += "<tr>" + "".join(
                f'<th style="background:{_code_bg}; text-align:left;">{c.strip()}</th>'
                for c in hdr.strip("|").split("|")
            ) + "</tr>"
            for row in body:
                h += "<tr>" + "".join(
                    f"<td>{c.strip()}</td>"
                    for c in row.strip("|").split("|")
                ) + "</tr>"
            h += "</table>"
            return h

        for line in lines:
            # Code blocks
            if line.strip().startswith("```"):
                if in_code_block:
                    html_lines.append("</pre>")
                    in_code_block = False
                else:
                    in_code_block = True
                    html_lines.append(
                        f'<pre style="background:{_code_bg}; padding:12px; border-radius:6px; '
                        f'font-family:monospace; font-size:12px; overflow-x:auto;">'
                    )
                continue

            if in_code_block:
                html_lines.append(line.replace("<", "&lt;").replace(">", "&gt;"))
                continue

            # Tables
            if "|" in line and line.strip().startswith("|"):
                if not in_table:
                    in_table = True
                    table_rows = []
                table_rows.append(line)
                continue
            elif in_table:
                html_lines.append(_flush_table())
                in_table = False
                table_rows = []

            # Horizontal rule
            if re.match(r"^---+$", line.strip()):
                if in_list:
                    html_lines.append("</ul>")
                    in_list = False
                html_lines.append("<hr>")
                continue

            # Headers
            m = re.match(r"^(#{1,6})\s+(.+)$", line)
            if m:
                if in_list:
                    html_lines.append("</ul>")
                    in_list = False
                level = len(m.group(1))
                text = m.group(2)
                sizes = {1: 24, 2: 20, 3: 17, 4: 15, 5: 14, 6: 13}
                sz = sizes.get(level, 14)
                html_lines.append(
                    f'<h{level} style="font-size:{sz}px; margin-top:16px; margin-bottom:8px;">'
                    f"{text}</h{level}>"
                )
                continue

            # List items
            m = re.match(r"^(\s*)[-*]\s+(.+)$", line)
            if m:
                if not in_list:
                    html_lines.append("<ul>")
                    in_list = True
                content = m.group(2)
                # Inline formatting
                content = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", content)
                content = re.sub(r"\*(.+?)\*", r"<i>\1</i>", content)
                content = re.sub(r"`(.+?)`", f'<code style="background:{_code_bg}; padding:1px 4px; border-radius:3px;">\\1</code>', content)
                html_lines.append(f"<li>{content}</li>")
                continue

            if in_list and line.strip() == "":
                html_lines.append("</ul>")
                in_list = False

            # Numbered list
            m = re.match(r"^(\s*)\d+\.\s+(.+)$", line)
            if m:
                content = m.group(2)
                content = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", content)
                content = re.sub(r"`(.+?)`", f'<code style="background:{_code_bg}; padding:1px 4px; border-radius:3px;">\\1</code>', content)
                html_lines.append(f"<p style='margin:2px 0 2px 20px;'>{content}</p>")
                continue

            # Empty line
            if line.strip() == "":
                html_lines.append("<br>")
                continue

            # Regular paragraph with inline formatting
            text = line
            text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
            text = re.sub(r"\*(.+?)\*", r"<i>\1</i>", text)
            text = re.sub(r"`(.+?)`", f'<code style="background:{_code_bg}; padding:1px 4px; border-radius:3px;">\\1</code>', text)
            text = re.sub(r"\[(.+?)\]\((.+?)\)", r'<a href="\2">\1</a>', text)
            html_lines.append(f"<p style='margin:4px 0;'>{text}</p>")

        # Close open tags
        if in_table:
            html_lines.append(_flush_table())
        if in_list:
            html_lines.append("</ul>")
        if in_code_block:
            html_lines.append("</pre>")

        body = "\n".join(html_lines)
        return (
            '<div style="font-family: -apple-system, Helvetica, Arial, sans-serif; '
            'max-width: 780px; margin: 0 auto; line-height: 1.5;">'
            f"{body}</div>"
        )

    def _show_about(self):
        import platform
        from PySide6 import __version__ as pyside_ver
        _c = get_colors(self.settings.theme == "dark")

        try:
            import fitz
            pymupdf_ver = fitz.VersionBind
        except Exception:
            pymupdf_ver = "N/A"

        about_text = (
            "<h2>SignPDF</h2>"
            f"<p><b>Version:</b> {__version__}</p>"
            "<p>PDF digital signing application with visual stamp "
            "and PKCS#11 / PFX cryptographic signature.</p>"
            "<hr>"
            "<hr>"
            "<p><b>System information:</b></p>"
            f"<p>Python {platform.python_version()} • "
            f"PySide6 {pyside_ver} • "
            f"PyMuPDF {pymupdf_ver}<br>"
            f"OS: {platform.system()} {platform.release()}</p>"
            "<hr>"
            "<p><b>Shortcuts:</b> <code>Ctrl+/</code> for the full list</p>"
            f"<p style='color: {_c['text-tertiary']}; font-size: 11px;'>"
            "\u00a9 2024-2025 SignPDF. All rights reserved.</p>"
        )

        dlg = QDialog(self)
        dlg.setWindowTitle(tr("about_title"))
        dlg.setMinimumWidth(480)
        dlg.setStyleSheet(f"QDialog {{ background: {_c['surface-primary']}; }}")
        _lay = QVBoxLayout(dlg)
        _lay.setContentsMargins(24, 20, 24, 20)
        _lay.setSpacing(12)
        _html = QLabel(about_text)
        _html.setTextFormat(Qt.TextFormat.RichText)
        _html.setWordWrap(True)
        _lay.addWidget(_html)
        _row = QHBoxLayout(); _row.addStretch()
        _ok = QPushButton("OK")
        _ok.setStyleSheet(
            f"QPushButton {{ background-color: {_c['primary-500']}; color: {_c['text-on-primary']}; "
            f"border: none; border-radius: {RADIUS['sm']}px; padding: 8px 24px; "
            f"font-weight: 600; font-size: 13px; min-width: 90px; }}"
            f"QPushButton:hover {{ background-color: {_c['primary-600']}; }}"
        )
        _ok.clicked.connect(dlg.accept)
        _row.addWidget(_ok)
        _lay.addLayout(_row)
        dlg.exec()

    # ── Log ──────────────────────────────────────────────────────────────

    def _log(self, message: str):
        self.log_view.append(message)
        # Auto-scroll to bottom
        sb = self.log_view.verticalScrollBar()
        sb.setValue(sb.maximum())

    # ── Styled Dialogs ────────────────────────────────────────────────────

    def _styled_confirm(self, title: str, message: str) -> bool:
        return _styled_question(self, title, message)

    # ── Close ────────────────────────────────────────────────────────────

    # ── Templates ────────────────────────────────────────────────────────

    def _suggest_template_for_files(self):
        """If files match a template rule, auto-select that template."""
        paths = self.file_list.get_all_paths()
        if not paths:
            return
        try:
            from ..core.template.templates import match_template_for_file
            templates = getattr(self, '_templates', None)
            if not templates:
                templates = TemplateRepository.instance().all()
            filename = os.path.basename(paths[0])
            match = match_template_for_file(filename, templates)
            if match:
                # Only suggest if not already on this template
                current_tid = self.template_combo.currentData()
                if current_tid == match.id:
                    return
                # Select the matched template in the combo
                for i in range(self.template_combo.count()):
                    if self.template_combo.itemData(i) == match.id:
                        self.template_combo.setCurrentIndex(i)
                        self._log(tr("template_auto_match", name=match.name))
                        break
        except Exception as e:
            log.debug(f"Template auto-match: {e}")

    def _load_template_combo(self):
        """Populate the template combo box, restoring previous selection if possible.

        Templates are the only signing approach — no placeholder item is added.
        If no previous selection exists, the first template is auto-selected.
        """
        _prev_tid = self.template_combo.currentData() or ""
        self.template_combo.blockSignals(True)
        self.template_combo.clear()
        self._template_repo = TemplateRepository.instance()
        self._templates = self._template_repo.all()
        # Migrate legacy global signing_rules.json into per-template rules (one-time)
        try:
            from ..core.signing_rules import migrate_global_rules_to_templates
            from ..core.config import get_app_dir
            if migrate_global_rules_to_templates(get_app_dir(), self._templates):
                for tid, tmpl in self._templates.items():
                    if not tmpl.builtin and tmpl.rules:
                        self._template_repo.save(tmpl)
                log.info("Legacy signing rules migrated into templates")
        except Exception as e:
            log.debug(f"Rule migration check: {e}")
        for tid, tmpl in self._templates.items():
            # Show all templates
            prefix = "▪" if tmpl.builtin else "▸"
            label = f"{prefix} {tmpl.name}"
            # Show logo thumbnail if available
            if hasattr(tmpl, 'logo_path') and tmpl.logo_path and os.path.isfile(tmpl.logo_path):
                from PySide6.QtGui import QPixmap
                pix = QPixmap(tmpl.logo_path)
                if not pix.isNull():
                    ico = QIcon(pix.scaled(
                        20, 20, Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation))
                    self.template_combo.addItem(ico, label, tid)
                    continue
            self.template_combo.addItem(label, tid)
        # Restore previous selection — or auto-select first template
        _restore_tid = _prev_tid or self.settings.last_template_id
        _restored = False
        if _restore_tid:
            for i in range(self.template_combo.count()):
                if self.template_combo.itemData(i) == _restore_tid:
                    self.template_combo.setCurrentIndex(i)
                    _restored = True
                    break
        if not _restored and self.template_combo.count() > 0:
            self.template_combo.setCurrentIndex(0)
        self.template_combo.blockSignals(False)

    def _use_template(self, tid: str):
        """Switch to template signing with *tid*, so that Sign really uses it."""
        index = self.template_combo.findData(tid)
        if index < 0:
            return
        self.template_combo.blockSignals(True)
        self.template_combo.setCurrentIndex(index)
        self.template_combo.blockSignals(False)
        if hasattr(self, "_approach_seg"):
            self._approach_seg.set_current(1)
        self._on_approach_mode_changed(1)
        self._on_template_selected(index)

    def _on_template_selected(self, index: int):
        """Called when user picks a template from the combo."""
        tid = self.template_combo.currentData()
        if not tid or tid not in self._templates:
            # Reset to default — use global QSS
            self.template_combo.setStyleSheet("")
            # Restore default output dir from settings
            if hasattr(self, 'output_edit'):
                self.output_edit.setText(self.settings.output_dir or "")
            self._update_sign_button()
            return
        if self._is_manual_control():
            self._style_active_template_combo()
            self.settings.last_template_id = tid
            self.settings.save()
            self._update_sign_button()
            return
        self._apply_template(self._templates[tid])
        # Update sign button state (stamp availability may have changed)
        self._update_sign_button()
        # Visual indicator: subtle primary tint for active template
        self._style_active_template_combo()
        # Persist last selected template
        self.settings.last_template_id = tid
        self.settings.save()

    @staticmethod
    def _normalize_sign_approach(value: str) -> str:
        """Map saved signing workflow values to Manual or Template."""
        return "template" if value == "template" else "manual"

    def _saved_sign_approach_index(self) -> int:
        approach = self._normalize_sign_approach(
            getattr(self.settings, "default_sign_approach", "manual")
        )
        return 1 if approach == "template" else 0

    def _restore_sign_approach(self):
        idx = self._saved_sign_approach_index()
        self._restoring_sign_approach = True
        try:
            if hasattr(self, "_approach_seg"):
                self._approach_seg.set_current(idx)
            self._on_approach_mode_changed(idx)
        finally:
            self._restoring_sign_approach = False

    def _persist_sign_approach(self, approach: str):
        approach = self._normalize_sign_approach(approach)
        if getattr(self, "_restoring_sign_approach", False):
            return
        if getattr(self.settings, "default_sign_approach", "manual") != approach:
            self.settings.default_sign_approach = approach
            self.settings.save()

    def _manual_overwrite_original_enabled(self) -> bool:
        if hasattr(self, "_manual_overwrite_check"):
            return bool(self._manual_overwrite_check.isChecked())
        return getattr(self.settings, "manual_output_mode", "overwrite") == "overwrite"

    def _on_manual_overwrite_original_changed(self, checked: bool):
        self.settings.manual_output_mode = "overwrite" if checked else "suffix"
        self.settings.save()
        self._update_manual_output_controls()

    def _update_manual_output_controls(self):
        if not hasattr(self, "output_edit"):
            return
        # The output directory is always editable. A non-empty directory takes
        # precedence over "overwrite original" (which only applies when the
        # directory is empty), so the user must be free to set or clear it —
        # disabling the field is what made a set directory look ignored.
        self.output_edit.setEnabled(True)
        if hasattr(self, "_btn_browse_out"):
            self._btn_browse_out.setEnabled(True)

    def _on_approach_mode_changed(self, idx: int):
        """Toggle between Manual (0) and Template (1) approach.

        Manual mode: only STAMP combo is visible — placement is done by
        clicking on the preview (each click plants a stamp at the click
        position; right-click or the on-stamp ✕ removes one). PLACEMENT,
        ANCHOR, NAME, POSITION, PAGE widgets are kept around for templates
        and signing-pipeline state but never shown.
        """
        is_manual = (idx == 0)
        self._persist_sign_approach("manual" if is_manual else "template")
        # A template brings its own output folder and signing method; the
        # manual ones come back when the user returns to Manual.
        was_manual = getattr(self, "_approach_is_manual", True)
        self._approach_is_manual = is_manual
        if was_manual and not is_manual and hasattr(self, "output_edit"):
            self._manual_run_options = (
                self.output_edit.text(), self._get_current_signing_mode())
        elif is_manual and not was_manual and getattr(self, "_manual_run_options", None):
            output_text, mode = self._manual_run_options
            self.output_edit.setText(output_text)
            self._set_signing_mode_combo_data(mode)
            self._on_signing_mode_changed()
        for w in self._manual_widgets:
            w.setVisible(is_manual)
        for w in self._template_widgets:
            w.setVisible(not is_manual)
        self._update_manual_output_controls()
        if hasattr(self, "_manual_place_hint"):
            self._manual_place_hint.setVisible(is_manual)
        if hasattr(self, "_sign_options_title"):
            self._sign_options_title.setText("Manual placement" if is_manual else "Template placement")
        # All placement-config widgets are now permanently hidden from this
        # panel — Manual = pure click-to-place, Template = configured via
        # the Template Editor dialog.
        for w in (
            getattr(self, '_sign_placement_label', None),
            getattr(self, '_placement_mode_combo', None),
            getattr(self, '_anchor_combo', None),
            getattr(self, '_sign_anchor_label', None),
            getattr(self, '_sign_autodetect_label', None),
            getattr(self, '_name_edit', None),
            getattr(self, '_sign_position_label', None),
            getattr(self, '_side_combo', None),
            getattr(self, '_sign_page_label', None),
            getattr(self, '_page_combo', None),
            getattr(self, '_page_spin', None),
        ):
            if w is not None:
                w.setVisible(False)
        if hasattr(self, 'pdf_preview'):
            self.pdf_preview._manual_control = is_manual
            if hasattr(self.pdf_preview, "_sync_manual_toolbar_visibility"):
                self.pdf_preview._sync_manual_toolbar_visibility()
        if hasattr(self, "_preview_mode_badge"):
            if is_manual:
                self._preview_mode_badge.setText("Manual placement")
                self._preview_mode_badge.setStyleSheet(self._badge_qss("primary"))
            else:
                self._preview_mode_badge.setText("Template preview")
                self._preview_mode_badge.setStyleSheet(self._badge_qss("primary"))
        if not is_manual:
            tid = self.template_combo.currentData() if hasattr(self, 'template_combo') else None
            if tid and tid in self._templates:
                self._apply_template(self._templates[tid])
        else:
            if hasattr(self, "output_edit"):
                self._sanitize_output_dir_for_signing(
                    self.output_edit.text().strip(),
                    update_ui=True,
                )
            self._sync_manual_widgets_from_stamp()
            self._update_preview_stamp(rescan=False)
            if hasattr(self, "pdf_preview") and getattr(self.pdf_preview, "_pdf_path", ""):
                self._restore_manual_placements_for_pdf(self.pdf_preview._pdf_path)
        self._update_sign_button()
        log.info(f"[APPROACH] Mode changed to {'manual' if is_manual else 'template'}")

    def _sync_manual_widgets_from_stamp(self):
        """Sync hidden state widgets from the current stamp's placement
        config. The widgets are not shown in Manual mode; this keeps their
        values in sync so callers that read .currentData() still see the
        expected state (e.g. _start_signing checking page combo).
        """
        stamp = self._get_current_stamp()
        if not stamp:
            return
        p = stamp.placement
        mode_idx = 0 if p.mode == "fixed" else 1
        self._placement_mode_combo.blockSignals(True)
        self._placement_mode_combo.setCurrentIndex(mode_idx)
        self._placement_mode_combo.blockSignals(False)
        for i in range(self._anchor_combo.count()):
            if self._anchor_combo.itemData(i) == p.fixed.anchor:
                self._anchor_combo.blockSignals(True)
                self._anchor_combo.setCurrentIndex(i)
                self._anchor_combo.blockSignals(False)
                break
        self._name_edit.setText(", ".join(p.auto_detect.name_variants))
        for i in range(self._side_combo.count()):
            if self._side_combo.itemData(i) == p.auto_detect.side:
                self._side_combo.blockSignals(True)
                self._side_combo.setCurrentIndex(i)
                self._side_combo.blockSignals(False)
                break
        page_map = {"all": 0, "first": 1, "last": 2, "custom": 3}
        pidx = page_map.get(p.page, 0)
        self._page_combo.blockSignals(True)
        self._page_combo.setCurrentIndex(pidx)
        self._page_combo.blockSignals(False)
        if p.page_number:
            self._page_spin.blockSignals(True)
            self._page_spin.setValue(p.page_number)
            self._page_spin.blockSignals(False)

    def _save_current_stamp(self):
        """Persist the current stamp config to disk (placement, name, page, etc.)."""
        stamp = self._get_current_stamp()
        if stamp and hasattr(self, '_stamp_repo'):
            self._stamp_repo.save(stamp)

    def _on_placement_mode_changed(self, idx: int):
        """Handle placement mode combo change (Fixed=0, Auto-detect=1).

        Combo is hidden in Manual mode now; this still fires when templates
        flip the mode programmatically, so keep the state-update path.
        """
        mode = "fixed" if idx == 0 else "auto_detect"
        _is_fixed = (mode == "fixed")
        stamp = self._get_current_stamp()
        if stamp:
            stamp.placement.mode = mode
            # Clear overrides so preview recalculates from new placement mode
            stamp.placement.override_x = None
            stamp.placement.override_y = None
            stamp.placement.page_positions.clear()
            # Sync NAME field when switching to auto-detect
            if not _is_fixed:
                variants = stamp.placement.auto_detect.name_variants
                if variants:
                    self._name_edit.blockSignals(True)
                    self._name_edit.setText(", ".join(variants))
                    self._name_edit.blockSignals(False)
                # Sync side combo
                for i in range(self._side_combo.count()):
                    if self._side_combo.itemData(i) == stamp.placement.auto_detect.side:
                        self._side_combo.blockSignals(True)
                        self._side_combo.setCurrentIndex(i)
                        self._side_combo.blockSignals(False)
                        break
            self._update_preview_stamp(rescan=not _is_fixed)
            self._save_current_stamp()

    def _on_anchor_changed(self, idx: int):
        """Handle anchor combo change."""
        anchor = self._anchor_combo.currentData()
        stamp = self._get_current_stamp()
        if stamp and anchor:
            stamp.placement.fixed.anchor = anchor
            stamp.placement.override_x = None
            stamp.placement.override_y = None
            stamp.placement.page_positions.clear()
            self._update_preview_stamp()
            self._save_current_stamp()

    def _on_name_edit_changed(self):
        """Handle auto-detect name field change."""
        text = self._name_edit.text().strip()
        stamp = self._get_current_stamp()
        if stamp:
            variants = [v.strip() for v in text.split(",") if v.strip()]
            stamp.placement.auto_detect.name_variants = variants
            stamp.placement.override_x = None
            stamp.placement.override_y = None
            stamp.placement.page_positions.clear()
            self._update_preview_stamp(rescan=True)
            self._save_current_stamp()

    def _on_side_combo_changed(self, idx: int):
        """Handle auto-detect side/position combo change."""
        side = self._side_combo.currentData()
        stamp = self._get_current_stamp()
        if stamp and side:
            stamp.placement.auto_detect.side = side
            stamp.placement.override_x = None
            stamp.placement.override_y = None
            stamp.placement.page_positions.clear()
            self._update_preview_stamp()
            self._save_current_stamp()

    def _on_page_combo_changed(self, idx: int):
        """Handle page selection combo change. Combo is hidden in Manual
        mode now; still fires when templates set the page programmatically.
        """
        page = self._page_combo.currentData()
        stamp = self._get_current_stamp()
        if stamp and page:
            stamp.placement.page = page
            if page == "custom":
                stamp.placement.page_number = self._page_spin.value()
            self._update_preview_stamp()
            self._navigate_preview_to_page(page)
            self._save_current_stamp()

    def _on_page_spin_changed(self, val: int):
        """Handle page number spinbox change."""
        stamp = self._get_current_stamp()
        if stamp:
            stamp.placement.page_number = val
            self._update_preview_stamp()
            # Navigate preview to the custom page
            if hasattr(self, 'pdf_preview') and self.pdf_preview._pdf_doc:
                self.pdf_preview._go_to_page(val - 1)

    def _navigate_preview_to_page(self, page_mode: str):
        """Navigate the PDF preview to match the selected page mode."""
        if not hasattr(self, 'pdf_preview') or not self.pdf_preview._pdf_doc:
            return
        if page_mode == "first":
            self.pdf_preview._go_to_page(0)
        elif page_mode == "last":
            self.pdf_preview._go_to_page(self.pdf_preview._total_pages - 1)
        elif page_mode == "custom":
            pn = self._page_spin.value()
            self.pdf_preview._go_to_page(pn - 1)

    def _is_manual_control(self) -> bool:
        """Return True if Manual approach is active (not Template)."""
        return (hasattr(self, '_approach_seg')
                and self._approach_seg.current_index() == 0)

    def _refresh_rule_combo(self, _tpl_name=""):
        """Refresh the rules combo based on the currently selected template."""
        self.rule_combo.blockSignals(True)
        self.rule_combo.clear()
        _rule_none = tr("rule_none") if tr("rule_none") != "rule_none" else "(No rule)"
        self.rule_combo.addItem(_rule_none)
        # Get template by ID from combo's currentData
        tid = self.template_combo.currentData()
        tpl = self._templates.get(tid) if tid else None
        if tpl and hasattr(tpl, 'rules') and tpl.rules:
            for rule in tpl.rules:
                if isinstance(rule, dict):
                    pattern = rule.get('pattern', '?')
                    enabled = rule.get('enabled', True)
                    label = f"{pattern}" + ("" if enabled else " (disabled)")
                    self.rule_combo.addItem(label, rule)
                elif hasattr(rule, 'pattern'):
                    label = f"{rule.pattern}" + ("" if rule.enabled else " (disabled)")
                    self.rule_combo.addItem(label, rule)
        # Restore last selected rule if available
        if self.settings.last_rule_pattern:
            for i in range(self.rule_combo.count()):
                rd = self.rule_combo.itemData(i)
                pat = rd.get('pattern', '') if isinstance(rd, dict) else getattr(rd, 'pattern', '') if rd else ''
                if pat == self.settings.last_rule_pattern:
                    self.rule_combo.setCurrentIndex(i)
                    break
        self.rule_combo.blockSignals(False)

    def _on_rule_changed(self, index):
        """Handle rule selection change in sign tab."""
        rule_data = self.rule_combo.currentData()
        if rule_data:
            pattern = rule_data.get('pattern', '?') if isinstance(rule_data, dict) else getattr(rule_data, 'pattern', '?')
            log.info(f"Rule selected: {pattern}")
            # Persist last selected rule
            self.settings.last_rule_pattern = pattern
            self.settings.save()

    def _build_templates_menu(self, menu: QMenu):
        """Populate the templates menu with all available templates."""
        menu.clear()
        templates = TemplateRepository.instance().all()

        if not templates:
            act = menu.addAction(tr("template_none"))
            act.setEnabled(False)
        else:
            for tid, tmpl in templates.items():
                label = f"{'▪' if tmpl.builtin else '▸'} {tmpl.name}"
                act = menu.addAction(label)
                act.setToolTip(tmpl.description)
                act.triggered.connect(lambda checked, t=tid: self._use_template(t))

        menu.addSeparator()
        act_save = menu.addAction(f"💾 {tr('template_save_current')}")
        act_save.triggered.connect(self._save_current_as_template)

        act_manage = menu.addAction(f"⚙️ {tr('template_manage')}")
        act_manage.triggered.connect(self._manage_templates)

    def _apply_template(self, template: SigningTemplate, filename: str = "",
                        pdf_path: str = "", auto_sign: bool = False,
                        forced_cond_rule=None):
        """Apply a signing template: set stamp, signing mode, page selection, placement, name_variants, scale.

        Reloads the stamp from disk first so that no residual settings from a
        previous template leak into the current one.  When the template does
        not specify a stamp_name, the placement / scale / page_selection
        settings are applied to whichever stamp is currently selected in
        the combo box.

        If *filename* is provided and the template has conditional_rules,
        the best matching rule's overrides are applied on top of the base
        template settings.  Returns "skip" if the matching conditional rule
        has action == "skip", otherwise returns None.

        If *forced_cond_rule* is provided, skip rule matching and use this
        rule directly for overrides (used by conditional signing flow where
        the rule was already matched during file grouping).

        If *auto_sign* is True, interactive positions (from preview drag)
        are NOT restored — they're irrelevant for background auto-signing.
        """
        # ── Determine which stamp to configure ──
        _target_name = template.stamp_name if template.stamp_name else self.stamp_combo.currentText()

        # ── Resolve conditional rule (if filename given) ──
        cond_rule = None
        if forced_cond_rule is not None:
            # Pre-matched rule from conditional signing flow — use directly
            cond_rule = forced_cond_rule
        elif filename and getattr(template, 'conditional_rules', None):
            from ..core.signing_rules import find_matching_conditional_rule
            cond_rule = find_matching_conditional_rule(
                filename, template.conditional_rules, pdf_path=pdf_path)
            if cond_rule and cond_rule.action == "skip":
                self._log(f"  ⏭ Skip '{filename}' (conditional rule '{cond_rule.pattern}')")
                return "skip"
            # Conditional rule can override stamp_name
            if cond_rule and cond_rule.stamp_name:
                _target_name = cond_rule.stamp_name

        if _target_name and _target_name in self.stamps:
            # ── Reload this stamp from disk to reset any prior template mutations ──
            # Preserve interactive state (from drag/resize in preview) before reload.
            # SKIP interactive state preservation when processing conditional rule
            # groups (forced_cond_rule is set) — each group must get a clean stamp
            # from disk + only its own rule overrides, not residual state from the
            # previous group's condition.
            _skip_interactive_restore = (forced_cond_rule is not None) or auto_sign
            _old_page_positions = {}
            _old_override_x = None
            _old_override_y = None
            _old_scale = None
            _disk_scale = None
            _old_page_sel = None
            _old_selected_pages = None
            if not _skip_interactive_restore and _target_name in self.stamps:
                _old_pp = self.stamps[_target_name].placement
                _old_page_positions = dict(_old_pp.page_positions)
                _old_override_x = _old_pp.override_x
                _old_override_y = _old_pp.override_y
                _old_scale = self.stamps[_target_name].scale
                _old_page_sel = _old_pp.page
                _old_selected_pages = list(_old_pp.selected_pages) if _old_pp.selected_pages else None

            _fresh = self._stamp_repo.fresh()
            if _target_name in _fresh:
                self.stamps[_target_name] = _fresh[_target_name]
                # Re-apply name_variants (disk copies may lack them)
                if self.settings.name_variants:
                    scfg = self.stamps[_target_name]
                    if hasattr(scfg, 'placement') and hasattr(scfg.placement, 'auto_detect'):
                        if not scfg.placement.auto_detect.name_variants:
                            scfg.placement.auto_detect.name_variants = list(self.settings.name_variants)
                # Remember the fresh (disk) scale before template overrides
                _disk_scale = self.stamps[_target_name].scale
                # Restore interactive positions from before reload — but ONLY
                # for manual non-conditional signing (where old preview drag
                # positions are relevant user interactions to preserve).
                if not _skip_interactive_restore:
                    if _old_page_positions:
                        self.stamps[_target_name].placement.page_positions = _old_page_positions
                    if _old_override_x is not None:
                        self.stamps[_target_name].placement.override_x = _old_override_x
                    if _old_override_y is not None:
                        self.stamps[_target_name].placement.override_y = _old_override_y

            if _target_name != self.stamp_combo.currentText():
                # Block signal to prevent _on_stamp_changed() from firing
                # mid-template-apply (before overrides are fully written).
                # The explicit _on_stamp_changed() at the end of this method
                # will refresh preview with the final stamp state.
                self.stamp_combo.blockSignals(True)
                self.stamp_combo.setCurrentText(_target_name)
                self.stamp_combo.blockSignals(False)

            # ── Manual control mode ──
            # When active, the template's placement/pages/scale are applied as
            # a BASE, but then the user's interactive positions from the preview
            # (override_x, override_y, page_positions, scale from drag/resize)
            # OVERRIDE them.  This way the template gives the initial layout
            # and the user's preview adjustments take priority.
            _manual = self._is_manual_control()

            # ── Determine effective placement settings ──
            # Start with base template values, then override with conditional rule
            _use_auto = template.use_auto_detect
            _ad_side = template.auto_detect_side
            _ad_ox = template.auto_detect_offset_x
            _ad_oy = template.auto_detect_offset_y
            _fx_anchor = template.fixed_anchor
            _fx_mx = template.fixed_margin_x
            _fx_my = template.fixed_margin_y
            _scale = template.scale if hasattr(template, 'scale') and template.scale > 0 else None
            _rotation = getattr(template, 'rotation', None)
            _page_sel = template.page_selection if hasattr(template, 'page_selection') else None
            _sel_pages = template.selected_pages if hasattr(template, 'selected_pages') else []
            _text_match_mode = getattr(template, "text_match_mode", "any_full") or "any_full"
            _text_occurrence_mode = getattr(template, "text_occurrence_mode", "best") or "best"
            _variants = []
            if hasattr(template, 'name_variants') and template.name_variants:
                _variants = list(template.name_variants)
            elif self.settings.name_variants:
                _variants = list(self.settings.name_variants)

            # ── Apply conditional rule overrides (non-None values win) ──
            _cond_rule_has_scale = False  # tracks whether scale came from cond rule
            if cond_rule:
                if cond_rule.use_auto_detect is not None:
                    _use_auto = cond_rule.use_auto_detect
                if cond_rule.auto_detect_side is not None:
                    _ad_side = cond_rule.auto_detect_side
                if cond_rule.auto_detect_offset_x is not None:
                    _ad_ox = cond_rule.auto_detect_offset_x
                if cond_rule.auto_detect_offset_y is not None:
                    _ad_oy = cond_rule.auto_detect_offset_y
                if cond_rule.fixed_anchor is not None:
                    _fx_anchor = cond_rule.fixed_anchor
                if cond_rule.fixed_margin_x is not None:
                    _fx_mx = cond_rule.fixed_margin_x
                if cond_rule.fixed_margin_y is not None:
                    _fx_my = cond_rule.fixed_margin_y
                if cond_rule.scale is not None:
                    _scale = cond_rule.scale
                    _cond_rule_has_scale = True
                if cond_rule.page_selection is not None:
                    _page_sel = cond_rule.page_selection
                # PLACEMENT uses ONLY string_variants (text searched inside
                # the PDF to position the stamp next to).
                # name_variants are ONLY for filename matching (selecting
                # which condition applies) — they must NOT be used for
                # placement, otherwise unrelated text like "Proces" from
                # the filename would be found instead of the actual signing
                # target like "Mihai Andrei Popescu".
                if cond_rule.string_variants:
                    _variants = list(cond_rule.string_variants)

            # ── Apply merged settings to stamp config ──
            cfg = self.stamps[_target_name]
            if _use_auto:
                cfg.placement.mode = "auto_detect"
                cfg.placement.auto_detect.side = _ad_side
                cfg.placement.auto_detect.offset_x = _ad_ox
                cfg.placement.auto_detect.offset_y = _ad_oy
                if _variants:
                    cfg.placement.auto_detect.name_variants = _variants
                if not _manual:
                    # CRITICAL: Clear position overrides so auto_detect is not
                    # bypassed by stale drag-and-drop positions from preview.
                    # _calculate_position checks overrides FIRST, and they would
                    # take priority over auto_detect if left in place.
                    cfg.placement.override_x = None
                    cfg.placement.override_y = None
                    cfg.placement.page_positions = {}
            else:
                cfg.placement.mode = "fixed"
                cfg.placement.fixed.anchor = _fx_anchor
                cfg.placement.fixed.margin_x = _fx_mx
                cfg.placement.fixed.margin_y = _fx_my
                if not _manual:
                    # When a conditional rule explicitly overrides placement to fixed,
                    # also clear stale drag positions so the fixed anchor/margins are used.
                    if cond_rule:
                        cfg.placement.override_x = None
                        cfg.placement.override_y = None
                        cfg.placement.page_positions = {}

            if _scale and _scale > 0:
                cfg.scale = _scale
            if _rotation is not None:
                try:
                    cfg.rotation = int(_rotation) % 360
                except (TypeError, ValueError):
                    cfg.rotation = 0
            cfg.placement.text_match_mode = _text_match_mode
            cfg.placement.text_occurrence_mode = _text_occurrence_mode

            if not _skip_interactive_restore and _old_scale is not None and _disk_scale is not None:
                if _cond_rule_has_scale:
                    pass  # conditional rule scale wins — don't override
                elif self._interactive_scale is not None:
                    # User explicitly resized in preview — always honour it
                    cfg.scale = self._interactive_scale
                elif abs(_old_scale - _disk_scale) > 0.01:
                    cfg.scale = _old_scale

            if _page_sel:
                if _page_sel == "manual":
                    # "Manual" = use whatever page the user is viewing in preview
                    if hasattr(self, 'pdf_preview') and self.pdf_preview._pdf_doc:
                        preview_page = self.pdf_preview._page_num + 1  # 1-based
                        cfg.placement.page = "custom_selection"
                        cfg.placement.selected_pages = [preview_page]
                    else:
                        cfg.placement.page = "all"
                else:
                    cfg.placement.page = _page_sel
                    if _page_sel == "custom_selection" and _sel_pages:
                        cfg.placement.selected_pages = list(_sel_pages)
                    elif _page_sel == "custom":
                        _pn = getattr(template, 'page_number', 0)
                        if _pn and _pn > 0:
                            cfg.placement.page_number = _pn
                    # Ensure name_variants are available for text_pages
                    if _page_sel == "text_pages" and _variants:
                        cfg.placement.auto_detect.name_variants = _variants

                # Auto-navigate preview to the template's page
                self._navigate_preview_to_page(_page_sel)
                if _page_sel == "custom":
                    _pn = getattr(template, 'page_number', 0)
                    if _pn and _pn > 0 and hasattr(self, 'pdf_preview') and self.pdf_preview._pdf_doc:
                        self.pdf_preview._go_to_page(_pn - 1)
                elif _page_sel == "custom_selection" and _sel_pages:
                    if hasattr(self, 'pdf_preview') and self.pdf_preview._pdf_doc:
                        self.pdf_preview._go_to_page(_sel_pages[0] - 1)

            # ── Manual control: restore user's interactive positions OVER template ──
            # The template settings above are the base; now the user's preview
            # drag/resize positions override them.  This is the key difference:
            # in manual mode, interactive positions ALWAYS win over template.
            if _manual and not _skip_interactive_restore:
                if _old_override_x is not None:
                    cfg.placement.override_x = _old_override_x
                if _old_override_y is not None:
                    cfg.placement.override_y = _old_override_y
                if _old_page_positions:
                    cfg.placement.page_positions = _old_page_positions
                if _old_scale is not None and abs(_old_scale - (_disk_scale or 0)) > 0.01:
                    cfg.scale = _old_scale
                # In manual mode, use the page the user is viewing in preview
                # instead of template's text_pages (which may match unwanted pages).
                # If user interactively changed page selection (e.g. custom_selection),
                # restore that; otherwise use the current preview page.
                if _old_page_sel == "custom_selection" and _old_selected_pages:
                    cfg.placement.page = "custom_selection"
                    cfg.placement.selected_pages = _old_selected_pages
                elif hasattr(self, 'pdf_preview') and self.pdf_preview._pdf_doc:
                    preview_page = self.pdf_preview._page_num + 1  # 1-based
                    cfg.placement.page = "custom_selection"
                    cfg.placement.selected_pages = [preview_page]
                # Ensure name_variants are populated for auto_detect
                if self.settings.name_variants and not cfg.placement.auto_detect.name_variants:
                    cfg.placement.auto_detect.name_variants = list(self.settings.name_variants)

        # Set signing mode and output dir in GUI — but only for user-facing
        # template application (not during conditional group processing where
        # these widgets should not flicker between groups).
        # In manual control mode, skip signing mode override (user controls it).
        _manual = self._is_manual_control()
        if not _skip_interactive_restore and not _manual:
            self._set_signing_mode_combo_data(template.signing_mode or "auto")
            self._on_signing_mode_changed()
            log.info(f"[SIGNING-MODE] Applied template '{template.name}' "
                     f"signing_mode='{template.signing_mode}' to main page combo")
            # Set output dir from template (always — even if empty, so user
            # sees the template's intended output dir; empty = same as source)
            self.output_edit.setText(template.output_dir or "")

        self._log(tr("template_applied", name=template.name))
        if cond_rule:
            self._log(f"  📋 Conditional rule: '{cond_rule.pattern}'")
            # Debug: log the effective placement for troubleshooting
            if _target_name and _target_name in self.stamps:
                _dbg_cfg = self.stamps[_target_name]
                _dbg_mode = _dbg_cfg.placement.mode
                _dbg_side = _dbg_cfg.placement.auto_detect.side
                _dbg_nv = _dbg_cfg.placement.auto_detect.name_variants
                _dbg_ox = _dbg_cfg.placement.override_x
                _dbg_oy = _dbg_cfg.placement.override_y
                log.info(
                    f"[COND] Effective placement: mode={_dbg_mode}, side={_dbg_side}, "
                    f"name_variants={_dbg_nv[:3] if _dbg_nv else []}, "
                    f"override_xy=({_dbg_ox}, {_dbg_oy}), "
                    f"scale={_dbg_cfg.scale}, rotation={getattr(_dbg_cfg, 'rotation', 0)}"
                )
        self._update_sign_button()

        # Refresh preview with the final stamp state.
        # Call _update_preview_stamp() directly instead of _on_stamp_changed()
        # to avoid side effects (settings.save, multi-sig reset) that are not
        # appropriate during template application.
        if hasattr(self, 'pdf_preview'):
            self._update_preview_stamp(rescan=True)

        return None

    def _open_template_editor(self, template: Optional[SigningTemplate]):
        """Open the full template editor dialog."""
        dlg = TemplateEditorDialog(
            self, template=template,
            available_stamps=list(self.stamps.keys()),
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            saved = dlg.get_template()
            self._template_repo.save(saved)
            # Select the saved template (combo refresh via signal)
            for i in range(self.template_combo.count()):
                if self.template_combo.itemData(i) == saved.id:
                    self.template_combo.setCurrentIndex(i)
                    break
            self._log(tr("template_saved", name=saved.name))

    def _save_current_as_template(self):
        """Save the current configuration as a new template."""
        stamp_name = self.stamp_combo.currentText() or ""
        mode = self.sign_mode_combo.currentData() or "auto"
        output_dir = self.output_edit.text() if hasattr(self, "output_edit") else ""
        current_stamp = self._get_current_stamp()

        tmpl = SigningTemplate(
            stamp_name=stamp_name,
            signing_mode=mode,
            page_selection="all",
            output_dir=output_dir,
            scale=getattr(current_stamp, "scale", 1.0) if current_stamp else 1.0,
            rotation=getattr(current_stamp, "rotation", 0) if current_stamp else 0,
        )
        self._open_template_editor(tmpl)

    def _remove_current_template(self):
        """Remove the currently selected template (user templates only)."""
        idx = self.template_combo.currentIndex()
        if idx < 0:
            return
        tid = self.template_combo.itemData(idx)
        if not tid:
            return

        templates = TemplateRepository.instance().all()
        tmpl = templates.get(tid)
        if tmpl and tmpl.builtin:
            _styled_info(self, tr("template_remove"), tr("template_remove_builtin"))
            return

        if self._styled_confirm(tr("template_remove"),
                                tr("template_remove_confirm", name=self.template_combo.currentText())):
            self._template_repo.delete(tid)
            self._log(f"— {tr('template_removed')}")

    def _manage_templates(self):
        """Open a dialog to manage templates (view, edit, delete)."""
        _c = get_colors(self.settings.theme == "dark")
        templates = TemplateRepository.instance().all()
        dlg = QDialog(self)
        dlg.setWindowTitle(tr("template_dialog_title"))
        dlg.setMinimumWidth(550)
        dlg.setMinimumHeight(400)
        layout = QVBoxLayout(dlg)

        list_widget = QListWidget()
        for tid, tmpl in templates.items():
            prefix = "▪" if tmpl.builtin else "▸"
            item = QListWidgetItem(f"{prefix} {tmpl.name}")
            item.setData(Qt.ItemDataRole.UserRole, tid)
            item.setToolTip(tmpl.description)
            # Show logo if available
            if hasattr(tmpl, 'logo_path') and tmpl.logo_path and os.path.isfile(tmpl.logo_path):
                from PySide6.QtGui import QPixmap
                pix = QPixmap(tmpl.logo_path)
                if not pix.isNull():
                    item.setIcon(QIcon(pix.scaled(
                        24, 24, Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation)))
            list_widget.addItem(item)
        layout.addWidget(list_widget)

        desc_label = QLabel("")
        desc_label.setWordWrap(True)
        desc_label.setTextFormat(Qt.TextFormat.RichText)
        desc_label.setStyleSheet(
            f"color: {_c['text-secondary']}; padding: 8px; background-color: {_c['surface-secondary']}; "
            f"border: 1px solid {_c['border-subtle']}; border-radius: {RADIUS['sm']}px; font-size: 12px;"
        )
        desc_label.setMinimumHeight(90)
        layout.addWidget(desc_label)

        def on_selection():
            item = list_widget.currentItem()
            if item:
                tid = item.data(Qt.ItemDataRole.UserRole)
                if tid in templates:
                    t = templates[tid]
                    # Build detailed info
                    lines = []
                    if t.description:
                        lines.append(f"<i>{t.description}</i>")
                    lines.append("")
                    lines.append(f"<b>{tr('tmpl_info_stamp')}:</b> {t.stamp_name or '\u2014'}")
                    lines.append(f"<b>{tr('tmpl_info_mode')}:</b> {t.signing_mode}")
                    lines.append(f"<b>{tr('tmpl_info_pages')}:</b> {t.page_selection}")
                    # Placement
                    if t.use_auto_detect:
                        placement_str = tr("tmpl_info_auto_detect",
                                           side=t.auto_detect_side,
                                           ox=t.auto_detect_offset_x,
                                           oy=t.auto_detect_offset_y)
                    else:
                        placement_str = tr("tmpl_info_fixed",
                                           anchor=t.fixed_anchor,
                                           mx=t.fixed_margin_x,
                                           my=t.fixed_margin_y)
                    lines.append(f"<b>{tr('tmpl_info_placement')}:</b> {placement_str}")
                    if t.output_dir:
                        lines.append(f"<b>{tr('tmpl_info_output')}:</b> {t.output_dir}")
                    preview_str = tr("tmpl_info_yes") if t.show_preview else tr("tmpl_info_no")
                    lines.append(f"<b>{tr('tmpl_info_preview')}:</b> {preview_str}")
                    desc_label.setText("<br>".join(lines))

        list_widget.currentItemChanged.connect(lambda: on_selection())

        btn_row = QHBoxLayout()

        btn_apply = QPushButton(tr("template_apply"))
        btn_apply.setStyleSheet(
            f"QPushButton {{ background-color: {_c['primary-500']}; color: {_c['text-on-primary']}; "
            f"padding: 4px 10px; border-radius: {RADIUS['sm']}px; }}"
        )
        def do_apply():
            item = list_widget.currentItem()
            if item:
                tid = item.data(Qt.ItemDataRole.UserRole)
                if tid in templates:
                    self._use_template(tid)
                    dlg.accept()
        btn_apply.clicked.connect(do_apply)
        btn_row.addWidget(btn_apply)

        btn_edit = QPushButton(tr("template_edit"))
        btn_edit.setStyleSheet(
            f"QPushButton {{ background-color: {_c['primary-500']}; color: {_c['text-on-primary']}; "
            f"padding: 4px 10px; border-radius: {RADIUS['sm']}px; }}"
            f"QPushButton:hover {{ background-color: {_c['primary-600']}; }}"
        )
        def do_edit():
            item = list_widget.currentItem()
            if not item:
                return
            tid = item.data(Qt.ItemDataRole.UserRole)
            if tid not in templates:
                return
            tmpl = templates[tid]
            if tmpl.builtin:
                tmpl = tmpl.clone()
                tmpl.builtin = False
                tmpl.id = ""
                tmpl.name = tmpl.name + tr("template_copy_suffix")
            self._open_template_editor(tmpl)
            # Refresh list
            dlg.accept()
            self._manage_templates()
        btn_edit.clicked.connect(do_edit)
        btn_row.addWidget(btn_edit)

        btn_delete = QPushButton("— " + tr("template_remove"))
        btn_delete.setStyleSheet(
            f"QPushButton {{ background-color: {_c['error-500']}; color: {_c['text-on-primary']}; "
            f"padding: 4px 10px; border-radius: {RADIUS['sm']}px; }}"
            f"QPushButton:hover {{ background-color: {_c['error-600']}; }}"
        )
        def do_delete():
            item = list_widget.currentItem()
            if not item:
                return
            tid = item.data(Qt.ItemDataRole.UserRole)
            if tid in templates and templates[tid].builtin:
                _styled_warning(dlg, tr("info"), tr("template_builtin_no_delete"))
                return
            if tid in templates:
                if _styled_question(dlg, tr("template_dialog_title"), tr("template_confirm_delete", name=templates[tid].name)):
                    self._template_repo.delete(tid)
                    list_widget.takeItem(list_widget.row(item))
                    self._log(tr("template_deleted", name=templates[tid].name))
        btn_delete.clicked.connect(do_delete)
        btn_row.addWidget(btn_delete)

        btn_row.addStretch()

        btn_close = QPushButton(tr("btn_close"))
        btn_close.setStyleSheet(
            f"QPushButton {{ background-color: {_c['primary-500']}; color: {_c['text-on-primary']}; "
            f"padding: 4px 10px; border-radius: {RADIUS['sm']}px; }}"
            f"QPushButton:hover {{ background-color: {_c['primary-600']}; }}"
        )
        btn_close.clicked.connect(dlg.accept)
        btn_row.addWidget(btn_close)
        layout.addLayout(btn_row)

        dlg.exec()

    # ── Signing History (F6) ──────────────────────────────────────────────

    def _init_history_db(self):
        """Initialize the history database."""
        try:
            from ..core.history import HistoryDB
            from ..core.config import get_app_dir
            db_path = get_app_dir() / "history.db"
            self._history_db = HistoryDB(db_path)
            self._history_db.open()
        except Exception as e:
            log.warning(f"Could not init history DB: {e}")

    def _save_to_history(self, results: list):
        """Save signing results to the history database."""
        if not self._history_db:
            return
        try:
            from ..core.history import HistoryEntry, compute_file_sha256
            from datetime import datetime
            stamp_name = ""
            if hasattr(self, 'stamp_combo'):
                stamp_name = self.stamp_combo.currentText() or ""

            for r in results:
                status = "success" if r.success else ("skipped" if r.name_skipped else "error")
                sha = ""
                if r.success and r.output_path and os.path.isfile(r.output_path):
                    sha = compute_file_sha256(r.output_path)
                entry = HistoryEntry(
                    timestamp=datetime.now().isoformat(),
                    source_file=r.filename,
                    output_file=r.output_path or "",
                    template_name=stamp_name,
                    signer_cn=getattr(r, "signer_label", "") or r.sig_name or "",
                    status=status,
                    error_msg=r.error or getattr(r, 'skip_reason', None) or "",
                    sha256=sha,
                    verify_ok=1 if r.verify_ok else (0 if r.verify_ok is False else None),
                )
                self._history_db.add_entry(entry)

            # Refresh history panel
            self._refresh_history_list()
        except Exception as e:
            log.warning(f"Could not save to history: {e}")

    def _on_history_filter_seg_changed(self, index):
        """Handle SegmentedControl filter change for history tab."""
        # Map segmented indices: 0=Today, 1=This Week, 2=This Month, 3=All Time
        # to hidden combo indices: 0=Today, 1=Week, 2=All
        combo_map = {0: 0, 1: 1, 2: 1, 3: 2}
        if hasattr(self, 'history_filter'):
            self.history_filter.setCurrentIndex(combo_map.get(index, 2))
        # Store the seg index for month filtering
        self._hist_filter_seg_idx = index
        self._refresh_history_list()

    def _on_history_table_double_click(self, row, column):
        """Open file when double-clicking a history table row."""
        if not hasattr(self, 'history_table'):
            return
        item = self.history_table.item(row, 0)
        if item:
            output_file = item.data(Qt.ItemDataRole.UserRole)
            if output_file and os.path.isfile(output_file):
                import subprocess, platform
                try:
                    if platform.system() == "Darwin":
                        subprocess.Popen(["open", output_file])
                    elif platform.system() == "Windows":
                        os.startfile(output_file)
                    else:
                        subprocess.Popen(["xdg-open", output_file])
                except Exception as ex:
                    log.warning(f"Could not open file: {ex}")

    def _open_history_file(self, output_file):
        """Open a file from history."""
        if output_file and os.path.isfile(output_file):
            import subprocess, platform
            try:
                if platform.system() == "Darwin":
                    subprocess.Popen(["open", output_file])
                elif platform.system() == "Windows":
                    os.startfile(output_file)
                else:
                    subprocess.Popen(["xdg-open", output_file])
            except Exception as ex:
                log.warning(f"Could not open file: {ex}")

    def _refresh_history_list(self):
        """Refresh the history table (and legacy list) with current filter/search."""
        if not self._history_db:
            return
        try:
            # Get filter
            days = None
            seg_idx = getattr(self, '_hist_filter_seg_idx', 1)
            if seg_idx == 0:
                days = 0  # today
            elif seg_idx == 1:
                days = 7  # week
            elif seg_idx == 2:
                days = 30  # month
            # seg_idx == 3 → all (None)

            search = ""
            if hasattr(self, 'history_search'):
                search = self.history_search.text().strip()

            entries = self._history_db.query(days=days, search=search, limit=200)

            # Populate table
            if hasattr(self, 'history_table'):
                c = get_colors(self.settings.theme == "dark")
                self.history_table.setRowCount(0)
                self.history_table.setRowCount(len(entries))

                for row_idx, e in enumerate(entries):
                    # File name
                    fname = os.path.basename(e.source_file) if e.source_file else ""
                    file_item = QTableWidgetItem(fname)
                    file_item.setData(Qt.ItemDataRole.UserRole, e.output_file)
                    file_item.setToolTip(e.output_file or "")
                    font = file_item.font()
                    font.setWeight(QFont.Weight.Medium)
                    file_item.setFont(font)
                    self.history_table.setItem(row_idx, 0, file_item)

                    # Status chip
                    status_text = "Signed" if e.status == "success" else ("Skipped" if e.status == "skipped" else "Failed")
                    status_item = QTableWidgetItem(status_text)
                    if e.status == "success":
                        status_item.setForeground(QColor(c['success-500']))
                    elif e.status == "error":
                        status_item.setForeground(QColor(c['error-500']))
                    else:
                        status_item.setForeground(QColor(c['warning-500']))
                    self.history_table.setItem(row_idx, 1, status_item)

                    # Template
                    tpl_item = QTableWidgetItem(e.template_name or "")
                    self.history_table.setItem(row_idx, 2, tpl_item)

                    # PDF signature field/count (not signing mode).
                    mode_text = self._history_signature_display(e.signer_cn or "")
                    mode_item = QTableWidgetItem(mode_text)
                    self.history_table.setItem(row_idx, 3, mode_item)

                    # Date
                    ts = e.timestamp[:16].replace("T", " ") if e.timestamp else ""
                    date_item = QTableWidgetItem(ts)
                    date_item.setForeground(QColor(c['text-secondary']))
                    dfont = date_item.font()
                    dfont.setPointSize(11)
                    date_item.setFont(dfont)
                    self.history_table.setItem(row_idx, 4, date_item)

                    # Open button column
                    open_item = QTableWidgetItem("\U0001f4c2")
                    open_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    self.history_table.setItem(row_idx, 5, open_item)

            # Also populate legacy list for backward compatibility
            if hasattr(self, 'history_list'):
                self.history_list.clear()
                for e in entries:
                    icon = "\u2705" if e.status == "success" else ("\u26a0\ufe0f" if e.status == "skipped" else "\u274c")
                    ts_short = e.timestamp[:16].replace("T", " ") if e.timestamp else ""
                    label = f"{icon} {e.source_file} \u2014 {ts_short}"
                    item = QListWidgetItem(label)
                    item.setData(Qt.ItemDataRole.UserRole, e.output_file)
                    self.history_list.addItem(item)

        except Exception as e:
            log.warning(f"Could not refresh history: {e}")

    @staticmethod
    def _history_signature_display(raw: str) -> str:
        text = str(raw or "").strip()
        if text.startswith("Sig_") and text[4:].isdigit():
            return f"Signature {text[4:]}"
        return text

    def _on_history_double_click(self, item: QListWidgetItem):
        """Open the signed PDF when double-clicking a history entry (legacy list)."""
        if item is None:
            return
        output_file = item.data(Qt.ItemDataRole.UserRole)
        self._open_history_file(output_file)

    def _export_history_csv(self):
        """Export signing history to CSV."""
        if not self._history_db:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export CSV", "signing_history.csv", "CSV (*.csv)"
        )
        if path:
            if self._history_db.export_csv(path):
                self._log(tr("history_exported", path=path))

    # ── Watch Folder ─────────────────────────────────────────────────────

    def _restore_watch_folders(self):
        """Restore previously saved watch folders on startup."""
        from ..core.config import WatchFolderConfig
        saved = getattr(self.settings, 'watch_folders', [])
        if not saved:
            return
        for item in saved:
            if isinstance(item, WatchFolderConfig):
                config = item
            elif isinstance(item, str):
                config = WatchFolderConfig(folder_path=item)
            elif isinstance(item, dict):
                config = WatchFolderConfig.from_dict(item)
            else:
                continue
            if not config.folder_path:
                continue
            # A folder on a drive that is not connected yet stays on the list
            # and is picked up when the drive comes back.
            self._start_watching_folder(config.folder_path, config, persist=False)

    def _add_watch_folder(self):
        """Add a new folder to watch list, with configuration dialog."""
        from ..core.config import WatchFolderConfig
        folder = QFileDialog.getExistingDirectory(
            self,
            tr("dialog_watch_folder"),
        )
        if not folder:
            return
        folder = normalise_folder(folder)
        if folder in self._watch_folders:
            self._log(tr("watch_already", path=folder))
            return

        # Show config dialog
        config = WatchFolderConfig(folder_path=folder)
        dlg = WatchFolderConfigDialog(config, self._templates, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            config = dlg.get_config()
        self._start_watching_folder(folder, config)

    def _start_watching_folder(self, folder: str, config=None, persist: bool = True):
        """Start monitoring a single folder with optional config."""
        from ..core.config import WatchFolderConfig

        folder = normalise_folder(folder)
        if config is None:
            config = WatchFolderConfig(folder_path=folder)
        config.folder_path = folder

        # QFileSystemWatcher for instant notification
        if not self._watcher:
            self._watcher = QFileSystemWatcher(self)
            self._watcher.directoryChanged.connect(self._on_watch_dir_changed)

        if folder not in self._watch_folders:
            self._watch_folders.append(folder)
        self._watch_folder_configs[folder] = config
        self._apply_watch_config(config)
        self._update_watched_folders_menu()
        if persist:
            self.settings.watch_folders = list(self._watch_folder_configs.values())
            self.settings.save()

        # Start polling timer as fallback (QFileSystemWatcher misses events on some OS)
        if not hasattr(self, "_watch_poll_timer") or self._watch_poll_timer is None:
            from PySide6.QtCore import QTimer
            self._watch_poll_timer = QTimer(self)
            self._watch_poll_timer.timeout.connect(self._poll_watch_folders)
            self._watch_poll_timer.start(2000)  # poll every 2 seconds

        self._log(f"\U0001f441 Watching folder: {folder}")

    def _apply_watch_config(self, config):
        """Subscribe to the folder and leave out the files that are already there."""
        if os.path.isdir(config.folder_path):
            self._watcher.addPath(config.folder_path)
            if config.recursive:
                for dirpath, dirnames, _filenames in os.walk(config.folder_path):
                    for d in dirnames:
                        self._watcher.addPath(os.path.join(dirpath, d))
        for path in scan_folder(config):
            self._watch_tracker.mark_done(path)

    def _stop_watching(self, _checked: bool = False, *, persist: bool = True):
        """Stop monitoring all folders.

        With ``persist=False`` (program exit) the saved list is kept, so the
        same folders are watched again at the next start.
        """
        if self._watcher:
            try:
                self._watcher.directoryChanged.disconnect()
            except Exception:
                pass
            self._watcher.deleteLater()
            self._watcher = None
        if hasattr(self, "_watch_poll_timer") and self._watch_poll_timer:
            self._watch_poll_timer.stop()
            self._watch_poll_timer.deleteLater()
            self._watch_poll_timer = None
        self._watch_folders.clear()
        self._watch_folder_configs.clear()
        self._watch_tracker.clear()
        self._auto_sign_queue.clear()
        self._auto_sign_waiting_for.clear()
        if not persist:
            return
        self._update_watched_folders_menu()
        self.settings.watch_folders = []
        self.settings.save()
        self._log("\U0001f441 Folder watching stopped")

    def _update_watched_folders_menu(self):
        """Update the watched folders submenu in Tools."""
        if not hasattr(self, '_watched_folders_menu'):
            return
        self._watched_folders_menu.clear()
        if self._watch_folders:
            for f in self._watch_folders:
                self._watched_folders_menu.addAction(f)
        else:
            self._watched_folders_menu.addAction(
                tr("menu_no_folders")
            )

    def _on_watch_folder_clicked(self, item: QListWidgetItem):
        """Double-click on watched folder → open config dialog to view/edit settings."""
        from ..core.config import WatchFolderConfig
        folder = item.data(Qt.ItemDataRole.UserRole)
        if not folder or not os.path.isdir(folder):
            return
        config = self._watch_folder_configs.get(folder, WatchFolderConfig(folder_path=folder))
        dlg = WatchFolderConfigDialog(config, self._templates, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            new_config = dlg.get_config()
            new_config.folder_path = folder
            self._watch_folder_configs[folder] = new_config
            # Files that only now match (subfolders, other patterns) were there
            # before the change, so they are not new.
            if self._watcher:
                self._apply_watch_config(new_config)
            # Persist
            self.settings.watch_folders = list(self._watch_folder_configs.values())
            self.settings.save()
            self._update_watched_folders_menu()
            self._log(f"\u2699\ufe0f Watched folder updated: {os.path.basename(folder)}")

    def _poll_watch_folders(self):
        """Polling fallback: scan all watched folders for new files."""
        for config in list(self._watch_folder_configs.values()):
            self._check_watched_folder(config)
        # Retry what waits for a token, a certificate or a free moment.
        self._process_auto_sign_queue()

    def _on_watch_dir_changed(self, path: str):
        """Called when a watched directory or one of its subfolders changes."""
        config = config_for_path(path, self._watch_folder_configs.values())
        if config:
            self._check_watched_folder(config)

    def _check_watched_folder(self, config):
        """Hand over the new files of one folder.

        Nothing is looked at while a run is writing files, because its results
        are recorded as "ours" only when each file is finished.
        """
        if self._signing_in_progress or self._auto_sign_active:
            return
        new_files = self._watch_tracker.new_files(config)
        if new_files:
            self._process_new_watched_files(new_files)

    def _get_user_identifiers(self) -> list:
        """Collect user identity strings for matching against existing signatures.

        Returns list of names (display_name, first+last name variants, name_variants)
        that can be compared against signer_name / cert CN in existing PDF signatures.
        """
        ids = []
        try:
            p = load_profile()
            if p:
                dn = p.display_name
                if dn:
                    ids.append(dn)
                    # Also add reversed order (e.g. "Popescu Ion" ↔ "Ion Popescu")
                    if p.first_name and p.last_name:
                        ids.append(f"{p.first_name} {p.last_name}")
                        ids.append(f"{p.last_name} {p.first_name}")
                if p.name_variants:
                    ids.extend(v for v in p.name_variants if v.strip())
        except Exception:
            pass
        # Also check settings.name_variants (legacy)
        if hasattr(self, 'settings') and self.settings.name_variants:
            ids.extend(v for v in self.settings.name_variants if v.strip())
        return ids

    def _process_new_watched_files(self, paths: List[str]):
        """Queue files from auto-sign folders; list the others for the user.

        PDFs already signed by the current user are skipped for auto_sign.
        """
        added_manual = []
        user_ids = self._get_user_identifiers()

        for filepath in paths:
            if self._watch_tracker.is_done(filepath):
                continue
            self._watch_tracker.mark_done(filepath)
            basename = os.path.basename(filepath)
            ext = os.path.splitext(basename)[1].lower()
            type_label = "PDF" if ext == ".pdf" else ext.upper().strip(".")
            # The most specific folder decides, also for files in subfolders.
            cfg = config_for_path(filepath, self._watch_folder_configs.values())
            if cfg and cfg.auto_sign and ext == ".pdf" and user_ids:
                # Other people's signatures are fine (counter-signing).
                try:
                    from ..core.sig_verifier import is_signed_by_user
                    if is_signed_by_user(filepath, user_ids):
                        self._log(f"  \u23ed Skipped '{basename}' (already signed by you)")
                        continue
                except Exception as e:
                    log.debug(f"Signature check failed for {basename}: {e}")

            self._log(f"\U0001f441 New file detected ({type_label}): {basename}")
            if cfg and cfg.auto_sign:
                # A replaced file that was still waiting is queued once.
                self._auto_sign_queue = [
                    item for item in self._auto_sign_queue if item[0] != filepath]
                self._auto_sign_queue.append(
                    (filepath, cfg, self._auto_sign_template_id(filepath, cfg)))
            else:
                added_manual.append(filepath)

        if added_manual:
            self.file_list.add_files(added_manual)
            if self.file_list.count() > 0:
                self.file_list.setCurrentRow(self.file_list.count() - len(added_manual))
        self._process_auto_sign_queue()

    def _auto_sign_template_id(self, path: str, cfg) -> str:
        """Template for one file: a filename rule, the folder's, the active one."""
        try:
            from ..core.signing_rules import find_matching_template
            matched = find_matching_template(
                os.path.basename(path), self._templates, pdf_path=path)
            if matched and matched in self._templates:
                return matched
        except Exception as e:
            log.debug(f"Rule matching error: {e}")
        if cfg.template_id:
            return cfg.template_id
        if not self._is_manual_control():
            return self.template_combo.currentData() or ""
        return ""

    def _auto_sign_signer(self, template, stamp):
        """How to sign without asking: (mode, p12 path, password, what is missing)."""
        mode = (
            (template.signing_mode if template else self._get_current_signing_mode())
            or "auto"
        )
        if mode not in {"auto", "pkcs11", "p12", "visual_only"}:
            mode = "auto"
        p12_path = self.p12_edit.text().strip() if hasattr(self, 'p12_edit') else ""
        if mode == "visual_only" or not getattr(stamp, "sign_digitally", True):
            return "visual_only", p12_path, "", ""
        has_token = bool(getattr(self.pkcs11, "is_connected", False))
        has_p12 = bool(p12_path) and os.path.isfile(p12_path)
        if mode == "auto":
            mode = self._auto_select_signing_source(has_token, has_p12)
            if not mode:
                return "", p12_path, "", "connect the token or choose a certificate file"
        if mode == "pkcs11":
            return mode, p12_path, "", "" if has_token else "connect the token"
        if not has_p12:
            return mode, p12_path, "", "choose a certificate file"
        try:
            password = self._known_p12_passphrase(p12_path)
        except OSError as e:
            return mode, p12_path, "", f"the certificate file cannot be read ({e})"
        if password is None:
            return mode, p12_path, "", (
                "the certificate password is needed; sign one document by hand "
                "and tick \u201cRemember password\u201d"
            )
        return mode, p12_path, password, ""

    def _process_auto_sign_queue(self):
        """Sign waiting files from auto-sign folders, one folder and template at a time.

        When a template has conditional_rules, files are evaluated per-filename
        and grouped by matching conditional rule.  Each group gets its own
        stamp config / placement before being dispatched to the signing engine.
        Files matching a "skip" rule are silently skipped.
        """
        if not self._auto_sign_queue or self._auto_sign_active or self._signing_in_progress:
            return
        if self.worker and self.worker.isRunning():
            return

        groups: Dict[tuple, list] = {}
        for item in self._auto_sign_queue:
            groups.setdefault((item[1].folder_path, item[2]), []).append(item)

        for key, batch in groups.items():
            first_cfg, template_id = batch[0][1], key[1]

            def take_batch():
                self._auto_sign_waiting_for.pop(key, None)
                self._auto_sign_queue = [i for i in self._auto_sign_queue if i not in batch]

            template = self._templates.get(template_id) if template_id else None
            if template_id and template is None:
                take_batch()
                self._hand_over_to_user(
                    batch, f"template \u201c{template_id}\u201d no longer exists")
                continue
            if template:
                stamp = self._build_template_stamp(template, auto_sign=True)
            else:
                current = self._get_current_stamp()
                stamp = current.clone() if current else None
            if not stamp:
                take_batch()
                self._hand_over_to_user(batch, "no stamp is selected")
                continue

            # Never fall back to a stamp without a signature when nobody is
            # watching. Look again only after something relevant changed.
            state = (
                self._get_current_signing_mode(),
                bool(getattr(self.pkcs11, "is_connected", False)),
                self.p12_edit.text().strip() if hasattr(self, 'p12_edit') else "",
                bool(self._p12_passphrase_cache),
                getattr(template, "signing_mode", ""),
            )
            if self._auto_sign_waiting_for.get(key) == state:
                continue
            _mode, _p12, _password, missing = self._auto_sign_signer(template, stamp)
            if missing:
                self._auto_sign_waiting_for[key] = state
                message = f"{len(batch)} file(s) wait to be signed: {missing}."
                self._log(f"\u23f8 Automatic signing paused. {message}")
                if getattr(self, "_tray", None):
                    self._tray.showMessage(
                        "SignPDF", message, QSystemTrayIcon.MessageIcon.Warning, 8000)
                continue
            take_batch()
            self._run_auto_sign_batch(batch, stamp, template)
            return

    def _run_auto_sign_batch(self, batch: list, stamp, template):
        """Sign files that share a watched folder and a template."""
        first_cfg = batch[0][1]
        self._auto_sign_active = True
        self._log(tr("log_auto_sign_start", count=len(batch),
                     folder=os.path.basename(first_cfg.folder_path)))
        if template:
            self._log(f"\U0001f4cb Template: '{template.name}'")

        if template is not None and getattr(template, 'conditional_rules', None):
            self._process_auto_sign_conditional(batch, template, first_cfg)
            return
        if not self._start_auto_sign_worker(
            batch, stamp, template, self._on_auto_sign_finished,
        ):
            self._finish_auto_sign()

    def _hand_over_to_user(self, items: list, reason: str):
        """Automatic signing is not possible: put the files on the list instead."""
        self._log(f"\u26a0\ufe0f {len(items)} file(s) not signed automatically: {reason}.")
        self.file_list.add_files([item[0] for item in items])

    def _start_auto_sign_worker(self, items: list, stamp, template, on_finished) -> bool:
        """Start signing *items*; False when it could not start."""
        from ..core.config import get_assets_dir
        from ..core.signer import SigningEngine
        from ..core.stamp.model import DocumentConfig, SigningConfig, DocumentStampEntry

        first_cfg = items[0][1]
        pdf_paths = [item[0] for item in items]
        mode, p12_path, p12_passphrase, missing = self._auto_sign_signer(template, stamp)
        if missing:
            # The token was removed between two groups: keep the files waiting.
            self._auto_sign_queue.extend(items)
            return False
        if not self._confirm_qualified_signing_preflight(mode, mode, p12_path):
            self._hand_over_to_user(items, "the signing policy does not allow it")
            return False

        stamp_entries = [DocumentStampEntry(order=0, enabled=True, stamp_config=stamp.clone())]
        self._active_signing_stamp = stamp_entries[0].stamp_config.clone()
        doc_config = DocumentConfig(
            stamps=stamp_entries,
            signing=SigningConfig(
                reason=self.settings.reason,
                location=self.settings.location,
                mode=mode,
                p12_path=p12_path,
                enable_ltv=self._effective_ltv_enabled_for_mode(mode),
                require_tsa=self._require_tsa_for_mode(mode),
                pades_profile=self._pades_profile(),
                existing_field_name=self._xfa_field_for_paths_auto(pdf_paths),
                extra_variables=self._build_extra_variables(),
            ),
        )
        engine = SigningEngine(
            pkcs11=self.pkcs11,
            tsa_url=self.settings.tsa_url,
            tsa_urls=self.settings.tsa_urls,
            assets_dir=get_assets_dir(),
            p12_path=p12_path,
            p12_passphrase=p12_passphrase,
        )
        # An empty output folder means "next to each source file", which also
        # keeps the structure of subfolders.
        self.worker = SigningWorker(engine, pdf_paths, first_cfg.output_dir or "", doc_config)
        self.worker.progress.connect(self._on_worker_progress)
        self.worker.progress_detail.connect(self._on_progress_detail)
        self.worker.file_done.connect(self._on_worker_file_done)
        self.worker.finished_all.connect(on_finished)
        self.worker.error.connect(self._on_auto_sign_error)
        self.worker.name_not_found.connect(self._on_auto_sign_name_not_found)
        self.worker.name_found_confirm.connect(self._on_auto_sign_name_found_confirm)
        self.worker.start()
        return True

    def _process_auto_sign_conditional(self, batch, template, first_cfg):
        """Process auto-sign batch with per-file conditional rules.

        Each file is evaluated against the template's conditional_rules.
        Files are grouped by matching rule ID (same placement/stamp).
        Skip-action files are reported as skipped results and excluded
        from signing work.
        Each group is then signed as a sub-batch with its own stamp config.
        """
        from ..core.signing_rules import find_matching_conditional_rule

        # ── Group files by conditional rule ──
        # Key: rule_id (or "__default__" for unmatched files)
        groups: dict = {}   # rule_id → {"rule": ConditionalRule|None, "paths": [str]}
        skipped_results = []

        for item in batch:
            fp = item[0]
            filename = os.path.basename(fp)
            cond = find_matching_conditional_rule(filename, template.conditional_rules, pdf_path=fp)
            if cond and cond.action == "skip":
                skipped_results.append(self._conditional_skip_result(fp, cond))
                continue
            key = cond.id if cond else "__default__"
            if key not in groups:
                groups[key] = {"rule": cond, "paths": []}
            groups[key]["paths"].append(item)

        if skipped_results:
            self._log(f"  ⏭ Skipped {len(skipped_results)} file(s) by conditional rules:")
            for result in skipped_results[:5]:
                self._log(f"     - {result.filename}: {result.skip_reason}")
            if len(skipped_results) > 5:
                self._log("     ...")

        if not groups:
            self._log("  ℹ All files skipped by conditional rules.")
            self._on_auto_sign_finished(skipped_results)
            return

        # ── Process each group sequentially via a queue ──
        self._cond_sign_queue = list(groups.values())
        self._cond_sign_template = template
        self._cond_sign_cfg = first_cfg
        self._cond_sign_all_results = list(skipped_results)
        self._process_next_cond_group()

    def _process_next_cond_group(self):
        """Process the next conditional rule group from _cond_sign_queue."""
        if not self._cond_sign_queue:
            # All groups processed — finalize
            self._on_auto_sign_finished(self._cond_sign_all_results)
            return

        group = self._cond_sign_queue.pop(0)
        cond_rule = group["rule"]
        items = group["paths"]
        template = self._cond_sign_template

        # Build template + conditional override as a temporary stamp.
        stamp = self._build_template_stamp(template, auto_sign=True,
                                           forced_cond_rule=cond_rule)
        if not stamp:
            self._log(f"  ⚠ No stamp for group (rule: {cond_rule.pattern if cond_rule else 'default'})")
            self._process_next_cond_group()
            return

        if cond_rule:
            self._log(f"  📋 Signing {len(items)} file(s) with rule '{cond_rule.pattern}'")
        else:
            self._log(f"  📋 Signing {len(items)} file(s) with base template settings")

        if not self._start_auto_sign_worker(
            items, stamp, template, self._on_cond_group_finished,
        ):
            self._process_next_cond_group()

    def _on_cond_group_finished(self, results: list):
        """One conditional group done — collect results and process next."""
        self._cond_sign_all_results.extend(results)
        if self.worker:
            self.worker.wait()
            self.worker.deleteLater()
            self.worker = None
        # Reset remembered decisions between conditional groups
        # (consistent with _on_manual_cond_group_finished).
        self._nnf_remembered_action = None
        self._nnf_remembered_x = None
        self._nnf_remembered_y = None
        self._confirm_remembered_action = None
        self._confirm_remembered_x = None
        self._confirm_remembered_y = None
        # Process next group
        from PySide6.QtCore import QTimer
        QTimer.singleShot(200, self._process_next_cond_group)

    def _on_auto_sign_finished(self, results: list):
        """Handle auto-sign batch completion."""
        success = sum(1 for r in results if r.success)
        failed = sum(1 for r in results if not r.success and not r.name_skipped)
        skipped = [r for r in results if r.name_skipped]
        self._log(tr("log_auto_sign_done", success=success, failed=failed))
        if skipped:
            self._log(tr("log_skipped_files_header"))
            for r in skipped:
                reason = getattr(r, 'skip_reason', None) or r.error or tr("skip_reason_name_not_found")
                self._log(f"  - {r.filename}: {reason}")

        # F6: Save to history
        self._save_to_history(results)
        self._finish_auto_sign()

    def _finish_auto_sign(self):
        """Back to idle, then continue with whatever is still waiting."""
        self._auto_sign_active = False
        self._active_signing_stamp = None
        if self.worker:
            self.worker.wait()
            self.worker.deleteLater()
            self.worker = None
        if self._auto_sign_queue:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(500, self._process_auto_sign_queue)

    def _on_auto_sign_name_not_found(
        self,
        pdf_path: str,
        filename: str,
        stamp_name: str,
        page_num: int,
        total_pages: int,
        variants_csv: str,
    ):
        """Auto-sign NNF handler: automatically skip file (no user interaction)."""
        self._log(f"  ⏭ Auto-skip '{filename}' p.{page_num} (name not found, auto-sign mode)")
        if self.worker:
            self.worker.provide_decision("skip_file")

    def _on_auto_sign_name_found_confirm(
        self,
        pdf_path: str,
        filename: str,
        stamp_name: str,
        page_num: int,
        total_pages: int,
        x: float,
        y: float,
        variant: str,
        count: int,
    ):
        """Auto-sign confirm handler: automatically accept pre-calculated position."""
        self._log(
            f"  ✅ Auto-confirm '{filename}' p.{page_num} — {count} occurrences, "
            f"using best position ({x:.1f}, {y:.1f})"
        )
        if self.worker:
            self.worker.provide_decision("place_custom", custom_x=x, custom_y=y)

    def _on_auto_sign_error(self, msg: str):
        """Handle auto-sign error."""
        self._log(tr("log_fatal_error", msg=msg))
        self._cond_sign_queue = []
        self._finish_auto_sign()

    # ── Close ────────────────────────────────────────────────────────────

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            if not _styled_question(self, tr("confirm_title"), tr("signing_in_progress_close")):
                event.ignore()
                return
            self.worker.cancel()
            if not self.worker.wait(10000):
                # The worker did not stop in time (e.g. a large XFA/TSA sign).
                # Never deleteLater() a still-running QThread — that crashes with
                # "QThread: Destroyed while thread is still running". Keep the
                # reference intact and abort the close; the user can retry once
                # signing finishes.
                log.warning("Signing worker still running on close; aborting close")
                event.ignore()
                return
            self.worker.deleteLater()
            self.worker = None

        # Minimize to tray only when the user asked for it. Doing this
        # unconditionally left invisible SignPDF processes behind after every
        # close: the window was gone, the tray icon sat in the overflow area,
        # and the next launch just added another process on top.
        if (
            getattr(self.settings, 'close_to_tray', False)
            and getattr(self, '_tray', None)
            and not self._force_quit
        ):
            event.ignore()
            self.hide()
            self._tray.showMessage(
                "SignPDF",
                tr("tray_minimized"),
                QSystemTrayIcon.MessageIcon.Information,
                2000,
            )
            return

        self.pkcs11.close_session()
        self._stop_watching(persist=False)
        if self._history_db:
            self._history_db.close()
        self.settings.save()
        if hasattr(self, '_tray') and self._tray:
            self._tray.hide()
        event.accept()
