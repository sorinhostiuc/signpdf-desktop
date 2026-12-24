"""Support bundle export for PKCS#11 token setup diagnostics."""
from __future__ import annotations

import json
import platform
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional

from .config import AppSettings, get_config_path
from .pkcs11_catalog import (
    ScoredPKCS11Library,
    discover_pkcs11_libraries,
    qualified_provider_by_id,
    score_pkcs11_libraries,
)
from .pkcs11_diagnostics import PKCS11DiagnosticReport, run_pkcs11_diagnostics


def create_pkcs11_support_bundle(
    output_path: str,
    settings: AppSettings,
    *,
    provider_id: str = "auto",
    report: Optional[PKCS11DiagnosticReport] = None,
    scored_libraries: Optional[Iterable[ScoredPKCS11Library]] = None,
) -> str:
    """Create a ZIP bundle with non-secret PKCS#11 diagnostic information."""
    out = Path(output_path)
    if out.suffix.lower() != ".zip":
        out = out.with_suffix(".zip")
    out.parent.mkdir(parents=True, exist_ok=True)

    provider_id = provider_id or getattr(settings, "pkcs11_provider_id", "auto") or "auto"
    configured_lib = getattr(settings, "pkcs11_lib", "")
    configured_slot = int(getattr(settings, "pkcs11_slot", 0) or 0)
    if scored_libraries is None:
        libraries = discover_pkcs11_libraries(
            [configured_lib] if configured_lib else [],
            include_missing_catalog=True,
        )
        scored = score_pkcs11_libraries(
            libraries,
            provider_id=provider_id,
            configured_path=configured_lib,
        )
    else:
        scored = list(scored_libraries)

    if report is None:
        report = run_pkcs11_diagnostics(
            lib_path=configured_lib,
            slot_no=configured_slot,
            provider_id=provider_id,
            include_certificates=False,
        )

    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(_manifest(provider_id), indent=2))
        zf.writestr("environment.txt", _environment_text())
        zf.writestr("settings-sanitized.json", json.dumps(_sanitized_settings(settings), indent=2))
        zf.writestr("libraries.json", json.dumps(_libraries_payload(scored), indent=2))
        zf.writestr("diagnostic-summary.txt", report.format_summary_text())
        zf.writestr("diagnostic-technical.txt", report.format_text())
        zf.writestr("provider-guide.txt", _provider_guide(provider_id, scored))
    return str(out)


def _manifest(provider_id: str) -> dict:
    provider = qualified_provider_by_id(provider_id)
    return {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "bundle_type": "signpdf-pkcs11-support",
        "provider_id": provider_id,
        "provider_name": provider.name if provider is not None else "Auto-detect",
        "contains_pin": False,
        "contains_private_keys": False,
    }


def _environment_text() -> str:
    return "\n".join(
        [
            "SignPDF PKCS#11 support environment",
            f"OS: {platform.system()} {platform.release()}",
            f"Machine: {platform.machine()}",
            f"Python: {sys.version.split()[0]}",
            f"Config path: {get_config_path()}",
        ]
    )


def _sanitized_settings(settings: AppSettings) -> dict:
    return {
        "pkcs11_provider_id": getattr(settings, "pkcs11_provider_id", "auto"),
        "pkcs11_lib": getattr(settings, "pkcs11_lib", ""),
        "pkcs11_slot": getattr(settings, "pkcs11_slot", 0),
        "pkcs11_token_label": getattr(settings, "pkcs11_token_label", ""),
        "pkcs11_cert_label": getattr(settings, "pkcs11_cert_label", ""),
        "pkcs11_cert_id_hex": getattr(settings, "pkcs11_cert_id_hex", ""),
        "signing_mode": getattr(settings, "signing_mode", "auto"),
        "pades_profile": getattr(settings, "pades_profile", "standard"),
        "qualified_signing_enabled": getattr(settings, "qualified_signing_enabled", False),
        "qualified_require_tsa": getattr(settings, "qualified_require_tsa", True),
        "qualified_require_ltv": getattr(settings, "qualified_require_ltv", False),
        "tsa_url_configured": bool(getattr(settings, "tsa_url", "").strip()),
        "tsa_fallback_count": len(getattr(settings, "tsa_urls", []) or []),
        "pin_saved": bool(getattr(settings, "pin_saved", False)),
    }


def _libraries_payload(scored: Iterable[ScoredPKCS11Library]) -> list[dict]:
    payload = []
    for item in scored:
        lib = item.library
        payload.append(
            {
                "path": lib.path,
                "profile_id": lib.profile_id,
                "profile_name": lib.profile_name,
                "source": lib.source,
                "exists": lib.exists,
                "score": item.score,
                "reasons": item.reasons,
            }
        )
    return payload


def _provider_guide(provider_id: str, scored: Iterable[ScoredPKCS11Library]) -> str:
    provider = qualified_provider_by_id(provider_id)
    lines = ["Provider setup assistant", ""]
    if provider is None:
        lines.append("Provider: Auto-detect")
        lines.append("Choose the provider first for provider-specific middleware hints.")
    else:
        lines.append(f"Provider: {provider.name} ({provider.country})")
        lines.append(f"Token products: {', '.join(provider.token_products) or '-'}")
        lines.append(f"Middleware profiles: {', '.join(provider.middleware_profile_ids) or '-'}")
        if provider.preferred_slots:
            lines.append(f"Preferred slots to try: {', '.join(str(v) for v in provider.preferred_slots)}")
        if provider.quirks:
            lines.append("")
            lines.append("Provider-specific notes:")
            lines.extend(f"- {note}" for note in provider.quirks)
        if provider.support_urls:
            lines.append("")
            lines.append("Support links:")
            lines.extend(f"- {url}" for url in provider.support_urls)

    found = [item for item in scored if item.library.exists]
    lines.extend(["", "Detected middleware:"])
    if found:
        for item in found[:8]:
            lines.append(f"- score {item.score}: {item.library.display_name}")
            if item.reasons:
                lines.append(f"  why: {', '.join(item.reasons[:4])}")
    else:
        lines.append("- No installed middleware candidate was found.")
    lines.extend(
        [
            "",
            "Recommended next steps:",
            "1. Install the provider/vendor middleware if no installed library is found.",
            "2. Insert the token only after the middleware installation is complete.",
            "3. Scan slots and prefer a token-present slot; for SafeNet/Athena, slot 1 can be the real token slot.",
            "4. Scan certificates with the PIN and select the intended signing certificate.",
        ]
    )
    return "\n".join(lines)
