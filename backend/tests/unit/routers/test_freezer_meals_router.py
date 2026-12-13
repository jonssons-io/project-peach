"""The ready-made meal endpoints through the router, with real auth and mocked repositories."""

import uuid
from dataclasses import replace
from datetime import date

import pytest

from app.repositories.protocols import FreezerMealFields, LockedRecipe, StoredFreezerMeal

RECIPE_ID = uuid.UUID("5d8a1f3e-2c4b-4e6a-9f7d-1b3c5e7a9d2f")
OTHER_RECIPE_ID = uuid.UUID("7e9a1b3c-5d7f-4a2b-9c4d-6e8f0a2b4c6d")
MEAL_ID = uuid.UUID("7b2e4c1a-9d3f-4e8b-a6c5-2f1d0e9b8a73")
OTHER_MEAL_ID = uuid.UUID("8c3f5d2b-0e4a-4f9c-b7d6-3a2e1f0c9b84")

LASAGNE = LockedRecipe(id=RECIPE_ID, name="Lasagne", is_side=False, freezable=True)
SOUP = LockedRecipe(id=OTHER_RECIPE_ID, name="Linssoppa", is_side=False, freezable=True)
TACOS = LockedRecipe(id=OTHER_RECIPE_ID, name="Tacos", is_side=False, freezable=False)
MEAL_FIELDS = FreezerMealFields(recipe_id=RECIPE_ID, servings=4)
MEAL = StoredFreezerMeal(**vars(MEAL_FIELDS), id=MEAL_ID, added_on=date(2026, 12, 12))


def meal_body(**changes) -> dict:
    return {"recipeId": str(RECIPE_ID), "servings": 4, **changes}


def meal_json(meal: StoredFreezerMeal) -> dict:
    return {
        "id": str(meal.id),
        "recipeId": str(meal.recipe_id),
        "servings": meal.servings,
        "addedOn": meal.added_on.isoformat(),
        "plannedFor": None,
        "plannedFrom": None,
    }


def test_list_freezer_meals_groups_them_per_recipe_in_the_repositorys_order(
    client, mock_freezer_meal_repository, local_auth_header, local_org_id
):
    # The repository sorts: recipe name A–Ö, then oldest first. The service only groups.
    older = replace(MEAL, id=OTHER_MEAL_ID, added_on=date(2026, 11, 1), servings=2)
    soup = StoredFreezerMeal(recipe_id=OTHER_RECIPE_ID, servings=6, id=uuid.uuid4(), added_on=date(2026, 12, 1))
    mock_freezer_meal_repository.list_for_household.return_value = [older, MEAL, soup]

    resp = client.get("/api/v1/freezer-meals", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == [
        {"recipeId": str(RECIPE_ID), "meals": [meal_json(older), meal_json(MEAL)]},
        {"recipeId": str(OTHER_RECIPE_ID), "meals": [meal_json(soup)]},
    ]
    mock_freezer_meal_repository.list_for_household.assert_awaited_once_with(local_org_id)


def test_list_freezer_meals_with_none_is_an_empty_list(client, local_auth_header):
    resp = client.get("/api/v1/freezer-meals", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == []


def test_create_freezer_meal_locks_the_recipe_and_stores_the_meal(
    client, mock_recipe_repository, mock_freezer_meal_repository, local_auth_header, local_org_id
):
    mock_recipe_repository.get_locked.return_value = LASAGNE
    mock_freezer_meal_repository.create.return_value = MEAL

    # addedOn and plannedFor are set by the backend: in the body they are ignored, like any property it doesn't define.
    body = meal_body(addedOn="2020-01-01", plannedFor="2026-12-20")
    resp = client.post("/api/v1/freezer-meals", json=body, headers=local_auth_header)

    assert resp.status_code == 201
    assert resp.json() == meal_json(MEAL)
    mock_recipe_repository.get_locked.assert_awaited_once_with(local_org_id, RECIPE_ID, for_change=False)
    mock_freezer_meal_repository.create.assert_awaited_once_with(local_org_id, MEAL_FIELDS)


def test_create_freezer_meal_of_a_recipe_the_household_lacks_is_422(
    client, mock_freezer_meal_repository, local_auth_header
):
    resp = client.post("/api/v1/freezer-meals", json=meal_body(), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["detail"] == "recipeId is not one of the household's recipes."
    mock_freezer_meal_repository.create.assert_not_awaited()


def test_create_freezer_meal_of_a_recipe_not_tagged_freezable_is_422(
    client, mock_recipe_repository, mock_freezer_meal_repository, local_auth_header
):
    mock_recipe_repository.get_locked.return_value = TACOS

    body = meal_body(recipeId=str(OTHER_RECIPE_ID))
    resp = client.post("/api/v1/freezer-meals", json=body, headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "Tacos isn't tagged freezable: freezable is false."
    mock_freezer_meal_repository.create.assert_not_awaited()


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"servings": 0}, "servings"),
        ({"servings": -2}, "servings"),
        ({"servings": 51}, "servings"),
        ({"servings": 2.5}, "servings"),
        ({"servings": 4.0}, "servings"),
        ({"servings": "4"}, "servings"),
        ({"servings": True}, "servings"),
        ({"servings": None}, "servings"),
        ({"recipeId": "lasagne"}, "recipeId"),
        ({"recipeId": 5}, "recipeId"),
        ({"recipeId": None}, "recipeId"),
    ],
)
def test_create_freezer_meal_with_an_invalid_field_is_422(
    client, mock_recipe_repository, mock_freezer_meal_repository, local_auth_header, changes, field
):
    resp = client.post("/api/v1/freezer-meals", json=meal_body(**changes), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == f"Invalid request: field {field} is missing or invalid."
    mock_recipe_repository.get_locked.assert_not_awaited()
    mock_freezer_meal_repository.create.assert_not_awaited()


@pytest.mark.parametrize("missing", ["recipeId", "servings"])
def test_create_freezer_meal_without_a_required_field_is_422(
    client, mock_freezer_meal_repository, local_auth_header, missing
):
    body = meal_body()
    del body[missing]

    resp = client.post("/api/v1/freezer-meals", json=body, headers=local_auth_header)

    assert resp.status_code == 422
    mock_freezer_meal_repository.create.assert_not_awaited()


@pytest.mark.parametrize("servings", [1, 50])
def test_create_freezer_meal_accepts_the_fewest_and_most_servings(
    client, mock_recipe_repository, mock_freezer_meal_repository, local_auth_header, local_org_id, servings
):
    mock_recipe_repository.get_locked.return_value = LASAGNE
    mock_freezer_meal_repository.create.return_value = replace(MEAL, servings=servings)

    resp = client.post("/api/v1/freezer-meals", json=meal_body(servings=servings), headers=local_auth_header)

    assert resp.status_code == 201
    assert resp.json()["servings"] == servings
    mock_freezer_meal_repository.create.assert_awaited_once_with(local_org_id, replace(MEAL_FIELDS, servings=servings))


def test_update_freezer_meal_replaces_its_recipe_and_servings(
    client, mock_recipe_repository, mock_freezer_meal_repository, local_auth_header, local_org_id
):
    mock_recipe_repository.get_locked.return_value = SOUP
    mock_freezer_meal_repository.get_locked.return_value = MEAL
    updated = replace(MEAL, recipe_id=OTHER_RECIPE_ID, servings=2)
    mock_freezer_meal_repository.update.return_value = updated

    body = meal_body(recipeId=str(OTHER_RECIPE_ID), servings=2)
    resp = client.put(f"/api/v1/freezer-meals/{MEAL_ID}", json=body, headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == meal_json(updated)
    mock_recipe_repository.get_locked.assert_awaited_once_with(local_org_id, OTHER_RECIPE_ID, for_change=False)
    mock_freezer_meal_repository.get_locked.assert_awaited_once_with(local_org_id, MEAL_ID)
    mock_freezer_meal_repository.update.assert_awaited_once_with(
        local_org_id, MEAL_ID, FreezerMealFields(recipe_id=OTHER_RECIPE_ID, servings=2)
    )


def test_update_unknown_freezer_meal_is_404(
    client, mock_recipe_repository, mock_freezer_meal_repository, local_auth_header
):
    mock_recipe_repository.get_locked.return_value = LASAGNE

    resp = client.put(f"/api/v1/freezer-meals/{MEAL_ID}", json=meal_body(), headers=local_auth_header)

    assert resp.status_code == 404
    assert resp.json()["detail"] == "Ready-made meal not found."
    mock_freezer_meal_repository.update.assert_not_awaited()


def test_update_freezer_meal_to_a_recipe_the_household_lacks_is_422(
    client, mock_freezer_meal_repository, local_auth_header
):
    mock_freezer_meal_repository.get_locked.return_value = MEAL

    body = meal_body(recipeId=str(OTHER_RECIPE_ID))
    resp = client.put(f"/api/v1/freezer-meals/{MEAL_ID}", json=body, headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "recipeId is not one of the household's recipes."
    mock_freezer_meal_repository.update.assert_not_awaited()


def test_update_freezer_meal_to_a_recipe_not_tagged_freezable_is_422(
    client, mock_recipe_repository, mock_freezer_meal_repository, local_auth_header
):
    mock_recipe_repository.get_locked.return_value = TACOS
    mock_freezer_meal_repository.get_locked.return_value = MEAL

    body = meal_body(recipeId=str(OTHER_RECIPE_ID))
    resp = client.put(f"/api/v1/freezer-meals/{MEAL_ID}", json=body, headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "Tacos isn't tagged freezable: freezable is false."
    mock_freezer_meal_repository.update.assert_not_awaited()


def test_update_freezer_meal_that_keeps_a_recipe_that_lost_the_tag_is_200(
    client, mock_recipe_repository, mock_freezer_meal_repository, local_auth_header, local_org_id
):
    # The user's decision of 8 December: a meal stays editable after its recipe is no longer tagged freezable.
    mock_recipe_repository.get_locked.return_value = replace(LASAGNE, freezable=False)
    mock_freezer_meal_repository.get_locked.return_value = MEAL
    updated = replace(MEAL, servings=2)
    mock_freezer_meal_repository.update.return_value = updated

    resp = client.put(f"/api/v1/freezer-meals/{MEAL_ID}", json=meal_body(servings=2), headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == meal_json(updated)
    mock_freezer_meal_repository.update.assert_awaited_once_with(
        local_org_id, MEAL_ID, replace(MEAL_FIELDS, servings=2)
    )


def test_delete_freezer_meal_is_204(client, mock_freezer_meal_repository, local_auth_header, local_org_id):
    mock_freezer_meal_repository.get_locked.return_value = MEAL
    mock_freezer_meal_repository.delete.return_value = True

    resp = client.delete(f"/api/v1/freezer-meals/{MEAL_ID}", headers=local_auth_header)

    assert resp.status_code == 204
    assert resp.content == b""
    mock_freezer_meal_repository.delete.assert_awaited_once_with(local_org_id, MEAL_ID)


def test_delete_unknown_freezer_meal_is_404(client, local_auth_header):
    resp = client.delete(f"/api/v1/freezer-meals/{MEAL_ID}", headers=local_auth_header)

    assert resp.status_code == 404
    assert resp.headers["content-type"] == "application/problem+json"


def test_freezer_meal_id_that_is_not_a_uuid_is_422(client, mock_freezer_meal_repository, local_auth_header):
    resp = client.delete("/api/v1/freezer-meals/meal-1", headers=local_auth_header)

    assert resp.status_code == 422
    mock_freezer_meal_repository.delete.assert_not_awaited()


# ───────── Planned boxes (#70) ─────────

PLANNED = replace(MEAL, added_on=date(2026, 12, 16), planned_from=date(2026, 12, 16))


def test_a_planned_box_is_listed_with_the_day_that_makes_it(client, mock_freezer_meal_repository, local_auth_header):
    mock_freezer_meal_repository.list_for_household.return_value = [PLANNED]

    resp = client.get("/api/v1/freezer-meals", headers=local_auth_header)

    assert resp.json()[0]["meals"] == [{**meal_json(PLANNED), "plannedFrom": "2026-12-16"}]


def test_a_planned_box_cant_be_changed_or_removed(client, mock_freezer_meal_repository, local_auth_header):
    mock_freezer_meal_repository.get_locked.return_value = PLANNED

    updated = client.put(f"/api/v1/freezer-meals/{MEAL_ID}", json=meal_body(servings=2), headers=local_auth_header)
    deleted = client.delete(f"/api/v1/freezer-meals/{MEAL_ID}", headers=local_auth_header)

    for resp in (updated, deleted):
        assert resp.status_code == 409, resp.text
        assert resp.json()["code"] == "plannedMeal"
    mock_freezer_meal_repository.update.assert_not_awaited()
    mock_freezer_meal_repository.delete.assert_not_awaited()
