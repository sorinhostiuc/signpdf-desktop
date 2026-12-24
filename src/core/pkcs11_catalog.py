"""PKCS#11 middleware catalog and library discovery helpers."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence


def platform_key(platform: Optional[str] = None) -> str:
    """Return the catalog platform key used for the current OS."""
    value = platform or sys.platform
    if value.startswith("darwin"):
        return "darwin"
    if value.startswith("win"):
        return "win32"
    if value.startswith("linux"):
        return "linux"
    return value


@dataclass(frozen=True)
class PKCS11ProviderProfile:
    """Known PKCS#11 middleware profile.

    The catalog is intentionally middleware-focused, because the same qualified
    provider can ship different token brands over time.
    """

    profile_id: str
    name: str
    vendor: str
    description: str = ""
    products: List[str] = field(default_factory=list)
    platform_paths: Dict[str, List[str]] = field(default_factory=dict)
    support_urls: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def paths_for_platform(self, key: Optional[str] = None) -> List[str]:
        return list(self.platform_paths.get(platform_key(key), []))


@dataclass(frozen=True)
class DiscoveredPKCS11Library:
    """A PKCS#11 library candidate found on disk or in module config."""

    path: str
    profile_id: str = ""
    profile_name: str = ""
    source: str = "catalog"
    exists: bool = True

    @property
    def display_name(self) -> str:
        if self.profile_name:
            return f"{self.profile_name} - {self.path}"
        return self.path


@dataclass(frozen=True)
class ScoredPKCS11Library:
    """A library candidate ranked for a selected qualified provider."""

    library: DiscoveredPKCS11Library
    score: int
    reasons: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class QualifiedSignatureProviderProfile:
    """Qualified-signature provider support profile."""

    provider_id: str
    name: str
    country: str
    middleware_profile_ids: List[str] = field(default_factory=list)
    token_products: List[str] = field(default_factory=list)
    support_urls: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    preferred_slots: List[int] = field(default_factory=list)
    quirks: List[str] = field(default_factory=list)


PROVIDER_PROFILES: List[PKCS11ProviderProfile] = [
    PKCS11ProviderProfile(
        profile_id="thales_safenet",
        name="Thales/SafeNet eToken",
        vendor="Thales",
        description="SafeNet Authentication Client / eToken middleware.",
        products=["eToken", "SafeNet", "IDPrime"],
        platform_paths={
            "darwin": [
                "/usr/local/lib/libeTPkcs11.dylib",
                "/Library/Frameworks/eToken.framework/Versions/Current/libeTPkcs11.dylib",
                "/usr/local/lib/libIDPrimePKCS11.dylib",
            ],
            "linux": [
                "/usr/lib/libeTPkcs11.so",
                "/usr/lib/x86_64-linux-gnu/libeTPkcs11.so",
                "/usr/lib/libIDPrimePKCS11.so",
                "/usr/lib/x86_64-linux-gnu/libIDPrimePKCS11.so",
            ],
            "win32": [
                r"C:\Windows\System32\eTPkcs11.dll",
                r"C:\Windows\SysWOW64\eTPkcs11.dll",
                r"C:\Windows\System32\IDPrimePKCS11.dll",
            ],
        },
        support_urls=["https://cpl.thalesgroup.com/access-management/safenet-authentication-client"],
        notes=["Common for qualified-signature USB tokens in Europe."],
    ),
    PKCS11ProviderProfile(
        profile_id="opensc",
        name="OpenSC",
        vendor="OpenSC",
        description="Open-source PKCS#11 module supporting many smart cards/tokens.",
        products=["OpenSC", "opensc-pkcs11"],
        platform_paths={
            "darwin": [
                "/opt/homebrew/lib/opensc-pkcs11.so",
                "/usr/local/lib/opensc-pkcs11.so",
                "/Library/OpenSC/lib/opensc-pkcs11.so",
            ],
            "linux": [
                "/usr/lib/opensc-pkcs11.so",
                "/usr/lib/x86_64-linux-gnu/opensc-pkcs11.so",
                "/usr/lib64/opensc-pkcs11.so",
                "/usr/lib/aarch64-linux-gnu/opensc-pkcs11.so",
            ],
            "win32": [
                r"C:\Program Files\OpenSC Project\OpenSC\pkcs11\opensc-pkcs11.dll",
                r"C:\Program Files (x86)\OpenSC Project\OpenSC\pkcs11\opensc-pkcs11.dll",
            ],
        },
        support_urls=["https://github.com/OpenSC/OpenSC/wiki"],
        notes=["Useful fallback and diagnostic module, but provider middleware may still be required."],
    ),
    PKCS11ProviderProfile(
        profile_id="yubico_piv",
        name="Yubico PIV",
        vendor="Yubico",
        description="YubiKey PIV PKCS#11 module.",
        products=["YubiKey", "Yubico PIV Tool"],
        platform_paths={
            "darwin": [
                "/opt/homebrew/lib/libykcs11.dylib",
                "/usr/local/lib/libykcs11.dylib",
            ],
            "linux": [
                "/usr/lib/libykcs11.so",
                "/usr/lib/x86_64-linux-gnu/libykcs11.so",
                "/usr/lib64/libykcs11.so",
            ],
            "win32": [
                r"C:\Program Files\Yubico\Yubico PIV Tool\bin\libykcs11.dll",
            ],
        },
        support_urls=["https://developers.yubico.com/yubico-piv-tool/"],
    ),
    PKCS11ProviderProfile(
        profile_id="bit4id",
        name="Bit4id / bit4xpki",
        vendor="Bit4id",
        description="Bit4id PKCS#11 middleware used by several European cards/tokens.",
        products=["bit4xpki", "Bit4id"],
        platform_paths={
            "darwin": ["/usr/local/lib/libbit4xpki.dylib"],
            "linux": [
                "/usr/lib/libbit4xpki.so",
                "/usr/lib/x86_64-linux-gnu/libbit4xpki.so",
            ],
            "win32": [r"C:\Windows\System32\bit4xpki.dll"],
        },
        support_urls=["https://www.bit4id.com/"],
    ),
    PKCS11ProviderProfile(
        profile_id="athena_idprotect",
        name="Athena IDProtect",
        vendor="Athena / IDProtect",
        description="Athena IDProtect PKCS#11 middleware.",
        products=["Athena", "IDProtect"],
        platform_paths={
            "linux": ["/usr/lib/libASEP11.so"],
            "win32": [r"C:\Windows\System32\asepkcs.dll"],
        },
        notes=["Some deployments expose certificates only after login."],
    ),
    PKCS11ProviderProfile(
        profile_id="oberthur_idemia",
        name="Oberthur / IDEMIA",
        vendor="IDEMIA",
        description="Oberthur/IDEMIA PKCS#11 module.",
        products=["Oberthur", "IDEMIA", "OcsCryptoki"],
        platform_paths={
            "darwin": ["/usr/local/lib/libOcsCryptoki.dylib"],
            "linux": ["/usr/lib/libOcsCryptoki.so"],
            "win32": [r"C:\Windows\System32\OcsCryptoki.dll"],
        },
    ),
    PKCS11ProviderProfile(
        profile_id="certum_cardmanager",
        name="Certum cryptoCertum / proCertum",
        vendor="Asseco Data Systems",
        description="Certum smart-card middleware and card-management tools.",
        products=["cryptoCertum", "proCertum CardManager", "proCertum SmartSign"],
        platform_paths={},
        support_urls=["https://support.certum.eu/en/cert-offer-software-and-libraries/"],
        notes=["Provider package names vary by version; use native scan and support links when no static path is found."],
    ),
    PKCS11ProviderProfile(
        profile_id="infocert_safedive",
        name="InfoCert SafeDive / GoSign",
        vendor="Tinexta InfoCert",
        description="InfoCert token and smart-card middleware components.",
        products=["SafeDive Lib p11", "Dike GoSign Business Key", "GoSign"],
        platform_paths={},
        support_urls=["https://www.infocert.it/firma-infocert-it/driver-installazione/"],
        notes=["InfoCert publishes SafeDive p11 and Bit4id packages for different token serial families."],
    ),
    PKCS11ProviderProfile(
        profile_id="cryptovision_scinterface",
        name="cryptovision SCinterface",
        vendor="cryptovision",
        description="Cross-platform smart-card middleware with PKCS#11, CAPI/CNG and macOS CTK support.",
        products=["SCinterface", "cvP11"],
        platform_paths={
            "darwin": [
                "/usr/local/lib/libcvP11.dylib",
                "/opt/homebrew/lib/libcvP11.dylib",
            ],
            "linux": [
                "/usr/lib/libcvP11.so",
                "/usr/lib/x86_64-linux-gnu/libcvP11.so",
                "/usr/lib64/libcvP11.so",
            ],
            "win32": [
                r"C:\Windows\System32\cvP11.dll",
                r"C:\Windows\SysWOW64\cvP11.dll",
                r"C:\Windows\System32\DTRUST_PKI_PKCS11.dll",
            ],
        },
        support_urls=["https://www.cryptovision.com/en/products/credential-management/scinterface/"],
        notes=["Used by several national and qualified-signature card deployments, including D-Trust guidance."],
    ),
    PKCS11ProviderProfile(
        profile_id="nexus_personal",
        name="Nexus Personal Desktop",
        vendor="Nexus Group",
        description="Smart-card/token middleware with a PKCS#11 module.",
        products=["Nexus Personal", "Personal Desktop"],
        platform_paths={},
        support_urls=["https://doc.nexusgroup.com/pub/personal-desktop-pkcs-11"],
        notes=["D-Trust guidance lists Nexus Personal for some signature-card generations."],
    ),
    PKCS11ProviderProfile(
        profile_id="luxtrust_middleware",
        name="LuxTrust Middleware",
        vendor="LuxTrust",
        description="LuxTrust middleware for SmartCard and Luxembourgish eID cards.",
        products=["LuxTrust Middleware", "LuxTrust SmartCard", "Luxembourg eID"],
        platform_paths={},
        support_urls=["https://www.luxtrust.com/en/middleware"],
    ),
    PKCS11ProviderProfile(
        profile_id="atrust_asign",
        name="A-Trust a.sign Client",
        vendor="A-Trust",
        description="A-Trust base software for smart-card use.",
        products=["a.sign Client", "A-Trust Smartcard"],
        platform_paths={},
        support_urls=["https://www.a-trust.at/de/support/downloads/"],
    ),
    PKCS11ProviderProfile(
        profile_id="izenpe_idazki",
        name="Izenpe / Idazki Desktop",
        vendor="Izenpe",
        description="Izenpe software packages with PKCS#11 variants.",
        products=["Izenpe", "Idazki Desktop"],
        platform_paths={},
        support_urls=["https://www.izenpe.eus/soportedesarrollo/"],
    ),
    PKCS11ProviderProfile(
        profile_id="cardos",
        name="Atos CardOS",
        vendor="Atos",
        description="CardOS PKCS#11 module.",
        products=["CardOS"],
        platform_paths={"linux": ["/usr/lib/libcardos11.so"]},
    ),
    PKCS11ProviderProfile(
        profile_id="sofhsm",
        name="SoftHSM",
        vendor="SoftHSM",
        description="Software token for development/testing.",
        products=["SoftHSM"],
        platform_paths={
            "darwin": [
                "/opt/homebrew/lib/softhsm/libsofthsm2.so",
                "/usr/local/lib/softhsm/libsofthsm2.so",
            ],
            "linux": [
                "/usr/lib/softhsm/libsofthsm2.so",
                "/usr/lib/x86_64-linux-gnu/softhsm/libsofthsm2.so",
            ],
            "win32": [r"C:\SoftHSM2\lib\softhsm2.dll"],
        },
        notes=["Testing only; not a qualified-signature token."],
    ),
]


QUALIFIED_PROVIDER_PROFILES: List[QualifiedSignatureProviderProfile] = [
    QualifiedSignatureProviderProfile(
        provider_id="certsign_ro",
        name="certSIGN",
        country="RO",
        middleware_profile_ids=[
            "thales_safenet",
            "athena_idprotect",
            "bit4id",
        ],
        token_products=["SafeNet eToken", "Aladdin eToken", "Athena", "Bit4id"],
        support_urls=[
            "https://www.certsign.ro/ro/produse/servicii-de-incredere-eidas/semnatura-electronica-cu-token/",
            "https://www.certsign.ro/ro/suport/safenet-instalarea-dispozitivului-pe-windows/",
            "https://www.certsign.ro/ro/suport/safenet-instalarea-dispozitivului-pe-macos/",
            "https://help.certsign.ro/ro/article/instalare-token-1wjedel/",
        ],
        notes=[
            "Publishes separate installation flows for SafeNet/Aladdin, Athena and Bit4id tokens.",
            "Warns that the token should not be connected before driver installation completes.",
        ],
        preferred_slots=[1, 0],
        quirks=[
            "Some SafeNet/Athena installations expose an empty management slot before the token slot.",
            "Certificate objects may appear only after PIN login.",
        ],
    ),
    QualifiedSignatureProviderProfile(
        provider_id="digisign_ro",
        name="DigiSign",
        country="RO",
        middleware_profile_ids=["thales_safenet"],
        token_products=["eToken", "Aladdin eToken", "SafeNet eToken"],
        support_urls=[
            "https://digisign.ro/tools/downloads/?action=setlang&lang=ro",
            "https://digisign.ro/tools/faq/",
            "https://helpcenter.digisign.ro/",
        ],
        notes=[
            "Publishes eToken driver downloads for 32-bit and 64-bit Windows.",
            "Older documents mention Aladdin/eToken driver verification.",
        ],
        preferred_slots=[1, 0],
        quirks=[
            "SafeNet/eToken deployments often need the vendor PKCS#11 module rather than OpenSC.",
        ],
    ),
    QualifiedSignatureProviderProfile(
        provider_id="transsped_ro",
        name="Trans Sped",
        country="RO",
        middleware_profile_ids=[
            "athena_idprotect",
            "thales_safenet",
        ],
        token_products=["Longmai", "Athena", "SafeNet/eToken"],
        support_urls=[
            "https://transsped.ro/suport",
            "https://www.transsped.ro/certificate",
        ],
        notes=[
            "Support page advertises token drivers and usage guides.",
            "Longmai guides reference a CryptoIDE PKCS#11 module on macOS.",
        ],
        preferred_slots=[1, 0],
        quirks=[
            "Token families vary; if slot 0 is empty, try the first token-present slot before changing library.",
        ],
    ),
    QualifiedSignatureProviderProfile(
        provider_id="alfasign_ro",
        name="AlfaSign / AlfaTrust",
        country="RO",
        middleware_profile_ids=["thales_safenet"],
        token_products=["SafeNet eToken 5110"],
        support_urls=[
            "https://alfasign.ro/instructiuni-utilizare/",
            "https://alfasign.ro/en/how-to-use/",
            "https://alfasign.ro/semnatura-pe-token/",
        ],
        notes=[
            "Token signature offer identifies SafeNet eToken 5110.",
            "Installation page publishes current eToken driver downloads and macOS instructions.",
        ],
        preferred_slots=[1, 0],
        quirks=[
            "SafeNet eToken 5110 commonly uses the Thales/SafeNet PKCS#11 module.",
        ],
    ),
    QualifiedSignatureProviderProfile(
        provider_id="certum_eu",
        name="Certum / Asseco Data Systems",
        country="PL/EU",
        middleware_profile_ids=["certum_cardmanager", "thales_safenet", "opensc"],
        token_products=["cryptoCertum card", "proCertum CardManager", "SimplySign Desktop"],
        support_urls=[
            "https://support.certum.eu/en/cert-offer-software-and-libraries/",
            "https://support.certum.eu/en/cert-offer-procertum-cardmanager-support/",
            "https://www.certum.eu/en/simplysign/",
        ],
        notes=[
            "Publishes SmartSign, CardManager and SimplySign Desktop packages for Windows, macOS and Linux.",
            "SimplySign is cloud/mobile rather than a physical USB token; local token flows use CardManager/cryptoCertum.",
        ],
    ),
    QualifiedSignatureProviderProfile(
        provider_id="infocert_it",
        name="Tinexta InfoCert",
        country="IT/EU",
        middleware_profile_ids=["infocert_safedive", "bit4id", "thales_safenet"],
        token_products=["Dike GoSign Business Key", "SafeDive Lib p11", "Bit4id", "GoSign"],
        support_urls=[
            "https://www.infocert.it/firma-infocert-it/installazione/",
            "https://www.infocert.it/firma-infocert-it/driver-installazione/",
            "https://help.infocert.it/home/faq/dove-posso-trovare-i-driver-e-componenti-aggiuntivi-per-la-firma-digitale",
        ],
        notes=[
            "Driver page separates SafeDive p11, Bit4id and reader drivers by token serial families.",
            "GoSign covers desktop signing; some products are remote/cloud rather than local PKCS#11 tokens.",
        ],
    ),
    QualifiedSignatureProviderProfile(
        provider_id="namirial_it",
        name="Namirial",
        country="IT/EU",
        middleware_profile_ids=["bit4id", "infocert_safedive"],
        token_products=["Namirial Sign", "FirmaCerta", "Bit4id", "Smart Card / USB Token"],
        support_urls=[
            "https://support.namirial.com/en/download/",
            "https://servicedesk.namirial.com/hc/en-gb/articles/7368073667857-Does-the-signer-need-to-configure-their-Smart-Card-USB-Token-device-before-signing",
            "https://servicedesk.namirial.com/hc/en-gb/articles/4407519269649-FirmaCerta-Error-ATTENTION-SMARTCARD-NOT-FOUND-Windows",
        ],
        notes=[
            "Namirial support recommends installing the device driver and Bit4id middleware for Smart Card/USB Token signing.",
        ],
    ),
    QualifiedSignatureProviderProfile(
        provider_id="aruba_pec_it",
        name="Aruba PEC / Aruba Sign",
        country="IT/EU",
        middleware_profile_ids=["bit4id", "thales_safenet", "opensc"],
        token_products=["Aruba Key", "Aruba Sign", "Smart card", "SIM-card USB token"],
        support_urls=[
            "https://www.pec.it/gestione-supporto-firma-digitale.aspx",
            "https://guide.pec.it/firma-digitale/utilizzo/lettore-token-da-tavolo-windows/installare-driver-del-lettore.aspx",
            "https://guide.pec.it/firma-digitale.aspx",
        ],
        notes=[
            "Aruba guidance distinguishes smart-card drivers from reader/token drivers and links platform-specific downloads.",
        ],
    ),
    QualifiedSignatureProviderProfile(
        provider_id="dtrust_de",
        name="D-Trust / Bundesdruckerei",
        country="DE/EU",
        middleware_profile_ids=["cryptovision_scinterface", "nexus_personal", "opensc"],
        token_products=["D-Trust signature card", "D-Trust seal card", "D-Trust Card Assistant"],
        support_urls=[
            "https://www.d-trust.net/en/activation-cards",
            "https://www.d-trust.net/en/solutions/d-trust-signature-card",
            "https://www.cryptovision.com/en/products/credential-management/scinterface/",
        ],
        notes=[
            "D-Trust guidance lists Nexus Personal and cryptovision SCinterface for supported card generations.",
        ],
    ),
    QualifiedSignatureProviderProfile(
        provider_id="luxtrust_lu",
        name="LuxTrust",
        country="LU/EU",
        middleware_profile_ids=["luxtrust_middleware", "thales_safenet", "opensc"],
        token_products=["LuxTrust SmartCard", "Luxembourg eID", "LuxTrust Middleware"],
        support_urls=[
            "https://www.luxtrust.com/en/middleware",
        ],
        notes=[
            "Publishes middleware downloads for SmartCard and Luxembourgish electronic identity card use.",
        ],
    ),
    QualifiedSignatureProviderProfile(
        provider_id="atrust_at",
        name="A-Trust",
        country="AT/EU",
        middleware_profile_ids=["atrust_asign", "opensc"],
        token_products=["a.sign Client", "Smartcard"],
        support_urls=[
            "https://www.a-trust.at/de/support/downloads/",
            "https://a-trust.at/downloads/client/a-sign%20Client%20Developers%20Manual.pdf",
        ],
        notes=[
            "a.sign Client is the base A-Trust software for smart-card use; developer documentation covers PKCS#11 objects.",
        ],
    ),
    QualifiedSignatureProviderProfile(
        provider_id="izenpe_es",
        name="Izenpe",
        country="ES/EU",
        middleware_profile_ids=["izenpe_idazki", "opensc"],
        token_products=["Izenpe", "Idazki Desktop", "PKCS#11 Windows package"],
        support_urls=[
            "https://www.izenpe.eus/soportedesarrollo/",
            "https://www.izenpe.eus/software/",
        ],
        notes=[
            "Izenpe publishes Windows PKCS#11 variants plus macOS and Linux packages for Idazki/Desktop flows.",
        ],
    ),
    QualifiedSignatureProviderProfile(
        provider_id="camerfirma_es",
        name="Camerfirma",
        country="ES/EU",
        middleware_profile_ids=["bit4id", "opensc"],
        token_products=["Camerfirma cryptographic card", "USB token", "card reader"],
        support_urls=[
            "https://www.camerfirma.com/ayuda/area-de-descargas/",
            "https://www.camerfirma.com/dispositivos/",
        ],
        notes=[
            "Camerfirma sells qualified-signature hardware cards/tokens and publishes a downloads area for card/reader kits.",
        ],
    ),
    QualifiedSignatureProviderProfile(
        provider_id="digicert_global",
        name="DigiCert Document Signing",
        country="GLOBAL",
        middleware_profile_ids=["thales_safenet", "yubico_piv"],
        token_products=["DigiCert-supplied hardware token", "SafeNet/Gemalto eToken 5100", "SafeNet/Gemalto eToken 5110"],
        support_urls=[
            "https://docs.digicert.com/en/certcentral/manage-certificates/document-signing-certificates.html",
            "https://knowledge.digicert.com/solution/e-token-setup-and-certification-installation.html",
            "https://docs.digicert.com/en/certcentral/manage-certificates/code-signing-certificates/order-a-code-signing-certificate.html",
        ],
        notes=[
            "AATL/document/code-signing provider; not every product is an eIDAS QES, but hardware-token support is relevant.",
        ],
    ),
    QualifiedSignatureProviderProfile(
        provider_id="globalsign_global",
        name="GlobalSign",
        country="GLOBAL",
        middleware_profile_ids=["thales_safenet"],
        token_products=["SafeNet token", "AATL document signing", "Qualified Signing Service"],
        support_urls=[
            "https://support.globalsign.com/",
            "https://support.globalsign.com/es/firmas-digitales/drivers-para-safenet",
            "https://docs.globalsign.com/solutions/services/qss/qss-faqs",
        ],
        notes=[
            "GlobalSign publishes SafeNet PKCS#11 module guidance; QSS is cloud-based, while token products use SafeNet middleware.",
        ],
    ),
    QualifiedSignatureProviderProfile(
        provider_id="entrust_global",
        name="Entrust",
        country="GLOBAL",
        middleware_profile_ids=["thales_safenet", "opensc"],
        token_products=["Document Signing Secure USB token", "Entrust Signhost", "Signing Automation Service"],
        support_urls=[
            "https://www.entrust.com/products/electronic-digital-signing",
            "https://www.entrust.com/de/knowledgebase/ssl/document-signing-certificates-how-to-install-and-use",
            "https://www.entrust.com/products/digital-signing/digital-signing-engines/signing-automation-engine",
        ],
        notes=[
            "Offers QES/cloud signing and document-signing USB-token products; on-prem automation can use approved PKCS#11 devices.",
        ],
    ),
    QualifiedSignatureProviderProfile(
        provider_id="identrust_us",
        name="IdenTrust",
        country="US/GLOBAL",
        middleware_profile_ids=["thales_safenet", "yubico_piv", "opensc"],
        token_products=["HID USB Token", "HID Smart Card", "Document Signing certificate"],
        support_urls=[
            "https://www.identrust.com/digital-certificates/document-signing",
            "https://www.identrust.com/ca-certificate-compatibility",
        ],
        notes=[
            "AATL document-signing provider with hardware delivery options; not an EU eIDAS QES profile.",
        ],
    ),
    QualifiedSignatureProviderProfile(
        provider_id="sslcom_global",
        name="SSL.com Document Signing",
        country="GLOBAL",
        middleware_profile_ids=["thales_safenet", "yubico_piv"],
        token_products=["USB eToken", "HSM", "Document Signing certificate"],
        support_urls=[
            "https://www.ssl.com/products/document-trust/document-signing/",
            "https://secure.ssl.com/certificates/document-signing",
            "https://www.ssl.com/hsm-attestation/",
        ],
        notes=[
            "AATL/document-signing provider; supports secure USB tokens/HSMs for document-signing products.",
        ],
    ),
]


def iter_provider_profiles() -> Iterable[PKCS11ProviderProfile]:
    return iter(PROVIDER_PROFILES)


def iter_qualified_provider_profiles() -> Iterable[QualifiedSignatureProviderProfile]:
    return iter(QUALIFIED_PROVIDER_PROFILES)


def qualified_provider_by_id(provider_id: str) -> Optional[QualifiedSignatureProviderProfile]:
    for profile in QUALIFIED_PROVIDER_PROFILES:
        if profile.provider_id == provider_id:
            return profile
    return None


def provider_by_id(profile_id: str) -> Optional[PKCS11ProviderProfile]:
    for profile in PROVIDER_PROFILES:
        if profile.profile_id == profile_id:
            return profile
    return None


def score_pkcs11_libraries(
    libraries: Iterable[DiscoveredPKCS11Library],
    *,
    provider_id: str = "auto",
    configured_path: str = "",
) -> List[ScoredPKCS11Library]:
    """Rank PKCS#11 library candidates for the selected qualified provider."""
    provider = qualified_provider_by_id(provider_id) if provider_id and provider_id != "auto" else None
    provider_middleware = set(provider.middleware_profile_ids if provider else [])
    configured_norm = _path_key(configured_path) if configured_path else ""
    scored: List[ScoredPKCS11Library] = []

    for library in libraries:
        score = 0
        reasons: List[str] = []
        path_key = _path_key(library.path)

        if library.exists:
            score += 500
            reasons.append("found on disk")
        else:
            score -= 250
            reasons.append("not found on disk")

        if configured_norm and path_key == configured_norm:
            score += 450
            reasons.append("currently configured")

        source = library.source.lower()
        if source == "configured":
            score += 220
            reasons.append("configured path")
        elif source.startswith("env:"):
            score += 170
            reasons.append("environment variable")
        elif "native" in source:
            score += 150
            reasons.append("native OS scan")
        elif source.startswith("p11-kit:"):
            score += 140
            reasons.append("p11-kit module")
        elif source == "catalog":
            score += 70
            reasons.append("catalog candidate")

        if provider is not None:
            if library.profile_id and library.profile_id in provider_middleware:
                score += 300
                reasons.append(f"matches {provider.name} middleware")
            elif _library_text_matches_provider(library, provider):
                score += 120
                reasons.append(f"name/path resembles {provider.name} token software")
            elif library.profile_id == "opensc":
                score += 40
                reasons.append("OpenSC fallback candidate")
            elif library.profile_id:
                score -= 40
                reasons.append(f"not listed for {provider.name}")
        elif library.profile_id:
            score += 40
            reasons.append("known middleware profile")

        scored.append(ScoredPKCS11Library(library=library, score=score, reasons=_dedupe_text(reasons)))

    return sorted(
        scored,
        key=lambda item: (
            item.score,
            1 if item.library.exists else 0,
            -len(item.library.path),
        ),
        reverse=True,
    )


def provider_preferred_slots(provider_id: str) -> List[int]:
    provider = qualified_provider_by_id(provider_id)
    return list(provider.preferred_slots) if provider is not None else []


def provider_quirks(provider_id: str) -> List[str]:
    provider = qualified_provider_by_id(provider_id)
    if provider is None:
        return []
    return _dedupe_text([*provider.quirks, *provider.notes])


def catalog_library_candidates(key: Optional[str] = None) -> List[DiscoveredPKCS11Library]:
    """Return all catalog candidates for the selected platform."""
    candidates: List[DiscoveredPKCS11Library] = []
    for profile in PROVIDER_PROFILES:
        for path in profile.paths_for_platform(key):
            candidates.append(
                DiscoveredPKCS11Library(
                    path=path,
                    profile_id=profile.profile_id,
                    profile_name=profile.name,
                    source="catalog",
                    exists=os.path.isfile(path),
                )
            )
    return _dedupe_libraries(candidates)


def _env_path_candidates() -> List[DiscoveredPKCS11Library]:
    env_names = (
        "SIGNPDF_PKCS11_PATHS",
        "PKCS11_MODULE_PATH",
        "PKCS11_LIB",
        "PKCS11_LIBRARY",
    )
    results: List[DiscoveredPKCS11Library] = []
    for env_name in env_names:
        value = os.environ.get(env_name, "")
        if not value:
            continue
        for raw in value.split(os.pathsep):
            path = raw.strip()
            if path:
                results.append(
                    DiscoveredPKCS11Library(
                        path=path,
                        profile_id=_guess_profile_id(Path(path)),
                        profile_name=_guess_profile_name(Path(path)),
                        source=f"env:{env_name}",
                        exists=os.path.isfile(path),
                    )
                )
    return results


def _p11_kit_module_dirs(key: Optional[str] = None) -> List[Path]:
    if platform_key(key) != "linux":
        return []
    dirs = [
        Path("/usr/share/p11-kit/modules"),
        Path("/usr/local/share/p11-kit/modules"),
        Path("/etc/pkcs11/modules"),
    ]
    xdg_data_dirs = os.environ.get("XDG_DATA_DIRS", "")
    for root in xdg_data_dirs.split(os.pathsep):
        if root.strip():
            dirs.append(Path(root) / "p11-kit" / "modules")
    return dirs


def p11_kit_library_candidates(key: Optional[str] = None) -> List[DiscoveredPKCS11Library]:
    """Read p11-kit module files and extract module paths."""
    results: List[DiscoveredPKCS11Library] = []
    for module_dir in _p11_kit_module_dirs(key):
        if not module_dir.is_dir():
            continue
        for module_file in sorted(module_dir.glob("*.module")):
            try:
                lines = module_file.read_text(encoding="utf-8", errors="ignore").splitlines()
            except OSError:
                continue
            for line in lines:
                stripped = line.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                if stripped.startswith("module:"):
                    path = stripped.split(":", 1)[1].strip()
                elif stripped.startswith("module="):
                    path = stripped.split("=", 1)[1].strip()
                else:
                    continue
                if path:
                    profile_id = _guess_profile_id(Path(path))
                    results.append(
                        DiscoveredPKCS11Library(
                            path=path,
                            profile_id=profile_id,
                            profile_name=_guess_profile_name(Path(path)) if profile_id else module_file.stem,
                            source=f"p11-kit:{module_file}",
                            exists=os.path.isfile(path),
                        )
                    )
    return _dedupe_libraries(results)


def native_library_candidates(key: Optional[str] = None) -> List[DiscoveredPKCS11Library]:
    """Return OS-native PKCS#11 library candidates.

    This is separate from the static catalog: it inspects install locations
    that are platform-specific and may contain vendor-specific paths unknown
    to the bundled catalog.
    """
    current = platform_key(key)
    if current == "darwin":
        return macos_native_library_candidates()
    if current == "win32":
        return windows_native_library_candidates()
    if current == "linux":
        return linux_native_library_candidates()
    return []


def macos_native_library_candidates(
    roots: Optional[Sequence[Path | str]] = None,
) -> List[DiscoveredPKCS11Library]:
    """Scan common macOS middleware locations."""
    root_paths = [Path(p) for p in roots] if roots is not None else [
        Path("/Library/Frameworks"),
        Path("/Library/Application Support"),
        Path("/Applications"),
        Path("/usr/local/lib"),
        Path("/opt/homebrew/lib"),
    ]
    name_patterns = (
        "*pkcs11*.dylib",
        "*PKCS11*.dylib",
        "*p11*.dylib",
        "*P11*.dylib",
        "*Cryptoki*.dylib",
        "*cryptoki*.dylib",
        "libeTPkcs11.dylib",
        "libIDPrimePKCS11.dylib",
        "opensc-pkcs11.so",
        "libykcs11.dylib",
        "libbit4xpki.dylib",
        "libcvP11.dylib",
    )
    results: List[DiscoveredPKCS11Library] = []
    for root in root_paths:
        if not root.exists():
            continue
        for path in _iter_matching_files(root, name_patterns):
            results.append(
                DiscoveredPKCS11Library(
                    path=str(path),
                    profile_id=_guess_profile_id(path),
                    profile_name=_guess_profile_name(path),
                    source="macos-native",
                    exists=True,
                )
            )
    return _dedupe_libraries(results)


def windows_native_library_candidates(
    roots: Optional[Sequence[Path | str]] = None,
) -> List[DiscoveredPKCS11Library]:
    """Scan Windows Registry and installation directories for PKCS#11 DLLs."""
    results: List[DiscoveredPKCS11Library] = []
    results.extend(_windows_registry_pkcs11_candidates())
    root_paths = [Path(p) for p in roots] if roots is not None else _windows_default_scan_roots()
    name_patterns = (
        "*pkcs11*.dll",
        "*PKCS11*.dll",
        "*p11*.dll",
        "*P11*.dll",
        "*cryptoki*.dll",
        "*Cryptoki*.dll",
        "eTPkcs11.dll",
        "IDPrimePKCS11.dll",
        "opensc-pkcs11.dll",
        "libykcs11.dll",
        "bit4xpki.dll",
        "asepkcs.dll",
        "OcsCryptoki.dll",
        "cvP11.dll",
        "DTRUST_PKI_PKCS11.dll",
    )
    for root in root_paths:
        if not root.exists():
            continue
        for path in _iter_matching_files(root, name_patterns):
            if not _library_matches_process(path):
                continue
            results.append(
                DiscoveredPKCS11Library(
                    path=str(path),
                    profile_id=_guess_profile_id(path),
                    profile_name=_guess_profile_name(path),
                    source="windows-native",
                    exists=True,
                )
            )
    return _dedupe_libraries(results)


def linux_native_library_candidates(
    roots: Optional[Sequence[Path | str]] = None,
) -> List[DiscoveredPKCS11Library]:
    """Scan common Linux middleware locations outside p11-kit metadata."""
    root_paths = [Path(p) for p in roots] if roots is not None else [
        Path("/usr/lib"),
        Path("/usr/lib64"),
        Path("/usr/lib/x86_64-linux-gnu"),
        Path("/usr/lib/aarch64-linux-gnu"),
        Path("/usr/local/lib"),
        Path("/opt"),
    ]
    name_patterns = (
        "*pkcs11*.so",
        "*PKCS11*.so",
        "*p11*.so",
        "*P11*.so",
        "*cryptoki*.so",
        "*Cryptoki*.so",
        "libeTPkcs11.so",
        "libIDPrimePKCS11.so",
        "opensc-pkcs11.so",
        "libykcs11.so",
        "libbit4xpki.so",
        "libASEP11.so",
        "libOcsCryptoki.so",
        "libcvP11.so",
        "libsofthsm2.so",
    )
    results: List[DiscoveredPKCS11Library] = []
    for root in root_paths:
        if not root.exists():
            continue
        for path in _iter_matching_files(root, name_patterns):
            results.append(
                DiscoveredPKCS11Library(
                    path=str(path),
                    profile_id=_guess_profile_id(path),
                    profile_name=_guess_profile_name(path),
                    source="linux-native",
                    exists=True,
                )
            )
    return _dedupe_libraries(results)


_DEEP_VENDOR_FOLDERS = (
    "SafeNet", "Thales", "Gemalto", "Bit4id", "Oberthur", "IDEMIA", "Charismathics",
)


def _library_matches_process(path: Path) -> bool:
    """False for a Windows DLL of the other bitness, which cannot be loaded."""
    import struct
    import sys

    if sys.platform != "win32" or path.suffix.lower() != ".dll":
        return True
    try:
        with open(path, "rb") as f:
            head = f.read(64)
            if head[:2] != b"MZ":
                return True
            f.seek(struct.unpack_from("<I", head, 60)[0])
            sig = f.read(6)
        if sig[:4] != b"PE\0\0":
            return True
        machine = struct.unpack_from("<H", sig, 4)[0]
    except (OSError, struct.error):
        return True
    is_64bit_process = struct.calcsize("P") == 8
    return (machine != 0x014C) if is_64bit_process else (machine == 0x014C)


def _iter_matching_files(root: Path, patterns: Sequence[str]) -> Iterable[Path]:
    """Yield files matching one of the patterns under root.

    Search depth is intentionally limited to avoid slow full-disk scans in
    application startup paths.
    """
    try:
        for pattern in patterns:
            for path in root.glob(pattern):
                if path.is_file():
                    yield path
            for path in root.glob(f"*/{pattern}"):
                if path.is_file():
                    yield path
            for path in root.glob(f"*/*/{pattern}"):
                if path.is_file():
                    yield path
            for path in root.glob(f"*/*/*/{pattern}"):
                if path.is_file():
                    yield path
        # Vendor folders go deeper, e.g.
        # Program Files\\SafeNet\\Authentication\\SAC\\x64\\IDPrimePKCS1164.dll
        for vendor in _DEEP_VENDOR_FOLDERS:
            base = root / vendor
            if not base.is_dir():
                continue
            for pattern in patterns:
                for path in base.rglob(pattern):
                    if path.is_file():
                        yield path
    except OSError:
        return


def _windows_default_scan_roots() -> List[Path]:
    roots = []
    for env_name in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "SystemRoot"):
        value = os.environ.get(env_name, "")
        if not value:
            continue
        root = Path(value)
        roots.append(root / "System32" if env_name == "SystemRoot" else root)
    return roots


def _windows_registry_pkcs11_candidates() -> List[DiscoveredPKCS11Library]:
    if platform_key() != "win32":
        return []
    try:
        import winreg
    except Exception:
        return []

    registry_roots = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography\Calais\SmartCards"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Cryptography\Calais\SmartCards"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    value_names = (
        "Crypto Provider",
        "PKCS11Library",
        "PKCS11 Library",
        "PKCS#11",
        "Module",
        "Path",
        "InstallLocation",
        "DisplayIcon",
    )
    results: List[DiscoveredPKCS11Library] = []
    for hive, subkey in registry_roots:
        results.extend(_windows_registry_scan_key(winreg, hive, subkey, value_names))
    return _dedupe_libraries(results)


def _windows_registry_scan_key(winreg, hive, subkey: str, value_names: Sequence[str]):
    results: List[DiscoveredPKCS11Library] = []
    try:
        key = winreg.OpenKey(hive, subkey)
    except OSError:
        return results
    with key:
        for value_name in value_names:
            try:
                value, _kind = winreg.QueryValueEx(key, value_name)
                path = _normalise_windows_registry_path(str(value))
                if path and path.lower().endswith(".dll"):
                    results.append(
                        DiscoveredPKCS11Library(
                            path=path,
                            profile_id=_guess_profile_id(Path(path)),
                            profile_name=_guess_profile_name(Path(path)),
                            source=f"windows-registry:{subkey}",
                            exists=os.path.isfile(path),
                        )
                    )
            except OSError:
                pass
        try:
            subkey_count = winreg.QueryInfoKey(key)[0]
        except OSError:
            subkey_count = 0
        for index in range(subkey_count):
            try:
                child_name = winreg.EnumKey(key, index)
            except OSError:
                continue
            child_path = f"{subkey}\\{child_name}"
            results.extend(_windows_registry_scan_key(winreg, hive, child_path, value_names))
    return results


def _normalise_windows_registry_path(value: str) -> str:
    path = value.strip().strip('"')
    if "," in path and path.lower().endswith((".dll,0", ".dll,-0")):
        path = path.rsplit(",", 1)[0]
    if path.lower().endswith(".exe"):
        return ""
    return os.path.expandvars(path)


def _guess_profile_id(path: Path) -> str:
    value = str(path).lower()
    if "etp" in value or "etoken" in value or "idprime" in value or "safenet" in value:
        return "thales_safenet"
    if "opensc" in value:
        return "opensc"
    if "ykcs11" in value or "yubico" in value:
        return "yubico_piv"
    if "bit4" in value:
        return "bit4id"
    if "asep" in value or "athena" in value or "idprotect" in value:
        return "athena_idprotect"
    if "ocscryptoki" in value or "oberthur" in value or "idemia" in value:
        return "oberthur_idemia"
    if "procertum" in value or "certum" in value:
        return "certum_cardmanager"
    if "safedive" in value or "gosign" in value or "infocert" in value:
        return "infocert_safedive"
    if "cvp11" in value or "scinterface" in value or "dtrust" in value:
        return "cryptovision_scinterface"
    if "nexus" in value or "personal" in value:
        return "nexus_personal"
    if "luxtrust" in value:
        return "luxtrust_middleware"
    if "a-sign" in value or "atrust" in value or "a.trust" in value:
        return "atrust_asign"
    if "izenpe" in value or "idazki" in value:
        return "izenpe_idazki"
    if "cardos" in value:
        return "cardos"
    if "softhsm" in value:
        return "sofhsm"
    return ""


def _guess_profile_name(path: Path) -> str:
    profile_id = _guess_profile_id(path)
    profile = provider_by_id(profile_id)
    if profile is not None:
        return profile.name
    value = str(path).lower()
    if "pkcs" in value or "p11" in value or "cryptoki" in value:
        return path.stem
    if "softhsm" in value:
        return "SoftHSM"
    return path.stem


def discover_pkcs11_libraries(
    extra_paths: Optional[Iterable[str]] = None,
    *,
    include_missing_catalog: bool = False,
    key: Optional[str] = None,
) -> List[DiscoveredPKCS11Library]:
    """Discover PKCS#11 libraries from env, p11-kit and the local catalog."""
    candidates: List[DiscoveredPKCS11Library] = []
    for path in extra_paths or []:
        if path:
            profile_id = _guess_profile_id(Path(str(path)))
            candidates.append(
                DiscoveredPKCS11Library(
                    path=str(path),
                    profile_id=profile_id,
                    profile_name=_guess_profile_name(Path(str(path))) if profile_id else "",
                    source="configured",
                    exists=os.path.isfile(str(path)),
                )
            )
    candidates.extend(_env_path_candidates())
    candidates.extend(p11_kit_library_candidates(key))
    candidates.extend(native_library_candidates(key))
    catalog = catalog_library_candidates(key)
    if include_missing_catalog:
        candidates.extend(catalog)
    else:
        candidates.extend(item for item in catalog if item.exists)
    return _dedupe_libraries(candidates)


def _dedupe_libraries(items: Iterable[DiscoveredPKCS11Library]) -> List[DiscoveredPKCS11Library]:
    deduped: List[DiscoveredPKCS11Library] = []
    seen = set()
    for item in items:
        path = item.path.strip()
        if not path:
            continue
        key = os.path.normcase(os.path.abspath(os.path.expanduser(path)))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


def _library_text_matches_provider(
    library: DiscoveredPKCS11Library,
    provider: QualifiedSignatureProviderProfile,
) -> bool:
    haystack = " ".join(
        [
            library.path,
            library.profile_id,
            library.profile_name,
        ]
    ).lower()
    needles = [provider.name, *provider.token_products, *provider.middleware_profile_ids]
    return any(_token_match(needle, haystack) for needle in needles)


def _token_match(needle: str, haystack: str) -> bool:
    parts = [
        part.strip().lower()
        for raw in needle.replace("/", " ").replace("-", " ").split()
        for part in raw.split()
        if len(part.strip()) >= 4
    ]
    return any(part in haystack for part in parts)


def _path_key(path: str) -> str:
    return os.path.normcase(os.path.abspath(os.path.expanduser(str(path).strip())))


def _dedupe_text(items: Iterable[str]) -> List[str]:
    out: List[str] = []
    seen = set()
    for item in items:
        text = str(item).strip()
        if not text or text in seen:
            continue
        out.append(text)
        seen.add(text)
    return out
