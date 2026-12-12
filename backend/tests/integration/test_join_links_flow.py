"""
Joining a household with a join link, end to end: the API, its database, and the fake Clerk in local compose
(tests/integration/fake_clerk_service.py). Every response is checked against openapi/peach.yaml.

The fake Clerk's naming rules: every organization id exists, named `Household <id>`, except `org_gone_…` (404) and
`org_broken_…` (500). `user_member_…` users are members of every organization; `user_slow_…` users take 1.5 seconds
to add, which the race tests use to overlap two requests.
"""

import asyncio
import datetime
import hashlib
import os
import threading
import time
import uuid

import asyncpg
import httpx
import pytest

from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request

ACCEPT = "/api/v1/join-links/accept"
PREVIEW = "/api/v1/join-links/preview"
LINK = "/api/v1/household/join-link"


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


def _query(query: str, *args):
    async def run():
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            return await connection.fetch(query, *args)
        finally:
            await connection.close()

    return asyncio.run(run())


def _id(kind: str) -> str:
    return f"{kind}_{uuid.uuid4().hex}"


def _headers(secret: str, user_id: str, org_id: str | None) -> dict[str, str]:
    return {"Authorization": f"Bearer {mint_local_token(secret, user_id, org_id)}"}


def _household(secret: str, org_kind: str = "org_it") -> tuple[str, dict[str, str]]:
    """A household and its member's headers."""
    org_id = _id(org_kind)
    return org_id, _headers(secret, _id("user_member"), org_id)


def _make_link(client, headers) -> dict:
    resp = request(client, "POST", LINK, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _accept(client, headers, token: str) -> httpx.Response:
    return request(client, "POST", ACCEPT, headers=headers, json={"token": token})


# ── A member's link ─────────────────────────────────────


def test_make_read_and_turn_off_a_link(client, local_jwt_secret):
    org_id, headers = _household(local_jwt_secret)

    assert request(client, "GET", LINK, headers=headers).status_code == 404
    made = _make_link(client, headers)
    read = request(client, "GET", LINK, headers=headers)

    assert read.status_code == 200
    assert read.json() == {"expiresAt": made["expiresAt"]}
    assert "token" not in read.json()

    turned_off = request(client, "DELETE", LINK, headers=headers)
    assert turned_off.status_code == 204
    assert request(client, "GET", LINK, headers=headers).status_code == 404
    assert request(client, "DELETE", LINK, headers=headers).status_code == 204
    joiner = _headers(local_jwt_secret, _id("user_it"), None)
    assert _accept(client, joiner, made["token"]).status_code == 404


def test_only_the_tokens_hash_is_stored_and_it_expires_in_7_days(client, local_jwt_secret):
    org_id, headers = _household(local_jwt_secret)
    made = _make_link(client, headers)

    row = _query("SELECT token_hash, created_at, expires_at FROM join_links WHERE household_id = $1", org_id)[0]

    assert bytes(row["token_hash"]) == hashlib.sha256(made["token"].encode()).digest()
    assert row["expires_at"] - row["created_at"] == datetime.timedelta(days=7)
    assert made["expiresAt"].endswith("Z")
    stored = _query("SELECT * FROM join_links WHERE household_id = $1", org_id)[0]
    assert made["token"] not in repr(dict(stored))


def test_a_new_link_replaces_the_old_one(client, local_jwt_secret):
    org_id, headers = _household(local_jwt_secret)
    old = _make_link(client, headers)
    new = _make_link(client, headers)
    joiner = _headers(local_jwt_secret, _id("user_it"), None)

    assert old["token"] != new["token"]
    assert request(client, "POST", PREVIEW, headers=joiner, json={"token": old["token"]}).status_code == 404
    assert _accept(client, joiner, old["token"]).status_code == 404
    assert _accept(client, joiner, new["token"]).status_code == 200
    assert _query("SELECT count(*) FROM join_links WHERE household_id = $1", org_id)[0][0] == 1


def test_the_household_link_needs_an_active_household(client, local_jwt_secret):
    no_org = _headers(local_jwt_secret, _id("user_it"), None)

    for method in ("GET", "POST", "DELETE"):
        assert request(client, method, LINK, headers=no_org).status_code == 403


# ── Preview and accept ──────────────────────────────────


def test_a_new_user_without_a_household_previews_and_joins(client, local_jwt_secret):
    org_id, headers = _household(local_jwt_secret)
    made = _make_link(client, headers)
    joiner_id = _id("user_it")
    joiner = _headers(local_jwt_secret, joiner_id, None)

    preview = request(client, "POST", PREVIEW, headers=joiner, json={"token": made["token"]})
    assert preview.status_code == 200
    assert preview.json() == {
        "organizationId": org_id,
        "householdName": f"Household {org_id}",
        "expiresAt": made["expiresAt"],
    }
    assert request(client, "GET", LINK, headers=headers).status_code == 200, "a preview doesn't use the link up"

    joined = _accept(client, joiner, made["token"])

    # 200 from the fake Clerk's add also proves the role: it refuses anything but org:admin.
    assert joined.status_code == 200
    assert joined.json() == {"organizationId": org_id, "householdName": f"Household {org_id}"}
    row = _query("SELECT used_by_user_id, used_at FROM join_links WHERE household_id = $1", org_id)[0]
    assert row["used_by_user_id"] == joiner_id
    assert row["used_at"] is not None
    assert request(client, "GET", LINK, headers=headers).status_code == 404


def test_someone_with_another_household_joins_and_keeps_it(client, local_jwt_secret):
    org_id, headers = _household(local_jwt_secret)
    own_org = _id("org_it")
    joiner_id = _id("user_it")
    joiner = _headers(local_jwt_secret, joiner_id, own_org)
    assert request(client, "GET", "/api/v1/settings", headers=joiner).status_code == 200
    made = _make_link(client, headers)

    assert _accept(client, joiner, made["token"]).json()["organizationId"] == org_id
    assert _query("SELECT count(*) FROM households WHERE id = $1", own_org)[0][0] == 1


def test_a_link_works_once(client, local_jwt_secret):
    _, headers = _household(local_jwt_secret)
    made = _make_link(client, headers)

    assert _accept(client, _headers(local_jwt_secret, _id("user_it"), None), made["token"]).status_code == 200
    third = _headers(local_jwt_secret, _id("user_it"), None)
    for path in (PREVIEW, ACCEPT):
        resp = request(client, "POST", path, headers=third, json={"token": made["token"]})
        assert resp.status_code == 404
        assert resp.json()["detail"] == "This join link doesn't work. Ask for a new one."


def test_an_existing_member_gets_200_and_the_link_is_not_used_up(client, local_jwt_secret):
    org_id, headers = _household(local_jwt_secret)
    made = _make_link(client, headers)

    joined = _accept(client, headers, made["token"])

    assert joined.status_code == 200
    assert joined.json()["organizationId"] == org_id
    assert request(client, "GET", LINK, headers=headers).status_code == 200
    assert _query("SELECT used_at FROM join_links WHERE household_id = $1", org_id)[0]["used_at"] is None


def test_an_expired_link_is_404(client, local_jwt_secret):
    org_id, headers = _household(local_jwt_secret)
    made = _make_link(client, headers)
    _query(
        "UPDATE join_links SET created_at = created_at - interval '7 days', expires_at = now() - interval '1 second'"
        " WHERE household_id = $1",
        org_id,
    )
    joiner = _headers(local_jwt_secret, _id("user_it"), None)

    assert request(client, "GET", LINK, headers=headers).status_code == 404
    assert request(client, "POST", PREVIEW, headers=joiner, json={"token": made["token"]}).status_code == 404
    assert _accept(client, joiner, made["token"]).status_code == 404


@pytest.mark.parametrize("token", ["cut-off", "A" * 43, "Ö" * 10])
def test_unknown_and_malformed_tokens_are_404(client, local_jwt_secret, token):
    joiner = _headers(local_jwt_secret, _id("user_it"), None)

    for path in (PREVIEW, ACCEPT):
        assert request(client, "POST", path, headers=joiner, json={"token": token}).status_code == 404


def test_an_organization_gone_from_clerk_is_404(client, local_jwt_secret):
    _, headers = _household(local_jwt_secret, "org_gone")
    made = _make_link(client, headers)
    joiner = _headers(local_jwt_secret, _id("user_it"), None)

    assert request(client, "POST", PREVIEW, headers=joiner, json={"token": made["token"]}).status_code == 404
    assert _accept(client, joiner, made["token"]).status_code == 404


def test_clerk_failing_is_500_and_the_link_still_works(client, local_jwt_secret):
    org_id, headers = _household(local_jwt_secret, "org_broken")
    made = _make_link(client, headers)
    joiner = _headers(local_jwt_secret, _id("user_it"), None)

    resp = _accept(client, joiner, made["token"])

    assert resp.status_code == 500
    assert resp.json()["detail"] == "Couldn't reach the sign-in service. Try again."
    assert _query("SELECT used_at FROM join_links WHERE household_id = $1", org_id)[0]["used_at"] is None


# ── Races ───────────────────────────────────────────────


def _in_background(call) -> tuple[threading.Thread, dict]:
    result: dict = {}

    def run():
        with httpx.Client(base_url=base_url(), timeout=30.0) as own_client:
            result["response"] = call(own_client)

    thread = threading.Thread(target=run)
    thread.start()
    time.sleep(0.5)  # the slow accept now holds the link's row lock, waiting on the fake Clerk
    return thread, result


def test_two_people_accepting_at_once_one_joins_and_one_gets_404(client, local_jwt_secret):
    org_id, headers = _household(local_jwt_secret)
    made = _make_link(client, headers)
    slow_id = _id("user_slow")

    thread, first = _in_background(lambda c: _accept(c, _headers(local_jwt_secret, slow_id, None), made["token"]))
    second = _accept(client, _headers(local_jwt_secret, _id("user_it"), None), made["token"])
    thread.join()

    assert first["response"].status_code == 200
    assert second.status_code == 404
    assert _query("SELECT used_by_user_id FROM join_links WHERE household_id = $1", org_id)[0][0] == slow_id


def test_turning_a_link_off_during_an_accept_waits_for_it(client, local_jwt_secret):
    org_id, headers = _household(local_jwt_secret)
    made = _make_link(client, headers)

    thread, accepted = _in_background(
        lambda c: _accept(c, _headers(local_jwt_secret, _id("user_slow"), None), made["token"])
    )
    turned_off = request(client, "DELETE", LINK, headers=headers)
    thread.join()

    assert accepted["response"].status_code == 200
    assert turned_off.status_code == 204
    assert _query("SELECT count(*) FROM join_links WHERE household_id = $1", org_id)[0][0] == 0


def test_replacing_a_link_during_an_accept_waits_and_the_new_link_works(client, local_jwt_secret):
    org_id, headers = _household(local_jwt_secret)
    old = _make_link(client, headers)

    thread, accepted = _in_background(
        lambda c: _accept(c, _headers(local_jwt_secret, _id("user_slow"), None), old["token"])
    )
    new = _make_link(client, headers)
    thread.join()

    assert accepted["response"].status_code == 200
    row = _query("SELECT token_hash, used_at FROM join_links WHERE household_id = $1", org_id)[0]
    assert bytes(row["token_hash"]) == hashlib.sha256(new["token"].encode()).digest()
    assert row["used_at"] is None
    assert _accept(client, _headers(local_jwt_secret, _id("user_it"), None), new["token"]).status_code == 200
