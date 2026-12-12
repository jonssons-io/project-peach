"""SettingsService with a mocked repository: the defaults, what is saved, and the dinner calendar rules."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.generated.models import HouseholdSettingsInput
from app.repositories.protocols import StoredDinnerCalendar, StoredSettings
from app.services.household import Household
from app.services.settings import DEFAULT_SETTINGS, SettingsService
from app.weekdays import WEEKDAYS
from tests.settings_helpers import DEFAULT_SETTINGS_JSON, settings_body

HOUSEHOLD = Household(id="org_unit_1", user_id="user_unit_1")

CALENDAR = StoredDinnerCalendar(
    calendar_id="family@group.calendar.google.com",
    calendar_name="Familjen",
    color_id="6",
    connected_by_user_id="user_writer",
)


def _repo(stored: StoredSettings | None = None) -> MagicMock:
    repo = MagicMock()
    repo.get = AsyncMock(return_value=stored)
    repo.save = AsyncMock()
    return repo


def _stored(calendar: StoredDinnerCalendar | None = None) -> StoredSettings:
    return StoredSettings(
        max_cooking_minutes={**dict.fromkeys(WEEKDAYS), "tuesday": 20},
        protein_gap_days=5,
        protein_family_gap_days=1,
        recipe_gap_days=21,
        big_shopping_day="friday",
        weekly_shopping_day="sunday",
        always_make_leftovers=True,
        pack_tolerance_percent=15,
        default_servings=3,
        dinner_calendar=calendar,
    )


def _input(**changes) -> HouseholdSettingsInput:
    return HouseholdSettingsInput.model_validate(settings_body(**changes))


def _calendar_input(calendar_id: str = CALENDAR.calendar_id, color_id: str = "11") -> dict[str, str]:
    return {"calendarId": calendar_id, "colorId": color_id}


# ── get ─────────────────────────────────────────────────


async def test_get_without_saved_settings_returns_the_defaults_and_saves_nothing():
    repo = _repo()

    result = await SettingsService(repo).get(HOUSEHOLD)

    assert result.model_dump(mode="json", by_alias=True) == DEFAULT_SETTINGS_JSON
    repo.get.assert_awaited_once_with("org_unit_1")
    repo.save.assert_not_awaited()


def test_the_defaults_are_the_ones_in_affine_and_the_frontend():
    assert DEFAULT_SETTINGS.protein_gap_days == 7
    assert DEFAULT_SETTINGS.protein_family_gap_days == 2
    assert DEFAULT_SETTINGS.recipe_gap_days == 14
    assert DEFAULT_SETTINGS.pack_tolerance_percent == 20
    assert DEFAULT_SETTINGS.default_servings == 4
    assert DEFAULT_SETTINGS.max_cooking_minutes == dict.fromkeys(WEEKDAYS)
    assert DEFAULT_SETTINGS.dinner_calendar is None


async def test_get_returns_the_saved_settings():
    result = await SettingsService(_repo(_stored(CALENDAR))).get(HOUSEHOLD)

    assert result.recipe_gap_days == 21
    assert result.max_cooking_minutes.tuesday == 20
    assert result.dinner_calendar is not None
    assert result.dinner_calendar.calendar_name == "Familjen"
    assert result.dinner_calendar.connected_by_user_id == "user_writer"


# ── update ──────────────────────────────────────────────


async def test_update_saves_every_field_for_the_household_and_returns_them():
    repo = _repo()

    result = await SettingsService(repo).update(HOUSEHOLD, _input())

    repo.save.assert_awaited_once()
    household_id, saved = repo.save.await_args.args
    assert household_id == "org_unit_1"
    assert saved == StoredSettings(
        max_cooking_minutes={**dict.fromkeys(WEEKDAYS), "monday": 30, "wednesday": 45, "friday": 600},
        protein_gap_days=10,
        protein_family_gap_days=0,
        recipe_gap_days=365,
        big_shopping_day="thursday",
        weekly_shopping_day="monday",
        always_make_leftovers=True,
        pack_tolerance_percent=0,
        default_servings=6,
        dinner_calendar=None,
    )
    assert result.model_dump(mode="json", by_alias=True) == settings_body()


async def test_update_with_null_calendar_turns_the_sync_off():
    repo = _repo(_stored(CALENDAR))

    result = await SettingsService(repo).update(HOUSEHOLD, _input(dinnerCalendar=None))

    assert result.dinner_calendar is None
    assert repo.save.await_args.args[1].dinner_calendar is None


async def test_update_with_the_same_calendar_keeps_its_name_and_writer_and_changes_the_colour():
    repo = _repo(_stored(CALENDAR))

    await SettingsService(repo).update(HOUSEHOLD, _input(dinnerCalendar=_calendar_input(color_id="11")))

    assert repo.save.await_args.args[1].dinner_calendar == StoredDinnerCalendar(
        calendar_id=CALENDAR.calendar_id,
        calendar_name="Familjen",
        color_id="11",
        connected_by_user_id="user_writer",
    )


@pytest.mark.parametrize(
    ("stored", "calendar_id"),
    [
        (None, CALENDAR.calendar_id),  # nothing saved yet
        (_stored(), CALENDAR.calendar_id),  # saved, with sync off
        (_stored(CALENDAR), "other@group.calendar.google.com"),  # another calendar
    ],
)
async def test_update_with_a_new_calendar_is_422_until_google_calendar_is_built(stored, calendar_id):
    repo = _repo(stored)

    with pytest.raises(HTTPException) as raised:
        await SettingsService(repo).update(HOUSEHOLD, _input(dinnerCalendar=_calendar_input(calendar_id)))

    assert raised.value.status_code == 422
    assert "Google Calendar" in raised.value.detail
    repo.save.assert_not_awaited()
