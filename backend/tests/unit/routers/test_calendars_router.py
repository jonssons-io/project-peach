"""GET /api/v1/calendars through the router, with real auth, a fake Clerk and a fake Google."""

import pytest


def test_list_calendars_returns_the_callers_writable_calendars_primary_first_then_by_name(
    client, local_auth_header, local_user_id, fake_clerk, fake_google
):
    fake_clerk.connect_google(local_user_id)
    fake_google.add_calendar("zeta@group.calendar.google.com", "Ölkalendern")
    fake_google.add_calendar("family@group.calendar.google.com", "familjen")
    fake_google.add_calendar("me@example.com", "Mig", role="owner", primary=True)
    fake_google.add_calendar("holidays@group.calendar.google.com", "Helgdagar", role="reader")

    resp = client.get("/api/v1/calendars", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == [
        {"id": "me@example.com", "name": "Mig", "primary": True, "backgroundColor": "#9fe1e7"},
        {"id": "family@group.calendar.google.com", "name": "familjen", "primary": False, "backgroundColor": "#9fe1e7"},
        {"id": "zeta@group.calendar.google.com", "name": "Ölkalendern", "primary": False, "backgroundColor": "#9fe1e7"},
    ]


@pytest.mark.parametrize("scopes", [None, frozenset({"openid"})])
def test_list_calendars_without_the_calendar_scopes_is_422_calendar_access_missing(
    client, local_auth_header, local_user_id, fake_clerk, scopes
):
    if scopes is not None:
        fake_clerk.connect_google(local_user_id, scopes)

    resp = client.get("/api/v1/calendars", headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["code"] == "calendarAccessMissing"


def test_list_calendars_with_a_token_google_refuses_is_422_calendar_access_missing(
    client, local_auth_header, local_user_id, fake_clerk, fake_google
):
    fake_google.revoked.add(fake_clerk.connect_google(local_user_id))

    resp = client.get("/api/v1/calendars", headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["code"] == "calendarAccessMissing"


@pytest.mark.parametrize("down", ["clerk", "google"])
def test_list_calendars_is_500_when_google_or_clerk_cant_be_reached(
    client, local_auth_header, local_user_id, fake_clerk, fake_google, down
):
    fake_clerk.connect_google(local_user_id)
    setattr(fake_clerk if down == "clerk" else fake_google, "down", True)

    resp = client.get("/api/v1/calendars", headers=local_auth_header)

    assert resp.status_code == 500
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["detail"] == "Google Calendar couldn't be reached. Try again in a while."
