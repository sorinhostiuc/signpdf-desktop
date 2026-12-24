"""Atomic file writes.

Writing config/stamp/template JSON directly with ``open(path, "w")`` leaves a
truncated or empty file behind if the process crashes, is killed, or the disk
fills mid-write. On next launch the loader then silently falls back to factory
defaults — i.e. total settings loss.

These helpers write to a temporary file in the *same directory* and then
``os.replace()`` it over the target, which is atomic on POSIX and Windows: a
reader always sees either the old complete file or the new complete file, never
a half-written one. The temp file is fsync'd before the rename so the bytes are
on disk first.

This module intentionally has no project dependencies so it can be imported
from anywhere (including ``core/stamp/model.py``) without circular imports.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Union

PathLike = Union[str, "os.PathLike[str]"]


def atomic_write_text(path: PathLike, text: str, encoding: str = "utf-8") -> None:
    """Atomically write *text* to *path* (create parent dirs as needed)."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    # Temp file in the same directory guarantees os.replace stays on one
    # filesystem (cross-device rename is not atomic and would raise).
    fd, tmp = tempfile.mkstemp(
        dir=str(p.parent), prefix=f".{p.name}.", suffix=".tmp",
    )
    try:
        with os.fdopen(fd, "w", encoding=encoding) as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    except BaseException:
        # Never leave the temp file lying around on failure.
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def atomic_write_json(
    path: PathLike,
    obj: Any,
    *,
    indent: int = 2,
    ensure_ascii: bool = False,
) -> None:
    """Atomically serialise *obj* to JSON at *path*."""
    atomic_write_text(
        path, json.dumps(obj, indent=indent, ensure_ascii=ensure_ascii),
    )
