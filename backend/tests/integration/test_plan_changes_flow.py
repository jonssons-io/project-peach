"""
What a new plan or clearing does to the planned days (#435), against the local compose stack: random households are
asked what would change, then the draft is confirmed or the plans are cleared, and the days that really went are the
ones answered. Every response is checked against openapi/peach.yaml.

Before the change every dinner in the database is named after the plan it is in, so afterwards its name tells where a
day came from. The days that pass between starting and confirming a draft are made by moving the household's days back.
"""

# ruff: noqa: F811 (the imported fixtures are used by name)
from __future__ import annotations

import asyncio
import os
import random
from datetime import date, timedelta

import asyncpg
import pytest

from tests.integration.live_api_utils import request
from tests.integration.test_hand_added_days_flow import (  # noqa: F401 (fixtures)
    PLANS,
    _confirm,
    _delete,
    _put,
    _start,
    client,
    household,
    recipes,
    today,
)
from tests.integration.test_plans_flow import _active_plan, _query
from tests.integration.test_slot_picker_flow import _place

ROUNDS = 16
# Each round is one of these in turn, so that none is left to chance: any plans, a gap between them, a draft confirmed
# after its first day, and no active plan.
ANY, GAP, LATE, FIRST_PLAN = SHAPES = ("any", "gap", "late", "first plan")
TABLES = ("plans", "plan_days", "plan_day_sides", "plan_day_freezer_meals", "freezer_pack_deductions")


def _get(client, headers, path: str, **params) -> dict:
    resp = request(client, "GET", f"{PLANS}/{path}", headers=headers, params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _dates(days: list[str]) -> set[date]:
    return {date.fromisoformat(day) for day in days}


def _stored(org_id: str) -> list[list]:
    """Every plan row with the transaction that wrote it, so that even a write of the same values shows."""
    return [
        sorted(
            row[0] for row in _query(f"SELECT t.xmin::text || t::text FROM {table} t WHERE household_id = $1", org_id)
        )
        for table in TABLES
    ]


def _change(org_id: str, *statements: str) -> None:
    """Write straight to the database as the API does, holding the household's plans, so that its background passes
    over the household wait and never see half of it."""

    async def run() -> None:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            async with connection.transaction():
                await connection.execute("SELECT 1 FROM households WHERE id = $1 FOR NO KEY UPDATE", org_id)
                for statement in statements:
                    await connection.execute(statement, org_id)
        finally:
            await connection.close()

    asyncio.run(run())


def _name_dinners(org_id: str) -> None:
    _change(
        org_id,
        "UPDATE plan_days d SET recipe_name = p.status FROM plans p"
        " WHERE p.id = d.plan_id AND d.household_id = $1 AND d.recipe_name IS NOT NULL",
    )


def _named(org_id: str, name: str) -> set[date]:
    rows = _query("SELECT day FROM plan_days WHERE household_id = $1 AND recipe_name = $2", org_id, name)
    return {row["day"] for row in rows}


def _pass_days(org_id: str, count: int) -> None:
    """`count` days pass. The days move far away first, since two of a plan can't be on one date even for a moment."""
    _change(
        org_id,
        "UPDATE plan_days SET day = day - 10000 WHERE household_id = $1",
        f"UPDATE plan_days SET day = day + {10_000 - count} WHERE household_id = $1",
        f"UPDATE plans SET first_day = first_day - {count}, last_day = last_day - {count} WHERE household_id = $1",
    )


def _plan_something(client, household, recipes, today, rng: random.Random, shape: str = ANY) -> set[date]:
    """An active plan (but for a first plan) and hand-added dinners around it, in a household that had none. Returns the
    free days, where a hand-added dinner can be put."""
    org_id, headers = household
    _change(org_id, "DELETE FROM plans WHERE household_id = $1")
    free = {today + timedelta(days=n) for n in range(18)}
    if shape != FIRST_PLAN:
        first, length = (0, rng.randint(3, 4)) if shape == GAP else (rng.randint(-2, 5), rng.randint(3, 10))
        days = [today + timedelta(days=first + n) for n in range(length)]
        _active_plan(org_id, {day: rng.choice(list(recipes.values())) for day in days})
        free -= set(days)
    for day in rng.sample(sorted(free), rng.randint(0, 5)):
        assert _put(client, headers, day, rng.choice(list(recipes.values()))).status_code == 200
    return free


def _start_a_draft(client, household, recipes, today, rng: random.Random, free: set[date], shape: str = ANY, **choices):
    """A draft, some of its copies changed, and hand-added dinners put and taken away since."""
    org_id, headers = household
    first = today + timedelta(days=rng.randint(*{GAP: (6, 8), LATE: (0, 0)}.get(shape, (0, 7))))
    last = first + timedelta(days=rng.randint(3, 8))
    draft = _start(client, headers, first, last, **choices)
    hand = (
        "SELECT d.day FROM plan_days d JOIN plans p ON p.id = d.plan_id WHERE p.household_id = $1 AND status = 'hand'"
    )
    for row in _query(hand, org_id):
        if first <= row["day"] <= last and rng.random() < 0.4:
            placed = _place(client, headers, draft["id"], row["day"], rng.choice(list(recipes.values())))
            assert placed.status_code == 200, placed.text
        elif rng.random() < 0.2:
            assert _delete(client, headers, row["day"]).status_code in (200, 204)
    for day in rng.sample(sorted(free), rng.randint(0, 2)):
        assert _put(client, headers, day, rng.choice(list(recipes.values()))).status_code == 200
    return draft


@pytest.mark.parametrize("keep_hand_added", [True, False])
@pytest.mark.parametrize("keep_later", [True, False])
def test_confirming_changes_exactly_the_days_answered(client, household, recipes, today, keep_later, keep_hand_added):
    org_id, headers = household
    rng = random.Random(f"confirm {keep_later} {keep_hand_added}")
    seen = dict.fromkeys(("replaced", "later", "hand", "edited", "gap", "late", "no active"), 0)
    for turn in range(ROUNDS):
        shape = SHAPES[turn % len(SHAPES)]
        free = _plan_something(client, household, recipes, today, rng, shape)
        draft = _start_a_draft(
            client,
            household,
            recipes,
            today,
            rng,
            free,
            shape,
            keepLaterDinners=keep_later,
            keepHandAddedDinners=keep_hand_added,
        )
        # A draft has at least four days, so it hasn't passed.
        passed = rng.randint(1, 3) if shape == LATE else rng.randint(0, 1)
        _pass_days(org_id, passed)
        _name_dinners(org_id)
        active, hand = _named(org_id, "active"), _named(org_id, "hand")
        stored = _stored(org_id)

        answered = _get(client, headers, f"{draft['id']}/confirm-changes")

        assert _stored(org_id) == stored, turn
        confirmed = _confirm(client, headers, draft)
        replaced, later = _dates(answered["replacedDates"]), _dates(answered["laterDates"])
        added, edited = _dates(answered["handAddedDates"]), _dates(answered["editedHandAddedDates"])
        gone = replaced if keep_later else replaced | later
        assert active - _named(org_id, "active") == gone, (turn, answered)
        assert hand - _named(org_id, "hand") == (edited if keep_hand_added else edited | added), (turn, answered)
        assert (confirmed["firstDay"], confirmed["lastDay"]) == (answered["firstDay"], answered["lastDay"]), turn
        # The hand-added dinners kept in the period are days of the plan now.
        kept = {date.fromisoformat(day["date"]) for day in confirmed["days"]}
        assert not keep_hand_added or added <= kept, turn
        for name, happened in {
            "replaced": replaced,
            "later": later,
            "hand": added,
            "edited": edited,
            "gap": active and date.fromisoformat(draft["firstDay"]) - timedelta(days=passed + 1) > max(active),
            "late": date.fromisoformat(draft["firstDay"]) - timedelta(days=passed) < today,
            "no active": not active,
        }.items():
            seen[name] += bool(happened)
    # A draft that replaces the hand-added dinners has no copies of them to change.
    assert [name for name, count in seen.items() if not count] == ([] if keep_hand_added else ["edited"])


@pytest.mark.parametrize("keep_hand_added", [True, False])
def test_what_is_answered_before_a_plan_is_started_is_what_confirming_it_answers(
    client, household, recipes, today, keep_hand_added
):
    _, headers = household
    rng = random.Random(f"start {keep_hand_added}")
    for turn in range(ROUNDS // 2):
        _plan_something(client, household, recipes, today, rng, SHAPES[turn % len(SHAPES)])
        first = today + timedelta(days=rng.randint(0, 7))
        last = first + timedelta(days=rng.randint(0, 8))

        asked = _get(client, headers, "start-changes", firstDay=first.isoformat(), lastDay=last.isoformat())
        draft = _start(client, headers, first, last, keepHandAddedDinners=keep_hand_added)
        answered = _get(client, headers, f"{draft['id']}/confirm-changes")

        assert answered.pop("editedHandAddedDates") == [], turn
        assert {name: answered[name] for name in asked} == asked, turn


def test_clearing_removes_exactly_the_days_answered(client, household, recipes, today):
    org_id, headers = household
    rng = random.Random("clear")
    seen = {"removed": 0, "nothing": 0, "past kept": 0, "draft": 0, "no draft": 0}
    for turn in range(ROUNDS):
        free = _plan_something(client, household, recipes, today, rng, SHAPES[turn % len(SHAPES)])
        if rng.random() < 0.6:
            _start_a_draft(client, household, recipes, today, rng, free)
        _pass_days(org_id, rng.choice((0, 0, 1, 2)))
        _name_dinners(org_id)
        active, hand = _named(org_id, "active"), _named(org_id, "hand")
        stored = _stored(org_id)

        answered = _get(client, headers, "current/clear-changes")

        assert _stored(org_id) == stored, turn
        drafts = "SELECT count(*) FROM plans WHERE household_id = $1 AND status = 'draft'"
        assert answered["deletesDraft"] == (_query(drafts, org_id)[0][0] == 1), turn
        cleared = request(client, "POST", f"{PLANS}/current/clear", headers=headers)
        assert cleared.status_code == 200, cleared.text
        removed = _dates(answered["removedDates"])
        assert active - _named(org_id, "active") == removed, (turn, answered)
        assert _named(org_id, "hand") == hand, turn
        assert _query(drafts, org_id)[0][0] == 0, turn
        for name, happened in {
            "removed": removed,
            "nothing": not removed,
            "past kept": removed and active - removed,
            "draft": answered["deletesDraft"],
            "no draft": not answered["deletesDraft"],
        }.items():
            seen[name] += bool(happened)
    assert all(seen.values()), seen
