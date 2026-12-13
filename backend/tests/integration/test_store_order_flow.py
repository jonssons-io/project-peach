"""
The household's store order of its store categories (#169), against the database of the local compose stack. Every
response is checked against openapi/peach.yaml. Every test uses its own household.
"""

import asyncio
import os
import uuid
from concurrent.futures import ThreadPoolExecutor

import asyncpg
import httpx
import pytest

from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request

CATEGORIES = "/api/v1/store-categories"
ORDER = f"{CATEGORIES}/order"


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


def _household(secret: str) -> tuple[str, dict[str, str]]:
    org_id = f"org_it_{uuid.uuid4().hex}"
    return org_id, {"Authorization": f"Bearer {mint_local_token(secret, 'user_it_store_order', org_id)}"}


@pytest.fixture
def household(local_jwt_secret) -> tuple[str, dict[str, str]]:
    """A new household, and the auth header of a member."""
    return _household(local_jwt_secret)


def _fetch(query: str, *args):
    async def run():
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            return await connection.fetch(query, *args)
        finally:
            await connection.close()

    return asyncio.run(run())


def _category(client, headers, name: str) -> dict:
    resp = request(client, "POST", CATEGORIES, headers=headers, json={"name": name})
    assert resp.status_code == 201, resp.text
    return resp.json()


def _names(client, headers) -> list[str]:
    resp = request(client, "GET", CATEGORIES, headers=headers)
    assert resp.status_code == 200, resp.text
    return [c["name"] for c in resp.json()]


def _positions(org_id: str) -> dict[str, int]:
    rows = _fetch("SELECT name, position FROM store_categories WHERE household_id = $1", org_id)
    return {r["name"]: r["position"] for r in rows}


def test_new_categories_go_last_and_a_rename_keeps_its_place(client, household):
    org_id, headers = household
    ol = _category(client, headers, "Öl och vin")
    _category(client, headers, "Chark")
    _category(client, headers, "Ägg")
    assert _names(client, headers) == ["Öl och vin", "Chark", "Ägg"]

    resp = request(client, "PUT", f"{CATEGORIES}/{ol['id']}", headers=headers, json={"name": "Dryck"})
    assert resp.status_code == 200

    assert _names(client, headers) == ["Dryck", "Chark", "Ägg"]
    assert _positions(org_id) == {"Dryck": 1, "Chark": 2, "Ägg": 3}


def test_an_order_is_saved_returned_and_listed(client, household):
    org_id, headers = household
    chark, mejeri, frukt = (_category(client, headers, n) for n in ("Chark", "Mejeri", "Frukt"))
    ids = [frukt["id"], chark["id"], mejeri["id"]]

    resp = request(client, "PUT", ORDER, headers=headers, json={"ids": ids})

    assert resp.status_code == 200
    assert resp.json() == [frukt, chark, mejeri]
    assert request(client, "GET", CATEGORIES, headers=headers).json() == [frukt, chark, mejeri]
    assert _positions(org_id) == {"Frukt": 1, "Chark": 2, "Mejeri": 3}

    # The same order again changes nothing: an order kept offline can be sent late, or twice.
    again = request(client, "PUT", ORDER, headers=headers, json={"ids": ids})
    assert again.status_code == 200
    assert again.json() == [frukt, chark, mejeri]

    # A category added after an order goes last.
    bröd = _category(client, headers, "Bröd")
    assert _names(client, headers) == ["Frukt", "Chark", "Mejeri", "Bröd"]
    assert _positions(org_id)["Bröd"] == 4

    # Every place can change in one order, including a full reversal.
    resp = request(client, "PUT", ORDER, headers=headers, json={"ids": [bröd["id"], *reversed(ids)]})
    assert resp.status_code == 200
    assert [c["name"] for c in resp.json()] == ["Bröd", "Mejeri", "Chark", "Frukt"]


def test_a_household_without_categories_has_an_empty_order(client, household):
    _, headers = household
    resp = request(client, "PUT", ORDER, headers=headers, json={"ids": []})

    assert resp.status_code == 200
    assert resp.json() == []


def test_an_order_that_is_not_every_category_once_is_422_and_changes_nothing(client, household, local_jwt_secret):
    org_id, headers = household
    chark, mejeri = _category(client, headers, "Chark"), _category(client, headers, "Mejeri")
    _, other_headers = _household(local_jwt_secret)
    others = _category(client, other_headers, "Frukt")

    for ids in (
        [mejeri["id"]],
        [mejeri["id"], chark["id"], str(uuid.uuid4())],
        [mejeri["id"], chark["id"], mejeri["id"]],
        [mejeri["id"], chark["id"], others["id"]],
        [],
    ):
        resp = request(client, "PUT", ORDER, headers=headers, json={"ids": ids})
        assert resp.status_code == 422, ids
        assert resp.headers["content-type"] == "application/problem+json"
        assert "code" not in resp.json()

    assert _names(client, headers) == ["Chark", "Mejeri"]
    assert _positions(org_id) == {"Chark": 1, "Mejeri": 2}
    assert _names(client, other_headers) == ["Frukt"]


def test_order_is_not_taken_as_a_store_category_id(client, household):
    _, headers = household
    chark = _category(client, headers, "Chark")

    resp = request(client, "PUT", ORDER, headers=headers, json={"name": "Mejeri"})

    assert resp.status_code == 422
    assert "ids" in resp.json()["detail"]
    assert _names(client, headers) == ["Chark"]
    assert request(client, "PUT", ORDER, headers=headers, json={"ids": [chark["id"]]}).status_code == 200


def test_each_household_has_its_own_order(client, local_jwt_secret):
    _, headers = _household(local_jwt_secret)
    _, other_headers = _household(local_jwt_secret)
    a, b = _category(client, headers, "A"), _category(client, headers, "B")
    _category(client, other_headers, "B")
    _category(client, other_headers, "A")

    assert request(client, "PUT", ORDER, headers=headers, json={"ids": [b["id"], a["id"]]}).status_code == 200

    assert _names(client, headers) == ["B", "A"]
    assert _names(client, other_headers) == ["B", "A"]
    assert _category(client, other_headers, "C")["name"] == "C"
    assert _names(client, other_headers) == ["B", "A", "C"]
    assert _names(client, headers) == ["B", "A"]


# ── Races ─────────────────
# A reorder and a create each lock the household's row FOR NO KEY UPDATE before they read or write positions. These
# tests hold that lock from a connection of their own, start a request, and check what it does once it has waited.


async def _until_waiting_on_a_lock(connection) -> None:
    """Until another session of the database waits for a lock, for at most 10 seconds."""
    for _ in range(200):
        waiting = await connection.fetchval(
            "SELECT count(*) FROM pg_stat_activity"
            " WHERE datname = current_database() AND wait_event_type = 'Lock' AND pid <> pg_backend_pid()"
        )
        if waiting:
            return
        await asyncio.sleep(0.05)
    raise AssertionError("The request never waited for the household's lock.")


def _call(method: str, path: str, headers: dict[str, str], body: dict) -> httpx.Response:
    with httpx.Client(base_url=base_url(), timeout=30.0) as own:
        return request(own, method, path, headers=headers, json=body)


def _while_the_order_is_locked(org_id: str, method: str, path: str, headers: dict[str, str], body: dict, sql: str):
    """Lock the household's row, start the request and wait until it waits for the lock, run sql (with $1 = org_id)
    in the same transaction, then commit. The request's response."""

    async def run() -> httpx.Response:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute("SELECT 1 FROM households WHERE id = $1 FOR NO KEY UPDATE", org_id)
            call = asyncio.create_task(asyncio.to_thread(_call, method, path, headers, body))
            try:
                await _until_waiting_on_a_lock(connection)
                await connection.execute(sql, org_id)
            except BaseException:
                await transaction.rollback()
                await call
                raise
            await transaction.commit()
            return await call
        finally:
            await connection.close()

    return asyncio.run(run())


def test_a_reorder_waits_for_the_lock_and_then_sees_a_category_added_meanwhile(client, household):
    # Another member's create holds the lock and adds Frukt. The reorder, made before it knew of Frukt, must read the
    # categories only after the lock and refuse the order, rather than save one that leaves Frukt without a place.
    org_id, headers = household
    chark, mejeri = _category(client, headers, "Chark"), _category(client, headers, "Mejeri")
    add_frukt = "INSERT INTO store_categories (household_id, name, position) VALUES ($1, 'Frukt', 3)"

    resp = _while_the_order_is_locked(org_id, "PUT", ORDER, headers, {"ids": [mejeri["id"], chark["id"]]}, add_frukt)

    assert resp.status_code == 422
    assert "Missing" in resp.json()["detail"]
    assert _names(client, headers) == ["Chark", "Mejeri", "Frukt"]


def test_a_create_waits_for_the_lock_and_then_goes_after_the_new_order(client, household):
    # Another member's reorder holds the lock and swaps the two. The create must read the last place only after it,
    # so it goes last in the new order and never shares a place.
    org_id, headers = household
    _category(client, headers, "Chark")
    _category(client, headers, "Mejeri")
    swap = "UPDATE store_categories SET position = CASE name WHEN 'Chark' THEN 2 ELSE 1 END WHERE household_id = $1"

    resp = _while_the_order_is_locked(org_id, "POST", CATEGORIES, headers, {"name": "Frukt"}, swap)

    assert resp.status_code == 201
    assert _names(client, headers) == ["Mejeri", "Chark", "Frukt"]
    assert _positions(org_id) == {"Mejeri": 1, "Chark": 2, "Frukt": 3}


def test_the_order_lock_does_not_hold_up_other_saves(client, household):
    # FOR NO KEY UPDATE doesn't conflict with the FOR KEY SHARE of foreign key checks, so an ingredient (whose row
    # points at the household and at a category) and a rename save while the order is locked.
    org_id, headers = household
    chark = _category(client, headers, "Chark")
    ingredient = {
        "name": "Bacon",
        "storeCategoryId": chark["id"],
        "baseUnit": "g",
        "fresh": True,
        "canBeFrozen": False,
        "freezerMode": None,
        "thawDaysAhead": None,
        "isProtein": False,
        "proteinFamilyId": None,
    }

    async def run() -> tuple[int, int]:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            async with connection.transaction():
                await connection.execute("SELECT 1 FROM households WHERE id = $1 FOR NO KEY UPDATE", org_id)
                saved = await asyncio.wait_for(
                    asyncio.to_thread(_call, "POST", "/api/v1/ingredients", headers, ingredient), timeout=10
                )
                renamed = await asyncio.wait_for(
                    asyncio.to_thread(_call, "PUT", f"{CATEGORIES}/{chark['id']}", headers, {"name": "Kött"}),
                    timeout=10,
                )
                return saved.status_code, renamed.status_code
        finally:
            await connection.close()

    assert asyncio.run(run()) == (201, 200)


def test_creates_and_reorders_at_the_same_moment_keep_every_category_one_place(client, local_jwt_secret):
    # No 500, no shared place and no gap: places stay 1..n whatever order the requests take turns in.
    org_id, headers = _household(local_jwt_secret)
    first = [_category(client, headers, n) for n in ("A", "B", "C")]
    reverse = ("PUT", ORDER, headers, {"ids": [c["id"] for c in reversed(first)]})
    calls = [("POST", CATEGORIES, headers, {"name": f"Ny {i}"}) for i in range(6)]
    calls[2:2] = [reverse]
    calls[5:5] = [reverse]

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        codes = list(pool.map(lambda call: _call(*call).status_code, calls))

    assert [codes[i] for i in (2, 5)] in ([200, 200], [200, 422], [422, 200], [422, 422])
    assert [code for i, code in enumerate(codes) if i not in (2, 5)] == [201] * 6
    positions = _positions(org_id)
    assert sorted(positions.values()) == list(range(1, 10))
    assert len(_names(client, headers)) == 9
