"""
Freezer packs end to end, against the database of the local compose stack. Every response is checked against
openapi/peach.yaml. Every test uses its own household.
"""

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from zoneinfo import ZoneInfo

import asyncpg
import httpx
import pytest

from tests.integration.live_api_utils import base_url, request
from tests.integration.test_ingredients_flow import _body, _category, _fetch, _household
from tests.integration.test_store_order_flow import _call, _until_waiting_on_a_lock

PACKS = "/api/v1/freezer-packs"

# No test here has a recipe, so nothing uses an ingredient (#391).
IN_NO_RECIPE = {"sides": []}


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


@pytest.fixture
def household(local_jwt_secret) -> tuple[str, dict[str, str]]:
    return _household(local_jwt_secret)


@pytest.fixture
def headers(household) -> dict[str, str]:
    return household[1]


def _today() -> str:
    return datetime.now(ZoneInfo("Europe/Stockholm")).date().isoformat()


def _ingredient(client, headers, category_id: str, **changes) -> dict:
    resp = request(client, "POST", "/api/v1/ingredients", headers=headers, json=_body(category_id, **changes))
    assert resp.status_code == 201, resp.text
    return resp.json()


def _pack(client, headers, ingredient_id: str, size: int) -> dict:
    resp = request(client, "POST", PACKS, headers=headers, json={"ingredientId": ingredient_id, "size": size})
    assert resp.status_code == 201, resp.text
    return resp.json()


def _not_frozen(ingredient: dict) -> dict:
    return {**ingredient, "canBeFrozen": False, "freezerMode": None, "thawDaysAhead": None}


def _without_id(ingredient: dict) -> dict:
    return {key: value for key, value in ingredient.items() if key != "id"}


def test_packs_are_added_listed_per_ingredient_changed_and_removed(client, household):
    org_id, headers = household
    frys = _category(client, headers, "Frys")
    tenderloin = _ingredient(client, headers, frys["id"])
    tortillas = _ingredient(
        client, headers, frys["id"], name="Tortillas", baseUnit="pieces", freezerMode="loose", thawDaysAhead=0
    )
    assert request(client, "GET", PACKS, headers=headers).json() == []

    big = _pack(client, headers, tenderloin["id"], 1200)
    assert big == {
        "id": big["id"],
        "ingredientId": tenderloin["id"],
        "size": 1200,
        "addedOn": _today(),
        "heldAmount": 0,
    }
    small = _pack(client, headers, tenderloin["id"], 800)
    eight = _pack(client, headers, tortillas["id"], 8)
    # A date sent by the client is ignored: the backend dates the pack.
    resp = request(
        client, "POST", PACKS, headers=headers, json={"ingredientId": tortillas["id"], "size": 5, "addedOn": 1797033600}
    )
    assert resp.status_code == 201
    five = resp.json()
    assert five["addedOn"] == _today()

    # The 800 g pack has been in the freezer longest, so it is listed first.
    _fetch("UPDATE freezer_packs SET added_on = DATE '2026-10-01' WHERE id = $1::uuid", small["id"])
    small["addedOn"] = "2026-10-01"

    listed = request(client, "GET", PACKS, headers=headers).json()
    # Ingredients A–Ö (Fläskfilé before Tortillas). Packs added the same day keep the order they were added in.
    assert listed == [
        {"ingredientId": tenderloin["id"], "packs": [small, big], "unused": IN_NO_RECIPE},
        {"ingredientId": tortillas["id"], "packs": [eight, five], "unused": IN_NO_RECIPE},
    ]

    # An update replaces the size and keeps the day it was added.
    resp = request(
        client, "PUT", f"{PACKS}/{small['id']}", headers=headers, json={"ingredientId": tenderloin["id"], "size": 750}
    )
    assert resp.status_code == 200
    assert resp.json() == {**small, "size": 750}

    assert request(client, "DELETE", f"{PACKS}/{big['id']}", headers=headers).status_code == 204
    assert request(client, "DELETE", f"{PACKS}/{big['id']}", headers=headers).status_code == 404
    rows = _fetch("SELECT size FROM freezer_packs WHERE household_id = $1 ORDER BY size", org_id)
    assert [row["size"] for row in rows] == [5, 8, 750]


def test_only_freezable_ingredients_of_the_household_can_have_packs(client, headers, local_jwt_secret):
    frys = _category(client, headers, "Frys")
    broccoli = _ingredient(
        client, headers, frys["id"], name="Broccoli", canBeFrozen=False, freezerMode=None, thawDaysAhead=None
    )
    tenderloin = _ingredient(client, headers, frys["id"])
    pack = _pack(client, headers, tenderloin["id"], 600)

    _, other_headers = _household(local_jwt_secret)
    other_frys = _category(client, other_headers, "Frys")
    theirs = _ingredient(client, other_headers, other_frys["id"])

    for ingredient_id in (broccoli["id"], theirs["id"], "00000000-0000-4000-8000-000000000000"):
        body = {"ingredientId": ingredient_id, "size": 600}
        assert request(client, "POST", PACKS, headers=headers, json=body).status_code == 422
        assert request(client, "PUT", f"{PACKS}/{pack['id']}", headers=headers, json=body).status_code == 422

    assert request(client, "GET", PACKS, headers=headers).json() == [
        {"ingredientId": tenderloin["id"], "packs": [pack], "unused": IN_NO_RECIPE}
    ]


@pytest.mark.parametrize("size", [0, 100_001, 1.5, "600"])
def test_a_pack_size_outside_the_contract_is_422(client, headers, size):
    frys = _category(client, headers, "Frys")
    tenderloin = _ingredient(client, headers, frys["id"])

    resp = request(client, "POST", PACKS, headers=headers, json={"ingredientId": tenderloin["id"], "size": size})

    assert resp.status_code == 422


def test_an_ingredient_with_packs_cant_be_deleted_stop_being_freezable_or_change_unit(client, headers):
    frys = _category(client, headers, "Frys")
    tenderloin = _ingredient(client, headers, frys["id"])
    path = f"/api/v1/ingredients/{tenderloin['id']}"
    first = _pack(client, headers, tenderloin["id"], 600)
    second = _pack(client, headers, tenderloin["id"], 450)

    resp = request(client, "DELETE", path, headers=headers)
    assert resp.status_code == 409
    assert resp.json()["code"] == "inUse"
    assert resp.json()["detail"] == "Ingredient is still used by freezer packs: 2."

    resp = request(client, "PUT", path, headers=headers, json=_without_id(_not_frozen(tenderloin)))
    assert resp.status_code == 409
    assert resp.json()["code"] == "frozenInUse"
    assert resp.json()["detail"] == "canBeFrozen can't become false while the ingredient is used by freezer packs: 2."

    resp = request(client, "PUT", path, headers=headers, json={**_without_id(tenderloin), "baseUnit": "pieces"})
    assert resp.status_code == 409
    assert resp.json()["code"] == "unitInUse"
    assert resp.json()["detail"] == "baseUnit can't change while the ingredient is used by freezer packs: 2."

    # Other changes are fine while it has packs.
    loose = {**_without_id(tenderloin), "name": "Fläskfilé, bit", "freezerMode": "loose"}
    assert request(client, "PUT", path, headers=headers, json=loose).status_code == 200

    # Once its packs are gone, all of it is allowed again.
    for pack in (first, second):
        assert request(client, "DELETE", f"{PACKS}/{pack['id']}", headers=headers).status_code == 204
    assert request(client, "PUT", path, headers=headers, json=_without_id(_not_frozen(tenderloin))).status_code == 200
    assert request(client, "DELETE", path, headers=headers).status_code == 204


def test_households_never_see_or_change_each_others_packs(client, household, local_jwt_secret):
    _, headers = household
    frys = _category(client, headers, "Frys")
    tenderloin = _ingredient(client, headers, frys["id"])
    pack = _pack(client, headers, tenderloin["id"], 600)

    _, other_headers = _household(local_jwt_secret)
    other_frys = _category(client, other_headers, "Frys")
    theirs = _ingredient(client, other_headers, other_frys["id"])

    assert request(client, "GET", PACKS, headers=other_headers).json() == []
    body = {"ingredientId": theirs["id"], "size": 1}
    assert request(client, "PUT", f"{PACKS}/{pack['id']}", headers=other_headers, json=body).status_code == 404
    assert request(client, "DELETE", f"{PACKS}/{pack['id']}", headers=other_headers).status_code == 404
    mine = request(client, "GET", PACKS, headers=headers).json()
    assert mine == [{"ingredientId": tenderloin["id"], "packs": [pack], "unused": IN_NO_RECIPE}]


def _concurrently(*calls) -> list[int]:
    """Run each (method, path, json) at the same moment, each on its own connection. Their status codes, in order."""

    def run(call):
        method, path, headers, body = call
        with httpx.Client(base_url=base_url(), timeout=30.0) as own:
            return request(own, method, path, headers=headers, json=body).status_code

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        return list(pool.map(run, calls))


def test_packs_added_while_the_ingredient_stops_being_freezable_never_end_up_in_the_freezer(local_jwt_secret):
    # The ingredient's row lock orders the requests: each pack either lands first (and the change is 409) or after
    # (and the pack is 422). Never a pack of an ingredient that can't be frozen, and never a 500.
    org_id, headers = _household(local_jwt_secret)
    with httpx.Client(base_url=base_url(), timeout=30.0) as setup:
        frys = _category(setup, headers, "Frys")
        tenderloin = _ingredient(setup, headers, frys["id"])
    path = f"/api/v1/ingredients/{tenderloin['id']}"
    pack = ("POST", PACKS, headers, {"ingredientId": tenderloin["id"], "size": 600})

    codes = _concurrently(pack, pack, pack, ("PUT", path, headers, _without_id(_not_frozen(tenderloin))), pack, pack)

    [row] = _fetch("SELECT can_be_frozen FROM ingredients WHERE id = $1::uuid", tenderloin["id"])
    packs = _fetch("SELECT id FROM freezer_packs WHERE household_id = $1", org_id)
    change, adds = codes[3], codes[:3] + codes[4:]
    assert change in (200, 409)
    assert set(adds) <= {201, 422}
    assert len(packs) == adds.count(201)
    assert row["can_be_frozen"] is (change == 409)
    if change == 200:
        assert packs == []


def test_packs_added_while_the_ingredient_is_deleted_never_point_at_nothing(local_jwt_secret):
    org_id, headers = _household(local_jwt_secret)
    with httpx.Client(base_url=base_url(), timeout=30.0) as setup:
        frys = _category(setup, headers, "Frys")
        tenderloin = _ingredient(setup, headers, frys["id"])
    pack = ("POST", PACKS, headers, {"ingredientId": tenderloin["id"], "size": 600})

    codes = _concurrently(pack, pack, pack, ("DELETE", f"/api/v1/ingredients/{tenderloin['id']}", headers, None), pack)

    remove, adds = codes[3], codes[:3] + codes[4:]
    assert remove in (204, 409)
    assert set(adds) <= {201, 422}
    packs = _fetch("SELECT id FROM freezer_packs WHERE household_id = $1", org_id)
    assert len(packs) == adds.count(201)
    assert (remove == 204) is (packs == [])


# ── Perishable or freezable, never both (#211) ─────────────────
# Making a freezable ingredient perishable turns canBeFrozen off, so it goes through the same lock as any other change
# that stops it being freezable: the change locks the ingredient FOR UPDATE, and a pack locks it FOR SHARE.


def _perishable(ingredient: dict) -> dict:
    return {**_not_frozen(ingredient), "fresh": True}


def _while_the_ingredient_is_locked(lock: str, ingredient_id: str, call: tuple, sql: str, *args) -> httpx.Response:
    """Lock the ingredient's row (lock is FOR SHARE or FOR UPDATE), start the request and wait until it waits for the
    lock, run sql in the same transaction, then commit. The request's response."""

    async def run() -> httpx.Response:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute(f"SELECT 1 FROM ingredients WHERE id = $1::uuid {lock}", ingredient_id)
            waiting = asyncio.create_task(asyncio.to_thread(_call, *call))
            try:
                await _until_waiting_on_a_lock(connection)
                await connection.execute(sql, *args)
            except BaseException:
                await transaction.rollback()
                await waiting
                raise
            await transaction.commit()
            return await waiting
        finally:
            await connection.close()

    return asyncio.run(run())


def test_making_an_ingredient_perishable_waits_for_a_pack_being_added_and_is_then_409(client, household):
    # Another member's pack holds the ingredient FOR SHARE and lands. The change to perishable, made before it knew of
    # the pack, must count packs only after the lock and answer frozenInUse, not leave a pack of a perishable.
    org_id, headers = household
    frys = _category(client, headers, "Frys")
    tenderloin = _ingredient(client, headers, frys["id"])
    path = f"/api/v1/ingredients/{tenderloin['id']}"

    resp = _while_the_ingredient_is_locked(
        "FOR SHARE",
        tenderloin["id"],
        ("PUT", path, headers, _without_id(_perishable(tenderloin))),
        "INSERT INTO freezer_packs (household_id, ingredient_id, size) VALUES ($1, $2::uuid, 600)",
        org_id,
        tenderloin["id"],
    )

    assert resp.status_code == 409
    assert resp.json()["code"] == "frozenInUse"
    [row] = _fetch("SELECT fresh, can_be_frozen, freezer_mode FROM ingredients WHERE id = $1::uuid", tenderloin["id"])
    assert (row["fresh"], row["can_be_frozen"], row["freezer_mode"]) == (False, True, "wholePack")


def test_a_pack_waits_for_the_ingredient_becoming_perishable_and_is_then_422(client, household):
    # The other way round: the change holds the ingredient FOR UPDATE and lands. The pack must read canBeFrozen only
    # after the lock.
    org_id, headers = household
    frys = _category(client, headers, "Frys")
    tenderloin = _ingredient(client, headers, frys["id"])

    resp = _while_the_ingredient_is_locked(
        "FOR UPDATE",
        tenderloin["id"],
        ("POST", PACKS, headers, {"ingredientId": tenderloin["id"], "size": 600}),
        "UPDATE ingredients SET fresh = true, can_be_frozen = false, freezer_mode = NULL, thaw_days_ahead = NULL"
        " WHERE id = $1::uuid",
        tenderloin["id"],
    )

    assert resp.status_code == 422
    assert "code" not in resp.json()
    assert _fetch("SELECT id FROM freezer_packs WHERE household_id = $1", org_id) == []


def test_packs_added_while_the_ingredient_becomes_perishable_never_leave_a_perishable_with_packs(local_jwt_secret):
    # Each pack either lands first (and the change is 409 frozenInUse) or after (and the pack is 422). An update
    # sending both flags at the same moment is always 422. Never a 500, and the row is never both.
    org_id, headers = _household(local_jwt_secret)
    with httpx.Client(base_url=base_url(), timeout=30.0) as setup:
        frys = _category(setup, headers, "Frys")
        tenderloin = _ingredient(setup, headers, frys["id"])
    path = f"/api/v1/ingredients/{tenderloin['id']}"
    pack = ("POST", PACKS, headers, {"ingredientId": tenderloin["id"], "size": 600})
    both = ("PUT", path, headers, {**_without_id(tenderloin), "fresh": True})

    codes = _concurrently(pack, pack, both, ("PUT", path, headers, _without_id(_perishable(tenderloin))), pack, pack)

    [row] = _fetch("SELECT fresh, can_be_frozen FROM ingredients WHERE id = $1::uuid", tenderloin["id"])
    packs = _fetch("SELECT id FROM freezer_packs WHERE household_id = $1", org_id)
    refused, change, adds = codes[2], codes[3], codes[:2] + codes[4:]
    assert refused == 422
    assert change in (200, 409)
    assert set(adds) <= {201, 422}
    assert len(packs) == adds.count(201)
    assert (row["fresh"], row["can_be_frozen"]) == ((True, False) if change == 200 else (False, True))
    if change == 200:
        assert packs == []
