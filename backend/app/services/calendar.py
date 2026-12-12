"""Calendar service — the signed-in member's Google calendars, and the check before a dinner calendar is saved.

Google is reached with the member's Google access token, which Clerk holds and refreshes (app/clerk.py). The token is
fetched for each request and never stored or logged. A calendar the backend can't use is a 422 with a `code`, never
a 403, which means "no active household" on every /api/v1 operation. Google or Clerk being unreachable is a 500.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import HTTPException, status

from app.clerk import ClerkClientProtocol, ClerkError
from app.generated.models import GoogleCalendar, ProblemCode
from app.google_calendar import (
    GoogleAccessError,
    GoogleCalendarClientProtocol,
    GoogleCalendarRefused,
    GoogleError,
)
from app.services.errors import unprocessable
from app.services.household import Household

logger = logging.getLogger(__name__)

# The scopes the frontend asks Google for when a member connects Google Calendar (#83). Foodie never reads events.
CALENDAR_SCOPES = frozenset(
    {
        "https://www.googleapis.com/auth/calendar.events",
        "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
    }
)

ACCESS_MISSING = "Your Google account hasn't given Foodie access to your calendars. Connect Google Calendar again."
NOT_WRITABLE = "You can't add events to that Google calendar. Pick another one."
GOOGLE_UNAVAILABLE = "Google Calendar couldn't be reached. Try again in a while."


class CalendarAccessMissing(Exception):
    """The member has no Google account in Clerk, or hasn't granted the calendar scopes."""


async def google_token(clerk: ClerkClientProtocol, user_id: str) -> str:
    """The member's Google access token with the calendar scopes. CalendarAccessMissing without them; ClerkError when
    Clerk can't be reached."""
    token = await clerk.google_token(user_id)
    if token is None or not CALENDAR_SCOPES <= token.scopes:
        raise CalendarAccessMissing
    return token.token


@contextmanager
def _answers() -> Iterator[None]:
    """Turn the ways Google and Clerk fail into the contract's answers."""
    try:
        yield
    except (CalendarAccessMissing, GoogleAccessError):
        raise unprocessable(ACCESS_MISSING, code=ProblemCode.CALENDAR_ACCESS_MISSING) from None
    except GoogleCalendarRefused:
        raise unprocessable(NOT_WRITABLE, code=ProblemCode.CALENDAR_NOT_WRITABLE) from None
    except (GoogleError, ClerkError):
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=GOOGLE_UNAVAILABLE) from None


class CalendarService:
    def __init__(self, clerk: ClerkClientProtocol, google: GoogleCalendarClientProtocol) -> None:
        self._clerk = clerk
        self._google = google

    async def list(self, household: Household) -> list[GoogleCalendar]:
        """The caller's calendars they can add events to: primary first, then by name."""
        with _answers():
            token = await google_token(self._clerk, household.user_id)
            entries = await self._google.list_writable_calendars(token)
        entries.sort(key=lambda e: (not e.primary, e.name.casefold(), e.id))
        return [
            GoogleCalendar.model_validate(
                {"id": e.id, "name": e.name, "primary": e.primary, "backgroundColor": e.background_color}
            )
            for e in entries
        ]

    async def check_writable(self, household: Household, calendar_id: str) -> str:
        """The calendar's name, after checking with Google that the caller can add events to it. 422 otherwise."""
        with _answers():
            token = await google_token(self._clerk, household.user_id)
            entry = await self._google.get_calendar(token, calendar_id)
            if not entry.writable:
                raise GoogleCalendarRefused("The member can only read this calendar")
        logger.info("Dinner calendar checked | household=%s user=%s", household.id, household.user_id)
        return entry.name
