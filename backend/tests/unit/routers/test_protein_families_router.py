"""The protein family endpoints through the router, with real auth and a mocked repository."""

import uuid

import pytest

from app.repositories.protocols import DuplicateNameError, InUseError, ProteinFamilyFields, StoredProteinFamily
from app.services.protein_families import is_single_emoji

FAMILY_ID = uuid.UUID("5d8a1f3c-2b7e-4c9a-8e6f-1a2b3c4d5e6f")
FLASK = StoredProteinFamily(id=FAMILY_ID, name="Fläsk", emoji="🐷")
FLASK_JSON = {"id": str(FAMILY_ID), "name": "Fläsk", "emoji": "🐷"}
URL = "/api/v1/protein-families"


def test_list_protein_families_returns_the_households_families(
    client, mock_protein_family_repository, local_auth_header, local_org_id
):
    mock_protein_family_repository.list_for_household.return_value = [FLASK]

    resp = client.get(URL, headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == [FLASK_JSON]
    mock_protein_family_repository.list_for_household.assert_awaited_once_with(local_org_id)


def test_create_protein_family_trims_and_returns_201(
    client, mock_protein_family_repository, local_auth_header, local_org_id
):
    mock_protein_family_repository.create.return_value = FLASK

    resp = client.post(URL, json={"name": " Fläsk  ", "emoji": " 🐷 "}, headers=local_auth_header)

    assert resp.status_code == 201
    assert resp.json() == FLASK_JSON
    mock_protein_family_repository.create.assert_awaited_once_with(
        local_org_id, ProteinFamilyFields(name="Fläsk", emoji="🐷")
    )


def test_create_protein_family_trims_a_name_before_checking_its_length(
    client, mock_protein_family_repository, local_auth_header, local_org_id
):
    name = "Fläsk" + "x" * 95
    mock_protein_family_repository.create.return_value = StoredProteinFamily(id=FAMILY_ID, name=name, emoji="🐷")

    resp = client.post(URL, json={"name": f"  {name}\t", "emoji": "🐷"}, headers=local_auth_header)

    assert resp.status_code == 201
    mock_protein_family_repository.create.assert_awaited_once_with(local_org_id, ProteinFamilyFields(name, "🐷"))


@pytest.mark.parametrize(
    ("body", "detail"),
    [
        ({"name": "", "emoji": "🐷"}, "name"),
        ({"name": "   ", "emoji": "🐷"}, "name"),
        ({"name": "x" * 101, "emoji": "🐷"}, "name"),
        ({"name": 42, "emoji": "🐷"}, "name"),
        ({"emoji": "🐷"}, "name"),
        ({"name": "Fläsk"}, "emoji"),
        ({"name": "Fläsk", "emoji": ""}, "emoji"),
        ({"name": "Fläsk", "emoji": "  "}, "emoji"),
        ({"name": "Fläsk", "emoji": "🐷🐮"}, "emoji must be exactly one emoji."),
        ({"name": "Fläsk", "emoji": "gris"}, "emoji must be exactly one emoji."),
        ({"name": "Fläsk", "emoji": "x" * 17}, "emoji"),
        ({"name": "Fläsk", "emoji": "🇸🇪"}, "emoji must be exactly one emoji."),
    ],
)
def test_create_protein_family_with_invalid_fields_is_422(
    client, mock_protein_family_repository, local_auth_header, body, detail
):
    resp = client.post(URL, json=body, headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.headers["content-type"] == "application/problem+json"
    assert detail in resp.json()["detail"]
    mock_protein_family_repository.create.assert_not_awaited()


def test_create_protein_family_with_a_taken_name_is_409(client, mock_protein_family_repository, local_auth_header):
    mock_protein_family_repository.create.side_effect = DuplicateNameError

    resp = client.post(URL, json={"name": "fläsk", "emoji": "🐷"}, headers=local_auth_header)

    assert resp.status_code == 409
    assert resp.json()["code"] == "duplicateName"
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["detail"] == "A protein family named fläsk already exists."


def test_update_protein_family_replaces_its_name_and_emoji(
    client, mock_protein_family_repository, local_auth_header, local_org_id, calendar_sync
):
    mock_protein_family_repository.update.return_value = StoredProteinFamily(id=FAMILY_ID, name="Gris", emoji="🐖")

    resp = client.put(f"{URL}/{FAMILY_ID}", json={"name": "Gris", "emoji": "🐖"}, headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == {"id": str(FAMILY_ID), "name": "Gris", "emoji": "🐖"}
    mock_protein_family_repository.update.assert_awaited_once_with(
        local_org_id, FAMILY_ID, ProteinFamilyFields(name="Gris", emoji="🐖")
    )
    calendar_sync.wake.assert_called_once_with(local_org_id)  # its emoji is in its recipes' calendar entries


def test_update_unknown_protein_family_is_404(client, mock_protein_family_repository, local_auth_header):
    resp = client.put(f"{URL}/{FAMILY_ID}", json={"name": "Gris", "emoji": "🐖"}, headers=local_auth_header)

    assert resp.status_code == 404
    assert resp.json()["detail"] == "Protein family not found."


def test_update_protein_family_to_a_taken_name_is_409(client, mock_protein_family_repository, local_auth_header):
    mock_protein_family_repository.update.side_effect = DuplicateNameError

    resp = client.put(f"{URL}/{FAMILY_ID}", json={"name": "Nöt", "emoji": "🐮"}, headers=local_auth_header)

    assert resp.status_code == 409
    assert resp.json()["code"] == "duplicateName"


def test_update_protein_family_with_two_emojis_is_422(client, mock_protein_family_repository, local_auth_header):
    resp = client.put(f"{URL}/{FAMILY_ID}", json={"name": "Gris", "emoji": "🐖🐷"}, headers=local_auth_header)

    assert resp.status_code == 422
    mock_protein_family_repository.update.assert_not_awaited()


def test_delete_protein_family_is_204(client, mock_protein_family_repository, local_auth_header, local_org_id):
    mock_protein_family_repository.delete.return_value = True

    resp = client.delete(f"{URL}/{FAMILY_ID}", headers=local_auth_header)

    assert resp.status_code == 204
    assert resp.content == b""
    mock_protein_family_repository.delete.assert_awaited_once_with(local_org_id, FAMILY_ID)


def test_delete_unknown_protein_family_is_404(client, mock_protein_family_repository, local_auth_header):
    resp = client.delete(f"{URL}/{FAMILY_ID}", headers=local_auth_header)

    assert resp.status_code == 404
    assert resp.headers["content-type"] == "application/problem+json"


def test_delete_protein_family_that_ingredients_are_in_is_409(
    client, mock_protein_family_repository, local_auth_header
):
    mock_protein_family_repository.delete.side_effect = InUseError

    resp = client.delete(f"{URL}/{FAMILY_ID}", headers=local_auth_header)

    assert resp.status_code == 409
    assert resp.json()["code"] == "inUse"
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["detail"] == "Ingredients are in this protein family. Move them to another family first."


@pytest.mark.parametrize("method", ["put", "delete"])
def test_protein_family_id_that_is_not_a_uuid_is_422(client, mock_protein_family_repository, local_auth_header, method):
    kwargs = {"json": {"name": "Gris", "emoji": "🐖"}} if method == "put" else {}

    resp = client.request(method.upper(), f"{URL}/fam-flask", headers=local_auth_header, **kwargs)

    assert resp.status_code == 422
    mock_protein_family_repository.update.assert_not_awaited()
    mock_protein_family_repository.delete.assert_not_awaited()


@pytest.mark.parametrize(
    ("value", "single"),
    [
        ("🐷", True),
        ("🧑‍🍳", True),  # joined from three code points
        ("👍🏽", True),  # with a skin tone
        ("❤️", True),  # with a variation selector
        ("👩🏻‍❤️‍💋‍👨🏼", True),  # ten code points
        ("🐷🐮", False),
        ("🇸🇪", False),  # regional indicators aren't pictographic, as in the frontend
        ("1️⃣", False),
        ("a", False),
        ("", False),
    ],
)
def test_is_single_emoji(value, single):
    assert is_single_emoji(value) is single
