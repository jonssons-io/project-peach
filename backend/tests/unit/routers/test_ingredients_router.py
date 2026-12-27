"""The ingredient endpoints through the router, with real auth and mocked repositories."""

import uuid
from dataclasses import replace

import pytest

from app.generated.models import BaseUnit, FreezerMode
from app.repositories.protocols import (
    DuplicateNameError,
    IngredientFields,
    InUseError,
    StoredIngredient,
    UnknownProteinFamilyError,
)

CATEGORY_ID = uuid.UUID("3f6c2a8e-5b1d-4c7e-9a0f-2d4b6e8c1a35")
INGREDIENT_ID = uuid.UUID("9b2e4d1c-7a3f-4e8b-b5c6-0d1f2a3b4c5d")
FAMILY_ID = uuid.UUID("5d8a1f3c-2b7e-4c9a-8e6f-1a2b3c4d5e6f")

BACON_FIELDS = IngredientFields(
    name="Bacon",
    store_category_id=CATEGORY_ID,
    base_unit=BaseUnit.G,
    fresh=False,
    can_be_frozen=True,
    freezer_mode=FreezerMode.WHOLE_PACK,
    thaw_days_ahead=1,
    is_protein=True,
    protein_family_id=FAMILY_ID,
)
BACON = StoredIngredient(**vars(BACON_FIELDS), id=INGREDIENT_ID)
LONG_NAME = "Fläskfilé " + "x" * 90


# The recipe repository's mock has no recipes, so nothing uses an ingredient (#391).
IN_NO_RECIPE = {"sides": []}


def bacon_body(**changes) -> dict:
    body = {
        "name": "Bacon",
        "storeCategoryId": str(CATEGORY_ID),
        "baseUnit": "g",
        "fresh": False,
        "canBeFrozen": True,
        "freezerMode": "wholePack",
        "thawDaysAhead": 1,
        "isProtein": True,
        "proteinFamilyId": str(FAMILY_ID),
    }
    body.update(changes)
    return body


def test_list_ingredients_returns_the_households_ingredients(
    client, mock_ingredient_repository, local_auth_header, local_org_id
):
    mock_ingredient_repository.list_for_household.return_value = [BACON]

    resp = client.get("/api/v1/ingredients", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == [{"id": str(INGREDIENT_ID), **bacon_body(), "unused": IN_NO_RECIPE}]
    mock_ingredient_repository.list_for_household.assert_awaited_once_with(local_org_id)


def test_create_ingredient_stores_it_for_the_household(
    client, mock_ingredient_repository, mock_store_category_repository, local_auth_header, local_org_id
):
    mock_ingredient_repository.create.return_value = BACON

    resp = client.post("/api/v1/ingredients", json=bacon_body(name=" Bacon  "), headers=local_auth_header)

    assert resp.status_code == 201
    assert resp.json() == {"id": str(INGREDIENT_ID), **bacon_body(), "unused": IN_NO_RECIPE}
    mock_store_category_repository.exists.assert_awaited_once_with(local_org_id, CATEGORY_ID)
    mock_ingredient_repository.create.assert_awaited_once_with(local_org_id, BACON_FIELDS)


def test_create_ingredient_checks_the_protein_family_is_the_households(
    client, mock_ingredient_repository, mock_protein_family_repository, local_auth_header, local_org_id
):
    mock_ingredient_repository.create.return_value = BACON

    resp = client.post("/api/v1/ingredients", json=bacon_body(), headers=local_auth_header)

    assert resp.status_code == 201
    mock_protein_family_repository.exists.assert_awaited_once_with(local_org_id, FAMILY_ID)


def test_create_ingredient_that_is_not_a_protein_has_no_family(
    client, mock_ingredient_repository, mock_protein_family_repository, local_auth_header, local_org_id
):
    fields = replace(BACON_FIELDS, name="Grädde", is_protein=False, protein_family_id=None)
    mock_ingredient_repository.create.return_value = StoredIngredient(**vars(fields), id=INGREDIENT_ID)
    body = bacon_body(name="Grädde", isProtein=False, proteinFamilyId=None)

    resp = client.post("/api/v1/ingredients", json=body, headers=local_auth_header)

    assert resp.status_code == 201
    assert resp.json() == {"id": str(INGREDIENT_ID), **body, "unused": IN_NO_RECIPE}
    mock_ingredient_repository.create.assert_awaited_once_with(local_org_id, fields)
    mock_protein_family_repository.exists.assert_not_awaited()


@pytest.mark.parametrize(
    ("changes", "detail"),
    [
        ({"proteinFamilyId": None}, "proteinFamilyId must be set when isProtein is true."),
        ({"isProtein": False}, "proteinFamilyId must be null when isProtein is false."),
        ({"proteinFamilyId": "fam-flask"}, "proteinFamilyId"),
        ({"isProtein": "true"}, "isProtein"),
        ({"isProtein": 1}, "isProtein"),
    ],
)
def test_create_ingredient_breaking_the_protein_rules_is_422(
    client, mock_ingredient_repository, local_auth_header, changes, detail
):
    resp = client.post("/api/v1/ingredients", json=bacon_body(**changes), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.headers["content-type"] == "application/problem+json"
    assert detail in resp.json()["detail"]
    mock_ingredient_repository.create.assert_not_awaited()


def test_create_ingredient_in_a_protein_family_the_household_lacks_is_422(
    client, mock_ingredient_repository, mock_protein_family_repository, local_auth_header
):
    mock_protein_family_repository.exists.return_value = False

    resp = client.post("/api/v1/ingredients", json=bacon_body(), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "proteinFamilyId is not one of the household's protein families."
    mock_ingredient_repository.create.assert_not_awaited()


@pytest.mark.parametrize("method", ["create", "update"])
def test_saving_into_a_protein_family_deleted_meanwhile_is_422(
    client, mock_ingredient_repository, local_auth_header, method
):
    # The family existed when checked, but was deleted before the save: the foreign key catches it.
    mock_ingredient_repository.get_locked.return_value = BACON
    getattr(mock_ingredient_repository, method).side_effect = UnknownProteinFamilyError

    if method == "create":
        resp = client.post("/api/v1/ingredients", json=bacon_body(), headers=local_auth_header)
    else:
        resp = client.put(f"/api/v1/ingredients/{INGREDIENT_ID}", json=bacon_body(), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "proteinFamilyId is not one of the household's protein families."


@pytest.mark.parametrize(
    ("changes", "fields"),
    [
        # Not freezable: no freezer mode and no thaw days.
        (
            {"canBeFrozen": False, "freezerMode": None, "thawDaysAhead": None},
            {"can_be_frozen": False, "freezer_mode": None, "thaw_days_ahead": None},
        ),
        # Freezable, loose, needs no thawing ahead.
        ({"freezerMode": "loose", "thawDaysAhead": None}, {"freezer_mode": FreezerMode.LOOSE, "thaw_days_ahead": None}),
        # Thawed the morning of the cooking day.
        ({"thawDaysAhead": 0}, {"thaw_days_ahead": 0}),
        ({"thawDaysAhead": 7}, {"thaw_days_ahead": 7}),
        ({"baseUnit": "pieces"}, {"base_unit": BaseUnit.PIECES}),
    ],
)
def test_create_ingredient_accepts_every_valid_freezer_setting(
    client, mock_ingredient_repository, local_auth_header, local_org_id, changes, fields
):
    stored_fields = replace(BACON_FIELDS, **fields)
    mock_ingredient_repository.create.return_value = StoredIngredient(**vars(stored_fields), id=INGREDIENT_ID)

    resp = client.post("/api/v1/ingredients", json=bacon_body(**changes), headers=local_auth_header)

    assert resp.status_code == 201
    assert resp.json() == {"id": str(INGREDIENT_ID), **bacon_body(**changes), "unused": IN_NO_RECIPE}
    mock_ingredient_repository.create.assert_awaited_once_with(local_org_id, stored_fields)


@pytest.mark.parametrize(
    ("changes", "detail"),
    [
        ({"freezerMode": None}, "freezerMode must be set"),
        ({"canBeFrozen": False, "thawDaysAhead": None}, "must be null when canBeFrozen is false"),
        ({"canBeFrozen": False, "freezerMode": None}, "must be null when canBeFrozen is false"),
        ({"thawDaysAhead": 8}, "thawDaysAhead"),
        ({"thawDaysAhead": -1}, "thawDaysAhead"),
        ({"baseUnit": "kg"}, "baseUnit"),
        ({"freezerMode": "whole_pack"}, "freezerMode"),
        ({"name": "  "}, "name"),
        ({"name": "\t\n"}, "name"),
        ({"name": "x" * 101}, "name"),
        ({"storeCategoryId": "cat-chark"}, "storeCategoryId"),
        ({"thawDaysAhead": "2"}, "thawDaysAhead"),
        ({"thawDaysAhead": True}, "thawDaysAhead"),
        ({"fresh": "yes"}, "fresh"),
        ({"fresh": 1}, "fresh"),
        ({"name": 42}, "name"),
    ],
)
def test_create_ingredient_with_invalid_fields_is_422(
    client, mock_ingredient_repository, local_auth_header, changes, detail
):
    resp = client.post("/api/v1/ingredients", json=bacon_body(**changes), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.headers["content-type"] == "application/problem+json"
    assert detail in resp.json()["detail"]
    mock_ingredient_repository.create.assert_not_awaited()


@pytest.mark.parametrize(
    "field", ["freezerMode", "thawDaysAhead", "fresh", "storeCategoryId", "isProtein", "proteinFamilyId"]
)
def test_create_ingredient_without_a_required_field_is_422(
    client, mock_ingredient_repository, local_auth_header, field
):
    body = bacon_body()
    del body[field]

    resp = client.post("/api/v1/ingredients", json=body, headers=local_auth_header)

    assert resp.status_code == 422
    assert field in resp.json()["detail"]


def test_create_ingredient_in_a_store_category_the_household_lacks_is_422(
    client, mock_ingredient_repository, mock_store_category_repository, local_auth_header
):
    mock_store_category_repository.exists.return_value = False

    resp = client.post("/api/v1/ingredients", json=bacon_body(), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "storeCategoryId is not one of the household's store categories."
    mock_ingredient_repository.create.assert_not_awaited()


def test_create_ingredient_with_a_taken_name_is_409(client, mock_ingredient_repository, local_auth_header):
    mock_ingredient_repository.create.side_effect = DuplicateNameError

    resp = client.post("/api/v1/ingredients", json=bacon_body(name="bacon"), headers=local_auth_header)

    assert resp.status_code == 409
    assert resp.json()["code"] == "duplicateName"
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["detail"] == "An ingredient named bacon already exists."


def test_update_ingredient_replaces_it(client, mock_ingredient_repository, local_auth_header, local_org_id):
    mock_ingredient_repository.get_locked.return_value = BACON
    mock_ingredient_repository.update.return_value = BACON

    resp = client.put(f"/api/v1/ingredients/{INGREDIENT_ID}", json=bacon_body(), headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == {"id": str(INGREDIENT_ID), **bacon_body(), "unused": IN_NO_RECIPE}
    mock_ingredient_repository.get_locked.assert_awaited_once_with(local_org_id, INGREDIENT_ID, for_change=True)
    mock_ingredient_repository.update.assert_awaited_once_with(local_org_id, INGREDIENT_ID, BACON_FIELDS)


def test_update_unknown_ingredient_is_404(client, mock_ingredient_repository, local_auth_header):
    resp = client.put(f"/api/v1/ingredients/{INGREDIENT_ID}", json=bacon_body(), headers=local_auth_header)

    assert resp.status_code == 404
    assert resp.json()["detail"] == "Ingredient not found."


def test_update_ingredient_to_a_taken_name_is_409(client, mock_ingredient_repository, local_auth_header):
    mock_ingredient_repository.get_locked.return_value = BACON
    mock_ingredient_repository.update.side_effect = DuplicateNameError

    resp = client.put(f"/api/v1/ingredients/{INGREDIENT_ID}", json=bacon_body(), headers=local_auth_header)

    assert resp.status_code == 409
    assert resp.json()["code"] == "duplicateName"


def test_update_ingredient_breaking_the_protein_rules_is_422(client, mock_ingredient_repository, local_auth_header):
    resp = client.put(
        f"/api/v1/ingredients/{INGREDIENT_ID}", json=bacon_body(proteinFamilyId=None), headers=local_auth_header
    )

    assert resp.status_code == 422
    mock_ingredient_repository.update.assert_not_awaited()


def test_update_ingredient_breaking_the_freezer_rules_is_422(client, mock_ingredient_repository, local_auth_header):
    resp = client.put(
        f"/api/v1/ingredients/{INGREDIENT_ID}", json=bacon_body(canBeFrozen=False), headers=local_auth_header
    )

    assert resp.status_code == 422
    mock_ingredient_repository.update.assert_not_awaited()


def test_delete_ingredient_is_204(client, mock_ingredient_repository, local_auth_header, local_org_id):
    mock_ingredient_repository.delete.return_value = True

    resp = client.delete(f"/api/v1/ingredients/{INGREDIENT_ID}", headers=local_auth_header)

    assert resp.status_code == 204
    assert resp.content == b""
    mock_ingredient_repository.delete.assert_awaited_once_with(local_org_id, INGREDIENT_ID)


def test_delete_ingredient_with_freezer_packs_is_409(
    client, mock_ingredient_repository, mock_freezer_pack_repository, local_auth_header, local_org_id
):
    # The repository's delete hits the packs' foreign key. The count only words the answer.
    mock_ingredient_repository.delete.side_effect = InUseError
    mock_freezer_pack_repository.count_for_ingredient.return_value = 3

    resp = client.delete(f"/api/v1/ingredients/{INGREDIENT_ID}", headers=local_auth_header)

    assert resp.status_code == 409
    assert resp.json()["code"] == "inUse"
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["detail"] == "Ingredient is still used by freezer packs: 3."
    mock_freezer_pack_repository.count_for_ingredient.assert_awaited_once_with(local_org_id, INGREDIENT_ID)


def test_delete_unknown_ingredient_is_404(client, mock_ingredient_repository, local_auth_header):
    resp = client.delete(f"/api/v1/ingredients/{INGREDIENT_ID}", headers=local_auth_header)

    assert resp.status_code == 404
    assert resp.headers["content-type"] == "application/problem+json"


def test_delete_ingredient_with_an_id_that_is_not_a_uuid_is_422(client, mock_ingredient_repository, local_auth_header):
    resp = client.delete("/api/v1/ingredients/ing-bacon", headers=local_auth_header)

    assert resp.status_code == 422
    mock_ingredient_repository.delete.assert_not_awaited()


def test_create_ingredient_trims_a_name_before_checking_its_length(
    client, mock_ingredient_repository, local_auth_header, local_org_id
):
    # The contract trims first: a 100-character name with spaces around it is valid.
    assert len(LONG_NAME) == 100
    fields = replace(BACON_FIELDS, name=LONG_NAME)
    mock_ingredient_repository.create.return_value = StoredIngredient(**vars(fields), id=INGREDIENT_ID)

    resp = client.post("/api/v1/ingredients", json=bacon_body(name=f"  {LONG_NAME}\t"), headers=local_auth_header)

    assert resp.status_code == 201
    assert resp.json()["name"] == LONG_NAME
    mock_ingredient_repository.create.assert_awaited_once_with(local_org_id, fields)


def test_update_ingredient_trims_a_name_before_checking_its_length(
    client, mock_ingredient_repository, local_auth_header, local_org_id
):
    mock_ingredient_repository.get_locked.return_value = BACON
    fields = replace(BACON_FIELDS, name=LONG_NAME)
    mock_ingredient_repository.update.return_value = StoredIngredient(**vars(fields), id=INGREDIENT_ID)

    resp = client.put(
        f"/api/v1/ingredients/{INGREDIENT_ID}", json=bacon_body(name=f" {LONG_NAME} "), headers=local_auth_header
    )

    assert resp.status_code == 200
    mock_ingredient_repository.update.assert_awaited_once_with(local_org_id, INGREDIENT_ID, fields)


NOT_FROZEN = {"canBeFrozen": False, "freezerMode": None, "thawDaysAhead": None}


@pytest.mark.parametrize(
    ("changes", "detail", "code"),
    [
        (NOT_FROZEN, "canBeFrozen can't become false while the ingredient is used by freezer packs: 2.", "frozenInUse"),
        (
            {"baseUnit": "pieces"},
            "baseUnit can't change while the ingredient is used by freezer packs: 2.",
            "unitInUse",
        ),
        # Both at once: the freezer one is reported.
        (
            {**NOT_FROZEN, "baseUnit": "ml"},
            "canBeFrozen can't become false while the ingredient is used by freezer packs: 2.",
            "frozenInUse",
        ),
    ],
)
def test_update_ingredient_that_its_freezer_packs_rule_out_is_409(
    client,
    mock_ingredient_repository,
    mock_freezer_pack_repository,
    local_auth_header,
    local_org_id,
    changes,
    detail,
    code,
):
    mock_ingredient_repository.get_locked.return_value = BACON
    mock_freezer_pack_repository.count_for_ingredient.return_value = 2

    resp = client.put(f"/api/v1/ingredients/{INGREDIENT_ID}", json=bacon_body(**changes), headers=local_auth_header)

    assert resp.status_code == 409
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["detail"] == detail
    assert resp.json()["code"] == code
    mock_ingredient_repository.get_locked.assert_awaited_once_with(local_org_id, INGREDIENT_ID, for_change=True)
    mock_ingredient_repository.update.assert_not_awaited()


@pytest.mark.parametrize("changes", [NOT_FROZEN, {"baseUnit": "pieces"}])
def test_update_ingredient_without_freezer_packs_can_stop_being_freezable_or_change_unit(
    client, mock_ingredient_repository, mock_freezer_pack_repository, local_auth_header, changes
):
    mock_ingredient_repository.get_locked.return_value = BACON
    mock_ingredient_repository.update.return_value = BACON

    resp = client.put(f"/api/v1/ingredients/{INGREDIENT_ID}", json=bacon_body(**changes), headers=local_auth_header)

    assert resp.status_code == 200
    mock_ingredient_repository.update.assert_awaited_once()


def test_update_ingredient_with_freezer_packs_keeps_other_changes_allowed(
    client, mock_ingredient_repository, mock_freezer_pack_repository, local_auth_header
):
    # Still freezable and the same unit: packs don't matter, so they aren't even counted.
    mock_ingredient_repository.get_locked.return_value = BACON
    mock_ingredient_repository.update.return_value = BACON
    mock_freezer_pack_repository.count_for_ingredient.return_value = 2

    resp = client.put(
        f"/api/v1/ingredients/{INGREDIENT_ID}",
        json=bacon_body(name="Rökt bacon", freezerMode="loose", thawDaysAhead=None),
        headers=local_auth_header,
    )

    assert resp.status_code == 200
    mock_freezer_pack_repository.count_for_ingredient.assert_not_awaited()


def test_update_ingredient_base_unit_is_allowed_when_no_recipe_uses_it(
    client, mock_ingredient_repository, mock_recipe_repository, local_auth_header, local_org_id
):
    mock_ingredient_repository.get_locked.return_value = BACON
    fields = replace(BACON_FIELDS, base_unit=BaseUnit.PIECES)
    mock_ingredient_repository.update.return_value = StoredIngredient(**vars(fields), id=INGREDIENT_ID)

    resp = client.put(
        f"/api/v1/ingredients/{INGREDIENT_ID}", json=bacon_body(baseUnit="pieces"), headers=local_auth_header
    )

    assert resp.status_code == 200
    mock_recipe_repository.names_using_ingredient.assert_awaited_once_with(local_org_id, INGREDIENT_ID)
    mock_ingredient_repository.update.assert_awaited_once_with(local_org_id, INGREDIENT_ID, fields)


def test_update_ingredient_base_unit_while_recipes_use_it_is_409(
    client, mock_ingredient_repository, mock_recipe_repository, local_auth_header
):
    mock_ingredient_repository.get_locked.return_value = BACON
    mock_recipe_repository.names_using_ingredient.return_value = ["Baconwraps", "Köttfärssås"]

    resp = client.put(
        f"/api/v1/ingredients/{INGREDIENT_ID}", json=bacon_body(baseUnit="pieces"), headers=local_auth_header
    )

    assert resp.status_code == 409
    assert resp.json()["code"] == "unitInUse"
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["detail"] == (
        "baseUnit can't change while the ingredient is used by recipes: Baconwraps, Köttfärssås."
    )
    mock_ingredient_repository.update.assert_not_awaited()


def test_update_ingredient_used_by_recipes_keeping_its_base_unit_is_200(
    client, mock_ingredient_repository, mock_recipe_repository, local_auth_header
):
    mock_ingredient_repository.get_locked.return_value = BACON
    mock_ingredient_repository.update.return_value = BACON
    mock_recipe_repository.names_using_ingredient.return_value = ["Baconwraps"]

    resp = client.put(f"/api/v1/ingredients/{INGREDIENT_ID}", json=bacon_body(name="Fläsk"), headers=local_auth_header)

    assert resp.status_code == 200
    mock_recipe_repository.names_using_ingredient.assert_not_awaited()


def test_delete_ingredient_used_by_recipes_is_409(
    client, mock_ingredient_repository, mock_recipe_repository, local_auth_header, local_org_id
):
    # The foreign key refuses the delete. The names only word the answer.
    mock_ingredient_repository.delete.side_effect = InUseError
    mock_recipe_repository.names_using_ingredient.return_value = ["Baconwraps", "Köttfärssås"]

    resp = client.delete(f"/api/v1/ingredients/{INGREDIENT_ID}", headers=local_auth_header)

    assert resp.status_code == 409
    assert resp.json()["code"] == "inUse"
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["detail"] == "Ingredient is still used by recipes: Baconwraps, Köttfärssås."
    mock_recipe_repository.names_using_ingredient.assert_awaited_once_with(local_org_id, INGREDIENT_ID)


def test_delete_ingredient_used_by_recipes_and_freezer_packs_names_both(
    client, mock_ingredient_repository, mock_recipe_repository, mock_freezer_pack_repository, local_auth_header
):
    mock_ingredient_repository.delete.side_effect = InUseError
    mock_recipe_repository.names_using_ingredient.return_value = ["Baconwraps"]
    mock_freezer_pack_repository.count_for_ingredient.return_value = 2

    resp = client.delete(f"/api/v1/ingredients/{INGREDIENT_ID}", headers=local_auth_header)

    assert resp.status_code == 409
    assert resp.json()["code"] == "inUse"
    assert resp.json()["detail"] == "Ingredient is still used by recipes: Baconwraps; freezer packs: 2."


def test_delete_ingredient_that_mains_have_as_a_side_names_them(
    client, mock_ingredient_repository, mock_recipe_repository, local_auth_header, local_org_id
):
    mock_ingredient_repository.delete.side_effect = InUseError
    mock_recipe_repository.names_using_ingredient.return_value = ["Baconwraps"]
    mock_recipe_repository.names_with_ingredient_side.return_value = ["Fläskfilé", "Köttbullar"]

    resp = client.delete(f"/api/v1/ingredients/{INGREDIENT_ID}", headers=local_auth_header)

    assert resp.status_code == 409
    assert resp.json()["detail"] == "Ingredient is still used by recipes: Baconwraps; a side of: Fläskfilé, Köttbullar."
    assert resp.json()["code"] == "inUse"
    mock_recipe_repository.names_with_ingredient_side.assert_awaited_once_with(local_org_id, INGREDIENT_ID)


def test_update_ingredient_base_unit_while_only_sides_without_an_amount_use_it_is_allowed(
    client, mock_ingredient_repository, mock_recipe_repository, local_auth_header, local_org_id
):
    # The repository answers only the sides with an amount. One without has nothing in the old unit.
    mock_ingredient_repository.get_locked.return_value = BACON
    mock_recipe_repository.names_with_ingredient_side.return_value = []
    mock_ingredient_repository.update.return_value = replace(BACON, base_unit=BaseUnit.PIECES)

    resp = client.put(
        f"/api/v1/ingredients/{INGREDIENT_ID}", json=bacon_body(baseUnit="pieces"), headers=local_auth_header
    )

    assert resp.status_code == 200
    mock_recipe_repository.names_with_ingredient_side.assert_awaited_once_with(
        local_org_id, INGREDIENT_ID, with_amount=True
    )


def test_update_ingredient_base_unit_while_a_side_with_an_amount_uses_it_is_409(
    client, mock_ingredient_repository, mock_recipe_repository, local_auth_header
):
    mock_ingredient_repository.get_locked.return_value = BACON
    mock_recipe_repository.names_with_ingredient_side.return_value = ["Fläskfilé"]

    resp = client.put(
        f"/api/v1/ingredients/{INGREDIENT_ID}", json=bacon_body(baseUnit="pieces"), headers=local_auth_header
    )

    assert resp.status_code == 409
    assert resp.json()["code"] == "unitInUse"
    assert "a side of: Fläskfilé" in resp.json()["detail"]
    mock_ingredient_repository.update.assert_not_awaited()


def test_delete_ingredient_whose_use_is_gone_by_the_count_is_still_409(
    client, mock_ingredient_repository, local_auth_header
):
    # The foreign key refused the delete, but the counts find nothing (another kind of use, or one just removed).
    mock_ingredient_repository.delete.side_effect = InUseError

    resp = client.delete(f"/api/v1/ingredients/{INGREDIENT_ID}", headers=local_auth_header)

    assert resp.status_code == 409
    assert resp.json()["code"] == "inUse"
    assert resp.json()["detail"] == "Ingredient is still used by something in the household."


def test_update_ingredient_base_unit_while_recipes_and_freezer_packs_use_it_names_both(
    client, mock_ingredient_repository, mock_recipe_repository, mock_freezer_pack_repository, local_auth_header
):
    mock_ingredient_repository.get_locked.return_value = BACON
    mock_recipe_repository.names_using_ingredient.return_value = ["Baconwraps", "Köttfärssås"]
    mock_freezer_pack_repository.count_for_ingredient.return_value = 2

    resp = client.put(f"/api/v1/ingredients/{INGREDIENT_ID}", json=bacon_body(baseUnit="ml"), headers=local_auth_header)

    assert resp.status_code == 409
    assert resp.json()["code"] == "unitInUse"
    assert resp.json()["detail"] == (
        "baseUnit can't change while the ingredient is used by recipes: Baconwraps, Köttfärssås; freezer packs: 2."
    )
    mock_ingredient_repository.update.assert_not_awaited()


def test_update_ingredient_used_by_recipes_can_stop_being_freezable(
    client, mock_ingredient_repository, mock_recipe_repository, local_auth_header
):
    # Recipes only care about the unit.
    mock_ingredient_repository.get_locked.return_value = BACON
    mock_ingredient_repository.update.return_value = BACON
    mock_recipe_repository.names_using_ingredient.return_value = ["Baconwraps"]

    resp = client.put(f"/api/v1/ingredients/{INGREDIENT_ID}", json=bacon_body(**NOT_FROZEN), headers=local_auth_header)

    assert resp.status_code == 200
    mock_recipe_repository.names_using_ingredient.assert_not_awaited()


# ── Perishable or freezable, never both (#211) ─────────────────

PERISHABLE = {"fresh": True, **NOT_FROZEN}
NEITHER = {"fresh": False, **NOT_FROZEN}
FRESH_AND_FREEZABLE = "fresh and canBeFrozen can't both be true: an ingredient is perishable, freezable or neither."


@pytest.mark.parametrize("changes", [PERISHABLE, NEITHER, {"fresh": False}])
def test_create_ingredient_that_is_perishable_freezable_or_neither_is_201(
    client, mock_ingredient_repository, local_auth_header, local_org_id, changes
):
    stored = {
        "fresh": changes["fresh"],
        "can_be_frozen": changes.get("canBeFrozen", True),
        "freezer_mode": FreezerMode.WHOLE_PACK if changes.get("canBeFrozen", True) else None,
        "thaw_days_ahead": 1 if changes.get("canBeFrozen", True) else None,
    }
    mock_ingredient_repository.create.return_value = replace(BACON, **stored)

    resp = client.post("/api/v1/ingredients", json=bacon_body(**changes), headers=local_auth_header)

    assert resp.status_code == 201
    assert resp.json() == {"id": str(INGREDIENT_ID), **bacon_body(**changes), "unused": IN_NO_RECIPE}
    mock_ingredient_repository.create.assert_awaited_once_with(local_org_id, replace(BACON_FIELDS, **stored))


@pytest.mark.parametrize(
    "changes",
    [
        {},
        # It comes before the freezer and protein rules, and before an unknown store category.
        {"freezerMode": None},
        {"isProtein": False},
        {"proteinFamilyId": None},
    ],
)
def test_create_ingredient_that_is_both_fresh_and_freezable_is_422_with_its_code(
    client, mock_ingredient_repository, mock_store_category_repository, local_auth_header, changes
):
    mock_store_category_repository.exists.return_value = False

    resp = client.post(
        "/api/v1/ingredients", json=bacon_body(fresh=True, canBeFrozen=True, **changes), headers=local_auth_header
    )

    assert resp.status_code == 422
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json() == {
        "status": 422,
        "title": "Unprocessable Entity",
        "detail": FRESH_AND_FREEZABLE,
        "code": "freshAndFreezable",
    }
    mock_ingredient_repository.create.assert_not_awaited()


@pytest.mark.parametrize("changes", [{}, {"baseUnit": "pieces"}, {"name": "Sidfläsk"}])
def test_update_ingredient_to_both_fresh_and_freezable_is_422_before_the_409_rules(
    client, mock_ingredient_repository, mock_freezer_pack_repository, local_auth_header, changes
):
    # It has packs, and one body also changes the unit (a 409 on its own): the answer is still the 422.
    mock_ingredient_repository.get_locked.return_value = BACON
    mock_freezer_pack_repository.count_for_ingredient.return_value = 2

    resp = client.put(
        f"/api/v1/ingredients/{INGREDIENT_ID}", json=bacon_body(fresh=True, **changes), headers=local_auth_header
    )

    assert resp.status_code == 422
    assert resp.json()["code"] == "freshAndFreezable"
    assert resp.json()["detail"] == FRESH_AND_FREEZABLE
    mock_ingredient_repository.get_locked.assert_not_awaited()
    mock_ingredient_repository.update.assert_not_awaited()


def test_update_freezable_ingredient_with_packs_to_perishable_is_409_frozen_in_use(
    client, mock_ingredient_repository, mock_freezer_pack_repository, local_auth_header
):
    mock_ingredient_repository.get_locked.return_value = BACON
    mock_freezer_pack_repository.count_for_ingredient.return_value = 2

    resp = client.put(f"/api/v1/ingredients/{INGREDIENT_ID}", json=bacon_body(**PERISHABLE), headers=local_auth_header)

    assert resp.status_code == 409
    assert resp.json()["code"] == "frozenInUse"
    mock_ingredient_repository.update.assert_not_awaited()


def test_update_freezable_ingredient_without_packs_to_perishable_is_200(
    client, mock_ingredient_repository, mock_freezer_pack_repository, local_auth_header, local_org_id
):
    perishable = {"fresh": True, "can_be_frozen": False, "freezer_mode": None, "thaw_days_ahead": None}
    mock_ingredient_repository.get_locked.return_value = BACON
    mock_freezer_pack_repository.count_for_ingredient.return_value = 0
    mock_ingredient_repository.update.return_value = replace(BACON, **perishable)

    resp = client.put(f"/api/v1/ingredients/{INGREDIENT_ID}", json=bacon_body(**PERISHABLE), headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == {"id": str(INGREDIENT_ID), **bacon_body(**PERISHABLE), "unused": IN_NO_RECIPE}
    mock_ingredient_repository.update.assert_awaited_once_with(
        local_org_id, INGREDIENT_ID, replace(BACON_FIELDS, **perishable)
    )
