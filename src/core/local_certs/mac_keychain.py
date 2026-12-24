"""macOS Keychain access for PDF signing.

Uses the 'security' CLI tool to enumerate signing certificates
from the login and System keychains.
"""
from __future__ import annotations

import logging
import platform
import subprocess
import re
from typing import List

from .base import LocalCertStoreAdapter, LocalCertInfo

log = logging.getLogger(__name__)


class MacKeychainAdapter(LocalCertStoreAdapter):
    """Access certificates from macOS Keychain."""

    def is_available(self) -> bool:
        return platform.system() == "Darwin"

    def get_store_name(self) -> str:
        return "macOS Keychain"

    def list_signing_certs(self) -> List[LocalCertInfo]:
        if not self.is_available():
            return []

        certs = []
        try:
            # List identities (certs with private keys) for code/document signing
            result = subprocess.run(
                ["security", "find-identity", "-v", "-p", "basic"],
                capture_output=True, text=True, timeout=15,
            )
            if result.returncode != 0:
                log.warning(f"security find-identity error: {result.stderr}")
                return []

            # Parse output: lines like '  1) AABBCC... "Name (Org)"'
            for line in result.stdout.splitlines():
                match = re.match(r'\s+\d+\)\s+([A-F0-9]+)\s+"(.+)"', line)
                if match:
                    thumbprint = match.group(1)
                    name = match.group(2)

                    # Get more details for this cert
                    details = self._get_cert_details(thumbprint)

                    certs.append(LocalCertInfo(
                        subject=name,
                        issuer=details.get("issuer", ""),
                        serial=details.get("serial", ""),
                        thumbprint=thumbprint,
                        valid_from=details.get("valid_from", ""),
                        valid_to=details.get("valid_to", ""),
                        has_private_key=True,  # find-identity only returns certs with keys
                        store_name="macOS Keychain",
                    ))
        except Exception as e:
            log.warning(f"Keychain cert enumeration failed: {e}")

        return certs

    def _get_cert_details(self, thumbprint: str) -> dict:
        """Get additional certificate details using security CLI."""
        details = {"issuer": "", "serial": "", "valid_from": "", "valid_to": ""}
        try:
            result = subprocess.run(
                ["security", "find-certificate", "-Z", "-a", "-c", "",
                 "-p"],
                capture_output=True, text=True, timeout=10,
            )
            # Basic parsing — the full details require openssl or pyhanko
            # For now, return what we have from find-identity
        except Exception:
            pass
        return details
