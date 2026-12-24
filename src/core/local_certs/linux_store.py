"""Linux certificate store — reads from NSS DB or PEM directories.

Common locations:
- ~/.pki/nssdb (Chrome/Chromium NSS database)
- /etc/ssl/certs/ (system CA certs)
- User-installed P12/PEM files

For signing, Linux typically uses PKCS#11 tokens or P12 files.
This adapter enumerates certificates from the NSS database.
"""
from __future__ import annotations

import logging
import platform
import subprocess
import re
from pathlib import Path
from typing import List

from .base import LocalCertStoreAdapter, LocalCertInfo

log = logging.getLogger(__name__)


class LinuxCertStoreAdapter(LocalCertStoreAdapter):
    """Access certificates from Linux NSS database or PEM directories."""

    def is_available(self) -> bool:
        if platform.system() != "Linux":
            return False
        # Check if certutil (from libnss3-tools) is available
        try:
            subprocess.run(["certutil", "--version"], capture_output=True, timeout=5)
            return True
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return False

    def get_store_name(self) -> str:
        return "Linux NSS Database"

    def list_signing_certs(self) -> List[LocalCertInfo]:
        if not self.is_available():
            return []

        certs = []
        nss_db = Path.home() / ".pki" / "nssdb"
        if not nss_db.exists():
            return []

        try:
            result = subprocess.run(
                ["certutil", "-L", "-d", f"sql:{nss_db}"],
                capture_output=True, text=True, timeout=15,
            )
            if result.returncode != 0:
                return []

            for line in result.stdout.splitlines():
                # Lines like: "My Certificate    u,u,u"
                match = re.match(r'^(.+?)\s+([a-zA-Z,]+)\s*$', line)
                if match:
                    name = match.group(1).strip()
                    trust = match.group(2)
                    if 'u' in trust:  # User cert (has private key)
                        certs.append(LocalCertInfo(
                            subject=name,
                            issuer="",
                            serial="",
                            thumbprint="",
                            valid_from="",
                            valid_to="",
                            has_private_key=True,
                            store_name="Linux NSS",
                        ))
        except Exception as e:
            log.warning(f"NSS cert enumeration failed: {e}")

        return certs
