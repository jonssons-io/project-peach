"""A fake Google Calendar behind GoogleCalendarClientProtocol, for unit tests. Events are kept in memory."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.google_calendar import (
    CalendarListEntry,
    GoogleAccessError,
    GoogleCalendarRefused,
    GoogleError,
)


@dataclass
class FakeGoogle:
    # calendar id → its list entry, the same for every token (access_role decides what may be written)
    calendars: dict[str, CalendarListEntry] = field(default_factory=dict)
    # (calendar id, event id) → event body, as last written; deleted events are removed
    events: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)
    written_by: dict[tuple[str, str], str] = field(default_factory=dict)  # (calendar id, event id) → token
    revoked: set[str] = field(default_factory=set)  # tokens Google answers 401 for
    down: bool = False  # every call raises GoogleError, like a timeout
    fail_after: int | None = None  # writes and deletes that succeed before the rest raise GoogleError
    calls: list[tuple[str, str, str]] = field(default_factory=list)  # (method, calendar id, event id)

    def add_calendar(self, calendar_id: str, name: str, *, role: str = "writer", primary: bool = False) -> None:
        self.calendars[calendar_id] = CalendarListEntry(
            id=calendar_id, name=name, primary=primary, background_color="#9fe1e7", access_role=role
        )

    def _check(self, token: str) -> None:
        if self.down:
            raise GoogleError("Google is down")
        if token in self.revoked:
            raise GoogleAccessError("Google refused the token (401)")

    def _writable(self, token: str, calendar_id: str) -> None:
        self._check(token)
        entry = self.calendars.get(calendar_id)
        if entry is None or not entry.writable:
            raise GoogleCalendarRefused("Google refused the calendar")
        if self.fail_after is not None:
            if self.fail_after == 0:
                raise GoogleError("Google answered 503")
            self.fail_after -= 1

    def in_calendar(self, calendar_id: str) -> dict[str, dict[str, Any]]:
        """The calendar's events by id."""
        return {eid: event for (cid, eid), event in self.events.items() if cid == calendar_id}

    async def list_writable_calendars(self, token: str) -> list[CalendarListEntry]:
        self._check(token)
        return [entry for entry in self.calendars.values() if entry.writable]

    async def get_calendar(self, token: str, calendar_id: str) -> CalendarListEntry:
        self._check(token)
        entry = self.calendars.get(calendar_id)
        if entry is None:
            raise GoogleCalendarRefused("Google has no such calendar (404)")
        return entry

    async def put_event(self, token: str, calendar_id: str, event_id: str, event: dict[str, Any]) -> None:
        self._writable(token, calendar_id)
        self.calls.append(("put", calendar_id, event_id))
        self.events[(calendar_id, event_id)] = event
        self.written_by[(calendar_id, event_id)] = token

    async def delete_event(self, token: str, calendar_id: str, event_id: str) -> None:
        self._writable(token, calendar_id)
        self.calls.append(("delete", calendar_id, event_id))
        self.events.pop((calendar_id, event_id), None)
