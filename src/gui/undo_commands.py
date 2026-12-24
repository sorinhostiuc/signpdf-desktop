"""Undo/Redo commands for Sign tab operations."""
from __future__ import annotations

from PySide6.QtGui import QUndoCommand
from typing import List, Set


class FileListChangeCommand(QUndoCommand):
    """Undo adding/removing files from the file list."""

    def __init__(self, file_list, old_paths: List[str], new_paths: List[str], description: str = ""):
        super().__init__(description or "File list change")
        self._file_list = file_list
        self._old = list(old_paths)
        self._new = list(new_paths)

    def undo(self):
        self._file_list._restore_paths(self._old)

    def redo(self):
        self._file_list._restore_paths(self._new)


class PageSelectionCommand(QUndoCommand):
    """Undo page selection changes."""

    def __init__(self, preview, old_selection: Set[int], new_selection: Set[int]):
        super().__init__("Change page selection")
        self._preview = preview
        self._old = set(old_selection)
        self._new = set(new_selection)

    def undo(self):
        self._preview._set_page_selection(self._old)

    def redo(self):
        self._preview._set_page_selection(self._new)
