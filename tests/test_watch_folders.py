"""Watched folders: which files are picked up, and when."""
import os

from src.core.config import WatchFolderConfig
from src.core.watch_folders import NewFileTracker, config_for_path, scan_folder


def _write(path, data=b"%PDF-1.4 test"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return str(path)


def test_scan_ignores_case_brackets_hidden_and_own_results(tmp_path):
    root = tmp_path / "in [1]"
    for name in ("a.PDF", "b.docx", ".hidden.pdf", "~$b.docx", "signed_a.pdf", "c_semnat.pdf"):
        _write(root / name)
    _write(root / "sub" / "d.pdf")
    config = WatchFolderConfig(folder_path=str(root))
    assert [os.path.basename(p) for p in scan_folder(config)] == ["a.PDF", "b.docx"]
    config.recursive = True
    assert [os.path.basename(p) for p in scan_folder(config)] == ["a.PDF", "b.docx", "d.pdf"]


def test_file_in_subfolder_belongs_to_recursive_root(tmp_path):
    outer = WatchFolderConfig(folder_path=str(tmp_path), recursive=True)
    inner = WatchFolderConfig(folder_path=str(tmp_path / "x"))
    path = str(tmp_path / "x" / "a.pdf")
    assert config_for_path(path, [outer]) is outer
    assert config_for_path(path, [outer, inner]) is inner
    outer.recursive = False
    assert config_for_path(path, [outer]) is None


def test_file_is_new_only_after_it_stops_growing(tmp_path):
    config = WatchFolderConfig(folder_path=str(tmp_path))
    tracker = NewFileTracker(settle_seconds=1.0)
    path = _write(tmp_path / "a.pdf", b"1")
    assert tracker.new_files(config, now=0) == []
    _write(tmp_path / "a.pdf", b"12")
    assert tracker.new_files(config, now=2) == []
    assert tracker.new_files(config, now=2.5) == []
    assert tracker.new_files(config, now=4) == [path]
    tracker.mark_done(path)
    assert tracker.new_files(config, now=9) == []


def test_same_name_again_is_new_but_a_reconnected_drive_is_not(tmp_path):
    config = WatchFolderConfig(folder_path=str(tmp_path))
    tracker = NewFileTracker()
    path = _write(tmp_path / "a.pdf", b"first")
    tracker.mark_done(path)
    hidden = tmp_path.parent / "away.pdf"
    os.replace(path, hidden)
    tracker.new_files(config, now=0)
    os.replace(hidden, path)  # the very same file is back
    tracker.new_files(config, now=2)
    assert tracker.new_files(config, now=4) == []
    os.remove(path)
    tracker.new_files(config, now=6)
    _write(tmp_path / "a.pdf", b"another document")
    tracker.new_files(config, now=8)
    assert tracker.new_files(config, now=10) == [path]
