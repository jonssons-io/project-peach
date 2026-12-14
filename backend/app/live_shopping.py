"""
Live shopping updates (#237): which phones are connected, and telling them that a household's lists changed.

`ShoppingEventHub` keeps the open WebSocket connections in memory, per household, so it assumes one API process (as the
calendar worker does). If a second process is ever added, `notify` is the one place that would also publish through
Postgres LISTEN/NOTIFY. A message carries no content: the phone reads `GET /shopping-lists` again.

`ShoppingChangesAfterCommit` is the `ShoppingChangesProtocol` the services get. `changed` is called while a request or a
worker pass is still inside its transaction, so it only remembers the household; the hub is told once the session has
committed, and never if it rolls back, or a phone would read the old lists.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import count

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

SUBPROTOCOL = "peach.v1"
TOKEN_SUBPROTOCOL_PREFIX = "bearer."

CLOSE_TOO_BIG = 1009
CLOSE_RECONNECT = 4000
CLOSE_TOO_MANY = 4008


@dataclass(frozen=True)
class LiveLimits:
    """The numbers the contract states (`openLiveShopping`). Tests use shorter ones."""

    heartbeat_seconds: float = 25
    max_age_seconds: float = 3600
    send_timeout_seconds: float = 5
    max_client_message_bytes: int = 4096
    max_per_user: int = 10
    max_per_household: int = 50


_ids = count(1)


@dataclass(eq=False)
class LiveConnection:
    """One open WebSocket. The hub sets `dirty` and `close_code` and wakes the connection's own sender task."""

    household_id: str
    user_id: str
    id: int = field(default_factory=lambda: next(_ids))
    dirty: bool = False
    close_code: int | None = None
    wake: asyncio.Event = field(default_factory=asyncio.Event)

    def changed(self) -> None:
        """Remember that the lists changed. Any number of calls before the next send give one message."""
        self.dirty = True
        self.wake.set()

    def close(self, code: int) -> None:
        if self.close_code is None:
            self.close_code = code
        self.wake.set()


class ShoppingEventHub:
    def __init__(self, limits: LiveLimits | None = None) -> None:
        self.limits = limits or LiveLimits()
        self._by_household: dict[str, list[LiveConnection]] = defaultdict(list)

    def open(self, household_id: str, user_id: str) -> LiveConnection:
        """Register a connection. The oldest ones of the same user, and of the household, give way over the limits."""
        households = self._by_household[household_id]
        for connections, limit in (
            ([c for c in households if c.user_id == user_id], self.limits.max_per_user),
            (households, self.limits.max_per_household),
        ):
            # `connections` is oldest first, because connections are appended in the order they open.
            while len(connections) >= limit:
                oldest = connections[0]
                oldest.close(CLOSE_TOO_MANY)
                households.remove(oldest)
                if connections is not households:
                    connections.remove(oldest)
        connection = LiveConnection(household_id, user_id)
        households.append(connection)
        return connection

    def release(self, connection: LiveConnection) -> None:
        households = self._by_household.get(connection.household_id)
        if households and connection in households:
            households.remove(connection)
        if households is not None and not households:
            self._by_household.pop(connection.household_id, None)

    def notify(self, household_id: str) -> None:
        """Tell the household's open connections that its lists changed. Only call it after the commit."""
        for connection in list(self._by_household.get(household_id, ())):
            connection.changed()

    def close_all(self, code: int) -> None:
        for households in list(self._by_household.values()):
            for connection in list(households):
                connection.close(code)

    def count(self, household_id: str | None = None) -> int:
        if household_id is not None:
            return len(self._by_household.get(household_id, ()))
        return sum(len(households) for households in self._by_household.values())


shopping_hub = ShoppingEventHub()

_PENDING = "live_shopping_changed"
_LISTENING = "live_shopping_listening"


class ShoppingChangesAfterCommit:
    """`ShoppingChangesProtocol` for a request's or a worker's session: notifies the hub after that session commits.

    It listens to the session itself instead of waiting for `get_db`, so the workers (which commit on their own) are
    covered as well as the requests. A rollback forgets what was remembered.
    """

    def __init__(self, session: AsyncSession, hub: ShoppingEventHub | None = None) -> None:
        self._session = session
        self._hub = hub or shopping_hub

    def changed(self, household_id: str) -> None:
        info = self._session.info
        info.setdefault(_PENDING, set()).add(household_id)
        if not info.get(_LISTENING):
            info[_LISTENING] = True
            sync_session = self._session.sync_session
            hub = self._hub

            def committed(_session) -> None:
                for household in _pop_pending(_session):
                    hub.notify(household)

            def rolled_back(_session) -> None:
                _pop_pending(_session)

            event.listen(sync_session, "after_commit", committed)
            event.listen(sync_session, "after_rollback", rolled_back)


def _pop_pending(session) -> set[str]:
    return session.info.pop(_PENDING, set())


# ── Keeping the token out of the logs ───────────────────
# The token is sent in the Sec-WebSocket-Protocol header. uvicorn's access log holds only the path and status, but the
# `websockets` library prints every request header when its logger is at DEBUG, so anything that logs a header line
# goes through this filter.
_TOKEN = re.compile(r"bearer\.[A-Za-z0-9._~+/=-]+", re.IGNORECASE)


class RedactToken(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if "bearer." in record.getMessage().lower():
            record.msg = _TOKEN.sub("bearer.[redacted]", record.getMessage())
            record.args = None
        return True


def keep_tokens_out_of_logs() -> None:
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "websockets", "websockets.server"):
        target = logging.getLogger(name)
        if not any(isinstance(f, RedactToken) for f in target.filters):
            target.addFilter(RedactToken())
    for handler in logging.getLogger().handlers:
        if not any(isinstance(f, RedactToken) for f in handler.filters):
            handler.addFilter(RedactToken())
