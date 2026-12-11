"""
VAPID keys for web push (RFC 8292).

Both keys are base64url without padding, the format `npx web-push generate-vapid-keys` prints:
- the private key is the raw 32-byte P-256 scalar (`VAPID_PRIVATE_KEY`, a secret), and
- the public key is the 65-byte uncompressed point (`VAPID_PUBLIC_KEY`, and the frontend's `VITE_VAPID_PUBLIC_KEY`).

Generate a pair with `uv run python -m app.vapid`.
"""

from __future__ import annotations

import base64

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


def b64url_decode(value: str) -> bytes:
    """Decode base64url, with or without padding. Raises ValueError for anything else."""
    try:
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except (ValueError, TypeError) as exc:
        raise ValueError("not base64url") from exc


def b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def private_key_from_b64(private_key: str) -> ec.EllipticCurvePrivateKey:
    """The P-256 private key for a base64url raw private key. Raises ValueError if it isn't one."""
    raw = b64url_decode(private_key.strip())
    if len(raw) != 32:
        raise ValueError("a VAPID private key is 32 bytes, base64url-encoded")
    return ec.derive_private_key(int.from_bytes(raw, "big"), ec.SECP256R1())


def public_key_b64(private_key: ec.EllipticCurvePrivateKey) -> str:
    """The base64url uncompressed public key, as the browser's `applicationServerKey` wants it."""
    return b64url_encode(private_key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint))


def generate_key_pair() -> tuple[str, str]:
    """A new (private, public) key pair, both base64url."""
    private_key = ec.generate_private_key(ec.SECP256R1())
    raw = private_key.private_numbers().private_value.to_bytes(32, "big")
    return b64url_encode(raw), public_key_b64(private_key)


if __name__ == "__main__":
    _private, _public = generate_key_pair()
    print(f"VAPID_PRIVATE_KEY={_private}")
    print(f"VAPID_PUBLIC_KEY={_public}")
