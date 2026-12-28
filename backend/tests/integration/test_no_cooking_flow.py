"""
Days without cooking ("Bara värma", #343) end to end, against the database of the local compose stack: what such a day
gets, what rules a recipe out, how the day that feeds it follows, and what can't be placed there. Every response is
checked against openapi/peach.yaml. Every test uses its own household. "Today" is the database's date in Swedish time.
"""

import uuid
from datetime import date, timedelta

import httpx
import pytest

from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request
from tests.integration.test_plan_sides_flow import Kitchen
from tests.integration.test_plans_flow import _put_settings, _query

EVENTS = "/api/v1/events"
DAYS = "/api/v1/plans/days"
RULE = {"rule": "noCooking", "mainCookingMinutes": None, "sides": []}


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


@pytest.fixture
def headers(local_jwt_secret) -> dict[str, str]:
    org_id = f"org_it_{uuid.uuid4().hex}"
    return {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_no_cooking', org_id)}"}


@pytest.fixture(scope="module")
def today() -> date:
    return _query("SELECT (now() AT TIME ZONE 'Europe/Stockholm')::date")[0][0]


@pytest.fixture
def tomorrow(today) -> date:
    return today + timedelta(days=1)


class Home(Kitchen):
    """A household that eats 3 servings, doesn't cook double, and has no gaps. Its side recipes: Coleslaw (15 minutes,
    leftover friendly), Mos (30 minutes), Rostade morötter (25 minutes) and Tomatsallad (0 minutes)."""

    def __init__(self, client, headers) -> None:
        super().__init__(client, headers)
        for name in ("Fläsk", "Vitkål", "Potatis", "Morot", "Tomat", "Gurka", "Bröd"):
            self.ingredient(name)
        for name, line, minutes in (
            ("Coleslaw", "Vitkål", 15),
            ("Mos", "Potatis", 30),
            ("Rostade morötter", "Morot", 25),
            ("Tomatsallad", "Tomat", 0),
        ):
            self.make(name, line, minutes=minutes, is_side=True, leftoverFriendly=name == "Coleslaw")
        self.settings()

    def settings(self, **changes) -> None:
        gaps = {"proteinGapDays": 0, "proteinFamilyGapDays": 0, "recipeGapDays": 0, "favouriteRecipeGapDays": 0}
        _put_settings(
            self.client, self.headers, **({"defaultServings": 3, "alwaysMakeLeftovers": False} | gaps | changes)
        )

    def body(self, name, line="Fläsk", *, minutes=40, is_side=False, always=(), varied=(), **fields) -> dict:
        sides = [
            {**self.side(side), "always": kind == "always"} | ({} if side in self.recipes else {"amount": 300})
            for kind, names in (("always", always), ("varied", varied))
            for side in names
        ]
        body = self.recipe_body(name, [line], is_side=is_side) | {"servings": 3, "cookingMinutes": minutes}
        return body | {"leftoverFriendly": not is_side, "sides": sides} | fields

    def make(self, name, line="Fläsk", **fields) -> str:
        self.recipes[name] = self._send("POST", "/api/v1/recipes", self.body(name, line, **fields), 201)["id"]
        return self.recipes[name]

    def event(self, day: date, kind: str = "noCooking", **fields) -> dict:
        return self._send("POST", EVENTS, {"kind": kind, "date": day.isoformat(), "note": None, **fields}, 201)

    def leftovers(self, day: date, source: date) -> dict:
        return self.event(day, "needLeftovers", source={"from": "day", "date": source.isoformat()})

    def plan(self, first: date, days: int) -> dict:
        body = {"firstDay": first.isoformat(), "lastDay": (first + timedelta(days=days - 1)).isoformat()}
        draft = self._send("POST", "/api/v1/plans", body, 201)
        return self._send("POST", f"/api/v1/plans/{draft['id']}/confirm", None, 200)

    def day(self, day: date) -> dict:
        plan = self._send("GET", "/api/v1/plans/current", None, 200)["active"]
        return next(planned for planned in plan["days"] if planned["date"] == day.isoformat())

    def call(self, method: str, path: str, body: dict | None = None) -> httpx.Response:
        return request(self.client, method, path, headers=self.headers, json=body)

    def place(self, plan: dict, day: date, name: str) -> httpx.Response:
        path = f"/api/v1/plans/{plan['id']}/days/{day.isoformat()}/dinner"
        return self.call("PUT", path, {"recipeId": self.recipes[name]})

    def sides(self, day: date) -> dict[str, bool]:
        """The day's sides by name, and whether each is eaten as leftovers."""
        names = {i: name for name, i in (*self.recipes.items(), *self.ingredients.items())}
        dinner = self.day(day)["dinner"]
        return {names[side.get("recipeId") or side["ingredientId"]]: side["leftovers"] for side in dinner["sides"]}

    def flagged(self, name: str, minutes: int, *replacements: dict, leftovers: bool = False) -> dict:
        """A side of the day's `noCooking` rule: what can replace it, and whether it can be `leftovers` itself."""
        return {
            "recipeId": self.recipes[name],
            "cookingMinutes": minutes,
            "replacements": list(replacements),
            "canBeLeftovers": leftovers,
        }

    def shopping(self) -> dict[str, float]:
        totals: dict[str, float] = {}
        for shopping_list in self._send("GET", "/api/v1/shopping-lists", None, 200):
            for item in shopping_list["items"]:
                totals[item["name"]] = totals.get(item["name"], 0) + item["amount"]
        return totals


@pytest.fixture
def home(client, headers) -> Home:
    return Home(client, headers)


def _refused(resp: httpx.Response, status: int, code: str) -> None:
    assert (resp.status_code, resp.json().get("code")) == (status, code), resp.text


# ── a cooking time of 0, and the event ─


def test_a_recipe_is_saved_with_no_cooking_time(home):
    recipe = home._send("GET", f"/api/v1/recipes/{home.recipes['Tomatsallad']}", None, 200)
    assert recipe["cookingMinutes"] == 0
    changed = home.body("Coleslaw", "Vitkål", is_side=True, minutes=0)
    assert home._send("PUT", f"/api/v1/recipes/{home.recipes['Coleslaw']}", changed, 200)["cookingMinutes"] == 0
    assert home.call("POST", "/api/v1/recipes", home.body("Minus", minutes=-1)).status_code == 422


def test_the_event_is_saved_listed_changed_and_removed(home, today, tomorrow):
    event = home.event(tomorrow, note="  Sent hem  ")
    assert (event["kind"], event["note"]) == ("noCooking", "Sent hem")
    listed = f"{EVENTS}?from={today.isoformat()}&to={tomorrow.isoformat()}"
    assert [found["id"] for found in home._send("GET", listed, None, 200)] == [event["id"]]

    moved = {"kind": "noCooking", "date": today.isoformat(), "note": None}
    assert home._send("PUT", f"{EVENTS}/{event['id']}", moved, 200)["date"] == today.isoformat()
    home._send("DELETE", f"{EVENTS}/{event['id']}", None, 200)
    assert home._send("GET", listed, None, 200) == []


def test_the_event_shares_a_day_only_with_leftovers_and_more_servings(home, today, tomorrow):
    home.make("Fest", specialTags=["Fest"])

    def post(day: date, kind: str, **fields) -> httpx.Response:
        return home.call("POST", EVENTS, {"kind": kind, "date": day.isoformat(), "note": None, **fields})

    home.event(tomorrow)
    _refused(post(tomorrow, "noCooking"), 409, "eventKindTaken")
    for kind, fields in (("noDinner", {}), ("limitedTime", {"maxMinutes": 20}), ("special", {"tag": "Fest"})):
        _refused(post(tomorrow, kind, **fields), 409, "eventKindsClash")
    home.event(tomorrow, "moreServings", servings=6)
    home.leftovers(tomorrow, today)
    # And the other way round.
    later = tomorrow + timedelta(days=5)
    home.event(later, "limitedTime", maxMinutes=20)
    _refused(post(later, "noCooking"), 409, "eventKindsClash")


def test_no_event_takes_leftovers_from_a_day_without_cooking(home, today, tomorrow):
    home.event(today)
    body = {"kind": "needLeftovers", "date": tomorrow.isoformat(), "note": None}
    body["source"] = {"from": "day", "date": today.isoformat()}
    _refused(home.call("POST", EVENTS, body), 409, "leftoversSourceNotCooking")

    day = tomorrow + timedelta(days=5)
    home.leftovers(day + timedelta(days=1), day)
    clash = {"kind": "noCooking", "date": day.isoformat(), "note": None}
    _refused(home.call("POST", EVENTS, clash), 409, "leftoversSourceInUse")


# ── the parent's examples ─


def test_a_recipe_with_a_side_that_needs_cooking_is_ruled_out_and_the_day_says_why(home, today, tomorrow):
    home.make("Jerk Pork", always=["Coleslaw", "Mos"])
    home.event(tomorrow)

    home.plan(today, 2)

    assert home.day(today)["dinner"]["servings"] == 3
    assert home.day(tomorrow)["dinner"] is None
    assert home.day(tomorrow)["noSuitableOption"] == {"reasons": [RULE]}


def test_the_same_recipe_without_the_mash_is_eaten_as_leftovers(home, today, tomorrow):
    home.make("Jerk Pork", always=["Coleslaw"])
    home.event(tomorrow)

    home.plan(today, 2)

    cooked, eaten = home.day(today)["dinner"], home.day(tomorrow)["dinner"]
    # Cooked bigger, although "Laga dubbelt" is off.
    assert (cooked["servings"], cooked["extra"]) == (
        6,
        {"use": "day", "servings": 3, "freezerServings": 0, "date": tomorrow.isoformat()},
    )
    assert (eaten["leftoversOf"], eaten["servings"]) == (today.isoformat(), 3)
    assert home.sides(tomorrow) == {"Coleslaw": True}
    assert home.day(tomorrow)["brokenRules"] == []


def test_a_plain_ingredient_is_served_and_bought_for_the_day(home, today, tomorrow):
    home.make("Gryta", always=["Gurka"])
    home.event(tomorrow)

    home.plan(today, 2)

    assert home.sides(tomorrow) == {"Gurka": False}
    # 300 g for each day, and the stew for both.
    assert home.shopping() == {"Fläsk": 200, "Gurka": 600}


def test_the_varied_side_is_one_that_needs_no_cooking(home, today, tomorrow):
    home.make("Gryta", varied=["Rostade morötter", "Tomatsallad"])
    home.event(tomorrow)

    home.plan(today, 2)

    assert home.sides(tomorrow) == {"Tomatsallad": False}
    assert home.shopping()["Tomat"] >= 100


# ── the order ─


def test_ready_made_meals_come_before_a_recipe_and_only_without_a_side_that_needs_cooking(home, today):
    toast, stew = home.make("Toast", "Bröd", minutes=0), home.make("Gryta", freezable=True, always=["Tomatsallad"])
    jerk = home.make("Jerk Pork", freezable=True, always=["Coleslaw"])
    home.event(today)
    box = home._send("POST", "/api/v1/freezer-meals", {"recipeId": jerk, "servings": 3}, 201)

    home.plan(today, 1)
    # Coleslaw needs cooking here: no day before made it.
    assert home.day(today)["dinner"]["recipeId"] == toast

    home._send("DELETE", f"/api/v1/freezer-meals/{box['id']}", None, 204)
    home._send("POST", "/api/v1/freezer-meals", {"recipeId": stew, "servings": 3}, 201)
    home.plan(today, 1)
    dinner = home.day(today)["dinner"]
    assert (dinner["recipeId"], len(dinner["fromFreezer"])) == (stew, 1)
    assert home.sides(today) == {"Tomatsallad": False}


def test_a_main_without_cooking_time_is_the_last_choice_and_keeps_the_gaps(home, today, tomorrow):
    home.settings(recipeGapDays=5, favouriteRecipeGapDays=5)
    toast = home.make("Toast", "Bröd", minutes=0, leftoverFriendly=False)
    home.event(today)
    home.event(tomorrow)

    home.plan(today, 2)

    assert home.day(today)["dinner"]["recipeId"] == toast
    assert home.day(tomorrow)["noSuitableOption"] == {"reasons": [RULE, {"rule": "recipeGap"}]}


# ── an event on a plan the household has ─


def test_adding_the_event_cooks_the_day_before_bigger_and_removing_it_keeps_that(home, today, tomorrow):
    home.make("Gryta")
    home.plan(today, 2)
    assert home.day(today)["dinner"]["servings"] == 3

    event = home.event(tomorrow)

    assert home.day(today)["dinner"]["servings"] == 6
    assert home.day(tomorrow)["dinner"]["leftoversOf"] == today.isoformat()
    assert home.shopping() == {"Fläsk": 200}
    more = home.event(tomorrow, "moreServings", servings=8)
    assert [home.day(day)["dinner"]["servings"] for day in (today, tomorrow)] == [11, 8]
    home._send("DELETE", f"{EVENTS}/{more['id']}", None, 200)
    home._send("DELETE", f"{EVENTS}/{event['id']}", None, 200)
    assert [home.day(day)["dinner"]["servings"] for day in (today, tomorrow)] == [6, 3]
    assert home.day(tomorrow)["dinner"]["leftoversOf"] == today.isoformat()


def test_the_day_takes_over_an_extra_that_went_to_the_freezer_until_the_household_moves_it_back(home, today, tomorrow):
    home.make("Gryta", freezable=True)
    home.settings(alwaysMakeLeftovers=True)
    plan = home.plan(today, 2)
    assert home.day(today)["dinner"]["extra"]["use"] == "freezer"

    home.event(tomorrow)

    assert home.day(today)["dinner"]["extra"] == {
        "use": "day",
        "servings": 3,
        "freezerServings": 0,
        "date": tomorrow.isoformat(),
    }
    assert home.day(today)["dinner"]["servings"] == 6
    assert home._send("GET", "/api/v1/freezer-meals", None, 200) == []

    path = f"/api/v1/plans/{plan['id']}/days/{today.isoformat()}/extra"
    home._send("PUT", path, {"use": "freezer"}, 200)
    assert home.day(today)["dinner"]["extra"]["use"] == "freezer"
    assert home.day(tomorrow)["noSuitableOption"] == {"reasons": [RULE]}
    # The day can be chosen again by hand, though it has an event.
    home._send("PUT", path, {"use": "day", "date": tomorrow.isoformat()}, 200)
    assert home.day(tomorrow)["dinner"]["leftoversOf"] == today.isoformat()


def test_a_box_that_a_day_has_reserved_is_not_taken_over(home, today, tomorrow):
    home.make("Gryta", freezable=True)
    home.settings(alwaysMakeLeftovers=True)
    home.plan(today, 2)
    [group] = [g for g in home._send("GET", "/api/v1/freezer-meals", None, 200)]
    box = next(meal["id"] for meal in group["meals"] if meal["plannedFrom"] == today.isoformat())
    home.event(tomorrow + timedelta(days=3), "needLeftovers", source={"from": "freezer", "mealIds": [box]})

    home.event(tomorrow)

    assert home.day(today)["dinner"]["extra"]["use"] == "freezer"
    assert home.day(tomorrow)["dinner"] is None


def test_a_side_the_household_set_as_leftovers_rules_nothing_out(home, today, tomorrow):
    home.make("Jerk Pork", always=["Coleslaw", "Mos"])
    home.settings(alwaysMakeLeftovers=True)
    plan = home.plan(today, 2)
    sides = [{**home.side("Coleslaw"), "leftovers": True}, {**home.side("Mos"), "leftovers": True}]
    path = f"/api/v1/plans/{plan['id']}/days/{tomorrow.isoformat()}/sides"
    home._send("PUT", path, {"sides": sides}, 200)

    home.event(tomorrow)

    assert home.day(tomorrow)["dinner"]["leftoversOf"] == today.isoformat()
    assert home.sides(tomorrow) == {"Coleslaw": True, "Mos": True}
    assert home.day(tomorrow)["brokenRules"] == []


# ── what the household chose ─


def test_with_a_leftovers_event_the_day_is_flagged_until_the_side_is_dealt_with(home, today, tomorrow):
    home.make("Jerk Pork", always=["Coleslaw", "Mos"])
    home.leftovers(tomorrow, today)
    home.event(tomorrow)
    plan = home.plan(today, 2)
    slaw, mash = home.side("Coleslaw"), home.side("Mos")
    path = f"/api/v1/plans/{plan['id']}/days/{tomorrow.isoformat()}/sides"
    flag = [{**RULE, "sides": [home.flagged("Mos", 30, leftovers=True)]}]

    assert home.sides(tomorrow) == {"Coleslaw": True, "Mos": False}
    assert home.day(tomorrow)["brokenRules"] == flag
    for fixed in ([slaw, {**mash, "leftovers": True}], [slaw]):
        home._send("PUT", path, {"sides": fixed}, 200)
        assert home.day(tomorrow)["brokenRules"] == []
        home._send("PUT", path, {"sides": [slaw, {**mash, "leftovers": False}]}, 200)
        assert home.day(tomorrow)["brokenRules"] == flag


def test_every_side_that_needs_cooking_is_named_in_the_order_the_day_shows_them(home, today, tomorrow):
    home.make("Gryta", always=["Mos"], varied=["Rostade morötter"])
    home.leftovers(tomorrow, today)
    home.event(tomorrow)

    home.plan(today, 2)

    [rule] = home.day(tomorrow)["brokenRules"]
    assert [side["recipeId"] for side in rule["sides"]] == [home.recipes["Mos"], home.recipes["Rostade morötter"]]


def test_a_recipe_given_a_cooking_time_later_is_kept_and_flagged(home, today):
    toast = home.make("Toast", "Bröd", minutes=0)
    home.event(today)
    home.plan(today, 1)

    home._send("PUT", f"/api/v1/recipes/{toast}", home.body("Toast", "Bröd", minutes=10), 200)

    assert home.day(today)["brokenRules"] == [{**RULE, "mainCookingMinutes": 10}]


# ── by hand ─


def test_the_picker_and_the_reroll_only_have_what_the_day_can_have(home, today, tomorrow):
    home.make("Gryta")
    home.make("Toast med mos", "Bröd", minutes=0, always=["Mos"])
    toast, bowl = home.make("Toast", "Bröd", minutes=0), home.make("Skål", "Tomat", minutes=0)
    home.event(tomorrow)
    plan = home.plan(today, 2)
    path = f"/api/v1/plans/{plan['id']}/days/{tomorrow.isoformat()}"

    listed = home._send("GET", f"{path}/candidates", None, 200)
    assert {candidate["recipeId"] for candidate in listed} == {toast, bowl}
    assert len(home._send("GET", f"{DAYS}/{today.isoformat()}/candidates", None, 200)) == 4
    for name in ("Gryta", "Toast med mos"):
        _refused(home.place(plan, tomorrow, name), 422, "needsCooking")
    rolled = [home._send("POST", f"{path}/reroll", None, 200) for _ in range(3)]
    picks = [plan["days"][1]["dinner"]["recipeId"] for plan in rolled]
    assert set(picks) == {toast, bowl}
    # The day before isn't cooked bigger any more.
    assert home.day(today)["dinner"]["extra"]["use"] == "none"


def test_a_swap_brings_only_what_the_day_can_have(home, today, tomorrow):
    after = tomorrow + timedelta(days=1)
    home.make("Gryta", leftoverFriendly=False)
    home.make("Toast", "Bröd", minutes=0, varied=["Rostade morötter", "Tomatsallad"], leftoverFriendly=False)
    home.make("Skål", "Tomat", minutes=0, leftoverFriendly=False)
    home.event(tomorrow)
    plan = home.plan(today, 3)
    for day, name in ((today, "Gryta"), (tomorrow, "Skål"), (after, "Toast")):
        assert home.place(plan, day, name).status_code == 200
    home._send(
        "PUT",
        f"/api/v1/plans/{plan['id']}/days/{after.isoformat()}/sides",
        {"sides": [home.side("Rostade morötter")]},
        200,
    )

    def swap(first: date, second: date) -> httpx.Response:
        body = {"from": first.isoformat(), "to": second.isoformat()}
        return home.call("POST", f"/api/v1/plans/{plan['id']}/swap", body)

    _refused(swap(today, tomorrow), 422, "needsCooking")
    _refused(swap(tomorrow, today), 422, "needsCooking")
    assert home.day(tomorrow)["dinner"]["recipeId"] == home.recipes["Skål"]
    assert swap(after, tomorrow).status_code == 200
    # The roasted carrots stay behind: the recipe has a side that needs no cooking.
    assert home.sides(tomorrow) == {"Tomatsallad": False}


def test_a_new_recipe_on_the_day_before_feeds_an_empty_day(home, today, tomorrow):
    home.make("Stek", leftoverFriendly=False)
    home.event(tomorrow)
    plan = home.plan(today, 2)
    assert home.day(tomorrow)["noSuitableOption"] == {"reasons": [RULE]}
    home.make("Gryta")

    assert home.place(plan, today, "Gryta").status_code == 200

    assert home.day(tomorrow)["dinner"]["leftoversOf"] == today.isoformat()
    # And one that can't feed it leaves it empty again.
    assert home.place(plan, today, "Stek").status_code == 200
    assert home.day(tomorrow)["noSuitableOption"] == {"reasons": [RULE]}


def test_a_hand_added_dinner_stays_only_when_the_day_can_have_it(home, today, tomorrow):
    stew, toast = home.make("Gryta"), home.make("Toast", "Bröd", minutes=0)
    home._send("PUT", f"{DAYS}/{today.isoformat()}/dinner", {"recipeId": stew}, 200)
    home._send("PUT", f"{DAYS}/{tomorrow.isoformat()}/dinner", {"recipeId": toast}, 200)

    home.event(today)
    home.event(tomorrow)

    listed = home._send("GET", f"{DAYS}?from={today.isoformat()}&to={tomorrow.isoformat()}", None, 200)
    assert [(day["date"], day["dinner"]["recipeId"]) for day in listed] == [(tomorrow.isoformat(), toast)]
    refused = home.call("PUT", f"{DAYS}/{today.isoformat()}/dinner", {"recipeId": stew})
    _refused(refused, 422, "needsCooking")


def test_a_hand_added_dinner_with_a_side_that_needs_cooking_is_kept_and_flagged(home, today, tomorrow):
    home.make("Toast", "Bröd", minutes=0, always=["Mos"], varied=["Rostade morötter", "Tomatsallad"])
    home.make("Skål", "Tomat", minutes=0, varied=["Rostade morötter"])
    for day, name in ((today, "Toast"), (tomorrow, "Skål")):
        home._send("PUT", f"{DAYS}/{day.isoformat()}/dinner", {"recipeId": home.recipes[name]}, 200)

    home.event(today)
    home.event(tomorrow)

    listed = home._send("GET", f"{DAYS}?from={today.isoformat()}&to={tomorrow.isoformat()}", None, 200)
    sides = [[side["recipeId"] for side in day["dinner"]["sides"]] for day in listed]
    # Only the varied side is picked again, when the recipe has another.
    assert sides == [[home.recipes["Mos"], home.recipes["Tomatsallad"]], [home.recipes["Rostade morötter"]]]
    assert [day["brokenRules"] for day in listed] == [
        [{**RULE, "sides": [home.flagged(name, minutes)]}] for name, minutes in (("Mos", 30), ("Rostade morötter", 25))
    ]


def test_an_extra_moved_to_the_day_by_hand_is_kept_and_flags_the_side(home, today, tomorrow):
    home.make("Jerk Pork", always=["Coleslaw", "Mos"])
    home.settings(alwaysMakeLeftovers=True)
    after = tomorrow + timedelta(days=1)
    home.event(after)
    plan = home.plan(today, 3)
    assert home.day(today)["dinner"]["extra"]["date"] == tomorrow.isoformat()

    path = f"/api/v1/plans/{plan['id']}/days/{today.isoformat()}/extra"
    home._send("PUT", path, {"use": "day", "date": after.isoformat()}, 200)

    assert home.day(after)["dinner"]["leftoversOf"] == today.isoformat()
    assert home.sides(after) == {"Coleslaw": True, "Mos": False}
    assert home.day(after)["brokenRules"] == [{**RULE, "sides": [home.flagged("Mos", 30, leftovers=True)]}]


def test_a_new_plan_keeps_a_hand_added_dinner_and_its_flag(home, today):
    toast = home.make("Toast", "Bröd", minutes=0, always=["Mos"])
    home._send("PUT", f"{DAYS}/{today.isoformat()}/dinner", {"recipeId": toast}, 200)
    home.event(today)

    home.plan(today, 1)

    assert home.day(today)["dinner"]["recipeId"] == toast
    assert home.day(today)["brokenRules"] == [{**RULE, "sides": [home.flagged("Mos", 30)]}]


def test_a_dinner_placed_by_hand_in_the_plan_is_proposed_again_like_for_any_event(home, today):
    home.make("Toast", "Bröd", minutes=0, always=["Mos"])
    bowl = home.make("Skål", "Tomat", minutes=0)
    home.plan(today, 1)
    home._send("PUT", f"{DAYS}/{today.isoformat()}/dinner", {"recipeId": home.recipes["Toast"]}, 200)

    home.event(today)

    assert (home.day(today)["dinner"]["recipeId"], home.day(today)["brokenRules"]) == (bowl, [])
