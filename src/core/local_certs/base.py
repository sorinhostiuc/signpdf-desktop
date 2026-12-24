"""Abstract base for local certificate store access."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import List, Optional


@dataclass
class LocalCertInfo:
    """Certificate info from a local store."""
    subject: str
    issuer: str
    serial: str
    thumbprint: str
    valid_from: str
    valid_to: str
    has_private_key: bool
    store_name: str  # e.g. "Windows CertStore", "macOS Keychain"


class LocalCertStoreAdapter(ABC):
    """Abstract base for local OS certificate store access."""

    @abstractmethod
    def is_available(self) -> bool:
        """Check if this store is available on the current platform."""
        ...

    @abstractmethod
    def list_signing_certs(self) -> List[LocalCertInfo]:
        """List certificates suitable for digital signing (have private key)."""
        ...

    @abstractmethod
    def get_store_name(self) -> str:
        """Return display name of this certificate store."""
        ...
