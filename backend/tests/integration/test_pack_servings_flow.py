"""
A freezer pack never changes a dinner's own servings (#406), against the database of the local compose stack: the
servings asked for (a `moreServings` event's, or else `defaultServings`) are planned wherever a dinner is placed, and
what a smaller pack doesn't cover is bought. A pack that is much bigger stays in the freezer (#411). Every recipe needs
150 g of Fläskfilé per serving, thawed whole. A plan has one day and one recipe that passes, or the recipe is placed by
hand, so nothing depends on what the planner picks. Every response is checked against openapi/peach.yaml. Every test
uses its own household.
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
    _put_dinner,
    client,
    household,
    today,
)
from tests.integration.test_shopping_lists_flow import _amounts, _lists, _settle

PORK = "Fläskfilé"
GRAMS = 150  # per serving


def _bought(client, headers) -> float:
    """How much of the pork the lists have."""
    return sum(_amounts(shopping_list).get(PORK) or 0 for shopping_list in _lists(client, headers))


def _taken(dinner: dict) -> list[tuple[int, bool]]:
    return [(pack["amount"], pack["deducted"]) for pack in dinner["packs"]]


def _fits(pack: int, asked: int) -> int:
    """The servings the dinner gets from a pack for `pack` servings: none of one that is too big (#411)."""
    return pack if pack <= asked * 1.2 else 0


# Asked for, by an event or the default, and the servings the pack is for: the three days of the ticket, the tolerance
# (one serving of ten is 10%), and a pack that fits.
CASES = [
    pytest.param(5, True, 3, id="more servings, small pack"),
    pytest.param(3, False, 50, id="ordinary day, huge pack"),
    pytest.param(3, False, 1, id="ordinary day, tiny pack"),
    pytest.param(3, True, 50, id="more servings, huge pack"),
    pytest.param(10, True, 9, id="within the tolerance, smaller"),
    pytest.param(10, True, 11, id="within the tolerance, bigger"),
    pytest.param(5, True, 5, id="the pack fits"),
]


@pytest.mark.parametrize(("asked", "by_event", "pack"), CASES)
def test_a_dinner_is_planned_for_the_servings_asked_for_and_the_rest_is_bought(
    client, household, today, asked, by_event, pack
):
    org_id, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=False, defaultServings=2 if by_event else asked)
    kitchen.recipe("Filé", pork=True)
    kitchen.pack(pack * GRAMS)
    day = today + timedelta(days=1)
    if by_event:
        _add(client, headers, _event(day, "moreServings", servings=asked))

    # A new plan.
    plan = kitchen.start(day, 1)
    assert (_dinner(plan, day)["servings"], _dinner(plan, day)["extra"]) == (asked, None)
    taken = _fits(pack, asked) * GRAMS
    assert _taken(_dinner(plan, day)) == ([(taken, False)] if taken else [])

    # A re-roll, to the only other recipe.
    kitchen.recipe("Andra filén", pork=True)
    resp = request(client, "POST", f"/api/v1/plans/{plan['id']}/days/{day}/reroll", headers=headers)
    assert resp.status_code == 200, resp.text
    dinner = _dinner(resp.json(), day)
    assert (dinner["recipeId"], dinner["servings"]) == (kitchen.recipes["Andra filén"], asked)

    # Picked by hand.
    resp = _put_dinner(client, headers, plan, day, kitchen.recipes["Filé"])
    assert resp.status_code == 200, resp.text
    dinner = _dinner(resp.json(), day)
    assert (dinner["recipeId"], dinner["servings"]) == (kitchen.recipes["Filé"], asked)

    # Active: the day holds the pack, and exactly what it doesn't cover is bought, also after another pass.
    short = max(0, asked * GRAMS - taken)
    active = _confirm(client, headers, plan)
    assert _dinner(active, day)["servings"] == asked
    assert _bought(client, headers) == short
    _settle(org_id)
    dinner = _dinner(request(client, "GET", CURRENT, headers=headers).json()["active"], day)
    assert (dinner["servings"], _taken(dinner)) == (asked, [(taken, True)] if taken else [])
    assert _bought(client, headers) == short


@pytest.mark.parametrize("pack", [1, 3, 50])
def test_a_day_proposed_again_is_planned_for_the_servings_asked_for(client, household, today, pack):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=False, defaultServings=5)
    kitchen.recipe("Filé", pork=True)
    kitchen.pack(pack * GRAMS)
    day = today + timedelta(days=1)
    kitchen.start(day, 1)
    event = _add(client, headers, _event(day, "noDinner"))
    assert _dinner(request(client, "GET", CURRENT, headers=headers).json()["draft"], day) is None

    resp = request(client, "DELETE", f"/api/v1/events/{event['id']}", headers=headers)

    assert resp.status_code in (200, 204), resp.text
    assert _dinner(request(client, "GET", CURRENT, headers=headers).json()["draft"], day)["servings"] == 5


@pytest.mark.parametrize("friendly", [False, True])
@pytest.mark.parametrize("pack", [1, 3, 50])
def test_a_hand_added_dinner_is_planned_for_the_servings_asked_for(client, household, today, pack, friendly):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=True, defaultServings=5)
    # Leftover friendly too: a hand-added dinner has no extra, so its surplus has nowhere to go either.
    recipe = kitchen.recipe("Filé", pork=True, friendly=friendly, freezable=friendly)
    kitchen.pack(pack * GRAMS)
    day = today + timedelta(days=1)

    resp = request(client, "PUT", f"/api/v1/plans/days/{day}/dinner", headers=headers, json={"recipeId": recipe})

    assert resp.status_code == 200, resp.text
    assert resp.json()["dinner"]["servings"] == 5
    assert _bought(client, headers) == max(0, 5 - _fits(pack, 5)) * GRAMS

    # Its event's servings, when it is placed again.
    _add(client, headers, _event(day, "moreServings", servings=6))
    [planned] = request(
        client, "GET", "/api/v1/plans/days", headers=headers, params={"from": str(day), "to": str(day)}
    ).json()
    assert planned["dinner"]["servings"] == 6
    assert _bought(client, headers) == max(0, 6 - _fits(pack, 6)) * GRAMS


def test_a_small_pack_shrinks_the_extra_to_nothing_and_never_the_dinner(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=True, defaultServings=5)
    kitchen.recipe("Filé", friendly=True, freezable=True, pork=True)
    kitchen.pack(3 * GRAMS)
    day = today + timedelta(days=1)

    plan = kitchen.start(day, 1)

    dinner = _dinner(plan, day)
    assert (dinner["servings"], dinner["extra"]["use"]) == (5, "none")
    _confirm(client, headers, plan)
    assert _bought(client, headers) == 2 * GRAMS


def test_a_small_pack_takes_nothing_from_an_events_leftovers_day_or_a_day_without_cooking(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=False, defaultServings=5)
    kitchen.recipe("Filé", friendly=True, pork=True)
    kitchen.pack(3 * GRAMS)
    first, second = today + timedelta(days=1), today + timedelta(days=2)
    event = _add(client, headers, _event(second, "noCooking"))

    plan = kitchen.start(first, 2)

    assert _dinner(plan, first)["servings"] == 10
    assert _dinner(plan, first)["extra"] == {
        "use": "day",
        "servings": 5,
        "freezerServings": 0,
        "date": second.isoformat(),
    }
    assert (_dinner(plan, second)["servings"], _dinner(plan, second)["leftoversOf"]) == (5, first.isoformat())

    resp = request(client, "DELETE", f"/api/v1/events/{event['id']}", headers=headers)
    assert resp.status_code in (200, 204), resp.text
    source = {"from": "day", "date": first.isoformat()}
    _add(client, headers, _event(second, "needLeftovers", source=source))
    placed = _put_dinner(client, headers, plan, first, kitchen.recipe("Andra filén", friendly=True, pork=True)).json()

    assert (_dinner(placed, first)["servings"], _dinner(placed, second)["servings"]) == (10, 5)
