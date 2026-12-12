"""The join link endpoints through the routers, with real auth, a mocked repository and a fake Clerk."""

from datetime import UTC, datetime

import pytest

from app.repositories.protocols import StoredJoinLink
from app.services.join_links import hash_token

EXPIRES = datetime(2026, 12, 19, 10, 15, tzinfo=UTC)
TOKEN = "Xk3v9QeYbN2pL7wRt0sH5mJcA8uFzD1gE4iK6oVyBqW"


def _link(household_id: str, token: str = TOKEN) -> StoredJoinLink:
    return StoredJoinLink(household_id=household_id, token_hash=hash_token(token), expires_at=EXPIRES)


# ── The household's link ────────────────────────────────


def test_create_answers_201_with_the_token_and_stores_only_its_hash(
    client, mock_join_link_repository, local_auth_header, local_org_id, local_user_id
):
    mock_join_link_repository.replace.return_value = EXPIRES

    resp = client.post("/api/v1/household/join-link", headers=local_auth_header)

    assert resp.status_code == 201
    body = resp.json()
    assert body["expiresAt"] == "2026-12-19T10:15:00Z"
    assert len(body["token"]) == 43
    mock_join_link_repository.replace.assert_awaited_once_with(
        household_id=local_org_id, user_id=local_user_id, token_hash=hash_token(body["token"])
    )


def test_get_answers_the_expiry_without_a_token(client, mock_join_link_repository, local_auth_header, local_org_id):
    mock_join_link_repository.get_working_for_household.return_value = _link(local_org_id)

    resp = client.get("/api/v1/household/join-link", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == {"expiresAt": "2026-12-19T10:15:00Z"}
    mock_join_link_repository.get_working_for_household.assert_awaited_once_with(local_org_id)


def test_get_without_a_link_is_404_problem_json(client, local_auth_header):
    resp = client.get("/api/v1/household/join-link", headers=local_auth_header)

    assert resp.status_code == 404
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json() == {"status": 404, "title": "Not Found", "detail": "The household has no join link."}


def test_delete_answers_204(client, mock_join_link_repository, local_auth_header, local_org_id):
    resp = client.delete("/api/v1/household/join-link", headers=local_auth_header)

    assert resp.status_code == 204
    assert resp.content == b""
    mock_join_link_repository.delete.assert_awaited_once_with(local_org_id)


@pytest.mark.parametrize("method", ["GET", "POST", "DELETE"])
def test_the_household_link_needs_an_active_household(client, method, local_auth_header_without_org):
    resp = client.request(method, "/api/v1/household/join-link", headers=local_auth_header_without_org)

    assert resp.status_code == 403


# ── Opening a link: no active household needed ──────────


@pytest.mark.parametrize("with_org", [False, True])
def test_preview_works_with_or_without_an_active_household(
    client, mock_join_link_repository, fake_clerk, local_auth_header, local_auth_header_without_org, with_org
):
    fake_clerk.organizations["org_partner"] = "Jonssons"
    mock_join_link_repository.get_working.return_value = _link("org_partner")
    headers = local_auth_header if with_org else local_auth_header_without_org

    resp = client.post("/api/v1/join-links/preview", headers=headers, json={"token": TOKEN})

    assert resp.status_code == 200
    assert resp.json() == {
        "organizationId": "org_partner",
        "householdName": "Jonssons",
        "expiresAt": "2026-12-19T10:15:00Z",
    }
    mock_join_link_repository.get_working.assert_awaited_once_with(hash_token(TOKEN), lock=False)
    mock_join_link_repository.mark_used.assert_not_awaited()


def test_accept_without_an_active_household_joins_and_uses_the_link(
    client, mock_join_link_repository, fake_clerk, local_auth_header_without_org, local_user_id
):
    fake_clerk.organizations["org_partner"] = "Jonssons"
    mock_join_link_repository.get_working.return_value = _link("org_partner")

    resp = client.post("/api/v1/join-links/accept", headers=local_auth_header_without_org, json={"token": TOKEN})

    assert resp.status_code == 200
    assert resp.json() == {"organizationId": "org_partner", "householdName": "Jonssons"}
    assert fake_clerk.added == [("org_partner", local_user_id)]
    mock_join_link_repository.get_working.assert_awaited_once_with(hash_token(TOKEN), lock=True)
    mock_join_link_repository.mark_used.assert_awaited_once_with(household_id="org_partner", user_id=local_user_id)


def test_accept_from_another_household_joins_without_touching_it(
    client, mock_join_link_repository, mock_household_repository, fake_clerk, local_auth_header, local_user_id
):
    fake_clerk.organizations["org_partner"] = "Jonssons"
    mock_join_link_repository.get_working.return_value = _link("org_partner")

    resp = client.post("/api/v1/join-links/accept", headers=local_auth_header, json={"token": TOKEN})

    assert resp.status_code == 200
    assert fake_clerk.added == [("org_partner", local_user_id)]
    mock_household_repository.ensure.assert_not_awaited()
    mock_household_repository.delete.assert_not_awaited()


@pytest.mark.parametrize("path", ["/api/v1/join-links/preview", "/api/v1/join-links/accept"])
def test_an_unknown_token_is_404_problem_json(client, path, local_auth_header_without_org):
    resp = client.post(path, headers=local_auth_header_without_org, json={"token": "cut-off-link"})

    assert resp.status_code == 404
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json() == {
        "status": 404,
        "title": "Not Found",
        "detail": "This join link doesn't work. Ask for a new one.",
    }


@pytest.mark.parametrize("path", ["/api/v1/join-links/preview", "/api/v1/join-links/accept"])
@pytest.mark.parametrize("body", [None, {}, {"token": ""}, {"token": 43}, {"token": "x" * 201}])
def test_a_missing_or_malformed_body_is_422(client, path, body, local_auth_header_without_org):
    resp = client.post(path, headers=local_auth_header_without_org, json=body)

    assert resp.status_code == 422
    assert resp.headers["content-type"] == "application/problem+json"


@pytest.mark.parametrize("path", ["/api/v1/join-links/preview", "/api/v1/join-links/accept"])
def test_opening_a_link_needs_a_session_token(client, path):
    assert client.post(path, json={"token": TOKEN}).status_code == 401


def test_clerk_down_is_500_problem_json(client, mock_join_link_repository, fake_clerk, local_auth_header_without_org):
    mock_join_link_repository.get_working.return_value = _link("org_partner")
    fake_clerk.down = True

    resp = client.post("/api/v1/join-links/accept", headers=local_auth_header_without_org, json={"token": TOKEN})

    assert resp.status_code == 500
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["detail"] == "Couldn't reach the sign-in service. Try again."
    mock_join_link_repository.mark_used.assert_not_awaited()


def test_the_token_is_never_logged(client, mock_join_link_repository, fake_clerk, local_auth_header, caplog):
    caplog.set_level("DEBUG")
    mock_join_link_repository.replace.return_value = EXPIRES
    fake_clerk.organizations["org_partner"] = "Jonssons"
    mock_join_link_repository.get_working.return_value = _link("org_partner")

    made = client.post("/api/v1/household/join-link", headers=local_auth_header).json()["token"]
    client.post("/api/v1/join-links/preview", headers=local_auth_header, json={"token": TOKEN})
    client.post("/api/v1/join-links/accept", headers=local_auth_header, json={"token": TOKEN})
    fake_clerk.down = True
    client.post("/api/v1/join-links/accept", headers=local_auth_header, json={"token": TOKEN})

    assert caplog.records
    for token in (made, TOKEN):
        assert token not in caplog.text
