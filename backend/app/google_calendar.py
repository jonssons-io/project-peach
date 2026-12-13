"""
A small client for the Google Calendar API v3, called with a member's Google access token from Clerk.

Only what Foodie needs: list the member's writable calendars, read one calendar list entry, and write, update and
delete the dinner entries. Foodie never reads events. Services depend on `GoogleCalendarClientProtocol`, so unit
tests swap in a fake, and the local compose stack points GOOGLE_CALENDAR_API_URL at a fake Google
(tests/integration/fake_google_service.py).

Failures are sorted by what the caller can do about them:
- `GoogleAccessError`: the token is refused (401) or lacks the calendar scopes. The member must connect again.
- `GoogleCalendarRefused`: the calendar is gone (404), or the member may not write to it (403). Pick another.
- `GoogleError`: anything else (no answer, a timeout, 429, a 5xx, rate limits). Try again later.
The token is sent only in the Authorization header and never logged. Google's error bodies are logged only by their
reasons, not their messages.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import quote

import httpx

logger = logging.getLogger(__name__)

DEFAULT_GOOGLE_CALENDAR_API_URL = "https://www.googleapis.com/calendar/v3"
TIMEOUT_SECONDS = 10.0
DEFAULT_CALENDAR_COLOUR = "#9fc6e7"
_COLOUR = re.compile(r"^#[0-9a-f]{6}$")
WRITABLE_ROLES = frozenset({"writer", "owner"})
# 403 reasons that mean "slow down", not "you may not": they are retried later like a 5xx.
_RATE_LIMIT_REASONS = frozenset({"rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded"})


class GoogleError(Exception):
    """Google couldn't be reached, or answered something we can't use now. Try again later."""


class GoogleAccessError(GoogleError):
    """Google refused the member's token: it's revoked, expired for good, or lacks the calendar scopes."""


class GoogleCalendarRefused(GoogleError):
    """The calendar doesn't exist for the member, or the member may not add events to it."""


@dataclass(frozen=True)
class CalendarListEntry:
    id: str
    name: str
    primary: bool
    background_color: str
    access_role: str

    @property
    def writable(self) -> bool:
        return self.access_role in WRITABLE_ROLES


class GoogleCalendarClientProtocol(Protocol):
    async def list_writable_calendars(self, token: str) -> list[CalendarListEntry]:
        """The member's calendar list entries they can add events to (writer or owner), hidden ones left out."""
        ...

    async def get_calendar(self, token: str, calendar_id: str) -> CalendarListEntry:
        """The member's calendar list entry for this calendar. GoogleCalendarRefused if it isn't in their list."""
        ...

    async def put_event(self, token: str, calendar_id: str, event_id: str, event: dict[str, Any]) -> None:
        """Write the event with this id: create it, or replace it if it exists (also when it was deleted)."""
        ...

    async def delete_event(self, token: str, calendar_id: str, event_id: str) -> None:
        """Delete the event. One that is already gone counts as deleted."""
        ...


def _colour(value: Any) -> str:
    """Google's `#rrggbb`, lowercase as the contract has it. Google's default calendar colour if it sent none."""
    colour = str(value or "").lower()
    return colour if _COLOUR.match(colour) else DEFAULT_CALENDAR_COLOUR


def _reasons(response: httpx.Response) -> list[str]:
    """Google's error reasons (`{"error": {"errors": [{"reason": …}]}}`), for sorting and the log."""
    try:
        errors = response.json().get("error", {}).get("errors", [])
        return [str(e.get("reason")) for e in errors if isinstance(e, dict)]
    except (ValueError, AttributeError):
        return []


class HttpGoogleCalendarClient:
    """GoogleCalendarClientProtocol over HTTP. A new connection per call: the sync makes few calls."""

    def __init__(self, *, base_url: str = DEFAULT_GOOGLE_CALENDAR_API_URL, timeout: float = TIMEOUT_SECONDS):
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self.transport: httpx.AsyncBaseTransport | None = None  # tests set an httpx.MockTransport

    async def _request(self, token: str, method: str, path: str, **kwargs: Any) -> httpx.Response:
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url, timeout=self._timeout, headers=headers, transport=self.transport
            ) as client:
                return await client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            logger.error("Google %s failed: %s", method, type(exc).__name__)
            raise GoogleError(f"Google {method} failed") from None

    @staticmethod
    def _refused(method: str, response: httpx.Response, *, calendar: bool) -> GoogleError:
        """The error for a failed answer. `calendar`: whether a 404 or a plain 403 is about the calendar itself."""
        reasons = _reasons(response)
        logger.warning("Google %s answered %s (reasons %s)", method, response.status_code, ",".join(reasons) or "none")
        status = response.status_code
        if status == 401 or (status == 403 and "insufficientPermissions" in reasons):
            return GoogleAccessError(f"Google refused the token ({status})")
        if status == 403 and not _RATE_LIMIT_REASONS.intersection(reasons) and calendar:
            return GoogleCalendarRefused("Google refused the calendar (403)")
        if status == 404 and calendar:
            return GoogleCalendarRefused("Google has no such calendar (404)")
        return GoogleError(f"Google answered {status}")

    @staticmethod
    def _json(response: httpx.Response) -> dict[str, Any]:
        try:
            body = response.json()
        except ValueError:
            raise GoogleError("Google answered something that isn't JSON") from None
        if not isinstance(body, dict):
            raise GoogleError("Google answered something that isn't a JSON object")
        return body

    @staticmethod
    def _entry(item: Any) -> CalendarListEntry:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise GoogleError("Google's calendar list entry has no id")
        name = item.get("summaryOverride") or item.get("summary") or item["id"]
        return CalendarListEntry(
            id=item["id"],
            name=str(name),
            primary=item.get("primary") is True,
            background_color=_colour(item.get("backgroundColor")),
            access_role=str(item.get("accessRole") or ""),
        )

    async def list_writable_calendars(self, token: str) -> list[CalendarListEntry]:
        entries: list[CalendarListEntry] = []
        page_token: str | None = None
        for _ in range(20):  # 250 per page: far more calendars than anyone has.
            params: dict[str, Any] = {"minAccessRole": "writer", "maxResults": 250}
            if page_token:
                params["pageToken"] = page_token
            response = await self._request(token, "GET", "/users/me/calendarList", params=params)
            if response.status_code != 200:
                raise self._refused("GET calendarList", response, calendar=False)
            body = self._json(response)
            items = body.get("items", [])
            if not isinstance(items, list):
                raise GoogleError("Google's calendar list has no items")
            entries.extend(self._entry(item) for item in items)
            page_token = body.get("nextPageToken")
            if not page_token:
                break
        # Checked on our side too, so a filter Google ignored never offers a read-only calendar.
        return [entry for entry in entries if entry.writable]

    async def get_calendar(self, token: str, calendar_id: str) -> CalendarListEntry:
        response = await self._request(token, "GET", f"/users/me/calendarList/{quote(calendar_id, safe='')}")
        if response.status_code != 200:
            raise self._refused("GET calendarList entry", response, calendar=True)
        return self._entry(self._json(response))

    def _events(self, calendar_id: str) -> str:
        return f"/calendars/{quote(calendar_id, safe='')}/events"

    async def put_event(self, token: str, calendar_id: str, event_id: str, event: dict[str, Any]) -> None:
        body = {**event, "id": event_id}
        response = await self._request(token, "PUT", f"{self._events(calendar_id)}/{event_id}", json=body)
        if response.status_code == 200:
            return
        if response.status_code not in (404, 410):
            raise self._refused("PUT event", response, calendar=True)
        # No such event yet: create it with our id. 409 means it exists after all (a race with another write).
        response = await self._request(token, "POST", self._events(calendar_id), json=body)
        if response.status_code in (200, 409):
            return
        raise self._refused("POST event", response, calendar=True)

    async def delete_event(self, token: str, calendar_id: str, event_id: str) -> None:
        response = await self._request(token, "DELETE", f"{self._events(calendar_id)}/{event_id}")
        if response.status_code in (200, 204, 410):
            return
        if response.status_code == 404:
            # Either the event or the whole calendar is gone. Both leave nothing to delete.
            return
        raise self._refused("DELETE event", response, calendar=True)
