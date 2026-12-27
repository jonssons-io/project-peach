"""Each user's switch for one kind of reminder: the same three queries for every such table."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import FreezerReminderPreference, ThawReminderPreference


class ReminderPreferenceRepository:
    """Base of the reminder repositories. A subclass names its table in `_preference`."""

    _preference: type[ThawReminderPreference] | type[FreezerReminderPreference]

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_preference(self, user_id: str) -> bool | None:
        table = self._preference
        return await self._session.scalar(select(table.enabled).where(table.user_id == user_id))

    async def save_preference(self, user_id: str, enabled: bool) -> None:
        table = self._preference
        stmt = insert(table).values(user_id=user_id, enabled=enabled)
        # Saving the same value again changes nothing, not even updated_at.
        stmt = stmt.on_conflict_do_update(
            index_elements=[table.user_id],
            set_={"enabled": stmt.excluded.enabled, "updated_at": func.now()},
            where=table.enabled != stmt.excluded.enabled,
        )
        await self._session.execute(stmt)

    async def preferences(self, user_ids: Sequence[str]) -> dict[str, bool]:
        if not user_ids:
            return {}
        table = self._preference
        rows = await self._session.execute(
            select(table.user_id, table.enabled).where(table.user_id.in_(list(user_ids)))
        )
        return {row.user_id: row.enabled for row in rows}
