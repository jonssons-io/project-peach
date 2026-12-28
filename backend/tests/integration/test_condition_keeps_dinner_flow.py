"""
A change to an event keeps the day's dinner unless the event makes another one necessary (#373), end to end against the
database of the local compose stack. Every response is checked against openapi/peach.yaml. Every test uses its own
household. "Today" is the database's date in Swedish time.

The planner picks at random, so a kept dinner is always one of nine that fit the day just as well, and each test changes
the day several times: a day that was picked again each time would keep its dinner once in thousands of runs. A recipe
that can be cooked double is made after the plan where that matters, and the plan's others can't be, so the planner
can't have given it to another day.
"""

import uuid
from datetime import date, timedelta

import httpx
import pytest

from app.weekdays import WEEKDAYS
from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url
from tests.integration.test_no_cooking_flow import DAYS, EVENTS, Home
from tests.integration.test_plans_flow import _query

OTHERS = [f"Annan {number}" for number in range(8)]


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


@pytest.fixture
def headers(local_jwt_secret) -> dict[str, str]:
    org_id = f"org_it_{uuid.uuid4().hex}"
    return {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_keeps_dinner', org_id)}"}


@pytest.fixture(scope="module")
def today() -> date:
    return _query("SELECT (now() AT TIME ZONE 'Europe/Stockholm')::date")[0][0]


@pytest.fixture
def tomorrow(today) -> date:
    return today + timedelta(days=1)


class Household(Home):
    """`Home`, with eight more mains that fit any day (10 minutes), and its current plan of either status."""

    status = "active"

    def __init__(self, client, headers) -> None:
        super().__init__(client, headers)
        for name in OTHERS:
            self.make(name, "Bröd", minutes=10, leftoverFriendly=False)

    def start(self, first: date, days: int, status: str = "active") -> dict:
        self.status = status
        if status == "active":
            return self.plan(first, days)
        body = {"firstDay": first.isoformat(), "lastDay": (first + timedelta(days=days - 1)).isoformat()}
        return self._send("POST", "/api/v1/plans", body, 201)

    def day(self, day: date, status: str | None = None) -> dict:
        plan = self._send("GET", "/api/v1/plans/current", None, 200)[status or self.status]
        return next(planned for planned in plan["days"] if planned["date"] == day.isoformat())

    def dinner(self, day: date) -> dict:
        return self.day(day)["dinner"]

    def eats(self, day: date) -> str:
        names = {i: name for name, i in self.recipes.items()}
        return names[self.dinner(day)["recipeId"]]

    def put(self, plan: dict, day: date, name: str) -> None:
        resp = self.place(plan, day, name)
        assert resp.status_code == 200, resp.text

    def choose(self, plan: dict, day: date, *sides: dict) -> None:
        self._send("PUT", f"/api/v1/plans/{plan['id']}/days/{day.isoformat()}/sides", {"sides": list(sides)}, 200)

    def change(self, event: dict, day: date, kind: str, **fields) -> None:
        body = {"kind": kind, "date": day.isoformat(), "note": None, **fields}
        self._send("PUT", f"{EVENTS}/{event['id']}", body, 200)

    def remove(self, event: dict) -> None:
        self._send("DELETE", f"{EVENTS}/{event['id']}", None, 200)

    def limit(self, day: date, minutes: int | None) -> None:
        self.settings(maxCookingMinutes=dict.fromkeys(WEEKDAYS) | {WEEKDAYS[day.weekday()]: minutes})

    def box(self, name: str, servings: int) -> str:
        body = {"recipeId": self.recipes[name], "servings": servings}
        return self._send("POST", "/api/v1/freezer-meals", body, 201)["id"]

    def boxes(self) -> dict[str, tuple[int, str | None]]:
        """Each ready-made meal's servings and the day that reserved it."""
        groups = self._send("GET", "/api/v1/freezer-meals", None, 200)
        return {meal["id"]: (meal["servings"], meal["plannedFor"]) for group in groups for meal in group["meals"]}

    def from_freezer(self, day: date) -> set[str]:
        return {meal["mealId"] for meal in self.dinner(day)["fromFreezer"]}


@pytest.fixture
def home(client, headers) -> Household:
    return Household(client, headers)


# ── more servings ─


@pytest.mark.parametrize("status", ["draft", "active"])
@pytest.mark.parametrize("picked_by", ["the household", "the planner"])
def test_more_servings_changes_only_the_amounts(home, today, status, picked_by):
    home.make("Egen", always=["Mos"], varied=["Rostade morötter", "Tomatsallad"])
    plan = home.start(today, 1, status)
    if picked_by == "the household":
        home.put(plan, today, "Egen")
        home.choose(plan, today, home.side("Mos"), home.side("Rostade morötter"))
    before = home.dinner(today)

    event = home.event(today, "moreServings", servings=6)
    assert (home.dinner(today)["recipeId"], home.dinner(today)["servings"]) == (before["recipeId"], 6)
    if status == "active" and picked_by == "the household":
        assert home.shopping() == {"Fläsk": 200, "Potatis": pytest.approx(200), "Morot": pytest.approx(200)}
    for servings in (4, 9, 5):
        home.change(event, today, "moreServings", servings=servings)
        dinner = home.dinner(today)
        assert (dinner["recipeId"], dinner["servings"]) == (before["recipeId"], servings)
        assert [side.get("recipeId") for side in dinner["sides"]] == [s.get("recipeId") for s in before["sides"]]
    home.remove(event)

    assert home.dinner(today) == before
    assert home.day(today)["brokenRules"] == []


def test_more_servings_keeps_the_extra_and_a_box_that_another_day_has_reserved(home, today, tomorrow):
    home.settings(alwaysMakeLeftovers=True)
    # A draft, whose reserved boxes are still listed.
    plan = home.start(today, 3, "draft")
    home.make("Gryta", freezable=True)
    home.put(plan, today, "Gryta")
    [box] = home.boxes()
    later = today + timedelta(days=2)
    home.event(later, "needLeftovers", source={"from": "freezer", "mealIds": [box]})

    event = home.event(today, "moreServings", servings=8)
    home.change(event, today, "moreServings", servings=5)

    assert home.eats(today) == "Gryta"
    assert home.dinner(today)["servings"] == 8
    assert home.dinner(today)["extra"] == {"use": "freezer", "servings": 3, "freezerServings": 3, "date": None}
    assert home.boxes() == {box: (3, later.isoformat())}
    assert home.from_freezer(later) == {box}
    home.remove(event)
    assert home.boxes() == {box: (3, later.isoformat())}


def test_the_leftovers_day_and_its_sides_stay_when_either_day_gets_more_servings(home, today, tomorrow):
    home.settings(alwaysMakeLeftovers=True)
    plan = home.start(today, 2)
    home.make("Gryta", always=["Coleslaw", "Mos"])
    home._send("DELETE", f"/api/v1/plans/{plan['id']}/days/{tomorrow.isoformat()}/dinner", None, 200)
    home.put(plan, today, "Gryta")
    path = f"/api/v1/plans/{plan['id']}/days/{today.isoformat()}/extra"
    home._send("PUT", path, {"use": "day", "date": tomorrow.isoformat()}, 200)
    home.choose(plan, tomorrow, {**home.side("Coleslaw"), "leftovers": False}, home.side("Mos"))
    before = home.day(tomorrow)

    cooking = home.event(today, "moreServings", servings=6)

    assert home.eats(today) == "Gryta"
    assert home.dinner(today)["servings"] == 9
    assert home.day(tomorrow) == before
    eating = home.event(tomorrow, "moreServings", servings=5)
    assert (home.dinner(tomorrow)["leftoversOf"], home.dinner(tomorrow)["servings"]) == (today.isoformat(), 5)
    assert home.dinner(today)["servings"] == 11
    assert home.dinner(today)["extra"] == {
        "use": "day",
        "servings": 5,
        "freezerServings": 0,
        "date": tomorrow.isoformat(),
    }
    assert home.sides(tomorrow) == {"Coleslaw": False, "Mos": False}
    home.remove(eating)
    home.remove(cooking)
    assert home.day(tomorrow) == before
    assert home.dinner(today)["servings"] == 6


# ── a time limit ─


def test_a_time_limit_keeps_a_dinner_that_fits_it_and_replaces_one_that_doesnt(home, today):
    home.make("Egen", minutes=40)
    plan = home.start(today, 1)
    home.put(plan, today, "Egen")

    event = home.event(today, "limitedTime", maxMinutes=60)
    for minutes in (40, 50, 45):
        home.change(event, today, "limitedTime", maxMinutes=minutes)
        assert home.eats(today) == "Egen"
    home.change(event, today, "limitedTime", maxMinutes=39)

    picked = home.eats(today)
    assert picked in OTHERS
    home.remove(event)
    assert home.eats(today) == picked


def test_removing_a_time_limit_brings_back_the_weekdays(home, today):
    home.make("Egen", minutes=40)
    home.limit(today, 30)
    event = home.event(today, "limitedTime", maxMinutes=60)
    plan = home.start(today, 1)
    home.put(plan, today, "Egen")
    assert home.day(today)["brokenRules"] == []

    home.remove(event)

    assert home.eats(today) in OTHERS


def test_a_rule_the_dinner_already_broke_never_replaces_it(home, today):
    home.make("Egen", minutes=40)
    home.make("Fest", minutes=10, specialTags=["Fest"])
    home.limit(today, 30)
    plan = home.start(today, 1)
    home.put(plan, today, "Egen")
    assert [rule["rule"] for rule in home.day(today)["brokenRules"]] == ["weekdayTime"]

    more = home.event(today, "moreServings", servings=5)
    longer = home.event(today, "limitedTime", maxMinutes=35)
    assert home.eats(today) == "Egen"
    assert [rule["rule"] for rule in home.day(today)["brokenRules"]] == ["limitedTime"]
    home.remove(more)

    assert home.eats(today) == "Egen"
    # A shorter limit does replace it, although it was over the old one too.
    home.change(longer, today, "limitedTime", maxMinutes=34)
    assert home.eats(today) in OTHERS
    home.remove(longer)
    home.put(plan, today, "Egen")
    # A gap never replaces it either.
    home.settings(recipeGapDays=5, favouriteRecipeGapDays=5)
    home._send(
        "PUT", f"{DAYS}/{(today + timedelta(days=2)).isoformat()}/dinner", {"recipeId": home.recipes["Egen"]}, 200
    )
    home.event(today, "moreServings", servings=5)
    assert home.eats(today) == "Egen"
    assert "recipeGap" in [rule["rule"] for rule in home.day(today)["brokenRules"]]


def test_a_time_limit_counts_the_dinners_sides(home, today):
    # "Mos" takes 30 minutes, "Rostade morötter" 25 and "Tomatsallad" none.
    home.make("Egen", minutes=10, always=["Gurka"], varied=["Rostade morötter", "Tomatsallad"])
    home.make("Med mos", minutes=10, always=["Mos"])
    plan = home.start(today, 1)
    home.put(plan, today, "Egen")
    home.choose(plan, today, home.side("Gurka"), home.side("Rostade morötter"))
    slow = {"Gurka": False, "Rostade morötter": False}

    event = home.event(today, "limitedTime", maxMinutes=25)
    assert (home.eats(today), home.sides(today)) == ("Egen", slow)
    home.change(event, today, "limitedTime", maxMinutes=24)
    assert (home.eats(today), home.sides(today)) == ("Egen", {"Gurka": False, "Tomatsallad": False})
    assert home.day(today)["brokenRules"] == []

    home.put(plan, today, "Med mos")
    home.change(event, today, "limitedTime", maxMinutes=30)
    assert home.eats(today) == "Med mos"
    home.change(event, today, "limitedTime", maxMinutes=29)
    assert home.eats(today) in (*OTHERS, "Egen")


# ── a special day ─


def test_a_special_day_keeps_a_dinner_with_its_tag_and_an_ordinary_day_one_without(home, today):
    home.make("Kräftor", specialTags=["Kräftskiva", "Fest"])
    home.make("Tårta", specialTags=["Fest"])
    home.make("Egen")
    plan = home.start(today, 1)
    home.put(plan, today, "Kräftor")

    event = home.event(today, "special", tag="fest")
    assert home.eats(today) == "Kräftor"
    home.put(plan, today, "Tårta")
    home.change(event, today, "special", tag="Fest")
    assert home.eats(today) == "Tårta"
    home.change(event, today, "special", tag="Kräftskiva")
    assert home.eats(today) == "Kräftor"
    # An ordinary dinner placed on the special day fits the day the event leaves behind.
    home.put(plan, today, "Egen")
    home.remove(event)
    assert home.eats(today) == "Egen"

    event = home.event(today, "special", tag="Fest")
    assert home.eats(today) in ("Kräftor", "Tårta")
    home.remove(event)
    assert home.eats(today) in (*OTHERS, "Egen")


# ── a day without cooking ─


def test_a_day_without_cooking_keeps_a_dinner_that_needs_none(home, today):
    for number in range(8):
        home.make(f"Skål {number}", "Tomat", minutes=0)
    home.make("Toast", "Bröd", minutes=0, always=["Gurka"], varied=["Rostade morötter", "Tomatsallad"])
    plan = home.start(today, 1)
    home.put(plan, today, "Toast")
    home.choose(plan, today, home.side("Gurka"), home.side("Rostade morötter"))

    event = home.event(today)

    # Only the varied side that needs cooking is picked again.
    assert home.eats(today) == "Toast"
    assert home.sides(today) == {"Gurka": False, "Tomatsallad": False}
    home.choose(plan, today, home.side("Rostade morötter"))
    more = home.event(today, "moreServings", servings=5)
    # And not when the event was there already: the household chose the side.
    assert home.sides(today) == {"Rostade morötter": False}
    home.remove(more)
    home.remove(event)
    assert (home.eats(today), home.sides(today)) == ("Toast", {"Rostade morötter": False})

    home.put(plan, today, "Annan 1")
    home.event(today)
    assert home.eats(today).startswith(("Skål", "Toast"))


def test_a_day_without_cooking_keeps_its_leftovers_when_the_event_is_removed(home, today, tomorrow):
    home.make("Gryta")
    plan = home.start(today, 2)
    home.put(plan, today, "Gryta")
    event = home.event(tomorrow)
    before = home.day(tomorrow)
    assert before["dinner"]["leftoversOf"] == today.isoformat()

    # The day it eats from is changed too, and is still cooked for both.
    more = home.event(today, "moreServings", servings=5)
    assert (home.eats(today), home.dinner(today)["servings"]) == ("Gryta", 8)
    assert home.day(tomorrow) == before
    home.remove(event)
    home.remove(more)

    assert home.day(tomorrow) == before
    assert home.dinner(today)["extra"] == {
        "use": "day",
        "servings": 3,
        "freezerServings": 0,
        "date": tomorrow.isoformat(),
    }


# ── the planner's leftovers days and ready-made meals days ─


def _leftovers(home: Household, today: date, tomorrow: date, **recipe) -> dict:
    home.settings(alwaysMakeLeftovers=True)
    plan = home.start(today, 2)
    home.make("Gryta", **recipe)
    home._send("DELETE", f"/api/v1/plans/{plan['id']}/days/{tomorrow.isoformat()}/dinner", None, 200)
    home.put(plan, today, "Gryta")
    path = f"/api/v1/plans/{plan['id']}/days/{today.isoformat()}/extra"
    home._send("PUT", path, {"use": "day", "date": tomorrow.isoformat()}, 200)
    assert home.dinner(tomorrow)["leftoversOf"] == today.isoformat()
    return plan


def test_a_leftovers_day_stays_while_it_fits_its_events(home, today, tomorrow):
    plan = _leftovers(home, today, tomorrow, always=["Mos"], specialTags=["Fest"])
    home.make("Kräftor", specialTags=["Kräftskiva"])
    before = home.day(tomorrow)

    event = home.event(tomorrow, "limitedTime", maxMinutes=30)
    special = home.event(tomorrow, "special", tag="Fest")
    assert home.day(tomorrow) == before
    # The day it eats from can still be told to keep its extra there.
    path = f"/api/v1/plans/{plan['id']}/days/{today.isoformat()}/extra"
    home._send("PUT", path, {"use": "day", "date": tomorrow.isoformat()}, 200)
    home.remove(event)
    home.remove(special)
    assert home.day(tomorrow) == before

    # Mos takes 30 minutes, and is always served.
    home.event(tomorrow, "limitedTime", maxMinutes=29)
    assert home.dinner(tomorrow)["leftoversOf"] is None
    assert home.eats(tomorrow) in OTHERS
    assert home.eats(today) == "Gryta"
    assert home.dinner(today)["extra"]["use"] == "none"


def test_a_leftovers_day_without_the_special_days_tag_is_picked_again(home, today, tomorrow):
    _leftovers(home, today, tomorrow)
    home.make("Kräftor", specialTags=["Kräftskiva"])

    home.event(tomorrow, "special", tag="Kräftskiva")

    assert home.eats(tomorrow) == "Kräftor"
    assert home.eats(today) == "Gryta"


def test_only_a_varied_side_that_takes_too_long_is_picked_again(home, today, tomorrow):
    plan = _leftovers(home, today, tomorrow, varied=["Rostade morötter", "Tomatsallad"])
    home.choose(plan, tomorrow, {**home.side("Rostade morötter"), "leftovers": False})

    home.event(tomorrow, "limitedTime", maxMinutes=20)

    assert home.dinner(tomorrow)["leftoversOf"] == today.isoformat()
    assert home.sides(tomorrow) == {"Tomatsallad": False}


def test_a_day_with_ready_made_meals_keeps_them_and_takes_more_or_fewer_boxes(home, today):
    home.make("Lasagne", freezable=True, minutes=60)
    small, second = home.box("Lasagne", 3), home.box("Lasagne", 3)
    home.limit(today, 5)
    home.start(today, 1)
    assert home.from_freezer(today) == {small}

    limit = home.event(today, "limitedTime", maxMinutes=30)
    # Eight recipes fit the day now, and it keeps its box.
    assert home.from_freezer(today) == {small}
    home.remove(limit)
    assert home.from_freezer(today) == {small}

    more = home.event(today, "moreServings", servings=5)
    assert home.from_freezer(today) == {small, second}
    home.change(more, today, "moreServings", servings=6)
    assert home.from_freezer(today) == {small, second}
    home.remove(more)
    assert len(home.from_freezer(today)) == 1
    # The other is free again: a box the active plan has isn't listed.
    assert [day for _, day in home.boxes().values()] == [None]

    # Nothing covers seven, and no recipe fits: the day is empty, and says why.
    home.event(today, "moreServings", servings=7)
    assert home.dinner(today) is None
    assert home.day(today)["noSuitableOption"] is not None
    assert [day for _, day in home.boxes().values()] == [None, None]


# ── the events that decide the day, and empty days ─


@pytest.mark.parametrize("status", ["draft", "active"])
def test_no_dinner_and_leftovers_replace_the_dinner_and_the_day_is_planned_when_they_go(home, today, tomorrow, status):
    home.make("Egen")
    plan = home.start(today, 2, status)
    home.put(plan, tomorrow, "Egen")

    event = home.event(tomorrow, "noDinner")
    assert home.dinner(tomorrow) is None
    home.change(event, tomorrow, "needLeftovers", source={"from": "day", "date": today.isoformat()})
    assert home.dinner(tomorrow)["leftoversOf"] == today.isoformat()
    more = home.event(tomorrow, "moreServings", servings=5)
    assert [home.dinner(day)["servings"] for day in (today, tomorrow)] == [8, 5]
    home.remove(event)
    assert (home.dinner(tomorrow)["leftoversOf"], home.dinner(tomorrow)["servings"]) == (None, 5)
    kept = home.eats(tomorrow)
    home.remove(more)
    assert (home.eats(tomorrow), home.dinner(tomorrow)["servings"]) == (kept, 3)


def test_a_day_emptied_by_hand_stays_empty_and_one_nothing_suited_is_planned_again(home, today, tomorrow):
    home.limit(tomorrow, 5)
    plan = home.start(today, 2)
    home._send("DELETE", f"/api/v1/plans/{plan['id']}/days/{today.isoformat()}/dinner", None, 200)
    assert home.day(tomorrow)["noSuitableOption"] is not None

    for event in [home.event(today, "moreServings", servings=5), home.event(today, "limitedTime", maxMinutes=60)]:
        home.remove(event)
    home.remove(home.event(today, "noDinner"))
    assert (home.dinner(today), home.day(today)["noSuitableOption"]) == (None, None)

    home.event(tomorrow, "limitedTime", maxMinutes=20)
    assert home.eats(tomorrow) in OTHERS


def test_a_moved_event_is_judged_on_both_days(home, today, tomorrow):
    home.make("Egen", minutes=40)
    home.make("Långkok", minutes=90)
    home.limit(today, 60)
    plan = home.start(today, 2)
    home.put(plan, today, "Egen")
    home.put(plan, tomorrow, "Egen")

    event = home.event(today, "limitedTime", maxMinutes=100)
    home.put(plan, today, "Långkok")
    home.change(event, tomorrow, "limitedTime", maxMinutes=45)

    # The day it left has its weekday's limit again, and the day it came to has a dinner that fits.
    assert home.eats(today) in (*OTHERS, "Egen")
    assert home.eats(tomorrow) == "Egen"
    home.change(event, tomorrow, "moreServings", servings=5)
    assert (home.eats(tomorrow), home.dinner(tomorrow)["servings"]) == ("Egen", 5)


# ── the draft next to the active plan and the hand-added days ─


def test_each_plan_that_has_the_day_is_judged_on_its_own(home, today, tomorrow):
    home.make("Långkok", minutes=90, leftoverFriendly=False)
    active = home.start(today, 1)
    home.put(active, today, "Långkok")
    home.settings(alwaysMakeLeftovers=True)
    draft = home.start(today, 2, "draft")
    home.make("Gryta", freezable=True, minutes=20)
    home.put(draft, today, "Gryta")
    [box] = home.boxes()
    home.event(tomorrow, "needLeftovers", source={"from": "freezer", "mealIds": [box]})

    home.event(today, "limitedTime", maxMinutes=30)

    assert home.day(today, "active")["dinner"]["recipeId"] != home.recipes["Långkok"]
    assert home.eats(today) == "Gryta"
    # The box is the draft's, which decides the date, so the day that reserved it still has it.
    assert home.from_freezer(tomorrow) == {box}


def test_a_drafts_copy_of_a_hand_added_dinner_stays_a_copy(home, today, tomorrow):
    home.make("Egen")
    path = f"{DAYS}/{today.isoformat()}/dinner"
    home._send("PUT", path, {"recipeId": home.recipes["Egen"]}, 200)
    draft = home.start(today, 2, "draft")

    home.event(today, "moreServings", servings=6)

    assert (home.eats(today), home.dinner(today)["servings"]) == ("Egen", 6)
    # It is still the hand-added day, so what that becomes before the draft is confirmed counts.
    home._send("PUT", path, {"recipeId": home.recipes["Annan 3"]}, 200)
    home._send("POST", f"/api/v1/plans/{draft['id']}/confirm", None, 200)
    home.status = "active"
    assert (home.eats(today), home.dinner(today)["servings"]) == ("Annan 3", 6)
