"""
The calendar view's day-level operations and hand-added dinners (#135), against the local compose stack: dinners put
on days outside any plan, days inside the active plan edited through the same operations, how a draft's start and
confirmation treat them, the gap rules that look at them both ways, their freezer packs, and races. Every response is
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

from app.services.thaw_reminders import moment_of
from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request
from tests.integration.test_calendar_flow import (
    _calendar_id,
    _member,
    _pick,
    _wait_shown,
)
from tests.integration.test_calendar_flow import (
    _kitchen as _calendar_kitchen,
)
from tests.integration.test_events_flow import _add, _event
from tests.integration.test_freezer_planning_flow import Freezer
from tests.integration.test_plan_sides_flow import Kitchen
from tests.integration.test_plans_flow import _put_settings, _query, _recipes, _varied_side
from tests.integration.test_slot_picker_flow import _waiting_on_a_lock
from tests.integration.test_thaw_reminders_flow import _ahead, _armed, _wait_for
from tests.integration.test_thaw_reminders_flow import _kitchen as _thaw_kitchen

DAYS = "/api/v1/plans/days"
PLANS = "/api/v1/plans"
RECIPES = "/api/v1/recipes"


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


@pytest.fixture
def household(local_jwt_secret) -> tuple[str, dict[str, str]]:
    org_id = f"org_it_{uuid.uuid4().hex}"
    return org_id, {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_hand', org_id)}"}


@pytest.fixture(scope="module")
def today() -> date:
    return _query("SELECT (now() AT TIME ZONE 'Europe/Stockholm')::date")[0][0]


@pytest.fixture
def recipes(client, household) -> dict[str, str]:
    """Ten mains, with no gaps, so a planned day always gets a dinner."""
    _, headers = household
    names = _recipes(client, headers, *(f"Rätt {n}" for n in range(10)))
    _put_settings(client, headers, recipeGapDays=0, proteinGapDays=0, proteinFamilyGapDays=0)
    return names


def _put(client, headers, day: date, recipe_id: str) -> httpx.Response:
    return request(client, "PUT", f"{DAYS}/{day}/dinner", headers=headers, json={"recipeId": recipe_id})


def _delete(client, headers, day: date) -> httpx.Response:
    return request(client, "DELETE", f"{DAYS}/{day}/dinner", headers=headers)


def _list(client, headers, first: date, last: date) -> list[dict]:
    resp = request(client, "GET", DAYS, headers=headers, params={"from": first.isoformat(), "to": last.isoformat()})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _candidates(client, headers, day: date, **params) -> dict[str, list[str]]:
    resp = request(client, "GET", f"{DAYS}/{day}/candidates", headers=headers, params=params)
    assert resp.status_code == 200, resp.text
    return {c["recipeId"]: [rule["rule"] for rule in c["brokenRules"]] for c in resp.json()}


def _start(client, headers, first: date, last: date, **body) -> dict:
    resp = request(
        client, "POST", PLANS, headers=headers, json={"firstDay": first.isoformat(), "lastDay": last.isoformat()} | body
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _confirm(client, headers, plan: dict) -> dict:
    resp = request(client, "POST", f"{PLANS}/{plan['id']}/confirm", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _recipe_on(days: list[dict], day: date) -> str | None:
    found = next((d for d in days if d["date"] == day.isoformat()), None)
    return None if found is None or found["dinner"] is None else found["dinner"]["recipeId"]


def _rows(org_id: str, day: date) -> list[str]:
    """The status of every plan but a draft holding this date, from the database."""
    return [
        row["status"]
        for row in _query(
            "SELECT p.status FROM plan_days d JOIN plans p ON p.id = d.plan_id"
            " WHERE d.household_id = $1 AND d.day = $2 AND p.status <> 'draft'",
            org_id,
            day,
        )
    ]


# ───────── A hand-added day ─────────


def test_a_dinner_is_put_on_a_day_outside_any_plan_listed_replaced_and_removed(client, household, recipes, today):
    org_id, headers = household
    day = today + timedelta(days=60)

    placed = _put(client, headers, day, recipes["Rätt 1"])

    assert placed.status_code == 200, placed.text
    body = placed.json()
    assert body.pop("unusedBought") is None
    assert body["date"] == day.isoformat()
    assert body["dinner"]["recipeId"] == recipes["Rätt 1"]
    assert body["dinner"]["servings"] == 4
    assert body["dinner"]["leftoversOf"] is None
    assert (body["noSuitableOption"], body["brokenRules"]) == (None, [])
    assert _list(client, headers, day - timedelta(days=3), day + timedelta(days=3)) == [body]
    assert _rows(org_id, day) == ["hand"]

    # Replacing it, and placing the same recipe again, which changes nothing.
    replaced = _put(client, headers, day, recipes["Rätt 2"])
    assert replaced.json()["dinner"]["recipeId"] == recipes["Rätt 2"]
    assert _put(client, headers, day, recipes["Rätt 2"]).json() == replaced.json()
    assert _rows(org_id, day) == ["hand"]

    assert _delete(client, headers, day).status_code == 200
    assert _list(client, headers, day, day) == []
    assert _query("SELECT count(*) FROM plans WHERE household_id = $1", org_id)[0][0] == 0
    # A date with nothing on it is a no-op.
    assert _delete(client, headers, day).status_code == 200


def test_a_hand_added_dinner_has_no_extra_even_for_a_leftover_friendly_freezable_recipe(client, household, today):
    _, headers = household
    friendly = _recipes(client, headers, "Gryta", leftoverFriendly=True, freezable=True)["Gryta"]

    body = _put(client, headers, today + timedelta(days=30), friendly).json()

    assert body["dinner"]["extra"] in (None, {"use": "none", "servings": 0, "freezerServings": 0, "date": None})
    assert body["dinner"]["servings"] == 4
    assert _query("SELECT count(*) FROM freezer_meals WHERE household_id = $1", household[0])[0][0] == 0


def test_the_list_is_sorted_and_the_range_and_the_dates_are_checked(client, household, recipes, today):
    _, headers = household
    late, early = today + timedelta(days=40), today + timedelta(days=20)
    for day in (late, early):
        assert _put(client, headers, day, recipes["Rätt 3"]).status_code == 200

    days = _list(client, headers, today, today + timedelta(days=99))
    assert [d["date"] for d in days] == [early.isoformat(), late.isoformat()]

    bad = lambda first, last: request(  # noqa: E731
        client, "GET", DAYS, headers=headers, params={"from": first.isoformat(), "to": last.isoformat()}
    )
    assert bad(today, today + timedelta(days=100)).status_code == 422
    assert bad(today, today - timedelta(days=1)).status_code == 422
    assert bad(today, today).status_code == 200


def test_a_past_day_a_side_recipe_an_unknown_recipe_and_an_event_that_decides_the_day_are_422(
    client, household, recipes, today
):
    _, headers = household
    past = today - timedelta(days=1)
    assert _put(client, headers, past, recipes["Rätt 1"]).status_code == 422
    assert _delete(client, headers, past).status_code == 422
    side = _recipes(client, headers, "Sallad", isSide=True)["Sallad"]
    day = today + timedelta(days=5)
    assert _put(client, headers, day, side).status_code == 422
    assert _put(client, headers, day, str(uuid.uuid4())).status_code == 422
    _add(client, headers, _event(day, "noDinner"))
    assert _put(client, headers, day, recipes["Rätt 1"]).status_code == 422
    assert _delete(client, headers, day).status_code == 422
    # Nothing was written by any of them.
    assert _list(client, headers, today, today + timedelta(days=30)) == []


def test_another_households_days_are_not_listed(client, household, recipes, today, local_jwt_secret):
    _, headers = household
    day = today + timedelta(days=12)
    _put(client, headers, day, recipes["Rätt 1"])
    other = {
        "Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_other', f'org_it_{uuid.uuid4().hex}')}"
    }
    assert _list(client, other, day, day) == []
    assert _delete(client, other, day).status_code == 200
    assert _recipe_on(_list(client, headers, day, day), day) == recipes["Rätt 1"]


# ───────── A day inside the active plan ─────────


def test_a_day_inside_the_active_plan_goes_through_the_plan_and_a_gap_day_is_listed_empty(
    client, household, recipes, today
):
    org_id, headers = household
    first, last = today, today + timedelta(days=3)
    active = _confirm(client, headers, _start(client, headers, first, last))
    outside = today + timedelta(days=10)

    placed = _put(client, headers, today + timedelta(days=1), recipes["Rätt 9"])
    assert placed.status_code == 200, placed.text
    assert placed.json()["dinner"]["recipeId"] == recipes["Rätt 9"]
    assert _rows(org_id, today + timedelta(days=1)) == ["active"]

    assert _delete(client, headers, today + timedelta(days=2)).status_code == 200
    shown = {d["date"]: d for d in _list(client, headers, first, last)}
    assert len(shown) == 4
    assert shown[(today + timedelta(days=2)).isoformat()]["dinner"] is None
    assert shown[(today + timedelta(days=1)).isoformat()]["dinner"]["recipeId"] == recipes["Rätt 9"]
    # The plan is the same one, with the day still in it, without a dinner.
    current = request(client, "GET", f"{PLANS}/current", headers=headers).json()["active"]
    assert current["id"] == active["id"]
    assert [d["dinner"] is None for d in current["days"]] == [False, False, True, False]

    # A date outside its span is hand-added and doesn't change the plan's period.
    assert _put(client, headers, outside, recipes["Rätt 4"]).status_code == 200
    assert _rows(org_id, outside) == ["hand"]
    after = request(client, "GET", f"{PLANS}/current", headers=headers).json()["active"]
    assert (after["firstDay"], after["lastDay"]) == (first.isoformat(), last.isoformat())


def test_the_candidates_of_a_day_in_the_plan_are_those_of_the_plan_endpoint(client, household, recipes, today):
    _, headers = household
    active = _confirm(client, headers, _start(client, headers, today, today + timedelta(days=4)))
    day = today + timedelta(days=2)
    via_plan = request(client, "GET", f"{PLANS}/{active['id']}/days/{day}/candidates", headers=headers).json()
    via_day = request(client, "GET", f"{DAYS}/{day}/candidates", headers=headers).json()
    assert via_day == via_plan


# ───────── Gaps look at hand-added days both ways ─────────


def test_the_candidates_of_a_day_look_at_the_hand_added_days_before_and_after_it(client, household, recipes, today):
    _, headers = household
    _put_settings(client, headers, recipeGapDays=5)
    day = today + timedelta(days=50)
    assert _put(client, headers, day, recipes["Rätt 1"]).status_code == 200

    assert "recipeGap" in _candidates(client, headers, day + timedelta(days=3))[recipes["Rätt 1"]]
    assert "recipeGap" in _candidates(client, headers, day - timedelta(days=3))[recipes["Rätt 1"]]
    assert _candidates(client, headers, day + timedelta(days=5))[recipes["Rätt 1"]] == []
    # The day itself doesn't count for its own gaps.
    assert _candidates(client, headers, day)[recipes["Rätt 1"]] == []
    # The same candidates for a day of a plan around it.
    active = _confirm(client, headers, _start(client, headers, day + timedelta(days=1), day + timedelta(days=6)))
    via_plan = request(
        client, "GET", f"{PLANS}/{active['id']}/days/{day + timedelta(days=2)}/candidates", headers=headers
    ).json()
    assert {c["recipeId"]: [r["rule"] for r in c["brokenRules"]] for c in via_plan}[recipes["Rätt 1"]] == ["recipeGap"]


@pytest.mark.parametrize("offset", [-1, 2])
def test_a_new_plans_gaps_look_back_and_forward_at_hand_added_days(client, household, today, offset):
    """With one recipe and a gap of 3, a plan of two days (start and the day after) can't have the recipe within 3 days
    of a hand-added dinner the day before it (offset -1) or the second day after its end (offset 2)."""
    _, headers = household
    only = _recipes(client, headers, "Enda")["Enda"]
    _put_settings(client, headers, recipeGapDays=3, proteinGapDays=0, proteinFamilyGapDays=0)
    start = today + timedelta(days=20)
    assert _put(client, headers, start + timedelta(days=offset), only).status_code == 200

    draft = _start(client, headers, start, start + timedelta(days=1))

    assert [d["dinner"] for d in draft["days"]] == [None, None]
    assert [[r["rule"] for r in d["noSuitableOption"]["reasons"]] for d in draft["days"]] == [
        ["recipeGap"],
        ["recipeGap"],
    ]


def test_a_hand_added_day_inside_the_new_plans_period_doesnt_count_for_its_gaps(client, household, today):
    _, headers = household
    only = _recipes(client, headers, "Enda")["Enda"]
    _put_settings(client, headers, recipeGapDays=3, proteinGapDays=0, proteinFamilyGapDays=0)
    start = today + timedelta(days=20)
    assert _put(client, headers, start + timedelta(days=1), only).status_code == 200

    draft = _start(client, headers, start, start + timedelta(days=1), keepHandAddedDinners=False)

    # The new plan replaces the hand-added day, so only its own first day is planned and the second is blocked by it.
    assert [d["dinner"] is not None for d in draft["days"]] == [True, False]


def test_broken_rules_look_at_hand_added_days_both_ways(client, household, recipes, today):
    _, headers = household
    _put_settings(client, headers, recipeGapDays=5)
    plan_first = today + timedelta(days=10)
    active = _confirm(client, headers, _start(client, headers, plan_first, plan_first + timedelta(days=2)))
    # Every active day has its own recipe; the hand-added days repeat the recipe of the plan's first and last day.
    first_recipe = active["days"][0]["dinner"]["recipeId"]
    last_recipe = active["days"][2]["dinner"]["recipeId"]
    before, after = plan_first - timedelta(days=2), plan_first + timedelta(days=4)
    assert _put(client, headers, before, first_recipe).status_code == 200
    assert _put(client, headers, after, last_recipe).status_code == 200

    shown = {d["date"]: d for d in _list(client, headers, before, after)}

    rules = lambda day: [r["rule"] for r in shown[day.isoformat()]["brokenRules"]]  # noqa: E731
    # The hand-added days break the gap towards the plan's days, and the plan's days towards them.
    assert "recipeGap" in rules(before)
    assert "recipeGap" in rules(after)
    assert "recipeGap" in rules(plan_first)
    assert "recipeGap" in rules(plan_first + timedelta(days=2))
    # The plan-level candidates answer for a past day and for an event day as the day-level ones do, with no refusal.
    past = today - timedelta(days=1)
    plan_path = f"{PLANS}/{active['id']}/days/{plan_first}/candidates"
    assert request(client, "GET", plan_path, headers=headers).status_code == 200
    assert request(client, "GET", f"{DAYS}/{past}/candidates", headers=headers).status_code == 200
    _add(client, headers, _event(plan_first, "noDinner"))
    assert request(client, "GET", plan_path, headers=headers).status_code == 200
    assert request(client, "GET", f"{DAYS}/{plan_first}/candidates", headers=headers).status_code == 200


# ───────── A draft and the hand-added days ─────────


def test_a_draft_is_never_listed_and_a_date_in_its_period_outside_the_plan_is_hand_added(
    client, household, recipes, today
):
    org_id, headers = household
    draft = _start(client, headers, today + timedelta(days=2), today + timedelta(days=5))
    inside = today + timedelta(days=3)

    assert _list(client, headers, today, today + timedelta(days=10)) == []
    assert _put(client, headers, inside, recipes["Rätt 7"]).status_code == 200
    assert _rows(org_id, inside) == ["hand"]
    assert [d["date"] for d in _list(client, headers, today, today + timedelta(days=10))] == [inside.isoformat()]
    # The draft itself is unchanged.
    assert request(client, "GET", f"{PLANS}/current", headers=headers).json()["draft"] == draft


@pytest.mark.parametrize("keep", [True, False])
def test_confirming_never_touches_hand_added_days_outside_the_period_whatever_keep_later_dinners_says(
    client, household, recipes, today, keep
):
    org_id, headers = household
    active = _confirm(client, headers, _start(client, headers, today, today + timedelta(days=9)))
    draft = _start(client, headers, today + timedelta(days=3), today + timedelta(days=5), keepLaterDinners=keep)
    after_plan, much_later = today + timedelta(days=200), today + timedelta(days=300)
    for day in (after_plan, much_later):
        assert _put(client, headers, day, recipes["Rätt 5"]).status_code == 200

    merged = _confirm(client, headers, draft)

    assert merged["id"] == active["id"]
    # The active plan's own days after the draft are what `keepLaterDinners` decides; the hand-added ones stay.
    later = [d for d in merged["days"] if d["date"] > (today + timedelta(days=5)).isoformat()]
    assert (len(later) > 0) is keep
    assert [_rows(org_id, day) for day in (after_plan, much_later)] == [["hand"], ["hand"]]
    listed = _list(client, headers, after_plan, after_plan + timedelta(days=99))
    assert _recipe_on(listed, after_plan) == recipes["Rätt 5"]


def test_a_hand_added_day_inside_the_drafts_period_is_replaced_and_one_in_a_gap_joins_the_plan(
    client, household, recipes, today
):
    org_id, headers = household
    active = _confirm(client, headers, _start(client, headers, today, today + timedelta(days=2)))
    inside_draft = today + timedelta(days=12)
    in_gap = today + timedelta(days=8)
    outside = today + timedelta(days=40)
    for day in (inside_draft, in_gap, outside):
        assert _put(client, headers, day, recipes["Rätt 6"]).status_code == 200
    draft = _start(client, headers, today + timedelta(days=10), today + timedelta(days=14), keepHandAddedDinners=False)

    merged = _confirm(client, headers, draft)

    assert merged["id"] == active["id"]
    assert (merged["firstDay"], merged["lastDay"]) == (today.isoformat(), (today + timedelta(days=14)).isoformat())
    by_day = {d["date"]: d for d in merged["days"]}
    # The draft's dinner replaced the hand-added one, and the hand-added day in the gap became an ordinary plan day.
    draft_recipe = next(d["dinner"]["recipeId"] for d in draft["days"] if d["date"] == inside_draft.isoformat())
    assert by_day[inside_draft.isoformat()]["dinner"]["recipeId"] == draft_recipe
    assert by_day[in_gap.isoformat()]["dinner"]["recipeId"] == recipes["Rätt 6"]
    assert _rows(org_id, inside_draft) == ["active"]
    assert _rows(org_id, in_gap) == ["active"]
    assert _rows(org_id, outside) == ["hand"]
    # No other gap day was added where the hand-added one was, and the day appears once in the list.
    listed = _list(client, headers, today, today + timedelta(days=45))
    assert [d["date"] for d in listed].count(in_gap.isoformat()) == 1
    assert _recipe_on(listed, outside) == recipes["Rätt 6"]


def test_the_first_plan_replaces_the_hand_added_days_in_its_period_and_keeps_the_rest(
    client, household, recipes, today
):
    org_id, headers = household
    inside, outside = today + timedelta(days=2), today + timedelta(days=9)
    for day in (inside, outside):
        assert _put(client, headers, day, recipes["Rätt 8"]).status_code == 200
    draft = _start(client, headers, today, today + timedelta(days=4), keepHandAddedDinners=False)

    _confirm(client, headers, draft)

    assert _rows(org_id, inside) == ["active"]
    assert _rows(org_id, outside) == ["hand"]


# ───────── Keeping the hand-added dinners in a new plan's period ─────────


def test_a_new_plan_keeps_the_hand_added_dinners_in_its_period_by_default_and_plans_around_them(
    client, household, today
):
    org_id, headers = household
    only = _recipes(client, headers, "Enda")["Enda"]
    _put_settings(client, headers, recipeGapDays=3, proteinGapDays=0, proteinFamilyGapDays=0)
    start = today + timedelta(days=20)
    hand = start + timedelta(days=1)
    assert _put(client, headers, hand, only).status_code == 200

    draft = _start(client, headers, start, start + timedelta(days=4))

    assert draft["keepHandAddedDinners"] is True
    # The hand-added dinner is the draft's day, and the gaps count it: only the fourth day after it is free.
    assert [d["dinner"] is not None for d in draft["days"]] == [False, True, False, False, True]
    assert draft["days"][1]["dinner"]["recipeId"] == only
    assert request(client, "GET", f"{PLANS}/current", headers=headers).json()["draft"] == draft
    # The hand-added day is still where it was, so discarding the draft changes nothing.
    assert _rows(org_id, hand) == ["hand"]
    assert request(client, "DELETE", f"{PLANS}/{draft['id']}", headers=headers).status_code == 204
    assert _rows(org_id, hand) == ["hand"]
    assert _recipe_on(_list(client, headers, hand, hand), hand) == only

    # Confirming keeps it as a day of the plan, and the hand plan is gone with its last day.
    kept = _confirm(client, headers, _start(client, headers, start, start + timedelta(days=4)))
    assert _recipe_on(kept["days"], hand) == only
    assert _rows(org_id, hand) == ["active"]
    assert _query("SELECT count(*) FROM plans WHERE household_id = $1 AND status = 'hand'", org_id)[0][0] == 0


def test_keeping_is_decided_when_confirming_by_the_hand_added_days_as_they_are_then(client, household, recipes, today):
    org_id, headers = household
    start = today + timedelta(days=20)
    changed, removed, added = start + timedelta(days=1), start + timedelta(days=2), start + timedelta(days=3)
    for day in (changed, removed):
        assert _put(client, headers, day, recipes["Rätt 1"]).status_code == 200
    draft = _start(client, headers, start, start + timedelta(days=5))
    assert [_recipe_on(draft["days"], d) for d in (changed, removed)] == [recipes["Rätt 1"]] * 2

    # After the start: one is changed, one is taken away and one is added.
    assert _put(client, headers, changed, recipes["Rätt 2"]).status_code == 200
    assert _delete(client, headers, removed).status_code == 200
    assert _put(client, headers, added, recipes["Rätt 3"]).status_code == 200

    merged = _confirm(client, headers, draft)

    assert _recipe_on(merged["days"], changed) == recipes["Rätt 2"]
    assert _recipe_on(merged["days"], added) == recipes["Rätt 3"]
    gone = next(d for d in merged["days"] if d["date"] == removed.isoformat())
    # The copy of the removed hand-added day isn't a dinner again: an empty day, with no flag.
    assert (gone["dinner"], gone["noSuitableOption"]) == (None, None)
    assert [_rows(org_id, d) for d in (changed, removed, added)] == [["active"]] * 3
    assert _query("SELECT count(*) FROM plans WHERE household_id = $1 AND status = 'hand'", org_id)[0][0] == 0
    # Confirmed days carry no copy mark, so nothing is emptied a second time.
    assert _query("SELECT count(*) FROM plan_days WHERE household_id = $1 AND from_hand", org_id)[0][0] == 0


@pytest.mark.parametrize("operation", ["remove", "reroll", "other_recipe", "swap", "side", "extra"])
def test_a_copy_the_draft_changed_keeps_the_drafts_day_at_confirm_whatever_the_hand_added_day_becomes(
    client, household, recipes, today, operation
):
    org_id, headers = household
    start = today + timedelta(days=20)
    copy, other = start + timedelta(days=1), start + timedelta(days=3)
    copied = recipes["Rätt 1"]
    if operation == "extra":
        copied = _recipes(client, headers, "Gryta", leftoverFriendly=True, freezable=True)["Gryta"]
    if operation == "side":
        kitchen = Kitchen(client, headers)
        for name in ("Ris", "Broccoli"):
            kitchen.ingredient(name)
        copied = kitchen.recipe("Fläskfilé", ["Ris"], sides=["Ris", "Broccoli"])
    assert _put(client, headers, copy, copied).status_code == 200
    draft = _start(client, headers, start, start + timedelta(days=5))
    assert _recipe_on(draft["days"], copy) == copied
    base = f"{PLANS}/{draft['id']}"
    day = f"{base}/days/{copy.isoformat()}"
    if operation == "remove":
        resp = request(client, "DELETE", f"{day}/dinner", headers=headers)
    elif operation == "reroll":
        resp = request(client, "POST", f"{day}/reroll", headers=headers)
    elif operation == "other_recipe":
        resp = request(client, "PUT", f"{day}/dinner", headers=headers, json={"recipeId": recipes["Rätt 4"]})
    elif operation == "swap":
        resp = request(
            client, "POST", f"{base}/swap", headers=headers, json={"from": copy.isoformat(), "to": other.isoformat()}
        )
    elif operation == "side":
        shown = _varied_side(next(x for x in draft["days"] if x["date"] == copy.isoformat())["dinner"])
        other_side = kitchen.side("Broccoli" if shown == kitchen.side("Ris") else "Ris")
        resp = request(client, "PUT", f"{day}/sides", headers=headers, json={"sides": [other_side]})
    else:
        later = (copy + timedelta(days=1)).isoformat()
        resp = request(client, "PUT", f"{day}/extra", headers=headers, json={"use": "day", "date": later})
    assert resp.status_code == 200, resp.text
    edited = resp.json()
    # The hand-added day changes after the edit: it must not take the copy's place at confirm.
    assert _put(client, headers, copy, recipes["Rätt 2"]).status_code == 200

    merged = _confirm(client, headers, edited)

    for d in (copy, other):
        expected = next(x for x in edited["days"] if x["date"] == d.isoformat())
        assert next(x for x in merged["days"] if x["date"] == d.isoformat())["dinner"] == expected["dinner"]
    assert _rows(org_id, copy) == ["active"]
    assert _query("SELECT count(*) FROM plans WHERE household_id = $1 AND status = 'hand'", org_id)[0][0] == 0
    assert (
        _query("SELECT count(*) FROM plan_days WHERE household_id = $1 AND (from_hand OR copy_edited)", org_id)[0][0]
        == 0
    )


def test_a_merge_keeps_the_hand_added_dinners_in_the_period_and_the_ones_outside_it(client, household, recipes, today):
    org_id, headers = household
    active = _confirm(client, headers, _start(client, headers, today, today + timedelta(days=2)))
    inside, outside = today + timedelta(days=12), today + timedelta(days=60)
    for day in (inside, outside):
        assert _put(client, headers, day, recipes["Rätt 6"]).status_code == 200

    draft = _start(client, headers, today + timedelta(days=10), today + timedelta(days=14), keepLaterDinners=False)
    merged = _confirm(client, headers, draft)

    assert merged["id"] == active["id"]
    assert _recipe_on(merged["days"], inside) == recipes["Rätt 6"]
    assert [_rows(org_id, day) for day in (inside, outside)] == [["active"], ["hand"]]


def test_a_kept_hand_added_dinner_claims_its_pack_once_through_the_draft(client, household, freezer, today):
    _, headers = household
    pack = freezer.pack("filé", "Fläskfilé", 600)
    day = today + timedelta(days=25)
    assert _put(client, headers, day, freezer.recipes["Filégryta"]).status_code == 200

    draft = _start(client, headers, day - timedelta(days=1), day + timedelta(days=1))

    # The pack is claimed once, in date order as always, by a day of the draft; the hand-added day claims nothing
    # meanwhile, so the copy is never counted twice.
    claimed = [p["packId"] for d in draft["days"] if d["dinner"] for p in d["dinner"]["packs"]]
    assert claimed == [pack]
    assert _list(client, headers, day, day)[0]["dinner"]["packs"] == []


def test_confirming_while_a_kept_hand_added_day_is_taken_away_ends_in_one_state(client, household, recipes, today):
    org_id, headers = household
    day = today + timedelta(days=20)
    assert _put(client, headers, day, recipes["Rätt 1"]).status_code == 200
    draft = _start(client, headers, day - timedelta(days=1), day + timedelta(days=1))
    calls = [_own("DELETE", f"{DAYS}/{day}/dinner", headers), _own("POST", f"{PLANS}/{draft['id']}/confirm", headers)]

    answers = asyncio.run(_hold_the_plans(org_id, calls, count=2))

    assert [a.status_code for a in answers] == [200, 200], [a.text for a in answers]
    [shown] = _list(client, headers, day, day)
    # Taken away first: an empty day. Confirmed first: the plan's day, which the delete then emptied. Never a dinner.
    assert shown["dinner"] is None
    assert _rows(org_id, day) == ["active"]
    assert _query("SELECT count(*) FROM plans WHERE household_id = $1 AND status = 'hand'", org_id)[0][0] == 0


# ───────── Events, recipes and freezer packs ─────────


def test_an_event_on_a_hand_added_day_changes_its_servings_or_takes_the_dinner_away(client, household, recipes, today):
    org_id, headers = household
    more, none = today + timedelta(days=15), today + timedelta(days=16)
    for day in (more, none):
        assert _put(client, headers, day, recipes["Rätt 2"]).status_code == 200

    event = _add(client, headers, _event(more, "moreServings", servings=7))
    _add(client, headers, _event(none, "noDinner"))

    days = _list(client, headers, more, none)
    assert [d["date"] for d in days] == [more.isoformat()]
    assert days[0]["dinner"]["servings"] == 7
    assert days[0]["dinner"]["recipeId"] == recipes["Rätt 2"]
    assert _rows(org_id, none) == []
    # Removing the event cooks the dinner at the default servings again.
    assert request(client, "DELETE", f"/api/v1/events/{event['id']}", headers=headers).status_code == 200
    assert _list(client, headers, more, more)[0]["dinner"]["servings"] == 4


def test_deleting_a_recipe_takes_its_future_hand_added_dinners_away_and_keeps_past_ones_named(
    client, household, recipes, today
):
    org_id, headers = household
    day = today + timedelta(days=9)
    _put(client, headers, day, recipes["Rätt 3"])
    past = today - timedelta(days=4)
    # A past hand-added day can't be made through the API, so it is written as the database would hold it.
    plan_id = _query("SELECT id FROM plans WHERE household_id = $1 AND status = 'hand'", org_id)[0]["id"]
    _query(
        "INSERT INTO plan_days (plan_id, household_id, day, recipe_id, recipe_name, servings)"
        " VALUES ($1, $2, $3, $4, 'Rätt 3', 4)",
        plan_id,
        org_id,
        past,
        uuid.UUID(recipes["Rätt 3"]),
    )
    _query("UPDATE plans SET first_day = $2 WHERE id = $1", plan_id, past)

    deleted = request(client, "DELETE", f"{RECIPES}/{recipes['Rätt 3']}", headers=headers)

    assert deleted.status_code == 204, deleted.text
    days = _list(client, headers, past, day)
    assert [d["date"] for d in days] == [past.isoformat()]
    assert days[0]["dinner"]["recipeName"] == "Rätt 3"
    assert days[0]["dinner"]["recipeId"] is None


@pytest.fixture
def freezer(client, household) -> Freezer:
    _, headers = household
    freezer = Freezer(client, headers)
    freezer.recipe("Filégryta", {"Fläskfilé": 600, "Salt": 5})
    freezer.recipe("Filépanna", {"Fläskfilé": 600})
    return freezer


def _packs_of(client, headers, day: date) -> list[tuple[str, int, int]]:
    [shown] = _list(client, headers, day, day)
    return [(p["packId"], p["size"], p["amount"]) for p in shown["dinner"]["packs"]]


def test_a_hand_added_dinner_holds_its_pack_and_gives_it_back_when_it_goes(client, household, freezer, today):
    _, headers = household
    pack = freezer.pack("filé", "Fläskfilé", 600)
    early, late = today + timedelta(days=30), today + timedelta(days=45)
    assert _put(client, headers, late, freezer.recipes["Filépanna"]).status_code == 200
    assert _packs_of(client, headers, late) == [(pack, 600, 600)]

    # The later day holds the pack since it was placed (#20): a day placed after it doesn't take it, whatever the dates.
    placed = _put(client, headers, early, freezer.recipes["Filégryta"]).json()

    assert placed["dinner"]["packs"] == []
    assert _packs_of(client, headers, late) == [(pack, 600, 600)]
    # The day that holds it going gives the pack back, and the next pass hands it to the earlier day.
    assert _delete(client, headers, late).status_code == 200
    assert _packs_of(client, headers, early) == [(pack, 600, 600)]
    assert _delete(client, headers, early).status_code == 200


def test_a_draft_over_a_hand_added_day_claims_its_pack_until_the_draft_is_discarded(client, household, freezer, today):
    _, headers = household
    pack = freezer.pack("filé", "Fläskfilé", 600)
    day = today + timedelta(days=25)
    assert _put(client, headers, day, freezer.recipes["Filégryta"]).status_code == 200
    assert _packs_of(client, headers, day) == [(pack, 600, 600)]

    # The draft replaces the day when confirmed, so its own cooking days claim first and the day claims nothing.
    draft = _start(client, headers, day - timedelta(days=1), day + timedelta(days=1), keepHandAddedDinners=False)
    current = request(client, "GET", f"{PLANS}/current", headers=headers).json()
    claimed = [d["date"] for d in current["draft"]["days"] if d["dinner"] and d["dinner"]["packs"]]
    assert claimed == [(day - timedelta(days=1)).isoformat()]
    assert _list(client, headers, day, day)[0]["dinner"]["packs"] == []

    assert request(client, "DELETE", f"{PLANS}/{draft['id']}", headers=headers).status_code == 204
    assert _packs_of(client, headers, day) == [(pack, 600, 600)]


def test_a_past_hand_added_day_stays_as_history_and_claims_no_pack(client, household, freezer, today):
    org_id, headers = household
    pack = freezer.pack("filé", "Fläskfilé", 600)
    future = today + timedelta(days=20)
    assert _put(client, headers, future, freezer.recipes["Filégryta"]).status_code == 200
    past = today - timedelta(days=3)
    plan_id = _query("SELECT id FROM plans WHERE household_id = $1 AND status = 'hand'", org_id)[0]["id"]
    # A past hand-added day can't be made through the API, so it is written as the database would hold it.
    _query(
        "INSERT INTO plan_days (plan_id, household_id, day, recipe_id, recipe_name, servings)"
        " VALUES ($1, $2, $3, $4, 'Filépanna', 4)",
        plan_id,
        org_id,
        past,
        uuid.UUID(freezer.recipes["Filépanna"]),
    )
    _query("UPDATE plans SET first_day = $2 WHERE id = $1", plan_id, past)

    days = _list(client, headers, past, future)

    assert [d["date"] for d in days] == [past.isoformat(), future.isoformat()]
    assert days[0]["dinner"]["packs"] == []
    assert [(p["packId"]) for p in days[1]["dinner"]["packs"]] == [pack]


def test_the_hand_added_plan_is_never_current_never_counted_and_no_plan_endpoint_reaches_it(
    client, household, recipes, today
):
    org_id, headers = household
    day = today + timedelta(days=12)
    assert _put(client, headers, day, recipes["Rätt 1"]).status_code == 200
    hand_id = _query("SELECT id FROM plans WHERE household_id = $1 AND status = 'hand'", org_id)[0]["id"]

    assert request(client, "GET", f"{PLANS}/current", headers=headers).json() == {"active": None, "draft": None}
    # A new plan is a first plan: nothing is active, and the hand-added day isn't what makes one so.
    draft = _start(client, headers, today, today + timedelta(days=2))
    assert _confirm(client, headers, draft)["id"] == draft["id"]
    for method, path, body in (
        ("DELETE", f"{PLANS}/{hand_id}", None),
        ("POST", f"{PLANS}/{hand_id}/confirm", None),
        ("PUT", f"{PLANS}/{hand_id}/days/{day}/dinner", {"recipeId": recipes["Rätt 2"]}),
        ("GET", f"{PLANS}/{hand_id}/days/{day}/candidates", None),
        ("POST", f"{PLANS}/{hand_id}/days/{day}/reroll", None),
    ):
        assert request(client, method, path, headers=headers, json=body).status_code == 404, (method, path)
    assert _recipe_on(_list(client, headers, day, day), day) == recipes["Rätt 1"]


def test_two_first_hand_added_days_at_once_make_one_hand_plan(client, household, recipes, today):
    org_id, headers = household
    days = [today + timedelta(days=n) for n in (50, 51, 52)]
    calls = [_own("PUT", f"{DAYS}/{day}/dinner", headers, json={"recipeId": recipes["Rätt 1"]}) for day in days]

    answers = asyncio.run(_hold_the_plans(org_id, calls, count=3))

    assert [a.status_code for a in answers] == [200, 200, 200], [a.text for a in answers]
    assert _query("SELECT count(*) FROM plans WHERE household_id = $1 AND status = 'hand'", org_id)[0][0] == 1
    assert [d["date"] for d in _list(client, headers, days[0], days[-1])] == [d.isoformat() for d in days]
    bounds = _query("SELECT first_day, last_day FROM plans WHERE household_id = $1", org_id)[0]
    assert (bounds["first_day"], bounds["last_day"]) == (days[0], days[-1])


# ───────── Calendar entries and thaw reminders ─────────


def test_a_hand_added_dinner_gets_a_calendar_entry_that_follows_it_and_a_merge_replaces_it(
    client, local_jwt_secret, today
):
    org_id, headers = _member(local_jwt_secret)
    recipes = _calendar_kitchen(client, headers)
    calendar_id = _calendar_id()
    assert _pick(client, headers, calendar_id).status_code == 200
    day = today + timedelta(days=40)
    inside = today + timedelta(days=21)

    assert _put(client, headers, day, recipes["Tacos"]).status_code == 200
    assert _put(client, headers, inside, recipes["Tacos"]).status_code == 200
    _wait_shown(calendar_id, {day.isoformat(): "🌮 Tacos", inside.isoformat(): "🌮 Tacos"})
    assert _put(client, headers, day, recipes["Fläskfilé"]).status_code == 200
    _wait_shown(calendar_id, {day.isoformat(): "🐷 Fläskfilé", inside.isoformat(): "🌮 Tacos"})

    # A plan whose period covers `inside` replaces that dinner, and the entry follows the plan's day.
    plan = _confirm(client, headers, _start(client, headers, inside, inside, keepHandAddedDinners=False))
    [planned] = plan["days"]
    shown = {
        day.isoformat(): "🐷 Fläskfilé",
        inside.isoformat(): "🐷 Fläskfilé" if planned["dinner"]["recipeName"] == "Fläskfilé" else "🌮 Tacos",
    }
    _wait_shown(calendar_id, shown)

    assert _delete(client, headers, day).status_code == 200
    _wait_shown(calendar_id, {inside.isoformat(): shown[inside.isoformat()]})
    assert _rows(org_id, day) == []


def test_a_hand_added_dinner_gets_thaw_reminders_like_any_cooking_day(client, local_jwt_secret, today):
    org_id = f"org_it_{uuid.uuid4().hex}"
    headers = {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_hand_thaw', org_id)}"}
    ids = _thaw_kitchen(client, headers, thaw=1)
    day = today + timedelta(days=30)

    assert _put(client, headers, day, ids["recipe"]).status_code == 200

    expected = _ahead([moment_of(day, 1)])
    _wait_for(lambda: _armed(org_id) == expected, f"the moments {expected}, armed: {_armed(org_id)}")
    assert _delete(client, headers, day).status_code == 200
    _wait_for(lambda: _armed(org_id) == [], f"no moments, armed: {_armed(org_id)}")


def test_a_hand_added_dinner_gets_the_thaw_line_in_its_calendar_entry(client, local_jwt_secret, today):
    _, headers = _member(local_jwt_secret)
    recipes = _calendar_kitchen(client, headers)
    calendar_id = _calendar_id()
    assert _pick(client, headers, calendar_id).status_code == 200
    beef = next(
        i for i in request(client, "GET", "/api/v1/ingredients", headers=headers).json() if i["name"] == "Nötfärs"
    )
    fields = {k: v for k, v in beef.items() if k != "id"} | {
        "fresh": False,
        "canBeFrozen": True,
        "freezerMode": "loose",
        "thawDaysAhead": 1,
    }
    saved = request(client, "PUT", f"/api/v1/ingredients/{beef['id']}", headers=headers, json=fields)
    assert saved.status_code == 200, saved.text
    pack = {"ingredientId": beef["id"], "size": 50_000}
    assert request(client, "POST", "/api/v1/freezer-packs", headers=headers, json=pack).status_code == 201
    day, evening_before = today + timedelta(days=45), today + timedelta(days=44)

    def descriptions() -> dict[str, str]:
        events = httpx.get(
            f"{os.environ['LIVE_FAKE_GOOGLE_URL']}/test/calendars/{calendar_id}/events", timeout=10.0
        ).json()["items"]
        return {e["start"]["date"]: e["description"] for e in events if e.get("status") != "cancelled"}

    # The Tacos day is hand-added; its reminder is the evening before, which has no dinner entry yet: no line.
    assert _put(client, headers, day, recipes["Tacos"]).status_code == 200
    _wait_shown(calendar_id, {day.isoformat(): "🌮 Tacos"})
    assert descriptions() == {day.isoformat(): f"http://localhost:5173/?day={day}"}

    # A dinner, hand-added too, on the evening before gets the line: the reminder's day has an entry now.
    assert _put(client, headers, evening_before, recipes["Fläskfilé"]).status_code == 200
    _wait_shown(calendar_id, {evening_before.isoformat(): "🐷 Fläskfilé", day.isoformat(): "🌮 Tacos"})
    _wait_for(
        lambda: descriptions().get(evening_before.isoformat(), "").startswith("Kom ihåg att tina "),
        f"the thaw line on the day before, now {descriptions()}",
    )
    assert descriptions()[day.isoformat()] == f"http://localhost:5173/?day={day}"

    # Removing the Tacos day removes the line with it.
    assert _delete(client, headers, day).status_code == 200
    _wait_shown(calendar_id, {evening_before.isoformat(): "🐷 Fläskfilé"})
    _wait_for(
        lambda: descriptions() == {evening_before.isoformat(): f"http://localhost:5173/?day={evening_before}"},
        f"the line to go, now {descriptions()}",
    )


# ───────── Races ─────────


async def _hold_the_plans(org_id: str, requests: list, *, count: int) -> list[httpx.Response]:
    """Run the requests while the household's plans are held, as a plan change holds them, release them together
    and return the answers."""
    connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
    try:
        transaction = connection.transaction()
        await transaction.start()
        await connection.execute("SELECT 1 FROM households WHERE id = $1 FOR NO KEY UPDATE", org_id)
        with ThreadPoolExecutor(max_workers=len(requests)) as pool:
            pending = [asyncio.wrap_future(pool.submit(fn)) for fn in requests]
            await _waiting_on_a_lock(connection, count=count)
            assert not any(p.done() for p in pending)
            await transaction.rollback()
            return list(await asyncio.gather(*pending))
    finally:
        await connection.close()


def _own(method: str, path: str, headers: dict[str, str], **kwargs):
    def call() -> httpx.Response:
        with httpx.Client(base_url=base_url(), timeout=30.0) as own:
            return request(own, method, path, headers=headers, **kwargs)

    return call


def test_two_members_putting_a_dinner_on_the_same_day_at_once_leave_one_day(client, household, recipes, today):
    org_id, headers = household
    day = today + timedelta(days=33)
    calls = [
        _own("PUT", f"{DAYS}/{day}/dinner", headers, json={"recipeId": recipes[name]}) for name in ("Rätt 1", "Rätt 2")
    ]

    answers = asyncio.run(_hold_the_plans(org_id, calls, count=2))

    assert [a.status_code for a in answers] == [200, 200], [a.text for a in answers]
    assert _rows(org_id, day) == ["hand"]
    [shown] = _list(client, headers, day, day)
    assert shown["dinner"]["recipeId"] in (recipes["Rätt 1"], recipes["Rätt 2"])
    assert _query("SELECT count(*) FROM plans WHERE household_id = $1", org_id)[0][0] == 1


def test_a_hand_added_dinner_while_a_plan_is_confirmed_ends_in_one_place(client, household, recipes, today):
    org_id, headers = household
    day = today + timedelta(days=4)
    draft = _start(client, headers, today + timedelta(days=2), today + timedelta(days=6))
    calls = [
        _own("PUT", f"{DAYS}/{day}/dinner", headers, json={"recipeId": recipes["Rätt 9"]}),
        _own("POST", f"{PLANS}/{draft['id']}/confirm", headers),
    ]

    answers = asyncio.run(_hold_the_plans(org_id, calls, count=2))

    assert [a.status_code for a in answers] == [200, 200], [a.text for a in answers]
    # Whichever ran first, the date is held by exactly one plan, and the list shows it once.
    statuses = _rows(org_id, day)
    assert len(statuses) == 1, statuses
    assert [d["date"] for d in _list(client, headers, day, day)] == [day.isoformat()]
    other_hand = _query("SELECT count(*) FROM plans WHERE household_id = $1 AND status = 'hand'", org_id)[0][0]
    assert other_hand == (1 if statuses == ["hand"] else 0)


def test_a_hand_added_dinner_while_an_event_is_added_ends_consistent(client, household, recipes, today):
    org_id, headers = household
    day = today + timedelta(days=14)
    calls = [
        _own("PUT", f"{DAYS}/{day}/dinner", headers, json={"recipeId": recipes["Rätt 4"]}),
        _own("POST", "/api/v1/events", headers, json=_event(day, "noDinner")),
    ]

    answers = asyncio.run(_hold_the_plans(org_id, calls, count=2))

    statuses = sorted(a.status_code for a in answers)
    # The event first: the dinner is refused (422). The dinner first: the event takes it away again.
    assert statuses in ([201, 422], [200, 201]), [a.text for a in answers]
    assert _list(client, headers, day, day) == []
    assert _rows(org_id, day) == []
