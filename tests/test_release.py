"""The version is written in several files; they must agree."""
import re
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QObject, QUrl
from PySide6.QtGui import QFileOpenEvent

from src.gui.opened_files import OpenedFiles
from src.version import __version__

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("name,pattern,count", [
    ("pyproject.toml", r'^version = "([\d.]+)"', 1),
    ("SignPDF.spec", r'[Vv]ersion(?:String)?"?[=:] ?"(\d+\.\d+\.\d+)"', 3),
    ("installer_windows.iss", r'MyAppVersion "([\d.]+)"', 1),
    ("version_info.txt", r"(?:File|Product)Version', u'([\d.]+)\.0'", 2),
    ("src/gui/main_window.py", r"Version:</b> (\d[\d.]+)<", 1),
])
def test_same_version_everywhere(name, pattern, count):
    found = re.findall(pattern, (ROOT / name).read_text(encoding="utf-8"), re.M)
    assert found == [__version__] * count


def test_opened_documents_wait_for_the_window(tmp_path):
    first, second, third = (tmp_path / n for n in ("a.pdf", "b.pdf", "c.pdf"))
    for path in (first, second, third):
        path.write_bytes(b"x")
    opened, received = OpenedFiles(), []
    take = lambda paths: received.append([str(Path(p)) for p in paths])
    event = QFileOpenEvent(QUrl.fromLocalFile(str(first)))
    assert opened.eventFilter(QObject(), event)
    opened.deliver_to(take, [str(second), "--not-a-file"])
    assert received == [[str(first), str(second)]]
    assert opened.eventFilter(QObject(), QFileOpenEvent(QUrl.fromLocalFile(str(third))))
    assert received[1] == [str(third)]
    assert not opened.eventFilter(QObject(), QEvent(QEvent.Type.User))
