"""
The household's usual items (#242), against the database of the local compose stack. Every response is checked
against openapi/peach.yaml. Every test uses its own household.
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

ITEMS = "/api/v1/usual-items"
CATEGORIES = "/api/v1/store-categories"


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


def _household(secret: str) -> tuple[str, dict[str, str]]:
    org_id = f"org_it_{uuid.uuid4().hex}"
    return org_id, {"Authorization": f"Bearer {mint_local_token(secret, 'user_it_usual_items', org_id)}"}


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


def _add(client, headers, name: str, *, item_id: str | None = None, category: str | None = None):
    return request(
        client,
        "POST",
        ITEMS,
        headers=headers,
        json={"id": item_id or str(uuid.uuid4()), "name": name, "storeCategoryId": category, "unit": None},
    )


def _category(client, headers, name: str) -> str:
    resp = request(client, "POST", CATEGORIES, headers=headers, json={"name": name})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _names(client, headers) -> list[str]:
    resp = request(client, "GET", ITEMS, headers=headers)
    assert resp.status_code == 200, resp.text
    return [item["name"] for item in resp.json()]


def test_add_list_change_and_remove(client, household):
    _, headers = household
    mejeri = _category(client, headers, "Mejeri")
    item_id = str(uuid.uuid4())

    created = _add(client, headers, "  Toalettpapper ", item_id=item_id, category=mejeri)
    assert created.status_code == 201, created.text
    assert created.json() == {"id": item_id, "name": "Toalettpapper", "storeCategoryId": mejeri, "unit": None}
    assert request(client, "GET", ITEMS, headers=headers).json() == [created.json()]

    changed = request(
        client,
        "PUT",
        f"{ITEMS}/{item_id}",
        headers=headers,
        json={"name": "Kaffe", "storeCategoryId": None, "unit": None},
    )
    assert changed.status_code == 200, changed.text
    assert changed.json() == {"id": item_id, "name": "Kaffe", "storeCategoryId": None, "unit": None}

    removed = request(client, "DELETE", f"{ITEMS}/{item_id}", headers=headers)
    assert removed.status_code == 204
    assert request(client, "GET", ITEMS, headers=headers).json() == []
    assert request(client, "DELETE", f"{ITEMS}/{item_id}", headers=headers).status_code == 404
    assert (
        request(
            client,
            "PUT",
            f"{ITEMS}/{item_id}",
            headers=headers,
            json={"name": "Kaffe", "storeCategoryId": None, "unit": None},
        ).status_code
        == 404
    )


def test_the_list_is_sorted_a_to_o(client, household):
    _, headers = household
    for name in ["Örter", "zucchini", "Bröd", "Åkerbär", "Ägg", "apelsin"]:
        assert _add(client, headers, name).status_code == 201

    assert _names(client, headers) == ["apelsin", "Bröd", "zucchini", "Åkerbär", "Ägg", "Örter"]


def test_the_same_id_again_is_200_and_changes_nothing(client, household):
    _, headers = household
    mejeri = _category(client, headers, "Mejeri")
    item_id = str(uuid.uuid4())
    first = _add(client, headers, "Kaffe", item_id=item_id, category=mejeri)
    assert first.status_code == 201

    again = _add(client, headers, "Kaffe", item_id=item_id, category=mejeri)
    assert again.status_code == 200
    assert again.json() == first.json()

    # A different body for the same id is a replay too: nothing changes, and the new name isn't checked.
    other = _add(client, headers, "Te", item_id=item_id)
    assert other.status_code == 200
    assert other.json() == first.json()
    assert _add(client, headers, "Mjölk").status_code == 201
    taken_name = _add(client, headers, "mjölk", item_id=item_id)
    assert taken_name.status_code == 200
    assert taken_name.json() == first.json()
    assert _names(client, headers) == ["Kaffe", "Mjölk"]


def test_a_replay_does_not_undo_a_rename(client, household):
    _, headers = household
    item_id = str(uuid.uuid4())
    assert _add(client, headers, "Kaffe", item_id=item_id).status_code == 201
    assert (
        request(
            client,
            "PUT",
            f"{ITEMS}/{item_id}",
            headers=headers,
            json={"name": "Bryggkaffe", "storeCategoryId": None, "unit": None},
        ).status_code
        == 200
    )

    replay = _add(client, headers, "Kaffe", item_id=item_id)

    assert replay.status_code == 200
    assert replay.json()["name"] == "Bryggkaffe"
    assert _names(client, headers) == ["Bryggkaffe"]


def test_a_name_the_household_has_is_409_ignoring_case_but_not_accents(client, household):
    _, headers = household
    assert _add(client, headers, "Öl").status_code == 201

    for name in ("öl", "ÖL", " Öl "):
        resp = _add(client, headers, name)
        assert resp.status_code == 409, name
        assert resp.headers["content-type"] == "application/problem+json"
        assert resp.json()["code"] == "duplicateName"
    assert _add(client, headers, "Ol").status_code == 201
    assert _add(client, headers, "Ost").status_code == 201
    assert _add(client, headers, "Öst").status_code == 201
    assert _names(client, headers) == ["Ol", "Ost", "Öl", "Öst"]


def test_renaming_to_a_name_that_exists_is_409_and_to_its_own_name_is_fine(client, household):
    _, headers = household
    kaffe, te = str(uuid.uuid4()), str(uuid.uuid4())
    assert _add(client, headers, "Kaffe", item_id=kaffe).status_code == 201
    assert _add(client, headers, "Te", item_id=te).status_code == 201

    clash = request(
        client, "PUT", f"{ITEMS}/{te}", headers=headers, json={"name": "kaffe", "storeCategoryId": None, "unit": None}
    )
    assert clash.status_code == 409
    assert clash.json()["code"] == "duplicateName"
    own = request(
        client,
        "PUT",
        f"{ITEMS}/{kaffe}",
        headers=headers,
        json={"name": "KAFFE", "storeCategoryId": None, "unit": None},
    )
    assert own.status_code == 200
    assert own.json()["name"] == "KAFFE"
    assert _names(client, headers) == ["KAFFE", "Te"]


@pytest.mark.parametrize("name", ["", "   ", "x" * 101])
def test_a_blank_or_long_name_is_422(client, household, name):
    _, headers = household
    item_id = str(uuid.uuid4())

    assert _add(client, headers, name, item_id=item_id).status_code == 422
    assert _names(client, headers) == []
    assert _add(client, headers, "Kaffe", item_id=item_id).status_code == 201
    resp = request(
        client, "PUT", f"{ITEMS}/{item_id}", headers=headers, json={"name": name, "storeCategoryId": None, "unit": None}
    )
    assert resp.status_code == 422


def test_a_name_is_trimmed_before_its_length_is_checked(client, household):
    _, headers = household

    resp = _add(client, headers, f" {'x' * 100} ")

    assert resp.status_code == 201
    assert resp.json()["name"] == "x" * 100


def test_a_category_of_another_household_or_an_unknown_one_is_422(client, household, local_jwt_secret):
    _, headers = household
    _, other_headers = _household(local_jwt_secret)
    foreign = _category(client, other_headers, "Mejeri")
    own = _category(client, headers, "Mejeri")
    item_id = str(uuid.uuid4())

    for category in (foreign, str(uuid.uuid4())):
        resp = _add(client, headers, "Kaffe", item_id=item_id, category=category)
        assert resp.status_code == 422, category
        assert resp.headers["content-type"] == "application/problem+json"
    assert _names(client, headers) == []

    assert _add(client, headers, "Kaffe", item_id=item_id, category=own).status_code == 201
    for category in (foreign, str(uuid.uuid4())):
        resp = request(
            client,
            "PUT",
            f"{ITEMS}/{item_id}",
            headers=headers,
            json={"name": "Kaffe", "storeCategoryId": category, "unit": None},
        )
        assert resp.status_code == 422, category
    assert request(client, "GET", ITEMS, headers=headers).json()[0]["storeCategoryId"] == own


def test_a_household_sees_and_changes_only_its_own_items(client, household, local_jwt_secret):
    _, headers = household
    _, other_headers = _household(local_jwt_secret)
    item_id = str(uuid.uuid4())
    assert _add(client, headers, "Kaffe", item_id=item_id).status_code == 201

    assert _names(client, other_headers) == []
    body = {"name": "Te", "storeCategoryId": None, "unit": None}
    assert request(client, "PUT", f"{ITEMS}/{item_id}", headers=other_headers, json=body).status_code == 404
    assert request(client, "DELETE", f"{ITEMS}/{item_id}", headers=other_headers).status_code == 404
    # The same id and name in another household is its own item: no clash, and nothing of the first is revealed.
    theirs = _add(client, other_headers, "Kaffe", item_id=item_id)
    assert theirs.status_code == 201
    assert _names(client, headers) == ["Kaffe"]
    assert request(client, "DELETE", f"{ITEMS}/{item_id}", headers=other_headers).status_code == 204
    assert _names(client, headers) == ["Kaffe"]


def test_two_members_adding_the_same_name_at_once_get_one_409(client, household):
    _, headers = household

    def add(_):
        with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
            return _add(http_client, headers, "Toalettpapper").status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = sorted(pool.map(add, range(8)))

    assert statuses == [201] + [409] * 7
    assert _names(client, headers) == ["Toalettpapper"]


def test_the_same_id_sent_at_once_is_added_once(client, household):
    _, headers = household
    item_id = str(uuid.uuid4())

    def add(_):
        with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
            return _add(http_client, headers, "Toalettpapper", item_id=item_id).status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = sorted(pool.map(add, range(8)))

    assert statuses == [200] * 7 + [201]
    assert _names(client, headers) == ["Toalettpapper"]


def test_two_renames_to_the_same_name_at_once_get_one_409(client, household):
    _, headers = household
    ids = [str(uuid.uuid4()) for _ in range(4)]
    for number, item_id in enumerate(ids):
        assert _add(client, headers, f"Vara {number}", item_id=item_id).status_code == 201

    def rename(item_id):
        with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
            return request(
                http_client,
                "PUT",
                f"{ITEMS}/{item_id}",
                headers=headers,
                json={"name": "Samma", "storeCategoryId": None, "unit": None},
            ).status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        statuses = sorted(pool.map(rename, ids))

    assert statuses == [200, 409, 409, 409]


def test_nothing_refers_to_a_usual_item_so_it_can_always_be_removed():
    """Removing a usual item must leave shopping-list extra items alone: no table has a foreign key to it."""
    refs = _fetch(
        "SELECT conrelid::regclass::text AS referencing FROM pg_constraint "
        "WHERE contype = 'f' AND confrelid = 'usual_items'::regclass"
    )

    assert refs == []


def test_a_category_in_use_by_an_item_is_still_listed_and_the_item_keeps_it(client, household):
    _, headers = household
    mejeri = _category(client, headers, "Mejeri")
    assert _add(client, headers, "Mjölk", category=mejeri).status_code == 201

    renamed = request(client, "PUT", f"{CATEGORIES}/{mejeri}", headers=headers, json={"name": "Kyl"})

    assert renamed.status_code == 200
    assert request(client, "GET", ITEMS, headers=headers).json()[0]["storeCategoryId"] == mejeri


def _post_with_unit(client, headers, item_id: str, name: str, unit):
    return request(
        client,
        "POST",
        ITEMS,
        headers=headers,
        json={"id": item_id, "name": name, "storeCategoryId": None, "unit": unit},
    )


@pytest.mark.parametrize("unit", ["g", "ml", "pieces", None])
def test_create_keeps_each_unit_and_null(client, household, unit):
    _, headers = household
    item_id = str(uuid.uuid4())

    created = _post_with_unit(client, headers, item_id, "Mjölk", unit)

    assert created.status_code == 201, created.text
    assert created.json() == {"id": item_id, "name": "Mjölk", "storeCategoryId": None, "unit": unit}
    assert request(client, "GET", ITEMS, headers=headers).json() == [created.json()]


def test_put_replaces_the_unit_and_can_clear_it(client, household):
    _, headers = household
    item_id = str(uuid.uuid4())
    assert _post_with_unit(client, headers, item_id, "Mjölk", "ml").status_code == 201

    for unit in ("pieces", "g", None, "ml"):
        resp = request(
            client,
            "PUT",
            f"{ITEMS}/{item_id}",
            headers=headers,
            json={"name": "Mjölk", "storeCategoryId": None, "unit": unit},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["unit"] == unit
        assert request(client, "GET", ITEMS, headers=headers).json()[0]["unit"] == unit


@pytest.mark.parametrize("unit", ["kg", "G", "", "piece", 1, True])
def test_an_unknown_unit_is_422_and_changes_nothing(client, household, unit):
    _, headers = household
    item_id = str(uuid.uuid4())
    assert _post_with_unit(client, headers, item_id, "Mjölk", "ml").status_code == 201

    assert _post_with_unit(client, headers, str(uuid.uuid4()), "Ost", unit).status_code == 422
    put = request(
        client,
        "PUT",
        f"{ITEMS}/{item_id}",
        headers=headers,
        json={"name": "Mjölk", "storeCategoryId": None, "unit": unit},
    )
    assert put.status_code == 422
    items = request(client, "GET", ITEMS, headers=headers).json()
    assert [(item["name"], item["unit"]) for item in items] == [("Mjölk", "ml")]


def test_a_missing_unit_is_422(client, household):
    _, headers = household
    post = request(
        client, "POST", ITEMS, headers=headers, json={"id": str(uuid.uuid4()), "name": "Ost", "storeCategoryId": None}
    )
    put_target = str(uuid.uuid4())
    assert _post_with_unit(client, headers, put_target, "Mjölk", "g").status_code == 201
    put = request(
        client, "PUT", f"{ITEMS}/{put_target}", headers=headers, json={"name": "Mjölk", "storeCategoryId": None}
    )
    assert post.status_code == 422
    assert put.status_code == 422


def test_a_replay_with_another_unit_answers_200_and_changes_nothing(client, household):
    _, headers = household
    item_id = str(uuid.uuid4())
    assert _post_with_unit(client, headers, item_id, "Mjölk", "ml").status_code == 201

    replay = _post_with_unit(client, headers, item_id, "Mjölk", "g")

    assert replay.status_code == 200, replay.text
    assert replay.json()["unit"] == "ml"
    assert request(client, "GET", ITEMS, headers=headers).json()[0]["unit"] == "ml"


def test_the_database_refuses_an_unknown_unit(client, household):
    org_id, headers = household
    assert _post_with_unit(client, headers, str(uuid.uuid4()), "Mjölk", "ml").status_code == 201

    async def run():
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            await connection.execute("UPDATE usual_items SET unit = 'kg' WHERE household_id = $1", org_id)
        finally:
            await connection.close()

    with pytest.raises(asyncpg.CheckViolationError):
        asyncio.run(run())
