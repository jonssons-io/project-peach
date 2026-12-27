"""Freezer reminder repository — the preference per user, and the months taken care of (041-freezer-reminders)."""

from __future__ import annotations

from datetime import date

from sqlalchemy import exists, select
from sqlalchemy.dialects.postgresql import insert

from app.db.models import FreezerReminder, FreezerReminderPreference, Household
from app.repositories.reminder_preferences import ReminderPreferenceRepository


class FreezerReminderRepository(ReminderPreferenceRepository):
    _preference = FreezerReminderPreference

    async def households_left(self, month: date) -> list[str]:
        claimed = exists().where(FreezerReminder.household_id == Household.id, FreezerReminder.month == month)
        return list(await self._session.scalars(select(Household.id).where(~claimed)))

    async def claim(self, household_id: str, month: date) -> bool:
        claimed = await self._session.scalar(
            insert(FreezerReminder)
            .values(household_id=household_id, month=month)
            .on_conflict_do_nothing(index_elements=[FreezerReminder.household_id, FreezerReminder.month])
            .returning(FreezerReminder.household_id)
        )
        return claimed is not None
