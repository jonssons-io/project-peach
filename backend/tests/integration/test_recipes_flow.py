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


def _ingredient(client, headers, name: str, base_unit: str = "g", family_id: str | None = None) -> dict:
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
        "isProtein": family_id is not None,
        "proteinFamilyId": family_id,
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
        "isSide": False,
        "sides": [],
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
                    "INSERT INTO recipe_lines"
                    " (recipe_id, household_id, position, ingredient_id, amount, is_main_protein)"
                    " VALUES ($1, $2, 1, $3, 5, false)",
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
    frozen.update(fresh=False, canBeFrozen=True, freezerMode="wholePack", thawDaysAhead=1)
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


def _family(client, headers, name: str, emoji: str) -> str:
    resp = request(client, "POST", "/api/v1/protein-families", headers=headers, json={"name": name, "emoji": emoji})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _as_input(ingredient: dict, **changes) -> dict:
    body = {key: value for key, value in ingredient.items() if key != "id"}
    body.update(changes)
    return body


def test_tags_emoji_and_flags_are_saved_and_replaced(client, household):
    _, headers = household
    cream = _ingredient(client, headers, "Grädde", "ml")

    created = request(
        client,
        "POST",
        "/api/v1/recipes",
        headers=headers,
        json=_recipe(
            "Kräftor",
            (cream["id"], 200),
            leftoverFriendly=True,
            freezable=True,
            specialTags=[" Kräftskiva ", "fest", "Midsommar"],
            emoji=" 🦞 ",
        ),
    )
    assert created.status_code == 201, created.text
    recipe = created.json()
    assert recipe["specialTags"] == ["Kräftskiva", "fest", "Midsommar"]
    assert recipe["emoji"] == "🦞"
    assert (recipe["leftoverFriendly"], recipe["freezable"]) == (True, True)
    assert request(client, "GET", f"/api/v1/recipes/{recipe['id']}", headers=headers).json() == recipe

    updated = request(
        client,
        "PUT",
        f"/api/v1/recipes/{recipe['id']}",
        headers=headers,
        json=_recipe("Kräftor", (cream["id"], 200), specialTags=["Fest"], emoji=None),
    )
    assert updated.status_code == 200, updated.text
    assert (updated.json()["specialTags"], updated.json()["emoji"]) == (["Fest"], None)
    assert (updated.json()["leftoverFriendly"], updated.json()["freezable"]) == (False, False)
    rows = _fetch("SELECT tag FROM recipe_special_tags WHERE recipe_id = $1 ORDER BY position", uuid.UUID(recipe["id"]))
    assert [row["tag"] for row in rows] == ["Fest"]


@pytest.mark.parametrize(
    "tags",
    [
        ["Fest", "FEST"],
        ["Kräftskiva", "kräftskiva"],
        # Composed and decomposed ä: casefold sees two tags, swedish_ci sees one.
        ["Kr\u00e4ftor", "Kra\u0308ftor"],
    ],
)
def test_the_same_tag_twice_is_422_by_swedish_rules(client, household, tags):
    _, headers = household
    cream = _ingredient(client, headers, "Grädde", "ml")

    resp = request(
        client,
        "POST",
        "/api/v1/recipes",
        headers=headers,
        json=_recipe("Kräftor", (cream["id"], 200), specialTags=tags),
    )

    assert resp.status_code == 422, resp.text
    assert request(client, "GET", "/api/v1/recipes", headers=headers).json() == []


def test_tags_that_differ_by_an_accent_are_two_tags(client, household):
    _, headers = household
    cream = _ingredient(client, headers, "Grädde", "ml")

    resp = request(
        client,
        "POST",
        "/api/v1/recipes",
        headers=headers,
        json=_recipe("Kräftor", (cream["id"], 200), specialTags=["Fläsk", "Flask"]),
    )

    assert resp.status_code == 201, resp.text


def test_the_main_protein_is_chosen_when_saving_and_follows_the_ingredients(client, household):
    _, headers = household
    pork = _family(client, headers, "Fläsk", "🐷")
    bacon = _ingredient(client, headers, "Bacon", family_id=pork)
    tenderloin = _ingredient(client, headers, "Fläskfilé", family_id=pork)
    cream = _ingredient(client, headers, "Grädde", "ml")
    lines = ((tenderloin["id"], 600), (bacon["id"], 140), (cream["id"], 200))

    several_without_main = request(client, "POST", "/api/v1/recipes", headers=headers, json=_recipe("Filé", *lines))
    assert several_without_main.status_code == 422
    assert "mainProteinIngredientId is required" in several_without_main.json()["detail"]
    not_a_protein = request(
        client,
        "POST",
        "/api/v1/recipes",
        headers=headers,
        json=_recipe("Filé", *lines, mainProteinIngredientId=cream["id"]),
    )
    assert not_a_protein.status_code == 422

    created = request(
        client,
        "POST",
        "/api/v1/recipes",
        headers=headers,
        json=_recipe("Filé", *lines, mainProteinIngredientId=bacon["id"]),
    )
    assert created.status_code == 201, created.text
    recipe_id = created.json()["id"]
    assert created.json()["mainProteinIngredientId"] == bacon["id"]
    rows = _fetch(
        "SELECT ingredient_id FROM recipe_lines WHERE recipe_id = $1 AND is_main_protein", uuid.UUID(recipe_id)
    )
    assert [str(row["ingredient_id"]) for row in rows] == [bacon["id"]]

    # Bacon stops being a protein: always allowed, and the first protein line left becomes the main protein.
    resp = request(
        client,
        "PUT",
        f"/api/v1/ingredients/{bacon['id']}",
        headers=headers,
        json=_as_input(bacon, isProtein=False, proteinFamilyId=None),
    )
    assert resp.status_code == 200, resp.text
    read = request(client, "GET", f"/api/v1/recipes/{recipe_id}", headers=headers).json()
    assert read["mainProteinIngredientId"] == tenderloin["id"]
    # What is read can be saved back as it is.
    body = {key: value for key, value in read.items() if key != "id"}
    assert request(client, "PUT", f"/api/v1/recipes/{recipe_id}", headers=headers, json=body).status_code == 200

    # Saving it back stored fläskfilé as the choice, so bacon becoming a protein again doesn't change it.
    resp = request(
        client,
        "PUT",
        f"/api/v1/ingredients/{bacon['id']}",
        headers=headers,
        json=_as_input(bacon, isProtein=True, proteinFamilyId=pork),
    )
    assert resp.status_code == 200, resp.text
    assert (
        request(client, "GET", f"/api/v1/recipes/{recipe_id}", headers=headers).json()["mainProteinIngredientId"]
        == (tenderloin["id"])
    )


def test_the_only_protein_is_the_main_protein_and_a_recipe_without_one_has_none(client, household):
    _, headers = household
    pork = _family(client, headers, "Fläsk", "🐷")
    tenderloin = _ingredient(client, headers, "Fläskfilé", family_id=pork)
    cream = _ingredient(client, headers, "Grädde", "ml")

    one = request(
        client,
        "POST",
        "/api/v1/recipes",
        headers=headers,
        json=_recipe("Filé", (tenderloin["id"], 600), (cream["id"], 200)),
    )
    assert one.status_code == 201, one.text
    assert one.json()["mainProteinIngredientId"] == tenderloin["id"]

    none = request(client, "POST", "/api/v1/recipes", headers=headers, json=_recipe("Sås", (cream["id"], 200)))
    assert none.status_code == 201, none.text
    assert none.json()["mainProteinIngredientId"] is None
    with_main = request(
        client,
        "POST",
        "/api/v1/recipes",
        headers=headers,
        json=_recipe("Sås 2", (cream["id"], 200), mainProteinIngredientId=cream["id"]),
    )
    assert with_main.status_code == 422

    # Marking the cream as a protein later makes it the recipe's main protein, without saving the recipe.
    resp = request(
        client,
        "PUT",
        f"/api/v1/ingredients/{cream['id']}",
        headers=headers,
        json=_as_input(cream, isProtein=True, proteinFamilyId=pork),
    )
    assert resp.status_code == 200, resp.text
    read = request(client, "GET", f"/api/v1/recipes/{none.json()['id']}", headers=headers).json()
    assert read["mainProteinIngredientId"] == cream["id"]


def test_a_main_protein_from_another_household_is_422(client, household, local_jwt_secret):
    _, headers = household
    _, other_headers = _household(local_jwt_secret)
    pork = _family(client, headers, "Fläsk", "🐷")
    tenderloin = _ingredient(client, headers, "Fläskfilé", family_id=pork)
    other_family = _family(client, other_headers, "Fläsk", "🐷")
    other_bacon = _ingredient(client, other_headers, "Bacon", family_id=other_family)

    resp = request(
        client,
        "POST",
        "/api/v1/recipes",
        headers=headers,
        json=_recipe("Filé", (tenderloin["id"], 600), mainProteinIngredientId=other_bacon["id"]),
    )

    assert resp.status_code == 422


# ───────── Preferred sides (#52) ─────────


def _create(client, headers, body: dict) -> dict:
    resp = request(client, "POST", "/api/v1/recipes", headers=headers, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _put(client, headers, recipe: dict, **changes) -> httpx.Response:
    body = {key: value for key, value in recipe.items() if key != "id"}
    body.update(changes)
    return request(client, "PUT", f"/api/v1/recipes/{recipe['id']}", headers=headers, json=body)


def _ingredient_side(ingredient: dict) -> dict:
    return {"kind": "ingredient", "ingredientId": ingredient["id"], "always": False, "amount": 300}


def _recipe_side(recipe: dict) -> dict:
    return {"kind": "recipe", "recipeId": recipe["id"], "always": False}


def _without(side: dict, key: str) -> dict:
    return {name: value for name, value in side.items() if name != key}


def _answered(side: dict) -> dict:
    """A side as the API answers it: a side recipe sent without servings has null, the main's."""
    return side if side["kind"] == "ingredient" else {**side, "servings": None}


def test_a_main_lists_ingredients_and_side_recipes_as_its_sides(client, household):
    _, headers = household
    pork = _ingredient(client, headers, "Fläskfilé")
    broccoli = _ingredient(client, headers, "Broccoli")
    cabbage = _ingredient(client, headers, "Vitkål")
    coleslaw = _create(client, headers, _recipe("Coleslaw", (cabbage["id"], 300), isSide=True))
    assert coleslaw["isSide"] is True
    assert coleslaw["sides"] == []

    sides = [_recipe_side(coleslaw), _ingredient_side(broccoli)]
    main = _create(client, headers, _recipe("Fläskfilé", (pork["id"], 600), sides=sides))

    assert main["isSide"] is False
    assert main["sides"] == [_answered(side) for side in sides]
    assert request(client, "GET", f"/api/v1/recipes/{main['id']}", headers=headers).json() == main
    listed = request(client, "GET", "/api/v1/recipes", headers=headers).json()
    assert [(recipe["name"], recipe["isSide"], recipe["sides"]) for recipe in listed] == [
        ("Coleslaw", True, []),
        ("Fläskfilé", False, main["sides"]),
    ]

    # Update replaces the sides, in the order sent.
    resp = _put(client, headers, main, sides=[_ingredient_side(broccoli)])
    assert resp.status_code == 200, resp.text
    assert resp.json()["sides"] == [_answered(_ingredient_side(broccoli))]
    rows = _fetch("SELECT ingredient_id, side_recipe_id FROM recipe_sides WHERE recipe_id = $1", uuid.UUID(main["id"]))
    assert [(str(row["ingredient_id"]), row["side_recipe_id"]) for row in rows] == [(broccoli["id"], None)]


def test_sides_that_break_the_rules_are_422(client, household, local_jwt_secret):
    _, headers = household
    pork = _ingredient(client, headers, "Fläskfilé")
    broccoli = _ingredient(client, headers, "Broccoli")
    coleslaw = _create(client, headers, _recipe("Coleslaw", (pork["id"], 1), isSide=True))
    main = _create(client, headers, _recipe("Fläskfilé", (pork["id"], 600)))
    _, other_headers = _household(local_jwt_secret)
    other_pork = _ingredient(client, other_headers, "Fläskfilé")
    other_side = _create(client, other_headers, _recipe("Sallad", (other_pork["id"], 1), isSide=True))

    cases = [
        ({"isSide": True, "sides": [_ingredient_side(broccoli)]}, "sides must be empty when isSide is true."),
        (
            {"sides": [_ingredient_side(broccoli), _ingredient_side(broccoli)]},
            "sides[1] is already in the recipe's sides.",
        ),
        ({"sides": [_recipe_side(main)]}, "sides[0].recipeId is a main, not a side."),
        ({"sides": [_recipe_side(other_side)]}, "sides[0].recipeId is not one of the household's recipes."),
        ({"sides": [_ingredient_side(other_pork)]}, "sides[0].ingredientId is not one of the household's ingredients."),
        ({"sides": [_recipe_side({"id": str(uuid.uuid4())})]}, "is not one of the household's recipes."),
        # Whether it is always served, and an ingredient's amount, are required.
        ({"sides": [_recipe_side(coleslaw) | {"always": None}]}, "sides.0.recipe.always"),
        ({"sides": [_without(_recipe_side(coleslaw), "always")]}, "sides.0.recipe.always"),
        ({"sides": [_without(_ingredient_side(broccoli), "always")]}, "sides.0.ingredient.always"),
        ({"sides": [_ingredient_side(broccoli) | {"amount": None}]}, "sides.0.ingredient.amount"),
        ({"sides": [_without(_ingredient_side(broccoli), "amount")]}, "sides.0.ingredient.amount"),
    ]
    for changes, detail in cases:
        resp = request(
            client, "POST", "/api/v1/recipes", headers=headers, json=_recipe("Ny", (pork["id"], 1), **changes)
        )
        assert resp.status_code == 422, changes
        assert detail in resp.json()["detail"], resp.json()

    resp = _put(client, headers, main, sides=[_recipe_side(main)])
    assert resp.status_code == 422
    assert resp.json()["detail"] == "sides[0].recipeId is the recipe itself. A recipe can't be its own side."
    # A side can't list itself either: a side has no sides.
    assert _put(client, headers, coleslaw, sides=[_recipe_side(coleslaw)]).status_code == 422
    assert [recipe["name"] for recipe in request(client, "GET", "/api/v1/recipes", headers=headers).json()] == [
        "Coleslaw",
        "Fläskfilé",
    ]


def test_deleting_a_side_recipe_takes_it_off_every_main(client, household):
    _, headers = household
    pork = _ingredient(client, headers, "Fläskfilé")
    broccoli = _ingredient(client, headers, "Broccoli")
    coleslaw = _create(client, headers, _recipe("Coleslaw", (pork["id"], 1), isSide=True))
    mains = [
        _create(
            client,
            headers,
            _recipe(name, (pork["id"], 600), sides=[_recipe_side(coleslaw), _ingredient_side(broccoli)]),
        )
        for name in ("Fläskfilé", "Revbensspjäll")
    ]

    assert request(client, "DELETE", f"/api/v1/recipes/{coleslaw['id']}", headers=headers).status_code == 204

    for main in mains:
        resp = request(client, "GET", f"/api/v1/recipes/{main['id']}", headers=headers)
        assert resp.json()["sides"] == [_answered(_ingredient_side(broccoli))]
    # Deleting a main deletes its own sides.
    assert request(client, "DELETE", f"/api/v1/recipes/{mains[0]['id']}", headers=headers).status_code == 204
    assert _fetch("SELECT 1 FROM recipe_sides WHERE recipe_id = $1", uuid.UUID(mains[0]["id"])) == []


def test_a_side_changed_into_a_main_leaves_every_main_and_a_main_becomes_a_side_without_sides(client, household):
    _, headers = household
    pork = _ingredient(client, headers, "Fläskfilé")
    broccoli = _ingredient(client, headers, "Broccoli")
    coleslaw = _create(client, headers, _recipe("Coleslaw", (pork["id"], 1), isSide=True))
    main = _create(
        client,
        headers,
        _recipe("Fläskfilé", (pork["id"], 600), sides=[_recipe_side(coleslaw), _ingredient_side(broccoli)]),
    )

    resp = _put(client, headers, coleslaw, isSide=False)
    assert resp.status_code == 200, resp.text
    assert resp.json()["isSide"] is False
    assert request(client, "GET", f"/api/v1/recipes/{main['id']}", headers=headers).json()["sides"] == [
        _answered(_ingredient_side(broccoli))
    ]

    # A main with sides becomes a side only when the same body empties its sides.
    main = request(client, "GET", f"/api/v1/recipes/{main['id']}", headers=headers).json()
    assert _put(client, headers, main, isSide=True).status_code == 422
    resp = _put(client, headers, main, isSide=True, sides=[])
    assert resp.status_code == 200, resp.text
    assert (resp.json()["isSide"], resp.json()["sides"]) == (True, [])
    assert _fetch("SELECT 1 FROM recipe_sides WHERE recipe_id = $1", uuid.UUID(main["id"])) == []


def test_an_ingredient_used_as_a_side_cannot_be_deleted_but_can_change_unit(client, household):
    org_id, headers = household
    pork = _ingredient(client, headers, "Fläskfilé")
    broccoli = _ingredient(client, headers, "Broccoli")
    for name in ("Kycklinggryta", "Fläskfilé"):
        _create(client, headers, _recipe(name, (pork["id"], 600), sides=[_ingredient_side(broccoli)]))

    resp = request(client, "DELETE", f"/api/v1/ingredients/{broccoli['id']}", headers=headers)
    assert resp.status_code == 409
    assert resp.json()["detail"] == "Ingredient is still used by a side of: Fläskfilé, Kycklinggryta."
    assert resp.json()["code"] == "inUse"

    # A side stored before sides had amounts has none, so the unit can change.
    _fetch("UPDATE recipe_sides SET amount = NULL WHERE household_id = $1", org_id)
    body = {key: value for key, value in broccoli.items() if key != "id"}
    resp = request(
        client, "PUT", f"/api/v1/ingredients/{broccoli['id']}", headers=headers, json={**body, "baseUnit": "pieces"}
    )
    assert resp.status_code == 200, resp.text


def test_the_database_holds_the_side_rules_on_its_own(client, household):
    """The foreign keys back the service: no row can make a main a side, a side a main, or a recipe its own side."""
    org_id, headers = household
    pork = _ingredient(client, headers, "Fläskfilé")
    coleslaw = _create(client, headers, _recipe("Coleslaw", (pork["id"], 1), isSide=True))
    main = _create(client, headers, _recipe("Fläskfilé", (pork["id"], 600), sides=[_recipe_side(coleslaw)]))
    other_main = _create(client, headers, _recipe("Gryta", (pork["id"], 600)))
    main_id, coleslaw_id, other_id = (uuid.UUID(recipe["id"]) for recipe in (main, coleslaw, other_main))

    insert_side = "INSERT INTO recipe_sides (recipe_id, household_id, position, side_recipe_id) VALUES ($1, $2, 5, $3)"
    refused = [
        (insert_side, other_id, org_id, main_id),  # a main as a side
        (insert_side, coleslaw_id, org_id, coleslaw_id),  # a side with sides, and its own side
        (insert_side, other_id, org_id, other_id),  # a main as its own side
        ("UPDATE recipes SET is_side = false WHERE id = $1", coleslaw_id),  # a listed side becomes a main
        ("UPDATE recipes SET is_side = true WHERE id = $1", main_id),  # a main with sides becomes a side
    ]
    for query, *args in refused:
        with pytest.raises(asyncpg.ForeignKeyViolationError):
            _fetch(query, *args)
    with pytest.raises(asyncpg.CheckViolationError):
        _fetch(
            "INSERT INTO recipe_sides (recipe_id, household_id, position, ingredient_id, side_recipe_id)"
            " VALUES ($1, $2, 5, $3, $4)",
            other_id,
            org_id,
            uuid.UUID(pork["id"]),
            coleslaw_id,
        )


def test_a_main_save_waits_for_a_side_changing_into_a_main_and_then_refuses_it(client, household):
    """The race the row locks close: a main adds a side recipe while that recipe becomes a main.

    The test plays the side's update itself, in its own transaction: it takes the FOR UPDATE lock RecipeService
    takes and turns the recipe into a main. Meanwhile the API is asked to save a main with it as a side. It must wait
    for the lock, then see a main and answer 422, rather than a 500 from the foreign key.
    """
    _, headers = household
    pork = _ingredient(client, headers, "Fläskfilé")
    coleslaw = _create(client, headers, _recipe("Coleslaw", (pork["id"], 1), isSide=True))
    coleslaw_id = uuid.UUID(coleslaw["id"])

    def save_main() -> httpx.Response:
        body = _recipe("Fläskfilé", (pork["id"], 600), sides=[_recipe_side(coleslaw)])
        with httpx.Client(base_url=base_url(), timeout=30.0) as own:
            return request(own, "POST", "/api/v1/recipes", headers=headers, json=body)

    async def run() -> httpx.Response:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute("SELECT 1 FROM recipes WHERE id = $1 FOR UPDATE", coleslaw_id)
            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = asyncio.wrap_future(pool.submit(save_main))
                await asyncio.sleep(1.0)
                assert not pending.done(), "the main's save didn't wait for the side's lock"
                await connection.execute("UPDATE recipes SET is_side = false WHERE id = $1", coleslaw_id)
                await transaction.commit()
                return await pending
        finally:
            await connection.close()

    resp = asyncio.run(run())
    assert resp.status_code == 422, resp.text
    assert resp.json()["detail"] == (
        "sides[0].recipeId is a main, not a side. Only a recipe with isSide true can be a side."
    )
    assert [recipe["name"] for recipe in request(client, "GET", "/api/v1/recipes", headers=headers).json()] == [
        "Coleslaw"
    ]


def test_a_side_changing_into_a_main_waits_for_a_main_save_in_progress_and_then_leaves_it(client, household):
    """The other order: a main is being saved with the side when the side becomes a main.

    The test plays the main's save: it locks the side FOR SHARE, as RecipeService does, and adds the side row.
    Meanwhile the API is asked to make the side a main. It must wait, then take the new row off the main and answer
    200, rather than a 500 from the foreign key.
    """
    org_id, headers = household
    pork = _ingredient(client, headers, "Fläskfilé")
    coleslaw = _create(client, headers, _recipe("Coleslaw", (pork["id"], 1), isSide=True))
    main = _create(client, headers, _recipe("Fläskfilé", (pork["id"], 600)))
    coleslaw_id = uuid.UUID(coleslaw["id"])

    def make_main() -> httpx.Response:
        with httpx.Client(base_url=base_url(), timeout=30.0) as own:
            return _put(own, headers, coleslaw, isSide=False)

    async def run() -> httpx.Response:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute("SELECT 1 FROM recipes WHERE id = $1 FOR SHARE", coleslaw_id)
            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = asyncio.wrap_future(pool.submit(make_main))
                await asyncio.sleep(1.0)
                assert not pending.done(), "the side's update didn't wait for the main's save"
                await connection.execute(
                    "INSERT INTO recipe_sides (recipe_id, household_id, position, side_recipe_id)"
                    " VALUES ($1, $2, 0, $3)",
                    uuid.UUID(main["id"]),
                    org_id,
                    coleslaw_id,
                )
                await transaction.commit()
                return await pending
        finally:
            await connection.close()

    resp = asyncio.run(run())
    assert resp.status_code == 200, resp.text
    assert resp.json()["isSide"] is False
    assert request(client, "GET", f"/api/v1/recipes/{main['id']}", headers=headers).json()["sides"] == []
