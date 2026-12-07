"""Status router — thin HTTP layer delegating to StatusService."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.generated.models import Status
from app.services.deps import get_status_service
from app.services.status import StatusService

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Status"])


@router.get("/status", operation_id="getStatus", response_model=Status)
async def get_status(
    user_id: Annotated[str, Depends(get_current_user)],
    service: Annotated[StatusService, Depends(get_status_service)],
) -> Status:
    logger.info("getStatus | user=%s", user_id)
    return await service.get_status()
