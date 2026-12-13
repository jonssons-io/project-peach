"""
The background worker that keeps households' Google calendars in step with their plans (app/services/calendar_sync.py).

One asyncio task in the API process. It syncs a household when a request wakes it (after the request's changes are
committed, through CalendarSyncTrigger), and sweeps every household with a calendar every five minutes and at startup,
which catches what no request woke it for: a new day, a restart, a run Google stopped, or a change from code that
doesn't wake it. Households are synced one at a time, so two runs for one household never overlap. The API runs as a
single container; a second one would only repeat writes, which the entry ids make harmless.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncSession

from app.db import after_commit, async_session_factory

logger = logging.getLogger(__name__)

SWEEP_SECONDS = 300.0


class CalendarWorker:
    def __init__(
        self,
        sync: Callable[[str], Awaitable[None]],
        households: Callable[[], Awaitable[list[str]]],
        *,
        sweep_seconds: float = SWEEP_SECONDS,
    ) -> None:
        self._sync = sync
        self._households = households
        self._sweep_seconds = sweep_seconds
        self._due: set[str] = set()
        self._event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    def wake(self, household_id: str) -> None:
        self._due.add(household_id)
        self._event.set()

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="calendar-sync")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def run_once(self, *, sweep: bool) -> None:
        """Sync every household that is due, and with `sweep`, every household with a calendar too."""
        if sweep:
            try:
                self._due.update(await self._households())
            except Exception:
                logger.exception("Calendar sweep couldn't list households")
        while self._due:
            household_id = self._due.pop()
            try:
                await self._sync(household_id)
            except Exception:
                # A database error, or a bug: the next sweep tries again.
                logger.exception("Calendar sync failed | household=%s", household_id)

    async def _run(self) -> None:
        sweep = True
        while True:
            await self.run_once(sweep=sweep)
            try:
                await asyncio.wait_for(self._event.wait(), timeout=self._sweep_seconds)
                sweep = False
            except TimeoutError:
                sweep = True
            self._event.clear()


async def _sync_household(household_id: str) -> None:
    # Imported here: the services' dependencies import this module for the trigger.
    from app.config import settings
    from app.repositories.calendar import CalendarRepository
    from app.repositories.ingredients import IngredientRepository
    from app.repositories.protein_families import ProteinFamilyRepository
    from app.repositories.recipes import RecipeRepository
    from app.repositories.settings import SettingsRepository
    from app.services.calendar_sync import CalendarSyncService
    from app.services.deps import get_clerk_client, get_google_calendar_client

    async with async_session_factory() as session:
        service = CalendarSyncService(
            CalendarRepository(session),
            SettingsRepository(session),
            RecipeRepository(session),
            IngredientRepository(session),
            ProteinFamilyRepository(session),
            get_clerk_client(),
            get_google_calendar_client(),
            app_url=settings.app_url,
        )
        await service.sync(household_id)
        await session.commit()


async def _households_to_sync() -> list[str]:
    from app.repositories.calendar import CalendarRepository

    async with async_session_factory() as session:
        repo = CalendarRepository(session)
        return await repo.households_to_sync(await repo.today())


calendar_worker = CalendarWorker(_sync_household, _households_to_sync)


class CalendarSyncTrigger:
    """Wakes the worker for a household once the request's session commits. Nothing happens if it rolls back."""

    def __init__(self, session: AsyncSession, worker: CalendarWorker = calendar_worker) -> None:
        self._session = session
        self._worker = worker

    def wake(self, household_id: str) -> None:
        after_commit(self._session, lambda: self._worker.wake(household_id))
