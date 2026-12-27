"""Freezer reminders (#392) — a push once a month about an ingredient in the freezer that no recipe uses, and each
user's switch for it.

The first Saturday of the month, at a minute from 10:00 up to 16:00 Europe/Stockholm that a hash of the household and
the month gives, the household is looked at once: one of the ingredients with something left in the freezer that is in
no recipe at all is picked at random, and pushed to the members who haven't switched it off.

A run for a household (`prepare`, then `deliver`; app/calendar_worker.py) claims the month by inserting its row
(041-freezer-reminders), which only one caller can. The claim is committed before anything is sent, so a household gets
at most one push a month, whatever else runs at the same time or after a restart. A crash between the claim and the
push loses that push. The month is claimed also when there is nothing to suggest or nobody to send to, so nothing that
turns up later that weekend is sent, and the household is not looked at again.
A backend that was down at the minute finds the month unclaimed and sends late, but only from 10:00 up to 20:00 that
Saturday or Sunday: nothing is sent from 20:00 on or during the night. A month not sent by 20:00 on the Sunday is
skipped.
"""

from __future__ import annotations

import hashlib
import random
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from app.clerk import ClerkClientProtocol
from app.generated.models import FreezerReminders, FreezerRemindersInput
from app.repositories.protocols import (
    FreezerPackRepositoryProtocol,
    FreezerReminderRepositoryProtocol,
    IngredientRepositoryProtocol,
    PushSubscriptionRepositoryProtocol,
    RecipeRepositoryProtocol,
)
from app.services.household import Household
from app.services.reminder_push import ReminderPush, spoken_name
from app.services.unused import find_unused
from app.services.web_push import PushMessage, PushSenderProtocol

STOCKHOLM = ZoneInfo("Europe/Stockholm")
# The minutes a household's can be: 10:00 is the first and 15:59 the last.
OPENS = time(10, 0)
MINUTES = 6 * 60
# A late push is sent from OPENS up to this, on the Saturday and the Sunday. At 20:00 exactly nothing is sent.
CLOSES = time(20, 0)
SATURDAY = 5

# The push service may hold it for a day, and it can wait until the phone is awake anyway.
TTL_SECONDS = 24 * 60 * 60

MONTHS = (
    "januari",
    "februari",
    "mars",
    "april",
    "maj",
    "juni",
    "juli",
    "augusti",
    "september",
    "oktober",
    "november",
    "december",
)


def _first_saturday(month: date) -> date:
    return month + timedelta(days=(SATURDAY - month.weekday()) % 7)


def _utc(day: date, at: time) -> datetime:
    return datetime.combine(day, at, tzinfo=STOCKHOLM).astimezone(UTC)


def open_month(now: datetime) -> date | None:
    """The month (its first day) whose reminders can be sent at `now`: from 10:00 up to 20:00 Swedish time on its first
    Saturday and the Sunday after. None at any other time, which is how the worker knows there is nothing to do."""
    local = now.astimezone(STOCKHOLM)
    month = local.date().replace(day=1)
    weekend_day = (local.date() - _first_saturday(month)).days in (0, 1)
    return month if weekend_day and OPENS <= local.time() < CLOSES else None


def moment_of(household_id: str, month: date) -> datetime:
    """The household's minute that month, as a UTC instant. A hash that is the same in every process (not `hash()`)."""
    digest = hashlib.sha256(f"{household_id} {month:%Y-%m}".encode()).digest()
    minute = int.from_bytes(digest[:8]) % MINUTES
    return _utc(_first_saturday(month), OPENS) + timedelta(minutes=minute)


def reminder_message(
    ingredient_id: UUID, name: str, added_on: date, month: date, choice: Callable[[Sequence], object]
) -> PushMessage:
    """One of the texts, picked with `choice`. They fit any name: none says "den" or "det" about the ingredient."""
    name = spoken_name(name)
    texts = [
        (f"Vi hittade {name} i frysen", f"Men inget av era recept använder {name}. Dags att lägga till ett?"),
        (
            f"Dags för {name}?",
            f"Det finns {name} i frysen, men inte i något av era recept. Lägg till ett, så kan vi planera in middagen.",
        ),
    ]
    months_ago = (month.year - added_on.year) * 12 + month.month - added_on.month
    if months_ago > 0:
        since = MONTHS[added_on.month - 1] + (f" {added_on.year}" if months_ago >= 12 else "")
        texts.append(
            (
                f"Vad gör man med {name}?",
                f"I frysen sedan {since}, men inte med i något av era recept. Har ni någon idé?",
            )
        )
    title, body = choice(texts)
    return PushMessage(
        title=title,
        body=body,
        url=f"/freezer?ingredient={ingredient_id}",
        ttl_seconds=TTL_SECONDS,
        urgency="normal",
    )


class FreezerPreferenceService:
    """Each user's switch. No saved row means on."""

    def __init__(self, repo: FreezerReminderRepositoryProtocol) -> None:
        self._repo = repo

    async def get(self, household: Household) -> FreezerReminders:
        saved = await self._repo.get_preference(household.user_id)
        return FreezerReminders(enabled=True if saved is None else saved)

    async def save(self, household: Household, body: FreezerRemindersInput) -> FreezerReminders:
        await self._repo.save_preference(household.user_id, body.enabled)
        return FreezerReminders(enabled=body.enabled)


class FreezerReminderService:
    def __init__(
        self,
        repo: FreezerReminderRepositoryProtocol,
        push_repo: PushSubscriptionRepositoryProtocol,
        pack_repo: FreezerPackRepositoryProtocol,
        recipe_repo: RecipeRepositoryProtocol,
        ingredient_repo: IngredientRepositoryProtocol,
        clerk: ClerkClientProtocol,
        sender: PushSenderProtocol,
        *,
        choice: Callable[[Sequence], object] = random.choice,
    ) -> None:
        self._repo = repo
        self._packs = pack_repo
        self._recipes = recipe_repo
        self._ingredients = ingredient_repo
        self._reminder_push = ReminderPush("Freezer reminders", repo, push_repo, clerk, sender)
        self._choice = choice

    async def households_due(self, now: datetime) -> list[str]:
        """The households whose minute has come and whose month isn't claimed."""
        month = open_month(now)
        if month is None:
            return []
        return [h for h in await self._repo.households_left(month) if moment_of(h, month) <= now]

    async def prepare(self, household_id: str, now: datetime) -> PushMessage | None:
        """Claim the household's month if its minute has come, and work out what to send, if anything. The caller
        commits before it calls `deliver`, so what is claimed is sent at most once."""
        month = open_month(now)
        if month is None or now < moment_of(household_id, month):
            return None
        if not await self._repo.claim(household_id, month):
            return None
        return await self._suggestion(household_id, month)

    async def _suggestion(self, household_id: str, month: date) -> PushMessage | None:
        # Ingredient → the day its oldest pack with something left was added: the packs come oldest first.
        in_freezer: dict[UUID, date] = {}
        for pack in await self._packs.list_for_household(household_id):
            if pack.left > 0:
                in_freezer.setdefault(pack.ingredient_id, pack.added_on)
        if not in_freezer:
            return None
        unused = await find_unused(self._recipes, household_id)
        # No `sides` means that no recipe at all has it. One that only an unused side has counts as used here.
        candidates = [i for i in in_freezer if (why := unused.ingredient(i)) is not None and not why.sides]
        if not candidates:
            return None
        ingredient_id = self._choice(candidates)
        names = {i.id: i.name for i in await self._ingredients.list_for_household(household_id)}
        return reminder_message(ingredient_id, names[ingredient_id], in_freezer[ingredient_id], month, self._choice)

    async def deliver(self, household_id: str, message: PushMessage | None) -> None:
        await self._reminder_push.deliver(household_id, [] if message is None else [message])
