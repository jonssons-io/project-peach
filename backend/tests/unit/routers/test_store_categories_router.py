"""The store category endpoints through the router, with real auth and a mocked repository."""

import uuid

import pytest

from app.repositories.protocols import DuplicateNameError, StoredStoreCategory

CATEGORY_ID = uuid.UUID("3f6c2a8e-5b1d-4c7e-9a0f-2d4b6e8c1a35")


def test_list_store_categories_returns_the_households_categories(
    client, mock_store_category_repository, local_auth_header, local_org_id
):
    mock_store_category_repository.list_for_household.return_value = [StoredStoreCategory(id=CATEGORY_ID, name="Chark")]

    resp = client.get("/api/v1/store-categories", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == [{"id": str(CATEGORY_ID), "name": "Chark"}]
    mock_store_category_repository.list_for_household.assert_awaited_once_with(local_org_id)


def test_create_store_category_trims_the_name_and_returns_201(
    client, mock_store_category_repository, local_auth_header, local_org_id
):
    mock_store_category_repository.create.return_value = StoredStoreCategory(id=CATEGORY_ID, name="Chark")

    resp = client.post("/api/v1/store-categories", json={"name": "  Chark "}, headers=local_auth_header)

    assert resp.status_code == 201
    assert resp.json() == {"id": str(CATEGORY_ID), "name": "Chark"}
    mock_store_category_repository.create.assert_awaited_once_with(local_org_id, "Chark")


@pytest.mark.parametrize("name", ["", "   ", "x" * 101])
def test_create_store_category_with_a_blank_or_long_name_is_422(
    client, mock_store_category_repository, local_auth_header, name
):
    resp = client.post("/api/v1/store-categories", json={"name": name}, headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.headers["content-type"] == "application/problem+json"
    mock_store_category_repository.create.assert_not_awaited()


def test_create_store_category_with_a_taken_name_is_409(client, mock_store_category_repository, local_auth_header):
    mock_store_category_repository.create.side_effect = DuplicateNameError

    resp = client.post("/api/v1/store-categories", json={"name": "chark"}, headers=local_auth_header)

    assert resp.status_code == 409
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json() == {
        "status": 409,
        "title": "Conflict",
        "detail": "A store category named chark already exists.",
        "code": "duplicateName",
    }


def test_update_store_category_renames_it(client, mock_store_category_repository, local_auth_header, local_org_id):
    mock_store_category_repository.rename.return_value = StoredStoreCategory(id=CATEGORY_ID, name="Kött och chark")

    resp = client.put(
        f"/api/v1/store-categories/{CATEGORY_ID}", json={"name": "Kött och chark"}, headers=local_auth_header
    )

    assert resp.status_code == 200
    assert resp.json() == {"id": str(CATEGORY_ID), "name": "Kött och chark"}
    mock_store_category_repository.rename.assert_awaited_once_with(local_org_id, CATEGORY_ID, "Kött och chark")


def test_update_unknown_store_category_is_404(client, mock_store_category_repository, local_auth_header):
    resp = client.put(f"/api/v1/store-categories/{CATEGORY_ID}", json={"name": "Chark"}, headers=local_auth_header)

    assert resp.status_code == 404
    assert resp.headers["content-type"] == "application/problem+json"


def test_update_store_category_to_a_taken_name_is_409(client, mock_store_category_repository, local_auth_header):
    mock_store_category_repository.rename.side_effect = DuplicateNameError

    resp = client.put(f"/api/v1/store-categories/{CATEGORY_ID}", json={"name": "Mejeri"}, headers=local_auth_header)

    assert resp.status_code == 409
    assert resp.json()["code"] == "duplicateName"


def test_update_store_category_with_an_id_that_is_not_a_uuid_is_422(
    client, mock_store_category_repository, local_auth_header
):
    resp = client.put("/api/v1/store-categories/cat-chark", json={"name": "Chark"}, headers=local_auth_header)

    assert resp.status_code == 422
    mock_store_category_repository.rename.assert_not_awaited()


@pytest.mark.parametrize("method", ["POST", "PUT"])
def test_store_category_name_is_trimmed_before_its_length_is_checked(
    client, mock_store_category_repository, local_auth_header, local_org_id, method
):
    name = "Chark " + "x" * 94
    mock_store_category_repository.create.return_value = StoredStoreCategory(id=CATEGORY_ID, name=name)
    mock_store_category_repository.rename.return_value = StoredStoreCategory(id=CATEGORY_ID, name=name)
    url = "/api/v1/store-categories" + ("" if method == "POST" else f"/{CATEGORY_ID}")

    resp = client.request(method, url, json={"name": f"   {name}  "}, headers=local_auth_header)

    assert resp.status_code == (201 if method == "POST" else 200)
    assert resp.json()["name"] == name
    if method == "POST":
        mock_store_category_repository.create.assert_awaited_once_with(local_org_id, name)
    else:
        mock_store_category_repository.rename.assert_awaited_once_with(local_org_id, CATEGORY_ID, name)


# TODO(#169): the store order route is a stub until the implementation, which replaces this test with its own.
def test_update_store_category_order_stub_answers_501_not_the_id_route(
    client, mock_store_category_repository, local_auth_header
):
    resp = client.put("/api/v1/store-categories/order", json={"ids": []}, headers=local_auth_header)

    # 501 from the stub, not 422 from /{storeCategoryId} refusing "order" as a UUID.
    assert resp.status_code == 501
    assert resp.headers["content-type"] == "application/problem+json"
    mock_store_category_repository.rename.assert_not_awaited()
