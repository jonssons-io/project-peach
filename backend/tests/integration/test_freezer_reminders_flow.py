"""
Freezer reminders end to end (#392), against the local compose stack.

The preference goes through the API. Time can't be moved in the running API, so sending is tested with the same service
and worker run in this process, on the stack's database, at a chosen time and with a recording push sender: several
workers at once, a restart between the claim and the push, late, and changes to recipes and packs. Every response is
checked against openapi/peach.yaml. Every test uses its own household and a month years ahead, and the households'
current month is claimed first, so the API's own worker leaves them alone on a first weekend.
"""

from __future__ import annotations

import asyncio
import os
import uuid
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import asyncpg
import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.calendar_worker as workers
from app.repositories.freezer_packs import FreezerPackRepository
from app.repositories.freezer_reminders import FreezerReminderRepository
from app.repositories.ingredients import IngredientRepository
from app.repositories.push_subscriptions import PushSubscriptionRepository
from app.repositories.recipes import RecipeRepository
from app.services import deps
from app.services.freezer_reminders import FreezerReminderService, moment_of
from app.services.web_push import PushOutcome
from tests.clerk_helpers import FakeClerk
from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request
from tests.push_helpers import subscription_body

FAKE_PUSH = "http://fake-push:8080"  # LOCAL_PUSH_SERVICE_ORIGINS in docker-compose.yml
PATH = "/api/v1/push/freezer-reminders"
MONTH = date(2031, 7, 1)
WORKER_MONTH = date(2032, 1, 1)
STOCKHOLM = ZoneInfo("Europe/Stockholm")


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


def _headers(secret: str, org_id: str, user: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {mint_local_token(secret, user, org_id)}"}


def _claims(org_id: str, month: date) -> int:
    return len(_query("SELECT 1 FROM freezer_reminders WHERE household_id = $1 AND month = $2", org_id, month))


# ───────── The preference ─────────


def test_the_preference_is_on_until_saved_and_belongs_to_the_user(client, local_jwt_secret):
    org_id = f"org_it_{uuid.uuid4().hex}"
    me, other = f"user_it_freezer_{uuid.uuid4().hex}", f"user_it_freezer_{uuid.uuid4().hex}"
    mine, theirs = _headers(local_jwt_secret, org_id, me), _headers(local_jwt_secret, org_id, other)

    first = request(client, "GET", PATH, headers=mine)
    assert first.status_code == 200 and first.json() == {"enabled": True}
    assert _query("SELECT 1 FROM freezer_reminder_preferences WHERE user_id = $1", me) == [], "reading writes nothing"

    for _ in range(2):
        off = request(client, "PUT", PATH, headers=mine, json={"enabled": False})
        assert off.status_code == 200 and off.json() == {"enabled": False}
    assert request(client, "GET", PATH, headers=mine).json() == {"enabled": False}
    assert request(client, "GET", PATH, headers=theirs).json() == {"enabled": True}
    thaw = request(client, "GET", "/api/v1/push/thaw-reminders", headers=mine)
    assert thaw.json() == {"enabled": True}, "the two settings are separate"

    assert request(client, "PUT", PATH, headers=mine, json={"enabled": True}).json() == {"enabled": True}


def test_a_bad_body_is_422(client, local_jwt_secret):
    headers = _headers(local_jwt_secret, f"org_it_{uuid.uuid4().hex}", f"user_it_freezer_{uuid.uuid4().hex}")
    for body in ({}, {"enabled": "yes"}, {"enabled": 1}, {"enabled": None}):
        assert request(client, "PUT", PATH, headers=headers, json=body).status_code == 422


# ───────── A household ─────────


class _Kitchen:
    """A household with ingredients, packs, recipes and members, made through the API."""

    def __init__(self, client: httpx.Client, secret: str) -> None:
        self.client = client
        self.secret = secret
        self.org_id = f"org_it_{uuid.uuid4().hex}"
        self.headers = _headers(secret, self.org_id, f"user_it_cook_{uuid.uuid4().hex}")
        self.clerk = FakeClerk()
        self.category = self.post("/api/v1/store-categories", {"name": "Kött"})["id"]
        _query(
            "INSERT INTO freezer_reminders (household_id, month)"
            " VALUES ($1, date_trunc('month', now() AT TIME ZONE 'Europe/Stockholm')::date) ON CONFLICT DO NOTHING",
            self.org_id,
        )

    def post(self, path: str, body: dict) -> dict:
        resp = request(self.client, "POST", path, headers=self.headers, json=body)
        assert resp.status_code == 201, resp.text
        return resp.json()

    def ingredient(self, name: str, *, pack: bool = True) -> str:
        ingredient = self.post(
            "/api/v1/ingredients",
            {
                "name": name,
                "storeCategoryId": self.category,
                "baseUnit": "g",
                "fresh": False,
                "canBeFrozen": True,
                "freezerMode": "loose",
                "thawDaysAhead": 1,
                "isProtein": False,
                "proteinFamilyId": None,
            },
        )["id"]
        if pack:
            self.post("/api/v1/freezer-packs", {"ingredientId": ingredient, "size": 500})
        return ingredient

    def recipe(self, name: str, *ingredients: str, is_side: bool = False) -> str:
        return self.post(
            "/api/v1/recipes",
            {
                "name": name,
                "servings": 4,
                "cookingMinutes": 30,
                "lines": [{"ingredientId": i, "amount": 100} for i in ingredients],
                "instructions": None,
                "sourceUrl": None,
                "leftoverFriendly": False,
                "freezable": False,
                "specialTags": [],
                "mainProteinIngredientId": None,
                "emoji": None,
                "isSide": is_side,
                "sides": [],
            },
        )["id"]

    def member(self, device: str, *, enabled: bool | None = None) -> str:
        """A member with a subscribed device. Returns its endpoint."""
        user = f"user_it_{uuid.uuid4().hex}"
        headers = _headers(self.secret, self.org_id, user)
        endpoint = f"{FAKE_PUSH}/push/{device}-{uuid.uuid4().hex}"
        body = subscription_body(endpoint)
        resp = request(self.client, "POST", "/api/v1/push/subscriptions", headers=headers, json=body)
        assert resp.status_code == 204, resp.text
        if enabled is not None:
            saved = request(self.client, "PUT", PATH, headers=headers, json={"enabled": enabled})
            assert saved.status_code == 200, saved.text
        self.clerk.members.add((self.org_id, user))
        return endpoint


@pytest.fixture
def kitchen(client, local_jwt_secret) -> _Kitchen:
    return _Kitchen(client, local_jwt_secret)


class _RecordingSender:
    """A push sender that remembers what it was asked to send, and answers `gone` for endpoints containing it."""

    def __init__(self) -> None:
        self.sent: list[tuple[list[str], Any]] = []

    async def send_many(self, subscriptions, message):
        self.sent.append((sorted(s.endpoint for s in subscriptions), message))
        return [PushOutcome.GONE if "gone-" in s.endpoint else PushOutcome.SENT for s in subscriptions]


def _on_the_stack(scenario):
    """Run `scenario(session_factory)` against the stack's database."""

    async def run():
        engine = create_async_engine(os.environ["LIVE_DATABASE_URL"].replace("postgresql://", "postgresql+asyncpg://"))
        try:
            return await scenario(async_sessionmaker(engine, expire_on_commit=False))
        finally:
            await engine.dispose()

    return asyncio.run(run())


async def _run(factory, kitchen: _Kitchen, sender: _RecordingSender, now: datetime, *, crash: bool = False):
    """One worker run for the household at `now`, as app/calendar_worker.py does it: claim, commit, then deliver.
    With `crash` the process dies between the commit and the push."""
    async with factory() as session:
        service = FreezerReminderService(
            FreezerReminderRepository(session),
            PushSubscriptionRepository(session),
            FreezerPackRepository(session),
            RecipeRepository(session),
            IngredientRepository(session),
            kitchen.clerk,
            sender,
        )
        message = await service.prepare(kitchen.org_id, now)
        await session.commit()
        if not crash:
            await service.deliver(kitchen.org_id, message)
            await session.commit()
        return message


def test_it_is_sent_once_to_the_members_who_want_it_also_with_workers_at_once_and_after_a_restart(kitchen):
    roast = kitchen.ingredient("Högrev")
    used = kitchen.ingredient("Bacon")
    in_side = kitchen.ingredient("Ärtor")
    kitchen.ingredient("Mjölk", pack=False)
    kitchen.recipe("Baconwraps", used)
    kitchen.recipe("Ärtpuré", in_side, is_side=True)  # no main has it, which still counts as a recipe
    anna, gone = kitchen.member("anna"), kitchen.member("gone", enabled=True)
    off = kitchen.member("off", enabled=False)
    moment, sender = moment_of(kitchen.org_id, MONTH), _RecordingSender()

    async def scenario(factory):
        early = await _run(factory, kitchen, sender, moment - timedelta(minutes=1))
        at_once = await asyncio.gather(*(_run(factory, kitchen, sender, moment) for _ in range(3)))
        restarted = await _run(factory, kitchen, sender, moment + timedelta(minutes=1))
        return early, at_once, restarted

    early, at_once, restarted = _on_the_stack(scenario)

    assert early is None and restarted is None
    assert sum(message is not None for message in at_once) == 1
    [(endpoints, message)] = sender.sent
    assert endpoints == sorted([anna, gone])
    assert message.url == f"/freezer?ingredient={roast}"  # the only one of the four that qualifies
    assert "högrev" in message.title
    assert (message.ttl_seconds, message.urgency) == (86400, "normal")
    left = _query("SELECT endpoint FROM push_subscriptions WHERE household_id = $1", kitchen.org_id)
    assert {r["endpoint"] for r in left} == {anna, off}, "the gone device is deleted"
    assert _claims(kitchen.org_id, MONTH) == 1


def test_a_restart_between_the_claim_and_the_push_never_sends_it_twice(kitchen):
    kitchen.ingredient("Högrev")
    kitchen.member("anna")
    moment, sender = moment_of(kitchen.org_id, MONTH), _RecordingSender()

    async def scenario(factory):
        claimed = await _run(factory, kitchen, sender, moment, crash=True)
        return claimed, await _run(factory, kitchen, sender, moment + timedelta(minutes=1))

    claimed, after = _on_the_stack(scenario)

    assert claimed is not None and after is None
    assert sender.sent == []


def test_it_goes_by_the_recipes_and_packs_as_they_are_when_it_is_sent(kitchen):
    roast, salmon = kitchen.ingredient("Högrev"), kitchen.ingredient("Lax", pack=False)
    kitchen.member("anna")
    kitchen.recipe("Kalops", roast)
    late, sender = datetime(2031, 7, 6, 19, 59, tzinfo=STOCKHOLM), _RecordingSender()  # the Sunday, one minute left
    kitchen.post("/api/v1/freezer-packs", {"ingredientId": salmon, "size": 400})

    _on_the_stack(lambda factory: _run(factory, kitchen, sender, late))

    [(_, message)] = sender.sent
    assert message.url == f"/freezer?ingredient={salmon}"


def test_nothing_is_sent_after_the_weekend_or_for_a_month_with_nothing_to_suggest(kitchen):
    kitchen.member("anna")
    moment, sender = moment_of(kitchen.org_id, MONTH), _RecordingSender()

    # Nothing in the freezer at its minute. A pack added later that weekend waits for the next month.
    _on_the_stack(lambda factory: _run(factory, kitchen, sender, moment))
    kitchen.ingredient("Högrev")
    _on_the_stack(lambda factory: _run(factory, kitchen, sender, datetime(2031, 7, 6, 12, tzinfo=STOCKHOLM)))
    assert sender.sent == []

    # The backend was down the whole first weekend of the next month: that month is skipped.
    # It isn't claimed or sent at night either, and is still there to send at 10:00 on the Sunday.
    sunday = datetime(2031, 8, 3, tzinfo=STOCKHOLM)
    for closed in (sunday.replace(hour=3), sunday.replace(hour=20), sunday + timedelta(days=1, hours=12)):
        assert _on_the_stack(lambda factory, now=closed: _run(factory, kitchen, sender, now)) is None
    assert sender.sent == [] and _claims(kitchen.org_id, date(2031, 8, 1)) == 0
    assert _on_the_stack(lambda factory: _run(factory, kitchen, sender, sunday.replace(hour=10))) is not None
    assert len(sender.sent) == 1


def test_the_worker_finds_the_household_at_its_minute_and_sends(kitchen, monkeypatch):
    """The worker itself, sweeping every household on the stack for a month no other test uses."""
    roast = kitchen.ingredient("Högrev")
    anna = kitchen.member("anna")
    _query("DELETE FROM freezer_reminders WHERE month = $1", WORKER_MONTH)  # an earlier run on the same stack
    moment, sender = moment_of(kitchen.org_id, WORKER_MONTH), _RecordingSender()
    mine = lambda: [m for endpoints, m in sender.sent if anna in endpoints]  # noqa: E731

    class Clock(datetime):
        current = moment - timedelta(seconds=1)

        @classmethod
        def now(cls, tz=None):
            return cls.current

    async def scenario(factory):
        monkeypatch.setattr(workers, "async_session_factory", factory)
        monkeypatch.setattr(workers, "datetime", Clock)
        monkeypatch.setattr(deps, "get_push_sender", lambda: sender)
        monkeypatch.setattr(deps, "get_clerk_client", lambda: kitchen.clerk)
        await workers.freezer_worker.run_once(sweep=True)
        before = len(mine())
        Clock.current = moment
        await workers.freezer_worker.run_once(sweep=True)
        await workers.freezer_worker.run_once(sweep=True)
        return before

    assert _on_the_stack(scenario) == 0
    [message] = mine()
    assert message.url == f"/freezer?ingredient={roast}"
    assert _claims(kitchen.org_id, WORKER_MONTH) == 1
