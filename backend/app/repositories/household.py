"""Household repository — concrete implementation."""

from __future__ import annotations

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Household


class HouseholdRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def ensure(self, household_id: str) -> None:
        # ON CONFLICT DO NOTHING: two first requests at once both succeed, and an existing row is left as is.
        await self._session.execute(
            insert(Household).values(id=household_id).on_conflict_do_nothing(index_elements=[Household.id])
        )
