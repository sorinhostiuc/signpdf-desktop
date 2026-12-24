"""
Helpers for selecting and applying the SignPDF application icon.
"""
from __future__ import annotations

import ctypes
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from PySide6.QtGui import QIcon

from ..core.config import AppSettings, get_assets_dir


ICON_COLOR_CHOICES = (
    ("blue", "Blue", "#2563EB"),
    ("yellow", "Yellow", "#FACC15"),
    ("green", "Green", "#22C55E"),
    ("brown", "Brown", "#92400E"),
    ("purple", "Purple", "#6D28D9"),
    ("gray", "Gray", "#4B5563"),
    ("black", "Black", "#111827"),
    ("red", "Red", "#EF4444"),
    ("magenta", "Magenta", "#A855F7"),
    ("orange", "Orange", "#F97316"),
)

_ICON_COLOR_KEYS = {key for key, _label, _hex_color in ICON_COLOR_CHOICES}


def normalize_app_icon_color(value: Any) -> str:
    color = str(value or "").strip().lower()
    return color if color in _ICON_COLOR_KEYS else "blue"


def app_icon_path(settings: AppSettings | None = None, *, color: str | None = None) -> str:
    if color is None:
        if settings is None:
            try:
                settings = AppSettings.load()
            except Exception:
                settings = None
        color = getattr(settings, "app_icon_color", "blue")
    color = normalize_app_icon_color(color)

    icons_dir = os.path.join(get_assets_dir(), "icons")
    selected_path = os.path.join(icons_dir, f"app_icon_{color}_1024.png")
    if os.path.isfile(selected_path):
        return selected_path
    return os.path.join(icons_dir, "app_icon_1024.png")


def app_icon_icns_path(settings: AppSettings | None = None, *, color: str | None = None) -> str:
    if color is None:
        if settings is None:
            try:
                settings = AppSettings.load()
            except Exception:
                settings = None
        color = getattr(settings, "app_icon_color", "blue")
    color = normalize_app_icon_color(color)

    icons_dir = os.path.join(get_assets_dir(), "icons")
    selected_path = os.path.join(icons_dir, f"SignPDF_{color}.icns")
    if os.path.isfile(selected_path):
        return selected_path
    return os.path.join(icons_dir, "SignPDF.icns")


def _macos_bundle_resources_dir() -> Path | None:
    if sys.platform != "darwin" or not getattr(sys, "frozen", False):
        return None
    try:
        exe_path = Path(sys.executable).resolve()
        for parent in exe_path.parents:
            if parent.name == "Contents" and parent.parent.suffix == ".app":
                resources = parent / "Resources"
                if resources.is_dir():
                    return resources
    except Exception:
        return None
    return None


def _sync_macos_bundle_icon(color: str) -> None:
    resources = _macos_bundle_resources_dir()
    if resources is None:
        return

    source = Path(app_icon_icns_path(color=color))
    target = resources / "SignPDF.icns"
    if not source.is_file():
        return

    try:
        if target.is_file() and source.read_bytes() == target.read_bytes():
            return
        shutil.copyfile(source, target)
        os.utime(target, None)
        contents_dir = resources.parent
        bundle_dir = contents_dir.parent
        os.utime(contents_dir, None)
        os.utime(bundle_dir, None)
    except Exception:
        pass


def _set_macos_dock_icon(path: str) -> None:
    if sys.platform != "darwin" or not os.path.isfile(path):
        return
    try:
        from AppKit import NSApplication, NSImage

        image = NSImage.alloc().initWithContentsOfFile_(path)
        if image is not None:
            NSApplication.sharedApplication().setApplicationIconImage_(image)
            return
    except Exception:
        pass

    try:
        objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
        ctypes.CDLL("/System/Library/Frameworks/AppKit.framework/AppKit")

        objc.objc_getClass.argtypes = [ctypes.c_char_p]
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        objc.sel_registerName.restype = ctypes.c_void_p

        msg_addr = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value
        send_id = ctypes.CFUNCTYPE(
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p
        )(msg_addr)
        send_id_char = ctypes.CFUNCTYPE(
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p
        )(msg_addr)
        send_id_id = ctypes.CFUNCTYPE(
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p
        )(msg_addr)
        send_void_id = ctypes.CFUNCTYPE(
            None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p
        )(msg_addr)

        def cls(name: str):
            return objc.objc_getClass(name.encode("utf-8"))

        def sel(name: str):
            return objc.sel_registerName(name.encode("utf-8"))

        ns_path = send_id_char(
            cls("NSString"),
            sel("stringWithUTF8String:"),
            path.encode("utf-8"),
        )
        image = send_id_id(
            send_id(cls("NSImage"), sel("alloc")),
            sel("initWithContentsOfFile:"),
            ns_path,
        )
        shared_app = send_id(cls("NSApplication"), sel("sharedApplication"))
        if image and shared_app:
            send_void_id(shared_app, sel("setApplicationIconImage:"), image)
    except Exception:
        pass


def apply_application_icon(app, settings: AppSettings | None = None, *, color: str | None = None) -> str:
    if color is None and settings is None:
        try:
            settings = AppSettings.load()
        except Exception:
            settings = None
    selected_color = normalize_app_icon_color(
        color if color is not None else getattr(settings, "app_icon_color", "blue")
    )
    path = app_icon_path(settings, color=selected_color)
    if not os.path.isfile(path):
        return path

    icon = QIcon(path)
    if app is not None:
        app.setWindowIcon(icon)
        for widget in app.topLevelWidgets():
            widget.setWindowIcon(icon)
    _set_macos_dock_icon(path)
    _sync_macos_bundle_icon(selected_color)
    return path
