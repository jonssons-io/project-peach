"""Settings validation."""

import pytest
from pydantic import ValidationError

from app.clerk import DEFAULT_CLERK_API_URL
from app.config import Settings
from app.google_calendar import DEFAULT_GOOGLE_CALENDAR_API_URL
from app.vapid import generate_key_pair

VAPID_PRIVATE_KEY, VAPID_PUBLIC_KEY = generate_key_pair()

REQUIRED = {
    "database_url": "postgresql+asyncpg://u:p@db:5432/peach",
    "app_env": "prod",
    "clerk_secret_key": "sk_live_x",
    "clerk_issuer": "https://clerk.example.com/",
    "clerk_webhook_signing_secret": "whsec_dW5pdC10ZXN0LXdlYmhvb2stc2VjcmV0",
    "cors_allow_origins": "https://peach.example.com",
    "vapid_private_key": VAPID_PRIVATE_KEY,
    "vapid_public_key": VAPID_PUBLIC_KEY,
    "vapid_subject": "https://peach.example.com",
    "app_url": "https://peach.example.com",
}


def _settings(**overrides) -> Settings:
    local_only = {
        "local_jwt_secret": "",
        "local_push_service_origins": "",
        "local_import_fetch_origins": "",
        "clerk_api_url": DEFAULT_CLERK_API_URL,
        "google_calendar_api_url": DEFAULT_GOOGLE_CALENDAR_API_URL,
        "calendar_sync_enabled": True,
        "thaw_reminders_enabled": True,
        "freezer_reminders_enabled": True,
        "stash_worker_enabled": True,
    }
    return Settings(_env_file=None, **(REQUIRED | local_only | overrides))


def test_local_jwt_secret_is_refused_outside_local():
    with pytest.raises(ValidationError, match="LOCAL_JWT_SECRET is only allowed when APP_ENV=local"):
        _settings(local_jwt_secret="secret")


@pytest.mark.parametrize(
    "missing",
    [
        "database_url",
        "app_env",
        "clerk_secret_key",
        "clerk_issuer",
        "clerk_webhook_signing_secret",
        "vapid_private_key",
        "vapid_public_key",
        "vapid_subject",
        "app_url",
    ],
)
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


# ── Fresh-first ranking windows ────────────────────────


def test_the_fresh_first_windows_default_to_every_day_of_a_weekly_cycle_being_early():
    settings = _settings()

    assert (settings.fresh_early_max_days, settings.fresh_late_min_days) == (7, 8)


def test_the_fresh_first_windows_can_be_set():
    settings = _settings(fresh_early_max_days=2, fresh_late_min_days=4)

    assert (settings.fresh_early_max_days, settings.fresh_late_min_days) == (2, 4)


@pytest.mark.parametrize(("early", "late"), [(3, 3), (4, 3), (-1, 3), (0, 0)])
def test_the_late_window_must_start_after_the_early_one(early, late):
    with pytest.raises(ValidationError):
        _settings(fresh_early_max_days=early, fresh_late_min_days=late)


# ── Web push (VAPID) ────────────────────────────────────


def test_vapid_public_key_from_another_pair_is_refused():
    _, other_public_key = generate_key_pair()

    with pytest.raises(ValidationError, match="VAPID_PUBLIC_KEY is not the public key of VAPID_PRIVATE_KEY"):
        _settings(vapid_public_key=other_public_key)


def test_vapid_private_key_that_is_not_a_key_is_refused_without_echoing_it():
    with pytest.raises(ValidationError, match="VAPID_PRIVATE_KEY is not a base64url P-256 private key") as exc_info:
        _settings(vapid_private_key="not-a-key")

    assert "not-a-key" not in str(exc_info.value)


def test_startup_errors_never_print_the_settings():
    # Without hide_input_in_errors, pydantic adds a truncated repr of every setting it got, secrets included.
    _, other_public_key = generate_key_pair()

    with pytest.raises(ValidationError) as exc_info:
        _settings(vapid_public_key=other_public_key)

    assert "input_value" not in str(exc_info.value)
    assert "postgresql" not in str(exc_info.value)


def test_vapid_private_key_is_hidden_in_repr():
    assert VAPID_PRIVATE_KEY not in repr(_settings())


@pytest.mark.parametrize("subject", ["https://peach.jonssons.io", "mailto:push@example.com"])
def test_vapid_subject_accepts_https_or_mailto(subject):
    assert _settings(vapid_subject=subject).vapid_subject == subject


@pytest.mark.parametrize("subject", ["peach.jonssons.io", "http://peach.jonssons.io", "push@example.com"])
def test_vapid_subject_must_be_https_or_mailto(subject):
    with pytest.raises(ValidationError, match="VAPID_SUBJECT must be an https:// URL or a mailto: address"):
        _settings(vapid_subject=subject)


def test_local_push_service_origins_are_refused_outside_local():
    with pytest.raises(ValidationError, match="LOCAL_PUSH_SERVICE_ORIGINS is only allowed when APP_ENV=local"):
        _settings(local_push_service_origins="http://fake-push:8080")


def test_local_import_fetch_origins_are_refused_outside_local():
    with pytest.raises(ValidationError, match="LOCAL_IMPORT_FETCH_ORIGINS is only allowed when APP_ENV=local"):
        _settings(local_import_fetch_origins="http://fake-recipe-site:8080")


def test_local_import_fetch_origins_are_listed_without_trailing_slashes():
    settings = _settings(app_env="local", local_import_fetch_origins="http://a:8080/, http://b:8080")

    assert settings.local_import_fetch_origins_list == ["http://a:8080", "http://b:8080"]


def test_clerk_api_url_defaults_to_clerk():
    assert _settings(app_env="prod").clerk_api_url == "https://api.clerk.com/v1"


def test_another_clerk_api_url_is_refused_outside_local():
    # The secret key goes with every call, so outside local compose it may only go to Clerk.
    with pytest.raises(ValidationError, match="CLERK_API_URL is only allowed when APP_ENV=local"):
        _settings(app_env="prod", clerk_api_url="http://fake-clerk:8080/v1")


def test_another_clerk_api_url_is_allowed_locally():
    assert _settings(app_env="local", clerk_api_url="http://fake-clerk:8080/v1").clerk_api_url.startswith("http://fake")


def test_local_push_service_origins_are_a_list_locally():
    settings = _settings(app_env="local", local_push_service_origins="http://fake-push:8080/, http://other:1")

    assert settings.local_push_service_origins_list == ["http://fake-push:8080", "http://other:1"]


@pytest.mark.parametrize("secret", ["dW5pdC10ZXN0", "whsec_====", "whsec_not base64!", "sk_live_x"])
def test_clerk_webhook_signing_secret_must_be_a_whsec_key_and_is_never_echoed(secret):
    with pytest.raises(ValidationError, match="CLERK_WEBHOOK_SIGNING_SECRET must") as raised:
        _settings(clerk_webhook_signing_secret=secret)

    assert secret not in str(raised.value)


def test_clerk_webhook_signing_key_is_the_decoded_secret():
    assert _settings().clerk_webhook_signing_key == b"unit-test-webhook-secret"


def test_app_version_is_local_by_default():
    assert _settings().app_version == "local"


@pytest.mark.parametrize("version", ["sha-e1fff6159ac7", "local"])
def test_app_version_accepts_an_image_tag(version):
    assert _settings(app_version=version).app_version == version


@pytest.mark.parametrize("version", ["", "latest", "sha-E1FFF6159AC7", "sha-e1fff6159ac", "sha-e1fff6159ac7\nX"])
def test_app_version_refuses_anything_else(version):
    with pytest.raises(ValidationError):
        _settings(app_version=version)


def test_app_url_loses_its_trailing_slash():
    assert _settings(app_url="https://peach.example.com/").app_url == "https://peach.example.com"


@pytest.mark.parametrize(
    ("app_env", "app_url"),
    [("prod", "http://peach.example.com"), ("prod", "peach.example.com"), ("local", "localhost:5173")],
)
def test_app_url_must_be_https_outside_local(app_env, app_url):
    with pytest.raises(ValidationError, match="APP_URL must be an https:// URL"):
        _settings(app_env=app_env, app_url=app_url)


def test_app_url_may_be_http_locally():
    assert _settings(app_env="local", app_url="http://localhost:5173").app_url == "http://localhost:5173"


def test_google_calendar_api_url_defaults_to_google():
    assert _settings(app_env="prod").google_calendar_api_url == "https://www.googleapis.com/calendar/v3"


def test_another_google_calendar_api_url_is_refused_outside_local():
    # Members' Google tokens go with every call, so outside local compose they may only go to Google.
    with pytest.raises(ValidationError, match="GOOGLE_CALENDAR_API_URL is only allowed when APP_ENV=local"):
        _settings(app_env="prod", google_calendar_api_url="http://fake-google:8080/calendar/v3")


def test_turning_the_calendar_sync_off_is_refused_outside_local():
    with pytest.raises(ValidationError, match="CALENDAR_SYNC_ENABLED=false is only allowed when APP_ENV=local"):
        _settings(app_env="prod", calendar_sync_enabled=False)
    assert _settings(app_env="local", calendar_sync_enabled=False).calendar_sync_enabled is False


def test_thaw_reminders_can_only_be_turned_off_locally():
    with pytest.raises(ValidationError, match="THAW_REMINDERS_ENABLED=false is only allowed when APP_ENV=local"):
        _settings(app_env="prod", thaw_reminders_enabled=False)
    assert _settings(app_env="local", thaw_reminders_enabled=False).thaw_reminders_enabled is False


def test_freezer_reminders_can_only_be_turned_off_locally():
    with pytest.raises(ValidationError, match="FREEZER_REMINDERS_ENABLED=false is only allowed when APP_ENV=local"):
        _settings(app_env="prod", freezer_reminders_enabled=False)
    assert _settings(app_env="local", freezer_reminders_enabled=False).freezer_reminders_enabled is False


def test_the_stash_worker_can_only_be_turned_off_locally():
    with pytest.raises(ValidationError, match="STASH_WORKER_ENABLED=false is only allowed when APP_ENV=local"):
        _settings(app_env="prod", stash_worker_enabled=False)
    assert _settings(app_env="local", stash_worker_enabled=False).stash_worker_enabled is False
