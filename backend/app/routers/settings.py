"""Settings router — thin HTTP layer delegating to SettingsService."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends

from app.generated.models import HouseholdSettings, HouseholdSettingsUpdate
from app.household import CurrentHousehold
from app.services.deps import get_settings_service
from app.services.settings import SettingsService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/settings", tags=["Settings"])


@router.get("", operation_id="getSettings", response_model=HouseholdSettings)
async def get_settings(
    household: CurrentHousehold,
    service: Annotated[SettingsService, Depends(get_settings_service)],
) -> HouseholdSettings:
    logger.info("getSettings | household=%s user=%s", household.id, household.user_id)
    return await service.get(household)


@router.put("", operation_id="updateSettings", response_model=HouseholdSettings)
async def update_settings(
    update: HouseholdSettingsUpdate,
    household: CurrentHousehold,
    service: Annotated[SettingsService, Depends(get_settings_service)],
) -> HouseholdSettings:
    logger.info("updateSettings | household=%s user=%s", household.id, household.user_id)
    return await service.update(household, update)
