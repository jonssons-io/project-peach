"""StatusService with a mocked repository."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.generated.models import Status
from app.services.status import StatusService


async def test_get_status_wraps_repository_value():
    repo = MagicMock()
    repo.get_value = AsyncMock(return_value="Hello from Peach")

    assert await StatusService(repo).get_status() == Status(value="Hello from Peach")


async def test_get_status_raises_500_when_row_is_missing():
    repo = MagicMock()
    repo.get_value = AsyncMock(return_value=None)

    with pytest.raises(HTTPException) as exc_info:
        await StatusService(repo).get_status()

    assert exc_info.value.status_code == 500
