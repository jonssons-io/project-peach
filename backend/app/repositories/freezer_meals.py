"""Ready-made meal repository — concrete implementation (010-freezer-meals)."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import asdict
from datetime import date
from uuid import UUID

from sqlalchemy import and_, delete, func, insert, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import FreezerMeal, Recipe
from app.repositories.names import SORT_COLLATION
from app.repositories.protocols import FreezerMealFields, PlannedBoxFields, StoredFreezerMeal

_COLUMNS = (
    FreezerMeal.id,
    FreezerMeal.recipe_id,
    FreezerMeal.servings,
    FreezerMeal.added_on,
    FreezerMeal.planned_from,
)


def _stored(row) -> StoredFreezerMeal:
    return StoredFreezerMeal(
        id=row.id,
        recipe_id=row.recipe_id,
        servings=row.servings,
        added_on=row.added_on,
        planned_from=row.planned_from,
    )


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
        # A planned box on a day from today on goes with the recipe: deleting it empties that day (release_recipe).
        today = text("(now() AT TIME ZONE 'Europe/Stockholm')::date")
        return await self._session.scalar(
            select(func.count())
            .select_from(FreezerMeal)
            .where(
                FreezerMeal.household_id == household_id,
                FreezerMeal.recipe_id == recipe_id,
                or_(FreezerMeal.planned_from.is_(None), FreezerMeal.planned_from < today),
            )
        )

    async def planned_from_of(self, household_id: str, meal_ids: Sequence[UUID]) -> dict[UUID, date]:
        result = await self._session.execute(
            select(FreezerMeal.id, FreezerMeal.planned_from).where(
                FreezerMeal.household_id == household_id,
                FreezerMeal.id.in_(list(meal_ids)),
                FreezerMeal.planned_from.is_not(None),
            )
        )
        return {meal_id: planned_from for meal_id, planned_from in result}

    async def planned_box(self, household_id: str, day: date) -> UUID | None:
        return await self._session.scalar(
            select(FreezerMeal.id).where(FreezerMeal.household_id == household_id, FreezerMeal.planned_from == day)
        )

    async def sync_planned(
        self,
        household_id: str,
        wanted: Mapping[date, PlannedBoxFields],
        *,
        from_day: date,
        dropped: Collection[date] = (),
    ) -> None:
        existing = {
            row.planned_from: row
            for row in (
                await self._session.execute(
                    select(*_COLUMNS)
                    .where(FreezerMeal.household_id == household_id, FreezerMeal.planned_from >= from_day)
                    .order_by(FreezerMeal.planned_from)
                    .with_for_update()
                )
            )
        }
        gone = [day for day in existing if day not in wanted or day in dropped]
        if gone:
            # Their reservations go with them (ON DELETE CASCADE on event_freezer_meals).
            await self._session.execute(
                delete(FreezerMeal).where(
                    FreezerMeal.household_id == household_id,
                    FreezerMeal.planned_from.in_(gone),
                )
            )
        for day, box in sorted(wanted.items()):
            row = existing.get(day)
            if row is not None and day not in gone:
                if (row.recipe_id, row.servings) != (box.recipe_id, box.servings):
                    await self._session.execute(
                        update(FreezerMeal)
                        .where(FreezerMeal.id == row.id, FreezerMeal.household_id == household_id)
                        .values(recipe_id=box.recipe_id, servings=box.servings, updated_at=func.now())
                    )
                continue
            await self._session.execute(
                insert(FreezerMeal).values(
                    household_id=household_id,
                    recipe_id=box.recipe_id,
                    servings=box.servings,
                    added_on=day,
                    planned_from=day,
                )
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
