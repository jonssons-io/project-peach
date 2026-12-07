"""Repository protocols (interfaces) for mockable data access."""

from __future__ import annotations

from typing import Protocol


class StatusRepositoryProtocol(Protocol):
    """Protocol for status data access — implement or mock in tests."""

    async def get_value(self) -> str | None:
        """Return the status value, or None if the row is missing."""
        ...
