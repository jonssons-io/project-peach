"""
Plan editing end to end, against the database of the local compose stack (#66): swapping two days, re-rolling a day,
taking a dinner away, and the rules each day's dinner breaks (`brokenRules`). Every response is checked against
openapi/peach.yaml. Every test uses its own household. "Today" is the database's date in Swedish time.
"""

import asyncio
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import asyncpg
import httpx
import pytest

from app.weekdays import WEEKDAYS
from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request
from tests.integration.test_plans_flow import _put_settings, _query, _varied_side
from tests.integration.test_slot_picker_flow import _candidates_path, _plan, _post_event, _waiting_on_a_lock
from tests.integration.test_slot_picker_flow import kitchen as kitchen  # noqa: F401 (a fixture)


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


@pytest.fixture
def household(local_jwt_secret) -> tuple[str, dict[str, str]]:
    """A new household, and the auth header of a member."""
    org_id = f"org_it_{uuid.uuid4().hex}"
    return org_id, {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_editing', org_id)}"}


@pytest.fixture(scope="module")
def today() -> date:
    return _query("SELECT (now() AT TIME ZONE 'Europe/Stockholm')::date")[0][0]


def _swap(client, headers, plan_id, first: date, second: date) -> httpx.Response:
    body = {"from": first.isoformat(), "to": second.isoformat()}
    return request(client, "POST", f"/api/v1/plans/{plan_id}/swap", headers=headers, json=body)


def _reroll(client, headers, plan_id, day: date) -> httpx.Response:
    return request(client, "POST", f"/api/v1/plans/{plan_id}/days/{day.isoformat()}/reroll", headers=headers)


def _clear(client, headers, plan_id, day: date) -> httpx.Response:
    return request(client, "DELETE", f"/api/v1/plans/{plan_id}/days/{day.isoformat()}/dinner", headers=headers)


def _days(resp: httpx.Response) -> dict[str, dict]:
    return {day["date"]: day for day in resp.json()["days"]}


def _active(client, headers) -> dict[str, dict]:
    resp = request(client, "GET", "/api/v1/plans/current", headers=headers)
    assert resp.status_code == 200, resp.text
    return {day["date"]: day for day in resp.json()["active"]["days"]}


def _stored(plan_id, day: date):
    return _query(
        "SELECT recipe_id, servings, no_suitable_reasons, emptied_by_hand,"
        " (SELECT count(*) FROM plan_day_sides s WHERE s.plan_id = d.plan_id AND s.day = d.day) AS sides"
        " FROM plan_days d WHERE plan_id = $1 AND day = $2",
        plan_id,
        day,
    )[0]


# ───────── swapPlanDays ─────────


def test_a_swap_moves_the_recipes_with_their_sides_and_the_servings_stay_with_the_day(
    client, household, kitchen, today
):
    org_id, headers = household
    plan_id = _plan(org_id, kitchen, today)
    stew_day, soup_day = today + timedelta(days=1), today + timedelta(days=3)
    _query("UPDATE plan_days SET servings = 6 WHERE plan_id = $1 AND day = $2", plan_id, soup_day)

    resp = _swap(client, headers, plan_id, stew_day, soup_day)

    assert resp.status_code == 200, resp.text
    days = _days(resp)
    assert days[stew_day.isoformat()]["dinner"]["recipeName"] == "Soppa"
    assert days[stew_day.isoformat()]["dinner"]["servings"] == 4
    assert days[stew_day.isoformat()]["dinner"]["sides"] == []
    assert days[soup_day.isoformat()]["dinner"]["recipeName"] == "Fläskgryta"
    assert days[soup_day.isoformat()]["dinner"]["servings"] == 6
    assert _varied_side(days[soup_day.isoformat()]["dinner"]) == kitchen.side("Broccoli")
    assert _active(client, headers) == days


def test_a_dinner_moved_to_an_empty_day_leaves_its_day_empty_for_good_and_both_days_show_the_gap(
    client, household, kitchen, today
):
    """Fläskgryta moves next to yesterday's Baconpasta: both are pork, one day apart, with a family gap of 2."""
    org_id, headers = household
    plan_id = _plan(org_id, kitchen, today)
    stew_day = today + timedelta(days=1)

    resp = _swap(client, headers, plan_id, stew_day, today)

    assert resp.status_code == 200, resp.text
    days = _days(resp)
    assert days[today.isoformat()]["dinner"]["recipeName"] == "Fläskgryta"
    assert days[today.isoformat()]["noSuitableOption"] is None
    assert days[today.isoformat()]["brokenRules"] == [
        {"rule": "proteinFamilyGap", "proteinFamilyIds": [kitchen.pork_family]}
    ]
    yesterday = (today - timedelta(days=1)).isoformat()
    assert days[yesterday]["brokenRules"] == [{"rule": "proteinFamilyGap", "proteinFamilyIds": [kitchen.pork_family]}]
    assert days[stew_day.isoformat()] == {
        "date": stew_day.isoformat(),
        "dinner": None,
        "noSuitableOption": None,
        "brokenRules": [],
        "swapDates": [],
    }
    assert _stored(plan_id, stew_day)["emptied_by_hand"] is True

    # An event change proposes the day again, and it stays empty.
    _post_event(client, headers, stew_day, "moreServings", servings=6)
    after = _active(client, headers)
    assert after[stew_day.isoformat()]["dinner"] is None
    assert after[stew_day.isoformat()]["noSuitableOption"] is None
    # A recipe placed there by hand ends it.
    placed = request(
        client,
        "PUT",
        f"/api/v1/plans/{plan_id}/days/{stew_day.isoformat()}/dinner",
        headers=headers,
        json={"recipeId": kitchen.recipes["Äggröra"]},
    )
    assert placed.status_code == 200, placed.text
    assert _days(placed)[stew_day.isoformat()]["dinner"]["servings"] == 6
    assert _stored(plan_id, stew_day)["emptied_by_hand"] is False


def test_swaps_that_cant_be_made_are_422_and_an_unknown_plan_404(client, household, kitchen, today):
    org_id, headers = household
    plan_id = _plan(org_id, kitchen, today)
    stew_day = today + timedelta(days=1)
    _post_event(client, headers, today + timedelta(days=2), "noDinner")
    before = _active(client, headers)

    cases = [
        (stew_day, stew_day, "same day"),
        (stew_day, today + timedelta(days=9), "not a day of the plan"),
        (today - timedelta(days=1), stew_day, "before today"),
        # Today is flagged: it has no dinner to move.
        (today, stew_day, "doesn't cook a recipe of its own"),
        (stew_day, today + timedelta(days=2), "only through that event"),
        (today + timedelta(days=2), stew_day, "only through that event"),
    ]
    for first, second, detail in cases:
        resp = _swap(client, headers, plan_id, first, second)
        assert resp.status_code == 422, (first, second, resp.text)
        assert detail in resp.json()["detail"]
    assert _swap(client, headers, uuid.uuid4(), stew_day, today).status_code == 404
    assert _active(client, headers) == before


# ───────── rerollPlanDay ─────────


def test_a_reroll_picks_another_recipe_the_candidates_say_passes(client, household, kitchen, today):
    org_id, headers = household
    plan_id = _plan(org_id, kitchen, today)
    day = today + timedelta(days=3)
    passing = {
        candidate["recipeId"]
        for candidate in request(client, "GET", _candidates_path(plan_id, day), headers=headers).json()
        if not candidate["brokenRules"]
    } - {kitchen.recipes["Soppa"]}
    assert passing

    resp = _reroll(client, headers, plan_id, day)

    assert resp.status_code == 200, resp.text
    days = _days(resp)
    assert days[day.isoformat()]["dinner"]["recipeId"] in passing
    assert days[day.isoformat()]["brokenRules"] == []
    assert days[day.isoformat()]["dinner"]["servings"] == 4
    # Every other day is kept.
    before = {date_: info for date_, info in days.items() if date_ != day.isoformat()}
    assert {date_: info for date_, info in _active(client, headers).items() if date_ != day.isoformat()} == before


def test_a_reroll_fills_an_empty_day_and_is_409_when_nothing_else_passes(client, household, kitchen, today):
    org_id, headers = household
    plan_id = _plan(org_id, kitchen, today)
    # Today is flagged: a re-roll fills it, and clears the flag.
    filled = _reroll(client, headers, plan_id, today)
    assert filled.status_code == 200, filled.text
    assert _days(filled)[today.isoformat()]["noSuitableOption"] is None
    assert _days(filled)[today.isoformat()]["dinner"] is not None

    # On a crayfish day only Kräftor has the tag, so once it is there nothing else passes.
    day = today + timedelta(days=2)
    _post_event(client, headers, day, "special", tag="Kräftor")
    crayfish = _active(client, headers)[day.isoformat()]
    assert crayfish["dinner"]["recipeName"] == "Kräftor"

    resp = _reroll(client, headers, plan_id, day)

    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "noPassingRecipe"
    assert _active(client, headers)[day.isoformat()] == crayfish


def test_rerolls_that_cant_be_made_are_422_or_404(client, household, kitchen, today):
    org_id, headers = household
    plan_id = _plan(org_id, kitchen, today)
    _post_event(client, headers, today + timedelta(days=2), "noDinner")

    assert _reroll(client, headers, plan_id, today - timedelta(days=1)).status_code == 422
    assert _reroll(client, headers, plan_id, today + timedelta(days=2)).status_code == 422
    assert _reroll(client, headers, plan_id, today + timedelta(days=9)).status_code == 404
    assert _reroll(client, headers, uuid.uuid4(), today).status_code == 404


# ───────── clearPlanDayDinner ─────────


def test_a_dinner_taken_away_leaves_the_day_empty_and_its_leftovers_day_with_nothing(client, household, kitchen, today):
    org_id, headers = household
    plan_id = _plan(org_id, kitchen, today)
    cooking, eating = today + timedelta(days=1), today + timedelta(days=2)
    _post_event(client, headers, eating, "needLeftovers", source={"from": "day", "date": cooking.isoformat()})

    resp = _clear(client, headers, plan_id, cooking)

    assert resp.status_code == 200, resp.text
    days = _days(resp)
    assert days[cooking.isoformat()] == {
        "date": cooking.isoformat(),
        "dinner": None,
        "noSuitableOption": None,
        "brokenRules": [],
        "swapDates": [],
    }
    assert days[eating.isoformat()]["dinner"] is None
    stored = _stored(plan_id, cooking)
    assert (stored["recipe_id"], stored["sides"], stored["emptied_by_hand"]) == (None, 0, True)

    # It stays empty when an event change proposes it again.
    _post_event(client, headers, cooking, "limitedTime", maxMinutes=45)
    assert _active(client, headers)[cooking.isoformat()]["dinner"] is None

    # A flagged day loses its flag, and stays empty too.
    flagged = _clear(client, headers, plan_id, today)
    assert flagged.status_code == 200, flagged.text
    assert _days(flagged)[today.isoformat()]["noSuitableOption"] is None


def test_dinners_that_cant_be_taken_away_are_422_or_404(client, household, kitchen, today):
    org_id, headers = household
    plan_id = _plan(org_id, kitchen, today)
    _post_event(client, headers, today + timedelta(days=2), "noDinner")
    before = _active(client, headers)

    assert _clear(client, headers, plan_id, today - timedelta(days=1)).status_code == 422
    assert _clear(client, headers, plan_id, today + timedelta(days=2)).status_code == 422
    assert _clear(client, headers, plan_id, today + timedelta(days=9)).status_code == 404
    assert _clear(client, headers, uuid.uuid4(), today).status_code == 404
    assert _active(client, headers) == before


# ───────── brokenRules ─────────


def test_broken_rules_follow_the_settings_as_the_plan_is_read(client, household, kitchen, today):
    org_id, headers = household
    _plan(org_id, kitchen, today)
    stew_day = today + timedelta(days=1)
    assert _active(client, headers)[stew_day.isoformat()]["brokenRules"] == []

    limits = request(client, "GET", "/api/v1/settings", headers=headers).json()["maxCookingMinutes"]
    _put_settings(client, headers, maxCookingMinutes=limits | {WEEKDAYS[stew_day.weekday()]: 40})
    assert _active(client, headers)[stew_day.isoformat()]["brokenRules"] == [
        {"rule": "weekdayTime", "maxMinutes": 40, "side": None}
    ]

    # A limited-time event replaces the weekday's limit. Added to the day, it proposes the day again, so the
    # limit is lifted in the settings instead, and the rule is gone on the next read.
    _put_settings(client, headers, maxCookingMinutes=limits)
    assert _active(client, headers)[stew_day.isoformat()]["brokenRules"] == []


# ───────── Two members at once ─────────


def _own(method: str, headers, path: str, body=None) -> httpx.Response:
    with httpx.Client(base_url=base_url(), timeout=30.0) as own:
        return request(own, method, path, headers=headers, json=body)


def test_two_members_editing_the_same_plan_at_once_take_turns(client, household, kitchen, today):
    """Both requests wait for the household's plans, held here as a plan change holds them, then run one after the
    other: each recipe is on exactly one day afterwards."""
    org_id, headers = household
    plan_id = _plan(org_id, kitchen, today)
    stew_day, empty_day, soup_day = (today + timedelta(days=n) for n in (1, 2, 3))
    swap = f"/api/v1/plans/{plan_id}/swap"

    async def run() -> list[httpx.Response]:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute("SELECT 1 FROM households WHERE id = $1 FOR NO KEY UPDATE", org_id)
            with ThreadPoolExecutor(max_workers=2) as pool:
                pending = [
                    asyncio.wrap_future(
                        pool.submit(
                            _own, "POST", headers, swap, {"from": stew_day.isoformat(), "to": soup_day.isoformat()}
                        )
                    ),
                    asyncio.wrap_future(
                        pool.submit(
                            _own, "POST", headers, swap, {"from": soup_day.isoformat(), "to": empty_day.isoformat()}
                        )
                    ),
                ]
                await _waiting_on_a_lock(connection, count=2)
                assert not any(request.done() for request in pending)
                await transaction.rollback()
                return list(await asyncio.gather(*pending))
        finally:
            await connection.close()

    responses = asyncio.run(run())

    assert [resp.status_code for resp in responses] == [200, 200], [resp.text for resp in responses]
    days = _active(client, headers)
    names = [day["dinner"]["recipeName"] for day in days.values() if day["dinner"] is not None]
    assert sorted(names) == ["Baconpasta", "Fläskgryta", "Soppa"]
    assert days in [_days(resp) for resp in responses]


def test_a_swap_locks_the_recipes_before_the_plan_days(client, household, kitchen, today):
    """Lock order: the recipes (referenced) before the plan days (referencing), as a recipe delete takes them. The
    test holds a recipe as a delete does; the swap must wait without having touched the plan days."""
    org_id, headers = household
    plan_id = _plan(org_id, kitchen, today)
    stew_day, soup_day = today + timedelta(days=1), today + timedelta(days=3)
    body = {"from": stew_day.isoformat(), "to": soup_day.isoformat()}

    async def run() -> httpx.Response:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute(
                "SELECT 1 FROM recipes WHERE id = $1 FOR UPDATE", uuid.UUID(kitchen.recipes["Soppa"])
            )
            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = asyncio.wrap_future(pool.submit(_own, "POST", headers, f"/api/v1/plans/{plan_id}/swap", body))
                await _waiting_on_a_lock(connection)
                assert not pending.done()
                for day in (stew_day, soup_day):
                    await connection.execute(
                        "SELECT 1 FROM plan_days WHERE plan_id = $1 AND day = $2 FOR KEY SHARE NOWAIT", plan_id, day
                    )
                await transaction.rollback()
                return await pending
        finally:
            await connection.close()

    resp = asyncio.run(run())

    assert resp.status_code == 200, resp.text
    assert _days(resp)[stew_day.isoformat()]["dinner"]["recipeName"] == "Soppa"


def test_a_recipe_deleted_while_its_dinner_is_being_swapped_is_422_and_nothing_moves(client, household, kitchen, today):
    """One member deletes Fläskgryta while the other moves it: the swap waits for the delete, reads the plan again,
    and finds no dinner to move, rather than failing on a foreign key."""
    org_id, headers = household
    plan_id = _plan(org_id, kitchen, today)
    stew_day, soup_day = today + timedelta(days=1), today + timedelta(days=3)
    stew = uuid.UUID(kitchen.recipes["Fläskgryta"])
    body = {"from": stew_day.isoformat(), "to": soup_day.isoformat()}

    async def run() -> httpx.Response:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute("SELECT 1 FROM recipes WHERE id = $1 FOR UPDATE", stew)
            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = asyncio.wrap_future(pool.submit(_own, "POST", headers, f"/api/v1/plans/{plan_id}/swap", body))
                await _waiting_on_a_lock(connection)
                # As RecipeService.delete does: empty the days from today on, then delete the recipe.
                await connection.execute(
                    "WITH emptied AS (UPDATE plan_days SET recipe_id = NULL, recipe_name = NULL, servings = NULL"
                    " WHERE recipe_id = $1 RETURNING plan_id, day)"
                    " DELETE FROM plan_day_sides USING emptied"
                    " WHERE plan_day_sides.plan_id = emptied.plan_id AND plan_day_sides.day = emptied.day",
                    stew,
                )
                await connection.execute("DELETE FROM recipes WHERE id = $1", stew)
                await transaction.commit()
                return await pending
        finally:
            await connection.close()

    resp = asyncio.run(run())

    assert resp.status_code == 422, resp.text
    assert _stored(plan_id, soup_day)["recipe_id"] == uuid.UUID(kitchen.recipes["Soppa"])
