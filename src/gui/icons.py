"""
SignPDF — Icon Helper
Provides QIcon instances from the SVG icon packs.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from functools import lru_cache

from PySide6.QtGui import QIcon, QPixmap, QPainter, QImage
from PySide6.QtCore import Qt, QSize


def _icons_dir() -> Path:
    """Get the icons directory, handling both dev and bundled paths."""
    # Try bundled path first (PyInstaller)
    if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
        bundled = Path(sys._MEIPASS) / "assets" / "icons"
        if bundled.exists():
            return bundled
    # Dev path
    return Path(__file__).parent.parent / "assets" / "icons"


@lru_cache(maxsize=128)
def icon(name: str, pack: str = "main") -> QIcon:
    """Load an SVG icon by name.

    Args:
        name: Icon name without extension (e.g., 'batch-sign', 'stamp')
        pack: 'main' for main app icons, 'designer' for stamp designer icons

    Returns:
        QIcon instance (empty if file not found)
    """
    fname = f"{name}.color.svg"
    path = _icons_dir() / pack / fname
    if path.exists():
        return QIcon(str(path))
    # Fallback: try without .color suffix
    path2 = _icons_dir() / pack / f"{name}.svg"
    if path2.exists():
        return QIcon(str(path2))
    return QIcon()


def main_icon(name: str) -> QIcon:
    """Load a main app icon."""
    return icon(name, "main")


def designer_icon(name: str) -> QIcon:
    """Load a designer icon."""
    return icon(name, "designer")


def recolored_icon(name: str, color: str = "#FFFFFF",
                   pack: str = "main", size: int = 24) -> QIcon:
    """Return an icon with all visible pixels recolored to *color*.

    Uses QPainter composition modes for efficiency.
    Useful for toolbar buttons with coloured backgrounds where the
    original SVG strokes are too dark to be legible.
    """
    from PySide6.QtGui import QColor

    base = icon(name, pack)
    if base.isNull():
        return base

    pm = base.pixmap(QSize(size, size))

    # Create a same-size pixmap filled with the target colour
    colored = QPixmap(pm.size())
    colored.fill(QColor(color))

    # Use SourceIn composition: keeps target colour only where the
    # source (original icon) has non-zero alpha.
    painter = QPainter(colored)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    painter.drawPixmap(0, 0, pm)
    painter.end()

    return QIcon(colored)


# File type icon mapping
_FILE_TYPE_MAP = {
    ".pdf": "file-pdf",
    ".doc": "file-doc",
    ".docx": "file-doc",
    ".rtf": "file-doc",
    ".ppt": "file-ppt",
    ".pptx": "file-ppt",
    ".odt": "file-odt",
    ".ods": "file-xls",
    ".odp": "file-ppt",
    ".xls": "file-xls",
    ".xlsx": "file-xls",
    ".csv": "file-xls",
    ".png": "file-image",
    ".jpg": "file-image",
    ".jpeg": "file-image",
    ".svg": "file-image",
    ".bmp": "file-image",
    ".gif": "file-image",
    ".tiff": "file-image",
    ".tif": "file-image",
    ".webp": "file-image",
}


def file_type_icon(filename: str) -> QIcon:
    """Get icon for a file based on its extension.

    Uses main pack for DOC/PPT/ODT/XLS/PDF,
    designer pack for image types.
    """
    ext = Path(filename).suffix.lower()
    icon_name = _FILE_TYPE_MAP.get(ext, "file-pdf")

    # Image type icons are only in designer pack
    if icon_name == "file-image":
        ic = icon(icon_name, "designer")
        if not ic.isNull():
            return ic

    # Try main pack first
    ic = icon(icon_name, "main")
    if not ic.isNull():
        return ic

    # Fallback to designer pack
    return icon(icon_name, "designer")
