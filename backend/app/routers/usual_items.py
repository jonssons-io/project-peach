"""Usual items router — thin HTTP layer. The operations are stubs until the implementation PR (#242)."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Path, Response, status

from app.generated.models import UsualItem, UsualItemCreateInput, UsualItemInput
from app.household import CurrentHousehold
from app.services.errors import not_implemented

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/usual-items", tags=["UsualItems"])

UsualItemId = Annotated[UUID, Path(alias="usualItemId")]


# TODO(#242): the stubs below answer 501 until the implementation PR replaces them with UsualItemService.
@router.get("", operation_id="listUsualItems", response_model=list[UsualItem])
async def list_usual_items(household: CurrentHousehold) -> list[UsualItem]:
    raise not_implemented()


@router.post("", operation_id="createUsualItem", response_model=UsualItem, status_code=status.HTTP_201_CREATED)
async def create_usual_item(body: UsualItemCreateInput, household: CurrentHousehold) -> UsualItem:
    raise not_implemented()


@router.put("/{usualItemId}", operation_id="updateUsualItem", response_model=UsualItem)
async def update_usual_item(usual_item_id: UsualItemId, body: UsualItemInput, household: CurrentHousehold) -> UsualItem:
    raise not_implemented()


@router.delete(
    "/{usualItemId}",
    operation_id="deleteUsualItem",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def delete_usual_item(usual_item_id: UsualItemId, household: CurrentHousehold) -> Response:
    raise not_implemented()
