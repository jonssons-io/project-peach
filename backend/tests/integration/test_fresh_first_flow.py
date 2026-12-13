"""Fresh-first ordering end to end (#23), against the database of the local compose stack. The stack runs with the
default windows (FRESH_EARLY_MAX_DAYS 7, FRESH_LATE_MIN_DAYS 8): every day of a weekly cycle is early, so recipes with
a fresh ingredient are favoured on every day. The late window is tested in the unit tests, with the windows changed.
Every response is checked against openapi/peach.yaml. Every test uses its own household."""

import uuid
from datetime import date, timedelta

import httpx
import pytest

from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request
from tests.integration.test_plan_sides_flow import Kitchen
from tests.integration.test_plans_flow import _active_plan, _query


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


@pytest.fixture
def household(local_jwt_secret) -> tuple[str, dict[str, str]]:
    org_id = f"org_it_{uuid.uuid4().hex}"
    return org_id, {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_fresh', org_id)}"}


@pytest.fixture(scope="module")
def today() -> date:
    return _query("SELECT (now() AT TIME ZONE 'Europe/Stockholm')::date")[0][0]


@pytest.fixture
def kitchen(client, household) -> Kitchen:
    """Mains by name: Ärtsoppa and Pasta use only dry goods, Gryta and Sallad use perishable spinach."""
    kitchen = Kitchen(client, household[1])
    kitchen.ingredient("Ris")
    spinach = {
        "name": "Spenat",
        "storeCategoryId": kitchen.category_id,
        "baseUnit": "g",
        "fresh": True,
        "canBeFrozen": False,
        "freezerMode": None,
        "thawDaysAhead": None,
        "isProtein": False,
        "proteinFamilyId": None,
    }
    kitchen.ingredients["Spenat"] = kitchen._send("POST", "/api/v1/ingredients", spinach, 201)["id"]
    kitchen.recipe("Ärtsoppa", ["Ris"])
    kitchen.recipe("Gryta", ["Spenat"])
    kitchen.recipe("Pasta", ["Ris"])
    kitchen.recipe("Sallad", ["Ris", "Spenat"])
    return kitchen


def _names(kitchen: Kitchen, candidates: list[dict]) -> list[str]:
    names = {recipe_id: name for name, recipe_id in kitchen.recipes.items()}
    return [names[c["recipeId"]] for c in candidates]


def test_the_picker_lists_recipes_with_fresh_ingredients_before_the_others_then_a_to_o(
    client, household, kitchen, today
):
    org_id, headers = household
    plan_id = _active_plan(org_id, {today + timedelta(days=offset): None for offset in range(3)})

    for offset in range(3):
        day = today + timedelta(days=offset)
        resp = request(client, "GET", f"/api/v1/plans/{plan_id}/days/{day.isoformat()}/candidates", headers=headers)

        assert resp.status_code == 200, resp.text
        assert _names(kitchen, resp.json()) == ["Gryta", "Sallad", "Pasta", "Ärtsoppa"]
        assert all(c["brokenRules"] == [] for c in resp.json())


def test_re_roll_picks_a_recipe_with_a_fresh_ingredient_and_never_empties_the_day(client, household, kitchen, today):
    org_id, headers = household
    plan_id = _active_plan(org_id, {today + timedelta(days=offset): None for offset in range(2)})
    path = f"/api/v1/plans/{plan_id}/days/{(today + timedelta(days=1)).isoformat()}/reroll"

    picked = set()
    for _ in range(8):
        resp = request(client, "POST", path, headers=headers)

        assert resp.status_code == 200, resp.text
        [day] = [d for d in resp.json()["days"] if d["date"] == (today + timedelta(days=1)).isoformat()]
        picked.add(day["dinner"]["recipeName"])

    assert picked <= {"Gryta", "Sallad"}


def test_a_new_plan_gives_every_day_a_dinner_and_favours_fresh_recipes(client, household, kitchen, today):
    _, headers = household
    resp = request(
        client,
        "POST",
        "/api/v1/plans",
        headers=headers,
        json={"firstDay": today.isoformat(), "lastDay": (today + timedelta(days=3)).isoformat()},
    )

    assert resp.status_code == 201, resp.text
    dinners = [day["dinner"] for day in resp.json()["days"]]
    assert all(dinner is not None for dinner in dinners)
    # Four days, four recipes and a 14-day gap: the two fresh recipes come first, then the dry ones fill what is left.
    assert {dinners[0]["recipeName"], dinners[1]["recipeName"]} == {"Gryta", "Sallad"}
    assert {dinners[2]["recipeName"], dinners[3]["recipeName"]} == {"Ärtsoppa", "Pasta"}
