"""CalendarSyncService with in-memory repositories, a fake Clerk and a fake Google. Today is 14 December 2026."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.generated.models import BaseUnit
from app.repositories.protocols import (
    PlannedDinner,
    RecipeLineFields,
    StoredCalendarEntry,
    StoredDinnerCalendar,
    StoredIngredient,
    StoredProteinFamily,
    StoredRecipe,
)
from app.services.calendar_sync import (
    CalendarSyncService,
    content_hash,
    eaten_entry_title,
    entry_event,
    entry_title,
    event_id,
)
from app.services.plans import EatenDinner, NotCookingDays
from app.services.settings import DEFAULT_SETTINGS
from tests.clerk_helpers import FakeClerk
from tests.google_helpers import FakeGoogle

HOUSEHOLD = "org_sync_1"
WRITER = "user_writer"
TODAY = date(2026, 12, 14)
FAMILY_CAL = "family@group.calendar.google.com"
OTHER_CAL = "other@group.calendar.google.com"
APP_URL = "https://peach.example.com"

PORK = uuid.UUID("00000000-0000-4000-8000-0000000000f1")
TENDERLOIN = uuid.UUID("00000000-0000-4000-8000-0000000000a1")
FLASKFILE = uuid.UUID("00000000-0000-4000-8000-000000000001")
TACOS = uuid.UUID("00000000-0000-4000-8000-000000000002")
SOPPA = uuid.UUID("00000000-0000-4000-8000-000000000003")


@dataclass
class FakeCalendarRepo:
    """CalendarRepositoryProtocol in memory."""

    dinners: list[PlannedDinner] = field(default_factory=list)
    rows: dict[tuple[str, date], StoredCalendarEntry] = field(default_factory=dict)  # (calendar id, day) → entry
    problems: list[tuple[StoredDinnerCalendar, str]] = field(default_factory=list)

    async def today(self) -> date:
        return TODAY

    async def households_to_sync(self, today: date) -> list[str]:
        return [HOUSEHOLD]

    async def planned_dinners(self, household_id: str, since: date) -> list[PlannedDinner]:
        return [d for d in self.dinners if d.day >= since]

    async def entries(self, household_id: str, since: date) -> list[StoredCalendarEntry]:
        return sorted((e for e in self.rows.values() if e.day >= since), key=lambda e: (e.day, e.calendar_id))

    async def forget_before(self, household_id: str, day: date) -> None:
        self.rows = {k: v for k, v in self.rows.items() if v.day >= day}

    async def save_entry(self, household_id: str, entry: StoredCalendarEntry) -> None:
        self.rows[(entry.calendar_id, entry.day)] = entry

    async def forget_entry(self, household_id: str, calendar_id: str, day: date) -> None:
        self.rows.pop((calendar_id, day), None)

    async def set_problem(self, household_id: str, calendar: StoredDinnerCalendar, problem: str) -> None:
        self.problems.append((calendar, problem))


def _recipe(recipe_id: uuid.UUID, name: str, *, emoji: str | None = None, proteins=()) -> StoredRecipe:
    return StoredRecipe(
        id=recipe_id,
        name=name,
        servings=4,
        cooking_minutes=30,
        lines=tuple(RecipeLineFields(ingredient_id=p, amount=Decimal("1")) for p in proteins),
        instructions=None,
        source_url=None,
        leftover_friendly=False,
        freezable=False,
        special_tags=(),
        main_protein_ingredient_id=None,
        emoji=emoji,
        favourite=False,
        is_side=False,
        sides=(),
        protein_ingredient_ids=tuple(proteins),
    )


def _calendar(calendar_id: str = FAMILY_CAL, *, writer: str = WRITER, color: str = "6", problem=None):
    return StoredDinnerCalendar(
        calendar_id=calendar_id,
        calendar_name="Familjen",
        color_id=color,
        connected_by_user_id=writer,
        problem=problem,
    )


class Setup:
    def __init__(self, calendar: StoredDinnerCalendar | None = None) -> None:
        self.repo = FakeCalendarRepo()
        self.settings = MagicMock()
        self.calendar = calendar if calendar is not None else _calendar()
        self.settings.get = AsyncMock(side_effect=lambda _: replace(DEFAULT_SETTINGS, dinner_calendar=self.calendar))
        self.recipes = MagicMock()
        self.recipes.list_for_household = AsyncMock(
            return_value=[
                _recipe(FLASKFILE, "Fläskfilé", proteins=(TENDERLOIN,)),  # 🐷 from its main protein's family
                _recipe(TACOS, "Tacos", emoji="🌮", proteins=(TENDERLOIN,)),  # its own emoji wins
                _recipe(SOPPA, "Soppa"),  # no emoji at all
            ]
        )
        self.ingredients = MagicMock()
        self.ingredients.list_for_household = AsyncMock(
            return_value=[
                StoredIngredient(
                    id=TENDERLOIN,
                    name="Fläskfilé",
                    store_category_id=uuid.uuid4(),
                    base_unit=BaseUnit.G,
                    fresh=True,
                    can_be_frozen=True,
                    freezer_mode=None,
                    thaw_days_ahead=None,
                    is_protein=True,
                    protein_family_id=PORK,
                )
            ]
        )
        self.families = MagicMock()
        self.families.list_for_household = AsyncMock(
            return_value=[StoredProteinFamily(id=PORK, name="Fläsk", emoji="🐷")]
        )
        self.clerk = FakeClerk()
        self.clerk.members.add((HOUSEHOLD, WRITER))
        self.clerk.connect_google(WRITER)
        self.google = FakeGoogle()
        self.google.add_calendar(FAMILY_CAL, "Familjen")
        self.google.add_calendar(OTHER_CAL, "Annan")
        self.thaw_lines: dict[date, str] = {}
        thaw = MagicMock()
        thaw.calendar_lines = AsyncMock(side_effect=lambda household_id, today: dict(self.thaw_lines))
        self.not_cooking = NotCookingDays()
        plans = MagicMock()
        plans.not_cooking_days = AsyncMock(side_effect=lambda household_id, today: self.not_cooking)
        self.service = CalendarSyncService(
            self.repo,
            self.settings,
            self.recipes,
            self.ingredients,
            self.families,
            self.clerk,
            self.google,
            app_url=APP_URL + "/",
            thaw=thaw,
            plans=plans,
        )

    def plan(self, *dinners: tuple[int, uuid.UUID | None, str] | tuple[int, uuid.UUID | None, str, str]) -> None:
        """Dinners by days from today, each with its sides' names."""
        self.repo.dinners = [
            PlannedDinner(day=TODAY + timedelta(days=d[0]), recipe_id=d[1], recipe_name=d[2], side_names=tuple(d[3:]))
            for d in dinners
        ]

    async def sync(self) -> None:
        await self.service.sync(HOUSEHOLD)

    def titles(self, calendar_id: str = FAMILY_CAL) -> dict[str, str]:
        """Day → title of the events in the calendar."""
        return {e["start"]["date"]: e["summary"] for e in self.google.in_calendar(calendar_id).values()}


def _day(offset: int) -> str:
    return (TODAY + timedelta(days=offset)).isoformat()


# ── the entry itself ────────────────────────────────────


def test_entry_title_has_the_emoji_the_recipe_and_the_side():
    assert entry_title("🐷", "Fläskfilé", ["Coleslaw"]) == "🐷 Fläskfilé + Coleslaw"
    assert entry_title("🐷", "Fläskfilé", []) == "🐷 Fläskfilé"
    assert entry_title(None, "Soppa", []) == "Soppa"
    assert entry_title("🐷", "Jerk Pork", ["Mos", "Coleslaw"]) == "🐷 Jerk Pork + Mos, Coleslaw"


def test_the_title_of_a_day_that_only_makes_sides_says_what_is_left_over_and_what_to_make():
    leftovers = EatenDinner(TODAY, FLASKFILE, False, eats=("Jerk Pork", "Coleslaw"), makes=("Mos",))
    freezer = EatenDinner(TODAY, FLASKFILE, True, eats=("Jerk Pork", "Gryta"), makes=("Mos", "Ris"))

    assert eaten_entry_title("🐷", leftovers) == "🐷 Rester: Jerk Pork, Coleslaw. Laga: Mos"
    assert eaten_entry_title("🐷", replace(leftovers, makes=())) == "🐷 Rester: Jerk Pork, Coleslaw"
    assert eaten_entry_title("🐷", replace(freezer, makes=())) == "🐷 Från frysen: Jerk Pork, Gryta"
    assert eaten_entry_title(None, freezer) == "Från frysen: Jerk Pork, Gryta. Laga: Mos, Ris"


async def test_a_day_that_makes_sides_gets_an_entry_with_its_thaw_line():
    setup = Setup()
    setup.not_cooking = NotCookingDays(
        eaten=(EatenDinner(TODAY, FLASKFILE, False, eats=("Fläskfilé",), makes=("Mos",)),)
    )
    setup.thaw_lines = {TODAY: "Kom ihåg att tina 600 g bacon"}

    await setup.sync()

    assert setup.titles() == {_day(0): "🐷 Rester: Fläskfilé. Laga: Mos"}
    [entry] = setup.google.in_calendar(FAMILY_CAL).values()
    assert entry["description"].startswith("Kom ihåg att tina 600 g bacon")


def test_entry_event_is_all_day_in_the_colour_linking_back_to_the_day():
    event = entry_event(day=date(2026, 12, 31), title="🐷 Fläskfilé", color_id="6", link=f"{APP_URL}/?day=2026-12-31")

    assert event == {
        "summary": "🐷 Fläskfilé",
        "description": f"{APP_URL}/?day=2026-12-31",
        "source": {"title": "Foodie", "url": f"{APP_URL}/?day=2026-12-31"},
        "start": {"date": "2026-12-31"},
        "end": {"date": "2027-01-01"},
        "colorId": "6",
        "transparency": "transparent",
        "reminders": {"useDefault": False},
        "status": "confirmed",
    }


def test_event_ids_are_googles_base32hex_and_one_per_household_and_day():
    eid = event_id(HOUSEHOLD, TODAY)

    assert len(eid) == 32
    assert set(eid) <= set("0123456789abcdefghijklmnopqrstuv")
    assert eid == event_id(HOUSEHOLD, TODAY)
    assert eid != event_id(HOUSEHOLD, TODAY + timedelta(days=1))
    assert eid != event_id("org_other", TODAY)


# ── writing ─────────────────────────────────────────────


async def test_confirmed_dinners_get_one_entry_each_with_the_writers_account():
    setup = Setup()
    setup.plan((0, FLASKFILE, "Fläskfilé"), (1, TACOS, "Tacos"), (3, SOPPA, "Soppa"))

    await setup.sync()

    assert setup.titles() == {_day(0): "🐷 Fläskfilé", _day(1): "🌮 Tacos", _day(3): "Soppa"}
    events = setup.google.in_calendar(FAMILY_CAL)
    assert set(events) == {event_id(HOUSEHOLD, TODAY + timedelta(days=d)) for d in (0, 1, 3)}
    assert set(setup.google.written_by.values()) == {f"gtoken:{WRITER}"}
    assert events[event_id(HOUSEHOLD, TODAY)]["description"] == f"{APP_URL}/?day={_day(0)}"
    assert events[event_id(HOUSEHOLD, TODAY)]["colorId"] == "6"
    assert {(cid, day) for cid, day in setup.repo.rows} == {(FAMILY_CAL, TODAY + timedelta(days=d)) for d in (0, 1, 3)}
    assert all(e.written_by == WRITER for e in setup.repo.rows.values())


def test_the_thaw_line_comes_above_the_link_in_the_description():
    event = entry_event(
        day=date(2026, 12, 31),
        title="x",
        color_id="6",
        link=f"{APP_URL}/?day=2026-12-31",
        thaw="Kom ihåg att tina 600 g bacon",
    )

    assert event["description"] == f"Kom ihåg att tina 600 g bacon\n\n{APP_URL}/?day=2026-12-31"


async def test_the_thaw_line_is_written_on_the_dinner_entry_of_the_reminder_day_only():
    setup = Setup()
    setup.plan((0, FLASKFILE, "Fläskfilé"), (1, TACOS, "Tacos"), (3, SOPPA, "Soppa"))
    # A reminder for a day with no entry (day 2) gets no line anywhere.
    setup.thaw_lines = {TODAY + timedelta(days=1): "Kom ihåg att tina 600 g bacon", TODAY + timedelta(days=2): "Spöke"}

    await setup.sync()

    events = setup.google.in_calendar(FAMILY_CAL)
    descriptions = {e["start"]["date"]: e["description"] for e in events.values()}
    assert descriptions[_day(1)] == f"Kom ihåg att tina 600 g bacon\n\n{APP_URL}/?day={_day(1)}"
    assert descriptions[_day(0)] == f"{APP_URL}/?day={_day(0)}"
    assert descriptions[_day(3)] == f"{APP_URL}/?day={_day(3)}"
    assert not any("Spöke" in d for d in descriptions.values())


async def test_the_thaw_line_follows_changes_and_goes_when_the_reminder_does():
    setup = Setup()
    setup.plan((0, FLASKFILE, "Fläskfilé"), (1, TACOS, "Tacos"))
    setup.thaw_lines = {TODAY + timedelta(days=1): "Kom ihåg att tina 600 g bacon"}
    await setup.sync()

    setup.thaw_lines = {TODAY: "Kom ihåg att tina 600 g bacon"}  # swapped, or its thaw days changed
    setup.google.calls.clear()
    await setup.sync()
    descriptions = {e["start"]["date"]: e["description"] for e in setup.google.in_calendar(FAMILY_CAL).values()}
    assert descriptions[_day(0)].startswith("Kom ihåg att tina 600 g bacon")
    assert descriptions[_day(1)] == f"{APP_URL}/?day={_day(1)}"
    assert len(setup.google.calls) == 2

    setup.thaw_lines = {}  # no reminder any more
    await setup.sync()
    descriptions = {e["start"]["date"]: e["description"] for e in setup.google.in_calendar(FAMILY_CAL).values()}
    assert descriptions == {_day(0): f"{APP_URL}/?day={_day(0)}", _day(1): f"{APP_URL}/?day={_day(1)}"}


async def test_the_thaw_line_is_not_written_without_a_dinner_calendar():
    setup = Setup(calendar=None)
    setup.settings.get = AsyncMock(side_effect=lambda _: replace(DEFAULT_SETTINGS, dinner_calendar=None))
    setup.plan((1, TACOS, "Tacos"))
    setup.thaw_lines = {TODAY + timedelta(days=1): "Kom ihåg att tina 600 g bacon"}

    await setup.sync()

    assert setup.google.calls == []


async def test_a_dinners_side_is_in_its_title_and_a_new_side_rewrites_the_entry():
    setup = Setup()
    setup.plan((0, FLASKFILE, "Fläskfilé", "Coleslaw"), (1, TACOS, "Tacos"))
    await setup.sync()

    assert setup.titles() == {_day(0): "🐷 Fläskfilé + Coleslaw", _day(1): "🌮 Tacos"}

    setup.plan((0, FLASKFILE, "Fläskfilé", "ugnsrostad potatis"), (1, TACOS, "Tacos"))
    setup.google.calls.clear()
    await setup.sync()

    assert setup.titles() == {_day(0): "🐷 Fläskfilé + ugnsrostad potatis", _day(1): "🌮 Tacos"}
    assert len(setup.google.calls) == 1  # only the day whose side changed


async def test_a_second_run_with_nothing_changed_calls_google_for_nothing():
    setup = Setup()
    setup.plan((0, FLASKFILE, "Fläskfilé"), (1, TACOS, "Tacos"))
    await setup.sync()
    setup.google.calls.clear()

    await setup.sync()

    assert setup.google.calls == []


async def test_a_changed_dinner_updates_its_entry_only():
    setup = Setup()
    setup.plan((0, FLASKFILE, "Fläskfilé"), (1, TACOS, "Tacos"))
    await setup.sync()
    setup.google.calls.clear()

    setup.plan((0, FLASKFILE, "Fläskfilé"), (1, SOPPA, "Soppa"))  # a swap or re-roll on tomorrow
    await setup.sync()

    assert setup.google.calls == [("put", FAMILY_CAL, event_id(HOUSEHOLD, TODAY + timedelta(days=1)))]
    assert setup.titles() == {_day(0): "🐷 Fläskfilé", _day(1): "Soppa"}


async def test_a_day_without_a_dinner_gets_an_entry_that_becomes_the_dinners_and_back():
    setup = Setup()
    tomorrow = TODAY + timedelta(days=1)
    without = NotCookingDays(without_dinner=(tomorrow,))
    only_write = [("put", FAMILY_CAL, event_id(HOUSEHOLD, tomorrow))]
    setup.plan((0, FLASKFILE, "Fläskfilé"))
    setup.not_cooking = without
    # The reminder for a later day's dinner can fall on a day without one.
    setup.thaw_lines = {tomorrow: "Kom ihåg att tina 600 g bacon"}
    await setup.sync()

    assert setup.titles() == {_day(0): "🐷 Fläskfilé", _day(1): "Ingen middag"}
    assert setup.google.in_calendar(FAMILY_CAL)[event_id(HOUSEHOLD, tomorrow)] == entry_event(
        day=tomorrow,
        title="Ingen middag",
        color_id="6",
        link=f"{APP_URL}/?day={_day(1)}",
        thaw="Kom ihåg att tina 600 g bacon",
    )

    setup.google.calls.clear()
    await setup.sync()
    assert setup.google.calls == []

    setup.plan((0, FLASKFILE, "Fläskfilé"), (1, TACOS, "Tacos"))
    setup.not_cooking = NotCookingDays()
    await setup.sync()
    assert setup.titles() == {_day(0): "🐷 Fläskfilé", _day(1): "🌮 Tacos"}
    assert setup.google.calls == only_write

    setup.google.calls.clear()
    setup.plan((0, FLASKFILE, "Fläskfilé"))
    setup.not_cooking = without
    await setup.sync()
    assert setup.titles() == {_day(0): "🐷 Fläskfilé", _day(1): "Ingen middag"}
    assert setup.google.calls == only_write


async def test_a_day_has_one_entry_and_it_says_what_the_plan_shows():
    """A dinner stored on a day that an event decides isn't shown by the plan, so the calendar doesn't show it."""
    setup = Setup()
    setup.plan((0, FLASKFILE, "Fläskfilé"), (1, TACOS, "Tacos"))
    setup.not_cooking = NotCookingDays(
        eaten=(EatenDinner(TODAY, FLASKFILE, False, eats=("Fläskfilé",), makes=()),),
        without_dinner=(TODAY + timedelta(days=1),),
    )

    await setup.sync()

    assert setup.titles() == {_day(0): "🐷 Rester: Fläskfilé", _day(1): "Ingen middag"}
    assert len(setup.google.calls) == 2


async def test_a_day_that_leaves_the_plan_loses_its_entry():
    setup = Setup()
    setup.plan((0, FLASKFILE, "Fläskfilé"), (1, TACOS, "Tacos"))
    await setup.sync()

    setup.plan((0, FLASKFILE, "Fläskfilé"))  # the plan was cut short
    await setup.sync()

    assert setup.titles() == {_day(0): "🐷 Fläskfilé"}
    assert (FAMILY_CAL, TODAY + timedelta(days=1)) not in setup.repo.rows


async def test_a_deleted_plan_removes_its_entries_from_today_on():
    setup = Setup()
    setup.plan((0, FLASKFILE, "Fläskfilé"), (1, TACOS, "Tacos"))
    await setup.sync()

    setup.plan()
    await setup.sync()

    assert setup.titles() == {}
    assert setup.repo.rows == {}


async def test_days_before_today_are_never_changed_and_their_rows_are_forgotten():
    setup = Setup()
    yesterday = StoredCalendarEntry(
        calendar_id=FAMILY_CAL,
        day=TODAY - timedelta(days=1),
        event_id=event_id(HOUSEHOLD, TODAY - timedelta(days=1)),
        written_by=WRITER,
        content_hash="old",
    )
    setup.repo.rows[(FAMILY_CAL, yesterday.day)] = yesterday
    setup.plan()

    await setup.sync()

    assert setup.google.calls == []
    assert setup.repo.rows == {}


async def test_a_new_colour_rewrites_the_entries():
    setup = Setup()
    setup.plan((0, FLASKFILE, "Fläskfilé"))
    await setup.sync()

    setup.calendar = _calendar(color="11")
    await setup.sync()

    assert setup.google.in_calendar(FAMILY_CAL)[event_id(HOUSEHOLD, TODAY)]["colorId"] == "11"


async def test_a_new_calendar_moves_the_entries_from_today_on():
    setup = Setup()
    setup.plan((0, FLASKFILE, "Fläskfilé"), (2, TACOS, "Tacos"))
    await setup.sync()

    setup.calendar = _calendar(OTHER_CAL)
    await setup.sync()

    assert setup.titles(FAMILY_CAL) == {}
    assert setup.titles(OTHER_CAL) == {_day(0): "🐷 Fläskfilé", _day(2): "🌮 Tacos"}
    assert {cid for cid, _ in setup.repo.rows} == {OTHER_CAL}


async def test_turning_the_sync_off_removes_the_entries_with_the_account_that_wrote_them():
    setup = Setup()
    setup.plan((0, FLASKFILE, "Fläskfilé"))
    await setup.sync()
    setup.calendar = None
    setup.settings.get = AsyncMock(return_value=DEFAULT_SETTINGS)

    await setup.sync()

    assert setup.titles() == {}
    assert setup.repo.rows == {}
    assert setup.google.calls[-1] == ("delete", FAMILY_CAL, event_id(HOUSEHOLD, TODAY))


async def test_old_entries_whose_writer_lost_access_are_forgotten_and_left_in_google():
    setup = Setup()
    setup.plan((0, FLASKFILE, "Fläskfilé"))
    await setup.sync()
    setup.clerk.google_scopes.clear()  # the old writer removed Google
    setup.clerk.connect_google("user_new")
    setup.clerk.members.add((HOUSEHOLD, "user_new"))

    setup.calendar = _calendar(OTHER_CAL, writer="user_new")
    await setup.sync()

    assert setup.titles(FAMILY_CAL) == {_day(0): "🐷 Fläskfilé"}  # left there
    assert setup.titles(OTHER_CAL) == {_day(0): "🐷 Fläskfilé"}
    assert {cid for cid, _ in setup.repo.rows} == {OTHER_CAL}


async def test_a_new_writer_on_the_same_calendar_keeps_the_entries_as_they_are():
    setup = Setup()
    setup.plan((0, FLASKFILE, "Fläskfilé"))
    await setup.sync()
    setup.google.calls.clear()
    setup.clerk.connect_google("user_new")
    setup.clerk.members.add((HOUSEHOLD, "user_new"))

    setup.calendar = _calendar(writer="user_new")
    await setup.sync()

    assert setup.google.calls == []


# ── problems ────────────────────────────────────────────


def _left(setup: Setup) -> None:
    setup.clerk.members.clear()


def _removed_google(setup: Setup) -> None:
    setup.clerk.google_scopes.clear()


def _no_scopes(setup: Setup) -> None:
    setup.clerk.connect_google(WRITER, frozenset({"openid"}))


def _revoked(setup: Setup) -> None:
    setup.google.revoked.add(f"gtoken:{WRITER}")


def _calendar_deleted(setup: Setup) -> None:
    del setup.google.calendars[FAMILY_CAL]


def _read_only(setup: Setup) -> None:
    setup.google.add_calendar(FAMILY_CAL, "Familjen", role="reader")


@pytest.mark.parametrize(
    ("arrange", "problem"),
    [
        (_left, "reconnect"),
        (_removed_google, "reconnect"),
        (_no_scopes, "reconnect"),
        (_revoked, "reconnect"),
        (_calendar_deleted, "calendarUnavailable"),
        (_read_only, "calendarUnavailable"),
    ],
)
async def test_a_problem_only_the_household_can_fix_is_stored_on_the_calendar(arrange, problem):
    setup = Setup()
    setup.plan((0, FLASKFILE, "Fläskfilé"))
    arrange(setup)

    await setup.sync()

    assert setup.repo.problems == [(setup.calendar, problem)]
    assert setup.repo.rows == {}


async def test_a_calendar_with_a_problem_is_left_alone():
    setup = Setup()
    setup.plan((0, FLASKFILE, "Fläskfilé"))
    await setup.sync()
    setup.google.calls.clear()
    setup.plan()  # the plan changed, but the calendar can't be written to

    setup.calendar = _calendar(problem="reconnect")
    await setup.sync()

    assert setup.google.calls == []
    assert setup.repo.problems == []
    assert (FAMILY_CAL, TODAY) in setup.repo.rows


@pytest.mark.parametrize("down", ["clerk", "google"])
async def test_an_outage_stops_the_run_without_a_problem_and_the_next_run_carries_on(down):
    setup = Setup()
    setup.plan((0, FLASKFILE, "Fläskfilé"), (1, TACOS, "Tacos"), (2, SOPPA, "Soppa"))
    if down == "clerk":
        setup.clerk.down = True
    else:
        setup.google.fail_after = 1  # the first entry is written, then Google stops answering

    await setup.sync()

    assert setup.repo.problems == []
    assert len(setup.repo.rows) == (0 if down == "clerk" else 1)

    setup.clerk.down = False
    setup.google.fail_after = None
    await setup.sync()

    assert setup.titles() == {_day(0): "🐷 Fläskfilé", _day(1): "🌮 Tacos", _day(2): "Soppa"}


async def test_the_stored_hash_is_the_events():
    setup = Setup()
    setup.plan((0, SOPPA, "Soppa"))

    await setup.sync()

    event = entry_event(day=TODAY, title="Soppa", color_id="6", link=f"{APP_URL}/?day={_day(0)}")
    assert setup.repo.rows[(FAMILY_CAL, TODAY)].content_hash == content_hash(event)


async def test_without_settings_nothing_is_written():
    setup = Setup()
    setup.settings.get = AsyncMock(return_value=None)
    setup.plan((0, SOPPA, "Soppa"))

    await setup.sync()

    assert setup.google.calls == []
