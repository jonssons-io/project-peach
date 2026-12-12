"""Household repository — concrete implementation."""

from __future__ import annotations

from sqlalchemy import delete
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

    async def delete(self, household_id: str) -> bool:
        # Every household table's foreign key to households is ON DELETE CASCADE (009-delete-household-cascade), so
        # this one statement deletes everything the household owns. Two deliveries at once: the second waits for
        # the row lock, then finds nothing.
        result = await self._session.execute(delete(Household).where(Household.id == household_id))
        return result.rowcount > 0
