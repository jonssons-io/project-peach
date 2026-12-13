"""Store category repository — concrete implementation."""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import bindparam, exists, func, insert, select, text, update
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.types import Uuid

from app.db.models import Household, StoreCategory
from app.repositories.names import execute_unique
from app.repositories.protocols import StoredStoreCategory

NAME_INDEX = "store_categories_household_name_key"

# One UPDATE sets every position, so the deferrable unique (household_id, position) is checked once, at its end.
_SET_ORDER = text(
    """
    UPDATE store_categories AS s
    SET position = o.position
    FROM unnest(:ids) WITH ORDINALITY AS o (id, position)
    WHERE s.household_id = :household_id AND s.id = o.id
    """
).bindparams(bindparam("ids", type_=ARRAY(Uuid)))


class StoreCategoryRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def lock_order(self, household_id: str) -> None:
        # FOR NO KEY UPDATE, not FOR UPDATE: the FK checks of inserts into every household table take FOR KEY SHARE
        # on this row, and must not wait for a reorder.
        await self._session.execute(
            select(Household.id).where(Household.id == household_id).with_for_update(key_share=True)
        )

    async def list_for_household(self, household_id: str) -> list[StoredStoreCategory]:
        result = await self._session.execute(
            select(StoreCategory.id, StoreCategory.name)
            .where(StoreCategory.household_id == household_id)
            .order_by(StoreCategory.position, StoreCategory.id)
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
        last = (
            select(func.coalesce(func.max(StoreCategory.position), 0) + 1)
            .where(StoreCategory.household_id == household_id)
            .scalar_subquery()
        )
        stmt = (
            insert(StoreCategory)
            .values(household_id=household_id, name=name, position=last)
            .returning(StoreCategory.id, StoreCategory.name)
        )
        row = await execute_unique(self._session, stmt, NAME_INDEX)
        return StoredStoreCategory(id=row.id, name=row.name)

    async def set_order(self, household_id: str, ids: Sequence[UUID]) -> None:
        await self._session.execute(_SET_ORDER, {"ids": list(ids), "household_id": household_id})

    async def rename(self, household_id: str, store_category_id: UUID, name: str) -> StoredStoreCategory | None:
        stmt = (
            update(StoreCategory)
            .where(StoreCategory.id == store_category_id, StoreCategory.household_id == household_id)
            .values(name=name, updated_at=func.now())
            .returning(StoreCategory.id, StoreCategory.name)
        )
        row = await execute_unique(self._session, stmt, NAME_INDEX)
        return None if row is None else StoredStoreCategory(id=row.id, name=row.name)
