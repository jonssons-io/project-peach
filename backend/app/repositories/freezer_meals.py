"""Ready-made meal repository — concrete implementation (010-freezer-meals)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict
from uuid import UUID

from sqlalchemy import and_, delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import FreezerMeal, Recipe
from app.repositories.names import SORT_COLLATION
from app.repositories.protocols import FreezerMealFields, StoredFreezerMeal

_COLUMNS = (FreezerMeal.id, FreezerMeal.recipe_id, FreezerMeal.servings, FreezerMeal.added_on)


def _stored(row) -> StoredFreezerMeal:
    return StoredFreezerMeal(id=row.id, recipe_id=row.recipe_id, servings=row.servings, added_on=row.added_on)


class FreezerMealRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_for_household(self, household_id: str) -> list[StoredFreezerMeal]:
        result = await self._session.execute(
            select(*_COLUMNS)
            .join(Recipe, and_(Recipe.id == FreezerMeal.recipe_id, Recipe.household_id == FreezerMeal.household_id))
            .where(FreezerMeal.household_id == household_id)
            .order_by(
                Recipe.name.collate(SORT_COLLATION),
                Recipe.id,
                FreezerMeal.added_on,
                FreezerMeal.created_at,
                FreezerMeal.id,
            )
        )
        return [_stored(row) for row in result]

    async def get_locked(self, household_id: str, meal_id: UUID) -> StoredFreezerMeal | None:
        result = await self._session.execute(
            select(*_COLUMNS)
            .where(FreezerMeal.id == meal_id, FreezerMeal.household_id == household_id)
            .with_for_update()
        )
        row = result.one_or_none()
        return None if row is None else _stored(row)

    async def lock_for_reserving(self, household_id: str, meal_ids: Sequence[UUID]) -> set[UUID]:
        result = await self._session.execute(
            select(FreezerMeal.id)
            .where(FreezerMeal.household_id == household_id, FreezerMeal.id.in_(list(meal_ids)))
            .order_by(FreezerMeal.id)
            .with_for_update(read=True)
        )
        return set(result.scalars())

    async def count_for_recipe(self, household_id: str, recipe_id: UUID) -> int:
        return await self._session.scalar(
            select(func.count())
            .select_from(FreezerMeal)
            .where(FreezerMeal.household_id == household_id, FreezerMeal.recipe_id == recipe_id)
        )

    async def create(self, household_id: str, fields: FreezerMealFields) -> StoredFreezerMeal:
        stmt = insert(FreezerMeal).values(household_id=household_id, **asdict(fields)).returning(*_COLUMNS)
        return _stored((await self._session.execute(stmt)).one())

    async def update(self, household_id: str, meal_id: UUID, fields: FreezerMealFields) -> StoredFreezerMeal | None:
        stmt = (
            update(FreezerMeal)
            .where(FreezerMeal.id == meal_id, FreezerMeal.household_id == household_id)
            .values(**asdict(fields), updated_at=func.now())
            .returning(*_COLUMNS)
        )
        row = (await self._session.execute(stmt)).one_or_none()
        return None if row is None else _stored(row)

    async def delete(self, household_id: str, meal_id: UUID) -> bool:
        result = await self._session.execute(
            delete(FreezerMeal)
            .where(FreezerMeal.id == meal_id, FreezerMeal.household_id == household_id)
            .returning(FreezerMeal.id)
        )
        return result.one_or_none() is not None
