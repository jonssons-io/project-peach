"""The walking skeleton end to end: compose stack, Liquibase seed, auth and Problem JSON."""

import httpx
import pytest

from tests.integration.live_api_utils import base_url, request


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=10.0) as http_client:
        yield http_client


def test_health_is_open(client):
    resp = request(client, "GET", "/health")

    assert resp.status_code == 200
    # The version is `local`, or the sha- tag CI builds the image with; request() checks its pattern.
    assert resp.json()["status"] == "ok"


def test_status_reads_the_seeded_row(client, local_auth_header):
    resp = request(client, "GET", "/api/v1/status", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == {"value": "Hello from Peach"}


def test_status_without_token_is_401_problem_json(client):
    resp = request(client, "GET", "/api/v1/status")

    assert resp.status_code == 401
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["title"] == "Unauthorized"


def test_status_with_invalid_token_is_401_problem_json(client):
    resp = request(client, "GET", "/api/v1/status", headers={"Authorization": "Bearer not-a-jwt"})

    assert resp.status_code == 401
    assert resp.json()["detail"] == "Invalid authentication token."


def test_unknown_route_is_404_problem_json(client, local_auth_header):
    # Not in the contract, so checked by hand rather than with request().
    resp = client.get("/api/v1/does-not-exist", headers=local_auth_header)

    assert resp.status_code == 404
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json() == {"status": 404, "title": "Not Found", "detail": "Not Found"}


def test_cors_allows_the_frontend_origin(client, local_auth_header):
    resp = client.get("/api/v1/status", headers=local_auth_header | {"Origin": "http://localhost:5173"})

    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
