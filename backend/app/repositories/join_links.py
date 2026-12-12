"""Join link repository — concrete implementation."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import JoinLink
from app.repositories.protocols import StoredJoinLink

# How long a link works. In SQL, so the database's clock decides both the expiry and whether a link still works.
LIFETIME = text("interval '7 days'")

_COLUMNS = (JoinLink.household_id, JoinLink.token_hash, JoinLink.expires_at)


def _working():
    return (JoinLink.used_at.is_(None), JoinLink.expires_at > func.now())


class JoinLinkRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def replace(self, *, household_id: str, user_id: str, token_hash: bytes) -> datetime:
        # One statement: the old link stops working the moment the new one exists. An accept holding the old row's
        # lock makes this wait; one that comes after finds the new hash and no longer matches.
        now = func.now()
        stmt = insert(JoinLink).values(
            household_id=household_id,
            token_hash=token_hash,
            created_by_user_id=user_id,
            created_at=now,
            expires_at=now + LIFETIME,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=[JoinLink.household_id],
            set_={
                "token_hash": stmt.excluded.token_hash,
                "created_by_user_id": stmt.excluded.created_by_user_id,
                "created_at": stmt.excluded.created_at,
                "expires_at": stmt.excluded.expires_at,
                "used_at": None,
                "used_by_user_id": None,
            },
        ).returning(JoinLink.expires_at)
        return (await self._session.execute(stmt)).scalar_one()

    async def get_working_for_household(self, household_id: str) -> StoredJoinLink | None:
        stmt = select(*_COLUMNS).where(JoinLink.household_id == household_id, *_working())
        row = (await self._session.execute(stmt)).one_or_none()
        return None if row is None else StoredJoinLink(*row)

    async def get_working(self, token_hash: bytes, *, lock: bool) -> StoredJoinLink | None:
        # FOR UPDATE: under READ COMMITTED, a second accept of the same link waits here, then re-checks the WHERE on
        # the row as the first one left it (used, replaced or deleted) and finds nothing.
        stmt = select(*_COLUMNS).where(JoinLink.token_hash == token_hash, *_working())
        if lock:
            stmt = stmt.with_for_update()
        row = (await self._session.execute(stmt)).one_or_none()
        return None if row is None else StoredJoinLink(*row)

    async def mark_used(self, *, household_id: str, user_id: str) -> None:
        await self._session.execute(
            update(JoinLink)
            .where(JoinLink.household_id == household_id)
            .values(used_at=func.now(), used_by_user_id=user_id)
        )

    async def delete(self, household_id: str) -> None:
        await self._session.execute(delete(JoinLink).where(JoinLink.household_id == household_id))
