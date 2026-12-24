"""
SignPDF — Styled dialog helpers (theme-aware, replaces native QMessageBox).
Shared between main_window.py and stamp_designer.py.
"""
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
)
from PySide6.QtCore import QPoint, Qt

from .design_tokens import get_colors, RADIUS


def _is_dark_mode() -> bool:
    """Return True when the application is in dark mode."""
    try:
        from ..core.config import AppSettings
        return AppSettings.load().theme == "dark"
    except Exception:
        return False


def _center_on_parent(dlg: QDialog):
    """Move *dlg* to the centre of its top-level parent window."""
    parent = dlg.parent()
    if parent is None:
        return
    # Walk up to the actual *visible* top-level window.
    # In embedded mode the immediate parent may be a QMainWindow that is
    # never shown as an independent window, so keep walking until we find
    # one that is truly visible.
    top = parent.window() if hasattr(parent, 'window') else parent
    while top is not None and not top.isVisible():
        p = top.parent()
        if p is None:
            break
        top = p.window() if hasattr(p, 'window') else p
    if top is None:
        return
    dlg.adjustSize()
    content = top.geometry()
    dlg_size = dlg.size()
    # Centre within the content area of the parent window
    x = content.x() + (content.width() - dlg_size.width()) // 2
    y = content.y() + (content.height() - dlg_size.height()) // 2
    # Ensure the dialog stays within screen bounds
    screen = dlg.screen()
    if screen:
        avail = screen.availableGeometry()
        x = max(avail.x(), min(x, avail.x() + avail.width() - dlg_size.width()))
        y = max(avail.y(), min(y, avail.y() + avail.height() - dlg_size.height()))
    dlg.move(QPoint(x, y))


def _blue_btn_style(_c: dict) -> str:
    """Return QSS for the primary (blue) button using design tokens."""
    r = RADIUS["md"]
    return (
        f"QPushButton {{ background-color: {_c['primary-500']}; "
        f"color: {_c['text-on-primary']}; "
        f"border: none; border-radius: {r}px; padding: 8px 24px; "
        f"font-weight: 600; font-size: 13px; min-width: 90px; }}"
        f"QPushButton:hover {{ background-color: {_c['primary-600']}; }}"
        f"QPushButton:pressed {{ background-color: {_c['primary-700']}; }}"
    )


def styled_question(parent, title: str, message: str) -> bool:
    """Styled Yes/No confirmation. Returns True if user clicked Yes."""
    dark = _is_dark_mode()
    _c = get_colors(dark)
    r = RADIUS["md"]

    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    dlg.setMinimumWidth(380)
    dlg.setStyleSheet(
        f"QDialog {{ background: {_c['surface-primary']}; }}"
        f"QLabel#msgLabel {{ font-size: 14px; color: {_c['text-primary']}; padding: 4px 0; }}"
        f"QLabel#titleLabel {{ font-size: 16px; font-weight: 700; color: {_c['text-primary']}; }}"
    )
    layout = QVBoxLayout(dlg)
    layout.setContentsMargins(24, 20, 24, 20)
    layout.setSpacing(12)
    t = QLabel(title); t.setObjectName("titleLabel"); layout.addWidget(t)
    m = QLabel(message); m.setObjectName("msgLabel"); m.setWordWrap(True); layout.addWidget(m)
    layout.addSpacing(8)
    _outline = (
        f"QPushButton {{ background-color: {_c['surface-primary']}; "
        f"color: {_c['primary-500']}; "
        f"border: 2px solid {_c['primary-500']}; border-radius: {r}px; padding: 8px 24px; "
        f"font-weight: 600; font-size: 13px; min-width: 90px; }}"
        f"QPushButton:hover {{ background-color: {_c['primary-50']}; }}"
        f"QPushButton:pressed {{ background-color: {_c['primary-100']}; }}"
    )
    row = QHBoxLayout(); row.addStretch(); row.setSpacing(10)
    btn_no = QPushButton("No"); btn_no.setStyleSheet(_outline)
    btn_yes = QPushButton("Yes"); btn_yes.setStyleSheet(_blue_btn_style(_c)); btn_yes.setDefault(True)
    dlg._result = False
    btn_no.clicked.connect(lambda: (setattr(dlg, '_result', False), dlg.reject()))
    btn_yes.clicked.connect(lambda: (setattr(dlg, '_result', True), dlg.accept()))
    row.addWidget(btn_no); row.addWidget(btn_yes)
    layout.addLayout(row)
    _center_on_parent(dlg)
    dlg.exec()
    return dlg._result


def styled_info(parent, title: str, message: str):
    """Styled informational dialog with OK button."""
    dark = _is_dark_mode()
    _c = get_colors(dark)

    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    dlg.setMinimumWidth(380)
    dlg.setStyleSheet(
        f"QDialog {{ background: {_c['surface-primary']}; }}"
        f"QLabel#msgLabel {{ font-size: 14px; color: {_c['text-primary']}; padding: 4px 0; }}"
        f"QLabel#titleLabel {{ font-size: 16px; font-weight: 700; color: {_c['text-primary']}; }}"
    )
    layout = QVBoxLayout(dlg)
    layout.setContentsMargins(24, 20, 24, 20)
    layout.setSpacing(12)
    t = QLabel(title); t.setObjectName("titleLabel"); layout.addWidget(t)
    m = QLabel(message); m.setObjectName("msgLabel"); m.setWordWrap(True); layout.addWidget(m)
    layout.addSpacing(8)
    row = QHBoxLayout(); row.addStretch(); row.setSpacing(10)
    btn_ok = QPushButton("OK"); btn_ok.setStyleSheet(_blue_btn_style(_c)); btn_ok.setDefault(True)
    btn_ok.clicked.connect(dlg.accept)
    row.addWidget(btn_ok)
    layout.addLayout(row)
    _center_on_parent(dlg)
    dlg.exec()


def styled_warning(parent, title: str, message: str):
    """Styled warning dialog with OK button (red title)."""
    dark = _is_dark_mode()
    _c = get_colors(dark)

    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    dlg.setMinimumWidth(380)
    dlg.setStyleSheet(
        f"QDialog {{ background: {_c['surface-primary']}; }}"
        f"QLabel#msgLabel {{ font-size: 14px; color: {_c['text-primary']}; padding: 4px 0; }}"
        f"QLabel#titleLabel {{ font-size: 16px; font-weight: 700; color: {_c['error-500']}; }}"
    )
    layout = QVBoxLayout(dlg)
    layout.setContentsMargins(24, 20, 24, 20)
    layout.setSpacing(12)
    t = QLabel(title); t.setObjectName("titleLabel"); layout.addWidget(t)
    m = QLabel(message); m.setObjectName("msgLabel"); m.setWordWrap(True); layout.addWidget(m)
    layout.addSpacing(8)
    row = QHBoxLayout(); row.addStretch(); row.setSpacing(10)
    btn_ok = QPushButton("OK"); btn_ok.setStyleSheet(_blue_btn_style(_c)); btn_ok.setDefault(True)
    btn_ok.clicked.connect(dlg.accept)
    row.addWidget(btn_ok)
    layout.addLayout(row)
    _center_on_parent(dlg)
    dlg.exec()


def styled_save_discard_cancel(parent, title: str, message: str) -> str:
    """Styled Save/Discard/Cancel dialog. Returns 'save', 'discard', or 'cancel'."""
    dark = _is_dark_mode()
    _c = get_colors(dark)
    r = RADIUS["md"]

    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    dlg.setMinimumWidth(400)
    dlg.setStyleSheet(
        f"QDialog {{ background: {_c['surface-primary']}; }}"
        f"QLabel#msgLabel {{ font-size: 14px; color: {_c['text-primary']}; padding: 4px 0; }}"
        f"QLabel#titleLabel {{ font-size: 16px; font-weight: 700; color: {_c['text-primary']}; }}"
    )
    layout = QVBoxLayout(dlg)
    layout.setContentsMargins(24, 20, 24, 20)
    layout.setSpacing(12)
    t = QLabel(title); t.setObjectName("titleLabel"); layout.addWidget(t)
    m = QLabel(message); m.setObjectName("msgLabel"); m.setWordWrap(True); layout.addWidget(m)
    layout.addSpacing(8)
    _outline = (
        f"QPushButton {{ background-color: {_c['surface-primary']}; "
        f"color: {_c['primary-500']}; "
        f"border: 2px solid {_c['primary-500']}; border-radius: {r}px; padding: 8px 24px; "
        f"font-weight: 600; font-size: 13px; min-width: 90px; }}"
        f"QPushButton:hover {{ background-color: {_c['primary-50']}; }}"
        f"QPushButton:pressed {{ background-color: {_c['primary-100']}; }}"
    )
    _red = (
        f"QPushButton {{ background-color: {_c['error-500']}; "
        f"color: {_c['text-on-primary']}; "
        f"border: none; border-radius: {r}px; padding: 8px 24px; "
        f"font-weight: 600; font-size: 13px; min-width: 90px; }}"
        f"QPushButton:hover {{ background-color: {_c['error-600']}; }}"
        f"QPushButton:pressed {{ background-color: {_c['error-700']}; }}"
    )
    row = QHBoxLayout(); row.addStretch(); row.setSpacing(10)
    dlg._result = "cancel"
    btn_cancel = QPushButton("Cancel"); btn_cancel.setStyleSheet(_outline)
    btn_discard = QPushButton("Discard"); btn_discard.setStyleSheet(_red)
    btn_save = QPushButton("Save"); btn_save.setStyleSheet(_blue_btn_style(_c)); btn_save.setDefault(True)
    btn_cancel.clicked.connect(lambda: (setattr(dlg, '_result', 'cancel'), dlg.reject()))
    btn_discard.clicked.connect(lambda: (setattr(dlg, '_result', 'discard'), dlg.accept()))
    btn_save.clicked.connect(lambda: (setattr(dlg, '_result', 'save'), dlg.accept()))
    row.addWidget(btn_cancel); row.addWidget(btn_discard); row.addWidget(btn_save)
    layout.addLayout(row)
    _center_on_parent(dlg)
    dlg.exec()
    return dlg._result


def styled_permission_prompt(
    parent,
    title: str,
    message: str,
    open_text: str,
    retry_text: str,
    cancel_text: str,
    on_open,
) -> str:
    """Access-denied dialog with an escape route. Returns 'retry' or 'cancel'.

    The open button deliberately leaves the dialog on screen: the user goes to
    the system permission editor, changes what they need, comes back to this
    same dialog and presses retry. Closing here would force them to start the
    whole signing run again just to find out whether the change worked.
    """
    dark = _is_dark_mode()
    _c = get_colors(dark)
    r = RADIUS["md"]

    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    dlg.setMinimumWidth(460)
    dlg.setStyleSheet(
        f"QDialog {{ background: {_c['surface-primary']}; }}"
        f"QLabel#msgLabel {{ font-size: 14px; color: {_c['text-primary']}; padding: 4px 0; }}"
        f"QLabel#titleLabel {{ font-size: 16px; font-weight: 700; color: {_c['error-500']}; }}"
    )
    layout = QVBoxLayout(dlg)
    layout.setContentsMargins(24, 20, 24, 20)
    layout.setSpacing(12)
    t = QLabel(title); t.setObjectName("titleLabel"); layout.addWidget(t)
    m = QLabel(message); m.setObjectName("msgLabel"); m.setWordWrap(True)
    m.setTextInteractionFlags(Qt.TextSelectableByMouse)
    layout.addWidget(m)
    layout.addSpacing(8)
    _outline = (
        f"QPushButton {{ background-color: {_c['surface-primary']}; "
        f"color: {_c['primary-500']}; "
        f"border: 2px solid {_c['primary-500']}; border-radius: {r}px; padding: 8px 20px; "
        f"font-weight: 600; font-size: 13px; min-width: 90px; }}"
        f"QPushButton:hover {{ background-color: {_c['primary-50']}; }}"
        f"QPushButton:pressed {{ background-color: {_c['primary-100']}; }}"
    )
    row = QHBoxLayout(); row.addStretch(); row.setSpacing(10)
    dlg._result = "cancel"
    btn_cancel = QPushButton(cancel_text); btn_cancel.setStyleSheet(_outline)
    btn_open = QPushButton(open_text); btn_open.setStyleSheet(_outline)
    btn_retry = QPushButton(retry_text); btn_retry.setStyleSheet(_blue_btn_style(_c))
    btn_retry.setDefault(True)
    btn_cancel.clicked.connect(lambda: (setattr(dlg, '_result', 'cancel'), dlg.reject()))
    btn_retry.clicked.connect(lambda: (setattr(dlg, '_result', 'retry'), dlg.accept()))
    btn_open.clicked.connect(lambda: on_open())
    row.addWidget(btn_cancel); row.addWidget(btn_open); row.addWidget(btn_retry)
    layout.addLayout(row)
    _center_on_parent(dlg)
    dlg.exec()
    return dlg._result
