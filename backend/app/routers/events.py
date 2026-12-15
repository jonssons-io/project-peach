"""Events router — thin HTTP layer delegating to EventService."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, status

from app.api_types import ApiDate
from app.generated.models import PlanEvent, PlanEventWithUnusedBought, UnusedBoughtAnswer
from app.household import CurrentHousehold
from app.request_bodies import PlanEventBody
from app.services.deps import get_event_service
from app.services.events import EventService
from app.unused_bought import attach

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/events", tags=["Events"])

Service = Annotated[EventService, Depends(get_event_service)]
EventId = Annotated[UUID, Path(alias="eventId")]


@router.get("", operation_id="listEvents", response_model=list[PlanEvent])
async def list_events(
    household: CurrentHousehold,
    service: Service,
    first_day: Annotated[ApiDate, Query(alias="from")],
    last_day: Annotated[ApiDate, Query(alias="to")],
) -> list[PlanEvent]:
    return await service.list(household, first_day, last_day)


@router.post(
    "", operation_id="createEvent", response_model=PlanEventWithUnusedBought, status_code=status.HTTP_201_CREATED
)
async def create_event(body: PlanEventBody, household: CurrentHousehold, service: Service) -> PlanEventWithUnusedBought:
    event, unused = await service.watched(household.id, lambda: service.create(household, body))
    logger.info("createEvent | household=%s id=%s kind=%s", household.id, event.root.id, event.root.kind)
    return attach(PlanEventWithUnusedBought, event, unused)


@router.put("/{eventId}", operation_id="updateEvent", response_model=PlanEventWithUnusedBought)
async def update_event(
    event_id: EventId, body: PlanEventBody, household: CurrentHousehold, service: Service
) -> PlanEventWithUnusedBought:
    event, unused = await service.watched(household.id, lambda: service.update(household, event_id, body))
    logger.info("updateEvent | household=%s id=%s kind=%s", household.id, event_id, event.root.kind)
    return attach(PlanEventWithUnusedBought, event, unused)


@router.delete("/{eventId}", operation_id="deleteEvent", response_model=UnusedBoughtAnswer)
async def delete_event(event_id: EventId, household: CurrentHousehold, service: Service) -> UnusedBoughtAnswer:
    _, unused = await service.watched(household.id, lambda: service.delete(household, event_id))
    logger.info("deleteEvent | household=%s id=%s", household.id, event_id)
    return UnusedBoughtAnswer(unusedBought=unused)
