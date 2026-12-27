"""Push router — thin HTTP layer delegating to PushService."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.generated.models import (
    FreezerReminders,
    FreezerRemindersInput,
    PushSubscription,
    TestPushResult,
    ThawReminders,
    ThawRemindersInput,
)
from app.household import CurrentHousehold
from app.services.deps import get_freezer_preference_service, get_push_service, get_thaw_preference_service
from app.services.freezer_reminders import FreezerPreferenceService
from app.services.push import PushService
from app.services.thaw_reminders import ThawPreferenceService
from app.services.web_push import endpoint_origin

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/push", tags=["Push"])


@router.post(
    "/subscriptions",
    operation_id="createPushSubscription",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def create_push_subscription(
    subscription: PushSubscription,
    household: CurrentHousehold,
    service: Annotated[PushService, Depends(get_push_service)],
) -> Response:
    # Only the push service's origin is logged: the full endpoint identifies the device.
    logger.info(
        "createPushSubscription | household=%s user=%s service=%s",
        household.id,
        household.user_id,
        endpoint_origin(subscription.endpoint),
    )
    await service.subscribe(household, subscription)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/test", operation_id="sendTestPush", response_model=TestPushResult)
async def send_test_push(
    household: CurrentHousehold,
    service: Annotated[PushService, Depends(get_push_service)],
) -> TestPushResult:
    logger.info("sendTestPush | household=%s user=%s", household.id, household.user_id)
    return await service.send_test(household)


@router.get("/thaw-reminders", operation_id="getThawReminders", response_model=ThawReminders)
async def get_thaw_reminders(
    household: CurrentHousehold,
    service: Annotated[ThawPreferenceService, Depends(get_thaw_preference_service)],
) -> ThawReminders:
    return await service.get(household)


@router.put("/thaw-reminders", operation_id="updateThawReminders", response_model=ThawReminders)
async def update_thaw_reminders(
    body: ThawRemindersInput,
    household: CurrentHousehold,
    service: Annotated[ThawPreferenceService, Depends(get_thaw_preference_service)],
) -> ThawReminders:
    logger.info("updateThawReminders | household=%s user=%s enabled=%s", household.id, household.user_id, body.enabled)
    return await service.save(household, body)


@router.get("/freezer-reminders", operation_id="getFreezerReminders", response_model=FreezerReminders)
async def get_freezer_reminders(
    household: CurrentHousehold,
    service: Annotated[FreezerPreferenceService, Depends(get_freezer_preference_service)],
) -> FreezerReminders:
    return await service.get(household)


@router.put("/freezer-reminders", operation_id="updateFreezerReminders", response_model=FreezerReminders)
async def update_freezer_reminders(
    body: FreezerRemindersInput,
    household: CurrentHousehold,
    service: Annotated[FreezerPreferenceService, Depends(get_freezer_preference_service)],
) -> FreezerReminders:
    logger.info(
        "updateFreezerReminders | household=%s user=%s enabled=%s", household.id, household.user_id, body.enabled
    )
    return await service.save(household, body)
