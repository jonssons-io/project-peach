"""
Household settings end to end: the defaults, saving, the household_settings row, and the dinner calendar rules.
Every test uses its own household. Responses are checked against openapi/peach.yaml.
"""

import asyncio
import os
import uuid

import asyncpg
import httpx
import pytest

from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request
from tests.settings_helpers import DEFAULT_SETTINGS_JSON, settings_body

# A calendar every user may write to in the fake Google, with a writer who is a member in the fake Clerk, so the
# background calendar sync finds nothing wrong with it. The calendar flow itself is in test_calendar_flow.py.
CALENDAR_ID = "familjen@group.calendar.google.com"
WRITER = "user_member_it_writer"


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=10.0) as http_client:
        yield http_client


def _new_household(secret: str, user_id: str = "user_it_settings") -> tuple[str, dict[str, str]]:
    org_id = f"org_it_{uuid.uuid4().hex}"
    return org_id, {"Authorization": f"Bearer {mint_local_token(secret, user_id, org_id)}"}


@pytest.fixture
def household(local_jwt_secret) -> tuple[str, dict[str, str]]:
    """A new household, and the auth header of a member."""
    return _new_household(local_jwt_secret)


def _db(query: str, *args):
    async def run():
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            return await connection.fetch(query, *args)
        finally:
            await connection.close()

    return asyncio.run(run())


def _row(org_id: str):
    rows = _db("SELECT * FROM household_settings WHERE household_id = $1", org_id)
    return rows[0] if rows else None


def _store_calendar(org_id: str) -> None:
    """Give the household a dinner calendar picked by another member, WRITER."""
    _db(
        "UPDATE household_settings SET dinner_calendar_id = $2, dinner_calendar_name = 'Familjen',"
        " dinner_calendar_color_id = '6', dinner_calendar_connected_by = $3 WHERE household_id = $1",
        org_id,
        CALENDAR_ID,
        WRITER,
    )


def test_a_household_that_never_saved_gets_the_defaults_and_no_row(client, household):
    org_id, headers = household

    resp = request(client, "GET", "/api/v1/settings", headers=headers)

    assert resp.status_code == 200
    assert resp.json() == DEFAULT_SETTINGS_JSON
    assert _row(org_id) is None


def test_saved_settings_are_stored_and_read_back(client, household):
    org_id, headers = household
    body = settings_body()

    saved = request(client, "PUT", "/api/v1/settings", headers=headers, json=body)

    assert saved.status_code == 200
    assert saved.json() == body
    assert request(client, "GET", "/api/v1/settings", headers=headers).json() == body
    row = _row(org_id)
    assert row["max_cooking_minutes_monday"] == 30
    assert row["max_cooking_minutes_tuesday"] is None
    assert row["max_cooking_minutes_friday"] == 600
    assert row["protein_family_gap_days"] == 0
    assert row["big_shopping_day"] == "thursday"
    assert row["always_make_leftovers"] is True
    assert row["dinner_calendar_id"] is None


def test_saving_again_replaces_the_row(client, household):
    org_id, headers = household
    request(client, "PUT", "/api/v1/settings", headers=headers, json=settings_body())
    first = _row(org_id)

    body = settings_body(defaultServings=2, maxCookingMinutes=DEFAULT_SETTINGS_JSON["maxCookingMinutes"])
    resp = request(client, "PUT", "/api/v1/settings", headers=headers, json=body)

    assert resp.status_code == 200
    assert request(client, "GET", "/api/v1/settings", headers=headers).json() == body
    second = _row(org_id)
    assert second["default_servings"] == 2
    assert second["max_cooking_minutes_monday"] is None
    assert second["created_at"] == first["created_at"]
    assert second["updated_at"] > first["updated_at"]


def test_settings_belong_to_the_household_in_the_token(client, local_jwt_secret):
    org_a, headers_a = _new_household(local_jwt_secret)
    org_b, headers_b = _new_household(local_jwt_secret)

    request(client, "PUT", "/api/v1/settings", headers=headers_a, json=settings_body(householdId=org_b))

    assert request(client, "GET", "/api/v1/settings", headers=headers_a).json() == settings_body()
    assert request(client, "GET", "/api/v1/settings", headers=headers_b).json() == DEFAULT_SETTINGS_JSON
    assert _row(org_a) is not None
    assert _row(org_b) is None


def test_invalid_settings_are_422_and_nothing_is_saved(client, household):
    org_id, headers = household

    resp = request(client, "PUT", "/api/v1/settings", headers=headers, json=settings_body(packTolerancePercent=101))

    assert resp.status_code == 422
    assert resp.headers["content-type"] == "application/problem+json"
    assert _row(org_id) is None


def test_changing_only_the_colour_keeps_the_calendar_and_its_writer(client, local_jwt_secret):
    org_id, headers = _new_household(local_jwt_secret, user_id="user_it_other_member")
    request(client, "PUT", "/api/v1/settings", headers=headers, json=settings_body())
    _store_calendar(org_id)
    calendar = request(client, "GET", "/api/v1/settings", headers=headers).json()["dinnerCalendar"]

    body = settings_body(dinnerCalendar=calendar | {"colorId": "2"})
    resp = request(client, "PUT", "/api/v1/settings", headers=headers, json=body)

    assert resp.status_code == 200
    assert resp.json()["dinnerCalendar"] == {
        "calendarId": CALENDAR_ID,
        "calendarName": "Familjen",
        "colorId": "2",
        "connectedByUserId": WRITER,
        "problem": None,
    }
    assert _row(org_id)["dinner_calendar_color_id"] == "2"


def test_null_calendar_turns_the_sync_off(client, household):
    org_id, headers = household
    request(client, "PUT", "/api/v1/settings", headers=headers, json=settings_body())
    _store_calendar(org_id)

    resp = request(client, "PUT", "/api/v1/settings", headers=headers, json=settings_body(dinnerCalendar=None))

    assert resp.status_code == 200
    assert resp.json()["dinnerCalendar"] is None
    row = _row(org_id)
    assert row["dinner_calendar_id"] is None
    assert row["dinner_calendar_connected_by"] is None


def test_a_new_calendar_the_caller_cant_write_to_is_422_and_keeps_the_old_one(client, household):
    org_id, headers = household
    request(client, "PUT", "/api/v1/settings", headers=headers, json=settings_body())
    _store_calendar(org_id)
    body = settings_body(dinnerCalendar={"calendarId": "helgdagar@group.calendar.google.com", "colorId": "6"})

    resp = request(client, "PUT", "/api/v1/settings", headers=headers, json=body)

    assert resp.status_code == 422
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["code"] == "calendarNotWritable"
    assert _row(org_id)["dinner_calendar_id"] == CALENDAR_ID
