"""
Recipes end to end, against the database of the local compose stack. Every response is checked against
openapi/peach.yaml. Every test uses its own household.
"""

import asyncio
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import asyncpg
import httpx
import pytest

from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


def _household(secret: str) -> tuple[str, dict[str, str]]:
    org_id = f"org_it_{uuid.uuid4().hex}"
    return org_id, {"Authorization": f"Bearer {mint_local_token(secret, 'user_it_recipes', org_id)}"}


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


def _ingredient(client, headers, name: str, base_unit: str = "g") -> dict:
    resp = request(client, "POST", "/api/v1/store-categories", headers=headers, json={"name": f"Hylla {name}"})
    assert resp.status_code == 201, resp.text
    body = {
        "name": name,
        "storeCategoryId": resp.json()["id"],
        "baseUnit": base_unit,
        "fresh": True,
        "canBeFrozen": False,
        "freezerMode": None,
        "thawDaysAhead": None,
        "isProtein": False,
        "proteinFamilyId": None,
    }
    resp = request(client, "POST", "/api/v1/ingredients", headers=headers, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _recipe(name: str, *lines: tuple[str, float], **changes) -> dict:
    body = {
        "name": name,
        "servings": 4,
        "cookingMinutes": 40,
        "lines": [{"ingredientId": ingredient_id, "amount": amount} for ingredient_id, amount in lines],
        "instructions": None,
        "sourceUrl": None,
        "leftoverFriendly": False,
        "freezable": False,
        "specialTags": [],
        "mainProteinIngredientId": None,
        "emoji": None,
    }
    body.update(changes)
    return body


def test_recipes_are_created_read_updated_listed_a_to_o_and_deleted(client, household):
    org_id, headers = household
    assert request(client, "GET", "/api/v1/recipes", headers=headers).json() == []
    pork = _ingredient(client, headers, "Fläskfilé")
    cream = _ingredient(client, headers, "Grädde", "ml")
    tortilla = _ingredient(client, headers, "Tortilla", "pieces")

    resp = request(
        client,
        "POST",
        "/api/v1/recipes",
        headers=headers,
        json=_recipe(
            "  Fläskfilé med gräddsås ",
            (pork["id"], 600),
            (cream["id"], 2.5),
            instructions="Bryn fläskfilén.\nKoka såsen.\n",
            sourceUrl=" https://www.example.com/recept/flaskfile",
        ),
    )
    assert resp.status_code == 201, resp.text
    flaskfile = resp.json()
    assert flaskfile["name"] == "Fläskfilé med gräddsås"
    assert flaskfile["lines"] == [
        {"ingredientId": pork["id"], "amount": 600},
        {"ingredientId": cream["id"], "amount": 2.5},
    ]
    assert flaskfile["instructions"] == "Bryn fläskfilén.\nKoka såsen."
    assert flaskfile["sourceUrl"] == "https://www.example.com/recept/flaskfile"

    wraps = request(
        client, "POST", "/api/v1/recipes", headers=headers, json=_recipe("Ägg-wraps", (tortilla["id"], 0.5))
    ).json()
    request(client, "POST", "/api/v1/recipes", headers=headers, json=_recipe("Ost", (cream["id"], 100)))

    assert request(client, "GET", f"/api/v1/recipes/{flaskfile['id']}", headers=headers).json() == flaskfile
    listed = request(client, "GET", "/api/v1/recipes", headers=headers).json()
    assert [recipe["name"] for recipe in listed] == ["Fläskfilé med gräddsås", "Ost", "Ägg-wraps"]
    assert listed[2]["lines"] == [{"ingredientId": tortilla["id"], "amount": 0.5}]

    # Update replaces every line, in the new order.
    resp = request(
        client,
        "PUT",
        f"/api/v1/recipes/{flaskfile['id']}",
        headers=headers,
        json=_recipe("Fläskfilé", (cream["id"], 300), (tortilla["id"], 8), (pork["id"], 0.1), servings=6),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["lines"] == [
        {"ingredientId": cream["id"], "amount": 300},
        {"ingredientId": tortilla["id"], "amount": 8},
        {"ingredientId": pork["id"], "amount": 0.1},
    ]
    assert resp.json()["servings"] == 6
    assert resp.json()["instructions"] is None
    rows = _fetch(
        "SELECT position, amount FROM recipe_lines WHERE recipe_id = $1 ORDER BY position", uuid.UUID(flaskfile["id"])
    )
    # 0.1 is stored as the decimal 0.1, not as its binary approximation.
    assert [(row["position"], row["amount"]) for row in rows] == [
        (0, Decimal(300)),
        (1, Decimal(8)),
        (2, Decimal("0.1")),
    ]

    assert request(client, "DELETE", f"/api/v1/recipes/{wraps['id']}", headers=headers).status_code == 204
    assert request(client, "GET", f"/api/v1/recipes/{wraps['id']}", headers=headers).status_code == 404
    assert _fetch("SELECT 1 FROM recipe_lines WHERE recipe_id = $1", uuid.UUID(wraps["id"])) == []
    assert request(client, "DELETE", f"/api/v1/recipes/{wraps['id']}", headers=headers).status_code == 404


def test_recipe_names_are_unique_per_household_ignoring_case(client, household, local_jwt_secret):
    _, headers = household
    pork = _ingredient(client, headers, "Fläskfilé")
    first = request(client, "POST", "/api/v1/recipes", headers=headers, json=_recipe("Köttfärssås", (pork["id"], 1)))
    assert first.status_code == 201

    resp = request(client, "POST", "/api/v1/recipes", headers=headers, json=_recipe("KÖTTFÄRSSÅS", (pork["id"], 1)))
    assert resp.status_code == 409
    assert resp.json()["code"] == "duplicateName"
    assert resp.json()["detail"] == "A recipe named KÖTTFÄRSSÅS already exists."

    # Accents count: a different name.
    assert (
        request(
            client, "POST", "/api/v1/recipes", headers=headers, json=_recipe("Köttfärssås é", (pork["id"], 1))
        ).status_code
        == 201
    )
    other = request(client, "POST", "/api/v1/recipes", headers=headers, json=_recipe("Lasagne", (pork["id"], 1)))
    resp = request(
        client,
        "PUT",
        f"/api/v1/recipes/{other.json()['id']}",
        headers=headers,
        json=_recipe("köttfärssås", (pork["id"], 1)),
    )
    assert resp.status_code == 409
    assert resp.json()["code"] == "duplicateName"

    # Another household can use the same name.
    _, other_headers = _household(local_jwt_secret)
    salt = _ingredient(client, other_headers, "Salt")
    resp = request(
        client, "POST", "/api/v1/recipes", headers=other_headers, json=_recipe("Köttfärssås", (salt["id"], 1))
    )
    assert resp.status_code == 201


def test_a_recipe_can_only_use_the_households_own_ingredients(client, household, local_jwt_secret):
    _, headers = household
    _, other_headers = _household(local_jwt_secret)
    theirs = _ingredient(client, other_headers, "Bacon")
    mine = _ingredient(client, headers, "Bacon")

    resp = request(
        client,
        "POST",
        "/api/v1/recipes",
        headers=headers,
        json=_recipe("Baconwraps", (mine["id"], 140), (theirs["id"], 140)),
    )
    assert resp.status_code == 422
    assert resp.json()["detail"] == "lines[1].ingredientId is not one of the household's ingredients."

    resp = request(
        client, "POST", "/api/v1/recipes", headers=headers, json=_recipe("Baconwraps", (mine["id"], 1), (mine["id"], 2))
    )
    assert resp.status_code == 422
    assert request(client, "GET", "/api/v1/recipes", headers=headers).json() == []


def test_another_household_cannot_see_or_change_a_recipe(client, household, local_jwt_secret):
    _, headers = household
    pork = _ingredient(client, headers, "Fläskfilé")
    recipe = request(client, "POST", "/api/v1/recipes", headers=headers, json=_recipe("Gryta", (pork["id"], 1))).json()
    _, other_headers = _household(local_jwt_secret)
    salt = _ingredient(client, other_headers, "Salt")

    path = f"/api/v1/recipes/{recipe['id']}"
    assert request(client, "GET", path, headers=other_headers).status_code == 404
    assert request(client, "PUT", path, headers=other_headers, json=_recipe("X", (salt["id"], 1))).status_code == 404
    assert request(client, "DELETE", path, headers=other_headers).status_code == 404
    assert request(client, "GET", "/api/v1/recipes", headers=other_headers).json() == []
    assert request(client, "GET", path, headers=headers).json() == recipe


def test_an_ingredient_a_recipe_uses_cannot_be_deleted_or_change_unit(client, household):
    _, headers = household
    bacon = _ingredient(client, headers, "Bacon")
    salt = _ingredient(client, headers, "Salt")
    for name in ("Köttfärssås", "Baconwraps"):
        resp = request(client, "POST", "/api/v1/recipes", headers=headers, json=_recipe(name, (bacon["id"], 140)))
        assert resp.status_code == 201

    resp = request(client, "DELETE", f"/api/v1/ingredients/{bacon['id']}", headers=headers)
    assert resp.status_code == 409
    assert resp.json()["code"] == "inUse"
    assert resp.json()["detail"] == "Ingredient is still used by recipes: Baconwraps, Köttfärssås."

    changed = {key: value for key, value in bacon.items() if key != "id"}
    resp = request(
        client, "PUT", f"/api/v1/ingredients/{bacon['id']}", headers=headers, json={**changed, "baseUnit": "pieces"}
    )
    assert resp.status_code == 409
    assert resp.json()["code"] == "unitInUse"
    assert resp.json()["detail"] == (
        "baseUnit can't change while the ingredient is used by recipes: Baconwraps, Köttfärssås."
    )
    # Other changes are fine.
    resp = request(
        client, "PUT", f"/api/v1/ingredients/{bacon['id']}", headers=headers, json={**changed, "fresh": False}
    )
    assert resp.status_code == 200

    # An unused ingredient still changes unit and is deleted.
    unused = {key: value for key, value in salt.items() if key != "id"}
    resp = request(
        client, "PUT", f"/api/v1/ingredients/{salt['id']}", headers=headers, json={**unused, "baseUnit": "pieces"}
    )
    assert resp.status_code == 200
    assert request(client, "DELETE", f"/api/v1/ingredients/{salt['id']}", headers=headers).status_code == 204

    # Once no recipe uses it, it can be deleted.
    for recipe in request(client, "GET", "/api/v1/recipes", headers=headers).json():
        assert request(client, "DELETE", f"/api/v1/recipes/{recipe['id']}", headers=headers).status_code == 204
    assert request(client, "DELETE", f"/api/v1/ingredients/{bacon['id']}", headers=headers).status_code == 204


def test_a_unit_change_waits_for_a_recipe_save_in_progress_and_then_sees_its_line(client, household):
    """The race the row locks close: a recipe line saved while the ingredient's unit changes.

    The test plays the recipe save itself, in its own transaction: it takes the FOR SHARE lock RecipeService takes,
    and adds the line. Meanwhile the API is asked to change the unit. It must wait for the lock, then count the new
    line and answer 409. Without the lock it would count no recipes, answer 200, and leave grams in a pieces recipe.
    """
    org_id, headers = household
    bacon = _ingredient(client, headers, "Bacon")
    recipe = request(client, "POST", "/api/v1/recipes", headers=headers, json=_recipe("Wraps", (bacon["id"], 1)))
    bacon_id = uuid.UUID(bacon["id"])
    unused = _ingredient(client, headers, "Salt")
    salt_id = uuid.UUID(unused["id"])

    def change_unit() -> httpx.Response:
        body = {key: value for key, value in unused.items() if key != "id"}
        with httpx.Client(base_url=base_url(), timeout=30.0) as own:
            return request(
                own, "PUT", f"/api/v1/ingredients/{salt_id}", headers=headers, json={**body, "baseUnit": "ml"}
            )

    async def run() -> httpx.Response:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute("SELECT 1 FROM ingredients WHERE id = $1 FOR SHARE", salt_id)
            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = asyncio.wrap_future(pool.submit(change_unit))
                await asyncio.sleep(1.0)
                assert not pending.done(), "the unit change didn't wait for the recipe save's lock"
                await connection.execute(
                    "INSERT INTO recipe_lines (recipe_id, household_id, position, ingredient_id, amount)"
                    " VALUES ($1, $2, 1, $3, 5)",
                    uuid.UUID(recipe.json()["id"]),
                    org_id,
                    salt_id,
                )
                await transaction.commit()
                return await pending
        finally:
            await connection.close()

    resp = asyncio.run(run())
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "unitInUse"
    assert resp.json()["detail"] == "baseUnit can't change while the ingredient is used by recipes: Wraps."
    assert _fetch("SELECT base_unit FROM ingredients WHERE id = $1", salt_id)[0]["base_unit"] == "g"
    assert _fetch("SELECT base_unit FROM ingredients WHERE id = $1", bacon_id)[0]["base_unit"] == "g"


def test_an_ingredient_used_by_a_recipe_and_a_freezer_pack_names_both(client, household):
    _, headers = household
    bacon = _ingredient(client, headers, "Bacon")
    frozen = {key: value for key, value in bacon.items() if key != "id"}
    frozen.update(canBeFrozen=True, freezerMode="wholePack", thawDaysAhead=1)
    assert request(client, "PUT", f"/api/v1/ingredients/{bacon['id']}", headers=headers, json=frozen).status_code == 200
    resp = request(client, "POST", "/api/v1/recipes", headers=headers, json=_recipe("Baconwraps", (bacon["id"], 140)))
    assert resp.status_code == 201
    resp = request(
        client, "POST", "/api/v1/freezer-packs", headers=headers, json={"ingredientId": bacon["id"], "size": 140}
    )
    assert resp.status_code == 201, resp.text

    resp = request(client, "DELETE", f"/api/v1/ingredients/{bacon['id']}", headers=headers)
    assert resp.status_code == 409
    assert resp.json()["code"] == "inUse"
    assert resp.json()["detail"] == "Ingredient is still used by recipes: Baconwraps; freezer packs: 1."

    resp = request(
        client, "PUT", f"/api/v1/ingredients/{bacon['id']}", headers=headers, json={**frozen, "baseUnit": "pieces"}
    )
    assert resp.status_code == 409
    assert resp.json()["code"] == "unitInUse"
    assert resp.json()["detail"] == (
        "baseUnit can't change while the ingredient is used by recipes: Baconwraps; freezer packs: 1."
    )
