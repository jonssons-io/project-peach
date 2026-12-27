"""
WebPushSender with real pywebpush, against a local aiohttp server standing in for the push service.

The server checks what a real push service would: the VAPID token's signature, audience and subject, and that the
payload decrypts with the device's keys.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field

import http_ece
import jwt
import pytest
from aiohttp import web
from cryptography.hazmat.primitives.asymmetric import ec
from multidict import CIMultiDict

from app.repositories.protocols import StoredPushSubscription
from app.services.web_push import PushMessage, PushOutcome, WebPushSender
from app.vapid import b64url_decode, generate_key_pair
from tests.push_helpers import BrowserKeys, browser_keys

SUBJECT = "https://peach.example.com"
MESSAGE = PushMessage(title="Foodie", body="Tina ut laxen 🐟", url="/plan")


@dataclass
class FakePushService:
    origin: str
    # Status to answer per path; 201 by default.
    statuses: dict[str, int] = field(default_factory=dict)
    delay_seconds: dict[str, float] = field(default_factory=dict)
    requests: list[tuple[str, CIMultiDict[str], bytes]] = field(default_factory=list)

    async def handle(self, request: web.Request) -> web.Response:
        body = await request.read()
        self.requests.append((request.path, request.headers.copy(), body))
        await asyncio.sleep(self.delay_seconds.get(request.path, 0))
        return web.Response(status=self.statuses.get(request.path, 201))


@asynccontextmanager
async def _running_push_service() -> AsyncIterator[FakePushService]:
    service = FakePushService(origin="")
    app = web.Application()
    app.router.add_post("/{tail:.*}", service.handle)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    service.origin = f"http://127.0.0.1:{runner.addresses[0][1]}"
    try:
        yield service
    finally:
        await runner.cleanup()


@pytest.fixture
async def push_service() -> AsyncIterator[FakePushService]:
    async with _running_push_service() as service:
        yield service


@pytest.fixture
def vapid_keys() -> tuple[str, str]:
    return generate_key_pair()


def _stored(sub_id: int, endpoint: str, keys: BrowserKeys) -> StoredPushSubscription:
    return StoredPushSubscription(id=sub_id, endpoint=endpoint, p256dh=keys.p256dh, auth=keys.auth)


def _decrypt(body: bytes, keys: BrowserKeys) -> dict:
    return json.loads(http_ece.decrypt(body, private_key=keys.private_key, auth_secret=keys.auth_secret))


async def test_push_is_encrypted_for_the_device_and_signed_with_our_vapid_key(push_service, vapid_keys):
    private_key, public_key = vapid_keys
    device = browser_keys()
    sender = WebPushSender(private_key=private_key, subject=SUBJECT, ttl_seconds=600)

    outcomes = await sender.send_many([_stored(1, f"{push_service.origin}/push/abc", device)], MESSAGE)

    assert outcomes == [PushOutcome.SENT]
    [(path, headers, body)] = push_service.requests
    assert path == "/push/abc"
    assert headers["Content-Encoding"] == "aes128gcm"
    assert headers["TTL"] == "600"
    assert headers["Urgency"] == "high"
    # The payload is the JSON frontend/public/sw.js reads, readable only with the device's keys.
    assert _decrypt(body, device) == {"title": "Foodie", "body": "Tina ut laxen 🐟", "url": "/plan"}
    # Authorization: vapid t=<ES256 JWT>, k=<our public key>
    scheme, _, params = headers["Authorization"].partition(" ")
    assert scheme == "vapid"
    vapid = dict(part.strip().split("=", 1) for part in params.split(","))
    assert vapid["k"] == public_key
    verifying_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b64url_decode(public_key))
    claims = jwt.decode(vapid["t"], verifying_key, algorithms=["ES256"], audience=push_service.origin)
    assert claims["sub"] == SUBJECT


async def test_each_push_service_gets_its_own_audience(vapid_keys):
    # pywebpush writes `aud` into the claims it's given, so a shared claims dict would sign the second push for the
    # first push service. Two servers on different ports have different origins.
    async with AsyncExitStack() as stack:
        services = [await stack.enter_async_context(_running_push_service()) for _ in range(2)]
        private_key, public_key = vapid_keys
        sender = WebPushSender(private_key=private_key, subject=SUBJECT)
        subs = [_stored(i, f"{s.origin}/push/{i}", browser_keys()) for i, s in enumerate(services)]

        assert await sender.send_many(subs, MESSAGE) == [PushOutcome.SENT, PushOutcome.SENT]

        verifying_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b64url_decode(public_key))
        for service in services:
            [(_, headers, _)] = service.requests
            token = dict(p.strip().split("=", 1) for p in headers["Authorization"][len("vapid ") :].split(","))["t"]
            jwt.decode(token, verifying_key, algorithms=["ES256"], audience=service.origin)


@pytest.mark.parametrize(
    ("status", "outcome"),
    [
        (201, PushOutcome.SENT),
        (202, PushOutcome.SENT),
        (404, PushOutcome.GONE),
        (410, PushOutcome.GONE),
        (400, PushOutcome.FAILED),
        (403, PushOutcome.FAILED),  # for example a VAPID key that doesn't match the subscription
        (413, PushOutcome.FAILED),
        (429, PushOutcome.FAILED),
        (500, PushOutcome.FAILED),
    ],
)
async def test_push_service_status_becomes_an_outcome(push_service, vapid_keys, status, outcome):
    push_service.statuses["/push/x"] = status
    sender = WebPushSender(private_key=vapid_keys[0], subject=SUBJECT)

    assert await sender.send_many([_stored(1, f"{push_service.origin}/push/x", browser_keys())], MESSAGE) == [outcome]


async def test_outcomes_keep_the_order_of_the_subscriptions(push_service, vapid_keys):
    push_service.statuses |= {"/push/gone": 410, "/push/broken": 500}
    push_service.delay_seconds["/push/ok"] = 0.2  # answers last, but its outcome stays first
    sender = WebPushSender(private_key=vapid_keys[0], subject=SUBJECT)
    subs = [
        _stored(i, f"{push_service.origin}/push/{name}", browser_keys())
        for i, name in enumerate(["ok", "gone", "broken"])
    ]

    assert await sender.send_many(subs, MESSAGE) == [PushOutcome.SENT, PushOutcome.GONE, PushOutcome.FAILED]


async def test_a_slow_push_service_is_failed_after_the_timeout(push_service, vapid_keys):
    push_service.delay_seconds["/push/slow"] = 2
    sender = WebPushSender(private_key=vapid_keys[0], subject=SUBJECT, timeout_seconds=0.2)

    outcomes = await sender.send_many([_stored(1, f"{push_service.origin}/push/slow", browser_keys())], MESSAGE)

    assert outcomes == [PushOutcome.FAILED]


async def test_an_unreachable_push_service_is_failed(vapid_keys):
    sender = WebPushSender(private_key=vapid_keys[0], subject=SUBJECT, timeout_seconds=1)

    outcomes = await sender.send_many([_stored(1, "http://127.0.0.1:9/push/x", browser_keys())], MESSAGE)

    assert outcomes == [PushOutcome.FAILED]


async def test_a_subscription_with_unusable_keys_fails_without_stopping_the_others(push_service, vapid_keys):
    good = _stored(1, f"{push_service.origin}/push/good", browser_keys())
    bad = StoredPushSubscription(id=2, endpoint=f"{push_service.origin}/push/bad", p256dh="AAAA", auth="AAAA")
    sender = WebPushSender(private_key=vapid_keys[0], subject=SUBJECT)

    assert await sender.send_many([bad, good], MESSAGE) == [PushOutcome.FAILED, PushOutcome.SENT]
    assert [path for path, _, _ in push_service.requests] == ["/push/good"]


async def test_no_subscriptions_sends_nothing(vapid_keys):
    assert await WebPushSender(private_key=vapid_keys[0], subject=SUBJECT).send_many([], MESSAGE) == []


async def test_a_message_can_set_its_own_time_to_live_and_urgency_and_the_others_keep_theirs(push_service, vapid_keys):
    device = browser_keys()
    sender = WebPushSender(private_key=vapid_keys[0], subject=SUBJECT)
    subscription = _stored(1, f"{push_service.origin}/push/abc", device)

    await sender.send_many([subscription], PushMessage(title="A", body="B", ttl_seconds=86400, urgency="normal"))
    await sender.send_many([subscription], MESSAGE)

    patient, usual = push_service.requests
    assert (patient[1]["TTL"], patient[1]["Urgency"]) == ("86400", "normal")
    assert _decrypt(patient[2], device) == {"title": "A", "body": "B", "url": "/"}  # they are not for the device
    assert (usual[1]["TTL"], usual[1]["Urgency"]) == ("3600", "high")
