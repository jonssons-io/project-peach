"""
Leftovers per side end to end, against the database of the local compose stack (#340): what a leftovers day and a
freezer day make themselves, what the cooking day makes for them, and what follows when either changes. Every response
is checked against openapi/peach.yaml. Every test uses its own household. "Today" is the database's date in Swedish
time.
"""

import asyncio
import os
import uuid
from datetime import date, timedelta

import asyncpg
import httpx
import pytest

from app.weekdays import WEEKDAYS
from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request
from tests.integration.test_plan_sides_flow import Kitchen
from tests.integration.test_plans_flow import _put_settings, _query


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


@pytest.fixture
def household(local_jwt_secret) -> tuple[str, dict[str, str]]:
    org_id = f"org_it_{uuid.uuid4().hex}"
    return org_id, {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_side_left', org_id)}"}


@pytest.fixture(scope="module")
def today() -> date:
    return _query("SELECT (now() AT TIME ZONE 'Europe/Stockholm')::date")[0][0]


class Jerk(Kitchen):
    """Jerk Pork for 3, always with Coleslaw for 5 (leftover friendly) and Mos for 3 (not, 30 minutes). Each recipe has
    100 g of one ingredient: Coleslaw and Mos per serving, Jerk Pork for its 3. The household eats 3 servings, always
    makes leftovers and has no gaps, so a plan of 2 days cooks Jerk Pork and then eats its leftovers."""

    def __init__(self, client, headers, *, varied: list[dict] = (), **pork) -> None:
        super().__init__(client, headers)
        for name in ("Fläsk", "Vitkål", "Potatis", "Ris", "Bönor", "Lök"):
            self.ingredient(name)
        for name, line, friendly in (("Coleslaw", "Vitkål", True), ("Mos", "Potatis", False)):
            body = self.recipe_body(name, [line], is_side=True) | {"servings": 1, "leftoverFriendly": friendly}
            self.recipes[name] = self._send("POST", "/api/v1/recipes", body, 201)["id"]
        self.main = self.recipe_body("Jerk Pork", ["Fläsk"]) | {
            "servings": 3,
            "cookingMinutes": 10,
            "leftoverFriendly": True,
            "sides": [
                {**self.side("Coleslaw"), "always": True, "servings": 5},
                {**self.side("Mos"), "always": True, "servings": 3},
                *({**self.side(name), "always": False, "amount": 300} for name in varied),
            ],
        }
        self.recipes["Jerk Pork"] = self._send("POST", "/api/v1/recipes", self.main | pork, 201)["id"]
        gaps = {"proteinGapDays": 0, "proteinFamilyGapDays": 0, "recipeGapDays": 0, "favouriteRecipeGapDays": 0}
        _put_settings(client, headers, defaultServings=3, alwaysMakeLeftovers=True, **gaps)

    def plan(self, first: date, days: int, *, confirm: bool = True) -> dict:
        body = {"firstDay": first.isoformat(), "lastDay": (first + timedelta(days=days - 1)).isoformat()}
        draft = self._send("POST", "/api/v1/plans", body, 201)
        return self._send("POST", f"/api/v1/plans/{draft['id']}/confirm", None, 200) if confirm else draft

    def current(self) -> dict:
        return self._send("GET", "/api/v1/plans/current", None, 200)["active"]

    def put_sides(self, plan: dict, day: date, *sides: dict) -> httpx.Response:
        path = f"/api/v1/plans/{plan['id']}/days/{day.isoformat()}/sides"
        return request(self.client, "PUT", path, headers=self.headers, json={"sides": list(sides)})

    def set_sides(self, plan: dict, day: date, *sides: dict) -> dict:
        resp = self.put_sides(plan, day, *sides)
        assert resp.status_code == 200, resp.text
        return resp.json()

    def sides(self, plan: dict, day: date) -> dict[str, tuple[float | None, bool]] | None:
        """The day's sides by name: how much (servings or amount) and whether it is eaten as leftovers."""
        dinner = _dinner(plan, day)
        names = {i: name for name, i in (*self.recipes.items(), *self.ingredients.items())}
        return dinner and {
            names[side.get("recipeId") or side["ingredientId"]]: (
                side["servings"] if side["kind"] == "recipe" else side["amount"],
                side["leftovers"],
            )
            for side in dinner["sides"]
        }

    def shopping(self) -> dict[str, float]:
        """What the household's lists hold together, by ingredient."""
        totals: dict[str, float] = {}
        for shopping_list in self._send("GET", "/api/v1/shopping-lists", None, 200):
            for item in shopping_list["items"]:
                totals[item["name"]] = totals.get(item["name"], 0) + item["amount"]
        return totals


def _day(plan: dict, day: date) -> dict:
    return next(planned for planned in plan["days"] if planned["date"] == day.isoformat())


def _dinner(plan: dict, day: date) -> dict | None:
    return _day(plan, day)["dinner"]


@pytest.fixture
def jerk(client, household) -> Jerk:
    return Jerk(client, household[1])


def test_the_jerk_pork_example_is_planned_and_bought_as_the_ticket_says(jerk, today):
    tomorrow = today + timedelta(days=1)

    plan = jerk.plan(today, 2)

    assert [day["dinner"]["servings"] for day in plan["days"]] == [6, 3]
    assert jerk.sides(plan, today) == {"Coleslaw": (10, False), "Mos": (3, False)}
    assert _dinner(plan, tomorrow)["leftoversOf"] == today.isoformat()
    assert jerk.sides(plan, tomorrow) == {"Coleslaw": (5, True), "Mos": (3, False)}
    # Fläsk 100 g for 3; Vitkål for 10 servings; Potatis for 3 today and 3 tomorrow.
    assert jerk.shopping() == {"Fläsk": 200, "Vitkål": 1000, "Potatis": 600}


def test_a_side_is_switched_between_leftovers_and_made_that_day_by_hand(jerk, today):
    tomorrow = today + timedelta(days=1)
    plan = jerk.plan(today, 2)
    slaw, mash = jerk.side("Coleslaw"), jerk.side("Mos")

    switched = jerk.set_sides(plan, tomorrow, {**slaw, "leftovers": False}, {**mash, "leftovers": True})

    assert jerk.sides(switched, today) == {"Coleslaw": (5, False), "Mos": (6, False)}
    assert jerk.sides(switched, tomorrow) == {"Coleslaw": (5, False), "Mos": (3, True)}
    # Left out keeps what each side is, as an app that doesn't know `leftovers` sends it, and null does too.
    kept = jerk.set_sides(plan, tomorrow, mash, {**slaw, "leftovers": None})
    assert jerk.sides(kept, tomorrow) == {"Coleslaw": (5, False), "Mos": (3, True)}
    # A side the day didn't have starts as on a new leftovers day.
    jerk.set_sides(plan, tomorrow)
    assert jerk.shopping() == {"Fläsk": 200, "Vitkål": 500, "Potatis": 300}
    again = jerk.set_sides(plan, tomorrow, slaw, mash)
    assert jerk.sides(again, tomorrow) == {"Coleslaw": (5, True), "Mos": (3, False)}


def test_what_a_day_cant_have_is_422_and_changes_nothing(jerk, today):
    tomorrow = today + timedelta(days=1)
    plan = jerk.plan(today, 2)
    slaw, mash = jerk.side("Coleslaw"), jerk.side("Mos")
    without_mash = jerk.set_sides(plan, today, slaw)

    refused = [
        jerk.put_sides(plan, today, {**slaw, "leftovers": True}),
        jerk.put_sides(plan, tomorrow, {**mash, "leftovers": True}),
        jerk.put_sides(plan, tomorrow, slaw, slaw),
        jerk.put_sides(plan, tomorrow, jerk.side("Lök")),
        request(
            jerk.client,
            "PUT",
            f"/api/v1/plans/{plan['id']}/days/{tomorrow.isoformat()}/side",
            headers=jerk.headers,
            json={"side": None},
        ),
    ]

    assert [resp.status_code for resp in refused] == [422] * 5
    assert jerk.current() == {key: value for key, value in without_mash.items() if key != "unusedBought"}


def test_a_side_eaten_as_leftovers_follows_the_cooking_day_and_one_made_that_day_stays(jerk, today):
    tomorrow = today + timedelta(days=1)
    plan = jerk.plan(today, 2)

    removed = jerk.set_sides(plan, today)
    assert jerk.sides(removed, tomorrow) == {"Mos": (3, False)}
    # The day's other sides can be changed without losing the one that isn't there now.
    jerk.set_sides(plan, tomorrow)
    back = jerk.set_sides(plan, today, jerk.side("Coleslaw"))
    assert jerk.sides(back, today) == {"Coleslaw": (10, False)}
    assert jerk.sides(back, tomorrow) == {"Coleslaw": (5, True)}


def test_a_varied_side_eaten_as_leftovers_is_picked_again_when_the_cooking_day_replaces_it(client, household, today):
    jerk = Jerk(client, household[1], varied=["Ris", "Bönor"])
    tomorrow = today + timedelta(days=1)
    plan = jerk.plan(today, 2)
    rice, beans = jerk.side("Ris"), jerk.side("Bönor")
    [varied] = {name for name in jerk.sides(plan, tomorrow) if name in ("Ris", "Bönor")}
    assert jerk.sides(plan, tomorrow)[varied] == (300, False)
    jerk.set_sides(plan, today, rice)
    eaten = jerk.set_sides(plan, tomorrow, {**rice, "leftovers": True})
    assert jerk.sides(eaten, today) == {"Ris": (600, False)}

    replaced = jerk.set_sides(plan, today, beans)

    [(name, amount)] = jerk.sides(replaced, tomorrow).items()
    assert name in ("Ris", "Bönor") and amount == (300, False)
    assert jerk.sides(replaced, today) == {"Bönor": (300, False)}


def test_a_leftovers_day_starts_again_when_it_eats_another_recipe(jerk, today):
    tomorrow = today + timedelta(days=1)
    plan = jerk.plan(today, 1)
    stew = jerk.recipe_body("Gryta", ["Lök"]) | {
        "servings": 3,
        "sides": [{**jerk.side("Mos"), "always": True, "servings": 3}],
    }
    stew_id = jerk._send("POST", "/api/v1/recipes", stew, 201)["id"]
    event = {
        "kind": "needLeftovers",
        "date": tomorrow.isoformat(),
        "note": None,
        "source": {"from": "day", "date": today.isoformat()},
    }
    jerk._send("POST", "/api/v1/events", event, 201)
    plan = jerk.plan(today, 2)
    path = f"/api/v1/plans/{plan['id']}/days/{today.isoformat()}/dinner"
    jerk._send("PUT", path, {"recipeId": jerk.recipes["Jerk Pork"]}, 200)
    chosen = jerk.set_sides(plan, tomorrow, {**jerk.side("Mos"), "leftovers": True})
    assert jerk.sides(chosen, tomorrow) == {"Mos": (3, True)}

    # More servings on the day keep its sides and choices, and the cooking day makes more.
    more = {"kind": "moreServings", "date": tomorrow.isoformat(), "note": None, "servings": 5}
    jerk._send("POST", "/api/v1/events", more, 201)
    assert jerk.sides(jerk.current(), tomorrow) == {"Mos": (5, True)}
    assert jerk.sides(jerk.current(), today)["Mos"] == (8, False)

    other = jerk._send("PUT", path, {"recipeId": stew_id}, 200)
    assert jerk.sides(other, tomorrow) == {"Mos": (5, False)}


def test_a_freezer_day_makes_all_the_sides_and_a_slow_one_breaks_the_time_rule(client, household, today):
    jerk = Jerk(client, household[1], freezable=True)
    tomorrow = today + timedelta(days=1)
    meal = {"recipeId": jerk.recipes["Jerk Pork"], "servings": 2}
    meal_id = jerk._send("POST", "/api/v1/freezer-meals", meal, 201)["id"]
    event = {
        "kind": "needLeftovers",
        "date": tomorrow.isoformat(),
        "note": None,
        "source": {"from": "freezer", "mealIds": [meal_id]},
    }
    jerk._send("POST", "/api/v1/events", event, 201)

    plan = jerk.plan(tomorrow, 1)

    # 5 and 3 servings with a main for 3, for the box's 2.
    assert jerk.sides(plan, tomorrow) == {"Coleslaw": (3.3333, False), "Mos": (2, False)}
    assert jerk.shopping() == {"Vitkål": 333.3333, "Potatis": 200}
    assert _day(plan, tomorrow)["brokenRules"] == []
    assert jerk.put_sides(plan, tomorrow, {**jerk.side("Mos"), "leftovers": True}).status_code == 422

    settings = jerk._send("GET", "/api/v1/settings", None, 200)
    limits = settings["maxCookingMinutes"] | {WEEKDAYS[tomorrow.weekday()]: 20}
    _put_settings(jerk.client, jerk.headers, maxCookingMinutes=limits)
    # Both take 30 minutes, so the first is named.
    rule = {"rule": "weekdayTime", "maxMinutes": 20}
    assert _day(jerk.current(), tomorrow)["brokenRules"] == [
        {**rule, "side": {"recipeId": jerk.recipes["Coleslaw"], "cookingMinutes": 30}}
    ]
    assert _day(jerk.set_sides(plan, tomorrow), tomorrow)["brokenRules"] == []


def test_the_planner_makes_no_leftovers_day_without_time_for_its_sides(jerk, today):
    tomorrow = today + timedelta(days=1)
    settings = jerk._send("GET", "/api/v1/settings", None, 200)
    limits = settings["maxCookingMinutes"] | {WEEKDAYS[tomorrow.weekday()]: 20}
    _put_settings(jerk.client, jerk.headers, maxCookingMinutes=limits)

    plan = jerk.plan(today, 3)

    # Mos takes 30 minutes, so tomorrow neither eats nor cooks Jerk Pork (#361). Today's extra goes to the day after.
    assert [day["dinner"] and day["dinner"]["leftoversOf"] for day in plan["days"]] == [None, None, today.isoformat()]
    assert (_dinner(plan, today) is not None, _dinner(plan, tomorrow)) == (True, None)
    # The household can still choose the day, and then sees the rule it breaks.
    path = f"/api/v1/plans/{plan['id']}/days/{today.isoformat()}/extra"
    chosen = jerk._send("PUT", path, {"use": "day", "date": tomorrow.isoformat()}, 200)
    assert _day(chosen, tomorrow)["brokenRules"] == [
        {
            "rule": "weekdayTime",
            "maxMinutes": 20,
            "side": {"recipeId": jerk.recipes["Mos"], "cookingMinutes": 30},
        }
    ]


def test_the_planners_ready_made_meal_goes_without_a_slow_side_until_the_household_adds_it(client, household, today):
    jerk = Jerk(client, household[1], freezable=True, cookingMinutes=60)
    slaw = jerk.recipe_body("Coleslaw", ["Vitkål"], is_side=True) | {"servings": 1, "cookingMinutes": 10}
    jerk._send("PUT", f"/api/v1/recipes/{jerk.recipes['Coleslaw']}", slaw, 200)
    tomorrow = today + timedelta(days=1)
    settings = jerk._send("GET", "/api/v1/settings", None, 200)
    limits = settings["maxCookingMinutes"] | {WEEKDAYS[tomorrow.weekday()]: 20}
    _put_settings(jerk.client, jerk.headers, maxCookingMinutes=limits)
    jerk._send("POST", "/api/v1/freezer-meals", {"recipeId": jerk.recipes["Jerk Pork"], "servings": 3}, 201)

    plan = jerk.plan(tomorrow, 1)

    assert [meal["recipeName"] for meal in _dinner(plan, tomorrow)["fromFreezer"]] == ["Jerk Pork"]
    assert jerk.sides(plan, tomorrow) == {"Coleslaw": (5, False)}
    assert _day(plan, tomorrow)["brokenRules"] == []
    assert jerk.shopping() == {"Vitkål": 500}

    added = jerk.set_sides(plan, tomorrow, jerk.side("Coleslaw"), jerk.side("Mos"))

    assert jerk.sides(added, tomorrow) == {"Coleslaw": (5, False), "Mos": (3, False)}
    slow = {"recipeId": jerk.recipes["Mos"], "cookingMinutes": 30}
    assert _day(added, tomorrow)["brokenRules"] == [{"rule": "weekdayTime", "maxMinutes": 20, "side": slow}]
    assert jerk.shopping() == {"Vitkål": 500, "Potatis": 300}


def test_a_day_that_makes_a_side_takes_its_own_packs(jerk, today):
    tomorrow = today + timedelta(days=1)
    potato = jerk._send("GET", "/api/v1/ingredients", None, 200)
    [body] = [i for i in potato if i["name"] == "Potatis"]
    frozen = {k: v for k, v in body.items() if k not in ("id",)} | {
        "canBeFrozen": True,
        "freezerMode": "loose",
        "thawDaysAhead": 0,
    }
    jerk._send("PUT", f"/api/v1/ingredients/{body['id']}", frozen, 200)
    pack = jerk._send("POST", "/api/v1/freezer-packs", {"ingredientId": body["id"], "size": 1000}, 201)["id"]

    plan = jerk.plan(today, 2)

    taken = {"packId": pack, "ingredientId": body["id"], "size": 1000, "deducted": True, "amount": 300}
    assert [day["dinner"]["packs"] for day in plan["days"]] == [[taken], [taken]]
    assert "Potatis" not in jerk.shopping()
    # As leftovers, the cooking day makes it for both, and takes it all.
    switched = jerk.set_sides(plan, tomorrow, {**jerk.side("Mos"), "leftovers": True})
    assert [day["dinner"]["packs"] for day in switched["days"]] == [[{**taken, "amount": 600}], []]


def test_the_extra_to_the_freezer_makes_no_side_bigger_except_on_a_dinner_planned_before(client, household, today):
    jerk = Jerk(client, household[1], freezable=True)
    plan = jerk.plan(today, 1)
    assert _dinner(plan, today)["extra"] == {"use": "freezer", "servings": 3, "date": None}
    assert jerk.sides(plan, today) == {"Coleslaw": (5, False), "Mos": (3, False)}

    _query("UPDATE plan_days SET sides_for_freezer = true WHERE plan_id = $1", uuid.UUID(plan["id"]))
    assert jerk.sides(jerk.current(), today) == {"Coleslaw": (10, False), "Mos": (6, False)}
    path = f"/api/v1/plans/{plan['id']}/days/{today.isoformat()}/extra"
    jerk._send("PUT", path, {"use": "none"}, 200)
    again = jerk._send("PUT", path, {"use": "freezer"}, 200)
    assert jerk.sides(again, today) == {"Coleslaw": (5, False), "Mos": (3, False)}


def test_deleting_a_side_recipe_or_the_main_takes_the_sides_off_the_leftovers_day(jerk, today):
    tomorrow = today + timedelta(days=1)
    plan = jerk.plan(today, 2)

    jerk._send("DELETE", f"/api/v1/recipes/{jerk.recipes['Mos']}", None, 204)
    assert jerk.sides(jerk.current(), tomorrow) == {"Coleslaw": (5, True)}
    jerk._send("DELETE", f"/api/v1/recipes/{jerk.recipes['Jerk Pork']}", None, 204)

    assert _dinner(jerk.current(), tomorrow) is None
    rows = _query("SELECT count(*) AS n FROM plan_day_sides WHERE plan_id = $1", uuid.UUID(plan["id"]))
    assert rows[0]["n"] == 0


def test_a_leftovers_day_written_by_an_older_api_gets_its_sides_at_the_next_change(jerk, today):
    tomorrow = today + timedelta(days=1)
    plan = jerk.plan(today, 2)
    # What the API before this change writes: the day without its new columns, and no sides.
    _query("DELETE FROM plan_day_sides WHERE plan_id = $1 AND day = $2", uuid.UUID(plan["id"]), tomorrow)
    _query(
        "UPDATE plan_days SET sides_recipe_id = NULL WHERE plan_id = $1 AND day = $2", uuid.UUID(plan["id"]), tomorrow
    )

    # The stash worker may settle the day before this does, with the same result.
    more = {"kind": "moreServings", "date": today.isoformat(), "note": None, "servings": 4}
    jerk._send("POST", "/api/v1/events", more, 201)

    assert jerk.sides(jerk.current(), tomorrow) == {"Coleslaw": (5, True), "Mos": (3, False)}


# ── leftovers from a hand-added dinner outside the plan ─


def _hand_added(jerk: Jerk, day: date, *, plan_days: int = 1) -> dict:
    """Jerk Pork added by hand on `day`, and a confirmed plan from the day after, whose first day eats its leftovers."""
    event = {
        "kind": "needLeftovers",
        "date": (day + timedelta(days=1)).isoformat(),
        "note": None,
        "source": {"from": "day", "date": day.isoformat()},
    }
    jerk._send("PUT", f"{DAYS}/{day.isoformat()}/dinner", {"recipeId": jerk.recipes["Jerk Pork"]}, 200)
    jerk._send("POST", "/api/v1/events", event, 201)
    return jerk.plan(day + timedelta(days=1), plan_days)


DAYS = "/api/v1/plans/days"


def _listed(jerk: Jerk, first: date, last: date) -> dict:
    """`listPlanDays`, in the shape of a plan."""
    return {"days": jerk._send("GET", f"{DAYS}?from={first.isoformat()}&to={last.isoformat()}", None, 200)}


def test_a_plan_eats_leftovers_from_a_hand_added_dinner_before_it(jerk, today):
    tomorrow = today + timedelta(days=1)

    plan = _hand_added(jerk, today)

    dinner = _dinner(plan, tomorrow)
    assert (dinner["recipeName"], dinner["servings"], dinner["leftoversOf"]) == ("Jerk Pork", 3, today.isoformat())
    assert jerk.sides(plan, tomorrow) == {"Coleslaw": (5, True), "Mos": (3, False)}
    listed = _listed(jerk, today, tomorrow)
    assert (_dinner(listed, today)["servings"], _dinner(listed, today)["extra"]) == (6, None)
    assert jerk.sides(listed, today) == {"Coleslaw": (10, False), "Mos": (3, False)}
    assert _dinner(listed, tomorrow) == dinner
    # Only the days asked for are listed, and the dinner still shows what it is cooked at.
    assert _dinner(_listed(jerk, today, today), today)["servings"] == 6
    assert jerk.shopping() == {"Fläsk": 200, "Vitkål": 1000, "Potatis": 600}

    switched = jerk.set_sides(
        plan, tomorrow, {**jerk.side("Coleslaw"), "leftovers": False}, {**jerk.side("Mos"), "leftovers": True}
    )
    assert jerk.sides(switched, tomorrow) == {"Coleslaw": (5, False), "Mos": (3, True)}
    assert jerk.sides(_listed(jerk, today, today), today) == {"Coleslaw": (5, False), "Mos": (6, False)}
    assert jerk.shopping() == {"Fläsk": 200, "Vitkål": 1000, "Potatis": 600}


def test_the_leftovers_of_a_hand_added_dinner_follow_when_it_changes_or_goes(jerk, today):
    tomorrow = today + timedelta(days=1)
    _hand_added(jerk, today)
    stew = jerk.recipe_body("Gryta", ["Lök"]) | {"servings": 3}
    stew |= {"sides": [{**jerk.side("Mos"), "always": True, "servings": 3}]}
    stew_id = jerk._send("POST", "/api/v1/recipes", stew, 201)["id"]
    path = f"{DAYS}/{today.isoformat()}/dinner"

    changed = jerk._send("PUT", path, {"recipeId": stew_id}, 200)

    assert changed["dinner"]["servings"] == 6
    assert _dinner(jerk.current(), tomorrow)["recipeName"] == "Gryta"
    assert jerk.sides(jerk.current(), tomorrow) == {"Mos": (3, False)}
    assert jerk.shopping() == {"Lök": 200, "Potatis": 600}

    jerk._send("DELETE", path, None, 200)

    assert _dinner(jerk.current(), tomorrow) is None
    assert jerk.shopping() == {}


def test_a_draft_eats_from_a_hand_added_dinner_which_grows_when_the_draft_is_confirmed(jerk, today):
    tomorrow = today + timedelta(days=1)
    jerk._send("PUT", f"{DAYS}/{today.isoformat()}/dinner", {"recipeId": jerk.recipes["Jerk Pork"]}, 200)
    source = {"from": "day", "date": today.isoformat()}
    event = {"kind": "needLeftovers", "date": tomorrow.isoformat(), "note": None, "source": source}
    jerk._send("POST", "/api/v1/events", event, 201)

    draft = jerk.plan(tomorrow, 1, confirm=False)

    assert jerk.sides(draft, tomorrow) == {"Coleslaw": (5, True), "Mos": (3, False)}
    assert _dinner(_listed(jerk, today, today), today)["servings"] == 3
    chosen = jerk.set_sides(draft, tomorrow, {**jerk.side("Coleslaw"), "leftovers": False})
    jerk._send("POST", f"/api/v1/plans/{draft['id']}/confirm", None, 200)
    assert jerk.sides(jerk.current(), tomorrow) == jerk.sides(chosen, tomorrow) == {"Coleslaw": (5, False)}
    assert _dinner(_listed(jerk, today, today), today)["servings"] == 6


def test_a_plans_own_day_on_the_date_is_eaten_from_instead_of_the_hand_added_dinner(jerk, today):
    tomorrow = today + timedelta(days=1)
    _hand_added(jerk, today)
    body = {"firstDay": today.isoformat(), "lastDay": tomorrow.isoformat(), "keepHandAddedDinners": False}
    draft = jerk._send("POST", "/api/v1/plans", body, 201)

    plan = jerk._send("POST", f"/api/v1/plans/{draft['id']}/confirm", None, 200)

    assert [day["dinner"]["servings"] for day in plan["days"]] == [6, 3]
    path = f"/api/v1/plans/{plan['id']}/days/{today.isoformat()}/dinner"
    jerk._send("DELETE", path, None, 200)
    assert _dinner(jerk.current(), tomorrow) is None
    assert jerk.shopping() == {}


def _a_day_passes(household: str) -> None:
    """Move the household's one-day plans, their sides and its events back a day, in one statement for the foreign keys
    and under the lock that every plan change takes, so the stash worker never reads them half moved."""

    async def run():
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            async with connection.transaction():
                await connection.execute("SELECT id FROM households WHERE id = $1 FOR NO KEY UPDATE", household)
                await connection.execute(
                    """
                    WITH p AS (
                            UPDATE plans SET first_day = first_day - 1, last_day = last_day - 1 WHERE household_id = $1
                        ),
                        d AS (UPDATE plan_days SET day = day - 1 WHERE household_id = $1),
                        s AS (UPDATE plan_day_sides SET day = day - 1 WHERE household_id = $1)
                    UPDATE events SET day = day - 1, source_day = source_day - 1 WHERE household_id = $1
                    """,
                    household,
                )
        finally:
            await connection.close()

    asyncio.run(run())


def test_today_still_eats_what_a_hand_added_dinner_cooked_yesterday(jerk, today):
    before = _hand_added(jerk, today)
    household = _query("SELECT household_id FROM plans WHERE id = $1", uuid.UUID(before["id"]))[0]["household_id"]
    _a_day_passes(household)

    plan = jerk.current()

    assert _dinner(plan, today)["leftoversOf"] == (today - timedelta(days=1)).isoformat()
    assert jerk.sides(plan, today) == {"Coleslaw": (5, True), "Mos": (3, False)}
    # Any change settles the plans, and the day keeps its sides and what it buys for them.
    kept = jerk.set_sides(plan, today, jerk.side("Mos"))
    assert jerk.sides(kept, today) == {"Mos": (3, False)}
    assert jerk.shopping() == {"Potatis": 300}
