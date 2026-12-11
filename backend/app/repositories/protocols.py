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


WEEKDAYS: tuple[str, ...] = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


@dataclass(frozen=True)
class StoredDinnerCalendar:
    """The Google calendar a household's dinners are written to."""

    calendar_id: str
    calendar_name: str
    color_id: str
    connected_by_user_id: str


@dataclass(frozen=True)
class StoredSettings:
    """A household's global settings as stored. `max_cooking_minutes` has every weekday in WEEKDAYS."""

    max_cooking_minutes: dict[str, int | None]
    protein_gap_days: int
    protein_family_gap_days: int
    recipe_gap_days: int
    big_shopping_day: str
    weekly_shopping_day: str
    always_make_leftovers: bool
    pack_tolerance_percent: int
    default_servings: int
    dinner_calendar: StoredDinnerCalendar | None


class SettingsRepositoryProtocol(Protocol):
    """Protocol for household settings data access — implement or mock in tests."""

    async def get(self, household_id: str) -> StoredSettings | None:
        """The household's saved settings, or None if it has never saved any."""
        ...

    async def save(self, household_id: str, settings: StoredSettings) -> None:
        """Store the household's settings, replacing any saved before."""
        ...
