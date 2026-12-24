"""
SignPDF -- opening the operating system's permission editor for a path.

SignPDF cannot grant rights on a folder itself: doing that needs the owner's
consent and, on a share, the server's. What it can do is put the user one click
away from the dialog where the change is made, instead of leaving them with an
error message and no idea where to go.
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys

log = logging.getLogger(__name__)

IS_WINDOWS = sys.platform == "win32"
IS_MACOS = sys.platform == "darwin"

# ShellExecuteEx flags. INVOKEIDLIST is what makes the "properties" verb
# available at all; NOASYNC keeps the dialog alive after this call returns.
_SEE_MASK_INVOKEIDLIST = 0x0000000C
_SEE_MASK_NOASYNC = 0x00000100
_SW_SHOW = 5


def _open_windows_properties(path: str) -> bool:
    """Show the Properties dialog for `path`, opened on the Security tab.

    Passing "Security" as the parameters of the "properties" verb is the
    documented way to preselect a tab. Windows silently opens the General tab
    if the name does not match the localised caption, which is a harmless
    outcome: the user is still in the right dialog.
    """
    import ctypes
    from ctypes import wintypes

    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("fMask", ctypes.c_ulong),
            ("hwnd", wintypes.HWND),
            ("lpVerb", wintypes.LPCWSTR),
            ("lpFile", wintypes.LPCWSTR),
            ("lpParameters", wintypes.LPCWSTR),
            ("lpDirectory", wintypes.LPCWSTR),
            ("nShow", ctypes.c_int),
            ("hInstApp", wintypes.HINSTANCE),
            ("lpIDList", ctypes.c_void_p),
            ("lpClass", wintypes.LPCWSTR),
            ("hkeyClass", wintypes.HKEY),
            ("dwHotKey", wintypes.DWORD),
            ("hIcon", wintypes.HANDLE),
            ("hProcess", wintypes.HANDLE),
        ]

    info = SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = _SEE_MASK_INVOKEIDLIST | _SEE_MASK_NOASYNC
    info.lpVerb = "properties"
    info.lpFile = path
    info.lpParameters = "Security"
    info.nShow = _SW_SHOW

    ctypes.windll.ole32.CoInitialize(None)
    try:
        return bool(ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info)))
    finally:
        ctypes.windll.ole32.CoUninitialize()


def _open_macos_info(path: str) -> bool:
    """Open the Finder info window, where the sharing and permissions live."""
    # The path is an argument: a quotation mark in a file name must not become
    # part of the script.
    script = (
        "on run argv\n"
        'tell application "Finder"\n'
        "  set theItem to POSIX file (item 1 of argv) as alias\n"
        "  open information window of theItem\n"
        "  activate\n"
        "end tell\n"
        "end run"
    )
    subprocess.Popen(["osascript", "-e", script, path])
    return True


def _reveal(path: str) -> bool:
    """Last resort: show the path in the file manager.

    The user still has to find the permissions themselves, but they are in the
    right folder rather than reading a path out of an error message.
    """
    folder = path if os.path.isdir(path) else os.path.dirname(path)
    if not folder:
        return False
    try:
        if IS_WINDOWS:
            subprocess.Popen(["explorer", folder])
        elif IS_MACOS:
            subprocess.Popen(["open", folder])
        else:
            subprocess.Popen(["xdg-open", folder])
        return True
    except OSError as exc:
        log.warning(f"Could not reveal {folder}: {exc}")
        return False


def describe_access_problem(verdict) -> str:
    """Phrase a WriteAccess as an instruction the user can follow.

    Names the button labels inside the sentence so the text still makes sense
    when read out of a log, and appends the processes holding the file when
    the Restart Manager could name any.
    """
    from ..core import fs_access
    from ..core.i18n import tr

    open_btn = tr("perm_btn_open")
    retry_btn = tr("perm_btn_retry")
    folder = verdict.folder or os.path.dirname(verdict.path or "")
    name = os.path.basename(verdict.path or "") or folder

    if verdict.kind == fs_access.NO_FOLDER_PERMISSION:
        text = tr("perm_folder_denied", folder=folder, open_btn=open_btn, retry_btn=retry_btn)
    elif verdict.kind == fs_access.NO_FILE_PERMISSION:
        text = tr("perm_file_denied", name=name, folder=folder, open_btn=open_btn, retry_btn=retry_btn)
    elif verdict.kind == fs_access.FILE_READ_ONLY:
        text = tr("perm_file_read_only", name=name, open_btn=open_btn, retry_btn=retry_btn)
    elif verdict.kind == fs_access.FILE_LOCKED:
        text = tr("perm_file_locked", name=name, retry_btn=retry_btn)
    elif verdict.kind == fs_access.FOLDER_MISSING:
        text = tr("perm_folder_missing", folder=folder, retry_btn=retry_btn)
    else:
        text = tr("perm_unknown", folder=folder or name, detail=verdict.detail)

    if verdict.holders:
        text += "\n\n" + tr("perm_holders", holders=", ".join(verdict.holders))
    return text


def prompt_for_access(parent, verdict, files=(), intro: str = "") -> bool:
    """Tell the user what is blocking the write and offer to fix it.

    Returns True when the user asked to retry, meaning the caller should probe
    the destination again and, if it is now writable, carry on.
    """
    from ..core.i18n import tr
    from .styled_dialogs import styled_permission_prompt

    parts = []
    if intro:
        parts.append(intro)
    parts.append(describe_access_problem(verdict))
    if files:
        parts.append(tr("perm_files_affected", files=", ".join(files)))

    return styled_permission_prompt(
        parent,
        tr("perm_title"),
        "\n\n".join(parts),
        tr("perm_btn_open"),
        tr("perm_btn_retry"),
        tr("perm_btn_cancel"),
        lambda: open_permissions_ui(verdict.target),
    ) == "retry"


def open_permissions_ui(path: str) -> bool:
    """Take the user to where the rights on `path` can be changed.

    Falls back to the containing folder when the path itself is gone, and to
    plainly revealing the folder when the platform call fails. Returns False
    only when nothing at all could be opened.
    """
    if not path:
        return False
    if not os.path.exists(path):
        path = os.path.dirname(path)
        if not path or not os.path.exists(path):
            return False

    try:
        if IS_WINDOWS:
            if _open_windows_properties(path):
                return True
        elif IS_MACOS:
            if _open_macos_info(path):
                return True
    except Exception as exc:
        log.warning(f"Permission UI failed for {path}: {exc}")

    return _reveal(path)
