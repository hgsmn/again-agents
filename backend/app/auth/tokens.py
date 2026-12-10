"""Validation of user JWTs (SPEC §3.1)."""

from __future__ import annotations

from typing import Any

import jwt

from app.auth.jwks import JwksCache, JwksError
from app.auth.models import CurrentUser, normalize_groups
from app.config import Settings

LEEWAY_SECONDS = 30
ALLOWED_ALGORITHMS = ["RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384"]


class InvalidToken(Exception):
    """The bearer token is missing, malformed or does not validate."""


def get_claim(claims: dict[str, Any], path: str) -> Any:
    """Read a possibly nested claim such as `realm_access.roles`."""
    value: Any = claims
    for part in path.split("."):
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]
    return value


def _as_str_list(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [v for v in value if isinstance(v, str)]
    return []


def user_from_claims(claims: dict[str, Any], settings: Settings) -> CurrentUser:
    sub = claims.get("sub")
    if not isinstance(sub, str) or not sub:
        raise InvalidToken("missing sub")
    name = claims.get("name") or claims.get("preferred_username") or sub
    groups = normalize_groups(_as_str_list(get_claim(claims, settings.oidc_groups_claim)))
    roles = _as_str_list(get_claim(claims, settings.oidc_roles_claim))
    return CurrentUser(
        sub=sub,
        name=str(name),
        groups=groups,
        is_platform_admin=settings.platform_admin_role in roles,
    )


async def validate_token(token: str, settings: Settings, jwks: JwksCache) -> CurrentUser:
    if not settings.oidc_issuer or not settings.oidc_audience:
        raise InvalidToken("OIDC is not configured")
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise InvalidToken("malformed token") from exc
    alg = header.get("alg")
    if alg not in ALLOWED_ALGORITHMS:
        raise InvalidToken("unsupported algorithm")
    try:
        key = await jwks.get_key(header.get("kid"))
    except JwksError as exc:
        raise InvalidToken(str(exc)) from exc
    try:
        claims = jwt.decode(
            token,
            key=key,
            algorithms=[alg],
            audience=settings.oidc_audience,
            issuer=settings.oidc_issuer,
            leeway=LEEWAY_SECONDS,
            options={"require": ["exp", "iss", "aud", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise InvalidToken(exc.__class__.__name__) from exc
    return user_from_claims(claims, settings)
