"""Thaw reminder repository — the preference per user, and the moments armed per household (025-thaw-reminders)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime

from sqlalchemy import delete, func, select, union, update
from sqlalchemy.dialects.postgresql import insert

from app.db.models import Plan, ThawReminder, ThawReminderPreference
from app.repositories.protocols import CONFIRMED_STATUSES
from app.repositories.reminder_preferences import ReminderPreferenceRepository


class ThawReminderRepository(ReminderPreferenceRepository):
    _preference = ThawReminderPreference

    async def now(self) -> datetime:
        return await self._session.scalar(select(func.clock_timestamp()))

    async def households_to_check(self, today: date) -> list[str]:
        with_plan = select(Plan.household_id).where(Plan.status.in_(CONFIRMED_STATUSES), Plan.last_day >= today)
        with_reminders = select(ThawReminder.household_id).where(ThawReminder.sent_at.is_(None))
        return list(await self._session.scalars(union(with_plan, with_reminders)))

    async def arm(self, household_id: str, moments: Sequence[datetime]) -> None:
        if moments:
            await self._session.execute(
                insert(ThawReminder)
                .values([{"household_id": household_id, "moment": moment} for moment in moments])
                .on_conflict_do_nothing(index_elements=[ThawReminder.household_id, ThawReminder.moment])
            )

    async def cancel_unsent_except(self, household_id: str, keep: Sequence[datetime]) -> None:
        stmt = delete(ThawReminder).where(ThawReminder.household_id == household_id, ThawReminder.sent_at.is_(None))
        if keep:
            stmt = stmt.where(ThawReminder.moment.not_in(list(keep)))
        await self._session.execute(stmt)

    async def forget_before(self, household_id: str, moment: datetime) -> None:
        await self._session.execute(
            delete(ThawReminder).where(ThawReminder.household_id == household_id, ThawReminder.moment < moment)
        )

    async def unsent_between(self, household_id: str, since: datetime, until: datetime) -> list[datetime]:
        return list(
            await self._session.scalars(
                select(ThawReminder.moment)
                .where(
                    ThawReminder.household_id == household_id,
                    ThawReminder.sent_at.is_(None),
                    ThawReminder.moment >= since,
                    ThawReminder.moment <= until,
                )
                .order_by(ThawReminder.moment)
            )
        )

    async def claim(self, household_id: str, moment: datetime) -> bool:
        claimed = await self._session.scalar(
            update(ThawReminder)
            .where(
                ThawReminder.household_id == household_id,
                ThawReminder.moment == moment,
                ThawReminder.sent_at.is_(None),
            )
            .values(sent_at=func.now())
            .returning(ThawReminder.moment)
        )
        return claimed is not None
