"""
Webhooks router — events Clerk sends. Outside /api/v1 and without a session token: the Svix signature is checked
instead (app/clerk_webhook.py), on the raw body, before anything is parsed or changed.
"""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from starlette.responses import Response

from app.clerk_webhook import WebhookSignatureError, verify
from app.config import settings
from app.generated.models import ClerkWebhookEvent
from app.services.clerk_webhooks import ClerkWebhookService, InvalidClerkEventError
from app.services.deps import get_clerk_webhook_service

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Webhooks"])


@router.post("/webhooks/clerk", operation_id="receiveClerkWebhook", status_code=204, response_class=Response)
async def receive_clerk_webhook(
    request: Request,
    service: Annotated[ClerkWebhookService, Depends(get_clerk_webhook_service)],
) -> Response:
    body = await request.body()
    try:
        verify(settings.clerk_webhook_signing_key, request.headers, body)
    except WebhookSignatureError as exc:
        logger.warning("Refused a Clerk webhook: %s", exc)
        raise HTTPException(status_code=400, detail=str(exc)) from None

    try:
        event = ClerkWebhookEvent.model_validate_json(body)
        await service.handle(event)
    except (ValidationError, InvalidClerkEventError):
        logger.warning("Refused a signed Clerk webhook whose body isn't a Clerk event")
        raise HTTPException(status_code=400, detail="The webhook body isn't a Clerk event.") from None
    return Response(status_code=204)
