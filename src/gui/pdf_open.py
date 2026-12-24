"""
SignPDF -- opening PDFs for on-screen preview without locking them.
"""
from __future__ import annotations

import logging

import fitz  # PyMuPDF

log = logging.getLogger(__name__)


def open_without_locking(path: str) -> fitz.Document:
    """Open a PDF for preview without holding an OS handle on the file.

    fitz.open(path) keeps the file open for as long as the document lives, and
    Windows then refuses to rename anything over it. Signing with "overwrite
    original" failed with "Access is denied" for exactly this reason: the
    process holding the source PDF was SignPDF itself, showing it in the
    preview pane.

    Buffering the whole file costs its size in memory. If that read fails
    (unreadable, or too large to buffer), opening by path is still better than
    no preview at all, and the signing worker can recover from the lock on its
    own.
    """
    try:
        with open(path, "rb") as handle:
            data = handle.read()
        return fitz.open(stream=data, filetype="pdf")
    except (MemoryError, OSError) as exc:
        log.warning(f"Buffered open failed for {path}, opening by path: {exc}")
        return fitz.open(path)
