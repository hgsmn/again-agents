"""FastAPI dependency `current_user`."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status

from app.auth.jwks import JwksCache
from app.auth.models import CurrentUser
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


async def current_user(request: Request) -> CurrentUser:
    settings: Settings = request.app.state.settings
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
