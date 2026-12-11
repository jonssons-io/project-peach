"""
Web push end to end: storing subscriptions in the database, and test pushes through pywebpush to the fake push service
in local compose (tests/integration/fake_push_service.py). Every test uses its own household.
"""

import asyncio
import os
import uuid

import asyncpg
import httpx
import pytest

from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request
from tests.push_helpers import browser_keys, subscription_body

# The fake push service's origin inside the compose network, as LOCAL_PUSH_SERVICE_ORIGINS lists it.
FAKE_PUSH = "http://fake-push:8080"


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


@pytest.fixture
def household(local_jwt_secret) -> tuple[str, dict[str, str]]:
    """A new household, and the auth header of a member."""
    org_id = f"org_it_{uuid.uuid4().hex}"
    return org_id, {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_push', org_id)}"}


def _fetch(query: str, *args):
    async def run():
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            return await connection.fetch(query, *args)
        finally:
            await connection.close()

    return asyncio.run(run())


def _rows(org_id: str) -> list:
    return _fetch(
        "SELECT endpoint, user_id, p256dh, auth, created_at, updated_at FROM push_subscriptions"
        " WHERE household_id = $1 ORDER BY id",
        org_id,
    )


def _endpoint(kind: str) -> str:
    return f"{FAKE_PUSH}/push/{kind}-{uuid.uuid4().hex}"


def _subscribe(client, headers, endpoint, keys=None) -> httpx.Response:
    body = subscription_body(endpoint, keys)
    return request(client, "POST", "/api/v1/push/subscriptions", headers=headers, json=body)


def test_subscribing_stores_the_subscription_for_the_household(client, household):
    org_id, headers = household
    endpoint = _endpoint("ok")
    keys = browser_keys()

    resp = _subscribe(client, headers, endpoint, keys)

    assert resp.status_code == 204
    [row] = _rows(org_id)
    assert (row["endpoint"], row["user_id"], row["p256dh"], row["auth"]) == (
        endpoint,
        "user_it_push",
        keys.p256dh,
        keys.auth,
    )


def test_subscribing_the_same_endpoint_again_updates_the_row(client, household, local_jwt_secret):
    org_id, headers = household
    endpoint = _endpoint("ok")
    _subscribe(client, headers, endpoint)
    [first] = _rows(org_id)

    # The other member subscribes the same device again, with new keys.
    other_member = {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_other', org_id)}"}
    new_keys = browser_keys()
    assert _subscribe(client, other_member, endpoint, new_keys).status_code == 204

    [row] = _rows(org_id)
    assert (row["user_id"], row["p256dh"], row["auth"]) == ("user_it_other", new_keys.p256dh, new_keys.auth)
    assert row["created_at"] == first["created_at"]
    assert row["updated_at"] > first["updated_at"]


def test_subscribing_an_unknown_push_service_is_422_problem_json(client, household):
    org_id, headers = household

    resp = _subscribe(client, headers, "https://example.com/push/1")

    assert resp.status_code == 422
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["detail"] == (
        "The push subscription's endpoint must be an https URL on a known push service, not example.com."
    )
    assert _rows(org_id) == []


def test_subscribing_with_bad_keys_is_422_problem_json(client, household):
    org_id, headers = household
    body = subscription_body(_endpoint("ok"))
    body["keys"]["auth"] = "AAAA"

    resp = request(client, "POST", "/api/v1/push/subscriptions", headers=headers, json=body)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "The push subscription's keys.auth is not a 16-byte secret."
    assert _rows(org_id) == []


def test_test_push_reaches_the_households_devices_and_removes_gone_ones(client, household):
    org_id, headers = household
    endpoints = {kind: _endpoint(kind) for kind in ("ok", "gone", "missing", "broken")}
    for endpoint in endpoints.values():
        assert _subscribe(client, headers, endpoint).status_code == 204

    first = request(client, "POST", "/api/v1/push/test", headers=headers)

    # "ok" passed the fake push service's checks: aes128gcm, a TTL, and a VAPID token for it with our key.
    assert first.status_code == 200
    assert first.json() == {"sent": 1, "removed": 2, "failed": 1}
    assert [row["endpoint"] for row in _rows(org_id)] == [endpoints["ok"], endpoints["broken"]]

    second = request(client, "POST", "/api/v1/push/test", headers=headers)

    assert second.json() == {"sent": 1, "removed": 0, "failed": 1}


def test_test_push_only_reaches_the_own_household(client, household, local_jwt_secret):
    _, headers = household
    _subscribe(client, headers, _endpoint("ok"))
    other_household = {
        "Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_x', f'org_it_{uuid.uuid4().hex}')}"
    }

    resp = request(client, "POST", "/api/v1/push/test", headers=other_household)

    assert resp.status_code == 200
    assert resp.json() == {"sent": 0, "removed": 0, "failed": 0}


def test_push_endpoints_need_a_household(client, local_auth_header_without_org):
    subscribe = _subscribe(client, local_auth_header_without_org, _endpoint("ok"))
    test_push = request(client, "POST", "/api/v1/push/test", headers=local_auth_header_without_org)

    assert (subscribe.status_code, test_push.status_code) == (403, 403)


def test_push_endpoints_need_a_token(client):
    assert request(client, "POST", "/api/v1/push/test").status_code == 401
