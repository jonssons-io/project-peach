"""
Protein families, and the protein flag and family on ingredients, end to end against the database of the local
compose stack. Every response is checked against openapi/peach.yaml. Every test uses its own household.
"""

import asyncio
import os
import uuid

import asyncpg
import httpx
import pytest

from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request

FAMILIES = "/api/v1/protein-families"
INGREDIENTS = "/api/v1/ingredients"

# No test here has a recipe, so nothing uses an ingredient (#391).
IN_NO_RECIPE = {"sides": []}


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


def _household(secret: str) -> tuple[str, dict[str, str]]:
    org_id = f"org_it_{uuid.uuid4().hex}"
    return org_id, {"Authorization": f"Bearer {mint_local_token(secret, 'user_it_proteins', org_id)}"}


@pytest.fixture
def household(local_jwt_secret) -> tuple[str, dict[str, str]]:
    """A new household, and the auth header of a member."""
    return _household(local_jwt_secret)


@pytest.fixture
def headers(household) -> dict[str, str]:
    return household[1]


def _execute(query: str, *args):
    async def run():
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            return await connection.fetch(query, *args)
        finally:
            await connection.close()

    return asyncio.run(run())


def _family(client, headers, name: str, emoji: str = "🐷") -> dict:
    resp = request(client, "POST", FAMILIES, headers=headers, json={"name": name, "emoji": emoji})
    assert resp.status_code == 201, resp.text
    return resp.json()


def _category(client, headers, name: str = "Chark") -> dict:
    resp = request(client, "POST", "/api/v1/store-categories", headers=headers, json={"name": name})
    assert resp.status_code == 201, resp.text
    return resp.json()


def _ingredient_body(category_id: str, family_id: str | None, **changes) -> dict:
    body = {
        "name": "Bacon",
        "storeCategoryId": category_id,
        "baseUnit": "g",
        "fresh": False,
        "canBeFrozen": True,
        "freezerMode": "wholePack",
        "thawDaysAhead": 1,
        "isProtein": family_id is not None,
        "proteinFamilyId": family_id,
    }
    body.update(changes)
    return body


def test_protein_families_are_created_updated_listed_a_to_o_and_deleted(client, household):
    org_id, headers = household
    for name, emoji in (("Ägg", "🥚"), ("nöt", "🐮"), ("Fläsk", "🐷"), ("Kyckling", "🐔")):
        _family(client, headers, name, emoji)
    created = request(client, "POST", FAMILIES, headers=headers, json={"name": "  Vilt ", "emoji": " 🦌 "})
    assert created.status_code == 201
    vilt = created.json()
    assert vilt == {"id": vilt["id"], "name": "Vilt", "emoji": "🦌"}

    updated = request(client, "PUT", f"{FAMILIES}/{vilt['id']}", headers=headers, json={"name": "Hjort", "emoji": "🫎"})
    assert updated.status_code == 200
    assert updated.json() == {"id": vilt["id"], "name": "Hjort", "emoji": "🫎"}

    listed = request(client, "GET", FAMILIES, headers=headers).json()
    assert [f["name"] for f in listed] == ["Fläsk", "Hjort", "Kyckling", "nöt", "Ägg"]
    rows = _execute("SELECT name, emoji FROM protein_families WHERE household_id = $1 ORDER BY name", org_id)
    assert ("Hjort", "🫎") in [tuple(r) for r in rows]

    assert request(client, "DELETE", f"{FAMILIES}/{vilt['id']}", headers=headers).status_code == 204
    assert request(client, "DELETE", f"{FAMILIES}/{vilt['id']}", headers=headers).status_code == 404
    assert len(request(client, "GET", FAMILIES, headers=headers).json()) == 4


def test_protein_family_names_are_unique_ignoring_case_but_not_swedish_letters(client, headers):
    flask = _family(client, headers, "Fläsk")

    for name, status in (("fläsk", 409), ("FLÄSK", 409), ("Flask", 201), ("Fläsk ", 409)):
        resp = request(client, "POST", FAMILIES, headers=headers, json={"name": name, "emoji": "🐷"})
        assert resp.status_code == status, (name, resp.text)

    # Renaming to its own name in another case is fine, but not to another family's name.
    same = request(client, "PUT", f"{FAMILIES}/{flask['id']}", headers=headers, json={"name": "FLÄSK", "emoji": "🐖"})
    assert same.status_code == 200
    taken = request(client, "PUT", f"{FAMILIES}/{flask['id']}", headers=headers, json={"name": "flask", "emoji": "🐖"})
    assert taken.status_code == 409
    assert taken.json()["code"] == "duplicateName"


@pytest.mark.parametrize(
    ("emoji", "status"),
    [("🧑‍🍳", 201), ("👍🏽", 201), ("🐷🐮", 422), ("gris", 422), ("🇸🇪", 422), ("", 422)],
)
def test_a_family_has_exactly_one_emoji(client, headers, emoji, status):
    resp = request(client, "POST", FAMILIES, headers=headers, json={"name": "Fläsk", "emoji": emoji})

    assert resp.status_code == status, resp.text


def test_a_protein_ingredient_has_one_of_the_households_families(client, household):
    org_id, headers = household
    chark = _category(client, headers)
    flask = _family(client, headers, "Fläsk")
    not_ = _family(client, headers, "Nöt", "🐮")

    created = request(client, "POST", INGREDIENTS, headers=headers, json=_ingredient_body(chark["id"], flask["id"]))
    assert created.status_code == 201
    bacon = created.json()
    assert bacon == {"id": bacon["id"], **_ingredient_body(chark["id"], flask["id"]), "unused": IN_NO_RECIPE}

    # Moving it to another family, then making it a non-protein.
    for body in (_ingredient_body(chark["id"], not_["id"]), _ingredient_body(chark["id"], None)):
        resp = request(client, "PUT", f"{INGREDIENTS}/{bacon['id']}", headers=headers, json=body)
        assert resp.status_code == 200
        assert resp.json() == {"id": bacon["id"], **body, "unused": IN_NO_RECIPE}
    [row] = _execute("SELECT is_protein, protein_family_id FROM ingredients WHERE id = $1::uuid", bacon["id"])
    assert tuple(row) == (False, None)

    for body in (
        _ingredient_body(chark["id"], None, name="Fläskfilé", isProtein=True),
        _ingredient_body(chark["id"], flask["id"], name="Fläskfilé", isProtein=False),
        _ingredient_body(chark["id"], str(uuid.uuid4()), name="Fläskfilé"),
    ):
        resp = request(client, "POST", INGREDIENTS, headers=headers, json=body)
        assert resp.status_code == 422, body
    assert len(_execute("SELECT 1 FROM ingredients WHERE household_id = $1", org_id)) == 1


def test_a_family_that_ingredients_are_in_cannot_be_deleted(client, headers):
    chark = _category(client, headers)
    flask = _family(client, headers, "Fläsk")
    bacon = request(
        client, "POST", INGREDIENTS, headers=headers, json=_ingredient_body(chark["id"], flask["id"])
    ).json()

    in_use = request(client, "DELETE", f"{FAMILIES}/{flask['id']}", headers=headers)
    assert in_use.status_code == 409
    assert in_use.json()["code"] == "inUse"
    assert in_use.headers["content-type"] == "application/problem+json"
    assert request(client, "GET", FAMILIES, headers=headers).json() == [flask]

    # Once no ingredient is in it, it can go.
    moved = request(
        client, "PUT", f"{INGREDIENTS}/{bacon['id']}", headers=headers, json=_ingredient_body(chark["id"], None)
    )
    assert moved.status_code == 200
    assert request(client, "DELETE", f"{FAMILIES}/{flask['id']}", headers=headers).status_code == 204


def test_households_never_see_or_use_each_others_families(client, household, local_jwt_secret):
    _, headers = household
    _, other_headers = _household(local_jwt_secret)
    flask = _family(client, headers, "Fläsk")

    assert request(client, "GET", FAMILIES, headers=other_headers).json() == []
    # The same name is free in another household.
    _family(client, other_headers, "Fläsk")

    path = f"{FAMILIES}/{flask['id']}"
    assert request(client, "PUT", path, headers=other_headers, json={"name": "Mine", "emoji": "🐷"}).status_code == 404
    assert request(client, "DELETE", path, headers=other_headers).status_code == 404

    # Another household's family is unknown to an ingredient, even though the id exists.
    other_chark = _category(client, other_headers)
    resp = request(
        client, "POST", INGREDIENTS, headers=other_headers, json=_ingredient_body(other_chark["id"], flask["id"])
    )
    assert resp.status_code == 422
    assert request(client, "GET", FAMILIES, headers=headers).json() == [flask]


def test_the_table_backs_up_the_protein_rules(client, household, local_jwt_secret):
    # The service answers 422 first; the CHECK and the composite foreign key hold even for a write that skips it.
    org_id, headers = household
    _, other_headers = _household(local_jwt_secret)
    chark = _category(client, headers)
    flask = _family(client, headers, "Fläsk")
    foreign = _family(client, other_headers, "Nöt", "🐮")
    insert = (
        "INSERT INTO ingredients (household_id, name, store_category_id, base_unit, fresh, can_be_frozen,"
        " is_protein, protein_family_id) VALUES ($1, 'Bacon', $2::uuid, 'g', true, false, $3, $4::uuid)"
    )

    with pytest.raises(asyncpg.CheckViolationError):
        _execute(insert, org_id, chark["id"], True, None)
    with pytest.raises(asyncpg.CheckViolationError):
        _execute(insert, org_id, chark["id"], False, flask["id"])
    with pytest.raises(asyncpg.ForeignKeyViolationError):
        _execute(insert, org_id, chark["id"], True, foreign["id"])
