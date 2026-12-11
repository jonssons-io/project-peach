"""Repository protocols (interfaces) for mockable data access."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


class StatusRepositoryProtocol(Protocol):
    """Protocol for status data access — implement or mock in tests."""

    async def get_value(self) -> str | None:
        """Return the status value, or None if the row is missing."""
        ...


class HouseholdRepositoryProtocol(Protocol):
    """Protocol for household data access — implement or mock in tests."""

    async def ensure(self, household_id: str) -> None:
        """Create the household row for this Clerk organization id unless it already exists."""
        ...


@dataclass(frozen=True)
class StoredPushSubscription:
    """A stored push subscription: where to send, and the device's keys to encrypt with."""

    id: int
    endpoint: str
    p256dh: str
    auth: str


class PushSubscriptionRepositoryProtocol(Protocol):
    """Protocol for push subscription data access — implement or mock in tests."""

    async def upsert(self, *, household_id: str, user_id: str, endpoint: str, p256dh: str, auth: str) -> None:
        """Store a subscription. An existing row with the same endpoint gets the new household, user and keys."""
        ...

    async def list_for_household(self, household_id: str) -> list[StoredPushSubscription]:
        """Every subscription in the household, oldest first."""
        ...

    async def delete(self, ids: Sequence[int]) -> None:
        """Delete these subscriptions. Ids that no longer exist are ignored."""
        ...
