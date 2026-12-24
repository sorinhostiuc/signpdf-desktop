"""Local certificate store access — Windows CertStore, macOS Keychain, Linux NSS."""
from .base import LocalCertStoreAdapter, LocalCertInfo
from .win_certstore import WindowsCertStoreAdapter
from .mac_keychain import MacKeychainAdapter
from .linux_store import LinuxCertStoreAdapter

import platform

def get_platform_cert_store() -> LocalCertStoreAdapter:
    """Return the appropriate certificate store adapter for the current OS."""
    system = platform.system()
    if system == "Windows":
        return WindowsCertStoreAdapter()
    elif system == "Darwin":
        return MacKeychainAdapter()
    else:
        return LinuxCertStoreAdapter()


def list_all_local_certs() -> list:
    """List all signing certificates from the OS certificate store."""
    adapter = get_platform_cert_store()
    if adapter.is_available():
        return adapter.list_signing_certs()
    return []
