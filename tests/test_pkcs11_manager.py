from types import SimpleNamespace

from src.core.pkcs11_manager import PKCS11Manager
from src.core.pkcs11_errors import classify_pkcs11_error


def test_open_session_passes_pkcs11_certificate_selection(monkeypatch):
    captured = {}

    def fake_open_pkcs11_session(**kwargs):
        captured["session_kwargs"] = kwargs
        return object()

    class FakeSigner:
        signing_cert = None

    def fake_signer(session, **kwargs):
        captured["signer_kwargs"] = kwargs
        return FakeSigner()

    monkeypatch.setattr("pyhanko.sign.pkcs11.open_pkcs11_session", fake_open_pkcs11_session)
    monkeypatch.setattr("pyhanko.sign.pkcs11.PKCS11Signer", fake_signer)

    manager = PKCS11Manager()
    manager.open_session(
        lib_path="/tmp/libpkcs11.so",
        pin="1234",
        slot_no=2,
        cert_label="Cert Label",
        key_label="Key Label",
        cert_id_hex="0A:0B",
        key_id_hex="0C0D",
        token_label="Token Label",
    )

    assert captured["session_kwargs"]["lib_location"] == "/tmp/libpkcs11.so"
    assert captured["session_kwargs"]["user_pin"] == "1234"
    assert captured["session_kwargs"]["slot_no"] == 2
    assert captured["session_kwargs"]["token_criteria"].label == "Token Label"
    assert captured["signer_kwargs"]["cert_label"] == "Cert Label"
    assert captured["signer_kwargs"]["key_label"] == "Key Label"
    assert captured["signer_kwargs"]["cert_id"] == bytes.fromhex("0A0B")
    assert captured["signer_kwargs"]["key_id"] == bytes.fromhex("0C0D")
    assert captured["signer_kwargs"]["embed_roots"] is False


def test_open_session_uses_key_id_without_duplicate_cert_label(monkeypatch):
    captured = {}

    def fake_open_pkcs11_session(**kwargs):
        return object()

    class FakeSigner:
        signing_cert = None

    def fake_signer(session, **kwargs):
        captured["signer_kwargs"] = kwargs
        return FakeSigner()

    monkeypatch.setattr("pyhanko.sign.pkcs11.open_pkcs11_session", fake_open_pkcs11_session)
    monkeypatch.setattr("pyhanko.sign.pkcs11.PKCS11Signer", fake_signer)

    manager = PKCS11Manager()
    manager.open_session(
        lib_path="/tmp/libpkcs11.so",
        pin="1234",
        cert_label="Signing Cert",
        key_label="Signing Cert",
        cert_id_hex="A1B2",
        key_id_hex="A1B2",
    )

    assert captured["signer_kwargs"]["cert_label"] == "Signing Cert"
    assert captured["signer_kwargs"]["cert_id"] == bytes.fromhex("A1B2")
    assert captured["signer_kwargs"]["key_id"] == bytes.fromhex("A1B2")
    assert "key_label" not in captured["signer_kwargs"]


def test_list_slots_normalizes_token_metadata(monkeypatch):
    class FakeToken:
        label = " Token "
        serial = " 123 "
        model = " Model "

    class FakeSlot:
        slot_id = 7
        slot_description = " Reader "
        manufacturer_id = " Maker "

        def get_token(self):
            return FakeToken()

    fake_lib = SimpleNamespace(get_slots=lambda: [FakeSlot()])
    monkeypatch.setattr("pkcs11.lib", lambda path: fake_lib)

    slots = PKCS11Manager.list_slots("/tmp/libpkcs11.so")

    assert len(slots) == 1
    assert slots[0].slot_index == 0
    assert slots[0].slot_id == 7
    assert slots[0].token_present is True
    assert slots[0].token_label == "Token"
    assert slots[0].token_serial == "123"


def test_pkcs11_error_classifier_marks_busy_retryable():
    info = classify_pkcs11_error("CKR_DEVICE_ERROR: token busy", lib_path="/tmp/lib.so", slot_no=1)

    assert info.category == "token_busy"
    assert info.retryable is True
    assert "busy" in info.title.lower()


def test_open_session_retries_transient_pkcs11_error(monkeypatch):
    calls = {"count": 0}

    def fake_open_pkcs11_session(**kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("CKR_DEVICE_ERROR")
        return object()

    class FakeSigner:
        signing_cert = None

    monkeypatch.setattr("pyhanko.sign.pkcs11.open_pkcs11_session", fake_open_pkcs11_session)
    monkeypatch.setattr("pyhanko.sign.pkcs11.PKCS11Signer", lambda session, **kwargs: FakeSigner())
    monkeypatch.setattr("time.sleep", lambda seconds: None)

    manager = PKCS11Manager()
    manager.open_session("/tmp/libpkcs11.so", "1234")

    assert calls["count"] == 2
    assert manager.is_connected is True
