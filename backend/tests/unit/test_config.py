"""Settings validation."""

import pytest
from pydantic import ValidationError

from app.config import Settings

REQUIRED = {
    "database_url": "postgresql+asyncpg://u:p@db:5432/peach",
    "app_env": "prod",
    "clerk_secret_key": "sk_live_x",
    "clerk_issuer": "https://clerk.example.com/",
    "cors_allow_origins": "https://peach.example.com",
}


def _settings(**overrides) -> Settings:
    return Settings(_env_file=None, **(REQUIRED | {"local_jwt_secret": ""} | overrides))


def test_local_jwt_secret_is_refused_outside_local():
    with pytest.raises(ValidationError, match="LOCAL_JWT_SECRET is only allowed when APP_ENV=local"):
        _settings(local_jwt_secret="secret")


@pytest.mark.parametrize("missing", ["database_url", "app_env", "clerk_secret_key", "clerk_issuer"])
def test_required_settings_have_no_default(monkeypatch, missing):
    monkeypatch.delenv(missing.upper(), raising=False)
    values = {k: v for k, v in REQUIRED.items() if k != missing} | {"local_jwt_secret": ""}

    with pytest.raises(ValidationError):
        Settings(_env_file=None, **values)


def test_unknown_app_env_is_refused():
    with pytest.raises(ValidationError):
        _settings(app_env="staging")


def test_issuer_trailing_slash_is_removed():
    assert _settings().clerk_issuer == "https://clerk.example.com"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://a.example, https://b.example", ["https://a.example", "https://b.example"]),
        ('["https://a.example"]', ["https://a.example"]),
    ],
)
def test_cors_origins_accept_csv_or_json(raw, expected):
    assert _settings(cors_allow_origins=raw).cors_allow_origins_list == expected
