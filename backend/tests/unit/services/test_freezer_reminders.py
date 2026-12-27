"""FreezerReminderService (#392) with in-memory repositories, a fake Clerk and a fake push sender."""

from __future__ import annotations

import asyncio
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from zoneinfo import ZoneInfo

import pytest

from app.generated.models import FreezerRemindersInput
from app.repositories.protocols import RecipeContents, StoredFreezerPack, StoredPushSubscription
from app.services.freezer_reminders import (
    FreezerPreferenceService,
    FreezerReminderService,
    moment_of,
    open_month,
    reminder_message,
)
from app.services.household import Household
from app.services.web_push import PushOutcome
from tests.clerk_helpers import FakeClerk

STOCKHOLM = ZoneInfo("Europe/Stockholm")
HOUSEHOLD = "org_freezer_1"
ROAST, PEAS, SALMON = (uuid.UUID(int=i) for i in range(1, 4))
NAMES = {ROAST: "Högrev", PEAS: "Ärtor", SALMON: "Lax"}
JANUARY, JULY = date(2027, 1, 1), date(2027, 7, 1)  # first Saturdays 2 January (CET) and 3 July (CEST)
MONTHS = [date(2027 + i // 12, i % 12 + 1, 1) for i in range(48)]


def local(year, month, day, hour=0, minute=0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=STOCKHOLM).astimezone(UTC)


# ── When ────────────────────────────────────────────────


def test_the_minute_is_on_the_first_saturday_from_10_up_to_16_swedish_time_in_summer_and_winter():
    for month in MONTHS:
        for i in range(200):
            moment = moment_of(f"org_{i}", month).astimezone(STOCKHOLM)
            assert (moment.year, moment.month) == (month.year, month.month)
            assert moment.weekday() == 5 and 1 <= moment.day <= 7
            assert 10 <= moment.hour <= 15 and moment.second == moment.microsecond == 0


@pytest.mark.parametrize(
    ("month", "saturday"),
    [
        (date(2027, 5, 1), 1),  # the month begins on a Saturday
        (date(2027, 8, 1), 7),  # the month begins on a Sunday
        (date(2027, 1, 1), 2),
        (date(2028, 1, 1), 1),
    ],
)
def test_the_first_saturday_can_be_the_1st_and_the_7th(month, saturday):
    assert moment_of(HOUSEHOLD, month).astimezone(STOCKHOLM).day == saturday


def test_the_minute_is_the_same_in_every_process():
    # Fixed answers: a change of the hash, or one that differs between processes, would move a claimed month's minute.
    assert moment_of("org_a", JANUARY) == datetime(2027, 1, 2, 14, 18, tzinfo=UTC)
    assert moment_of("org_a", JULY) == datetime(2027, 7, 3, 10, 11, tzinfo=UTC)


def test_the_minutes_are_spread_over_households_and_months():
    def minute(household, month):
        moment = moment_of(household, month).astimezone(STOCKHOLM)
        return (moment.hour - 10) * 60 + moment.minute

    # The hash is fixed, so these counts are too: 36 000 households over 360 minutes, 100 a minute on average.
    counts = Counter(minute(f"org_{i}", JANUARY) for i in range(36_000))
    assert set(counts) == set(range(360))
    assert 50 < min(counts.values()) and max(counts.values()) < 150
    assert len({minute(HOUSEHOLD, month) for month in MONTHS}) > 24


@pytest.mark.parametrize(
    ("now", "month"),
    [
        (local(2027, 1, 2, 9, 59), None),
        (local(2027, 1, 2, 10), JANUARY),
        (local(2027, 1, 2, 19, 59), JANUARY),
        (local(2027, 1, 2, 20), None),
        (local(2027, 1, 3, 3), None),
        (local(2027, 1, 3, 9, 59), None),
        (local(2027, 1, 3, 10), JANUARY),
        (local(2027, 1, 3, 19, 59), JANUARY),
        (local(2027, 1, 3, 20), None),
        (local(2027, 1, 4, 12), None),
        (local(2027, 7, 3, 9, 59), None),
        (local(2027, 7, 3, 10), JULY),
        (local(2027, 7, 3, 20), None),
        (local(2027, 7, 4, 9, 59), None),
        (local(2027, 7, 4, 10), JULY),
        (local(2027, 7, 4, 19, 59), JULY),
        (local(2027, 7, 4, 20), None),
        (local(2027, 7, 5, 12), None),
        (local(2027, 1, 1, 12), None),  # a Friday
        (local(2027, 1, 9, 12), None),  # the second Saturday
        (local(2027, 2, 28, 12), None),
        (local(2027, 5, 1, 9, 59), None),  # the 1st is the Saturday
        (local(2027, 5, 2, 12), date(2027, 5, 1)),
        (local(2027, 8, 1, 12), None),  # the 1st is the Sunday before
        (local(2027, 8, 8, 19, 59), date(2027, 8, 1)),  # the 7th is the Saturday
        (local(2027, 8, 9, 12), None),
    ],
)
def test_a_month_is_open_from_10_up_to_20_on_its_first_saturday_and_the_sunday_after(now, month):
    assert open_month(now) == month


# ── A household ─────────────────────────────────────────


@dataclass
class FakeFreezerRepo:
    """FreezerReminderRepositoryProtocol in memory."""

    households: list[str] = field(default_factory=lambda: [HOUSEHOLD])
    claimed: set[tuple[str, date]] = field(default_factory=set)
    prefs: dict[str, bool] = field(default_factory=dict)
    lookups: int = 0

    async def get_preference(self, user_id):
        return self.prefs.get(user_id)

    async def save_preference(self, user_id, enabled):
        self.prefs[user_id] = enabled

    async def preferences(self, user_ids):
        return {u: self.prefs[u] for u in user_ids if u in self.prefs}

    async def households_left(self, month):
        self.lookups += 1
        return [h for h in self.households if (h, month) not in self.claimed]

    async def claim(self, household_id, month):
        if (household_id, month) in self.claimed:
            return False
        self.claimed.add((household_id, month))
        return True


def _pack(ingredient_id, added_on=date(2026, 7, 14), *, size=500, taken=0) -> StoredFreezerPack:
    return StoredFreezerPack(ingredient_id=ingredient_id, size=size, id=uuid.uuid4(), added_on=added_on, taken=taken)


def _recipe(*ingredients, is_side=False) -> RecipeContents:
    return RecipeContents(
        id=uuid.uuid4(),
        name="Recept",
        is_side=is_side,
        ingredient_ids=frozenset(ingredients),
        side_recipe_ids=frozenset(),
    )


class Choice:
    """Stands in for random.choice: records what it could pick from, and picks the item at `index`."""

    def __init__(self, index: int = 0) -> None:
        self.index = index
        self.offered: list[list] = []

    def __call__(self, options):
        self.offered.append(list(options))
        return options[min(self.index, len(options) - 1)]


@dataclass
class World:
    repo: FakeFreezerRepo = field(default_factory=FakeFreezerRepo)
    packs: list[StoredFreezerPack] = field(default_factory=lambda: [_pack(ROAST)])
    recipes: list[RecipeContents] = field(default_factory=list)
    subscriptions: dict[str, list[StoredPushSubscription]] = field(default_factory=dict)
    clerk: FakeClerk = field(default_factory=FakeClerk)
    choice: Choice = field(default_factory=Choice)
    sender: MagicMock = field(default_factory=MagicMock)
    push_repo: MagicMock = field(default_factory=MagicMock)

    def service(self) -> FreezerReminderService:
        packs, recipes, ingredients = MagicMock(), MagicMock(), MagicMock()
        packs.list_for_household = AsyncMock(side_effect=lambda household_id: list(self.packs))
        recipes.list_contents = AsyncMock(side_effect=lambda household_id: list(self.recipes))
        named = []
        for ingredient_id, name in NAMES.items():
            ingredient = MagicMock(id=ingredient_id)
            ingredient.name = name
            named.append(ingredient)
        ingredients.list_for_household = AsyncMock(return_value=named)
        self.push_repo.list_by_user = AsyncMock(side_effect=lambda household_id: dict(self.subscriptions))
        self.push_repo.delete = AsyncMock()
        return FreezerReminderService(
            self.repo, self.push_repo, packs, recipes, ingredients, self.clerk, self.sender, choice=self.choice
        )

    async def candidates(self) -> list[uuid.UUID]:
        """The ingredients it picks among."""
        self.repo.claimed.clear()
        self.choice.offered.clear()
        await self.service().prepare(HOUSEHOLD, moment_of(HOUSEHOLD, JANUARY))
        return self.choice.offered[0] if self.choice.offered else []


async def test_it_is_sent_from_its_minute_once_a_month():
    world = World()
    moment = moment_of(HOUSEHOLD, JANUARY)
    service = world.service()

    assert await service.prepare(HOUSEHOLD, moment - timedelta(seconds=1)) is None
    assert world.repo.claimed == set()
    message = await service.prepare(HOUSEHOLD, moment)
    assert message.url == f"/freezer?ingredient={ROAST}"
    assert (message.ttl_seconds, message.urgency) == (86400, "normal")
    assert await service.prepare(HOUSEHOLD, moment + timedelta(minutes=1)) is None
    assert await world.service().prepare(HOUSEHOLD, local(2027, 1, 3, 12)) is None  # after a restart
    assert await service.prepare(HOUSEHOLD, moment_of(HOUSEHOLD, date(2027, 2, 1))) is not None  # repeats are allowed


async def test_two_workers_at_once_send_it_once():
    world = World()
    moment = moment_of(HOUSEHOLD, JANUARY)

    results = await asyncio.gather(*(world.service().prepare(HOUSEHOLD, moment) for _ in range(2)))

    assert [r is None for r in results].count(False) == 1


@pytest.mark.parametrize(("month", "sunday"), [(JANUARY, (2027, 1, 3)), (JULY, (2027, 7, 4))])
async def test_it_is_sent_late_until_20_on_the_sunday_and_not_after(month, sunday):
    last = local(*sunday, 19, 59) + timedelta(seconds=59)

    assert await World().service().prepare(HOUSEHOLD, last) is not None
    late = World()
    assert await late.service().prepare(HOUSEHOLD, last + timedelta(seconds=1)) is None
    assert late.repo.claimed == set()


async def test_a_backend_that_was_down_since_friday_never_sends_at_night():
    households = [f"org_{i}" for i in range(20)]

    async def sent_at(*hours: datetime) -> dict[str, datetime]:
        """When each household's push goes out, for a backend that sweeps at these times only."""
        world, sent = World(repo=FakeFreezerRepo(households=households)), {}
        for now in hours:
            for household in await world.service().households_due(now):
                assert await world.service().prepare(household, now) is not None
                sent[household] = now
        return sent

    # Up again at 21:00 on the Saturday: nothing that night, and everyone at 10:00 on the Sunday.
    night = [local(2027, 1, 2, 21), local(2027, 1, 3, 3), local(2027, 1, 3, 9, 59)]
    morning = local(2027, 1, 3, 10)
    assert await sent_at(*night, morning, local(2027, 1, 3, 10, 1)) == dict.fromkeys(households, morning)
    # Up again at 18:00 on the Saturday: everyone at once, since every minute has passed.
    evening = local(2027, 1, 2, 18)
    assert await sent_at(evening, morning) == dict.fromkeys(households, evening)
    # Up again at 20:00 on the Sunday: the month is skipped.
    assert await sent_at(local(2027, 1, 3, 20), local(2027, 1, 4, 10), local(2027, 1, 9, 12)) == {}


async def test_the_sweep_finds_who_is_due_and_asks_nothing_outside_the_weekend():
    world = World()
    world.repo.households = [f"org_{i}" for i in range(50)]
    service = world.service()
    for now in (local(2027, 1, 2, 9, 59), local(2027, 1, 3, 3), local(2027, 1, 4, 12), local(2027, 1, 20, 12)):
        assert await service.households_due(now) == []
    assert world.repo.lookups == 0

    noon = local(2027, 1, 2, 12)
    due = await service.households_due(noon)
    assert due == [h for h in world.repo.households if moment_of(h, JANUARY) <= noon]
    assert 0 < len(due) < 50
    assert await service.households_due(local(2027, 1, 2, 16)) == world.repo.households

    for household in world.repo.households:
        await service.prepare(household, local(2027, 1, 2, 16))
    assert await service.households_due(local(2027, 1, 3, 12)) == []


# ── What ────────────────────────────────────────────────


async def test_only_ingredients_in_no_recipe_at_all_are_picked_among():
    world = World(packs=[_pack(ROAST), _pack(PEAS), _pack(SALMON)])
    assert await world.candidates() == [ROAST, PEAS, SALMON]

    world.recipes = [_recipe(PEAS)]
    assert await world.candidates() == [ROAST, SALMON]
    # A side that no main has still counts as a recipe that uses it.
    world.recipes = [_recipe(PEAS), _recipe(SALMON, is_side=True)]
    assert await world.candidates() == [ROAST]


async def test_a_pack_the_plan_holds_all_of_is_not_in_the_freezer():
    world = World(packs=[_pack(ROAST, taken=500), _pack(PEAS, taken=499), _pack(SALMON, taken=500), _pack(SALMON)])

    assert await world.candidates() == [PEAS, SALMON]


async def test_an_ingredient_with_several_packs_is_as_likely_as_one_with_a_single_pack():
    world = World(packs=[_pack(ROAST), _pack(ROAST), _pack(ROAST), _pack(PEAS)])

    assert await world.candidates() == [ROAST, PEAS]


@pytest.mark.parametrize("packs", [[], [_pack(ROAST, taken=500)], [_pack(PEAS)]])
async def test_with_nothing_to_suggest_nothing_is_sent_that_month_also_if_something_turns_up_later(packs):
    world = World(packs=packs, recipes=[_recipe(PEAS)])
    moment = moment_of(HOUSEHOLD, JANUARY)
    service = world.service()

    assert await service.prepare(HOUSEHOLD, moment) is None
    assert await service.households_due(moment) == []
    world.packs = [_pack(ROAST)]
    assert await service.prepare(HOUSEHOLD, local(2027, 1, 3, 12)) is None


async def test_the_month_is_that_of_the_oldest_pack_with_something_left():
    world = World(
        packs=[
            _pack(ROAST, date(2026, 5, 2), taken=500),
            _pack(ROAST, date(2026, 9, 30)),
            _pack(ROAST, date(2026, 11, 1)),
        ],
        choice=Choice(index=2),
    )

    message = await world.service().prepare(HOUSEHOLD, moment_of(HOUSEHOLD, JANUARY))

    assert "sedan september," in message.body


# ── The text ────────────────────────────────────────────


def _texts(name: str, added_on: date, month: date = JANUARY) -> list[tuple[str, str]]:
    choice = Choice()
    reminder_message(ROAST, name, added_on, month, choice)
    return choice.offered[0]


def test_the_texts():
    assert _texts("Högrev", date(2026, 7, 14)) == [
        ("Vi hittade högrev i frysen", "Men inget av era recept använder högrev. Dags att lägga till ett?"),
        (
            "Dags för högrev?",
            "Det finns högrev i frysen, men inte i något av era recept. Lägg till ett, så kan vi planera in middagen.",
        ),
        ("Vad gör man med högrev?", "I frysen sedan juli, men inte med i något av era recept. Har ni någon idé?"),
    ]


def test_the_name_is_written_as_in_thaw_reminders():
    assert _texts("BBQ-sås Extra", JANUARY)[0][0] == "Vi hittade BBQ-sås extra i frysen"
    assert _texts("{0} Ärtor", JANUARY)[0][0] == "Vi hittade {0} ärtor i frysen"


@pytest.mark.parametrize(
    ("added_on", "since"),
    [
        (date(2027, 1, 1), None),  # the same month
        (date(2026, 12, 31), "sedan december,"),
        (date(2026, 2, 1), "sedan februari,"),
        (date(2026, 1, 31), "sedan januari 2026,"),
        (date(2024, 10, 3), "sedan oktober 2024,"),
    ],
)
def test_the_month_has_a_year_after_twelve_months_and_is_left_out_the_first_month(added_on, since):
    texts = _texts("Lax", added_on)

    assert len(texts) == (2 if since is None else 3)
    if since is not None:
        assert since in texts[2][1]


# ── Delivery ────────────────────────────────────────────


def _sub(i: int) -> StoredPushSubscription:
    return StoredPushSubscription(id=i, endpoint=f"https://fcm.googleapis.com/{i}", p256dh="k", auth="a")


async def test_every_member_with_the_setting_on_gets_the_same_push_and_a_gone_device_is_deleted():
    world = World()
    world.subscriptions = {"user_a": [_sub(1), _sub(2)], "user_off": [_sub(3)], "user_on": [_sub(4)], "left": [_sub(5)]}
    world.clerk.members = {(HOUSEHOLD, user) for user in ("user_a", "user_off", "user_on")}
    world.repo.prefs = {"user_off": False, "user_on": True}
    world.sender.send_many = AsyncMock(return_value=[PushOutcome.SENT, PushOutcome.GONE, PushOutcome.FAILED])
    service = world.service()
    message = await service.prepare(HOUSEHOLD, moment_of(HOUSEHOLD, JANUARY))

    await service.deliver(HOUSEHOLD, message)

    world.sender.send_many.assert_awaited_once()
    devices, sent = world.sender.send_many.await_args.args
    assert [d.id for d in devices] == [1, 2, 4] and sent == message
    world.push_repo.delete.assert_awaited_once_with([2])


@pytest.mark.parametrize("subscriptions", [{}, {"user_off": [_sub(1)]}])
async def test_a_household_with_nobody_to_send_to_is_done_for_the_month_without_errors(subscriptions):
    world = World(subscriptions=subscriptions)
    world.clerk.members = {(HOUSEHOLD, "user_off")}
    world.repo.prefs = {"user_off": False}
    world.sender.send_many = AsyncMock()
    service = world.service()
    moment = moment_of(HOUSEHOLD, JANUARY)

    await service.deliver(HOUSEHOLD, await service.prepare(HOUSEHOLD, moment))
    await service.deliver(HOUSEHOLD, None)

    world.sender.send_many.assert_not_awaited()
    assert await service.households_due(moment) == []


@pytest.mark.parametrize("enabled", [True, False])
async def test_the_preference_defaults_to_on_and_saves_per_user(enabled):
    service = FreezerPreferenceService(FakeFreezerRepo())
    me = Household(id=HOUSEHOLD, user_id="user_me")

    assert (await service.get(me)).enabled is True
    assert (await service.save(me, FreezerRemindersInput(enabled=enabled))).enabled is enabled
    assert (await service.get(me)).enabled is enabled
    assert (await service.get(Household(id=HOUSEHOLD, user_id="user_other"))).enabled is True


def test_the_workers_service_is_built():
    from app.services.deps import freezer_reminder_service_for

    assert isinstance(freezer_reminder_service_for(MagicMock()), FreezerReminderService)
