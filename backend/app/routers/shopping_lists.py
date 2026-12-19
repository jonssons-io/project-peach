"""Shopping lists router — thin HTTP layer delegating to ShoppingService."""

import hashlib
import json
import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Response

from app.generated.models import (
    ShoppingFinishInput,
    ShoppingItem,
    ShoppingItemAtHomeInput,
    ShoppingItemMoveInput,
    ShoppingItemStatusInput,
    ShoppingList,
)
from app.household import CurrentHousehold
from app.request_bodies import ExtraItemBody
from app.services.deps import get_shopping_service
from app.services.shopping import ShoppingService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/shopping-lists", tags=["ShoppingLists"])

Service = Annotated[ShoppingService, Depends(get_shopping_service)]
ListId = Annotated[UUID, Path(alias="listId")]
ItemId = Annotated[UUID, Path(alias="itemId")]


def _matches(header: str | None, etag: str) -> bool:
    """Whether an If-None-Match header names `etag` (weak or strong), or is `*`."""
    if header is None:
        return False
    tags = [tag.strip().removeprefix("W/") for tag in header.split(",")]
    return "*" in tags or etag in tags


@router.get("", operation_id="listShoppingLists", response_model=list[ShoppingList])
async def list_shopping_lists(
    household: CurrentHousehold,
    service: Service,
    if_none_match: Annotated[str | None, Header(alias="If-None-Match")] = None,
) -> Response:
    """The lists with an ETag of their content, so a client that polls gets 304 while nothing changed."""
    lists = await service.list(household)
    body = json.dumps(
        [item.model_dump(mode="json", by_alias=True) for item in lists], separators=(",", ":"), ensure_ascii=False
    )
    etag = f'"{hashlib.sha256(body.encode()).hexdigest()[:32]}"'
    if _matches(if_none_match, etag):
        return Response(status_code=304, headers={"ETag": etag})
    return Response(body, media_type="application/json", headers={"ETag": etag, "Cache-Control": "no-cache"})


@router.get("/live", operation_id="openLiveShopping")
async def open_live_shopping(household: CurrentHousehold) -> None:
    """The plain-HTTP side of the live WebSocket (shopping_live.py): 426 for a request without an upgrade."""
    raise HTTPException(status_code=426, detail="Use a WebSocket.", headers={"Upgrade": "websocket"})


@router.post("/confirm-inventory", operation_id="confirmShoppingInventory", response_model=list[ShoppingList])
async def confirm_shopping_inventory(household: CurrentHousehold, service: Service) -> list[ShoppingList]:
    lists = await service.confirm_inventory(household)
    logger.info("confirmShoppingInventory | household=%s lists=%d", household.id, len(lists))
    return lists


@router.post("/{listId}/finish", operation_id="finishShoppingList", response_model=ShoppingList)
async def finish_shopping_list(
    list_id: ListId, household: CurrentHousehold, service: Service, body: ShoppingFinishInput | None = None
) -> ShoppingList:
    # TODO(#167): the body (`inBasket`, `forEveryone`) is accepted and ignored until the shared basket is built;
    # finishing still settles the basket as it is. No release before it is built.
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


@router.post("/{listId}/items", operation_id="addShoppingItem", response_model=ShoppingItem, status_code=201)
async def add_shopping_item(
    list_id: ListId, body: ExtraItemBody, household: CurrentHousehold, service: Service, response: Response
) -> ShoppingItem:
    item, added = await service.add(household, list_id, body)
    if not added:
        response.status_code = 200
    logger.info("addShoppingItem | household=%s list=%s item=%s added=%s", household.id, list_id, item.id, added)
    return item


@router.delete("/{listId}/items/{itemId}", operation_id="removeShoppingItem", status_code=204)
async def remove_shopping_item(list_id: ListId, item_id: ItemId, household: CurrentHousehold, service: Service) -> None:
    await service.remove(household, list_id, item_id)
    logger.info("removeShoppingItem | household=%s list=%s item=%s", household.id, list_id, item_id)
