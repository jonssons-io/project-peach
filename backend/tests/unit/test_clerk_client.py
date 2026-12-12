"""HttpClerkClient against a mocked transport: the requests it sends and how it reads Clerk's answers."""

from __future__ import annotations

import json

import httpx
import pytest

from app.clerk import ClerkError, ClerkOrganization, HttpClerkClient

SECRET = "sk_test_clerk_client"


def _client(handler) -> tuple[HttpClerkClient, list[httpx.Request]]:
    sent: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return handler(request)

    client = HttpClerkClient(secret_key=SECRET, base_url="https://api.clerk.test/v1/")
    client.transport = httpx.MockTransport(record)
    return client, sent


def _membership(user_id: str) -> dict:
    return {"object": "organization_membership", "role": "org:admin", "public_user_data": {"user_id": user_id}}


async def test_get_organization_sends_the_secret_key_and_reads_the_name():
    client, sent = _client(lambda r: httpx.Response(200, json={"object": "organization", "id": "org_1", "name": "J"}))

    assert await client.get_organization("org_1") == ClerkOrganization(id="org_1", name="J")
    assert str(sent[0].url) == "https://api.clerk.test/v1/organizations/org_1"
    assert sent[0].headers["authorization"] == f"Bearer {SECRET}"


async def test_an_unknown_organization_is_none():
    client, _ = _client(lambda r: httpx.Response(404, json={"errors": [{"code": "resource_not_found"}]}))

    assert await client.get_organization("org_gone") is None


async def test_an_organization_found_by_slug_instead_of_id_is_none():
    # Clerk's path takes an id or a slug; only the exact id counts.
    client, _ = _client(lambda r: httpx.Response(200, json={"id": "org_other", "name": "Slugged"}))

    assert await client.get_organization("org_1") is None


async def test_is_member_filters_by_user_and_checks_the_answer_itself():
    def handler(request):
        assert request.url.params["user_id"] == "user_1"
        return httpx.Response(200, json={"data": [_membership("user_1")], "total_count": 1})

    client, _ = _client(handler)

    assert await client.is_member("org_1", "user_1") is True


async def test_is_member_ignores_other_users_if_clerk_ignored_the_filter():
    client, _ = _client(lambda r: httpx.Response(200, json={"data": [_membership("user_2")], "total_count": 1}))

    assert await client.is_member("org_1", "user_1") is False


async def test_add_admin_posts_the_user_with_the_admin_role():
    client, sent = _client(lambda r: httpx.Response(200, json=_membership("user_1")))

    await client.add_admin("org_1", "user_1")

    assert sent[0].method == "POST"
    assert str(sent[0].url) == "https://api.clerk.test/v1/organizations/org_1/memberships"
    assert json.loads(sent[0].content) == {"user_id": "user_1", "role": "org:admin"}


@pytest.mark.parametrize("status", [400, 403, 422, 500, 503])
async def test_any_other_answer_is_a_clerk_error(status, caplog):
    body = {"errors": [{"code": "some_code", "message": "Secret message", "long_message": "x"}]}
    client, _ = _client(lambda r: httpx.Response(status, json=body))

    for call in (client.get_organization("org_1"), client.is_member("org_1", "u"), client.add_admin("org_1", "u")):
        with pytest.raises(ClerkError):
            await call
    assert "some_code" in caplog.text
    assert "Secret message" not in caplog.text
    assert SECRET not in caplog.text


async def test_a_timeout_is_a_clerk_error_without_the_secret_in_the_log(caplog):
    def handler(request):
        raise httpx.ReadTimeout("timed out", request=request)

    client, _ = _client(handler)

    with pytest.raises(ClerkError):
        await client.add_admin("org_1", "user_1")
    assert "ReadTimeout" in caplog.text
    assert SECRET not in caplog.text


@pytest.mark.parametrize("body", [b"not json", b"[]", b'{"id": "org_1"}'])
async def test_an_answer_we_cannot_read_is_a_clerk_error(body):
    client, _ = _client(lambda r: httpx.Response(200, content=body))

    with pytest.raises(ClerkError):
        await client.get_organization("org_1")
