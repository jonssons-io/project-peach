"""POST /webhooks/clerk with the household repository mocked: signature first, then the event."""

import json
import time

import pytest

from app.clerk_webhook import sign
from app.config import settings


def _signed(payload: dict | bytes, *, timestamp: int | None = None, message_id: str = "msg_unit") -> dict:
    body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    sent_at = str(int(time.time()) if timestamp is None else timestamp)
    signature = sign(settings.clerk_webhook_signing_key, message_id, sent_at, body)
    return {
        "content": body,
        "headers": {
            "svix-id": message_id,
            "svix-timestamp": sent_at,
            "svix-signature": f"v1,{signature}",
            "content-type": "application/json",
        },
    }


def _organization_deleted(org_id: str = "org_gone") -> dict:
    return {
        "type": "organization.deleted",
        "object": "event",
        "data": {"id": org_id, "object": "organization", "deleted": True},
        "timestamp": 1765500000000,
        "instance_id": "ins_unit",
    }


def _assert_400(resp, detail: str) -> None:
    assert resp.status_code == 400
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json() == {"status": 400, "title": "Bad Request", "detail": detail}


def test_organization_deleted_deletes_the_household_without_a_session_token(client, mock_household_repository):
    resp = client.post("/webhooks/clerk", **_signed(_organization_deleted("org_gone")))

    assert resp.status_code == 204
    assert resp.content == b""
    mock_household_repository.delete.assert_awaited_once_with("org_gone")


def test_an_unknown_or_already_deleted_household_is_still_204(client, mock_household_repository):
    mock_household_repository.delete.return_value = False

    resp = client.post("/webhooks/clerk", **_signed(_organization_deleted()))

    assert resp.status_code == 204


@pytest.mark.parametrize("event_type", ["organization.created", "organizationMembership.deleted", "user.deleted"])
def test_other_events_are_acknowledged_and_ignored(client, mock_household_repository, event_type):
    resp = client.post("/webhooks/clerk", **_signed({"type": event_type, "data": {"id": "org_or_user"}}))

    assert resp.status_code == 204
    mock_household_repository.delete.assert_not_awaited()


def test_a_wrong_signature_is_400_and_changes_nothing(client, mock_household_repository):
    request = _signed(_organization_deleted())
    request["headers"]["svix-signature"] = "v1,bm90IHRoZSBzaWduYXR1cmU="

    _assert_400(client.post("/webhooks/clerk", **request), "Invalid webhook signature.")
    mock_household_repository.delete.assert_not_awaited()


def test_a_body_changed_after_signing_is_400(client, mock_household_repository):
    request = _signed(_organization_deleted("org_a"))
    request["content"] = json.dumps(_organization_deleted("org_b")).encode()

    _assert_400(client.post("/webhooks/clerk", **request), "Invalid webhook signature.")
    mock_household_repository.delete.assert_not_awaited()


def test_an_unsigned_call_is_400_even_with_a_session_token(client, mock_household_repository, local_auth_header):
    resp = client.post("/webhooks/clerk", json=_organization_deleted(), headers=local_auth_header)

    _assert_400(resp, "Missing webhook signature headers.")
    mock_household_repository.delete.assert_not_awaited()


def test_an_old_delivery_is_400(client, mock_household_repository):
    request = _signed(_organization_deleted(), timestamp=int(time.time()) - 600)

    _assert_400(client.post("/webhooks/clerk", **request), "Webhook timestamp is too far from the server's clock.")
    mock_household_repository.delete.assert_not_awaited()


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b"[]",
        json.dumps({"data": {"id": "org_x"}}).encode(),
        json.dumps({"type": "organization.deleted"}).encode(),
        json.dumps({"type": "organization.deleted", "data": {"object": "organization"}}).encode(),
        json.dumps({"type": "organization.deleted", "data": {"id": ""}}).encode(),
    ],
)
def test_a_signed_body_that_isnt_a_usable_clerk_event_is_400(client, mock_household_repository, body):
    _assert_400(client.post("/webhooks/clerk", **_signed(body)), "The webhook body isn't a Clerk event.")
    mock_household_repository.delete.assert_not_awaited()


def test_a_database_error_is_500_so_clerk_retries(client, mock_household_repository):
    mock_household_repository.delete.side_effect = RuntimeError("database down")

    resp = client.post("/webhooks/clerk", **_signed(_organization_deleted()))

    assert resp.status_code == 500
    assert resp.headers["content-type"] == "application/problem+json"
