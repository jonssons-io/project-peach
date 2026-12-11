"""Push service — storing devices' push subscriptions and sending them a test push."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException, status

from app.generated.models import PushSubscription, PushSubscriptionKeys, TestPushResult
from app.repositories.protocols import PushSubscriptionRepositoryProtocol
from app.services.household import Household
from app.services.web_push import PushMessage, PushOutcome, PushSenderProtocol
from app.vapid import b64url_decode

logger = logging.getLogger(__name__)

# The push services browsers subscribe with. The backend POSTs to a subscription's endpoint, so accepting any URL
# would let a signed-in user make the home server call an address of their choosing, such as one on the LAN.
# An exact host, or a suffix starting with a dot.
KNOWN_PUSH_SERVICE_HOSTS: tuple[str, ...] = (
    "fcm.googleapis.com",  # Chrome, Samsung Internet, Edge and Opera on Android, Chrome on desktop
    ".push.apple.com",  # Safari and Home Screen apps on iPhone, iPad and Mac (web.push.apple.com)
    ".push.services.mozilla.com",  # Firefox (updates.push.services.mozilla.com)
    ".notify.windows.com",  # Edge on Windows
)

TEST_MESSAGE = PushMessage(title="Foodie", body="Testnotis: push fungerar på den här enheten.", url="/")


def is_known_push_service_host(host: str) -> bool:
    host = host.lower().rstrip(".")
    return any(host.endswith(known) if known.startswith(".") else host == known for known in KNOWN_PUSH_SERVICE_HOSTS)


def _unprocessable(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail)


class PushService:
    def __init__(
        self,
        push_repo: PushSubscriptionRepositoryProtocol,
        sender: PushSenderProtocol,
        *,
        extra_origins: Sequence[str] = (),
    ) -> None:
        self._push_repo = push_repo
        self._sender = sender
        self._extra_origins = frozenset(origin.lower() for origin in extra_origins)

    async def subscribe(self, household: Household, subscription: PushSubscription) -> None:
        """Store this device's subscription for the signed-in user, replacing any row with the same endpoint."""
        self._check_endpoint(subscription.endpoint)
        self._check_keys(subscription.keys)
        await self._push_repo.upsert(
            household_id=household.id,
            user_id=household.user_id,
            endpoint=subscription.endpoint,
            p256dh=subscription.keys.p256dh,
            auth=subscription.keys.auth,
        )

    async def send_test(self, household: Household) -> TestPushResult:
        """Send the test message to every device in the household, and delete the subscriptions that are gone."""
        subscriptions = await self._push_repo.list_for_household(household.id)
        outcomes = await self._sender.send_many(subscriptions, TEST_MESSAGE)
        gone = [sub.id for sub, outcome in zip(subscriptions, outcomes, strict=True) if outcome is PushOutcome.GONE]
        await self._push_repo.delete(gone)
        result = TestPushResult(
            sent=outcomes.count(PushOutcome.SENT),
            removed=len(gone),
            failed=outcomes.count(PushOutcome.FAILED),
        )
        logger.info(
            "Test push | household=%s sent=%d removed=%d failed=%d",
            household.id,
            result.sent,
            result.removed,
            result.failed,
        )
        return result

    def _check_endpoint(self, endpoint: str) -> None:
        try:
            parts = urlsplit(endpoint)
            port = parts.port
        except ValueError:
            raise _unprocessable("The push subscription's endpoint is not a URL.") from None
        if f"{parts.scheme}://{parts.netloc}".lower() in self._extra_origins:
            return
        host = parts.hostname or ""
        if (
            parts.scheme != "https"
            or parts.username is not None
            or port not in (None, 443)
            or not is_known_push_service_host(host)
        ):
            raise _unprocessable(
                f"The push subscription's endpoint must be an https URL on a known push service, not {host or '?'}."
            )

    @staticmethod
    def _check_keys(keys: PushSubscriptionKeys) -> None:
        # The browser's keys are used to encrypt every push. Refusing bad ones here gives the device an error now,
        # instead of a subscription that silently never works.
        try:
            p256dh = b64url_decode(keys.p256dh)
            ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), p256dh)
            if len(p256dh) != 65:
                raise ValueError("compressed")
        except ValueError:
            raise _unprocessable("The push subscription's keys.p256dh is not a P-256 public key.") from None
        try:
            auth = b64url_decode(keys.auth)
        except ValueError:
            auth = b""
        if len(auth) != 16:
            raise _unprocessable("The push subscription's keys.auth is not a 16-byte secret.")
