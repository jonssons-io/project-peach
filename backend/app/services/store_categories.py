"""Store category service — the household's own store categories (aisles)."""

from __future__ import annotations

from uuid import UUID

from app.generated.models import StoreCategory, StoreCategoryInput
from app.repositories.protocols import StoreCategoryRepositoryProtocol, StoredStoreCategory
from app.services.errors import save_named
from app.services.household import Household

NOT_FOUND = "Store category not found."


def _model(stored: StoredStoreCategory) -> StoreCategory:
    return StoreCategory(id=stored.id, name=stored.name)


def _duplicate(name: str) -> str:
    return f"A store category named {name} already exists."


class StoreCategoryService:
    def __init__(self, repo: StoreCategoryRepositoryProtocol) -> None:
        self._repo = repo

    async def list(self, household: Household) -> list[StoreCategory]:
        return [_model(stored) for stored in await self._repo.list_for_household(household.id)]

    async def create(self, household: Household, body: StoreCategoryInput) -> StoreCategory:
        stored = await save_named(self._repo.create(household.id, body.name), duplicate=_duplicate(body.name))
        return _model(stored)

    async def rename(self, household: Household, store_category_id: UUID, body: StoreCategoryInput) -> StoreCategory:
        stored = await save_named(
            self._repo.rename(household.id, store_category_id, body.name),
            duplicate=_duplicate(body.name),
            missing=NOT_FOUND,
        )
        return _model(stored)
