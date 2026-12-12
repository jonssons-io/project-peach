"""Every error is Problem JSON: our HTTPExceptions, Starlette's 404 and 405, 422 and unhandled 500s."""

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import Query

from app.generated.models import ProblemCode
from app.main import app
from app.services.errors import conflict, unprocessable

APP_DIR = Path(__file__).resolve().parents[2] / "app"


@pytest.fixture
def temporary_routes() -> Iterator[None]:
    """Routes that only exist for these tests: one with a required query parameter, one that crashes."""

    async def needs_count(count: int = Query()) -> dict:
        return {"count": count}

    async def crashes() -> dict:
        raise RuntimeError("boom")

    async def conflicts() -> dict:
        raise conflict("Ingredient is still used by freezer packs: 2.", code=ProblemCode.IN_USE)

    async def refuses_with_a_code() -> dict:
        raise unprocessable("A rule with a code.", code=ProblemCode.DUPLICATE_NAME)

    before = list(app.router.routes)
    app.add_api_route("/__tests__/needs-count", needs_count)
    app.add_api_route("/__tests__/crashes", crashes)
    app.add_api_route("/__tests__/conflicts", conflicts)
    app.add_api_route("/__tests__/refuses-with-a-code", refuses_with_a_code)
    try:
        yield
    finally:
        app.router.routes[:] = before


def _assert_problem(resp, status: int, title: str, code: str | None = None) -> dict:
    assert resp.status_code == status
    assert resp.headers["content-type"] == "application/problem+json"
    body = resp.json()
    # code is optional but not nullable in the contract: an error without one leaves the key out.
    assert set(body) == ({"status", "title", "detail"} | ({"code"} if code else set()))
    assert body.get("code") == code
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


def test_conflict_is_409_problem_json_with_its_code(client, temporary_routes):
    body = _assert_problem(client.get("/__tests__/conflicts"), 409, "Conflict", code="inUse")
    assert body["detail"] == "Ingredient is still used by freezer packs: 2."


def test_unprocessable_can_carry_a_code(client, temporary_routes):
    _assert_problem(client.get("/__tests__/refuses-with-a-code"), 422, "Unprocessable Entity", code="duplicateName")


def test_every_409_goes_through_conflict_so_it_has_a_code():
    # The contract gives every 409 a code, and conflict() requires one. A 409 built by hand would have none.
    by_hand = re.compile(r"HTTP_409|status_code=409|ProblemError\(\s*409")
    offenders = [
        str(path.relative_to(APP_DIR))
        for path in APP_DIR.rglob("*.py")
        if "generated" not in path.parts and path.name != "errors.py" and by_hand.search(path.read_text())
    ]
    assert offenders == []
