"""PKCS#11 error classification for user-facing diagnostics."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional


@dataclass(frozen=True)
class PKCS11ErrorInfo:
    category: str
    title: str
    message: str
    retryable: bool = False


def scrub_pin(text: str, pin: str) -> str:
    """Redact *pin* from arbitrary text before it is logged or displayed.

    Some PKCS#11 middleware echoes login arguments (including the PIN) in
    exception messages. Never let that reach the rotating log files or the UI.
    """
    if not pin or not text:
        return text
    try:
        return text.replace(pin, "***")
    except Exception:
        return text


def classify_pkcs11_error(
    error: Any,
    *,
    lib_path: str = "",
    slot_no: Optional[int] = None,
    pin: str = "",
) -> PKCS11ErrorInfo:
    raw = _error_text(error)
    if pin:
        raw = scrub_pin(raw, pin)
    text = raw.lower()
    # Include the exception class name in the matched text: python-pkcs11
    # exceptions (PinIncorrect, PinLocked, TokenNotPresent, ...) carry an empty
    # message, so the type name is the only reliable signal.
    if not isinstance(error, (str, bytes)):
        text += " " + type(error).__name__.lower()
    slot_text = "" if slot_no is None else f"\n- Slot: {slot_no}"

    if any(
        kw in text
        for kw in (
            "pin locked",
            "pin_locked",
            "ckr_pin_locked",
            "user pin locked",
            # python-pkcs11 raises exceptions whose str() is empty; the class
            # name ("PinLocked") is matched here so they classify correctly.
            "pinlocked",
        )
    ):
        return PKCS11ErrorInfo(
            "pin_locked",
            "Token locked",
            "The token PIN is locked after too many failed attempts. Contact the token/provider support desk.",
            retryable=False,
        )

    if any(
        kw in text
        for kw in (
            "pin incorrect",
            "pin invalid",
            "pin_incorrect",
            "ckr_pin_incorrect",
            "wrong pin",
            "invalid pin",
            "bad pin",
            # python-pkcs11 class names (empty str()): PinIncorrect / PinInvalid
            "pinincorrect",
            "pininvalid",
        )
    ):
        return PKCS11ErrorInfo(
            "pin_incorrect",
            "Incorrect PIN",
            "The PIN is incorrect. Check the PIN and try again; repeated failures can lock the token.",
            retryable=False,
        )

    if any(
        kw in text
        for kw in (
            "ckr_token_not_present",
            "token not present",
            "token_not_present",
            "no token",
            "no card",
            "reader",
            "ckr_slot_id_invalid",
            "no slot",
            "slot id invalid",
            "device removed",
            "not recognized",
            # python-pkcs11 class names (empty str())
            "tokennotpresent",
            "deviceremoved",
            "slotidinvalid",
        )
    ):
        return PKCS11ErrorInfo(
            "token_missing",
            "Token not detected",
            (
                "The selected slot does not expose a token.\n\n"
                "Check that the USB token is inserted, the middleware is installed, "
                "and the configured slot is correct."
                f"{slot_text}"
            ),
            retryable=True,
        )

    if any(
        kw in text
        for kw in (
            "ckr_device_error",
            "ckr_device_memory",
            "ckr_session_count",
            "ckr_session_handle_invalid",
            "ckr_operation_active",
            "device error",
            "session count",
            "operation active",
            "busy",
            "timeout",
            "communication",
            "temporarily unavailable",
        )
    ):
        return PKCS11ErrorInfo(
            "token_busy",
            "Token busy or communication error",
            (
                "The token or middleware is temporarily busy. Close other apps using the token, "
                "remove and reinsert the token if needed, then try again."
            ),
            retryable=True,
        )

    if any(
        kw in text
        for kw in (
            "cannot open",
            "could not load",
            "dlopen",
            "dylib",
            ".dll",
            ".so",
            "library",
            "module",
            "oserror",
            "architecture",
            "wrong elf class",
        )
    ):
        details = f"\n\nLibrary path:\n{lib_path}" if lib_path else ""
        return PKCS11ErrorInfo(
            "library",
            "PKCS#11 library error",
            (
                "The PKCS#11 library could not be loaded. Reinstall the vendor middleware "
                "or select the correct 64-bit library for this system."
                f"{details}"
            ),
            retryable=False,
        )

    details = f"\n\nTechnical details:\n{raw}" if raw else ""
    if lib_path:
        details += f"\n\nLibrary path: {lib_path}"
    if slot_no is not None:
        details += f"\nSlot: {slot_no}"
    return PKCS11ErrorInfo(
        "unknown",
        "Token connection error",
        f"Could not connect to the token.{details}",
        retryable=False,
    )


def is_retryable_pkcs11_error(error: Any) -> bool:
    return classify_pkcs11_error(error).retryable


def _error_text(error: Any) -> str:
    text = str(error).strip()
    return text or type(error).__name__
