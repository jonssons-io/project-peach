"""
Shopping lists router: stubs until #76's implementation.

TODO(#76): every operation answers 501 until the implementation replaces this file. The routes exist now so the
contract's operations answer 401 without a token (scripts/check_release.sh).
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Path

from app.generated.models import (
    ShoppingItem,
    ShoppingItemAtHomeInput,
    ShoppingItemMoveInput,
    ShoppingItemStatusInput,
    ShoppingList,
)
from app.services.errors import not_implemented

router = APIRouter(prefix="/shopping-lists", tags=["ShoppingLists"])

ListId = Annotated[UUID, Path(alias="listId")]
ItemId = Annotated[UUID, Path(alias="itemId")]


@router.get("", operation_id="listShoppingLists", response_model=list[ShoppingList])
async def list_shopping_lists() -> list[ShoppingList]:
    raise not_implemented()


@router.post("/confirm-inventory", operation_id="confirmShoppingInventory", response_model=list[ShoppingList])
async def confirm_shopping_inventory() -> list[ShoppingList]:
    raise not_implemented()


@router.post("/{listId}/finish", operation_id="finishShoppingList", response_model=ShoppingList)
async def finish_shopping_list(list_id: ListId) -> ShoppingList:
    raise not_implemented()


@router.put("/{listId}/items/{itemId}/status", operation_id="setShoppingItemStatus", response_model=ShoppingItem)
async def set_shopping_item_status(list_id: ListId, item_id: ItemId, body: ShoppingItemStatusInput) -> ShoppingItem:
    raise not_implemented()


@router.put("/{listId}/items/{itemId}/at-home", operation_id="setShoppingItemAtHome", response_model=ShoppingItem)
async def set_shopping_item_at_home(list_id: ListId, item_id: ItemId, body: ShoppingItemAtHomeInput) -> ShoppingItem:
    raise not_implemented()


@router.post("/{listId}/items/{itemId}/move", operation_id="moveShoppingItem", response_model=ShoppingList)
async def move_shopping_item(list_id: ListId, item_id: ItemId, body: ShoppingItemMoveInput) -> ShoppingList:
    raise not_implemented()
