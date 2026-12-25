"""Calendar sync — makes the household's Google calendar show the active plan's dinners, from today on.

It reconciles rather than replays: each run works out the entries that should exist, compares them with the entries it
wrote before (calendar_entries), and writes, updates or deletes only what differs. There is one all-day entry for every
day of the active plan from today on, "Ingen middag" when the day has no dinner (#363), and one for each hand-added
dinner outside it. So it doesn't matter what changed the plan, or how often a run is started: confirming, discarding or
editing a plan, renaming a recipe or a new day all end the same way. Days before today are never changed.

Runs happen in the background (app/calendar_worker.py), after the change that started them has been committed, so
no request waits on Google or fails because of it. A Google or Clerk outage stops the run, and the next one carries
on where it stopped. A problem only the household can fix is stored on the calendar as its `problem`:
- `reconnect`: the writer left the household, or their Google access is gone (no token, no scopes, Google says 401).
- `calendarUnavailable`: Google refuses the calendar (deleted, or the writer can no longer add events).
While a calendar has a problem, its entries are left as they are. Saving a calendar again clears it.

The thaw line of #244's reminders ("Kom ihåg att tina 600 g bacon") is part of the description of the entry on the day
each reminder is due, "Ingen middag" included, and not written when that day has no entry. It is worked out by the same
code as the push, so a swap, a re-roll, a changed thaw setting or a deleted plan changes or removes it in the next run.

Entries in a calendar that is no longer the dinner calendar (changed, or the sync turned off) are deleted from today
on, with the Google account that wrote them. If that account no longer works, they are forgotten and stay in Google.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Protocol
from uuid import UUID

from app.clerk import ClerkClientProtocol, ClerkError
from app.google_calendar import GoogleAccessError, GoogleCalendarClientProtocol, GoogleCalendarRefused, GoogleError
from app.repositories.protocols import (
    CalendarRepositoryProtocol,
    IngredientRepositoryProtocol,
    ProteinFamilyRepositoryProtocol,
    RecipeRepositoryProtocol,
    SettingsRepositoryProtocol,
    StoredCalendarEntry,
    StoredDinnerCalendar,
)
from app.services.calendar import CalendarAccessMissing, google_token
from app.services.plans import EatenDinner, NotCookingDays
from app.services.recipes import main_protein
from app.services.thaw_reminders import ThawMoments

logger = logging.getLogger(__name__)

RECONNECT = "reconnect"
CALENDAR_UNAVAILABLE = "calendarUnavailable"

# The title of a day of the active plan that has no dinner (#363), with no emoji.
NO_DINNER_TITLE = "Ingen middag"


class _Stop(Exception):
    """Google or Clerk can't be reached: stop this run, and let the next one carry on."""


def event_id(household_id: str, day: date) -> str:
    """Our id for the household's entry on a day, the same in every calendar. Google takes ids of the base32hex
    characters a–v and 0–9, which hex digits are a part of, so a retried write never makes a second entry."""
    return hashlib.sha256(f"{household_id}/{day.isoformat()}".encode()).hexdigest()[:32]


def entry_title(emoji: str | None, recipe: str, sides: Sequence[str]) -> str:
    """The entry's title: the dinner's emoji, the recipe and its sides, as "🐷 Fläskfilé + Mos, Coleslaw" (decided on
    #82 and #337). Each name keeps its own capitalisation."""
    title = f"{recipe} + {', '.join(sides)}" if sides else recipe
    return title if emoji is None else f"{emoji} {title}"


def eaten_entry_title(emoji: str | None, dinner: EatenDinner) -> str:
    """The title of a day that cooks no main (#340): what it eats, as "🐷 Rester: Jerk Pork, Coleslaw", or "🐷 Från
    frysen: Jerk Pork" for ready-made meals. When it makes sides they end it: "🐷 Rester: Jerk Pork. Laga: Mos"."""
    eats = "Från frysen" if dinner.from_freezer else "Rester"
    title = f"{eats}: {', '.join(dinner.eats)}"
    if dinner.makes:
        title += f". Laga: {', '.join(dinner.makes)}"
    return title if emoji is None else f"{emoji} {title}"


def entry_event(*, day: date, title: str, color_id: str, link: str, thaw: str | None = None) -> dict[str, Any]:
    """The Google event for a day: all day, in the calendar's dinner colour, linking back to the day's plan.
    Transparent, so it never shows the household as busy, and with no reminders. The description is the link, with
    the day's thaw line (#246) above it, if there is one."""
    return {
        "summary": title,
        "description": link if thaw is None else f"{thaw}\n\n{link}",
        "source": {"title": "Foodie", "url": link},
        "start": {"date": day.isoformat()},
        "end": {"date": (day + timedelta(days=1)).isoformat()},
        "colorId": color_id,
        "transparency": "transparent",
        "reminders": {"useDefault": False},
        "status": "confirmed",
    }


def content_hash(event: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(event, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@dataclass(frozen=True)
class _Wanted:
    day: date
    event: dict[str, Any]
    content_hash: str


class NotCooking(Protocol):
    """The active plan's days that eat leftovers or ready-made meals, or have no dinner (PlanService)."""

    async def not_cooking_days(self, household_id: str, today: date) -> NotCookingDays: ...


class CalendarSyncService:
    def __init__(
        self,
        calendar_repo: CalendarRepositoryProtocol,
        settings_repo: SettingsRepositoryProtocol,
        recipe_repo: RecipeRepositoryProtocol,
        ingredient_repo: IngredientRepositoryProtocol,
        protein_family_repo: ProteinFamilyRepositoryProtocol,
        clerk: ClerkClientProtocol,
        google: GoogleCalendarClientProtocol,
        *,
        app_url: str,
        thaw: ThawMoments | None = None,
        plans: NotCooking | None = None,
    ) -> None:
        self._calendar = calendar_repo
        self._settings = settings_repo
        self._recipes = recipe_repo
        self._ingredients = ingredient_repo
        self._families = protein_family_repo
        self._clerk = clerk
        self._google = google
        self._app_url = app_url.rstrip("/")
        self._thaw = thaw
        self._plans = plans
        self._tokens: dict[str, str | None] = {}

    async def sync(self, household_id: str) -> None:
        """One run for the household. Never raises for Google or Clerk: an outage only stops the run early, with what
        was done so far stored."""
        self._tokens = {}
        try:
            await self._sync(household_id)
        except _Stop as stop:
            logger.warning("Calendar sync stopped | household=%s reason=%s", household_id, stop)

    async def _sync(self, household_id: str) -> None:
        today = await self._calendar.today()
        await self._calendar.forget_before(household_id, today)
        stored = await self._settings.get(household_id)
        calendar = stored.dinner_calendar if stored else None
        entries = await self._calendar.entries(household_id, today)

        working: StoredDinnerCalendar | None = None
        writer_token: str | None = None
        if calendar is not None and calendar.problem is None:
            writer_token = await self._writer_token(household_id, calendar)
            if writer_token is None:
                await self._problem(household_id, calendar, RECONNECT)
            else:
                working = calendar

        wanted = await self._wanted(household_id, today, working) if working else {}
        current_id = calendar.calendar_id if calendar else None

        # Entries elsewhere (the old calendar's, after a change or with the sync off) go, with their writer's account.
        for entry in entries:
            if entry.calendar_id != current_id:
                await self._delete_elsewhere(household_id, entry)
        if working is None or writer_token is None:
            # No calendar, or one with a problem: its entries stay as they are until it is saved again.
            return

        existing = {entry.day: entry for entry in entries if entry.calendar_id == working.calendar_id}
        try:
            for day, entry in existing.items():
                if day not in wanted:
                    await self._google.delete_event(writer_token, working.calendar_id, entry.event_id)
                    await self._calendar.forget_entry(household_id, working.calendar_id, day)
            for day, want in wanted.items():
                entry = existing.get(day)
                if entry is not None and entry.content_hash == want.content_hash:
                    continue
                eid = event_id(household_id, day)
                await self._google.put_event(writer_token, working.calendar_id, eid, want.event)
                await self._calendar.save_entry(
                    household_id,
                    StoredCalendarEntry(
                        calendar_id=working.calendar_id,
                        day=day,
                        event_id=eid,
                        written_by=working.connected_by_user_id,
                        content_hash=want.content_hash,
                    ),
                )
        except GoogleAccessError:
            await self._problem(household_id, working, RECONNECT)
        except GoogleCalendarRefused:
            await self._problem(household_id, working, CALENDAR_UNAVAILABLE)
        except GoogleError as exc:
            raise _Stop(str(exc)) from None
        logger.info("Calendar synced | household=%s entries=%d", household_id, len(wanted))

    async def _writer_token(self, household_id: str, calendar: StoredDinnerCalendar) -> str | None:
        """The writer's Google token, or None if they left the household or their Google access is gone."""
        try:
            if not await self._clerk.is_member(household_id, calendar.connected_by_user_id):
                logger.info("Calendar writer left | household=%s user=%s", household_id, calendar.connected_by_user_id)
                return None
        except ClerkError:
            raise _Stop("Clerk couldn't be reached") from None
        return await self._token(calendar.connected_by_user_id)

    async def _token(self, user_id: str) -> str | None:
        if user_id not in self._tokens:
            try:
                self._tokens[user_id] = await google_token(self._clerk, user_id)
            except CalendarAccessMissing:
                self._tokens[user_id] = None
            except ClerkError:
                raise _Stop("Clerk couldn't be reached") from None
        return self._tokens[user_id]

    async def _delete_elsewhere(self, household_id: str, entry: StoredCalendarEntry) -> None:
        token = await self._token(entry.written_by)
        if token is not None:
            try:
                await self._google.delete_event(token, entry.calendar_id, entry.event_id)
            except (GoogleAccessError, GoogleCalendarRefused):
                token = None
            except GoogleError as exc:
                raise _Stop(str(exc)) from None
        if token is None:
            logger.info(
                "Calendar entry left in Google, its writer's access is gone | household=%s day=%s",
                household_id,
                entry.day.isoformat(),
            )
        await self._calendar.forget_entry(household_id, entry.calendar_id, entry.day)

    async def _problem(self, household_id: str, calendar: StoredDinnerCalendar, problem: str) -> None:
        logger.warning("Dinner calendar problem | household=%s problem=%s", household_id, problem)
        await self._calendar.set_problem(household_id, calendar, problem)

    async def _wanted(self, household_id: str, today: date, calendar: StoredDinnerCalendar) -> dict[date, _Wanted]:
        dinners = await self._calendar.planned_dinners(household_id, today)
        others = NotCookingDays() if self._plans is None else await self._plans.not_cooking_days(household_id, today)
        emojis = await self._emojis(household_id) if dinners or others.eaten else {}
        # The line is for the whole household, whatever each member's own push switch says; it only goes on a day that
        # has an entry.
        thaw = await self._thaw.calendar_lines(household_id, today) if self._thaw and (dinners or others.eaten) else {}
        titles: dict[date, str] = {}
        for dinner in dinners:
            emoji = emojis.get(dinner.recipe_id) if dinner.recipe_id else None
            titles[dinner.day] = entry_title(emoji, dinner.recipe_name, dinner.side_names)
        # One title per day. These say what the plan shows, so they win over a dinner stored on a day that an event
        # decides.
        for eaten_dinner in others.eaten:
            emoji = emojis.get(eaten_dinner.recipe_id) if eaten_dinner.recipe_id else None
            titles[eaten_dinner.day] = eaten_entry_title(emoji, eaten_dinner)
        titles |= dict.fromkeys(others.without_dinner, NO_DINNER_TITLE)
        wanted: dict[date, _Wanted] = {}
        for day, title in sorted(titles.items()):
            link = f"{self._app_url}/?day={day.isoformat()}"
            event = entry_event(day=day, title=title, color_id=calendar.color_id, link=link, thaw=thaw.get(day))
            wanted[day] = _Wanted(day=day, event=event, content_hash=content_hash(event))
        return wanted

    async def _emojis(self, household_id: str) -> dict[UUID, str]:
        """Each recipe's emoji: its own, or its main protein's family's (the rule the recipe list shows)."""
        families = {family.id: family.emoji for family in await self._families.list_for_household(household_id)}
        family_of = {i.id: i.protein_family_id for i in await self._ingredients.list_for_household(household_id)}
        emojis: dict[UUID, str] = {}
        for recipe in await self._recipes.list_for_household(household_id):
            protein = main_protein(recipe.main_protein_ingredient_id, recipe.protein_ingredient_ids)
            family = family_of.get(protein) if protein else None
            emoji = recipe.emoji or (families.get(family) if family else None)
            if emoji:
                emojis[recipe.id] = emoji
        return emojis
