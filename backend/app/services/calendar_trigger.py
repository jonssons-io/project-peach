"""How services ask for a calendar sync after they change what the dinner entries show (app/calendar_worker.py)."""

from __future__ import annotations

from typing import Protocol


class CalendarSyncTriggerProtocol(Protocol):
    def wake(self, household_id: str) -> None:
        """Sync the household's calendar soon, once the current request's changes are committed."""
        ...


class NoCalendarSync:
    """For services built without a trigger: the worker's regular sweep still catches the change."""

    def wake(self, household_id: str) -> None:
        pass
