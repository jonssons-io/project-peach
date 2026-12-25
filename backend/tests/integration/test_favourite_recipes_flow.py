"""
Favourite recipes and their own recipe gap end to end, against the database of the local compose stack (#328). Every
response is checked against openapi/peach.yaml. Every test uses its own household, whose recipes have no main protein,
so only the recipe gap can rule them out. "Today" is the database's date in Swedish time.
"""

import uuid
from datetime import date, timedelta

import httpx
import pytest

from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request
from tests.integration.test_plans_flow import _active_plan, _period, _put_settings, _query, _recipes

GAP = [{"rule": "recipeGap"}]


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


@pytest.fixture
def household(local_jwt_secret) -> tuple[str, dict[str, str]]:
    """A new household, and the auth header of a member."""
    org_id = f"org_it_{uuid.uuid4().hex}"
    return org_id, {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_favourites', org_id)}"}


@pytest.fixture(scope="module")
def today() -> date:
    return _query("SELECT (now() AT TIME ZONE 'Europe/Stockholm')::date")[0][0]


def _save(client, headers, recipe_id: str, *, leave_out: tuple[str, ...] = (), **changes) -> dict:
    """The recipe as it is, saved again with `changes` and without the fields in `leave_out`."""
    path = f"/api/v1/recipes/{recipe_id}"
    body = request(client, "GET", path, headers=headers).json() | changes
    for name in leave_out:
        del body[name]
    resp = request(client, "PUT", path, headers=headers, json=body)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _draft(client, headers, first: date, last: date) -> list[dict]:
    resp = request(client, "POST", "/api/v1/plans", headers=headers, json=_period(first, last))
    assert resp.status_code == 201, resp.text
    return resp.json()["days"]


def _dinners(days: list[dict]) -> list[str | None]:
    return [day["dinner"] and day["dinner"]["recipeName"] for day in days]


def _active(client, headers) -> list[dict]:
    return request(client, "GET", "/api/v1/plans/current", headers=headers).json()["active"]["days"]


def test_favourite_is_saved_and_an_update_without_it_keeps_the_heart(client, household):
    _, headers = household
    tacos = _recipes(client, headers, "Tacos", favourite=True)["Tacos"]
    # `_recipes` sends no `favourite` otherwise, as an app from before favourites.
    soup = _recipes(client, headers, "Soppa")["Soppa"]
    listed = request(client, "GET", "/api/v1/recipes", headers=headers).json()
    assert {recipe["name"]: recipe["favourite"] for recipe in listed} == {"Tacos": True, "Soppa": False}

    kept = _save(client, headers, tacos, leave_out=("favourite",), cookingMinutes=25)
    assert (kept["favourite"], kept["cookingMinutes"]) == (True, 25)
    assert _save(client, headers, soup, leave_out=("favourite",))["favourite"] is False

    assert _save(client, headers, tacos, favourite=False)["favourite"] is False
    assert request(client, "GET", f"/api/v1/recipes/{tacos}", headers=headers).json()["favourite"] is False


def test_the_favourite_gap_is_kept_when_the_settings_are_saved_without_it(client, household):
    _, headers = household
    _put_settings(client, headers, favouriteRecipeGapDays=7)
    body = request(client, "GET", "/api/v1/settings", headers=headers).json()
    del body["favouriteRecipeGapDays"]

    resp = request(client, "PUT", "/api/v1/settings", headers=headers, json=body | {"recipeGapDays": 28})

    assert resp.status_code == 200, resp.text
    saved = request(client, "GET", "/api/v1/settings", headers=headers).json()
    assert (saved["recipeGapDays"], saved["favouriteRecipeGapDays"]) == (28, 7)


@pytest.mark.parametrize("gap", [-1, 366])
def test_a_favourite_gap_out_of_range_is_422(client, household, gap):
    _, headers = household
    body = request(client, "GET", "/api/v1/settings", headers=headers).json()

    resp = request(client, "PUT", "/api/v1/settings", headers=headers, json=body | {"favouriteRecipeGapDays": gap})

    assert resp.status_code == 422


def test_a_new_plan_lets_a_favourite_back_after_the_favourite_gap(client, household, today):
    org_id, headers = household
    recipes = _recipes(client, headers, "Tacos", favourite=True)
    _active_plan(org_id, {today - timedelta(days=5): recipes["Tacos"]})
    _put_settings(client, headers, recipeGapDays=28, favouriteRecipeGapDays=7)

    days = _draft(client, headers, today, today + timedelta(days=9))

    # Six days after the last time is too soon, and seven is not. Then seven more.
    assert _dinners(days) == [None, None, "Tacos", None, None, None, None, None, None, "Tacos"]
    assert days[1]["noSuitableOption"] == {"reasons": GAP}

    _put_settings(client, headers, favouriteRecipeGapDays=0)
    assert _dinners(_draft(client, headers, today, today + timedelta(days=2))) == ["Tacos"] * 3

    _save(client, headers, recipes["Tacos"], favourite=False)
    assert _dinners(_draft(client, headers, today, today + timedelta(days=2))) == [None] * 3


def test_a_favourite_gap_longer_than_every_other_gap_reaches_as_far(client, household, today):
    org_id, headers = household
    recipes = _recipes(client, headers, "Tacos", favourite=True) | _recipes(client, headers, "Soppa")
    past = today - timedelta(days=20)
    _active_plan(org_id, {past: recipes["Tacos"], past + timedelta(days=1): recipes["Soppa"]})
    _put_settings(client, headers, favouriteRecipeGapDays=30)

    # The picker, for a day with no plan: Tacos 20 days ago is within its 30, and Soppa is outside the ordinary 14.
    resp = request(client, "GET", f"/api/v1/plans/days/{today.isoformat()}/candidates", headers=headers)
    assert resp.status_code == 200, resp.text
    assert [(candidate["recipeId"], candidate["brokenRules"]) for candidate in resp.json()] == [
        (recipes["Soppa"], []),
        (recipes["Tacos"], GAP),
    ]
    # A new plan.
    assert _dinners(_draft(client, headers, today, today)) == ["Soppa"]


def test_hearting_changes_no_dinner_but_the_warnings_and_the_reroll_follow_it(client, household, today):
    org_id, headers = household
    recipes = _recipes(client, headers, "Tacos", "Soppa")
    plan_id = _active_plan(
        org_id,
        {
            today: recipes["Tacos"],
            today + timedelta(days=1): recipes["Soppa"],
            today + timedelta(days=2): recipes["Tacos"],
        },
    )
    _put_settings(client, headers, favouriteRecipeGapDays=1)
    before = _active(client, headers)
    assert [day["brokenRules"] for day in before] == [GAP, [], GAP]
    reroll = f"/api/v1/plans/{plan_id}/days/{(today + timedelta(days=1)).isoformat()}/reroll"
    assert request(client, "POST", reroll, headers=headers).status_code == 409

    _save(client, headers, recipes["Tacos"], favourite=True)

    after = _active(client, headers)
    assert [day["dinner"] for day in after] == [day["dinner"] for day in before]
    assert [day["brokenRules"] for day in after] == [[], [], []]
    # Soppa's day can now be re-rolled to Tacos, a day from both others.
    resp = request(client, "POST", reroll, headers=headers)
    assert resp.status_code == 200, resp.text
    assert _dinners(resp.json()["days"]) == ["Tacos"] * 3
