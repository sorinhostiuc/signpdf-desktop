"""Names on rotated pages, whole words, files with the same name."""
import os

import fitz
import pytest

from src.core import converter
from src.core.name_finder import find_best_name_location_on_page, search_page_text
from src.core.signing_rules import SigningRule, filename_matches
from src.gui.workers import free_output_path, resolve_signing_output_target


def _pdf(path, lines, rotation=0):
    doc = fitz.open()
    page = doc.new_page()
    for y, text in lines:
        page.insert_text((72, y), text, fontsize=11)
    page.set_rotation(rotation)
    doc.save(str(path))
    doc.close()
    return str(path)


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_name_is_found_as_whole_words_where_it_is_seen(tmp_path, rotation):
    path = _pdf(tmp_path / "a.pdf", [(100, "Dr. Ana Popescu"), (200, "Dr. Ana Pop")], rotation)
    with fitz.open(path) as doc:
        page = doc[0]
        hits = search_page_text(page, "Ana Pop")
        assert len(hits) == 1
        assert page.rect.contains(hits[0])
        # There is ink in the box that was found on the displayed page.
        assert min(page.get_pixmap(clip=hits[0]).samples) < 100


def test_overlapping_variants_are_one_place(tmp_path):
    path = _pdf(tmp_path / "a.pdf", [(100, "Dr. Ana Popescu")])
    best, found, _multiple = find_best_name_location_on_page(
        path, 0, ["Popescu", "Ana Popescu", "Dr. Ana Popescu"])
    assert best is not None and len(found) == 1


def test_file_replaced_at_the_same_path_is_searched_again(tmp_path):
    path = _pdf(tmp_path / "a.pdf", [(100, "nothing here")])
    assert find_best_name_location_on_page(path, 0, ["Ana Pop"])[0] is None
    os.remove(path)
    _pdf(tmp_path / "a.pdf", [(100, "Ana Pop"), (300, "one more line")])
    assert find_best_name_location_on_page(path, 0, ["Ana Pop"])[0] is not None


@pytest.mark.parametrize("pattern,name,expected", [
    ("report*", "2024_report.pdf", True),
    ("report*", "repor_x.pdf", False),
    ("factura (1)", "Factura (1).pdf", True),
    ("^contract_\\d+", "contract_12.pdf", True),
    ("^contract_\\d+", "my_contract_12.pdf", False),
    ("știință", "s\u0326tiint\u0326a\u0306.pdf", True),
    ("", "a.pdf", False),
])
def test_filename_rules(pattern, name, expected):
    assert filename_matches(pattern, name) is expected
    assert SigningRule(pattern=pattern).matches(name) is expected


def test_results_with_the_same_name_do_not_replace_each_other(tmp_path):
    target = tmp_path / "a.pdf"
    assert free_output_path(str(target)) == str(target)
    target.write_bytes(b"x")
    assert free_output_path(str(target)) == str(tmp_path / "a (2).pdf")


def test_upper_case_extension_is_still_the_source_file(tmp_path):
    source = str(tmp_path / "a.PDF")
    _src, output, overwrite, _dir = resolve_signing_output_target(source, "")
    assert output == source and overwrite


def test_same_name_in_two_folders_converts_to_two_places(tmp_path):
    a, b = tmp_path / "1" / "x.txt", tmp_path / "2" / "x.txt"
    assert converter.conversion_dir_for(str(a)) != converter.conversion_dir_for(str(b))


def test_simple_text_conversion_keeps_romanian_letters(tmp_path, monkeypatch):
    monkeypatch.setattr(converter, "find_libreoffice", lambda *a: None)
    source = tmp_path / "a.txt"
    source.write_text("ștampilă și țară", encoding="utf-8")
    ok, pdf, message = converter.convert_to_pdf(str(source), str(tmp_path / "out"))
    if not ok and "font" in message:
        pytest.skip("no TrueType system font on this machine")
    assert ok, message
    with fitz.open(pdf) as doc:
        assert "ștampilă și țară" in doc[0].get_text()
    raw = tmp_path / "b.rtf"
    raw.write_text("{\\rtf1 x}")
    assert converter.convert_to_pdf(str(raw), str(tmp_path / "out"))[0] is False
