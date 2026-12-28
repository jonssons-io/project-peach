"""
Thaw reminders only for what a day takes from the freezer (#446), against the database of the local compose stack. The
household's plan, packs and events are made through the API, and the moments, which both the push and the calendar line
are written from, are worked out here with the backend's own code on that database. Every response is checked against
openapi/peach.yaml. Every test uses its own household.
"""

# ruff: noqa: F811 (the imported fixtures are used by name)
import asyncio
import os
from datetime import date, timedelta

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.services.deps import thaw_moments_for
from app.services.thaw_moments import STOCKHOLM
from tests.integration.live_api_utils import request
from tests.integration.test_big_pack_flow import _current
from tests.integration.test_events_flow import _add, _event, _from_freezer, _meal
from tests.integration.test_extra_limits_flow import Pantry
from tests.integration.test_leftover_days_flow import (  # noqa: F401 (fixtures)
    _confirm,
    _dinner,
    client,
    household,
    today,
)
from tests.integration.test_shopping_lists_flow import _settle

FOODS = {
    "Färs": ("g", "wholePack", True),
    "Bacon": ("g", "loose", False),
    "Bröd": ("pieces", "loose", False),
}


class Home(Pantry):
    """A household of 3, with every food thawed the evening before."""

    def __init__(self, client, household, today: date, **settings) -> None:
        self.org_id, headers = household
        self.today, self.first = today, today + timedelta(days=3)
        super().__init__(client, headers, FOODS, defaultServings=3, **{"alwaysMakeLeftovers": False} | settings)

    def freeze(self, name: str, size: int) -> str:
        return self._post("/api/v1/freezer-packs", {"ingredientId": self.foods[name], "size": size})["id"]

    def call(self, method: str, path: str, body: dict | None = None) -> None:
        resp = request(self.client, method, path, headers=self.headers, json=body)
        assert resp.is_success, resp.text

    def with_bread(self, recipe: str) -> None:
        """2 pieces of bread per serving, as a side that is always served."""
        stored = request(self.client, "GET", f"/api/v1/recipes/{recipe}", headers=self.headers).json()
        side = {"kind": "ingredient", "ingredientId": self.foods["Bröd"], "always": True, "amount": 2}
        body = {key: value for key, value in stored.items() if key != "id"} | {"sides": [side]}
        self.call("PUT", f"/api/v1/recipes/{recipe}", body)

    def confirmed(self, days: int) -> dict:
        return _confirm(self.client, self.headers, self.start(self.first, days))

    def packs(self, day: date) -> list[tuple[str, int, bool]]:
        """What the day in the active plan shows that it takes: the ingredient, how much, and whether it is deducted."""
        names = {ingredient: name for name, ingredient in self.foods.items()}
        packs = _dinner(_current(self.client, self.headers, "active"), day)["packs"]
        return sorted((names[pack["ingredientId"]], pack["amount"], pack["deducted"]) for pack in packs)

    def reminders(self) -> dict[date, str]:
        """The push's text for each evening with a reminder. The calendar lines say the same."""

        async def run() -> tuple[dict, dict]:
            url = os.environ["LIVE_DATABASE_URL"].replace("postgresql://", "postgresql+asyncpg://")
            engine = create_async_engine(url)
            try:
                async with async_sessionmaker(engine)() as session:
                    moments = thaw_moments_for(session)
                    return (
                        await moments.wanted(self.org_id, self.today),
                        await moments.calendar_lines(self.org_id, self.today),
                    )
            finally:
                await engine.dispose()

        wanted, lines = asyncio.run(run())
        texts = {moment.astimezone(STOCKHOLM).date(): reminder.message().body for moment, reminder in wanted.items()}
        assert texts == lines
        return texts

    def evening_before(self, day: date) -> date:
        return day - timedelta(days=1)


@pytest.fixture
def home(client, household, today) -> Home:
    return Home(client, household, today)


@pytest.mark.parametrize(
    ("food", "pack", "taken"),
    [
        pytest.param("Färs", None, None, id="whole pack, none in the freezer"),
        pytest.param("Färs", 300, 300, id="whole pack that fits"),
        pytest.param("Färs", 100, 100, id="whole pack that is too small"),
        pytest.param("Färs", 1500, None, id="whole pack that is too big and stays"),
        pytest.param("Bacon", None, None, id="loose, none in the freezer"),
        pytest.param("Bacon", 1500, 300, id="loose, a part of the pack"),
        pytest.param("Bacon", 50, 50, id="loose, only some of the need"),
    ],
)
def test_a_dinner_gets_a_reminder_only_for_what_it_takes_from_the_freezer(home, food, pack, taken):
    home.cook("Rätt", {food: 100}, None)
    if pack is not None:
        home.freeze(food, pack)

    home.confirmed(1)

    # The amount is the recipe's need, whatever the freezer has of it.
    expected = {} if taken is None else {home.evening_before(home.first): f"Kom ihåg att tina 300 g {food.lower()}"}
    assert home.packs(home.first) == ([] if taken is None else [(food, taken, True)])
    assert home.reminders() == expected
    # Settling again changes nothing: the pack is deducted already.
    _settle(home.org_id)
    assert home.packs(home.first) == ([] if taken is None else [(food, taken, True)])
    assert home.reminders() == expected


def test_only_the_ingredients_from_the_freezer_are_listed(home):
    home.cook("Rätt", {"Färs": 100, "Bacon": 20, "Bröd": 2}, "Färs")
    home.freeze("Färs", 1500)
    home.freeze("Bacon", 500)
    home.freeze("Bröd", 1)

    home.confirmed(1)

    assert home.reminders() == {home.evening_before(home.first): "Kom ihåg att tina 60 g bacon och 6 st bröd"}


def test_two_dinners_that_want_the_same_pack(home):
    home.cook("Rätt", {"Färs": 100}, "Färs")
    second = home.first + timedelta(days=1)
    _add(home.client, home.headers, _event(second, "moreServings", servings=4))
    home.freeze("Färs", 400)

    home.confirmed(2)

    # The larger need takes it, and the other dinner buys its mince.
    assert (home.packs(home.first), home.packs(second)) == ([], [("Färs", 400, True)])
    assert home.reminders() == {home.first: "Kom ihåg att tina 400 g färs"}


def test_the_reminder_follows_the_packs(home):
    home.cook("Rätt", {"Färs": 100}, "Färs")
    home.confirmed(1)
    evening = home.evening_before(home.first)
    assert home.reminders() == {}

    # It counts before the next pass has deducted it, and after.
    too_big = home.freeze("Färs", 1500)
    assert home.reminders() == {}
    pack = home.freeze("Färs", 320)
    assert home.reminders() == {evening: "Kom ihåg att tina 300 g färs"}
    _settle(home.org_id)
    assert home.packs(home.first) == [("Färs", 320, True)]
    assert home.reminders() == {evening: "Kom ihåg att tina 300 g färs"}

    home.call("DELETE", f"/api/v1/freezer-packs/{pack}")
    assert home.reminders() == {}
    # The pack that was too big is changed to one that fits.
    home.call("PUT", f"/api/v1/freezer-packs/{too_big}", {"ingredientId": home.foods["Färs"], "size": 300})
    assert home.reminders() == {evening: "Kom ihåg att tina 300 g färs"}


def test_a_draft_takes_no_reminder_from_the_confirmed_dinners(home):
    home.cook("Rätt", {"Färs": 100}, "Färs")
    home.freeze("Färs", 300)
    evening = home.evening_before(home.first)

    home.start(home.first, 1)
    assert home.reminders() == {}, "a draft gives none"
    home.confirmed(1)
    assert home.reminders() == {evening: "Kom ihåg att tina 300 g färs"}

    home.start(home.first, 1)
    assert home.reminders() == {evening: "Kom ihåg att tina 300 g färs"}


@pytest.mark.parametrize(("pack", "text"), [(None, None), (300, "Kom ihåg att tina 300 g färs"), (1500, None)])
def test_a_hand_added_dinner(home, pack, text):
    recipe = home.cook("Rätt", {"Färs": 100}, "Färs")
    if pack is not None:
        home.freeze("Färs", pack)

    home.call("PUT", f"/api/v1/plans/days/{home.first}/dinner", {"recipeId": recipe})

    assert home.reminders() == ({} if text is None else {home.evening_before(home.first): text})


@pytest.mark.parametrize(
    ("bread", "listed"),
    [
        (None, set()),
        # Each day makes the bread for itself: 6 pieces. The first day comes first.
        (6, {"cooking day"}),
        (7, {"cooking day", "leftovers day"}),
    ],
)
def test_the_sides_a_leftovers_day_makes(client, household, today, bread, listed):
    home = Home(client, household, today, alwaysMakeLeftovers=True)
    home.with_bread(home.cook("Gryta", {"Färs": 100}, "Färs", friendly=True))
    if bread is not None:
        home.freeze("Bröd", bread)
    after = home.first + timedelta(days=1)

    plan = home.confirmed(2)

    assert _dinner(plan, after)["leftoversOf"] == home.first.isoformat()
    text = "Kom ihåg att tina 6 st bröd"
    evenings = {"cooking day": home.evening_before(home.first), "leftovers day": home.first}
    assert home.reminders() == {evenings[day]: text for day in listed}
    assert {day for day, on in (("cooking day", home.first), ("leftovers day", after)) if home.packs(on)} == listed


@pytest.mark.parametrize("bread", [None, 2])
def test_the_sides_a_freezer_day_makes(home, bread):
    recipe = home.cook("Gryta", {"Färs": 100}, "Färs", friendly=True, freezable=True)
    home.with_bread(recipe)
    home.freeze("Färs", 300)
    if bread is not None:
        home.freeze("Bröd", bread)
    meal = _meal(home.client, home.headers, recipe, 3)
    _add(home.client, home.headers, _event(home.first, "needLeftovers", source=_from_freezer(meal)))

    home.confirmed(1)

    # The mince is in the box already, and its pack in the freezer is nobody's.
    expected = {} if bread is None else {home.evening_before(home.first): "Kom ihåg att tina 6 st bröd"}
    assert home.reminders() == expected
