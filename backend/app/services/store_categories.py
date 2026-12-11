"""Store category service — the household's own store categories (aisles)."""

from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status

from app.generated.models import StoreCategory, StoreCategoryInput
from app.repositories.protocols import DuplicateNameError, StoreCategoryRepositoryProtocol, StoredStoreCategory
from app.services.household import Household
from app.services.names import clean_name


def _model(stored: StoredStoreCategory) -> StoreCategory:
    return StoreCategory(id=stored.id, name=stored.name)


def _duplicate(name: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"A store category named {name} already exists.")


class StoreCategoryService:
    def __init__(self, repo: StoreCategoryRepositoryProtocol) -> None:
        self._repo = repo

    async def list(self, household: Household) -> list[StoreCategory]:
        return [_model(stored) for stored in await self._repo.list_for_household(household.id)]

    async def create(self, household: Household, body: StoreCategoryInput) -> StoreCategory:
        name = clean_name(body.name)
        try:
            return _model(await self._repo.create(household.id, name))
        except DuplicateNameError:
            raise _duplicate(name) from None

    async def rename(self, household: Household, store_category_id: UUID, body: StoreCategoryInput) -> StoreCategory:
        name = clean_name(body.name)
        try:
            stored = await self._repo.rename(household.id, store_category_id, name)
        except DuplicateNameError:
            raise _duplicate(name) from None
        if stored is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Store category not found.")
        return _model(stored)
