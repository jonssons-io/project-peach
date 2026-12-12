"""The recipe endpoints through the router, with real auth and mocked repositories."""

import uuid
from dataclasses import replace
from decimal import Decimal
from unittest.mock import call

import pytest

from app.generated.models import BaseUnit
from app.repositories.protocols import (
    DuplicateNameError,
    IngredientSideFields,
    LockedRecipe,
    RecipeFields,
    RecipeLineFields,
    RecipeSideFields,
    StoredIngredient,
    StoredRecipe,
    UnknownIngredientError,
    UnknownSideError,
)

RECIPE_ID = uuid.UUID("5d8a1f3e-2c4b-4e6a-9f7d-1b3c5e7a9d2f")
PORK_ID = uuid.UUID("9b2e4d1c-7a3f-4e8b-b5c6-0d1f2a3b4c5d")
CREAM_ID = uuid.UUID("1c3e5a7b-9d2f-4b6a-8c0e-2f4a6b8c0d1e")
OTHER_ID = uuid.UUID("7e9a1b3c-5d7f-4a2b-9c4d-6e8f0a2b4c6d")
BROCCOLI_ID = uuid.UUID("3a5c7e9b-1d3f-4a6c-8e0b-2d4f6a8c0e1b")
COLESLAW_ID = uuid.UUID("8f0b2d4e-6a8c-4e1f-a3b5-7c9d1e3f5a7b")
MAIN_ID = uuid.UUID("2b4d6f8a-0c2e-4f5b-9d7a-1e3c5b7d9f0a")

FIELDS = RecipeFields(
    name="Fläskfilé med gräddsås",
    servings=4,
    cooking_minutes=40,
    lines=(
        RecipeLineFields(ingredient_id=PORK_ID, amount=Decimal("600")),
        RecipeLineFields(ingredient_id=CREAM_ID, amount=Decimal("2.5")),
    ),
    instructions="Bryn fläskfilén.\nKoka såsen.",
    source_url="https://www.example.com/recept/flaskfile",
    is_side=False,
    sides=(),
)
STORED = StoredRecipe(**vars(FIELDS), id=RECIPE_ID)
LONG_NAME = "Köttfärssås " + "x" * 88


def _ingredient(household_id, ingredient_id, *, for_change):
    return StoredIngredient(
        id=ingredient_id,
        name="Ingrediens",
        store_category_id=uuid.uuid4(),
        base_unit=BaseUnit.G,
        fresh=True,
        can_be_frozen=False,
        freezer_mode=None,
        thaw_days_ahead=None,
        is_protein=False,
        protein_family_id=None,
    )


@pytest.fixture(autouse=True)
def every_ingredient_exists(mock_ingredient_repository):
    """Every ingredient id is one of the household's, unless a test says otherwise."""
    mock_ingredient_repository.get_locked.side_effect = _ingredient


@pytest.fixture
def every_recipe_exists(mock_recipe_repository):
    """Every recipe id is one of the household's: COLESLAW_ID a side, any other a main."""
    mock_recipe_repository.get_locked.side_effect = _recipe


def recipe_body(**changes) -> dict:
    body = {
        "name": "Fläskfilé med gräddsås",
        "servings": 4,
        "cookingMinutes": 40,
        "lines": [
            {"ingredientId": str(PORK_ID), "amount": 600},
            {"ingredientId": str(CREAM_ID), "amount": 2.5},
        ],
        "instructions": "Bryn fläskfilén.\nKoka såsen.",
        "sourceUrl": "https://www.example.com/recept/flaskfile",
        "isSide": False,
        "sides": [],
    }
    body.update(changes)
    return body


INGREDIENT_SIDE = {"kind": "ingredient", "ingredientId": str(BROCCOLI_ID)}
RECIPE_SIDE = {"kind": "recipe", "recipeId": str(COLESLAW_ID)}
SIDES = (IngredientSideFields(ingredient_id=BROCCOLI_ID), RecipeSideFields(recipe_id=COLESLAW_ID))


def _recipe(household_id, recipe_id, *, for_change):
    """Every recipe exists. COLESLAW_ID is a side, and every other recipe is a main."""
    return LockedRecipe(id=recipe_id, is_side=recipe_id == COLESLAW_ID)


def stored(**fields) -> StoredRecipe:
    return StoredRecipe(**vars(replace(FIELDS, **fields)), id=RECIPE_ID)


def test_list_recipes_returns_the_households_recipes_with_their_lines(
    client, mock_recipe_repository, local_auth_header, local_org_id
):
    mock_recipe_repository.list_for_household.return_value = [STORED]

    resp = client.get("/api/v1/recipes", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == [{"id": str(RECIPE_ID), **recipe_body()}]
    mock_recipe_repository.list_for_household.assert_awaited_once_with(local_org_id)


def test_get_recipe_returns_it(client, mock_recipe_repository, local_auth_header, local_org_id):
    mock_recipe_repository.get.return_value = STORED

    resp = client.get(f"/api/v1/recipes/{RECIPE_ID}", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == {"id": str(RECIPE_ID), **recipe_body()}
    mock_recipe_repository.get.assert_awaited_once_with(local_org_id, RECIPE_ID)


def test_get_unknown_recipe_is_404(client, local_auth_header):
    resp = client.get(f"/api/v1/recipes/{RECIPE_ID}", headers=local_auth_header)

    assert resp.status_code == 404
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["detail"] == "Recipe not found."


def test_get_recipe_with_an_id_that_is_not_a_uuid_is_422(client, mock_recipe_repository, local_auth_header):
    resp = client.get("/api/v1/recipes/rec-flaskfile", headers=local_auth_header)

    assert resp.status_code == 422
    mock_recipe_repository.get.assert_not_awaited()


def test_create_recipe_stores_it_for_the_household(
    client, mock_recipe_repository, mock_ingredient_repository, local_auth_header, local_org_id
):
    mock_recipe_repository.create.return_value = STORED

    resp = client.post("/api/v1/recipes", json=recipe_body(name="  Fläskfilé med gräddsås "), headers=local_auth_header)

    assert resp.status_code == 201
    assert resp.json() == {"id": str(RECIPE_ID), **recipe_body()}
    # Each line's ingredient is locked FOR SHARE, so its base unit can't change before the recipe is saved.
    assert mock_ingredient_repository.get_locked.await_args_list == [
        call(local_org_id, PORK_ID, for_change=False),
        call(local_org_id, CREAM_ID, for_change=False),
    ]
    mock_recipe_repository.create.assert_awaited_once_with(local_org_id, FIELDS)


def test_create_recipe_keeps_the_decimal_it_was_sent(client, mock_recipe_repository, local_auth_header, local_org_id):
    lines = (RecipeLineFields(ingredient_id=PORK_ID, amount=Decimal("0.1")),)
    mock_recipe_repository.create.return_value = stored(lines=lines)

    resp = client.post(
        "/api/v1/recipes",
        json=recipe_body(lines=[{"ingredientId": str(PORK_ID), "amount": 0.1}]),
        headers=local_auth_header,
    )

    assert resp.status_code == 201
    assert resp.json()["lines"] == [{"ingredientId": str(PORK_ID), "amount": 0.1}]
    assert mock_recipe_repository.create.await_args.args[1].lines == lines


def test_create_recipe_stores_blank_instructions_and_link_as_null(
    client, mock_recipe_repository, local_auth_header, local_org_id
):
    mock_recipe_repository.create.return_value = stored(instructions=None, source_url=None)

    resp = client.post(
        "/api/v1/recipes", json=recipe_body(instructions=" \n ", sourceUrl="  "), headers=local_auth_header
    )

    assert resp.status_code == 201
    assert resp.json()["instructions"] is None
    assert resp.json()["sourceUrl"] is None
    mock_recipe_repository.create.assert_awaited_once_with(
        local_org_id, replace(FIELDS, instructions=None, source_url=None)
    )


def test_create_recipe_trims_instructions_and_link(client, mock_recipe_repository, local_auth_header, local_org_id):
    mock_recipe_repository.create.return_value = STORED

    resp = client.post(
        "/api/v1/recipes",
        json=recipe_body(
            instructions="\n Bryn fläskfilén.\nKoka såsen.  ", sourceUrl=" https://www.example.com/recept/flaskfile "
        ),
        headers=local_auth_header,
    )

    assert resp.status_code == 201
    mock_recipe_repository.create.assert_awaited_once_with(local_org_id, FIELDS)


def test_create_recipe_ignores_fields_later_tickets_add(
    client, mock_recipe_repository, local_auth_header, local_org_id
):
    # The frontend sends tags and the main protein before #50 adds them. Unknown properties are ignored.
    mock_recipe_repository.create.return_value = STORED

    resp = client.post(
        "/api/v1/recipes",
        json=recipe_body(
            leftoverFriendly=True,
            freezable=False,
            specialTags=["Fest"],
            mainProteinIngredientId=str(PORK_ID),
            emoji="🍖",
        ),
        headers=local_auth_header,
    )

    assert resp.status_code == 201
    assert "specialTags" not in resp.json()
    mock_recipe_repository.create.assert_awaited_once_with(local_org_id, FIELDS)


@pytest.mark.parametrize(
    ("changes", "detail"),
    [
        ({"name": "  "}, "name"),
        ({"name": "x" * 101}, "name"),
        ({"name": 42}, "name"),
        ({"servings": 0}, "servings"),
        ({"servings": 21}, "servings"),
        ({"servings": "4"}, "servings"),
        ({"servings": 4.5}, "servings"),
        ({"cookingMinutes": 0}, "cookingMinutes"),
        ({"cookingMinutes": 601}, "cookingMinutes"),
        ({"cookingMinutes": True}, "cookingMinutes"),
        ({"lines": []}, "lines"),
        ({"lines": [{"ingredientId": str(PORK_ID), "amount": 1}] * 101}, "lines"),
        ({"lines": [{"ingredientId": str(PORK_ID), "amount": 0}]}, "amount"),
        ({"lines": [{"ingredientId": str(PORK_ID), "amount": -1}]}, "amount"),
        ({"lines": [{"ingredientId": str(PORK_ID), "amount": 100000.5}]}, "amount"),
        ({"lines": [{"ingredientId": str(PORK_ID), "amount": "600"}]}, "amount"),
        ({"lines": [{"ingredientId": str(PORK_ID)}]}, "amount"),
        ({"lines": [{"ingredientId": "ing-flaskfile", "amount": 600}]}, "ingredientId"),
        ({"instructions": "x" * 10001}, "instructions"),
        ({"sourceUrl": "x" * 2001}, "sourceUrl"),
        ({"sourceUrl": "www.example.com/recept"}, "sourceUrl must be a full http:// or https:// link."),
        ({"sourceUrl": "ftp://example.com/recept"}, "sourceUrl must be a full http:// or https:// link."),
        ({"sourceUrl": "javascript:alert(1)"}, "sourceUrl must be a full http:// or https:// link."),
        ({"sourceUrl": "https://"}, "sourceUrl must be a full http:// or https:// link."),
        ({"sourceUrl": "https://example.com/två ord"}, "sourceUrl must be a full http:// or https:// link."),
        ({"isSide": "false"}, "isSide"),
        ({"isSide": 0}, "isSide"),
        ({"isSide": None}, "isSide"),
        ({"sides": None}, "sides"),
        ({"sides": [{"kind": "garnish", "ingredientId": str(BROCCOLI_ID)}]}, "sides"),
        ({"sides": [{"ingredientId": str(BROCCOLI_ID)}]}, "sides"),
        ({"sides": [{"kind": "recipe", "ingredientId": str(BROCCOLI_ID)}]}, "recipeId"),
        ({"sides": [{"kind": "ingredient", "ingredientId": "ing-broccoli"}]}, "ingredientId"),
        ({"sides": [{"kind": "ingredient", "ingredientId": str(uuid.uuid4())} for _ in range(51)]}, "sides"),
        (
            {"isSide": True, "sides": [INGREDIENT_SIDE]},
            "sides must be empty when isSide is true. A side has no sides of its own.",
        ),
        (
            {"sides": [INGREDIENT_SIDE, RECIPE_SIDE, INGREDIENT_SIDE]},
            "sides[2] is already in the recipe's sides. Each side is listed once.",
        ),
        (
            {
                "lines": [
                    {"ingredientId": str(PORK_ID), "amount": 600},
                    {"ingredientId": str(PORK_ID), "amount": 100},
                ]
            },
            "lines[1].ingredientId is already in the recipe. Each ingredient is listed once.",
        ),
    ],
)
def test_create_recipe_with_invalid_fields_is_422(client, mock_recipe_repository, local_auth_header, changes, detail):
    resp = client.post("/api/v1/recipes", json=recipe_body(**changes), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.headers["content-type"] == "application/problem+json"
    assert detail in resp.json()["detail"]
    mock_recipe_repository.create.assert_not_awaited()


@pytest.mark.parametrize(
    "field", ["name", "servings", "cookingMinutes", "lines", "instructions", "sourceUrl", "isSide", "sides"]
)
def test_create_recipe_without_a_required_field_is_422(client, mock_recipe_repository, local_auth_header, field):
    body = recipe_body()
    del body[field]

    resp = client.post("/api/v1/recipes", json=body, headers=local_auth_header)

    assert resp.status_code == 422
    assert field in resp.json()["detail"]
    mock_recipe_repository.create.assert_not_awaited()


def test_create_recipe_accepts_a_padded_name_of_100_characters(
    client, mock_recipe_repository, local_auth_header, local_org_id
):
    assert len(LONG_NAME) == 100
    mock_recipe_repository.create.return_value = stored(name=LONG_NAME)

    resp = client.post("/api/v1/recipes", json=recipe_body(name=f" {LONG_NAME}\t"), headers=local_auth_header)

    assert resp.status_code == 201
    mock_recipe_repository.create.assert_awaited_once_with(local_org_id, replace(FIELDS, name=LONG_NAME))


def test_create_recipe_with_an_ingredient_the_household_lacks_is_422(
    client, mock_recipe_repository, mock_ingredient_repository, local_auth_header
):
    mock_ingredient_repository.get_locked.side_effect = lambda household_id, ingredient_id, *, for_change: (
        _ingredient(household_id, ingredient_id, for_change=for_change) if ingredient_id == PORK_ID else None
    )

    resp = client.post("/api/v1/recipes", json=recipe_body(), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "lines[1].ingredientId is not one of the household's ingredients."
    mock_recipe_repository.create.assert_not_awaited()


def test_create_recipe_whose_ingredient_is_deleted_meanwhile_is_422(client, mock_recipe_repository, local_auth_header):
    mock_recipe_repository.create.side_effect = UnknownIngredientError

    resp = client.post("/api/v1/recipes", json=recipe_body(), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "A line's ingredient is no longer one of the household's ingredients."


def test_create_recipe_with_a_taken_name_is_409(client, mock_recipe_repository, local_auth_header):
    mock_recipe_repository.create.side_effect = DuplicateNameError

    resp = client.post("/api/v1/recipes", json=recipe_body(name="köttfärssås"), headers=local_auth_header)

    assert resp.status_code == 409
    assert resp.json()["code"] == "duplicateName"
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["detail"] == "A recipe named köttfärssås already exists."


def test_update_recipe_replaces_it(
    client, mock_recipe_repository, every_recipe_exists, local_auth_header, local_org_id
):
    lines = (RecipeLineFields(ingredient_id=OTHER_ID, amount=Decimal("8")),)
    mock_recipe_repository.update.return_value = stored(lines=lines)

    resp = client.put(
        f"/api/v1/recipes/{RECIPE_ID}",
        json=recipe_body(lines=[{"ingredientId": str(OTHER_ID), "amount": 8}]),
        headers=local_auth_header,
    )

    assert resp.status_code == 200
    assert resp.json()["lines"] == [{"ingredientId": str(OTHER_ID), "amount": 8}]
    mock_recipe_repository.update.assert_awaited_once_with(local_org_id, RECIPE_ID, replace(FIELDS, lines=lines))


def test_update_unknown_recipe_is_404(client, local_auth_header):
    resp = client.put(f"/api/v1/recipes/{RECIPE_ID}", json=recipe_body(), headers=local_auth_header)

    assert resp.status_code == 404
    assert resp.json()["detail"] == "Recipe not found."


def test_update_recipe_to_a_taken_name_is_409(client, mock_recipe_repository, every_recipe_exists, local_auth_header):
    mock_recipe_repository.update.side_effect = DuplicateNameError

    resp = client.put(f"/api/v1/recipes/{RECIPE_ID}", json=recipe_body(), headers=local_auth_header)

    assert resp.status_code == 409
    assert resp.json()["code"] == "duplicateName"


def test_update_recipe_with_a_repeated_ingredient_is_422(client, mock_recipe_repository, local_auth_header):
    line = {"ingredientId": str(PORK_ID), "amount": 600}

    resp = client.put(f"/api/v1/recipes/{RECIPE_ID}", json=recipe_body(lines=[line, line]), headers=local_auth_header)

    assert resp.status_code == 422
    mock_recipe_repository.update.assert_not_awaited()


def test_delete_recipe_is_204(client, mock_recipe_repository, local_auth_header, local_org_id):
    mock_recipe_repository.delete.return_value = True

    resp = client.delete(f"/api/v1/recipes/{RECIPE_ID}", headers=local_auth_header)

    assert resp.status_code == 204
    assert resp.content == b""
    mock_recipe_repository.delete.assert_awaited_once_with(local_org_id, RECIPE_ID)


def test_delete_unknown_recipe_is_404(client, local_auth_header):
    resp = client.delete(f"/api/v1/recipes/{RECIPE_ID}", headers=local_auth_header)

    assert resp.status_code == 404
    assert resp.headers["content-type"] == "application/problem+json"


def test_create_main_with_sides_locks_each_side_and_stores_them_in_order(
    client, mock_recipe_repository, mock_ingredient_repository, every_recipe_exists, local_auth_header, local_org_id
):
    mock_recipe_repository.create.return_value = stored(sides=SIDES)

    resp = client.post(
        "/api/v1/recipes", json=recipe_body(sides=[INGREDIENT_SIDE, RECIPE_SIDE]), headers=local_auth_header
    )

    assert resp.status_code == 201
    assert resp.json()["sides"] == [INGREDIENT_SIDE, RECIPE_SIDE]
    # The side ingredient is locked FOR SHARE so it can't be deleted, and the side recipe so it stays a side.
    assert call(local_org_id, BROCCOLI_ID, for_change=False) in mock_ingredient_repository.get_locked.await_args_list
    mock_recipe_repository.get_locked.assert_awaited_once_with(local_org_id, COLESLAW_ID, for_change=False)
    mock_recipe_repository.create.assert_awaited_once_with(local_org_id, replace(FIELDS, sides=SIDES))


def test_create_side_is_stored_as_a_side(client, mock_recipe_repository, local_auth_header, local_org_id):
    mock_recipe_repository.create.return_value = stored(is_side=True)

    resp = client.post("/api/v1/recipes", json=recipe_body(isSide=True), headers=local_auth_header)

    assert resp.status_code == 201
    assert resp.json()["isSide"] is True
    assert resp.json()["sides"] == []
    mock_recipe_repository.create.assert_awaited_once_with(local_org_id, replace(FIELDS, is_side=True))


def test_create_recipe_with_a_side_ingredient_the_household_lacks_is_422(
    client, mock_recipe_repository, mock_ingredient_repository, local_auth_header
):
    mock_ingredient_repository.get_locked.side_effect = lambda household_id, ingredient_id, *, for_change: (
        None if ingredient_id == BROCCOLI_ID else _ingredient(household_id, ingredient_id, for_change=for_change)
    )

    resp = client.post("/api/v1/recipes", json=recipe_body(sides=[INGREDIENT_SIDE]), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "sides[0].ingredientId is not one of the household's ingredients."
    mock_recipe_repository.create.assert_not_awaited()


def test_create_recipe_with_a_side_recipe_the_household_lacks_is_422(client, mock_recipe_repository, local_auth_header):
    resp = client.post("/api/v1/recipes", json=recipe_body(sides=[RECIPE_SIDE]), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "sides[0].recipeId is not one of the household's recipes."
    mock_recipe_repository.create.assert_not_awaited()


def test_create_recipe_with_a_main_as_a_side_is_422(
    client, mock_recipe_repository, every_recipe_exists, local_auth_header
):
    side = {"kind": "recipe", "recipeId": str(MAIN_ID)}

    resp = client.post("/api/v1/recipes", json=recipe_body(sides=[RECIPE_SIDE, side]), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == (
        "sides[1].recipeId is a main, not a side. Only a recipe with isSide true can be a side."
    )
    mock_recipe_repository.create.assert_not_awaited()


def test_create_recipe_whose_side_is_gone_meanwhile_is_422(
    client, mock_recipe_repository, every_recipe_exists, local_auth_header
):
    mock_recipe_repository.create.side_effect = UnknownSideError

    resp = client.post("/api/v1/recipes", json=recipe_body(sides=[RECIPE_SIDE]), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "A side is no longer one of the household's ingredients or side recipes."


def test_update_recipe_locks_it_for_change_before_its_sides(
    client, mock_recipe_repository, every_recipe_exists, local_auth_header, local_org_id
):
    mock_recipe_repository.update.return_value = stored(sides=SIDES)

    resp = client.put(
        f"/api/v1/recipes/{RECIPE_ID}",
        json=recipe_body(sides=[INGREDIENT_SIDE, RECIPE_SIDE]),
        headers=local_auth_header,
    )

    assert resp.status_code == 200
    assert resp.json()["sides"] == [INGREDIENT_SIDE, RECIPE_SIDE]
    assert mock_recipe_repository.get_locked.await_args_list == [
        call(local_org_id, RECIPE_ID, for_change=True),
        call(local_org_id, COLESLAW_ID, for_change=False),
    ]
    mock_recipe_repository.update.assert_awaited_once_with(local_org_id, RECIPE_ID, replace(FIELDS, sides=SIDES))


def test_update_recipe_into_a_side_needs_no_sides_in_the_body(
    client, mock_recipe_repository, every_recipe_exists, local_auth_header, local_org_id
):
    mock_recipe_repository.update.return_value = stored(is_side=True)

    resp = client.put(f"/api/v1/recipes/{RECIPE_ID}", json=recipe_body(isSide=True), headers=local_auth_header)

    assert resp.status_code == 200
    mock_recipe_repository.update.assert_awaited_once_with(local_org_id, RECIPE_ID, replace(FIELDS, is_side=True))


def test_update_recipe_that_lists_itself_as_a_side_is_422(
    client, mock_recipe_repository, every_recipe_exists, local_auth_header
):
    side = {"kind": "recipe", "recipeId": str(RECIPE_ID)}

    resp = client.put(f"/api/v1/recipes/{RECIPE_ID}", json=recipe_body(sides=[side]), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "sides[0].recipeId is the recipe itself. A recipe can't be its own side."
    mock_recipe_repository.update.assert_not_awaited()


def test_update_recipe_whose_side_is_gone_meanwhile_is_422(
    client, mock_recipe_repository, every_recipe_exists, local_auth_header
):
    mock_recipe_repository.update.side_effect = UnknownSideError

    resp = client.put(f"/api/v1/recipes/{RECIPE_ID}", json=recipe_body(sides=[RECIPE_SIDE]), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "A side is no longer one of the household's ingredients or side recipes."
