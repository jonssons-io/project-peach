"""Token verification: local HS256 tokens and Clerk RS256 tokens checked against a mocked JWKS."""

import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app import auth
from app.config import settings
from app.main import API_PREFIX, app


def _claims(**overrides) -> dict:
    now = int(time.time())
    return {"sub": "user_clerk_1", "iat": now, "exp": now + 600, "iss": settings.clerk_issuer} | overrides


@pytest.fixture
def rsa_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def clerk_jwks(monkeypatch, rsa_key) -> MagicMock:
    """Replace the Clerk JWKS client with one that returns the test key's public half."""
    client = MagicMock()
    client.get_signing_key_from_jwt.return_value = SimpleNamespace(key=rsa_key.public_key())
    monkeypatch.setattr(auth, "_get_jwks_client", lambda: client)
    return client


def _clerk_token(rsa_key, **overrides) -> str:
    return jwt.encode(_claims(**overrides), rsa_key, algorithm="RS256", headers={"kid": "test-kid"})


# ── Local HS256 tokens ──────────────────────────────────


def test_local_token_is_accepted(client, local_auth_header):
    assert client.get("/api/v1/status", headers=local_auth_header).status_code == 200


def test_expired_local_token_is_rejected(client, local_jwt_secret, clerk_jwks):
    clerk_jwks.get_signing_key_from_jwt.side_effect = jwt.PyJWKClientError("no kid")
    token = jwt.encode(_claims(iat=0, exp=1), local_jwt_secret, algorithm="HS256")

    resp = client.get("/api/v1/status", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 401
    assert resp.headers["content-type"] == "application/problem+json"


def test_local_token_with_wrong_secret_is_rejected(client, clerk_jwks):
    clerk_jwks.get_signing_key_from_jwt.side_effect = jwt.PyJWKClientError("no kid")
    token = jwt.encode(_claims(), "a-different-secret-that-is-32-bytes-long", algorithm="HS256")

    resp = client.get("/api/v1/status", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 401
    assert resp.json()["detail"] == "Invalid authentication token."


def test_local_token_without_sub_is_rejected(client, local_jwt_secret, clerk_jwks):
    clerk_jwks.get_signing_key_from_jwt.side_effect = jwt.PyJWKClientError("no kid")
    claims = _claims()
    del claims["sub"]
    token = jwt.encode(claims, local_jwt_secret, algorithm="HS256")

    assert client.get("/api/v1/status", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_garbage_token_is_rejected(client):
    resp = client.get("/api/v1/status", headers={"Authorization": "Bearer not-a-jwt"})

    assert resp.status_code == 401
    assert resp.headers["content-type"] == "application/problem+json"


def test_local_tokens_are_ignored_outside_local(monkeypatch, local_jwt_token, clerk_jwks):
    monkeypatch.setattr(settings, "app_env", "prod")
    clerk_jwks.get_signing_key_from_jwt.side_effect = jwt.PyJWKClientError("no kid")

    with pytest.raises(auth.HTTPException) as exc_info:
        auth.decode_bearer_token_payload(local_jwt_token)

    assert exc_info.value.status_code == 401


# ── Clerk RS256 tokens ──────────────────────────────────


def test_clerk_token_is_accepted(client, clerk_jwks, rsa_key):
    token = _clerk_token(rsa_key)

    resp = client.get("/api/v1/status", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 200
    clerk_jwks.get_signing_key_from_jwt.assert_called_once_with(token)


def test_clerk_token_payload_is_returned(clerk_jwks, rsa_key):
    assert auth.decode_bearer_token_payload(_clerk_token(rsa_key))["sub"] == "user_clerk_1"


def test_clerk_token_from_another_issuer_is_rejected(client, clerk_jwks, rsa_key):
    token = _clerk_token(rsa_key, iss="https://someone-else.clerk.accounts.dev")

    assert client.get("/api/v1/status", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_expired_clerk_token_is_rejected(client, clerk_jwks, rsa_key):
    token = _clerk_token(rsa_key, iat=0, exp=1)

    resp = client.get("/api/v1/status", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 401
    assert resp.json()["detail"] == "Token has expired."


def test_clerk_token_signed_by_another_key_is_rejected(client, clerk_jwks):
    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    token = _clerk_token(other_key)

    assert client.get("/api/v1/status", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_unreachable_jwks_is_500_problem_json(client, clerk_jwks, rsa_key):
    clerk_jwks.get_signing_key_from_jwt.side_effect = jwt.PyJWKClientConnectionError("timeout")
    token = _clerk_token(rsa_key)

    resp = client.get("/api/v1/status", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 500
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["detail"] == "Authentication service unavailable."


# ── Every /api/v1 route requires sign-in ────────────────


def test_every_api_v1_route_requires_sign_in(client):
    # Read from the generated OpenAPI document, which lists every route however routers are nested.
    paths = {path: ops for path, ops in app.openapi()["paths"].items() if path.startswith(API_PREFIX)}
    assert paths, "expected at least one /api/v1 route"

    for path, operations in paths.items():
        for method in operations:
            resp = client.request(method.upper(), path)
            assert resp.status_code == 401, f"{method.upper()} {path} answered {resp.status_code} without a token"
