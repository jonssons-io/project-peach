"""
A side's cooking time on cooking days (#361) end to end, against the database of the local compose stack: the main and
its sides are cooked at the same time, so the longest of them is what the day's limit is about. Every response is
checked against openapi/peach.yaml. Every test uses its own household. "Today" is the database's date in Swedish time.
"""

from datetime import date

import pytest

from app.weekdays import WEEKDAYS
from tests.integration.test_no_cooking_flow import DAYS, Home, client, headers, today, tomorrow  # noqa: F401


class Limited(Home):
    """`Home` with a side that takes 60 minutes, Potatisgratäng, and a way to limit a day."""

    def __init__(self, client, headers) -> None:  # noqa: F811
        super().__init__(client, headers)
        self.make("Potatisgratäng", "Potatis", minutes=60, is_side=True, leftoverFriendly=False)

    def limit(self, day: date, minutes: int | None) -> None:
        limits = self._send("GET", "/api/v1/settings", None, 200)["maxCookingMinutes"]
        self.settings(maxCookingMinutes=limits | {WEEKDAYS[day.weekday()]: minutes})

    def main(self, name: str, *, minutes=20, **sides) -> str:
        return self.make(name, minutes=minutes, leftoverFriendly=False, **sides)

    def rule(self, side: str | None, limit: int, kind="weekdayTime") -> dict:
        """The time rule, about a side by name or the main."""
        if side is None:
            return {"rule": kind, "maxMinutes": limit}
        recipe = self._send("GET", f"/api/v1/recipes/{self.recipes[side]}", None, 200)
        named = {"recipeId": recipe["id"], "cookingMinutes": recipe["cookingMinutes"]}
        return {"rule": kind, "maxMinutes": limit, "side": named}

    def path(self, plan: dict, day: date) -> str:
        return f"/api/v1/plans/{plan['id']}/days/{day.isoformat()}"

    def set_sides(self, plan: dict, day: date, *names: str) -> None:
        self._send("PUT", f"{self.path(plan, day)}/sides", {"sides": [self.side(name) for name in names]}, 200)

    def candidates(self, path: str) -> dict[str, list[dict]]:
        names = {recipe_id: name for name, recipe_id in self.recipes.items()}
        listed = self._send("GET", f"{path}/candidates", None, 200)
        return {names[candidate["recipeId"]]: _shown(candidate) for candidate in listed}


def _shown(answer: dict) -> list[dict]:
    """The broken rules, without a `side` that is null."""
    return [{key: value for key, value in rule.items() if value is not None} for rule in answer["brokenRules"]]


@pytest.fixture
def home(client, headers) -> Limited:  # noqa: F811
    return Limited(client, headers)


# ── the planner and the re-roll ─


def test_the_planner_and_the_reroll_never_pick_a_recipe_with_a_side_that_takes_too_long(home, today):  # noqa: F811
    home.main("Alltid mos", always=["Mos"])
    home.main("Tillval", varied=["Mos", "Potatisgratäng"])
    fits = {home.main("Med sallad", always=["Coleslaw"]), home.main("Utan")}
    home.limit(today, 20)

    plan = home.plan(today, 1)
    picks = {plan["days"][0]["dinner"]["recipeId"]}
    for _ in range(4):
        rolled = home._send("POST", f"{home.path(plan, today)}/reroll", None, 200)
        picks.add(rolled["days"][0]["dinner"]["recipeId"])
        assert _shown(rolled["days"][0]) == []

    assert picks == fits


def test_a_day_with_only_slow_sides_is_empty_and_says_the_time_rule(home, today):  # noqa: F811
    home.main("Alltid mos", always=["Mos"])
    home.limit(today, 20)

    plan = home.plan(today, 1)

    [day] = plan["days"]
    assert day["dinner"] is None
    [reason] = day["noSuitableOption"]["reasons"]
    assert {key: value for key, value in reason.items() if value is not None} == home.rule(None, 20)
    refused = home.call("POST", f"{home.path(plan, today)}/reroll")
    assert (refused.status_code, refused.json()["code"]) == (409, "noPassingRecipe")


def test_the_times_are_not_added_and_a_longer_event_replaces_the_weekdays_limit(home, today, tomorrow):  # noqa: F811
    home.main("Gryta", always=["Mos", "Rostade morötter"], minutes=30)
    home.limit(today, 30)
    home.limit(tomorrow, 20)
    home.event(tomorrow, "limitedTime", maxMinutes=30)

    plan = home.plan(today, 2)

    assert [day["dinner"]["recipeId"] for day in plan["days"]] == [home.recipes["Gryta"]] * 2
    assert [_shown(day) for day in plan["days"]] == [[], []]


def test_a_varied_side_is_picked_among_those_that_fit(home, today):  # noqa: F811
    home.main("Gryta", varied=["Mos", "Rostade morötter", "Potatisgratäng", "Coleslaw"])
    home.main("Annan", varied=["Mos", "Coleslaw"])
    home.limit(today, 20)

    plan = home.plan(today, 1)

    for _ in range(5):
        assert home.sides(today) == {"Coleslaw": False}
        home._send("POST", f"{home.path(plan, today)}/reroll", None, 200)


def test_a_new_limit_on_a_day_proposes_it_again_with_what_fits(home, today):  # noqa: F811
    home.main("Gryta", always=["Mos"])
    quick = home.main("Snabb", always=["Coleslaw"])
    plan = home.plan(today, 1)
    assert home.place(plan, today, "Gryta").status_code == 200

    home.event(today, "limitedTime", maxMinutes=20)

    assert home.day(today)["dinner"]["recipeId"] == quick


# ── what the household chooses ─


def test_the_picker_lists_the_rule_and_the_recipe_can_still_be_chosen(home, today, tomorrow):  # noqa: F811
    home.main("Alltid mos", always=["Mos"])
    home.main("Tillval", varied=["Potatisgratäng", "Mos"])
    home.main("Ett passar", varied=["Potatisgratäng", "Coleslaw"])
    home.main("Seg", minutes=90, always=["Potatisgratäng"])
    home.limit(today, 20)
    plan = home.plan(today, 1)

    expected = {
        "Ett passar": [],
        "Alltid mos": [home.rule("Mos", 20)],
        "Seg": [home.rule(None, 20)],
        # No side is picked yet, so the quickest of them counts.
        "Tillval": [home.rule("Mos", 20)],
    }
    assert home.candidates(home.path(plan, today)) == expected
    assert home.candidates(f"{DAYS}/{today.isoformat()}") == expected
    for name, sides in (("Alltid mos", {"Mos"}), ("Ett passar", {"Coleslaw"}), ("Seg", {"Potatisgratäng"})):
        assert home.place(plan, today, name).status_code == 200
        assert set(home.sides(today)) == sides
        assert _shown(home.day(today)) == expected[name]
    assert home.place(plan, today, "Tillval").status_code == 200
    [side] = home.sides(today)
    assert _shown(home.day(today)) == [home.rule(side, 20)]

    # The same for a hand-added dinner.
    home.limit(tomorrow, 20)
    placed = {"recipeId": home.recipes["Alltid mos"]}
    day = home._send("PUT", f"{DAYS}/{tomorrow.isoformat()}/dinner", placed, 200)
    assert _shown(day) == [home.rule("Mos", 20)]


def test_a_slow_side_the_household_adds_stays_until_it_is_removed(home, today):  # noqa: F811
    home.main("Gryta", varied=["Mos", "Potatisgratäng", "Coleslaw"], always=["Gurka"])
    home.event(today, "limitedTime", maxMinutes=20)
    plan = home.plan(today, 1)
    assert home.sides(today) == {"Gurka": False, "Coleslaw": False}

    for sides, rules in (
        (["Gurka", "Mos"], [home.rule("Mos", 20, "limitedTime")]),
        (["Potatisgratäng"], [home.rule("Potatisgratäng", 20, "limitedTime")]),
        (["Gurka"], []),
    ):
        home.set_sides(plan, today, *sides)
        assert home.sides(today) == dict.fromkeys(sides, False)
        assert _shown(home.day(today)) == rules


def test_the_rule_follows_the_recipes_and_the_settings(home, today):  # noqa: F811
    home.main("Gryta", always=["Mos", "Rostade morötter"])
    home.plan(today, 1)
    assert _shown(home.day(today)) == []

    home.limit(today, 20)
    assert _shown(home.day(today)) == [home.rule("Mos", 20)]
    quick = home.body("Mos", "Potatis", minutes=15, is_side=True)
    home._send("PUT", f"/api/v1/recipes/{home.recipes['Mos']}", quick, 200)
    assert _shown(home.day(today)) == [home.rule("Rostade morötter", 20)]
    home.limit(today, 25)
    assert _shown(home.day(today)) == []


def test_a_swap_brings_the_sides_and_lists_the_slow_one(home, today, tomorrow):  # noqa: F811
    home.main("Gryta", varied=["Mos", "Coleslaw"])
    home.main("Soppa")
    plan = home.plan(today, 2)
    assert home.place(plan, today, "Gryta").status_code == 200
    assert home.place(plan, tomorrow, "Soppa").status_code == 200
    home.set_sides(plan, today, "Mos")
    home.limit(tomorrow, 20)
    body = {"from": today.isoformat(), "to": tomorrow.isoformat()}

    home._send("POST", f"/api/v1/plans/{plan['id']}/swap", body, 200)

    assert home.sides(tomorrow) == {"Mos": False}
    assert _shown(home.day(tomorrow)) == [home.rule("Mos", 20)]
    home._send("POST", f"/api/v1/plans/{plan['id']}/swap", body, 200)
    assert home.sides(today) == {"Mos": False}
    assert [_shown(home.day(day)) for day in (today, tomorrow)] == [[], []]


def test_a_hand_added_dinner_keeps_its_sides_when_the_day_gets_a_limit(home, today):  # noqa: F811
    home.main("Gryta", always=["Rostade morötter"], varied=["Mos"])
    placed = {"recipeId": home.recipes["Gryta"]}
    home._send("PUT", f"{DAYS}/{today.isoformat()}/dinner", placed, 200)
    changed = home.body("Gryta", minutes=20, always=["Rostade morötter"], varied=["Mos", "Coleslaw"])
    home._send("PUT", f"/api/v1/recipes/{home.recipes['Gryta']}", changed, 200)

    home.event(today, "limitedTime", maxMinutes=20)

    [day] = home._send("GET", f"{DAYS}?from={today.isoformat()}&to={today.isoformat()}", None, 200)
    kept = [side["recipeId"] for side in day["dinner"]["sides"]]
    assert kept == [home.recipes["Rostade morötter"], home.recipes["Mos"]]
    assert _shown(day) == [home.rule("Mos", 20, "limitedTime")]


def test_a_cooking_day_is_checked_on_its_own_sides_and_its_leftovers_day_on_those_it_makes(home, today, tomorrow):  # noqa: F811, E501
    home.make("Gryta", minutes=20, always=["Coleslaw", "Mos"])
    home.leftovers(tomorrow, today)
    home.plan(today, 2)
    home.limit(today, 20)

    # Mos is made on both days, and only today has a limit.
    assert [_shown(home.day(day)) for day in (today, tomorrow)] == [[home.rule("Mos", 20)], []]
    home.limit(tomorrow, 10)
    # Coleslaw takes 15 minutes, but tomorrow eats it as leftovers.
    assert _shown(home.day(tomorrow)) == [home.rule("Mos", 10)]
