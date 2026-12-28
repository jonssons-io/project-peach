"""
Thaw reminders end to end (#244), against the local compose stack.

Through the API: the preference, and the moments the background worker arms from the active plan (`thaw_reminders`
rows), cancelled when the plan changes. Time can't be moved in the running API, so sending is tested with the same
service run in this process, on the stack's database, with its clock fixed at a chosen moment and a recording push
sender: several workers at once, a restart, a moment past at confirm, a device reported gone. Every response is
checked against openapi/peach.yaml. Every test uses its own household.

The days are chosen so the moments are always ahead of the real clock: a dinner three days from now with
`thawDaysAhead` 1 is due two days from now at 18:00.
"""

from __future__ import annotations

import asyncio
import os
import time
import uuid
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

import asyncpg
import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.repositories.events import EventRepository
from app.repositories.freezer_meals import FreezerMealRepository
from app.repositories.freezer_packs import FreezerPackRepository
from app.repositories.ingredients import IngredientRepository
from app.repositories.plans import PlanRepository
from app.repositories.push_subscriptions import PushSubscriptionRepository
from app.repositories.recipes import RecipeRepository
from app.repositories.settings import SettingsRepository
from app.repositories.thaw_reminders import ThawReminderRepository
from app.services.plans import PlanService
from app.services.thaw_reminders import ThawReminderService, moment_of
from app.services.web_push import PushOutcome
from tests.clerk_helpers import FakeClerk
from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request
from tests.push_helpers import subscription_body

FAKE_PUSH = "http://fake-push:8080"  # LOCAL_PUSH_SERVICE_ORIGINS in docker-compose.yml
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


def _headers(secret: str, org_id: str, user: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {mint_local_token(secret, user, org_id)}"}


def _wait_for(check: Callable[[], Any], what: str) -> Any:
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        result = check()
        if result:
            return result
        if time.monotonic() > deadline:
            raise AssertionError(f"Waited {WAIT_SECONDS} s for {what}")
        time.sleep(0.1)


def _ahead(moments) -> list[datetime]:
    """The moments that are still ahead of the database's clock, which are the ones that get armed."""
    now = _query("SELECT now()")[0][0]
    return sorted(m for m in moments if m > now)


def _armed(org_id: str) -> list[datetime]:
    return [r["moment"] for r in _query("SELECT moment FROM thaw_reminders WHERE household_id = $1 ORDER BY 1", org_id)]


# ───────── The preference ─────────


def test_the_preference_is_on_until_saved_and_belongs_to_the_user(client, local_jwt_secret):
    org_id = f"org_it_{uuid.uuid4().hex}"
    me, other = f"user_it_thaw_{uuid.uuid4().hex}", f"user_it_thaw_{uuid.uuid4().hex}"
    mine, theirs = _headers(local_jwt_secret, org_id, me), _headers(local_jwt_secret, org_id, other)

    first = request(client, "GET", "/api/v1/push/thaw-reminders", headers=mine)
    assert first.status_code == 200 and first.json() == {"enabled": True}
    assert _query("SELECT 1 FROM thaw_reminder_preferences WHERE user_id = $1", me) == [], "reading writes nothing"

    off = request(client, "PUT", "/api/v1/push/thaw-reminders", headers=mine, json={"enabled": False})
    assert off.status_code == 200 and off.json() == {"enabled": False}
    again = request(client, "PUT", "/api/v1/push/thaw-reminders", headers=mine, json={"enabled": False})
    assert again.json() == {"enabled": False}
    assert request(client, "GET", "/api/v1/push/thaw-reminders", headers=mine).json() == {"enabled": False}
    assert request(client, "GET", "/api/v1/push/thaw-reminders", headers=theirs).json() == {"enabled": True}

    on = request(client, "PUT", "/api/v1/push/thaw-reminders", headers=mine, json={"enabled": True})
    assert on.json() == {"enabled": True}


def test_a_user_with_no_devices_saves_it_like_anyone_and_a_bad_body_is_422(client, local_jwt_secret):
    headers = _headers(local_jwt_secret, f"org_it_{uuid.uuid4().hex}", f"user_it_thaw_{uuid.uuid4().hex}")

    assert (
        request(client, "PUT", "/api/v1/push/thaw-reminders", headers=headers, json={"enabled": False}).status_code
        == 200
    )
    for body in ({}, {"enabled": "yes"}, {"enabled": 1}):
        assert request(client, "PUT", "/api/v1/push/thaw-reminders", headers=headers, json=body).status_code == 422


# ───────── A household with a plan ─────────


def _kitchen(client, headers, *, thaw: int = 1) -> dict[str, str]:
    """A recipe with bacon, and more bacon in the freezer than any plan here needs, so every dinner takes some."""
    category = request(client, "POST", "/api/v1/store-categories", headers=headers, json={"name": "Chark"})
    assert category.status_code == 201, category.text
    bacon = request(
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
            "freezerMode": "loose",
            "thawDaysAhead": thaw,
            "isProtein": False,
            "proteinFamilyId": None,
        },
    )
    assert bacon.status_code == 201, bacon.text
    pack = {"ingredientId": bacon.json()["id"], "size": 50_000}
    assert request(client, "POST", "/api/v1/freezer-packs", headers=headers, json=pack).status_code == 201
    recipe = request(
        client,
        "POST",
        "/api/v1/recipes",
        headers=headers,
        json={
            "name": "Baconwraps",
            "servings": 4,
            "cookingMinutes": 30,
            "lines": [{"ingredientId": bacon.json()["id"], "amount": 400}],
            "instructions": None,
            "sourceUrl": None,
            "leftoverFriendly": False,
            "freezable": False,
            "specialTags": [],
            "mainProteinIngredientId": None,
            "emoji": None,
            "isSide": False,
            "sides": [],
        },
    )
    assert recipe.status_code == 201, recipe.text
    return {"bacon": bacon.json()["id"], "recipe": recipe.json()["id"]}


def _confirmed_plan(client, headers, recipe_id: str, today: date) -> tuple[str, dict[str, dict]]:
    """A plan from today to four days ahead, confirmed, with the dinner on the day three days ahead."""
    plan = request(
        client,
        "POST",
        "/api/v1/plans",
        headers=headers,
        json={"firstDay": today.isoformat(), "lastDay": (today + timedelta(days=4)).isoformat()},
    )
    assert plan.status_code == 201, plan.text
    plan_id = plan.json()["id"]
    day = (today + timedelta(days=3)).isoformat()
    placed = request(
        client, "PUT", f"/api/v1/plans/{plan_id}/days/{day}/dinner", headers=headers, json={"recipeId": recipe_id}
    )
    assert placed.status_code == 200, placed.text
    confirmed = request(client, "POST", f"/api/v1/plans/{plan_id}/confirm", headers=headers)
    assert confirmed.status_code == 200, confirmed.text
    return plan_id, {d["date"]: d for d in confirmed.json()["days"]}


def _cooking_days(days: dict[str, dict]) -> list[date]:
    return [
        date.fromisoformat(d) for d, day in sorted(days.items()) if day["dinner"] and not day["dinner"]["leftoversOf"]
    ]


def test_the_moments_are_armed_from_the_confirmed_plan_and_follow_its_changes(client, local_jwt_secret, today):
    org_id = f"org_it_{uuid.uuid4().hex}"
    headers = _headers(local_jwt_secret, org_id, "user_it_thaw_plan")
    ids = _kitchen(client, headers, thaw=1)
    plan_id, days = _confirmed_plan(client, headers, ids["recipe"], today)
    cooking = _cooking_days(days)
    expected = _ahead(moment_of(day, 1) for day in cooking)

    assert today + timedelta(days=3) in cooking
    _wait_for(lambda: _armed(org_id) == expected, f"the moments {expected}, armed: {_armed(org_id)}")

    # The ingredient's thaw days change: the moments move with it, within a moment of the change.
    ingredient = request(client, "GET", "/api/v1/ingredients", headers=headers).json()[0]
    body = {k: ingredient[k] for k in ingredient if k != "id"} | {"thawDaysAhead": 2}
    assert (
        request(client, "PUT", f"/api/v1/ingredients/{ingredient['id']}", headers=headers, json=body).status_code == 200
    )
    moved = _ahead(moment_of(day, 2) for day in cooking)
    _wait_for(lambda: _armed(org_id) == moved, f"the moments {moved}, armed: {_armed(org_id)}")

    # Taking the dinner away cancels its reminder.
    day = (today + timedelta(days=3)).isoformat()
    cleared = request(client, "DELETE", f"/api/v1/plans/{plan_id}/days/{day}/dinner", headers=headers)
    assert cleared.status_code == 200, cleared.text
    left = _ahead(moment_of(d, 2) for d in cooking if d != today + timedelta(days=3))
    _wait_for(lambda: _armed(org_id) == left, f"the moments {left}, armed: {_armed(org_id)}")


def test_a_moment_already_past_when_the_plan_is_confirmed_is_never_armed(client, local_jwt_secret, today):
    org_id = f"org_it_{uuid.uuid4().hex}"
    headers = _headers(local_jwt_secret, org_id, "user_it_thaw_past")
    ids = _kitchen(client, headers, thaw=7)  # a dinner three days ahead would have been due four days ago
    plan_id, days = _confirmed_plan(client, headers, ids["recipe"], today)

    # Another household's reminders are armed by the same worker, so once they are, this one has been looked at too.
    other = f"org_it_{uuid.uuid4().hex}"
    other_headers = _headers(local_jwt_secret, other, "user_it_thaw_past")
    other_ids = _kitchen(client, other_headers, thaw=1)
    _confirmed_plan(client, other_headers, other_ids["recipe"], today)
    _wait_for(lambda: _armed(other), "the other household's moments")

    assert _armed(org_id) == []


# ───────── Sending, with the clock held ─────────


class _RecordingSender:
    """A push sender that remembers what it was asked to send, and answers `gone` for endpoints containing it."""

    def __init__(self) -> None:
        self.sent: list[tuple[list[str], Any]] = []

    async def send_many(self, subscriptions, message):
        self.sent.append(([s.endpoint for s in subscriptions], message))
        return [PushOutcome.GONE if "gone-" in s.endpoint else PushOutcome.SENT for s in subscriptions]


class _Clock(ThawReminderRepository):
    def __init__(self, session, now: datetime) -> None:
        super().__init__(session)
        self._now = now

    async def now(self) -> datetime:
        return self._now


async def _run(now: datetime, clerk: FakeClerk, sender: _RecordingSender, org_id: str, session_factory):
    """One worker run for the household at `now`, as app/calendar_worker.py does it: claim, commit, then deliver."""
    async with session_factory() as session:
        recipes, ingredients = RecipeRepository(session), IngredientRepository(session)
        plans = PlanService(
            PlanRepository(session),
            recipes,
            SettingsRepository(session),
            ingredients,
            FreezerPackRepository(session),
            EventRepository(session),
            FreezerMealRepository(session),
        )
        service = ThawReminderService(
            _Clock(session, now), PushSubscriptionRepository(session), plans, recipes, ingredients, clerk, sender
        )
        due = await service.prepare(org_id)
        await session.commit()
        await service.deliver(org_id, due)
        await session.commit()
        return due


def _subscribe(client, headers, endpoint: str) -> None:
    resp = request(client, "POST", "/api/v1/push/subscriptions", headers=headers, json=subscription_body(endpoint))
    assert resp.status_code == 204, resp.text


def test_a_moment_is_sent_once_to_the_members_who_want_it_also_with_workers_at_once_and_after_a_restart(
    client, local_jwt_secret, today
):
    org_id = f"org_it_{uuid.uuid4().hex}"
    anna, bo = f"user_it_anna_{uuid.uuid4().hex}", f"user_it_bo_{uuid.uuid4().hex}"
    anna_headers, bo_headers = _headers(local_jwt_secret, org_id, anna), _headers(local_jwt_secret, org_id, bo)
    ids = _kitchen(client, anna_headers, thaw=1)
    _, days = _confirmed_plan(client, anna_headers, ids["recipe"], today)
    cooking_day = today + timedelta(days=3)
    servings = days[cooking_day.isoformat()]["dinner"]["servings"]
    moment = moment_of(cooking_day, 1)
    _wait_for(lambda: moment in _armed(org_id), "the moment to be armed")

    tag = uuid.uuid4().hex
    _subscribe(client, anna_headers, f"{FAKE_PUSH}/push/anna-{tag}")
    _subscribe(client, anna_headers, f"{FAKE_PUSH}/push/gone-{tag}")
    _subscribe(client, bo_headers, f"{FAKE_PUSH}/push/bo-{tag}")
    assert (
        request(client, "PUT", "/api/v1/push/thaw-reminders", headers=bo_headers, json={"enabled": False}).status_code
        == 200
    )
    clerk = FakeClerk(members={(org_id, anna), (org_id, bo)})
    sender = _RecordingSender()

    async def scenario():
        engine = create_async_engine(os.environ["LIVE_DATABASE_URL"].replace("postgresql://", "postgresql+asyncpg://"))
        factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            early = await _run(moment - timedelta(minutes=1), clerk, sender, org_id, factory)
            # Three workers find the moment at the same time: one gets it.
            at_once = await asyncio.gather(
                *(_run(moment + timedelta(minutes=1), clerk, sender, org_id, factory) for _ in range(3))
            )
            restarted = await _run(moment + timedelta(minutes=2), clerk, sender, org_id, factory)
        finally:
            await engine.dispose()
        return early, at_once, restarted

    early, at_once, restarted = asyncio.run(scenario())

    assert early == [] and restarted == []
    assert sorted(len(due) for due in at_once) == [0, 0, 1]
    assert len(sender.sent) == 1
    endpoints, message = sender.sent[0]
    assert sorted(endpoints) == [f"{FAKE_PUSH}/push/anna-{tag}", f"{FAKE_PUSH}/push/gone-{tag}"]  # Bo switched it off
    assert message.title == "Ta fram från frysen"
    assert message.body == f"Kom ihåg att tina {100 * servings} g bacon"
    assert message.url == f"/?day={cooking_day.isoformat()}"
    remaining = [
        r["endpoint"] for r in _query("SELECT endpoint FROM push_subscriptions WHERE household_id = $1", org_id)
    ]
    assert sorted(remaining) == [f"{FAKE_PUSH}/push/anna-{tag}", f"{FAKE_PUSH}/push/bo-{tag}"], (
        "the gone device is deleted"
    )
    assert _query("SELECT sent_at FROM thaw_reminders WHERE household_id = $1 AND moment = $2", org_id, moment)[0][0]


def test_a_moment_past_when_the_backend_finds_it_is_skipped_not_sent_late(client, local_jwt_secret, today):
    org_id = f"org_it_{uuid.uuid4().hex}"
    user = f"user_it_late_{uuid.uuid4().hex}"
    headers = _headers(local_jwt_secret, org_id, user)
    ids = _kitchen(client, headers, thaw=1)
    _confirmed_plan(client, headers, ids["recipe"], today)
    moment = moment_of(today + timedelta(days=3), 1)
    _wait_for(lambda: moment in _armed(org_id), "the moment to be armed")
    _subscribe(client, headers, f"{FAKE_PUSH}/push/late-{uuid.uuid4().hex}")
    clerk, sender = FakeClerk(members={(org_id, user)}), _RecordingSender()

    async def scenario():
        engine = create_async_engine(os.environ["LIVE_DATABASE_URL"].replace("postgresql://", "postgresql+asyncpg://"))
        factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            return await _run(moment + timedelta(minutes=45), clerk, sender, org_id, factory)
        finally:
            await engine.dispose()

    assert asyncio.run(scenario()) == []
    assert sender.sent == []


def test_a_plan_confirmed_after_the_moment_gets_no_reminder_for_it(client, local_jwt_secret, today):
    """The clock is moved past the moment before the first run, so nothing is armed for it and nothing is sent."""
    org_id = f"org_it_{uuid.uuid4().hex}"
    user = f"user_it_after_{uuid.uuid4().hex}"
    headers = _headers(local_jwt_secret, org_id, user)
    ids = _kitchen(client, headers, thaw=1)
    _confirmed_plan(client, headers, ids["recipe"], today)
    moment = moment_of(today + timedelta(days=3), 1)
    _wait_for(lambda: moment in _armed(org_id), "the moment to be armed")
    _query("DELETE FROM thaw_reminders WHERE household_id = $1", org_id)  # as if it had never been armed
    _subscribe(client, headers, f"{FAKE_PUSH}/push/after-{uuid.uuid4().hex}")
    clerk, sender = FakeClerk(members={(org_id, user)}), _RecordingSender()

    async def scenario():
        engine = create_async_engine(os.environ["LIVE_DATABASE_URL"].replace("postgresql://", "postgresql+asyncpg://"))
        factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            first = await _run(moment + timedelta(minutes=10), clerk, sender, org_id, factory)
            second = await _run(moment + timedelta(minutes=11), clerk, sender, org_id, factory)
        finally:
            await engine.dispose()
        return first, second

    assert asyncio.run(scenario()) == ([], [])
    assert sender.sent == []
