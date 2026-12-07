"""Every error is Problem JSON: our HTTPExceptions, Starlette's 404 and 405, 422 and unhandled 500s."""

from collections.abc import Iterator

import pytest
from fastapi import Query

from app.main import app


@pytest.fixture
def temporary_routes() -> Iterator[None]:
    """Routes that only exist for these tests: one with a required query parameter, one that crashes."""

    async def needs_count(count: int = Query()) -> dict:
        return {"count": count}

    async def crashes() -> dict:
        raise RuntimeError("boom")

    before = list(app.router.routes)
    app.add_api_route("/__tests__/needs-count", needs_count)
    app.add_api_route("/__tests__/crashes", crashes)
    try:
        yield
    finally:
        app.router.routes[:] = before


def _assert_problem(resp, status: int, title: str) -> dict:
    assert resp.status_code == status
    assert resp.headers["content-type"] == "application/problem+json"
    body = resp.json()
    assert set(body) == {"status", "title", "detail"}
    assert body["status"] == status
    assert body["title"] == title
    return body


def test_unknown_route_is_404_problem_json(client):
    body = _assert_problem(client.get("/api/v1/nope"), 404, "Not Found")
    assert body["detail"] == "Not Found"


def test_wrong_method_is_405_problem_json(client):
    _assert_problem(client.post("/health"), 405, "Method Not Allowed")


def test_validation_error_is_422_problem_json(client, temporary_routes):
    body = _assert_problem(client.get("/__tests__/needs-count?count=many"), 422, "Unprocessable Entity")
    assert body["detail"] == "Invalid request: field query.count is missing or invalid."


def test_unhandled_exception_is_500_problem_json_with_cors_headers(client, temporary_routes):
    resp = client.get("/__tests__/crashes", headers={"Origin": "http://localhost:5173"})

    body = _assert_problem(resp, 500, "Internal Server Error")
    assert body["detail"] == "Internal server error."
    assert resp.headers["access-control-allow-origin"] == "http://localhost:5173"
