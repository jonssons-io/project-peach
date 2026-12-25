"""Calendar repository — the entries written to Google calendars, and what they should show (022-calendar-entries)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection
from datetime import date
from uuid import UUID

from sqlalchemy import and_, delete, func, select, text, union, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.db.models import CalendarEntry, HouseholdSettings, Ingredient, Plan, PlanDay, PlanDaySide, Recipe
from app.repositories.plans import shown_sides
from app.repositories.protocols import CONFIRMED_STATUSES, PlannedDinner, StoredCalendarEntry, StoredDinnerCalendar

ACTIVE = "active"
# The household's hand-added days (#135) are written to the calendar like the active plan's.
HAND = "hand"


class CalendarRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def today(self) -> date:
        return await self._session.scalar(text("SELECT (now() AT TIME ZONE 'Europe/Stockholm')::date"))

    async def households_to_sync(self, today: date) -> list[str]:
        with_calendar = select(HouseholdSettings.household_id).where(
            HouseholdSettings.dinner_calendar_id.is_not(None), HouseholdSettings.dinner_calendar_problem.is_(None)
        )
        with_entries = select(CalendarEntry.household_id).where(CalendarEntry.day >= today)
        return list(await self._session.scalars(union(with_calendar, with_entries)))

    async def planned_dinners(self, household_id: str, since: date) -> list[PlannedDinner]:
        # At most one active plan covers a day; DISTINCT ON keeps the latest confirmed one should two ever overlap.
        result = await self._session.execute(
            select(
                PlanDay.plan_id,
                PlanDay.day,
                PlanDay.recipe_id,
                func.coalesce(Recipe.name, PlanDay.recipe_name).label("recipe_name"),
            )
            .join(Plan, and_(Plan.id == PlanDay.plan_id, Plan.household_id == PlanDay.household_id))
            .outerjoin(Recipe, and_(Recipe.id == PlanDay.recipe_id, Recipe.household_id == PlanDay.household_id))
            .where(
                PlanDay.household_id == household_id,
                Plan.status.in_(CONFIRMED_STATUSES),
                PlanDay.day >= since,
                PlanDay.recipe_name.is_not(None),
            )
            .distinct(PlanDay.day)
            .order_by(PlanDay.day, Plan.confirmed_at.desc())
        )
        rows = result.all()
        names = await self._side_names(household_id, since, {row.plan_id for row in rows})
        return [
            PlannedDinner(
                day=row.day,
                recipe_id=row.recipe_id,
                recipe_name=row.recipe_name,
                side_names=tuple(names.get((row.plan_id, row.day), ())),
            )
            for row in rows
        ]

    async def _side_names(
        self, household_id: str, since: date, plan_ids: Collection[UUID]
    ) -> dict[tuple[UUID, date], list[str]]:
        """The names of the sides the plans show (`shown_sides`), by the day's plan and date."""
        if not plan_ids:
            return {}
        side_recipe = aliased(Recipe)
        result = await self._session.execute(
            shown_sides(plan_ids)
            .add_columns(func.coalesce(Ingredient.name, side_recipe.name).label("name"))
            .outerjoin(
                Ingredient,
                and_(Ingredient.id == PlanDaySide.ingredient_id, Ingredient.household_id == PlanDaySide.household_id),
            )
            .outerjoin(
                side_recipe,
                and_(
                    side_recipe.id == PlanDaySide.side_recipe_id,
                    side_recipe.household_id == PlanDaySide.household_id,
                ),
            )
            .where(PlanDaySide.household_id == household_id, PlanDaySide.day >= since)
        )
        names: dict[tuple[UUID, date], list[str]] = defaultdict(list)
        for row in result:
            names[row.plan_id, row.day].append(row.name)
        return names

    async def entries(self, household_id: str, since: date) -> list[StoredCalendarEntry]:
        rows = await self._session.scalars(
            select(CalendarEntry)
            .where(CalendarEntry.household_id == household_id, CalendarEntry.day >= since)
            .order_by(CalendarEntry.day, CalendarEntry.calendar_id)
        )
        return [
            StoredCalendarEntry(
                calendar_id=row.calendar_id,
                day=row.day,
                event_id=row.event_id,
                written_by=row.written_by,
                content_hash=row.content_hash,
            )
            for row in rows
        ]

    async def forget_before(self, household_id: str, day: date) -> None:
        await self._session.execute(
            delete(CalendarEntry).where(CalendarEntry.household_id == household_id, CalendarEntry.day < day)
        )

    async def save_entry(self, household_id: str, entry: StoredCalendarEntry) -> None:
        values = {
            "household_id": household_id,
            "calendar_id": entry.calendar_id,
            "day": entry.day,
            "event_id": entry.event_id,
            "written_by": entry.written_by,
            "content_hash": entry.content_hash,
        }
        stmt = insert(CalendarEntry).values(**values)
        stmt = stmt.on_conflict_do_update(
            index_elements=[CalendarEntry.household_id, CalendarEntry.calendar_id, CalendarEntry.day],
            set_={
                "event_id": stmt.excluded.event_id,
                "written_by": stmt.excluded.written_by,
                "content_hash": stmt.excluded.content_hash,
                "updated_at": func.now(),
            },
        )
        await self._session.execute(stmt)

    async def forget_entry(self, household_id: str, calendar_id: str, day: date) -> None:
        await self._session.execute(
            delete(CalendarEntry).where(
                CalendarEntry.household_id == household_id,
                CalendarEntry.calendar_id == calendar_id,
                CalendarEntry.day == day,
            )
        )

    async def set_problem(self, household_id: str, calendar: StoredDinnerCalendar, problem: str) -> None:
        await self._session.execute(
            update(HouseholdSettings)
            .where(
                HouseholdSettings.household_id == household_id,
                HouseholdSettings.dinner_calendar_id == calendar.calendar_id,
                HouseholdSettings.dinner_calendar_connected_by == calendar.connected_by_user_id,
                HouseholdSettings.dinner_calendar_problem.is_(None),
            )
            .values(dinner_calendar_problem=problem, updated_at=func.now())
        )
