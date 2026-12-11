"""Store category repository — concrete implementation."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import exists, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import StoreCategory
from app.repositories.names import SORT_COLLATION, execute_unique
from app.repositories.protocols import StoredStoreCategory

NAME_INDEX = "store_categories_household_name_key"


class StoreCategoryRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_for_household(self, household_id: str) -> list[StoredStoreCategory]:
        result = await self._session.execute(
            select(StoreCategory.id, StoreCategory.name)
            .where(StoreCategory.household_id == household_id)
            .order_by(StoreCategory.name.collate(SORT_COLLATION), StoreCategory.id)
        )
        return [StoredStoreCategory(id=r.id, name=r.name) for r in result]

    async def exists(self, household_id: str, store_category_id: UUID) -> bool:
        return bool(
            await self._session.scalar(
                select(
                    exists().where(StoreCategory.id == store_category_id, StoreCategory.household_id == household_id)
                )
            )
        )

    async def create(self, household_id: str, name: str) -> StoredStoreCategory:
        stmt = (
            insert(StoreCategory)
            .values(household_id=household_id, name=name)
            .returning(StoreCategory.id, StoreCategory.name)
        )
        row = await execute_unique(self._session, stmt, NAME_INDEX)
        return StoredStoreCategory(id=row.id, name=row.name)

    async def rename(self, household_id: str, store_category_id: UUID, name: str) -> StoredStoreCategory | None:
        stmt = (
            update(StoreCategory)
            .where(StoreCategory.id == store_category_id, StoreCategory.household_id == household_id)
            .values(name=name, updated_at=func.now())
            .returning(StoreCategory.id, StoreCategory.name)
        )
        row = await execute_unique(self._session, stmt, NAME_INDEX)
        return None if row is None else StoredStoreCategory(id=row.id, name=row.name)
