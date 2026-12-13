"""The calendar worker's scheduling, the trigger, and get_db's after-commit callbacks."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

import app.db as db
from app.calendar_worker import CalendarSyncTrigger, CalendarWorker


def _worker(households=(), *, failing=()) -> tuple[CalendarWorker, list[str]]:
    synced: list[str] = []

    async def sync(household_id: str) -> None:
        synced.append(household_id)
        if household_id in failing:
            raise RuntimeError("database down")

    async def listed() -> list[str]:
        return list(households)

    return CalendarWorker(sync, listed, sweep_seconds=3600), synced


async def test_a_woken_household_is_synced_once():
    worker, synced = _worker()
    worker.wake("org_1")
    worker.wake("org_1")

    await worker.run_once(sweep=False)

    assert synced == ["org_1"]


async def test_a_sweep_syncs_every_listed_household_and_one_failure_doesnt_stop_the_rest():
    worker, synced = _worker(["org_1", "org_2", "org_3"], failing={"org_2"})

    await worker.run_once(sweep=True)

    assert sorted(synced) == ["org_1", "org_2", "org_3"]


async def test_the_running_worker_sweeps_at_start_and_syncs_on_wake():
    worker, synced = _worker(["org_swept"])
    worker.start()
    try:
        for _ in range(100):
            if synced:
                break
            await asyncio.sleep(0.01)
        worker.wake("org_woken")
        for _ in range(100):
            if "org_woken" in synced:
                break
            await asyncio.sleep(0.01)
    finally:
        await worker.stop()

    assert synced == ["org_swept", "org_woken"]


def test_the_trigger_wakes_both_workers_only_after_the_commit():
    session = MagicMock()
    session.info = {}
    worker = MagicMock()
    thaw = MagicMock()

    CalendarSyncTrigger(session, worker, thaw).wake("org_1")

    worker.wake.assert_not_called()
    thaw.wake.assert_not_called()
    for callback in session.info["after_commit"]:
        callback()
    worker.wake.assert_called_once_with("org_1")
    thaw.wake.assert_called_once_with("org_1")


class _Session:
    def __init__(self) -> None:
        self.info: dict = {}
        self.commit = AsyncMock()
        self.rollback = AsyncMock()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc) -> None:
        return None


async def test_get_db_runs_the_callbacks_after_committing(monkeypatch):
    session = _Session()
    monkeypatch.setattr(db, "async_session_factory", lambda: session)
    ran: list[bool] = []

    gen = db.get_db()
    yielded = await gen.__anext__()
    db.after_commit(yielded, lambda: ran.append(session.commit.await_count == 1))
    with pytest.raises(StopAsyncIteration):
        await gen.__anext__()

    assert ran == [True]


async def test_get_db_drops_the_callbacks_when_the_request_fails(monkeypatch):
    session = _Session()
    monkeypatch.setattr(db, "async_session_factory", lambda: session)
    ran: list[bool] = []

    gen = db.get_db()
    yielded = await gen.__anext__()
    db.after_commit(yielded, lambda: ran.append(True))
    with pytest.raises(RuntimeError):
        await gen.athrow(RuntimeError("the request failed"))

    assert ran == []
    session.rollback.assert_awaited_once()
