"""GET /api/v1/status through the router, with real auth and a mocked repository."""

from unittest.mock import AsyncMock

from sqlalchemy.exc import OperationalError


def test_get_status_returns_value_from_repository(client, mock_status_repository, local_auth_header):
    mock_status_repository.get_value = AsyncMock(return_value="Hello from the test")

    resp = client.get("/api/v1/status", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == {"value": "Hello from the test"}
    mock_status_repository.get_value.assert_awaited_once()


def test_get_status_without_token_is_401_problem_json(client, mock_status_repository):
    resp = client.get("/api/v1/status")

    assert resp.status_code == 401
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.headers["www-authenticate"] == "Bearer"
    assert resp.json() == {"status": 401, "title": "Unauthorized", "detail": "Missing Bearer token."}
    mock_status_repository.get_value.assert_not_called()


def test_get_status_missing_row_is_500_problem_json(client, mock_status_repository, local_auth_header):
    mock_status_repository.get_value = AsyncMock(return_value=None)

    resp = client.get("/api/v1/status", headers=local_auth_header)

    assert resp.status_code == 500
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["detail"] == "Status row is missing from the database."


def test_get_status_database_error_is_500_problem_json(client, mock_status_repository, local_auth_header):
    mock_status_repository.get_value = AsyncMock(side_effect=OperationalError("SELECT 1", {}, Exception("down")))

    resp = client.get("/api/v1/status", headers=local_auth_header)

    assert resp.status_code == 500
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json() == {"status": 500, "title": "Internal Server Error", "detail": "Database error occurred."}
