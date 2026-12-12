"""Ingredient repository — concrete implementation."""

from __future__ import annotations

from dataclasses import asdict
from uuid import UUID

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Ingredient
from app.generated.models import BaseUnit, FreezerMode
from app.repositories.names import SORT_COLLATION, execute_unique
from app.repositories.protocols import IngredientFields, StoredIngredient

NAME_INDEX = "ingredients_household_name_key"

_COLUMNS = (
    Ingredient.id,
    Ingredient.name,
    Ingredient.store_category_id,
    Ingredient.base_unit,
    Ingredient.fresh,
    Ingredient.can_be_frozen,
    Ingredient.freezer_mode,
    Ingredient.thaw_days_ahead,
)


def _stored(row) -> StoredIngredient:
    return StoredIngredient(
        id=row.id,
        name=row.name,
        store_category_id=row.store_category_id,
        base_unit=BaseUnit(row.base_unit),
        fresh=row.fresh,
        can_be_frozen=row.can_be_frozen,
        freezer_mode=None if row.freezer_mode is None else FreezerMode(row.freezer_mode),
        thaw_days_ahead=row.thaw_days_ahead,
    )


class IngredientRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_for_household(self, household_id: str) -> list[StoredIngredient]:
        result = await self._session.execute(
            select(*_COLUMNS)
            .where(Ingredient.household_id == household_id)
            .order_by(Ingredient.name.collate(SORT_COLLATION), Ingredient.id)
        )
        return [_stored(row) for row in result]

    async def create(self, household_id: str, fields: IngredientFields) -> StoredIngredient:
        stmt = insert(Ingredient).values(household_id=household_id, **asdict(fields)).returning(*_COLUMNS)
        return _stored(await execute_unique(self._session, stmt, NAME_INDEX))

    async def update(self, household_id: str, ingredient_id: UUID, fields: IngredientFields) -> StoredIngredient | None:
        stmt = (
            update(Ingredient)
            .where(Ingredient.id == ingredient_id, Ingredient.household_id == household_id)
            .values(**asdict(fields), updated_at=func.now())
            .returning(*_COLUMNS)
        )
        row = await execute_unique(self._session, stmt, NAME_INDEX)
        return None if row is None else _stored(row)

    async def delete(self, household_id: str, ingredient_id: UUID) -> bool:
        result = await self._session.execute(
            delete(Ingredient)
            .where(Ingredient.id == ingredient_id, Ingredient.household_id == household_id)
            .returning(Ingredient.id)
        )
        return result.one_or_none() is not None
