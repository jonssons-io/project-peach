"""
Stash deduction end to end (#20), against the database of the local compose stack.

Confirming a plan takes its packs out of the freezer (`listFreezerPacks` shows what is left, `PlannedPack.deducted`),
and a dinner that goes away puts them back: a merge that replaces and deletes days, a place, a swap, a re-roll, a
clear, a recipe delete. A ready-made meal a plan day reserves is deducted the same way. Days that have passed are
eaten, and a plan confirmed before this change (no rows) is settled once by the stash pass, which this test runs in
this process (`PlanService.settle`, the stash worker's one call). Every response is checked against
openapi/peach.yaml. Every test uses its own household.
"""

# ruff: noqa: F811 (the imported fixtures are used by name)
from __future__ import annotations

import asyncio
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import asyncpg
import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.services.deps import plan_service_for
from tests.integration.live_api_utils import base_url, request, stash_worker_held
from tests.integration.test_freezer_planning_flow import (  # noqa: F401 (fixtures)
    CURRENT,
    Freezer,
    _days,
    _plan,
    client,
    freezer,
    household,
    today,
)
from tests.integration.test_plans_flow import _query
from tests.integration.test_slot_picker_flow import _waiting_on_a_lock

PACKS = "/api/v1/freezer-packs"
MEALS = "/api/v1/freezer-meals"


def _settle(org_id: str) -> None:
    """The stash worker's pass for one household, run here on the stack's database."""

    async def run() -> None:
        engine = create_async_engine(os.environ["LIVE_DATABASE_URL"].replace("postgresql://", "postgresql+asyncpg://"))
        try:
            async with async_sessionmaker(engine, expire_on_commit=False)() as session:
                await plan_service_for(session).settle(org_id)
                await session.commit()
        finally:
            await engine.dispose()

    asyncio.run(run())


def _listed(client, headers) -> dict[str, int]:
    """What the freezer lists: each pack's id and its size, which is what is left of it."""
    resp = request(client, "GET", PACKS, headers=headers)
    assert resp.status_code == 200, resp.text
    return {pack["id"]: pack["size"] for group in resp.json() for pack in group["packs"]}


def _rows(plan_id) -> list[tuple[date, str, int]]:
    rows = _query(
        "SELECT day, pack_id, amount FROM freezer_pack_deductions WHERE plan_id = $1 ORDER BY day, pack_id", plan_id
    )
    return [(row["day"], str(row["pack_id"]), row["amount"]) for row in rows]


def _held(days: dict[str, dict], day: date) -> list[tuple[str, int, bool]]:
    return [
        (pack["packId"], pack["amount"], pack["deducted"])
        for pack in (days[day.isoformat()]["dinner"] or {"packs": []})["packs"]
    ]


def _start(client, headers, first: date, last: date, **body) -> dict:
    resp = request(
        client,
        "POST",
        "/api/v1/plans",
        headers=headers,
        json={"firstDay": first.isoformat(), "lastDay": last.isoformat()} | body,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _place(client, headers, plan_id, day: date, recipe_id: str) -> dict:
    resp = request(
        client,
        "PUT",
        f"/api/v1/plans/{plan_id}/days/{day.isoformat()}/dinner",
        headers=headers,
        json={"recipeId": recipe_id},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _confirm(client, headers, plan_id) -> dict:
    resp = request(client, "POST", f"/api/v1/plans/{plan_id}/confirm", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _clear(client, headers, plan_id, day: date) -> dict:
    resp = request(client, "DELETE", f"/api/v1/plans/{plan_id}/days/{day.isoformat()}/dinner", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _draft_with(client, headers, freezer: Freezer, first: date, dinners: list[str | None], **body) -> dict:
    """A draft from `first` with these recipes placed on its days (None leaves the day to be emptied)."""
    last = first + timedelta(days=len(dinners) - 1)
    draft = _start(client, headers, first, last, **body)
    for offset, name in enumerate(dinners):
        day = first + timedelta(days=offset)
        draft = (
            _clear(client, headers, draft["id"], day)
            if name is None
            else _place(client, headers, draft["id"], day, freezer.recipes[name])
        )
    return draft


def _active(client, headers) -> dict:
    resp = request(client, "GET", CURRENT, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()["active"]


# ───────── Confirming deducts ─────────


def test_confirming_takes_whole_packs_and_part_of_a_loose_pack_out_of_the_freezer(client, household, freezer, today):
    _, headers = household
    first = today + timedelta(days=1)
    filet = freezer.pack("filet", "Fläskfilé", 600)
    spare = freezer.pack("spare", "Fläskfilé", 600)
    tortillas = freezer.pack("tortillas", "Tortilla", 12)
    draft = _draft_with(client, headers, freezer, first, ["Filégryta", "Tacos", "Annan"])

    # A draft claims, and deducts nothing.
    assert _listed(client, headers) == {filet: 600, spare: 600, tortillas: 12}
    assert _held({day["date"]: day for day in draft["days"]}, first) == [(filet, 600, False)]

    confirmed = _confirm(client, headers, draft["id"])

    days = {day["date"]: day for day in confirmed["days"]}
    assert _held(days, first) == [(filet, 600, True)]
    assert _held(days, first + timedelta(days=1)) == [(tortillas, 8, True)]
    # The whole pack is out of the list, the loose one shows what is left, and the other pack is untouched.
    assert _listed(client, headers) == {spare: 600, tortillas: 4}
    assert [(day, pack, amount) for day, pack, amount in _rows(confirmed["id"])] == sorted(
        [(first, filet, 600), (first + timedelta(days=1), tortillas, 8)]
    )
    # Reading the plan again, and settling again, change nothing.
    again = _active(client, headers)
    assert _held({day["date"]: day for day in again["days"]}, first) == [(filet, 600, True)]
    _settle(household[0])
    assert _listed(client, headers) == {spare: 600, tortillas: 4}


def test_removing_or_replacing_a_planned_dinner_returns_its_packs(client, household, freezer, today):
    org_id, headers = household
    first = today + timedelta(days=1)
    filet = freezer.pack("filet", "Fläskfilé", 600)
    tortillas = freezer.pack("tortillas", "Tortilla", 12)
    plan = _confirm(
        client,
        headers,
        _draft_with(client, headers, freezer, first, ["Filégryta", "Tacos", "Annan"])["id"],
    )
    assert _listed(client, headers) == {tortillas: 4}

    # Clearing returns the whole pack.
    _clear(client, headers, plan["id"], first)
    assert _listed(client, headers) == {filet: 600, tortillas: 4}
    # Replacing the loose dinner with one that takes none returns what was taken, with the right size.
    _place(client, headers, plan["id"], first + timedelta(days=1), freezer.recipes["Annan"])
    assert _listed(client, headers) == {filet: 600, tortillas: 12}
    # Placing a dinner takes its packs at once, in the same request.
    placed = _place(client, headers, plan["id"], first + timedelta(days=2), freezer.recipes["Filépanna"])
    assert _held({day["date"]: day for day in placed["days"]}, first + timedelta(days=2)) == [(filet, 600, True)]
    assert _listed(client, headers) == {tortillas: 12}
    assert _rows(plan["id"]) == [(first + timedelta(days=2), filet, 600)]


def test_a_swap_and_a_re_roll_put_the_packs_back_and_take_them_again(client, household, freezer, today):
    _, headers = household
    first = today + timedelta(days=1)
    filet = freezer.pack("filet", "Fläskfilé", 600)
    tortillas = freezer.pack("tortillas", "Tortilla", 8)
    plan = _confirm(client, headers, _draft_with(client, headers, freezer, first, ["Filégryta", "Tacos", None])["id"])
    assert _listed(client, headers) == {}

    swapped = request(
        client,
        "POST",
        f"/api/v1/plans/{plan['id']}/swap",
        headers=headers,
        json={"from": first.isoformat(), "to": (first + timedelta(days=2)).isoformat()},
    )
    assert swapped.status_code == 200, swapped.text
    days = {day["date"]: day for day in swapped.json()["days"]}
    # The dinner moved to the empty day, and takes the same pack there.
    assert _held(days, first) == []
    assert _held(days, first + timedelta(days=2)) == [(filet, 600, True)]
    assert _listed(client, headers) == {}
    assert _rows(plan["id"]) == sorted(
        [(first + timedelta(days=1), tortillas, 8), (first + timedelta(days=2), filet, 600)]
    )

    # A re-roll of the tacos day: the picked recipe takes its own packs, so the tortillas are free if it takes none.
    only_tacos = request(
        client,
        "POST",
        f"/api/v1/plans/{plan['id']}/days/{(first + timedelta(days=1)).isoformat()}/reroll",
        headers=headers,
    )
    assert only_tacos.status_code == 200, only_tacos.text
    held = {pack for _, pack, _ in _rows(plan["id"])}
    taken = _listed(client, headers)
    # Whatever it picked, nothing is held twice and what is listed plus what is held is what the freezer has.
    assert sum(1 for pack in (filet, tortillas) if pack in held) + len(taken) >= 1
    for pack_id, size in taken.items():
        assert size == (600 if pack_id == filet else 8) - sum(
            amount for _, pack, amount in _rows(plan["id"]) if pack == pack_id
        )


# ───────── The merge ─────────


@pytest.mark.parametrize("keep", [True, False])
def test_a_merge_returns_the_packs_of_replaced_and_deleted_days_and_deducts_kept_days_once(
    client, household, freezer, today, keep
):
    _, headers = household
    first = today + timedelta(days=1)
    for n in range(4):
        freezer.pack(f"p{n}", "Fläskfilé", 600)
    plan = _confirm(
        client,
        headers,
        _draft_with(client, headers, freezer, first, ["Filégryta", "Filépanna", "Zfilé", "Filégryta", "Filépanna"])[
            "id"
        ],
    )
    # Four whole packs, five dinners: the first four days hold one each, the last has none.
    before = _rows(plan["id"])
    assert [day for day, _, _ in before] == [first + timedelta(days=n) for n in range(4)]
    assert _listed(client, headers) == {}

    # A draft over day 3 only (index 2): it claims the pack its replaced day holds, and takes it at confirm.
    draft = _draft_with(client, headers, freezer, first + timedelta(days=2), ["Filégryta"], keepLaterDinners=keep)
    drafted = {day["date"]: day for day in draft["days"]}
    assert [deducted for _, _, deducted in _held(drafted, first + timedelta(days=2))] == [False]
    assert len(_held(drafted, first + timedelta(days=2))) == 1
    merged = _confirm(client, headers, draft["id"])

    assert merged["id"] == plan["id"]
    rows = _rows(plan["id"])
    days = {day["date"]: day for day in merged["days"]}
    # Kept days keep exactly the rows they had: no pack is deducted twice, and none is lost.
    assert [row for row in rows if row[0] <= first + timedelta(days=1)] == [
        row for row in before if row[0] <= first + timedelta(days=1)
    ]
    assert len({pack for _, pack, _ in rows}) == len(rows), "a pack is held by two days"
    assert [deducted for _, _, deducted in _held(days, first + timedelta(days=2))] == [True]
    # Day 4 (index 3) is kept or deleted by the draft; day 5 (index 4) held nothing before and gets the free pack.
    last_kept = [row for row in rows if row[0] == first + timedelta(days=3)]
    assert bool(last_kept) is keep
    assert sum(size for size in _listed(client, headers).values()) == 600 * (4 - len(rows))


def test_confirming_a_merge_twice_is_a_404_and_deducts_nothing_more(client, household, freezer, today):
    org_id, headers = household
    first = today + timedelta(days=1)
    freezer.pack("a", "Fläskfilé", 600)
    freezer.pack("b", "Fläskfilé", 600)
    plan = _confirm(client, headers, _draft_with(client, headers, freezer, first, ["Filégryta"])["id"])
    draft = _draft_with(client, headers, freezer, first, ["Filépanna"])
    _confirm(client, headers, draft["id"])
    rows = _rows(plan["id"])
    again = request(client, "POST", f"/api/v1/plans/{draft['id']}/confirm", headers=headers)
    assert again.status_code == 404, again.text
    assert _rows(plan["id"]) == rows and len(rows) == 1
    _settle(org_id)
    assert _rows(plan["id"]) == rows


# ───────── The edits a held pack survives, and the ones it doesn't ─────────


def test_a_pack_edit_changes_what_is_left_and_a_delete_makes_the_day_take_other_stock(
    client, household, freezer, today
):
    org_id, headers = household
    first = today + timedelta(days=1)
    tortillas = freezer.pack("tortillas", "Tortilla", 12)
    other = freezer.pack("other", "Tortilla", 20)
    plan = _confirm(client, headers, _draft_with(client, headers, freezer, first, ["Tacos"])["id"])
    # The loose need empties the smaller remainders first: the 12-pack gives 8.
    assert _rows(plan["id"]) == [(first, tortillas, 8)]
    assert _listed(client, headers) == {tortillas: 4, other: 20}

    # The size in the list is what is left, so setting it keeps what the day took.
    edited = request(
        client,
        "PUT",
        f"{PACKS}/{tortillas}",
        headers=headers,
        json={"ingredientId": freezer.ingredients["Tortilla"], "size": 6},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["size"] == 6
    assert _rows(plan["id"]) == [(first, tortillas, 8)]
    assert _listed(client, headers) == {tortillas: 6, other: 20}

    # Removing the pack removes the hold, and the day takes other stock at the next settle.
    with stash_worker_held(org_id):
        assert request(client, "DELETE", f"{PACKS}/{tortillas}", headers=headers).status_code == 204
        assert _rows(plan["id"]) == []
    _settle(org_id)
    assert _rows(plan["id"]) == [(first, other, 8)]
    assert _listed(client, headers) == {other: 12}


def test_a_recipe_edit_changes_nothing_a_day_holds_and_a_recipe_delete_returns_the_packs(
    client, household, freezer, today
):
    org_id, headers = household
    first = today + timedelta(days=1)
    filet = freezer.pack("filet", "Fläskfilé", 600)
    plan = _confirm(client, headers, _draft_with(client, headers, freezer, first, ["Filégryta"])["id"])
    assert _rows(plan["id"]) == [(first, filet, 600)]

    recipe = {"id": freezer.recipes["Filégryta"]}
    body = {
        "name": "Filégryta",
        "servings": 4,
        "cookingMinutes": 30,
        "lines": [
            {"ingredientId": freezer.ingredients["Fläskfilé"], "amount": 1200},
            {"ingredientId": freezer.ingredients["Salt"], "amount": 5},
        ],
        "instructions": None,
        "sourceUrl": None,
        "leftoverFriendly": False,
        "freezable": False,
        "specialTags": [],
        "mainProteinIngredientId": freezer.ingredients["Fläskfilé"],
        "emoji": None,
        "isSide": False,
        "sides": [],
    }
    edited = request(client, "PUT", f"/api/v1/recipes/{recipe['id']}", headers=headers, json=body)
    assert edited.status_code == 200, edited.text
    _settle(org_id)
    assert _rows(plan["id"]) == [(first, filet, 600)]
    assert _listed(client, headers) == {}

    assert request(client, "DELETE", f"/api/v1/recipes/{recipe['id']}", headers=headers).status_code == 204
    assert _rows(plan["id"]) == []
    assert _listed(client, headers) == {filet: 600}


# ───────── Ready-made meals ─────────


def test_a_ready_made_meal_a_planned_day_eats_is_deducted_and_comes_back_when_the_day_lets_go(
    client, household, freezer, today
):
    org_id, headers = household
    first = today + timedelta(days=1)
    freezer.recipe("Lasagne", {"Salt": 5}, freezable=True)
    recipe = {"id": freezer.recipes["Lasagne"]}
    box = request(client, "POST", MEALS, headers=headers, json={"recipeId": recipe["id"], "servings": 4}).json()["id"]
    plan = _confirm(client, headers, _draft_with(client, headers, freezer, first, ["Annan", "Annan"])["id"])

    # The planner's freezer day: its reservation is written as the planner writes it.
    _query(
        "INSERT INTO plan_day_freezer_meals (plan_id, household_id, day, position, freezer_meal_id)"
        " VALUES ($1, $2, $3, 0, $4)",
        uuid.UUID(plan["id"]),
        org_id,
        first,
        uuid.UUID(box),
    )
    listed = request(client, "GET", MEALS, headers=headers).json()
    assert [meal["id"] for group in listed for meal in group["meals"]] == []
    # It is free again when the day is written without it: a clear lets go of the meals, and the box is listed.
    _clear(client, headers, plan["id"], first)
    listed = request(client, "GET", MEALS, headers=headers).json()
    assert [meal["id"] for group in listed for meal in group["meals"]] == [box]


# ───────── Days that have passed ─────────


def test_a_day_that_has_passed_is_eaten_its_packs_shrink_for_good_and_its_boxes_stay_as_history(
    client, household, freezer, today
):
    org_id, headers = household
    yesterday = today - timedelta(days=1)
    freezer.recipe("Lasagne", {"Salt": 5}, freezable=True)
    tortillas = freezer.pack("tortillas", "Tortilla", 12)
    whole = freezer.pack("whole", "Fläskfilé", 600)
    plan_id = _plan(org_id, freezer, {yesterday: None, today: "Annan"})
    lasagne = freezer.recipes["Lasagne"]
    eaten, planned, kept = (
        request(client, "POST", MEALS, headers=headers, json={"recipeId": lasagne, "servings": 4}).json()["id"]
        for _ in range(3)
    )
    _query(
        "INSERT INTO freezer_pack_deductions (plan_id, household_id, day, pack_id, amount, signature)"
        " VALUES ($1, $2, $3, $4, 8, 'old'), ($1, $2, $3, $5, 600, 'old')",
        plan_id,
        org_id,
        yesterday,
        uuid.UUID(tortillas),
        uuid.UUID(whole),
    )
    _query(
        "INSERT INTO plan_day_freezer_meals (plan_id, household_id, day, position, freezer_meal_id)"
        " VALUES ($1, $2, $3, 0, $4)",
        plan_id,
        org_id,
        yesterday,
        uuid.UUID(eaten),
    )
    _query("UPDATE freezer_meals SET planned_from = $2, added_on = $2 WHERE id = $1", uuid.UUID(planned), yesterday)
    assert _listed(client, headers) == {tortillas: 4}  # the whole pack is deducted, the loose one shrunk

    _settle(org_id)

    assert _listed(client, headers) == {tortillas: 4}
    assert _query("SELECT size FROM freezer_packs WHERE id = $1", uuid.UUID(tortillas))[0]["size"] == 4
    assert _query("SELECT count(*) AS n FROM freezer_packs WHERE id = $1", uuid.UUID(whole))[0]["n"] == 0
    assert _rows(plan_id) == []
    meals = request(client, "GET", MEALS, headers=headers).json()
    # The eaten box is out of the list and can't be reached any more, a planned box is an ordinary box now.
    assert sorted(meal["id"] for group in meals for meal in group["meals"]) == sorted([planned, kept])
    assert all(meal["plannedFrom"] is None for group in meals for meal in group["meals"]), (
        "a planned box of a past day is an ordinary box"
    )
    for resp in (
        request(client, "PUT", f"{MEALS}/{eaten}", headers=headers, json={"recipeId": lasagne, "servings": 2}),
        request(client, "DELETE", f"{MEALS}/{eaten}", headers=headers),
    ):
        assert resp.status_code == 404, resp.text
    # The past day keeps what it ate.
    yesterdays = _days(client, headers)[yesterday.isoformat()]["dinner"]
    assert [meal["mealId"] for meal in yesterdays["fromFreezer"]] == [eaten]
    _settle(org_id)
    assert _listed(client, headers) == {tortillas: 4}
    assert [meal["mealId"] for meal in _days(client, headers)[yesterday.isoformat()]["dinner"]["fromFreezer"]] == [
        eaten
    ]


# ───────── A plan confirmed before this change ─────────


def test_a_plan_confirmed_before_the_change_is_settled_once_by_the_stash_pass(client, household, freezer, today):
    org_id, headers = household
    first = today + timedelta(days=1)
    # Written straight to the database, as an active plan with no rows, and the packs added afterwards.
    with stash_worker_held(org_id):
        plan_id = _plan(org_id, freezer, {first: "Filégryta", first + timedelta(days=1): "Tacos"})
        filet = freezer.pack("filet", "Fläskfilé", 600)
        tortillas = freezer.pack("tortillas", "Tortilla", 12)

        # It claims on read exactly as before: nothing is deducted, the packs are all listed.
        days = _days(client, headers)
        assert _held(days, first) == [(filet, 600, False)]
        assert _held(days, first + timedelta(days=1)) == [(tortillas, 8, False)]
        assert _listed(client, headers) == {filet: 600, tortillas: 12}
        assert _rows(plan_id) == []

    _settle(org_id)

    expected = sorted([(first, filet, 600), (first + timedelta(days=1), tortillas, 8)])
    assert _rows(plan_id) == expected
    assert _listed(client, headers) == {tortillas: 4}
    days = _days(client, headers)
    assert _held(days, first) == [(filet, 600, True)]
    # Settling again, and a second pass at the same time, deduct nothing more.
    _settle(org_id)
    assert _rows(plan_id) == expected
    assert _listed(client, headers) == {tortillas: 4}


def test_the_stash_pass_never_deducts_for_a_draft_and_writes_nothing_when_nothing_changed(
    client, household, freezer, today
):
    org_id, headers = household
    first = today + timedelta(days=1)
    freezer.pack("filet", "Fläskfilé", 600)
    draft = _draft_with(client, headers, freezer, first, ["Filégryta"])
    _settle(org_id)
    assert _query("SELECT count(*) AS n FROM freezer_pack_deductions WHERE household_id = $1", org_id)[0]["n"] == 0
    assert len(_listed(client, headers)) == 1

    plan = _confirm(client, headers, draft["id"])
    before = _query(
        "SELECT xmin::text AS x, pack_id FROM freezer_pack_deductions WHERE plan_id = $1", uuid.UUID(plan["id"])
    )
    packs_before = _query("SELECT xmin::text AS x FROM freezer_packs WHERE household_id = $1", org_id)
    _settle(org_id)
    _settle(org_id)
    assert (
        _query("SELECT xmin::text AS x, pack_id FROM freezer_pack_deductions WHERE plan_id = $1", uuid.UUID(plan["id"]))
        == before
    )
    assert _query("SELECT xmin::text AS x FROM freezer_packs WHERE household_id = $1", org_id) == packs_before


# ───────── The races ─────────


def _own(method: str, headers, path: str, **kwargs) -> httpx.Response:
    with httpx.Client(base_url=base_url(), timeout=30.0) as own:
        return request(own, method, path, headers=headers, **kwargs)


def test_two_stash_passes_at_once_deduct_each_day_once(client, household, freezer, today):
    org_id, headers = household
    first = today + timedelta(days=1)
    plan_id = _plan(
        org_id,
        freezer,
        {first + timedelta(days=n): name for n, name in enumerate(["Filégryta", "Filépanna", "Zfilé", "Tacos"])},
    )
    for n in range(3):
        freezer.pack(f"p{n}", "Fläskfilé", 600)
    freezer.pack("t", "Tortilla", 20)

    async def both() -> None:
        engine = create_async_engine(os.environ["LIVE_DATABASE_URL"].replace("postgresql://", "postgresql+asyncpg://"))
        try:

            async def one() -> None:
                async with async_sessionmaker(engine, expire_on_commit=False)() as session:
                    await plan_service_for(session).settle(org_id)
                    await session.commit()

            await asyncio.gather(one(), one(), one())
        finally:
            await engine.dispose()

    asyncio.run(both())

    rows = _rows(plan_id)
    assert [day for day, _, _ in rows] == [first + timedelta(days=n) for n in range(4)]
    assert sum(amount for *_, amount in rows) == 3 * 600 + 8
    assert _listed(client, headers) and sum(_listed(client, headers).values()) == 12


def test_a_stash_pass_racing_a_confirm_a_swap_and_a_pack_edit_loses_and_double_deducts_nothing(
    client, household, freezer, today
):
    """All of them wait for the household's plans, held here; they then run one after the other."""
    org_id, headers = household
    first = today + timedelta(days=1)
    freezer.pack("a", "Fläskfilé", 600)
    freezer.pack("b", "Fläskfilé", 600)
    tortillas = freezer.pack("t", "Tortilla", 20)
    plan = _confirm(client, headers, _draft_with(client, headers, freezer, first, ["Filégryta", "Tacos", None])["id"])
    draft = _draft_with(client, headers, freezer, first + timedelta(days=2), ["Filépanna"])

    async def run() -> list[httpx.Response]:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute("SELECT 1 FROM households WHERE id = $1 FOR NO KEY UPDATE", org_id)
            with ThreadPoolExecutor(max_workers=4) as pool:
                pending = [
                    asyncio.wrap_future(pool.submit(_own, "POST", headers, f"/api/v1/plans/{draft['id']}/confirm")),
                    asyncio.wrap_future(
                        pool.submit(
                            _own,
                            "POST",
                            headers,
                            f"/api/v1/plans/{plan['id']}/swap",
                            json={"from": first.isoformat(), "to": (first + timedelta(days=2)).isoformat()},
                        )
                    ),
                    asyncio.wrap_future(pool.submit(_settle, org_id)),
                ]
                try:
                    # The two requests wait; the pass in this process queues behind them.
                    await _waiting_on_a_lock(connection, count=2)
                    # The packs are free while they wait: the household's plans are taken first, then the packs.
                    free = await connection.fetchval(
                        "SELECT count(*) FROM (SELECT 1 FROM freezer_packs WHERE household_id = $1"
                        " FOR KEY SHARE NOWAIT) AS free",
                        org_id,
                    )
                finally:
                    await transaction.rollback()
                assert free == 3
                return [r for r in await asyncio.gather(*pending) if r is not None]
        finally:
            await connection.close()

    responses = asyncio.run(run())

    assert [r.status_code for r in responses] == [200, 200], [r.text for r in responses]
    rows = _rows(plan["id"])
    assert len({(day, pack) for day, pack, _ in rows}) == len(rows)
    by_pack: dict[str, int] = {}
    for _, pack, amount in rows:
        by_pack[pack] = by_pack.get(pack, 0) + amount
    sizes = {
        row["id"].hex: row["size"]
        for row in _query("SELECT id, size FROM freezer_packs WHERE household_id = $1", org_id)
    }
    assert all(by_pack[pack] <= sizes[uuid.UUID(pack).hex] for pack in by_pack)
    assert _listed(client, headers).get(tortillas, 20) in {12, 20}


def test_a_pack_edit_waits_for_a_confirm_that_holds_the_packs(client, household, freezer, today):
    """The confirm takes the household's plans and then every pack FOR UPDATE; a pack edit waits for it, and then
    changes what is left, never what the day took."""
    org_id, headers = household
    first = today + timedelta(days=1)
    tortillas = freezer.pack("t", "Tortilla", 20)
    draft = _draft_with(client, headers, freezer, first, ["Tacos"])

    async def run() -> list[httpx.Response]:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute("SELECT 1 FROM freezer_packs WHERE household_id = $1 FOR UPDATE", org_id)
            with ThreadPoolExecutor(max_workers=2) as pool:
                confirm = asyncio.wrap_future(
                    pool.submit(_own, "POST", headers, f"/api/v1/plans/{draft['id']}/confirm")
                )
                try:
                    await _waiting_on_a_lock(connection, count=1)
                except BaseException:
                    await transaction.rollback()
                    raise
                edit = asyncio.wrap_future(
                    pool.submit(
                        _own,
                        "PUT",
                        headers,
                        f"{PACKS}/{tortillas}",
                        json={"ingredientId": freezer.ingredients["Tortilla"], "size": 30},
                    )
                )
                try:
                    await _waiting_on_a_lock(connection, count=2)
                finally:
                    await transaction.rollback()
                return [await confirm, await edit]
        finally:
            await connection.close()

    confirmed, edited = asyncio.run(run())

    assert confirmed.status_code == 200, confirmed.text
    assert edited.status_code == 200, edited.text
    # Whichever of the two got the pack first: the edit before the confirm leaves 30 - 8, the edit after it sets 30.
    # Either way what is left is the pack's size minus what the day took, and the day took 8 once.
    rows = _query("SELECT amount FROM freezer_pack_deductions WHERE pack_id = $1", uuid.UUID(tortillas))
    assert [row["amount"] for row in rows] == [8]
    size = _query("SELECT size FROM freezer_packs WHERE id = $1", uuid.UUID(tortillas))[0]["size"]
    assert (size, _listed(client, headers)[tortillas]) in {(30, 22), (38, 30)}


def test_an_eaten_box_doesnt_stop_its_recipe_from_being_deleted_and_goes_with_it(client, household, freezer, today):
    org_id, headers = household
    yesterday = today - timedelta(days=1)
    freezer.recipe("Lasagne", {"Salt": 5}, freezable=True)
    lasagne = freezer.recipes["Lasagne"]
    plan_id = _plan(org_id, freezer, {yesterday: None, today: "Annan"})
    eaten = request(client, "POST", MEALS, headers=headers, json={"recipeId": lasagne, "servings": 4}).json()["id"]
    _query(
        "INSERT INTO plan_day_freezer_meals (plan_id, household_id, day, position, freezer_meal_id)"
        " VALUES ($1, $2, $3, 0, $4)",
        plan_id,
        org_id,
        yesterday,
        uuid.UUID(eaten),
    )
    freezer.pack("filet", "Fläskfilé", 600)  # a household with packs, so the pass has work
    _settle(org_id)
    assert _query("SELECT eaten_on FROM freezer_meals WHERE id = $1", uuid.UUID(eaten))[0]["eaten_on"] == today

    assert request(client, "DELETE", f"/api/v1/recipes/{lasagne}", headers=headers).status_code == 204
    assert _query("SELECT count(*) AS n FROM freezer_meals WHERE id = $1", uuid.UUID(eaten))[0]["n"] == 0
    assert _days(client, headers)[yesterday.isoformat()]["dinner"] is None


def test_a_day_that_was_short_is_topped_up_from_a_pack_added_later_and_keeps_what_it_holds(
    client, household, freezer, today
):
    org_id, headers = household
    first = today + timedelta(days=1)
    small = freezer.pack("small", "Tortilla", 5)
    plan = _confirm(client, headers, _draft_with(client, headers, freezer, first, ["Tacos"])["id"])
    # The tacos need 8 and only 5 were there: the day holds 5.
    assert _rows(plan["id"]) == [(first, small, 5)]
    assert _listed(client, headers) == {}

    with stash_worker_held(org_id):
        later = freezer.pack("later", "Tortilla", 20)
        # The new pack is claimed on read for the shortfall, as a pack not deducted yet, and listed whole.
        days = _days(client, headers)
        assert sorted(_held(days, first)) == sorted([(small, 5, True), (later, 3, False)])
        assert _listed(client, headers) == {later: 20}

    _settle(org_id)

    assert _rows(plan["id"]) == sorted([(first, small, 5), (first, later, 3)])
    assert _listed(client, headers) == {later: 17}
    # A pack that appears afterwards isn't taken: the day holds all it needs.
    freezer.pack("another", "Tortilla", 20)
    _settle(org_id)
    assert _rows(plan["id"]) == sorted([(first, small, 5), (first, later, 3)])


def test_the_freezer_list_says_what_the_plan_holds_of_a_pack(client, household, freezer, today):
    _, headers = household
    first = today + timedelta(days=1)
    tortillas = freezer.pack("tortillas", "Tortilla", 12)
    _confirm(client, headers, _draft_with(client, headers, freezer, first, ["Tacos"])["id"])

    resp = request(client, "GET", PACKS, headers=headers)
    assert resp.status_code == 200, resp.text
    [pack] = [pack for group in resp.json() for pack in group["packs"]]
    assert (pack["id"], pack["size"], pack["heldAmount"]) == (tortillas, 4, 8)


# ───────── Hand-added days (#135) ─────────


def _put_hand(client, headers, day: date, recipe_id: str) -> dict:
    resp = request(
        client, "PUT", f"/api/v1/plans/days/{day.isoformat()}/dinner", headers=headers, json={"recipeId": recipe_id}
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _hand_rows(org_id: str) -> list[tuple[str, date, str, int]]:
    rows = _query(
        "SELECT p.status, d.day, d.pack_id, d.amount FROM freezer_pack_deductions d"
        " JOIN plans p ON p.id = d.plan_id WHERE d.household_id = $1 ORDER BY d.day",
        org_id,
    )
    return [(row["status"], row["day"], str(row["pack_id"]), row["amount"]) for row in rows]


def test_a_hand_added_dinner_deducts_its_pack_and_gives_it_back(client, household, freezer, today):
    org_id, headers = household
    pack = freezer.pack("filé", "Fläskfilé", 600)
    spare = freezer.pack("spare", "Fläskfilé", 600)
    day = today + timedelta(days=20)

    placed = _put_hand(client, headers, day, freezer.recipes["Filégryta"])

    assert [(p["packId"], p["deducted"]) for p in placed["dinner"]["packs"]] == [(pack, True)]
    assert _listed(client, headers) == {spare: 600}
    assert _hand_rows(org_id) == [("hand", day, pack, 600)]
    # A pass changes nothing, and removing the day puts the pack back.
    _settle(org_id)
    assert _hand_rows(org_id) == [("hand", day, pack, 600)]
    resp = request(client, "DELETE", f"/api/v1/plans/days/{day.isoformat()}/dinner", headers=headers)
    assert resp.status_code == 200, resp.text
    assert _listed(client, headers) == {pack: 600, spare: 600}
    assert _hand_rows(org_id) == []


def test_a_draft_copy_of_a_hand_added_day_claims_first_and_the_hand_day_keeps_its_hold(
    client, household, freezer, today
):
    org_id, headers = household
    pack = freezer.pack("filé", "Fläskfilé", 600)
    day = today + timedelta(days=20)
    _put_hand(client, headers, day, freezer.recipes["Filégryta"])

    # The copy is the draft's first day, so no proposed day before it claims the pack.
    draft = _start(client, headers, day, day + timedelta(days=1))

    # The copy claims the pack (not taken: a draft deducts nothing); the hand-added row stays until the draft is
    # confirmed, and a pass doesn't touch it.
    copy = {d["date"]: d for d in draft["days"]}[day.isoformat()]
    assert [(p["packId"], p["deducted"]) for p in copy["dinner"]["packs"]] == [(pack, False)]
    _settle(org_id)
    assert _hand_rows(org_id) == [("hand", day, pack, 600)]
    assert request(client, "DELETE", f"/api/v1/plans/{draft['id']}", headers=headers).status_code == 204
    assert _hand_rows(org_id) == [("hand", day, pack, 600)]
    assert _listed(client, headers) == {}


def test_confirming_a_draft_that_keeps_a_hand_added_day_holds_its_pack_once(client, household, freezer, today):
    org_id, headers = household
    pack = freezer.pack("filé", "Fläskfilé", 600)
    day = today + timedelta(days=20)
    _put_hand(client, headers, day, freezer.recipes["Filégryta"])
    # The copy is the draft's first day, so no proposed day before it claims the pack.
    draft = _start(client, headers, day, day + timedelta(days=1))

    confirmed = _confirm(client, headers, draft["id"])

    held = {d["date"]: d for d in confirmed["days"]}[day.isoformat()]
    assert [(p["packId"], p["deducted"]) for p in held["dinner"]["packs"]] == [(pack, True)]
    assert _listed(client, headers) == {}
    assert [(status, d, p, a) for status, d, p, a in _hand_rows(org_id)] == [("active", day, pack, 600)]
    _settle(org_id)
    assert _hand_rows(org_id) == [("active", day, pack, 600)]


def test_confirming_a_draft_that_replaces_a_hand_added_day_gives_its_pack_to_the_drafts_day(
    client, household, freezer, today
):
    org_id, headers = household
    pack = freezer.pack("filé", "Fläskfilé", 600)
    day = today + timedelta(days=20)
    _put_hand(client, headers, day, freezer.recipes["Filégryta"])
    draft = _draft_with(client, headers, freezer, day, ["Filépanna"], keepHandAddedDinners=False)

    confirmed = _confirm(client, headers, draft["id"])

    assert _held({d["date"]: d for d in confirmed["days"]}, day) == [(pack, 600, True)]
    assert _hand_rows(org_id) == [("active", day, pack, 600)]
    assert _listed(client, headers) == {}
