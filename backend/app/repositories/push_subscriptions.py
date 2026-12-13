"""Push subscription repository — concrete implementation."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import PushSubscription
from app.repositories.protocols import StoredPushSubscription


class PushSubscriptionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def upsert(self, *, household_id: str, user_id: str, endpoint: str, p256dh: str, auth: str) -> None:
        # ON CONFLICT on the endpoint: subscribing the same device again updates its row and keeps created_at.
        stmt = insert(PushSubscription).values(
            household_id=household_id, user_id=user_id, endpoint=endpoint, p256dh=p256dh, auth=auth
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=[PushSubscription.endpoint],
            set_={
                "household_id": stmt.excluded.household_id,
                "user_id": stmt.excluded.user_id,
                "p256dh": stmt.excluded.p256dh,
                "auth": stmt.excluded.auth,
                "updated_at": func.now(),
            },
        )
        await self._session.execute(stmt)

    async def list_for_household(self, household_id: str) -> list[StoredPushSubscription]:
        result = await self._session.execute(
            select(PushSubscription.id, PushSubscription.endpoint, PushSubscription.p256dh, PushSubscription.auth)
            .where(PushSubscription.household_id == household_id)
            .order_by(PushSubscription.id)
        )
        return [StoredPushSubscription(id=r.id, endpoint=r.endpoint, p256dh=r.p256dh, auth=r.auth) for r in result]

    async def list_by_user(self, household_id: str) -> dict[str, list[StoredPushSubscription]]:
        result = await self._session.execute(
            select(
                PushSubscription.id,
                PushSubscription.user_id,
                PushSubscription.endpoint,
                PushSubscription.p256dh,
                PushSubscription.auth,
            )
            .where(PushSubscription.household_id == household_id)
            .order_by(PushSubscription.id)
        )
        by_user: dict[str, list[StoredPushSubscription]] = {}
        for r in result:
            by_user.setdefault(r.user_id, []).append(
                StoredPushSubscription(id=r.id, endpoint=r.endpoint, p256dh=r.p256dh, auth=r.auth)
            )
        return by_user

    async def delete(self, ids: Sequence[int]) -> None:
        if ids:
            await self._session.execute(delete(PushSubscription).where(PushSubscription.id.in_(list(ids))))
