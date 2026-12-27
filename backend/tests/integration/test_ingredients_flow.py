"""
Store categories and ingredients end to end, against the database of the local compose stack. Every response is
checked against openapi/peach.yaml. Every test uses its own household.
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

# No test here has a recipe, so nothing uses an ingredient (#391).
IN_NO_RECIPE = {"sides": []}


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


def _household(secret: str) -> tuple[str, dict[str, str]]:
    org_id = f"org_it_{uuid.uuid4().hex}"
    return org_id, {"Authorization": f"Bearer {mint_local_token(secret, 'user_it_ingredients', org_id)}"}


@pytest.fixture
def household(local_jwt_secret) -> tuple[str, dict[str, str]]:
    """A new household, and the auth header of a member."""
    return _household(local_jwt_secret)


@pytest.fixture
def headers(household) -> dict[str, str]:
    return household[1]


def _fetch(query: str, *args):
    async def run():
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            return await connection.fetch(query, *args)
        finally:
            await connection.close()

    return asyncio.run(run())


def _category(client, headers, name: str) -> dict:
    resp = request(client, "POST", "/api/v1/store-categories", headers=headers, json={"name": name})
    assert resp.status_code == 201, resp.text
    return resp.json()


def _body(category_id: str, **changes) -> dict:
    body = {
        "name": "Fläskfilé",
        "storeCategoryId": category_id,
        "baseUnit": "g",
        "fresh": False,
        "canBeFrozen": True,
        "freezerMode": "wholePack",
        "thawDaysAhead": 1,
        "isProtein": False,
        "proteinFamilyId": None,
    }
    body.update(changes)
    return body


def test_store_categories_are_created_renamed_and_listed_in_store_order(client, household):
    org_id, headers = household
    assert request(client, "GET", "/api/v1/store-categories", headers=headers).json() == []

    ost = _category(client, headers, "Öl och vin")
    chark = _category(client, headers, "  Chark ")
    _category(client, headers, "Ägg")
    assert chark["name"] == "Chark"

    resp = request(
        client, "PUT", f"/api/v1/store-categories/{ost['id']}", headers=headers, json={"name": "Åtta-hyllan"}
    )
    assert resp.status_code == 200
    assert resp.json() == {"id": ost["id"], "name": "Åtta-hyllan"}

    listed = request(client, "GET", "/api/v1/store-categories", headers=headers).json()
    # The store order (#169): a new category goes last, and a rename keeps its place.
    assert [c["name"] for c in listed] == ["Åtta-hyllan", "Chark", "Ägg"]
    rows = _fetch("SELECT name FROM store_categories WHERE household_id = $1 ORDER BY name", org_id)
    assert sorted(r["name"] for r in rows) == ["Chark", "Ägg", "Åtta-hyllan"]


def test_store_category_names_are_unique_ignoring_case_but_not_swedish_letters(client, headers):
    _category(client, headers, "Mejeri")
    _category(client, headers, "Ost")

    resp = request(client, "POST", "/api/v1/store-categories", headers=headers, json={"name": "MEJERI"})
    assert resp.status_code == 409
    assert resp.json()["code"] == "duplicateName"
    assert resp.json()["detail"] == "A store category named MEJERI already exists."

    # Ö is a letter of its own in Swedish, not an O with dots.
    _category(client, headers, "Öst")

    # Renaming to another category's name is a conflict, but changing only the case of its own name is not.
    ost = next(
        c for c in request(client, "GET", "/api/v1/store-categories", headers=headers).json() if c["name"] == "Ost"
    )
    clash = request(client, "PUT", f"/api/v1/store-categories/{ost['id']}", headers=headers, json={"name": "mejeri"})
    assert clash.status_code == 409
    assert clash.json()["code"] == "duplicateName"
    recase = request(client, "PUT", f"/api/v1/store-categories/{ost['id']}", headers=headers, json={"name": "OST"})
    assert recase.status_code == 200


def test_unknown_store_category_is_404(client, headers):
    resp = request(client, "PUT", f"/api/v1/store-categories/{uuid.uuid4()}", headers=headers, json={"name": "X"})
    assert resp.status_code == 404


def test_ingredients_are_created_updated_listed_and_deleted(client, household):
    org_id, headers = household
    chark = _category(client, headers, "Chark")
    frys = _category(client, headers, "Frys")

    created = request(client, "POST", "/api/v1/ingredients", headers=headers, json=_body(chark["id"]))
    assert created.status_code == 201
    ingredient = created.json()
    assert ingredient == {"id": ingredient["id"], **_body(chark["id"]), "unused": IN_NO_RECIPE}

    peas = request(
        client,
        "POST",
        "/api/v1/ingredients",
        headers=headers,
        json=_body(frys["id"], name="Ärtor", fresh=False, freezerMode="loose", thawDaysAhead=None),
    )
    assert peas.status_code == 201
    broccoli = request(
        client,
        "POST",
        "/api/v1/ingredients",
        headers=headers,
        json=_body(chark["id"], name="broccoli", canBeFrozen=False, freezerMode=None, thawDaysAhead=None),
    )
    assert broccoli.status_code == 201

    # Moving it to another store category sends the whole ingredient.
    moved = _body(frys["id"], thawDaysAhead=0)
    resp = request(client, "PUT", f"/api/v1/ingredients/{ingredient['id']}", headers=headers, json=moved)
    assert resp.status_code == 200
    assert resp.json() == {"id": ingredient["id"], **moved, "unused": IN_NO_RECIPE}

    listed = request(client, "GET", "/api/v1/ingredients", headers=headers).json()
    assert [i["name"] for i in listed] == ["broccoli", "Fläskfilé", "Ärtor"]
    [row] = _fetch(
        "SELECT store_category_id::text, freezer_mode, thaw_days_ahead FROM ingredients WHERE id = $1::uuid",
        ingredient["id"],
    )
    assert tuple(row) == (frys["id"], "wholePack", 0)

    deleted = request(client, "DELETE", f"/api/v1/ingredients/{ingredient['id']}", headers=headers)
    assert deleted.status_code == 204
    again = request(client, "DELETE", f"/api/v1/ingredients/{ingredient['id']}", headers=headers)
    assert again.status_code == 404
    rows = _fetch("SELECT name FROM ingredients WHERE household_id = $1", org_id)
    assert sorted(r["name"] for r in rows) == ["broccoli", "Ärtor"]


def test_ingredient_names_are_unique_ignoring_case(client, headers):
    chark = _category(client, headers, "Chark")
    request(client, "POST", "/api/v1/ingredients", headers=headers, json=_body(chark["id"], name="Bacon"))
    other = request(client, "POST", "/api/v1/ingredients", headers=headers, json=_body(chark["id"], name="Skinka"))

    dup = request(client, "POST", "/api/v1/ingredients", headers=headers, json=_body(chark["id"], name=" bACON "))
    assert dup.status_code == 409
    assert dup.json()["code"] == "duplicateName"
    assert dup.json()["detail"] == "An ingredient named bACON already exists."

    rename = request(
        client,
        "PUT",
        f"/api/v1/ingredients/{other.json()['id']}",
        headers=headers,
        json=_body(chark["id"], name="BACON"),
    )
    assert rename.status_code == 409
    assert rename.json()["code"] == "duplicateName"


def test_freezer_rules_are_checked(client, headers):
    chark = _category(client, headers, "Chark")

    for changes in ({"freezerMode": None}, {"canBeFrozen": False}, {"thawDaysAhead": 8}):
        resp = request(client, "POST", "/api/v1/ingredients", headers=headers, json=_body(chark["id"], **changes))
        assert resp.status_code == 422, changes


def test_households_never_see_each_others_data(client, household, local_jwt_secret):
    _, headers = household
    _, other_headers = _household(local_jwt_secret)
    chark = _category(client, headers, "Chark")
    ingredient = request(client, "POST", "/api/v1/ingredients", headers=headers, json=_body(chark["id"])).json()

    assert request(client, "GET", "/api/v1/store-categories", headers=other_headers).json() == []
    assert request(client, "GET", "/api/v1/ingredients", headers=other_headers).json() == []

    # The same names are free in another household.
    other_chark = _category(client, other_headers, "Chark")
    same = request(client, "POST", "/api/v1/ingredients", headers=other_headers, json=_body(other_chark["id"]))
    assert same.status_code == 201

    # Another household's ids are unknown: its store category is 422, its ingredient 404.
    foreign_category = request(client, "POST", "/api/v1/ingredients", headers=other_headers, json=_body(chark["id"]))
    assert foreign_category.status_code == 422
    path = f"/api/v1/ingredients/{ingredient['id']}"
    assert request(client, "PUT", path, headers=other_headers, json=_body(other_chark["id"])).status_code == 404
    assert request(client, "DELETE", path, headers=other_headers).status_code == 404
    rename = request(
        client, "PUT", f"/api/v1/store-categories/{chark['id']}", headers=other_headers, json={"name": "Mine"}
    )
    assert rename.status_code == 404
    assert request(client, "GET", "/api/v1/ingredients", headers=headers).json() == [ingredient]


def test_ingredient_names_with_different_accents_are_different(client, headers):
    chark = _category(client, headers, "Chark")

    for name, status in (("Fläskfile", 201), ("Fläskfilé", 201), ("fläskfilÉ", 409)):
        resp = request(client, "POST", "/api/v1/ingredients", headers=headers, json=_body(chark["id"], name=name))
        assert resp.status_code == status, name


def test_renaming_an_ingredient_to_its_own_name_in_another_case_is_allowed(client, headers):
    chark = _category(client, headers, "Chark")
    bacon = request(client, "POST", "/api/v1/ingredients", headers=headers, json=_body(chark["id"], name="bacon"))

    resp = request(
        client,
        "PUT",
        f"/api/v1/ingredients/{bacon.json()['id']}",
        headers=headers,
        json=_body(chark["id"], name="Bacon"),
    )

    assert resp.status_code == 200
    assert resp.json()["name"] == "Bacon"


def test_a_store_category_that_does_not_exist_is_422(client, headers):
    resp = request(client, "POST", "/api/v1/ingredients", headers=headers, json=_body(str(uuid.uuid4())))

    assert resp.status_code == 422
    assert resp.json()["detail"] == "storeCategoryId is not one of the household's store categories."


def test_a_padded_name_is_trimmed_before_its_length_is_checked(client, household):
    org_id, headers = household
    name = "Fläskfilé " + "x" * 90
    chark = _category(client, headers, f"  {name} ")
    assert chark["name"] == name

    resp = request(client, "POST", "/api/v1/ingredients", headers=headers, json=_body(chark["id"], name=f"\t{name}  "))

    assert resp.status_code == 201
    assert resp.json()["name"] == name
    [row] = _fetch("SELECT name FROM ingredients WHERE household_id = $1", org_id)
    assert row["name"] == name


def test_saving_the_same_name_at_the_same_moment_gives_one_201_and_409s(local_jwt_secret):
    # Every request passes the service's checks before any is stored, so the unique index decides: the others must
    # get a 409 from execute_unique's savepoint, never a 500.
    _, headers = _household(local_jwt_secret)
    with httpx.Client(base_url=base_url(), timeout=30.0) as setup:
        chark = _category(setup, headers, "Chark")

    def post_store_category(_):
        with httpx.Client(base_url=base_url(), timeout=30.0) as own:
            return request(
                own, "POST", "/api/v1/store-categories", headers=headers, json={"name": "Mejeri"}
            ).status_code

    def post_ingredient(_):
        with httpx.Client(base_url=base_url(), timeout=30.0) as own:
            return request(own, "POST", "/api/v1/ingredients", headers=headers, json=_body(chark["id"])).status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        categories = sorted(pool.map(post_store_category, range(8)))
        ingredients = sorted(pool.map(post_ingredient, range(8)))

    assert categories == [201] + [409] * 7
    assert ingredients == [201] + [409] * 7


# ── Perishable or freezable, never both (#211) ─────────────────

PERISHABLE = {"fresh": True, "canBeFrozen": False, "freezerMode": None, "thawDaysAhead": None}
NEITHER = {**PERISHABLE, "fresh": False}
BOTH = {"fresh": True, "canBeFrozen": True}


def _flags(ingredient_id: str) -> tuple[bool, bool]:
    [row] = _fetch("SELECT fresh, can_be_frozen FROM ingredients WHERE id = $1::uuid", ingredient_id)
    return row["fresh"], row["can_be_frozen"]


def test_an_ingredient_is_perishable_freezable_or_neither_never_both(client, headers):
    chark = _category(client, headers, "Chark")
    path = "/api/v1/ingredients"

    created = {}
    for name, changes in (("Grädde", PERISHABLE), ("Ris", NEITHER), ("Fläskfilé", {})):
        resp = request(client, "POST", path, headers=headers, json=_body(chark["id"], name=name, **changes))
        assert resp.status_code == 201, resp.text
        created[name] = resp.json()
    assert _flags(created["Grädde"]["id"]) == (True, False)
    assert _flags(created["Ris"]["id"]) == (False, False)
    assert _flags(created["Fläskfilé"]["id"]) == (False, True)

    # Both is refused with its code, also when the body breaks a freezer rule too. Nothing is saved.
    for changes in (BOTH, {**BOTH, "freezerMode": None}):
        resp = request(client, "POST", path, headers=headers, json=_body(chark["id"], name="Bacon", **changes))
        assert resp.status_code == 422, changes
        assert resp.json()["code"] == "freshAndFreezable"
        assert resp.headers["content-type"] == "application/problem+json"
    assert [i["name"] for i in request(client, "GET", path, headers=headers).json()] == ["Fläskfilé", "Grädde", "Ris"]

    # An update to both is refused the same way, from any of the three, and the ingredient stays as it was.
    for name, flags in (("Grädde", (True, False)), ("Ris", (False, False)), ("Fläskfilé", (False, True))):
        ingredient_path = f"{path}/{created[name]['id']}"
        resp = request(client, "PUT", ingredient_path, headers=headers, json=_body(chark["id"], name=name, **BOTH))
        assert resp.status_code == 422, name
        assert resp.json()["code"] == "freshAndFreezable"
        assert _flags(created[name]["id"]) == flags

    # Moving between the three is allowed: freezable to perishable, perishable to freezable, and to neither.
    tenderloin = f"{path}/{created['Fläskfilé']['id']}"
    for changes, flags in ((PERISHABLE, (True, False)), ({}, (False, True)), (NEITHER, (False, False))):
        resp = request(client, "PUT", tenderloin, headers=headers, json=_body(chark["id"], **changes))
        assert resp.status_code == 200, resp.text
        assert (resp.json()["fresh"], resp.json()["canBeFrozen"]) == flags
        assert resp.json()["freezerMode"] == changes.get("freezerMode", "wholePack")
        assert _flags(created["Fläskfilé"]["id"]) == flags


def test_the_table_refuses_an_ingredient_that_is_both_fresh_and_freezable(client, household):
    # The service answers 422 first; the CHECK holds even for a write that skips it.
    org_id, headers = household
    chark = _category(client, headers, "Chark")
    resp = request(client, "POST", "/api/v1/ingredients", headers=headers, json=_body(chark["id"]))
    tenderloin = resp.json()

    with pytest.raises(asyncpg.CheckViolationError, match="ingredients_fresh_or_freezable_check"):
        _fetch(
            "INSERT INTO ingredients (household_id, name, store_category_id, base_unit, fresh, can_be_frozen,"
            " freezer_mode, is_protein) VALUES ($1, 'Bacon', $2::uuid, 'g', true, true, 'wholePack', false)",
            org_id,
            chark["id"],
        )
    with pytest.raises(asyncpg.CheckViolationError, match="ingredients_fresh_or_freezable_check"):
        _fetch("UPDATE ingredients SET fresh = true WHERE id = $1::uuid", tenderloin["id"])
    assert _flags(tenderloin["id"]) == (False, True)
