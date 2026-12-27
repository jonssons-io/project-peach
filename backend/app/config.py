"""Application configuration using pydantic-settings."""

import json
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.clerk import DEFAULT_CLERK_API_URL
from app.clerk_webhook import signing_key
from app.google_calendar import DEFAULT_GOOGLE_CALENDAR_API_URL
from app.vapid import private_key_from_b64, public_key_b64


class Settings(BaseSettings):
    """Application settings loaded from environment variables.

    Values with no default must be set: a missing database URL or Clerk setting stops the app at startup
    instead of failing later on a request.
    """

    # hide_input_in_errors: a startup error would otherwise print the settings it got, secrets included.
    model_config = SettingsConfigDict(
        env_file=".env.local", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    # Database
    database_url: str = Field(min_length=1)

    # Environment: `local` allows LOCAL_JWT_SECRET tokens and the /docs pages; `prod` allows neither.
    app_env: Literal["local", "prod"]

    # Clerk
    clerk_secret_key: str = Field(min_length=1)
    clerk_issuer: str = Field(min_length=1)  # e.g. https://your-app.clerk.accounts.dev
    # The signing secret of the Clerk webhook endpoint (Clerk dashboard → Webhooks → the endpoint), `whsec_…`.
    # POST /webhooks/clerk is trusted only when its Svix signature matches this (app/clerk_webhook.py).
    clerk_webhook_signing_secret: SecretStr
    # Clerk's Backend API, called with CLERK_SECRET_KEY (app/clerk.py). Only local compose changes it, to the fake Clerk
    # the integration tests use: any other value is refused unless APP_ENV=local, so the key goes only to Clerk.
    clerk_api_url: str = DEFAULT_CLERK_API_URL

    # The app's own origin, for the links back from calendar entries: {APP_URL}/?day=YYYY-MM-DD. https:// unless local.
    app_url: str = Field(min_length=1)
    # The Google Calendar API (app/google_calendar.py), called with members' Google tokens. Only local compose changes
    # it, to the fake Google the integration tests use: any other value is refused unless APP_ENV=local.
    google_calendar_api_url: str = DEFAULT_GOOGLE_CALENDAR_API_URL
    # The background sync of dinner entries to Google (app/calendar_worker.py). Only unit tests turn it off: false is
    # refused unless APP_ENV=local.
    calendar_sync_enabled: bool = True
    # The background thaw reminders (app/calendar_worker.py, app/services/thaw_reminders.py). Only unit tests turn it
    # off: false is refused unless APP_ENV=local.
    thaw_reminders_enabled: bool = True
    # The monthly freezer reminders (app/calendar_worker.py, app/services/freezer_reminders.py). Only unit tests turn
    # them off: false is refused unless APP_ENV=local.
    freezer_reminders_enabled: bool = True
    # The background stash pass (app/calendar_worker.py, `PlanService.settle`, #20): it deducts the active plan's
    # packs, puts back the ones of dinners that went and eats what has passed. Only unit tests turn it off: false is
    # refused unless APP_ENV=local.
    stash_worker_enabled: bool = True

    # The fresh-first ranking (app/services/planner.py, `Freshness`), in days since the latest shopping day: up to
    # FRESH_EARLY_MAX_DAYS, recipes with a fresh ingredient rank first; from FRESH_LATE_MIN_DAYS, recipes without one
    # do. Perishables are taken to keep from one weekly shop to the next, so by default every day is early.
    fresh_early_max_days: int = Field(default=7, ge=0)
    fresh_late_min_days: int = Field(default=8, ge=1)

    # Local auth (HS256) for local development only
    local_jwt_secret: str = ""

    # Logging
    log_level: str = "INFO"

    # App
    app_name: str = "Project Peach API"
    # The running build, reported by GET /health: the image tag `sha-<12>`, baked in by the Dockerfile's APP_VERSION
    # build argument. `local` when the image was built without one, and when running outside an image.
    app_version: str = Field(default="local", pattern=r"^(sha-[0-9a-f]{12}|local)$")
    debug: bool = False

    # CORS: comma-separated URLs, or a JSON array (env: CORS_ALLOW_ORIGINS)
    cors_allow_origins: str = Field(min_length=1)

    # Web push (VAPID, app/vapid.py). The private key is a secret; the public key must be from the same pair, and is
    # also the frontend's VITE_VAPID_PUBLIC_KEY. The subject is the contact push services see: https://… or mailto:….
    vapid_private_key: SecretStr
    vapid_public_key: str = Field(min_length=1)
    vapid_subject: str = Field(min_length=1)

    # Local only: extra push service origins (scheme://host[:port], comma-separated) that subscriptions may point at,
    # besides the real push services. Local compose sets the fake push service the integration tests use.
    local_push_service_origins: str = ""

    # Local only: exact origins (scheme://host:port, comma-separated) the recipe import may fetch although they are on
    # the compose network, not the public internet: the fake recipe site of the integration tests
    # (app/page_fetcher.py). Refused unless APP_ENV=local.
    local_import_fetch_origins: str = ""

    @property
    def local_import_fetch_origins_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.local_import_fetch_origins.split(",") if o.strip()]

    @property
    def local_push_service_origins_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.local_push_service_origins.split(",") if o.strip()]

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

    @field_validator("clerk_issuer", "app_url")
    @classmethod
    def strip_trailing_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @field_validator("clerk_webhook_signing_secret")
    @classmethod
    def validate_clerk_webhook_signing_secret(cls, value: SecretStr) -> SecretStr:
        try:
            signing_key(value.get_secret_value())
        except ValueError as exc:
            raise ValueError(f"CLERK_WEBHOOK_SIGNING_SECRET {exc}") from None
        return value

    @property
    def clerk_webhook_signing_key(self) -> bytes:
        """The HMAC key of CLERK_WEBHOOK_SIGNING_SECRET."""
        return signing_key(self.clerk_webhook_signing_secret.get_secret_value())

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

    @field_validator("vapid_subject")
    @classmethod
    def validate_vapid_subject(cls, value: str) -> str:
        if not value.startswith(("https://", "mailto:")):
            raise ValueError("VAPID_SUBJECT must be an https:// URL or a mailto: address")
        return value

    @model_validator(mode="after")
    def validate_local_auth_config(self) -> "Settings":
        if self.local_jwt_secret and self.app_env != "local":
            raise ValueError("LOCAL_JWT_SECRET is only allowed when APP_ENV=local")
        if self.clerk_api_url.rstrip("/") != DEFAULT_CLERK_API_URL and self.app_env != "local":
            raise ValueError("CLERK_API_URL is only allowed when APP_ENV=local")
        if self.local_import_fetch_origins and self.app_env != "local":
            raise ValueError("LOCAL_IMPORT_FETCH_ORIGINS is only allowed when APP_ENV=local")
        if self.local_push_service_origins and self.app_env != "local":
            raise ValueError("LOCAL_PUSH_SERVICE_ORIGINS is only allowed when APP_ENV=local")
        if self.google_calendar_api_url.rstrip("/") != DEFAULT_GOOGLE_CALENDAR_API_URL and self.app_env != "local":
            raise ValueError("GOOGLE_CALENDAR_API_URL is only allowed when APP_ENV=local")
        if not self.calendar_sync_enabled and self.app_env != "local":
            raise ValueError("CALENDAR_SYNC_ENABLED=false is only allowed when APP_ENV=local")
        if not self.thaw_reminders_enabled and self.app_env != "local":
            raise ValueError("THAW_REMINDERS_ENABLED=false is only allowed when APP_ENV=local")
        if not self.freezer_reminders_enabled and self.app_env != "local":
            raise ValueError("FREEZER_REMINDERS_ENABLED=false is only allowed when APP_ENV=local")
        if not self.stash_worker_enabled and self.app_env != "local":
            raise ValueError("STASH_WORKER_ENABLED=false is only allowed when APP_ENV=local")
        if not self.app_url.startswith(("https://", "http://")) or (
            self.app_url.startswith("http://") and self.app_env != "local"
        ):
            raise ValueError("APP_URL must be an https:// URL (http:// only when APP_ENV=local)")
        return self

    @model_validator(mode="after")
    def validate_fresh_windows(self) -> "Settings":
        if self.fresh_late_min_days <= self.fresh_early_max_days:
            raise ValueError("FRESH_LATE_MIN_DAYS must be greater than FRESH_EARLY_MAX_DAYS")
        return self

    @model_validator(mode="after")
    def validate_vapid_key_pair(self) -> "Settings":
        # A public key from another pair makes every push service refuse every push, which would otherwise only
        # show up on the phones. The private key is never echoed in the error.
        try:
            private_key = private_key_from_b64(self.vapid_private_key.get_secret_value())
        except ValueError:
            raise ValueError("VAPID_PRIVATE_KEY is not a base64url P-256 private key (see app/vapid.py)") from None
        if public_key_b64(private_key) != self.vapid_public_key.strip().rstrip("="):
            raise ValueError("VAPID_PUBLIC_KEY is not the public key of VAPID_PRIVATE_KEY")
        return self


settings = Settings()
