"""Application configuration using pydantic-settings."""

import json
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables.

    Values with no default must be set: a missing database URL or Clerk setting stops the app at startup
    instead of failing later on a request.
    """

    model_config = SettingsConfigDict(env_file=".env.local", env_file_encoding="utf-8", extra="ignore")

    # Database
    database_url: str = Field(min_length=1)

    # Environment: `local` allows LOCAL_JWT_SECRET tokens and the /docs pages; `prod` allows neither.
    app_env: Literal["local", "prod"]

    # Clerk
    clerk_secret_key: str = Field(min_length=1)
    clerk_issuer: str = Field(min_length=1)  # e.g. https://your-app.clerk.accounts.dev

    # Local auth (HS256) for local development only
    local_jwt_secret: str = ""

    # Logging
    log_level: str = "INFO"

    # App
    app_name: str = "Project Peach API"
    debug: bool = False

    # CORS: comma-separated URLs, or a JSON array (env: CORS_ALLOW_ORIGINS)
    cors_allow_origins: str = Field(min_length=1)

    @property
    def cors_allow_origins_list(self) -> list[str]:
        """Origins for CORSMiddleware; supports CSV or JSON array strings."""
        raw = self.cors_allow_origins.strip()
        if raw.startswith("["):
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                parsed = None
            if isinstance(parsed, list):
                return [str(x).strip() for x in parsed if str(x).strip()]
        return [o.strip() for o in raw.split(",") if o.strip()]

    @field_validator("clerk_issuer")
    @classmethod
    def strip_trailing_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @field_validator("debug", mode="before")
    @classmethod
    def parse_debug(cls, value):
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"release", "off", "false", "0", "no"}:
                return False
            if normalized in {"debug", "on", "true", "1", "yes"}:
                return True
        return value

    @model_validator(mode="after")
    def validate_local_auth_config(self) -> "Settings":
        if self.local_jwt_secret and self.app_env != "local":
            raise ValueError("LOCAL_JWT_SECRET is only allowed when APP_ENV=local")
        return self


settings = Settings()
