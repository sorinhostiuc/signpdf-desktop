"""Abstract base for cloud signing services."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional, List


def sanitized_error(exc: Exception, limit: int = 200) -> str:
    """Short, body-free representation of an exception for logging.

    Cloud auth/sign endpoints carry credentials (SAD/PIN) in the request and
    some providers echo request context in error responses. Logging the full
    exception could dump that body, so emit the exception *type* plus a
    truncated message instead of the raw string.
    """
    msg = str(exc).strip()
    if len(msg) > limit:
        msg = msg[:limit] + "…"
    return f"{type(exc).__name__}: {msg}" if msg else type(exc).__name__


@dataclass
class CloudCertificate:
    """Remote signing certificate info."""
    name: str
    serial: str
    issuer: str
    valid_from: str
    valid_to: str
    credential_id: str


@dataclass
class CloudSignResult:
    """Result of a remote signing operation."""
    success: bool
    signed_hash: Optional[bytes] = None
    error: Optional[str] = None


class CloudSigningAdapter(ABC):
    """Abstract base for cloud signing service adapters."""

    @abstractmethod
    def authenticate(self, username: str, password: str, otp: str = "") -> bool:
        """Authenticate with the cloud service. Returns True on success."""
        ...

    @abstractmethod
    def list_certificates(self) -> List[CloudCertificate]:
        """List available signing certificates."""
        ...

    @abstractmethod
    def sign_hash(self, credential_id: str, hash_bytes: bytes,
                  hash_algo: str = "SHA256", pin: str = "") -> CloudSignResult:
        """Sign a document hash remotely."""
        ...

    @abstractmethod
    def get_certificate_chain(self, credential_id: str) -> List[bytes]:
        """Get the full certificate chain (DER-encoded)."""
        ...

    @abstractmethod
    def get_service_name(self) -> str:
        """Return the display name of the service."""
        ...
