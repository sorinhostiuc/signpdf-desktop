"""
Overwriting the source PDF must survive an open file handle.

The reported failure: signing with "Overwrite original" on a previewed PDF
died with "[WinError 5] Access is denied", and the signed document was left
behind under a hidden temp name. The process holding the file was SignPDF
itself, because the preview pane keeps the document open.
"""
import os

import fitz
import pytest

from src.gui.pdf_open import open_without_locking
from src.gui.workers import keep_signed_copy, replace_original_file


def _make_pdf(path, text="hello"):
    doc = fitz.open()
    page = doc.new_page(width=200, height=200)
    page.insert_text((20, 40), text)
    doc.save(str(path))
    doc.close()
    return path


class TestReplaceOriginalFile:
    def test_replaces_the_target(self, tmp_path):
        target = tmp_path / "doc.pdf"
        target.write_bytes(b"original")
        temp = tmp_path / ".doc.signpdf-ab12cd34.pdf"
        temp.write_bytes(b"signed")

        replace_original_file(str(temp), str(target))

        assert target.read_bytes() == b"signed"
        assert not temp.exists()

    def test_survives_a_reader_holding_the_target_open(self, tmp_path):
        """A plain open() on Windows blocks the rename but not the write."""
        target = tmp_path / "doc.pdf"
        target.write_bytes(b"original")
        temp = tmp_path / ".doc.signpdf-ab12cd34.pdf"
        temp.write_bytes(b"signed")

        with open(target, "rb"):
            replace_original_file(str(temp), str(target))

        assert target.read_bytes() == b"signed"
        assert not temp.exists()

    def test_rewrites_in_place_when_the_rename_is_refused(self, tmp_path, monkeypatch):
        """Covers the Windows lock on platforms where rename always works."""
        target = tmp_path / "doc.pdf"
        target.write_bytes(b"original content, longer than the new one")
        temp = tmp_path / ".doc.signpdf-ab12cd34.pdf"
        temp.write_bytes(b"signed")

        def refuse(src, dst):
            raise PermissionError(5, "Access is denied")

        monkeypatch.setattr(os, "replace", refuse)
        monkeypatch.setattr("src.gui.workers.time.sleep", lambda _s: None)
        monkeypatch.setattr(os, "remove", lambda _p: None)

        replace_original_file(str(temp), str(target))

        # Truncated, not just overwritten with a shorter payload.
        assert target.read_bytes() == b"signed"

    def test_raises_when_neither_route_works(self, tmp_path, monkeypatch):
        target = tmp_path / "doc.pdf"
        target.write_bytes(b"original")
        temp = tmp_path / ".doc.signpdf-ab12cd34.pdf"
        temp.write_bytes(b"signed")

        def refuse(src, dst):
            raise PermissionError(5, "Access is denied")

        def refuse_open(path, mode="r", *args, **kwargs):
            if "r+b" in mode:
                raise PermissionError(5, "Access is denied")
            return _real_open(path, mode, *args, **kwargs)

        _real_open = open
        monkeypatch.setattr(os, "replace", refuse)
        monkeypatch.setattr("src.gui.workers.time.sleep", lambda _s: None)
        monkeypatch.setattr("builtins.open", refuse_open)

        with pytest.raises(OSError):
            replace_original_file(str(temp), str(target))


class TestKeepSignedCopy:
    def test_gives_the_leftover_a_findable_name(self, tmp_path):
        source = tmp_path / "contract.pdf"
        source.write_bytes(b"original")
        temp = tmp_path / ".contract.signpdf-ab12cd34.pdf"
        temp.write_bytes(b"signed")

        kept = keep_signed_copy(str(temp), str(source))

        assert os.path.basename(kept) == "contract_signed.pdf"
        assert open(kept, "rb").read() == b"signed"
        assert not temp.exists()

    def test_does_not_clobber_an_earlier_signed_copy(self, tmp_path):
        source = tmp_path / "contract.pdf"
        source.write_bytes(b"original")
        (tmp_path / "contract_signed.pdf").write_bytes(b"from an earlier run")
        temp = tmp_path / ".contract.signpdf-ab12cd34.pdf"
        temp.write_bytes(b"signed")

        kept = keep_signed_copy(str(temp), str(source))

        assert os.path.basename(kept) == "contract_signed (2).pdf"
        assert (tmp_path / "contract_signed.pdf").read_bytes() == b"from an earlier run"


class TestPreviewDoesNotLock:
    def test_previewing_leaves_the_file_replaceable(self, tmp_path):
        pdf = _make_pdf(tmp_path / "doc.pdf")
        replacement = _make_pdf(tmp_path / "new.pdf", text="signed")

        doc = open_without_locking(str(pdf))
        try:
            assert doc.page_count == 1
            # This is the call that raised WinError 5 in the field.
            os.replace(str(replacement), str(pdf))
        finally:
            doc.close()

        assert pdf.exists() and not replacement.exists()

    def test_falls_back_to_a_path_open_when_the_file_cannot_be_buffered(
        self, tmp_path, monkeypatch
    ):
        pdf = _make_pdf(tmp_path / "doc.pdf")
        _real_open = open

        def refuse_read(path, mode="r", *args, **kwargs):
            if "b" in mode and "r" in mode and str(path) == str(pdf):
                raise MemoryError("too large to buffer")
            return _real_open(path, mode, *args, **kwargs)

        monkeypatch.setattr("builtins.open", refuse_read)

        doc = open_without_locking(str(pdf))
        try:
            assert doc.page_count == 1
        finally:
            doc.close()
