"""
A whole pack that is too big for a dinner stays in the freezer when the rest can't be saved (#411), and coverage counts
only what a dinner takes (#408), against the database of the local compose stack. Every pork recipe needs 150 g of
Fläskfilé per serving, thawed whole. A plan has only recipes of one kind, or the recipe is placed by hand, so nothing
depends on what the planner picks. Every response is checked against openapi/peach.yaml. Every test uses its own
household.
"""

# ruff: noqa: F811 (the imported fixtures are used by name)
from datetime import timedelta

import pytest

from tests.integration.live_api_utils import request
from tests.integration.test_events_flow import _add, _event
from tests.integration.test_leftover_days_flow import (  # noqa: F401 (fixtures)
    CURRENT,
    Kitchen,
    _confirm,
    _dinner,
    _extra,
    _put_dinner,
    client,
    household,
    today,
)
from tests.integration.test_pack_servings_flow import GRAMS, PORK, _bought, _taken
from tests.integration.test_plans_flow import _put_settings
from tests.integration.test_shopping_lists_flow import _items, _lists, _settle, _status
from tests.integration.test_shopping_together_flow import _finish

BIG = 921  # 6.14 servings: too big for 3, and what a dinner for 6 is made for
NONE = {"use": "none", "servings": 0, "freezerServings": 0, "date": None}


def _current(client, headers, status: str) -> dict:
    return request(client, "GET", CURRENT, headers=headers).json()[status]


def _freezer(client, headers) -> list[tuple[int, int]]:
    """Each pack in the freezer list: what is left of it, and what the days hold."""
    resp = request(client, "GET", "/api/v1/freezer-packs", headers=headers)
    assert resp.status_code == 200, resp.text
    return sorted((pack["size"], pack["heldAmount"]) for pack in _packs_in(resp.json()))


def _packs_in(body) -> list[dict]:
    if isinstance(body, dict):
        return [body] if "heldAmount" in body else [pack for value in body.values() for pack in _packs_in(value)]
    return [pack for value in body for pack in _packs_in(value)] if isinstance(body, list) else []


def _candidates(client, headers, plan: dict, day) -> dict[str, dict]:
    resp = request(client, "GET", f"/api/v1/plans/{plan['id']}/days/{day}/candidates", headers=headers)
    assert resp.status_code == 200, resp.text
    return {candidate["recipeId"]: candidate for candidate in resp.json()}


# The recipe's tags, the days of the plan, and where the 3 servings that are left go (None: nowhere).
SAVED = [
    pytest.param(False, False, 1, None, id="not leftover friendly"),
    pytest.param(False, True, 2, None, id="freezable, but not leftover friendly"),
    pytest.param(True, False, 1, None, id="no free day and not freezable"),
    pytest.param(True, True, 1, "freezer", id="to the freezer"),
    pytest.param(True, False, 2, "day", id="to a leftovers day"),
]


@pytest.mark.parametrize("tolerance", [0, 20])
@pytest.mark.parametrize("placed", ["plan", "event", "reroll", "by hand"])
@pytest.mark.parametrize(("friendly", "freezable", "days", "use"), SAVED)
def test_a_pack_that_is_too_big_is_taken_only_when_the_rest_is_saved(
    client, household, today, friendly, freezable, days, use, placed, tolerance
):
    org_id, headers = household
    by_event = placed == "event"
    kitchen = Kitchen(
        client,
        headers,
        alwaysMakeLeftovers=False,
        defaultServings=3,
        packTolerancePercent=tolerance,
    )
    kitchen.recipe("Filé", pork=True, friendly=friendly, freezable=freezable)
    day, after = today + timedelta(days=3), today + timedelta(days=4)
    # "Fler portioner" decides the dinner's servings, and the pack is again for 3 more than those.
    own = 4 if by_event else 3
    size = BIG + (own - 3) * GRAMS
    kitchen.pack(size)
    if by_event:
        _add(client, headers, _event(day, "moreServings", servings=own))
    plan = kitchen.start(day, days)
    if placed in ("reroll", "by hand"):
        other = kitchen.recipe("Andra filén", pork=True, friendly=friendly, freezable=freezable)
        if placed == "reroll":
            resp = request(client, "POST", f"/api/v1/plans/{plan['id']}/days/{day}/reroll", headers=headers)
        else:
            resp = _put_dinner(client, headers, plan, day, other)
        assert resp.status_code == 200, resp.text
        plan = resp.json()
        assert _dinner(plan, day)["recipeId"] == other

    cooked = own + 3 if use else own
    extra = {"day": {"use": "day", "servings": 3, "freezerServings": 0, "date": after.isoformat()}}.get(
        use,
        {"use": "freezer", "servings": 3, "freezerServings": 3, "date": None} if use else NONE if friendly else None,
    )
    second = 0 if days == 1 or use == "day" else _dinner(plan, after)["servings"]
    bought = (0 if use else own * GRAMS) + second * GRAMS

    def check(plan: dict, deducted: bool) -> None:
        dinner = _dinner(plan, day)
        assert (dinner["servings"], dinner["extra"]) == (cooked, extra)
        assert _taken(dinner) == ([(size, deducted)] if use else [])
        if use == "day":
            assert (_dinner(plan, after)["servings"], _dinner(plan, after)["leftoversOf"]) == (3, day.isoformat())

    check(plan, False)
    check(_current(client, headers, "draft"), False)
    # The picker says the same about the recipe the day has.
    candidate = _candidates(client, headers, plan, day)[_dinner(plan, day)["recipeId"]]
    assert (candidate["coverage"], _taken(candidate)) == (("full", [(size, False)]) if use else ("none", []))
    assert _freezer(client, headers) == [(size, 0)]

    check(_confirm(client, headers, plan), bool(use))
    assert _bought(client, headers) == bought
    _settle(org_id)
    check(_current(client, headers, "active"), bool(use))
    assert _bought(client, headers) == bought
    assert _freezer(client, headers) == ([] if use else [(size, 0)])


@pytest.mark.parametrize("friendly", [False, True])
def test_a_day_proposed_again_leaves_or_saves_the_pack(client, household, today, friendly):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=False, defaultServings=3)
    kitchen.recipe("Filé", pork=True, friendly=friendly, freezable=friendly)
    kitchen.pack(BIG)
    day = today + timedelta(days=3)
    _confirm(client, headers, kitchen.start(day, 1))
    event = _add(client, headers, _event(day, "noDinner"))
    assert _freezer(client, headers) == [(BIG, 0)]

    resp = request(client, "DELETE", f"/api/v1/events/{event['id']}", headers=headers)

    assert resp.status_code in (200, 204), resp.text
    dinner = _dinner(_current(client, headers, "active"), day)
    assert (dinner["servings"], _taken(dinner)) == ((6, [(BIG, True)]) if friendly else (3, []))
    assert _bought(client, headers) == (0 if friendly else 3 * GRAMS)


@pytest.mark.parametrize("by_hand", [False, True])
def test_the_closest_pack_that_is_not_too_big_is_taken_and_the_rest_is_bought(client, household, today, by_hand):
    org_id, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=True, defaultServings=3)
    # A hand-added dinner has no extra, also with a recipe whose rest could be saved in a plan.
    recipe = kitchen.recipe("Filé", pork=True, friendly=by_hand, freezable=by_hand)
    kitchen.pack(700)
    kitchen.pack(100)
    day = today + timedelta(days=3)

    if by_hand:
        resp = request(client, "PUT", f"/api/v1/plans/days/{day}/dinner", headers=headers, json={"recipeId": recipe})
        assert resp.status_code == 200, resp.text
        dinner = resp.json()["dinner"]
    else:
        plan = kitchen.start(day, 1)
        candidate = _candidates(client, headers, plan, day)[recipe]
        assert (candidate["coverage"], _taken(candidate)) == ("partial", [(100, False)])
        dinner = _dinner(_confirm(client, headers, plan), day)

    assert (dinner["servings"], _taken(dinner)) == (3, [(100, True)])
    assert _bought(client, headers) == 350
    _settle(org_id)
    assert _bought(client, headers) == 350
    assert _freezer(client, headers) == [(700, 0)]


def test_a_pack_that_one_dinner_leaves_goes_to_another_in_the_same_plan(client, household, today):
    org_id, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=False, defaultServings=3)
    kitchen.recipe("Filé", pork=True)
    kitchen.pack(BIG)
    first, second = today + timedelta(days=3), today + timedelta(days=4)
    _add(client, headers, _event(second, "moreServings", servings=6))

    plan = kitchen.start(first, 2)

    for shown in (plan, _confirm(client, headers, plan)):
        assert [_dinner(shown, day)["servings"] for day in (first, second)] == [3, 6]
        assert _taken(_dinner(shown, first)) == []
        assert [size for size, _ in _taken(_dinner(shown, second))] == [BIG]
    _settle(org_id)
    assert _bought(client, headers) == 3 * GRAMS


def test_two_dinners_that_want_the_same_pack(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=False, defaultServings=3)
    kitchen.recipe("Filé", pork=True)
    kitchen.pack(3 * GRAMS)
    first, second = today + timedelta(days=3), today + timedelta(days=4)

    plan = _confirm(client, headers, kitchen.start(first, 2))

    assert [_taken(_dinner(plan, day)) for day in (first, second)] == [[(3 * GRAMS, True)], []]
    assert _bought(client, headers) == 3 * GRAMS


def test_a_later_dinner_that_needs_more_can_take_the_pack_a_dinner_was_made_bigger_for(client, household, today):
    """The largest need picks first. The dinner that loses its pack keeps its servings, and the total stays right."""
    org_id, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=False, defaultServings=3)
    kitchen.recipe("Filé", pork=True, friendly=True)
    kitchen.pack(BIG)
    first, third = today + timedelta(days=3), today + timedelta(days=5)
    _add(client, headers, _event(third, "moreServings", servings=8))

    plan = kitchen.start(first, 3)

    active = _confirm(client, headers, plan)
    for shown in (plan, active):
        assert [_dinner(shown, day)["servings"] for day in (first, third)] == [6, 8]
        assert _taken(_dinner(shown, first)) == []
        assert [size for size, _ in _taken(_dinner(shown, third))] == [BIG]
    assert _bought(client, headers) == (6 + 8) * GRAMS - BIG
    _settle(org_id)
    assert _bought(client, headers) == (6 + 8) * GRAMS - BIG


@pytest.mark.parametrize("friendly", [False, True])
def test_the_plan_the_packs_and_the_list_agree_right_after_a_plan_is_made(client, household, today, friendly):
    org_id, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=False, defaultServings=3)
    kitchen.recipe("Filé", pork=True, friendly=friendly, freezable=friendly)
    sizes = [300, 450, 480, 700, BIG]
    for size in sizes:
        kitchen.pack(size)
    first = today + timedelta(days=3)
    days = [first + timedelta(days=offset) for offset in range(7)]
    _add(client, headers, _event(days[2], "moreServings", servings=5))

    plan = kitchen.start(first, 7)

    def packs(plan: dict) -> dict:
        return {day: [size for size, _ in _taken(_dinner(plan, day))] for day in days}

    drafted = packs(plan)
    used = [size for taken in drafted.values() for size in taken]
    assert sorted(used) == sorted(set(used)) and set(used) <= set(sizes)
    short = 0
    for day in days:
        dinner = _dinner(plan, day)
        if dinner["leftoversOf"] is None:
            need = dinner["servings"] * GRAMS
            taken = sum(drafted[day])
            # Never a pack with a serving to spare beyond the tolerance.
            assert taken <= need * 1.2 or taken / GRAMS < dinner["servings"] + 0.5
            short += max(0, need - taken)
    active = _confirm(client, headers, plan)
    assert packs(active) == drafted
    assert _bought(client, headers) == short
    _settle(org_id)
    assert packs(_current(client, headers, "active")) == drafted
    assert _bought(client, headers) == short


def test_a_recipe_the_freezer_covers_goes_before_one_whose_pack_is_too_small(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=False, defaultServings=3)
    small = kitchen.recipe("A för liten", pork=True)
    category = kitchen._post("/api/v1/store-categories", {"name": "Fågel"})["id"]
    pork, kitchen.pork = kitchen.pork, kitchen._ingredient(category, "Kyckling", frozen=True)
    kitchen.pack(3 * GRAMS)
    body = {
        "name": "Ö täcks",
        "servings": 4,
        "cookingMinutes": 30,
        "lines": [{"ingredientId": kitchen.pork, "amount": 600}],
        "instructions": None,
        "sourceUrl": None,
        "leftoverFriendly": False,
        "freezable": False,
        "specialTags": [],
        "mainProteinIngredientId": None,
        "emoji": None,
        "isSide": False,
        "sides": [],
    }
    covered = kitchen._post("/api/v1/recipes", body)["id"]
    kitchen.pork = pork
    # Short by one gram, far within the tolerance: that gram is still bought.
    kitchen.pack(3 * GRAMS - 1)
    day = today + timedelta(days=3)

    for _ in range(6):
        plan = kitchen.start(day, 1)
        assert _dinner(plan, day)["recipeId"] == covered
    candidates = _candidates(client, headers, plan, day)
    assert list(candidates) == [covered, small]
    assert [candidate["coverage"] for candidate in candidates.values()] == ["full", "partial"]
    plan = _put_dinner(client, headers, plan, day, kitchen.recipe("Pasta")).json()
    for _ in range(4):
        rerolled = request(client, "POST", f"/api/v1/plans/{plan['id']}/days/{day}/reroll", headers=headers).json()
        assert _dinner(rerolled, day)["recipeId"] == covered
        plan = _put_dinner(client, headers, plan, day, kitchen.recipes["Pasta"]).json()


def test_taking_the_extra_away_gives_the_pack_back(client, household, today):
    org_id, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=False, defaultServings=3)
    kitchen.recipe("Filé", pork=True, friendly=True, freezable=True)
    kitchen.pack(BIG)
    day = today + timedelta(days=3)
    plan = _confirm(client, headers, kitchen.start(day, 1))
    assert _taken(_dinner(plan, day)) == [(BIG, True)]

    plan = _extra(client, headers, plan, day, {"use": "none"}).json()

    assert (_dinner(plan, day)["servings"], _taken(_dinner(plan, day))) == (3, [])
    assert _freezer(client, headers) == [(BIG, 0)]
    assert _bought(client, headers) == 3 * GRAMS

    # And choosing it again takes the pack again.
    plan = _extra(client, headers, plan, day, {"use": "freezer"}).json()
    assert (_dinner(plan, day)["servings"], _taken(_dinner(plan, day))) == (6, [(BIG, True)])
    _settle(org_id)
    assert _bought(client, headers) == 0


@pytest.mark.parametrize("thawing", [False, True])
def test_a_day_gives_back_a_held_pack_that_became_too_big_until_its_time_to_thaw(client, household, today, thawing):
    """A lower tolerance makes the pack too big, as #411 did for the packs that days held before it. The pork is taken
    out the evening before, so a dinner today keeps its pack at any time of the day."""
    org_id, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=False, defaultServings=3, packTolerancePercent=100)
    kitchen.recipe("Filé", pork=True)
    day = today if thawing else today + timedelta(days=3)
    plan = _confirm(client, headers, kitchen.start(day, 1))
    # The need is bought, and then the pack is put in the freezer: it uses up what was bought (#395).
    [bought] = [shopping_list for shopping_list in _lists(client, headers) if PORK in _items(shopping_list)]
    assert _status(client, headers, bought, PORK, "inBasket").status_code == 200
    _finish(client, headers, bought)
    assert _open(client, headers) == 0
    kitchen.pack(6 * GRAMS)
    _settle(org_id)
    assert _taken(_dinner(_current(client, headers, "active"), day)) == [(6 * GRAMS, True)]

    _put_settings(client, headers, packTolerancePercent=20)

    # The plan shows it at once, and the list follows with the pass.
    for _ in range(2):
        dinner = _dinner(_current(client, headers, "active"), day)
        assert (dinner["servings"], _taken(dinner)) == (3, [(6 * GRAMS, True)] if thawing else [])
        _settle(org_id)
        assert _open(client, headers) == (0 if thawing else 3 * GRAMS)
    assert _freezer(client, headers) == ([] if thawing else [(6 * GRAMS, 0)])
    assert plan["id"] == _current(client, headers, "active")["id"]


def _open(client, headers) -> float:
    """How much of the pork is still to be bought."""
    items = [_items(shopping_list).get(PORK) for shopping_list in _lists(client, headers)]
    return sum(item["amount"] for item in items if item is not None and item["status"] == "toBuy")


# ───────── With sides ─────────


def _with_side(kitchen: Kitchen, *, shared=False, side_friendly=False, side_servings=5, **tags) -> str:
    """A main of 150 g of pork per serving with an always served side recipe, made for `side_servings` when the main is
    made for 4. The side is salt, or, when `shared`, 50 g of the same pork per serving of the main."""

    def body(name: str, ingredient: str, amount: int, is_side: bool, sides: list[dict]) -> dict:
        return {
            "name": name,
            "servings": 4,
            "cookingMinutes": 30,
            "lines": [{"ingredientId": ingredient, "amount": amount}],
            "instructions": None,
            "sourceUrl": None,
            "leftoverFriendly": side_friendly if is_side else tags.get("friendly", False),
            "freezable": False if is_side else tags.get("freezable", False),
            "specialTags": [],
            "mainProteinIngredientId": None,
            "emoji": None,
            "isSide": is_side,
            "sides": sides,
        }

    line = (kitchen.pork, 200) if shared else (kitchen.salt, 40)
    side = kitchen._post("/api/v1/recipes", body("Tillbehör", *line, True, []))["id"]
    served = {"kind": "recipe", "recipeId": side, "always": True, "servings": 4 if shared else side_servings}
    kitchen.recipes["Filé"] = kitchen._post("/api/v1/recipes", body("Filé", kitchen.pork, 600, False, [served]))["id"]
    return kitchen.recipes["Filé"]


@pytest.mark.parametrize("tolerance", [0, 20])
@pytest.mark.parametrize("side_friendly", [False, True])
@pytest.mark.parametrize("use", ["freezer", "day"])
def test_a_dinner_with_a_side_made_bigger_for_its_pack_keeps_it(
    client, household, today, use, side_friendly, tolerance
):
    org_id, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=False, defaultServings=3, packTolerancePercent=tolerance)
    recipe = _with_side(kitchen, side_friendly=side_friendly, friendly=True, freezable=use == "freezer")
    kitchen.pack(BIG)
    day = today + timedelta(days=3)

    plan = kitchen.start(day, 1 if use == "freezer" else 2)

    def check(plan: dict, deducted: bool) -> None:
        dinner = _dinner(plan, day)
        assert [side["recipeId"] is not None for side in dinner["sides"]] == [True]
        assert (dinner["servings"], dinner["extra"]["use"], dinner["extra"]["servings"]) == (6, use, 3)
        assert _taken(dinner) == [(BIG, deducted)]

    check(plan, False)
    check(_current(client, headers, "draft"), False)
    assert _candidates(client, headers, plan, day)[recipe]["coverage"] == "full"
    check(_confirm(client, headers, plan), True)
    for _ in range(2):
        _settle(org_id)
        check(_current(client, headers, "active"), True)
        assert _bought(client, headers) == 0


def test_a_dinner_with_a_side_keeps_a_pack_with_less_than_a_serving_to_spare(client, household, today):
    org_id, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=False, defaultServings=2)
    recipe = _with_side(kitchen)
    # 23% more than the 300 g it needs, and 2.47 servings.
    kitchen.pack(370)
    day = today + timedelta(days=3)

    plan = kitchen.start(day, 1)

    assert _taken(_dinner(plan, day)) == [(370, False)]
    assert _candidates(client, headers, plan, day)[recipe]["coverage"] == "full"
    assert _taken(_dinner(_confirm(client, headers, plan), day)) == [(370, True)]
    _settle(org_id)
    assert _taken(_dinner(_current(client, headers, "active"), day)) == [(370, True)]
    assert _bought(client, headers) == 0


@pytest.mark.parametrize(
    ("friendly", "pack", "tolerance", "picker", "servings", "taken", "bought"),
    [
        # Placing looks at the main's 450 g, and the day at the 600 g it needs with the side. When placing finds that
        # the pack fits, or makes the dinner bigger for it, so does the day: the side only adds to the need. The extra
        # is 3 servings of the main for the freezer (900 g in all), and the side is made for 3 (150 g).
        pytest.param(True, BIG, 0, "full", 6, [BIG], 1050 - BIG, id="made bigger, tolerance 0"),
        pytest.param(True, BIG, 20, "full", 6, [BIG], 1050 - BIG, id="made bigger"),
        pytest.param(False, 460, 0, "full", 3, [460], 140, id="fits the main"),
        pytest.param(False, BIG, 20, "none", 3, [], 600, id="too big for both"),
        # The other way they can differ: too big for the main alone, and right for the main with its side.
        pytest.param(False, 700, 20, "none", 3, [700], 0, id="too big for the main, fits with the side"),
    ],
)
def test_a_side_with_the_mains_frozen_ingredient(
    client, household, today, friendly, pack, tolerance, picker, servings, taken, bought
):
    org_id, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=False, defaultServings=3, packTolerancePercent=tolerance)
    recipe = _with_side(kitchen, shared=True, friendly=friendly, freezable=friendly)
    kitchen.pack(pack)
    day = today + timedelta(days=3)

    plan = kitchen.start(day, 1)

    assert _candidates(client, headers, plan, day)[recipe]["coverage"] == picker
    active = _confirm(client, headers, plan)
    _settle(org_id)
    for shown in (plan, active, _current(client, headers, "active")):
        dinner = _dinner(shown, day)
        assert (dinner["servings"], [size for size, _ in _taken(dinner)]) == (servings, taken)
    assert _bought(client, headers) == bought
