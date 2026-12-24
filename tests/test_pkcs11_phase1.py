from src.core.pkcs11_catalog import (
    DiscoveredPKCS11Library,
    discover_pkcs11_libraries,
    iter_qualified_provider_profiles,
    linux_native_library_candidates,
    macos_native_library_candidates,
    p11_kit_library_candidates,
    qualified_provider_by_id,
    score_pkcs11_libraries,
    windows_native_library_candidates,
)
from src.core.config import AppSettings
from src.core.pkcs11_diagnostics import run_pkcs11_diagnostics
from src.core.pkcs11_manager import PKCS11CertificateInfo, PKCS11SlotInfo
from src.core.pkcs11_support_bundle import create_pkcs11_support_bundle


def test_discover_pkcs11_libraries_includes_configured_existing_path(monkeypatch):
    monkeypatch.setattr("os.path.isfile", lambda path: path == "/tmp/vendor.so")
    monkeypatch.setattr("src.core.pkcs11_catalog.p11_kit_library_candidates", lambda key=None: [])
    monkeypatch.setenv("SIGNPDF_PKCS11_PATHS", "")

    libs = discover_pkcs11_libraries(["/tmp/vendor.so"])

    assert libs[0].path == "/tmp/vendor.so"
    assert libs[0].exists is True
    assert libs[0].source == "configured"


def test_p11_kit_library_candidates_parse_module_files(tmp_path, monkeypatch):
    module_dir = tmp_path / "modules"
    module_dir.mkdir()
    (module_dir / "opensc.module").write_text(
        "# comment\nmodule: /usr/lib/opensc-pkcs11.so\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("src.core.pkcs11_catalog._p11_kit_module_dirs", lambda key=None: [module_dir])
    monkeypatch.setattr("os.path.isfile", lambda path: path == "/usr/lib/opensc-pkcs11.so")

    libs = p11_kit_library_candidates("linux")

    assert len(libs) == 1
    assert libs[0].path == "/usr/lib/opensc-pkcs11.so"
    assert libs[0].exists is True
    assert libs[0].source.startswith("p11-kit:")


def test_macos_native_library_candidates_scan_frameworks(tmp_path):
    framework_lib = (
        tmp_path
        / "eToken.framework"
        / "Versions"
        / "Current"
        / "libeTPkcs11.dylib"
    )
    framework_lib.parent.mkdir(parents=True)
    framework_lib.write_bytes(b"")

    libs = macos_native_library_candidates([tmp_path])

    assert len(libs) == 1
    assert libs[0].path == str(framework_lib)
    assert libs[0].source == "macos-native"
    assert libs[0].profile_name == "Thales/SafeNet eToken"


def test_windows_native_library_candidates_scan_install_dirs(tmp_path, monkeypatch):
    dll = tmp_path / "OpenSC Project" / "OpenSC" / "pkcs11" / "opensc-pkcs11.dll"
    dll.parent.mkdir(parents=True)
    dll.write_bytes(b"")
    monkeypatch.setattr("src.core.pkcs11_catalog._windows_registry_pkcs11_candidates", lambda: [])

    libs = windows_native_library_candidates([tmp_path])

    assert len(libs) == 1
    assert libs[0].path == str(dll)
    assert libs[0].source == "windows-native"
    assert libs[0].profile_name == "OpenSC"


def test_linux_native_library_candidates_scan_install_dirs(tmp_path):
    shared_object = tmp_path / "lib" / "libcvP11.so"
    shared_object.parent.mkdir(parents=True)
    shared_object.write_bytes(b"")

    libs = linux_native_library_candidates([tmp_path])

    assert len(libs) == 1
    assert libs[0].path == str(shared_object)
    assert libs[0].source == "linux-native"
    assert libs[0].profile_name == "cryptovision SCinterface"


def test_run_pkcs11_diagnostics_reports_token_and_certificates(monkeypatch):
    monkeypatch.setattr("os.path.isfile", lambda path: path == "/tmp/vendor.so")
    monkeypatch.setattr(
        "src.core.pkcs11_diagnostics.discover_pkcs11_libraries",
        lambda paths: [DiscoveredPKCS11Library("/tmp/vendor.so", profile_name="Vendor")],
    )
    monkeypatch.setattr(
        "src.core.pkcs11_diagnostics.PKCS11Manager.list_slots",
        lambda path: [
            PKCS11SlotInfo(
                slot_index=0,
                slot_id=3,
                token_present=True,
                token_label="Token",
                token_serial="123",
                token_model="Model",
            )
        ],
    )
    monkeypatch.setattr(
        "src.core.pkcs11_diagnostics.PKCS11Manager.list_certificates",
        lambda path, pin="", slot_no=0: [
            PKCS11CertificateInfo(
                slot_index=0,
                token_label="Token",
                label="Cert Label",
                cert_id_hex="A1B2",
                subject_cn="Signer",
                issuer_cn="Qualified CA",
                valid_until="31.12.2028",
            )
        ],
    )

    report = run_pkcs11_diagnostics(
        lib_path="/tmp/vendor.so",
        slot_no=0,
        pin="1234",
        include_certificates=True,
    )

    assert report.ok is True
    assert report.active_library == "/tmp/vendor.so"
    assert report.slots[0].token_label == "Token"
    assert report.certificates[0].display_name == "Signer"
    assert "1234" not in report.format_text()


def test_run_pkcs11_diagnostics_warns_when_selected_slot_empty(monkeypatch):
    monkeypatch.setattr("os.path.isfile", lambda path: True)
    monkeypatch.setattr(
        "src.core.pkcs11_diagnostics.discover_pkcs11_libraries",
        lambda paths: [DiscoveredPKCS11Library("/tmp/vendor.so", profile_name="Vendor")],
    )
    monkeypatch.setattr(
        "src.core.pkcs11_diagnostics.PKCS11Manager.list_slots",
        lambda path: [
            PKCS11SlotInfo(slot_index=0, token_present=False),
            PKCS11SlotInfo(slot_index=1, token_present=True, token_label="Token"),
        ],
    )

    report = run_pkcs11_diagnostics(lib_path="/tmp/vendor.so", slot_no=0)

    assert report.ok is True
    assert report.issues[0].severity == "warning"
    assert "selected slot" in report.issues[0].message.lower()
    assert "1" in report.issues[0].detail
    assert report.recommended_slot == 1
    assert "Set Token slot to 1" in report.format_text()


def test_qualified_provider_catalog_contains_major_romanian_token_providers():
    providers = {profile.provider_id: profile for profile in iter_qualified_provider_profiles()}

    assert {"certsign_ro", "digisign_ro", "transsped_ro", "alfasign_ro"} <= providers.keys()
    assert qualified_provider_by_id("digisign_ro").name == "DigiSign"
    for provider_id in ("certsign_ro", "digisign_ro", "transsped_ro", "alfasign_ro"):
        profile = providers[provider_id]
        assert profile.support_urls
        assert profile.middleware_profile_ids
        assert profile.token_products


def test_qualified_provider_catalog_covers_major_non_romanian_token_providers():
    providers = {profile.provider_id: profile for profile in iter_qualified_provider_profiles()}
    expected = {
        "certum_eu",
        "infocert_it",
        "namirial_it",
        "aruba_pec_it",
        "dtrust_de",
        "luxtrust_lu",
        "atrust_at",
        "izenpe_es",
        "camerfirma_es",
        "digicert_global",
        "globalsign_global",
        "entrust_global",
        "identrust_us",
        "sslcom_global",
    }

    assert expected <= providers.keys()
    assert all(providers[provider_id].support_urls for provider_id in expected)
    assert any(
        "not every product is an eIDAS QES" in note
        for note in providers["digicert_global"].notes
    )


def test_score_pkcs11_libraries_prefers_provider_middleware():
    libs = [
        DiscoveredPKCS11Library(
            "/tmp/libykcs11.dylib",
            profile_id="yubico_piv",
            profile_name="Yubico PIV",
            source="native",
            exists=True,
        ),
        DiscoveredPKCS11Library(
            "/tmp/libeTPkcs11.dylib",
            profile_id="thales_safenet",
            profile_name="Thales/SafeNet eToken",
            source="native",
            exists=True,
        ),
    ]

    scored = score_pkcs11_libraries(libs, provider_id="digisign_ro")

    assert scored[0].library.profile_id == "thales_safenet"
    assert any("DigiSign" in reason for reason in scored[0].reasons)


def test_run_pkcs11_diagnostics_uses_provider_preferred_slot(monkeypatch):
    monkeypatch.setattr("os.path.isfile", lambda path: True)
    monkeypatch.setattr(
        "src.core.pkcs11_diagnostics.discover_pkcs11_libraries",
        lambda paths: [
            DiscoveredPKCS11Library(
                "/tmp/libeTPkcs11.dylib",
                profile_id="thales_safenet",
                profile_name="Thales/SafeNet eToken",
            )
        ],
    )
    monkeypatch.setattr(
        "src.core.pkcs11_diagnostics.PKCS11Manager.list_slots",
        lambda path: [
            PKCS11SlotInfo(slot_index=0, token_present=False),
            PKCS11SlotInfo(slot_index=1, token_present=True, token_label="Token"),
            PKCS11SlotInfo(slot_index=2, token_present=True, token_label="Other"),
        ],
    )

    report = run_pkcs11_diagnostics(
        lib_path="/tmp/libeTPkcs11.dylib",
        slot_no=0,
        provider_id="certsign_ro",
    )

    assert report.provider_name == "certSIGN"
    assert report.preferred_slots[:2] == [1, 0]
    assert report.recommended_slot == 1
    assert "Provider hint:" in report.format_summary_text()


def test_app_settings_persists_pkcs11_provider_id():
    settings = AppSettings()
    settings.pkcs11_provider_id = "certsign_ro"

    restored = AppSettings.from_dict(settings.to_dict())

    assert restored.pkcs11_provider_id == "certsign_ro"


def test_create_pkcs11_support_bundle_omits_secrets(tmp_path, monkeypatch):
    import json
    import zipfile

    settings = AppSettings()
    settings.pkcs11_provider_id = "certsign_ro"
    settings.pkcs11_lib = "/tmp/libeTPkcs11.dylib"
    settings.pkcs11_slot = 1
    settings.pin_saved = True
    monkeypatch.setattr("os.path.isfile", lambda path: path == "/tmp/libeTPkcs11.dylib")
    monkeypatch.setattr("src.core.pkcs11_catalog.p11_kit_library_candidates", lambda key=None: [])
    monkeypatch.setattr("src.core.pkcs11_catalog.native_library_candidates", lambda key=None: [])
    monkeypatch.setattr(
        "src.core.pkcs11_support_bundle.run_pkcs11_diagnostics",
        lambda **kwargs: run_pkcs11_diagnostics(
            lib_path="",
            slot_no=0,
            provider_id="certsign_ro",
            include_certificates=False,
            extra_paths=[],
        ),
    )

    bundle = create_pkcs11_support_bundle(
        str(tmp_path / "support.zip"),
        settings,
        provider_id="certsign_ro",
    )

    with zipfile.ZipFile(bundle) as zf:
        names = set(zf.namelist())
        assert "manifest.json" in names
        assert "settings-sanitized.json" in names
        manifest = json.loads(zf.read("manifest.json"))
        sanitized = json.loads(zf.read("settings-sanitized.json"))
    assert manifest["contains_pin"] is False
    assert manifest["contains_private_keys"] is False
    assert "pin" not in json.dumps(sanitized).lower() or sanitized["pin_saved"] is True
