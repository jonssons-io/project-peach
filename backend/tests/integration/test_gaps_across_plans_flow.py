"""
The gap rules across plans (#360), against the local compose stack: the days of plans that have ended count for the
active plan's picker, re-roll and warnings, and a date that several stored plans have counts once. Every response is
checked against openapi/peach.yaml. Every test uses its own household. "Today" is the database's date in Swedish time.
"""

import uuid
from datetime import date, timedelta

import httpx
import pytest

from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request
from tests.integration.test_plan_sides_flow import Kitchen
from tests.integration.test_plans_flow import _active_plan, _period, _protein, _put_settings, _query
from tests.integration.test_slot_picker_flow import _candidates_path, _main, _named

PLANS = "/api/v1/plans"


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


@pytest.fixture
def household(local_jwt_secret) -> tuple[str, dict[str, str]]:
    org_id = f"org_it_{uuid.uuid4().hex}"
    return org_id, {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_gaps', org_id)}"}


@pytest.fixture(scope="module")
def today() -> date:
    return _query("SELECT (now() AT TIME ZONE 'Europe/Stockholm')::date")[0][0]


@pytest.fixture
def kitchen(client, household) -> Kitchen:
    """Baconpasta and Ärtsoppa (bacon), Fläskgryta (fläskkarré, the same family as bacon), and Soppa and Äggröra
    without a protein. Only the recipe gap is on, 14 days."""
    _, headers = household
    kitchen = Kitchen(client, headers)
    kitchen.ingredient("Salt")
    kitchen.ingredients["Bacon"], family = _protein(client, headers, "Bacon", "Fläsk")
    body = {
        "name": "Fläskkarré",
        "storeCategoryId": kitchen.category_id,
        "baseUnit": "g",
        "fresh": True,
        "canBeFrozen": False,
        "freezerMode": None,
        "thawDaysAhead": None,
        "isProtein": True,
        "proteinFamilyId": family,
    }
    kitchen.ingredients["Fläskkarré"] = kitchen._send("POST", "/api/v1/ingredients", body, 201)["id"]
    _main(kitchen, "Baconpasta", "Bacon", protein=True)
    _main(kitchen, "Ärtsoppa", "Bacon", protein=True)
    _main(kitchen, "Fläskgryta", "Fläskkarré", protein=True)
    _main(kitchen, "Soppa", "Salt")
    _main(kitchen, "Äggröra", "Salt")
    _put_settings(client, headers, recipeGapDays=14, proteinGapDays=0, proteinFamilyGapDays=0)
    return kitchen


def _candidates(client, headers, kitchen: Kitchen, plan_id, day: date) -> dict[str, list[str]]:
    resp = request(client, "GET", _candidates_path(plan_id, day), headers=headers)
    assert resp.status_code == 200, resp.text
    return dict(_named(kitchen, resp.json()))


def _plan(org_id: str, kitchen: Kitchen, today: date, days: dict[int, str | None]) -> uuid.UUID:
    """A confirmed plan with these recipes, each on its number of days from today."""
    return _active_plan(org_id, {today + timedelta(days=n): name and kitchen.recipes[name] for n, name in days.items()})


def _rules(day: dict) -> list[str]:
    return [rule["rule"] for rule in day["brokenRules"]]


def test_the_picker_counts_an_ended_plans_days_for_every_gap(client, household, kitchen, today):
    org_id, headers = household
    _put_settings(client, headers, proteinGapDays=10, proteinFamilyGapDays=9)
    _plan(org_id, kitchen, today, {-9: None, -8: "Baconpasta"})
    active = _plan(org_id, kitchen, today, {0: None, 1: None, 2: None})

    assert _candidates(client, headers, kitchen, active, today) == {
        "Soppa": [],
        "Äggröra": [],
        "Fläskgryta": ["proteinFamilyGap"],
        "Ärtsoppa": ["proteinGap", "proteinFamilyGap"],
        "Baconpasta": ["proteinGap", "proteinFamilyGap", "recipeGap"],
    }
    # Nine days after the bacon a family gap of 9 is over, and ten days after it a protein gap of 10.
    assert _candidates(client, headers, kitchen, active, today + timedelta(days=1))["Ärtsoppa"] == ["proteinGap"]
    in_two_days = _candidates(client, headers, kitchen, active, today + timedelta(days=2))
    assert (in_two_days["Ärtsoppa"], in_two_days["Baconpasta"]) == ([], ["recipeGap"])
    # The day-level picker answers the same for a date in the active plan.
    by_date = request(client, "GET", f"{PLANS}/days/{today}/candidates", headers=headers)
    assert dict(_named(kitchen, by_date.json())) == _candidates(client, headers, kitchen, active, today)


def test_a_favourites_gap_reaches_into_an_ended_plan(client, household, kitchen, today):
    org_id, headers = household
    # Longer than the other gaps, so it alone decides how far back the days are read.
    _put_settings(client, headers, recipeGapDays=2, favouriteRecipeGapDays=14)
    _query("UPDATE recipes SET favourite = true WHERE id = $1", uuid.UUID(kitchen.recipes["Soppa"]))
    _plan(org_id, kitchen, today, {-9: "Äggröra", -8: "Soppa"})
    active = _plan(org_id, kitchen, today, {0: None})

    found = _candidates(client, headers, kitchen, active, today)

    assert (found["Soppa"], found["Äggröra"]) == (["recipeGap"], [])


def test_the_reroll_never_picks_what_an_ended_plan_rules_out(client, household, kitchen, today):
    org_id, headers = household
    _put_settings(client, headers, proteinGapDays=10, proteinFamilyGapDays=9)
    _plan(org_id, kitchen, today, {-9: "Äggröra", -8: "Baconpasta"})
    active = _plan(org_id, kitchen, today, {0: None})
    path = f"{PLANS}/{active}/days/{today}/reroll"

    rolled = request(client, "POST", path, headers=headers)

    # The gaps rule out the four others: two recipes, the same protein and the same family.
    assert rolled.status_code == 200, rolled.text
    assert rolled.json()["days"][0]["dinner"]["recipeId"] == kitchen.recipes["Soppa"]
    assert request(client, "POST", path, headers=headers).status_code == 409


def test_a_planned_day_lists_the_gaps_to_an_ended_plan_and_the_ended_plans_day_too(client, household, kitchen, today):
    org_id, headers = household
    _put_settings(client, headers, proteinGapDays=10, proteinFamilyGapDays=10)
    _plan(org_id, kitchen, today, {-9: "Soppa", -8: "Baconpasta"})
    _plan(org_id, kitchen, today, {0: "Baconpasta", 1: "Fläskgryta", 2: "Äggröra"})

    active = request(client, "GET", f"{PLANS}/current", headers=headers).json()["active"]

    assert [_rules(day) for day in active["days"]] == [
        ["proteinGap", "proteinFamilyGap", "recipeGap"],
        ["proteinFamilyGap"],
        [],
    ]
    # The gaps look both ways, so the ended plan's day lists them as well.
    period = {"from": (today - timedelta(days=9)).isoformat(), "to": today.isoformat()}
    listed = request(client, "GET", f"{PLANS}/days", headers=headers, params=period)
    assert listed.status_code == 200, listed.text
    assert [_rules(day) for day in listed.json()] == [
        [],
        ["proteinGap", "proteinFamilyGap", "recipeGap"],
        ["proteinGap", "proteinFamilyGap", "recipeGap"],
    ]


def test_a_date_the_active_plan_shares_with_other_plans_counts_from_the_active_plan(client, household, kitchen, today):
    org_id, headers = household
    # A draft confirmed after the old plan ended keeps its days before today, so both plans have those dates.
    _plan(org_id, kitchen, today, {-3: "Fläskgryta", -2: "Baconpasta", -1: "Ärtsoppa"})
    active = _plan(org_id, kitchen, today, {-2: "Soppa", -1: None, 0: None})
    hand = _plan(org_id, kitchen, today, {-4: "Äggröra", -1: "Baconpasta"})
    _query("UPDATE plans SET status = 'hand' WHERE id = $1", hand)

    assert _candidates(client, headers, kitchen, active, today) == {
        "Baconpasta": [],
        "Ärtsoppa": [],
        "Fläskgryta": ["recipeGap"],
        "Soppa": ["recipeGap"],
        "Äggröra": ["recipeGap"],
    }


def test_a_day_another_ended_plan_replaced_doesnt_count(client, household, kitchen, today):
    org_id, headers = household
    _plan(org_id, kitchen, today, {-4: "Fläskgryta", -3: "Baconpasta", -2: "Ärtsoppa"})
    _plan(org_id, kitchen, today, {-3: "Soppa", -2: None})
    expected = {
        "Baconpasta": [],
        "Ärtsoppa": [],
        "Äggröra": [],
        "Fläskgryta": ["recipeGap"],
        "Soppa": ["recipeGap"],
    }

    draft = request(client, "POST", PLANS, headers=headers, json=_period(today, today))
    assert draft.status_code == 201, draft.text
    plan_id = draft.json()["id"]
    assert _candidates(client, headers, kitchen, plan_id, today) == expected

    confirmed = request(client, "POST", f"{PLANS}/{plan_id}/confirm", headers=headers)
    assert confirmed.status_code == 200, confirmed.text
    assert _candidates(client, headers, kitchen, plan_id, today) == expected
