"""
SignPDF — PDFFileList widget (extracted from main_window.py).
Drag-and-drop file list supporting PDF and convertible documents.
"""
from __future__ import annotations

import os
import logging
from typing import List, Dict

from PySide6.QtWidgets import QListWidget, QListWidgetItem, QAbstractItemView
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QPainter, QPen, QColor, QFont, QPalette

from ..core.i18n import tr
from ..core.converter import conversion_dir_for, convert_to_pdf, find_supported_files, is_convertible, is_pdf
from .design_tokens import get_colors
from .icons import file_type_icon

log = logging.getLogger(__name__)


class PDFFileList(QListWidget):
    """List widget accepting PDF files via drag & drop."""
    files_changed = Signal()
    conversion_message = Signal(str, bool)  # text, True when the conversion failed
    ORIGINAL_PATH_ROLE = Qt.ItemDataRole.UserRole + 1

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setAlternatingRowColors(True)
        self._soffice_path: str = ""  # set from main window
        self._output_dir: str = ""  # set from main window
        self._drag_active: bool = False
        self._dark: bool = False
        self._converted_from: Dict[str, str] = {}  # converted PDF -> source document
        self.itemDoubleClicked.connect(self._on_double_click)

    def apply_theme(self, dark: bool) -> None:
        self._dark = dark
        self.viewport().update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.count() > 0:
            return

        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = self.viewport().rect().adjusted(8, 8, -8, -8)
        if rect.width() < 80 or rect.height() < 80:
            painter.end()
            return

        palette = self.palette()
        text = palette.color(QPalette.ColorRole.Text)
        muted = palette.color(QPalette.ColorRole.PlaceholderText)
        colors = get_colors(self._dark)
        accent = QColor(colors["success-500"] if self._drag_active else colors["primary-500"])
        fill = QColor(accent)
        fill.setAlpha(18 if not self._drag_active else 28)

        pen = QPen(accent)
        pen.setWidth(2)
        pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, 8, 8)

        title_font = QFont(painter.font())
        title_font.setPointSize(12)
        title_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(title_font)
        painter.setPen(text)
        painter.drawText(
            rect.adjusted(18, 0, -18, -16),
            Qt.AlignmentFlag.AlignCenter,
            "Drop files here",
        )

        body_font = QFont(painter.font())
        body_font.setPointSize(10)
        body_font.setWeight(QFont.Weight.Normal)
        painter.setFont(body_font)
        painter.setPen(muted)
        painter.drawText(
            rect.adjusted(18, 32, -18, 18),
            Qt.AlignmentFlag.AlignCenter,
            "PDF and convertible documents are supported.",
        )
        painter.end()

    def _on_double_click(self, item):
        """Deschide versiunea semnată (dacă există), altfel originalul."""
        path = item.data(Qt.ItemDataRole.UserRole)
        if not path or not os.path.isfile(path):
            return

        # Caută versiunea semnată
        signed_path = self._find_signed_version(path, self._output_dir)
        open_path = signed_path if signed_path else path

        import subprocess, platform
        try:
            system = platform.system()
            if system == "Darwin":
                subprocess.Popen(["open", open_path])
            elif system == "Windows":
                os.startfile(open_path)
            else:
                subprocess.Popen(["xdg-open", open_path])
        except Exception as e:
            log.warning(f"Could not open file: {e}")

    @staticmethod
    def _find_signed_version(path: str, output_dir: str = "") -> str:
        """Caută versiunea semnată a unui PDF."""
        directory = os.path.dirname(path)
        basename = os.path.basename(path)
        stem = os.path.splitext(basename)[0]

        # Directoare de căutare
        search_dirs = [directory]
        if output_dir and os.path.isdir(output_dir) and output_dir != directory:
            search_dirs.append(output_dir)
        desktop = os.path.expanduser("~/Desktop")
        if os.path.isdir(desktop) and desktop not in search_dirs:
            search_dirs.append(desktop)

        # Paternuri
        patterns = [
            f"signed_{basename}",
            f"semnat_{basename}",
            f"{stem}_semnat.pdf",
            f"{stem}_signed.pdf",
        ]

        for d in search_dirs:
            for p in patterns:
                candidate = os.path.join(d, p)
                if os.path.isfile(candidate):
                    return candidate
        return ""

    def set_soffice_path(self, path: str):
        """Set LibreOffice path for document conversion."""
        self._soffice_path = path

    def set_output_dir(self, path: str):
        """Set output directory for signed file lookup."""
        self._output_dir = path

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            self._drag_active = True
            self.viewport().update()
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dragLeaveEvent(self, event):
        self._drag_active = False
        self.viewport().update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent):
        if event.mimeData().hasUrls():
            self._drag_active = False
            for url in event.mimeData().urls():
                path = url.toLocalFile()
                self._add_any_file(path)
            self.viewport().update()
            event.acceptProposedAction()
            self.files_changed.emit()
        else:
            super().dropEvent(event)

    def _add_any_file(self, path: str):
        """Add a file or a folder (scanned recursively).

        PDFs are added directly, DOCX/DOC/ODT etc. are converted first.
        """
        if os.path.isdir(path):
            self._add_folder_recursive(path)
        elif is_pdf(path):
            self._add_file(path)
        elif is_convertible(path):
            self._convert_and_add(path)

    def _add_folder_recursive(self, folder: str):
        """Add every supported file under folder, including subfolders."""
        paths = find_supported_files(folder)
        for p in paths:
            self._add_any_file(p)
        log.info("Folder drop: %d supported file(s) under %s", len(paths), folder)

    def _convert_and_add(self, path: str):
        """Convert a DOCX/DOC/ODT to PDF and add the result."""
        key = self._path_key(path)
        for i in range(self.count()):
            known = self.item(i).data(self.ORIGINAL_PATH_ROLE)
            if known and self._path_key(known) == key:
                return
        ok, pdf_path, note = convert_to_pdf(
            path, output_dir=conversion_dir_for(path),
            soffice_path=self._soffice_path or None,
        )
        if ok and pdf_path:
            self._converted_from[pdf_path] = path
            self._add_file(pdf_path)
            if note:
                self.conversion_message.emit(f"{os.path.basename(path)}: {note}", False)
        else:
            log.warning(f"Conversion failed for {path}: {note}")
            self.conversion_message.emit(f"{os.path.basename(path)}: {note}", True)

    @staticmethod
    def _path_key(path: str) -> str:
        return os.path.normcase(os.path.normpath(path))

    def _add_file(self, path: str):
        """Add file if not already in list."""
        for i in range(self.count()):
            if self._path_key(self.item(i).data(Qt.ItemDataRole.UserRole)) == self._path_key(path):
                return
        item = QListWidgetItem(os.path.basename(path))
        item.setData(Qt.ItemDataRole.UserRole, path)
        item.setToolTip(path)
        # A converted file keeps the link to its source, also after undo.
        original = self._converted_from.get(path)
        if original:
            item.setText(f"{os.path.basename(path)}  [from {os.path.basename(original)}]")
            item.setToolTip(tr("converted_from", path=original, pdf=path))
            item.setData(self.ORIGINAL_PATH_ROLE, original)
        # Add file type icon (the one of the source document, if converted)
        ic = file_type_icon(original or path)
        if not ic.isNull():
            item.setIcon(ic)
        self.addItem(item)

    def add_files(self, paths: List[str]):
        for p in paths:
            self._add_any_file(p)
        self.files_changed.emit()

    def get_all_paths(self) -> List[str]:
        return [self.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.count())]

    def get_original_paths_map(self) -> Dict[str, str]:
        """Return mapping of pdf_path -> original_source_path for converted files."""
        result = {}
        for i in range(self.count()):
            item = self.item(i)
            pdf_path = item.data(Qt.ItemDataRole.UserRole)
            orig = item.data(self.ORIGINAL_PATH_ROLE)
            if orig:
                result[pdf_path] = orig
        return result

    def remove_selected(self):
        for item in self.selectedItems():
            self.takeItem(self.row(item))
        self.files_changed.emit()

    def _restore_paths(self, paths: List[str]):
        """Restore the file list to a specific set of paths (for undo/redo)."""
        if paths == self.get_all_paths():
            return  # the change is already there; keep the selection
        current = self.currentItem()
        shown = current.data(Qt.ItemDataRole.UserRole) if current else None
        self.clear()
        for p in paths:
            self._add_any_file(p)
        if shown in paths:
            self.setCurrentRow(self.get_all_paths().index(shown))
        self.files_changed.emit()

    def clear_all(self):
        self.clear()
        self.files_changed.emit()
