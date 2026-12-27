"""
Starting a new plan early (#84), against the local compose stack: a draft started while a plan is active, and its
confirmation as a merge into that plan. Every response is checked against openapi/peach.yaml. Every test uses its own
household. With every gap at 0 each day gets a dinner, so a day's recipe tells which plan it came from.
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
from tests.integration.test_events_flow import _event, _from_day
from tests.integration.test_plans_flow import _query, _recipes

PLANS = "/api/v1/plans"
EVENTS = "/api/v1/events"


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


@pytest.fixture(scope="module")
def today() -> date:
    return _query("SELECT (now() AT TIME ZONE 'Europe/Stockholm')::date")[0][0]


@pytest.fixture
def household(local_jwt_secret, client) -> tuple[str, dict[str, str]]:
    """A new household with ten main recipes and no gaps, so every day gets a dinner."""
    org_id = f"org_it_{uuid.uuid4().hex}"
    headers = {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_merge', org_id)}"}
    _recipes(client, headers, *(f"Rätt {n}" for n in range(10)))
    settings = request(client, "GET", "/api/v1/settings", headers=headers).json()
    settings.update(recipeGapDays=0, proteinGapDays=0, proteinFamilyGapDays=0)
    assert request(client, "PUT", "/api/v1/settings", headers=headers, json=settings).status_code == 200
    return org_id, headers


def _start(client, headers, first: date, last: date, **body) -> dict:
    resp = request(
        client,
        "POST",
        PLANS,
        headers=headers,
        json={"firstDay": first.isoformat(), "lastDay": last.isoformat()} | body,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _confirm(client, headers, plan: dict) -> dict:
    resp = request(client, "POST", f"{PLANS}/{plan['id']}/confirm", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body.pop("unusedBought") is None
    return body


def _active(client, headers, first: date, last: date) -> dict:
    return _confirm(client, headers, _start(client, headers, first, last))


def _current(client, headers) -> dict:
    resp = request(client, "GET", f"{PLANS}/current", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _recipe_by_day(plan: dict) -> dict[str, str | None]:
    return {day["date"]: day["dinner"]["recipeId"] if day["dinner"] else None for day in plan["days"]}


def _day(today: date, offset: int) -> str:
    return (today + timedelta(days=offset)).isoformat()


def test_a_draft_starts_while_a_plan_is_active_and_remembers_keep_later_dinners(client, household, today):
    _, headers = household
    active = _active(client, headers, today, today + timedelta(days=6))

    kept = _start(client, headers, today + timedelta(days=3), today + timedelta(days=8))
    assert kept["status"] == "draft"
    assert kept["keepLaterDinners"] is True
    dropped = _start(client, headers, today + timedelta(days=3), today + timedelta(days=8), keepLaterDinners=False)

    current = _current(client, headers)
    assert current["draft"] == dropped
    assert current["draft"]["keepLaterDinners"] is False
    assert current["active"] == active  # nothing changes until the draft is confirmed
    assert active["keepLaterDinners"] is None


def test_a_draft_after_the_active_plan_merges_with_a_gap_between_them(client, household, today):
    org_id, headers = household
    active = _active(client, headers, today, today + timedelta(days=6))
    draft = _start(client, headers, today + timedelta(days=9), today + timedelta(days=15))

    merged = _confirm(client, headers, draft)

    assert merged["id"] == active["id"]
    assert merged["status"] == "active"
    assert merged["keepLaterDinners"] is None
    assert (merged["firstDay"], merged["lastDay"]) == (_day(today, 0), _day(today, 15))
    assert [day["date"] for day in merged["days"]] == [_day(today, n) for n in range(16)]
    assert _recipe_by_day(merged) == (
        _recipe_by_day(active)
        | {_day(today, 7): None, _day(today, 8): None}
        | {day["date"]: day["dinner"]["recipeId"] for day in draft["days"]}
    )
    for gap in merged["days"][7:9]:
        assert (gap["dinner"], gap["noSuitableOption"]) == (None, None)
    assert _current(client, headers) == {"active": merged, "draft": None}
    assert _query("SELECT count(*) FROM plans WHERE household_id = $1", org_id)[0][0] == 1
    assert _query("SELECT count(*) FROM plan_days WHERE household_id = $1", org_id)[0][0] == 16


def test_a_draft_right_after_the_active_plan_leaves_no_gap(client, household, today):
    _, headers = household
    active = _active(client, headers, today, today + timedelta(days=6))
    draft = _start(client, headers, today + timedelta(days=7), today + timedelta(days=13))

    merged = _confirm(client, headers, draft)

    assert merged["id"] == active["id"]
    assert all(day["dinner"] is not None for day in merged["days"])
    assert len(merged["days"]) == 14


def test_an_overlapping_draft_replaces_its_days_and_keeps_the_later_dinners(client, household, today):
    _, headers = household
    active = _active(client, headers, today, today + timedelta(days=13))
    draft = _start(client, headers, today + timedelta(days=3), today + timedelta(days=8))

    merged = _confirm(client, headers, draft)

    assert merged["id"] == active["id"]
    assert (merged["firstDay"], merged["lastDay"]) == (_day(today, 0), _day(today, 13))
    expected = _recipe_by_day(active) | {day["date"]: day["dinner"]["recipeId"] for day in draft["days"]}
    assert _recipe_by_day(merged) == expected


def test_a_draft_that_doesnt_keep_later_dinners_deletes_the_active_days_after_it(client, household, today):
    org_id, headers = household
    active = _active(client, headers, today, today + timedelta(days=13))
    draft = _start(client, headers, today + timedelta(days=3), today + timedelta(days=8), keepLaterDinners=False)

    merged = _confirm(client, headers, draft)

    assert merged["id"] == active["id"]
    assert (merged["firstDay"], merged["lastDay"]) == (_day(today, 0), _day(today, 8))
    assert _recipe_by_day(merged) == {
        day: recipe for day, recipe in _recipe_by_day(active).items() if day < _day(today, 3)
    } | {day["date"]: day["dinner"]["recipeId"] for day in draft["days"]}
    assert _query("SELECT count(*) FROM plan_days WHERE household_id = $1", org_id)[0][0] == 9


def test_a_draft_before_the_active_plan_merges_with_a_gap_before_the_kept_days(client, household, today):
    _, headers = household
    active = _active(client, headers, today + timedelta(days=6), today + timedelta(days=12))
    draft = _start(client, headers, today, today + timedelta(days=2))

    merged = _confirm(client, headers, draft)

    assert merged["id"] == active["id"]
    assert (merged["firstDay"], merged["lastDay"]) == (_day(today, 0), _day(today, 12))
    assert [day["dinner"] is None for day in merged["days"][3:6]] == [True, True, True]
    assert _recipe_by_day(merged) == (
        _recipe_by_day(active)
        | {_day(today, n): None for n in (3, 4, 5)}
        | {day["date"]: day["dinner"]["recipeId"] for day in draft["days"]}
    )


def test_confirming_without_an_active_plan_works_as_before(client, household, today):
    _, headers = household
    draft = _start(client, headers, today, today + timedelta(days=2))

    confirmed = _confirm(client, headers, draft)

    assert confirmed == {**draft, "status": "active", "keepLaterDinners": None, "keepHandAddedDinners": None}


def test_the_draft_keeps_what_was_done_to_its_days_by_hand(client, household, today):
    _, headers = household
    _active(client, headers, today, today + timedelta(days=6))
    draft = _start(client, headers, today + timedelta(days=2), today + timedelta(days=4))
    emptied = _day(today, 3)
    resp = request(client, "DELETE", f"{PLANS}/{draft['id']}/days/{emptied}/dinner", headers=headers)
    assert resp.status_code == 200, resp.text

    merged = _confirm(client, headers, draft)

    assert _recipe_by_day(merged)[emptied] is None
    assert _query(
        "SELECT emptied_by_hand FROM plan_days WHERE plan_id = $1 AND day = $2",
        uuid.UUID(merged["id"]),
        date.fromisoformat(emptied),
    )[0][0]


def test_a_leftovers_day_of_the_draft_eats_from_a_day_of_the_active_plan(client, household, today):
    _, headers = household
    active = _active(client, headers, today, today + timedelta(days=6))
    cooking = _day(today, 5)
    eating = _day(today, 7)
    assert (
        request(
            client,
            "POST",
            EVENTS,
            headers=headers,
            json=_event(date.fromisoformat(eating), "needLeftovers", source=_from_day(date.fromisoformat(cooking))),
        ).status_code
        == 201
    )

    draft = _start(client, headers, today + timedelta(days=7), today + timedelta(days=9))

    leftovers = draft["days"][0]["dinner"]
    assert leftovers["leftoversOf"] == cooking
    assert leftovers["recipeId"] == _recipe_by_day(active)[cooking]
    merged = _confirm(client, headers, draft)
    day = next(day for day in merged["days"] if day["date"] == eating)
    assert day["dinner"]["leftoversOf"] == cooking
    cooks = next(day for day in merged["days"] if day["date"] == cooking)
    assert cooks["dinner"]["servings"] == 4 + leftovers["servings"]


def test_the_gaps_of_a_draft_look_at_the_kept_later_days_and_not_at_the_deleted_ones(client, household, today):
    org_id, headers = household
    # One recipe can't stand next to itself within 5 days.
    settings = request(client, "GET", "/api/v1/settings", headers=headers).json()
    settings.update(recipeGapDays=5)
    assert request(client, "PUT", "/api/v1/settings", headers=headers, json=settings).status_code == 200
    names = _query("SELECT id FROM recipes WHERE household_id = $1", org_id)
    keep_only = names[0]["id"]
    _query("DELETE FROM recipes WHERE household_id = $1 AND id <> $2", org_id, keep_only)
    active = _active(client, headers, today + timedelta(days=4), today + timedelta(days=4))
    assert _recipe_by_day(active)[_day(today, 4)] == str(keep_only)

    kept = _start(client, headers, today + timedelta(days=3), today + timedelta(days=3))
    dropped = _start(client, headers, today + timedelta(days=3), today + timedelta(days=3), keepLaterDinners=False)

    # The only recipe is on day 4: day 3 is within its gap when day 4 is kept, and free when it is deleted.
    assert kept["days"][0]["dinner"] is None
    assert kept["days"][0]["noSuitableOption"]["reasons"] == [{"rule": "recipeGap"}]
    assert dropped["days"][0]["dinner"]["recipeId"] == str(keep_only)


def test_an_event_change_proposes_the_drafts_days_again_towards_the_kept_later_days(client, household, today):
    _, headers = household
    _active(client, headers, today, today + timedelta(days=6))
    draft = _start(client, headers, today + timedelta(days=2), today + timedelta(days=4))
    event = _event(date.fromisoformat(_day(today, 3)), "noDinner")

    assert request(client, "POST", EVENTS, headers=headers, json=event).status_code == 201

    current = _current(client, headers)["draft"]
    assert current["id"] == draft["id"]
    assert current["days"][1]["dinner"] is None


# ───────── Races ─────────


async def _waiting_on_a_lock(connection: asyncpg.Connection, count: int = 1) -> None:
    """Wait until `count` other sessions of this database wait for a lock (Backend architecture, #192)."""
    waiting = 0
    for _ in range(100):
        waiting = await connection.fetchval(
            "SELECT count(*) FROM pg_stat_activity"
            " WHERE datname = current_database() AND pid <> pg_backend_pid() AND wait_event_type = 'Lock'"
        )
        if waiting >= count:
            return
        await asyncio.sleep(0.1)
    raise AssertionError(f"{count} request(s) should be waiting for a lock, and {waiting} are.")


def _own(headers, method: str, path: str, **kwargs) -> httpx.Response:
    with httpx.Client(base_url=base_url(), timeout=30.0) as own:
        return request(own, method, path, headers=headers, **kwargs)


def _while_plans_are_locked(org_id: str, requests: list[tuple[str, str, dict]], headers) -> list[httpx.Response]:
    """Hold the household's plans as a plan change does, send the requests, check that they all wait for the lock,
    release it and return their answers."""

    async def run() -> list[httpx.Response]:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute("SELECT id FROM households WHERE id = $1 FOR NO KEY UPDATE", org_id)
            with ThreadPoolExecutor(max_workers=len(requests)) as pool:
                pending = [
                    asyncio.wrap_future(pool.submit(_own, headers, method, path, **kwargs))
                    for method, path, kwargs in requests
                ]
                await _waiting_on_a_lock(connection, len(requests))
                assert not any(future.done() for future in pending)
                await transaction.commit()
                return list(await asyncio.gather(*pending))
        finally:
            await connection.close()

    return asyncio.run(run())


def test_starting_and_confirming_wait_for_the_households_plans(client, household, today):
    org_id, headers = household
    active = _active(client, headers, today, today + timedelta(days=6))
    draft = _start(client, headers, today + timedelta(days=9), today + timedelta(days=12))

    [confirm] = _while_plans_are_locked(org_id, [("POST", f"{PLANS}/{draft['id']}/confirm", {})], headers)
    assert confirm.status_code == 200, confirm.text
    assert confirm.json()["id"] == active["id"]
    body = {"json": {"firstDay": _day(today, 14), "lastDay": _day(today, 16)}}
    [start] = _while_plans_are_locked(org_id, [("POST", PLANS, body)], headers)
    assert start.status_code == 201, start.text


def test_two_members_confirming_the_same_draft_merge_it_once(client, household, today):
    org_id, headers = household
    _active(client, headers, today, today + timedelta(days=6))
    draft = _start(client, headers, today + timedelta(days=9), today + timedelta(days=12))
    path = f"{PLANS}/{draft['id']}/confirm"

    answers = _while_plans_are_locked(org_id, [("POST", path, {}), ("POST", path, {})], headers)

    assert sorted(answer.status_code for answer in answers) == [200, 404]
    assert _query("SELECT count(*) FROM plans WHERE household_id = $1", org_id)[0][0] == 1
    assert _query("SELECT count(*) FROM plan_days WHERE household_id = $1", org_id)[0][0] == 13


def test_two_members_starting_a_plan_at_once_leave_one_draft(client, household, today):
    org_id, headers = household
    _active(client, headers, today, today + timedelta(days=6))
    first = {"json": {"firstDay": _day(today, 7), "lastDay": _day(today, 9)}}
    second = {"json": {"firstDay": _day(today, 10), "lastDay": _day(today, 12), "keepLaterDinners": False}}

    answers = _while_plans_are_locked(org_id, [("POST", PLANS, first), ("POST", PLANS, second)], headers)

    assert [answer.status_code for answer in answers] == [201, 201]
    assert _query("SELECT count(*) FROM plans WHERE household_id = $1 AND status = 'draft'", org_id)[0][0] == 1


def test_a_merge_and_an_edit_of_the_active_plan_or_an_event_at_once_both_succeed(client, household, today):
    org_id, headers = household
    active = _active(client, headers, today, today + timedelta(days=6))
    draft = _start(client, headers, today + timedelta(days=4), today + timedelta(days=8))
    edit = f"{PLANS}/{active['id']}/days/{_day(today, 1)}/dinner"
    event = {"json": _event(date.fromisoformat(_day(today, 5)), "noDinner")}

    answers = _while_plans_are_locked(
        org_id,
        [("POST", f"{PLANS}/{draft['id']}/confirm", {}), ("DELETE", edit, {}), ("POST", EVENTS, event)],
        headers,
    )

    assert sorted(answer.status_code for answer in answers) == [200, 200, 201]
    assert _query("SELECT count(*) FROM plans WHERE household_id = $1", org_id)[0][0] == 1
    merged = _current(client, headers)["active"]
    assert (merged["firstDay"], merged["lastDay"]) == (_day(today, 0), _day(today, 8))
    assert merged["days"][1]["dinner"] is None
    assert merged["days"][5]["dinner"] is None


# ───────── Gap days, and the gaps of a draft on read ─────────


def test_a_gap_day_is_an_ordinary_empty_day_for_the_picker(client, household, today):
    _, headers = household
    _active(client, headers, today, today + timedelta(days=2))
    merged = _confirm(client, headers, _start(client, headers, today + timedelta(days=5), today + timedelta(days=6)))
    gap = _day(today, 3)
    empty = {"dinner": None, "noSuitableOption": None, "brokenRules": [], "swapDates": []}
    assert merged["days"][3] == {"date": gap, **empty}

    candidates = request(client, "GET", f"{PLANS}/{merged['id']}/days/{gap}/candidates", headers=headers)
    assert candidates.status_code == 200, candidates.text
    assert len(candidates.json()) == 10
    recipe_id = candidates.json()[0]["recipeId"]
    placed = request(
        client, "PUT", f"{PLANS}/{merged['id']}/days/{gap}/dinner", headers=headers, json={"recipeId": recipe_id}
    )
    assert placed.status_code == 200, placed.text
    assert placed.json()["days"][3]["dinner"]["recipeId"] == recipe_id


@pytest.mark.parametrize("keep", [True, False])
def test_a_drafts_broken_rules_look_at_the_kept_later_days_only_and_not_at_the_days_it_replaces(
    client, household, today, keep
):
    """The recipe gap is 5 days. The active plan has a recipe on day 4 and on day 6, the draft covers days 3 to 5."""
    org_id, headers = household
    settings = request(client, "GET", "/api/v1/settings", headers=headers).json()
    settings.update(recipeGapDays=5)
    assert request(client, "PUT", "/api/v1/settings", headers=headers, json=settings).status_code == 200
    recipe = _query("SELECT id FROM recipes WHERE household_id = $1 LIMIT 1", org_id)[0]["id"]
    active = uuid.UUID(_active(client, headers, today + timedelta(days=4), today + timedelta(days=4))["id"])
    _query(
        "INSERT INTO plan_days (plan_id, household_id, day, recipe_id, recipe_name, servings)"
        " VALUES ($1, $2, $3, $4, 'X', 4)",
        active,
        org_id,
        today + timedelta(days=7),
        recipe,
    )
    _query("UPDATE plans SET last_day = $2 WHERE id = $1", active, today + timedelta(days=7))
    draft = _start(client, headers, today + timedelta(days=3), today + timedelta(days=5), keepLaterDinners=keep)

    # The draft's other days are emptied, so only the active plan's days can break the rule.
    for other in (4, 5):
        emptied = request(client, "DELETE", f"{PLANS}/{draft['id']}/days/{_day(today, other)}/dinner", headers=headers)
        assert emptied.status_code == 200, emptied.text

    def broken(day: int) -> list:
        placed = request(
            client,
            "PUT",
            f"{PLANS}/{draft['id']}/days/{_day(today, day)}/dinner",
            headers=headers,
            json={"recipeId": str(recipe)},
        )
        assert placed.status_code == 200, placed.text
        return placed.json()["days"][day - 3]["brokenRules"]

    # Day 4 of the active plan is replaced by the draft: it counts for nothing, so day 3 only meets day 7's recipe
    # (4 days later, inside the gap) while it is kept.
    assert broken(3) == ([{"rule": "recipeGap"}] if keep else [])
