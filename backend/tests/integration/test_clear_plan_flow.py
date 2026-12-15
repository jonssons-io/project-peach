"""
Clearing all planned dinners end to end (#138), against the database of the local compose stack.

`POST /api/v1/plans/current/clear` removes the confirmed plan's days from today on and the draft whole. The packs the
removed days held are back in the freezer, what has passed and the hand-added days stay as they are, and a stash pass
racing the request double-deducts nothing. Every response is checked against openapi/peach.yaml. Every test uses its
own household.
"""

# ruff: noqa: F811 (the imported fixtures are used by name)
from __future__ import annotations

import asyncio
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import asyncpg
import httpx

from tests.integration.live_api_utils import request
from tests.integration.test_freezer_planning_flow import (  # noqa: F401 (fixtures)
    CURRENT,
    _plan,
    client,
    freezer,
    household,
    today,
)
from tests.integration.test_plans_flow import _query
from tests.integration.test_slot_picker_flow import _waiting_on_a_lock
from tests.integration.test_stash_deduction_flow import (
    _draft_with,
    _hand_rows,
    _listed,
    _own,
    _put_hand,
    _rows,
    _settle,
)

CLEAR = "/api/v1/plans/current/clear"
NOTHING = {"active": None, "draft": None, "unusedBought": None}


def _clear_all(client, headers) -> dict:
    resp = request(client, "POST", CLEAR, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _plan_row(plan_id):
    rows = _query("SELECT first_day, last_day FROM plans WHERE id = $1", plan_id)
    return rows[0] if rows else None


def _days_of(plan_id) -> list:
    return [row["day"] for row in _query("SELECT day FROM plan_days WHERE plan_id = $1 ORDER BY day", plan_id)]


def test_clearing_needs_a_token(client):
    resp = client.post(CLEAR)
    assert resp.status_code == 401, resp.text


def test_clearing_removes_the_days_from_today_on_returns_the_packs_and_keeps_the_past(
    client, household, freezer, today
):
    org_id, headers = household
    yesterday = today - timedelta(days=1)
    filet = freezer.pack("filet", "Fläskfilé", 600)
    spare = freezer.pack("spare", "Fläskfilé", 600)
    tortillas = freezer.pack("tortillas", "Tortilla", 12)
    plan_id = _plan(
        org_id,
        freezer,
        {yesterday: "Annan", today: "Filégryta", today + timedelta(days=1): "Tacos", today + timedelta(days=2): None},
    )
    _settle(org_id)
    assert _listed(client, headers) == {spare: 600, tortillas: 4}
    assert [day for day, _, _ in _rows(plan_id)] == [today, today + timedelta(days=1)]

    assert _clear_all(client, headers) == NOTHING

    # The plan stays with its id and ends yesterday, its past day is kept, and its packs are back.
    row = _plan_row(plan_id)
    assert row["last_day"] == yesterday
    assert _days_of(plan_id) == [yesterday]
    assert _rows(plan_id) == []
    assert _listed(client, headers) == {filet: 600, spare: 600, tortillas: 12}
    assert request(client, "GET", CURRENT, headers=headers).json() == {"active": None, "draft": None}
    # A stash pass finds nothing to change, and clearing again is not an error.
    _settle(org_id)
    assert _listed(client, headers) == {filet: 600, spare: 600, tortillas: 12}
    assert _clear_all(client, headers) == NOTHING


def test_a_plan_with_no_past_day_is_deleted_and_so_is_the_draft(client, household, freezer, today):
    org_id, headers = household
    first = today + timedelta(days=1)
    filet = freezer.pack("filet", "Fläskfilé", 600)
    plan_id = _plan(org_id, freezer, {first: "Filégryta", first + timedelta(days=1): "Annan"})
    _settle(org_id)
    assert _listed(client, headers) == {}
    draft = _draft_with(client, headers, freezer, first + timedelta(days=5), ["Annan", "Annan"])

    assert _clear_all(client, headers) == NOTHING

    assert _plan_row(plan_id) is None
    assert _query("SELECT count(*) AS n FROM plans WHERE id = $1", draft["id"])[0]["n"] == 0
    assert _listed(client, headers) == {filet: 600}


def test_clearing_with_nothing_to_clear_is_a_200(client, household):
    _, headers = household
    assert _clear_all(client, headers) == NOTHING


def test_what_has_been_eaten_stays_eaten_and_hand_added_days_are_left_alone(client, household, freezer, today):
    org_id, headers = household
    yesterday = today - timedelta(days=1)
    tortillas = freezer.pack("tortillas", "Tortilla", 20)
    hand_pack = freezer.pack("hand", "Fläskfilé", 600)
    spare = freezer.pack("spare", "Fläskfilé", 600)
    plan_id = _plan(org_id, freezer, {yesterday: "Annan", today: "Tacos"})
    hand_day = today + timedelta(days=20)
    _put_hand(client, headers, hand_day, freezer.recipes["Filégryta"])
    # Yesterday ate 4 tortillas; the pass makes that final.
    _query(
        "INSERT INTO freezer_pack_deductions (plan_id, household_id, day, pack_id, amount, signature)"
        " VALUES ($1, $2, $3, $4, 4, 'old')",
        plan_id,
        org_id,
        yesterday,
        uuid.UUID(tortillas),
    )
    _settle(org_id)
    assert _listed(client, headers)[tortillas] == 8

    assert _clear_all(client, headers) == NOTHING

    # Today's 8 tortillas are back, yesterday's stay eaten, and the hand-added day still holds its pack.
    listed = _listed(client, headers)
    assert listed[tortillas] == 16
    assert hand_pack not in listed and spare in listed
    assert _hand_rows(org_id) == [("hand", hand_day, hand_pack, 600)]
    assert _days_of(plan_id) == [yesterday]
    days = request(
        client, "GET", f"/api/v1/plans/days?from={hand_day.isoformat()}&to={hand_day.isoformat()}", headers=headers
    )
    assert [d["date"] for d in days.json()] == [hand_day.isoformat()]


def test_a_stash_pass_racing_a_clear_double_deducts_and_loses_nothing(client, household, freezer, today):
    """Both wait for the household's plans, held here, and then run one after the other."""
    org_id, headers = household
    first = today + timedelta(days=1)
    filet = freezer.pack("filet", "Fläskfilé", 600)
    tortillas = freezer.pack("tortillas", "Tortilla", 12)
    plan_id = _plan(org_id, freezer, {first: "Filégryta", first + timedelta(days=1): "Tacos"})
    _settle(org_id)
    assert _listed(client, headers) == {tortillas: 4}

    async def run() -> list[httpx.Response]:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute("SELECT 1 FROM households WHERE id = $1 FOR NO KEY UPDATE", org_id)
            with ThreadPoolExecutor(max_workers=3) as pool:
                pending = [
                    asyncio.wrap_future(pool.submit(_own, "POST", headers, CLEAR)),
                    asyncio.wrap_future(pool.submit(_settle, org_id)),
                ]
                try:
                    # One of them is seen waiting; the other follows within moments.
                    await _waiting_on_a_lock(connection, count=1)
                    await asyncio.sleep(1)
                finally:
                    await transaction.rollback()
                return [r for r in await asyncio.gather(*pending) if r is not None]
        finally:
            await connection.close()

    responses = asyncio.run(run())

    assert [r.status_code for r in responses] == [200], [r.text for r in responses]
    assert responses[0].json() == NOTHING
    assert _rows(plan_id) == []
    assert _listed(client, headers) == {filet: 600, tortillas: 12}
