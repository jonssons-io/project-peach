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
    "LOCAL_JWT_SECRET": "unit-test-local-jwt-secret-at-least-32-bytes",
    "CORS_ALLOW_ORIGINS": "http://localhost:5173",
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
def local_jwt_token(local_jwt_secret: str, local_user_id: str) -> str:
    """An HS256 token shaped like a Clerk session token's `sub`, `iat` and `exp`."""
    now = int(time.time())
    return jwt.encode({"sub": local_user_id, "iat": now, "exp": now + 3600}, local_jwt_secret, algorithm="HS256")


@pytest.fixture
def local_auth_header(local_jwt_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {local_jwt_token}"}
