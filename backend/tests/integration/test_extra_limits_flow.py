"""
Which pack can change a dinner's extra, and how much (#428, #442), against the database of the local compose stack: only
the main protein's, a leftovers day always has its standard servings, and at most one extra dinner goes to the freezer.
The table of #442 and the cases of #428 wherever a dinner is placed, and whole four-week plans from proposal to
shopping lists. Every response is checked against openapi/peach.yaml. Every test uses its own household.
"""

# ruff: noqa: F811 (the imported fixtures are used by name)
from collections import Counter
from datetime import date, timedelta
from fractions import Fraction
from random import Random

import pytest

from tests.integration.live_api_utils import request
from tests.integration.test_big_pack_flow import _candidates, _current, _freezer
from tests.integration.test_events_flow import _add, _event, _list
from tests.integration.test_leftover_days_flow import (  # noqa: F401 (fixtures)
    Kitchen,
    _boxes,
    _confirm,
    _dinner,
    _extra,
    _put_dinner,
    client,
    household,
    today,
)
from tests.integration.test_plans_flow import _put_settings, _query
from tests.integration.test_shopping_lists_flow import _amounts, _lists, _settle


class Pantry(Kitchen):
    """A kitchen with any ingredients: `foods` has each one's unit, freezer mode (None: can't be frozen) and whether it
    is a protein. A recipe is for 1 serving, so its lines are what one serving needs."""

    def __init__(self, client, headers, foods: dict[str, tuple[str, str | None, bool]], **settings) -> None:
        self.client, self.headers, self.recipes = client, headers, {}
        self.category = self._post("/api/v1/store-categories", {"name": "Allt"})["id"]
        self.family = self._post("/api/v1/protein-families", {"name": "Protein", "emoji": "🐷"})["id"]
        self.foods = {name: self._food(name, *food) for name, food in foods.items()}
        self.per_serving: dict[str, dict[str, int]] = {}
        _put_settings(client, headers, proteinGapDays=0, proteinFamilyGapDays=0, recipeGapDays=0, **settings)

    def _food(self, name: str, unit: str, mode: str | None, protein: bool) -> str:
        body = {
            "name": name,
            "storeCategoryId": self.category,
            "baseUnit": unit,
            "fresh": False,
            "canBeFrozen": mode is not None,
            "freezerMode": mode,
            "thawDaysAhead": None if mode is None else 1,
            "isProtein": protein,
            "proteinFamilyId": self.family if protein else None,
        }
        return self._post("/api/v1/ingredients", body)["id"]

    def cook(
        self, name: str, lines: dict[str, int], main: str | None, *, friendly=False, freezable=False, minutes=30
    ) -> str:
        body = {
            "name": name,
            "servings": 1,
            "cookingMinutes": minutes,
            "lines": [{"ingredientId": self.foods[food], "amount": amount} for food, amount in lines.items()],
            "instructions": None,
            "sourceUrl": None,
            "leftoverFriendly": friendly,
            "freezable": freezable,
            "specialTags": [],
            "mainProteinIngredientId": None if main is None else self.foods[main],
            "emoji": None,
            "isSide": False,
            "sides": [],
        }
        self.recipes[name] = self._post("/api/v1/recipes", body)["id"]
        self.per_serving[self.recipes[name]] = lines
        return self.recipes[name]

    def freeze(self, name: str, size: int) -> None:
        self._post("/api/v1/freezer-packs", {"ingredientId": self.foods[name], "size": size})


def _to_buy(client, headers) -> Counter:
    amounts: Counter = Counter()
    for shopping_list in _lists(client, headers):
        amounts.update({name: amount or 0 for name, amount in _amounts(shopping_list).items()})
    return Counter({name: amount for name, amount in amounts.items() if amount})


PLACED = ["plan", "again", "reroll", "by hand"]


def _place(client, headers, plan: dict, how: str, day: date, cook) -> dict:
    """The dinner of `cook()` on `day` of a draft that has another recipe there, placed in one of the ways."""
    if how == "plan":
        return plan
    other = cook()
    if how == "again":
        # The dinner takes too long now, so the day and its leftovers day are proposed again together.
        _add(client, headers, _event(day, "limitedTime", maxMinutes=15))
        placed = _current(client, headers, "draft")
    else:
        if how == "reroll":
            resp = request(client, "POST", f"/api/v1/plans/{plan['id']}/days/{day}/reroll", headers=headers)
        else:
            resp = _put_dinner(client, headers, plan, day, other)
        assert resp.status_code == 200, resp.text
        placed = resp.json()
    assert _dinner(placed, day)["recipeId"] == other
    return placed


# The table of #442: `alwaysMakeLeftovers`, the days in the plan (2: a free day), the servings the pack is for, whether
# the recipe can be frozen, where the extra goes, its servings and those of them in the freezer, and whether the pack is
# taken.
TABLE = [
    pytest.param(True, 2, 4, False, "day", 3, 0, True, id="day, pack for 4"),
    pytest.param(True, 2, 7, False, "day", 3, 0, True, id="day, pack for 7"),
    pytest.param(True, 2, 9, False, "day", 3, 0, False, id="day, pack for 9, not freezable"),
    pytest.param(True, 2, 150, False, "day", 3, 0, False, id="day, pack for 150"),
    pytest.param(False, 2, 6, True, "day", 3, 0, True, id="none, free day, pack for 6"),
    pytest.param(False, 1, 6, True, "freezer", 3, 3, True, id="none, no free day, pack for 6"),
    pytest.param(False, 1, 6, False, "none", 0, 0, False, id="none, no free day, pack for 6, not freezable"),
    pytest.param(False, 2, 5, True, "freezer", 2, 2, True, id="none, free day, pack for 5"),
    pytest.param(False, 2, 5, False, "none", 0, 0, False, id="none, free day, pack for 5, not freezable"),
    pytest.param(False, 2, 8, True, "day", 5, 2, True, id="none, free day, pack for 8"),
    pytest.param(False, 2, 9, True, "day", 6, 3, True, id="none, free day, pack for 9"),
    pytest.param(False, 2, 10, True, "day", 6, 3, True, id="none, free day, pack for 10"),
    pytest.param(False, 2, 12, True, "none", 0, 0, False, id="none, free day, pack for 12"),
    pytest.param(False, 2, 9, False, "none", 0, 0, False, id="none, free day, pack for 9, not freezable"),
    pytest.param(False, 1, 9, True, "none", 0, 0, False, id="none, no free day, pack for 9"),
    # Seven is within the tolerance of six.
    pytest.param(False, 2, 7, True, "day", 3, 0, True, id="none, free day, pack for 7"),
    pytest.param(False, 1, 7, True, "freezer", 3, 3, True, id="none, no free day, pack for 7"),
    pytest.param(True, 1, 150, True, "freezer", 3, 3, False, id="freezer, pack for 150"),
    pytest.param(True, 1, 4, True, "freezer", 1, 1, True, id="freezer, pack for 4"),
]


# Once a plan is made, a day after that isn't the dinner's leftovers day has a dinner of its own, so it isn't free.
ROWS = [
    pytest.param(how, *row.values, id=f"{row.id}, {how}")
    for row in TABLE
    for how in PLACED
    if how == "plan" or row.values[1] == 1 or row.values[4] == "day"
]


@pytest.mark.parametrize(("how", "always", "days", "size", "freezable", "use", "servings", "box", "taken"), ROWS)
def test_what_the_main_proteins_pack_does_with_the_extra(
    client, household, today, how, always, days, size, freezable, use, servings, box, taken
):
    _, headers = household
    foods = {"Färs": ("g", "wholePack", True)}
    kitchen = Pantry(client, headers, foods, alwaysMakeLeftovers=always, defaultServings=3)
    day, after = today + timedelta(days=3), today + timedelta(days=4)
    kitchen.freeze("Färs", 100 * size)

    kitchen.cook("Första", {"Färs": 100}, "Färs", friendly=True, freezable=freezable)

    def cook() -> str:
        return kitchen.cook("Andra", {"Färs": 100}, "Färs", friendly=True, freezable=freezable, minutes=10)

    plan = _place(client, headers, kitchen.start(day, days), how, day, cook)

    def check(plan: dict, deducted: bool) -> None:
        dinner = _dinner(plan, day)
        date_of = after.isoformat() if use == "day" else None
        assert dinner["extra"] == {
            "use": use,
            "servings": servings,
            "freezerServings": box,
            "date": date_of,
        }
        assert dinner["servings"] == 3 + servings
        # The day after may take the pack that this one leaves.
        assert [pack["amount"] for pack in dinner["packs"]] == ([100 * size] if taken else [])
        assert all(pack["deducted"] is deducted for pack in dinner["packs"])
        if use == "day":
            eater = _dinner(plan, after)
            assert (eater["servings"], eater["leftoversOf"]) == (3, day.isoformat())
        if days == 1 or use == "day":
            boxes = [(meal["servings"], meal["plannedFrom"]) for meal in _boxes(client, headers)]
            assert boxes == ([(box, day.isoformat())] if box else [])

    check(plan, False)
    candidate = _candidates(client, headers, plan, day)[_dinner(plan, day)["recipeId"]]
    assert [pack["amount"] for pack in candidate["packs"]] == ([100 * size] if taken else [])
    active = _confirm(client, headers, plan)
    check(active, True)
    _settle(household[0])
    check(_current(client, headers, "active"), True)
    if days == 1 or use == "day":
        need = 100 * (3 + servings)
        assert _to_buy(client, headers)["Färs"] == (max(0, need - 100 * size) if taken else need)
        assert _freezer(client, headers) == ([] if taken else [(100 * size, 0)])


# Who else could decide: the protein's unit, mode and need for one serving, whether it is the recipe's main protein, and
# the other ingredient's unit, need and pack.
MINOR = [
    pytest.param(("g", "wholePack", True), 133, ("g", 3, 500), id="no pack of the main protein"),
    pytest.param(("g", "loose", True), 133, ("g", 3, 500), id="loose"),
    pytest.param(("g", None, True), 133, ("g", 3, 500), id="can't be frozen"),
    pytest.param(("g", "wholePack", False), 133, ("g", 3, 500), id="no main protein"),
    pytest.param(("pieces", "wholePack", True), 1, ("ml", 66, 5000), id="a larger number in another unit"),
]


@pytest.mark.parametrize(("how", "always"), [("plan", False), *[(how, True) for how in PLACED]])
@pytest.mark.parametrize(("protein", "need", "other"), MINOR)
def test_a_pack_of_another_ingredient_never_changes_the_extra(
    client, household, today, protein, need, other, always, how
):
    _, headers = household
    unit, each, size = other
    foods = {"Protein": protein, "Smör": (unit, "wholePack", False)}
    kitchen = Pantry(client, headers, foods, alwaysMakeLeftovers=always, defaultServings=3)
    kitchen.freeze("Smör", size)
    day = today + timedelta(days=3)
    main = "Protein" if protein[2] else None

    lines = {"Protein": need, "Smör": each}
    kitchen.cook("Första", lines, main, friendly=True)
    plan = _place(
        client,
        headers,
        kitchen.start(day, 2),
        how,
        day,
        lambda: kitchen.cook("Andra", lines, main, friendly=True, minutes=10),
    )

    dinner = _dinner(plan, day)
    # As proposed: a leftovers day with the setting on, and nothing without it.
    assert (dinner["servings"], dinner["extra"]["use"]) == ((6, "day") if always else (3, "none"))
    assert dinner["packs"] == []
    assert _candidates(client, headers, plan, day)[dinner["recipeId"]]["packs"] == []
    _confirm(client, headers, plan)
    assert _freezer(client, headers) == [(size, 0)]
    assert _to_buy(client, headers) == {"Protein": 6 * need, "Smör": 6 * each}


def test_the_days_after_the_main_proteins_last_pack_stay_as_proposed(client, household, today):
    _, headers = household
    foods = {"Färs": ("g", "wholePack", True), "Smör": ("g", "wholePack", False)}
    kitchen = Pantry(client, headers, foods, alwaysMakeLeftovers=False, defaultServings=3)
    kitchen.cook("Köttfärssås", {"Färs": 133, "Smör": 3}, "Färs", friendly=True)
    kitchen.freeze("Färs", 400)
    kitchen.freeze("Smör", 500)
    days = [today + timedelta(days=offset) for offset in range(3, 7)]

    plan = kitchen.start(days[0], 4)

    for shown in (plan, _confirm(client, headers, plan)):
        assert [_dinner(shown, day)["servings"] for day in days] == [3, 3, 3, 3]
    assert _freezer(client, headers) == [(500, 0)]


def test_a_leftovers_day_with_more_servings_keeps_them_whatever_the_pack(client, household, today):
    _, headers = household
    foods = {"Färs": ("g", "wholePack", True)}
    kitchen = Pantry(client, headers, foods, alwaysMakeLeftovers=True, defaultServings=3)
    kitchen.cook("Gryta", {"Färs": 100}, "Färs", friendly=True)
    kitchen.freeze("Färs", 15000)
    day, after = today + timedelta(days=3), today + timedelta(days=4)
    kitchen.start(day, 2)

    _add(client, headers, _event(after, "moreServings", servings=5))

    plan = _current(client, headers, "draft")
    assert (_dinner(plan, day)["servings"], _dinner(plan, after)["servings"]) == (8, 5)
    # The day without cooking that eats from the dinner gets its own servings too.
    _add(client, headers, _event(after, "noCooking"))
    plan = _put_dinner(client, headers, plan, day, kitchen.cook("Andra", {"Färs": 100}, "Färs", friendly=True)).json()
    assert _dinner(plan, day)["extra"] == {"use": "day", "servings": 5, "freezerServings": 0, "date": after.isoformat()}
    assert (_dinner(plan, day)["servings"], _dinner(plan, day)["packs"]) == (8, [])


def test_a_dinner_planned_before_the_limits_keeps_its_servings_until_it_is_placed_again(client, household, today):
    org_id, headers = household
    foods = {"Färs": ("g", "wholePack", True), "Smör": ("g", "wholePack", False)}
    kitchen = Pantry(client, headers, foods, alwaysMakeLeftovers=True, defaultServings=3)
    kitchen.cook("Köttfärssås", {"Färs": 133, "Smör": 3}, "Färs", friendly=True)
    kitchen.freeze("Smör", 450)
    day, after = today + timedelta(days=3), today + timedelta(days=4)
    plan = kitchen.start(day, 2)
    _query(
        "UPDATE plan_days SET servings = 147 WHERE plan_id = $1::uuid AND day = $2 RETURNING day",
        plan["id"],
        after,
    )

    for shown in (_current(client, headers, "draft"), _confirm(client, headers, plan)):
        assert (_dinner(shown, day)["servings"], _dinner(shown, after)["servings"]) == (150, 147)
        assert [pack["amount"] for pack in _dinner(shown, day)["packs"]] == [450]
    _settle(org_id)

    other = kitchen.cook("Andra", {"Färs": 133, "Smör": 3}, "Färs", friendly=True)
    placed = _put_dinner(client, headers, plan, day, other).json()

    assert (_dinner(placed, day)["servings"], _dinner(placed, after)["servings"]) == (6, 3)
    assert _freezer(client, headers) == [(450, 0)]
    assert _to_buy(client, headers) == {"Färs": 6 * 133, "Smör": 18}


# ───────── A leftovers day and a freezer box at once ─────────


class Both:
    """A household of 3 with a draft of five days whose first dinner has a leftovers day and a box of 3, from a pack
    for 9. The days after them cook the same recipe, with nothing extra."""

    def __init__(self, client, headers, today: date) -> None:
        self.client, self.headers = client, headers
        foods = {"Färs": ("g", "wholePack", True)}
        self.kitchen = Pantry(client, headers, foods, alwaysMakeLeftovers=False, defaultServings=3)
        self.recipe = self.kitchen.cook("Gryta", {"Färs": 100}, "Färs", friendly=True, freezable=True)
        self.kitchen.freeze("Färs", 900)
        self.days = [today + timedelta(days=offset) for offset in range(3, 8)]
        self.plan = self.kitchen.start(self.days[0], 5)
        assert self.extras(self.plan)[:3] == [("day", 6, 3, self.days[1]), None, ("none", 0, 0, None)]
        assert self.boxes() == [(3, self.days[0])]

    def extras(self, plan: dict) -> list[tuple | None]:
        """Each day's extra, or None for a day without one."""
        found = []
        for day in self.days:
            extra = (_dinner(plan, day) or {}).get("extra")
            eater = extra and extra["date"] and date.fromisoformat(extra["date"])
            found.append(extra and (extra["use"], extra["servings"], extra["freezerServings"], eater))
        return found

    def servings(self, plan: dict) -> list[int | None]:
        return [dinner and dinner["servings"] for dinner in (_dinner(plan, day) for day in self.days)]

    def boxes(self) -> list[tuple[int, date]]:
        meals = _boxes(self.client, self.headers)
        return sorted((meal["servings"], date.fromisoformat(meal["plannedFrom"])) for meal in meals)

    def current(self) -> dict:
        return _current(self.client, self.headers, "draft")

    def choose(self, body: dict):
        return _extra(self.client, self.headers, self.plan, self.days[0], body)

    def call(self, method: str, path: str, body: dict | None = None) -> dict:
        path = f"/api/v1/plans/{self.plan['id']}/{path}"
        resp = request(self.client, method, path, headers=self.headers, json=body)
        assert resp.status_code == 200, resp.text
        return resp.json()

    def swap(self, first: date, second: date) -> dict:
        return self.call("POST", "swap", {"from": first.isoformat(), "to": second.isoformat()})


@pytest.fixture
def both(client, household, today) -> Both:
    return Both(client, household[1], today)


def test_a_choice_by_hand_replaces_both_the_leftovers_day_and_the_box(both):
    first, after, third, *_ = both.days
    # The day it has already changes nothing.
    same = both.choose({"use": "day", "date": after.isoformat()})
    assert same.status_code == 200 and same.json()["days"] == both.plan["days"]
    assert both.boxes() == [(3, first)]

    frozen = both.choose({"use": "freezer"}).json()
    assert both.extras(frozen)[0] == ("freezer", 3, 3, None)
    assert _dinner(frozen, after)["leftoversOf"] is None
    # The pack for 9 is too big for 6, so it goes back.
    assert (_dinner(frozen, first)["servings"], _dinner(frozen, first)["packs"]) == (6, [])
    assert both.boxes() == [(3, first)]

    moved = both.choose({"use": "day", "date": third.isoformat()}).json()
    assert both.extras(moved)[0] == ("day", 3, 0, third)
    assert both.boxes() == []


@pytest.mark.parametrize("chosen", ["none", "another day"])
def test_leaving_both_drops_the_box_and_plans_the_leftovers_day_again(both, chosen):
    first, after, third, *_ = both.days
    body = {"use": "none"} if chosen == "none" else {"use": "day", "date": third.isoformat()}

    plan = both.choose(body).json()

    assert both.extras(plan)[0] == (("none", 0, 0, None) if chosen == "none" else ("day", 3, 0, third))
    assert _dinner(plan, after)["leftoversOf"] is None
    assert both.boxes() == []


def test_a_reserved_box_next_to_a_leftovers_day_cant_be_dropped(both):
    first, after, third, fourth, _ = both.days
    [box] = _boxes(both.client, both.headers)
    source = {"from": "freezer", "mealIds": [box["id"]]}
    _add(both.client, both.headers, _event(fourth, "needLeftovers", source=source))

    for body in ({"use": "none"}, {"use": "day", "date": third.isoformat()}):
        refused = both.choose(body)
        assert refused.status_code == 409 and refused.json()["code"] == "plannedMealReserved", refused.text
    assert both.extras(both.current())[0] == ("day", 6, 3, after)

    for body, extra in (
        ({"use": "day", "date": after.isoformat()}, ("day", 6, 3, after)),
        ({"use": "freezer"}, ("freezer", 3, 3, None)),
    ):
        assert both.extras(both.choose(body).json())[0] == extra
        [kept] = _boxes(both.client, both.headers)
        assert (kept["id"], kept["plannedFor"]) == (box["id"], fourth.isoformat())


@pytest.mark.parametrize("how", ["by hand", "reroll", "clear", "swap"])
def test_a_leftovers_day_that_gets_something_else_leaves_the_box(both, how):
    first, after, third, *_ = both.days
    if how == "by hand":
        plan = _put_dinner(both.client, both.headers, both.plan, after, both.recipe).json()
    elif how == "reroll":
        plan = both.call("POST", f"days/{after}/reroll")
    elif how == "clear":
        plan = both.call("DELETE", f"days/{after}/dinner")
    else:
        plan = both.swap(third, after)

    assert both.extras(plan)[0] == ("freezer", 3, 3, None)
    assert _dinner(plan, first)["servings"] == 6
    assert both.boxes() == [(3, first)]


def test_in_a_swap_the_box_goes_with_the_dinner_and_the_leftovers_day_stays(both):
    first, after, third, *_ = both.days

    there = both.swap(first, third)

    assert both.extras(there)[:3] == [("day", 3, 0, after), None, ("freezer", 3, 3, None)]
    assert both.servings(there)[:3] == [6, 3, 6]
    assert both.boxes() == [(3, third)]

    # A dinner with a box that arrives on the date with the leftovers day has both.
    back = both.swap(third, first)
    assert both.extras(back)[:3] == [("day", 6, 3, after), None, ("none", 0, 0, None)]
    assert both.servings(back)[:3] == [9, 3, 3]
    assert both.boxes() == [(3, first)]


@pytest.mark.parametrize("pair", ["both and a box", "both and nothing", "a box and nothing"])
def test_swapping_back_gives_both_days_what_they_had(both, household, pair):
    first, after, third, fourth, _ = both.days
    # Another main, so the shopping lists tell the dinners apart.
    both.kitchen.foods["Linser"] = both.kitchen._food("Linser", "g", None, False)
    soup = both.kitchen.cook("Soppa", {"Linser": 50}, None, friendly=True, freezable=True)
    assert _put_dinner(both.client, both.headers, both.plan, third, soup).status_code == 200
    assert _extra(both.client, both.headers, both.plan, third, {"use": "freezer"}).status_code == 200
    _confirm(both.client, both.headers, both.current())
    _settle(household[0])

    def state() -> tuple:
        plan = _current(both.client, both.headers, "active")
        packs = [sum(pack["amount"] for pack in (_dinner(plan, day) or {"packs": []})["packs"]) for day in both.days]
        recipes = [_dinner(plan, day)["recipeId"] for day in both.days]
        return recipes, both.extras(plan), both.servings(plan), packs, both.boxes(), _to_buy(both.client, both.headers)

    before = state()
    meat, none = both.recipe, ("none", 0, 0, None)
    # The pack for 9 covers the first dinner, and the two last days are bought: 2 dinners of 3.
    assert before == (
        [meat, meat, soup, meat, meat],
        [("day", 6, 3, after), None, ("freezer", 3, 3, None), none, none],
        [9, 3, 6, 3, 3],
        [900, 0, 0, 0, 0],
        [(3, first), (3, third)],
        {"Färs": 600, "Linser": 300},
    )

    one, other = {
        "both and a box": (first, third),
        "both and nothing": (first, fourth),
        "a box and nothing": (third, fourth),
    }[pair]
    both.swap(one, other)
    _settle(household[0])
    recipes, extras, servings, _, boxes, _ = state()
    if pair == "both and a box":
        assert recipes[:3] == [soup, soup, meat]
        assert extras[:3] == [("day", 6, 3, after), None, ("freezer", 3, 3, None)]
        assert (servings[:3], boxes) == ([9, 3, 6], [(3, first), (3, third)])
    elif pair == "both and nothing":
        assert (extras[0], extras[3]) == (("day", 3, 0, after), ("freezer", 3, 3, None))
        assert (servings, boxes) == ([6, 3, 6, 6, 3], [(3, third), (3, fourth)])
    else:
        assert recipes[2:4] == [meat, soup]
        assert (extras[2], extras[3]) == (none, ("freezer", 3, 3, None))
        assert (servings, boxes) == ([9, 3, 3, 6, 3], [(3, first), (3, fourth)])

    both.swap(other, one)
    _settle(household[0])

    assert state() == before


def test_a_dinner_that_arrives_where_an_event_takes_leftovers_loses_its_box(both):
    first, after, _, fourth, fifth = both.days
    _add(both.client, both.headers, _event(fifth, "needLeftovers", source={"from": "day", "date": fourth.isoformat()}))

    plan = both.swap(first, fourth)

    assert both.extras(plan)[0] == ("day", 3, 0, after)
    assert both.extras(plan)[3] is None
    assert both.servings(plan)[3:] == [6, 3]
    assert both.boxes() == []
    # Nothing is left of it: the dinner has no box when the event is gone either.
    [event] = [event for event in _list(both.client, both.headers, fourth, fifth) if event["kind"] == "needLeftovers"]
    resp = request(both.client, "DELETE", f"/api/v1/events/{event['id']}", headers=both.headers)
    assert resp.status_code == 200, resp.text
    assert both.extras(both.current())[3] == ("none", 0, 0, None)
    assert both.boxes() == []


def test_an_event_that_takes_leftovers_from_the_dinner_takes_the_place_of_both(both):
    first, after, third, *_ = both.days

    _add(both.client, both.headers, _event(third, "needLeftovers", source={"from": "day", "date": first.isoformat()}))

    plan = both.current()
    assert _dinner(plan, first)["extra"] is None
    assert _dinner(plan, first)["servings"] == 6
    assert _dinner(plan, after)["leftoversOf"] is None
    assert both.boxes() == []


def test_an_event_that_takes_leftovers_from_the_leftovers_day_leaves_the_box(both):
    """That day has to cook then (#457), so the dinner keeps only its box."""
    first, after, third, *_ = both.days

    _add(both.client, both.headers, _event(third, "needLeftovers", source={"from": "day", "date": after.isoformat()}))

    plan = both.current()
    assert both.extras(plan)[:2] == [("freezer", 3, 3, None), None]
    assert both.servings(plan)[:3] == [6, 6, 3]
    assert _dinner(plan, after)["leftoversOf"] is None
    assert _dinner(plan, third)["leftoversOf"] == after.isoformat()
    assert both.boxes() == [(3, first)]


def test_more_servings_on_the_leftovers_day_leave_the_box_as_it_is(both):
    first, after, *_ = both.days

    _add(both.client, both.headers, _event(after, "moreServings", servings=5))

    plan = both.current()
    assert both.extras(plan)[0] == ("day", 8, 3, after)
    assert both.servings(plan)[:2] == [11, 5]
    assert both.boxes() == [(3, first)]


def test_both_go_with_the_dinner_and_stay_when_the_plan_is_confirmed(both, household):
    first, after, *_ = both.days

    active = _confirm(both.client, both.headers, both.plan)
    _settle(household[0])

    assert both.extras(active)[0] == ("day", 6, 3, after)
    assert both.boxes() == [(3, first)]
    assert _freezer(both.client, both.headers) == []
    cleared = both.call("DELETE", f"days/{first}/dinner")
    assert [_dinner(cleared, day) for day in (first, after)] == [None, None]
    assert both.boxes() == []


@pytest.mark.parametrize("always", [False, True])
@pytest.mark.parametrize(
    ("size", "box", "taken"), [(4, 0, True), (7, 0, True), (8, 2, True), (10, 3, True), (12, 0, False)]
)
def test_what_a_pack_leaves_after_a_day_without_cooking_goes_in_the_freezer(
    client, household, today, size, box, taken, always
):
    _, headers = household
    foods = {"Färs": ("g", "wholePack", True)}
    kitchen = Pantry(client, headers, foods, alwaysMakeLeftovers=always, defaultServings=3)
    kitchen.cook("Gryta", {"Färs": 100}, "Färs", friendly=True, freezable=True)
    kitchen.freeze("Färs", 100 * size)
    day, after = today + timedelta(days=3), today + timedelta(days=4)
    _add(client, headers, _event(after, "noCooking"))

    plan = kitchen.start(day, 2)

    dinner = _dinner(plan, day)
    extra = {"use": "day", "servings": 3 + box, "freezerServings": box, "date": after.isoformat()}
    assert (dinner["servings"], dinner["extra"]) == (6 + box, extra)
    assert [pack["amount"] for pack in dinner["packs"]] == ([100 * size] if taken else [])
    assert _dinner(plan, after)["servings"] == 3
    assert [meal["servings"] for meal in _boxes(client, headers)] == ([box] if box else [])


# ───────── Four weeks ─────────

FOODS = {
    "Färs": ("g", "wholePack", True),
    "Kyckling": ("g", "wholePack", True),
    "Laxbitar": ("pieces", "wholePack", True),
    "Korv": ("pieces", "loose", True),
    "Tofu": ("g", None, True),
    "Smör": ("g", "wholePack", False),
    "Grädde": ("ml", "wholePack", False),
    "Bröd": ("pieces", "loose", False),
    "Pasta": ("g", None, False),
}
EACH = {
    "Färs": 150,
    "Kyckling": 125,
    "Laxbitar": 1,
    "Korv": 2,
    "Tofu": 90,
    "Smör": 3,
    "Grädde": 60,
    "Bröd": 2,
    "Pasta": 80,
}


@pytest.mark.parametrize("always", [False, True])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a_whole_four_week_plan(client, household, today, seed, always):
    org_id, headers = household
    random = Random(seed)
    kitchen = Pantry(client, headers, FOODS, alwaysMakeLeftovers=always, defaultServings=3)
    proteins = [name for name, (_, _, protein) in FOODS.items() if protein]
    others = [name for name, (_, _, protein) in FOODS.items() if not protein]
    tags: dict[str, tuple[bool, bool]] = {}
    for number in range(12):
        main = proteins[number % 6] if number % 6 < len(proteins) else None
        names = [*([main] if main else []), *random.sample(others, 3)]
        friendly, freezable = number % 4 != 0, number % 2 == 0
        recipe = kitchen.cook(
            f"Rätt {number}", {name: EACH[name] for name in names}, main, friendly=friendly, freezable=freezable
        )
        tags[recipe] = (friendly, freezable)
    kitchen.freeze("Smör", 500)
    for name in ("Färs", "Kyckling", "Laxbitar", "Korv", "Grädde", "Bröd"):
        for servings in random.sample([1, 2, 3, 4, 5, 6, 7, 9, 150], 3):
            kitchen.freeze(name, EACH[name] * servings)
    first = today + timedelta(days=1)
    days = [first + timedelta(days=offset) for offset in range(28)]
    asked = {day: random.choice([1, 5, 8]) for day in random.sample(days, 4)}
    for day, servings in asked.items():
        _add(client, headers, _event(day, "moreServings", servings=servings))

    plan = kitchen.start(first, 28)
    # Some days are placed again, in both ways.
    for day in random.sample([day for day in days if _dinner(plan, day)["leftoversOf"] is None], 4):
        recipe = random.choice(list(tags))
        resp = _put_dinner(client, headers, plan, day, recipe)
        assert resp.status_code == 200, resp.text
        resp = request(client, "POST", f"/api/v1/plans/{plan['id']}/days/{day}/reroll", headers=headers)
        assert resp.status_code in (200, 409), resp.text

    def check(plan: dict) -> Counter:
        """Every day's servings, and what is left to buy once the packs have covered what they can."""
        buy: Counter = Counter()
        for day in days:
            dinner = _dinner(plan, day)
            own = asked.get(day, 3)
            if dinner["leftoversOf"] is not None:
                assert dinner["servings"] == own, day
                continue
            extra = dinner["extra"] or {"use": "none", "servings": 0, "freezerServings": 0}
            box = extra["freezerServings"]
            friendly, freezable = tags[dinner["recipeId"]]
            assert dinner["servings"] == own + extra["servings"], day
            assert extra["use"] == "none" or friendly, day
            if extra["use"] == "day":
                assert extra["servings"] - box == asked.get(date.fromisoformat(extra["date"]), 3), day
                assert box <= 3, day
            else:
                # One extra dinner, or the box that a day with more servings is proposed with.
                assert box == extra["servings"] <= max(3, own if always else 0), day
            assert freezable or not box, day
            taken: Counter = Counter()
            for pack in dinner["packs"]:
                taken[pack["ingredientId"]] += pack["amount"]
            for name, each in kitchen.per_serving[dinner["recipeId"]].items():
                need, got = each * dinner["servings"], taken[kitchen.foods[name]]
                if FOODS[name][1] == "wholePack":
                    fits = got <= need * Fraction(12, 10) or Fraction(got, each) < dinner["servings"] + Fraction(1, 2)
                    assert fits, (day, name)
                buy[name] += max(0, need - got)
        return Counter({name: amount for name, amount in buy.items() if amount})

    check(plan := _current(client, headers, "draft"))
    expected = check(_confirm(client, headers, plan))
    assert _to_buy(client, headers) == expected
    _settle(org_id)
    assert check(_current(client, headers, "active")) == expected
    assert _to_buy(client, headers) == expected
