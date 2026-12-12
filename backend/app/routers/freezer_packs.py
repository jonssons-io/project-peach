"""Freezer packs router — thin HTTP layer delegating to FreezerPackService."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Response, status

from app.generated.models import FreezerPack, FreezerPackGroup, FreezerPackInput
from app.household import CurrentHousehold
from app.services.deps import get_freezer_pack_service
from app.services.freezer_packs import FreezerPackService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/freezer-packs", tags=["FreezerPacks"])

Service = Annotated[FreezerPackService, Depends(get_freezer_pack_service)]
FreezerPackId = Annotated[UUID, Path(alias="freezerPackId")]

# The body has no names to trim, so the generated FreezerPackInput is taken as it is (see app/request_bodies.py).


@router.get("", operation_id="listFreezerPacks", response_model=list[FreezerPackGroup])
async def list_freezer_packs(household: CurrentHousehold, service: Service) -> list[FreezerPackGroup]:
    return await service.list(household)


@router.post("", operation_id="createFreezerPack", response_model=FreezerPack, status_code=status.HTTP_201_CREATED)
async def create_freezer_pack(body: FreezerPackInput, household: CurrentHousehold, service: Service) -> FreezerPack:
    pack = await service.create(household, body)
    logger.info("createFreezerPack | household=%s id=%s", household.id, pack.id)
    return pack


@router.put("/{freezerPackId}", operation_id="updateFreezerPack", response_model=FreezerPack)
async def update_freezer_pack(
    pack_id: FreezerPackId, body: FreezerPackInput, household: CurrentHousehold, service: Service
) -> FreezerPack:
    pack = await service.update(household, pack_id, body)
    logger.info("updateFreezerPack | household=%s id=%s", household.id, pack_id)
    return pack


@router.delete(
    "/{freezerPackId}",
    operation_id="deleteFreezerPack",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def delete_freezer_pack(pack_id: FreezerPackId, household: CurrentHousehold, service: Service) -> Response:
    await service.delete(household, pack_id)
    logger.info("deleteFreezerPack | household=%s id=%s", household.id, pack_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
