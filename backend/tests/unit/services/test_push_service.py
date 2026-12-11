"""PushService with a mocked repository and sender: which subscriptions are accepted, and the test push's counts."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.generated.models import PushSubscription
from app.generated.models import TestPushResult as PushResult  # not collected as a test class
from app.repositories.protocols import StoredPushSubscription
from app.services.household import Household
from app.services.push import TEST_MESSAGE, PushService
from app.services.web_push import PushOutcome
from tests.push_helpers import subscription_body

HOUSEHOLD = Household(id="org_unit_1", user_id="user_unit_1")


def _repo(stored: list[StoredPushSubscription] | None = None) -> MagicMock:
    repo = MagicMock()
    repo.upsert = AsyncMock()
    repo.list_for_household = AsyncMock(return_value=stored or [])
    repo.delete = AsyncMock()
    return repo


def _sender(outcomes: list[PushOutcome] | None = None) -> MagicMock:
    sender = MagicMock()
    sender.send_many = AsyncMock(return_value=outcomes or [])
    return sender


def _subscription(endpoint: str, **keys: str) -> PushSubscription:
    body = subscription_body(endpoint)
    body["keys"] |= keys
    return PushSubscription.model_validate(body)


# ── subscribe ───────────────────────────────────────────


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://web.push.apple.com/QGuQyavXutnMH0Wp9u3Gp2Q5",
        "https://fcm.googleapis.com/fcm/send/dX1:APA91b",
        "https://updates.push.services.mozilla.com/wpush/v2/gAAAAA",
        "https://wns2-db5p.notify.windows.com/w/?token=BQYAAA",
        "https://fcm.googleapis.com:443/fcm/send/dX1",
    ],
)
async def test_subscribe_stores_endpoints_on_known_push_services(endpoint):
    repo = _repo()
    subscription = _subscription(endpoint)

    await PushService(repo, _sender()).subscribe(HOUSEHOLD, subscription)

    repo.upsert.assert_awaited_once_with(
        household_id="org_unit_1",
        user_id="user_unit_1",
        endpoint=endpoint,
        p256dh=subscription.keys.p256dh,
        auth=subscription.keys.auth,
    )


@pytest.mark.parametrize(
    ("endpoint", "named_host"),
    [
        ("http://fcm.googleapis.com/fcm/send/x", "fcm.googleapis.com"),  # not https
        ("https://example.com/push", "example.com"),
        ("https://fcm.googleapis.com.example.com/x", "fcm.googleapis.com.example.com"),
        ("https://evilpush.apple.com.example.com/x", "evilpush.apple.com.example.com"),
        ("https://192.168.1.10/push", "192.168.1.10"),
        ("https://fcm.googleapis.com:8443/x", "fcm.googleapis.com"),  # another port
        ("https://user@fcm.googleapis.com/x", "fcm.googleapis.com"),  # credentials
        ("not a url", "?"),
    ],
)
async def test_subscribe_refuses_other_endpoints_with_422(endpoint, named_host):
    repo = _repo()

    with pytest.raises(HTTPException) as exc_info:
        await PushService(repo, _sender()).subscribe(HOUSEHOLD, _subscription(endpoint))

    assert exc_info.value.status_code == 422
    assert exc_info.value.detail == (
        f"The push subscription's endpoint must be an https URL on a known push service, not {named_host}."
    )
    repo.upsert.assert_not_awaited()


async def test_subscribe_refuses_an_endpoint_that_cannot_be_parsed():
    with pytest.raises(HTTPException) as exc_info:
        await PushService(_repo(), _sender()).subscribe(HOUSEHOLD, _subscription("https://[::1/x"))

    assert exc_info.value.status_code == 422
    assert exc_info.value.detail == "The push subscription's endpoint is not a URL."


async def test_subscribe_accepts_extra_origins_only_as_given():
    repo = _repo()
    service = PushService(repo, _sender(), extra_origins=["http://fake-push:8080"])

    await service.subscribe(HOUSEHOLD, _subscription("http://fake-push:8080/push/ok-1"))
    with pytest.raises(HTTPException):
        await service.subscribe(HOUSEHOLD, _subscription("http://fake-push:9999/push/ok-1"))

    repo.upsert.assert_awaited_once()


@pytest.mark.parametrize(
    "p256dh",
    [
        "not-a-key",
        "BAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",  # not on the curve
        # The same point compressed (33 bytes). Valid P-256, but not what browsers send or pywebpush accepts.
        "AphEiV4XPXN8UNnCE5eXKVZursBG4PqXeqxjGYeahMsz",
    ],
)
async def test_subscribe_refuses_a_p256dh_that_is_not_an_uncompressed_key(p256dh):
    with pytest.raises(HTTPException) as exc_info:
        await PushService(_repo(), _sender()).subscribe(
            HOUSEHOLD, _subscription("https://fcm.googleapis.com/x", p256dh=p256dh)
        )

    assert exc_info.value.status_code == 422
    assert exc_info.value.detail == "The push subscription's keys.p256dh is not a P-256 public key."


@pytest.mark.parametrize("auth", ["AAAA", "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"])
async def test_subscribe_refuses_an_auth_secret_that_is_not_16_bytes(auth):
    with pytest.raises(HTTPException) as exc_info:
        await PushService(_repo(), _sender()).subscribe(
            HOUSEHOLD, _subscription("https://fcm.googleapis.com/x", auth=auth)
        )

    assert exc_info.value.status_code == 422
    assert exc_info.value.detail == "The push subscription's keys.auth is not a 16-byte secret."


# ── send_test ───────────────────────────────────────────


def _stored(sub_id: int) -> StoredPushSubscription:
    return StoredPushSubscription(id=sub_id, endpoint=f"https://fcm.googleapis.com/{sub_id}", p256dh="k", auth="a")


async def test_send_test_counts_outcomes_and_deletes_gone_subscriptions():
    stored = [_stored(1), _stored(2), _stored(3), _stored(4)]
    repo = _repo(stored)
    sender = _sender([PushOutcome.SENT, PushOutcome.GONE, PushOutcome.FAILED, PushOutcome.GONE])

    result = await PushService(repo, sender).send_test(HOUSEHOLD)

    assert result == PushResult(sent=1, removed=2, failed=1)
    repo.list_for_household.assert_awaited_once_with("org_unit_1")
    sender.send_many.assert_awaited_once_with(stored, TEST_MESSAGE)
    repo.delete.assert_awaited_once_with([2, 4])


async def test_send_test_with_no_subscriptions_sends_nothing():
    repo = _repo([])

    result = await PushService(repo, _sender([])).send_test(HOUSEHOLD)

    assert result == PushResult(sent=0, removed=0, failed=0)
    repo.delete.assert_awaited_once_with([])


def test_test_message_is_what_the_service_worker_shows():
    assert TEST_MESSAGE.to_json() == (
        '{"title": "Foodie", "body": "Testnotis: push fungerar på den här enheten.", "url": "/"}'
    )
