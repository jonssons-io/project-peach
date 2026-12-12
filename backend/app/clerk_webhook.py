"""
The Svix signature on Clerk's webhooks (POST /webhooks/clerk).

Clerk delivers webhooks through Svix, which signs each one with the endpoint's signing secret (`whsec_<base64 key>`,
CLERK_WEBHOOK_SIGNING_SECRET). The webhook has no session token, so this signature is its only protection:

- `svix-signature` holds one or more space-separated `v1,<base64 HMAC-SHA256>` signatures of
  `{svix-id}.{svix-timestamp}.{raw body}`. One of them must match. More than one appears while a secret is rotated.
- `svix-timestamp` (Unix seconds) must be within five minutes of the server's clock, so a captured delivery can't be
  replayed later.

This is Svix's documented scheme, written out rather than pulling in the `svix` package and its dependencies. The
unit tests check it against Svix's own test vector.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import time
from collections.abc import Mapping

SECRET_PREFIX = "whsec_"
TOLERANCE_SECONDS = 5 * 60


class WebhookSignatureError(Exception):
    """The webhook's Svix headers are missing, malformed, stale or don't match the body."""


def signing_key(secret: str) -> bytes:
    """The HMAC key of a `whsec_…` signing secret. Raises ValueError, without echoing the secret, if it isn't one."""
    encoded = secret.strip().removeprefix(SECRET_PREFIX)
    if not secret.strip().startswith(SECRET_PREFIX):
        raise ValueError(f"must start with {SECRET_PREFIX}")
    try:
        key = base64.b64decode(encoded, validate=True)
    except binascii.Error:
        raise ValueError(f"must be {SECRET_PREFIX} followed by base64") from None
    if not key:
        raise ValueError(f"must be {SECRET_PREFIX} followed by base64")
    return key


def sign(key: bytes, message_id: str, timestamp: str, body: bytes) -> str:
    """The base64 HMAC-SHA256 signature of one delivery, without the `v1,` prefix."""
    signed = f"{message_id}.{timestamp}.".encode() + body
    return base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode()


def verify(key: bytes, headers: Mapping[str, str], body: bytes, now: float | None = None) -> None:
    """Raise WebhookSignatureError unless the headers carry a fresh, valid signature of this exact body."""
    message_id = headers.get("svix-id")
    timestamp = headers.get("svix-timestamp")
    signatures = headers.get("svix-signature")
    if not message_id or not timestamp or not signatures:
        raise WebhookSignatureError("Missing webhook signature headers.")

    try:
        sent_at = int(timestamp)
    except ValueError:
        raise WebhookSignatureError("Invalid webhook timestamp.") from None
    current = time.time() if now is None else now
    if abs(current - sent_at) > TOLERANCE_SECONDS:
        raise WebhookSignatureError("Webhook timestamp is too far from the server's clock.")

    expected = sign(key, message_id, timestamp, body)
    for candidate in signatures.split():
        version, _, signature = candidate.partition(",")
        if version == "v1" and hmac.compare_digest(signature.encode(), expected.encode()):
            return
    raise WebhookSignatureError("Invalid webhook signature.")
