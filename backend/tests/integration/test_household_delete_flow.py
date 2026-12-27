"""
Deleting a household through Clerk's organization.deleted webhook, against the database of the local compose stack.
Every response is checked against openapi/peach.yaml.

Two guards keep later tables covered:
- test_every_household_table_is_deleted_with_its_household reads the schema from pg_catalog and fails on a table
  that holds household data without a cascading foreign key to households.
- test_organization_deleted_deletes_the_household_and_everything_it_owns fills every table that has a household_id
  and fails on a table it left empty, so a new table must be added to it (and is then checked end to end).
"""

import asyncio
import json
import os
import time
import uuid
from datetime import date, timedelta

import asyncpg
import httpx
import pytest

from app.clerk_webhook import sign, signing_key
from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request
from tests.push_helpers import subscription_body
from tests.settings_helpers import settings_body

FAKE_PUSH = "http://fake-push:8080"


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


def _query(query: str, *args):
    async def run():
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            return await connection.fetch(query, *args)
        finally:
            await connection.close()

    return asyncio.run(run())


def _household(secret: str) -> tuple[str, dict[str, str]]:
    org_id = f"org_it_{uuid.uuid4().hex}"
    # A member in the fake Clerk, so the calendar sync writes with their Google account.
    return org_id, {"Authorization": f"Bearer {mint_local_token(secret, 'user_member_it_delete', org_id)}"}


def _organization_deleted(org_id: str) -> dict:
    return {
        "type": "organization.deleted",
        "object": "event",
        "data": {"id": org_id, "object": "organization", "deleted": True},
        "timestamp": int(time.time() * 1000),
        "instance_id": "ins_it",
    }


def _webhook(client, payload: dict, *, message_id: str | None = None, secret: str | None = None) -> httpx.Response:
    """POST the event to the webhook, signed as Clerk (Svix) signs it."""
    body = json.dumps(payload).encode()
    message_id = message_id or f"msg_it_{uuid.uuid4().hex}"
    timestamp = str(int(time.time()))
    key = signing_key(secret or os.environ["CLERK_WEBHOOK_SIGNING_SECRET"])
    headers = {
        "svix-id": message_id,
        "svix-timestamp": timestamp,
        "svix-signature": f"v1,{sign(key, message_id, timestamp, body)}",
        "content-type": "application/json",
    }
    return request(client, "POST", "/webhooks/clerk", headers=headers, content=body)


def _household_tables() -> list[str]:
    rows = _query(
        "SELECT table_name FROM information_schema.columns"
        " WHERE table_schema = 'public' AND column_name = 'household_id' ORDER BY table_name"
    )
    return [row["table_name"] for row in rows]


def _counts(org_id: str) -> dict[str, int]:
    """Rows per table for this household, households itself included."""
    counts = {
        table: _query(f"SELECT count(*) FROM {table} WHERE household_id = $1", org_id)[0][0]  # noqa: S608
        for table in _household_tables()
    }
    counts["households"] = _query("SELECT count(*) FROM households WHERE id = $1", org_id)[0][0]
    return counts


def _fill(client, headers, org_id: str) -> None:
    """Something in every household table, through the API."""
    assert request(client, "PUT", "/api/v1/settings", headers=headers, json=settings_body()).status_code == 200
    endpoint = f"{FAKE_PUSH}/push/delete-{uuid.uuid4().hex}"
    resp = request(client, "POST", "/api/v1/push/subscriptions", headers=headers, json=subscription_body(endpoint))
    assert resp.status_code in (200, 201, 204), resp.text

    category = request(client, "POST", "/api/v1/store-categories", headers=headers, json={"name": "Chark"})
    assert category.status_code == 201, category.text
    usual = request(
        client,
        "POST",
        "/api/v1/usual-items",
        headers=headers,
        json={"id": str(uuid.uuid4()), "name": "Toalettpapper", "storeCategoryId": category.json()["id"], "unit": None},
    )
    assert usual.status_code == 201, usual.text
    family = request(client, "POST", "/api/v1/protein-families", headers=headers, json={"name": "Fläsk", "emoji": "🐷"})
    assert family.status_code == 201, family.text
    ingredient = request(
        client,
        "POST",
        "/api/v1/ingredients",
        headers=headers,
        json={
            "name": "Bacon",
            "storeCategoryId": category.json()["id"],
            "baseUnit": "g",
            "fresh": False,
            "canBeFrozen": True,
            "freezerMode": "wholePack",
            "thawDaysAhead": 1,
            "isProtein": True,
            "proteinFamilyId": family.json()["id"],
        },
    )
    assert ingredient.status_code == 201, ingredient.text
    bacon_id = ingredient.json()["id"]
    # Not frozen, so the shopping list has a row for it once the plan is confirmed.
    salt = request(
        client,
        "POST",
        "/api/v1/ingredients",
        headers=headers,
        json={
            "name": "Salt",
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
    assert salt.status_code == 201, salt.text
    salt_id = salt.json()["id"]

    pack = request(
        client, "POST", "/api/v1/freezer-packs", headers=headers, json={"ingredientId": bacon_id, "size": 140}
    )
    assert pack.status_code == 201, pack.text
    side = request(
        client,
        "POST",
        "/api/v1/recipes",
        headers=headers,
        json={
            "name": "Coleslaw",
            "servings": 4,
            "cookingMinutes": 15,
            "lines": [{"ingredientId": bacon_id, "amount": 20}],
            "instructions": None,
            "sourceUrl": None,
            "leftoverFriendly": False,
            "freezable": False,
            "specialTags": [],
            "mainProteinIngredientId": None,
            "emoji": None,
            "isSide": True,
            "sides": [],
        },
    )
    assert side.status_code == 201, side.text
    recipe = request(
        client,
        "POST",
        "/api/v1/recipes",
        headers=headers,
        json={
            "name": "Baconwraps",
            "servings": 4,
            "cookingMinutes": 30,
            "lines": [{"ingredientId": bacon_id, "amount": 140}, {"ingredientId": salt_id, "amount": 5}],
            "instructions": None,
            "sourceUrl": None,
            "leftoverFriendly": False,
            "freezable": True,
            "specialTags": ["Fest"],
            "mainProteinIngredientId": bacon_id,
            "emoji": None,
            "isSide": False,
            "sides": [
                {"kind": "recipe", "recipeId": side.json()["id"], "always": False},
                {"kind": "ingredient", "ingredientId": bacon_id, "always": False, "amount": 100},
            ],
        },
    )
    assert recipe.status_code == 201, recipe.text
    meal = request(
        client, "POST", "/api/v1/freezer-meals", headers=headers, json={"recipeId": recipe.json()["id"], "servings": 2}
    )
    assert meal.status_code == 201, meal.text
    join_link = request(client, "POST", "/api/v1/household/join-link", headers=headers)
    assert join_link.status_code == 201, join_link.text
    today = _query("SELECT (now() AT TIME ZONE 'Europe/Stockholm')::date")[0][0].isoformat()
    plan = request(client, "POST", "/api/v1/plans", headers=headers, json={"firstDay": today, "lastDay": today})
    assert plan.status_code == 201, plan.text
    confirmed = request(client, "POST", f"/api/v1/plans/{plan.json()['id']}/confirm", headers=headers)
    assert confirmed.status_code == 200, confirmed.text
    # The planner may serve the meal from the freezer today, so place a cooked dinner for the calendar entry.
    placed = request(
        client,
        "PUT",
        f"/api/v1/plans/{plan.json()['id']}/days/{today}/dinner",
        headers=headers,
        json={"recipeId": recipe.json()["id"]},
    )
    assert placed.status_code == 200, placed.text
    calendar = {"calendarId": f"it-delete-{uuid.uuid4().hex}@group.calendar.google.com", "colorId": "6"}
    resp = request(client, "PUT", "/api/v1/settings", headers=headers, json=settings_body(dinnerCalendar=calendar))
    assert resp.status_code == 200, resp.text
    for _ in range(100):  # the calendar sync writes today's entry in the background
        if _query("SELECT 1 FROM calendar_entries WHERE calendar_id = $1", calendar["calendarId"]):
            break
        time.sleep(0.1)
    else:
        raise AssertionError("The calendar sync wrote no entry for today's dinner")
    # An event that reserves the meal fills events and event_freezer_meals. Tomorrow, so today keeps its entry.
    tomorrow = (date.fromisoformat(today) + timedelta(days=1)).isoformat()
    event = request(
        client,
        "POST",
        "/api/v1/events",
        headers=headers,
        json={
            "kind": "needLeftovers",
            "date": tomorrow,
            "note": None,
            "source": {"from": "freezer", "mealIds": [meal.json()["id"]]},
        },
    )
    assert event.status_code == 201, event.text
    # A day the planner gives a ready-made meal fills plan_day_freezer_meals: a limited-time day no recipe fits, in a
    # draft after the active plan.
    stew = request(
        client,
        "POST",
        "/api/v1/recipes",
        headers=headers,
        json={
            "name": "Gryta",
            "servings": 4,
            "cookingMinutes": 60,
            "lines": [{"ingredientId": bacon_id, "amount": 10}],
            "instructions": None,
            "sourceUrl": None,
            "leftoverFriendly": False,
            "freezable": True,
            "specialTags": [],
            "mainProteinIngredientId": None,
            "emoji": None,
            "isSide": False,
            "sides": [],
        },
    )
    assert stew.status_code == 201, stew.text
    stew_box = request(
        client, "POST", "/api/v1/freezer-meals", headers=headers, json={"recipeId": stew.json()["id"], "servings": 6}
    )
    assert stew_box.status_code == 201, stew_box.text
    later = (date.fromisoformat(today) + timedelta(days=5)).isoformat()
    limited = request(
        client,
        "POST",
        "/api/v1/events",
        headers=headers,
        json={"kind": "limitedTime", "date": later, "note": None, "maxMinutes": 10},
    )
    assert limited.status_code == 201, limited.text
    draft = request(client, "POST", "/api/v1/plans", headers=headers, json={"firstDay": later, "lastDay": later})
    assert draft.status_code == 201, draft.text
    assert draft.json()["days"][0]["dinner"]["fromFreezer"], "the planner should serve the box on the limited day"
    # A sent thaw reminder: the API arms only moments the plan wants and still ahead, which a test can't rely on the
    # clock for, and deletes an unsent row the plan doesn't want.
    _query(
        "INSERT INTO thaw_reminders (household_id, moment, sent_at) VALUES ($1, now() + interval '1 day', now())",
        org_id,
    )
    # This month's freezer reminder (#392), claimed here so the API's worker can't add the row while a test counts.
    _query(
        "INSERT INTO freezer_reminders (household_id, month)"
        " VALUES ($1, date_trunc('month', now() AT TIME ZONE 'Europe/Stockholm')::date) ON CONFLICT DO NOTHING",
        org_id,
    )
    # A member who is shopping a list (#167): the API writes it when a status is set, which needs a row to set it on.
    _query(
        "INSERT INTO shopping_shoppers (household_id, list_id, member_id, name)"
        " SELECT household_id, id, 'user_member_anna', 'Anna' FROM shopping_lists WHERE household_id = $1 LIMIT 1",
        org_id,
    )


def test_every_household_table_is_deleted_with_its_household():
    # Every foreign key to households cascades, so deleting the households row deletes the household's data.
    not_cascading = _query(
        "SELECT conrelid::regclass::text AS table_name, conname FROM pg_constraint"
        " WHERE contype = 'f' AND confrelid = 'households'::regclass AND confdeltype <> 'c' ORDER BY 1, 2"
    )
    assert [tuple(row) for row in not_cascading] == [], "foreign keys to households must be ON DELETE CASCADE"

    # Every table with a household_id references households with it directly, so no table is reached only through
    # another one.
    direct = _query(
        "SELECT c.conrelid::regclass::text AS table_name FROM pg_constraint c"
        " JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]"
        " WHERE c.contype = 'f' AND c.confrelid = 'households'::regclass"
        " AND cardinality(c.conkey) = 1 AND a.attname = 'household_id'"
    )
    missing = sorted(set(_household_tables()) - {row["table_name"] for row in direct})
    assert missing == [], "add household_id REFERENCES households (id) ON DELETE CASCADE to these tables"

    # A table that points at household data is household data too, so it must have a household_id (and is then
    # covered above). Otherwise a cascade would leave it behind, or the household delete would fail on it.
    household_tables = set(_household_tables())
    referencing = _query(
        "SELECT DISTINCT conrelid::regclass::text AS table_name, confrelid::regclass::text AS referenced"
        " FROM pg_constraint WHERE contype = 'f'"
    )
    outside = sorted(
        (row["table_name"], row["referenced"])
        for row in referencing
        if row["referenced"] in household_tables and row["table_name"] not in household_tables
    )
    assert outside == [], "tables that reference household data need a household_id"


def test_organization_deleted_deletes_the_household_and_everything_it_owns(client, local_jwt_secret):
    org_id, headers = _household(local_jwt_secret)
    other_id, other_headers = _household(local_jwt_secret)
    _fill(client, headers, org_id)
    _fill(client, other_headers, other_id)

    before = _counts(org_id)
    empty = sorted(table for table, count in before.items() if count == 0)
    assert empty == [], "_fill must put a row in every household table, so this test covers it end to end"
    other_before = _counts(other_id)

    resp = _webhook(client, _organization_deleted(org_id))

    assert resp.status_code == 204
    assert resp.content == b""
    assert _counts(org_id) == dict.fromkeys(before, 0)
    assert _counts(other_id) == other_before
    assert request(client, "GET", "/api/v1/recipes", headers=other_headers).json()[0]["name"] == "Baconwraps"


def test_the_same_event_again_and_an_unknown_organization_change_nothing(client, local_jwt_secret):
    org_id, headers = _household(local_jwt_secret)
    other_id, other_headers = _household(local_jwt_secret)
    _fill(client, headers, org_id)
    _fill(client, other_headers, other_id)
    other_before = _counts(other_id)
    event = _organization_deleted(org_id)

    assert _webhook(client, event, message_id="msg_it_repeat_" + org_id).status_code == 204
    assert _webhook(client, event, message_id="msg_it_repeat_" + org_id).status_code == 204
    assert _webhook(client, _organization_deleted(f"org_it_unknown_{uuid.uuid4().hex}")).status_code == 204

    assert set(_counts(org_id).values()) == {0}
    assert _counts(other_id) == other_before


def test_a_bad_signature_is_refused_and_deletes_nothing(client, local_jwt_secret):
    org_id, headers = _household(local_jwt_secret)
    _fill(client, headers, org_id)
    before = _counts(org_id)

    wrong_secret = _webhook(client, _organization_deleted(org_id), secret="whsec_bm90LXRoZS1zaWduaW5nLXNlY3JldA==")
    unsigned = request(
        client, "POST", "/webhooks/clerk", headers=headers, content=json.dumps(_organization_deleted(org_id)).encode()
    )

    for resp in (wrong_secret, unsigned):
        assert resp.status_code == 400
        assert resp.headers["content-type"] == "application/problem+json"
    assert wrong_secret.json()["detail"] == "Invalid webhook signature."
    assert unsigned.json()["detail"] == "Missing webhook signature headers."
    assert _counts(org_id) == before


def test_other_events_are_acknowledged_and_ignored(client, local_jwt_secret):
    org_id, headers = _household(local_jwt_secret)
    _fill(client, headers, org_id)
    before = _counts(org_id)

    resp = _webhook(client, {"type": "organization.updated", "data": {"id": org_id, "object": "organization"}})

    assert resp.status_code == 204
    assert _counts(org_id) == before
