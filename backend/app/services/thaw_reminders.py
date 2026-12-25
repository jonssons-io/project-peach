"""Thaw reminders — the push that says what to take out of the freezer, and each user's switch for it.

A reminder moment is when one or more freezable ingredients of the active plan's dinners are to be taken out: 18:00
Europe/Stockholm, `thawDaysAhead` days before the cooking day (1–7), or 09:00 on the cooking day for 0 ("Samma dag").
Everything due at one moment is one push per user. The moments, their order and what each says are plain code here;
nothing is stored about the text. What is stored (025-thaw-reminders) is only which moments are armed and sent.

A run for a household (`prepare`, then `deliver`; app/calendar_worker.py) works out what the active plan wants now and
reconciles the armed moments with it:
- a moment in the future that isn't armed gets armed. A moment that is already past is never armed, so a plan confirmed
  or changed after a moment has no late reminder for it, and days before today give nothing.
- an armed moment the plan no longer wants is deleted, so a swap, a re-roll, a deleted plan or a changed thaw setting
  moves or cancels it.
- an armed moment that has come, and is at most GRACE old, is claimed: marked sent by one UPDATE that only one caller
  wins. The claim is committed before anything is sent, so a moment is sent at most once, whatever else runs at the
  same time or after a restart. A crash between the claim and the push loses that push, which is the price of "at most
  once". A moment older than GRACE (the backend was down) is skipped.
The push lists what the plan wants at that moment, as it is then. Delivery goes to each member who hasn't switched
reminders off and has a subscribed device.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from app.clerk import ClerkClientProtocol, ClerkError
from app.generated.models import BaseUnit, ThawReminders, ThawRemindersInput
from app.repositories.protocols import (
    IngredientRepositoryProtocol,
    PushSubscriptionRepositoryProtocol,
    RecipeRepositoryProtocol,
    StoredIngredient,
    ThawReminderRepositoryProtocol,
)
from app.services.household import Household
from app.services.plans import PlanService, dinner_needs
from app.services.web_push import PushMessage, PushOutcome, PushSenderProtocol

logger = logging.getLogger(__name__)

STOCKHOLM = ZoneInfo("Europe/Stockholm")
# 18:00 the evening before (or `thawDaysAhead` days before), 09:00 on the morning of the cooking day for "Samma dag".
EVENING = time(18, 0)
MORNING = time(9, 0)
# A moment that is older than this when the backend finds it is skipped, never sent late.
GRACE = timedelta(minutes=30)
# Rows are kept (sent ones, to show a moment is taken) until a day after their moment.
KEEP = timedelta(days=1)

TITLE = "Ta fram från frysen"
# Up to MAX_LISTED items are all listed; with more, the first SHOWN_WHEN_CUT are, and the rest counted ("och 3 till").
MAX_LISTED = 6
SHOWN_WHEN_CUT = 5
UNITS = {BaseUnit.G: "g", BaseUnit.ML: "ml", BaseUnit.PIECES: "st"}

# A word with two capitals in a row (BBQ-sås) keeps its capitals; other names are written in lower case, mid-sentence.
_ACRONYM = re.compile(r"[A-ZÅÄÖ]{2}")


def moment_of(day: date, thaw_days_ahead: int) -> datetime:
    """When to take out an ingredient for a dinner on `day`, as a UTC instant."""
    if thaw_days_ahead == 0:
        local = datetime.combine(day, MORNING, tzinfo=STOCKHOLM)
    else:
        local = datetime.combine(day - timedelta(days=thaw_days_ahead), EVENING, tzinfo=STOCKHOLM)
    return local.astimezone(ZoneInfo("UTC"))


def _alphabetical(name: str) -> str:
    """A sort key in Swedish order A–Ö: å, ä and ö come after z, in that order."""
    return name.casefold().translate(str.maketrans("åäö", "{|}"))


def _spoken(name: str) -> str:
    return " ".join(word if _ACRONYM.search(word) else word.lower() for word in name.split())


@dataclass(frozen=True)
class ThawItem:
    day: date
    name: str
    unit: str
    amount: int

    def text(self) -> str:
        return f"{self.amount} {self.unit} {_spoken(self.name)}"


@dataclass(frozen=True)
class ThawReminder:
    """What is to be taken out at one moment, ordered by cooking day, then by ingredient name A–Ö."""

    moment: datetime
    items: tuple[ThawItem, ...]

    @property
    def day(self) -> date:
        """The earliest cooking day among the items, which the push opens."""
        return min(item.day for item in self.items)

    def message(self) -> PushMessage:
        texts = [item.text() for item in self.items]
        if len(texts) > MAX_LISTED:
            texts = [*texts[:SHOWN_WHEN_CUT], f"{len(texts) - SHOWN_WHEN_CUT} till"]
        listed = texts[0] if len(texts) == 1 else f"{', '.join(texts[:-1])} och {texts[-1]}"
        return PushMessage(title=TITLE, body=f"Kom ihåg att tina {listed}", url=f"/?day={self.day.isoformat()}")


class ThawPreferenceService:
    """Each user's switch. No saved row means on."""

    def __init__(self, repo: ThawReminderRepositoryProtocol) -> None:
        self._repo = repo

    async def get(self, household: Household) -> ThawReminders:
        saved = await self._repo.get_preference(household.user_id)
        return ThawReminders(enabled=True if saved is None else saved)

    async def save(self, household: Household, body: ThawRemindersInput) -> ThawReminders:
        await self._repo.save_preference(household.user_id, body.enabled)
        return ThawReminders(enabled=body.enabled)


class ThawMoments:
    """What the active plan wants to take out of the freezer, and when: the one place the moments, their items and
    their amounts are worked out. The push (ThawReminderService) and the calendar line (app/services/calendar_sync.py)
    both read it, so they always agree."""

    def __init__(
        self,
        plans: PlanService,
        recipe_repo: RecipeRepositoryProtocol,
        ingredient_repo: IngredientRepositoryProtocol,
    ) -> None:
        self._plans = plans
        self._recipes = recipe_repo
        self._ingredients = ingredient_repo

    async def wanted(self, household_id: str, today: date) -> dict[datetime, ThawReminder]:
        """What the household's active plan wants reminders for, by moment, for the dinners from `today` on."""
        dinners = await self._plans.cooking_dinners(household_id, today)
        if not dinners:
            return {}
        ingredients: dict[UUID, StoredIngredient] = {
            i.id: i
            for i in await self._ingredients.list_for_household(household_id)
            if i.can_be_frozen and i.freezer_mode is not None and i.thaw_days_ahead is not None
        }
        if not ingredients:
            return {}
        modes = {ingredient_id: i.freezer_mode for ingredient_id, i in ingredients.items()}
        recipes = {recipe.id: recipe for recipe in await self._recipes.list_for_household(household_id)}
        # Moment → ingredient and cooking day → amount; dicts keep the order things first appear in.
        due: dict[datetime, dict[tuple[UUID, date], int]] = defaultdict(dict)
        for dinner in dinners:
            for need in dinner_needs(recipes, modes, dinner.recipe_id, dinner.servings, dinner.sides):
                moment = moment_of(dinner.day, ingredients[need.ingredient_id].thaw_days_ahead)
                key = (need.ingredient_id, dinner.day)
                due[moment][key] = due[moment].get(key, 0) + need.amount
        return {moment: self._reminder(moment, amounts, ingredients) for moment, amounts in due.items()}

    @staticmethod
    def _reminder(
        moment: datetime, amounts: dict[tuple[UUID, date], int], ingredients: dict[UUID, StoredIngredient]
    ) -> ThawReminder:
        # One ingredient due for several cooking days at the same moment is one item, with the amounts added and the
        # earliest of the days.
        merged: dict[UUID, tuple[date, int]] = {}
        for (ingredient_id, day), amount in amounts.items():
            first_day, total = merged.get(ingredient_id, (day, 0))
            merged[ingredient_id] = (min(first_day, day), total + amount)
        items = sorted(
            (
                ThawItem(day=day, name=ingredients[i].name, unit=UNITS[ingredients[i].base_unit], amount=total)
                for i, (day, total) in merged.items()
            ),
            key=lambda item: (item.day, _alphabetical(item.name)),
        )
        return ThawReminder(moment=moment, items=tuple(items))

    async def calendar_lines(self, household_id: str, today: date) -> dict[date, str]:
        """The thaw line for each day's calendar entry, from `today` on: the push's text for each moment that falls on
        the day (Stockholm time), the morning's before the evening's, one per line. A day with no moment has none."""
        wanted = await self.wanted(household_id, today)
        lines: dict[date, list[str]] = defaultdict(list)
        for moment in sorted(wanted):
            lines[moment.astimezone(STOCKHOLM).date()].append(wanted[moment].message().body)
        return {day: "\n".join(texts) for day, texts in lines.items()}


class ThawReminderService:
    def __init__(
        self,
        repo: ThawReminderRepositoryProtocol,
        push_repo: PushSubscriptionRepositoryProtocol,
        plans: PlanService,
        recipe_repo: RecipeRepositoryProtocol,
        ingredient_repo: IngredientRepositoryProtocol,
        clerk: ClerkClientProtocol,
        sender: PushSenderProtocol,
    ) -> None:
        self._repo = repo
        self._push = push_repo
        self._moments = ThawMoments(plans, recipe_repo, ingredient_repo)
        self._clerk = clerk
        self._sender = sender

    async def wanted(self, household_id: str, today: date) -> dict[datetime, ThawReminder]:
        """What the household's active plan wants reminders for, by moment, for the dinners from `today` on."""
        return await self._moments.wanted(household_id, today)

    async def prepare(self, household_id: str) -> list[ThawReminder]:
        """Reconcile the armed moments with the plan, and claim the ones that are due. The caller commits before it
        calls `deliver`, so what is claimed is sent at most once."""
        now = await self._repo.now()
        wanted = await self.wanted(household_id, now.astimezone(STOCKHOLM).date())
        await self._repo.arm(household_id, [moment for moment in wanted if moment > now])
        await self._repo.cancel_unsent_except(household_id, list(wanted))
        await self._repo.forget_before(household_id, now - KEEP)
        claimed: list[ThawReminder] = []
        for moment in await self._repo.unsent_between(household_id, now - GRACE, now):
            reminder = wanted.get(moment)
            if reminder is not None and await self._repo.claim(household_id, moment):
                claimed.append(reminder)
        return claimed

    async def deliver(self, household_id: str, reminders: list[ThawReminder]) -> None:
        """Push each reminder to every device of every member who hasn't switched reminders off. Devices the push
        service says are gone are deleted. The sends run at the same time, each with its own timeout, so a slow push
        service holds up no other."""
        if not reminders:
            return
        by_user = await self._push.list_by_user(household_id)
        saved = await self._repo.preferences(list(by_user))
        recipients = [user for user in by_user if saved.get(user, True) and await self._is_member(household_id, user)]
        subscriptions = [subscription for user in recipients for subscription in by_user[user]]
        if not subscriptions:
            logger.info("Thaw reminders have no devices | household=%s reminders=%d", household_id, len(reminders))
            return
        results = await asyncio.gather(
            *(self._sender.send_many(subscriptions, reminder.message()) for reminder in reminders)
        )
        gone = {
            subscription.id
            for outcomes in results
            for subscription, outcome in zip(subscriptions, outcomes, strict=True)
            if outcome is PushOutcome.GONE
        }
        await self._push.delete(sorted(gone))
        logger.info(
            "Thaw reminders sent | household=%s reminders=%d devices=%d sent=%d removed=%d failed=%d",
            household_id,
            len(reminders),
            len(subscriptions),
            sum(outcomes.count(PushOutcome.SENT) for outcomes in results),
            len(gone),
            sum(outcomes.count(PushOutcome.FAILED) for outcomes in results),
        )

    async def _is_member(self, household_id: str, user_id: str) -> bool:
        """Whether the subscribed user is still in the household. If Clerk can't say, they are: a missed reminder is
        worse than one to someone who just left."""
        try:
            return await self._clerk.is_member(household_id, user_id)
        except ClerkError:
            logger.warning("Clerk couldn't say if a thaw reminder's recipient is a member | household=%s", household_id)
            return True
