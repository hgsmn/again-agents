"""FastAPI dependency `current_user`."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status

from app.auth.jwks import JwksCache
from app.auth.models import CurrentUser, normalize_groups
from app.auth.tokens import InvalidToken, validate_token
from app.config import Settings

logger = logging.getLogger(__name__)

UNAUTHORIZED_HEADERS = {"WWW-Authenticate": "Bearer"}


def unauthorized(detail: str = "not authenticated") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail=detail, headers=UNAUTHORIZED_HEADERS
    )


def _bearer_token(request: Request) -> str:
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise unauthorized()
    return token.strip()


DEV_DEFAULT_USER = "dev-user"
DEV_DEFAULT_GROUPS = "equipe-demo"


def dev_user(request: Request) -> CurrentUser:
    """AUTH_MODE=dev (SPEC §3.2): identity from X-Dev-User / X-Dev-Groups / X-Dev-Admin headers."""
    sub = request.headers.get("X-Dev-User", "").strip() or DEV_DEFAULT_USER
    raw_groups = request.headers.get("X-Dev-Groups")
    if raw_groups is None:
        raw_groups = DEV_DEFAULT_GROUPS
    admin = request.headers.get("X-Dev-Admin", "").strip().lower() in {"1", "true", "yes"}
    return CurrentUser(
        sub=sub,
        name=sub,
        groups=normalize_groups(raw_groups.split(",")),
        is_platform_admin=admin,
    )


async def current_user(request: Request) -> CurrentUser:
    settings: Settings = request.app.state.settings
    if settings.auth_mode == "dev":
        if settings.env == "prod":  # defence in depth: Settings already refuses this
            raise unauthorized()
        return dev_user(request)
    jwks: JwksCache | None = getattr(request.app.state, "jwks", None)
    token = _bearer_token(request)
    if jwks is None:
        raise unauthorized()
    try:
        return await validate_token(token, settings, jwks)
    except InvalidToken as exc:
        logger.info("rejected bearer token", extra={"reason": str(exc)})
        raise unauthorized("invalid token") from exc


CurrentUserDep = Annotated[CurrentUser, Depends(current_user)]
