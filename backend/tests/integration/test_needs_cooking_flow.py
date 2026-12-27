"""
Which sides of a planned dinner need cooking (#413) end to end, against the database of the local compose stack: on
every kind of day, and wherever a dinner is answered. Every response is checked against openapi/peach.yaml. Every test
uses its own household, with one main whose sides are always served, so the planner has nothing to pick between.
"Today" is the database's date in Swedish time.
"""

import uuid
from datetime import date, timedelta

import httpx
import pytest

from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url
from tests.integration.test_no_cooking_flow import DAYS, RULE, Home
from tests.integration.test_plans_flow import _query

SIDES = ["Coleslaw", "Mos", "Tomatsallad", "Gurka"]
MADE = {"Coleslaw": True, "Mos": True, "Tomatsallad": False, "Gurka": False}


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


@pytest.fixture
def home(client, local_jwt_secret) -> Home:
    """`Home`'s side recipes, with Jerk Pork: always Coleslaw (15 minutes, leftover friendly), Mos (30 minutes),
    Tomatsallad (0 minutes) and Gurka, a plain ingredient."""
    org_id = f"org_it_{uuid.uuid4().hex}"
    token = mint_local_token(local_jwt_secret, "user_it_needs_cooking", org_id)
    home = Home(client, {"Authorization": f"Bearer {token}"})
    home.make("Jerk Pork", always=SIDES)
    return home


@pytest.fixture(scope="module")
def today() -> date:
    return _query("SELECT (now() AT TIME ZONE 'Europe/Stockholm')::date")[0][0]


@pytest.fixture
def tomorrow(today) -> date:
    return today + timedelta(days=1)


def _needs(home: Home, dinner: dict) -> dict[str, bool]:
    """The dinner's sides by name, and whether each needs cooking."""
    names = {i: name for name, i in (*home.recipes.items(), *home.ingredients.items())}
    return {names[side.get("recipeId") or side["ingredientId"]]: side["needsCooking"] for side in dinner["sides"]}


def _on(plan: dict, day: date) -> dict:
    return next(planned for planned in plan["days"] if planned["date"] == day.isoformat())["dinner"]


def _sides_path(plan: dict, day: date) -> str:
    return f"/api/v1/plans/{plan['id']}/days/{day.isoformat()}/sides"


def _set_minutes(home: Home, name: str, line: str, minutes: int) -> None:
    body = home.body(name, line, is_side=True, minutes=minutes, leftoverFriendly=name == "Coleslaw")
    home._send("PUT", f"/api/v1/recipes/{home.recipes[name]}", body, 200)


def test_a_cooking_day_says_it_in_every_answer_and_follows_the_recipes(home, today):
    period = {"firstDay": today.isoformat(), "lastDay": today.isoformat()}
    draft = home._send("POST", "/api/v1/plans", period, 201)
    assert _needs(home, _on(draft, today)) == MADE
    assert _needs(home, _on(home._send("GET", "/api/v1/plans/current", None, 200)["draft"], today)) == MADE
    plan = home._send("POST", f"/api/v1/plans/{draft['id']}/confirm", None, 200)
    assert _needs(home, _on(plan, today)) == MADE
    listed = home._send("GET", f"{DAYS}?from={today.isoformat()}&to={today.isoformat()}", None, 200)
    assert [_needs(home, day["dinner"]) for day in listed] == [MADE]

    _set_minutes(home, "Mos", "Potatis", 0)
    _set_minutes(home, "Tomatsallad", "Tomat", 5)

    changed = {**MADE, "Mos": False, "Tomatsallad": True}
    assert _needs(home, home.day(today)["dinner"]) == changed


def test_a_leftovers_day_cooks_only_the_sides_it_makes(home, today, tomorrow):
    home.settings(alwaysMakeLeftovers=True)
    plan = home.plan(today, 2)
    assert _on(plan, tomorrow)["leftoversOf"] == today.isoformat()
    assert home.sides(tomorrow) == {"Coleslaw": True, "Mos": False, "Tomatsallad": False, "Gurka": False}
    assert _needs(home, _on(plan, today)) == MADE
    assert _needs(home, _on(plan, tomorrow)) == {**MADE, "Coleslaw": False}

    def switched(**leftovers: bool) -> dict[str, bool]:
        """The day's sides sent back as they were read, with the opposite `needsCooking`, which is ignored."""
        read = home.day(tomorrow)["dinner"]["sides"]
        names = {home.recipes[name]: value for name, value in leftovers.items()}
        sides = [
            {**side, "needsCooking": not side["needsCooking"], "leftovers": names.get(side.get("recipeId"), False)}
            for side in read
        ]
        answer = home._send("PUT", _sides_path(plan, tomorrow), {"sides": sides}, 200)
        assert _needs(home, _on(answer, today)) == MADE
        return _needs(home, _on(answer, tomorrow))

    assert switched(Coleslaw=True, Mos=True, Tomatsallad=True) == dict.fromkeys(SIDES, False)
    assert switched() == MADE
    assert _needs(home, home.day(tomorrow)["dinner"]) == MADE


@pytest.mark.parametrize("by_event", [True, False])
def test_a_freezer_day_cooks_its_sides(home, today, by_event):
    freezable = home.body("Jerk Pork", always=SIDES, freezable=True)
    home._send("PUT", f"/api/v1/recipes/{home.recipes['Jerk Pork']}", freezable, 200)
    box = home._send("POST", "/api/v1/freezer-meals", {"recipeId": home.recipes["Jerk Pork"], "servings": 3}, 201)
    if by_event:
        home.event(today, "needLeftovers", source={"from": "freezer", "mealIds": [box["id"]]})
    else:
        # Too slow to cook today, and none of the sides are.
        _set_minutes(home, "Mos", "Potatis", 20)
        home.event(today, "limitedTime", maxMinutes=20)

    dinner = _on(home.plan(today, 1), today)

    assert [meal["mealId"] for meal in dinner["fromFreezer"]] == [box["id"]]
    assert _needs(home, dinner) == MADE


def test_a_day_without_cooking_has_the_same_sides_as_its_rule(home, today, tomorrow):
    home.leftovers(tomorrow, today)
    home.event(tomorrow)
    plan = home.plan(today, 2)

    assert _needs(home, _on(plan, tomorrow)) == {**MADE, "Coleslaw": False}
    mash = {"recipeId": home.recipes["Mos"], "cookingMinutes": 30}
    assert home.day(tomorrow)["brokenRules"] == [{**RULE, "sides": [mash]}]

    sides = [{**home.side(name), "leftovers": name == "Mos"} for name in SIDES]
    home._send("PUT", _sides_path(plan, tomorrow), {"sides": sides}, 200)

    assert _needs(home, home.day(tomorrow)["dinner"]) == {**MADE, "Mos": False}
    slaw = {"recipeId": home.recipes["Coleslaw"], "cookingMinutes": 15}
    assert home.day(tomorrow)["brokenRules"] == [{**RULE, "sides": [slaw]}]


def test_a_hand_added_dinner_says_it_too(home, today):
    path = f"{DAYS}/{today.isoformat()}/dinner"
    added = home._send("PUT", path, {"recipeId": home.recipes["Jerk Pork"]}, 200)
    listing = f"{DAYS}?from={today.isoformat()}&to={today.isoformat()}"

    assert _needs(home, added["dinner"]) == MADE
    assert [_needs(home, day["dinner"]) for day in home._send("GET", listing, None, 200)] == [MADE]

    # A main that needs no cooking keeps its dinner when the day gets the event, with the sides it had.
    toast = home.make("Toast", "Bröd", minutes=0, always=["Mos", "Tomatsallad"])
    home._send("PUT", path, {"recipeId": toast}, 200)
    home.event(today)
    [day] = home._send("GET", listing, None, 200)
    assert _needs(home, day["dinner"]) == {"Mos": True, "Tomatsallad": False}
