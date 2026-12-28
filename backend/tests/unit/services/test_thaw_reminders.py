"""ThawReminderService with in-memory repositories, a fake Clerk and a fake push sender. Times are Stockholm's."""

from __future__ import annotations

import asyncio
import dataclasses
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock
from zoneinfo import ZoneInfo

import pytest

from app.generated.models import BaseUnit, FreezerMode
from app.repositories.protocols import (
    IngredientSideFields,
    MainSide,
    RecipeLineFields,
    RecipeSideFields,
    StoredIngredient,
    StoredPushSubscription,
    StoredRecipe,
)
from app.services.plans import CookingDinner
from app.services.thaw_reminders import (
    GRACE,
    STOCKHOLM,
    ThawItem,
    ThawMoments,
    ThawReminder,
    ThawReminderService,
    moment_of,
)
from app.services.web_push import PushOutcome
from tests.clerk_helpers import FakeClerk

HOUSEHOLD = "org_thaw_1"
BACON, MINCE, PEAS, TORTILLA, BROTH = (uuid.UUID(int=i) for i in range(1, 6))
WRAPS, TACOS, SIDE = (uuid.UUID(int=i) for i in range(101, 104))
PLAN = uuid.UUID(int=999)


def at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=STOCKHOLM).astimezone(UTC)


D = date(2026, 12, 20)  # a Sunday, the cooking day most tests use


def _ingredient(ingredient_id, name, *, thaw, unit=BaseUnit.G, frozen=True):
    return StoredIngredient(
        id=ingredient_id,
        name=name,
        store_category_id=uuid.UUID(int=500),
        base_unit=unit,
        fresh=False,
        can_be_frozen=frozen,
        freezer_mode=FreezerMode.LOOSE if frozen else None,
        thaw_days_ahead=thaw if frozen else None,
        is_protein=False,
        protein_family_id=None,
    )


def replace_thaw(ingredient, days):
    return dataclasses.replace(ingredient, thaw_days_ahead=days)


def _recipe(recipe_id, name, lines, *, servings=4, side=None, sides=()):
    return StoredRecipe(
        id=recipe_id,
        name=name,
        servings=servings,
        cooking_minutes=30,
        lines=tuple(RecipeLineFields(ingredient_id=i, amount=Decimal(a)) for i, a in lines),
        instructions=None,
        source_url=None,
        leftover_friendly=False,
        freezable=False,
        special_tags=(),
        main_protein_ingredient_id=None,
        emoji=None,
        favourite=False,
        is_side=side == "side",
        sides=sides,
        protein_ingredient_ids=(),
    )


def _dinner(day, recipe_id, servings=4, sides=()):
    return CookingDinner(plan_id=PLAN, day=day, recipe_id=recipe_id, servings=servings, sides=sides)


@dataclass
class FakeThawRepo:
    """ThawReminderRepositoryProtocol in memory. `now` is the clock the tests move."""

    current: datetime
    rows: dict[datetime, bool] = field(default_factory=dict)  # armed moment → sent
    prefs: dict[str, bool] = field(default_factory=dict)

    async def now(self):
        return self.current

    async def get_preference(self, user_id):
        return self.prefs.get(user_id)

    async def save_preference(self, user_id, enabled):
        self.prefs[user_id] = enabled

    async def preferences(self, user_ids):
        return {u: self.prefs[u] for u in user_ids if u in self.prefs}

    async def households_to_check(self, today):
        return [HOUSEHOLD]

    async def arm(self, household_id, moments):
        for moment in moments:
            self.rows.setdefault(moment, False)

    async def cancel_unsent_except(self, household_id, keep):
        self.rows = {m: sent for m, sent in self.rows.items() if sent or m in keep}

    async def forget_before(self, household_id, moment):
        self.rows = {m: sent for m, sent in self.rows.items() if m >= moment}

    async def unsent_between(self, household_id, since, until):
        return sorted(m for m, sent in self.rows.items() if not sent and since <= m <= until)

    async def claim(self, household_id, moment):
        if self.rows.get(moment) is False:
            self.rows[moment] = True
            return True
        return False


@dataclass
class World:
    repo: FakeThawRepo
    dinners: list[CookingDinner] = field(default_factory=list)
    ingredients: list[StoredIngredient] = field(default_factory=list)
    recipes: list[StoredRecipe] = field(default_factory=list)
    # The ingredients each day takes from the freezer. A day that isn't here takes all it needs.
    taken: dict[date, set[uuid.UUID]] = field(default_factory=dict)
    subscriptions: dict[str, list[StoredPushSubscription]] = field(default_factory=dict)
    clerk: FakeClerk = field(default_factory=FakeClerk)
    sender: MagicMock = field(default_factory=MagicMock)
    push_repo: MagicMock = field(default_factory=MagicMock)

    def _plans(self) -> MagicMock:
        def taken(household_id, dinners):
            everything = {ingredient.id for ingredient in self.ingredients}
            return {(d.plan_id, d.day): frozenset(self.taken.get(d.day, everything)) for d in dinners}

        plans = MagicMock()
        plans.cooking_dinners = AsyncMock(side_effect=lambda household_id, today: list(self.dinners))
        plans.taken_from_freezer = AsyncMock(side_effect=taken)
        return plans

    def moments(self) -> ThawMoments:
        plans = self._plans()
        recipes = MagicMock()
        recipes.list_for_household = AsyncMock(side_effect=lambda household_id: list(self.recipes))
        ingredients = MagicMock()
        ingredients.list_for_household = AsyncMock(side_effect=lambda household_id: list(self.ingredients))
        return ThawMoments(plans, recipes, ingredients)

    def service(self) -> ThawReminderService:
        plans = self._plans()
        recipes = MagicMock()
        recipes.list_for_household = AsyncMock(side_effect=lambda household_id: list(self.recipes))
        ingredients = MagicMock()
        ingredients.list_for_household = AsyncMock(side_effect=lambda household_id: list(self.ingredients))
        self.push_repo.list_by_user = AsyncMock(side_effect=lambda household_id: dict(self.subscriptions))
        self.push_repo.delete = AsyncMock()
        return ThawReminderService(self.repo, self.push_repo, plans, recipes, ingredients, self.clerk, self.sender)


def _world(now: datetime) -> World:
    world = World(repo=FakeThawRepo(current=now))
    world.ingredients = [
        _ingredient(BACON, "Bacon", thaw=1),
        _ingredient(MINCE, "Köttfärs", thaw=2),
        _ingredient(PEAS, "Ärtor", thaw=None),
        _ingredient(TORTILLA, "Tortillas", thaw=0, unit=BaseUnit.PIECES),
        _ingredient(BROTH, "Buljong", thaw=1, frozen=False),
    ]
    world.recipes = [
        _recipe(WRAPS, "Baconwraps", [(BACON, "400"), (PEAS, "100"), (BROTH, "1")]),
        _recipe(TACOS, "Tacos", [(MINCE, "500"), (TORTILLA, "8")]),
    ]
    return world


def _sub(i: int) -> StoredPushSubscription:
    return StoredPushSubscription(id=i, endpoint=f"https://fcm.googleapis.com/{i}", p256dh="k", auth="a")


# ── The moments ─────────────────────────────────────────


def test_a_moment_is_18_00_days_before_or_09_00_the_same_day_in_stockholm():
    assert moment_of(D, 1) == datetime(2026, 12, 19, 17, 0, tzinfo=UTC)  # CET is UTC+1
    assert moment_of(D, 7) == datetime(2026, 12, 13, 17, 0, tzinfo=UTC)
    assert moment_of(D, 0) == datetime(2026, 12, 20, 8, 0, tzinfo=UTC)


def test_the_moments_follow_summer_time():
    july = date(2027, 7, 10)
    assert moment_of(july, 1) == datetime(2027, 7, 9, 16, 0, tzinfo=UTC)  # CEST is UTC+2
    assert moment_of(july, 0) == datetime(2027, 7, 10, 7, 0, tzinfo=UTC)


def test_the_change_to_summer_time_sits_between_the_evening_and_the_morning():
    day = date(2027, 3, 28)  # clocks go forward at 02:00 that night
    assert moment_of(day, 1) == datetime(2027, 3, 27, 17, 0, tzinfo=UTC)
    assert moment_of(day, 0) == datetime(2027, 3, 28, 7, 0, tzinfo=UTC)
    assert moment_of(day, 1).astimezone(ZoneInfo("Europe/Stockholm")).hour == 18


# ── What is wanted, and what it says ────────────────────


async def test_each_freezable_ingredient_with_thaw_days_gets_its_moment_and_amount():
    world = _world(at(D - timedelta(days=5), 12))
    world.dinners = [_dinner(D, WRAPS, servings=6), _dinner(D + timedelta(days=1), TACOS, servings=4)]

    wanted = await world.service().wanted(HOUSEHOLD, D - timedelta(days=5))

    # 400 g for 4 servings is 600 g for 6; peas have no thaw days, broth can't be frozen. The mince for the next day
    # (2 days ahead) is due at the same moment as the bacon (1 day ahead), so it is one reminder.
    evening = D - timedelta(days=1)
    assert wanted[at(evening, 18)].items == (
        ThawItem(D, "Bacon", "g", 600),
        ThawItem(D + timedelta(days=1), "Köttfärs", "g", 500),
    )
    assert wanted[at(D + timedelta(days=1), 9)].items == (ThawItem(D + timedelta(days=1), "Tortillas", "st", 8),)
    assert len(wanted) == 2


async def test_the_amount_is_rounded_up_to_a_whole_base_unit():
    world = _world(at(D - timedelta(days=5), 12))
    world.recipes = [_recipe(WRAPS, "Baconwraps", [(BACON, "100")], servings=3)]
    world.dinners = [_dinner(D, WRAPS, servings=2)]  # 100 * 2 / 3 = 66.67

    wanted = await world.service().wanted(HOUSEHOLD, D - timedelta(days=5))

    assert wanted[at(D - timedelta(days=1), 18)].items[0].amount == 67


async def test_a_side_recipes_freezable_lines_are_thawed_for_the_dinner_too():
    world = _world(at(D - timedelta(days=5), 12))
    world.recipes.append(_recipe(SIDE, "Köttbullar", [(MINCE, "200")], servings=4, side="side"))
    side = RecipeSideFields(recipe_id=SIDE)
    world.recipes = [
        dataclasses.replace(recipe, sides=(MainSide(side),)) if recipe.id == WRAPS else recipe
        for recipe in world.recipes
    ]
    world.dinners = [_dinner(D, WRAPS, servings=8, sides=(side,))]

    wanted = await world.service().wanted(HOUSEHOLD, D - timedelta(days=5))

    assert wanted[at(D - timedelta(days=2), 18)].items == (ThawItem(D, "Köttfärs", "g", 400),)


async def test_a_plain_side_with_an_amount_is_thawed_and_one_without_is_not():
    world = _world(at(D - timedelta(days=5), 12))
    side = IngredientSideFields(ingredient_id=MINCE)
    world.dinners = [_dinner(D, WRAPS, servings=2, sides=(side,))]

    async def mince(amount):
        world.recipes = [_recipe(WRAPS, "Baconwraps", [(BACON, "100")], sides=(MainSide(side, amount=amount),))]
        wanted = await world.service().wanted(HOUSEHOLD, D - timedelta(days=5))
        return [item for reminder in wanted.values() for item in reminder.items if item.name == "Köttfärs"]

    assert await mince(Decimal(300)) == [ThawItem(D, "Köttfärs", "g", 150)]
    assert await mince(None) == []


async def test_ingredients_due_at_the_same_moment_are_one_reminder_in_the_order_of_the_days():
    world = _world(at(D - timedelta(days=5), 12))
    world.ingredients[1] = _ingredient(MINCE, "Köttfärs", thaw=2)
    # Tacos on D+1 (mince, 2 days ahead) and wraps on D (bacon, 1 day ahead) are both due the evening before D.
    world.dinners = [_dinner(D, WRAPS), _dinner(D + timedelta(days=1), TACOS)]

    wanted = await world.service().wanted(HOUSEHOLD, D - timedelta(days=5))

    reminder = wanted[at(D - timedelta(days=1), 18)]
    assert [item.name for item in reminder.items] == ["Bacon", "Köttfärs"]
    assert reminder.day == D


async def test_the_same_ingredient_for_two_cooking_days_at_one_moment_is_one_item_with_the_amounts_added():
    world = _world(at(D - timedelta(days=5), 12))
    world.ingredients[0] = _ingredient(BACON, "Bacon", thaw=1)
    world.ingredients[1] = _ingredient(MINCE, "Köttfärs", thaw=2)
    # Two dinners on the same cooking day (a recipe can be placed twice by a leftovers event): the amounts add up.
    world.dinners = [_dinner(D, WRAPS), _dinner(D, WRAPS)]

    wanted = await world.service().wanted(HOUSEHOLD, D - timedelta(days=5))

    assert wanted[at(D - timedelta(days=1), 18)].items == (ThawItem(D, "Bacon", "g", 800),)


async def test_only_what_a_day_takes_from_the_freezer_is_listed_and_counted():
    world = _world(at(D - timedelta(days=5), 12))
    world.ingredients = [replace_thaw(i, 1) for i in world.ingredients if i.can_be_frozen]
    next_day = D + timedelta(days=1)
    world.recipes = [_recipe(WRAPS, "Allt", [(BACON, "400"), (PEAS, "100"), (TORTILLA, "8")])]
    world.dinners = [_dinner(D, WRAPS), _dinner(next_day, WRAPS)]
    world.taken = {D: {BACON}, next_day: {BACON, TORTILLA}}

    wanted = await world.service().wanted(HOUSEHOLD, D)

    assert wanted[at(D - timedelta(days=1), 18)].items == (ThawItem(D, "Bacon", "g", 400),)
    assert [item.name for item in wanted[at(D, 18)].items] == ["Bacon", "Tortillas"]


async def test_two_days_at_one_moment_count_only_the_one_that_takes_the_ingredient_from_the_freezer():
    world = _world(at(D - timedelta(days=5), 12))
    world.ingredients[0] = _ingredient(BACON, "Bacon", thaw=1)
    # The mince of the next day (2 days ahead) is due with the bacon (1 day ahead); the bacon is bought.
    next_day = D + timedelta(days=1)
    world.dinners = [_dinner(D, WRAPS), _dinner(next_day, TACOS)]
    world.taken = {D: set(), next_day: {MINCE}}

    wanted = await world.service().wanted(HOUSEHOLD, D)

    [reminder] = wanted.values()
    assert reminder.items == (ThawItem(next_day, "Köttfärs", "g", 500),)
    assert reminder.day == next_day


async def test_a_moment_with_nothing_from_the_freezer_has_no_push_and_no_calendar_line():
    world = _world(at(D - timedelta(days=1), 12))
    world.dinners = [_dinner(D, WRAPS)]
    world.taken = {D: set()}
    service = world.service()

    assert await service.wanted(HOUSEHOLD, D) == {}
    assert await world.moments().calendar_lines(HOUSEHOLD, D - timedelta(days=1)) == {}
    await service.prepare(HOUSEHOLD)
    world.repo.current = at(D - timedelta(days=1), 18, 1)
    assert await service.prepare(HOUSEHOLD) == []


async def test_the_reminder_follows_the_packs_until_its_moment_and_is_never_late():
    world = _world(at(D - timedelta(days=1), 12))
    world.dinners = [_dinner(D, WRAPS)]
    moment = at(D - timedelta(days=1), 18)
    service = world.service()
    armed = []
    for taken in (set(), {BACON}, set(), {BACON}):
        world.taken = {D: taken}
        await service.prepare(HOUSEHOLD)
        armed.append(list(world.repo.rows))
    assert armed == [[], [moment], [], [moment]]

    # Gone at the moment itself: nothing is sent, and a pack that comes after it is too late.
    world.taken = {D: set()}
    world.repo.current = at(D - timedelta(days=1), 18, 1)
    assert await service.prepare(HOUSEHOLD) == []
    world.taken = {D: {BACON}}
    world.repo.current = at(D - timedelta(days=1), 18, 2)
    assert await service.prepare(HOUSEHOLD) == []


async def test_nothing_is_wanted_without_dinners_or_thaw_settings():
    world = _world(at(D - timedelta(days=5), 12))
    assert await world.service().wanted(HOUSEHOLD, D) == {}
    world.dinners = [_dinner(D, WRAPS)]
    world.ingredients = [_ingredient(BACON, "Bacon", thaw=None), _ingredient(PEAS, "Ärtor", thaw=None)]
    assert await world.service().wanted(HOUSEHOLD, D) == {}


def test_the_push_says_what_to_thaw_in_swedish_and_opens_the_cooking_day():
    one = ThawReminder(at(D, 9), (ThawItem(D, "Bacon", "g", 600),))
    two = ThawReminder(at(D, 9), (ThawItem(D, "Bacon", "g", 600), ThawItem(D, "Tortillas", "st", 8)))
    three = ThawReminder(
        at(D, 9),
        (
            ThawItem(D + timedelta(days=1), "Lax", "g", 400),
            ThawItem(D, "Bacon", "g", 600),
            ThawItem(D, "BBQ-sås", "ml", 250),
        ),
    )

    assert one.message().title == "Ta fram från frysen"
    assert one.message().body == "Kom ihåg att tina 600 g bacon"
    assert one.message().url == "/?day=2026-12-20"
    assert (one.message().ttl_seconds, one.message().urgency) == (None, "high")  # the sender's own hour, as before
    assert two.message().body == "Kom ihåg att tina 600 g bacon och 8 st tortillas"
    assert three.message().body == "Kom ihåg att tina 400 g lax, 600 g bacon och 250 ml BBQ-sås"
    assert three.message().url == "/?day=2026-12-20"  # the earliest cooking day


def test_a_long_list_shows_the_first_five_and_counts_the_rest():
    names = ["Anka", "Bacon", "Citron", "Dill", "Enbär", "Fläsk", "Gurka", "Honung"]
    listed = ThawReminder(at(D, 9), tuple(ThawItem(D, name, "g", 100) for name in names[:6]))
    cut = ThawReminder(at(D, 9), tuple(ThawItem(D, name, "g", 100) for name in names[:7]))
    many = ThawReminder(at(D, 9), tuple(ThawItem(D, name, "g", 100) for name in names))

    assert " till" not in listed.message().body
    assert listed.message().body.endswith("100 g enbär och 100 g fläsk")
    assert cut.message().body == (
        "Kom ihåg att tina 100 g anka, 100 g bacon, 100 g citron, 100 g dill, 100 g enbär och 2 till"
    )
    assert many.message().body.endswith("100 g enbär och 3 till")
    assert len(many.message().body) < 200


async def test_items_are_ordered_by_cooking_day_then_name_with_å_ä_ö_after_z():
    world = _world(at(D - timedelta(days=5), 12))
    world.ingredients = [
        _ingredient(BACON, "Ärtor", thaw=1),
        _ingredient(MINCE, "Zucchini", thaw=1),
        _ingredient(TORTILLA, "Lax", thaw=1),
        _ingredient(PEAS, "Bacon", thaw=1),
    ]
    world.recipes = [
        _recipe(WRAPS, "Dag ett", [(BACON, "1"), (MINCE, "1"), (TORTILLA, "1")]),
        _recipe(TACOS, "Dag två", [(PEAS, "1"), (TORTILLA, "1")]),
    ]
    world.dinners = [_dinner(D, WRAPS, servings=4), _dinner(D + timedelta(days=1), TACOS, servings=4)]
    world.ingredients = [replace_thaw(i, 1 if i.id != PEAS else 2) for i in world.ingredients]

    wanted = await world.service().wanted(HOUSEHOLD, D - timedelta(days=5))

    reminder = wanted[at(D - timedelta(days=1), 18)]
    assert [item.name for item in reminder.items] == ["Lax", "Zucchini", "Ärtor", "Bacon"]


# ── Arming, skipping, at most once ──────────────────────


async def test_a_moment_still_ahead_is_armed_and_sent_when_it_comes_exactly_once():
    world = _world(at(D - timedelta(days=1), 12))
    world.dinners = [_dinner(D, WRAPS)]
    service = world.service()

    assert await service.prepare(HOUSEHOLD) == []
    assert list(world.repo.rows) == [at(D - timedelta(days=1), 18)]

    world.repo.current = at(D - timedelta(days=1), 18, 1)
    first = await service.prepare(HOUSEHOLD)
    again = await service.prepare(HOUSEHOLD)
    after_restart = await world.service().prepare(HOUSEHOLD)

    assert [r.moment for r in first] == [at(D - timedelta(days=1), 18)]
    assert again == [] == after_restart


async def test_two_workers_at_the_same_time_send_a_moment_once():
    world = _world(at(D - timedelta(days=1), 12))
    world.dinners = [_dinner(D, WRAPS)]
    await world.service().prepare(HOUSEHOLD)
    world.repo.current = at(D - timedelta(days=1), 18, 1)

    results = await asyncio.gather(world.service().prepare(HOUSEHOLD), world.service().prepare(HOUSEHOLD))

    assert sorted(len(r) for r in results) == [0, 1]


async def test_a_moment_that_has_passed_when_the_plan_is_confirmed_is_never_armed_or_sent():
    world = _world(at(D - timedelta(days=1), 18, 10))  # the plan is confirmed ten minutes after 18:00
    world.dinners = [_dinner(D, WRAPS)]
    service = world.service()

    assert await service.prepare(HOUSEHOLD) == []
    world.repo.current = at(D - timedelta(days=1), 18, 15)
    assert await service.prepare(HOUSEHOLD) == []
    assert world.repo.rows == {}


async def test_the_same_day_moment_follows_the_cooking_day_and_a_dinner_today_gets_nothing_after_09_00():
    world = _world(at(D, 9, 5))
    world.dinners = [_dinner(D, TACOS)]  # tortillas, Samma dag: 09:00 has passed
    assert await world.service().prepare(HOUSEHOLD) == []

    early = _world(at(D, 8, 59))
    early.dinners = [_dinner(D, TACOS)]
    service = early.service()
    await service.prepare(HOUSEHOLD)
    early.repo.current = at(D, 9, 1)
    sent = await service.prepare(HOUSEHOLD)
    assert [r.items[0].name for r in sent] == ["Tortillas"]


async def test_a_moment_older_than_the_grace_when_the_backend_finds_it_is_skipped():
    world = _world(at(D - timedelta(days=1), 12))
    world.dinners = [_dinner(D, WRAPS)]
    service = world.service()
    await service.prepare(HOUSEHOLD)  # armed, then the backend is down

    world.repo.current = at(D - timedelta(days=1), 18) + GRACE + timedelta(minutes=1)

    assert await service.prepare(HOUSEHOLD) == []


async def test_a_moment_just_inside_the_grace_is_still_sent():
    world = _world(at(D - timedelta(days=1), 12))
    world.dinners = [_dinner(D, WRAPS)]
    service = world.service()
    await service.prepare(HOUSEHOLD)

    world.repo.current = at(D - timedelta(days=1), 18) + GRACE

    assert len(await service.prepare(HOUSEHOLD)) == 1


async def test_a_swap_moves_the_pending_reminder_and_a_deleted_plan_cancels_it():
    world = _world(at(D - timedelta(days=3), 12))
    world.dinners = [_dinner(D, WRAPS)]
    service = world.service()
    await service.prepare(HOUSEHOLD)
    assert list(world.repo.rows) == [at(D - timedelta(days=1), 18)]

    world.dinners = [_dinner(D + timedelta(days=2), WRAPS)]  # swapped to two days later
    await service.prepare(HOUSEHOLD)
    assert list(world.repo.rows) == [at(D + timedelta(days=1), 18)]

    world.dinners = []  # the plan is gone
    await service.prepare(HOUSEHOLD)
    assert world.repo.rows == {}


async def test_changing_an_ingredients_thaw_days_moves_the_reminder():
    world = _world(at(D - timedelta(days=5), 12))
    world.dinners = [_dinner(D, WRAPS)]
    service = world.service()
    await service.prepare(HOUSEHOLD)

    world.ingredients[0] = _ingredient(BACON, "Bacon", thaw=3)
    await service.prepare(HOUSEHOLD)

    assert list(world.repo.rows) == [at(D - timedelta(days=3), 18)]


async def test_the_calendar_lines_are_the_pushes_text_on_the_day_of_each_moment_morning_before_evening():
    world = _world(at(D - timedelta(days=5), 12))
    world.dinners = [_dinner(D, WRAPS, servings=6), _dinner(D + timedelta(days=1), TACOS)]

    lines = await world.moments().calendar_lines(HOUSEHOLD, D - timedelta(days=5))

    # Bacon and mince are due the evening before D; the tortillas on the morning of D + 1 ("Samma dag").
    assert lines == {
        D - timedelta(days=1): "Kom ihåg att tina 600 g bacon och 500 g köttfärs",
        D + timedelta(days=1): "Kom ihåg att tina 8 st tortillas",
    }


async def test_the_calendar_lines_are_gone_without_thaw_days_or_dinners():
    world = _world(at(D - timedelta(days=5), 12))
    world.dinners = [_dinner(D, WRAPS)]
    world.ingredients[0] = _ingredient(BACON, "Bacon", thaw=None)  # null gives no line
    assert await world.moments().calendar_lines(HOUSEHOLD, D - timedelta(days=5)) == {}

    world.dinners = []
    assert await world.moments().calendar_lines(HOUSEHOLD, D - timedelta(days=5)) == {}


async def test_a_sent_moment_is_not_sent_again_when_the_plan_changes_and_changes_back():
    world = _world(at(D - timedelta(days=1), 12))
    world.dinners = [_dinner(D, WRAPS)]
    service = world.service()
    await service.prepare(HOUSEHOLD)
    world.repo.current = at(D - timedelta(days=1), 18)
    assert len(await service.prepare(HOUSEHOLD)) == 1

    world.dinners = []
    await service.prepare(HOUSEHOLD)
    world.dinners = [_dinner(D, WRAPS)]
    world.repo.current = at(D - timedelta(days=1), 18, 5)

    assert await service.prepare(HOUSEHOLD) == []


async def test_a_reminder_whose_ingredients_are_gone_when_it_comes_is_not_sent():
    world = _world(at(D - timedelta(days=1), 12))
    world.dinners = [_dinner(D, WRAPS)]
    service = world.service()
    await service.prepare(HOUSEHOLD)
    world.dinners = []  # swapped away just before 18:00
    world.repo.current = at(D - timedelta(days=1), 18, 1)

    assert await service.prepare(HOUSEHOLD) == []


async def test_old_rows_are_forgotten_a_day_after_their_moment():
    world = _world(at(D - timedelta(days=1), 12))
    old = at(D - timedelta(days=3), 18)
    world.repo.rows = {old: True}
    await world.service().prepare(HOUSEHOLD)
    assert old not in world.repo.rows


# ── Delivery ────────────────────────────────────────────


def _reminder() -> ThawReminder:
    return ThawReminder(at(D, 9), (ThawItem(D, "Bacon", "g", 600),))


async def test_every_member_with_a_device_gets_one_push_and_the_ones_who_switched_it_off_do_not():
    world = _world(at(D, 9))
    world.subscriptions = {"user_a": [_sub(1), _sub(2)], "user_b": [_sub(3)], "user_c": [_sub(4)]}
    world.clerk.members = {(HOUSEHOLD, "user_a"), (HOUSEHOLD, "user_b"), (HOUSEHOLD, "user_c")}
    world.repo.prefs = {"user_b": False, "user_c": True}
    world.sender.send_many = AsyncMock(return_value=[PushOutcome.SENT] * 3)

    await world.service().deliver(HOUSEHOLD, [_reminder()])

    world.sender.send_many.assert_awaited_once()
    devices, message = world.sender.send_many.await_args.args
    assert [d.id for d in devices] == [1, 2, 4]  # user_b switched it off
    assert message.body == "Kom ihåg att tina 600 g bacon"
    world.push_repo.delete.assert_awaited_once_with([])


async def test_a_user_who_left_the_household_gets_nothing_and_a_clerk_outage_does_not_stop_the_push():
    world = _world(at(D, 9))
    world.subscriptions = {"user_a": [_sub(1)], "user_gone": [_sub(2)]}
    world.clerk.members = {(HOUSEHOLD, "user_a")}
    world.sender.send_many = AsyncMock(return_value=[PushOutcome.SENT])
    await world.service().deliver(HOUSEHOLD, [_reminder()])
    assert [d.id for d in world.sender.send_many.await_args.args[0]] == [1]

    world.clerk.down = True
    world.sender.send_many = AsyncMock(return_value=[PushOutcome.SENT] * 2)
    await world.service().deliver(HOUSEHOLD, [_reminder()])
    assert [d.id for d in world.sender.send_many.await_args.args[0]] == [1, 2]


async def test_subscriptions_the_push_service_reports_gone_are_deleted():
    world = _world(at(D, 9))
    world.subscriptions = {"user_a": [_sub(1), _sub(2), _sub(3)]}
    world.clerk.members = {(HOUSEHOLD, "user_a")}
    world.sender.send_many = AsyncMock(return_value=[PushOutcome.SENT, PushOutcome.GONE, PushOutcome.FAILED])

    await world.service().deliver(HOUSEHOLD, [_reminder()])

    world.push_repo.delete.assert_awaited_once_with([2])


async def test_nothing_is_sent_without_reminders_or_devices():
    world = _world(at(D, 9))
    world.sender.send_many = AsyncMock()
    await world.service().deliver(HOUSEHOLD, [])
    await world.service().deliver(HOUSEHOLD, [_reminder()])
    world.sender.send_many.assert_not_awaited()


async def test_a_slow_push_does_not_hold_up_another_reminder():
    world = _world(at(D, 9))
    world.subscriptions = {"user_a": [_sub(1)]}
    world.clerk.members = {(HOUSEHOLD, "user_a")}
    finished: list[str] = []

    async def send_many(devices, message):
        if "bacon" in message.body:
            await asyncio.sleep(0.3)
        finished.append(message.body)
        return [PushOutcome.SENT]

    world.sender.send_many = send_many
    slow = _reminder()
    quick = ThawReminder(at(D, 9), (ThawItem(D, "Lax", "g", 100),))

    await world.service().deliver(HOUSEHOLD, [slow, quick])

    assert finished == ["Kom ihåg att tina 100 g lax", "Kom ihåg att tina 600 g bacon"]


@pytest.mark.parametrize("enabled", [True, False])
async def test_the_preference_defaults_to_on_and_saves_per_user(enabled):
    from app.generated.models import ThawRemindersInput
    from app.services.household import Household
    from app.services.thaw_reminders import ThawPreferenceService

    repo = FakeThawRepo(current=at(D, 9))
    service = ThawPreferenceService(repo)
    me = Household(id=HOUSEHOLD, user_id="user_me")

    assert (await service.get(me)).enabled is True
    assert (await service.save(me, ThawRemindersInput(enabled=enabled))).enabled is enabled
    assert (await service.get(me)).enabled is enabled
    assert (await service.get(Household(id=HOUSEHOLD, user_id="user_other"))).enabled is True


def test_the_workers_service_is_built_with_every_repository_the_plan_service_needs():
    """app/calendar_worker.py builds it on its own session; a PlanService argument added later must be added there."""
    from app.services.deps import thaw_reminder_service_for

    assert isinstance(thaw_reminder_service_for(MagicMock()), ThawReminderService)
