"""Which ready-made meals a day can eat, end to end (#434): what `getSlotReadyMeals` lists, `createEvent` takes, against
the database of the local compose stack. Every response is checked against openapi/peach.yaml. Every test uses its own
household."""

import uuid
from datetime import date, timedelta

import httpx
import pytest

from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request
from tests.integration.test_leftover_days_flow import Kitchen, _boxes, _confirm, _dinner, _extra, _put_dinner
from tests.integration.test_plans_flow import _put_settings, _query

EVENTS = "/api/v1/events"


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


@pytest.fixture
def headers(local_jwt_secret) -> dict[str, str]:
    token = mint_local_token(local_jwt_secret, "user_it_slot_ready", f"org_it_{uuid.uuid4().hex}")
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def kitchen(client, headers) -> Kitchen:
    """A day of its own has 3 servings here."""
    kitchen = Kitchen(client, headers, defaultServings=3)
    kitchen.recipe("Ägg", freezable=True, minutes=60)
    kitchen.recipe("Lasagne", freezable=True, minutes=60)
    return kitchen


@pytest.fixture(scope="module")
def tomorrow() -> date:
    return _query("SELECT (now() AT TIME ZONE 'Europe/Stockholm')::date")[0][0] + timedelta(days=1)


def _box(kitchen: Kitchen, recipe: str, servings: int) -> str:
    return kitchen._post("/api/v1/freezer-meals", {"recipeId": kitchen.recipes[recipe], "servings": servings})["id"]


def _event(kitchen: Kitchen, day: date, kind: str, **fields) -> httpx.Response:
    body = {"date": day.isoformat(), "kind": kind, "note": None} | fields
    return request(kitchen.client, "POST", EVENTS, headers=kitchen.headers, json=body)


def _eat(kitchen: Kitchen, day: date, meal_ids: list[str]) -> httpx.Response:
    return _event(kitchen, day, "needLeftovers", source={"from": "freezer", "mealIds": meal_ids})


def _ready(kitchen: Kitchen, plan_id: str, day: date) -> httpx.Response:
    return request(
        kitchen.client, "GET", f"/api/v1/plans/{plan_id}/days/{day.isoformat()}/ready-meals", headers=kitchen.headers
    )


def _read(kitchen: Kitchen, plan: dict, day: date) -> dict:
    resp = _ready(kitchen, plan["id"], day)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _entry(kitchen: Kitchen, recipe: str, meal_ids: list[str], servings: int, available: int) -> dict:
    return {
        "recipeId": kitchen.recipes[recipe],
        "mealIds": meal_ids,
        "servings": servings,
        "availableServings": available,
    }


def test_the_listed_boxes_can_be_eaten_and_are_then_gone_for_other_days(kitchen, tomorrow):
    egg = _box(kitchen, "Ägg", 2)
    first, second, third = (_box(kitchen, "Lasagne", 2) for _ in range(3))
    plan = kitchen.start(tomorrow, 3)
    lasagne = _entry(kitchen, "Lasagne", [first, second], 4, 6)
    eggs = _entry(kitchen, "Ägg", [egg], 2, 2)  # not enough for the day, and listed anyway
    before = _boxes(kitchen.client, kitchen.headers)

    # By name, Ä after L.
    assert _read(kitchen, plan, tomorrow) == {"meals": [lasagne, eggs], "refusal": None}
    assert _boxes(kitchen.client, kitchen.headers) == before

    assert _eat(kitchen, tomorrow, lasagne["mealIds"]).status_code == 201
    taken = _read(kitchen, plan, tomorrow)
    assert taken["meals"] == []
    assert taken["refusal"]["code"] == "eventKindTaken"
    assert taken["refusal"]["event"] == {"date": tomorrow.isoformat(), "kind": "needLeftovers"}
    other = _read(kitchen, plan, tomorrow + timedelta(days=1))
    assert other == {"meals": [_entry(kitchen, "Lasagne", [third], 2, 2), eggs], "refusal": None}


def test_a_day_with_more_servings_says_why_it_cant(kitchen, tomorrow):
    box = _box(kitchen, "Lasagne", 4)
    plan = kitchen.start(tomorrow, 2)
    assert _event(kitchen, tomorrow, "moreServings", servings=8).status_code == 201

    answer = _read(kitchen, plan, tomorrow)

    problem = _eat(kitchen, tomorrow, [box])
    assert problem.status_code == 409
    assert answer == {
        "meals": [],
        "refusal": {
            "code": problem.json()["code"],
            "detail": problem.json()["detail"],
            "event": {"date": tomorrow.isoformat(), "kind": "moreServings"},
        },
    }
    assert answer["refusal"]["code"] == "eventKindsClash"


def test_a_day_without_cooking_gets_a_recipe_that_needs_cooking(kitchen, tomorrow):
    plan = kitchen.start(tomorrow, 2)
    assert _event(kitchen, tomorrow, "noCooking").status_code == 201
    box = _box(kitchen, "Lasagne", 4)  # added after, so the planner didn't take it

    path = f"/api/v1/plans/{plan['id']}/days/{tomorrow.isoformat()}/candidates"
    assert request(kitchen.client, "GET", path, headers=kitchen.headers).json() == []
    assert _read(kitchen, plan, tomorrow)["meals"] == [_entry(kitchen, "Lasagne", [box], 4, 4)]
    assert _eat(kitchen, tomorrow, [box]).status_code == 201


def test_boxes_the_planner_gave_a_day_are_listed_for_that_day_only(kitchen, tomorrow):
    """In the draft, and in the active plan, where they are out of the freezer list."""
    box = _box(kitchen, "Lasagne", 4)
    assert _event(kitchen, tomorrow, "limitedTime", maxMinutes=10).status_code == 201
    plan = kitchen.start(tomorrow, 2)
    assert [portion["mealId"] for portion in _dinner(plan, tomorrow)["fromFreezer"]] == [box]
    events = request(
        kitchen.client,
        "GET",
        f"{EVENTS}?from={tomorrow.isoformat()}&to={tomorrow.isoformat()}",
        headers=kitchen.headers,
    ).json()
    # The limited time is in the way.
    assert _read(kitchen, plan, tomorrow)["refusal"]["event"]["kind"] == "limitedTime"
    other = tomorrow + timedelta(days=1)
    assert _read(kitchen, plan, other) == {"meals": [], "refusal": None}

    _confirm(kitchen.client, kitchen.headers, plan)
    assert _boxes(kitchen.client, kitchen.headers) == []
    _put_settings(
        kitchen.client,
        kitchen.headers,
        proteinGapDays=0,
        proteinFamilyGapDays=0,
        recipeGapDays=0,
        defaultServings=3,
        maxCookingMinutes=dict.fromkeys(
            ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"), 10
        ),
    )
    # The day keeps its boxes without the event, since no recipe fits the weekday either.
    gone = request(kitchen.client, "DELETE", f"{EVENTS}/{events[0]['id']}", headers=kitchen.headers)
    assert gone.status_code == 200
    assert _boxes(kitchen.client, kitchen.headers) == []
    assert _read(kitchen, plan, tomorrow)["meals"] == [_entry(kitchen, "Lasagne", [box], 4, 4)]
    assert _read(kitchen, plan, other)["meals"] == []
    assert _eat(kitchen, tomorrow, [box]).status_code == 201


def test_a_planned_box_is_listed_only_after_the_day_that_makes_it(client, headers, tomorrow):
    kitchen = Kitchen(client, headers, defaultServings=3)
    kitchen.recipe("Gryta", friendly=True, freezable=True)
    plan = kitchen.start(tomorrow, 3)
    days = [tomorrow + timedelta(days=offset) for offset in range(3)]
    assert _put_dinner(client, headers, plan, days[1], kitchen.recipes["Gryta"]).status_code == 200
    assert _extra(client, headers, plan, days[1], {"use": "freezer"}).status_code == 200
    [box] = _boxes(client, headers)
    assert box["plannedFrom"] == days[1].isoformat()

    assert [_read(kitchen, plan, day)["meals"] for day in days[:2]] == [[], []]
    [meal] = _read(kitchen, plan, days[2])["meals"]
    assert meal == _entry(kitchen, "Gryta", [box["id"]], box["servings"], box["servings"])
    assert [_eat(kitchen, day, meal["mealIds"]).status_code for day in days] == [422, 422, 201]


def test_only_the_households_own_plan_and_its_days(client, kitchen, tomorrow, local_jwt_secret):
    box = _box(kitchen, "Lasagne", 4)
    plan = kitchen.start(tomorrow, 2)
    assert _ready(kitchen, plan["id"], tomorrow + timedelta(days=2)).status_code == 404

    token = mint_local_token(local_jwt_secret, "user_it_slot_ready", f"org_it_{uuid.uuid4().hex}")
    other = Kitchen(client, {"Authorization": f"Bearer {token}"})
    other.recipe("Soppa")
    assert _ready(other, plan["id"], tomorrow).status_code == 404
    theirs = other.start(tomorrow, 2)
    assert _read(other, theirs, tomorrow) == {"meals": [], "refusal": None}
    assert _read(kitchen, plan, tomorrow)["meals"] == [_entry(kitchen, "Lasagne", [box], 4, 4)]
