"""
Sending web push messages with pywebpush: aes128gcm encryption to each device's keys, signed with our VAPID key.

The push services (Apple, Google, Mozilla, Microsoft) are the only network calls. Tests replace the sender through
`get_push_sender`, or point it at a local fake push service.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Protocol
from urllib.parse import urlsplit

import aiohttp
from py_vapid import Vapid
from pywebpush import WebPushException, webpush_async

from app.repositories.protocols import StoredPushSubscription

logger = logging.getLogger(__name__)

# The push service may hold a message this long for a device that is offline. A test push that arrives
# hours later is more confusing than one that never arrives.
DEFAULT_TTL_SECONDS = 60 * 60
# The VAPID token's lifetime. RFC 8292 allows up to 24 hours; a short one is accepted everywhere.
VAPID_TOKEN_SECONDS = 60 * 60
DEFAULT_TIMEOUT_SECONDS = 10.0


class PushOutcome(StrEnum):
    SENT = "sent"
    # The push service answered 404 or 410: the subscription no longer exists and should be deleted.
    GONE = "gone"
    FAILED = "failed"


@dataclass(frozen=True)
class PushMessage:
    """The JSON the frontend's service worker (frontend/public/sw.js) shows: a title, a body, and a URL to open."""

    title: str
    body: str
    url: str = "/"

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)


class PushSenderProtocol(Protocol):
    async def send_many(
        self, subscriptions: Sequence[StoredPushSubscription], message: PushMessage
    ) -> list[PushOutcome]:
        """Send the message to every subscription at once. One outcome per subscription, in the same order."""
        ...


def endpoint_origin(endpoint: str) -> str:
    """The push service part of an endpoint, safe to log. The rest of the URL identifies the device."""
    try:
        parts = urlsplit(endpoint)
        return f"{parts.scheme}://{parts.hostname}"
    except ValueError:
        return "(not a URL)"


class WebPushSender:
    def __init__(
        self,
        *,
        private_key: str,
        subject: str,
        ttl_seconds: int = DEFAULT_TTL_SECONDS,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self._vapid = Vapid.from_string(private_key.strip())
        self._subject = subject
        self._ttl_seconds = ttl_seconds
        self._timeout = aiohttp.ClientTimeout(total=timeout_seconds)

    async def send_many(
        self, subscriptions: Sequence[StoredPushSubscription], message: PushMessage
    ) -> list[PushOutcome]:
        if not subscriptions:
            return []
        data = message.to_json()
        async with aiohttp.ClientSession(timeout=self._timeout) as session:
            return list(await asyncio.gather(*(self._send(session, sub, data) for sub in subscriptions)))

    async def _send(self, session: aiohttp.ClientSession, sub: StoredPushSubscription, data: str) -> PushOutcome:
        origin = endpoint_origin(sub.endpoint)
        try:
            await webpush_async(
                subscription_info={"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}},
                data=data,
                vapid_private_key=self._vapid,
                # A new dict for every push: pywebpush writes the push service's origin into it as `aud`.
                vapid_claims={"sub": self._subject, "exp": int(time.time()) + VAPID_TOKEN_SECONDS},
                ttl=self._ttl_seconds,
                headers={"Urgency": "high"},
                timeout=self._timeout,
                aiohttp_session=session,
            )
        except WebPushException as exc:
            if exc.status_code in (404, 410):
                logger.info("Push subscription %s is gone (%s from %s)", sub.id, exc.status_code, origin)
                return PushOutcome.GONE
            logger.warning(
                "Push to subscription %s failed: %s from %s: %.300s", sub.id, exc.status_code, origin, exc.message
            )
            return PushOutcome.FAILED
        except (aiohttp.ClientError, TimeoutError) as exc:
            logger.warning("Push to subscription %s failed: %s reaching %s", sub.id, type(exc).__name__, origin)
            return PushOutcome.FAILED
        except Exception:
            # Such as keys that can't be used for encryption. One bad subscription must not stop the others.
            logger.exception("Push to subscription %s failed before reaching %s", sub.id, origin)
            return PushOutcome.FAILED
        logger.debug("Push to subscription %s accepted by %s", sub.id, origin)
        return PushOutcome.SENT
