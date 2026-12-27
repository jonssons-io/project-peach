"""
What was bought stops counting once it is eaten or in the freezer (#395), against the database of the local compose
stack. Days pass by dating everything the household has back (`_days_pass`), which is what midnight looks like to the
API. Every dinner is placed by hand, so nothing depends on what the planner picks. Every response is checked against
openapi/peach.yaml. Every test uses its own household.
"""

# ruff: noqa: F811 (the imported fixtures are used by name)
from __future__ import annotations

import asyncio
import os
from datetime import timedelta

import asyncpg
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.services.deps import plan_service_for
from app.weekdays import WEEKDAYS
from tests.integration.live_api_utils import request
from tests.integration.test_changes_after_shopping_flow import _drop, _names, _shop
from tests.integration.test_freezer_planning_flow import client, household, today  # noqa: F401 (fixtures)
from tests.integration.test_shopping_lists_flow import (
    CLEAR,
    LISTS,
    _amounts,
    _items,
    _lists,
    _settle,
    _status,
    kitchen,  # noqa: F401 (fixture)
)

PLANS = "/api/v1/plans"


def _days_pass(org_id: str, days: int) -> None:
    """`days` midnights: every date of the household's plans, lists and held packs, and its shopping weekdays, go back
    that far, in one transaction that holds the household's plans lock."""

    async def run() -> None:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            async with connection.transaction():
                await connection.fetch("SELECT id FROM households WHERE id = $1 FOR NO KEY UPDATE", org_id)
                # In two steps, so that no day lands on another one on the way.
                for step in (-10000, 10000 - days):
                    for table, columns in {
                        "plans": ("first_day", "last_day"),
                        "plan_days": ("day",),
                        "shopping_lists": ("shopping_day", "first_day", "last_day"),
                        "freezer_pack_deductions": ("day",),
                    }.items():
                        sets = ", ".join(f"{column} = {column} + $2::int" for column in columns)
                        await connection.execute(f"UPDATE {table} SET {sets} WHERE household_id = $1", org_id, step)
                for column in ("big_shopping_day", "weekly_shopping_day"):
                    weekday = await connection.fetchval(
                        f"SELECT {column} FROM household_settings WHERE household_id = $1", org_id
                    )
                    await connection.execute(
                        f"UPDATE household_settings SET {column} = $2 WHERE household_id = $1",
                        org_id,
                        WEEKDAYS[(WEEKDAYS.index(weekday) - days) % 7],
                    )
        finally:
            await connection.close()

    asyncio.run(run())
    _settle(org_id)


def _unused(org_id: str) -> set[str]:
    """The ingredients the re-roll prefers: read in this process, since the pick itself is random."""

    async def run() -> frozenset:
        engine = create_async_engine(os.environ["LIVE_DATABASE_URL"].replace("postgresql://", "postgresql+asyncpg://"))
        try:
            async with async_sessionmaker(engine, expire_on_commit=False)() as session:
                return await plan_service_for(session)._unused(org_id)
        finally:
            await engine.dispose()

    return {str(ingredient) for ingredient in asyncio.run(run())}


def _place(client, headers, kitchen, plan_id, offset: int, name: str) -> dict:
    day = (kitchen.today + timedelta(days=offset)).isoformat()
    resp = request(
        client,
        "PUT",
        f"{PLANS}/{plan_id}/days/{day}/dinner",
        headers=headers,
        json={"recipeId": kitchen.recipes[name]},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _big(client, headers) -> dict:
    return next(entry for entry in _lists(client, headers) if entry["kind"] == "big")


@pytest.fixture
def fish(kitchen):
    kitchen.recipe("Fisk 800", {"Fisk": 800})
    kitchen.recipe("Fisk 600", {"Fisk": 600})
    kitchen.recipe("Pasta 600", {"Pasta": 600})
    kitchen.recipe("Pasta 400", {"Pasta": 400})
    kitchen.recipe("Lök 400", {"Lök": 400})
    kitchen.recipe("Lök 200", {"Lök": 200})
    return kitchen


# ───────── The three cases ─────────


def test_bought_and_frozen_does_not_hide_a_later_need(client, household, fish):
    org_id, headers = household
    plan_id = fish.plan(org_id, {0: None, 1: "Fisk 800", 2: None, 3: None})
    _settle(org_id)
    _shop(client, headers, _big(client, headers))
    fish.pack("Fisk", 800)
    _settle(org_id)
    assert _amounts(_big(client, headers)) == {}

    _place(client, headers, fish, plan_id, 2, "Fisk 600")

    assert _amounts(_big(client, headers)) == {"Fisk": 600}


def test_bought_and_eaten_does_not_hide_a_later_need(client, household, fish):
    org_id, headers = household
    plan_id = fish.plan(org_id, {0: "Pasta 600", 1: None, 2: None})
    _settle(org_id)
    _shop(client, headers, _big(client, headers))
    _days_pass(org_id, 1)

    _place(client, headers, fish, plan_id, 1, "Pasta 400")

    assert _amounts(_big(client, headers)) == {"Pasta": 400}


def test_last_weeks_shop_does_not_hide_the_next_plan_merged_into_this_one(client, household, fish):
    org_id, headers = household
    plan_id = fish.plan(org_id, {n: "Pasta 600" if n == 1 else None for n in range(7)})
    _settle(org_id)
    _shop(client, headers, _big(client, headers))
    _days_pass(org_id, 6)
    first, last = fish.today + timedelta(days=1), fish.today + timedelta(days=3)
    draft = request(
        client,
        "POST",
        PLANS,
        headers=headers,
        json={"firstDay": first.isoformat(), "lastDay": last.isoformat()},
    )
    assert draft.status_code == 201, draft.text
    for offset, name in ((1, "Pasta 400"), (2, "Fisk 600"), (3, "Fisk 600")):
        _place(client, headers, fish, draft.json()["id"], offset, name)
    confirmed = request(client, "POST", f"{PLANS}/{draft.json()['id']}/confirm", headers=headers)
    assert confirmed.status_code == 200 and confirmed.json()["id"] == str(plan_id)

    assert _amounts(_big(client, headers)) == {"Pasta": 400, "Fisk": 1200}


def test_found_at_home_and_eaten_does_not_hide_a_later_need(client, household, fish):
    org_id, headers = household
    plan_id = fish.plan(org_id, {0: "Pasta 600", 1: None})
    _settle(org_id)
    assert _status(client, headers, _big(client, headers), "Pasta", "haveAtHome").status_code == 200
    assert request(client, "POST", f"{LISTS}/confirm-inventory", headers=headers).status_code == 200
    _days_pass(org_id, 1)

    _place(client, headers, fish, plan_id, 0, "Pasta 400")

    assert _amounts(_big(client, headers)) == {"Pasta": 400}


def test_dropped_after_it_was_bought_and_frozen_counts_once_as_the_free_pack(client, household, fish):
    org_id, headers = household
    plan_id = fish.plan(org_id, {0: None, 1: "Fisk 800", 2: None, 3: None})
    _settle(org_id)
    _shop(client, headers, _big(client, headers))
    fish.pack("Fisk", 800)
    _settle(org_id)
    assert _drop(client, headers, plan_id, fish.today + timedelta(days=1)).status_code == 200

    # The first dinner takes the pack that is free again, and nothing is left for the second.
    _place(client, headers, fish, plan_id, 2, "Fisk 800")
    assert _amounts(_big(client, headers)) == {}
    _place(client, headers, fish, plan_id, 3, "Fisk 600")
    assert _amounts(_big(client, headers)) == {"Fisk": 600}


# ───────── What else reads the same numbers ─────────


def test_eaten_fresh_goods_are_not_carried_as_previously_bought(client, household, fish):
    org_id, headers = household
    fish.plan(org_id, {0: "Lök 400", 8: "Lök 200"})
    _settle(org_id)
    _shop(client, headers, _big(client, headers))
    _days_pass(org_id, 1)

    rows = [
        (i["name"], i["amount"], i["previouslyBought"]) for entry in _lists(client, headers) for i in entry["items"]
    ]
    assert rows == [("Lök", 200, False)]


def test_clearing_the_plan_warns_only_of_what_is_left(client, household, fish):
    org_id, headers = household
    fish.plan(org_id, {0: "Pasta 600", 1: "Pasta 400", 2: "Fisk 800"})
    _settle(org_id)
    _shop(client, headers, _big(client, headers))
    fish.pack("Fisk", 800)
    _days_pass(org_id, 1)

    warning = request(client, "POST", CLEAR, headers=headers).json()["unusedBought"]

    # 600 g of the Pasta is eaten, and the Fisk is a pack in the freezer.
    assert _names(warning["items"]) == {"Pasta": 400}


def test_the_re_roll_does_not_prefer_what_is_eaten_or_frozen(client, household, fish):
    org_id, headers = household
    fish.plan(org_id, {0: "Pasta 600", 1: "Fisk 800", 2: None})
    _settle(org_id)
    _shop(client, headers, _big(client, headers))
    fish.pack("Fisk", 800)
    _days_pass(org_id, 1)

    names = {ingredient: name for name, ingredient in fish.ingredients.items()}
    assert {names[i] for i in _unused(org_id)} == set()


# ───────── What must stay as it is ─────────


def test_what_was_bought_for_a_coming_dinner_stays_off_the_list(client, household, fish):
    org_id, headers = household
    fish.plan(org_id, {0: "Pasta 600", 1: "Pasta 400", 2: "Fisk 600"})
    _settle(org_id)
    _shop(client, headers, _big(client, headers))
    assert _amounts(_big(client, headers)) == {}
    _days_pass(org_id, 1)
    assert _amounts(_big(client, headers)) == {}
    _settle(org_id)
    assert _amounts(_big(client, headers)) == {}


def test_a_pack_added_before_the_list_is_finished_is_counted_once(client, household, fish):
    org_id, headers = household
    plan_id = fish.plan(org_id, {0: None, 1: "Fisk 800", 2: None})
    _settle(org_id)
    big = _big(client, headers)
    assert _status(client, headers, big, "Fisk", "inBasket").status_code == 200
    fish.pack("Fisk", 800)
    _settle(org_id)
    assert request(client, "POST", f"{LISTS}/{big['id']}/finish", headers=headers).status_code == 200
    _settle(org_id)
    assert _amounts(_big(client, headers)) == {}

    _place(client, headers, fish, plan_id, 2, "Fisk 600")
    assert _amounts(_big(client, headers)) == {"Fisk": 600}


def test_dry_goods_of_a_dropped_dinner_are_still_at_home(client, household, fish):
    org_id, headers = household
    plan_id = fish.plan(org_id, {0: None, 1: "Pasta 600", 2: None})
    _settle(org_id)
    _shop(client, headers, _big(client, headers))
    dropped = _drop(client, headers, plan_id, fish.today + timedelta(days=1))
    assert _names(dropped.json()["unusedBought"]["items"]) == {"Pasta": 600}

    _place(client, headers, fish, plan_id, 2, "Pasta 400")
    assert _items(_big(client, headers)) == {}


def test_a_plain_side_bought_and_eaten_is_listed_for_a_later_dinner(client, household, fish):
    org_id, headers = household
    plan_id = fish.plan(org_id, {0: "Fisk 600", 1: None, 2: "Pasta 400"})
    fish.side(plan_id, 0, "Salt")
    _settle(org_id)
    _shop(client, headers, _big(client, headers))
    _days_pass(org_id, 1)
    # Dated from the new today: the Pasta dinner is tomorrow, and gets the same plain side now.
    fish.side(plan_id, 1, "Salt")
    _settle(org_id)

    assert _amounts(_big(client, headers)) == {"Salt": None}


def test_dropping_a_dinner_nothing_was_bought_for_gives_no_warning(client, household, fish):
    org_id, headers = household
    plan_id = fish.plan(org_id, {0: "Pasta 600", 1: None, 2: None})
    _settle(org_id)
    _shop(client, headers, _big(client, headers))
    _days_pass(org_id, 1)
    _place(client, headers, fish, plan_id, 1, "Pasta 400")

    # The 600 g that was bought is eaten, and none of it was for this dinner.
    assert _drop(client, headers, plan_id, fish.today + timedelta(days=1)).json()["unusedBought"] is None


@pytest.mark.parametrize("size", [700, 1000])
def test_a_pack_of_another_size_than_the_list_said_is_counted_once(client, household, fish, size):
    org_id, headers = household
    plan_id = fish.plan(org_id, {0: None, 1: "Fisk 800", 2: "Fisk 600", 3: None})
    _settle(org_id)
    _shop(client, headers, _big(client, headers))
    fish.pack("Fisk", size)
    _settle(org_id)
    # The other dinner's Fisk is bought too, and not in the freezer yet: it stays off the list.
    assert _amounts(_big(client, headers)) == {}
    fish.pack("Fisk", 600)
    _settle(org_id)
    assert _amounts(_big(client, headers)) == {}

    _place(client, headers, fish, plan_id, 3, "Fisk 600")
    assert _amounts(_big(client, headers))["Fisk"] >= 500
