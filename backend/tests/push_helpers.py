"""Helpers for push tests: subscriptions shaped like a browser's, with real keys."""

from __future__ import annotations

import os
from dataclasses import dataclass

from cryptography.hazmat.primitives.asymmetric import ec

from app.vapid import b64url_encode, public_key_b64


@dataclass(frozen=True)
class BrowserKeys:
    """A device's push keys, as the browser makes them. The private key lets a test decrypt what it receives."""

    private_key: ec.EllipticCurvePrivateKey
    p256dh: str
    auth: str
    auth_secret: bytes


def browser_keys() -> BrowserKeys:
    private_key = ec.generate_private_key(ec.SECP256R1())
    auth_secret = os.urandom(16)
    return BrowserKeys(private_key, public_key_b64(private_key), b64url_encode(auth_secret), auth_secret)


def subscription_body(endpoint: str, keys: BrowserKeys | None = None) -> dict:
    """A request body for createPushSubscription, as the frontend's toApiSubscription sends it."""
    keys = keys or browser_keys()
    return {"endpoint": endpoint, "expirationTime": None, "keys": {"p256dh": keys.p256dh, "auth": keys.auth}}
