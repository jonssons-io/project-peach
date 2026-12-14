"""The live shopping hub (#237): what is told when, and who gets it."""

from __future__ import annotations

import asyncio
import logging
import threading
import time

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.live_shopping import (
    LiveLimits,
    RedactToken,
    ShoppingChangesAfterCommit,
    ShoppingEventHub,
    keep_tokens_out_of_logs,
)
from app.routers import shopping_live


@pytest.fixture
def session():
    # Nothing here touches the database: a commit with no statements never opens a connection.
    return AsyncSession(create_async_engine("postgresql+asyncpg://nobody@localhost/none"), expire_on_commit=False)


class Recorder(ShoppingEventHub):
    def __init__(self) -> None:
        super().__init__()
        self.told: list[str] = []

    def notify(self, household_id: str) -> None:
        self.told.append(household_id)


async def test_the_hub_is_told_only_after_the_commit(session):
    hub = Recorder()
    changes = ShoppingChangesAfterCommit(session, hub)

    changes.changed("org_a")
    changes.changed("org_a")
    changes.changed("org_b")
    assert hub.told == []

    await session.commit()

    assert sorted(hub.told) == ["org_a", "org_b"]


async def test_a_rollback_tells_nobody(session):
    hub = Recorder()
    changes = ShoppingChangesAfterCommit(session, hub)

    await session.begin()
    changes.changed("org_a")
    await session.rollback()
    await session.commit()

    assert hub.told == []


async def test_a_session_that_commits_twice_tells_each_change_once(session):
    hub = Recorder()
    changes = ShoppingChangesAfterCommit(session, hub)

    changes.changed("org_a")
    await session.commit()
    await session.commit()
    changes.changed("org_a")
    await session.commit()

    assert hub.told == ["org_a", "org_a"]


def test_a_household_is_only_told_its_own_changes():
    async def scenario():
        hub = ShoppingEventHub()
        mine, other = hub.open("org_a", "user_1"), hub.open("org_b", "user_2")
        hub.notify("org_a")
        return mine.dirty, other.dirty

    assert asyncio.run(scenario()) == (True, False)


def test_a_closed_connection_is_forgotten():
    async def scenario():
        hub = ShoppingEventHub()
        connection = hub.open("org_a", "user_1")
        hub.release(connection)
        hub.release(connection)
        hub.notify("org_a")
        return hub.count(), connection.dirty

    assert asyncio.run(scenario()) == (0, False)


def test_the_limits_per_user_and_per_household_close_the_oldest():
    async def scenario():
        hub = ShoppingEventHub(LiveLimits(max_per_user=2, max_per_household=4))
        a = [hub.open("org", "user_a") for _ in range(3)]
        b = [hub.open("org", "user_b") for _ in range(2)]
        return hub, a, b

    hub, a, b = asyncio.run(scenario())

    assert a[0].close_code == 4008 and a[1].close_code is None and a[2].close_code is None
    # Four are left (two of each): user_b's second one is the fifth ever opened, over the household's 4 only if kept.
    assert hub.count("org") == 4
    assert all(connection.close_code is None for connection in b)


async def test_a_household_over_its_limit_drops_its_oldest_connection():
    hub = ShoppingEventHub(LiveLimits(max_per_user=10, max_per_household=3))
    connections = [hub.open("org", f"user_{n}") for n in range(4)]

    assert connections[0].close_code == 4008
    assert [c.close_code for c in connections[1:]] == [None, None, None]
    assert hub.count("org") == 3


async def test_notifying_never_waits_for_a_slow_client():
    hub = ShoppingEventHub()
    connection = hub.open("org", "user_1")

    started = time.perf_counter()
    for _ in range(10_000):
        hub.notify("org")

    assert time.perf_counter() - started < 1
    assert connection.dirty


class StuckSocket:
    """A client that never reads: its send never finishes."""

    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send_text(self, text: str) -> None:
        self.sent.append(text)
        await asyncio.Event().wait()

    async def close(self, code: int = 1000, reason: str = "") -> None:  # pragma: no cover
        raise AssertionError("a stuck connection is dropped, not closed politely")


async def test_a_client_that_cannot_receive_is_dropped_after_the_send_timeout():
    hub = ShoppingEventHub(LiveLimits(heartbeat_seconds=30, send_timeout_seconds=0.05))
    connection = hub.open("org", "user_1")
    socket = StuckSocket()
    sender = asyncio.create_task(shopping_live._send_loop(socket, connection, hub.limits))

    hub.notify("org")
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(sender, 2)

    assert socket.sent == [shopping_live.CHANGED]


# ── The token never reaches a log ───────────────────────
TOKEN = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyIn0.c2lnbmF0dXJlLW9mLXRoZS10b2tlbg"


def test_a_log_line_with_the_subprotocol_header_is_redacted():
    record = logging.LogRecord(
        "websockets.server", logging.DEBUG, "", 0, "< Sec-WebSocket-Protocol: %s", (f"peach.v1, bearer.{TOKEN}",), None
    )

    RedactToken().filter(record)

    assert TOKEN not in record.getMessage()
    assert "bearer.[redacted]" in record.getMessage()


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(self.format(record))


def test_a_real_server_at_debug_level_never_logs_the_token(monkeypatch, local_jwt_secret, local_org_id):
    """Runs uvicorn itself, with every logger at DEBUG, and a client that sends a real token as a subprotocol."""
    import uvicorn
    from websockets.sync.client import connect

    from app.main import app
    from app.services.household import Household
    from tests.conftest import mint_local_token

    async def ensure(organization):
        return Household(id=organization.org_id, user_id=organization.user_id)

    monkeypatch.setattr(shopping_live, "_ensure_household", ensure)
    token = mint_local_token(local_jwt_secret, "user_logged", local_org_id)
    capture = _Capture()
    names = ["", "uvicorn", "uvicorn.error", "uvicorn.access", "websockets", "websockets.server", "app"]
    saved = {name: logging.getLogger(name).level for name in names}
    keep_tokens_out_of_logs()
    for name in names:
        logging.getLogger(name).setLevel(logging.DEBUG)
    logging.getLogger().addHandler(capture)

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="debug", lifespan="off"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.time() + 10
        while not server.started and time.time() < deadline:
            time.sleep(0.05)
        port = server.servers[0].sockets[0].getsockname()[1]
        with connect(
            f"ws://127.0.0.1:{port}/api/v1/shopping-lists/live", subprotocols=["peach.v1", f"bearer.{token}"]
        ) as ws:
            assert ws.subprotocol == "peach.v1"
        with pytest.raises(Exception):  # noqa: B017,PT011 - a refused upgrade: any client error will do
            with connect(
                f"ws://127.0.0.1:{port}/api/v1/shopping-lists/live", subprotocols=["peach.v1", "bearer.bad.token.here"]
            ):
                pass
    finally:
        server.should_exit = True
        thread.join(10)
        logging.getLogger().removeHandler(capture)
        for name, level in saved.items():
            logging.getLogger(name).setLevel(level)

    text = "\n".join(capture.lines)
    assert "WebSocket" in text, "the server logged nothing, so the test proves nothing"
    assert token not in text
    assert "bad.token.here" not in text
