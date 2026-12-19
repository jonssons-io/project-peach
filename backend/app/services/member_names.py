"""Members' first names for "Anna handlar fortfarande" (#167).

A shopper's name is asked from Clerk once, when the member first sets a status on a list, and then stored on the shopper
row, so reading the lists never calls Clerk. This class only spares Clerk the repeat: it remembers a name in this
process for an hour. A Clerk failure is not an error here: the name is empty (the app shows "Någon") and is asked
again the next time. A name is personal data, so it is never logged.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from app.clerk import ClerkClientProtocol, ClerkError

TTL_SECONDS = 3600.0
MISSING_TTL_SECONDS = 60.0  # a member Clerk had no name for is not asked again at once
MAX_ENTRIES = 1000


class MemberNames:
    def __init__(self, clerk: ClerkClientProtocol, clock: Callable[[], float] = time.monotonic) -> None:
        self._clerk = clerk
        self._clock = clock
        self._seen: dict[tuple[str, str], tuple[str, float]] = {}

    async def first_name(self, organization_id: str, user_id: str) -> str:
        """The member's first name, or "" when it can't be told."""
        key = (organization_id, user_id)
        cached = self._seen.get(key)
        if cached is not None and cached[1] > self._clock():
            return cached[0]
        try:
            found = await self._clerk.first_name(organization_id, user_id)
        except ClerkError:
            return ""  # the failure is already logged by the client, by status only
        name = (found or "").strip()
        if len(self._seen) >= MAX_ENTRIES:
            self._seen.clear()
        self._seen[key] = (name, self._clock() + (TTL_SECONDS if name else MISSING_TTL_SECONDS))
        return name
