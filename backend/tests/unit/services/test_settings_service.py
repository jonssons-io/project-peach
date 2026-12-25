"""SettingsService with a mocked repository: the defaults, what is saved, and the dinner calendar rules."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.generated.models import HouseholdSettingsInput, ProblemCode
from app.problems import ProblemError
from app.repositories.protocols import StoredDinnerCalendar, StoredSettings
from app.services.calendar import CalendarService
from app.services.household import Household
from app.services.settings import DEFAULT_SETTINGS, SettingsService
from app.weekdays import WEEKDAYS
from tests.clerk_helpers import FakeClerk
from tests.google_helpers import FakeGoogle
from tests.settings_helpers import DEFAULT_SETTINGS_JSON, settings_body

HOUSEHOLD = Household(id="org_unit_1", user_id="user_unit_1")

CALENDAR = StoredDinnerCalendar(
    calendar_id="family@group.calendar.google.com",
    calendar_name="Familjen",
    color_id="6",
    connected_by_user_id="user_writer",
)


class _Setup:
    """The service with a fake Clerk and Google: the caller has Google with the calendar scopes, and Google has
    Familjen (writer), Annan (writer) and Helgdagar (reader)."""

    def __init__(self, stored: StoredSettings | None = None) -> None:
        self.repo = _repo(stored)
        self.clerk = FakeClerk()
        self.clerk.connect_google(HOUSEHOLD.user_id)
        self.google = FakeGoogle()
        self.google.add_calendar(CALENDAR.calendar_id, "Familjen")
        self.google.add_calendar("other@group.calendar.google.com", "Annan")
        self.google.add_calendar("holidays@group.calendar.google.com", "Helgdagar", role="reader")
        self.calendar_sync = MagicMock()
        self.service = SettingsService(self.repo, CalendarService(self.clerk, self.google), self.calendar_sync)

    @property
    def saved(self) -> StoredSettings:
        return self.repo.save.await_args.args[1]


def _service(stored: StoredSettings | None = None) -> SettingsService:
    return _Setup(stored).service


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
        favourite_recipe_gap_days=8,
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
    setup = _Setup()

    result = await setup.service.get(HOUSEHOLD)

    assert result.model_dump(mode="json", by_alias=True) == DEFAULT_SETTINGS_JSON
    setup.repo.get.assert_awaited_once_with("org_unit_1")
    setup.repo.save.assert_not_awaited()


def test_the_defaults_are_the_ones_in_affine_and_the_frontend():
    assert DEFAULT_SETTINGS.protein_gap_days == 7
    assert DEFAULT_SETTINGS.protein_family_gap_days == 2
    assert DEFAULT_SETTINGS.recipe_gap_days == 14
    assert DEFAULT_SETTINGS.favourite_recipe_gap_days == 14
    assert DEFAULT_SETTINGS.pack_tolerance_percent == 20
    assert DEFAULT_SETTINGS.default_servings == 4
    assert DEFAULT_SETTINGS.max_cooking_minutes == dict.fromkeys(WEEKDAYS)
    assert DEFAULT_SETTINGS.dinner_calendar is None


async def test_get_returns_the_saved_settings():
    result = await _service(_stored(CALENDAR)).get(HOUSEHOLD)

    assert result.recipe_gap_days == 21
    assert result.max_cooking_minutes.tuesday == 20
    assert result.dinner_calendar is not None
    assert result.dinner_calendar.calendar_name == "Familjen"
    assert result.dinner_calendar.connected_by_user_id == "user_writer"
    assert result.dinner_calendar.problem is None


async def test_get_shows_the_calendars_problem():
    stored = _stored(StoredDinnerCalendar(**{**CALENDAR.__dict__, "problem": "reconnect"}))

    result = await _service(stored).get(HOUSEHOLD)

    assert result.model_dump(mode="json", by_alias=True)["dinnerCalendar"]["problem"] == "reconnect"


# ── update ──────────────────────────────────────────────


async def test_update_saves_every_field_for_the_household_and_returns_them():
    setup = _Setup()

    result = await setup.service.update(HOUSEHOLD, _input())

    setup.repo.save.assert_awaited_once()
    household_id, saved = setup.repo.save.await_args.args
    assert household_id == "org_unit_1"
    assert saved == StoredSettings(
        max_cooking_minutes={**dict.fromkeys(WEEKDAYS), "monday": 30, "wednesday": 45, "friday": 600},
        protein_gap_days=10,
        protein_family_gap_days=0,
        recipe_gap_days=365,
        favourite_recipe_gap_days=90,
        big_shopping_day="thursday",
        weekly_shopping_day="monday",
        always_make_leftovers=True,
        pack_tolerance_percent=0,
        default_servings=6,
        dinner_calendar=None,
    )
    assert result.model_dump(mode="json", by_alias=True) == settings_body()
    setup.calendar_sync.wake.assert_not_called()  # no calendar before or after


async def test_update_with_null_calendar_turns_the_sync_off_and_wakes_it_to_remove_the_entries():
    setup = _Setup(_stored(CALENDAR))

    result = await setup.service.update(HOUSEHOLD, _input(dinnerCalendar=None))

    assert result.dinner_calendar is None
    assert setup.saved.dinner_calendar is None
    setup.calendar_sync.wake.assert_called_once_with("org_unit_1")


async def test_update_with_the_same_calendar_keeps_its_name_and_writer_and_changes_the_colour():
    setup = _Setup(_stored(CALENDAR))
    setup.google.down = True  # Google isn't asked: the calendar was checked when it was picked

    await setup.service.update(HOUSEHOLD, _input(dinnerCalendar=_calendar_input(color_id="11")))

    assert setup.saved.dinner_calendar == StoredDinnerCalendar(
        calendar_id=CALENDAR.calendar_id,
        calendar_name="Familjen",
        color_id="11",
        connected_by_user_id="user_writer",
    )
    setup.calendar_sync.wake.assert_called_once_with("org_unit_1")  # the entries get the new colour


async def test_update_with_the_same_calendar_and_colour_doesnt_wake_the_sync():
    setup = _Setup(_stored(CALENDAR))

    await setup.service.update(HOUSEHOLD, _input(dinnerCalendar=_calendar_input(color_id=CALENDAR.color_id)))

    assert setup.saved.dinner_calendar == CALENDAR
    setup.calendar_sync.wake.assert_not_called()


@pytest.mark.parametrize(
    ("stored", "calendar_id", "name"),
    [
        (None, CALENDAR.calendar_id, "Familjen"),  # nothing saved yet
        (_stored(), CALENDAR.calendar_id, "Familjen"),  # saved, with sync off
        (_stored(CALENDAR), "other@group.calendar.google.com", "Annan"),  # another calendar
    ],
)
async def test_a_new_calendar_is_checked_with_google_and_the_caller_becomes_its_writer(stored, calendar_id, name):
    setup = _Setup(stored)

    result = await setup.service.update(HOUSEHOLD, _input(dinnerCalendar=_calendar_input(calendar_id)))

    assert setup.saved.dinner_calendar == StoredDinnerCalendar(
        calendar_id=calendar_id, calendar_name=name, color_id="11", connected_by_user_id="user_unit_1"
    )
    assert result.dinner_calendar is not None
    assert result.dinner_calendar.connected_by_user_id == "user_unit_1"
    setup.calendar_sync.wake.assert_called_once_with("org_unit_1")


@pytest.mark.parametrize("problem", ["reconnect", "calendarUnavailable"])
async def test_saving_the_same_calendar_while_it_has_a_problem_checks_it_again_and_clears_the_problem(problem):
    broken = StoredDinnerCalendar(**{**CALENDAR.__dict__, "problem": problem})
    setup = _Setup(_stored(broken))

    await setup.service.update(HOUSEHOLD, _input(dinnerCalendar=_calendar_input(color_id="6")))

    assert setup.saved.dinner_calendar == StoredDinnerCalendar(
        calendar_id=CALENDAR.calendar_id,
        calendar_name="Familjen",
        color_id="6",
        connected_by_user_id="user_unit_1",
        problem=None,
    )
    setup.calendar_sync.wake.assert_called_once_with("org_unit_1")


def _no_google(setup: _Setup) -> None:
    setup.clerk.google_scopes.clear()


def _sign_in_scopes_only(setup: _Setup) -> None:
    setup.clerk.connect_google(HOUSEHOLD.user_id, frozenset({"openid", "email"}))


def _revoked(setup: _Setup) -> None:
    setup.google.revoked.add(f"gtoken:{HOUSEHOLD.user_id}")


def _read_only(setup: _Setup) -> None:
    setup.google.add_calendar(CALENDAR.calendar_id, "Familjen", role="reader")


def _unknown(setup: _Setup) -> None:
    del setup.google.calendars[CALENDAR.calendar_id]


@pytest.mark.parametrize(
    ("arrange", "code"),
    [
        (_no_google, ProblemCode.CALENDAR_ACCESS_MISSING),
        (_sign_in_scopes_only, ProblemCode.CALENDAR_ACCESS_MISSING),
        (_revoked, ProblemCode.CALENDAR_ACCESS_MISSING),
        (_read_only, ProblemCode.CALENDAR_NOT_WRITABLE),
        (_unknown, ProblemCode.CALENDAR_NOT_WRITABLE),
    ],
)
async def test_a_calendar_the_caller_cant_use_is_422_with_its_code_and_nothing_is_saved(arrange, code):
    setup = _Setup(_stored())
    arrange(setup)

    with pytest.raises(ProblemError) as raised:
        await setup.service.update(HOUSEHOLD, _input(dinnerCalendar=_calendar_input()))

    assert raised.value.status_code == 422
    assert raised.value.code == code
    setup.repo.save.assert_not_awaited()
    setup.calendar_sync.wake.assert_not_called()


@pytest.mark.parametrize("down", ["clerk", "google"])
async def test_a_google_or_clerk_outage_during_the_check_is_500_and_nothing_is_saved(down):
    setup = _Setup(_stored())
    if down == "clerk":
        setup.clerk.down = True
    else:
        setup.google.down = True

    with pytest.raises(HTTPException) as raised:
        await setup.service.update(HOUSEHOLD, _input(dinnerCalendar=_calendar_input()))

    assert raised.value.status_code == 500
    setup.repo.save.assert_not_awaited()


# ── the favourite gap (#328) ────────────────────────────


@pytest.mark.parametrize("sent", [{}, {"favouriteRecipeGapDays": None}])
@pytest.mark.parametrize("has_saved", [True, False])
async def test_a_favourite_gap_left_out_keeps_the_saved_one_or_the_default(has_saved, sent):
    setup = _Setup(_stored()) if has_saved else _Setup()
    body = settings_body()
    del body["favouriteRecipeGapDays"]

    result = await setup.service.update(HOUSEHOLD, HouseholdSettingsInput.model_validate(body | sent))

    assert setup.saved.favourite_recipe_gap_days == (8 if has_saved else 14)
    assert result.favourite_recipe_gap_days == (8 if has_saved else 14)
    assert setup.saved.recipe_gap_days == 365


async def test_a_favourite_gap_of_zero_is_saved_as_zero():
    setup = _Setup(_stored())

    await setup.service.update(HOUSEHOLD, _input(favouriteRecipeGapDays=0))

    assert setup.saved.favourite_recipe_gap_days == 0
