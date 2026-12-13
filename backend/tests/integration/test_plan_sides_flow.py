"""
Sides in the plan end to end, against the database of the local compose stack (#72). Every response is checked
against openapi/peach.yaml. Every test uses its own household. "Today" is the database's date in Swedish time.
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
from tests.integration.test_plans_flow import _active_plan, _dinners, _period, _query


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


@pytest.fixture
def household(local_jwt_secret) -> tuple[str, dict[str, str]]:
    """A new household, and the auth header of a member."""
    org_id = f"org_it_{uuid.uuid4().hex}"
    return org_id, {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_sides', org_id)}"}


@pytest.fixture(scope="module")
def today() -> date:
    return _query("SELECT (now() AT TIME ZONE 'Europe/Stockholm')::date")[0][0]


class Kitchen:
    """A household's ingredients and recipes, made through the API, by name."""

    def __init__(self, client: httpx.Client, headers: dict[str, str]) -> None:
        self.client = client
        self.headers = headers
        self.ingredients: dict[str, str] = {}
        self.recipes: dict[str, str] = {}
        category = self._send("POST", "/api/v1/store-categories", {"name": "Skafferi"}, 201)
        self.category_id = category["id"]

    def _send(self, method: str, path: str, body: dict | None, status: int) -> dict:
        resp = request(self.client, method, path, headers=self.headers, json=body)
        assert resp.status_code == status, resp.text
        return resp.json() if resp.content else {}

    def ingredient(self, name: str) -> str:
        body = {
            "name": name,
            "storeCategoryId": self.category_id,
            "baseUnit": "g",
            "fresh": False,
            "canBeFrozen": False,
            "freezerMode": None,
            "thawDaysAhead": None,
            "isProtein": False,
            "proteinFamilyId": None,
        }
        self.ingredients[name] = self._send("POST", "/api/v1/ingredients", body, 201)["id"]
        return self.ingredients[name]

    def recipe_body(self, name: str, lines: list[str], *, is_side: bool = False, sides: list[str] = ()) -> dict:
        """`sides` names ingredients or side recipes made earlier."""
        return {
            "name": name,
            "servings": 4,
            "cookingMinutes": 30,
            "lines": [{"ingredientId": self.ingredients[line], "amount": 100} for line in lines],
            "instructions": None,
            "sourceUrl": None,
            "leftoverFriendly": False,
            "freezable": False,
            "specialTags": [],
            "mainProteinIngredientId": None,
            "emoji": None,
            "isSide": is_side,
            "sides": [self.side(side) for side in sides],
        }

    def recipe(self, name: str, lines: list[str], **kwargs) -> str:
        self.recipes[name] = self._send("POST", "/api/v1/recipes", self.recipe_body(name, lines, **kwargs), 201)["id"]
        return self.recipes[name]

    def update_recipe(self, name: str, lines: list[str], **kwargs) -> None:
        self._send("PUT", f"/api/v1/recipes/{self.recipes[name]}", self.recipe_body(name, lines, **kwargs), 200)

    def side(self, name: str) -> dict:
        if name in self.recipes:
            return {"kind": "recipe", "recipeId": self.recipes[name]}
        return {"kind": "ingredient", "ingredientId": self.ingredients[name]}


@pytest.fixture
def kitchen(client, household) -> Kitchen:
    """Salt, rice, broccoli and cabbage; Coleslaw, a side recipe of cabbage; and Fläskfilé, a main of salt with
    broccoli, rice and Coleslaw as sides."""
    kitchen = Kitchen(client, household[1])
    for name in ("Salt", "Ris", "Broccoli", "Vitkål"):
        kitchen.ingredient(name)
    kitchen.recipe("Coleslaw", ["Vitkål"], is_side=True)
    kitchen.recipe("Fläskfilé", ["Salt"], sides=["Broccoli", "Ris", "Coleslaw"])
    return kitchen


def _plan_with_pork_today(org_id: str, kitchen: Kitchen, today: date, side: str | None = None) -> uuid.UUID:
    """An active plan from yesterday to tomorrow: yesterday and today have Fläskfilé, tomorrow has no dinner."""
    plan_id = _active_plan(
        org_id,
        {
            today - timedelta(days=1): kitchen.recipes["Fläskfilé"],
            today: kitchen.recipes["Fläskfilé"],
            today + timedelta(days=1): None,
        },
    )
    if side is not None:
        chosen = kitchen.side(side)
        _query(
            "UPDATE plan_days SET side_ingredient_id = $1, side_recipe_id = $2"
            " WHERE plan_id = $3 AND recipe_name IS NOT NULL",
            None if "ingredientId" not in chosen else uuid.UUID(chosen["ingredientId"]),
            None if "recipeId" not in chosen else uuid.UUID(chosen["recipeId"]),
            plan_id,
        )
    return plan_id


def _side_path(plan_id, day: date) -> str:
    return f"/api/v1/plans/{plan_id}/days/{day.isoformat()}/side"


def _current_sides(client, headers) -> list:
    plan = request(client, "GET", "/api/v1/plans/current", headers=headers).json()["active"]
    return [dinner and dinner["side"] for dinner in _dinners(plan)]


# ───────── The planner ─────────


def test_the_planner_gives_each_dinner_one_of_its_sides_and_prefers_one_the_plan_already_needs(
    client, household, kitchen, today
):
    _, headers = household
    # Tacos has cabbage on its lines, so Fläskfilé gets Coleslaw (a side recipe of cabbage) over broccoli, and
    # Kålpudding gets the cabbage itself over rice. Soppa has no sides. With the 14-day gap, each is planned once.
    kitchen.update_recipe("Fläskfilé", ["Salt"], sides=["Broccoli", "Coleslaw"])
    kitchen.recipe("Tacos", ["Vitkål"])
    kitchen.recipe("Kålpudding", ["Salt"], sides=["Ris", "Vitkål"])
    kitchen.recipe("Soppa", ["Salt"])

    resp = request(client, "POST", "/api/v1/plans", headers=headers, json=_period(today, today + timedelta(days=3)))

    assert resp.status_code == 201, resp.text
    sides = {dinner["recipeName"]: dinner["side"] for dinner in _dinners(resp.json())}
    assert sides == {
        "Fläskfilé": kitchen.side("Coleslaw"),
        "Kålpudding": kitchen.side("Vitkål"),
        "Tacos": None,
        "Soppa": None,
    }
    # The draft reads back the same.
    draft = request(client, "GET", "/api/v1/plans/current", headers=headers).json()["draft"]
    assert {dinner["recipeName"]: dinner["side"] for dinner in _dinners(draft)} == sides


def test_a_side_recipe_delete_waits_for_a_plan_being_proposed(client, household, kitchen, today):
    """The planner locks the side recipes FOR KEY SHARE, so a side recipe can't be deleted while a plan that picked it
    is being saved (its foreign key would fail with a 500). The test holds the lock a delete takes, FOR UPDATE, and
    the plan must wait for it."""
    _, headers = household
    kitchen.update_recipe("Fläskfilé", ["Salt"], sides=["Coleslaw"])
    coleslaw = uuid.UUID(kitchen.recipes["Coleslaw"])

    def start_plan() -> httpx.Response:
        with httpx.Client(base_url=base_url(), timeout=30.0) as own:
            return request(own, "POST", "/api/v1/plans", headers=headers, json=_period(today, today))

    async def run() -> httpx.Response:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute("SELECT 1 FROM recipes WHERE id = $1 FOR UPDATE", coleslaw)
            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = asyncio.wrap_future(pool.submit(start_plan))
                await asyncio.sleep(1.0)
                assert not pending.done(), "the plan didn't wait for the side recipe's lock"
                await transaction.rollback()
                return await pending
        finally:
            await connection.close()

    resp = asyncio.run(run())

    assert resp.status_code == 201, resp.text
    assert _dinners(resp.json())[0]["side"] == kitchen.side("Coleslaw")


# ───────── setPlanDaySide ─────────


@pytest.mark.parametrize("new_side", ["Broccoli", "Coleslaw", None])
def test_a_days_side_can_be_changed_or_removed(client, household, kitchen, today, new_side):
    org_id, headers = household
    plan_id = _plan_with_pork_today(org_id, kitchen, today, side="Ris")
    body = {"side": None if new_side is None else kitchen.side(new_side)}

    resp = request(client, "PUT", _side_path(plan_id, today), headers=headers, json=body)

    assert resp.status_code == 200, resp.text
    expected = None if new_side is None else kitchen.side(new_side)
    # Yesterday keeps its side, and tomorrow has no dinner.
    assert [dinner and dinner["side"] for dinner in _dinners(resp.json())] == [kitchen.side("Ris"), expected, None]
    assert _current_sides(client, headers) == [kitchen.side("Ris"), expected, None]


def test_a_drafts_side_can_be_changed(client, household, kitchen, today):
    _, headers = household
    draft = request(client, "POST", "/api/v1/plans", headers=headers, json=_period(today, today)).json()
    assert _dinners(draft)[0]["recipeName"] == "Fläskfilé"
    other = next(side for side in ("Broccoli", "Ris") if kitchen.side(side) != _dinners(draft)[0]["side"])

    resp = request(client, "PUT", _side_path(draft["id"], today), headers=headers, json={"side": kitchen.side(other)})

    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "draft"
    assert _dinners(resp.json())[0]["side"] == kitchen.side(other)


@pytest.mark.parametrize(
    ("offset", "side", "detail"),
    [
        (-1, None, "is before today"),
        (1, None, "has no dinner, so it has no side."),
        # An ingredient of the household that isn't one of Fläskfilé's sides.
        (0, "Salt", "side is not one of the preferred sides of Fläskfilé."),
        # A side recipe that the household doesn't have.
        (0, "unknown", "side is not one of the preferred sides of Fläskfilé."),
    ],
)
def test_a_side_on_a_past_day_a_day_without_dinner_or_not_among_the_recipes_sides_is_422(
    client, household, kitchen, today, offset, side, detail
):
    org_id, headers = household
    plan_id = _plan_with_pork_today(org_id, kitchen, today, side="Ris")
    if side == "unknown":
        body = {"side": {"kind": "recipe", "recipeId": str(uuid.uuid4())}}
    else:
        body = {"side": None if side is None else kitchen.side(side)}

    resp = request(client, "PUT", _side_path(plan_id, today + timedelta(days=offset)), headers=headers, json=body)

    assert resp.status_code == 422
    assert detail in resp.json()["detail"]
    assert _current_sides(client, headers) == [kitchen.side("Ris"), kitchen.side("Ris"), None]


def test_a_side_on_an_unknown_plan_or_day_is_404(client, household, kitchen, today, local_jwt_secret):
    org_id, headers = household
    plan_id = _plan_with_pork_today(org_id, kitchen, today)
    other_household = f"org_it_{uuid.uuid4().hex}"
    other_headers = {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_sides', other_household)}"}

    outside = request(
        client, "PUT", _side_path(plan_id, today + timedelta(days=2)), headers=headers, json={"side": None}
    )
    theirs = request(client, "PUT", _side_path(plan_id, today), headers=other_headers, json={"side": None})
    unknown = request(client, "PUT", _side_path(uuid.uuid4(), today), headers=headers, json={"side": None})

    assert (outside.status_code, theirs.status_code, unknown.status_code) == (404, 404, 404)


def test_another_households_side_is_422(client, household, kitchen, today, local_jwt_secret):
    """A side id from another household's kitchen is not one of this recipe's sides."""
    org_id, headers = household
    plan_id = _plan_with_pork_today(org_id, kitchen, today)
    other_org = f"org_it_{uuid.uuid4().hex}"
    other_headers = {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_sides', other_org)}"}
    theirs = Kitchen(client, other_headers)
    theirs.ingredient("Broccoli")

    resp = request(client, "PUT", _side_path(plan_id, today), headers=headers, json={"side": theirs.side("Broccoli")})

    assert resp.status_code == 422


def test_set_side_locks_the_side_recipe_before_the_plan_day(client, household, kitchen, today):
    """Lock order: the side recipe (referenced) before the plan day (referencing), as a delete of the side recipe
    takes them. The test holds the side recipe as a delete does; the request must wait without having touched the
    plan day."""
    org_id, headers = household
    plan_id = _plan_with_pork_today(org_id, kitchen, today)
    coleslaw = uuid.UUID(kitchen.recipes["Coleslaw"])

    def set_side() -> httpx.Response:
        with httpx.Client(base_url=base_url(), timeout=30.0) as own:
            return request(
                own, "PUT", _side_path(plan_id, today), headers=headers, json={"side": kitchen.side("Coleslaw")}
            )

    async def run() -> httpx.Response:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute("SELECT 1 FROM recipes WHERE id = $1 FOR UPDATE", coleslaw)
            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = asyncio.wrap_future(pool.submit(set_side))
                await asyncio.sleep(1.0)
                assert not pending.done(), "setPlanDaySide didn't wait for the side recipe's lock"
                await connection.execute(
                    "SELECT 1 FROM plan_days WHERE plan_id = $1 AND day = $2 FOR KEY SHARE NOWAIT", plan_id, today
                )
                await transaction.rollback()
                return await pending
        finally:
            await connection.close()

    resp = asyncio.run(run())

    assert resp.status_code == 200, resp.text
    assert _dinners(resp.json())[1]["side"] == kitchen.side("Coleslaw")


# ───────── Stale sides ─────────


def test_a_side_taken_off_the_recipes_sides_reads_as_null_on_every_day(client, household, kitchen, today):
    org_id, headers = household
    _plan_with_pork_today(org_id, kitchen, today, side="Ris")

    kitchen.update_recipe("Fläskfilé", ["Salt"], sides=["Broccoli", "Coleslaw"])

    assert _current_sides(client, headers) == [None, None, None]


def test_a_side_recipe_made_a_main_reads_as_null(client, household, kitchen, today):
    org_id, headers = household
    _plan_with_pork_today(org_id, kitchen, today, side="Coleslaw")
    assert _current_sides(client, headers) == [kitchen.side("Coleslaw"), kitchen.side("Coleslaw"), None]

    kitchen.update_recipe("Coleslaw", ["Vitkål"], is_side=False)

    assert _current_sides(client, headers) == [None, None, None]


def test_deleting_a_side_recipe_clears_it_from_the_plan_days(client, household, kitchen, today):
    org_id, headers = household
    plan_id = _plan_with_pork_today(org_id, kitchen, today, side="Coleslaw")

    resp = request(client, "DELETE", f"/api/v1/recipes/{kitchen.recipes['Coleslaw']}", headers=headers)

    assert resp.status_code == 204, resp.text
    rows = _query("SELECT side_recipe_id FROM plan_days WHERE plan_id = $1 ORDER BY day", plan_id)
    assert [row["side_recipe_id"] for row in rows] == [None, None, None]
    assert _current_sides(client, headers) == [None, None, None]


def test_an_ingredient_side_no_main_lists_can_be_deleted_although_a_plan_day_has_it(client, household, kitchen, today):
    org_id, headers = household
    plan_id = _plan_with_pork_today(org_id, kitchen, today, side="Broccoli")
    broccoli = kitchen.ingredients["Broccoli"]

    # While Fläskfilé lists it, it can't be deleted.
    refused = request(client, "DELETE", f"/api/v1/ingredients/{broccoli}", headers=headers)
    assert refused.status_code == 409
    kitchen.update_recipe("Fläskfilé", ["Salt"], sides=["Ris"])
    resp = request(client, "DELETE", f"/api/v1/ingredients/{broccoli}", headers=headers)

    assert resp.status_code == 204, resp.text
    rows = _query("SELECT side_ingredient_id FROM plan_days WHERE plan_id = $1 ORDER BY day", plan_id)
    assert [row["side_ingredient_id"] for row in rows] == [None, None, None]


def test_deleting_the_main_empties_todays_dinner_with_its_side(client, household, kitchen, today):
    org_id, headers = household
    plan_id = _plan_with_pork_today(org_id, kitchen, today, side="Broccoli")

    resp = request(client, "DELETE", f"/api/v1/recipes/{kitchen.recipes['Fläskfilé']}", headers=headers)

    assert resp.status_code == 204, resp.text
    rows = _query(
        "SELECT recipe_id, recipe_name, side_ingredient_id FROM plan_days WHERE plan_id = $1 ORDER BY day", plan_id
    )
    # Yesterday keeps its dinner by name, and its side reads as null: there's no recipe to list it.
    assert [tuple(row) for row in rows] == [
        (None, "Fläskfilé", uuid.UUID(kitchen.ingredients["Broccoli"])),
        (None, None, None),
        (None, None, None),
    ]
    assert _current_sides(client, headers) == [None, None, None]
