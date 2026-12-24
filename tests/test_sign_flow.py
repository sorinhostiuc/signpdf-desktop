from types import SimpleNamespace
import os

from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSpinBox,
    QTextEdit,
    QWidget,
)

from src.gui.main_window import MainWindow
from src.core.signer import SigningResult
from src.core.converter import get_conversion_temp_dir
from src.core.stamp.model import DocumentConfig, DocumentStampEntry, StampConfig
from src.core.template import SigningTemplate
from src.gui.workers import (
    SigningWorker,
    apply_post_sign_verification,
    resolve_signing_output_target,
)


class _FakeButton:
    def __init__(self):
        self.enabled = None
        self.text = ""

    def setEnabled(self, value):
        self.enabled = value

    def setText(self, value):
        self.text = value


class _FakeFileList:
    def __init__(self, count):
        self._count = count

    def count(self):
        return self._count


class _FakeCombo:
    def __init__(self, data=None, text=""):
        self._data = data
        self._text = text

    def currentData(self):
        return self._data

    def currentText(self):
        return self._text


class _FakeStampRepo:
    def __init__(self, stamps):
        self._stamps = stamps

    def all(self):
        return {name: stamp.clone() for name, stamp in self._stamps.items()}

    fresh = all


class _FakeDataCombo:
    def __init__(self, items):
        self._items = list(items)
        self.index = 0

    def count(self):
        return len(self._items)

    def itemData(self, index):
        return self._items[index]

    def setCurrentIndex(self, index):
        self.index = index

    def currentData(self):
        return self._items[self.index]


class _FakeSegment:
    def __init__(self):
        self.index = None

    def set_current(self, index):
        self.index = index


class _FakeLineEdit:
    def __init__(self, text=""):
        self._text = text

    def text(self):
        return self._text


class _FakeStatus:
    def __init__(self):
        self.text = ""
        self.variant = ""

    def set_text(self, value):
        self.text = value

    def set_variant(self, value):
        self.variant = value


def _window_for_sign_button(manual=True, template_id=None, templates=None, stamps=None):
    window = MainWindow.__new__(MainWindow)
    window.file_list = _FakeFileList(1)
    window.btn_sign = _FakeButton()
    window.template_combo = _FakeCombo(template_id)
    window.stamp_combo = _FakeCombo(text="Stamp")
    window._templates = templates or {}
    window.stamps = stamps or {}
    window.pkcs11 = SimpleNamespace(is_connected=False)
    window.p12_edit = _FakeLineEdit("")
    window.p12_label = _FakeStatus()
    window.sign_mode_status = _FakeStatus()
    window._cloud_adapter = None
    window._cloud_cert = None
    window._signing_in_progress = False
    window._is_manual_control = lambda: manual
    window._get_current_stamp = lambda: SimpleNamespace(name="Stamp")
    window._get_current_signing_mode = lambda: "visual_only"
    window._set_sign_button_style = lambda variant: setattr(window, "_button_variant", variant)
    return window


def _window_for_conditions():
    window = MainWindow.__new__(MainWindow)
    window._tm_cond_rules_data = [{"id": "r1", "pattern": "Label only"}]
    window._tm_cond_current_row = 0
    window._tm_cond_loading = False
    window._tm_cond_populating = False
    window._tm_cond_list = QListWidget()
    window._tm_cond_list.addItem(QListWidgetItem())
    window._tm_cond_list.setCurrentRow(0)
    window._tm_cond_detail = QWidget()
    window._tm_cond_empty = QLabel()
    window._tm_cond_enabled_check = QCheckBox()
    window._tm_cond_enabled_check.setChecked(True)
    window._tm_cond_priority_spin = QSpinBox()
    window._tm_cond_priority_spin.setRange(-9999, 9999)
    window._tm_cond_pattern_edit = QLineEdit("Label only")
    window._tm_cond_name_variants = QTextEdit()
    window._tm_cond_string_variants = QTextEdit()
    window._tm_cond_negate = QComboBox()
    window._tm_cond_negate.addItem("Contains", False)
    window._tm_cond_negate.addItem("Does not contain", True)
    window._tm_cond_action = QComboBox()
    window._tm_cond_action.addItem("Sign", "sign")
    window._tm_cond_action.addItem("Skip", "skip")
    window._tm_cond_stamp = QComboBox()
    window._tm_cond_stamp.addItem("Inherit", "")
    window._tm_cond_stamp.addItem("Stamp", "Stamp")
    window._tm_cond_placement = QComboBox()
    window._tm_cond_placement.addItem("Inherit", "inherit")
    window._tm_cond_placement.addItem("Auto", "auto_detect")
    window._tm_cond_placement.addItem("Fixed", "fixed")
    window._tm_cond_side = QComboBox()
    window._tm_cond_side.addItem("Inherit", "")
    window._tm_cond_side.addItem("Right", "right")
    window._tm_cond_offset_x = QDoubleSpinBox()
    window._tm_cond_offset_y = QDoubleSpinBox()
    window._tm_cond_anchor = QComboBox()
    window._tm_cond_anchor.addItem("Inherit", "")
    window._tm_cond_anchor.addItem("Bottom-right", "bottom-right")
    window._tm_cond_margin_x = QDoubleSpinBox()
    window._tm_cond_margin_y = QDoubleSpinBox()
    window._tm_cond_scale = QDoubleSpinBox()
    window._tm_cond_scale.setRange(0.0, 3.0)
    window._tm_cond_page = QComboBox()
    window._tm_cond_page.addItem("Inherit", "")
    window._tm_cond_page.addItem("Best match", "best_match")
    window._tm_cond_auto_box = QWidget()
    window._tm_cond_fixed_box = QWidget()
    window._tm_cond_validation_label = QLabel(window._tm_cond_detail)
    return window


def test_manual_sign_button_does_not_require_template():
    window = _window_for_sign_button(manual=True, template_id=None, templates={})

    MainWindow._update_sign_button(window)

    assert window.btn_sign.enabled is True


def test_conditions_skip_keeps_matching_fields_editable(qapp):
    window = _window_for_conditions()

    window._tm_cond_action.setCurrentIndex(window._tm_cond_action.findData("skip"))
    MainWindow._tm_on_cond_action_changed(window)

    assert window._tm_cond_name_variants.isEnabled() is True
    assert window._tm_cond_string_variants.isEnabled() is True
    assert window._tm_cond_stamp.isEnabled() is False
    assert window._tm_cond_placement.isEnabled() is False


def test_conditions_save_requires_real_match_variants(qapp):
    window = _window_for_conditions()

    assert MainWindow._tm_get_cond_rules(window) == []

    window._tm_cond_name_variants.setPlainText("case-a\ncase-b")
    window._tm_cond_string_variants.setPlainText("loc de semnatura")
    window._tm_cond_priority_spin.setValue(20)
    window._tm_cond_page.setCurrentIndex(window._tm_cond_page.findData("best_match"))

    rules = MainWindow._tm_get_cond_rules(window)

    assert len(rules) == 1
    assert rules[0]["name_variants"] == ["case-a", "case-b"]
    assert rules[0]["string_variants"] == ["loc de semnatura"]
    assert rules[0]["priority"] == 20
    assert rules[0]["page_selection"] == "best_match"


def test_conditions_save_supports_quoted_multiline_pdf_variant(qapp):
    window = _window_for_conditions()

    window._tm_cond_string_variants.setPlainText('"Alpha Header\nBeta Label"')

    rules = MainWindow._tm_get_cond_rules(window)

    assert len(rules) == 1
    assert rules[0]["string_variants"] == ["Alpha Header\nBeta Label"]


def test_conditions_validation_warns_for_label_only_rule(qapp):
    window = _window_for_conditions()

    MainWindow._tm_update_cond_validation(window)

    assert window._tm_cond_validation_label.isHidden() is False

    window._tm_cond_string_variants.setPlainText("loc de semnatura")
    MainWindow._tm_update_cond_validation(window)

    assert window._tm_cond_validation_label.isHidden() is True


def test_conditional_skip_result_carries_rule_reason(qapp):
    window = _window_for_conditions()
    rule = SimpleNamespace(pattern="Do not sign this case", id="r1")

    result = MainWindow._conditional_skip_result(window, "/tmp/case.pdf", rule)

    assert result.name_skipped is True
    assert result.filename == "case.pdf"
    assert "Do not sign this case" in result.skip_reason


def test_main_window_does_not_create_parentless_orphan_widgets(tmp_path, monkeypatch, qapp):
    from src.core.repositories import StampRepository, TemplateRepository

    before = set(QApplication.topLevelWidgets())
    monkeypatch.setenv("HOME", str(tmp_path))
    StampRepository._instance = None
    TemplateRepository._instance = None

    window = MainWindow()
    try:
        window.show()
        qapp.processEvents()
        parentless = [
            widget for widget in QApplication.topLevelWidgets()
            if widget not in before and widget is not window and widget.parent() is None
        ]
        assert parentless == []
    finally:
        window.close()
        StampRepository._instance = None
        TemplateRepository._instance = None


def test_template_sign_button_requires_selected_template():
    window = _window_for_sign_button(manual=False, template_id=None, templates={})

    MainWindow._update_sign_button(window)

    assert window.btn_sign.enabled is False


def test_template_sign_button_accepts_template_stamp():
    template = SimpleNamespace(stamp_name="Stamp")
    window = _window_for_sign_button(
        manual=False,
        template_id="tpl",
        templates={"tpl": template},
        stamps={"Stamp": SimpleNamespace(name="Stamp")},
    )

    MainWindow._update_sign_button(window)

    assert window.btn_sign.enabled is True


def test_saved_sign_approach_restores_template_mode():
    window = MainWindow.__new__(MainWindow)
    window.settings = SimpleNamespace(default_sign_approach="template")

    assert MainWindow._saved_sign_approach_index(window) == 1


def test_legacy_stamp_sign_approach_restores_manual_mode():
    window = MainWindow.__new__(MainWindow)
    window.settings = SimpleNamespace(default_sign_approach="stamp")

    assert MainWindow._saved_sign_approach_index(window) == 0


def test_signing_mode_selection_uses_item_data_not_combo_index():
    window = MainWindow.__new__(MainWindow)
    window.sign_mode_combo = _FakeDataCombo(["auto", "pkcs11", "p12", "cloud", "visual_only"])
    window.sign_mode_seg = _FakeSegment()

    selected = MainWindow._set_signing_mode_combo_data(window, "visual_only")

    assert selected == "visual_only"
    assert window.sign_mode_combo.currentData() == "visual_only"
    assert window.sign_mode_seg.index == 3


def test_self_signed_p12_warning_skipped_when_auto_uses_token(tmp_path, monkeypatch):
    import src.gui.main_window as main_window_module

    window = MainWindow.__new__(MainWindow)
    window.settings = SimpleNamespace(auto_signing_preference="token_first")
    window.pkcs11 = SimpleNamespace(is_connected=True)
    p12_path = tmp_path / "generated.p12"
    p12_path.write_bytes(b"placeholder")
    window._is_generated_self_signed_p12_path = lambda path: True
    called = {"question": False}

    def fake_question(*args, **kwargs):
        called["question"] = True
        return False

    monkeypatch.setattr(main_window_module, "_styled_question", fake_question)

    assert MainWindow._confirm_self_signed_p12_use(window, "auto", str(p12_path)) is True
    assert called["question"] is False


def test_auto_signing_preference_can_choose_p12_over_connected_token(tmp_path):
    window = MainWindow.__new__(MainWindow)
    window.settings = SimpleNamespace(auto_signing_preference="p12_first")
    window.pkcs11 = SimpleNamespace(is_connected=True)
    window._log = lambda message: None
    p12_path = tmp_path / "real.p12"
    p12_path.write_bytes(b"placeholder")

    assert MainWindow._resolve_effective_signing_mode(window, "auto", str(p12_path)) == "p12"
    assert MainWindow._will_use_p12_for_signing(window, "auto", str(p12_path)) is True


def test_auto_signing_preference_falls_back_to_token_when_p12_missing():
    window = MainWindow.__new__(MainWindow)
    window.settings = SimpleNamespace(auto_signing_preference="p12_first")
    window.pkcs11 = SimpleNamespace(is_connected=True)
    window._log = lambda message: None

    assert MainWindow._resolve_effective_signing_mode(window, "auto", "") == "pkcs11"


def test_preflight_warns_before_signing_pdf_already_signed_by_user(tmp_path, monkeypatch):
    import src.gui.main_window as main_window_module

    pdf_path = tmp_path / "case.pdf"
    pdf_path.write_bytes(b"%PDF-1.7\n% placeholder")
    window = MainWindow.__new__(MainWindow)
    window._get_user_identifiers = lambda: ["POPESCU"]
    seen = {}

    def fake_is_signed_by_user(path, identifiers):
        seen["path"] = path
        seen["identifiers"] = list(identifiers)
        return True

    def fake_question(parent, title, message):
        seen["message"] = message
        return False

    monkeypatch.setattr("src.core.sig_verifier.is_signed_by_user", fake_is_signed_by_user)
    monkeypatch.setattr(main_window_module, "_styled_question", fake_question)

    assert MainWindow._confirm_signing_already_signed_by_user(window, [str(pdf_path)]) is False
    assert seen["path"] == str(pdf_path)
    assert seen["identifiers"] == ["POPESCU"]
    assert "case.pdf" in seen["message"]


def test_sidebar_ready_variant_follows_certificate_source(tmp_path):
    p12_path = tmp_path / "cert.p12"
    p12_path.write_bytes(b"placeholder")
    window = MainWindow.__new__(MainWindow)
    window.settings = SimpleNamespace(
        signing_mode="auto",
        p12_path="",
        auto_signing_preference="token_first",
    )
    window.p12_edit = _FakeLineEdit(str(p12_path))
    window._cloud_adapter = None
    window._cloud_cert = None

    window.pkcs11 = SimpleNamespace(is_connected=True)
    window._get_current_signing_mode = lambda: "auto"
    assert MainWindow._sidebar_signing_source_variant(window) == "token"

    window.pkcs11 = SimpleNamespace(is_connected=False)
    assert MainWindow._sidebar_signing_source_variant(window) == "p12"

    window.p12_edit = _FakeLineEdit("")
    assert MainWindow._sidebar_signing_source_variant(window) == "visual"


def test_sidebar_ready_variant_respects_auto_p12_priority(tmp_path):
    p12_path = tmp_path / "cert.p12"
    p12_path.write_bytes(b"placeholder")
    window = MainWindow.__new__(MainWindow)
    window.settings = SimpleNamespace(
        signing_mode="auto",
        p12_path="",
        auto_signing_preference="p12_first",
    )
    window.p12_edit = _FakeLineEdit(str(p12_path))
    window._cloud_adapter = None
    window._cloud_cert = None
    window.pkcs11 = SimpleNamespace(is_connected=True)
    window._get_current_signing_mode = lambda: "auto"

    assert MainWindow._sidebar_signing_source_variant(window) == "p12"
    assert MainWindow._sidebar_signing_source_label(window, compact=True) == "Digital"


def test_auto_mode_without_token_or_p12_resolves_to_visual_only():
    window = MainWindow.__new__(MainWindow)
    window.settings = SimpleNamespace(auto_signing_preference="token_first")
    window.pkcs11 = SimpleNamespace(is_connected=False)
    window._cloud_adapter = None
    window._cloud_cert = None
    window._log = lambda message: None

    assert MainWindow._resolve_effective_signing_mode(window, "auto", "") == "visual_only"


def test_cloud_mode_resolves_to_visual_until_pdf_engine_is_implemented():
    window = MainWindow.__new__(MainWindow)
    window.pkcs11 = SimpleNamespace(is_connected=False)
    window._cloud_adapter = object()
    window._cloud_cert = object()
    seen = []
    window._log = seen.append

    assert MainWindow._resolve_effective_signing_mode(window, "cloud", "") == "visual_only"
    assert any("Cloud" in message for message in seen)


def test_qualified_profile_blocks_visual_fallback(monkeypatch):
    import src.gui.main_window as main_window_module

    window = MainWindow.__new__(MainWindow)
    window.settings = SimpleNamespace(
        pades_profile="standard",
        qualified_signing_enabled=True,
        qualified_require_tsa=True,
        qualified_require_ltv=False,
        tsa_url="http://timestamp.example",
        tsa_urls=["http://timestamp.example"],
    )
    window.pkcs11 = SimpleNamespace(is_connected=False)
    window._is_generated_self_signed_p12_path = lambda path: False
    seen = {"warning": "", "log": ""}
    window._log = lambda message: seen.__setitem__("log", message)

    def fake_warning(parent, title, message):
        seen["warning"] = message

    monkeypatch.setattr(main_window_module, "_styled_warning", fake_warning)

    assert MainWindow._confirm_qualified_signing_preflight(window, "auto", "visual_only", "") is False
    assert "visual" in seen["warning"].lower()
    assert seen["log"]


def test_pades_profiles_derive_effective_evidence_policy():
    window = MainWindow.__new__(MainWindow)
    window.settings = SimpleNamespace(
        pades_profile="standard",
        enable_ltv=False,
        qualified_signing_enabled=False,
        qualified_require_tsa=False,
        qualified_require_ltv=False,
    )

    assert MainWindow._qualified_guard_enabled(window) is False
    assert MainWindow._require_tsa_for_signing(window) is False
    assert MainWindow._effective_ltv_enabled(window) is False

    window.settings.pades_profile = "timestamp_required"
    assert MainWindow._qualified_guard_enabled(window) is False
    assert MainWindow._require_tsa_for_signing(window) is True
    assert MainWindow._effective_ltv_enabled(window) is False

    window.settings.pades_profile = "ltv_required"
    assert MainWindow._qualified_guard_enabled(window) is False
    assert MainWindow._require_tsa_for_signing(window) is True
    assert MainWindow._effective_ltv_enabled(window) is True

    window.settings.pades_profile = "qualified_strict"
    assert MainWindow._qualified_guard_enabled(window) is True
    assert MainWindow._require_tsa_for_signing(window) is True
    assert MainWindow._effective_ltv_enabled(window) is True


def test_pades_timestamp_profile_blocks_visual_fallback_without_qualified_guard(monkeypatch):
    import src.gui.main_window as main_window_module

    window = MainWindow.__new__(MainWindow)
    window.settings = SimpleNamespace(
        pades_profile="timestamp_required",
        enable_ltv=False,
        qualified_signing_enabled=False,
        qualified_require_tsa=False,
        qualified_require_ltv=False,
        tsa_url="",
        tsa_urls=[],
    )
    seen = {"warning": "", "log": ""}
    window._log = lambda message: seen.__setitem__("log", message)

    def fake_warning(parent, title, message):
        seen["warning"] = message

    monkeypatch.setattr(main_window_module, "_styled_warning", fake_warning)

    assert MainWindow._confirm_qualified_signing_preflight(window, "auto", "visual_only", "") is False
    assert "PAdES" in seen["warning"] or "timestamp" in seen["warning"].lower()
    assert "policy" in seen["log"].lower() or "politic" in seen["log"].lower()


def test_explicit_visual_signing_bypasses_pades_preflight(monkeypatch):
    import src.gui.main_window as main_window_module

    window = MainWindow.__new__(MainWindow)
    window.settings = SimpleNamespace(
        pades_profile="timestamp_required",
        enable_ltv=False,
        qualified_signing_enabled=False,
        qualified_require_tsa=False,
        qualified_require_ltv=False,
        tsa_url="",
        tsa_urls=[],
    )
    seen = {"warning": False}
    window._log = lambda message: None

    def fake_warning(parent, title, message):
        seen["warning"] = True

    monkeypatch.setattr(main_window_module, "_styled_warning", fake_warning)

    assert MainWindow._confirm_qualified_signing_preflight(
        window, "visual_only", "visual_only", ""
    ) is True
    assert seen["warning"] is False


def test_explicit_visual_signing_bypasses_qualified_certificate_guard(monkeypatch):
    """Visual-only signing must never be blocked by the qualified guard.

    The guard exists to protect *cryptographic* signatures. A visual stamp has
    no certificate, so demanding a qualified one just cancels the signing and
    the user gets no stamp at all.
    """
    import src.gui.main_window as main_window_module

    window = MainWindow.__new__(MainWindow)
    window.settings = SimpleNamespace(
        pades_profile="qualified_strict",
        enable_ltv=False,
        qualified_signing_enabled=True,
        qualified_require_tsa=True,
        qualified_require_ltv=True,
        tsa_url="http://timestamp.example",
        tsa_urls=["http://timestamp.example"],
    )
    window.pkcs11 = SimpleNamespace(is_connected=False)
    seen = {"warning": False}
    window._log = lambda message: None

    def fake_warning(parent, title, message):
        seen["warning"] = True

    monkeypatch.setattr(main_window_module, "_styled_warning", fake_warning)

    assert MainWindow._confirm_qualified_signing_preflight(
        window, "visual_only", "visual_only", ""
    ) is True
    assert MainWindow._confirm_qualified_certificate_status(
        window, "visual_only", "", ""
    ) is True
    assert seen["warning"] is False


def test_visual_mode_disables_pades_evidence_flags():
    window = MainWindow.__new__(MainWindow)
    window.settings = SimpleNamespace(
        pades_profile="ltv_required",
        enable_ltv=True,
        qualified_signing_enabled=False,
        qualified_require_tsa=False,
        qualified_require_ltv=False,
    )

    assert MainWindow._effective_ltv_enabled_for_mode(window, "visual_only") is False
    assert MainWindow._require_tsa_for_mode(window, "visual_only") is False
    assert MainWindow._effective_ltv_enabled_for_mode(window, "pkcs11") is True
    assert MainWindow._require_tsa_for_mode(window, "pkcs11") is True


def test_connected_pkcs11_signer_is_not_reported_as_visual_when_metadata_missing():
    window = MainWindow.__new__(MainWindow)
    window.settings = SimpleNamespace(
        signing_mode="pkcs11",
        p12_path="",
        pkcs11_cert_label="Selected token cert",
        pkcs11_token_label="",
    )
    window.pkcs11 = SimpleNamespace(is_connected=True, signer=object())

    status = MainWindow._active_certificate_status(window, "pkcs11", "")

    assert status.available is True
    assert status.source == "pkcs11"
    assert status.classification == "unknown"
    assert "Selected token cert" in status.compact_summary()
    assert "No certificate active" not in status.compact_summary()


def test_dynamic_xfa_pdf_blocks_visual_signing_preflight(monkeypatch):
    import src.gui.main_window as main_window_module

    window = MainWindow.__new__(MainWindow)
    seen = {"warning": "", "log": ""}
    window._log = lambda message: seen.__setitem__("log", message)

    def fake_warning(parent, title, message):
        seen["warning"] = message

    monkeypatch.setattr(main_window_module, "_styled_warning", fake_warning)
    monkeypatch.setattr(
        main_window_module,
        "inspect_pdf_features",
        lambda path: SimpleNamespace(path=path, is_dynamic_xfa=True),
    )

    assert MainWindow._confirm_dynamic_xfa_pdfs_for_mode(
        window, ["/tmp/dynamic-xfa.pdf"], "visual_only"
    ) is False
    assert "dynamic-xfa.pdf" in seen["warning"]
    assert seen["log"]


def test_dynamic_xfa_pdf_allows_container_signing_preflight(monkeypatch):
    import src.gui.main_window as main_window_module

    window = MainWindow.__new__(MainWindow)
    seen = {"warning": "", "log": ""}
    window._log = lambda message: seen.__setitem__("log", message)

    def fake_warning(parent, title, message):
        seen["warning"] = message

    monkeypatch.setattr(main_window_module, "_styled_warning", fake_warning)
    monkeypatch.setattr(
        main_window_module,
        "inspect_pdf_features",
        lambda path: SimpleNamespace(path=path, is_dynamic_xfa=True),
    )

    assert MainWindow._confirm_dynamic_xfa_pdfs_for_mode(
        window, ["/tmp/dynamic-xfa.pdf"], "pkcs11"
    ) is True
    assert seen["warning"] == ""
    assert "dynamic-xfa.pdf" in seen["log"]


def test_signing_result_policy_summary_includes_timestamp_and_ltv():
    result = SigningResult("case.pdf")
    result.signer_label = "Digital (real.p12)"
    result.pades_profile = "ltv_required"
    result.tsa_required = True
    result.timestamped = True
    result.tsa_url_used = "http://timestamp.example"
    result.ltv_requested = True
    result.ltv_applied = True
    result.subfilter = "ETSI.CAdES.detached"
    result.cert_fingerprint = "AA:BB"

    text = MainWindow._signing_result_policy_summary(result)

    assert "Digital" in text
    assert "profile=ltv_required" in text
    assert "TSA required" in text
    assert "http://timestamp.example" in text
    assert "LTV applied" in text
    assert "AA:BB" in text


def test_post_sign_verification_checks_all_signatures_and_required_timestamps():
    result = SigningResult("case.pdf")
    result.tsa_required = True
    verification = SimpleNamespace(
        signatures=[
            SimpleNamespace(
                field_name="Sig_1",
                integrity_ok=True,
                signature_valid=True,
                has_timestamp=True,
                status_summary="ok",
                error="",
            ),
            SimpleNamespace(
                field_name="Sig_2",
                integrity_ok=True,
                signature_valid=True,
                has_timestamp=False,
                status_summary="ok",
                error="",
            ),
        ],
        error="",
    )

    apply_post_sign_verification(result, verification)

    assert result.signature_count == 2
    assert result.timestamp_count == 1
    assert result.timestamped is False
    assert result.verify_ok is False
    assert "missing timestamp" in result.verify_error
    assert "new timestamp 1/2" in result.verify_details


def test_post_sign_verification_does_not_require_timestamps_on_old_signatures():
    result = SigningResult("case.pdf")
    result.tsa_required = True
    result.created_signature_fields = ["Sig_2"]
    verification = SimpleNamespace(
        signatures=[
            SimpleNamespace(
                field_name="Sig_1",
                integrity_ok=True,
                signature_valid=True,
                has_timestamp=False,
                status_summary="ok",
                error="",
            ),
            SimpleNamespace(
                field_name="Sig_2",
                integrity_ok=True,
                signature_valid=True,
                has_timestamp=True,
                status_summary="ok",
                error="",
            ),
        ],
        error="",
    )

    apply_post_sign_verification(result, verification)

    assert result.verify_ok is True
    assert result.timestamped is True
    assert result.new_signature_count == 1
    assert result.new_timestamp_count == 1
    assert result.policy_issues == []
    assert "new timestamp 1/1" in result.verify_details


def test_post_sign_verification_reports_any_invalid_signature():
    result = SigningResult("case.pdf")
    verification = SimpleNamespace(
        signatures=[
            SimpleNamespace(
                field_name="Sig_1",
                integrity_ok=True,
                signature_valid=True,
                has_timestamp=True,
                status_summary="ok",
                error="",
            ),
            SimpleNamespace(
                field_name="Sig_2",
                integrity_ok=True,
                signature_valid=False,
                has_timestamp=True,
                status_summary="semnatura invalida",
                error="",
            ),
        ],
        error="",
    )

    apply_post_sign_verification(result, verification)

    assert result.verify_ok is False
    assert "Sig_2" in result.verify_error
    assert "ISSUES DETECTED" in result.verify_details


def test_build_template_stamp_does_not_mutate_global_stamp():
    source_stamp = StampConfig(name="Stamp")
    source_stamp.placement.mode = "fixed"
    source_stamp.placement.override_x = 123
    source_stamp.placement.override_y = 456
    source_stamp.placement.page_positions = {3: (10, 20)}

    window = MainWindow.__new__(MainWindow)
    window.stamps = {"Stamp": source_stamp}
    window.stamp_combo = _FakeCombo(text="Stamp")
    window.settings = SimpleNamespace(name_variants=[])
    window._log = lambda message: None

    template = SigningTemplate(
        stamp_name="Stamp",
        use_auto_detect=True,
        auto_detect_side="left",
        auto_detect_offset_x=7,
        auto_detect_offset_y=2,
        page_selection="custom_selection",
        selected_pages=[2],
        scale=1.4,
        rotation=90,
        name_variants=["Needle"],
        text_match_mode="all_partial",
        text_occurrence_mode="all_valid",
    )

    built = MainWindow._build_template_stamp(window, template)

    assert built is not source_stamp
    assert built.placement.mode == "auto_detect"
    assert built.placement.auto_detect.side == "left"
    assert built.placement.auto_detect.offset_x == 7
    assert built.placement.auto_detect.offset_y == 2
    assert built.placement.auto_detect.name_variants == ["Needle"]
    assert built.placement.page == "custom_selection"
    assert built.placement.text_match_mode == "all_partial"
    assert built.placement.text_occurrence_mode == "all_valid"
    assert built.placement.selected_pages == [2]
    assert built.scale == 1.4
    assert built.rotation == 90
    assert built.placement.override_x is None
    assert built.placement.override_y is None
    assert built.placement.page_positions == {}

    assert source_stamp.placement.mode == "fixed"
    assert source_stamp.placement.override_x == 123
    assert source_stamp.placement.override_y == 456
    assert source_stamp.placement.page_positions == {3: (10, 20)}
    assert source_stamp.rotation == 0


def test_apply_template_keeps_template_occurrence_mode_for_condition():
    from src.core.signing_rules import ConditionalRule

    source_stamp = StampConfig(name="Stamp")
    source_stamp.placement.text_occurrence_mode = "best"

    window = MainWindow.__new__(MainWindow)
    window.stamps = {"Stamp": source_stamp}
    window._stamp_repo = _FakeStampRepo(window.stamps)
    window.stamp_combo = _FakeCombo(text="Stamp")
    window.settings = SimpleNamespace(name_variants=[])
    window._is_manual_control = lambda: False
    window._navigate_preview_to_page = lambda _page_sel: None
    window._log = lambda _message: None
    window._update_sign_button = lambda: None

    template = SigningTemplate(
        name="Template",
        stamp_name="Stamp",
        use_auto_detect=True,
        page_selection="text_pages",
        name_variants=["Base"],
        text_match_mode="any_full",
        text_occurrence_mode="all_valid",
    )
    cond_rule = ConditionalRule(
        pattern="PDF block",
        use_auto_detect=True,
        page_selection="text_pages",
        string_variants=["Alpha Header\nBeta Label"],
    )

    MainWindow._apply_template(window, template, forced_cond_rule=cond_rule)

    applied = window.stamps["Stamp"]
    assert applied.placement.text_match_mode == "any_full"
    assert applied.placement.text_occurrence_mode == "all_valid"
    assert applied.placement.auto_detect.name_variants == ["Alpha Header\nBeta Label"]


def test_resolve_signing_output_target_overwrites_original_pdf(tmp_path):
    pdf_path = str(tmp_path / "contract.pdf")

    source_path, output_path, overwrite_source, output_dir = resolve_signing_output_target(
        pdf_path,
        str(tmp_path / "ignored-output"),
        overwrite_original=True,
    )

    assert source_path == pdf_path
    assert output_path == pdf_path
    assert overwrite_source is True
    assert output_dir == str(tmp_path)


def test_resolve_signing_output_target_keeps_original_name_in_output_dir(tmp_path):
    pdf_path = str(tmp_path / "contract.pdf")
    output_dir = tmp_path / "signed"

    _, output_path, overwrite_source, _ = resolve_signing_output_target(
        pdf_path,
        str(output_dir),
        overwrite_original=False,
    )

    assert output_path == str(output_dir / "contract.pdf")
    assert overwrite_source is False


def test_resolve_signing_output_target_does_not_overwrite_converted_sources(tmp_path):
    converted_pdf = str(tmp_path / "conversion" / "case.pdf")
    original_docx = str(tmp_path / "case.docx")

    source_path, output_path, overwrite_source, output_dir = resolve_signing_output_target(
        converted_pdf,
        str(tmp_path / "ignored-output"),
        original_paths_map={converted_pdf: original_docx},
        overwrite_original=True,
    )

    assert source_path == original_docx
    assert output_path == str(tmp_path / "case.pdf")
    assert overwrite_source is False
    assert output_dir == str(tmp_path)


def test_signing_worker_uses_per_file_doc_configs(tmp_path, qapp):
    records = []

    class _Engine:
        def sign_pdf(self, pdf_path, output_path, doc_config, **_kwargs):
            records.append([entry.stamp_config.name for entry in doc_config.stamps])
            result = SigningResult(filename=pdf_path)
            result.success = True
            return result

    pdf_a = str(tmp_path / "a.pdf")
    pdf_b = str(tmp_path / "b.pdf")
    open(pdf_a, "wb").close()
    open(pdf_b, "wb").close()
    cfg_a = DocumentConfig(stamps=[
        DocumentStampEntry(stamp_config=StampConfig(name="A"), enabled=True),
    ])
    cfg_b = DocumentConfig(stamps=[
        DocumentStampEntry(stamp_config=StampConfig(name="B"), enabled=True),
    ])

    worker = SigningWorker(
        _Engine(),
        [pdf_a, pdf_b],
        "",
        cfg_a,
        doc_configs_by_path={pdf_a: cfg_a, pdf_b: cfg_b},
    )

    worker.run()

    assert records == [["A"], ["B"]]


def test_signing_worker_ignores_conversion_temp_output_dir(tmp_path, qapp):
    output_paths = []

    class _Engine:
        def sign_pdf(self, pdf_path, output_path, doc_config, **_kwargs):
            output_paths.append(output_path)
            result = SigningResult(filename=pdf_path)
            result.success = True
            return result

    conversion_dir = get_conversion_temp_dir()
    os.makedirs(conversion_dir, exist_ok=True)
    pdf_path = os.path.join(conversion_dir, f"{tmp_path.name}_case.pdf")
    open(pdf_path, "wb").close()
    original_docx = tmp_path / "case.docx"
    original_docx.write_text("placeholder")
    cfg = DocumentConfig(stamps=[
        DocumentStampEntry(stamp_config=StampConfig(name="Stamp"), enabled=True),
    ])

    worker = SigningWorker(
        _Engine(),
        [pdf_path],
        conversion_dir,
        cfg,
        original_paths_map={pdf_path: str(original_docx)},
    )

    try:
        worker.run()
    finally:
        if os.path.exists(pdf_path):
            os.remove(pdf_path)

    assert output_paths == [str(tmp_path / "case.pdf")]
