"""The store category endpoints through the router, with real auth and a mocked repository."""

import uuid

import pytest

from app.repositories.protocols import DuplicateNameError, StoredStoreCategory

CATEGORY_ID = uuid.UUID("3f6c2a8e-5b1d-4c7e-9a0f-2d4b6e8c1a35")
CHARK = StoredStoreCategory(id=CATEGORY_ID, name="Chark")
MEJERI = StoredStoreCategory(id=uuid.UUID("9b2e4d6f-1a3c-4e5b-8d7f-0c2a4e6b8d1f"), name="Mejeri")
FRUKT = StoredStoreCategory(id=uuid.UUID("0d1c2b3a-4e5f-4a6b-8c7d-9e0f1a2b3c4d"), name="Frukt")
ORDER = "/api/v1/store-categories/order"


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
    # The order's lock first, so a create and a reorder at the same moment take turns.
    assert [c[0] for c in mock_store_category_repository.mock_calls] == ["lock_order", "create"]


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


# ── The store order ─────────────────


def test_update_store_category_order_saves_it_and_returns_the_categories_in_it(
    client, mock_store_category_repository, local_auth_header, local_org_id
):
    repo = mock_store_category_repository
    repo.list_for_household.side_effect = [[CHARK, MEJERI, FRUKT], [FRUKT, CHARK, MEJERI]]
    ids = [str(FRUKT.id), str(CHARK.id), str(MEJERI.id)]

    resp = client.put(ORDER, json={"ids": ids}, headers=local_auth_header)

    assert resp.status_code == 200
    assert [c["id"] for c in resp.json()] == ids
    assert resp.json()[0] == {"id": str(FRUKT.id), "name": "Frukt"}
    repo.set_order.assert_awaited_once_with(local_org_id, [FRUKT.id, CHARK.id, MEJERI.id])
    # Locked before the categories are read, so a category added meanwhile is either seen or goes after this order.
    assert [c[0] for c in repo.mock_calls] == ["lock_order", "list_for_household", "set_order", "list_for_household"]
    repo.lock_order.assert_awaited_once_with(local_org_id)
    repo.rename.assert_not_awaited()


def test_update_store_category_order_of_a_household_without_categories_is_an_empty_list(
    client, mock_store_category_repository, local_auth_header
):
    resp = client.put(ORDER, json={"ids": []}, headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.parametrize(
    ("ids", "detail"),
    [
        ([CHARK.id], f"Missing: {MEJERI.id}."),
        ([CHARK.id, MEJERI.id, FRUKT.id], f"Unknown: {FRUKT.id}."),
        ([CHARK.id, MEJERI.id, CHARK.id], f"Listed twice: {CHARK.id}."),
        ([MEJERI.id, FRUKT.id], f"Missing: {CHARK.id}. Unknown: {FRUKT.id}."),
        ([], f"Missing: {CHARK.id}, {MEJERI.id}."),
    ],
)
def test_update_store_category_order_that_is_not_every_category_once_is_422(
    client, mock_store_category_repository, local_auth_header, ids, detail
):
    mock_store_category_repository.list_for_household.return_value = [CHARK, MEJERI]

    resp = client.put(ORDER, json={"ids": [str(i) for i in ids]}, headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.headers["content-type"] == "application/problem+json"
    body = resp.json()
    assert body["detail"] == f"The order must list each of the household's store categories once. {detail}"
    assert "code" not in body
    mock_store_category_repository.set_order.assert_not_awaited()


@pytest.mark.parametrize(
    "body",
    [{}, {"ids": None}, {"ids": "x"}, {"ids": ["not-a-uuid"]}, {"ids": [1]}, {"ids": [{"id": str(CATEGORY_ID)}]}],
)
def test_update_store_category_order_with_a_malformed_body_is_422(
    client, mock_store_category_repository, local_auth_header, body
):
    resp = client.put(ORDER, json=body, headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.headers["content-type"] == "application/problem+json"
    mock_store_category_repository.lock_order.assert_not_awaited()
    mock_store_category_repository.set_order.assert_not_awaited()


def test_order_is_not_taken_as_a_store_category_id(client, mock_store_category_repository, local_auth_header):
    # /order is registered before /{storeCategoryId}. Were it after, "order" would be refused as a UUID (422).
    resp = client.put(ORDER, json={"name": "Chark"}, headers=local_auth_header)

    assert resp.status_code == 422
    assert "ids" in resp.json()["detail"]
    mock_store_category_repository.rename.assert_not_awaited()
