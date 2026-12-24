"""certSIGN Romania -- CSC API v2 adapter."""
from __future__ import annotations

import base64
import logging
from typing import List, Optional

from .base import (
    CloudSigningAdapter, CloudCertificate, CloudSignResult, sanitized_error,
)

log = logging.getLogger(__name__)


class CertSignAdapter(CloudSigningAdapter):
    """Adapter for certSIGN's Cloud Signature Consortium (CSC) API."""

    BASE_URL = "https://msign.certdigital.ro/csc/v2"

    def __init__(self):
        self._token: Optional[str] = None
        self._session = None

    def _get_session(self):
        if self._session is None:
            import requests
            self._session = requests.Session()
        return self._session

    def _headers(self) -> dict:
        h = {"Content-Type": "application/json"}
        if self._token:
            h["Authorization"] = f"Bearer {self._token}"
        return h

    def _post(self, endpoint: str, data: dict) -> dict:
        url = f"{self.BASE_URL}/{endpoint}"
        resp = self._get_session().post(url, json=data, headers=self._headers(), timeout=30)
        resp.raise_for_status()
        return resp.json()

    def _get(self, endpoint: str) -> dict:
        url = f"{self.BASE_URL}/{endpoint}"
        resp = self._get_session().get(url, headers=self._headers(), timeout=30)
        resp.raise_for_status()
        return resp.json()

    def get_service_name(self) -> str:
        return "certSIGN"

    def authenticate(self, username: str, password: str, otp: str = "") -> bool:
        try:
            data = {"rememberMe": False, "lang": "ro"}
            if otp:
                data["otp"] = otp
            resp = self._get_session().post(
                f"{self.BASE_URL}/auth/login",
                json=data,
                auth=(username, password),
                headers={"Content-Type": "application/json"},
                timeout=30,
            )
            if resp.status_code == 200:
                body = resp.json()
                self._token = body.get("access_token", "")
                return bool(self._token)
            log.warning(f"certSIGN auth failed: {resp.status_code}")
            return False
        except Exception as e:
            log.error(f"certSIGN auth error: {sanitized_error(e)}")
            return False

    def list_certificates(self) -> List[CloudCertificate]:
        try:
            body = self._post("credentials/list", {})
            certs = []
            for c in body.get("certs", body.get("credentialIDs", [])):
                if isinstance(c, str):
                    # Just credential IDs -- need to fetch info for each
                    info = self._post("credentials/info", {"credentialID": c})
                    cert_info = info.get("cert", {})
                    certs.append(CloudCertificate(
                        name=cert_info.get("subjectDN", c),
                        serial=cert_info.get("serialNumber", ""),
                        issuer=cert_info.get("issuerDN", ""),
                        valid_from=cert_info.get("validFrom", ""),
                        valid_to=cert_info.get("validTo", ""),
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
            # Note: an error here returns [] just like a genuinely empty list;
            # the logged error is the only signal of a transport/auth failure.
            log.error(f"certSIGN list_certificates error: {sanitized_error(e)}")
            return []

    def sign_hash(self, credential_id: str, hash_bytes: bytes,
                  hash_algo: str = "SHA256", pin: str = "") -> CloudSignResult:
        try:
            # Map algo names to OIDs
            algo_oids = {
                "SHA256": "2.16.840.1.101.3.4.2.1",
                "SHA384": "2.16.840.1.101.3.4.2.2",
                "SHA512": "2.16.840.1.101.3.4.2.3",
            }
            data = {
                "credentialID": credential_id,
                "hash": [base64.b64encode(hash_bytes).decode()],
                "hashAlgo": algo_oids.get(hash_algo, algo_oids["SHA256"]),
                "signAlgo": "1.2.840.113549.1.1.11",  # SHA256withRSA
            }
            if pin:
                data["SAD"] = pin

            body = self._post("signatures/signHash", data)
            sigs = body.get("signatures", [])
            if sigs:
                signed = base64.b64decode(sigs[0])
                return CloudSignResult(success=True, signed_hash=signed)
            return CloudSignResult(success=False, error="No signature returned")
        except Exception as e:
            log.error(f"certSIGN sign_hash error: {sanitized_error(e)}")
            return CloudSignResult(success=False, error=sanitized_error(e))

    def get_certificate_chain(self, credential_id: str) -> List[bytes]:
        try:
            info = self._post("credentials/info", {
                "credentialID": credential_id,
                "certificates": "chain",
            })
            chain = info.get("cert", {}).get("certificates", [])
            return [base64.b64decode(c) for c in chain]
        except Exception as e:
            log.error(f"certSIGN get_certificate_chain error: {sanitized_error(e)}")
            return []
