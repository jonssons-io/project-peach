"""Usual items router — thin HTTP layer delegating to UsualItemService."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Response, status

from app.generated.models import UsualItem
from app.household import CurrentHousehold
from app.request_bodies import UsualItemBody, UsualItemCreateBody
from app.services.deps import get_usual_item_service
from app.services.usual_items import UsualItemService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/usual-items", tags=["UsualItems"])

Service = Annotated[UsualItemService, Depends(get_usual_item_service)]
UsualItemId = Annotated[UUID, Path(alias="usualItemId")]


@router.get("", operation_id="listUsualItems", response_model=list[UsualItem])
async def list_usual_items(household: CurrentHousehold, service: Service) -> list[UsualItem]:
    return await service.list(household)


@router.post("", operation_id="createUsualItem", response_model=UsualItem, status_code=status.HTTP_201_CREATED)
async def create_usual_item(
    body: UsualItemCreateBody, household: CurrentHousehold, service: Service, response: Response
) -> UsualItem:
    item, added = await service.create(household, body)
    if not added:
        # The household already had this id: a replay, answered with the item as it is.
        response.status_code = status.HTTP_200_OK
    logger.info("createUsualItem | household=%s id=%s added=%s", household.id, item.id, added)
    return item


@router.put("/{usualItemId}", operation_id="updateUsualItem", response_model=UsualItem)
async def update_usual_item(
    usual_item_id: UsualItemId, body: UsualItemBody, household: CurrentHousehold, service: Service
) -> UsualItem:
    item = await service.update(household, usual_item_id, body)
    logger.info("updateUsualItem | household=%s id=%s", household.id, usual_item_id)
    return item


@router.delete(
    "/{usualItemId}",
    operation_id="deleteUsualItem",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def delete_usual_item(usual_item_id: UsualItemId, household: CurrentHousehold, service: Service) -> Response:
    await service.delete(household, usual_item_id)
    logger.info("deleteUsualItem | household=%s id=%s", household.id, usual_item_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
