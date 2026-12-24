"""Windows Certificate Store access for PDF signing.

Uses the 'wincertstore' or 'certifi' packages, falling back to
PowerShell commands for certificate enumeration.
Actual signing uses pyhanko's built-in Windows CryptoAPI support
or falls back to exporting the cert and using PKCS#12.
"""
from __future__ import annotations

import logging
import platform
import subprocess
import json
from typing import List

from .base import LocalCertStoreAdapter, LocalCertInfo

log = logging.getLogger(__name__)


class WindowsCertStoreAdapter(LocalCertStoreAdapter):
    """Access certificates from Windows Certificate Store (My/Personal)."""

    def is_available(self) -> bool:
        return platform.system() == "Windows"

    def get_store_name(self) -> str:
        return "Windows Certificate Store"

    def list_signing_certs(self) -> List[LocalCertInfo]:
        if not self.is_available():
            return []

        certs = []

        # Method 1: Try using the 'wincertstore' package
        try:
            certs = self._list_via_wincertstore()
            if certs:
                return certs
        except Exception as e:
            log.debug(f"wincertstore method failed: {e}")

        # Method 2: PowerShell fallback
        try:
            certs = self._list_via_powershell()
        except Exception as e:
            log.warning(f"PowerShell cert enumeration failed: {e}")

        return certs

    def _list_via_wincertstore(self) -> List[LocalCertInfo]:
        """Use wincertstore package if available."""
        import wincertstore
        certs = []
        for storename in ("CA", "ROOT", "MY"):
            with wincertstore.CertSystemStore(storename) as store:
                for cert in store.itercerts(usage=wincertstore.SERVER_AUTH):
                    info = LocalCertInfo(
                        subject=cert.get_name() or "",
                        issuer="",
                        serial="",
                        thumbprint=cert.get_encoded_hash("sha1"),
                        valid_from="",
                        valid_to="",
                        has_private_key=True,  # Assume if in MY store
                        store_name="Windows CertStore",
                    )
                    certs.append(info)
        return certs

    def _list_via_powershell(self) -> List[LocalCertInfo]:
        """Enumerate signing certificates via PowerShell."""
        ps_script = (
            "Get-ChildItem -Path Cert:\\CurrentUser\\My | "
            "Where-Object { $_.HasPrivateKey -and $_.NotAfter -gt (Get-Date) } | "
            "Select-Object Subject, Issuer, SerialNumber, Thumbprint, NotBefore, NotAfter, HasPrivateKey | "
            "ConvertTo-Json -Compress"
        )
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True, text=True, timeout=15,
            creationflags=0x08000000,  # CREATE_NO_WINDOW
        )
        if result.returncode != 0:
            log.warning(f"PowerShell error: {result.stderr}")
            return []

        data = json.loads(result.stdout or "[]")
        if isinstance(data, dict):
            data = [data]  # Single cert

        certs = []
        for c in data:
            certs.append(LocalCertInfo(
                subject=c.get("Subject", ""),
                issuer=c.get("Issuer", ""),
                serial=c.get("SerialNumber", ""),
                thumbprint=c.get("Thumbprint", ""),
                valid_from=str(c.get("NotBefore", "")),
                valid_to=str(c.get("NotAfter", "")),
                has_private_key=c.get("HasPrivateKey", False),
                store_name="Windows CertStore",
            ))
        return certs
