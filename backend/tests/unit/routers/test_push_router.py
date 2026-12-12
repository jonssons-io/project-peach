"""The push endpoints through the router, with real auth, a mocked repository and a mocked sender."""

from unittest.mock import AsyncMock

import pytest

from app.repositories.protocols import StoredPushSubscription
from app.services.web_push import PushOutcome
from tests.push_helpers import subscription_body

ENDPOINT = "https://web.push.apple.com/QGuQyavXutnMH0Wp9u3Gp2Q5"


def test_create_push_subscription_stores_it_for_the_household(
    client, mock_push_subscription_repository, local_auth_header, local_user_id, local_org_id
):
    body = subscription_body(ENDPOINT)

    resp = client.post("/api/v1/push/subscriptions", json=body, headers=local_auth_header)

    assert resp.status_code == 204
    assert resp.content == b""
    mock_push_subscription_repository.upsert.assert_awaited_once_with(
        household_id=local_org_id,
        user_id=local_user_id,
        endpoint=ENDPOINT,
        p256dh=body["keys"]["p256dh"],
        auth=body["keys"]["auth"],
    )


def test_create_push_subscription_accepts_a_body_without_expiration_time(
    client, mock_push_subscription_repository, local_auth_header
):
    body = subscription_body(ENDPOINT)
    del body["expirationTime"]

    assert client.post("/api/v1/push/subscriptions", json=body, headers=local_auth_header).status_code == 204


@pytest.mark.parametrize(
    ("change", "field"),
    [
        (lambda b: b.pop("endpoint"), "endpoint"),
        (lambda b: b.pop("keys"), "keys"),
        (lambda b: b["keys"].pop("auth"), "keys.auth"),
        (lambda b: b.update(endpoint="https://fcm.googleapis.com/" + "x" * 2048), "endpoint"),
        (lambda b: b.update(expirationTime="1700000000000"), "expirationTime"),
        (lambda b: b.update(expirationTime=True), "expirationTime"),
        (lambda b: b["keys"].update(auth=12345), "keys.auth"),
    ],
)
def test_create_push_subscription_with_invalid_body_is_422_problem_json(
    client, mock_push_subscription_repository, local_auth_header, change, field
):
    body = subscription_body(ENDPOINT)
    change(body)

    resp = client.post("/api/v1/push/subscriptions", json=body, headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.headers["content-type"] == "application/problem+json"
    assert field in resp.json()["detail"]
    mock_push_subscription_repository.upsert.assert_not_awaited()


def test_create_push_subscription_on_unknown_push_service_is_422_problem_json(
    client, mock_push_subscription_repository, local_auth_header
):
    resp = client.post(
        "/api/v1/push/subscriptions",
        json=subscription_body("https://192.168.1.2:9120/api"),
        headers=local_auth_header,
    )

    assert resp.status_code == 422
    assert resp.json() == {
        "status": 422,
        "title": "Unprocessable Entity",
        "detail": "The push subscription's endpoint must be an https URL on a known push service, not 192.168.1.2.",
    }
    mock_push_subscription_repository.upsert.assert_not_awaited()


def test_create_push_subscription_without_household_is_403(
    client, mock_push_subscription_repository, local_auth_header_without_org
):
    resp = client.post(
        "/api/v1/push/subscriptions", json=subscription_body(ENDPOINT), headers=local_auth_header_without_org
    )

    assert resp.status_code == 403
    assert resp.headers["content-type"] == "application/problem+json"
    mock_push_subscription_repository.upsert.assert_not_awaited()


def test_send_test_push_reports_outcomes_and_removes_gone_subscriptions(
    client, mock_push_subscription_repository, mock_push_sender, local_auth_header, local_org_id
):
    stored = [StoredPushSubscription(id=i, endpoint=f"{ENDPOINT}{i}", p256dh="k", auth="a") for i in (7, 8, 9)]
    mock_push_subscription_repository.list_for_household = AsyncMock(return_value=stored)
    mock_push_sender.send_many = AsyncMock(return_value=[PushOutcome.SENT, PushOutcome.GONE, PushOutcome.FAILED])

    resp = client.post("/api/v1/push/test", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == {"sent": 1, "removed": 1, "failed": 1}
    mock_push_subscription_repository.list_for_household.assert_awaited_once_with(local_org_id)
    mock_push_subscription_repository.delete.assert_awaited_once_with([8])


def test_send_test_push_with_no_devices_sends_nothing(client, mock_push_sender, local_auth_header):
    resp = client.post("/api/v1/push/test", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == {"sent": 0, "removed": 0, "failed": 0}


def test_send_test_push_without_token_is_401(client, mock_push_sender):
    resp = client.post("/api/v1/push/test")

    assert resp.status_code == 401
    mock_push_sender.send_many.assert_not_called()
