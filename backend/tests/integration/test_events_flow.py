"""
Events end to end, against the database of the local compose stack: the rules for a day's events, and how the plans
follow them. Every response is checked against openapi/peach.yaml. Every test uses its own household. "Today" is the
database's date in Swedish time.
"""

import asyncio
import os
import uuid
from datetime import date, timedelta

import asyncpg
import httpx
import pytest

from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request, stash_worker_held

EVENTS = "/api/v1/events"


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


@pytest.fixture
def household(local_jwt_secret) -> tuple[str, dict[str, str]]:
    org_id = f"org_it_{uuid.uuid4().hex}"
    return org_id, {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_events', org_id)}"}


def _query(query: str, *args):
    async def run():
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            return await connection.fetch(query, *args)
        finally:
            await connection.close()

    return asyncio.run(run())


@pytest.fixture(scope="module")
def today() -> date:
    return _query("SELECT (now() AT TIME ZONE 'Europe/Stockholm')::date")[0][0]


def _recipes(client, headers, recipes: dict[str, dict]) -> dict[str, str]:
    """Main recipes by name, each with its own changes to a 30-minute recipe without tags. They share one ingredient."""
    suffix = uuid.uuid4().hex[:8]
    category = request(client, "POST", "/api/v1/store-categories", headers=headers, json={"name": f"Skafferi {suffix}"})
    assert category.status_code == 201, category.text
    ingredient = request(
        client,
        "POST",
        "/api/v1/ingredients",
        headers=headers,
        json={
            "name": f"Salt {suffix}",
            "storeCategoryId": category.json()["id"],
            "baseUnit": "g",
            "fresh": False,
            "canBeFrozen": False,
            "freezerMode": None,
            "thawDaysAhead": None,
            "isProtein": False,
            "proteinFamilyId": None,
        },
    )
    assert ingredient.status_code == 201, ingredient.text
    ids = {}
    for name, changes in recipes.items():
        body = {
            "name": name,
            "servings": 4,
            "cookingMinutes": 30,
            "lines": [{"ingredientId": ingredient.json()["id"], "amount": 5}],
            "instructions": None,
            "sourceUrl": None,
            "leftoverFriendly": False,
            "freezable": False,
            "specialTags": [],
            "mainProteinIngredientId": None,
            "emoji": None,
            "isSide": False,
            "sides": [],
        } | changes
        resp = request(client, "POST", "/api/v1/recipes", headers=headers, json=body)
        assert resp.status_code == 201, resp.text
        ids[name] = resp.json()["id"]
    return ids


def _meal(client, headers, recipe_id: str, servings: int) -> str:
    resp = request(
        client, "POST", "/api/v1/freezer-meals", headers=headers, json={"recipeId": recipe_id, "servings": servings}
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _event(day: date, kind: str, note: str | None = None, **fields) -> dict:
    return {"date": day.isoformat(), "kind": kind, "note": note} | fields


def _from_day(day: date) -> dict:
    return {"from": "day", "date": day.isoformat()}


def _from_freezer(*meal_ids: str) -> dict:
    return {"from": "freezer", "mealIds": list(meal_ids)}


def _add(client, headers, body: dict) -> dict:
    resp = request(client, "POST", EVENTS, headers=headers, json=body)
    assert resp.status_code == 201, resp.text
    event = resp.json()
    assert event.pop("unusedBought") is None
    return event


def _list(client, headers, first: date, last: date) -> list[dict]:
    resp = request(client, "GET", EVENTS, headers=headers, params={"from": first.isoformat(), "to": last.isoformat()})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _plan(client, headers, first: date, last: date) -> dict:
    resp = request(
        client,
        "POST",
        "/api/v1/plans",
        headers=headers,
        json={"firstDay": first.isoformat(), "lastDay": last.isoformat()},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _draft(client, headers) -> dict:
    resp = request(client, "GET", "/api/v1/plans/current", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()["draft"]


def _dinners(plan: dict) -> dict[str, dict | None]:
    return {day["date"]: day["dinner"] for day in plan["days"]}


def _code(resp: httpx.Response, status: int) -> str | None:
    assert resp.status_code == status, resp.text
    return resp.json().get("code")


def test_events_are_added_listed_changed_and_removed(client, household, today):
    _, headers = household
    _recipes(client, headers, {"Kräftor": {"specialTags": ["Kräftskiva"]}})
    day = today + timedelta(days=3)

    more = _add(client, headers, _event(day, "moreServings", "  Mormor kommer  ", servings=8))
    assert more == {**_event(day, "moreServings", "Mormor kommer", servings=8), "id": more["id"]}
    # A blank note is null, and the tag is stored as sent after trimming. Tags compare ignoring case.
    special = _add(client, headers, _event(day, "special", "   ", tag=" kräftskiva "))
    assert special["note"] is None
    assert special["tag"] == "kräftskiva"
    limited = _add(client, headers, _event(day, "limitedTime", maxMinutes=600))
    later = _add(client, headers, _event(day + timedelta(days=1), "noDinner"))

    assert _list(client, headers, today, day + timedelta(days=5)) == [more, special, limited, later]
    assert _list(client, headers, day + timedelta(days=1), day + timedelta(days=1)) == [later]
    assert _list(client, headers, today, today) == []

    # Changing an event may change its kind and its day.
    resp = request(
        client, "PUT", f"{EVENTS}/{limited['id']}", headers=headers, json=_event(day + timedelta(days=2), "noDinner")
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {**_event(day + timedelta(days=2), "noDinner"), "id": limited["id"], "unusedBought": None}

    assert request(client, "DELETE", f"{EVENTS}/{more['id']}", headers=headers).status_code == 200
    assert [event["id"] for event in _list(client, headers, today, day + timedelta(days=5))] == [
        special["id"],
        later["id"],
        limited["id"],
    ]
    unknown = uuid.uuid4()
    assert request(client, "DELETE", f"{EVENTS}/{unknown}", headers=headers).status_code == 404
    assert (
        request(client, "PUT", f"{EVENTS}/{unknown}", headers=headers, json=_event(day, "noDinner")).status_code == 404
    )


def test_invalid_events_are_422(client, household, today):
    org_id, headers = household
    recipes = _recipes(client, headers, {"Lasagne": {"freezable": True}})
    meal = _meal(client, headers, recipes["Lasagne"], 2)
    day = today + timedelta(days=3)
    invalid = [
        _event(today - timedelta(days=1), "noDinner"),
        _event(day, "moreServings", servings=51),
        _event(day, "moreServings", servings="8"),
        _event(day, "limitedTime", maxMinutes=0),
        _event(day, "noDinner", "x" * 61),
        _event(day, "special", tag="Fest"),
        _event(day, "special", tag="   "),
        _event(day, "needLeftovers", source=_from_day(today - timedelta(days=1))),
        _event(day, "needLeftovers", source=_from_day(day)),
        _event(day, "needLeftovers", source=_from_day(day - timedelta(days=3))),
        _event(day, "needLeftovers", source=_from_freezer()),
        _event(day, "needLeftovers", source=_from_freezer(meal, meal)),
        _event(day, "needLeftovers", source=_from_freezer(str(uuid.uuid4()))),
        _event(day, "needLeftovers", source={"from": "fridge"}),
        _event(day, "sometimes"),
        {"date": day.timetuple().tm_yday, "kind": "noDinner", "note": None},
    ]
    for body in invalid:
        resp = request(client, "POST", EVENTS, headers=headers, json=body)
        assert resp.status_code == 422, (body, resp.text)
    assert _list(client, headers, today, day) == []

    for params in ({"from": day.isoformat(), "to": today.isoformat()}, {"from": "2026-01-01", "to": "2027-01-02"}):
        assert request(client, "GET", EVENTS, headers=headers, params=params).status_code == 422

    # An event before today can't be changed or removed. Events only get there with time, so it is written directly.
    past = _query(
        "INSERT INTO events (household_id, day, kind) VALUES ($1, $2, 'noDinner') RETURNING id",
        org_id,
        today - timedelta(days=1),
    )[0]["id"]
    assert request(client, "DELETE", f"{EVENTS}/{past}", headers=headers).status_code == 422
    resp = request(client, "PUT", f"{EVENTS}/{past}", headers=headers, json=_event(day, "noDinner"))
    assert resp.status_code == 422
    assert [event["id"] for event in _list(client, headers, today - timedelta(days=1), day)] == [str(past)]


def test_a_day_takes_only_events_that_combine(client, household, today):
    _, headers = household
    recipes = _recipes(client, headers, {"Lasagne": {"freezable": True, "specialTags": ["Fest"]}})
    meal = _meal(client, headers, recipes["Lasagne"], 2)
    day = today + timedelta(days=2)

    _add(client, headers, _event(day, "moreServings", servings=6))
    assert _code(
        request(client, "POST", EVENTS, headers=headers, json=_event(day, "moreServings", servings=2)), 409
    ) == ("eventKindTaken")
    for clash in (_event(day, "noDinner"), _event(day, "needLeftovers", source=_from_freezer(meal))):
        assert _code(request(client, "POST", EVENTS, headers=headers, json=clash), 409) == "eventKindsClash"
    # More servings, limited time and special combine freely, and leftovers from a day go with more servings.
    _add(client, headers, _event(day, "special", tag="Fest"))
    _add(client, headers, _event(day, "limitedTime", maxMinutes=20))
    next_day = day + timedelta(days=1)
    _add(client, headers, _event(next_day, "needLeftovers", source=_from_day(day)))
    _add(client, headers, _event(next_day, "moreServings", servings=3))
    assert _code(
        request(client, "POST", EVENTS, headers=headers, json=_event(next_day, "special", tag="Fest")), 409
    ) == ("eventKindsClash")

    # Freezer leftovers and more servings don't share a day, in either order.
    freezer_day = day + timedelta(days=4)
    _add(client, headers, _event(freezer_day, "needLeftovers", source=_from_freezer(meal)))
    resp = request(client, "POST", EVENTS, headers=headers, json=_event(freezer_day, "moreServings", servings=2))
    assert _code(resp, 409) == "eventKindsClash"
    # The reserved meal can't be taken by another day.
    resp = request(
        client, "POST", EVENTS, headers=headers, json=_event(today, "needLeftovers", source=_from_freezer(meal))
    )
    assert _code(resp, 409) == "mealReserved"


def test_a_leftovers_source_day_must_cook(client, household, today):
    _, headers = household
    day = today + timedelta(days=1)
    leftovers = _add(client, headers, _event(day + timedelta(days=2), "needLeftovers", source=_from_day(day)))

    # The source day can't stop cooking while a day eats from it.
    for body in (_event(day, "noDinner"), _event(day, "needLeftovers", source=_from_day(today))):
        assert _code(request(client, "POST", EVENTS, headers=headers, json=body), 409) == "leftoversSourceInUse"

    # A day that doesn't cook can't be a source.
    no_dinner = _add(client, headers, _event(today, "noDinner"))
    resp = request(
        client,
        "POST",
        EVENTS,
        headers=headers,
        json=_event(day + timedelta(days=1), "needLeftovers", source=_from_day(today)),
    )
    assert _code(resp, 409) == "leftoversSourceNotCooking"

    # Moving the leftovers day away frees its source; the event itself never blocks its own change.
    resp = request(
        client,
        "PUT",
        f"{EVENTS}/{leftovers['id']}",
        headers=headers,
        json=_event(day + timedelta(days=2), "needLeftovers", "Rester", source=_from_day(day)),
    )
    assert resp.status_code == 200, resp.text
    assert request(client, "DELETE", f"{EVENTS}/{leftovers['id']}", headers=headers).status_code == 200
    _add(client, headers, _event(day, "noDinner"))
    assert request(client, "DELETE", f"{EVENTS}/{no_dinner['id']}", headers=headers).status_code == 200


def test_the_planner_follows_the_events(client, household, today):
    _, headers = household
    recipes = _recipes(
        client,
        headers,
        {
            "Snabbpasta": {"cookingMinutes": 15},
            "Gryta": {"cookingMinutes": 120},
            "Kräftor": {"specialTags": ["Kräftskiva"]},
            "Tårta": {"specialTags": ["Fest"]},
        },
    )
    d = [today + timedelta(days=offset) for offset in range(6)]
    _add(client, headers, _event(d[0], "limitedTime", maxMinutes=20))
    _add(client, headers, _event(d[0], "moreServings", servings=7))
    _add(client, headers, _event(d[1], "noDinner"))
    _add(client, headers, _event(d[2], "special", tag="KRÄFTSKIVA"))
    _add(client, headers, _event(d[3], "needLeftovers", source=_from_day(d[2])))
    _add(client, headers, _event(d[3], "moreServings", servings=2))
    _add(client, headers, _event(d[4], "needLeftovers", source=_from_day(d[2])))

    dinners = _dinners(_plan(client, headers, d[0], d[5]))
    fresh = {"side": None, "sides": [], "leftoversOf": None, "fromFreezer": [], "packs": [], "extra": None}
    assert dinners[d[0].isoformat()] == {
        "recipeId": recipes["Snabbpasta"],
        "recipeName": "Snabbpasta",
        "servings": 7,
        **fresh,
    }
    assert dinners[d[1].isoformat()] is None
    # The cooking day is cooked bigger by both leftovers days: 4 + 2 + 4.
    assert dinners[d[2].isoformat()] == {
        "recipeId": recipes["Kräftor"],
        "recipeName": "Kräftor",
        "servings": 10,
        **fresh,
    }
    for day, servings in ((d[3], 2), (d[4], 4)):
        assert dinners[day.isoformat()] == {
            "recipeId": recipes["Kräftor"],
            "recipeName": "Kräftor",
            "servings": servings,
            "side": None,
            "sides": [],
            "leftoversOf": d[2].isoformat(),
            "fromFreezer": [],
            "packs": [],
            "extra": None,
        }
    # A recipe with a special tag never fills an ordinary day, and Snabbpasta is kept away by the recipe gap.
    assert dinners[d[5].isoformat()] == {"recipeId": recipes["Gryta"], "recipeName": "Gryta", "servings": 4, **fresh}


def _planned_for(client, headers) -> dict[str, str | None]:
    """Each freezer meal's id and the day it is reserved for."""
    groups = request(client, "GET", "/api/v1/freezer-meals", headers=headers).json()
    return {meal["id"]: meal["plannedFor"] for group in groups for meal in group["meals"]}


def test_a_freezer_day_eats_its_reserved_meals(client, household, today):
    org_id, headers = household
    recipes = _recipes(client, headers, {"Lasagne": {"freezable": True}, "Soppa": {"freezable": True}})
    lasagne = _meal(client, headers, recipes["Lasagne"], 2)
    soup = _meal(client, headers, recipes["Soppa"], 3)
    day = today + timedelta(days=1)
    event = _add(client, headers, _event(day, "needLeftovers", source=_from_freezer(soup, lasagne)))

    assert _planned_for(client, headers) == {lasagne: day.isoformat(), soup: day.isoformat()}

    plan = _plan(client, headers, today, day)
    assert _dinners(plan)[day.isoformat()] == {
        "recipeId": recipes["Soppa"],
        "recipeName": "Soppa",
        "servings": 5,
        "side": None,
        "sides": [],
        "leftoversOf": None,
        "fromFreezer": [
            {"mealId": soup, "recipeId": recipes["Soppa"], "recipeName": "Soppa", "servings": 3},
            {"mealId": lasagne, "recipeId": recipes["Lasagne"], "recipeName": "Lasagne", "servings": 2},
        ],
        "packs": [],
        "extra": None,
    }

    # A reserved meal can't be changed or removed until its day lets go of it (#239).
    for method, body in (("PUT", {"recipeId": recipes["Soppa"], "servings": 1}), ("DELETE", None)):
        refused = request(client, method, f"/api/v1/freezer-meals/{soup}", headers=headers, json=body)
        assert refused.status_code == 409 and refused.json()["code"] == "mealReserved", refused.text
    # A meal that is gone anyway (the table is changed directly) leaves the day with what is left.
    _query("DELETE FROM freezer_meals WHERE id = $1", uuid.UUID(lasagne))
    dinner = _dinners(_draft(client, headers))[day.isoformat()]
    assert dinner["servings"] == 3
    assert [portion["mealId"] for portion in dinner["fromFreezer"]] == [soup]
    assert _list(client, headers, day, day)[0]["source"] == _from_freezer(soup)

    # Changing the event's meals frees the old one, and removing the event frees them all.
    meal = _meal(client, headers, recipes["Lasagne"], 2)
    resp = request(
        client,
        "PUT",
        f"{EVENTS}/{event['id']}",
        headers=headers,
        json=_event(day, "needLeftovers", source=_from_freezer(meal)),
    )
    assert resp.status_code == 200, resp.text
    assert _planned_for(client, headers) == {soup: None, meal: day.isoformat()}
    assert request(client, "DELETE", f"{EVENTS}/{event['id']}", headers=headers).status_code == 200
    assert _planned_for(client, headers) == {soup: None, meal: None}

    # With none of its meals left, the day has no dinner. The stash worker's next pass removes such an event.
    _add(client, headers, _event(day, "needLeftovers", source=_from_freezer(soup)))
    with stash_worker_held(org_id):
        _query("DELETE FROM freezer_meals WHERE id = $1", uuid.UUID(soup))
        assert _dinners(_draft(client, headers))[day.isoformat()] is None


def test_an_event_change_proposes_its_days_again_and_keeps_the_others(client, household, today):
    org_id, headers = household
    _recipes(client, headers, {name: {} for name in ("A", "B", "C", "D", "E", "F", "G")})
    _recipes(client, headers, {"Kräftor": {"specialTags": ["Kräftskiva"]}})
    d = [today + timedelta(days=offset) for offset in range(4)]
    before = _dinners(_plan(client, headers, d[0], d[3]))

    special = _add(client, headers, _event(d[1], "special", tag="Kräftskiva"))
    after = _dinners(_draft(client, headers))
    assert after[d[1].isoformat()]["recipeName"] == "Kräftor"
    assert {day: after[day] for day in after if day != d[1].isoformat()} == {
        day: before[day] for day in before if day != d[1].isoformat()
    }

    # Moving the event proposes both days again: the old day gets an ordinary recipe, the new day the special one.
    resp = request(
        client, "PUT", f"{EVENTS}/{special['id']}", headers=headers, json=_event(d[2], "special", tag="Kräftskiva")
    )
    assert resp.status_code == 200, resp.text
    moved = _dinners(_draft(client, headers))
    assert moved[d[1].isoformat()]["recipeName"] not in ("Kräftor", None)
    assert moved[d[2].isoformat()]["recipeName"] == "Kräftor"
    assert moved[d[0].isoformat()] == before[d[0].isoformat()]
    assert moved[d[3].isoformat()] == before[d[3].isoformat()]

    # A note-only change leaves the plan as it is.
    resp = request(
        client,
        "PUT",
        f"{EVENTS}/{special['id']}",
        headers=headers,
        json=_event(d[2], "special", "Midsommar", tag="Kräftskiva"),
    )
    assert resp.status_code == 200, resp.text
    assert _dinners(_draft(client, headers)) == moved

    # The active plan follows too: noDinner empties the day, and removing it brings a dinner back.
    assert (
        request(client, "POST", f"/api/v1/plans/{_draft(client, headers)['id']}/confirm", headers=headers).status_code
        == 200
    )
    no_dinner = _add(client, headers, _event(d[3], "noDinner"))
    active = request(client, "GET", "/api/v1/plans/current", headers=headers).json()["active"]
    assert _dinners(active)[d[3].isoformat()] is None
    stored = _query("SELECT recipe_id, servings FROM plan_days WHERE household_id = $1 AND day = $2", org_id, d[3])
    assert [tuple(row) for row in stored] == [(None, None)]
    assert request(client, "DELETE", f"{EVENTS}/{no_dinner['id']}", headers=headers).status_code == 200
    active = request(client, "GET", "/api/v1/plans/current", headers=headers).json()["active"]
    assert _dinners(active)[d[3].isoformat()] is not None


def test_a_leftovers_day_outside_its_cooking_days_plan_has_no_dinner(client, household, today):
    _, headers = household
    _recipes(client, headers, {"A": {}, "B": {}})
    day = today + timedelta(days=1)
    # The cooking day is today, but the plan starts tomorrow.
    _add(client, headers, _event(day, "needLeftovers", source=_from_day(today)))
    plan = _plan(client, headers, day, day + timedelta(days=1))
    dinners = _dinners(plan)
    assert dinners[day.isoformat()] is None
    assert dinners[(day + timedelta(days=1)).isoformat()]["servings"] == 4


def test_events_are_scoped_to_the_household(client, household, local_jwt_secret, today):
    _, headers = household
    event = _add(client, headers, _event(today, "noDinner"))
    other = f"org_it_{uuid.uuid4().hex}"
    other_headers = {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_events', other)}"}

    assert _list(client, other_headers, today, today) == []
    assert request(client, "DELETE", f"{EVENTS}/{event['id']}", headers=other_headers).status_code == 404
    resp = request(client, "PUT", f"{EVENTS}/{event['id']}", headers=other_headers, json=_event(today, "noDinner"))
    assert resp.status_code == 404
    # Another household's meal is not in this household's freezer.
    recipes = _recipes(client, other_headers, {"Lasagne": {"freezable": True}})
    theirs = _meal(client, other_headers, recipes["Lasagne"], 2)
    resp = request(
        client, "POST", EVENTS, headers=headers, json=_event(today, "needLeftovers", source=_from_freezer(theirs))
    )
    assert resp.status_code == 422


def test_event_days_say_why_they_are_empty_and_leftovers_days_make_their_own_side(client, household, today):
    _, headers = household
    # Gryta has a side, so the planner picks it. It is freezable, so a box of it can be eaten from the freezer.
    category = request(client, "POST", "/api/v1/store-categories", headers=headers, json={"name": "Grönt"})
    broccoli = request(
        client,
        "POST",
        "/api/v1/ingredients",
        headers=headers,
        json={
            "name": "Broccoli",
            "storeCategoryId": category.json()["id"],
            "baseUnit": "g",
            "fresh": True,
            "canBeFrozen": False,
            "freezerMode": None,
            "thawDaysAhead": None,
            "isProtein": False,
            "proteinFamilyId": None,
        },
    )
    assert broccoli.status_code == 201, broccoli.text
    side = {"kind": "ingredient", "ingredientId": broccoli.json()["id"]}
    recipes = _recipes(client, headers, {"Gryta": {"cookingMinutes": 60, "freezable": True, "sides": [side]}})
    _recipes(client, headers, {"Kräftor": {"specialTags": ["Kräftskiva"], "cookingMinutes": 45}})
    meal = _meal(client, headers, recipes["Gryta"], 2)
    d = [today + timedelta(days=offset) for offset in range(5)]
    _add(client, headers, _event(d[1], "needLeftovers", source=_from_day(d[0])))
    _add(client, headers, _event(d[2], "needLeftovers", source=_from_freezer(meal)))
    _add(client, headers, _event(d[3], "limitedTime", maxMinutes=10))
    _add(client, headers, _event(d[4], "special", tag="Kräftskiva"))
    _add(client, headers, _event(d[4], "limitedTime", maxMinutes=30))

    plan = _plan(client, headers, d[0], d[4])
    days = {day["date"]: day for day in plan["days"]}
    assert days[d[0].isoformat()]["dinner"]["side"] == side
    # The leftovers day and the freezer day make the side themselves: a plain ingredient isn't eaten as leftovers.
    assert days[d[1].isoformat()]["dinner"] == {
        "recipeId": recipes["Gryta"],
        "recipeName": "Gryta",
        "servings": 4,
        "side": side,
        "sides": [{**side, "always": False, "amount": None, "leftovers": False}],
        "leftoversOf": d[0].isoformat(),
        "fromFreezer": [],
        "packs": [],
        "extra": None,
    }
    assert days[d[2].isoformat()]["dinner"]["side"] == side
    assert [days[day.isoformat()]["noSuitableOption"] for day in d[:3]] == [None, None, None]
    # The event's limit is the reason, on an ordinary day and on a special day whose tagged recipe is too slow.
    assert days[d[3].isoformat()] == {
        "date": d[3].isoformat(),
        "dinner": None,
        # Gryta is too slow, and it was also planned three days before.
        "noSuitableOption": {
            "reasons": [{"rule": "limitedTime", "maxMinutes": 10, "side": None}, {"rule": "recipeGap"}]
        },
        "brokenRules": [],
    }
    assert days[d[4].isoformat()]["noSuitableOption"] == {
        "reasons": [{"rule": "limitedTime", "maxMinutes": 30, "side": None}]
    }

    # The deprecated route changes only a cooking day's side, and the leftovers day keeps the one it makes itself.
    for day in (d[1], d[2]):
        resp = request(
            client,
            "PUT",
            f"/api/v1/plans/{plan['id']}/days/{day.isoformat()}/side",
            headers=headers,
            json={"side": None},
        )
        assert resp.status_code == 422, resp.text
    resp = request(
        client, "PUT", f"/api/v1/plans/{plan['id']}/days/{d[0].isoformat()}/side", headers=headers, json={"side": None}
    )
    assert resp.status_code == 200, resp.text
    after = {day["date"]: day["dinner"] for day in resp.json()["days"]}
    assert after[d[0].isoformat()]["side"] is None
    assert after[d[1].isoformat()]["side"] == side

    # An event on a day that was flagged clears the flag: a no-dinner day is never No suitable option.
    limited = _list(client, headers, d[3], d[3])[0]
    resp = request(client, "PUT", f"{EVENTS}/{limited['id']}", headers=headers, json=_event(d[3], "noDinner"))
    assert resp.status_code == 200, resp.text
    day = next(day for day in _draft(client, headers)["days"] if day["date"] == d[3].isoformat())
    assert day == {"date": d[3].isoformat(), "dinner": None, "noSuitableOption": None, "brokenRules": []}
