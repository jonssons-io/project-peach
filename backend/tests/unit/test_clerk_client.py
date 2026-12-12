"""HttpClerkClient against a mocked transport: the requests it sends and how it reads Clerk's answers."""

from __future__ import annotations

import json

import httpx
import pytest

from app.clerk import ClerkError, ClerkOrganization, GoogleToken, HttpClerkClient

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


# ── Google tokens for the dinner calendar ──────────────

CALENDAR_SCOPES = [
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
]


def _token(token: str = "ya29.secret", scopes: list[str] | None = None) -> dict:
    return {
        "object": "oauth_access_token",
        "external_account_id": "eac_1",
        "provider_user_id": "1234",
        "token": token,
        "expires_at": 1797000000,
        "provider": "oauth_google",
        "public_metadata": {},
        "label": None,
        "scopes": CALENDAR_SCOPES if scopes is None else scopes,
    }


async def test_google_token_asks_for_the_users_google_token_and_reads_its_scopes():
    client, sent = _client(lambda r: httpx.Response(200, json=[_token()]))

    token = await client.google_token("user_1")

    assert token == GoogleToken(token="ya29.secret", scopes=frozenset(CALENDAR_SCOPES))
    assert str(sent[0].url) == "https://api.clerk.test/v1/users/user_1/oauth_access_tokens/oauth_google"
    assert sent[0].headers["authorization"] == f"Bearer {SECRET}"


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, json=[]),  # no Google account
        httpx.Response(404, json={"errors": [{"code": "resource_not_found"}]}),  # no such user
        httpx.Response(400, json={"errors": [{"code": "oauth_token_retrieval_error"}]}),  # refresh refused
        httpx.Response(422, json={"errors": [{"code": "form_param_value_invalid"}]}),
    ],
)
async def test_google_token_is_none_when_clerk_has_no_token_to_give(response):
    client, _ = _client(lambda r: response)

    assert await client.google_token("user_1") is None


async def test_google_token_without_scopes_has_none():
    body = _token()
    del body["scopes"]
    client, _ = _client(lambda r: httpx.Response(200, json=[body]))

    token = await client.google_token("user_1")

    assert token is not None
    assert token.scopes == frozenset()


async def test_google_token_waits_and_asks_again_while_clerk_refreshes_it(monkeypatch):
    monkeypatch.setattr("app.clerk.TOKEN_LOCKED_WAIT_SECONDS", 0)
    answers = [
        httpx.Response(409, json={"errors": [{"code": "resource_locked"}]}),
        httpx.Response(200, json=[_token()]),
    ]
    client, sent = _client(lambda r: answers.pop(0))

    assert await client.google_token("user_1") is not None
    assert len(sent) == 2


async def test_google_token_still_locked_after_the_retries_is_a_clerk_error(monkeypatch):
    monkeypatch.setattr("app.clerk.TOKEN_LOCKED_WAIT_SECONDS", 0)
    client, sent = _client(lambda r: httpx.Response(409, json={"errors": [{"code": "resource_locked"}]}))

    with pytest.raises(ClerkError):
        await client.google_token("user_1")
    assert len(sent) == 4


@pytest.mark.parametrize(
    "response",
    [httpx.Response(500, json={"errors": []}), httpx.Response(200, json={"not": "a list"}), httpx.Response(200)],
)
async def test_google_token_on_a_clerk_failure_is_a_clerk_error(response):
    client, _ = _client(lambda r: response)

    with pytest.raises(ClerkError):
        await client.google_token("user_1")


async def test_google_token_never_logs_the_token(caplog):
    client, _ = _client(lambda r: httpx.Response(500, json={"errors": [{"code": "x", "message": "ya29.secret"}]}))

    with pytest.raises(ClerkError):
        await client.google_token("user_1")
    assert "ya29.secret" not in caplog.text
