"""The freezer pack endpoints through the router, with real auth and mocked repositories."""

import uuid
from dataclasses import replace
from datetime import date

import pytest

from app.repositories.protocols import FreezerPackFields, StoredFreezerPack
from tests.unit.routers.test_ingredients_router import BACON, INGREDIENT_ID

TORTILLA_ID = uuid.UUID("1a2b3c4d-5e6f-4a1b-8c2d-3e4f5a6b7c8d")
PACK_ID = uuid.UUID("5d0e8f3a-2b4c-4d6e-8f1a-3b5c7d9e1f20")
OTHER_PACK_ID = uuid.UUID("6e1f9a4b-3c5d-4e7f-9a2b-4c6d8e0f2a31")

PACK_FIELDS = FreezerPackFields(ingredient_id=INGREDIENT_ID, size=600)
PACK = StoredFreezerPack(**vars(PACK_FIELDS), id=PACK_ID, added_on=date(2026, 12, 12))


def pack_body(**changes) -> dict:
    return {"ingredientId": str(INGREDIENT_ID), "size": 600, **changes}


def pack_json(pack: StoredFreezerPack) -> dict:
    return {
        "id": str(pack.id),
        "heldAmount": 0,
        "ingredientId": str(pack.ingredient_id),
        "size": pack.size,
        "addedOn": pack.added_on.isoformat(),
    }


def test_list_freezer_packs_groups_them_per_ingredient_in_the_repositorys_order(
    client, mock_freezer_pack_repository, local_auth_header, local_org_id
):
    # The repository sorts: ingredient name A–Ö, then oldest first. The service only groups.
    older = replace(PACK, id=OTHER_PACK_ID, added_on=date(2026, 11, 1))
    tortilla = StoredFreezerPack(ingredient_id=TORTILLA_ID, size=8, id=uuid.uuid4(), added_on=date(2026, 12, 1))
    mock_freezer_pack_repository.list_for_household.return_value = [older, PACK, tortilla]

    resp = client.get("/api/v1/freezer-packs", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == [
        {"ingredientId": str(INGREDIENT_ID), "packs": [pack_json(older), pack_json(PACK)], "unused": {"sides": []}},
        {"ingredientId": str(TORTILLA_ID), "packs": [pack_json(tortilla)], "unused": {"sides": []}},
    ]
    mock_freezer_pack_repository.list_for_household.assert_awaited_once_with(local_org_id)


def test_list_freezer_packs_of_an_empty_freezer_is_an_empty_list(client, local_auth_header):
    resp = client.get("/api/v1/freezer-packs", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == []


def test_create_freezer_pack_checks_the_ingredient_and_stores_the_pack(
    client, mock_ingredient_repository, mock_freezer_pack_repository, local_auth_header, local_org_id
):
    mock_ingredient_repository.get_locked.return_value = BACON
    mock_freezer_pack_repository.create.return_value = PACK

    # addedOn is set by the backend: one in the body is ignored, like any property the body doesn't define.
    resp = client.post("/api/v1/freezer-packs", json=pack_body(addedOn="2020-01-01"), headers=local_auth_header)

    assert resp.status_code == 201
    assert resp.json() == pack_json(PACK)
    mock_ingredient_repository.get_locked.assert_awaited_once_with(local_org_id, INGREDIENT_ID, for_change=False)
    mock_freezer_pack_repository.create.assert_awaited_once_with(local_org_id, PACK_FIELDS)


def test_create_freezer_pack_of_an_ingredient_that_cant_be_frozen_is_422(
    client, mock_ingredient_repository, mock_freezer_pack_repository, local_auth_header
):
    mock_ingredient_repository.get_locked.return_value = replace(
        BACON, can_be_frozen=False, freezer_mode=None, thaw_days_ahead=None
    )

    resp = client.post("/api/v1/freezer-packs", json=pack_body(), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["detail"] == "Bacon can't be frozen: canBeFrozen is false."
    mock_freezer_pack_repository.create.assert_not_awaited()


def test_create_freezer_pack_of_an_ingredient_the_household_lacks_is_422(
    client, mock_freezer_pack_repository, local_auth_header
):
    resp = client.post("/api/v1/freezer-packs", json=pack_body(), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "ingredientId is not one of the household's ingredients."
    mock_freezer_pack_repository.create.assert_not_awaited()


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"size": 0}, "size"),
        ({"size": -5}, "size"),
        ({"size": 100_001}, "size"),
        ({"size": 1.5}, "size"),
        ({"size": 600.0}, "size"),
        ({"size": "600"}, "size"),
        ({"size": True}, "size"),
        ({"size": None}, "size"),
        ({"ingredientId": "ing-bacon"}, "ingredientId"),
        ({"ingredientId": 5}, "ingredientId"),
        ({"ingredientId": None}, "ingredientId"),
    ],
)
def test_create_freezer_pack_with_an_invalid_field_is_422(
    client, mock_ingredient_repository, mock_freezer_pack_repository, local_auth_header, changes, field
):
    resp = client.post("/api/v1/freezer-packs", json=pack_body(**changes), headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == f"Invalid request: field {field} is missing or invalid."
    mock_ingredient_repository.get_locked.assert_not_awaited()
    mock_freezer_pack_repository.create.assert_not_awaited()


@pytest.mark.parametrize("missing", ["ingredientId", "size"])
def test_create_freezer_pack_without_a_required_field_is_422(
    client, mock_freezer_pack_repository, local_auth_header, missing
):
    body = pack_body()
    del body[missing]

    resp = client.post("/api/v1/freezer-packs", json=body, headers=local_auth_header)

    assert resp.status_code == 422
    mock_freezer_pack_repository.create.assert_not_awaited()


@pytest.mark.parametrize("size", [1, 100_000])
def test_create_freezer_pack_accepts_the_smallest_and_largest_size(
    client, mock_ingredient_repository, mock_freezer_pack_repository, local_auth_header, local_org_id, size
):
    mock_ingredient_repository.get_locked.return_value = BACON
    mock_freezer_pack_repository.create.return_value = replace(PACK, size=size)

    resp = client.post("/api/v1/freezer-packs", json=pack_body(size=size), headers=local_auth_header)

    assert resp.status_code == 201
    assert resp.json()["size"] == size
    mock_freezer_pack_repository.create.assert_awaited_once_with(local_org_id, replace(PACK_FIELDS, size=size))


def test_update_freezer_pack_replaces_its_ingredient_and_size(
    client, mock_ingredient_repository, mock_freezer_pack_repository, local_auth_header, local_org_id
):
    mock_ingredient_repository.get_locked.return_value = BACON
    updated = replace(PACK, size=450)
    mock_freezer_pack_repository.update.return_value = updated

    resp = client.put(f"/api/v1/freezer-packs/{PACK_ID}", json=pack_body(size=450), headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == pack_json(updated)
    mock_ingredient_repository.get_locked.assert_awaited_once_with(local_org_id, INGREDIENT_ID, for_change=False)
    mock_freezer_pack_repository.update.assert_awaited_once_with(local_org_id, PACK_ID, replace(PACK_FIELDS, size=450))


def test_update_unknown_freezer_pack_is_404(client, mock_ingredient_repository, local_auth_header):
    mock_ingredient_repository.get_locked.return_value = BACON

    resp = client.put(f"/api/v1/freezer-packs/{PACK_ID}", json=pack_body(), headers=local_auth_header)

    assert resp.status_code == 404
    assert resp.json()["detail"] == "Freezer pack not found."


def test_update_freezer_pack_to_an_ingredient_that_cant_be_frozen_is_422(
    client, mock_ingredient_repository, mock_freezer_pack_repository, local_auth_header
):
    mock_ingredient_repository.get_locked.return_value = replace(
        BACON, can_be_frozen=False, freezer_mode=None, thaw_days_ahead=None
    )

    resp = client.put(f"/api/v1/freezer-packs/{PACK_ID}", json=pack_body(), headers=local_auth_header)

    assert resp.status_code == 422
    mock_freezer_pack_repository.update.assert_not_awaited()


def test_delete_freezer_pack_is_204(client, mock_freezer_pack_repository, local_auth_header, local_org_id):
    mock_freezer_pack_repository.delete.return_value = True

    resp = client.delete(f"/api/v1/freezer-packs/{PACK_ID}", headers=local_auth_header)

    assert resp.status_code == 204
    assert resp.content == b""
    mock_freezer_pack_repository.delete.assert_awaited_once_with(local_org_id, PACK_ID)


def test_delete_unknown_freezer_pack_is_404(client, local_auth_header):
    resp = client.delete(f"/api/v1/freezer-packs/{PACK_ID}", headers=local_auth_header)

    assert resp.status_code == 404
    assert resp.headers["content-type"] == "application/problem+json"


def test_freezer_pack_id_that_is_not_a_uuid_is_422(client, mock_freezer_pack_repository, local_auth_header):
    resp = client.delete("/api/v1/freezer-packs/pack-1", headers=local_auth_header)

    assert resp.status_code == 422
    mock_freezer_pack_repository.delete.assert_not_awaited()
