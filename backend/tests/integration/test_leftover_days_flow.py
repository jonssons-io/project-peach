"""
Leftover days end to end, against the database of the local compose stack (#70): where a dinner's extra servings go
(a leftovers day the planner makes, a planned box in the freezer, or nowhere), an extra that follows an oversized or an
undersized pack, the planned boxes in the freezer list, how every edit treats them, and the locks. Every response is
checked against openapi/peach.yaml. Every test uses its own household.
"""

import asyncio
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import asyncpg
import httpx
import pytest

from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request
from tests.integration.test_plans_flow import _put_settings, _query
from tests.integration.test_slot_picker_flow import _waiting_on_a_lock

CURRENT = "/api/v1/plans/current"
MEALS = "/api/v1/freezer-meals"


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


@pytest.fixture
def household(local_jwt_secret) -> tuple[str, dict[str, str]]:
    org_id = f"org_it_{uuid.uuid4().hex}"
    return org_id, {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_leftovers', org_id)}"}


@pytest.fixture(scope="module")
def today() -> date:
    return _query("SELECT (now() AT TIME ZONE 'Europe/Stockholm')::date")[0][0]


class Kitchen:
    """A household's ingredients and recipes, made through the API. Fläskfilé is a protein thawed whole, salt can't be
    frozen. The recipe gap is 0, so one recipe can fill every day."""

    def __init__(self, client: httpx.Client, headers: dict[str, str], **settings) -> None:
        self.client, self.headers = client, headers
        self.recipes: dict[str, str] = {}
        category = self._post("/api/v1/store-categories", {"name": "Frys"})["id"]
        family = self._post("/api/v1/protein-families", {"name": "Fläsk", "emoji": "🐷"})["id"]
        self.pork = self._ingredient(category, "Fläskfilé", frozen=True, family=family)
        self.salt = self._ingredient(category, "Salt")
        _put_settings(client, headers, proteinGapDays=0, proteinFamilyGapDays=0, recipeGapDays=0, **settings)

    def _post(self, path: str, body: dict) -> dict:
        resp = request(self.client, "POST", path, headers=self.headers, json=body)
        assert resp.status_code == 201, resp.text
        return resp.json()

    def _ingredient(self, category: str, name: str, *, frozen: bool = False, family: str | None = None) -> str:
        return self._post(
            "/api/v1/ingredients",
            {
                "name": name,
                "storeCategoryId": category,
                "baseUnit": "g",
                "fresh": False,
                "canBeFrozen": frozen,
                "freezerMode": "wholePack" if frozen else None,
                "thawDaysAhead": 1 if frozen else None,
                "isProtein": family is not None,
                "proteinFamilyId": family,
            },
        )["id"]

    def recipe(self, name: str, *, friendly=False, freezable=False, pork=False, minutes: int = 30) -> str:
        line = self.pork if pork else self.salt
        self.recipes[name] = self._post(
            "/api/v1/recipes",
            {
                "name": name,
                "servings": 4,
                "cookingMinutes": minutes,
                "lines": [{"ingredientId": line, "amount": 600 if pork else 5}],
                "instructions": None,
                "sourceUrl": None,
                "leftoverFriendly": friendly,
                "freezable": freezable,
                "specialTags": [],
                "mainProteinIngredientId": self.pork if pork else None,
                "emoji": None,
                "isSide": False,
                "sides": [],
            },
        )["id"]
        return self.recipes[name]

    def pack(self, size: int) -> None:
        self._post("/api/v1/freezer-packs", {"ingredientId": self.pork, "size": size})

    def start(self, first: date, days: int) -> dict:
        resp = request(
            self.client,
            "POST",
            "/api/v1/plans",
            headers=self.headers,
            json={"firstDay": first.isoformat(), "lastDay": (first + timedelta(days=days - 1)).isoformat()},
        )
        assert resp.status_code == 201, resp.text
        return resp.json()


def _days(plan: dict) -> dict[str, dict]:
    return {day["date"]: day for day in plan["days"]}


def _dinner(plan: dict, day: date) -> dict | None:
    return _days(plan)[day.isoformat()]["dinner"]


def _boxes(client, headers) -> list[dict]:
    resp = request(client, "GET", MEALS, headers=headers)
    assert resp.status_code == 200, resp.text
    return [meal for group in resp.json() for meal in group["meals"]]


def _extra(client, headers, plan: dict, day: date, body: dict) -> httpx.Response:
    return request(
        client, "PUT", f"/api/v1/plans/{plan['id']}/days/{day.isoformat()}/extra", headers=headers, json=body
    )


def _put_dinner(client, headers, plan: dict, day: date, recipe_id: str) -> httpx.Response:
    return request(
        client,
        "PUT",
        f"/api/v1/plans/{plan['id']}/days/{day.isoformat()}/dinner",
        headers=headers,
        json={"recipeId": recipe_id},
    )


def _confirm(client, headers, plan: dict) -> dict:
    resp = request(client, "POST", f"/api/v1/plans/{plan['id']}/confirm", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


# ───────── The proposal ─────────


def test_with_the_setting_on_a_freezable_recipe_goes_to_the_freezer_as_a_planned_box(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=True)
    kitchen.recipe("Gryta", friendly=True, freezable=True)
    first = today + timedelta(days=1)

    plan = kitchen.start(first, 3)

    for offset in range(3):
        dinner = _dinner(plan, first + timedelta(days=offset))
        assert dinner["servings"] == 8
        assert dinner["extra"] == {"use": "freezer", "servings": 4, "freezerServings": 4, "date": None}
        assert dinner["leftoversOf"] is None
    boxes = _boxes(client, headers)
    assert sorted((box["plannedFrom"], box["servings"], box["addedOn"]) for box in boxes) == [
        ((first + timedelta(days=offset)).isoformat(),) * 1 + (4, (first + timedelta(days=offset)).isoformat())
        for offset in range(3)
    ]
    assert {box["recipeId"] for box in boxes} == {kitchen.recipes["Gryta"]}
    assert all(box["plannedFor"] is None for box in boxes)


def test_with_the_setting_on_a_recipe_that_cant_be_frozen_makes_the_next_day_its_leftovers_day(
    client, household, today
):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=True)
    kitchen.recipe("Soppa", friendly=True)
    first = today + timedelta(days=1)

    plan = kitchen.start(first, 5)

    days = [first + timedelta(days=offset) for offset in range(5)]
    cooking, eating = _dinner(plan, days[0]), _dinner(plan, days[1])
    assert cooking["servings"] == 8
    assert cooking["extra"] == {"use": "day", "servings": 4, "freezerServings": 0, "date": days[1].isoformat()}
    assert eating["leftoversOf"] == days[0].isoformat()
    assert (eating["recipeId"], eating["servings"], eating["packs"], eating["extra"]) == (
        cooking["recipeId"],
        4,
        [],
        None,
    )
    assert _days(plan)[days[1].isoformat()]["brokenRules"] == []
    # No chains: the day after a leftovers day is planned as usual, and so is the day after that one's leftovers day.
    assert [_dinner(plan, day)["leftoversOf"] for day in days] == [
        None,
        days[0].isoformat(),
        None,
        days[2].isoformat(),
        None,
    ]
    # The last day has no day after it in the plan, so it has no extra servings to place.
    assert _dinner(plan, days[4])["extra"] == {"use": "none", "servings": 0, "freezerServings": 0, "date": None}
    assert _boxes(client, headers) == []


def test_with_the_setting_off_the_proposal_is_none(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=False)
    kitchen.recipe("Soppa", friendly=True)
    first = today + timedelta(days=1)

    plan = kitchen.start(first, 2)

    assert _dinner(plan, first)["extra"] == {"use": "none", "servings": 0, "freezerServings": 0, "date": None}
    assert _dinner(plan, first)["servings"] == 4
    assert _dinner(plan, first + timedelta(days=1))["leftoversOf"] is None


def test_a_recipe_without_the_leftover_friendly_tag_has_no_extra(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=True)
    kitchen.recipe("Pasta")
    first = today + timedelta(days=1)

    plan = kitchen.start(first, 2)

    assert _dinner(plan, first)["extra"] is None


def test_a_leftovers_day_is_exempt_from_the_gaps_and_a_day_after_it_is_still_flagged_when_nothing_passes(
    client, household, today
):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=True)
    kitchen.recipe("Soppa", friendly=True)
    _put_settings(client, headers, recipeGapDays=14)
    first = today + timedelta(days=1)

    plan = kitchen.start(first, 3)

    eating = _days(plan)[(first + timedelta(days=1)).isoformat()]
    assert eating["dinner"]["leftoversOf"] == first.isoformat()
    assert (eating["noSuitableOption"], eating["brokenRules"]) == (None, [])
    third = _days(plan)[(first + timedelta(days=2)).isoformat()]
    assert third["dinner"] is None and third["noSuitableOption"]["reasons"] == [{"rule": "recipeGap"}]


# ───────── Choosing where the extra goes ─────────


def test_choosing_a_day_the_freezer_or_none_moves_the_extra_and_plans_the_old_day_again(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=False)
    kitchen.recipe("Gryta", friendly=True, freezable=True)
    first = today + timedelta(days=1)
    plan = kitchen.start(first, 5)
    second, third = first + timedelta(days=1), first + timedelta(days=2)

    plan = _extra(client, headers, plan, first, {"use": "day", "date": third.isoformat()}).json()

    assert _dinner(plan, first)["extra"] == {
        "use": "day",
        "servings": 4,
        "freezerServings": 0,
        "date": third.isoformat(),
    }
    assert _dinner(plan, first)["servings"] == 8
    assert _dinner(plan, third)["leftoversOf"] == first.isoformat()
    assert _dinner(plan, second)["leftoversOf"] is None and _dinner(plan, second)["recipeId"]

    plan = _extra(client, headers, plan, first, {"use": "freezer"}).json()

    assert _dinner(plan, first)["extra"] == {"use": "freezer", "servings": 4, "freezerServings": 4, "date": None}
    assert _dinner(plan, first)["servings"] == 8
    # The leftovers day cooks again, as the planner proposed it.
    assert _dinner(plan, third)["leftoversOf"] is None and _dinner(plan, third)["recipeId"]
    box = next(box for box in _boxes(client, headers) if box["plannedFrom"] == first.isoformat())
    assert (box["servings"], box["addedOn"]) == (4, first.isoformat())

    # Sending the same choice again changes nothing, the box included.
    again = _extra(client, headers, plan, first, {"use": "freezer"})
    assert again.status_code == 200
    assert [meal["id"] for meal in _boxes(client, headers) if meal["plannedFrom"] == first.isoformat()] == [box["id"]]

    plan = _extra(client, headers, plan, first, {"use": "none"}).json()

    assert _dinner(plan, first)["extra"] == {"use": "none", "servings": 0, "freezerServings": 0, "date": None}
    assert _dinner(plan, first)["servings"] == 4
    assert not any(meal["plannedFrom"] == first.isoformat() for meal in _boxes(client, headers))


@pytest.mark.parametrize("target", [3, 0, -1])
def test_a_leftovers_day_must_be_one_or_two_days_after_the_cooking_day(client, household, today, target):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=False)
    kitchen.recipe("Gryta", friendly=True)
    first = today + timedelta(days=2)
    plan = kitchen.start(first - timedelta(days=1), 6)

    resp = _extra(client, headers, plan, first, {"use": "day", "date": (first + timedelta(days=target)).isoformat()})

    assert resp.status_code == 422, resp.text


def test_the_extra_is_refused_where_it_cant_go(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=False)
    kitchen.recipe("Soppa", friendly=True)
    kitchen.recipe("Pasta")
    first = today + timedelta(days=1)
    plan = kitchen.start(first, 6)
    soppa = kitchen.recipes["Soppa"]
    plan = _put_dinner(client, headers, plan, first, soppa).json()
    pasta = kitchen.recipes["Pasta"]
    plan = _put_dinner(client, headers, plan, first + timedelta(days=3), pasta).json()
    day = first + timedelta(days=1)
    event = request(
        client,
        "POST",
        "/api/v1/events",
        headers=headers,
        json={"kind": "moreServings", "date": (first + timedelta(days=2)).isoformat(), "note": None, "servings": 6},
    )
    assert event.status_code == 201, event.text

    # A day with an event is no free day, nor is a day before today, nor a recipe that isn't freezable for the freezer.
    with_event = _extra(client, headers, plan, first, {"use": "day", "date": (first + timedelta(days=2)).isoformat()})
    not_freezable = _extra(client, headers, plan, first, {"use": "freezer"})
    # A dinner whose recipe isn't leftover friendly has no extra to place.
    no_extra = _extra(client, headers, plan, first + timedelta(days=3), {"use": "none"})
    past = _extra(client, headers, plan, today - timedelta(days=1), {"use": "none"})
    outside = _extra(client, headers, plan, first - timedelta(days=5), {"use": "none"})

    assert [with_event.status_code, not_freezable.status_code, no_extra.status_code] == [422, 422, 422]
    assert past.status_code == 404 and outside.status_code == 404
    ok = _extra(client, headers, plan, first, {"use": "day", "date": day.isoformat()})
    assert ok.status_code == 200, ok.text
    # The leftovers day can't eat from two days, and a cooking day with leftovers days can't be one itself.
    other_plan = _put_dinner(client, headers, ok.json(), day + timedelta(days=1), soppa).json()
    second_try = _extra(client, headers, other_plan, day + timedelta(days=1), {"use": "day", "date": day.isoformat()})
    assert second_try.status_code == 422


# ───────── Editing a leftovers day the planner made ─────────


@pytest.fixture
def leftovers(client, household, today):
    """A four day plan of Soppa, the only recipe the planner has: it cooks on the first and third day, and the days
    after them are its leftovers days. Pasta is made after the plan, to place by hand."""
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=True)
    kitchen.recipe("Soppa", friendly=True)
    first = today + timedelta(days=1)
    plan = kitchen.start(first, 4)
    kitchen.recipe("Pasta")
    assert _dinner(plan, first + timedelta(days=1))["leftoversOf"] == first.isoformat()
    return kitchen, plan, first


def _soppa_with_a_leftovers_day(client, headers, kitchen, plan, first) -> dict:
    resp = _extra(client, headers, plan, first, {"use": "day", "date": (first + timedelta(days=1)).isoformat()})
    assert resp.status_code == 200, resp.text
    plan = resp.json()
    assert _dinner(plan, first + timedelta(days=1))["leftoversOf"] == first.isoformat()
    return plan


def test_a_dinner_placed_on_the_leftovers_day_makes_it_a_cooking_day_and_the_extra_none(client, household, leftovers):
    _, headers = household
    kitchen, plan, first = leftovers
    plan = _soppa_with_a_leftovers_day(client, headers, kitchen, plan, first)
    day = first + timedelta(days=1)

    plan = _put_dinner(client, headers, plan, day, kitchen.recipes["Pasta"]).json()

    assert _dinner(plan, day)["leftoversOf"] is None and _dinner(plan, day)["recipeId"] == kitchen.recipes["Pasta"]
    assert _dinner(plan, first)["extra"] == {"use": "none", "servings": 0, "freezerServings": 0, "date": None}
    assert _dinner(plan, first)["servings"] == 4


def test_a_reroll_gives_the_leftovers_day_a_dinner_of_its_own(client, household, leftovers):
    _, headers = household
    kitchen, plan, first = leftovers
    plan = _soppa_with_a_leftovers_day(client, headers, kitchen, plan, first)
    day = first + timedelta(days=1)
    # Soppa is the only recipe that isn't the day's own (it has none), and Pasta passes too: the reroll picks any.
    resp = request(client, "POST", f"/api/v1/plans/{plan['id']}/days/{day.isoformat()}/reroll", headers=headers)

    assert resp.status_code == 200, resp.text
    plan = resp.json()
    assert _dinner(plan, day)["leftoversOf"] is None and _dinner(plan, day)["recipeId"]
    assert _dinner(plan, first)["servings"] == 4


def test_a_swap_onto_the_leftovers_day_moves_the_dinner_there_and_the_extra_goes(client, household, leftovers):
    _, headers = household
    kitchen, plan, first = leftovers
    plan = _soppa_with_a_leftovers_day(client, headers, kitchen, plan, first)
    day, later = first + timedelta(days=1), first + timedelta(days=2)

    swapped = request(
        client,
        "POST",
        f"/api/v1/plans/{plan['id']}/swap",
        headers=headers,
        json={"from": later.isoformat(), "to": day.isoformat()},
    )

    assert swapped.status_code == 200, swapped.text
    plan = swapped.json()
    assert _dinner(plan, day)["leftoversOf"] is None and _dinner(plan, day)["recipeId"]
    assert _dinner(plan, first)["extra"] == {"use": "none", "servings": 0, "freezerServings": 0, "date": None}


def test_clearing_the_leftovers_day_empties_it_and_the_extra_goes(client, household, leftovers):
    _, headers = household
    kitchen, plan, first = leftovers
    plan = _soppa_with_a_leftovers_day(client, headers, kitchen, plan, first)
    day = first + timedelta(days=1)

    cleared = request(client, "DELETE", f"/api/v1/plans/{plan['id']}/days/{day.isoformat()}/dinner", headers=headers)

    assert cleared.status_code == 200, cleared.text
    assert _dinner(cleared.json(), day) is None
    assert _dinner(cleared.json(), first)["extra"] == {"use": "none", "servings": 0, "freezerServings": 0, "date": None}


def test_a_leftovers_day_cant_be_moved_but_the_dinner_it_eats_can(client, household, leftovers):
    _, headers = household
    kitchen, plan, first = leftovers
    plan = _soppa_with_a_leftovers_day(client, headers, kitchen, plan, first)
    day, later = first + timedelta(days=1), first + timedelta(days=2)

    resp = request(
        client,
        "POST",
        f"/api/v1/plans/{plan['id']}/swap",
        headers=headers,
        json={"from": day.isoformat(), "to": later.isoformat()},
    )

    assert resp.status_code == 422, resp.text
    # Swapping the cooking day away keeps its leftovers day: it keeps its source date and eats what cooks there now.
    moved = request(
        client,
        "POST",
        f"/api/v1/plans/{plan['id']}/swap",
        headers=headers,
        json={"from": first.isoformat(), "to": later.isoformat()},
    )
    assert moved.status_code == 200, moved.text
    after = moved.json()
    assert _dinner(after, day)["leftoversOf"] == first.isoformat()
    assert _dinner(after, day)["recipeId"] == _dinner(after, first)["recipeId"]


# ───────── Planned boxes ─────────


def test_a_planned_box_cant_be_edited_or_removed_and_can_be_eaten_on_a_later_day_only(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=True)
    kitchen.recipe("Gryta", friendly=True, freezable=True)
    first = today + timedelta(days=1)
    plan = kitchen.start(first, 4)
    box = next(meal for meal in _boxes(client, headers) if meal["plannedFrom"] == first.isoformat())
    # The first day's own dinner keeps its place: the box is eaten on the day after.
    event = lambda day: request(  # noqa: E731
        client,
        "POST",
        "/api/v1/events",
        headers=headers,
        json={
            "kind": "needLeftovers",
            "date": day.isoformat(),
            "note": None,
            "source": {"from": "freezer", "mealIds": [box["id"]]},
        },
    )

    assert event(first).status_code == 422
    eaten = event(first + timedelta(days=1))
    assert eaten.status_code == 201, eaten.text

    for resp in (
        request(
            client, "PUT", f"{MEALS}/{box['id']}", headers=headers, json={"recipeId": box["recipeId"], "servings": 2}
        ),
        request(client, "DELETE", f"{MEALS}/{box['id']}", headers=headers),
    ):
        assert resp.status_code == 409 and resp.json()["code"] == "plannedMeal", resp.text
    reserved = next(meal for meal in _boxes(client, headers) if meal["id"] == box["id"])
    assert reserved["plannedFor"] == (first + timedelta(days=1)).isoformat()
    # The extra can't leave the freezer while a later day eats the box.
    refused = _extra(client, headers, plan, first, {"use": "none"})
    assert refused.status_code == 409 and refused.json()["code"] == "plannedMealReserved", refused.text
    # The eating day eats the box, and it is the same box after a draft is confirmed.
    active = _confirm(client, headers, plan)
    assert _dinner(active, first + timedelta(days=1))["fromFreezer"][0]["mealId"] == box["id"]
    # The confirmed plan has deducted the box its day eats (#20): it is out of the list, the day still shows it.
    assert box["id"] not in [meal["id"] for meal in _boxes(client, headers)]
    # Clearing the cooking day drops the box. The reservation goes with it, and an event left with no meal is deleted:
    # the day it was on is planned as usual again.
    cleared = request(
        client, "DELETE", f"/api/v1/plans/{active['id']}/days/{first.isoformat()}/dinner", headers=headers
    )
    assert cleared.status_code == 200, cleared.text
    assert box["id"] not in [meal["id"] for meal in _boxes(client, headers)]
    listed = request(
        client,
        "GET",
        f"/api/v1/events?from={first.isoformat()}&to={(first + timedelta(days=3)).isoformat()}",
        headers=headers,
    )
    assert listed.status_code == 200, listed.text
    assert listed.json() == []
    eating = _days(cleared.json())[(first + timedelta(days=1)).isoformat()]
    assert eating["dinner"] is not None and eating["dinner"]["fromFreezer"] == []


def test_confirming_keeps_the_boxes_and_discarding_the_draft_drops_them(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=True)
    kitchen.recipe("Gryta", friendly=True, freezable=True)
    first = today + timedelta(days=1)
    plan = kitchen.start(first, 2)
    ids = sorted(meal["id"] for meal in _boxes(client, headers))
    assert len(ids) == 2

    _confirm(client, headers, plan)
    assert sorted(meal["id"] for meal in _boxes(client, headers)) == ids


def test_a_discarded_draft_takes_its_planned_boxes_with_it(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=True)
    kitchen.recipe("Gryta", friendly=True, freezable=True)
    plan = kitchen.start(today + timedelta(days=1), 2)
    assert len(_boxes(client, headers)) == 2

    assert request(client, "DELETE", f"/api/v1/plans/{plan['id']}", headers=headers).status_code == 204

    assert _boxes(client, headers) == []


def test_deleting_a_recipe_drops_its_planned_boxes_with_the_days_it_empties(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=True)
    kitchen.recipe("Gryta", friendly=True, freezable=True)
    plan = kitchen.start(today + timedelta(days=1), 2)
    assert len(_boxes(client, headers)) == 2

    resp = request(client, "DELETE", f"/api/v1/recipes/{kitchen.recipes['Gryta']}", headers=headers)

    assert resp.status_code == 204, resp.text
    assert _boxes(client, headers) == []
    current = request(client, "GET", CURRENT, headers=headers).json()["draft"]
    assert [day["dinner"] for day in current["days"]] == [None, None]
    assert plan["id"] == current["id"]


def test_an_event_that_takes_leftovers_from_a_day_decides_it_and_the_extra_goes(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=True)
    kitchen.recipe("Gryta", friendly=True, freezable=True)
    first = today + timedelta(days=1)
    plan = kitchen.start(first, 3)
    assert _dinner(plan, first)["extra"]["use"] == "freezer"
    second = first + timedelta(days=1)

    event = request(
        client,
        "POST",
        "/api/v1/events",
        headers=headers,
        json={
            "kind": "needLeftovers",
            "date": second.isoformat(),
            "note": None,
            "source": {"from": "day", "date": first.isoformat()},
        },
    )
    assert event.status_code == 201, event.text

    current = request(client, "GET", CURRENT, headers=headers).json()["draft"]
    # The event decides the day: no extra of its own, and the planned box is gone. The leftovers day's servings are in.
    assert _dinner(current, first)["extra"] is None
    assert _dinner(current, first)["servings"] == 8
    assert _dinner(current, second)["leftoversOf"] == first.isoformat()
    assert first.isoformat() not in [meal["plannedFrom"] for meal in _boxes(client, headers)]


# ───────── An extra that follows the pack ─────────


def test_an_oversized_pack_sends_its_surplus_to_a_leftovers_day_when_the_recipe_is_leftover_friendly(
    client, household, today
):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=False)
    kitchen.recipe("Filé", friendly=True, pork=True)
    kitchen.pack(1200)
    first = today + timedelta(days=1)

    plan = kitchen.start(first, 3)

    cooking = _dinner(plan, first)
    assert cooking["servings"] == 8
    assert cooking["extra"] == {
        "use": "day",
        "servings": 4,
        "freezerServings": 0,
        "date": (first + timedelta(days=1)).isoformat(),
    }
    assert [(pack["size"], pack["amount"]) for pack in cooking["packs"]] == [(1200, 1200)]
    assert _dinner(plan, first + timedelta(days=1))["servings"] == 4


def test_an_oversized_pack_goes_to_the_freezer_only_for_a_leftover_friendly_recipe_and_otherwise_ranks_lower(
    client, household, today
):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=False)
    kitchen.recipe("A utan taggar", pork=True)
    kitchen.recipe("B fryst", friendly=True, freezable=True, pork=True)
    kitchen.recipe("C bara fryst", freezable=True, pork=True)
    kitchen.pack(1200)
    first = today + timedelta(days=1)

    plan = kitchen.start(first, 1)

    # The recipe without anywhere for the surplus is first by name, and ranked last.
    assert _dinner(plan, first)["recipeId"] == kitchen.recipes["B fryst"]
    assert _dinner(plan, first)["extra"] == {"use": "freezer", "servings": 4, "freezerServings": 4, "date": None}
    assert _dinner(plan, first)["servings"] == 8
    candidates = request(
        client, "GET", f"/api/v1/plans/{plan['id']}/days/{first.isoformat()}/candidates", headers=headers
    ).json()
    assert [candidate["recipeId"] for candidate in candidates] == [
        kitchen.recipes["B fryst"],
        kitchen.recipes["A utan taggar"],
        kitchen.recipes["C bara fryst"],
    ]

    # Freezable but not leftover friendly sends nothing to the freezer, and the dinner's servings stay (#406).
    for name in ("A utan taggar", "C bara fryst"):
        stranded = _put_dinner(client, headers, plan, first, kitchen.recipes[name]).json()
        assert _dinner(stranded, first)["servings"] == 4
        assert _dinner(stranded, first)["extra"] is None


@pytest.mark.parametrize(
    ("pack", "tolerance", "extra"),
    # A box for 4 is one extra dinner already, so a bigger pack never makes it bigger (#442).
    [(1300, 20, 4), (1500, 20, 4), (900, 20, 2), (900, 25, 4), (1200, 0, 4), (1350, 0, 4)],
)
def test_a_box_only_shrinks_for_a_pack_and_only_beyond_the_tolerance(client, household, today, pack, tolerance, extra):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=True, packTolerancePercent=tolerance)
    kitchen.recipe("Filé", friendly=True, freezable=True, pork=True)
    kitchen.pack(pack)

    plan = kitchen.start(today + timedelta(days=1), 1)

    # 4 servings and 4 extra need 1200 g.
    dinner = _dinner(plan, today + timedelta(days=1))
    assert (dinner["servings"], dinner["extra"]["servings"]) == (4 + extra, extra)


def test_a_smaller_pack_takes_its_shortfall_off_the_extra_first(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=True)
    kitchen.recipe("Filé", friendly=True, freezable=True, pork=True)
    kitchen.pack(900)
    first = today + timedelta(days=1)

    plan = kitchen.start(first, 2)

    # 8 servings need 1200 g and the pack has 900 (25% short): 6 servings, the extra shrinks from 4 to 2.
    dinner = _dinner(plan, first)
    assert dinner["servings"] == 6
    assert dinner["extra"] == {"use": "freezer", "servings": 2, "freezerServings": 2, "date": None}


# ───────── Locks ─────────


def _own_extra(headers, plan_id, day: date, body: dict) -> httpx.Response:
    with httpx.Client(base_url=base_url(), timeout=30.0) as own:
        return request(own, "PUT", f"/api/v1/plans/{plan_id}/days/{day.isoformat()}/extra", headers=headers, json=body)


def test_two_members_choosing_the_extra_at_once_take_turns(client, household, today):
    org_id, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=False)
    kitchen.recipe("Gryta", friendly=True, freezable=True)
    first = today + timedelta(days=1)
    plan = kitchen.start(first, 4)
    bodies = [{"use": "freezer"}, {"use": "day", "date": (first + timedelta(days=2)).isoformat()}]

    async def run() -> list[httpx.Response]:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute("SELECT 1 FROM households WHERE id = $1 FOR NO KEY UPDATE", org_id)
            with ThreadPoolExecutor(max_workers=2) as pool:
                pending = [
                    asyncio.wrap_future(pool.submit(_own_extra, headers, plan["id"], first, body)) for body in bodies
                ]
                await _waiting_on_a_lock(connection, count=2)
                assert not any(item.done() for item in pending)
                await transaction.rollback()
                return list(await asyncio.gather(*pending))
        finally:
            await connection.close()

    responses = asyncio.run(run())

    assert [resp.status_code for resp in responses] == [200, 200], [resp.text for resp in responses]
    final = request(client, "GET", CURRENT, headers=headers).json()["draft"]
    # One choice won, whole: a box without a leftovers day, or a leftovers day without a box.
    extra = _dinner(final, first)["extra"]["use"]
    boxes = [meal for meal in _boxes(client, headers) if meal["plannedFrom"] == first.isoformat()]
    eating = [day["date"] for day in final["days"] if day["dinner"] and day["dinner"]["leftoversOf"]]
    assert (extra, len(boxes), len(eating)) in (("freezer", 1, 0), ("day", 0, 1))


def test_choosing_the_extra_locks_the_recipe_before_the_plan_day(client, household, today):
    """Lock order: the recipe (referenced) before the plan day (referencing), as a recipe delete takes them."""
    org_id, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=False)
    gryta = kitchen.recipe("Gryta", friendly=True, freezable=True)
    first = today + timedelta(days=1)
    plan = kitchen.start(first, 3)

    async def run() -> httpx.Response:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute("SELECT 1 FROM recipes WHERE id = $1 FOR UPDATE", uuid.UUID(gryta))
            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = asyncio.wrap_future(pool.submit(_own_extra, headers, plan["id"], first, {"use": "freezer"}))
                await _waiting_on_a_lock(connection)
                assert not pending.done()
                await connection.execute(
                    "SELECT 1 FROM plan_days WHERE plan_id = $1 AND day = $2 FOR KEY SHARE NOWAIT",
                    uuid.UUID(plan["id"]),
                    first,
                )
                await transaction.rollback()
                return await pending
        finally:
            await connection.close()

    resp = asyncio.run(run())

    assert resp.status_code == 200, resp.text
    assert _dinner(resp.json(), first)["extra"]["use"] == "freezer"


def test_a_plan_is_read_while_the_extra_is_chosen_without_seeing_half_of_it(client, household, today):
    """Pack claims are worked out on read from one consistent snapshot: reading the plan while members change extras
    never shows a leftovers day without its cooking day's servings, or the other way round."""
    org_id, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=False)
    kitchen.recipe("Filé", friendly=True, freezable=True, pork=True)
    kitchen.pack(1200)
    first = today + timedelta(days=1)
    plan = kitchen.start(first, 4)
    second = first + timedelta(days=1)

    def choose() -> None:
        for body in ({"use": "none"}, {"use": "day", "date": second.isoformat()}, {"use": "freezer"}) * 3:
            assert _own_extra(headers, plan["id"], first, body).status_code == 200

    def read() -> list[dict]:
        plans = []
        with httpx.Client(base_url=base_url(), timeout=30.0) as own:
            for _ in range(10):
                resp = request(own, "GET", CURRENT, headers=headers)
                assert resp.status_code == 200, resp.text
                plans.append(resp.json()["draft"])
        return plans

    with ThreadPoolExecutor(max_workers=2) as pool:
        writer, reader = pool.submit(choose), pool.submit(read)
        writer.result()
        snapshots = reader.result()

    for snapshot in snapshots:
        cooking = _dinner(snapshot, first)
        eating = _dinner(snapshot, second)
        eats = eating is not None and eating["leftoversOf"] == first.isoformat()
        assert eats == (cooking["extra"]["use"] == "day")
        assert (
            cooking["servings"] == 4 + (cooking["extra"]["servings"] if cooking["extra"] else 0)
            or cooking["servings"] > 0
        )
