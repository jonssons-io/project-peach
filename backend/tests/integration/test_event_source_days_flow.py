"""
A day that a `needLeftovers` event takes leftovers from has to cook, so no other day's leftovers go there (#457). End to
end, against the database of the local compose stack. Every response is checked against openapi/peach.yaml. Every test
uses its own household.
"""

# ruff: noqa: F811 (the imported fixtures are used by name)
from datetime import date, timedelta

import pytest

from tests.integration.live_api_utils import request
from tests.integration.test_big_pack_flow import _current
from tests.integration.test_events_flow import _add, _event, _from_day
from tests.integration.test_extra_limits_flow import Pantry
from tests.integration.test_leftover_days_flow import (  # noqa: F401 (fixtures)
    _confirm,
    _dinner,
    _extra,
    _put_dinner,
    client,
    household,
    today,
)

FOODS = {"Färs": ("g", "wholePack", True), "Salt": ("g", "loose", False)}


class Home(Pantry):
    """A household of 3 whose only recipe can be eaten the day after, but not be frozen."""

    def __init__(self, client, household, today: date, *, always: bool = True, recipe: bool = True) -> None:
        _, headers = household
        self.first = today + timedelta(days=3)
        super().__init__(client, headers, FOODS, defaultServings=3, alwaysMakeLeftovers=always)
        if recipe:
            self.stew()

    def stew(self) -> str:
        return self.cook("Gryta", {"Färs": 100}, "Färs", friendly=True)

    def day(self, number: int) -> date:
        """The plan's day with this number, from 1."""
        return self.first + timedelta(days=number - 1)

    def eats_from(self, number: int, source: int) -> str:
        """The event that lets a day eat another day's dinner."""
        fields = {"source": _from_day(self.day(source))}
        return _add(self.client, self.headers, _event(self.day(number), "needLeftovers", **fields))["id"]

    def post(self, path: str) -> dict:
        resp = request(self.client, "POST", path, headers=self.headers)
        assert resp.status_code == 200, resp.text
        return resp.json()

    def shown(self, plan: dict) -> list[tuple]:
        """Each day's servings, and the number of the day it eats from (None when it cooks), or None for no dinner."""
        days = []
        for day in plan["days"]:
            dinner = day["dinner"]
            if dinner is None:
                days.append(None)
                continue
            source = dinner["leftoversOf"]
            number = None if source is None else (date.fromisoformat(source) - self.first).days + 1
            days.append((dinner["servings"], number))
        return days


# (servings, None): a day that cooks. (servings, 2): a day that eats day 2's dinner.
@pytest.mark.parametrize(
    ("eater", "expected"),
    [
        (3, [(3, None), (6, None), (3, 2), (6, None), (3, 4), (3, None)]),
        # Day 1's leftovers skip day 2, which has to cook, and go to day 3.
        (4, [(6, None), (6, None), (3, 1), (3, 2), (6, None), (3, 5)]),
    ],
)
def test_a_new_plan_cooks_on_the_day_an_event_takes_leftovers_from(client, household, today, eater, expected):
    home = Home(client, household, today)
    home.eats_from(eater, 2)

    assert home.shown(home.start(home.first, 6)) == expected


def test_a_pack_for_two_dinners_makes_no_leftovers_day_of_the_source(client, household, today):
    home = Home(client, household, today, always=False)
    home.eats_from(3, 2)
    home.freeze("Färs", 600)

    assert home.shown(home.start(home.first, 6)) == [
        (3, None),
        (6, None),
        (3, 2),
        (3, None),
        (3, None),
        (3, None),
    ]


@pytest.mark.parametrize("after", [1, 2])
def test_an_event_after_the_plans_last_day_counts(client, household, today, after):
    home = Home(client, household, today)
    home.eats_from(2 + after, 2)

    draft = home.start(home.first, 2)

    assert [None if day is None else day[1] for day in home.shown(draft)] == [None, None]
    # The next plan's day then has something to eat.
    _confirm(client, home.headers, draft)
    later = home.start(home.day(3), 2)
    assert _dinner(later, home.day(2 + after))["leftoversOf"] == home.day(2).isoformat()


def test_days_proposed_again_leave_the_source_day(client, household, today):
    home = Home(client, household, today)
    home.eats_from(3, 2)
    home.start(home.first, 3)
    other = home.cook("Snabbgryta", {"Färs": 100}, "Färs", friendly=True, minutes=10)

    # The first day's dinner takes too long now, so it is proposed again.
    _add(client, home.headers, _event(home.day(1), "limitedTime", maxMinutes=15))

    plan = _current(client, home.headers, "draft")
    assert _dinner(plan, home.day(1))["recipeId"] == other
    assert home.shown(plan) == [(3, None), (6, None), (3, 2)]


@pytest.mark.parametrize("how", ["reroll", "by hand"])
@pytest.mark.parametrize("eater", [3, 4])
def test_a_dinner_placed_on_a_day_leaves_an_empty_source_day(client, household, today, how, eater):
    """`eater` 4 is after the plan's last day."""
    home = Home(client, household, today, recipe=False)
    home.eats_from(eater, 2)
    # Nothing to cook yet, so every day is empty.
    plan = home.start(home.first, 3)
    stew = home.stew()

    if how == "reroll":
        plan = home.post(f"/api/v1/plans/{plan['id']}/days/{home.day(1)}/reroll")
    else:
        resp = _put_dinner(client, home.headers, plan, home.day(1), stew)
        assert resp.status_code == 200, resp.text
        plan = resp.json()

    assert _dinner(plan, home.day(2)) is None
    # Without the event on it, day 3 is free, and gets the leftovers instead.
    assert home.shown(plan) == ([(3, None), None, None] if eater == 3 else [(6, None), None, (3, 1)])


@pytest.mark.parametrize("eater", [3, 4])
def test_the_household_cant_send_an_extra_to_the_source_day(client, household, today, eater):
    home = Home(client, household, today, always=False)
    home.eats_from(eater, 2)
    plan = home.start(home.first, 3)

    resp = _extra(client, home.headers, plan, home.day(1), {"use": "day", "date": home.day(2).isoformat()})

    assert resp.status_code == 422, resp.text
    assert "is the cooking day of leftovers days" in resp.json()["detail"]


def test_a_dinner_moved_to_the_source_day_is_what_the_event_eats(client, household, today):
    home = Home(client, household, today, always=False)
    home.eats_from(3, 2)
    plan = home.start(home.first, 4)

    resp = request(
        client,
        "POST",
        f"/api/v1/plans/{plan['id']}/swap",
        headers=home.headers,
        json={"from": home.day(4).isoformat(), "to": home.day(2).isoformat()},
    )

    assert resp.status_code == 200, resp.text
    assert home.shown(resp.json()) == [(3, None), (6, None), (3, 2), (3, None)]


@pytest.mark.parametrize("chosen", [False, True])
def test_an_event_added_later_on_a_day_whose_source_eats_leftovers(client, household, today, chosen):
    home = Home(client, household, today, always=not chosen)
    plan = home.start(home.first, 3)
    if chosen:
        resp = _extra(client, home.headers, plan, home.day(1), {"use": "day", "date": home.day(2).isoformat()})
        assert resp.status_code == 200, resp.text
        plan = resp.json()
    assert home.shown(plan) == [(6, None), (3, 1), (3, None)]

    home.eats_from(3, 2)

    assert home.shown(_current(client, home.headers, "draft")) == [(3, None), (6, None), (3, 2)]
