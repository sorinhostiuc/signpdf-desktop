#!/usr/bin/env python3
"""
SignPDF — Entry Point
Cross-platform PDF signing application with visual stamp designer.
"""
import sys
import os
import logging

# Setup structured logging
from src.core.log_config import setup_logging, log_session_info

log = logging.getLogger(__name__)


def main():
    # Ensure the package is importable when running directly
    src_dir = os.path.dirname(os.path.abspath(__file__))
    parent = os.path.dirname(src_dir)
    if parent not in sys.path:
        sys.path.insert(0, parent)

    # Initialize logging (console + file)
    signpdf_log = setup_logging(
        console_level="INFO",
        file_level="DEBUG",
        log_to_file=True,
    )
    log_session_info(signpdf_log)

    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QFont, QFontDatabase

    from src.gui.main_window import MainWindow
    from src.gui.app_icon import apply_application_icon
    from src.core.config import AppSettings, get_app_dir, get_assets_dir
    from src.gui.opened_files import OpenedFiles as _OpenedFiles
    from src.version import __version__

    # Ensure config directory exists
    get_app_dir().mkdir(parents=True, exist_ok=True)

    # ── CA trust store: verify chain + auto-update at every startup ─────────
    # Copy any bundled qualified-CA roots (DigiSign / certSIGN / certDigital /
    # STS) missing from ~/.signpdf/ca_certs/, then confirm they actually load.
    # This is what makes qualified Romanian signatures validate as TRUSTED in
    # the packaged app (no network access required).
    try:
        from src.core.ca_chain import ensure_ca_trust_store
        _ca = ensure_ca_trust_store()
        if _ca.get("copied"):
            log.info("CA trust store auto-updated: %d root(s) added to %s",
                     _ca["copied"], _ca.get("user_dir", ""))

        from src.core.sig_verifier import _load_system_trust_roots
        _roots = _load_system_trust_roots()
        _ro_markers = ("DigiSign", "certSIGN", "CERTSIGN", "Trans Sped",
                       "STS ", "cert digital", "certDigital")
        _ro = sum(
            1 for r in _roots
            if any(m.lower() in r.subject.human_friendly.lower() for m in _ro_markers)
        )
        log.info("CA trust store verified: %d roots loaded (%d Romanian qualified CA)",
                 len(_roots), _ro)
        if _ro == 0:
            log.warning("No Romanian qualified-CA roots loaded — qualified "
                        "signatures may show as untrusted")
    except Exception as _ca_err:
        log.warning("CA trust store startup check failed: %s", _ca_err)

    app = QApplication(sys.argv)
    app.setApplicationName("SignPDF")
    app.setOrganizationName("SignPDF")
    app.setOrganizationDomain("signpdf.app")
    app.setApplicationVersion(__version__)

    # macOS announces documents opened from Finder with an event, which can
    # arrive before the window exists.
    opened_files = _OpenedFiles(app)
    app.installEventFilter(opened_files)

    settings = AppSettings.load()
    apply_application_icon(app, settings=settings)

    # ── Load bundled Inter font ──────────────────────────────────────────
    inter_font_path = os.path.join(
        get_assets_dir(), "fonts", "Inter-Variable.ttf"
    )
    _font_id = -1
    if os.path.isfile(inter_font_path):
        _font_id = QFontDatabase.addApplicationFont(inter_font_path)
        if _font_id >= 0:
            families = QFontDatabase.applicationFontFamilies(_font_id)
            log.info(f"Loaded bundled Inter font: {families}")
        else:
            log.warning("Failed to load bundled Inter font file")
    else:
        log.info("Bundled Inter font not found — using system fallback")

    # Default font: Inter (bundled) → system fallback chain
    import platform
    if _font_id >= 0:
        # Use the loaded Inter font
        families = QFontDatabase.applicationFontFamilies(_font_id)
        font_family = families[0] if families else "Inter"
        font = QFont(font_family, 13)
    elif platform.system() == "Darwin":
        font = QFont("-apple-system", 13)
    elif platform.system() == "Windows":
        font = QFont("Segoe UI", 10)
    else:
        font = QFont("Sans Serif", 10)
    font.setStyleHint(QFont.StyleHint.SansSerif)
    app.setFont(font)

    window = MainWindow()
    window.show()
    apply_application_icon(app, settings=window.settings)

    # Re-apply title bar appearance after show() so macOS NSApp.windows()
    # finds the window and can set NSAppearance correctly.
    window._apply_component_theme(window.settings.theme)

    # Windows and Linux pass the documents on the command line.
    opened_files.deliver_to(window.open_files, sys.argv[1:])

    log.info("SignPDF started")
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
