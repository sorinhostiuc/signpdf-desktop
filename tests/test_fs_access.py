"""Tests for write-access probing and error classification."""
import errno
import os
import stat
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.core import fs_access
from src.core.fs_access import (
    FILE_LOCKED,
    FILE_READ_ONLY,
    FOLDER_MISSING,
    NO_FILE_PERMISSION,
    NO_FOLDER_PERMISSION,
    UNKNOWN,
    WriteAccess,
    check_folder_writable,
    check_write_access,
    classify_write_error,
)


def _oserror(winerror=None, err=errno.EACCES, cls=PermissionError):
    exc = cls(err, "denied")
    if winerror is not None:
        # winerror is read-only on a real OSError, so it is set on a subclass
        # instance the same way Windows would expose it.
        try:
            exc.winerror = winerror
        except AttributeError:
            pass
    return exc


class TestCheckWriteAccess:
    def test_writable_folder_and_file(self, tmp_path):
        target = tmp_path / "doc.pdf"
        target.write_bytes(b"%PDF-1.4\n")
        assert check_write_access(str(target)).ok

    def test_missing_folder_is_reported(self, tmp_path):
        target = tmp_path / "gone" / "doc.pdf"
        verdict = check_write_access(str(target))
        assert verdict.kind == FOLDER_MISSING
        assert not verdict.ok

    def test_target_that_does_not_exist_yet_is_fine(self, tmp_path):
        assert check_write_access(str(tmp_path / "new.pdf")).ok

    def test_read_only_file_is_named_as_such(self, tmp_path):
        target = tmp_path / "doc.pdf"
        target.write_bytes(b"%PDF-1.4\n")
        os.chmod(target, stat.S_IREAD)
        try:
            verdict = check_write_access(str(target))
            assert verdict.kind == FILE_READ_ONLY
            assert verdict.is_permission
        finally:
            os.chmod(target, stat.S_IREAD | stat.S_IWRITE)

    def test_read_only_file_is_ignored_when_not_overwriting(self, tmp_path):
        target = tmp_path / "doc.pdf"
        target.write_bytes(b"%PDF-1.4\n")
        os.chmod(target, stat.S_IREAD)
        try:
            assert check_write_access(str(target), overwrite=False).ok
        finally:
            os.chmod(target, stat.S_IREAD | stat.S_IWRITE)

    def test_folder_refusing_new_files_blames_the_folder(self, tmp_path, monkeypatch):
        target = tmp_path / "doc.pdf"
        target.write_bytes(b"%PDF-1.4\n")

        def refuse(*args, **kwargs):
            raise _oserror(winerror=5)

        monkeypatch.setattr(fs_access, "create_temp_file", refuse)
        verdict = check_write_access(str(target))
        assert verdict.kind == NO_FOLDER_PERMISSION
        assert verdict.is_permission
        assert verdict.folder == str(tmp_path)

    def test_unwritable_file_in_a_writable_folder(self, tmp_path, monkeypatch):
        target = tmp_path / "doc.pdf"
        target.write_bytes(b"%PDF-1.4\n")
        real_open = open

        def refuse(path, mode="r", *args, **kwargs):
            if str(path) == str(target) and "+" in mode:
                raise _oserror(winerror=5)
            return real_open(path, mode, *args, **kwargs)

        monkeypatch.setattr("builtins.open", refuse)
        monkeypatch.setattr(fs_access, "locking_processes", lambda _p: [])
        verdict = check_write_access(str(target))
        assert verdict.kind == NO_FILE_PERMISSION
        assert verdict.is_permission

    def test_empty_target_is_not_a_problem(self):
        assert check_write_access("").ok


class TestCheckFolderWritable:
    def test_writable(self, tmp_path):
        assert check_folder_writable(str(tmp_path)).ok

    def test_leaves_no_probe_file_behind(self, tmp_path):
        check_folder_writable(str(tmp_path))
        assert list(tmp_path.iterdir()) == []

    def test_missing_folder(self, tmp_path):
        assert check_folder_writable(str(tmp_path / "nope")).kind == FOLDER_MISSING


class TestCreateTempFile:
    def test_creates_an_empty_file_with_the_given_name_parts(self, tmp_path):
        path = fs_access.create_temp_file(str(tmp_path), prefix=".sig-", suffix=".pdf")
        name = os.path.basename(path)
        assert name.startswith(".sig-") and name.endswith(".pdf")
        assert os.path.getsize(path) == 0

    def test_a_refused_create_raises_at_once(self, tmp_path, monkeypatch):
        """Guards the reason tempfile.mkstemp is not used here.

        mkstemp swallows PermissionError and retries up to 10000 times on
        Windows, which froze the app for minutes on a folder with no create
        rights. One refusal must mean one exception.
        """
        calls = []

        def refuse(*args, **kwargs):
            calls.append(args)
            raise _oserror(winerror=5)

        monkeypatch.setattr(fs_access.os, "open", refuse)
        with pytest.raises(PermissionError):
            fs_access.create_temp_file(str(tmp_path))
        assert len(calls) == 1

    def test_a_name_collision_is_retried(self, tmp_path, monkeypatch):
        real_open = fs_access.os.open
        state = {"first": True}

        def collide_once(path, *args, **kwargs):
            if state["first"]:
                state["first"] = False
                raise FileExistsError(errno.EEXIST, "exists")
            return real_open(path, *args, **kwargs)

        monkeypatch.setattr(fs_access.os, "open", collide_once)
        assert os.path.isfile(fs_access.create_temp_file(str(tmp_path)))


class TestCheckFileWritable:
    def test_missing_file_is_not_a_problem(self, tmp_path):
        assert fs_access.check_file_writable(str(tmp_path / "new.pdf")).ok

    def test_writable_file(self, tmp_path):
        target = tmp_path / "doc.pdf"
        target.write_bytes(b"x")
        assert fs_access.check_file_writable(str(target)).ok

    def test_read_only_file(self, tmp_path):
        target = tmp_path / "doc.pdf"
        target.write_bytes(b"x")
        os.chmod(target, stat.S_IREAD)
        try:
            assert fs_access.check_file_writable(str(target)).kind == FILE_READ_ONLY
        finally:
            os.chmod(target, stat.S_IREAD | stat.S_IWRITE)

    def test_does_not_probe_the_folder(self, tmp_path, monkeypatch):
        target = tmp_path / "doc.pdf"
        target.write_bytes(b"x")

        def fail(*args, **kwargs):
            raise AssertionError("the folder must not be probed here")

        monkeypatch.setattr(fs_access, "create_temp_file", fail)
        assert fs_access.check_file_writable(str(target)).ok


class TestClassifyWriteError:
    def test_sharing_violation_is_a_lock(self, tmp_path, monkeypatch):
        monkeypatch.setattr(fs_access, "locking_processes", lambda _p: ["Acrobat (PID 7)"])
        verdict = classify_write_error(_oserror(winerror=32), str(tmp_path / "doc.pdf"))
        assert verdict.kind == FILE_LOCKED
        assert verdict.holders == ["Acrobat (PID 7)"]
        assert not verdict.is_permission

    def test_access_denied_with_a_named_holder_is_a_lock(self, tmp_path, monkeypatch):
        target = tmp_path / "doc.pdf"
        target.write_bytes(b"x")
        monkeypatch.setattr(fs_access, "locking_processes", lambda _p: ["SignPDF (PID 9)"])
        assert classify_write_error(_oserror(winerror=5), str(target)).kind == FILE_LOCKED

    def test_access_denied_with_no_holder_is_a_permission(self, tmp_path, monkeypatch):
        target = tmp_path / "doc.pdf"
        target.write_bytes(b"x")
        monkeypatch.setattr(fs_access, "locking_processes", lambda _p: [])
        verdict = classify_write_error(_oserror(winerror=5), str(target))
        assert verdict.kind == NO_FILE_PERMISSION
        assert verdict.is_permission

    def test_access_denied_on_a_path_that_does_not_exist_blames_the_folder(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.setattr(fs_access, "locking_processes", lambda _p: [])
        verdict = classify_write_error(_oserror(winerror=5), str(tmp_path / "gone.pdf"))
        assert verdict.kind == NO_FOLDER_PERMISSION
        assert verdict.folder == str(tmp_path)

    def test_unrelated_error_is_not_dressed_up_as_a_permission(self, tmp_path):
        exc = OSError(errno.ENOSPC, "no space left")
        verdict = classify_write_error(exc, str(tmp_path / "doc.pdf"))
        assert verdict.kind == UNKNOWN
        assert not verdict.is_permission


class TestWriteAccessTarget:
    def test_folder_problem_points_at_the_folder(self):
        v = WriteAccess(NO_FOLDER_PERMISSION, r"C:\share\doc.pdf", r"C:\share")
        assert v.target == r"C:\share"

    def test_file_problem_points_at_the_file(self):
        v = WriteAccess(NO_FILE_PERMISSION, r"C:\share\doc.pdf", r"C:\share")
        assert v.target == r"C:\share\doc.pdf"

    def test_falls_back_to_the_folder_when_there_is_no_path(self):
        v = WriteAccess(FILE_LOCKED, "", r"C:\share")
        assert v.target == r"C:\share"


class TestLockingProcesses:
    def test_never_raises(self, tmp_path):
        target = tmp_path / "doc.pdf"
        target.write_bytes(b"x")
        assert isinstance(fs_access.locking_processes(str(target)), list)

    @pytest.mark.skipif(sys.platform != "win32", reason="Restart Manager is Windows only")
    def test_names_this_process_when_it_holds_the_file(self, tmp_path):
        target = tmp_path / "doc.pdf"
        target.write_bytes(b"x")
        with open(target, "rb"):
            holders = fs_access.locking_processes(str(target))
        assert any(str(os.getpid()) in h for h in holders)
