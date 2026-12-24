"""
SignPDF — Watched folders: which files count, and which of them are new.

Kept free of Qt so that the rules can be tested on their own.
"""
from __future__ import annotations

import fnmatch
import os
import re
import time
from typing import Dict, Iterable, List, Optional, Tuple

from .config import WatchFolderConfig
from .converter import CONVERTIBLE_EXTENSIONS

# Names used by SignPDF for its own results.
_OUTPUT_PREFIXES = ("signed_", "semnat_")
_OUTPUT_MARK = "_semnat"


def normalise_folder(path: str) -> str:
    """One spelling for a folder (Qt gives C:/x on Windows, Python C:\\x)."""
    return os.path.normpath(path)


def _key(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def folder_patterns(config: WatchFolderConfig) -> List[str]:
    """Lower-case name patterns; the default covers every supported format."""
    text = (config.glob_pattern or "").strip()
    patterns = [p.strip().lower() for p in re.split(r"[;,]+", text) if p.strip()]
    if not patterns or patterns == ["*.pdf"]:
        return ["*.pdf"] + [f"*{ext}" for ext in sorted(CONVERTIBLE_EXTENSIONS)]
    return patterns


def scan_folder(config: WatchFolderConfig) -> List[str]:
    """Files of a watched folder that match its patterns."""
    patterns = folder_patterns(config)
    found = []
    for root, dirs, names in os.walk(config.folder_path):
        if config.recursive:
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        else:
            dirs[:] = []
        for name in sorted(names):
            lower = name.lower()
            # Hidden files, Office lock files and our own results are not input.
            if lower.startswith((".", "~$")) or lower.startswith(_OUTPUT_PREFIXES):
                continue
            if _OUTPUT_MARK in lower:
                continue
            if any(fnmatch.fnmatchcase(lower, pattern) for pattern in patterns):
                found.append(os.path.normpath(os.path.join(root, name)))
    return found


def config_for_path(
    path: str, configs: Iterable[WatchFolderConfig],
) -> Optional[WatchFolderConfig]:
    """The watched folder that *path* (a file or a subfolder) belongs to."""
    target = _key(path)
    parent = os.path.dirname(target)
    best = None
    for config in configs:
        root = _key(config.folder_path)
        inside = target.startswith(root.rstrip(os.sep) + os.sep)
        if target == root or parent == root or (config.recursive and inside):
            if best is None or len(root) > len(_key(best.folder_path)):
                best = config
    return best


class NewFileTracker:
    """Decides when a file in a watched folder is new and completely written."""

    def __init__(self, settle_seconds: float = 1.0) -> None:
        self._settle = settle_seconds
        self._done: Dict[str, Optional[Tuple[int, int]]] = {}
        self._missing: set = set()
        self._waiting: Dict[str, Tuple[Tuple[int, int], float]] = {}

    @staticmethod
    def _signature(path: str) -> Optional[Tuple[int, int]]:
        try:
            st = os.stat(path)
            return st.st_size, st.st_mtime_ns
        except OSError:
            return None

    def mark_done(self, path: str) -> None:
        """Do not report *path* again (existing file, handled file, our output)."""
        key = _key(path)
        self._done[key] = self._signature(path)
        self._missing.discard(key)
        self._waiting.pop(key, None)

    def is_done(self, path: str) -> bool:
        return _key(path) in self._done

    def clear(self) -> None:
        self._done.clear()
        self._missing.clear()
        self._waiting.clear()

    def new_files(
        self, config: WatchFolderConfig, now: Optional[float] = None,
    ) -> List[str]:
        """Files that are new and have stopped growing since the last call."""
        if not os.path.isdir(config.folder_path):
            return []  # e.g. a network drive that is offline for a moment
        now = time.monotonic() if now is None else now
        ready = []
        seen = set()
        for path in scan_folder(config):
            key = _key(path)
            seen.add(key)
            if key in self._done:
                if key not in self._missing:
                    continue
                # It went away and came back: the same file again (a network
                # drive that reconnected) or another document with that name.
                self._missing.discard(key)
                if self._signature(path) == self._done[key]:
                    continue
                del self._done[key]
            signature = self._signature(path)
            if signature is None or signature[0] == 0:
                self._waiting.pop(key, None)
                continue
            previous = self._waiting.get(key)
            if previous is None or previous[0] != signature:
                self._waiting[key] = (signature, now)
                continue
            if now - previous[1] < self._settle:
                continue
            try:
                with open(path, "rb") as handle:  # still locked by the copy?
                    handle.read(1)
            except OSError:
                continue
            ready.append(path)
        root = _key(config.folder_path).rstrip(os.sep) + os.sep
        for key in self._done:
            if key.startswith(root) and key not in seen and not os.path.exists(key):
                self._missing.add(key)
        for key in [k for k in self._waiting if k.startswith(root) and k not in seen]:
            del self._waiting[key]
        return ready
