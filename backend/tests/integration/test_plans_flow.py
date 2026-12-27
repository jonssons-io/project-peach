"""
Plans end to end, against the database of the local compose stack. Every response is checked against
openapi/peach.yaml. Every test uses its own household. "Today" is the database's date in Swedish time.
"""

import asyncio
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import asyncpg
import httpx
import pytest

from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


def _household(secret: str) -> tuple[str, dict[str, str]]:
    org_id = f"org_it_{uuid.uuid4().hex}"
    return org_id, {"Authorization": f"Bearer {mint_local_token(secret, 'user_it_plans', org_id)}"}


@pytest.fixture
def household(local_jwt_secret) -> tuple[str, dict[str, str]]:
    """A new household, and the auth header of a member."""
    return _household(local_jwt_secret)


def _query(query: str, *args):
    async def run():
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            return await connection.fetch(query, *args)
        finally:
            await connection.close()

    return asyncio.run(run())


@pytest.fixture(scope="module")
def today() -> date:
    return _query("SELECT (now() AT TIME ZONE 'Europe/Stockholm')::date")[0][0]


def _recipes(client, headers, *names: str, **changes) -> dict[str, str]:
    """Main recipes with these names, by name, with `changes` to every body. They share one ingredient."""
    suffix = uuid.uuid4().hex[:8]
    category = request(client, "POST", "/api/v1/store-categories", headers=headers, json={"name": f"Skafferi {suffix}"})
    assert category.status_code == 201, category.text
    ingredient = request(
        client,
        "POST",
        "/api/v1/ingredients",
        headers=headers,
        json={
            "name": f"Salt {suffix}",
            "storeCategoryId": category.json()["id"],
            "baseUnit": "g",
            "fresh": False,
            "canBeFrozen": False,
            "freezerMode": None,
            "thawDaysAhead": None,
            "isProtein": False,
            "proteinFamilyId": None,
        },
    )
    assert ingredient.status_code == 201, ingredient.text
    ids = {}
    for name in names:
        body = {
            "name": name,
            "servings": 4,
            "cookingMinutes": 30,
            "lines": [{"ingredientId": ingredient.json()["id"], "amount": 5}],
            "instructions": None,
            "sourceUrl": None,
            "leftoverFriendly": False,
            "freezable": False,
            "specialTags": [],
            "mainProteinIngredientId": None,
            "emoji": None,
            "isSide": False,
            "sides": [],
        } | changes
        resp = request(client, "POST", "/api/v1/recipes", headers=headers, json=body)
        assert resp.status_code == 201, resp.text
        ids[name] = resp.json()["id"]
    return ids


def _period(first: date, last: date) -> dict:
    return {"firstDay": first.isoformat(), "lastDay": last.isoformat()}


def _varied_side(dinner: dict) -> dict | None:
    """A dinner's varied side (the first, if it has several) as `{"kind": ..., "ingredientId" or "recipeId": ...}`."""
    side = next((side for side in dinner["sides"] if not side["always"]), None)
    return side and {key: side[key] for key in ("kind", "ingredientId", "recipeId") if key in side}


def _serve(plan_id, day: date, *sides: dict) -> None:
    """Give a stored day exactly these sides, each `{"kind": ..., "ingredientId" or "recipeId": ...}`."""
    _query("DELETE FROM plan_day_sides WHERE plan_id = $1 AND day = $2", plan_id, day)
    for side in sides:
        _query(
            "INSERT INTO plan_day_sides (plan_id, day, household_id, ingredient_id, side_recipe_id)"
            " SELECT plan_id, day, household_id, $3, $4 FROM plan_days WHERE plan_id = $1 AND day = $2",
            plan_id,
            day,
            uuid.UUID(side["ingredientId"]) if "ingredientId" in side else None,
            uuid.UUID(side["recipeId"]) if "recipeId" in side else None,
        )


def _active_plan(org_id: str, days: dict[date, str | None]) -> uuid.UUID:
    """An active plan written straight to the database, such as one confirmed on earlier days."""
    first, last = min(days), max(days)
    plan_id = _query(
        "INSERT INTO plans (household_id, status, first_day, last_day, confirmed_at)"
        " VALUES ($1, 'active', $2, $3, now()) RETURNING id",
        org_id,
        first,
        last,
    )[0]["id"]
    for day, recipe_id in days.items():
        _query(
            "INSERT INTO plan_days (plan_id, household_id, day, recipe_id, recipe_name, servings)"
            " VALUES ($1, $2, $3, $4, (SELECT name FROM recipes WHERE id = $4),"
            " CASE WHEN $4 IS NULL THEN NULL ELSE 4 END)",
            plan_id,
            org_id,
            day,
            None if recipe_id is None else uuid.UUID(recipe_id),
        )
    return plan_id


def _dinners(plan: dict) -> list:
    return [day["dinner"] for day in plan["days"]]


def test_a_plan_is_started_and_confirmed(client, household, today):
    org_id, headers = household
    recipes = _recipes(client, headers, "Fläskfilé", "Tacos", "Soppa")

    current = request(client, "GET", "/api/v1/plans/current", headers=headers)
    assert current.status_code == 200
    assert current.json() == {"active": None, "draft": None}

    last = today + timedelta(days=4)
    draft = request(client, "POST", "/api/v1/plans", headers=headers, json=_period(today, last))
    assert draft.status_code == 201, draft.text
    plan = draft.json()
    assert plan["status"] == "draft"
    assert [day["date"] for day in plan["days"]] == [(today + timedelta(days=n)).isoformat() for n in range(5)]
    dinners = _dinners(plan)
    # Three recipes and the default 14-day gap: three days get one each, and the last two none.
    assert dinners[3:] == [None, None]
    assert sorted(dinner["recipeName"] for dinner in dinners[:3]) == ["Fläskfilé", "Soppa", "Tacos"]
    assert {dinner["recipeId"] for dinner in dinners[:3]} == set(recipes.values())
    assert {dinner["servings"] for dinner in dinners[:3]} == {4}

    current = request(client, "GET", "/api/v1/plans/current", headers=headers).json()
    assert current == {"active": None, "draft": plan}

    confirmed = request(client, "POST", f"/api/v1/plans/{plan['id']}/confirm", headers=headers)
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json() == {
        **plan,
        "status": "active",
        "keepLaterDinners": None,
        "keepHandAddedDinners": None,
        "unusedBought": None,
    }
    assert request(client, "GET", "/api/v1/plans/current", headers=headers).json() == {
        "active": {k: v for k, v in confirmed.json().items() if k != "unusedBought"},
        "draft": None,
    }

    again = request(client, "POST", f"/api/v1/plans/{plan['id']}/confirm", headers=headers)
    assert again.status_code == 409
    assert again.json()["code"] == "planNotDraft"
    discard = request(client, "DELETE", f"/api/v1/plans/{plan['id']}", headers=headers)
    assert discard.status_code == 409
    assert discard.json()["code"] == "planNotDraft"


def test_a_new_draft_replaces_the_old_one_and_a_draft_can_be_discarded(client, household, today):
    org_id, headers = household
    _recipes(client, headers, "Fläskfilé")

    first = request(client, "POST", "/api/v1/plans", headers=headers, json=_period(today, today)).json()
    second = request(
        client, "POST", "/api/v1/plans", headers=headers, json=_period(today, today + timedelta(days=1))
    ).json()

    assert request(client, "DELETE", f"/api/v1/plans/{first['id']}", headers=headers).status_code == 404
    assert request(client, "GET", "/api/v1/plans/current", headers=headers).json()["draft"] == second
    assert _query("SELECT count(*) FROM plans WHERE household_id = $1", org_id)[0][0] == 1

    resp = request(client, "DELETE", f"/api/v1/plans/{second['id']}", headers=headers)
    assert resp.status_code == 204
    assert request(client, "GET", "/api/v1/plans/current", headers=headers).json() == {"active": None, "draft": None}
    assert _query("SELECT count(*) FROM plan_days WHERE household_id = $1", org_id)[0][0] == 0


@pytest.mark.parametrize(
    ("first", "last", "detail"),
    [
        (-1, 3, "firstDay is before today"),
        (3, 2, "lastDay is before firstDay."),
        (0, 42, "A plan has at most 42 days."),
    ],
)
def test_an_invalid_period_is_422(client, household, today, first, last, detail):
    _, headers = household

    resp = request(
        client,
        "POST",
        "/api/v1/plans",
        headers=headers,
        json=_period(today + timedelta(days=first), today + timedelta(days=last)),
    )

    assert resp.status_code == 422
    assert resp.json()["detail"].startswith(detail)


def test_a_plan_of_42_days_is_allowed(client, household, today):
    _, headers = household

    resp = request(client, "POST", "/api/v1/plans", headers=headers, json=_period(today, today + timedelta(days=41)))

    assert resp.status_code == 201, resp.text
    assert len(resp.json()["days"]) == 42
    assert _dinners(resp.json()) == [None] * 42


def test_the_recipe_gap_looks_back_into_the_active_plan_before_the_period(client, household, today):
    org_id, headers = household
    recipes = _recipes(client, headers, "Fläskfilé", "Tacos")
    settings = request(client, "GET", "/api/v1/settings", headers=headers).json()
    settings.update(recipeGapDays=3, defaultServings=6)
    assert request(client, "PUT", "/api/v1/settings", headers=headers, json=settings).status_code == 200
    # Fläskfilé was the dinner yesterday, in a plan that has ended.
    _active_plan(org_id, {today - timedelta(days=1): recipes["Fläskfilé"]})

    resp = request(client, "POST", "/api/v1/plans", headers=headers, json=_period(today, today + timedelta(days=2)))

    assert resp.status_code == 201, resp.text
    # Tacos today; then nothing passes the 3-day gap until Fläskfilé may come back, three days after yesterday.
    assert _dinners(resp.json()) == [
        {
            "recipeId": recipes["Tacos"],
            "recipeName": "Tacos",
            "servings": 6,
            "sides": [],
            "leftoversOf": None,
            "fromFreezer": [],
            "packs": [],
            "extra": None,
        },
        None,
        {
            "recipeId": recipes["Fläskfilé"],
            "recipeName": "Fläskfilé",
            "servings": 6,
            "sides": [],
            "leftoversOf": None,
            "fromFreezer": [],
            "packs": [],
            "extra": None,
        },
    ]


def test_deleting_a_recipe_empties_its_days_from_today_and_keeps_its_last_name_before(client, household, today):
    org_id, headers = household
    recipes = _recipes(client, headers, "Gryta", "Tacos")
    yesterday, tomorrow = today - timedelta(days=1), today + timedelta(days=1)
    gryta = recipes["Gryta"]
    _active_plan(org_id, {yesterday: gryta, today: gryta, tomorrow: recipes["Tacos"]})
    # The draft is for later days, made before the plan above was confirmed.
    _query(
        "WITH p AS (INSERT INTO plans (household_id, status, first_day, last_day) VALUES ($1, 'draft', $2, $2)"
        " RETURNING id) INSERT INTO plan_days (plan_id, household_id, day, recipe_id, recipe_name, servings)"
        " SELECT p.id, $1, $2, $3, 'Gryta', 4 FROM p",
        org_id,
        today + timedelta(days=5),
        uuid.UUID(gryta),
    )
    renamed = request(client, "GET", f"/api/v1/recipes/{gryta}", headers=headers).json()
    renamed = {key: value for key, value in renamed.items() if key != "id"} | {"name": "Mormors gryta"}
    assert request(client, "PUT", f"/api/v1/recipes/{gryta}", headers=headers, json=renamed).status_code == 200

    before = request(client, "GET", "/api/v1/plans/current", headers=headers).json()
    assert _dinners(before["active"])[0] == {
        "recipeId": gryta,
        "recipeName": "Mormors gryta",
        "servings": 4,
        "sides": [],
        "leftoversOf": None,
        "fromFreezer": [],
        "packs": [],
        "extra": None,
    }

    resp = request(client, "DELETE", f"/api/v1/recipes/{gryta}", headers=headers)

    assert resp.status_code == 204
    after = request(client, "GET", "/api/v1/plans/current", headers=headers).json()
    assert _dinners(after["active"]) == [
        {
            "recipeId": None,
            "recipeName": "Mormors gryta",
            "servings": 4,
            "sides": [],
            "leftoversOf": None,
            "fromFreezer": [],
            "packs": [],
            "extra": None,
        },
        None,
        {
            "recipeId": recipes["Tacos"],
            "recipeName": "Tacos",
            "servings": 4,
            "sides": [],
            "leftoversOf": None,
            "fromFreezer": [],
            "packs": [],
            "extra": None,
        },
    ]
    assert _dinners(after["draft"]) == [None]


def test_a_recipe_delete_waits_for_a_plan_save_in_progress_and_then_empties_its_day(client, household, today):
    """The race the row locks close: a plan saved with a recipe while the recipe is deleted.

    The test plays the plan save itself, in its own transaction: it takes the FOR KEY SHARE lock the planner takes on
    its candidate recipes, and adds a day for today with the recipe. Meanwhile the API is asked to delete the recipe.
    It must wait for the lock, then empty the new day. Without the lock it would empty nothing, and the delete would
    leave today's day holding only the deleted recipe's name.
    """
    org_id, headers = household
    recipe_id = uuid.UUID(_recipes(client, headers, "Gryta")["Gryta"])
    plan_id = _active_plan(org_id, {today: None})

    def delete_recipe() -> httpx.Response:
        with httpx.Client(base_url=base_url(), timeout=30.0) as own:
            return request(own, "DELETE", f"/api/v1/recipes/{recipe_id}", headers=headers)

    async def run() -> httpx.Response:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute("SELECT 1 FROM recipes WHERE id = $1 FOR KEY SHARE", recipe_id)
            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = asyncio.wrap_future(pool.submit(delete_recipe))
                await asyncio.sleep(1.0)
                assert not pending.done(), "the recipe delete didn't wait for the plan save's lock"
                await connection.execute(
                    "UPDATE plan_days SET recipe_id = $1, recipe_name = 'Gryta', servings = 4"
                    " WHERE plan_id = $2 AND day = $3",
                    recipe_id,
                    plan_id,
                    today,
                )
                await transaction.commit()
                return await pending
        finally:
            await connection.close()

    resp = asyncio.run(run())

    assert resp.status_code == 204, resp.text
    rows = _query("SELECT recipe_id, recipe_name, servings FROM plan_days WHERE plan_id = $1", plan_id)
    assert [tuple(row) for row in rows] == [(None, None, None)]


def test_a_draft_whose_last_day_has_passed_is_not_current_and_cannot_be_confirmed(client, household, today):
    org_id, headers = household
    assert request(client, "GET", "/api/v1/plans/current", headers=headers).status_code == 200  # makes the household
    yesterday = today - timedelta(days=1)
    plan_id = _query(
        "INSERT INTO plans (household_id, status, first_day, last_day) VALUES ($1, 'draft', $2, $2) RETURNING id",
        org_id,
        yesterday,
    )[0]["id"]
    _query("INSERT INTO plan_days (plan_id, household_id, day) VALUES ($1, $2, $3)", plan_id, org_id, yesterday)

    assert request(client, "GET", "/api/v1/plans/current", headers=headers).json() == {"active": None, "draft": None}
    resp = request(client, "POST", f"/api/v1/plans/{plan_id}/confirm", headers=headers)
    assert resp.status_code == 422
    assert resp.json()["detail"] == f"The draft's last day ({yesterday.isoformat()}) has passed."


def test_another_households_plan_is_404(client, household, local_jwt_secret, today):
    _, headers = household
    _, other_headers = _household(local_jwt_secret)
    plan = request(client, "POST", "/api/v1/plans", headers=headers, json=_period(today, today)).json()

    assert request(client, "POST", f"/api/v1/plans/{plan['id']}/confirm", headers=other_headers).status_code == 404
    assert request(client, "DELETE", f"/api/v1/plans/{plan['id']}", headers=other_headers).status_code == 404
    assert request(client, "GET", "/api/v1/plans/current", headers=other_headers).json() == {
        "active": None,
        "draft": None,
    }


def test_two_plans_started_at_once_leave_one_draft(client, household, today):
    """Plan changes wait for each other (the household's row is locked), so neither start fails on the one-draft
    index, and the draft left is the one that finished last."""
    org_id, headers = household
    _recipes(client, headers, "Fläskfilé", "Tacos")

    def start(days: int) -> httpx.Response:
        with httpx.Client(base_url=base_url(), timeout=30.0) as own:
            return request(
                own, "POST", "/api/v1/plans", headers=headers, json=_period(today, today + timedelta(days=days))
            )

    for _ in range(3):
        with ThreadPoolExecutor(max_workers=4) as pool:
            responses = list(pool.map(start, range(4)))
        assert [resp.status_code for resp in responses] == [201] * 4, [resp.text for resp in responses]
        assert _query("SELECT count(*) FROM plans WHERE household_id = $1", org_id)[0][0] == 1
        draft = request(client, "GET", "/api/v1/plans/current", headers=headers).json()["draft"]
        assert draft["id"] in {resp.json()["id"] for resp in responses}


def test_a_day_can_have_more_servings_than_a_recipe(client, household, today):
    """PlanServings has no upper limit: later tickets add a day's servings up beyond the 20 a request may set."""
    org_id, headers = household
    recipe_id = _recipes(client, headers, "Gryta")["Gryta"]
    plan_id = _active_plan(org_id, {today: recipe_id})
    _query("UPDATE plan_days SET servings = 64 WHERE plan_id = $1", plan_id)

    resp = request(client, "GET", "/api/v1/plans/current", headers=headers)

    assert resp.status_code == 200
    assert _dinners(resp.json()["active"]) == [
        {
            "recipeId": recipe_id,
            "recipeName": "Gryta",
            "servings": 64,
            "sides": [],
            "leftoversOf": None,
            "fromFreezer": [],
            "packs": [],
            "extra": None,
        }
    ]


def test_the_planner_never_picks_a_side_as_a_dinner(client, household, today):
    _, headers = household
    mains = _recipes(client, headers, "Fläskfilé")
    _recipes(client, headers, "Coleslaw", "Grönsallad", "Ris", isSide=True)

    resp = request(client, "POST", "/api/v1/plans", headers=headers, json=_period(today, today + timedelta(days=13)))

    assert resp.status_code == 201, resp.text
    # One main and the 14-day gap: it is planned once, and no side fills the other days.
    dinners = _dinners(resp.json())
    assert [dinner for dinner in dinners if dinner] == [
        {
            "recipeId": mains["Fläskfilé"],
            "recipeName": "Fläskfilé",
            "servings": 4,
            "sides": [],
            "leftoversOf": None,
            "fromFreezer": [],
            "packs": [],
            "extra": None,
        }
    ]
    assert dinners.count(None) == 13


def test_a_recipe_with_ready_made_meals_is_not_deleted_and_its_plan_days_are_left(client, household, today):
    org_id, headers = household
    recipe_id = _recipes(client, headers, "Gryta", freezable=True)["Gryta"]
    body = {"recipeId": recipe_id, "servings": 2}
    meal = request(client, "POST", "/api/v1/freezer-meals", headers=headers, json=body)
    assert meal.status_code == 201, meal.text
    plan_id = _active_plan(org_id, {today: recipe_id, today + timedelta(days=1): recipe_id})

    resp = request(client, "DELETE", f"/api/v1/recipes/{recipe_id}", headers=headers)

    assert resp.status_code == 409
    assert resp.json()["code"] == "inUse"
    rows = _query("SELECT recipe_id, servings FROM plan_days WHERE plan_id = $1 ORDER BY day", plan_id)
    assert [tuple(row) for row in rows] == [(uuid.UUID(recipe_id), 4)] * 2
    assert (
        _dinners(request(client, "GET", "/api/v1/plans/current", headers=headers).json()["active"])
        == [
            {
                "recipeId": recipe_id,
                "recipeName": "Gryta",
                "servings": 4,
                "sides": [],
                "leftoversOf": None,
                "fromFreezer": [],
                "packs": [],
                "extra": None,
            }
        ]
        * 2
    )


# ───────── Slot-emptying rules and No suitable option (#62) ─────────


def _put_settings(client, headers, **changes) -> None:
    settings = request(client, "GET", "/api/v1/settings", headers=headers).json()
    settings.update(changes)
    resp = request(client, "PUT", "/api/v1/settings", headers=headers, json=settings)
    assert resp.status_code == 200, resp.text


def _protein(client, headers, name: str, family: str) -> tuple[str, str]:
    """A protein ingredient in a new protein family: (ingredient id, family id)."""
    suffix = uuid.uuid4().hex[:8]
    family_resp = request(
        client, "POST", "/api/v1/protein-families", headers=headers, json={"name": f"{family} {suffix}", "emoji": "🐷"}
    )
    assert family_resp.status_code == 201, family_resp.text
    category = request(client, "POST", "/api/v1/store-categories", headers=headers, json={"name": f"Kött {suffix}"})
    assert category.status_code == 201, category.text
    ingredient = request(
        client,
        "POST",
        "/api/v1/ingredients",
        headers=headers,
        json={
            "name": f"{name} {suffix}",
            "storeCategoryId": category.json()["id"],
            "baseUnit": "g",
            "fresh": True,
            "canBeFrozen": False,
            "freezerMode": None,
            "thawDaysAhead": None,
            "isProtein": True,
            "proteinFamilyId": family_resp.json()["id"],
        },
    )
    assert ingredient.status_code == 201, ingredient.text
    return ingredient.json()["id"], family_resp.json()["id"]


def _with_protein(ingredient_id: str) -> dict:
    return {"lines": [{"ingredientId": ingredient_id, "amount": 200}], "mainProteinIngredientId": ingredient_id}


def test_a_day_no_recipe_is_quick_enough_for_is_flagged_and_stays_flagged(client, household, today):
    _, headers = household
    _recipes(client, headers, "Gryta", "Lasagne")
    weekday = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")[today.weekday()]
    limits = request(client, "GET", "/api/v1/settings", headers=headers).json()["maxCookingMinutes"]
    _put_settings(client, headers, maxCookingMinutes=limits | {weekday: 10})

    resp = request(client, "POST", "/api/v1/plans", headers=headers, json=_period(today, today + timedelta(days=1)))

    assert resp.status_code == 201, resp.text
    days = resp.json()["days"]
    assert days[0] == {
        "date": today.isoformat(),
        "dinner": None,
        "noSuitableOption": {"reasons": [{"rule": "weekdayTime", "maxMinutes": 10, "side": None}]},
        "brokenRules": [],
        "swapDates": [],
    }
    # Tomorrow has no limit.
    assert days[1]["dinner"] is not None
    assert days[1]["noSuitableOption"] is None
    current = request(client, "GET", "/api/v1/plans/current", headers=headers)
    assert current.json()["draft"]["days"] == days


def test_the_protein_gaps_look_back_into_the_active_plan_and_skip_recipes_without_protein(client, household, today):
    org_id, headers = household
    bacon, pork = _protein(client, headers, "Bacon", "Fläsk")
    recipes = _recipes(client, headers, "Carbonara", **_with_protein(bacon))
    recipes |= _recipes(client, headers, "Ärtsoppa med bacon", **_with_protein(bacon))
    # Carbonara was the dinner yesterday, in a plan that has ended.
    _active_plan(org_id, {today - timedelta(days=1): recipes["Carbonara"]})

    resp = request(client, "POST", "/api/v1/plans", headers=headers, json=_period(today, today))

    assert resp.status_code == 201, resp.text
    assert resp.json()["days"][0]["noSuitableOption"] == {
        "reasons": [
            {"rule": "proteinGap", "ingredientIds": [bacon]},
            {"rule": "proteinFamilyGap", "proteinFamilyIds": [pork]},
            {"rule": "recipeGap"},
        ]
    }

    # A recipe without a protein isn't held back by the bacon.
    veggie = _recipes(client, headers, "Grönsakssoppa")["Grönsakssoppa"]
    resp = request(client, "POST", "/api/v1/plans", headers=headers, json=_period(today, today))
    assert resp.status_code == 201, resp.text
    assert resp.json()["days"][0]["dinner"]["recipeId"] == veggie
    assert resp.json()["days"][0]["noSuitableOption"] is None


def test_the_family_gap_lets_the_family_back_after_its_days(client, household, today):
    _, headers = household
    bacon, _ = _protein(client, headers, "Bacon", "Fläsk")
    _recipes(client, headers, "Carbonara", **_with_protein(bacon))
    _put_settings(client, headers, proteinGapDays=2, proteinFamilyGapDays=2, recipeGapDays=0)

    resp = request(client, "POST", "/api/v1/plans", headers=headers, json=_period(today, today + timedelta(days=4)))

    assert resp.status_code == 201, resp.text
    # Every second day: a gap of 2 lets the protein back two days later.
    assert [day["dinner"] is not None for day in resp.json()["days"]] == [True, False, True, False, True]


def test_a_special_recipe_is_not_planned_on_an_ordinary_day(client, household, today):
    _, headers = household
    _recipes(client, headers, "Hummer", specialTags=["Fest"])

    resp = request(client, "POST", "/api/v1/plans", headers=headers, json=_period(today, today))

    assert resp.status_code == 201, resp.text
    # No candidates at all, so no reasons.
    assert resp.json()["days"][0] == {
        "date": today.isoformat(),
        "dinner": None,
        "noSuitableOption": {"reasons": []},
        "brokenRules": [],
        "swapDates": [],
    }


def test_a_deleted_protein_and_family_are_left_out_of_the_reasons(client, household, today):
    org_id, headers = household
    bacon, pork = _protein(client, headers, "Bacon", "Fläsk")
    recipes = _recipes(client, headers, "Carbonara", **_with_protein(bacon))
    recipes |= _recipes(client, headers, "Ärtsoppa med bacon", **_with_protein(bacon))
    _active_plan(org_id, {today - timedelta(days=1): recipes["Carbonara"]})
    resp = request(client, "POST", "/api/v1/plans", headers=headers, json=_period(today, today))
    assert resp.status_code == 201, resp.text
    assert len(resp.json()["days"][0]["noSuitableOption"]["reasons"]) == 3

    for recipe_id in recipes.values():
        assert request(client, "DELETE", f"/api/v1/recipes/{recipe_id}", headers=headers).status_code == 204
    assert request(client, "DELETE", f"/api/v1/ingredients/{bacon}", headers=headers).status_code == 204
    draft = request(client, "GET", "/api/v1/plans/current", headers=headers).json()["draft"]
    assert draft["days"][0]["noSuitableOption"] == {
        "reasons": [{"rule": "proteinFamilyGap", "proteinFamilyIds": [pork]}, {"rule": "recipeGap"}]
    }

    assert request(client, "DELETE", f"/api/v1/protein-families/{pork}", headers=headers).status_code == 204
    draft = request(client, "GET", "/api/v1/plans/current", headers=headers).json()["draft"]
    assert draft["days"][0]["noSuitableOption"] == {"reasons": [{"rule": "recipeGap"}]}
    # The stored flag is the planner's snapshot and is left as it was.
    stored = _query("SELECT no_suitable_reasons FROM plan_days WHERE plan_id = $1", uuid.UUID(draft["id"]))
    assert '"proteinGap"' in stored[0]["no_suitable_reasons"]


def test_a_flagged_day_cannot_have_a_dinner_in_the_database(client, household, today):
    org_id, headers = household
    recipe_id = _recipes(client, headers, "Gryta")["Gryta"]
    plan_id = _active_plan(org_id, {today - timedelta(days=1): recipe_id})

    with pytest.raises(asyncpg.CheckViolationError):
        _query("UPDATE plan_days SET no_suitable_reasons = '[]' WHERE plan_id = $1", plan_id)
