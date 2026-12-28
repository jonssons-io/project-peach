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
from tests.integration.test_events_flow import _add, _event
from tests.integration.test_leftover_days_flow import (  # noqa: F401 (fixtures)
    Kitchen,
    _boxes,
    _confirm,
    _dinner,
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
# the recipe can be frozen, where the extra goes and its servings, and whether the pack is taken. Point 4 (both a
# leftovers day and a box) isn't built yet: the pack stays, and the dinner keeps the leftovers day it had.
TABLE = [
    pytest.param(True, 2, 4, False, "day", 3, True, id="day, pack for 4"),
    pytest.param(True, 2, 7, False, "day", 3, True, id="day, pack for 7"),
    pytest.param(True, 2, 9, False, "day", 3, False, id="day, pack for 9"),
    pytest.param(True, 2, 150, False, "day", 3, False, id="day, pack for 150"),
    pytest.param(False, 2, 6, True, "day", 3, True, id="none, free day, pack for 6"),
    pytest.param(False, 1, 6, True, "freezer", 3, True, id="none, no free day, pack for 6"),
    pytest.param(False, 1, 6, False, "none", 0, False, id="none, no free day, pack for 6, not freezable"),
    pytest.param(False, 2, 5, True, "freezer", 2, True, id="none, free day, pack for 5"),
    pytest.param(False, 2, 5, False, "none", 0, False, id="none, free day, pack for 5, not freezable"),
    pytest.param(False, 2, 9, True, "none", 0, False, id="none, free day, pack for 9"),
    pytest.param(False, 1, 9, True, "none", 0, False, id="none, no free day, pack for 9"),
    # A pack for 7 with no free day changes with point 4: it then gives a box of 3, as 7 is within the tolerance of 6.
    pytest.param(False, 2, 7, True, "day", 3, True, id="none, free day, pack for 7"),
    pytest.param(False, 1, 7, True, "none", 0, False, id="none, no free day, pack for 7"),
    pytest.param(True, 1, 150, True, "freezer", 3, False, id="freezer, pack for 150"),
    pytest.param(True, 1, 4, True, "freezer", 1, True, id="freezer, pack for 4"),
]


# Once a plan is made, a day after that isn't the dinner's leftovers day has a dinner of its own, so it isn't free.
ROWS = [
    pytest.param(how, *row.values, id=f"{row.id}, {how}")
    for row in TABLE
    for how in PLACED
    if how == "plan" or row.values[1] == 1 or row.values[4] == "day"
]


@pytest.mark.parametrize(("how", "always", "days", "size", "freezable", "use", "servings", "taken"), ROWS)
def test_what_the_main_proteins_pack_does_with_the_extra(
    client, household, today, how, always, days, size, freezable, use, servings, taken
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
            "freezerServings": servings if use == "freezer" else 0,
            "date": date_of,
        }
        assert dinner["servings"] == 3 + servings
        # The day after may take the pack that this one leaves.
        assert [pack["amount"] for pack in dinner["packs"]] == ([100 * size] if taken else [])
        assert all(pack["deducted"] is deducted for pack in dinner["packs"])
        if use == "day":
            eater = _dinner(plan, after)
            assert (eater["servings"], eater["leftoversOf"]) == (3, day.isoformat())
        if days == 1:
            assert [box["servings"] for box in _boxes(client, headers)] == ([servings] if use == "freezer" else [])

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
            extra = dinner["extra"] or {"use": "none", "servings": 0}
            friendly, freezable = tags[dinner["recipeId"]]
            assert dinner["servings"] == own + extra["servings"], day
            assert extra["use"] == "none" or friendly, day
            if extra["use"] == "day":
                assert extra["servings"] == asked.get(date.fromisoformat(extra["date"]), 3), day
            if extra["use"] == "freezer":
                # One extra dinner, or the box that a day with more servings is proposed with.
                assert freezable and extra["servings"] <= max(3, own if always else 0), day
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
