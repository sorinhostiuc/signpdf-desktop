"""
SignPDF -- telling apart "I am not allowed to write here" from "the file is busy".

Both surface on Windows as the same errno (EACCES / WinError 5), yet they call
for opposite reactions from the user: one is fixed by granting permissions on
the folder, the other by closing whatever program is holding the document.
Guessing wrong sends the user chasing the wrong problem, so this module probes
the filesystem and, when the error code is ambiguous, asks the Windows Restart
Manager who is holding the file.
"""
from __future__ import annotations

import ctypes
import errno
import logging
import os
import stat
import sys
import uuid
from dataclasses import dataclass, field
from typing import List, Optional

log = logging.getLogger(__name__)

IS_WINDOWS = sys.platform == "win32"

# Result kinds. Anything other than OK carries a reason the UI can act on.
OK = "ok"
NO_FOLDER_PERMISSION = "no_folder_permission"
NO_FILE_PERMISSION = "no_file_permission"
FILE_LOCKED = "file_locked"
FILE_READ_ONLY = "file_read_only"
FOLDER_MISSING = "folder_missing"
UNKNOWN = "unknown"

_PERMISSION_KINDS = (NO_FOLDER_PERMISSION, NO_FILE_PERMISSION, FILE_READ_ONLY)

# WinError values that matter here.
_ERROR_ACCESS_DENIED = 5
_ERROR_SHARING_VIOLATION = 32
_ERROR_LOCK_VIOLATION = 33
_ERROR_NETWORK_ACCESS_DENIED = 65


@dataclass
class WriteAccess:
    """Whether a path can be written, and if not, what stands in the way."""

    kind: str
    path: str = ""
    folder: str = ""
    holders: List[str] = field(default_factory=list)
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.kind == OK

    @property
    def is_permission(self) -> bool:
        """True when granting rights on the folder or file would fix it."""
        return self.kind in _PERMISSION_KINDS

    @property
    def target(self) -> str:
        """The path whose permissions the user should be sent to.

        A folder problem is fixed on the folder; a file problem is usually
        fixed on the file itself, but its permissions are inherited from the
        folder, so the folder is the useful place to land when the file is
        gone or unnamed.
        """
        if self.kind == NO_FOLDER_PERMISSION or not self.path:
            return self.folder or self.path
        return self.path


# ── Who is holding the file ──────────────────────────────────────────────────

if IS_WINDOWS:
    from ctypes import wintypes

    _CCH_RM_MAX_APP_NAME = 255
    _CCH_RM_MAX_SVC_NAME = 63
    _CCH_RM_SESSION_KEY = 32

    class _RM_UNIQUE_PROCESS(ctypes.Structure):
        _fields_ = [
            ("dwProcessId", wintypes.DWORD),
            ("ProcessStartTime", wintypes.FILETIME),
        ]

    class _RM_PROCESS_INFO(ctypes.Structure):
        _fields_ = [
            ("Process", _RM_UNIQUE_PROCESS),
            ("strAppName", wintypes.WCHAR * (_CCH_RM_MAX_APP_NAME + 1)),
            ("strServiceShortName", wintypes.WCHAR * (_CCH_RM_MAX_SVC_NAME + 1)),
            ("ApplicationType", ctypes.c_uint),
            ("AppStatus", wintypes.DWORD),
            ("TSSessionId", wintypes.DWORD),
            ("bRestartable", wintypes.BOOL),
        ]


def locking_processes(path: str) -> List[str]:
    """Name the processes holding `path` open, as "App (PID 1234)" strings.

    Uses the Restart Manager, the same service the Windows installer uses to
    ask you to close applications. It reports handles held by any user's
    session, which is what makes it worth the ctypes plumbing: everything
    simpler only sees our own process.

    Returns an empty list off Windows, on any API failure, or when nothing
    holds the file. An empty list is therefore not proof that the file is
    free, only that nothing was named.
    """
    if not IS_WINDOWS or not path:
        return []
    try:
        rstrtmgr = ctypes.WinDLL("rstrtmgr")
    except OSError:
        return []

    session = wintypes.DWORD(0)
    key = ctypes.create_unicode_buffer(_CCH_RM_SESSION_KEY + 1)
    if rstrtmgr.RmStartSession(ctypes.byref(session), 0, key) != 0:
        return []

    try:
        resources = (ctypes.c_wchar_p * 1)(path)
        if rstrtmgr.RmRegisterResources(
            session, 1, resources, 0, None, 0, None
        ) != 0:
            return []

        needed = ctypes.c_uint(0)
        count = ctypes.c_uint(0)
        reasons = wintypes.DWORD(0)
        # First call sizes the array; a file is rarely held by more than a
        # handful of processes, so one growth pass is enough in practice.
        rstrtmgr.RmGetList(
            session,
            ctypes.byref(needed),
            ctypes.byref(count),
            None,
            ctypes.byref(reasons),
        )
        if needed.value == 0:
            return []

        infos = (_RM_PROCESS_INFO * needed.value)()
        count = ctypes.c_uint(needed.value)
        if rstrtmgr.RmGetList(
            session,
            ctypes.byref(needed),
            ctypes.byref(count),
            infos,
            ctypes.byref(reasons),
        ) != 0:
            return []

        out: List[str] = []
        for i in range(min(count.value, needed.value)):
            info = infos[i]
            name = info.strAppName or info.strServiceShortName or "?"
            out.append(f"{name} (PID {info.Process.dwProcessId})")
        return out
    except Exception as exc:  # ctypes surprises should never break signing
        log.debug(f"Restart Manager lookup failed for {path}: {exc}")
        return []
    finally:
        try:
            rstrtmgr.RmEndSession(session)
        except Exception:
            pass


# ── Classifying a failure that already happened ──────────────────────────────

def _winerror_of(exc: BaseException) -> Optional[int]:
    return getattr(exc, "winerror", None)


def classify_write_error(exc: BaseException, path: str) -> WriteAccess:
    """Turn the OSError a write attempt raised into an actionable verdict.

    WinError 32/33 say outright that another process holds the file. WinError
    5 says nothing useful on its own, so the Restart Manager is asked: if it
    names a holder, the file is busy; if it names nobody, the rights are the
    likely culprit.
    """
    folder = os.path.dirname(os.path.abspath(path)) if path else ""
    detail = str(exc)
    code = _winerror_of(exc)

    if code in (_ERROR_SHARING_VIOLATION, _ERROR_LOCK_VIOLATION):
        return WriteAccess(
            FILE_LOCKED, path, folder, locking_processes(path), detail
        )

    is_permission_errno = isinstance(exc, PermissionError) or getattr(
        exc, "errno", None
    ) in (errno.EACCES, errno.EPERM)
    if code in (_ERROR_ACCESS_DENIED, _ERROR_NETWORK_ACCESS_DENIED) or is_permission_errno:
        holders = locking_processes(path)
        if holders:
            return WriteAccess(FILE_LOCKED, path, folder, holders, detail)
        if path and os.path.isfile(path) and _is_read_only(path):
            return WriteAccess(FILE_READ_ONLY, path, folder, [], detail)
        if path and os.path.exists(path):
            return WriteAccess(NO_FILE_PERMISSION, path, folder, [], detail)
        return WriteAccess(NO_FOLDER_PERMISSION, path, folder, [], detail)

    if isinstance(exc, FileNotFoundError) and folder and not os.path.isdir(folder):
        return WriteAccess(FOLDER_MISSING, path, folder, [], detail)

    return WriteAccess(UNKNOWN, path, folder, [], detail)


def _is_read_only(path: str) -> bool:
    try:
        return not os.stat(path).st_mode & stat.S_IWRITE
    except OSError:
        return False


# ── Checking before anything is written ──────────────────────────────────────

def create_temp_file(folder: str, prefix: str = ".signpdf-", suffix: str = "") -> str:
    """Create an empty file in `folder` and return its path.

    tempfile.mkstemp must not be used for this. On Windows it catches
    PermissionError and retries with a new name up to TMP_MAX (10000) times,
    on the assumption that the error means "a directory of that name already
    exists": its guard, os.access(dir, W_OK), reports the read-only attribute
    rather than the ACL and so claims a folder is writable when it is not. In
    a folder the account has no create rights on, that turns an instant
    refusal into minutes of hammering, with the UI frozen behind it.

    Raises OSError on the first real refusal, which is the whole point.
    """
    last: Optional[OSError] = None
    for _ in range(4):
        path = os.path.join(folder, f"{prefix}{uuid.uuid4().hex[:8]}{suffix}")
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError as exc:
            last = exc
            continue
        os.close(fd)
        return path
    raise last  # type: ignore[misc]


def check_folder_writable(folder: str) -> WriteAccess:
    """Probe a folder by creating and deleting a file in it.

    os.access is not consulted on purpose: on Windows it reports the read-only
    attribute rather than the ACL, and on a network share it can be right about
    the server's answer and wrong about ours. Creating a real file is the only
    honest test.
    """
    if not folder:
        return WriteAccess(FOLDER_MISSING, "", folder)
    if not os.path.isdir(folder):
        return WriteAccess(FOLDER_MISSING, "", folder)
    try:
        probe = create_temp_file(folder, prefix=".signpdf-probe-")
        os.remove(probe)
    except OSError as exc:
        verdict = classify_write_error(exc, folder)
        # The probe file never existed, so anything the classifier read as a
        # file problem is really a folder problem.
        if verdict.kind in (NO_FILE_PERMISSION, FILE_READ_ONLY, UNKNOWN):
            verdict = WriteAccess(
                NO_FOLDER_PERMISSION, "", folder, [], str(exc)
            )
        verdict.folder = folder
        return verdict
    return WriteAccess(OK, "", folder)


def check_file_writable(target_path: str) -> WriteAccess:
    """Probe an existing file for write access, ignoring its folder.

    A file that does not exist yet is not a problem: creating it is the
    folder's business, and check_folder_writable already answered that.
    """
    if not target_path:
        return WriteAccess(OK)
    target_path = os.path.abspath(target_path)
    folder = os.path.dirname(target_path)
    if not os.path.exists(target_path):
        return WriteAccess(OK, target_path, folder)
    if _is_read_only(target_path):
        return WriteAccess(FILE_READ_ONLY, target_path, folder)
    try:
        with open(target_path, "r+b"):
            pass
    except OSError as exc:
        verdict = classify_write_error(exc, target_path)
        verdict.folder = folder
        return verdict
    return WriteAccess(OK, target_path, folder)


def check_write_access(target_path: str, overwrite: bool = True) -> WriteAccess:
    """Say whether the signed PDF can actually be written to `target_path`.

    Checks the folder first: a folder that refuses new files is the reason the
    temporary signing file cannot be created at all. Then, when an existing
    file is to be replaced, checks the file itself for write access.
    """
    if not target_path:
        return WriteAccess(OK)
    target_path = os.path.abspath(target_path)
    folder = os.path.dirname(target_path)

    folder_verdict = check_folder_writable(folder)
    if not folder_verdict.ok:
        folder_verdict.path = target_path
        return folder_verdict

    if not overwrite:
        return WriteAccess(OK, target_path, folder)
    return check_file_writable(target_path)
