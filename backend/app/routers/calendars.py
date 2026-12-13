"""Calendars router — the signed-in member's Google calendars, for picking the dinner calendar."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends

from app.generated.models import GoogleCalendar
from app.household import CurrentHousehold
from app.services.calendar import CalendarService
from app.services.deps import get_calendar_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/calendars", tags=["Calendars"])


@router.get("", operation_id="listCalendars", response_model=list[GoogleCalendar])
async def list_calendars(
    household: CurrentHousehold,
    service: Annotated[CalendarService, Depends(get_calendar_service)],
) -> list[GoogleCalendar]:
    logger.info("listCalendars | household=%s user=%s", household.id, household.user_id)
    return await service.list(household)
