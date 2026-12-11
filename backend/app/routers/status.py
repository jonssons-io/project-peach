"""Status router — thin HTTP layer delegating to StatusService."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends

from app.generated.models import Status
from app.household import CurrentHousehold
from app.services.deps import get_status_service
from app.services.status import StatusService

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Status"])


@router.get("/status", operation_id="getStatus", response_model=Status)
async def get_status(
    household: CurrentHousehold,
    service: Annotated[StatusService, Depends(get_status_service)],
) -> Status:
    logger.info("getStatus | household=%s user=%s", household.id, household.user_id)
    return await service.get_status()
