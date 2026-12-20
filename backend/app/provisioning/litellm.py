"""LiteLLM admin API adapter (SPEC §6.4): one virtual key per project, with a budget.

LiteLLM only returns a key's value when it is generated, and the platform never stores it. So
"ensure" means: generate a key for the alias; if the alias already exists (an earlier attempt whose
key was lost), delete the old key and generate a new one. The service only calls this when the
OpenShell provider holding the key is missing.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx
from pydantic import SecretStr

from app.provisioning.ports import ProvisioningError

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 10.0


class HttpLiteLLMAdmin:
    def __init__(
        self, base_url: str, master_key: SecretStr, *, http: httpx.AsyncClient | None = None
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._master_key = master_key
        self._http = http or httpx.AsyncClient(timeout=DEFAULT_TIMEOUT)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _post(self, path: str, body: dict[str, Any]) -> httpx.Response:
        try:
            return await self._http.post(
                self._base_url + path,
                json=body,
                headers={"Authorization": f"Bearer {self._master_key.get_secret_value()}"},
            )
        except httpx.HTTPError as exc:
            raise ProvisioningError(f"LiteLLM {path} unreachable ({type(exc).__name__})") from None

    async def key_info(self, key: SecretStr) -> dict[str, Any]:
        """`POST /key/info`: metadata of a key (used to check a freshly generated key)."""
        response = await self._post("/key/info", {"key": key.get_secret_value()})
        if response.status_code != 200:
            raise ProvisioningError(f"LiteLLM /key/info returned {response.status_code}")
        data = response.json()
        info = data.get("info", data) if isinstance(data, dict) else {}
        return info if isinstance(info, dict) else {}

    async def ensure_project_key(
        self, *, alias: str, models: list[str], max_budget: float
    ) -> SecretStr:
        body = {
            "key_alias": alias,
            "models": models,
            "max_budget": max_budget,
            "metadata": {"managed_by": "agents-platform"},
        }
        response = await self._post("/key/generate", body)
        if response.status_code == 400 and "alias" in response.text.lower():
            logger.info("litellm key alias exists, re-issuing the key", extra={"alias": alias})
            deleted = await self._post("/key/delete", {"key_aliases": [alias]})
            if deleted.status_code != 200:
                raise ProvisioningError(f"LiteLLM /key/delete returned {deleted.status_code}")
            response = await self._post("/key/generate", body)
        if response.status_code != 200:
            raise ProvisioningError(f"LiteLLM /key/generate returned {response.status_code}")
        try:
            value = response.json().get("key")
        except ValueError:
            value = None
        if not isinstance(value, str) or not value:
            raise ProvisioningError("LiteLLM /key/generate returned no key")
        key = SecretStr(value)
        info = await self.key_info(key)
        if info.get("key_alias") not in (None, alias):
            raise ProvisioningError("LiteLLM returned a key for another alias")
        return key
