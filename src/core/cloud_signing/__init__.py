"""Cloud signing adapters for remote certificate services."""
from .base import CloudSigningAdapter, CloudCertificate, CloudSignResult
from .generic_csc_adapter import GenericCSCAdapter, CSCProviderConfig, KNOWN_PROVIDERS
from .certsign_adapter import CertSignAdapter
