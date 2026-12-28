"""
Google Calendar end to end, against the local compose stack: its fake Clerk hands out Google tokens, and its fake
Google (tests/integration/fake_google_service.py) keeps the events the API writes. Every response is checked against
openapi/peach.yaml. Every test uses its own household and its own calendar, so their entries never mix.

The fake Clerk treats users named `user_member_…` as members of every household; the writer must be one, or the sync
finds that they left. Entries are written in the background, so the tests wait for them.
"""

from __future__ import annotations

import asyncio
import os
import re
import time
import uuid
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import asyncpg
import httpx
import pytest

from app.services.calendar_sync import event_id
from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request
from tests.settings_helpers import settings_body

APP_URL = "http://localhost:5173"  # APP_URL in docker-compose.yml
WAIT_SECONDS = 15.0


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


@pytest.fixture(scope="module")
def today() -> date:
    return _query("SELECT (now() AT TIME ZONE 'Europe/Stockholm')::date")[0][0]


def _headers(secret: str, org_id: str, user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {mint_local_token(secret, user_id, org_id)}"}


def _member(secret: str, user: str = "user_member_it_cal") -> tuple[str, dict[str, str]]:
    org_id = f"org_it_{uuid.uuid4().hex}"
    return org_id, _headers(secret, org_id, user)


def _calendar_id(kind: str = "it") -> str:
    return f"{kind}-{uuid.uuid4().hex}@group.calendar.google.com"


def _events(calendar_id: str) -> dict[str, dict[str, Any]]:
    """The fake Google's events in the calendar, by id, cancelled ones included."""
    resp = httpx.get(f"{os.environ['LIVE_FAKE_GOOGLE_URL']}/test/calendars/{calendar_id}/events", timeout=10.0)
    resp.raise_for_status()
    return {event["id"]: event for event in resp.json()["items"]}


def _shown(calendar_id: str) -> dict[str, str]:
    """Day → title of the calendar's events that aren't deleted."""
    return {e["start"]["date"]: e["summary"] for e in _events(calendar_id).values() if e.get("status") != "cancelled"}


def _wait_for(check: Callable[[], Any], what: str) -> Any:
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        result = check()
        if result:
            return result
        if time.monotonic() > deadline:
            raise AssertionError(f"Waited {WAIT_SECONDS} s for {what}")
        time.sleep(0.1)


def _wait_shown(calendar_id: str, expected: dict[str, str]) -> None:
    _wait_for(
        lambda: _shown(calendar_id) == expected, f"{calendar_id} to show {expected}, it shows {_shown(calendar_id)}"
    )


def _entry_days(org_id: str) -> list[date]:
    return [
        row["day"] for row in _query("SELECT day FROM calendar_entries WHERE household_id = $1 ORDER BY day", org_id)
    ]


def _wait_entries(org_id: str, count: int) -> list[date]:
    """The household's entry rows, once there are `count`. The sync writes an event to Google first and saves its row
    with the run's commit at the end, so an event that shows can be a moment ahead of its row."""
    _wait_for(lambda: len(_entry_days(org_id)) == count, f"{count} entry rows for {org_id}, now {_entry_days(org_id)}")
    return _entry_days(org_id)


def _pick(client, headers, calendar_id: str, color_id: str = "6") -> httpx.Response:
    body = settings_body(dinnerCalendar={"calendarId": calendar_id, "colorId": color_id})
    return request(client, "PUT", "/api/v1/settings", headers=headers, json=body)


def _recipe_body(name: str, *, lines: list[dict], main: str | None = None, emoji: str | None = None) -> dict:
    return {
        "name": name,
        "servings": 4,
        "cookingMinutes": 30,
        "lines": lines,
        "instructions": None,
        "sourceUrl": None,
        "leftoverFriendly": False,
        "freezable": False,
        "specialTags": [],
        "mainProteinIngredientId": main,
        "emoji": emoji,
        "isSide": False,
        "sides": [],
    }


def _kitchen(client, headers) -> dict[str, str]:
    """Fläskfilé (🐷 from its main protein's family Fläsk) and Tacos (its own 🌮), by name."""
    category = request(client, "POST", "/api/v1/store-categories", headers=headers, json={"name": "Chark"})
    family = request(client, "POST", "/api/v1/protein-families", headers=headers, json={"name": "Fläsk", "emoji": "🐷"})
    assert family.status_code == 201, family.text
    pork_body = {
        "name": "Fläskfilé",
        "storeCategoryId": category.json()["id"],
        "baseUnit": "g",
        "fresh": True,
        "canBeFrozen": False,
        "freezerMode": None,
        "thawDaysAhead": None,
        "isProtein": True,
        "proteinFamilyId": family.json()["id"],
    }
    pork = request(client, "POST", "/api/v1/ingredients", headers=headers, json=pork_body)
    assert pork.status_code == 201, pork.text
    # Tacos is of beef, another family, so the planner can put the two on days next to each other.
    beef_family = request(
        client, "POST", "/api/v1/protein-families", headers=headers, json={"name": "Nöt", "emoji": "🐮"}
    )
    assert beef_family.status_code == 201, beef_family.text
    beef = request(
        client,
        "POST",
        "/api/v1/ingredients",
        headers=headers,
        json=pork_body | {"name": "Nötfärs", "proteinFamilyId": beef_family.json()["id"]},
    )
    assert beef.status_code == 201, beef.text
    lines = [{"ingredientId": pork.json()["id"], "amount": 500}]
    ids = {"family": family.json()["id"], "pork": pork.json()["id"]}
    for body in (
        _recipe_body("Fläskfilé", lines=lines, main=pork.json()["id"]),
        _recipe_body(
            "Tacos", lines=[{"ingredientId": beef.json()["id"], "amount": 500}], main=beef.json()["id"], emoji="🌮"
        ),
    ):
        resp = request(client, "POST", "/api/v1/recipes", headers=headers, json=body)
        assert resp.status_code == 201, resp.text
        ids[body["name"]] = resp.json()["id"]
    return ids


def _confirmed_plan(client, headers, first: date, last: date) -> dict[str, str | None]:
    """Start and confirm a plan; day → recipe name, or None for a day with no dinner."""
    draft = request(
        client,
        "POST",
        "/api/v1/plans",
        headers=headers,
        json={"firstDay": first.isoformat(), "lastDay": last.isoformat()},
    )
    assert draft.status_code == 201, draft.text
    confirmed = request(client, "POST", f"/api/v1/plans/{draft.json()['id']}/confirm", headers=headers)
    assert confirmed.status_code == 200, confirmed.text
    return {d["date"]: (d["dinner"]["recipeName"] if d["dinner"] else None) for d in confirmed.json()["days"]}


NO_DINNER = "Ingen middag"
TITLES = {"Fläskfilé": "🐷 Fläskfilé", "Tacos": "🌮 Tacos"}


def _titles(days: dict[str, str | None], renamed: dict[str, str] | None = None) -> dict[str, str]:
    """Day → its entry's title, for the days of a plan."""
    titles = TITLES | (renamed or {})
    return {day: NO_DINNER if name is None else titles[name] for day, name in days.items()}


# ── listing calendars ───────────────────────────────────


def test_list_calendars_shows_the_members_writable_calendars_primary_first(client, local_jwt_secret):
    _, headers = _member(local_jwt_secret, "user_member_it_lister")

    resp = request(client, "GET", "/api/v1/calendars", headers=headers)

    assert resp.status_code == 200
    assert resp.json() == [
        {
            "id": "user_member_it_lister@example.com",
            "name": "user_member_it_lister",
            "primary": True,
            "backgroundColor": "#9fe1e7",
        },
        {
            "id": "familjen@group.calendar.google.com",
            "name": "Familjen",
            "primary": False,
            "backgroundColor": "#f83a22",
        },
    ]


@pytest.mark.parametrize("user", ["user_member_it_nogoogle", "user_member_it_noscopes", "user_member_it_revoked"])
def test_list_calendars_without_calendar_access_is_422_calendar_access_missing(client, local_jwt_secret, user):
    _, headers = _member(local_jwt_secret, user)

    resp = request(client, "GET", "/api/v1/calendars", headers=headers)

    assert resp.status_code == 422
    assert resp.json()["code"] == "calendarAccessMissing"


# ── picking a calendar ──────────────────────────────────


def test_picking_a_calendar_checks_it_and_makes_the_caller_its_writer(client, local_jwt_secret):
    org_id, headers = _member(local_jwt_secret)
    calendar_id = _calendar_id()

    resp = _pick(client, headers, calendar_id, "9")

    assert resp.status_code == 200, resp.text
    expected = {
        "calendarId": calendar_id,
        "calendarName": calendar_id.split("@")[0],
        "colorId": "9",
        "connectedByUserId": "user_member_it_cal",
        "problem": None,
    }
    assert resp.json()["dinnerCalendar"] == expected
    assert request(client, "GET", "/api/v1/settings", headers=headers).json()["dinnerCalendar"] == expected
    row = _query("SELECT * FROM household_settings WHERE household_id = $1", org_id)[0]
    assert row["dinner_calendar_connected_by"] == "user_member_it_cal"
    assert row["dinner_calendar_problem"] is None


@pytest.mark.parametrize(
    ("user", "kind", "code"),
    [
        ("user_member_it_noscopes", "it", "calendarAccessMissing"),
        ("user_member_it_cal", "it-readonly", "calendarNotWritable"),
        ("user_member_it_cal", "it-gone", "calendarNotWritable"),
    ],
)
def test_a_calendar_the_caller_cant_use_is_422_with_its_code_and_nothing_is_saved(
    client, local_jwt_secret, user, kind, code
):
    org_id, headers = _member(local_jwt_secret, user)

    resp = _pick(client, headers, _calendar_id(kind))

    assert resp.status_code == 422
    assert resp.json()["code"] == code
    assert _query("SELECT 1 FROM household_settings WHERE household_id = $1", org_id) == []


# ── the entries ─────────────────────────────────────────


def test_confirmed_dinners_become_all_day_entries_that_follow_the_plan(client, local_jwt_secret, today):
    org_id, headers = _member(local_jwt_secret)
    recipes = _kitchen(client, headers)
    calendar_id = _calendar_id()
    assert _pick(client, headers, calendar_id).status_code == 200
    # Two recipes and the 14-day recipe gap: the third day gets no dinner.
    days = _confirmed_plan(client, headers, today, today + timedelta(days=2))
    assert sorted(name or "" for name in days.values()) == ["", "Fläskfilé", "Tacos"]

    _wait_shown(calendar_id, _titles(days))
    events = _events(calendar_id)
    assert len(events) == 3
    for day in days:
        event = events[event_id(org_id, date.fromisoformat(day))]
        assert event["start"] == {"date": day}
        assert event["end"] == {"date": (date.fromisoformat(day) + timedelta(days=1)).isoformat()}
        assert event["colorId"] == "6"
        assert event["description"] == f"{APP_URL}/?day={day}"
        assert event["source"] == {"title": "Foodie", "url": f"{APP_URL}/?day={day}"}
        assert event["transparency"] == "transparent"
        assert event["writtenBy"] == "user_member_it_cal"
    _wait_entries(org_id, 3)

    # A new colour and a renamed recipe rewrite the entries.
    _pick(client, headers, calendar_id, "11")
    current = request(client, "GET", f"/api/v1/recipes/{recipes['Fläskfilé']}", headers=headers).json()
    renamed = {key: value for key, value in current.items() if key != "id"} | {"name": "Fläskfilé med gratäng"}
    resp = request(client, "PUT", f"/api/v1/recipes/{recipes['Fläskfilé']}", headers=headers, json=renamed)
    assert resp.status_code == 200, resp.text
    _wait_shown(calendar_id, _titles(days, {"Fläskfilé": "🐷 Fläskfilé med gratäng"}))
    assert {e["colorId"] for e in _events(calendar_id).values()} == {"11"}

    # A new family emoji reaches the recipes that take theirs from it.
    family = request(
        client,
        "PUT",
        f"/api/v1/protein-families/{recipes['family']}",
        headers=headers,
        json={"name": "Fläsk", "emoji": "🐖"},
    )
    assert family.status_code == 200
    _wait_shown(calendar_id, _titles(days, {"Fläskfilé": "🐖 Fläskfilé med gratäng"}))

    # Deleting a recipe empties its days from today on, and their entries say so.
    assert request(client, "DELETE", f"/api/v1/recipes/{recipes['Tacos']}", headers=headers).status_code == 204
    left = {day: name if name == "Fläskfilé" else None for day, name in days.items()}
    _wait_shown(calendar_id, _titles(left, {"Fläskfilé": "🐖 Fläskfilé med gratäng"}))
    assert set(_events(calendar_id)) == set(events)  # the same entries, updated


def test_the_thaw_line_is_in_the_entry_of_the_reminder_day_and_follows_the_ingredient(client, local_jwt_secret, today):
    _, headers = _member(local_jwt_secret)
    _kitchen(client, headers)
    calendar_id = _calendar_id()
    assert _pick(client, headers, calendar_id).status_code == 200
    ingredients = request(client, "GET", "/api/v1/ingredients", headers=headers).json()
    beef = next(i for i in ingredients if i["name"] == "Nötfärs")
    body = {k: v for k, v in beef.items() if k != "id"}
    freezable = body | {"fresh": False, "canBeFrozen": True, "freezerMode": "loose", "thawDaysAhead": 0}  # "Samma dag"

    def save(fields: dict) -> None:
        resp = request(client, "PUT", f"/api/v1/ingredients/{beef['id']}", headers=headers, json=fields)
        assert resp.status_code == 200, resp.text

    def descriptions() -> dict[str, str]:
        return {
            e["start"]["date"]: e["description"]
            for e in _events(calendar_id).values()
            if e.get("status") != "cancelled"
        }

    def lines() -> dict[str, str]:
        """Day → the thaw line (the description's first paragraph), for the entries that have one."""
        return {
            day: text.split("\n\n")[0] for day, text in descriptions().items() if text.startswith("Kom ihåg att tina")
        }

    save(freezable)
    pack = {"ingredientId": beef["id"], "size": 50_000}
    assert request(client, "POST", "/api/v1/freezer-packs", headers=headers, json=pack).status_code == 201
    days = _confirmed_plan(client, headers, today + timedelta(days=3), today + timedelta(days=5))
    tacos_day = next(day for day, name in days.items() if name == "Tacos")
    _wait_shown(calendar_id, _titles(days))

    # "Samma dag": the cooking day's own entry, and no other. The amount is the recipe's at the plan's servings.
    _wait_for(lambda: tacos_day in lines(), f"the thaw line on the Tacos entry, now {descriptions()}")
    assert list(lines()) == [tacos_day]
    assert re.fullmatch(r"Kom ihåg att tina \d+ g nötfärs", lines()[tacos_day])
    assert descriptions()[tacos_day].endswith(f"\n\n{APP_URL}/?day={tacos_day}")

    # Thaw days ahead 1: the reminder is the evening before, so the line moves to that day's entry if it has one.
    save(freezable | {"thawDaysAhead": 1})
    day_before = (date.fromisoformat(tacos_day) - timedelta(days=1)).isoformat()
    has_entry = day_before in days  # every day of the plan has one, with a dinner or not
    _wait_for(lambda: list(lines()) == ([day_before] if has_entry else []), f"the thaw line to move, now {lines()}")

    # No thaw days: no line at all.
    save(freezable | {"thawDaysAhead": None})
    _wait_for(lambda: not lines(), "the thaw line to be removed")
    assert descriptions()[tacos_day] == f"{APP_URL}/?day={tacos_day}"


def test_the_side_the_picker_plan_edits_and_events_reach_the_entry(client, local_jwt_secret, today):
    org_id, headers = _member(local_jwt_secret)
    recipes = _kitchen(client, headers)
    coleslaw_body = _recipe_body("Coleslaw", lines=[{"ingredientId": recipes["pork"], "amount": 50}]) | {"isSide": True}
    coleslaw = request(client, "POST", "/api/v1/recipes", headers=headers, json=coleslaw_body)
    assert coleslaw.status_code == 201, coleslaw.text
    pork = request(client, "GET", f"/api/v1/recipes/{recipes['Fläskfilé']}", headers=headers).json()
    with_side = {key: value for key, value in pork.items() if key != "id"} | {
        "sides": [{"kind": "recipe", "recipeId": coleslaw.json()["id"], "always": False}]
    }
    resp = request(client, "PUT", f"/api/v1/recipes/{recipes['Fläskfilé']}", headers=headers, json=with_side)
    assert resp.status_code == 200, resp.text
    calendar_id = _calendar_id()
    assert _pick(client, headers, calendar_id).status_code == 200
    draft = request(
        client,
        "POST",
        "/api/v1/plans",
        headers=headers,
        json={"firstDay": today.isoformat(), "lastDay": today.isoformat()},
    )
    assert draft.status_code == 201, draft.text
    plan_id = draft.json()["id"]
    assert request(client, "POST", f"/api/v1/plans/{plan_id}/confirm", headers=headers).status_code == 200
    day = f"/api/v1/plans/{plan_id}/days/{today.isoformat()}"

    # The picker places Fläskfilé, which gets its only side, and the title names both.
    resp = request(client, "PUT", f"{day}/dinner", headers=headers, json={"recipeId": recipes["Fläskfilé"]})
    assert resp.status_code == 200, resp.text
    _wait_shown(calendar_id, {today.isoformat(): "🐷 Fläskfilé + Coleslaw"})

    # No side, no "+".
    resp = request(client, "PUT", f"{day}/sides", headers=headers, json={"sides": []})
    assert resp.status_code == 200, resp.text
    _wait_shown(calendar_id, {today.isoformat(): "🐷 Fläskfilé"})

    def shows_a_dinner() -> bool:
        return list(_shown(calendar_id).values()) not in ([], [NO_DINNER])

    # Clearing the day makes its entry "Ingen middag", and a re-roll fills the day and the entry again.
    assert request(client, "DELETE", f"{day}/dinner", headers=headers).status_code == 200
    _wait_shown(calendar_id, {today.isoformat(): NO_DINNER})
    assert request(client, "POST", f"{day}/reroll", headers=headers).status_code == 200
    _wait_for(shows_a_dinner, f"{calendar_id} to show the re-rolled dinner")

    # So does a no-dinner event; removing the event plans the day again.
    event = request(
        client,
        "POST",
        "/api/v1/events",
        headers=headers,
        json={"kind": "noDinner", "date": today.isoformat(), "note": None},
    )
    assert event.status_code == 201, event.text
    _wait_shown(calendar_id, {today.isoformat(): NO_DINNER})
    assert request(client, "DELETE", f"/api/v1/events/{event.json()['id']}", headers=headers).status_code == 200
    _wait_for(shows_a_dinner, f"{calendar_id} to show the day's dinner again")
    _wait_entries(org_id, 1)
    assert list(_events(calendar_id)) == [event_id(org_id, today)]  # one entry all along, never a second


def test_every_kind_of_day_without_a_dinner_says_so_and_a_date_outside_the_plan_has_no_entry(
    client, local_jwt_secret, today
):
    """#363: a no-dinner event, a day emptied by hand and a day no recipe suits, next to a day with a dinner. Clearing
    the plan removes them all."""
    org_id, headers = _member(local_jwt_secret)
    recipes = _kitchen(client, headers)
    calendar_id = _calendar_id()
    assert _pick(client, headers, calendar_id).status_code == 200
    first, last = today + timedelta(days=1), today + timedelta(days=4)
    outside = last + timedelta(days=3)
    for day in (first, outside):
        event = {"kind": "noDinner", "date": day.isoformat(), "note": None}
        assert request(client, "POST", "/api/v1/events", headers=headers, json=event).status_code == 201
    # Two recipes and the 14-day recipe gap: one of the other three days gets none.
    days = _confirmed_plan(client, headers, first, last)
    assert sorted(name or "" for name in days.values()) == ["", "", "Fläskfilé", "Tacos"]
    _wait_shown(calendar_id, _titles(days))
    plan = request(client, "GET", "/api/v1/plans/current", headers=headers).json()["active"]
    assert sum(day["noSuitableOption"] is not None for day in plan["days"]) == 1

    emptied = next(day for day, name in days.items() if name == "Tacos")
    dinner = f"/api/v1/plans/{plan['id']}/days/{emptied}/dinner"
    assert request(client, "DELETE", dinner, headers=headers).status_code == 200
    _wait_shown(calendar_id, _titles(days | {emptied: None}))
    resp = request(client, "PUT", dinner, headers=headers, json={"recipeId": recipes["Tacos"]})
    assert resp.status_code == 200, resp.text
    _wait_shown(calendar_id, _titles(days))
    assert set(_events(calendar_id)) == {event_id(org_id, date.fromisoformat(day)) for day in days}

    assert request(client, "POST", "/api/v1/plans/current/clear", headers=headers).status_code == 200
    _wait_shown(calendar_id, {})
    _wait_entries(org_id, 0)


def test_a_day_without_cooking_is_titled_like_any_day_with_what_it_has(client, local_jwt_secret, today):
    """#343: empty, eating leftovers, eating ready-made meals, and with a main that takes 0 minutes."""
    _, headers = _member(local_jwt_secret)
    recipes = _kitchen(client, headers)

    def send(method: str, path: str, body: dict, status: int) -> dict:
        resp = request(client, method, f"/api/v1/{path}", headers=headers, json=body)
        assert resp.status_code == status, resp.text
        return resp.json()

    calendar_id = _calendar_id()
    assert _pick(client, headers, calendar_id).status_code == 200
    tomorrow = today + timedelta(days=1)
    send("POST", "events", {"kind": "noCooking", "date": tomorrow.isoformat(), "note": None}, 201)
    days = _confirmed_plan(client, headers, today, tomorrow)
    assert days[tomorrow.isoformat()] is None
    _wait_shown(calendar_id, _titles(days))
    plan = request(client, "GET", "/api/v1/plans/current", headers=headers).json()["active"]

    def place(day: date, name: str) -> None:
        send("PUT", f"plans/{plan['id']}/days/{day.isoformat()}/dinner", {"recipeId": recipes[name]}, 200)

    pork = request(client, "GET", f"/api/v1/recipes/{recipes['Fläskfilé']}", headers=headers).json()
    friendly = {key: value for key, value in pork.items() if key != "id"} | {
        "leftoverFriendly": True,
        "freezable": True,
    }
    send("PUT", f"recipes/{recipes['Fläskfilé']}", friendly, 200)
    place(today, "Tacos")
    place(today, "Fläskfilé")
    _wait_shown(calendar_id, {today.isoformat(): "🐷 Fläskfilé", tomorrow.isoformat(): "🐷 Rester: Fläskfilé"})

    send("POST", "freezer-meals", {"recipeId": recipes["Fläskfilé"], "servings": 8}, 201)
    place(today, "Tacos")
    _wait_shown(calendar_id, {today.isoformat(): "🌮 Tacos", tomorrow.isoformat(): "🐷 Från frysen: Fläskfilé"})

    toast = _recipe_body("Toast", lines=[{"ingredientId": recipes["pork"], "amount": 50}], emoji="🍞")
    recipes["Toast"] = send("POST", "recipes", toast | {"cookingMinutes": 0}, 201)["id"]
    place(tomorrow, "Toast")
    _wait_shown(calendar_id, {today.isoformat(): "🌮 Tacos", tomorrow.isoformat(): "🍞 Toast"})


def test_a_leftovers_days_entry_says_what_it_eats_and_what_it_makes(client, local_jwt_secret, today):
    _, headers = _member(local_jwt_secret)
    recipes = _kitchen(client, headers)
    line = [{"ingredientId": recipes["pork"], "amount": 50}]
    sides = []
    for name, friendly in (("Coleslaw", True), ("Mos", False)):
        body = _recipe_body(name, lines=line) | {"isSide": True, "leftoverFriendly": friendly}
        side = request(client, "POST", "/api/v1/recipes", headers=headers, json=body)
        assert side.status_code == 201, side.text
        sides.append({"kind": "recipe", "recipeId": side.json()["id"], "always": True, "servings": 4})
    pork = request(client, "GET", f"/api/v1/recipes/{recipes['Fläskfilé']}", headers=headers).json()
    with_sides = {key: value for key, value in pork.items() if key != "id"} | {"sides": sides}
    resp = request(client, "PUT", f"/api/v1/recipes/{recipes['Fläskfilé']}", headers=headers, json=with_sides)
    assert resp.status_code == 200, resp.text
    calendar_id = _calendar_id()
    assert _pick(client, headers, calendar_id).status_code == 200
    tomorrow = today + timedelta(days=1)
    event = {
        "kind": "needLeftovers",
        "date": tomorrow.isoformat(),
        "note": None,
        "source": {"from": "day", "date": today.isoformat()},
    }
    assert request(client, "POST", "/api/v1/events", headers=headers, json=event).status_code == 201
    _confirmed_plan(client, headers, today, tomorrow)
    plan = request(client, "GET", "/api/v1/plans/current", headers=headers).json()["active"]
    days = f"/api/v1/plans/{plan['id']}/days"

    resp = request(
        client, "PUT", f"{days}/{today.isoformat()}/dinner", headers=headers, json={"recipeId": recipes["Fläskfilé"]}
    )
    assert resp.status_code == 200, resp.text
    cooking = {today.isoformat(): "🐷 Fläskfilé + Coleslaw, Mos"}
    _wait_shown(calendar_id, cooking | {tomorrow.isoformat(): "🐷 Rester: Fläskfilé, Coleslaw. Laga: Mos"})

    resp = request(client, "PUT", f"{days}/{tomorrow.isoformat()}/sides", headers=headers, json={"sides": [sides[0]]})
    assert resp.status_code == 200, resp.text
    _wait_shown(calendar_id, cooking | {tomorrow.isoformat(): "🐷 Rester: Fläskfilé, Coleslaw"})


def test_leftovers_of_a_hand_added_dinner_have_an_entry_while_they_have_a_dinner(client, local_jwt_secret, today):
    _, headers = _member(local_jwt_secret)
    recipes = _kitchen(client, headers)
    mash_body = _recipe_body("Mos", lines=[{"ingredientId": recipes["pork"], "amount": 50}]) | {"isSide": True}
    mash = request(client, "POST", "/api/v1/recipes", headers=headers, json=mash_body)
    assert mash.status_code == 201, mash.text
    side = {"kind": "recipe", "recipeId": mash.json()["id"]}
    pork = request(client, "GET", f"/api/v1/recipes/{recipes['Fläskfilé']}", headers=headers).json()
    with_side = {key: value for key, value in pork.items() if key != "id"}
    with_side["sides"] = [side | {"always": True, "servings": 4}]
    resp = request(client, "PUT", f"/api/v1/recipes/{recipes['Fläskfilé']}", headers=headers, json=with_side)
    assert resp.status_code == 200, resp.text
    calendar_id = _calendar_id()
    assert _pick(client, headers, calendar_id).status_code == 200
    tomorrow = today + timedelta(days=1)
    by_hand = f"/api/v1/plans/days/{today.isoformat()}/dinner"
    resp = request(client, "PUT", by_hand, headers=headers, json={"recipeId": recipes["Fläskfilé"]})
    assert resp.status_code == 200, resp.text
    event = {
        "kind": "needLeftovers",
        "date": tomorrow.isoformat(),
        "note": None,
        "source": {"from": "day", "date": today.isoformat()},
    }
    assert request(client, "POST", "/api/v1/events", headers=headers, json=event).status_code == 201
    _confirmed_plan(client, headers, tomorrow, tomorrow)

    cooking = {today.isoformat(): "🐷 Fläskfilé + Mos"}
    _wait_shown(calendar_id, cooking | {tomorrow.isoformat(): "🐷 Rester: Fläskfilé. Laga: Mos"})
    # The hand-added day is outside the plan, so its entry goes. The plan's day is left with nothing to eat.
    assert request(client, "DELETE", by_hand, headers=headers).status_code == 200
    _wait_shown(calendar_id, {tomorrow.isoformat(): NO_DINNER})


def test_another_calendar_moves_the_entries_and_no_sync_removes_them(client, local_jwt_secret, today):
    org_id, headers = _member(local_jwt_secret)
    _kitchen(client, headers)
    first, second = _calendar_id(), _calendar_id()
    assert _pick(client, headers, first).status_code == 200
    days = _confirmed_plan(client, headers, today, today + timedelta(days=1))
    _wait_shown(first, _titles(days))

    assert _pick(client, headers, second).status_code == 200
    _wait_shown(second, _titles(days))
    _wait_shown(first, {})

    off = request(client, "PUT", "/api/v1/settings", headers=headers, json=settings_body(dinnerCalendar=None))
    assert off.status_code == 200
    _wait_shown(second, {})
    _wait_for(lambda: not _query("SELECT 1 FROM calendar_entries WHERE household_id = $1", org_id), "no entry rows")


def test_a_writer_who_left_shows_reconnect_until_a_member_saves_the_calendar_again(client, local_jwt_secret, today):
    org_id = f"org_it_{uuid.uuid4().hex}"
    leaver = _headers(local_jwt_secret, org_id, "user_it_leaver")  # not a member in the fake Clerk
    member = _headers(local_jwt_secret, org_id, "user_member_it_stayer")
    _kitchen(client, member)
    calendar_id = _calendar_id()
    assert _pick(client, leaver, calendar_id).status_code == 200
    days = _confirmed_plan(client, member, today, today + timedelta(days=1))

    def problem():
        return request(client, "GET", "/api/v1/settings", headers=member).json()["dinnerCalendar"]["problem"]

    _wait_for(lambda: problem() == "reconnect", "the problem reconnect")
    assert _shown(calendar_id) == {}

    # Saving the same calendar again makes the saver the writer, and the entries are written.
    resp = _pick(client, member, calendar_id)
    assert resp.status_code == 200, resp.text
    assert resp.json()["dinnerCalendar"]["connectedByUserId"] == "user_member_it_stayer"
    assert resp.json()["dinnerCalendar"]["problem"] is None
    _wait_shown(calendar_id, _titles(days))


def test_a_calendar_google_refuses_to_write_to_shows_calendar_unavailable(client, local_jwt_secret, today):
    _, headers = _member(local_jwt_secret)
    _kitchen(client, headers)
    assert _pick(client, headers, _calendar_id("it-locked")).status_code == 200  # readable, but writes are 403
    _confirmed_plan(client, headers, today, today)

    _wait_for(
        lambda: (
            request(client, "GET", "/api/v1/settings", headers=headers).json()["dinnerCalendar"]["problem"]
            == "calendarUnavailable"
        ),
        "the problem calendarUnavailable",
    )


def test_a_merge_replaces_the_entries_of_the_days_it_replaces_and_deletes_the_later_ones(
    client, local_jwt_secret, today
):
    """#84: confirming a draft that overlaps the active plan rewrites the entries of its days, and a draft that doesn't
    keep later dinners deletes the entries of the active days after it."""
    org_id, headers = _member(local_jwt_secret)
    _kitchen(client, headers)
    calendar_id = _calendar_id()
    # No gaps, so every day gets a dinner.
    body = settings_body(
        dinnerCalendar={"calendarId": calendar_id, "colorId": "6"},
        recipeGapDays=0,
        proteinGapDays=0,
        proteinFamilyGapDays=0,
    )
    assert request(client, "PUT", "/api/v1/settings", headers=headers, json=body).status_code == 200
    days = _confirmed_plan(client, headers, today, today + timedelta(days=5))
    _wait_shown(calendar_id, _titles(days))

    draft = request(
        client,
        "POST",
        "/api/v1/plans",
        headers=headers,
        json={
            "firstDay": (today + timedelta(days=2)).isoformat(),
            "lastDay": (today + timedelta(days=3)).isoformat(),
            "keepLaterDinners": False,
        },
    )
    assert draft.status_code == 201, draft.text
    merged = request(client, "POST", f"/api/v1/plans/{draft.json()['id']}/confirm", headers=headers)
    assert merged.status_code == 200, merged.text

    now = {d["date"]: (d["dinner"]["recipeName"] if d["dinner"] else None) for d in merged.json()["days"]}
    assert sorted(now) == [(today + timedelta(days=n)).isoformat() for n in range(4)]
    _wait_shown(calendar_id, _titles(now))
    _wait_entries(org_id, 4)


def test_clearing_the_plan_removes_the_entries_of_the_cleared_days_and_keeps_a_hand_added_dinner(
    client, local_jwt_secret, today
):
    """#138: clearing wakes the sync, so the entries of the removed days go at once; a hand-added day outside the plan
    keeps its entry."""
    org_id, headers = _member(local_jwt_secret)
    recipes = _kitchen(client, headers)
    calendar_id = _calendar_id()
    body = settings_body(
        dinnerCalendar={"calendarId": calendar_id, "colorId": "6"},
        recipeGapDays=0,
        proteinGapDays=0,
        proteinFamilyGapDays=0,
    )
    assert request(client, "PUT", "/api/v1/settings", headers=headers, json=body).status_code == 200
    days = _confirmed_plan(client, headers, today, today + timedelta(days=3))
    hand_day = today + timedelta(days=20)
    placed = request(
        client,
        "PUT",
        f"/api/v1/plans/days/{hand_day.isoformat()}/dinner",
        headers=headers,
        json={"recipeId": recipes["Tacos"]},
    )
    assert placed.status_code == 200, placed.text
    _wait_shown(calendar_id, {**_titles(days), hand_day.isoformat(): "🌮 Tacos"})

    cleared = request(client, "POST", "/api/v1/plans/current/clear", headers=headers)
    assert cleared.status_code == 200, cleared.text
    assert cleared.json() == {"active": None, "draft": None, "unusedBought": None}

    _wait_shown(calendar_id, {hand_day.isoformat(): "🌮 Tacos"})
    assert _wait_entries(org_id, 1) == [hand_day]
