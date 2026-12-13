"""Freezer pack repository — concrete implementation."""

from __future__ import annotations

from dataclasses import asdict
from uuid import UUID

from sqlalchemy import and_, delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import FreezerPack, Ingredient
from app.repositories.names import SORT_COLLATION
from app.repositories.protocols import FreezerPackFields, StoredFreezerPack

# The packs' foreign key to their ingredient (008-freezer-packs). Deleting an ingredient that has packs breaks it.
PACK_INGREDIENT_KEY = "freezer_packs_ingredient_fkey"

_COLUMNS = (FreezerPack.id, FreezerPack.ingredient_id, FreezerPack.size, FreezerPack.added_on)


def _stored(row) -> StoredFreezerPack:
    return StoredFreezerPack(id=row.id, ingredient_id=row.ingredient_id, size=row.size, added_on=row.added_on)


class FreezerPackRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_for_household(self, household_id: str) -> list[StoredFreezerPack]:
        result = await self._session.execute(
            select(*_COLUMNS)
            .join(
                Ingredient,
                and_(Ingredient.id == FreezerPack.ingredient_id, Ingredient.household_id == FreezerPack.household_id),
            )
            .where(FreezerPack.household_id == household_id)
            .order_by(
                Ingredient.name.collate(SORT_COLLATION),
                Ingredient.id,
                FreezerPack.added_on,
                FreezerPack.created_at,
                FreezerPack.id,
            )
        )
        return [_stored(row) for row in result]

    async def count_for_ingredient(self, household_id: str, ingredient_id: UUID) -> int:
        return await self._session.scalar(
            select(func.count())
            .select_from(FreezerPack)
            .where(FreezerPack.household_id == household_id, FreezerPack.ingredient_id == ingredient_id)
        )

    async def protein_totals(self, household_id: str) -> dict[UUID, int]:
        result = await self._session.execute(
            select(FreezerPack.ingredient_id, func.sum(FreezerPack.size))
            .join(
                Ingredient,
                and_(Ingredient.id == FreezerPack.ingredient_id, Ingredient.household_id == FreezerPack.household_id),
            )
            .where(FreezerPack.household_id == household_id, Ingredient.is_protein)
            .group_by(FreezerPack.ingredient_id)
        )
        return {ingredient_id: int(total) for ingredient_id, total in result}

    async def create(self, household_id: str, fields: FreezerPackFields) -> StoredFreezerPack:
        stmt = insert(FreezerPack).values(household_id=household_id, **asdict(fields)).returning(*_COLUMNS)
        return _stored((await self._session.execute(stmt)).one())

    async def update(self, household_id: str, pack_id: UUID, fields: FreezerPackFields) -> StoredFreezerPack | None:
        stmt = (
            update(FreezerPack)
            .where(FreezerPack.id == pack_id, FreezerPack.household_id == household_id)
            .values(**asdict(fields), updated_at=func.now())
            .returning(*_COLUMNS)
        )
        row = (await self._session.execute(stmt)).one_or_none()
        return None if row is None else _stored(row)

    async def delete(self, household_id: str, pack_id: UUID) -> bool:
        result = await self._session.execute(
            delete(FreezerPack)
            .where(FreezerPack.id == pack_id, FreezerPack.household_id == household_id)
            .returning(FreezerPack.id)
        )
        return result.one_or_none() is not None
