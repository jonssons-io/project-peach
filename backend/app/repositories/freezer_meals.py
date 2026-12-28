"""Ready-made meal repository — concrete implementation (010-freezer-meals)."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import asdict
from datetime import date
from uuid import UUID

from sqlalchemy import and_, delete, exists, func, insert, or_, select, text, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Event, EventFreezerMeal, FreezerMeal, Plan, PlanDay, PlanDayFreezerMeal, Recipe
from app.repositories.names import SORT_COLLATION
from app.repositories.protocols import (
    CONFIRMED_STATUSES,
    FreezerMealFields,
    PlannedBoxFields,
    ReadyMeal,
    StoredFreezerMeal,
)

_COLUMNS = (
    FreezerMeal.id,
    FreezerMeal.recipe_id,
    FreezerMeal.servings,
    FreezerMeal.added_on,
    FreezerMeal.planned_from,
)


_TODAY = text("(now() AT TIME ZONE 'Europe/Stockholm')::date")


def _live():
    """A plan day's reservation counts unless its plan is a draft whose last day has passed: nobody can see or confirm
    such a draft, and `PlanRepository.lock_plans` deletes its reservations."""
    return ~exists().where(
        Plan.id == PlanDayFreezerMeal.plan_id,
        Plan.household_id == PlanDayFreezerMeal.household_id,
        Plan.status == "draft",
        Plan.last_day < _TODAY,
    )


def _deducted(today=_TODAY):
    """The meal is deducted: a day of the active plan or a hand-added day from today on has reserved it, the planner's
    freezer day or an event's (031-stash-deduction). It is out of the freezer list until the day lets go of it."""
    by_day = exists().where(
        PlanDayFreezerMeal.freezer_meal_id == FreezerMeal.id,
        PlanDayFreezerMeal.day >= today,
        Plan.id == PlanDayFreezerMeal.plan_id,
        Plan.household_id == PlanDayFreezerMeal.household_id,
        Plan.status.in_(CONFIRMED_STATUSES),
    )
    by_event = exists().where(
        EventFreezerMeal.freezer_meal_id == FreezerMeal.id,
        Event.id == EventFreezerMeal.event_id,
        Event.household_id == EventFreezerMeal.household_id,
        Event.day >= today,
        PlanDay.household_id == Event.household_id,
        PlanDay.day == Event.day,
        Plan.id == PlanDay.plan_id,
        Plan.household_id == PlanDay.household_id,
        Plan.status.in_(CONFIRMED_STATUSES),
    )
    return or_(by_day, by_event)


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

    async def list_for_household(self, household_id: str, *, with_deducted: bool = False) -> list[StoredFreezerMeal]:
        listed = [] if with_deducted else [~_deducted()]
        result = await self._session.execute(
            select(*_COLUMNS)
            .join(Recipe, and_(Recipe.id == FreezerMeal.recipe_id, Recipe.household_id == FreezerMeal.household_id))
            .where(FreezerMeal.household_id == household_id, FreezerMeal.eaten_on.is_(None), *listed)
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
            .where(FreezerMeal.id == meal_id, FreezerMeal.household_id == household_id, FreezerMeal.eaten_on.is_(None))
            .with_for_update()
        )
        row = result.one_or_none()
        return None if row is None else _stored(row)

    async def lock_for_reserving(self, household_id: str, meal_ids: Sequence[UUID]) -> set[UUID]:
        result = await self._session.execute(
            select(FreezerMeal.id)
            .where(
                FreezerMeal.household_id == household_id,
                FreezerMeal.id.in_(list(meal_ids)),
                FreezerMeal.eaten_on.is_(None),
            )
            .order_by(FreezerMeal.id)
            .with_for_update(read=True)
        )
        return set(result.scalars())

    async def available(
        self,
        household_id: str,
        today: date,
        released: Collection[tuple[UUID, date]] = (),
        *,
        replacing_draft: bool = False,
    ) -> list[ReadyMeal]:
        by_event = exists().where(EventFreezerMeal.freezer_meal_id == FreezerMeal.id)
        by_day = and_(PlanDayFreezerMeal.freezer_meal_id == FreezerMeal.id, _live())
        if replacing_draft:
            by_day = and_(
                by_day,
                ~exists().where(
                    Plan.id == PlanDayFreezerMeal.plan_id,
                    Plan.household_id == PlanDayFreezerMeal.household_id,
                    Plan.status == "draft",
                ),
            )
        if released:
            by_day = and_(by_day, ~tuple_(PlanDayFreezerMeal.plan_id, PlanDayFreezerMeal.day).in_(list(released)))
        result = await self._session.execute(
            select(
                FreezerMeal.id,
                FreezerMeal.recipe_id,
                Recipe.name.label("recipe_name"),
                FreezerMeal.servings,
                FreezerMeal.added_on,
            )
            .join(Recipe, and_(Recipe.id == FreezerMeal.recipe_id, Recipe.household_id == FreezerMeal.household_id))
            .where(
                FreezerMeal.household_id == household_id,
                FreezerMeal.eaten_on.is_(None),
                or_(FreezerMeal.planned_from.is_(None), FreezerMeal.planned_from < today),
                ~by_event,
                ~exists().where(by_day),
            )
            .order_by(FreezerMeal.added_on, FreezerMeal.created_at, FreezerMeal.id)
            .with_for_update(read=True, of=FreezerMeal)
        )
        return [
            ReadyMeal(
                id=row.id,
                recipe_id=row.recipe_id,
                recipe_name=row.recipe_name,
                servings=row.servings,
                added_on=row.added_on,
            )
            for row in result
        ]

    async def reserved_days(self, household_id: str, meal_ids: Sequence[UUID] | None = None) -> dict[UUID, date]:
        by_event = (
            select(EventFreezerMeal.freezer_meal_id, Event.day)
            .join(
                Event, and_(Event.id == EventFreezerMeal.event_id, Event.household_id == EventFreezerMeal.household_id)
            )
            .where(EventFreezerMeal.household_id == household_id)
        )
        by_day = select(PlanDayFreezerMeal.freezer_meal_id, PlanDayFreezerMeal.day).where(
            PlanDayFreezerMeal.household_id == household_id, _live()
        )
        if meal_ids is not None:
            by_event = by_event.where(EventFreezerMeal.freezer_meal_id.in_(list(meal_ids)))
            by_day = by_day.where(PlanDayFreezerMeal.freezer_meal_id.in_(list(meal_ids)))
        days: dict[UUID, date] = {}
        for stmt in (by_day, by_event):  # an event's day wins, should a box ever be on both
            for meal_id, day in await self._session.execute(stmt):
                days[meal_id] = day
        return days

    async def planner_reserved(
        self, household_id: str, meal_ids: Sequence[UUID], *, except_day: date | None = None
    ) -> set[UUID]:
        stmt = select(PlanDayFreezerMeal.freezer_meal_id).where(
            PlanDayFreezerMeal.household_id == household_id,
            PlanDayFreezerMeal.freezer_meal_id.in_(list(meal_ids)),
            _live(),
        )
        if except_day is not None:
            stmt = stmt.where(PlanDayFreezerMeal.day != except_day)
        result = await self._session.scalars(stmt)
        return set(result)

    async def count_for_recipe(self, household_id: str, recipe_id: UUID) -> int:
        # A planned box on a day from today on goes with the recipe: deleting it empties that day (release_recipe).
        today = text("(now() AT TIME ZONE 'Europe/Stockholm')::date")
        return await self._session.scalar(
            select(func.count())
            .select_from(FreezerMeal)
            .where(
                FreezerMeal.household_id == household_id,
                FreezerMeal.recipe_id == recipe_id,
                FreezerMeal.eaten_on.is_(None),
                or_(FreezerMeal.planned_from.is_(None), FreezerMeal.planned_from < today),
            )
        )

    async def delete_eaten_for_recipe(self, household_id: str, recipe_id: UUID) -> None:
        await self._session.execute(
            delete(FreezerMeal).where(
                FreezerMeal.household_id == household_id,
                FreezerMeal.recipe_id == recipe_id,
                FreezerMeal.eaten_on.is_not(None),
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

    async def eat_past(self, household_id: str, today: date) -> bool:
        # A box reserved for a day before today has been eaten: an event's, or the active plan's freezer day's. It
        # stays as a row, marked eaten, so the day keeps its meals. A draft's past day lets go of its boxes instead.
        by_event = (
            select(EventFreezerMeal.freezer_meal_id)
            .join(
                Event, and_(Event.id == EventFreezerMeal.event_id, Event.household_id == EventFreezerMeal.household_id)
            )
            .where(EventFreezerMeal.household_id == household_id, Event.day < today)
        )
        by_day = (
            select(PlanDayFreezerMeal.freezer_meal_id)
            .join(
                Plan,
                and_(Plan.id == PlanDayFreezerMeal.plan_id, Plan.household_id == PlanDayFreezerMeal.household_id),
            )
            .where(
                PlanDayFreezerMeal.household_id == household_id,
                PlanDayFreezerMeal.day < today,
                Plan.status.in_(CONFIRMED_STATUSES),
            )
        )
        eaten = await self._session.scalars(
            update(FreezerMeal)
            .where(
                FreezerMeal.household_id == household_id,
                FreezerMeal.eaten_on.is_(None),
                or_(FreezerMeal.id.in_(by_event), FreezerMeal.id.in_(by_day)),
            )
            .values(eaten_on=today, planned_from=None, updated_at=func.now())
            .returning(FreezerMeal.id)
        )
        gone = bool(eaten.all())
        # A planned box whose cooking day has passed is a real box now.
        await self._session.execute(
            update(FreezerMeal)
            .where(FreezerMeal.household_id == household_id, FreezerMeal.planned_from < today)
            .values(planned_from=None, updated_at=func.now())
        )
        return gone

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
