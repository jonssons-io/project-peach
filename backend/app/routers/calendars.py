"""Calendars router — the signed-in member's Google calendars, for picking the dinner calendar."""

import logging

from fastapi import APIRouter

from app.generated.models import GoogleCalendar
from app.household import CurrentHousehold
from app.services.errors import not_implemented

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/calendars", tags=["Calendars"])


@router.get("", operation_id="listCalendars", response_model=list[GoogleCalendar])
async def list_calendars(household: CurrentHousehold) -> list[GoogleCalendar]:
    logger.info("listCalendars | household=%s user=%s", household.id, household.user_id)
    # TODO(#82): read the caller's calendar list from Google with their token from Clerk.
    raise not_implemented()
