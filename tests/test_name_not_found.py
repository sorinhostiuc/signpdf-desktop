"""
Tests for the NameNotFoundAction callback mechanism in SigningEngine.
"""
import os
import shutil
import pytest
import fitz

from src.core.signer import (
    SigningEngine, BatchSigner, SigningResult, NameNotFoundAction,
    NameNotFoundCallback, NameNotFoundDecision,
)
from src.core.signing_plan import resolve_stamp_plan
from src.core.stamp.model import (
    StampConfig, DocumentConfig, DocumentStampEntry, SigningConfig,
)
from src.core.pkcs11_manager import PKCS11Manager


# ── Fixtures ────────────────────────────────────────────────────────────────

@pytest.fixture
def pdf_without_name(tmp_path):
    """Create a PDF that does NOT contain any name variants."""
    path = str(tmp_path / "no_name.pdf")
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 100), "Document fără nici un nume", fontsize=14)
    doc.save(path)
    doc.close()
    return path


@pytest.fixture
def pdf_with_name(tmp_path):
    """Create a PDF that contains a known name."""
    path = str(tmp_path / "with_name.pdf")
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 100), "Semnat de Prof.Dr. Popescu Mihai", fontsize=14)
    doc.save(path)
    doc.close()
    return path


@pytest.fixture
def auto_detect_stamp():
    """Stamp configured for auto-detect mode."""
    stamp = StampConfig(name="Test Stamp")
    stamp.placement.mode = "auto_detect"
    stamp.placement.auto_detect.name_variants = [
        "Popescu Mihai",
        "Prof.Dr. Popescu",
    ]
    stamp.placement.fixed.anchor = "bottom-right"
    stamp.placement.fixed.margin_x = 20
    stamp.placement.fixed.margin_y = 20
    return stamp


@pytest.fixture
def engine():
    """SigningEngine with a mock PKCS11Manager (no real token)."""
    from unittest.mock import MagicMock
    pkcs11 = MagicMock(spec=PKCS11Manager)
    pkcs11.is_connected = False
    pkcs11.signer = None
    return SigningEngine(
        pkcs11=pkcs11,
        tsa_url="http://timestamp.digicert.com",
    )


def _make_doc_config(stamp: StampConfig) -> DocumentConfig:
    stamp.sign_digitally = False  # visual only for testing
    entry = DocumentStampEntry(stamp_config=stamp, enabled=True)
    return DocumentConfig(stamps=[entry])


# ── Tests ───────────────────────────────────────────────────────────────────

class TestNameNotFoundAction:
    """Test the NameNotFoundAction enum."""

    def test_enum_values(self):
        assert NameNotFoundAction.PLACE_DEFAULT.value == "place_default"
        assert NameNotFoundAction.SKIP_PAGE.value == "skip_page"
        assert NameNotFoundAction.SKIP_FILE.value == "skip_file"
        assert NameNotFoundAction.CANCEL_ALL.value == "cancel_all"
        assert NameNotFoundAction.PLACE_CUSTOM.value == "place_custom"

    def test_enum_from_string(self):
        assert NameNotFoundAction("place_default") == NameNotFoundAction.PLACE_DEFAULT
        assert NameNotFoundAction("cancel_all") == NameNotFoundAction.CANCEL_ALL


class TestDefaultBehavior:
    """Without callback, should default to SKIP_PAGE (original behavior)."""

    def test_no_callback_skips_page(self, engine, pdf_without_name, auto_detect_stamp, tmp_path):
        doc_config = _make_doc_config(auto_detect_stamp)
        output = str(tmp_path / "output.pdf")

        result = engine.sign_pdf(
            pdf_without_name, output, doc_config,
            name_not_found_callback=None,  # no callback
        )
        # Nothing was stamped: skipped, and no file that looks signed
        assert result.success is False
        assert result.name_skipped is True
        assert not os.path.exists(output)

    def test_name_found_succeeds(self, engine, pdf_with_name, auto_detect_stamp, tmp_path):
        doc_config = _make_doc_config(auto_detect_stamp)
        output = str(tmp_path / "output.pdf")

        result = engine.sign_pdf(
            pdf_with_name, output, doc_config,
            name_not_found_callback=None,
        )
        assert result.success is True
        assert result.name_found is not None


class TestPlaceDefault:
    """PLACE_DEFAULT: stamp should be placed at fixed position."""

    def test_place_default_creates_output(self, engine, pdf_without_name, auto_detect_stamp, tmp_path):
        doc_config = _make_doc_config(auto_detect_stamp)
        output = str(tmp_path / "output.pdf")

        calls = []

        def callback(filename, stamp_name, page_num, total_pages, variants):
            calls.append((filename, stamp_name, page_num))
            return NameNotFoundDecision(action=NameNotFoundAction.PLACE_DEFAULT)

        result = engine.sign_pdf(
            pdf_without_name, output, doc_config,
            name_not_found_callback=callback,
        )
        assert result.success is True
        assert os.path.exists(output)
        assert len(calls) == 1
        assert calls[0][0] == "no_name.pdf"
        assert calls[0][2] == 1  # page 1


class TestSkipFile:
    """SKIP_FILE: entire file should be skipped."""

    def test_skip_file(self, engine, pdf_without_name, auto_detect_stamp, tmp_path):
        doc_config = _make_doc_config(auto_detect_stamp)
        output = str(tmp_path / "output.pdf")

        def callback(*args):
            return NameNotFoundDecision(action=NameNotFoundAction.SKIP_FILE)

        result = engine.sign_pdf(
            pdf_without_name, output, doc_config,
            name_not_found_callback=callback,
        )
        assert result.success is False
        assert result.name_skipped is True
        assert not os.path.exists(output)


class TestTextPagesStrict:
    """text_pages templates must not fall back when the configured string is absent."""

    def test_text_pages_without_match_skips_file_without_prompt(
        self, engine, pdf_without_name, auto_detect_stamp, tmp_path
    ):
        stamp = auto_detect_stamp.clone()
        stamp.placement.page = "text_pages"
        stamp.placement.auto_detect.name_variants = ["Missing Template String"]
        doc_config = _make_doc_config(stamp)
        output = str(tmp_path / "output.pdf")
        calls = []

        def callback(*args):
            calls.append(args)
            return NameNotFoundDecision(action=NameNotFoundAction.PLACE_DEFAULT)

        result = engine.sign_pdf(
            pdf_without_name, output, doc_config,
            name_not_found_callback=callback,
        )

        assert result.success is False
        assert result.name_skipped is True
        assert "template string" in result.skip_reason or "stringul din template" in result.skip_reason
        assert "SKIP" in repr(result)
        assert result.skip_reason in repr(result)
        assert calls == []
        assert not os.path.exists(output)

    def test_text_pages_with_match_signs_only_matching_file(
        self, engine, pdf_with_name, auto_detect_stamp, tmp_path
    ):
        stamp = auto_detect_stamp.clone()
        stamp.placement.page = "text_pages"
        stamp.placement.auto_detect.name_variants = ["Popescu Mihai"]
        doc_config = _make_doc_config(stamp)
        output = str(tmp_path / "output.pdf")

        result = engine.sign_pdf(
            pdf_with_name, output, doc_config,
            name_not_found_callback=None,
        )

        assert result.success is True
        assert result.name_skipped is False
        assert os.path.exists(output)

    def test_shared_plan_skips_missing_text_pages(
        self, pdf_without_name, auto_detect_stamp
    ):
        stamp = auto_detect_stamp.clone()
        stamp.placement.page = "text_pages"
        stamp.placement.auto_detect.name_variants = ["Missing Template String"]

        plan = resolve_stamp_plan(pdf_without_name, stamp)

        assert plan.skipped is True
        assert plan.placements == []
        assert plan.selected_pages_1based == []
        assert "template string" in plan.skip_reason or "stringul din template" in plan.skip_reason

    def test_shared_plan_exposes_match_for_preview_highlight(
        self, pdf_with_name, auto_detect_stamp
    ):
        stamp = auto_detect_stamp.clone()
        stamp.placement.page = "text_pages"
        stamp.placement.auto_detect.name_variants = ["Popescu Mihai"]

        plan = resolve_stamp_plan(pdf_with_name, stamp)

        assert plan.skipped is False
        assert plan.selected_pages_1based == [1]
        assert len(plan.placements) == 1
        assert plan.placements[0].match is not None
        assert plan.matches

    def test_text_pages_does_not_match_partial_template_words(
        self, engine, tmp_path
    ):
        path = str(tmp_path / "partial_template_word.pdf")
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text(
            (50, 100),
            "Antet Bucuresti si alte informatii fara stringul complet.",
            fontsize=12,
        )
        doc.save(path)
        doc.close()

        stamp = StampConfig(name="Strict Template")
        stamp.sign_digitally = False
        stamp.placement.mode = "auto_detect"
        stamp.placement.page = "text_pages"
        stamp.placement.auto_detect.name_variants = [
            "Director General Bucuresti",
        ]
        doc_config = _make_doc_config(stamp)
        output = str(tmp_path / "out.pdf")

        result = engine.sign_pdf(path, output, doc_config)

        assert result.success is False
        assert result.name_skipped is True
        assert not os.path.exists(output)

    def test_text_pages_accepts_full_template_string(
        self, engine, tmp_path
    ):
        path = str(tmp_path / "full_template_string.pdf")
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text(
            (50, 100),
            "Director General Bucuresti",
            fontsize=12,
        )
        doc.save(path)
        doc.close()

        stamp = StampConfig(name="Strict Template")
        stamp.sign_digitally = False
        stamp.placement.mode = "auto_detect"
        stamp.placement.page = "text_pages"
        stamp.placement.auto_detect.side = "bottom"
        stamp.placement.auto_detect.name_variants = [
            "Director General Bucuresti",
        ]
        doc_config = _make_doc_config(stamp)
        output = str(tmp_path / "out.pdf")

        result = engine.sign_pdf(path, output, doc_config)

        assert result.success is True
        assert result.name_skipped is False
        assert os.path.exists(output)

    def test_text_pages_partial_mode_rejects_weak_single_word(
        self, engine, tmp_path
    ):
        path = str(tmp_path / "weak_partial.pdf")
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((50, 100), "Antet Bucuresti", fontsize=12)
        doc.save(path)
        doc.close()

        stamp = StampConfig(name="Partial Template")
        stamp.sign_digitally = False
        stamp.placement.mode = "auto_detect"
        stamp.placement.page = "text_pages"
        stamp.placement.text_match_mode = "any_partial"
        stamp.placement.auto_detect.name_variants = [
            "Director General Bucuresti",
        ]
        output = str(tmp_path / "out.pdf")

        result = engine.sign_pdf(path, output, _make_doc_config(stamp))

        assert result.success is False
        assert result.name_skipped is True
        assert not os.path.exists(output)

    def test_text_pages_partial_mode_accepts_distinctive_words(
        self, engine, tmp_path
    ):
        path = str(tmp_path / "distinctive_partial.pdf")
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((50, 100), "Semnatura: Mihai Popescu", fontsize=12)
        doc.save(path)
        doc.close()

        stamp = StampConfig(name="Partial Template")
        stamp.sign_digitally = False
        stamp.placement.mode = "auto_detect"
        stamp.placement.page = "text_pages"
        stamp.placement.text_match_mode = "any_partial"
        stamp.placement.auto_detect.name_variants = ["Mihai Andrei Popescu"]
        output = str(tmp_path / "out.pdf")

        result = engine.sign_pdf(path, output, _make_doc_config(stamp))

        assert result.success is True
        assert result.name_skipped is False
        assert os.path.exists(output)

    def test_text_pages_all_full_requires_every_string(
        self, engine, tmp_path
    ):
        path = str(tmp_path / "all_full_missing.pdf")
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((50, 100), "Alpha Target", fontsize=12)
        doc.save(path)
        doc.close()

        stamp = StampConfig(name="All Full Template")
        stamp.sign_digitally = False
        stamp.placement.mode = "auto_detect"
        stamp.placement.page = "text_pages"
        stamp.placement.text_match_mode = "all_full"
        stamp.placement.auto_detect.name_variants = ["Alpha Target", "Beta Target"]
        output = str(tmp_path / "out.pdf")

        result = engine.sign_pdf(path, output, _make_doc_config(stamp))

        assert result.success is False
        assert result.name_skipped is True
        assert not os.path.exists(output)

    def test_text_pages_all_partial_requires_every_string(
        self, engine, tmp_path
    ):
        path = str(tmp_path / "all_partial_missing.pdf")
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((50, 100), "Mihai Popescu", fontsize=12)
        doc.save(path)
        doc.close()

        stamp = StampConfig(name="All Partial Template")
        stamp.sign_digitally = False
        stamp.placement.mode = "auto_detect"
        stamp.placement.page = "text_pages"
        stamp.placement.text_match_mode = "all_partial"
        stamp.placement.auto_detect.name_variants = [
            "Mihai Andrei Popescu",
            "Maria Elena Popescu",
        ]
        output = str(tmp_path / "out.pdf")

        result = engine.sign_pdf(path, output, _make_doc_config(stamp))

        assert result.success is False
        assert result.name_skipped is True
        assert not os.path.exists(output)

    def test_all_full_uses_coherent_group_and_last_string_anchor(
        self, tmp_path
    ):
        path = str(tmp_path / "coherent_template_block.pdf")
        doc = fitz.open()
        scattered = doc.new_page()
        scattered.insert_text((50, 60), "INSTITUTUL NATIONAL DE MEDICINA LEGALA", fontsize=10)
        scattered.insert_text((50, 80), "ANA IONESCU", fontsize=10)
        scattered.insert_text((430, 500), "DIRECTOR GENERAL", fontsize=10)
        scattered.insert_text((60, 690), "Prof Univ Dr Mihai Popescu", fontsize=10)

        coherent = doc.new_page()
        coherent.insert_text((80, 340), "INSTITUTUL NATIONAL DE MEDICINA LEGALA", fontsize=10)
        coherent.insert_text((80, 358), "ANA IONESCU", fontsize=10)
        coherent.insert_text((80, 376), "DIRECTOR GENERAL", fontsize=10)
        coherent.insert_text((80, 394), "Prof Univ Dr Mihai Popescu", fontsize=10)
        doc.save(path)
        doc.close()

        stamp = StampConfig(name="Contract Template")
        stamp.sign_digitally = False
        stamp.placement.mode = "auto_detect"
        stamp.placement.page = "text_pages"
        stamp.placement.text_match_mode = "all_full"
        stamp.placement.auto_detect.side = "bottom"
        stamp.placement.auto_detect.name_variants = [
            "INSTITUTUL NATIONAL DE MEDICINA LEGALA",
            "ANA IONESCU",
            "DIRECTOR GENERAL",
            "Prof Univ Dr Mihai Popescu",
        ]

        plan = resolve_stamp_plan(path, stamp)

        assert plan.skipped is False
        assert plan.selected_pages_1based == [2]
        assert len(plan.placements) == 1
        assert plan.placements[0].page_index == 1
        assert "mihai popescu" in plan.placements[0].match.variant_found.lower()

    def test_all_valid_occurrences_uses_each_coherent_group_not_scattered(
        self, tmp_path
    ):
        path = str(tmp_path / "multiple_template_blocks.pdf")
        doc = fitz.open()
        scattered = doc.new_page()
        scattered.insert_text((50, 60), "Alpha Header", fontsize=10)
        scattered.insert_text((420, 500), "Beta Label", fontsize=10)

        page = doc.new_page()
        for y in (250, 430):
            page.insert_text((90, y), "Alpha Header", fontsize=10)
            page.insert_text((90, y + 20), "Beta Label", fontsize=10)
        doc.save(path)
        doc.close()

        stamp = StampConfig(name="Every Occurrence Template")
        stamp.sign_digitally = False
        stamp.placement.mode = "auto_detect"
        stamp.placement.page = "text_pages"
        stamp.placement.text_match_mode = "all_full"
        stamp.placement.text_occurrence_mode = "all_valid"
        stamp.placement.auto_detect.side = "bottom"
        stamp.placement.auto_detect.name_variants = ["Alpha Header", "Beta Label"]

        plan = resolve_stamp_plan(path, stamp)

        assert plan.skipped is False
        assert plan.selected_pages_1based == [2]
        assert len(plan.placements) == 2
        assert [p.page_index for p in plan.placements] == [1, 1]
        assert all("beta label" in p.match.variant_found.lower() for p in plan.placements)

    def test_all_valid_accepts_one_variant_spanning_multiple_lines(
        self, tmp_path
    ):
        path = str(tmp_path / "multiline_template_blocks.pdf")
        doc = fitz.open()
        scattered = doc.new_page()
        scattered.insert_text((50, 60), "Alpha Header", fontsize=10)
        scattered.insert_text((420, 500), "Beta Label", fontsize=10)

        page = doc.new_page()
        for y in (250, 430):
            page.insert_text((90, y), "Alpha Header", fontsize=10)
            page.insert_text((90, y + 20), "Beta Label", fontsize=10)
        doc.save(path)
        doc.close()

        stamp = StampConfig(name="Quoted Multiline Template")
        stamp.sign_digitally = False
        stamp.placement.mode = "auto_detect"
        stamp.placement.page = "text_pages"
        stamp.placement.text_match_mode = "any_full"
        stamp.placement.text_occurrence_mode = "all_valid"
        stamp.placement.auto_detect.side = "bottom"
        stamp.placement.auto_detect.name_variants = ["Alpha Header\nBeta Label"]

        plan = resolve_stamp_plan(path, stamp)

        assert plan.skipped is False
        assert plan.selected_pages_1based == [2]
        assert len(plan.placements) == 2
        assert [p.page_index for p in plan.placements] == [1, 1]
        assert all(
            "alpha header" in p.match.variant_found.lower()
            and "beta label" in p.match.variant_found.lower()
            for p in plan.placements
        )

    def test_one_digital_stamp_with_multiple_placements_signs_each_appearance(
        self, engine, tmp_path, monkeypatch
    ):
        path = str(tmp_path / "two_page_digital.pdf")
        doc = fitz.open()
        doc.new_page().insert_text((50, 100), "Page one", fontsize=12)
        doc.new_page().insert_text((50, 100), "Page two", fontsize=12)
        doc.save(path)
        doc.close()

        stamp = StampConfig(name="Digital Multi Placement")
        stamp.sign_digitally = True
        stamp.placement.mode = "fixed"
        stamp.placement.page = "all"
        doc_config = DocumentConfig(
            stamps=[DocumentStampEntry(stamp_config=stamp, enabled=True)],
            signing=SigningConfig(mode="pkcs11"),
        )

        engine.pkcs11.is_connected = True
        engine.pkcs11.signer = object()
        calls = []

        def fake_apply(input_path, output_path, signing, signer_obj, stamp_appearance=None):
            calls.append(stamp_appearance)
            shutil.copyfile(input_path, output_path)
            return f"Sig_{len(calls)}", "AA:BB"

        monkeypatch.setattr(engine, "_apply_digital_signature", fake_apply)
        output = str(tmp_path / "out.pdf")

        result = engine.sign_pdf(path, output, doc_config)

        assert result.success is True
        assert os.path.exists(output)
        assert len(calls) == 2
        assert [call["page"] for call in calls] == [0, 1]

    def test_all_valid_text_occurrences_sign_each_digital_appearance(
        self, engine, tmp_path, monkeypatch
    ):
        path = str(tmp_path / "two_valid_text_occurrences.pdf")
        doc = fitz.open()
        page = doc.new_page()
        for y in (250, 430):
            page.insert_text((90, y), "Alpha Header", fontsize=10)
            page.insert_text((90, y + 20), "Beta Label", fontsize=10)
        doc.save(path)
        doc.close()

        stamp = StampConfig(name="Digital Text Occurrences")
        stamp.sign_digitally = True
        stamp.placement.mode = "auto_detect"
        stamp.placement.page = "text_pages"
        stamp.placement.text_match_mode = "all_full"
        stamp.placement.text_occurrence_mode = "all_valid"
        stamp.placement.auto_detect.side = "bottom"
        stamp.placement.auto_detect.name_variants = ["Alpha Header", "Beta Label"]
        doc_config = DocumentConfig(
            stamps=[DocumentStampEntry(stamp_config=stamp, enabled=True)],
            signing=SigningConfig(mode="pkcs11"),
        )

        engine.pkcs11.is_connected = True
        engine.pkcs11.signer = object()
        calls = []

        def fake_apply(input_path, output_path, signing, signer_obj, stamp_appearance=None):
            calls.append(stamp_appearance)
            shutil.copyfile(input_path, output_path)
            return f"Sig_{len(calls)}", "AA:BB"

        monkeypatch.setattr(engine, "_apply_digital_signature", fake_apply)
        output = str(tmp_path / "out.pdf")

        result = engine.sign_pdf(path, output, doc_config)

        assert result.success is True
        assert os.path.exists(output)
        assert len(calls) == 2
        assert [call["page"] for call in calls] == [0, 0]

    def test_dry_run_batch_reports_template_skip_reason(
        self, engine, pdf_without_name, auto_detect_stamp
    ):
        stamp = auto_detect_stamp.clone()
        stamp.placement.page = "text_pages"
        stamp.placement.auto_detect.name_variants = ["Missing Template String"]
        doc_config = _make_doc_config(stamp)

        report = BatchSigner(engine).dry_run_batch([pdf_without_name], doc_config)

        assert report.successful == 0
        assert report.skipped == 1
        assert report.results[0].name_skipped is True
        assert "template string" in report.results[0].skip_reason or "stringul din template" in report.results[0].skip_reason


class TestBestMatchPageSelection:
    """best_match must choose the highest-scored occurrence, not page 1."""

    def _make_two_page_best_match_pdf(self, tmp_path):
        path = str(tmp_path / "best_match_two_pages.pdf")
        doc = fitz.open()
        first = doc.new_page()
        first.insert_text((50, 100), "Popescu Mihai", fontsize=12)

        second = doc.new_page()
        second.insert_text((50, 700), "Semnatura", fontsize=12)
        second.insert_text((50, 725), "Popescu Mihai", fontsize=12)
        doc.save(path)
        doc.close()
        return path

    def _best_match_stamp(self, sign_digitally=False):
        stamp = StampConfig(name="Best Match Stamp")
        stamp.sign_digitally = sign_digitally
        stamp.placement.mode = "auto_detect"
        stamp.placement.page = "best_match"
        stamp.placement.auto_detect.side = "bottom"
        stamp.placement.auto_detect.name_variants = ["Popescu Mihai"]
        return stamp

    def test_shared_plan_best_match_uses_highest_scored_page(self, tmp_path):
        path = self._make_two_page_best_match_pdf(tmp_path)
        stamp = self._best_match_stamp()

        plan = resolve_stamp_plan(path, stamp)

        assert plan.skipped is False
        assert plan.selected_pages_1based == [2]
        assert len(plan.placements) == 1
        assert plan.placements[0].page_index == 1
        assert plan.placements[0].match is not None

    def test_signing_best_match_uses_selected_page_not_first(
        self, engine, tmp_path, monkeypatch
    ):
        path = self._make_two_page_best_match_pdf(tmp_path)
        stamp = self._best_match_stamp(sign_digitally=True)
        doc_config = DocumentConfig(
            stamps=[DocumentStampEntry(stamp_config=stamp, enabled=True)],
            signing=SigningConfig(mode="pkcs11"),
        )

        engine.pkcs11.is_connected = True
        engine.pkcs11.signer = object()
        calls = []

        def fake_apply(input_path, output_path, signing, signer_obj, stamp_appearance=None):
            calls.append(stamp_appearance)
            shutil.copyfile(input_path, output_path)
            return f"Sig_{len(calls)}", "AA:BB"

        monkeypatch.setattr(engine, "_apply_digital_signature", fake_apply)
        output = str(tmp_path / "out.pdf")

        result = engine.sign_pdf(path, output, doc_config)

        assert result.success is True
        assert os.path.exists(output)
        assert len(calls) == 1
        assert calls[0]["page"] == 1

    def test_best_match_without_match_skips_file_without_first_page_fallback(
        self, engine, pdf_without_name, tmp_path
    ):
        stamp = self._best_match_stamp()
        stamp.placement.auto_detect.name_variants = ["Missing Template String"]
        output = str(tmp_path / "out.pdf")

        result = engine.sign_pdf(pdf_without_name, output, _make_doc_config(stamp))

        assert result.success is False
        assert result.name_skipped is True
        assert not os.path.exists(output)


class TestCancelAll:
    """CANCEL_ALL: should return error result."""

    def test_cancel_all(self, engine, pdf_without_name, auto_detect_stamp, tmp_path):
        doc_config = _make_doc_config(auto_detect_stamp)
        output = str(tmp_path / "output.pdf")

        def callback(*args):
            return NameNotFoundDecision(action=NameNotFoundAction.CANCEL_ALL)

        result = engine.sign_pdf(
            pdf_without_name, output, doc_config,
            name_not_found_callback=callback,
        )
        assert result.success is False
        assert result.error is not None
        assert "Anulat" in result.error or "Cancelled" in result.error


class TestCallbackArguments:
    """Verify callback receives correct arguments."""

    def test_callback_args(self, engine, pdf_without_name, auto_detect_stamp, tmp_path):
        doc_config = _make_doc_config(auto_detect_stamp)
        output = str(tmp_path / "output.pdf")

        received = {}

        def callback(filename, stamp_name, page_num, total_pages, variants):
            received['filename'] = filename
            received['stamp_name'] = stamp_name
            received['page_num'] = page_num
            received['total_pages'] = total_pages
            received['variants'] = variants
            return NameNotFoundDecision(action=NameNotFoundAction.SKIP_PAGE)

        engine.sign_pdf(
            pdf_without_name, output, doc_config,
            name_not_found_callback=callback,
        )
        assert received['filename'] == "no_name.pdf"
        assert received['stamp_name'] == "Test Stamp"
        assert received['page_num'] == 1
        assert received['total_pages'] == 1
        assert "Popescu Mihai" in received['variants']


class TestPlaceCustom:
    """PLACE_CUSTOM: stamp should be placed at custom coordinates."""

    def test_place_custom_creates_output(self, engine, pdf_without_name, auto_detect_stamp, tmp_path):
        doc_config = _make_doc_config(auto_detect_stamp)
        output = str(tmp_path / "output.pdf")

        def callback(*args):
            return NameNotFoundDecision(
                action=NameNotFoundAction.PLACE_CUSTOM,
                custom_x=100.0,
                custom_y=200.0,
            )

        result = engine.sign_pdf(
            pdf_without_name, output, doc_config,
            name_not_found_callback=callback,
        )
        assert result.success is True
        assert os.path.exists(output)
