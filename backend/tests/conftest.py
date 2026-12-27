"""Shared pytest fixtures — environment, test client, local tokens."""

import os
import time
from pathlib import Path

import jwt
import pytest


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ[key.strip()] = value.strip().strip('"').strip("'")


_load_env_file(Path(__file__).resolve().parents[1] / ".env.test")

# Settings are read when `app` is imported. These keep unit tests independent of .env.local; nothing
# connects to this database, because unit tests replace the repositories.
for _key, _value in {
    "DATABASE_URL": "postgresql+asyncpg://peach:peach@localhost:5432/peach_unit_tests",
    "APP_ENV": "local",
    "CLERK_SECRET_KEY": "sk_test_unit",
    "CLERK_ISSUER": "https://unit-tests.clerk.accounts.dev",
    "CLERK_WEBHOOK_SIGNING_SECRET": "whsec_dW5pdC10ZXN0LXdlYmhvb2stc2VjcmV0",
    "LOCAL_JWT_SECRET": "unit-test-local-jwt-secret-at-least-32-bytes",
    "CORS_ALLOW_ORIGINS": "http://localhost:5173",
    # A key pair for the unit tests only (made with `python -m app.vapid`).
    "VAPID_PRIVATE_KEY": "gTyp5_d2RjiUKObX8NuBMy024-JG1ZqTn2xdd0lXQdU",
    "VAPID_PUBLIC_KEY": "BJAyMKHxwEQILy_EiyERd-wxOTcThiLbAKAspOTcfEpmXol2DTXzy2_f8N3vMm-q9G4ouVJIDcppDcU-OgBeNP4",
    "VAPID_SUBJECT": "https://peach.example.com",
    "APP_URL": "https://peach.example.com",
    # The background calendar sync would reach for the database; unit tests call the sync service directly instead.
    "CALENDAR_SYNC_ENABLED": "false",
    "THAW_REMINDERS_ENABLED": "false",
    "FREEZER_REMINDERS_ENABLED": "false",
    "STASH_WORKER_ENABLED": "false",
}.items():
    os.environ.setdefault(_key, _value)


@pytest.fixture
def local_jwt_secret() -> str:
    """LOCAL_JWT_SECRET, which must match the API's (from .env.test for integration tests)."""
    return os.environ["LOCAL_JWT_SECRET"]


@pytest.fixture
def local_user_id() -> str:
    return "user_test_123"


@pytest.fixture
def local_org_id() -> str:
    return "org_test_123"


def mint_local_token(secret: str, user_id: str, org_id: str | None, org_role: str = "admin") -> str:
    """
    An HS256 token shaped like a version 2 Clerk session token: `sub`, `iat`, `exp`, `v`, and the active
    organization in `o` (`id`, and `rol` without the `org:` prefix). `org_id=None` leaves `o` out, as Clerk does
    when no organization is active. scripts/mint_local_jwt.sh mints the same shape.
    """
    now = int(time.time())
    claims: dict = {"sub": user_id, "iat": now, "exp": now + 3600, "v": 2}
    if org_id is not None:
        claims["o"] = {"id": org_id, "rol": org_role}
    return jwt.encode(claims, secret, algorithm="HS256")


@pytest.fixture
def local_jwt_token(local_jwt_secret: str, local_user_id: str, local_org_id: str) -> str:
    """A local token for a user with an active household."""
    return mint_local_token(local_jwt_secret, local_user_id, local_org_id)


@pytest.fixture
def local_auth_header(local_jwt_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {local_jwt_token}"}


@pytest.fixture
def local_auth_header_without_org(local_jwt_secret: str, local_user_id: str) -> dict[str, str]:
    """A valid local token with no active organization."""
    return {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, local_user_id, None)}"}
