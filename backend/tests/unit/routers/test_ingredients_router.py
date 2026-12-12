"""The ingredient endpoints through the router, with real auth and mocked repositories."""

import uuid
from dataclasses import replace

import pytest

from app.generated.models import BaseUnit, FreezerMode
from app.repositories.protocols import DuplicateNameError, IngredientFields, StoredIngredient

CATEGORY_ID = uuid.UUID("3f6c2a8e-5b1d-4c7e-9a0f-2d4b6e8c1a35")
INGREDIENT_ID = uuid.UUID("9b2e4d1c-7a3f-4e8b-b5c6-0d1f2a3b4c5d")

BACON_FIELDS = IngredientFields(
    name="Bacon",
    store_category_id=CATEGORY_ID,
    base_unit=BaseUnit.G,
    fresh=True,
    can_be_frozen=True,
    freezer_mode=FreezerMode.WHOLE_PACK,
    thaw_days_ahead=1,
)
BACON = StoredIngredient(**vars(BACON_FIELDS), id=INGREDIENT_ID)
LONG_NAME = "Fläskfilé " + "x" * 90


def bacon_body(**changes) -> dict:
    body = {
        "name": "Bacon",
        "storeCategoryId": str(CATEGORY_ID),
        "baseUnit": "g",
        "fresh": True,
        "canBeFrozen": True,
        "freezerMode": "wholePack",
        "thawDaysAhead": 1,
        "isProtein": False,
        "proteinFamilyId": None,
    }
    body.update(changes)
    return body


def test_list_ingredients_returns_the_households_ingredients(
    client, mock_ingredient_repository, local_auth_header, local_org_id
):
    mock_ingredient_repository.list_for_household.return_value = [BACON]

    resp = client.get("/api/v1/ingredients", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == [{"id": str(INGREDIENT_ID), **bacon_body()}]
    mock_ingredient_repository.list_for_household.assert_awaited_once_with(local_org_id)


def test_create_ingredient_stores_it_for_the_household(
    client, mock_ingredient_repository, mock_store_category_repository, local_auth_header, local_org_id
):
    mock_ingredient_repository.create.return_value = BACON

    resp = client.post("/api/v1/ingredients", json=bacon_body(name=" Bacon  "), headers=local_auth_header)

    assert resp.status_code == 201
    assert resp.json() == {"id": str(INGREDIENT_ID), **bacon_body()}
    mock_store_category_repository.exists.assert_awaited_once_with(local_org_id, CATEGORY_ID)
    mock_ingredient_repository.create.assert_awaited_once_with(local_org_id, BACON_FIELDS)


def test_create_ingredient_ignores_the_protein_fields_until_they_are_stored(
    client, mock_ingredient_repository, local_auth_header, local_org_id
):
    # TODO(#46): the contract has the protein fields, but the backend stores them only from #46's implementation.
    mock_ingredient_repository.create.return_value = BACON

    resp = client.post(
        "/api/v1/ingredients",
        json=bacon_body(isProtein=True, proteinFamilyId="5d8a1f3c-2b7e-4c9a-8e6f-1a2b3c4d5e6f"),
        headers=local_auth_header,
    )

    assert resp.status_code == 201
    assert resp.json() == {"id": str(INGREDIENT_ID), **bacon_body()}
    mock_ingredient_repository.create.assert_awaited_once_with(local_org_id, BACON_FIELDS)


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
    assert resp.json() == {"id": str(INGREDIENT_ID), **bacon_body(**changes)}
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


@pytest.mark.parametrize("field", ["freezerMode", "thawDaysAhead", "fresh", "storeCategoryId"])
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
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["detail"] == "An ingredient named bacon already exists."


def test_update_ingredient_replaces_it(client, mock_ingredient_repository, local_auth_header, local_org_id):
    mock_ingredient_repository.update.return_value = BACON

    resp = client.put(f"/api/v1/ingredients/{INGREDIENT_ID}", json=bacon_body(), headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == {"id": str(INGREDIENT_ID), **bacon_body()}
    mock_ingredient_repository.update.assert_awaited_once_with(local_org_id, INGREDIENT_ID, BACON_FIELDS)


def test_update_unknown_ingredient_is_404(client, mock_ingredient_repository, local_auth_header):
    resp = client.put(f"/api/v1/ingredients/{INGREDIENT_ID}", json=bacon_body(), headers=local_auth_header)

    assert resp.status_code == 404
    assert resp.json()["detail"] == "Ingredient not found."


def test_update_ingredient_to_a_taken_name_is_409(client, mock_ingredient_repository, local_auth_header):
    mock_ingredient_repository.update.side_effect = DuplicateNameError

    resp = client.put(f"/api/v1/ingredients/{INGREDIENT_ID}", json=bacon_body(), headers=local_auth_header)

    assert resp.status_code == 409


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
    fields = replace(BACON_FIELDS, name=LONG_NAME)
    mock_ingredient_repository.update.return_value = StoredIngredient(**vars(fields), id=INGREDIENT_ID)

    resp = client.put(
        f"/api/v1/ingredients/{INGREDIENT_ID}", json=bacon_body(name=f" {LONG_NAME} "), headers=local_auth_header
    )

    assert resp.status_code == 200
    mock_ingredient_repository.update.assert_awaited_once_with(local_org_id, INGREDIENT_ID, fields)
