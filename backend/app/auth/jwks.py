"""JWKS of the OIDC issuer: discovery, 10-minute cache, reload on unknown `kid` (SPEC §3.1)."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from typing import Any

import httpx
import jwt

logger = logging.getLogger(__name__)

CACHE_SECONDS = 600
# Reloads triggered by an unknown `kid` are throttled so that forged tokens cannot hammer the IdP.
UNKNOWN_KID_RELOAD_INTERVAL = 30
# After a failed refresh, the previous keys are kept and the IdP is retried after this delay.
FAILED_REFRESH_RETRY_SECONDS = 30
# Asymmetric keys only: a symmetric (`oct`) key would allow HMAC algorithm confusion.
ALLOWED_KEY_TYPES = frozenset({"RSA", "EC"})


class JwksError(Exception):
    """The JWKS could not be fetched or does not contain the requested key."""


class JwksCache:
    def __init__(
        self,
        issuer: str,
        client: httpx.AsyncClient | None = None,
        *,
        cache_seconds: float = CACHE_SECONDS,
        unknown_kid_reload_interval: float = UNKNOWN_KID_RELOAD_INTERVAL,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.issuer = issuer.rstrip("/")
        self._client = client or httpx.AsyncClient(timeout=10)
        self._cache_seconds = cache_seconds
        self._unknown_kid_interval = unknown_kid_reload_interval
        self._clock = clock
        self._keys: dict[str, jwt.PyJWK] = {}
        self._fetched_at: float | None = None
        self._last_unknown_kid_reload: float | None = None
        self._failed_at: float | None = None
        self._lock = asyncio.Lock()

    async def get_key(self, kid: str | None) -> jwt.PyJWK:
        if kid is None:
            raise JwksError("token has no kid")
        if self._is_stale():
            await self._refresh(force=False)
        key = self._keys.get(kid)
        if key is not None:
            return key
        now = self._clock()
        last = self._last_unknown_kid_reload
        if last is None or now - last >= self._unknown_kid_interval:
            self._last_unknown_kid_reload = now
            await self._refresh(force=True)
            key = self._keys.get(kid)
            if key is not None:
                return key
        raise JwksError(f"unknown kid {kid!r}")

    def _is_stale(self) -> bool:
        if self._fetched_at is None:
            return True
        if self._clock() - self._fetched_at <= self._cache_seconds:
            return False
        # After a failed refresh, keep serving the previous keys until the retry delay passes.
        failed = self._failed_at
        return failed is None or self._clock() - failed >= FAILED_REFRESH_RETRY_SECONDS

    async def _refresh(self, *, force: bool) -> None:
        async with self._lock:
            # Another request may have refreshed while we waited for the lock.
            if not force and not self._is_stale():
                return
            try:
                keys = await self._fetch_keys()
            except JwksError:
                self._failed_at = self._clock()
                if not self._keys:
                    raise
                logger.warning("JWKS refresh failed, keeping the previous keys")
                return
            self._keys = keys
            self._fetched_at = self._clock()
            self._failed_at = None

    async def _fetch_keys(self) -> dict[str, jwt.PyJWK]:
        try:
            discovery = await self._get_json(f"{self.issuer}/.well-known/openid-configuration")
            jwks_uri = discovery.get("jwks_uri")
            if not isinstance(jwks_uri, str):
                raise JwksError("discovery document has no jwks_uri")
            jwks = await self._get_json(jwks_uri)
        except (httpx.HTTPError, ValueError) as exc:
            raise JwksError(f"cannot fetch JWKS: {exc.__class__.__name__}") from exc
        keys: dict[str, jwt.PyJWK] = {}
        for data in jwks.get("keys", []):
            if (
                not isinstance(data, dict)
                or data.get("use", "sig") != "sig"
                or data.get("kty") not in ALLOWED_KEY_TYPES
                or not isinstance(data.get("kid"), str)
            ):
                continue
            try:
                keys[data["kid"]] = jwt.PyJWK(data)
            except jwt.PyJWTError:
                logger.warning("ignoring unusable JWK", extra={"kid": data.get("kid")})
        return keys

    async def _get_json(self, url: str) -> dict[str, Any]:
        response = await self._client.get(url)
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object")
        return data

    async def aclose(self) -> None:
        await self._client.aclose()
