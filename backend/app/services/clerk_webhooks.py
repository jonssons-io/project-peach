"""Clerk webhook events (POST /webhooks/clerk), after their Svix signature has been checked (app/clerk_webhook.py)."""

from __future__ import annotations

import logging

from app.generated.models import ClerkWebhookEvent
from app.services.household import HouseholdService

logger = logging.getLogger(__name__)

ORGANIZATION_DELETED = "organization.deleted"


class InvalidClerkEventError(Exception):
    """A signed event the backend acts on, but without the fields it needs. The webhook answers 400."""


class ClerkWebhookService:
    def __init__(self, household_service: HouseholdService) -> None:
        self._household_service = household_service

    async def handle(self, event: ClerkWebhookEvent) -> None:
        """
        Act on one event. `organization.deleted` deletes that household and everything it owns; an unknown or
        already deleted household changes nothing, so a repeated delivery is harmless. Other events are ignored.
        """
        if event.type != ORGANIZATION_DELETED:
            logger.info("Ignored Clerk webhook event %s", event.type)
            return
        if not event.data.id:
            raise InvalidClerkEventError("organization.deleted without data.id.")
        deleted = await self._household_service.delete(event.data.id)
        if deleted:
            logger.info("Deleted household %s and its data: its Clerk organization was deleted", event.data.id)
        else:
            logger.info("Clerk deleted organization %s, which has no household here; nothing to delete", event.data.id)
