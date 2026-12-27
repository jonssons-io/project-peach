"""
The empty-slot picker end to end, against the database of the local compose stack (#64): a day's candidates with the
rules each would break, and placing one on the day. Every response is checked against openapi/peach.yaml. Every test
uses its own household. "Today" is the database's date in Swedish time.
"""

import asyncio
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import asyncpg
import httpx
import pytest

from app.weekdays import WEEKDAYS
from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request
from tests.integration.test_plan_sides_flow import Kitchen
from tests.integration.test_plans_flow import (
    _active_plan,
    _period,
    _protein,
    _put_settings,
    _query,
    _serve,
    _varied_side,
)


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


@pytest.fixture
def household(local_jwt_secret) -> tuple[str, dict[str, str]]:
    """A new household, and the auth header of a member."""
    org_id = f"org_it_{uuid.uuid4().hex}"
    return org_id, {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_picker', org_id)}"}


@pytest.fixture(scope="module")
def today() -> date:
    return _query("SELECT (now() AT TIME ZONE 'Europe/Stockholm')::date")[0][0]


def _main(kitchen: Kitchen, name: str, line: str, *, protein: bool = False, minutes: int = 30, tags=(), sides=()):
    body = kitchen.recipe_body(name, [line], sides=list(sides))
    body["cookingMinutes"] = minutes
    body["specialTags"] = list(tags)
    if protein:
        body["mainProteinIngredientId"] = kitchen.ingredients[line]
    kitchen.recipes[name] = kitchen._send("POST", "/api/v1/recipes", body, 201)["id"]


@pytest.fixture
def kitchen(client, household) -> Kitchen:
    """Bacon and Fläskkarré, both pork, and salt, rice, broccoli and cabbage. Coleslaw is a side recipe. The mains:
    Baconpasta and Ärtsoppa (bacon), Fläskgryta (fläskkarré, 60 minutes), Kräftor (tagged Kräftor), and Soppa (with
    broccoli and rice as sides), Zucchinigratäng and Äggröra without a protein."""
    _, headers = household
    kitchen = Kitchen(client, headers)
    for name in ("Salt", "Ris", "Broccoli", "Vitkål"):
        kitchen.ingredient(name)
    kitchen.ingredients["Bacon"], kitchen.pork_family = _protein(client, headers, "Bacon", "Fläsk")
    category = kitchen.category_id
    body = {
        "name": "Fläskkarré",
        "storeCategoryId": category,
        "baseUnit": "g",
        "fresh": True,
        "canBeFrozen": False,
        "freezerMode": None,
        "thawDaysAhead": None,
        "isProtein": True,
        "proteinFamilyId": kitchen.pork_family,
    }
    kitchen.ingredients["Fläskkarré"] = kitchen._send("POST", "/api/v1/ingredients", body, 201)["id"]
    kitchen.recipe("Coleslaw", ["Vitkål"], is_side=True)
    _main(kitchen, "Baconpasta", "Bacon", protein=True)
    _main(kitchen, "Ärtsoppa", "Bacon", protein=True)
    _main(kitchen, "Fläskgryta", "Fläskkarré", protein=True, minutes=60, sides=["Broccoli"])
    _main(kitchen, "Kräftor", "Salt", tags=["Kräftor"])
    _main(kitchen, "Soppa", "Salt", sides=["Ris", "Broccoli"])
    _main(kitchen, "Zucchinigratäng", "Salt")
    _main(kitchen, "Äggröra", "Salt")
    return kitchen


def _plan(org_id: str, kitchen: Kitchen, today: date) -> uuid.UUID:
    """An active plan from yesterday: Baconpasta yesterday, today flagged No suitable option, Fläskgryta with broccoli
    tomorrow, an empty day, then Soppa."""
    plan_id = _active_plan(
        org_id,
        {
            today - timedelta(days=1): kitchen.recipes["Baconpasta"],
            today: None,
            today + timedelta(days=1): kitchen.recipes["Fläskgryta"],
            today + timedelta(days=2): None,
            today + timedelta(days=3): kitchen.recipes["Soppa"],
        },
    )
    _query("UPDATE plan_days SET no_suitable_reasons = '[]' WHERE plan_id = $1 AND day = $2", plan_id, today)
    _serve(plan_id, today + timedelta(days=1), kitchen.side("Broccoli"))
    return plan_id


def _candidates_path(plan_id, day: date) -> str:
    return f"/api/v1/plans/{plan_id}/days/{day.isoformat()}/candidates"


def _dinner_path(plan_id, day: date) -> str:
    return f"/api/v1/plans/{plan_id}/days/{day.isoformat()}/dinner"


def _named(kitchen: Kitchen, candidates: list[dict]) -> list[tuple[str, list[str]]]:
    names = {recipe_id: name for name, recipe_id in kitchen.recipes.items()}
    return [(names[c["recipeId"]], [rule["rule"] for rule in c["brokenRules"]]) for c in candidates]


def _place(client, headers, plan_id, day: date, recipe_id: str) -> httpx.Response:
    return request(client, "PUT", _dinner_path(plan_id, day), headers=headers, json={"recipeId": recipe_id})


# ───────── listSlotCandidates ─────────


def test_candidates_are_every_main_with_its_broken_rules_fewest_first_then_a_to_o(client, household, kitchen, today):
    org_id, headers = household
    plan_id = _plan(org_id, kitchen, today)
    limits = request(client, "GET", "/api/v1/settings", headers=headers).json()["maxCookingMinutes"]
    _put_settings(
        client,
        headers,
        maxCookingMinutes=dict.fromkeys(limits) | {WEEKDAYS[today.weekday()]: 40},
        proteinGapDays=7,
        proteinFamilyGapDays=2,
        recipeGapDays=14,
    )

    resp = request(client, "GET", _candidates_path(plan_id, today), headers=headers)

    assert resp.status_code == 200, resp.text
    candidates = resp.json()
    assert _named(kitchen, candidates) == [
        ("Zucchinigratäng", []),
        ("Äggröra", []),
        ("Kräftor", ["specialRecipe"]),
        # Planned three days later: the gaps look both ways.
        ("Soppa", ["recipeGap"]),
        ("Ärtsoppa", ["proteinGap", "proteinFamilyGap"]),
        ("Baconpasta", ["proteinGap", "proteinFamilyGap", "recipeGap"]),
        ("Fläskgryta", ["weekdayTime", "proteinGap", "proteinFamilyGap", "recipeGap"]),
    ]
    by_name = dict(zip([name for name, _ in _named(kitchen, candidates)], candidates, strict=True))
    assert by_name["Fläskgryta"]["brokenRules"] == [
        {"rule": "weekdayTime", "maxMinutes": 40, "side": None},
        {"rule": "proteinGap", "ingredientIds": [kitchen.ingredients["Fläskkarré"]]},
        {"rule": "proteinFamilyGap", "proteinFamilyIds": [kitchen.pork_family]},
        {"rule": "recipeGap"},
    ]
    assert by_name["Kräftor"]["brokenRules"] == [{"rule": "specialRecipe", "tags": ["Kräftor"]}]

    # A filled day is ranked as if it were empty: tomorrow's own Fläskgryta doesn't count against itself, and
    # yesterday's bacon is two days away, which a family gap of 2 allows.
    tomorrow = request(client, "GET", _candidates_path(plan_id, today + timedelta(days=1)), headers=headers)
    assert tomorrow.status_code == 200, tomorrow.text
    assert dict(_named(kitchen, tomorrow.json()))["Fläskgryta"] == []
    # Nothing was changed by reading.
    assert _query("SELECT count(*) FROM plan_days WHERE plan_id = $1 AND recipe_id IS NULL", plan_id)[0][0] == 2


def test_candidates_count_the_active_plans_days_before_a_draft(client, household, kitchen, today):
    org_id, headers = household
    _query(
        "INSERT INTO plans (household_id, status, first_day, last_day, confirmed_at)"
        " VALUES ($1, 'active', $2, $2, now())",
        org_id,
        today - timedelta(days=1),
    )
    _query(
        "INSERT INTO plan_days (plan_id, household_id, day, recipe_id, recipe_name, servings)"
        " SELECT id, household_id, first_day, $2, 'Soppa', 4 FROM plans WHERE household_id = $1",
        org_id,
        uuid.UUID(kitchen.recipes["Soppa"]),
    )
    draft = request(client, "POST", "/api/v1/plans", headers=headers, json=_period(today, today))
    assert draft.status_code == 201, draft.text

    resp = request(client, "GET", _candidates_path(draft.json()["id"], today), headers=headers)

    assert resp.status_code == 200, resp.text
    assert dict(_named(kitchen, resp.json()))["Soppa"] == ["recipeGap"]


def test_candidates_filtered_by_protein(client, household, kitchen, today):
    org_id, headers = household
    plan_id = _plan(org_id, kitchen, today)
    path = _candidates_path(plan_id, today)

    bacon = request(client, "GET", path, headers=headers, params={"protein": kitchen.ingredients["Bacon"]})
    without = request(client, "GET", path, headers=headers, params={"protein": "none"})
    salt = request(client, "GET", path, headers=headers, params={"protein": kitchen.ingredients["Salt"]})

    assert bacon.status_code == without.status_code == salt.status_code == 200
    assert sorted(name for name, _ in _named(kitchen, bacon.json())) == ["Baconpasta", "Ärtsoppa"]
    assert sorted(name for name, _ in _named(kitchen, without.json())) == [
        "Kräftor",
        "Soppa",
        "Zucchinigratäng",
        "Äggröra",
    ]
    assert salt.json() == []
    for protein in ("Unclaimed", "NONE"):
        resp = request(client, "GET", path, headers=headers, params={"protein": protein})
        assert resp.status_code == 422, resp.text


def test_candidates_of_an_unknown_plan_day_or_another_households_plan_are_404(
    client, household, kitchen, today, local_jwt_secret
):
    org_id, headers = household
    plan_id = _plan(org_id, kitchen, today)
    other = {
        "Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_other', f'org_it_{uuid.uuid4().hex}')}"
    }

    assert request(client, "GET", _candidates_path(uuid.uuid4(), today), headers=headers).status_code == 404
    outside = request(client, "GET", _candidates_path(plan_id, today + timedelta(days=4)), headers=headers)
    assert outside.status_code == 404, outside.text
    assert request(client, "GET", _candidates_path(plan_id, today), headers=other).status_code == 404
    # A day before today is still listed.
    assert (
        request(client, "GET", _candidates_path(plan_id, today - timedelta(days=1)), headers=headers).status_code == 200
    )


# ───────── setPlanDayDinner ─────────


def test_a_rule_breaking_recipe_is_placed_on_a_flagged_day_and_clears_the_flag(client, household, kitchen, today):
    org_id, headers = household
    plan_id = _plan(org_id, kitchen, today)
    _put_settings(client, headers, defaultServings=6)
    before = request(client, "GET", "/api/v1/plans/current", headers=headers).json()["active"]
    assert before["days"][1]["noSuitableOption"] == {"reasons": []}

    resp = _place(client, headers, plan_id, today, kitchen.recipes["Kräftor"])

    assert resp.status_code == 200, resp.text
    plan = resp.json()
    assert plan.pop("unusedBought") is None
    assert plan["days"][1] == {
        "date": today.isoformat(),
        "dinner": {
            "recipeId": kitchen.recipes["Kräftor"],
            "recipeName": "Kräftor",
            "servings": 6,
            "sides": [],
            "leftoversOf": None,
            "fromFreezer": [],
            "packs": [],
            "extra": None,
        },
        "noSuitableOption": None,
        # The day shows the rule the placed recipe breaks, as its candidate did.
        "brokenRules": [{"rule": "specialRecipe", "tags": ["Kräftor"]}],
        # The empty day too: the dinner can move there. Yesterday can't change.
        "swapDates": [(today + timedelta(days=offset)).isoformat() for offset in (1, 2, 3)],
    }
    assert [day for index, day in enumerate(plan["days"]) if index != 1] == [
        day for index, day in enumerate(before["days"]) if index != 1
    ]
    stored = _query("SELECT no_suitable_reasons FROM plan_days WHERE plan_id = $1 AND day = $2", plan_id, today)
    assert stored[0]["no_suitable_reasons"] is None
    assert request(client, "GET", "/api/v1/plans/current", headers=headers).json()["active"] == plan


def test_a_placed_recipe_replaces_the_dinner_and_gets_a_side_the_plan_already_needs(client, household, kitchen, today):
    org_id, headers = household
    plan_id = _plan(org_id, kitchen, today)
    assert _place(client, headers, plan_id, today, kitchen.recipes["Kräftor"]).status_code == 200

    # Tomorrow's Fläskgryta has broccoli, so Soppa gets broccoli rather than rice, every time.
    resp = _place(client, headers, plan_id, today, kitchen.recipes["Soppa"])

    assert resp.status_code == 200, resp.text
    dinner = resp.json()["days"][1]["dinner"]
    assert (dinner["recipeName"], _varied_side(dinner)) == ("Soppa", kitchen.side("Broccoli"))

    # The household removes the side, and placing the same recipe again changes nothing.
    sides_path = f"/api/v1/plans/{plan_id}/days/{today.isoformat()}/sides"
    assert request(client, "PUT", sides_path, headers=headers, json={"sides": []}).status_code == 200
    again = _place(client, headers, plan_id, today, kitchen.recipes["Soppa"])
    assert again.status_code == 200, again.text
    assert again.json()["days"][1]["dinner"]["sides"] == []


def test_a_recipe_is_placed_on_a_day_of_the_draft(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers)
    kitchen.ingredient("Salt")
    _main(kitchen, "Soppa", "Salt")
    draft = request(client, "POST", "/api/v1/plans", headers=headers, json=_period(today, today + timedelta(days=1)))
    assert draft.status_code == 201, draft.text
    plan = draft.json()
    # One recipe and the default 14-day gap: the second day is flagged.
    assert plan["days"][1]["noSuitableOption"] == {"reasons": [{"rule": "recipeGap"}]}
    tomorrow = today + timedelta(days=1)
    candidates = request(client, "GET", _candidates_path(plan["id"], tomorrow), headers=headers)
    assert candidates.json() == [
        {"recipeId": kitchen.recipes["Soppa"], "brokenRules": [{"rule": "recipeGap"}], "coverage": "none", "packs": []}
    ]

    resp = _place(client, headers, plan["id"], tomorrow, kitchen.recipes["Soppa"])

    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "draft"
    assert resp.json()["days"][1]["noSuitableOption"] is None
    assert resp.json()["days"][1]["dinner"]["recipeId"] == kitchen.recipes["Soppa"]


def test_a_past_day_a_side_recipe_or_an_unknown_recipe_is_422_and_an_unknown_plan_or_day_404(
    client, household, kitchen, today, local_jwt_secret
):
    org_id, headers = household
    plan_id = _plan(org_id, kitchen, today)
    soup = kitchen.recipes["Soppa"]
    other_org = f"org_it_{uuid.uuid4().hex}"
    other = {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_other', other_org)}"}
    theirs = Kitchen(client, other)
    theirs.ingredient("Salt")
    _main(theirs, "Deras soppa", "Salt")

    assert _place(client, headers, plan_id, today - timedelta(days=1), soup).status_code == 422
    assert _place(client, headers, plan_id, today, kitchen.recipes["Coleslaw"]).status_code == 422
    assert _place(client, headers, plan_id, today, str(uuid.uuid4())).status_code == 422
    assert _place(client, headers, plan_id, today, theirs.recipes["Deras soppa"]).status_code == 422
    assert _place(client, headers, uuid.uuid4(), today, soup).status_code == 404
    assert _place(client, headers, plan_id, today + timedelta(days=4), soup).status_code == 404
    assert _place(client, other, plan_id, today, theirs.recipes["Deras soppa"]).status_code == 404
    stored = _query(
        "SELECT recipe_id, no_suitable_reasons FROM plan_days WHERE plan_id = $1 AND day = $2", plan_id, today
    )
    assert (stored[0]["recipe_id"], stored[0]["no_suitable_reasons"]) == (None, "[]")


# ───────── Two members at once ─────────


async def _waiting_on_a_lock(connection: asyncpg.Connection, count: int = 1) -> None:
    """Wait until `count` other sessions of this database wait for a lock (Backend architecture, #192)."""
    for _ in range(100):
        waiting = await connection.fetchval(
            "SELECT count(*) FROM pg_stat_activity"
            " WHERE datname = current_database() AND pid <> pg_backend_pid() AND wait_event_type = 'Lock'"
        )
        if waiting >= count:
            return
        await asyncio.sleep(0.1)
    raise AssertionError(f"{count} request(s) should be waiting for a lock, and {waiting} are.")


def _own_place(headers, plan_id, day: date, recipe_id: str) -> httpx.Response:
    with httpx.Client(base_url=base_url(), timeout=30.0) as own:
        return _place(own, headers, plan_id, day, recipe_id)


def test_placing_a_dinner_locks_the_recipe_before_the_plan_day(client, household, kitchen, today):
    """Lock order: the recipe (referenced) before the plan day (referencing), as a recipe delete takes them. The test
    holds the recipe as a delete does; the request must wait without having touched the plan day."""
    org_id, headers = household
    plan_id = _plan(org_id, kitchen, today)
    soup = kitchen.recipes["Soppa"]

    async def run() -> httpx.Response:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute("SELECT 1 FROM recipes WHERE id = $1 FOR UPDATE", uuid.UUID(soup))
            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = asyncio.wrap_future(pool.submit(_own_place, headers, plan_id, today, soup))
                await _waiting_on_a_lock(connection)
                assert not pending.done()
                await connection.execute(
                    "SELECT 1 FROM plan_days WHERE plan_id = $1 AND day = $2 FOR KEY SHARE NOWAIT", plan_id, today
                )
                await transaction.rollback()
                return await pending
        finally:
            await connection.close()

    resp = asyncio.run(run())

    assert resp.status_code == 200, resp.text
    assert resp.json()["days"][1]["dinner"]["recipeId"] == soup


def test_a_recipe_deleted_while_it_is_being_placed_is_422_and_the_day_stays_as_it_was(
    client, household, kitchen, today
):
    """One member deletes the recipe while the other places it: the placing waits for the delete, then finds no
    recipe, rather than failing on the plan day's foreign key."""
    org_id, headers = household
    plan_id = _plan(org_id, kitchen, today)
    egg = kitchen.recipes["Äggröra"]

    async def run() -> httpx.Response:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute("SELECT 1 FROM recipes WHERE id = $1 FOR UPDATE", uuid.UUID(egg))
            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = asyncio.wrap_future(pool.submit(_own_place, headers, plan_id, today, egg))
                await _waiting_on_a_lock(connection)
                await connection.execute("DELETE FROM recipes WHERE id = $1", uuid.UUID(egg))
                await transaction.commit()
                return await pending
        finally:
            await connection.close()

    resp = asyncio.run(run())

    assert resp.status_code == 422, resp.text
    stored = _query(
        "SELECT recipe_id, no_suitable_reasons FROM plan_days WHERE plan_id = $1 AND day = $2", plan_id, today
    )
    assert (stored[0]["recipe_id"], stored[0]["no_suitable_reasons"]) == (None, "[]")


def test_two_members_placing_on_the_same_day_at_once_take_turns(client, household, kitchen, today):
    """Both requests wait for the household's plans, held here as a plan change holds them. Then one runs after the
    other: both answer 200, and the day has one of the two recipes whole, with that recipe's name and side."""
    org_id, headers = household
    plan_id = _plan(org_id, kitchen, today)
    soup, stew = kitchen.recipes["Soppa"], kitchen.recipes["Fläskgryta"]

    async def run() -> list[httpx.Response]:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute("SELECT 1 FROM households WHERE id = $1 FOR NO KEY UPDATE", org_id)
            with ThreadPoolExecutor(max_workers=2) as pool:
                pending = [
                    asyncio.wrap_future(pool.submit(_own_place, headers, plan_id, today, recipe_id))
                    for recipe_id in (soup, stew)
                ]
                await _waiting_on_a_lock(connection, count=2)
                assert not any(request.done() for request in pending)
                await transaction.rollback()
                return list(await asyncio.gather(*pending))
        finally:
            await connection.close()

    responses = asyncio.run(run())

    assert [resp.status_code for resp in responses] == [200, 200], [resp.text for resp in responses]
    day = request(client, "GET", "/api/v1/plans/current", headers=headers).json()["active"]["days"][1]
    assert (day["dinner"]["recipeId"], day["dinner"]["recipeName"], _varied_side(day["dinner"])) in (
        (soup, "Soppa", kitchen.side("Broccoli")),
        (stew, "Fläskgryta", kitchen.side("Broccoli")),
    )
    assert day["noSuitableOption"] is None
    # The answer of whoever went last is the plan as it is now.
    assert day in [resp.json()["days"][1] for resp in responses]


# ───────── The day's events ─────────


def _post_event(client, headers, day: date, kind: str, **fields) -> None:
    body = {"kind": kind, "date": day.isoformat(), "note": None, **fields}
    resp = request(client, "POST", "/api/v1/events", headers=headers, json=body)
    assert resp.status_code == 201, resp.text


def test_a_days_limited_time_and_special_events_decide_its_candidates(client, household, kitchen, today):
    org_id, headers = household
    plan_id = _plan(org_id, kitchen, today)
    day = today + timedelta(days=2)
    _post_event(client, headers, day, "limitedTime", maxMinutes=20)
    _post_event(client, headers, day, "special", tag="kräftor")

    resp = request(client, "GET", _candidates_path(plan_id, day), headers=headers)

    assert resp.status_code == 200, resp.text
    candidates = _named(kitchen, resp.json())
    # Every recipe takes 30 minutes or more, and only Kräftor has the tag.
    assert candidates[0] == ("Kräftor", ["limitedTime"])
    assert all(rules[:2] == ["limitedTime", "missingTag"] for _, rules in candidates[1:])
    assert resp.json()[0]["brokenRules"] == [{"rule": "limitedTime", "maxMinutes": 20, "side": None}]
    assert resp.json()[1]["brokenRules"][1] == {"rule": "missingTag", "tag": "kräftor"}

    placed = _place(client, headers, plan_id, day, kitchen.recipes["Kräftor"])
    assert placed.status_code == 200, placed.text
    assert placed.json()["days"][3]["dinner"]["recipeName"] == "Kräftor"
    assert placed.json()["days"][3]["noSuitableOption"] is None


def test_a_placed_dinner_gets_the_more_servings_and_its_leftovers_day_follows_it(client, household, kitchen, today):
    org_id, headers = household
    plan_id = _plan(org_id, kitchen, today)
    cooking, eating = today + timedelta(days=2), today + timedelta(days=3)
    _post_event(client, headers, cooking, "moreServings", servings=6)
    _post_event(client, headers, eating, "needLeftovers", source={"from": "day", "date": cooking.isoformat()})

    # Kräftor is special-tagged, so the planner never proposed it for the ordinary cooking day.
    resp = _place(client, headers, plan_id, cooking, kitchen.recipes["Kräftor"])

    assert resp.status_code == 200, resp.text
    days = {day["date"]: day for day in resp.json()["days"]}
    # The cooking day is cooked bigger by the leftovers day's own servings, the default 4.
    assert days[cooking.isoformat()]["dinner"]["servings"] == 10
    leftovers = days[eating.isoformat()]["dinner"]
    assert (leftovers["recipeName"], leftovers["leftoversOf"], leftovers["servings"]) == (
        "Kräftor",
        cooking.isoformat(),
        4,
    )
    stored = _query("SELECT servings FROM plan_days WHERE plan_id = $1 AND day = $2", plan_id, cooking)
    assert stored[0]["servings"] == 6
    # The leftovers day changes only through its event.
    assert _place(client, headers, plan_id, eating, kitchen.recipes["Soppa"]).status_code == 422


def test_a_no_dinner_day_takes_no_recipe(client, household, kitchen, today):
    org_id, headers = household
    plan_id = _plan(org_id, kitchen, today)
    day = today + timedelta(days=2)
    _post_event(client, headers, day, "noDinner")

    resp = _place(client, headers, plan_id, day, kitchen.recipes["Soppa"])

    assert resp.status_code == 422, resp.text
    assert "only through that event" in resp.json()["detail"]
    stored = _query("SELECT recipe_id FROM plan_days WHERE plan_id = $1 AND day = $2", plan_id, day)
    assert stored[0]["recipe_id"] is None
