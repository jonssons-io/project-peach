"""Households end to end: the active organization in the token, the 403 without one, and the households row."""

import asyncio
import os
import uuid

import asyncpg
import httpx
import pytest

from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=10.0) as http_client:
        yield http_client


def _household_rows(household_id: str) -> int:
    async def count() -> int:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            return await connection.fetchval("SELECT count(*) FROM households WHERE id = $1", household_id)
        finally:
            await connection.close()

    return asyncio.run(count())


def _auth(secret: str, user_id: str, org_id: str | None) -> dict[str, str]:
    return {"Authorization": f"Bearer {mint_local_token(secret, user_id, org_id)}"}


def test_valid_token_without_household_is_403_problem_json(client, local_auth_header_without_org):
    resp = request(client, "GET", "/api/v1/status", headers=local_auth_header_without_org)

    assert resp.status_code == 403
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["detail"] == "No active household. Select or create a household first."


def test_first_request_creates_the_household_once(client, local_jwt_secret):
    org_id = f"org_it_{uuid.uuid4().hex}"
    assert _household_rows(org_id) == 0

    first = request(client, "GET", "/api/v1/status", headers=_auth(local_jwt_secret, "user_it_a", org_id))
    second_member = request(client, "GET", "/api/v1/status", headers=_auth(local_jwt_secret, "user_it_b", org_id))

    assert first.status_code == 200
    assert second_member.status_code == 200
    assert _household_rows(org_id) == 1
