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
from tests.integration.test_plans_flow import _active_plan, _dinners, _period, _query, _serve, _varied_side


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
        """`sides` names ingredients or side recipes made earlier, saved as varied sides, or are whole sides."""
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
            "sides": [side if isinstance(side, dict) else self.varied(side) for side in sides],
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

    def varied(self, name: str) -> dict:
        """The side as a recipe's body has it: varied, a side recipe at the main's servings and 300 g of an
        ingredient."""
        return {**self.side(name), "always": False} | ({} if name in self.recipes else {"amount": 300})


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
        for day in (today - timedelta(days=1), today):
            _serve(plan_id, day, kitchen.side(side))
    return plan_id


def _sides_path(plan_id, day: date) -> str:
    return f"/api/v1/plans/{plan_id}/days/{day.isoformat()}/sides"


def _current_sides(client, headers) -> list:
    plan = request(client, "GET", "/api/v1/plans/current", headers=headers).json()["active"]
    return [dinner and _varied_side(dinner) for dinner in _dinners(plan)]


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
    sides = {dinner["recipeName"]: _varied_side(dinner) for dinner in _dinners(resp.json())}
    assert sides == {
        "Fläskfilé": kitchen.side("Coleslaw"),
        "Kålpudding": kitchen.side("Vitkål"),
        "Tacos": None,
        "Soppa": None,
    }
    # The draft reads back the same.
    draft = request(client, "GET", "/api/v1/plans/current", headers=headers).json()["draft"]
    assert {dinner["recipeName"]: _varied_side(dinner) for dinner in _dinners(draft)} == sides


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
    assert _varied_side(_dinners(resp.json())[0]) == kitchen.side("Coleslaw")


# ───────── setPlanDaySides ─────────


@pytest.mark.parametrize("new_side", ["Broccoli", "Coleslaw", None])
def test_a_days_side_can_be_changed_or_removed(client, household, kitchen, today, new_side):
    org_id, headers = household
    plan_id = _plan_with_pork_today(org_id, kitchen, today, side="Ris")
    body = {"sides": [] if new_side is None else [kitchen.side(new_side)]}

    resp = request(client, "PUT", _sides_path(plan_id, today), headers=headers, json=body)

    assert resp.status_code == 200, resp.text
    expected = None if new_side is None else kitchen.side(new_side)
    # Yesterday keeps its side, and tomorrow has no dinner.
    assert [dinner and _varied_side(dinner) for dinner in _dinners(resp.json())] == [
        kitchen.side("Ris"),
        expected,
        None,
    ]
    assert _current_sides(client, headers) == [kitchen.side("Ris"), expected, None]


def test_a_drafts_side_can_be_changed(client, household, kitchen, today):
    _, headers = household
    draft = request(client, "POST", "/api/v1/plans", headers=headers, json=_period(today, today)).json()
    assert _dinners(draft)[0]["recipeName"] == "Fläskfilé"
    other = next(side for side in ("Broccoli", "Ris") if kitchen.side(side) != _varied_side(_dinners(draft)[0]))

    resp = request(
        client, "PUT", _sides_path(draft["id"], today), headers=headers, json={"sides": [kitchen.side(other)]}
    )

    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "draft"
    assert _varied_side(_dinners(resp.json())[0]) == kitchen.side(other)


@pytest.mark.parametrize(
    ("offset", "side", "detail"),
    [
        (-1, None, "is before today"),
        (1, None, "has no dinner, so it has no side."),
        # An ingredient of the household that isn't one of Fläskfilé's sides.
        (0, "Salt", "sides[0] is not one of the sides of Fläskfilé."),
        # A side recipe that the household doesn't have.
        (0, "unknown", "sides[0] is not one of the sides of Fläskfilé."),
    ],
)
def test_a_side_on_a_past_day_a_day_without_dinner_or_not_among_the_recipes_sides_is_422(
    client, household, kitchen, today, offset, side, detail
):
    org_id, headers = household
    plan_id = _plan_with_pork_today(org_id, kitchen, today, side="Ris")
    if side == "unknown":
        body = {"sides": [{"kind": "recipe", "recipeId": str(uuid.uuid4())}]}
    else:
        body = {"sides": [] if side is None else [kitchen.side(side)]}

    resp = request(client, "PUT", _sides_path(plan_id, today + timedelta(days=offset)), headers=headers, json=body)

    assert resp.status_code == 422
    assert detail in resp.json()["detail"]
    assert _current_sides(client, headers) == [kitchen.side("Ris"), kitchen.side("Ris"), None]


def test_a_side_on_an_unknown_plan_or_day_is_404(client, household, kitchen, today, local_jwt_secret):
    org_id, headers = household
    plan_id = _plan_with_pork_today(org_id, kitchen, today)
    other_household = f"org_it_{uuid.uuid4().hex}"
    other_headers = {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_sides', other_household)}"}

    outside = request(
        client, "PUT", _sides_path(plan_id, today + timedelta(days=2)), headers=headers, json={"sides": []}
    )
    theirs = request(client, "PUT", _sides_path(plan_id, today), headers=other_headers, json={"sides": []})
    unknown = request(client, "PUT", _sides_path(uuid.uuid4(), today), headers=headers, json={"sides": []})

    assert (outside.status_code, theirs.status_code, unknown.status_code) == (404, 404, 404)


def test_another_households_side_is_422(client, household, kitchen, today, local_jwt_secret):
    """A side id from another household's kitchen is not one of this recipe's sides."""
    org_id, headers = household
    plan_id = _plan_with_pork_today(org_id, kitchen, today)
    other_org = f"org_it_{uuid.uuid4().hex}"
    other_headers = {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_sides', other_org)}"}
    theirs = Kitchen(client, other_headers)
    theirs.ingredient("Broccoli")

    resp = request(
        client, "PUT", _sides_path(plan_id, today), headers=headers, json={"sides": [theirs.side("Broccoli")]}
    )

    assert resp.status_code == 422


def test_set_sides_locks_the_side_recipe_before_the_plan_day(client, household, kitchen, today):
    """Lock order: the side recipe (referenced) before the plan day (referencing), as a delete of the side recipe
    takes them. The test holds the side recipe as a delete does; the request must wait without having touched the
    plan day."""
    org_id, headers = household
    plan_id = _plan_with_pork_today(org_id, kitchen, today)
    coleslaw = uuid.UUID(kitchen.recipes["Coleslaw"])

    def set_sides() -> httpx.Response:
        with httpx.Client(base_url=base_url(), timeout=30.0) as own:
            return request(
                own, "PUT", _sides_path(plan_id, today), headers=headers, json={"sides": [kitchen.side("Coleslaw")]}
            )

    async def run() -> httpx.Response:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute("SELECT 1 FROM recipes WHERE id = $1 FOR UPDATE", coleslaw)
            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = asyncio.wrap_future(pool.submit(set_sides))
                await asyncio.sleep(1.0)
                assert not pending.done(), "setPlanDaySides didn't wait for the side recipe's lock"
                await connection.execute(
                    "SELECT 1 FROM plan_days WHERE plan_id = $1 AND day = $2 FOR KEY SHARE NOWAIT", plan_id, today
                )
                await transaction.rollback()
                return await pending
        finally:
            await connection.close()

    resp = asyncio.run(run())

    assert resp.status_code == 200, resp.text
    assert _varied_side(_dinners(resp.json())[1]) == kitchen.side("Coleslaw")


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
    assert _query("SELECT 1 FROM plan_day_sides WHERE plan_id = $1", plan_id) == []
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
    assert _query("SELECT 1 FROM plan_day_sides WHERE plan_id = $1", plan_id) == []


def test_deleting_the_main_empties_todays_dinner_with_its_side(client, household, kitchen, today):
    org_id, headers = household
    plan_id = _plan_with_pork_today(org_id, kitchen, today, side="Broccoli")

    resp = request(client, "DELETE", f"/api/v1/recipes/{kitchen.recipes['Fläskfilé']}", headers=headers)

    assert resp.status_code == 204, resp.text
    rows = _query(
        "SELECT d.recipe_id, d.recipe_name, s.ingredient_id FROM plan_days d"
        " LEFT JOIN plan_day_sides s USING (plan_id, day) WHERE d.plan_id = $1 ORDER BY d.day",
        plan_id,
    )
    # Yesterday keeps its dinner by name, and its side reads as null: there's no recipe to list it.
    assert [tuple(row) for row in rows] == [
        (None, "Fläskfilé", uuid.UUID(kitchen.ingredients["Broccoli"])),
        (None, None, None),
        (None, None, None),
    ]
    assert _current_sides(client, headers) == [None, None, None]


# ───────── Several sides (#337) ─────────


@pytest.fixture
def jerk_pork(kitchen) -> Kitchen:
    """Jerk Pork: always with Coleslaw for 6 (the recipe is for 4), and one of 400 g broccoli and rice."""
    kitchen.recipe(
        "Jerk Pork",
        ["Salt"],
        sides=[
            {**kitchen.side("Broccoli"), "always": False, "amount": 400},
            {**kitchen.side("Coleslaw"), "always": True, "servings": 6},
            {**kitchen.side("Ris"), "always": False, "amount": 300},
        ],
    )
    return kitchen


def _jerk_pork_plan(org_id: str, kitchen: Kitchen, today: date, *sides: str) -> uuid.UUID:
    """An active plan with Jerk Pork today, with these sides, and two days without a dinner."""
    days = {today: kitchen.recipes["Jerk Pork"], today + timedelta(days=1): None, today + timedelta(days=2): None}
    plan_id = _active_plan(org_id, days)
    _serve(plan_id, today, *(kitchen.side(side) for side in sides))
    return plan_id


def _names(kitchen: Kitchen, dinner: dict | None) -> list[str] | None:
    """The names of a dinner's sides, in order."""
    if dinner is None:
        return None
    known = {recipe_id: name for name, recipe_id in kitchen.recipes.items()}
    known |= {ingredient_id: name for name, ingredient_id in kitchen.ingredients.items()}
    return [known[side.get("recipeId") or side["ingredientId"]] for side in dinner["sides"]]


def test_the_planner_serves_every_always_side_and_one_varied(client, household, jerk_pork, today):
    _, headers = household
    request(client, "DELETE", f"/api/v1/recipes/{jerk_pork.recipes['Fläskfilé']}", headers=headers)

    draft = request(client, "POST", "/api/v1/plans", headers=headers, json=_period(today, today)).json()

    [dinner] = _dinners(draft)
    assert dinner["recipeName"] == "Jerk Pork"
    assert _names(jerk_pork, dinner) in (["Coleslaw", "Broccoli"], ["Coleslaw", "Ris"])


def test_a_days_sides_are_replaced_as_a_set_and_scaled(client, household, jerk_pork, today):
    org_id, headers = household
    plan_id = _jerk_pork_plan(org_id, jerk_pork, today, "Coleslaw", "Broccoli")
    _query("UPDATE plan_days SET servings = 2 WHERE plan_id = $1 AND day = $2", plan_id, today)
    path = _sides_path(plan_id, today)

    both = [jerk_pork.side("Ris"), jerk_pork.side("Coleslaw")]
    resp = request(client, "PUT", path, headers=headers, json={"sides": both})

    assert resp.status_code == 200, resp.text
    assert _dinners(resp.json())[0]["sides"] == [
        {
            **jerk_pork.side("Coleslaw"),
            "always": True,
            "servings": 3,
            "leftovers": False,
            "needsCooking": True,
            "canBeLeftovers": False,
        },
        {
            **jerk_pork.side("Ris"),
            "always": False,
            "amount": 150,
            "leftovers": False,
            "needsCooking": False,
            "canBeLeftovers": False,
        },
    ]
    two_varied = request(
        client,
        "PUT",
        path,
        headers=headers,
        json={"sides": [jerk_pork.side("Ris"), jerk_pork.side("Broccoli")]},
    )
    assert two_varied.status_code == 422, two_varied.text
    none = request(client, "PUT", path, headers=headers, json={"sides": []})
    assert none.status_code == 200, none.text
    assert _dinners(none.json())[0]["sides"] == []


def test_two_varied_sides_after_a_recipe_edit_can_go_one_at_a_time(client, household, jerk_pork, today):
    org_id, headers = household
    plan_id = _jerk_pork_plan(org_id, jerk_pork, today, "Coleslaw", "Broccoli")
    sides = [
        {**jerk_pork.side("Broccoli"), "always": False, "amount": 400, "leftovers": False},
        {**jerk_pork.side("Coleslaw"), "always": False, "servings": 6, "leftovers": False},
    ]
    jerk_pork.update_recipe("Jerk Pork", ["Salt"], sides=sides)
    current = request(client, "GET", "/api/v1/plans/current", headers=headers).json()["active"]
    assert _names(jerk_pork, _dinners(current)[0]) == ["Broccoli", "Coleslaw"]

    path = _sides_path(plan_id, today)
    resp = request(client, "PUT", path, headers=headers, json={"sides": [jerk_pork.side("Coleslaw")]})

    assert resp.status_code == 200, resp.text
    assert _names(jerk_pork, _dinners(resp.json())[0]) == ["Coleslaw"]


def test_a_swap_moves_every_side_and_clearing_the_day_removes_them(client, household, jerk_pork, today):
    org_id, headers = household
    plan_id = _jerk_pork_plan(org_id, jerk_pork, today, "Coleslaw", "Broccoli")
    tomorrow = today + timedelta(days=1)

    swapped = request(
        client,
        "POST",
        f"/api/v1/plans/{plan_id}/swap",
        headers=headers,
        json={"from": today.isoformat(), "to": tomorrow.isoformat()},
    )

    assert swapped.status_code == 200, swapped.text
    assert [_names(jerk_pork, dinner) for dinner in _dinners(swapped.json())] == [None, ["Coleslaw", "Broccoli"], None]
    cleared = request(client, "DELETE", f"/api/v1/plans/{plan_id}/days/{tomorrow.isoformat()}/dinner", headers=headers)
    assert cleared.status_code == 200, cleared.text
    assert _query("SELECT 1 FROM plan_day_sides WHERE plan_id = $1", plan_id) == []


def test_confirming_a_draft_moves_every_side_into_the_active_plan(client, household, jerk_pork, today):
    org_id, headers = household
    request(client, "DELETE", f"/api/v1/recipes/{jerk_pork.recipes['Fläskfilé']}", headers=headers)
    _jerk_pork_plan(org_id, jerk_pork, today, "Coleslaw", "Broccoli")
    later = today + timedelta(days=20)
    draft = request(client, "POST", "/api/v1/plans", headers=headers, json=_period(later, later)).json()
    drafted = _names(jerk_pork, _dinners(draft)[0])
    assert len(drafted) == 2

    confirmed = request(client, "POST", f"/api/v1/plans/{draft['id']}/confirm", headers=headers)

    assert confirmed.status_code == 200, confirmed.text
    by_day = {day["date"]: _names(jerk_pork, day["dinner"]) for day in confirmed.json()["days"]}
    assert by_day[later.isoformat()] == drafted
    assert by_day.get(today.isoformat(), ["Coleslaw", "Broccoli"]) == ["Coleslaw", "Broccoli"]


def test_deleting_a_side_recipe_leaves_the_days_other_sides(client, household, jerk_pork, today):
    org_id, headers = household
    _jerk_pork_plan(org_id, jerk_pork, today, "Coleslaw", "Broccoli")

    resp = request(client, "DELETE", f"/api/v1/recipes/{jerk_pork.recipes['Coleslaw']}", headers=headers)

    assert resp.status_code == 204, resp.text
    current = request(client, "GET", "/api/v1/plans/current", headers=headers).json()["active"]
    assert _names(jerk_pork, _dinners(current)[0]) == ["Broccoli"]


def test_a_side_stored_without_an_amount_is_planned_without_one_until_the_recipe_is_saved_with_it(
    client, household, jerk_pork, today
):
    """Sides from before they had amounts. No save can leave it out any more, so the test clears it in the database."""
    org_id, headers = household
    _jerk_pork_plan(org_id, jerk_pork, today, "Coleslaw", "Broccoli")
    jerk = uuid.UUID(jerk_pork.recipes["Jerk Pork"])
    _query("UPDATE recipe_sides SET amount = NULL WHERE recipe_id = $1 AND ingredient_id IS NOT NULL", jerk)
    path = f"/api/v1/recipes/{jerk}"

    def planned() -> dict:
        current = request(client, "GET", "/api/v1/plans/current", headers=headers).json()["active"]
        return _dinners(current)[0]["sides"][1]

    shown = {
        **jerk_pork.side("Broccoli"),
        "always": False,
        "leftovers": False,
        "needsCooking": False,
        "canBeLeftovers": False,
    }
    assert planned() == {**shown, "amount": None}
    read = request(client, "GET", path, headers=headers).json()
    assert [side.get("amount", "none") for side in read["sides"]] == [None, "none", None]

    # Sent back as it was read, as when only the name changes.
    body = {key: value for key, value in read.items() if key != "id"} | {"name": "Jerk"}
    refused = request(client, "PUT", path, headers=headers, json=body)
    assert refused.status_code == 422, refused.text
    assert "sides.0.ingredient.amount" in refused.json()["detail"]
    assert request(client, "GET", path, headers=headers).json() == read
    assert planned() == {**shown, "amount": None}

    body["sides"] = [side | {"amount": 200} if side["kind"] == "ingredient" else side for side in read["sides"]]
    saved = request(client, "PUT", path, headers=headers, json=body)
    assert saved.status_code == 200, saved.text
    assert planned() == {**shown, "amount": 200}


def test_the_old_route_for_a_days_single_side_is_gone(client, household, jerk_pork, today):
    """An app from before a dinner could have several sides gets 404, and the day keeps its sides."""
    org_id, headers = household
    plan_id = _jerk_pork_plan(org_id, jerk_pork, today, "Coleslaw", "Broccoli")

    # Not through `request`, which knows only the contract's operations.
    resp = client.put(f"/api/v1/plans/{plan_id}/days/{today.isoformat()}/side", headers=headers, json={"side": None})

    assert resp.status_code == 404
    assert resp.headers["content-type"] == "application/problem+json"
    current = request(client, "GET", "/api/v1/plans/current", headers=headers).json()["active"]
    assert _names(jerk_pork, _dinners(current)[0]) == ["Coleslaw", "Broccoli"]
    assert "side" not in _dinners(current)[0]


def test_a_side_with_an_amount_keeps_the_ingredients_base_unit(client, household, jerk_pork):
    _, headers = household
    broccoli = next(
        ingredient
        for ingredient in request(client, "GET", "/api/v1/ingredients", headers=headers).json()
        if ingredient["name"] == "Broccoli"
    )
    body = {key: value for key, value in broccoli.items() if key != "id"} | {"baseUnit": "pieces"}

    resp = request(client, "PUT", f"/api/v1/ingredients/{broccoli['id']}", headers=headers, json=body)

    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "unitInUse"
