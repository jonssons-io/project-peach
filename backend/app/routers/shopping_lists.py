"""Shopping lists router — thin HTTP layer delegating to ShoppingService."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path

from app.generated.models import (
    ShoppingItem,
    ShoppingItemAtHomeInput,
    ShoppingItemMoveInput,
    ShoppingItemStatusInput,
    ShoppingList,
)
from app.household import CurrentHousehold
from app.services.deps import get_shopping_service
from app.services.shopping import ShoppingService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/shopping-lists", tags=["ShoppingLists"])

Service = Annotated[ShoppingService, Depends(get_shopping_service)]
ListId = Annotated[UUID, Path(alias="listId")]
ItemId = Annotated[UUID, Path(alias="itemId")]


@router.get("", operation_id="listShoppingLists", response_model=list[ShoppingList])
async def list_shopping_lists(household: CurrentHousehold, service: Service) -> list[ShoppingList]:
    return await service.list(household)


@router.post("/confirm-inventory", operation_id="confirmShoppingInventory", response_model=list[ShoppingList])
async def confirm_shopping_inventory(household: CurrentHousehold, service: Service) -> list[ShoppingList]:
    lists = await service.confirm_inventory(household)
    logger.info("confirmShoppingInventory | household=%s lists=%d", household.id, len(lists))
    return lists


@router.post("/{listId}/finish", operation_id="finishShoppingList", response_model=ShoppingList)
async def finish_shopping_list(list_id: ListId, household: CurrentHousehold, service: Service) -> ShoppingList:
    shopping_list = await service.finish(household, list_id)
    logger.info("finishShoppingList | household=%s list=%s", household.id, list_id)
    return shopping_list


@router.put("/{listId}/items/{itemId}/status", operation_id="setShoppingItemStatus", response_model=ShoppingItem)
async def set_shopping_item_status(
    list_id: ListId, item_id: ItemId, body: ShoppingItemStatusInput, household: CurrentHousehold, service: Service
) -> ShoppingItem:
    item = await service.set_status(household, list_id, item_id, body.status)
    logger.info(
        "setShoppingItemStatus | household=%s list=%s item=%s status=%s", household.id, list_id, item_id, body.status
    )
    return item


@router.put("/{listId}/items/{itemId}/at-home", operation_id="setShoppingItemAtHome", response_model=ShoppingItem)
async def set_shopping_item_at_home(
    list_id: ListId, item_id: ItemId, body: ShoppingItemAtHomeInput, household: CurrentHousehold, service: Service
) -> ShoppingItem:
    item = await service.set_at_home(household, list_id, item_id, body.amount)
    logger.info("setShoppingItemAtHome | household=%s list=%s item=%s", household.id, list_id, item_id)
    return item


@router.post("/{listId}/items/{itemId}/move", operation_id="moveShoppingItem", response_model=ShoppingList)
async def move_shopping_item(
    list_id: ListId, item_id: ItemId, body: ShoppingItemMoveInput, household: CurrentHousehold, service: Service
) -> ShoppingList:
    shopping_list = await service.move(household, list_id, item_id, body.to_list_id)
    logger.info(
        "moveShoppingItem | household=%s list=%s item=%s to=%s", household.id, list_id, item_id, body.to_list_id
    )
    return shopping_list
