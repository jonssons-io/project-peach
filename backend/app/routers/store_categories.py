"""Store categories router — thin HTTP layer delegating to StoreCategoryService."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, status

from app.generated.models import StoreCategory
from app.household import CurrentHousehold
from app.request_bodies import StoreCategoryBody
from app.services.deps import get_store_category_service
from app.services.errors import not_implemented
from app.services.store_categories import StoreCategoryService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/store-categories", tags=["StoreCategories"])

Service = Annotated[StoreCategoryService, Depends(get_store_category_service)]
StoreCategoryId = Annotated[UUID, Path(alias="storeCategoryId")]


@router.get("", operation_id="listStoreCategories", response_model=list[StoreCategory])
async def list_store_categories(household: CurrentHousehold, service: Service) -> list[StoreCategory]:
    return await service.list(household)


@router.post(
    "",
    operation_id="createStoreCategory",
    response_model=StoreCategory,
    status_code=status.HTTP_201_CREATED,
)
async def create_store_category(
    body: StoreCategoryBody, household: CurrentHousehold, service: Service
) -> StoreCategory:
    category = await service.create(household, body)
    logger.info("createStoreCategory | household=%s id=%s", household.id, category.id)
    return category


# Registered before /{storeCategoryId}: routes match in order, and the literal path must win over the id.
# TODO(#169): a stub that answers 501 until the implementation replaces it.
@router.put("/order", operation_id="updateStoreCategoryOrder")
async def update_store_category_order() -> None:
    raise not_implemented()


@router.put("/{storeCategoryId}", operation_id="updateStoreCategory", response_model=StoreCategory)
async def update_store_category(
    store_category_id: StoreCategoryId,
    body: StoreCategoryBody,
    household: CurrentHousehold,
    service: Service,
) -> StoreCategory:
    category = await service.rename(household, store_category_id, body)
    logger.info("updateStoreCategory | household=%s id=%s", household.id, store_category_id)
    return category
