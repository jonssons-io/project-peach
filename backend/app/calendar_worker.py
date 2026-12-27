"""
The background workers: one keeps households' Google calendars in step with their plans (app/services/calendar_sync.py),
one sends their thaw reminders (app/services/thaw_reminders.py), one settles their stash (`PlanService.settle`), and one
sends their monthly freezer reminder (app/services/freezer_reminders.py). Each is a `CalendarWorker`.

One asyncio task in the API process. It syncs a household when a request wakes it (after the request's changes are
committed, through CalendarSyncTrigger), and sweeps every household with a calendar every five minutes and at startup,
which catches what no request woke it for: a new day, a restart, a run Google stopped, or a change from code that
doesn't wake it. Households are synced one at a time, so two runs for one household never overlap. The API runs as a
single container; a second one would only repeat writes, which the entry ids make harmless.

The stash worker (`PlanService.settle`) runs every minute over the households that may have something to settle.
The thaw reminder worker is the same, woken by the same trigger and by its own sweep, every minute because a reminder
should come at its moment, not up to five minutes after it. A second container would be harmless too: a reminder
moment is claimed with one UPDATE that only one of them wins.
The freezer reminder worker sweeps every minute too, but reads the database only on the first weekend of a month. No
request wakes it. A household's month is claimed with one INSERT that only one worker wins.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.db import after_commit, async_session_factory

logger = logging.getLogger(__name__)

SWEEP_SECONDS = 300.0
THAW_SWEEP_SECONDS = 60.0
STASH_SWEEP_SECONDS = 60.0
FREEZER_SWEEP_SECONDS = 60.0


class CalendarWorker:
    def __init__(
        self,
        sync: Callable[[str], Awaitable[None]],
        households: Callable[[], Awaitable[list[str]]],
        *,
        sweep_seconds: float = SWEEP_SECONDS,
        name: str = "calendar-sync",
    ) -> None:
        self._name = name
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
            self._task = asyncio.create_task(self._run(), name=self._name)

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
                logger.exception("%s sweep couldn't list households", self._name)
        while self._due:
            household_id = self._due.pop()
            try:
                await self._sync(household_id)
            except Exception:
                # A database error, or a bug: the next sweep tries again.
                logger.exception("%s failed | household=%s", self._name, household_id)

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
    from app.services.deps import get_clerk_client, get_google_calendar_client, plan_service_for, thaw_moments_for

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
            thaw=thaw_moments_for(session),
            plans=plan_service_for(session),
        )
        await service.sync(household_id)
        await session.commit()


async def _households_to_sync() -> list[str]:
    from app.repositories.calendar import CalendarRepository

    async with async_session_factory() as session:
        repo = CalendarRepository(session)
        return await repo.households_to_sync(await repo.today())


calendar_worker = CalendarWorker(_sync_household, _households_to_sync)


async def _remind_household(household_id: str) -> None:
    from app.services.deps import thaw_reminder_service_for

    async with async_session_factory() as session:
        service = thaw_reminder_service_for(session)
        due = await service.prepare(household_id)
        # What was claimed is committed before anything is sent, so it is sent at most once.
        await session.commit()
        await service.deliver(household_id, due)
        await session.commit()


async def _households_to_remind() -> list[str]:
    from app.repositories.thaw_reminders import ThawReminderRepository
    from app.services.thaw_reminders import STOCKHOLM

    async with async_session_factory() as session:
        repo = ThawReminderRepository(session)
        return await repo.households_to_check((await repo.now()).astimezone(STOCKHOLM).date())


thaw_worker = CalendarWorker(
    _remind_household, _households_to_remind, sweep_seconds=THAW_SWEEP_SECONDS, name="thaw-reminders"
)


async def _suggest_from_freezer(household_id: str) -> None:
    from app.services.deps import freezer_reminder_service_for

    async with async_session_factory() as session:
        service = freezer_reminder_service_for(session)
        message = await service.prepare(household_id, datetime.now(UTC))
        # The month is committed as claimed before anything is sent, so it is sent at most once.
        await session.commit()
        await service.deliver(household_id, message)
        await session.commit()


async def _households_to_suggest_to() -> list[str]:
    from app.services.deps import freezer_reminder_service_for

    # A session takes no connection until its first query, so outside the weekend this costs nothing.
    async with async_session_factory() as session:
        return await freezer_reminder_service_for(session).households_due(datetime.now(UTC))


freezer_worker = CalendarWorker(
    _suggest_from_freezer, _households_to_suggest_to, sweep_seconds=FREEZER_SWEEP_SECONDS, name="freezer-reminders"
)


async def _settle_household(household_id: str) -> None:
    from app.services.deps import plan_service_for

    async with async_session_factory() as session:
        await plan_service_for(session).settle(household_id)
        await session.commit()


async def _households_to_settle() -> list[str]:
    from app.repositories.freezer_packs import FreezerPackRepository
    from app.repositories.plans import PlanRepository
    from app.repositories.shopping import ShoppingRepository

    async with async_session_factory() as session:
        today = await PlanRepository(session).today()
        # The stash's households, and every household with an active plan or shopping lists: the lists are rebuilt at
        # the end of a settle (#76), also for a new day, which no request wakes.
        stash = await FreezerPackRepository(session).households_to_settle(today)
        return sorted({*stash, *await ShoppingRepository(session).households_to_rebuild(today)})


# The stash pass (#20) and the shopping lists' rebuild (#76): every household that may have something to settle, once a
# minute. Changes to plans settle in the request itself; recipe, ingredient and setting changes wake it through
# CalendarSyncTrigger.
stash_worker = CalendarWorker(
    _settle_household, _households_to_settle, sweep_seconds=STASH_SWEEP_SECONDS, name="stash-settle"
)


class CalendarSyncTrigger:
    """Wakes the workers for a household once the request's session commits: the calendar sync, and the thaw reminders,
    which also follow the active plan's dinners. Nothing happens if the session rolls back."""

    def __init__(
        self,
        session: AsyncSession,
        worker: CalendarWorker = calendar_worker,
        thaw: CalendarWorker = thaw_worker,
        stash: CalendarWorker = stash_worker,
    ) -> None:
        self._session = session
        self._worker = worker
        self._thaw = thaw
        self._stash = stash

    def wake(self, household_id: str) -> None:
        after_commit(self._session, lambda: self._wake_workers(household_id))

    def _wake_workers(self, household_id: str) -> None:
        self._worker.wake(household_id)
        self._thaw.wake(household_id)
        # The stash pass also rebuilds the shopping lists (#76), which follow recipes, ingredients and settings.
        self._stash.wake(household_id)
