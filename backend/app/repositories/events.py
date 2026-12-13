"""Event repository — concrete implementation (019-events)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from datetime import date
from uuid import UUID

from sqlalchemy import and_, delete, exists, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Event, EventFreezerMeal, FreezerMeal, Recipe
from app.repositories.protocols import EventFields, EventMeal, StoredEvent

_COLUMNS = (
    Event.id,
    Event.day,
    Event.kind,
    Event.note,
    Event.servings,
    Event.max_minutes,
    Event.tag,
    Event.source_day,
)


def _values(fields: EventFields) -> dict:
    return {
        "day": fields.day,
        "kind": fields.kind,
        "note": fields.note,
        "servings": fields.servings,
        "max_minutes": fields.max_minutes,
        "tag": fields.tag,
        "source_day": fields.source_day,
    }


class EventRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_between(self, household_id: str, first_day: date, last_day: date) -> list[StoredEvent]:
        return await self._select(
            household_id, and_(Event.day >= first_day, Event.day <= last_day), order=(Event.day, Event.created_at)
        )

    async def get(self, household_id: str, event_id: UUID) -> StoredEvent | None:
        events = await self._select(household_id, Event.id == event_id)
        return events[0] if events else None

    async def reserved(self, household_id: str, meal_ids: Sequence[UUID] | None = None) -> dict[UUID, StoredEvent]:
        stmt = select(EventFreezerMeal.freezer_meal_id, EventFreezerMeal.event_id).where(
            EventFreezerMeal.household_id == household_id
        )
        if meal_ids is not None:
            stmt = stmt.where(EventFreezerMeal.freezer_meal_id.in_(list(meal_ids)))
        pairs = (await self._session.execute(stmt)).all()
        if not pairs:
            return {}
        events = {
            event.id: event
            for event in await self._select(household_id, Event.id.in_({event_id for _, event_id in pairs}))
        }
        return {meal_id: events[event_id] for meal_id, event_id in pairs}

    async def create(self, household_id: str, fields: EventFields) -> StoredEvent:
        event_id = await self._session.scalar(
            insert(Event).values(household_id=household_id, **_values(fields)).returning(Event.id)
        )
        await self._reserve(household_id, event_id, fields.meal_ids)
        stored = await self.get(household_id, event_id)
        if stored is None:
            raise AssertionError("The event just added is gone.")
        return stored

    async def update(self, household_id: str, event_id: UUID, fields: EventFields) -> StoredEvent | None:
        changed = await self._session.scalar(
            update(Event)
            .where(Event.id == event_id, Event.household_id == household_id)
            .values(**_values(fields))
            .returning(Event.id)
        )
        if changed is None:
            return None
        await self._session.execute(
            delete(EventFreezerMeal).where(
                EventFreezerMeal.event_id == event_id, EventFreezerMeal.household_id == household_id
            )
        )
        await self._reserve(household_id, event_id, fields.meal_ids)
        return await self.get(household_id, event_id)

    async def delete_without_meals(self, household_id: str) -> list[date]:
        has_meals = select(EventFreezerMeal.event_id).where(EventFreezerMeal.event_id == Event.id)
        result = await self._session.execute(
            delete(Event)
            .where(
                Event.household_id == household_id,
                Event.kind == "needLeftovers",
                Event.source_day.is_(None),
                ~exists(has_meals),
            )
            .returning(Event.day)
        )
        return sorted(row.day for row in result)

    async def delete(self, household_id: str, event_id: UUID) -> bool:
        # Its meals are freed with it (ON DELETE CASCADE).
        result = await self._session.execute(
            delete(Event).where(Event.id == event_id, Event.household_id == household_id).returning(Event.id)
        )
        return result.one_or_none() is not None

    async def _reserve(self, household_id: str, event_id: UUID, meal_ids: Sequence[UUID]) -> None:
        if meal_ids:
            await self._session.execute(
                insert(EventFreezerMeal),
                [
                    {
                        "event_id": event_id,
                        "household_id": household_id,
                        "freezer_meal_id": meal_id,
                        "position": position,
                    }
                    for position, meal_id in enumerate(meal_ids)
                ],
            )

    async def _select(self, household_id: str, condition, *, order=(Event.id,)) -> list[StoredEvent]:
        rows = (
            await self._session.execute(
                select(*_COLUMNS).where(Event.household_id == household_id, condition).order_by(*order)
            )
        ).all()
        if not rows:
            return []
        meals: dict[UUID, list[EventMeal]] = defaultdict(list)
        result = await self._session.execute(
            select(
                EventFreezerMeal.event_id,
                FreezerMeal.id,
                FreezerMeal.recipe_id,
                Recipe.name,
                FreezerMeal.servings,
            )
            .join(
                FreezerMeal,
                and_(
                    FreezerMeal.id == EventFreezerMeal.freezer_meal_id,
                    FreezerMeal.household_id == EventFreezerMeal.household_id,
                ),
            )
            .join(Recipe, and_(Recipe.id == FreezerMeal.recipe_id, Recipe.household_id == FreezerMeal.household_id))
            .where(
                EventFreezerMeal.household_id == household_id,
                EventFreezerMeal.event_id.in_([row.id for row in rows]),
            )
            .order_by(EventFreezerMeal.event_id, EventFreezerMeal.position)
        )
        for event_id, meal_id, recipe_id, recipe_name, servings in result:
            meals[event_id].append(
                EventMeal(id=meal_id, recipe_id=recipe_id, recipe_name=recipe_name, servings=servings)
            )
        return [
            StoredEvent(
                id=row.id,
                day=row.day,
                kind=row.kind,
                note=row.note,
                servings=row.servings,
                max_minutes=row.max_minutes,
                tag=row.tag,
                source_day=row.source_day,
                meal_ids=tuple(meal.id for meal in meals[row.id]),
                meals=tuple(meals[row.id]),
            )
            for row in rows
        ]
