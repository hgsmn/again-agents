"""Error format of the API (SPEC §5): `{"error": {"code": "...", "message": "..."}}`."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import DBAPIError, IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.domain.tasks import FeedbackRequired, InvalidTransition
from app.domain.visibility import NotFound


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody


def forbidden(message: str = "forbidden") -> ApiError:
    return ApiError(status.HTTP_403_FORBIDDEN, "forbidden", message)


def conflict(message: str, code: str = "conflict") -> ApiError:
    return ApiError(status.HTTP_409_CONFLICT, code, message)


def unprocessable(message: str, code: str = "validation_error") -> ApiError:
    return ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, code, message)


def error_response(
    status_code: int, code: str, message: str, headers: Mapping[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(
        {"error": {"code": code, "message": message}}, status_code=status_code, headers=headers
    )


_HTTP_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    422: "validation_error",
    503: "unavailable",
}


async def _api_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ApiError)
    return error_response(exc.status_code, exc.code, exc.message)


async def _not_found(request: Request, exc: Exception) -> JSONResponse:
    return error_response(status.HTTP_404_NOT_FOUND, "not_found", "resource not found")


async def _invalid_transition(request: Request, exc: Exception) -> JSONResponse:
    return error_response(status.HTTP_409_CONFLICT, InvalidTransition.code, str(exc))


async def _feedback_required(request: Request, exc: Exception) -> JSONResponse:
    return error_response(status.HTTP_422_UNPROCESSABLE_CONTENT, "feedback_required", str(exc))


async def _integrity_error(request: Request, exc: Exception) -> JSONResponse:
    # Uniqueness races (check-then-insert) end up here: report a conflict, never a 500.
    return error_response(status.HTTP_409_CONFLICT, "conflict", "resource already exists")


async def _database_error(request: Request, exc: Exception) -> JSONResponse:
    """SQLSTATE class 22 (data exception): the client sent a value PostgreSQL cannot store, such as
    a NUL character. Anything else is a server error."""
    assert isinstance(exc, DBAPIError)
    if not str(getattr(exc.orig, "sqlstate", None) or "").startswith("22"):
        raise exc
    return error_response(
        status.HTTP_422_UNPROCESSABLE_CONTENT, "validation_error", "unsupported character or value"
    )


async def _http_exception(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    code = _HTTP_CODES.get(exc.status_code, "error")
    message = exc.detail if isinstance(exc.detail, str) else code
    return error_response(exc.status_code, code, message, headers=exc.headers)


async def _validation(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    parts: list[str] = []
    for err in exc.errors():
        loc = ".".join(str(x) for x in err.get("loc", ()) if x != "body")
        parts.append(f"{loc}: {err.get('msg', 'invalid')}" if loc else str(err.get("msg")))
    return error_response(
        status.HTTP_422_UNPROCESSABLE_CONTENT, "validation_error", "; ".join(parts) or "invalid"
    )


ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Not authenticated"},
    403: {"model": ErrorResponse, "description": "Not allowed (platform admin only)"},
    409: {"model": ErrorResponse, "description": "Conflict"},
    404: {"model": ErrorResponse, "description": "Not found or not visible"},
    422: {"model": ErrorResponse, "description": "Validation error"},
}


def install_error_handlers(app: FastAPI) -> None:
    """Invisible and missing resources are both reported as 404 (never 403)."""
    app.add_exception_handler(ApiError, _api_error)
    app.add_exception_handler(NotFound, _not_found)
    app.add_exception_handler(InvalidTransition, _invalid_transition)
    app.add_exception_handler(FeedbackRequired, _feedback_required)
    app.add_exception_handler(IntegrityError, _integrity_error)
    app.add_exception_handler(DBAPIError, _database_error)
    app.add_exception_handler(StarletteHTTPException, _http_exception)
    app.add_exception_handler(RequestValidationError, _validation)
