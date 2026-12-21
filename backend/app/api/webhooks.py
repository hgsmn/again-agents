"""`POST /api/webhooks/github` (SPEC §7.1): authenticated by signature, not by user token."""

from __future__ import annotations

import json
import logging
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app.api.deps import SessionDep
from app.api.errors import ERROR_RESPONSES
from app.config import Settings
from app.github.webhooks import WebhookProcessor, verify_signature

logger = logging.getLogger(__name__)

# GitHub caps its payloads at 25 MB. The body is read before the signature can be checked.
MAX_BODY_BYTES = 25 * 1024 * 1024

router = APIRouter(tags=["webhooks"], responses=ERROR_RESPONSES)


async def _read_body(request: Request) -> bytes:
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "payload too large")
    return bytes(body)


@router.post("/webhooks/github", operation_id="githubWebhook", include_in_schema=False)
async def github_webhook(
    request: Request,
    session: SessionDep,
    x_github_event: Annotated[str | None, Header()] = None,
    x_github_delivery: Annotated[str | None, Header()] = None,
    x_hub_signature_256: Annotated[str | None, Header()] = None,
) -> JSONResponse:
    settings: Settings = request.app.state.settings
    body = await _read_body(request)
    secret = settings.github_webhook_secret
    if not verify_signature(
        secret.get_secret_value() if secret else None, body, x_hub_signature_256
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid webhook signature")
    if not x_github_event or not x_github_delivery or len(x_github_delivery) > 64:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "missing GitHub delivery headers")
    try:
        payload = json.loads(body)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "body is not JSON") from None
    if not isinstance(payload, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "body is not a JSON object")

    github = request.app.state.github
    if github is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "GitHub client not ready")
    processor = WebhookProcessor(github, settings.github_trigger_label)
    try:
        result = await processor.process(
            session, delivery_id=x_github_delivery, event=x_github_event, payload=payload
        )
        await session.commit()
    except IntegrityError:
        # Concurrent duplicate delivery (or issue already linked by a parallel delivery).
        await session.rollback()
        return JSONResponse({"status": "duplicate"}, status_code=status.HTTP_200_OK)
    logger.info(
        "github webhook",
        extra={
            "event": x_github_event,
            "delivery": x_github_delivery,
            "outcome": result.outcome,
            "detail": result.detail,
        },
    )
    code = status.HTTP_202_ACCEPTED if result.outcome == "ignored" else status.HTTP_200_OK
    return JSONResponse({"status": result.outcome, "detail": result.detail}, status_code=code)
