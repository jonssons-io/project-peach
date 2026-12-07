"""Status repository — concrete implementation."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AppStatus

STATUS_ROW_ID = 1


class StatusRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_value(self) -> str | None:
        result = await self._session.execute(select(AppStatus.value).where(AppStatus.id == STATUS_ROW_ID))
        return result.scalar_one_or_none()
