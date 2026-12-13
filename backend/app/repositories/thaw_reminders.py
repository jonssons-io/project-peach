"""Thaw reminder repository — the preference per user, and the moments armed per household (025-thaw-reminders)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime

from sqlalchemy import delete, func, select, union, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Plan, ThawReminder, ThawReminderPreference
from app.repositories.protocols import CONFIRMED_STATUSES


class ThawReminderRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def now(self) -> datetime:
        return await self._session.scalar(select(func.clock_timestamp()))

    async def get_preference(self, user_id: str) -> bool | None:
        return await self._session.scalar(
            select(ThawReminderPreference.enabled).where(ThawReminderPreference.user_id == user_id)
        )

    async def save_preference(self, user_id: str, enabled: bool) -> None:
        stmt = insert(ThawReminderPreference).values(user_id=user_id, enabled=enabled)
        # Saving the same value again changes nothing, not even updated_at.
        stmt = stmt.on_conflict_do_update(
            index_elements=[ThawReminderPreference.user_id],
            set_={"enabled": stmt.excluded.enabled, "updated_at": func.now()},
            where=ThawReminderPreference.enabled != stmt.excluded.enabled,
        )
        await self._session.execute(stmt)

    async def preferences(self, user_ids: Sequence[str]) -> dict[str, bool]:
        if not user_ids:
            return {}
        rows = await self._session.execute(
            select(ThawReminderPreference.user_id, ThawReminderPreference.enabled).where(
                ThawReminderPreference.user_id.in_(list(user_ids))
            )
        )
        return {row.user_id: row.enabled for row in rows}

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
