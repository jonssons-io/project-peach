"""Household settings repository — concrete implementation."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import HouseholdSettings
from app.repositories.protocols import StoredDinnerCalendar, StoredSettings
from app.weekdays import WEEKDAYS


def _columns(settings: StoredSettings) -> dict[str, Any]:
    calendar = settings.dinner_calendar
    return {
        **{f"max_cooking_minutes_{day}": settings.max_cooking_minutes[day] for day in WEEKDAYS},
        "protein_gap_days": settings.protein_gap_days,
        "protein_family_gap_days": settings.protein_family_gap_days,
        "recipe_gap_days": settings.recipe_gap_days,
        "favourite_recipe_gap_days": settings.favourite_recipe_gap_days,
        "big_shopping_day": settings.big_shopping_day,
        "weekly_shopping_day": settings.weekly_shopping_day,
        "always_make_leftovers": settings.always_make_leftovers,
        "pack_tolerance_percent": settings.pack_tolerance_percent,
        "default_servings": settings.default_servings,
        "dinner_calendar_id": calendar.calendar_id if calendar else None,
        "dinner_calendar_name": calendar.calendar_name if calendar else None,
        "dinner_calendar_color_id": calendar.color_id if calendar else None,
        "dinner_calendar_connected_by": calendar.connected_by_user_id if calendar else None,
        "dinner_calendar_problem": calendar.problem if calendar else None,
    }


def _from_row(row: HouseholdSettings) -> StoredSettings:
    calendar = None
    if row.dinner_calendar_id is not None:
        calendar = StoredDinnerCalendar(
            calendar_id=row.dinner_calendar_id,
            calendar_name=row.dinner_calendar_name,
            color_id=row.dinner_calendar_color_id,
            connected_by_user_id=row.dinner_calendar_connected_by,
            problem=row.dinner_calendar_problem,
        )
    return StoredSettings(
        max_cooking_minutes={day: getattr(row, f"max_cooking_minutes_{day}") for day in WEEKDAYS},
        protein_gap_days=row.protein_gap_days,
        protein_family_gap_days=row.protein_family_gap_days,
        recipe_gap_days=row.recipe_gap_days,
        favourite_recipe_gap_days=row.favourite_recipe_gap_days,
        big_shopping_day=row.big_shopping_day,
        weekly_shopping_day=row.weekly_shopping_day,
        always_make_leftovers=row.always_make_leftovers,
        pack_tolerance_percent=row.pack_tolerance_percent,
        default_servings=row.default_servings,
        dinner_calendar=calendar,
    )


class SettingsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, household_id: str) -> StoredSettings | None:
        query = select(HouseholdSettings).where(HouseholdSettings.household_id == household_id)
        row = await self._session.scalar(query)
        return _from_row(row) if row is not None else None

    async def save(self, household_id: str, settings: StoredSettings) -> None:
        # ON CONFLICT on the household: saving again replaces every setting and keeps created_at.
        columns = _columns(settings)
        stmt = insert(HouseholdSettings).values(household_id=household_id, **columns)
        stmt = stmt.on_conflict_do_update(
            index_elements=[HouseholdSettings.household_id],
            set_={**{name: stmt.excluded[name] for name in columns}, "updated_at": func.now()},
        )
        await self._session.execute(stmt)
