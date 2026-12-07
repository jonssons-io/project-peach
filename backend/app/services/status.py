"""Status service — business logic for the walking-skeleton status."""

from __future__ import annotations

from fastapi import HTTPException, status

from app.generated.models import Status
from app.repositories.protocols import StatusRepositoryProtocol


class StatusService:
    def __init__(self, status_repo: StatusRepositoryProtocol) -> None:
        self._status_repo = status_repo

    async def get_status(self) -> Status:
        value = await self._status_repo.get_value()
        if value is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Status row is missing from the database.",
            )
        return Status(value=value)
