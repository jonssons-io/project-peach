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
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import asyncpg
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.services.deps import plan_service_for
from app.weekdays import WEEKDAYS
from tests.integration.live_api_utils import request
from tests.integration.test_changes_after_shopping_flow import _drop, _names, _shop
from tests.integration.test_freezer_planning_flow import client, household, today  # noqa: F401 (fixtures)
from tests.integration.test_plans_flow import _put_settings
from tests.integration.test_shopping_lists_flow import (
    CLEAR,
    LISTS,
    _amounts,
    _hand_add,
    _items,
    _lists,
    _query,
    _settle,
    _status,
    _xmin,
    kitchen,  # noqa: F401 (fixture)
)

PLANS = "/api/v1/plans"


def _days_pass(org_id: str, days: int, *, settle: bool = True) -> None:
    """`days` midnights, with a rebuild after them if `settle`: every date of the household's plans, lists and held
    packs, and its shopping weekdays, go back that far, in one transaction that holds the household's plans lock."""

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
                # The days in what each list needs (#395) too.
                await connection.execute(
                    "UPDATE shopping_lists SET needs = (SELECT jsonb_object_agg(line.key, (SELECT"
                    " jsonb_object_agg((need.key::date - $2::int)::text, need.value) FROM jsonb_each(line.value) need))"
                    " FROM jsonb_each(needs) line) WHERE household_id = $1 AND needs <> '{}'",
                    org_id,
                    days,
                )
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
    if settle:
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


def _used(org_id: str) -> dict[tuple[str, str], float]:
    """What is used up, by list kind and ingredient, where anything is."""
    rows = _query(
        "SELECT l.kind, i.name, i.used::float8 AS used FROM shopping_items i"
        " JOIN shopping_lists l ON l.household_id = i.household_id AND l.id = i.list_id"
        " WHERE i.household_id = $1 AND i.used > 0",
        org_id,
    )
    return {(row["kind"], row["name"]): row["used"] for row in rows}


# ───────── A day counts once, and only what it took from the shop ─────────


@pytest.mark.parametrize("with_draft", [False, True])
def test_a_dinner_eaten_from_the_freezer_uses_up_nothing_that_was_bought(client, household, fish, with_draft):
    org_id, headers = household
    fish.pack("Fisk", 600)
    fish.plan(org_id, {0: "Fisk 600", 1: "Fisk 600"})
    _settle(org_id)
    _shop(client, headers, _big(client, headers))
    if with_draft:
        # A draft over the same days claims nothing until it is confirmed.
        first, last = fish.today, fish.today + timedelta(days=1)
        body = {"firstDay": first.isoformat(), "lastDay": last.isoformat()}
        assert request(client, "POST", PLANS, headers=headers, json=body).status_code == 201
        assert _amounts(_big(client, headers)) == {}

    _days_pass(org_id, 1)

    assert _used(org_id) == {}
    assert _amounts(_big(client, headers)) == {}


@pytest.mark.parametrize("how", ["one at a time", "all at once", "many rebuilds", "at the same time"])
def test_each_passed_day_counts_once_however_and_whenever_it_is_rebuilt(client, household, fish, how):
    org_id, headers = household
    fish.plan(org_id, {0: "Pasta 600", 1: "Pasta 400", 2: "Pasta 400", 5: "Pasta 600"})
    _settle(org_id)
    _shop(client, headers, _big(client, headers))
    if how == "one at a time":
        for _ in range(3):
            _days_pass(org_id, 1)
    else:
        _days_pass(org_id, 3, settle=how == "all at once")
    if how == "many rebuilds":
        for _ in range(3):
            _settle(org_id)
    if how == "at the same time":
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(_settle, [org_id] * 3))

    assert _used(org_id) == {("big", "Pasta"): 1400}
    assert _amounts(_big(client, headers)) == {}
    before = _xmin(org_id)
    _settle(org_id)
    assert _xmin(org_id) == before


def test_an_edit_right_after_midnight_counts_the_passed_day_too(client, household, fish):
    org_id, headers = household
    plan_id = fish.plan(org_id, {0: "Pasta 600", 1: "Pasta 400", 2: None})
    _settle(org_id)
    _shop(client, headers, _big(client, headers))
    _days_pass(org_id, 1, settle=False)

    # The first thing after midnight is the edit: it warns of tomorrow's Pasta only, not of what was eaten.
    dropped = _drop(client, headers, plan_id, fish.today)
    assert _names(dropped.json()["unusedBought"]["items"]) == {"Pasta": 400}
    assert _used(org_id) == {("big", "Pasta"): 600}


# ───────── The right list ─────────


def test_two_lists_that_bought_the_same_use_up_their_own(client, household, fish):
    org_id, headers = household
    fish.plan(org_id, {0: "Fisk 800", 1: None})
    _hand_add(client, headers, fish.today + timedelta(days=10), fish.recipes["Fisk 600"])
    _settle(org_id)
    big, later = _lists(client, headers)
    assert (_amounts(big), _amounts(later)) == ({"Fisk": 800}, {"Fisk": 600})
    _shop(client, headers, big)
    _shop(client, headers, later)

    _days_pass(org_id, 1)
    assert _used(org_id) == {("big", "Fisk"): 800}

    # The pack covers the later dinner, so it is that list's Fisk. The big list has nothing left to use.
    fish.pack("Fisk", 600)
    _settle(org_id)
    assert _used(org_id) == {("big", "Fisk"): 800}  # the later list needs nothing now, and is gone with its rows
    assert all(_amounts(entry) == {} for entry in _lists(client, headers))


def test_two_weekly_lists_that_bought_the_same_use_up_their_own(client, household, fish):
    org_id, headers = household
    plan_id = fish.plan(org_id, {0: None, 8: "Lök 400", 9: None, 15: "Lök 200"})
    _settle(org_id)
    for entry in _lists(client, headers)[1:3]:
        _shop(client, headers, entry)
    assert all(_amounts(entry) == {} for entry in _lists(client, headers))

    _days_pass(org_id, 9)
    assert _used(org_id) == {("perishables", "Lök"): 400}
    assert all(_amounts(entry) == {} for entry in _lists(client, headers))
    _place(client, headers, fish, plan_id, 0, "Lök 200")
    assert [_amounts(entry) for entry in _lists(client, headers)] == [{}, {"Lök": 200}, {}]


# ───────── Packs ─────────


def test_a_pack_of_something_never_on_a_list_changes_nothing(client, household, fish):
    org_id, headers = household
    fish.plan(org_id, {0: "Fisk 600", 1: "Pasta 400"})
    _settle(org_id)
    _shop(client, headers, _big(client, headers))
    before = _xmin(org_id)
    fish.pack("Bacon", 900)
    _settle(org_id)
    assert _xmin(org_id) == before


def test_correcting_a_packs_size_uses_nothing_up_twice(client, household, fish):
    org_id, headers = household
    fish.plan(org_id, {1: "Fisk 800", 2: "Fisk 600"})
    _settle(org_id)
    _shop(client, headers, _big(client, headers))
    pack = fish.pack("Fisk", 800)
    _settle(org_id)
    assert _used(org_id) == {("big", "Fisk"): 800}
    # A dinner holds all of the pack, so the API can't make it smaller: the size is set in the database.
    for size in (600, 800):
        _query("UPDATE freezer_packs SET size = $2 WHERE id = $1", pack, size)
        _query("DELETE FROM freezer_pack_deductions WHERE household_id = $1", org_id)
        _settle(org_id)
        assert _used(org_id) == {("big", "Fisk"): 800}
    assert _amounts(_big(client, headers)) == {}


def test_correcting_a_free_packs_size_through_the_api_uses_nothing_up_twice(client, household, fish):
    org_id, headers = household
    plan_id = fish.plan(org_id, {1: "Fisk 800", 2: "Fisk 600"})
    _settle(org_id)
    _shop(client, headers, _big(client, headers))
    for offset in (1, 2):
        assert _drop(client, headers, plan_id, fish.today + timedelta(days=offset)).status_code == 200
    pack = fish.pack("Fisk", 800)
    _settle(org_id)
    for size, used in ((600, 800), (800, 800), (900, 900)):
        body = {"ingredientId": fish.ingredients["Fisk"], "size": size}
        resp = request(client, "PUT", f"/api/v1/freezer-packs/{pack}", headers=headers, json=body)
        assert resp.status_code == 200, resp.text
        _settle(org_id)
        assert _used(org_id) == {("big", "Fisk"): used}


def test_a_pack_from_before_the_shop_never_counts_as_bought(client, household, fish):
    org_id, headers = household
    # The pack is a third bigger than the smaller dinner needs, which it takes only with a higher tolerance (#411).
    _put_settings(client, headers, packTolerancePercent=50)
    fish.pack("Fisk", 800)
    plan_id = fish.plan(org_id, {1: "Fisk 800", 2: "Fisk 600", 3: None})
    _settle(org_id)
    assert _amounts(_big(client, headers)) == {"Fisk": 600}
    _shop(client, headers, _big(client, headers))
    # Its dinner goes, so the other one takes the pack, and the 600 g that was bought is left for a new dinner.
    assert _drop(client, headers, plan_id, fish.today + timedelta(days=1)).status_code == 200
    _settle(org_id)
    _place(client, headers, fish, plan_id, 3, "Fisk 800")
    _settle(org_id)
    assert _used(org_id) == {}
    assert _amounts(_big(client, headers)) == {"Fisk": 200}


# ───────── What leaves needs behind, and what does not ─────────


def test_a_cleared_plan_and_a_changed_weekly_day_leave_no_needs_behind(client, household, fish):
    org_id, headers = household
    fish.plan(org_id, {0: "Lök 400", 8: "Lök 200"})
    _settle(org_id)
    _shop(client, headers, _big(client, headers))

    def needs() -> dict[str, list[str]]:
        rows = _query("SELECT id::text, needs::text FROM shopping_lists WHERE household_id = $1", org_id)
        assert all(row["needs"] is not None for row in rows)
        return {row["id"]: sorted(set(re.findall(r"\d{4}-\d\d-\d\d", row["needs"]))) for row in rows}

    days = [(fish.today + timedelta(days=n)).isoformat() for n in (0, 8)]
    big, week_2 = (entry["id"] for entry in _lists(client, headers))
    assert needs() == {big: [days[0]], week_2: [days[1]]}
    # The weekly lists are dated anew, with new ids: the day's need moves to the list that has it now.
    fish.set_shopping_days(WEEKDAYS[fish.today.weekday()], WEEKDAYS[(fish.today.weekday() + 1) % 7])
    _settle(org_id)
    entries = needs()
    assert week_2 not in entries and sorted(day for found in entries.values() for day in found) == days
    # An extra item keeps the big list when its plan is cleared, but none of its needs.
    extra = {"id": str(uuid.uuid4()), "name": "Ljus", "amount": None, "unit": None}
    body = extra | {"storeCategoryId": None}
    assert request(client, "POST", f"{LISTS}/{big}/items", headers=headers, json=body).status_code == 201
    assert request(client, "POST", CLEAR, headers=headers).status_code == 200
    assert needs() == {big: []}
    # A new plan starts from its own needs only.
    fish.plan(org_id, {0: "Pasta 400"})
    _settle(org_id)
    _days_pass(org_id, 0)
    assert _amounts(_big(client, headers))["Pasta"] == 400 and _used(org_id) == {}


def test_a_moved_row_is_used_up_where_the_dinner_is(client, household, fish):
    org_id, headers = household
    plan_id = fish.plan(org_id, {0: "Pasta 600", 1: None, 8: "Lök 200"})
    _settle(org_id)
    big, week_2 = _lists(client, headers)
    path = f"{LISTS}/{big['id']}/items/{_items(big)['Pasta']['id']}/move"
    assert request(client, "POST", path, headers=headers, json={"toListId": week_2["id"]}).status_code == 200
    _shop(client, headers, _lists(client, headers)[1])
    _days_pass(org_id, 1)

    _place(client, headers, fish, plan_id, 0, "Pasta 400")
    assert _amounts(_big(client, headers)) == {"Pasta": 400}


# ───────── Plain sides without an amount ─────────


def test_a_plain_side_covers_the_dinners_that_had_it_and_a_swap_does_not_list_it_again(client, household, fish):
    org_id, headers = household
    plan_id = fish.plan(org_id, {1: "Pasta 600", 2: None, 3: "Pasta 400"})
    for offset in (1, 3):
        fish.side(plan_id, offset, "Salt")
    _settle(org_id)
    assert _amounts(_big(client, headers)) == {"Pasta": 1000, "Salt": None}
    _shop(client, headers, _big(client, headers))
    assert _amounts(_big(client, headers)) == {}

    # Another dinner with the same side in its place: as many dinners have it as before.
    _query("DELETE FROM plan_day_sides WHERE plan_id = $1 AND day = $2", plan_id, fish.today + timedelta(days=1))
    _query(
        "UPDATE plan_days SET recipe_id = $3 WHERE plan_id = $1 AND day = $2",
        plan_id,
        fish.today + timedelta(days=1),
        fish.recipes["Pasta 400"],
    )
    fish.side(plan_id, 1, "Salt")
    _settle(org_id)
    assert _amounts(_big(client, headers)) == {}

    # One more dinner with it, and it is listed.
    _place(client, headers, fish, plan_id, 2, "Pasta 400")
    _query("DELETE FROM plan_day_sides WHERE plan_id = $1 AND day = $2", plan_id, fish.today + timedelta(days=2))
    fish.side(plan_id, 2, "Salt")
    _settle(org_id)
    assert "Salt" in _amounts(_big(client, headers))


# ───────── The release ─────────


def _as_before_the_release(org_id: str) -> None:
    """The household's rows as the code before #395 left them, then the changeset's own statement for the packs."""
    changeset = Path(__file__).resolve().parents[2] / "liquibase" / "changelog" / "040-shopping-used-up.xml"
    sql = changeset.read_text(encoding="utf-8").replace("&gt;", ">").replace("&lt;", "<")
    update = re.search(r"UPDATE freezer_packs p .*?(?=;)", sql, re.S).group(0)
    _query("UPDATE shopping_items SET used = 0 WHERE household_id = $1", org_id)
    _query("UPDATE shopping_lists SET needs = NULL WHERE household_id = $1", org_id)
    _query("UPDATE freezer_packs SET counted = 0 WHERE household_id = $1", org_id)
    _query(update + " AND p.household_id = $1", org_id)


def test_rows_from_before_the_release_hide_no_need(client, household, fish):
    org_id, headers = household
    fish.pack("Bacon", 500)
    plan_id = fish.plan(org_id, {0: "Pasta 600", 1: "Pasta 400", 2: "Fisk 800", 3: "Fisk 600", 4: None, 5: None})
    _settle(org_id)
    _query("UPDATE freezer_packs SET created_at = now() - interval '9 days' WHERE household_id = $1", org_id)
    _shop(client, headers, _big(client, headers))
    fish.pack("Fisk", 800)
    _days_pass(org_id, 1)
    _as_before_the_release(org_id)

    for _ in range(2):
        _settle(org_id)
        # Eaten: Monday's 600 g. Frozen: 800 g. What is bought for the coming dinners stays off the list.
        assert _used(org_id) == {("big", "Pasta"): 600, ("big", "Fisk"): 800}
        assert _amounts(_big(client, headers)) == {}
    _place(client, headers, fish, plan_id, 3, "Pasta 400")
    _place(client, headers, fish, plan_id, 4, "Fisk 600")
    assert _amounts(_big(client, headers)) == {"Pasta": 400, "Fisk": 600}


def test_a_pack_from_before_the_shop_does_not_count_after_the_release_either(client, household, fish):
    org_id, headers = household
    fish.pack("Fisk", 800)
    fish.plan(org_id, {1: "Fisk 800", 2: "Fisk 600"})
    _settle(org_id)
    _shop(client, headers, _big(client, headers))
    _query("UPDATE freezer_packs SET created_at = now() - interval '9 days' WHERE household_id = $1", org_id)
    _as_before_the_release(org_id)
    _settle(org_id)
    assert _used(org_id) == {}
    assert _amounts(_big(client, headers)) == {}
