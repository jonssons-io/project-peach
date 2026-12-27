"""The recipe endpoints through the router, with real auth and mocked repositories."""

import uuid
from dataclasses import replace
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock, call

import pytest

from app.generated.models import BaseUnit
from app.repositories.protocols import (
    DuplicateNameError,
    DuplicateTagError,
    IngredientSideFields,
    InUseError,
    LockedRecipe,
    MainSide,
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
BACON_ID = uuid.UUID("2a4c6e8f-1b3d-4f5a-8c7e-9d0f1a2b3c4d")
FAMILY_ID = uuid.UUID("5d8a1f3c-2b7e-4c9a-8e6f-1a2b3c4d5e6f")
PROTEINS = {PORK_ID, BACON_ID}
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
    leftover_friendly=True,
    freezable=False,
    special_tags=("Fest", "Kräftskiva"),
    main_protein_ingredient_id=PORK_ID,
    emoji="🍖",
    favourite=False,
    is_side=False,
    sides=(),
)
STORED = StoredRecipe(**vars(FIELDS), id=RECIPE_ID, protein_ingredient_ids=(PORK_ID,))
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
        is_protein=ingredient_id in PROTEINS,
        protein_family_id=FAMILY_ID if ingredient_id in PROTEINS else None,
    )


@pytest.fixture(autouse=True)
def every_ingredient_exists(mock_ingredient_repository):
    """Every ingredient id is one of the household's, unless a test says otherwise."""
    mock_ingredient_repository.get_locked.side_effect = _ingredient


def _recipe(household_id, recipe_id, *, for_change):
    """Every recipe exists. COLESLAW_ID is a side, and every other recipe is a main."""
    return LockedRecipe(id=recipe_id, name="Recept", is_side=recipe_id == COLESLAW_ID, freezable=False)


@pytest.fixture(autouse=True)
def every_recipe_exists(mock_recipe_repository):
    """Every recipe id is one of the household's (COLESLAW_ID a side, any other a main), unless a test says
    otherwise."""
    mock_recipe_repository.get_locked.side_effect = _recipe


def no_recipe_exists(mock_recipe_repository):
    mock_recipe_repository.get_locked.side_effect = None
    mock_recipe_repository.get_locked.return_value = None


INGREDIENT_SIDE = {"kind": "ingredient", "ingredientId": str(BROCCOLI_ID), "amount": 400}
RECIPE_SIDE = {"kind": "recipe", "recipeId": str(COLESLAW_ID)}
ANSWERED_SIDES = [
    {**INGREDIENT_SIDE, "always": False, "amount": 400.0},
    {**RECIPE_SIDE, "always": False, "servings": None},
]
SIDES = (
    MainSide(IngredientSideFields(ingredient_id=BROCCOLI_ID), amount=Decimal(400)),
    MainSide(RecipeSideFields(recipe_id=COLESLAW_ID)),
)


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
        "leftoverFriendly": True,
        "freezable": False,
        "specialTags": ["Fest", "Kräftskiva"],
        "mainProteinIngredientId": str(PORK_ID),
        "emoji": "🍖",
        "favourite": False,
        "isSide": False,
        "sides": [],
    }
    body.update(changes)
    return body


def stored(proteins: tuple[uuid.UUID, ...] = (PORK_ID,), **fields) -> StoredRecipe:
    return StoredRecipe(**vars(replace(FIELDS, **fields)), id=RECIPE_ID, protein_ingredient_ids=proteins)


def test_list_recipes_returns_the_households_recipes_with_their_lines(
    client, mock_recipe_repository, local_auth_header, local_org_id
):
    mock_recipe_repository.list_for_household.return_value = [STORED]

    resp = client.get("/api/v1/recipes", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == [{"id": str(RECIPE_ID), **recipe_body(), "unused": False}]
    mock_recipe_repository.list_for_household.assert_awaited_once_with(local_org_id)


def test_get_recipe_returns_it(client, mock_recipe_repository, local_auth_header, local_org_id):
    mock_recipe_repository.get.return_value = STORED

    resp = client.get(f"/api/v1/recipes/{RECIPE_ID}", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == {"id": str(RECIPE_ID), **recipe_body(), "unused": False}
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
    assert resp.json() == {"id": str(RECIPE_ID), **recipe_body(), "unused": False}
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


def test_create_recipe_ignores_unknown_fields(client, mock_recipe_repository, local_auth_header, local_org_id):
    mock_recipe_repository.create.return_value = STORED

    resp = client.post("/api/v1/recipes", json=recipe_body(rating=5), headers=local_auth_header)

    assert resp.status_code == 201
    assert "rating" not in resp.json()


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
        ({"cookingMinutes": -1}, "cookingMinutes"),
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
        ({"sides": [{**INGREDIENT_SIDE, "always": "true"}]}, "always"),
        ({"sides": [{**INGREDIENT_SIDE, "always": None}]}, "sides[0].always must be true or false."),
        ({"sides": [{**INGREDIENT_SIDE, "always": True, "amount": 0}]}, "amount"),
        ({"sides": [{**INGREDIENT_SIDE, "always": True, "amount": 100000.5}]}, "amount"),
        ({"sides": [{**RECIPE_SIDE, "always": True, "servings": 0}]}, "servings"),
        ({"sides": [{**RECIPE_SIDE, "always": True, "servings": 21}]}, "servings"),
        ({"sides": [{**RECIPE_SIDE, "always": True, "servings": 2.5}]}, "servings"),
        (
            {"isSide": True, "sides": [INGREDIENT_SIDE]},
            "sides must be empty when isSide is true. A side has no sides of its own.",
        ),
        (
            {"sides": [INGREDIENT_SIDE, RECIPE_SIDE, INGREDIENT_SIDE]},
            "sides[2] is already in the recipe's sides. Each side is listed once.",
        ),
        ({"leftoverFriendly": "yes"}, "leftoverFriendly"),
        ({"leftoverFriendly": None}, "leftoverFriendly"),
        ({"freezable": 1}, "freezable"),
        ({"specialTags": "Fest"}, "specialTags"),
        ({"specialTags": None}, "specialTags"),
        ({"specialTags": ["  "]}, "specialTags"),
        ({"specialTags": ["x" * 31]}, "specialTags"),
        ({"specialTags": [42]}, "specialTags"),
        ({"specialTags": [f"Tagg {i}" for i in range(21)]}, "specialTags"),
        (
            {"specialTags": ["Fest", "Kräftskiva", " fest "]},
            "specialTags[2] is already in the recipe. Each tag is listed once, and case is ignored.",
        ),
        ({"emoji": ""}, "emoji"),
        ({"emoji": "🍖🍗"}, "emoji must be exactly one emoji, or null."),
        ({"emoji": "Fläsk"}, "emoji must be exactly one emoji, or null."),
        ({"emoji": "🇸🇪"}, "emoji must be exactly one emoji, or null."),
        ({"mainProteinIngredientId": "ing-flaskfile"}, "mainProteinIngredientId"),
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
    "field",
    [
        "name",
        "servings",
        "cookingMinutes",
        "lines",
        "instructions",
        "sourceUrl",
        "leftoverFriendly",
        "freezable",
        "specialTags",
        "mainProteinIngredientId",
        "emoji",
        "isSide",
        "sides",
    ],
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


def test_create_recipe_trims_tags_and_emoji(client, mock_recipe_repository, local_auth_header, local_org_id):
    tag = "Midsommar" + "x" * 21
    assert len(tag) == 30
    mock_recipe_repository.create.return_value = stored(special_tags=(tag,))

    resp = client.post(
        "/api/v1/recipes", json=recipe_body(specialTags=[f"  {tag}\t"], emoji=" 🍖 "), headers=local_auth_header
    )

    assert resp.status_code == 201
    mock_recipe_repository.create.assert_awaited_once_with(local_org_id, replace(FIELDS, special_tags=(tag,)))


def test_create_recipe_keeps_tags_as_typed_and_in_order(
    client, mock_recipe_repository, local_auth_header, local_org_id
):
    tags = ("kräftskiva", "Fest", "Fläsk", "Flask")
    mock_recipe_repository.create.return_value = stored(special_tags=tags)

    resp = client.post("/api/v1/recipes", json=recipe_body(specialTags=list(tags)), headers=local_auth_header)

    assert resp.status_code == 201
    assert resp.json()["specialTags"] == list(tags)
    mock_recipe_repository.create.assert_awaited_once_with(local_org_id, replace(FIELDS, special_tags=tags))


def test_create_recipe_without_tags_or_emoji(client, mock_recipe_repository, local_auth_header, local_org_id):
    mock_recipe_repository.create.return_value = stored(special_tags=(), emoji=None)

    resp = client.post("/api/v1/recipes", json=recipe_body(specialTags=[], emoji=None), headers=local_auth_header)

    assert resp.status_code == 201
    assert resp.json()["specialTags"] == []
    assert resp.json()["emoji"] is None
    mock_recipe_repository.create.assert_awaited_once_with(local_org_id, replace(FIELDS, special_tags=(), emoji=None))


def test_create_recipe_with_tags_the_database_finds_equal_is_422(client, mock_recipe_repository, local_auth_header):
    # swedish_ci can find two tags equal that casefold doesn't, such as the same letter composed differently.
    mock_recipe_repository.create.side_effect = DuplicateTagError

    resp = client.post("/api/v1/recipes", json=recipe_body(), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "specialTags has the same tag twice. Each tag is listed once, and case is ignored."


def _bacon_line() -> dict:
    return {"ingredientId": str(BACON_ID), "amount": 140}


def test_create_recipe_with_several_proteins_keeps_the_chosen_main_protein(
    client, mock_recipe_repository, local_auth_header, local_org_id
):
    lines = [*recipe_body()["lines"], _bacon_line()]
    mock_recipe_repository.create.return_value = STORED

    resp = client.post(
        "/api/v1/recipes",
        json=recipe_body(lines=lines, mainProteinIngredientId=str(BACON_ID)),
        headers=local_auth_header,
    )

    assert resp.status_code == 201
    assert mock_recipe_repository.create.await_args.args[1].main_protein_ingredient_id == BACON_ID


def test_create_recipe_with_one_protein_and_no_main_protein_picks_it(
    client, mock_recipe_repository, local_auth_header, local_org_id
):
    mock_recipe_repository.create.return_value = STORED

    resp = client.post("/api/v1/recipes", json=recipe_body(mainProteinIngredientId=None), headers=local_auth_header)

    assert resp.status_code == 201
    assert resp.json()["mainProteinIngredientId"] == str(PORK_ID)
    mock_recipe_repository.create.assert_awaited_once_with(local_org_id, FIELDS)


def test_create_recipe_without_proteins_has_no_main_protein(
    client, mock_recipe_repository, local_auth_header, local_org_id
):
    lines = (RecipeLineFields(ingredient_id=CREAM_ID, amount=Decimal("2.5")),)
    mock_recipe_repository.create.return_value = stored(proteins=(), lines=lines, main_protein_ingredient_id=None)

    resp = client.post(
        "/api/v1/recipes",
        json=recipe_body(lines=[{"ingredientId": str(CREAM_ID), "amount": 2.5}], mainProteinIngredientId=None),
        headers=local_auth_header,
    )

    assert resp.status_code == 201
    assert resp.json()["mainProteinIngredientId"] is None
    mock_recipe_repository.create.assert_awaited_once_with(
        local_org_id, replace(FIELDS, lines=lines, main_protein_ingredient_id=None)
    )


@pytest.mark.parametrize(
    ("lines", "main", "detail"),
    [
        (
            [{"ingredientId": str(CREAM_ID), "amount": 2.5}],
            CREAM_ID,
            "mainProteinIngredientId must be null: none of the recipe's ingredients is a protein.",
        ),
        (
            [{"ingredientId": str(CREAM_ID), "amount": 2.5}],
            PORK_ID,
            "mainProteinIngredientId must be null: none of the recipe's ingredients is a protein.",
        ),
        (
            [{"ingredientId": str(PORK_ID), "amount": 600}, _bacon_line()],
            None,
            "mainProteinIngredientId is required: several of the recipe's ingredients are proteins.",
        ),
        (
            [{"ingredientId": str(PORK_ID), "amount": 600}, {"ingredientId": str(CREAM_ID), "amount": 2.5}],
            CREAM_ID,
            "mainProteinIngredientId must be one of the recipe's ingredients that is a protein.",
        ),
        (
            # A protein, but not one of this recipe's lines.
            [{"ingredientId": str(PORK_ID), "amount": 600}, {"ingredientId": str(CREAM_ID), "amount": 2.5}],
            BACON_ID,
            "mainProteinIngredientId must be one of the recipe's ingredients that is a protein.",
        ),
    ],
)
def test_create_recipe_with_a_wrong_main_protein_is_422(
    client, mock_recipe_repository, local_auth_header, lines, main, detail
):
    body = recipe_body(lines=lines, mainProteinIngredientId=None if main is None else str(main))

    resp = client.post("/api/v1/recipes", json=body, headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == detail
    mock_recipe_repository.create.assert_not_awaited()


@pytest.mark.parametrize(
    ("chosen", "proteins", "answered"),
    [
        # The household's choice, while it is still a protein line.
        (BACON_ID, (PORK_ID, BACON_ID), BACON_ID),
        # The chosen ingredient was made a non-protein: the only protein line left.
        (BACON_ID, (PORK_ID,), PORK_ID),
        # ... or the first protein line, when several are left.
        (CREAM_ID, (BACON_ID, PORK_ID), BACON_ID),
        # Saved without proteins, and two lines have been marked as proteins since.
        (None, (PORK_ID, BACON_ID), PORK_ID),
        # No line is a protein any longer.
        (PORK_ID, (), None),
    ],
)
def test_get_recipe_works_out_the_main_protein_from_the_ingredients_now(
    client, mock_recipe_repository, local_auth_header, chosen, proteins, answered
):
    mock_recipe_repository.get.return_value = stored(proteins=proteins, main_protein_ingredient_id=chosen)

    resp = client.get(f"/api/v1/recipes/{RECIPE_ID}", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json()["mainProteinIngredientId"] == (None if answered is None else str(answered))


def test_update_recipe_replaces_it(client, mock_recipe_repository, local_auth_header, local_org_id, calendar_sync):
    lines = (RecipeLineFields(ingredient_id=OTHER_ID, amount=Decimal("8")),)
    mock_recipe_repository.update.return_value = stored(proteins=(), lines=lines, main_protein_ingredient_id=None)

    resp = client.put(
        f"/api/v1/recipes/{RECIPE_ID}",
        json=recipe_body(lines=[{"ingredientId": str(OTHER_ID), "amount": 8}], mainProteinIngredientId=None),
        headers=local_auth_header,
    )

    assert resp.status_code == 200
    assert resp.json()["lines"] == [{"ingredientId": str(OTHER_ID), "amount": 8}]
    mock_recipe_repository.update.assert_awaited_once_with(
        local_org_id, RECIPE_ID, replace(FIELDS, lines=lines, main_protein_ingredient_id=None)
    )
    calendar_sync.wake.assert_called_once_with(local_org_id)  # its name and emoji are in calendar entries


def test_update_recipe_with_tags_the_database_finds_equal_is_422(client, mock_recipe_repository, local_auth_header):
    mock_recipe_repository.update.side_effect = DuplicateTagError

    resp = client.put(f"/api/v1/recipes/{RECIPE_ID}", json=recipe_body(), headers=local_auth_header)

    assert resp.status_code == 422


def test_update_unknown_recipe_is_404(client, mock_recipe_repository, local_auth_header):
    no_recipe_exists(mock_recipe_repository)

    resp = client.put(f"/api/v1/recipes/{RECIPE_ID}", json=recipe_body(), headers=local_auth_header)

    assert resp.status_code == 404
    assert resp.json()["detail"] == "Recipe not found."


def test_update_recipe_to_a_taken_name_is_409(client, mock_recipe_repository, local_auth_header):
    mock_recipe_repository.update.side_effect = DuplicateNameError

    resp = client.put(f"/api/v1/recipes/{RECIPE_ID}", json=recipe_body(), headers=local_auth_header)

    assert resp.status_code == 409
    assert resp.json()["code"] == "duplicateName"


def test_update_recipe_with_a_repeated_ingredient_is_422(client, mock_recipe_repository, local_auth_header):
    line = {"ingredientId": str(PORK_ID), "amount": 600}

    resp = client.put(f"/api/v1/recipes/{RECIPE_ID}", json=recipe_body(lines=[line, line]), headers=local_auth_header)

    assert resp.status_code == 422
    mock_recipe_repository.update.assert_not_awaited()


def test_delete_recipe_is_204(client, mock_recipe_repository, local_auth_header, local_org_id, calendar_sync):
    mock_recipe_repository.delete.return_value = True

    resp = client.delete(f"/api/v1/recipes/{RECIPE_ID}", headers=local_auth_header)

    assert resp.status_code == 204
    assert resp.content == b""
    mock_recipe_repository.delete.assert_awaited_once_with(local_org_id, RECIPE_ID)
    calendar_sync.wake.assert_called_once_with(local_org_id)


def test_delete_recipe_locks_it_checks_its_meals_then_releases_its_plan_days_from_today(
    client, mock_recipe_repository, mock_freezer_meal_repository, mock_plan_repository, local_auth_header, local_org_id
):
    calls = MagicMock()
    calls.attach_mock(mock_recipe_repository.get_locked, "get_locked")
    calls.attach_mock(mock_freezer_meal_repository.count_for_recipe, "count_for_recipe")
    calls.attach_mock(mock_plan_repository.release_recipe, "release_recipe")
    calls.attach_mock(mock_recipe_repository.delete, "delete")
    mock_recipe_repository.delete.return_value = True

    resp = client.delete(f"/api/v1/recipes/{RECIPE_ID}", headers=local_auth_header)

    assert resp.status_code == 204
    assert calls.mock_calls == [
        call.get_locked(local_org_id, RECIPE_ID, for_change=True),
        call.count_for_recipe(local_org_id, RECIPE_ID),
        call.release_recipe(local_org_id, RECIPE_ID, date(2026, 12, 14)),
        call.delete(local_org_id, RECIPE_ID),
    ]


def test_delete_unknown_recipe_is_404(client, mock_recipe_repository, mock_plan_repository, local_auth_header):
    no_recipe_exists(mock_recipe_repository)

    resp = client.delete(f"/api/v1/recipes/{RECIPE_ID}", headers=local_auth_header)

    assert resp.status_code == 404
    assert resp.headers["content-type"] == "application/problem+json"
    mock_plan_repository.release_recipe.assert_not_awaited()
    mock_recipe_repository.delete.assert_not_awaited()


def test_create_main_with_sides_locks_each_side_and_stores_them_in_order(
    client, mock_recipe_repository, mock_ingredient_repository, local_auth_header, local_org_id
):
    mock_recipe_repository.create.return_value = stored(sides=SIDES)

    resp = client.post(
        "/api/v1/recipes", json=recipe_body(sides=[INGREDIENT_SIDE, RECIPE_SIDE]), headers=local_auth_header
    )

    assert resp.status_code == 201
    assert resp.json()["sides"] == ANSWERED_SIDES
    # The side ingredient is locked FOR SHARE so it can't be deleted, and the side recipe so it stays a side.
    assert call(local_org_id, BROCCOLI_ID, for_change=False) in mock_ingredient_repository.get_locked.await_args_list
    mock_recipe_repository.get_locked.assert_awaited_once_with(local_org_id, COLESLAW_ID, for_change=False)
    mock_recipe_repository.create.assert_awaited_once_with(local_org_id, replace(FIELDS, sides=SIDES))


def test_a_sides_always_servings_and_amount_are_stored(client, mock_recipe_repository, local_auth_header, local_org_id):
    fields = (
        MainSide(IngredientSideFields(ingredient_id=BROCCOLI_ID), always=True, amount=Decimal("2.5")),
        MainSide(RecipeSideFields(recipe_id=COLESLAW_ID), servings=5),
    )
    mock_recipe_repository.create.return_value = stored(sides=fields)
    sides = [{**INGREDIENT_SIDE, "always": True, "amount": 2.5}, {**RECIPE_SIDE, "always": False, "servings": 5}]

    resp = client.post("/api/v1/recipes", json=recipe_body(sides=sides), headers=local_auth_header)

    assert resp.status_code == 201, resp.text
    assert resp.json()["sides"] == sides
    mock_recipe_repository.create.assert_awaited_once_with(local_org_id, replace(FIELDS, sides=fields))


NO_AMOUNT = {"kind": "ingredient", "ingredientId": str(BROCCOLI_ID)}
STORED_SIDES = (
    MainSide(IngredientSideFields(ingredient_id=BROCCOLI_ID), always=True, amount=Decimal(400)),
    MainSide(RecipeSideFields(recipe_id=COLESLAW_ID), always=True, servings=5),
)


def _put_sides(client, repo, headers, before, sides):
    repo.get.return_value = stored(sides=before)
    repo.update.return_value = stored(sides=before)
    return client.put(f"/api/v1/recipes/{RECIPE_ID}", json=recipe_body(sides=sides), headers=headers)


def _saved_sides(repo):
    return repo.update.await_args.args[2].sides


@pytest.mark.parametrize(
    "sides",
    [
        [NO_AMOUNT, RECIPE_SIDE],
        # Whatever else an old-form side holds is ignored.
        [{**NO_AMOUNT, "amount": 7}, {**RECIPE_SIDE, "servings": 1}],
        # The recipe read and sent back as it was.
        [{**NO_AMOUNT, "always": True, "amount": 400}, {**RECIPE_SIDE, "always": True, "servings": 5}],
    ],
)
def test_a_save_from_a_client_that_doesnt_know_the_new_fields_keeps_them(
    client, mock_recipe_repository, local_auth_header, sides
):
    resp = _put_sides(client, mock_recipe_repository, local_auth_header, STORED_SIDES, sides)

    assert resp.status_code == 200, resp.text
    assert _saved_sides(mock_recipe_repository) == STORED_SIDES


def test_a_new_side_recipe_in_the_old_form_is_varied_at_the_mains_servings(
    client, mock_recipe_repository, local_auth_header
):
    resp = _put_sides(client, mock_recipe_repository, local_auth_header, STORED_SIDES[:1], [NO_AMOUNT, RECIPE_SIDE])

    assert resp.status_code == 200, resp.text
    assert _saved_sides(mock_recipe_repository) == (
        STORED_SIDES[0],
        MainSide(RecipeSideFields(recipe_id=COLESLAW_ID)),
    )


@pytest.mark.parametrize("side", [NO_AMOUNT, {**NO_AMOUNT, "always": True, "amount": None}])
def test_a_plain_side_stored_without_an_amount_may_stay_without_one(
    client, mock_recipe_repository, local_auth_header, side
):
    before = (MainSide(IngredientSideFields(ingredient_id=BROCCOLI_ID)),)

    resp = _put_sides(client, mock_recipe_repository, local_auth_header, before, [side])

    assert resp.status_code == 200, resp.text
    assert _saved_sides(mock_recipe_repository) == (replace(before[0], always=side.get("always", False)),)


@pytest.mark.parametrize(
    ("before", "side"),
    [
        ((), {**NO_AMOUNT, "always": False}),
        ((), {**NO_AMOUNT, "always": False, "amount": None}),
        (STORED_SIDES[:1], {**NO_AMOUNT, "always": True}),
        (STORED_SIDES[:1], {**NO_AMOUNT, "always": True, "amount": None}),
    ],
)
def test_a_plain_side_that_is_new_or_had_an_amount_needs_one(
    client, mock_recipe_repository, local_auth_header, before, side
):
    resp = _put_sides(client, mock_recipe_repository, local_auth_header, before, [side])

    assert resp.status_code == 422
    assert resp.json()["detail"] == (
        "sides[0].amount is required: how much of the ingredient goes with the recipe's servings."
    )
    mock_recipe_repository.update.assert_not_awaited()


@pytest.mark.parametrize("sent", [{}, {"amount": None}, {"amount": 400}])
def test_a_new_plain_side_in_the_old_form_may_lack_an_amount(
    client, mock_recipe_repository, local_auth_header, local_org_id, sent
):
    amount = Decimal(400) if sent.get("amount") else None
    fields = (MainSide(IngredientSideFields(ingredient_id=BROCCOLI_ID), amount=amount),)
    mock_recipe_repository.create.return_value = stored(sides=fields)

    resp = client.post("/api/v1/recipes", json=recipe_body(sides=[NO_AMOUNT | sent]), headers=local_auth_header)

    assert resp.status_code == 201, resp.text
    mock_recipe_repository.create.assert_awaited_once_with(local_org_id, replace(FIELDS, sides=fields))


def test_a_new_recipe_needs_an_amount_for_a_plain_side(client, mock_recipe_repository, local_auth_header):
    resp = client.post(
        "/api/v1/recipes", json=recipe_body(sides=[{**NO_AMOUNT, "always": True}]), headers=local_auth_header
    )

    assert resp.status_code == 422
    mock_recipe_repository.create.assert_not_awaited()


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
    no_recipe_exists(mock_recipe_repository)

    resp = client.post("/api/v1/recipes", json=recipe_body(sides=[RECIPE_SIDE]), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "sides[0].recipeId is not one of the household's recipes."
    mock_recipe_repository.create.assert_not_awaited()


def test_create_recipe_with_a_main_as_a_side_is_422(client, mock_recipe_repository, local_auth_header):
    side = {"kind": "recipe", "recipeId": str(MAIN_ID)}

    resp = client.post("/api/v1/recipes", json=recipe_body(sides=[RECIPE_SIDE, side]), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == (
        "sides[1].recipeId is a main, not a side. Only a recipe with isSide true can be a side."
    )
    mock_recipe_repository.create.assert_not_awaited()


def test_create_recipe_whose_side_is_gone_meanwhile_is_422(client, mock_recipe_repository, local_auth_header):
    mock_recipe_repository.create.side_effect = UnknownSideError

    resp = client.post("/api/v1/recipes", json=recipe_body(sides=[RECIPE_SIDE]), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "A side is no longer one of the household's ingredients or side recipes."


def test_update_recipe_locks_it_for_change_before_its_sides(
    client, mock_recipe_repository, local_auth_header, local_org_id
):
    mock_recipe_repository.update.return_value = stored(sides=SIDES)

    resp = client.put(
        f"/api/v1/recipes/{RECIPE_ID}",
        json=recipe_body(sides=[INGREDIENT_SIDE, RECIPE_SIDE]),
        headers=local_auth_header,
    )

    assert resp.status_code == 200
    assert resp.json()["sides"] == ANSWERED_SIDES
    assert mock_recipe_repository.get_locked.await_args_list == [
        call(local_org_id, RECIPE_ID, for_change=True),
        call(local_org_id, COLESLAW_ID, for_change=False),
    ]
    mock_recipe_repository.update.assert_awaited_once_with(local_org_id, RECIPE_ID, replace(FIELDS, sides=SIDES))


def test_update_recipe_into_a_side_needs_no_sides_in_the_body(
    client, mock_recipe_repository, local_auth_header, local_org_id
):
    mock_recipe_repository.update.return_value = stored(is_side=True)

    resp = client.put(f"/api/v1/recipes/{RECIPE_ID}", json=recipe_body(isSide=True), headers=local_auth_header)

    assert resp.status_code == 200
    mock_recipe_repository.update.assert_awaited_once_with(local_org_id, RECIPE_ID, replace(FIELDS, is_side=True))


def test_update_recipe_that_lists_itself_as_a_side_is_422(client, mock_recipe_repository, local_auth_header):
    side = {"kind": "recipe", "recipeId": str(RECIPE_ID)}

    resp = client.put(f"/api/v1/recipes/{RECIPE_ID}", json=recipe_body(sides=[side]), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "sides[0].recipeId is the recipe itself. A recipe can't be its own side."
    mock_recipe_repository.update.assert_not_awaited()


def test_update_recipe_whose_side_is_gone_meanwhile_is_422(client, mock_recipe_repository, local_auth_header):
    mock_recipe_repository.update.side_effect = UnknownSideError

    resp = client.put(f"/api/v1/recipes/{RECIPE_ID}", json=recipe_body(sides=[RECIPE_SIDE]), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "A side is no longer one of the household's ingredients or side recipes."


def test_delete_recipe_with_ready_made_meals_is_409_naming_them_and_leaves_the_plan_days(
    client, mock_recipe_repository, mock_freezer_meal_repository, mock_plan_repository, local_auth_header, local_org_id
):
    mock_freezer_meal_repository.count_for_recipe.return_value = 3

    resp = client.delete(f"/api/v1/recipes/{RECIPE_ID}", headers=local_auth_header)

    assert resp.status_code == 409
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["detail"] == "Recipe is still used by ready-made meals in the freezer: 3."
    assert resp.json()["code"] == "inUse"
    mock_freezer_meal_repository.count_for_recipe.assert_awaited_with(local_org_id, RECIPE_ID)
    mock_plan_repository.release_recipe.assert_not_awaited()
    mock_recipe_repository.delete.assert_not_awaited()


def test_delete_recipe_in_use_by_something_else_is_still_409(client, mock_recipe_repository, local_auth_header):
    # The foreign key decides it. If the meals are gone by the time they are counted, the answer stays 409, and the
    # request's transaction is rolled back, plan days included.
    mock_recipe_repository.delete.side_effect = InUseError

    resp = client.delete(f"/api/v1/recipes/{RECIPE_ID}", headers=local_auth_header)

    assert resp.status_code == 409
    assert resp.json()["detail"] == "Recipe is still used by something in the household."
    assert resp.json()["code"] == "inUse"


def test_parse_lines_needs_a_token(client):
    assert client.post("/api/v1/recipes/parse-lines", json={"text": "salt"}).status_code == 401


def test_parse_lines_answers_a_bare_array_of_drafts_in_order(client, mock_ingredient_repository, local_auth_header):
    ingredient = _ingredient("household_1", uuid.uuid4(), for_change=False)  # grams, named "Ingrediens"
    mock_ingredient_repository.list_for_household.return_value = [ingredient]

    resp = client.post(
        "/api/v1/recipes/parse-lines",
        json={"text": "  500 g ingrediens \n\n Sås:\nsalt "},
        headers=local_auth_header,
    )

    assert resp.status_code == 200
    lines = resp.json()
    assert [line["text"] for line in lines] == ["500 g ingrediens", "Sås", "salt"]
    assert [line["heading"] for line in lines] == [False, True, False]
    assert lines[0]["ingredientId"] == str(ingredient.id) and lines[0]["amount"] == 500
    assert lines[0]["flagged"] is False and lines[2]["flagged"] is True


@pytest.mark.parametrize("text", ["", "  \n \n", "\n".join(["salt"] * 101), "x" * 20001])
def test_parse_lines_with_no_line_or_too_many_is_422_without_a_code(client, local_auth_header, text):
    resp = client.post("/api/v1/recipes/parse-lines", json={"text": text}, headers=local_auth_header)

    assert resp.status_code == 422
    assert "code" not in resp.json()


def test_parse_lines_without_text_is_422(client, local_auth_header):
    assert client.post("/api/v1/recipes/parse-lines", json={}, headers=local_auth_header).status_code == 422


@pytest.mark.parametrize("favourite", [True, False])
def test_favourite_is_saved_and_answered(client, mock_recipe_repository, local_auth_header, favourite):
    mock_recipe_repository.create.return_value = stored(favourite=favourite)
    mock_recipe_repository.update.return_value = stored(favourite=favourite)
    # What is saved now is the opposite.
    mock_recipe_repository.get_locked.side_effect = lambda household_id, recipe_id, for_change: LockedRecipe(
        id=recipe_id, name="Recept", is_side=False, freezable=False, favourite=not favourite
    )
    body = recipe_body(favourite=favourite)

    created = client.post("/api/v1/recipes", json=body, headers=local_auth_header)
    updated = client.put(f"/api/v1/recipes/{RECIPE_ID}", json=body, headers=local_auth_header)

    assert (created.status_code, created.json()["favourite"]) == (201, favourite)
    assert (updated.status_code, updated.json()["favourite"]) == (200, favourite)
    assert mock_recipe_repository.create.await_args.args[1].favourite is favourite
    assert mock_recipe_repository.update.await_args.args[2].favourite is favourite


@pytest.mark.parametrize("sent", [{}, {"favourite": None}])
@pytest.mark.parametrize("saved", [True, False])
def test_favourite_left_out_is_false_on_create_and_kept_on_update(
    client, mock_recipe_repository, local_auth_header, saved, sent
):
    """An app from before favourites doesn't send it, and must still be able to save a recipe (#328)."""
    mock_recipe_repository.create.return_value = STORED
    mock_recipe_repository.update.return_value = stored(favourite=saved)
    mock_recipe_repository.get_locked.side_effect = lambda household_id, recipe_id, for_change: LockedRecipe(
        id=recipe_id, name="Recept", is_side=False, freezable=False, favourite=saved
    )
    body = recipe_body()
    del body["favourite"]

    created = client.post("/api/v1/recipes", json=body | sent, headers=local_auth_header)
    updated = client.put(f"/api/v1/recipes/{RECIPE_ID}", json=body | sent, headers=local_auth_header)

    assert (created.status_code, updated.status_code) == (201, 200)
    assert mock_recipe_repository.create.await_args.args[1].favourite is False
    assert mock_recipe_repository.update.await_args.args[2].favourite is saved


@pytest.mark.parametrize("value", ["true", 1])
def test_favourite_that_is_no_boolean_is_422(client, mock_recipe_repository, local_auth_header, value):
    resp = client.post("/api/v1/recipes", json=recipe_body(favourite=value), headers=local_auth_header)

    assert resp.status_code == 422
    mock_recipe_repository.create.assert_not_awaited()


def test_a_save_from_todays_app_keeps_both_the_favourite_and_what_is_stored_of_the_sides(
    client, mock_recipe_repository, local_auth_header
):
    mock_recipe_repository.get_locked.side_effect = lambda household_id, recipe_id, for_change: LockedRecipe(
        id=recipe_id, name="Recept", is_side=recipe_id == COLESLAW_ID, freezable=False, favourite=True
    )
    mock_recipe_repository.get.return_value = stored(favourite=True, sides=STORED_SIDES)
    mock_recipe_repository.update.return_value = stored(favourite=True, sides=STORED_SIDES)
    body = recipe_body(sides=[NO_AMOUNT, RECIPE_SIDE])
    del body["favourite"]

    resp = client.put(f"/api/v1/recipes/{RECIPE_ID}", json=body, headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    saved = mock_recipe_repository.update.await_args.args[2]
    assert (saved.favourite, saved.sides) == (True, STORED_SIDES)
