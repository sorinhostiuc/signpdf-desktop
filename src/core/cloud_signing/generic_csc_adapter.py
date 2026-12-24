"""Generic CSC (Cloud Signature Consortium) API adapter.

Works with any CSC API v1/v2 compliant remote signing service.
Providers include: certSIGN, DigiSign, InfoCert, Swisscom AIS,
SSL.com eSigner, GlobalSign DSS, Entrust, ZohoSign, DocuSign, etc.
"""
from __future__ import annotations

import base64
import logging
from typing import List, Optional
from dataclasses import dataclass

from .base import (
    CloudSigningAdapter, CloudCertificate, CloudSignResult, sanitized_error,
)

log = logging.getLogger(__name__)


@dataclass
class CSCProviderConfig:
    """Configuration for a CSC API provider."""
    name: str
    base_url: str
    auth_endpoint: str = "auth/login"           # POST
    credentials_list: str = "credentials/list"   # POST
    credentials_info: str = "credentials/info"   # POST
    sign_hash: str = "signatures/signHash"       # POST
    oauth2: bool = False                         # Some providers use OAuth2 flow
    auth_type: str = "basic"                     # basic, bearer, oauth2


# Pre-configured providers (users can also add custom ones)
KNOWN_PROVIDERS: dict[str, CSCProviderConfig] = {
    "certsign": CSCProviderConfig(
        name="certSIGN (Romania)",
        base_url="https://msign.certdigital.ro/csc/v2",
    ),
    "digisign": CSCProviderConfig(
        name="DigiSign (Romania)",
        base_url="https://remote.digisign.ro/csc/v1",
    ),
    "infocert": CSCProviderConfig(
        name="InfoCert (Italy)",
        base_url="https://rss.infocert.digital/csc/v1",
    ),
    "swisscom": CSCProviderConfig(
        name="Swisscom AIS (Switzerland)",
        base_url="https://ais.swisscom.com/csc/v1",
    ),
    "ssl_com": CSCProviderConfig(
        name="SSL.com eSigner",
        base_url="https://cs.ssl.com/csc/v0",
    ),
    "globalsign": CSCProviderConfig(
        name="GlobalSign DSS",
        base_url="https://emea.api.dss.globalsign.com/csc/v2",
    ),
    "entrust": CSCProviderConfig(
        name="Entrust",
        base_url="https://pki.entrust.com/csc/v1",
    ),
    "docusign": CSCProviderConfig(
        name="DocuSign",
        base_url="https://signature.docusign.com/csc/v1",
    ),
    "harica": CSCProviderConfig(
        name="HARICA (Greece)",
        base_url="https://remote.harica.gr/csc/v1",
    ),
    "actalis": CSCProviderConfig(
        name="Actalis (Italy)",
        base_url="https://cssserver.actalis.it/csc/v1",
    ),
    "zetes": CSCProviderConfig(
        name="Zetes (Belgium)",
        base_url="https://sign.zetes.com/csc/v1",
    ),
    "custom": CSCProviderConfig(
        name="Custom CSC Provider",
        base_url="",  # User must provide
    ),
}


class GenericCSCAdapter(CloudSigningAdapter):
    """Generic Cloud Signature Consortium (CSC) API adapter.

    Works with any provider that implements the CSC standard.
    See https://cloudsignatureconsortium.org/
    """

    def __init__(self, provider: CSCProviderConfig):
        self._provider = provider
        self._token: Optional[str] = None
        self._session = None

    def _get_session(self):
        if self._session is None:
            import requests
            self._session = requests.Session()
        return self._session

    def _headers(self) -> dict:
        h = {"Content-Type": "application/json", "Accept": "application/json"}
        if self._token:
            h["Authorization"] = f"Bearer {self._token}"
        return h

    def _url(self, endpoint: str) -> str:
        base = self._provider.base_url.rstrip("/")
        return f"{base}/{endpoint}"

    def _post(self, endpoint: str, data: dict) -> dict:
        url = self._url(endpoint)
        resp = self._get_session().post(url, json=data, headers=self._headers(), timeout=30)
        resp.raise_for_status()
        return resp.json()

    def get_service_name(self) -> str:
        return self._provider.name

    def authenticate(self, username: str, password: str, otp: str = "") -> bool:
        try:
            data = {"rememberMe": False}
            if otp:
                data["otp"] = otp

            if self._provider.auth_type == "basic":
                resp = self._get_session().post(
                    self._url(self._provider.auth_endpoint),
                    json=data,
                    auth=(username, password),
                    headers={"Content-Type": "application/json"},
                    timeout=30,
                )
            else:
                data["username"] = username
                data["password"] = password
                resp = self._get_session().post(
                    self._url(self._provider.auth_endpoint),
                    json=data,
                    headers={"Content-Type": "application/json"},
                    timeout=30,
                )

            if resp.status_code == 200:
                body = resp.json()
                self._token = body.get("access_token", body.get("token", ""))
                return bool(self._token)
            log.warning(f"CSC auth failed ({self._provider.name}): {resp.status_code}")
            return False
        except Exception as e:
            log.error(f"CSC auth error ({self._provider.name}): {sanitized_error(e)}")
            return False

    def list_certificates(self) -> List[CloudCertificate]:
        try:
            body = self._post(self._provider.credentials_list, {})
            certs = []
            credential_ids = body.get("credentialIDs", body.get("certs", []))

            for c in credential_ids:
                if isinstance(c, str):
                    try:
                        info = self._post(self._provider.credentials_info, {"credentialID": c})
                        cert_info = info.get("cert", {})
                        certs.append(CloudCertificate(
                            name=cert_info.get("subjectDN", c),
                            serial=cert_info.get("serialNumber", ""),
                            issuer=cert_info.get("issuerDN", ""),
                            valid_from=cert_info.get("validFrom", ""),
                            valid_to=cert_info.get("validTo", ""),
                            credential_id=c,
                        ))
                    except Exception as e:
                        log.warning(f"Could not fetch cert info for {c}: {e}")
                        certs.append(CloudCertificate(
                            name=c, serial="", issuer="", valid_from="", valid_to="",
                            credential_id=c,
                        ))
                elif isinstance(c, dict):
                    certs.append(CloudCertificate(
                        name=c.get("subjectDN", c.get("credentialID", "")),
                        serial=c.get("serialNumber", ""),
                        issuer=c.get("issuerDN", ""),
                        valid_from=c.get("validFrom", ""),
                        valid_to=c.get("validTo", ""),
                        credential_id=c.get("credentialID", ""),
                    ))
            return certs
        except Exception as e:
            log.error(f"CSC list_certificates error ({self._provider.name}): {sanitized_error(e)}")
            return []

    def sign_hash(self, credential_id: str, hash_bytes: bytes,
                  hash_algo: str = "SHA256", pin: str = "") -> CloudSignResult:
        try:
            algo_oids = {
                "SHA256": "2.16.840.1.101.3.4.2.1",
                "SHA384": "2.16.840.1.101.3.4.2.2",
                "SHA512": "2.16.840.1.101.3.4.2.3",
                "SHA1":   "1.3.14.3.2.26",
            }
            data = {
                "credentialID": credential_id,
                "hash": [base64.b64encode(hash_bytes).decode()],
                "hashAlgo": algo_oids.get(hash_algo, algo_oids["SHA256"]),
                "signAlgo": "1.2.840.113549.1.1.11",  # SHA256withRSA
            }
            if pin:
                data["SAD"] = pin

            body = self._post(self._provider.sign_hash, data)
            sigs = body.get("signatures", [])
            if sigs:
                signed = base64.b64decode(sigs[0])
                return CloudSignResult(success=True, signed_hash=signed)
            return CloudSignResult(success=False, error="No signature returned by provider")
        except Exception as e:
            log.error(f"CSC sign_hash error ({self._provider.name}): {sanitized_error(e)}")
            return CloudSignResult(success=False, error=sanitized_error(e))

    def get_certificate_chain(self, credential_id: str) -> List[bytes]:
        try:
            info = self._post(self._provider.credentials_info, {
                "credentialID": credential_id,
                "certificates": "chain",
            })
            chain = info.get("cert", {}).get("certificates", [])
            return [base64.b64decode(c) for c in chain]
        except Exception as e:
            log.error(f"CSC get_certificate_chain error ({self._provider.name}): {sanitized_error(e)}")
            return []
