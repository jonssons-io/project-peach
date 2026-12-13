"""The usual item endpoints through the router, with real auth and mocked repositories."""

import uuid

import pytest

from app.generated.models import BaseUnit
from app.repositories.protocols import DuplicateNameError, StoredUsualItem, UnknownStoreCategoryError

ITEM_ID = uuid.UUID("7d1f0b5a-2c4e-4a96-8e3b-5f9a1c7d2e40")
CATEGORY_ID = uuid.UUID("3f6c2a8e-5b1d-4c7e-9a0f-2d4b6e8c1a35")
PAPER = StoredUsualItem(id=ITEM_ID, name="Toalettpapper", store_category_id=CATEGORY_ID, unit=None)
URL = "/api/v1/usual-items"


def test_list_usual_items_returns_the_households_items(
    client, mock_usual_item_repository, local_auth_header, local_org_id
):
    mock_usual_item_repository.list_for_household.return_value = [
        PAPER,
        StoredUsualItem(id=uuid.uuid4(), name="Kaffe", store_category_id=None, unit=BaseUnit.ML),
    ]

    resp = client.get(URL, headers=local_auth_header)

    assert resp.status_code == 200
    assert [item["name"] for item in resp.json()] == ["Toalettpapper", "Kaffe"]
    assert resp.json()[0] == {
        "id": str(ITEM_ID),
        "name": "Toalettpapper",
        "storeCategoryId": str(CATEGORY_ID),
        "unit": None,
    }
    assert resp.json()[1]["storeCategoryId"] is None
    assert resp.json()[1]["unit"] == "ml"
    mock_usual_item_repository.list_for_household.assert_awaited_once_with(local_org_id)


def test_create_trims_the_name_and_answers_201(client, mock_usual_item_repository, local_auth_header, local_org_id):
    mock_usual_item_repository.create.return_value = PAPER

    resp = client.post(
        URL,
        json={"id": str(ITEM_ID), "name": "  Toalettpapper ", "storeCategoryId": str(CATEGORY_ID), "unit": None},
        headers=local_auth_header,
    )

    assert resp.status_code == 201
    assert resp.json() == {
        "id": str(ITEM_ID),
        "name": "Toalettpapper",
        "storeCategoryId": str(CATEGORY_ID),
        "unit": None,
    }
    mock_usual_item_repository.create.assert_awaited_once_with(
        local_org_id, ITEM_ID, "Toalettpapper", CATEGORY_ID, None
    )


def test_create_with_an_id_the_household_has_is_200_and_changes_nothing(
    client, mock_usual_item_repository, mock_store_category_repository, local_auth_header
):
    mock_usual_item_repository.get.return_value = PAPER

    resp = client.post(
        URL,
        json={"id": str(ITEM_ID), "name": "Something else", "storeCategoryId": None, "unit": None},
        headers=local_auth_header,
    )

    assert resp.status_code == 200
    assert resp.json()["name"] == "Toalettpapper"
    mock_usual_item_repository.create.assert_not_awaited()


def test_create_that_loses_the_race_for_the_same_id_is_200(client, mock_usual_item_repository, local_auth_header):
    # Nothing stored when looked at first; the repository then finds the id taken (None) and the item is read again.
    mock_usual_item_repository.get.side_effect = [None, PAPER]
    mock_usual_item_repository.create.return_value = None

    resp = client.post(
        URL,
        json={"id": str(ITEM_ID), "name": "Toalettpapper", "storeCategoryId": None, "unit": None},
        headers=local_auth_header,
    )

    assert resp.status_code == 200
    assert resp.json()["id"] == str(ITEM_ID)


def test_create_with_a_taken_name_is_409(client, mock_usual_item_repository, local_auth_header):
    mock_usual_item_repository.create.side_effect = DuplicateNameError

    resp = client.post(
        URL,
        json={"id": str(ITEM_ID), "name": "toalettpapper", "storeCategoryId": None, "unit": None},
        headers=local_auth_header,
    )

    assert resp.status_code == 409
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json() == {
        "status": 409,
        "title": "Conflict",
        "detail": "A usual item named toalettpapper already exists.",
        "code": "duplicateName",
    }


def test_create_with_an_unknown_category_is_422(
    client, mock_usual_item_repository, mock_store_category_repository, local_auth_header, local_org_id
):
    mock_store_category_repository.exists.return_value = False

    resp = client.post(
        URL,
        json={"id": str(ITEM_ID), "name": "Kaffe", "storeCategoryId": str(CATEGORY_ID), "unit": None},
        headers=local_auth_header,
    )

    assert resp.status_code == 422
    assert resp.headers["content-type"] == "application/problem+json"
    mock_store_category_repository.exists.assert_awaited_once_with(local_org_id, CATEGORY_ID)
    mock_usual_item_repository.create.assert_not_awaited()


def test_create_with_a_category_deleted_in_the_meantime_is_422(client, mock_usual_item_repository, local_auth_header):
    mock_usual_item_repository.create.side_effect = UnknownStoreCategoryError

    resp = client.post(
        URL,
        json={"id": str(ITEM_ID), "name": "Kaffe", "storeCategoryId": str(CATEGORY_ID), "unit": None},
        headers=local_auth_header,
    )

    assert resp.status_code == 422


@pytest.mark.parametrize("name", ["", "   ", "x" * 101])
def test_create_with_a_blank_or_long_name_is_422(client, mock_usual_item_repository, local_auth_header, name):
    resp = client.post(
        URL, json={"id": str(ITEM_ID), "name": name, "storeCategoryId": None, "unit": None}, headers=local_auth_header
    )

    assert resp.status_code == 422
    mock_usual_item_repository.create.assert_not_awaited()


@pytest.mark.parametrize(
    "body",
    [
        {"name": "Kaffe", "storeCategoryId": None, "unit": None},
        {"id": "not-a-uuid", "name": "Kaffe", "storeCategoryId": None, "unit": None},
        {"id": str(ITEM_ID), "storeCategoryId": None, "unit": None},
    ],
)
def test_create_without_an_id_or_a_name_is_422(client, mock_usual_item_repository, local_auth_header, body):
    resp = client.post(URL, json=body, headers=local_auth_header)

    assert resp.status_code == 422
    mock_usual_item_repository.create.assert_not_awaited()


def test_update_replaces_name_and_category(client, mock_usual_item_repository, local_auth_header, local_org_id):
    mock_usual_item_repository.get.return_value = PAPER
    mock_usual_item_repository.update.return_value = StoredUsualItem(
        id=ITEM_ID, name="Kaffe", store_category_id=None, unit=None
    )

    resp = client.put(
        f"{URL}/{ITEM_ID}", json={"name": " Kaffe ", "storeCategoryId": None, "unit": None}, headers=local_auth_header
    )

    assert resp.status_code == 200
    assert resp.json() == {"id": str(ITEM_ID), "name": "Kaffe", "storeCategoryId": None, "unit": None}
    mock_usual_item_repository.update.assert_awaited_once_with(local_org_id, ITEM_ID, "Kaffe", None, None)


def test_update_unknown_item_is_404(client, mock_usual_item_repository, local_auth_header):
    resp = client.put(
        f"{URL}/{ITEM_ID}", json={"name": "Kaffe", "storeCategoryId": None, "unit": None}, headers=local_auth_header
    )

    assert resp.status_code == 404
    assert resp.headers["content-type"] == "application/problem+json"
    mock_usual_item_repository.update.assert_not_awaited()


def test_update_to_a_taken_name_is_409(client, mock_usual_item_repository, local_auth_header):
    mock_usual_item_repository.get.return_value = PAPER
    mock_usual_item_repository.update.side_effect = DuplicateNameError

    resp = client.put(
        f"{URL}/{ITEM_ID}", json={"name": "Kaffe", "storeCategoryId": None, "unit": None}, headers=local_auth_header
    )

    assert resp.status_code == 409
    assert resp.json()["code"] == "duplicateName"


def test_update_with_an_unknown_category_is_422(
    client, mock_usual_item_repository, mock_store_category_repository, local_auth_header
):
    mock_usual_item_repository.get.return_value = PAPER
    mock_store_category_repository.exists.return_value = False

    resp = client.put(
        f"{URL}/{ITEM_ID}",
        json={"name": "Kaffe", "storeCategoryId": str(CATEGORY_ID), "unit": None},
        headers=local_auth_header,
    )

    assert resp.status_code == 422
    mock_usual_item_repository.update.assert_not_awaited()


def test_update_without_a_store_category_field_is_422(client, mock_usual_item_repository, local_auth_header):
    resp = client.put(f"{URL}/{ITEM_ID}", json={"name": "Kaffe"}, headers=local_auth_header)

    assert resp.status_code == 422


def test_delete_answers_204(client, mock_usual_item_repository, local_auth_header, local_org_id):
    mock_usual_item_repository.delete.return_value = True

    resp = client.delete(f"{URL}/{ITEM_ID}", headers=local_auth_header)

    assert resp.status_code == 204
    assert resp.content == b""
    mock_usual_item_repository.delete.assert_awaited_once_with(local_org_id, ITEM_ID)


def test_delete_unknown_item_is_404(client, mock_usual_item_repository, local_auth_header):
    resp = client.delete(f"{URL}/{ITEM_ID}", headers=local_auth_header)

    assert resp.status_code == 404
    assert resp.headers["content-type"] == "application/problem+json"


@pytest.mark.parametrize("unit", [BaseUnit.G, BaseUnit.ML, BaseUnit.PIECES, None])
def test_create_and_update_pass_the_unit_on_and_answer_it(
    unit, client, mock_usual_item_repository, local_auth_header, local_org_id
):
    stored = StoredUsualItem(id=ITEM_ID, name="Kaffe", store_category_id=None, unit=unit)
    mock_usual_item_repository.create.return_value = stored
    mock_usual_item_repository.update.return_value = stored
    wire = None if unit is None else unit.value

    created = client.post(
        URL,
        json={"id": str(ITEM_ID), "name": "Kaffe", "storeCategoryId": None, "unit": wire},
        headers=local_auth_header,
    )
    mock_usual_item_repository.get.return_value = stored
    updated = client.put(
        f"{URL}/{ITEM_ID}", json={"name": "Kaffe", "storeCategoryId": None, "unit": wire}, headers=local_auth_header
    )

    assert created.status_code == 201 and created.json()["unit"] == wire
    assert updated.status_code == 200 and updated.json()["unit"] == wire
    mock_usual_item_repository.create.assert_awaited_once_with(local_org_id, ITEM_ID, "Kaffe", None, unit)
    mock_usual_item_repository.update.assert_awaited_once_with(local_org_id, ITEM_ID, "Kaffe", None, unit)


@pytest.mark.parametrize("unit", ["kg", "G", "", 1, True])
def test_an_unknown_unit_is_422(unit, client, mock_usual_item_repository, local_auth_header):
    body = {"name": "Kaffe", "storeCategoryId": None, "unit": unit}

    created = client.post(URL, json={"id": str(ITEM_ID), **body}, headers=local_auth_header)
    updated = client.put(f"{URL}/{ITEM_ID}", json=body, headers=local_auth_header)

    assert created.status_code == 422
    assert updated.status_code == 422
    mock_usual_item_repository.create.assert_not_awaited()
    mock_usual_item_repository.update.assert_not_awaited()


def test_a_missing_unit_is_422(client, mock_usual_item_repository, local_auth_header):
    created = client.post(
        URL, json={"id": str(ITEM_ID), "name": "Kaffe", "storeCategoryId": None}, headers=local_auth_header
    )
    updated = client.put(f"{URL}/{ITEM_ID}", json={"name": "Kaffe", "storeCategoryId": None}, headers=local_auth_header)

    assert created.status_code == 422
    assert updated.status_code == 422
