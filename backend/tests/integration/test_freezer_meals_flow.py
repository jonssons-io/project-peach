"""
Ready-made meals end to end, against the database of the local compose stack. Every response is checked against
openapi/peach.yaml. Every test uses its own household.
"""

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from zoneinfo import ZoneInfo

import asyncpg
import httpx
import pytest

from tests.integration.live_api_utils import base_url, request
from tests.integration.test_recipes_flow import _fetch, _household, _ingredient, _recipe

MEALS = "/api/v1/freezer-meals"
UNKNOWN_ID = "00000000-0000-4000-8000-000000000000"


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


@pytest.fixture
def household(local_jwt_secret) -> tuple[str, dict[str, str]]:
    return _household(local_jwt_secret)


@pytest.fixture
def headers(household) -> dict[str, str]:
    return household[1]


def _today() -> str:
    return datetime.now(ZoneInfo("Europe/Stockholm")).date().isoformat()


def _new_recipe(client, headers, name: str, *, freezable: bool = True) -> dict:
    ingredient = _ingredient(client, headers, f"Råvara till {name}")
    body = _recipe(name, (ingredient["id"], 500), freezable=freezable)
    resp = request(client, "POST", "/api/v1/recipes", headers=headers, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _meal(client, headers, recipe_id: str, servings: int) -> dict:
    resp = request(client, "POST", MEALS, headers=headers, json={"recipeId": recipe_id, "servings": servings})
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_meals_are_added_listed_per_recipe_changed_and_removed(client, household):
    org_id, headers = household
    soup = _new_recipe(client, headers, "Linssoppa")
    lasagne = _new_recipe(client, headers, "Lasagne")
    assert request(client, "GET", MEALS, headers=headers).json() == []

    big = _meal(client, headers, soup["id"], 6)
    assert big == {
        "id": big["id"],
        "recipeId": soup["id"],
        "servings": 6,
        "addedOn": _today(),
        "plannedFor": None,
        "plannedFrom": None,
    }
    small = _meal(client, headers, soup["id"], 2)
    first = _meal(client, headers, lasagne["id"], 4)
    # Dates sent by the client are ignored: the backend dates the meal, and only events reserve it.
    resp = request(
        client,
        "POST",
        MEALS,
        headers=headers,
        json={"recipeId": lasagne["id"], "servings": 4, "addedOn": "2020-01-01", "plannedFor": _today()},
    )
    assert resp.status_code == 201
    second = resp.json()
    assert (second["addedOn"], second["plannedFor"]) == (_today(), None)

    # The 2-serving soup has been in the freezer longest, so it is listed first.
    _fetch("UPDATE freezer_meals SET added_on = DATE '2026-10-01' WHERE id = $1::uuid", small["id"])
    small["addedOn"] = "2026-10-01"

    listed = request(client, "GET", MEALS, headers=headers).json()
    # Recipes A–Ö (Lasagne before Linssoppa). Meals added the same day keep the order they were added in.
    assert listed == [
        {"recipeId": lasagne["id"], "meals": [first, second]},
        {"recipeId": soup["id"], "meals": [small, big]},
    ]

    # An update replaces the servings and the recipe, and keeps the day it was added.
    body = {"recipeId": lasagne["id"], "servings": 3}
    resp = request(client, "PUT", f"{MEALS}/{small['id']}", headers=headers, json=body)
    assert resp.status_code == 200
    assert resp.json() == {**small, "recipeId": lasagne["id"], "servings": 3}

    assert request(client, "DELETE", f"{MEALS}/{big['id']}", headers=headers).status_code == 204
    assert request(client, "DELETE", f"{MEALS}/{big['id']}", headers=headers).status_code == 404
    rows = _fetch("SELECT servings FROM freezer_meals WHERE household_id = $1 ORDER BY servings", org_id)
    assert [row["servings"] for row in rows] == [3, 4, 4]


def test_only_recipes_of_the_household_can_be_meals(client, headers, local_jwt_secret):
    lasagne = _new_recipe(client, headers, "Lasagne")
    meal = _meal(client, headers, lasagne["id"], 4)

    _, other_headers = _household(local_jwt_secret)
    theirs = _new_recipe(client, other_headers, "Deras lasagne")

    for recipe_id in (theirs["id"], UNKNOWN_ID):
        body = {"recipeId": recipe_id, "servings": 4}
        resp = request(client, "POST", MEALS, headers=headers, json=body)
        assert resp.status_code == 422
        assert resp.json()["detail"] == "recipeId is not one of the household's recipes."
        assert request(client, "PUT", f"{MEALS}/{meal['id']}", headers=headers, json=body).status_code == 422

    assert request(client, "GET", MEALS, headers=headers).json() == [{"recipeId": lasagne["id"], "meals": [meal]}]


def test_only_recipes_tagged_freezable_get_new_meals_but_kept_meals_stay_editable(client, headers):
    lasagne = _new_recipe(client, headers, "Lasagne")
    tacos = _new_recipe(client, headers, "Tacos", freezable=False)
    meal = _meal(client, headers, lasagne["id"], 4)
    path = f"{MEALS}/{meal['id']}"

    # A recipe that isn't tagged freezable can't get a new meal, nor have a meal moved to it.
    resp = request(client, "POST", MEALS, headers=headers, json={"recipeId": tacos["id"], "servings": 4})
    assert resp.status_code == 422
    assert resp.json()["detail"] == "Tacos isn't tagged freezable: freezable is false."
    resp = request(client, "PUT", path, headers=headers, json={"recipeId": tacos["id"], "servings": 4})
    assert resp.status_code == 422

    # The tag can be removed while the freezer has meals of the recipe, and those meals can still be edited.
    recipe_path = f"/api/v1/recipes/{lasagne['id']}"
    untagged = {key: value for key, value in lasagne.items() if key != "id"} | {"freezable": False}
    assert request(client, "PUT", recipe_path, headers=headers, json=untagged).status_code == 200
    resp = request(client, "PUT", path, headers=headers, json={"recipeId": lasagne["id"], "servings": 2})
    assert resp.status_code == 200
    assert resp.json() == {**meal, "servings": 2}
    # But no new meal of it.
    resp = request(client, "POST", MEALS, headers=headers, json={"recipeId": lasagne["id"], "servings": 4})
    assert resp.status_code == 422


@pytest.mark.parametrize("servings", [0, 51, 2.5, "4", None])
def test_servings_outside_the_contract_are_422(client, headers, servings):
    lasagne = _new_recipe(client, headers, "Lasagne")

    resp = request(client, "POST", MEALS, headers=headers, json={"recipeId": lasagne["id"], "servings": servings})

    assert resp.status_code == 422


def test_a_recipe_with_meals_cant_be_deleted_until_they_are_gone(client, headers):
    lasagne = _new_recipe(client, headers, "Lasagne")
    path = f"/api/v1/recipes/{lasagne['id']}"
    meals = [_meal(client, headers, lasagne["id"], 4), _meal(client, headers, lasagne["id"], 2)]

    resp = request(client, "DELETE", path, headers=headers)
    assert resp.status_code == 409
    assert resp.json()["detail"] == "Recipe is still used by ready-made meals in the freezer: 2."
    assert resp.json()["code"] == "inUse"
    # The recipe is still there, with its lines.
    assert request(client, "GET", path, headers=headers).json() == lasagne

    for meal in meals:
        assert request(client, "DELETE", f"{MEALS}/{meal['id']}", headers=headers).status_code == 204
    assert request(client, "DELETE", path, headers=headers).status_code == 204


def test_households_never_see_or_change_each_others_meals(client, headers, local_jwt_secret):
    lasagne = _new_recipe(client, headers, "Lasagne")
    meal = _meal(client, headers, lasagne["id"], 4)

    _, other_headers = _household(local_jwt_secret)
    theirs = _new_recipe(client, other_headers, "Lasagne")

    assert request(client, "GET", MEALS, headers=other_headers).json() == []
    body = {"recipeId": theirs["id"], "servings": 1}
    assert request(client, "PUT", f"{MEALS}/{meal['id']}", headers=other_headers, json=body).status_code == 404
    assert request(client, "DELETE", f"{MEALS}/{meal['id']}", headers=other_headers).status_code == 404
    assert request(client, "GET", MEALS, headers=headers).json() == [{"recipeId": lasagne["id"], "meals": [meal]}]


def _concurrently(*calls) -> list[int]:
    """Run each (method, path, headers, json) at the same moment, each on its own connection. Their status codes."""

    def run(call):
        method, path, headers, body = call
        with httpx.Client(base_url=base_url(), timeout=30.0) as own:
            return request(own, method, path, headers=headers, json=body).status_code

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        return list(pool.map(run, calls))


def test_meals_added_while_the_recipe_is_deleted_never_point_at_nothing(local_jwt_secret):
    # The recipe's row lock orders the requests: each meal either lands first (and the delete is 409) or after (and
    # the meal is 422). Never a meal of a deleted recipe, and never a 500.
    org_id, headers = _household(local_jwt_secret)
    with httpx.Client(base_url=base_url(), timeout=30.0) as setup:
        lasagne = _new_recipe(setup, headers, "Lasagne")
    add = ("POST", MEALS, headers, {"recipeId": lasagne["id"], "servings": 4})

    codes = _concurrently(add, add, add, ("DELETE", f"/api/v1/recipes/{lasagne['id']}", headers, None), add, add)

    remove, adds = codes[3], codes[:3] + codes[4:]
    assert remove in (204, 409)
    assert set(adds) <= {201, 422}
    meals = _fetch("SELECT id FROM freezer_meals WHERE household_id = $1", org_id)
    assert len(meals) == adds.count(201)
    assert (remove == 204) is (meals == [])


def test_an_update_waits_for_the_recipe_before_it_locks_the_meal(local_jwt_secret):
    # Deleting a recipe locks the recipe's row, and then its foreign key check locks the meals that use it. An update
    # must take the same order, recipe first, or the two can each wait for the other: a deadlock, which is a 500.
    # The delete's first step is played by a connection of our own that holds the recipe's lock. While the update
    # waits for it, the meal must still be free.
    _, headers = _household(local_jwt_secret)
    with httpx.Client(base_url=base_url(), timeout=30.0) as setup:
        lasagne = _new_recipe(setup, headers, "Lasagne")
        meal = _meal(setup, headers, lasagne["id"], 4)

    async def run() -> tuple[bool, int]:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute("SELECT 1 FROM recipes WHERE id = $1::uuid FOR UPDATE", lasagne["id"])
            body = {"recipeId": lasagne["id"], "servings": 3}
            update = asyncio.create_task(asyncio.to_thread(_put_status, f"{MEALS}/{meal['id']}", headers, body))
            await _until_waiting_on_a_lock(connection)
            try:
                await connection.execute(
                    "SELECT 1 FROM freezer_meals WHERE id = $1::uuid FOR KEY SHARE NOWAIT", meal["id"]
                )
                meal_was_free = True
            except asyncpg.exceptions.LockNotAvailableError:
                meal_was_free = False
            await transaction.rollback()
            return meal_was_free, await update
        finally:
            await connection.close()

    meal_was_free, status = asyncio.run(run())

    assert meal_was_free
    assert status == 200


def _put_status(path: str, headers: dict[str, str], body: dict) -> int:
    with httpx.Client(base_url=base_url(), timeout=30.0) as own:
        return request(own, "PUT", path, headers=headers, json=body).status_code


async def _until_waiting_on_a_lock(connection) -> None:
    """Until another session of the database waits for a lock, for at most 10 seconds."""
    for _ in range(200):
        waiting = await connection.fetchval(
            "SELECT count(*) FROM pg_stat_activity"
            " WHERE datname = current_database() AND wait_event_type = 'Lock' AND pid <> pg_backend_pid()"
        )
        if waiting:
            return
        await asyncio.sleep(0.05)
    raise AssertionError("The update never waited for the recipe's lock.")
