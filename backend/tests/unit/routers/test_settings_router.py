"""The settings endpoints through the router, with real auth and a mocked repository."""

import pytest

from app.repositories.protocols import StoredDinnerCalendar, StoredSettings
from app.weekdays import WEEKDAYS
from tests.settings_helpers import DEFAULT_SETTINGS_JSON, settings_body

CALENDAR = StoredDinnerCalendar(
    calendar_id="family@group.calendar.google.com",
    calendar_name="Familjen",
    color_id="6",
    connected_by_user_id="user_writer",
)


def _stored(**changes) -> StoredSettings:
    values = dict(
        max_cooking_minutes={**dict.fromkeys(WEEKDAYS), "tuesday": 20},
        protein_gap_days=5,
        protein_family_gap_days=1,
        recipe_gap_days=21,
        favourite_recipe_gap_days=8,
        big_shopping_day="friday",
        weekly_shopping_day="sunday",
        always_make_leftovers=True,
        pack_tolerance_percent=15,
        default_servings=3,
        dinner_calendar=None,
    )
    return StoredSettings(**(values | changes))


# ── GET ─────────────────────────────────────────────────


def test_get_settings_without_saved_settings_returns_the_defaults(
    client, mock_settings_repository, local_auth_header, local_org_id
):
    resp = client.get("/api/v1/settings", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == DEFAULT_SETTINGS_JSON
    mock_settings_repository.get.assert_awaited_once_with(local_org_id)
    mock_settings_repository.save.assert_not_awaited()


def test_get_settings_returns_the_saved_settings(client, mock_settings_repository, local_auth_header):
    mock_settings_repository.get.return_value = _stored(dinner_calendar=CALENDAR)

    resp = client.get("/api/v1/settings", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == {
        "maxCookingMinutes": {**dict.fromkeys(WEEKDAYS), "tuesday": 20},
        "proteinGapDays": 5,
        "proteinFamilyGapDays": 1,
        "recipeGapDays": 21,
        "favouriteRecipeGapDays": 8,
        "bigShoppingDay": "friday",
        "weeklyShoppingDay": "sunday",
        "alwaysMakeLeftovers": True,
        "packTolerancePercent": 15,
        "defaultServings": 3,
        "dinnerCalendar": {
            "calendarId": "family@group.calendar.google.com",
            "calendarName": "Familjen",
            "colorId": "6",
            "connectedByUserId": "user_writer",
            "problem": None,
        },
    }


# ── PUT ─────────────────────────────────────────────────


def test_update_settings_saves_them_for_the_token_household_and_returns_them(
    client, mock_settings_repository, local_auth_header, local_org_id
):
    body = settings_body()

    resp = client.put("/api/v1/settings", json=body, headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == body
    mock_settings_repository.save.assert_awaited_once()
    household_id, saved = mock_settings_repository.save.await_args.args
    assert household_id == local_org_id
    assert saved.max_cooking_minutes == body["maxCookingMinutes"]
    assert saved.big_shopping_day == "thursday"
    assert saved.dinner_calendar is None


def test_update_settings_ignores_a_household_id_in_the_body(
    client, mock_settings_repository, local_auth_header, local_org_id
):
    body = settings_body(householdId="org_someone_else")

    assert client.put("/api/v1/settings", json=body, headers=local_auth_header).status_code == 200

    assert mock_settings_repository.save.await_args.args[0] == local_org_id


@pytest.mark.parametrize(
    ("change", "field"),
    [
        (lambda b: b.pop("proteinGapDays"), "proteinGapDays"),
        (lambda b: b.pop("dinnerCalendar"), "dinnerCalendar"),
        (lambda b: b["maxCookingMinutes"].pop("sunday"), "maxCookingMinutes.sunday"),
        (lambda b: b["maxCookingMinutes"].update(monday=0), "maxCookingMinutes.monday"),
        (lambda b: b["maxCookingMinutes"].update(monday=601), "maxCookingMinutes.monday"),
        (lambda b: b.update(proteinGapDays=-1), "proteinGapDays"),
        (lambda b: b.update(proteinFamilyGapDays=366), "proteinFamilyGapDays"),
        (lambda b: b.update(recipeGapDays=1.5), "recipeGapDays"),
        (lambda b: b.update(bigShoppingDay="someday"), "bigShoppingDay"),
        (lambda b: b.update(weeklyShoppingDay="Monday"), "weeklyShoppingDay"),
        (lambda b: b.update(alwaysMakeLeftovers="maybe"), "alwaysMakeLeftovers"),
        (lambda b: b.update(packTolerancePercent=101), "packTolerancePercent"),
        (lambda b: b.update(packTolerancePercent=20.5), "packTolerancePercent"),
        (lambda b: b.update(defaultServings=0), "defaultServings"),
        (lambda b: b.update(defaultServings=21), "defaultServings"),
        (lambda b: b.update(defaultServings=True), "defaultServings"),
        (lambda b: b.update(defaultServings="4"), "defaultServings"),
        (lambda b: b.update(proteinGapDays=7.0), "proteinGapDays"),
        (lambda b: b.update(alwaysMakeLeftovers=1), "alwaysMakeLeftovers"),
        (lambda b: b.update(alwaysMakeLeftovers="yes"), "alwaysMakeLeftovers"),
        (lambda b: b.update(dinnerCalendar={"calendarId": "x", "colorId": "12"}), "dinnerCalendar"),
        (lambda b: b.update(dinnerCalendar={"calendarId": "", "colorId": "6"}), "dinnerCalendar"),
        (lambda b: b.update(dinnerCalendar={"colorId": "6"}), "dinnerCalendar"),
    ],
)
def test_update_settings_with_invalid_body_is_422_problem_json(
    client, mock_settings_repository, local_auth_header, change, field
):
    body = settings_body()
    change(body)

    resp = client.put("/api/v1/settings", json=body, headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.headers["content-type"] == "application/problem+json"
    assert field in resp.json()["detail"]
    mock_settings_repository.save.assert_not_awaited()


def test_update_settings_keeps_the_calendar_and_its_writer_when_only_the_colour_changes(
    client, mock_settings_repository, local_auth_header
):
    mock_settings_repository.get.return_value = _stored(dinner_calendar=CALENDAR)
    # As the frontend sends it: the whole DinnerCalendar it read, with a new colour. The read-only fields are ignored.
    sent = {
        "calendarId": CALENDAR.calendar_id,
        "calendarName": "Something else",
        "colorId": "11",
        "connectedByUserId": "user_someone_else",
    }

    resp = client.put("/api/v1/settings", json=settings_body(dinnerCalendar=sent), headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json()["dinnerCalendar"] == {
        "calendarId": CALENDAR.calendar_id,
        "calendarName": "Familjen",
        "colorId": "11",
        "connectedByUserId": "user_writer",
        "problem": None,
    }


def test_update_settings_with_null_calendar_turns_the_sync_off(client, mock_settings_repository, local_auth_header):
    mock_settings_repository.get.return_value = _stored(dinner_calendar=CALENDAR)

    resp = client.put("/api/v1/settings", json=settings_body(dinnerCalendar=None), headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json()["dinnerCalendar"] is None
    assert mock_settings_repository.save.await_args.args[1].dinner_calendar is None


@pytest.mark.parametrize("stored_calendar", [None, CALENDAR])
def test_update_settings_with_a_new_calendar_makes_the_caller_its_writer(
    client,
    mock_settings_repository,
    local_auth_header,
    local_user_id,
    fake_clerk,
    fake_google,
    calendar_sync,
    stored_calendar,
):
    fake_clerk.connect_google(local_user_id)
    fake_google.add_calendar("other@group.calendar.google.com", "Annan")
    mock_settings_repository.get.return_value = _stored(dinner_calendar=stored_calendar)
    body = settings_body(dinnerCalendar={"calendarId": "other@group.calendar.google.com", "colorId": "6"})

    resp = client.put("/api/v1/settings", json=body, headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    assert resp.json()["dinnerCalendar"] == {
        "calendarId": "other@group.calendar.google.com",
        "calendarName": "Annan",
        "colorId": "6",
        "connectedByUserId": local_user_id,
        "problem": None,
    }
    calendar_sync.wake.assert_called_once_with("org_test_123")


@pytest.mark.parametrize(
    ("connected", "role", "code"),
    [(False, "writer", "calendarAccessMissing"), (True, "reader", "calendarNotWritable")],
)
def test_update_settings_with_a_calendar_the_caller_cant_use_is_422_with_its_code(
    client,
    mock_settings_repository,
    local_auth_header,
    local_user_id,
    fake_clerk,
    fake_google,
    calendar_sync,
    connected,
    role,
    code,
):
    if connected:
        fake_clerk.connect_google(local_user_id)
    fake_google.add_calendar("other@group.calendar.google.com", "Annan", role=role)
    mock_settings_repository.get.return_value = _stored(dinner_calendar=CALENDAR)
    body = settings_body(dinnerCalendar={"calendarId": "other@group.calendar.google.com", "colorId": "6"})

    resp = client.put("/api/v1/settings", json=body, headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["code"] == code
    mock_settings_repository.save.assert_not_awaited()
    calendar_sync.wake.assert_not_called()


def test_update_settings_is_500_when_google_cant_be_reached(
    client, mock_settings_repository, local_auth_header, local_user_id, fake_clerk, fake_google
):
    fake_clerk.connect_google(local_user_id)
    fake_google.down = True
    mock_settings_repository.get.return_value = _stored(dinner_calendar=None)
    body = settings_body(dinnerCalendar={"calendarId": "other@group.calendar.google.com", "colorId": "6"})

    resp = client.put("/api/v1/settings", json=body, headers=local_auth_header)

    assert resp.status_code == 500
    assert resp.headers["content-type"] == "application/problem+json"
    assert "code" not in resp.json()
    mock_settings_repository.save.assert_not_awaited()


def test_update_settings_without_the_favourite_gap_is_accepted(client, mock_settings_repository, local_auth_header):
    """An app from before favourites doesn't send it, and must still be able to save the settings (#328)."""
    mock_settings_repository.get.return_value = None
    body = settings_body()
    del body["favouriteRecipeGapDays"]

    resp = client.put("/api/v1/settings", json=body, headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    assert resp.json()["favouriteRecipeGapDays"] == 14
